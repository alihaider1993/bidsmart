"""Keep API responses on disk so re-runs do not call the APIs again."""
import json
from datetime import datetime, timedelta
from pathlib import Path


def read_cache(directory: Path, name: str, max_age_days: int = 7) -> dict | None:
    try:
        entry = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
        if datetime.now() - datetime.fromisoformat(entry["saved_at"]) > timedelta(days=max_age_days):
            return None
        return entry["data"]
    except (OSError, ValueError, KeyError, TypeError):
        return None  # missing or damaged: fetch it again


def write_cache(directory: Path, name: str, data: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    entry = {"saved_at": datetime.now().isoformat(), "data": data}
    (directory / f"{name}.json").write_text(json.dumps(entry), encoding="utf-8")
