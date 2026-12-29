import pytest
from pydantic import BaseModel

from app.core.config import get_settings
from app.integrations.llm import factory
from app.integrations.llm.base import RateLimited
from app.integrations.llm.fake import FakeLLM
from app.integrations.llm.traced import TracedLLM


class Answer(BaseModel):
    text: str


class Observation:
    def __init__(self, **started):
        self.data, self.ended = dict(started), False

    def update(self, **more):
        self.data.update(more)

    def end(self):
        self.ended = True


class Client:
    def __init__(self):
        self.seen = []

    def start_observation(self, **started):
        self.seen.append(Observation(**started))
        return self.seen[-1]


def ask(llm):
    return llm.generate(system="s", prompt="p", schema=Answer, max_output_tokens=10)


def test_call_is_recorded_with_answer_and_tokens():
    client = Client()
    got = ask(TracedLLM(FakeLLM({"Answer": [Answer(text="hi")]}), client))
    assert got.value == Answer(text="hi")
    (seen,) = client.seen
    assert seen.ended
    assert seen.data["name"] == "Answer" and seen.data["as_type"] == "generation"
    assert seen.data["input"] == {"system": "s", "prompt": "p"}
    assert seen.data["output"] == {"text": "hi"} and seen.data["model"] == "fake"
    assert seen.data["usage_details"] == {"input": got.input_tokens, "output": 20}


def test_failed_call_is_recorded_and_still_raises():
    client = Client()
    with pytest.raises(RateLimited):
        ask(TracedLLM(FakeLLM({"Answer": [RateLimited(1)]}), client))
    (seen,) = client.seen
    assert seen.ended and seen.data["level"] == "ERROR"
    assert seen.data["status_message"] == "RateLimited"


@pytest.mark.parametrize("broken", ["start_observation", "update", "end"])
def test_broken_tracing_does_not_break_the_call(monkeypatch, broken):
    def fail(*a, **k):
        raise ConnectionError("unreachable")

    monkeypatch.setattr(Client if broken == "start_observation" else Observation, broken, fail)
    llm = TracedLLM(FakeLLM({"Answer": [Answer(text="hi")]}), Client())
    assert ask(llm).value.text == "hi"


@pytest.mark.parametrize("keys", [("", ""), ("pk", ""), ("", "sk")])
def test_no_keys_no_wrapper(monkeypatch, keys):
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_api_key", "test")
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    monkeypatch.setattr(settings, "langfuse_public_key", keys[0])
    monkeypatch.setattr(settings, "langfuse_secret_key", keys[1])
    assert not isinstance(factory.make_llm(), TracedLLM)


def test_both_keys_turn_tracing_on(monkeypatch):
    settings = get_settings()
    for name in ("llm_api_key", "langfuse_public_key", "langfuse_secret_key"):
        monkeypatch.setattr(settings, name, "test")
    monkeypatch.setattr(factory, "tracer", Client)
    assert isinstance(factory.make_llm(), TracedLLM)
