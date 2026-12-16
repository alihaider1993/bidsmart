import anthropic
import httpx2
from pydantic import BaseModel

from bidsmart.claude import Claude

CONFIG = {"model": "claude-sonnet-5-5", "effort": "low", "max_tokens": 2000, "at_once": 5}


class Answer(BaseModel):
    colour: str


class Reply:
    def __init__(self, parsed=None, stop_reason="end_turn"):
        self.parsed_output, self.stop_reason = parsed, stop_reason


class FakeClient:
    """Stands in for anthropic.Anthropic: records requests and replies in turn."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.beta = self
        self.messages = self

    def parse(self, **request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def refused(kind, status):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return kind("no", response=httpx2.Response(status, request=request), body=None)


def claude(tmp_path, *replies):
    client = FakeClient(*replies)
    return Claude(tmp_path, client=client, config=CONFIG), client


def ask(model, user="a car"):
    return model.ask("rules", user, Answer)


def test_typed_answer_comes_back_and_the_request_is_for_sonnet(tmp_path):
    model, client = claude(tmp_path, Reply(Answer(colour="red")))

    assert ask(model) == Answer(colour="red")

    sent = client.requests[0]
    assert (sent["model"], sent["output_config"], sent["max_tokens"]) == (
        "claude-sonnet-5-5", {"effort": "low"}, 2000)
    assert (sent["system"], sent["messages"], sent["output_format"]) == (
        "rules", [{"role": "user", "content": "a car"}], Answer)
    assert not {"temperature", "thinking"} & set(sent)  # Sonnet 5.5 rejects or needs neither
    # A declined request is retried on another model by the API itself.
    assert (sent["betas"], sent["fallbacks"]) == (["server-side-fallback-2026-07-01"], "default")


def test_the_same_question_is_only_paid_for_once(tmp_path):
    model, client = claude(tmp_path, Reply(Answer(colour="red")), Reply(Answer(colour="blue")))
    ask(model)

    again = Claude(tmp_path, client=client, config=CONFIG)

    assert ask(again) == Answer(colour="red")
    assert ask(again, "another car") == Answer(colour="blue")
    assert len(client.requests) == 2


def test_a_declined_or_cut_off_answer_is_not_kept(tmp_path):
    model, client = claude(
        tmp_path, Reply(None, "refusal"), Reply(Answer(colour="re"), "max_tokens"),
        Reply(Answer(colour="red")))

    assert [ask(model), ask(model), ask(model)] == [None, None, Answer(colour="red")]
    assert model.problem is None


def test_a_rejected_key_stops_further_calls(tmp_path):
    model, client = claude(tmp_path, refused(anthropic.AuthenticationError, 401))

    assert [ask(model), ask(model, "b")] == [None, None]

    assert len(client.requests) == 1
    assert "key" in model.problem


def test_one_busy_reply_does_not_stop_the_rest(tmp_path):
    model, _ = claude(tmp_path, refused(anthropic.RateLimitError, 429), Reply(Answer(colour="red")))

    assert [ask(model), ask(model, "b")] == [None, Answer(colour="red")]
    assert "Claude" in model.problem


def test_an_answer_that_cannot_be_read_is_missing_not_a_crash(tmp_path):
    try:
        Answer.model_validate_json('{"colour"')
    except ValueError as broken:
        model, _ = claude(tmp_path, broken)

    assert ask(model) is None


def test_without_a_key_nothing_is_called(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    model = Claude(tmp_path, config=CONFIG)

    assert ask(model) is None
    assert "ANTHROPIC_API_KEY" in model.problem


def test_three_failures_in_a_row_stop_further_calls(tmp_path):
    down = [refused(anthropic.InternalServerError, 500) for _ in range(3)]
    model, client = claude(tmp_path, *down)

    assert [ask(model, str(number)) for number in range(5)] == [None] * 5

    assert len(client.requests) == 3
