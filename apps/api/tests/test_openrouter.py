import json

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.integrations.llm import factory
from app.integrations.llm.base import InvalidOutput, LLMResponse, QuotaExhausted, RateLimited
from app.integrations.llm.fallback import FallbackLLM
from app.integrations.llm.openrouter import OpenRouterLLM

KEY = "not-a-real-key-0123456789"


class Answer(BaseModel):
    text: str


def ask(provider):
    return provider.generate(system="s", prompt="p", schema=Answer, max_output_tokens=50)


def router(status=200, body=None, seen=None):
    def handle(request):
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return OpenRouterLLM(KEY, "some/model:free", transport=httpx.MockTransport(handle))


def reply(content):
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 8},
    }


def test_answer_and_what_is_sent():
    seen = []
    r = ask(router(body=reply('{"text": "hi"}'), seen=seen))
    assert (r.value, r.input_tokens, r.output_tokens, r.model) == (
        Answer(text="hi"),
        11,
        8,
        "some/model:free",
    )
    sent = json.loads(seen[0].content)
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert sent["provider"] == {"data_collection": "allow", "require_parameters": True}
    assert sent["response_format"]["json_schema"]["schema"] == Answer.model_json_schema()


def test_wrong_shape_is_invalid_output():
    with pytest.raises(InvalidOutput):
        ask(router(body=reply('{"nope": 1}')))


@pytest.mark.parametrize("status,body", [(429, {}), (503, {}), (200, {"error": {"code": 502}})])
def test_busy_is_a_refusal(status, body):
    with pytest.raises(RateLimited):
        ask(router(status, body))


class Stub:
    def __init__(self, outcome):
        self.outcome, self.calls = outcome, 0

    def generate(self, **kwargs):
        self.calls += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def answer(model):
    return LLMResponse(Answer(text="hi"), 1, 1, model)


def test_backup_is_not_used_when_the_first_answers():
    backup = Stub(answer("b"))
    assert ask(FallbackLLM(Stub(answer("a")), backup)).model == "a"
    assert backup.calls == 0


@pytest.mark.parametrize("refusal", [RateLimited(10), QuotaExhausted()])
def test_backup_answers_when_the_first_refuses(refusal):
    assert ask(FallbackLLM(Stub(refusal), Stub(answer("b")))).model == "b"


@pytest.mark.parametrize("broken", [RateLimited(1), RuntimeError("bad key")])
def test_a_failing_backup_keeps_the_first_refusal(broken):
    with pytest.raises(QuotaExhausted):
        ask(FallbackLLM(Stub(QuotaExhausted()), Stub(broken)))


def test_factory_adds_the_backup_only_with_a_key(monkeypatch):
    def made(**kw):
        settings = Settings(_env_file=None, llm_api_key=KEY, **kw)
        monkeypatch.setattr(factory, "get_settings", lambda: settings)
        return factory.make_llm()

    assert not isinstance(made(openrouter_api_key=""), FallbackLLM)
    assert isinstance(made(openrouter_api_key=KEY), FallbackLLM)
