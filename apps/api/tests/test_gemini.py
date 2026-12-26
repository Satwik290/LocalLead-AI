from types import SimpleNamespace

import httpx
import httpx2
import pytest
from google.genai import errors
from pydantic import BaseModel

from app.integrations.llm.base import InvalidOutput, QuotaExhausted, RateLimited
from app.integrations.llm.gemini import GeminiLLM

KEY = "not-a-real-key-0123456789"


class Answer(BaseModel):
    text: str


def error(code, quota_id=None, retry_after=None):
    details = []
    if quota_id:
        details.append(
            {"@type": "x/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]}
        )
    if retry_after:
        details.append({"@type": "x/google.rpc.RetryInfo", "retryDelay": f"{retry_after}s"})
    body = {"error": {"code": code, "status": "X", "message": f"bad {KEY}", "details": details}}
    return errors.APIError(code, body)


def reply(text):
    usage = SimpleNamespace(prompt_token_count=11, candidates_token_count=5, thoughts_token_count=3)
    return SimpleNamespace(text=text, usage_metadata=usage)


class Stub:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def llm(*outcomes, interval=0, **kw):
    return GeminiLLM(KEY, "gemini-test", interval, client=Stub(*outcomes), **kw)


def ask(provider):
    return provider.generate(system="s", prompt="p", schema=Answer, max_output_tokens=50)


def test_answer_and_token_counts():
    provider = llm(reply('{"text": "hi"}'))
    r = ask(provider)
    assert (r.value, r.input_tokens, r.output_tokens, r.model) == (
        Answer(text="hi"),
        11,
        8,
        "gemini-test",
    )
    sent = provider.client.calls[0]
    assert sent["model"] == "gemini-test" and sent["contents"] == "p"
    config = sent["config"]
    assert config.system_instruction == "s" and config.response_mime_type == "application/json"
    assert config.response_json_schema == Answer.model_json_schema()
    assert config.max_output_tokens == 50


def test_daily_limit_means_quota_exhausted():
    with pytest.raises(QuotaExhausted):
        ask(llm(error(429, quota_id="GenerateRequestsPerDayPerProjectPerModel-FreeTier")))


def test_minute_limit_means_rate_limited():
    with pytest.raises(RateLimited) as e:
        ask(llm(error(429, quota_id="GenerateRequestsPerMinute", retry_after=12)))
    assert e.value.retry_after == 12


@pytest.mark.parametrize("failure", [error(503), error(500), httpx.ReadTimeout("slow")])
def test_passing_trouble_is_retried_later(failure):
    with pytest.raises(RateLimited):
        ask(llm(failure))


@pytest.mark.parametrize("text", [None, "", "not json", '{"other": 1}'])
def test_blocked_or_empty_answer_is_invalid(text):
    with pytest.raises(InvalidOutput) as e:
        ask(llm(reply(text)))
    assert (e.value.input_tokens, e.value.output_tokens) == (11, 8)


def test_key_never_appears_in_errors():
    with pytest.raises(RuntimeError) as e:
        ask(llm(error(400)))
    assert KEY not in str(e.value) and e.value.__suppress_context__
    assert "400" in str(e.value)


def test_calls_are_spaced():
    now, waits = [100.0], []
    provider = llm(
        reply('{"text": "a"}'),
        reply('{"text": "b"}'),
        interval=6,
        sleep=waits.append,
        clock=lambda: now[0],
    )
    ask(provider)
    now[0] = 102.0
    ask(provider)
    assert waits == [4.0]


def test_network_error_from_the_library_counts_as_a_refusal():
    with pytest.raises(RateLimited):
        ask(llm(httpx2.ConnectError("Network is unreachable")))
