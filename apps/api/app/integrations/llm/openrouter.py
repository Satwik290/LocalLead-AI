"""An OpenRouter model, used as the backup. Errors never carry request details."""

import httpx
from pydantic import BaseModel, ValidationError

from app.integrations.llm.base import InvalidOutput, LLMResponse, RateLimited

URL = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT_SECONDS = 60


class OpenRouterLLM:
    def __init__(self, api_key: str, model: str, transport: httpx.BaseTransport | None = None):
        self.model = model
        self.client = httpx.Client(
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=TIMEOUT_SECONDS,
            transport=transport,
        )

    def generate(
        self, *, system: str, prompt: str, schema: type[BaseModel], max_output_tokens: int
    ) -> LLMResponse:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_output_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
            },
            # Free providers may train on this: public page text (contacts masked) and the service.
            "provider": {"data_collection": "allow", "require_parameters": True},
        }
        try:
            response = self.client.post(URL, json=body)
            data = response.json()
        except (httpx.HTTPError, ValueError):
            raise RateLimited(10) from None
        code = response.status_code
        if code == 429 or code >= 500 or (code == 200 and not data.get("choices")):
            raise RateLimited(10)
        if code != 200:
            raise RuntimeError(f"OpenRouter error {code}")

        usage = data.get("usage") or {}
        read, written = usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0
        text = data["choices"][0]["message"].get("content")
        if not text:
            raise InvalidOutput("the answer was empty or blocked", read, written)
        try:
            value = schema.model_validate_json(text)
        except ValidationError as e:
            problems = "; ".join(
                f"{'.'.join(map(str, x['loc'])) or 'answer'}: {x['msg']}" for x in e.errors()[:5]
            )
            raise InvalidOutput(problems, read, written) from None
        return LLMResponse(value, read, written, self.model)
