"""Ask Claude one question and get a typed answer, or None.

Nothing here may stop a run: BidSmart works without Claude.
"""
import hashlib
import json
import os
from pathlib import Path

import anthropic
import yaml
from pydantic import BaseModel

from bidsmart.cache import read_cache, write_cache

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "claude.yaml"
KEEP_DAYS = 30
GIVE_UP_AFTER = 3  # failures in a row, so an outage does not stall the run
# Every later call would fail the same way.
FATAL = (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError)


def load_config() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


class Claude:
    """Answers are kept in cache_dir, so the same question is only paid for once."""

    def __init__(self, cache_dir: Path, client=None, config: dict | None = None):
        self.config = config or load_config()
        self._cache_dir = cache_dir
        self._client = client
        self._stopped, self._failures = False, 0
        self.problem: str | None = None  # something to tell the customer
        if client is None:
            if os.getenv("ANTHROPIC_API_KEY"):
                self._client = anthropic.Anthropic(timeout=60)
            else:
                self._stop("ANTHROPIC_API_KEY is not in the .env file, so Claude was not used.")

    def ask(self, system: str, user: str, answer: type[BaseModel]) -> BaseModel | None:
        name = "claude_" + hashlib.sha256(json.dumps(
            [self.config["model"], system, user, answer.model_json_schema()]
        ).encode()).hexdigest()[:24]
        cached = read_cache(self._cache_dir, name, max_age_days=KEEP_DAYS)
        if cached is not None:
            return answer.model_validate(cached)
        if self._stopped:
            return None
        try:
            # fallbacks: a declined request is retried on another model by the API.
            reply = self._client.beta.messages.parse(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                model=self.config["model"], max_tokens=self.config["max_tokens"],
                output_config={"effort": self.config["effort"]}, system=system,
                messages=[{"role": "user", "content": user}], output_format=answer)
        except FATAL as error:
            self._stop("Claude refused the API key or model "
                       f"(HTTP {error.status_code}), so it was not used.")
            return None
        except anthropic.APIError as error:
            self.problem = f"Claude could not answer some questions ({type(error).__name__})."
            self._failures += 1
            self._stopped = self._stopped or self._failures >= GIVE_UP_AFTER
            return None
        except ValueError:  # the answer was cut off or not in the shape asked for
            return None
        self._failures = 0
        # A declined or cut-off reply is not an answer, and is not kept.
        if reply.stop_reason != "end_turn" or reply.parsed_output is None:
            return None
        write_cache(self._cache_dir, name, reply.parsed_output.model_dump())
        return reply.parsed_output

    def _stop(self, why: str) -> None:
        self._stopped, self.problem = True, why
