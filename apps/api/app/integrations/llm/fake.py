"""A stand-in provider with saved answers, for tests and CI."""

from pydantic import BaseModel

from app.integrations.llm.base import InvalidOutput, LLMResponse


class FakeLLM:
    def __init__(self, answers: dict[str, list]):
        self.answers = {name: list(items) for name, items in answers.items()}
        self.prompts: list[str] = []

    def generate(self, *, system, prompt, schema, max_output_tokens) -> LLMResponse:
        self.prompts.append(prompt)
        queue = self.answers.get(schema.__name__)
        if not queue:
            raise AssertionError(f"FakeLLM has no answer left for {schema.__name__}")
        item = queue.pop(0)
        if callable(item) and not isinstance(item, BaseModel | Exception):
            item = item(prompt)  # a script that needs ids from the prompt
        if isinstance(item, Exception):
            raise item
        if not isinstance(item, schema):
            raise InvalidOutput(f"expected {schema.__name__}")
        return LLMResponse(item, len(system + prompt) // 4 + 1, 20, "fake")
