"""Google Gemini through the google-genai library. Errors never carry request details."""

import re
import time

import httpx
import httpx2
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from app.integrations.llm.base import InvalidOutput, LLMResponse, QuotaExhausted, RateLimited

TIMEOUT_MS = 60_000


class GeminiLLM:
    def __init__(
        self,
        api_key: str,
        model: str,
        min_interval_seconds: float,
        client=None,
        sleep=time.sleep,
        clock=time.monotonic,
    ):
        self.model = model
        self.interval = min_interval_seconds
        self._sleep, self._clock = sleep, clock
        self._last: float | None = None
        # One attempt only: retries, waiting and their cost belong to run_ai.
        self.client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )

    def generate(
        self, *, system: str, prompt: str, schema: type[BaseModel], max_output_tokens: int
    ) -> LLMResponse:
        if self._last is not None:
            wait = self.interval - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    response_mime_type="application/json",
                    response_json_schema=schema.model_json_schema(),
                    max_output_tokens=max_output_tokens,
                    # Thinking is billed as output; keep it from eating the answer.
                    thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
                ),
            )
        except errors.APIError as e:
            raise _translate(e) from None
        except (httpx.HTTPError, httpx2.HTTPError):  # the library uses either
            raise RateLimited(10) from None

        usage = response.usage_metadata
        read = (usage and usage.prompt_token_count) or 0
        written = ((usage and usage.candidates_token_count) or 0) + (
            (usage and usage.thoughts_token_count) or 0
        )
        if not response.text:
            raise InvalidOutput("the answer was empty or blocked", read, written)
        try:
            value = schema.model_validate_json(response.text)
        except ValidationError as e:
            problems = "; ".join(
                f"{'.'.join(map(str, x['loc'])) or 'answer'}: {x['msg']}" for x in e.errors()[:5]
            )
            raise InvalidOutput(problems, read, written) from None
        return LLMResponse(value, read, written, self.model)


def _translate(e: errors.APIError) -> Exception:
    body = e.details.get("error", e.details) if isinstance(e.details, dict) else {}
    details = body.get("details") or []
    if e.code == 429:
        quotas = [v.get("quotaId", "") for d in details for v in d.get("violations", [])]
        if any("PerDay" in q for q in quotas):
            return QuotaExhausted()
        for d in details:
            found = re.fullmatch(r"(\d+(?:\.\d+)?)s", str(d.get("retryDelay", "")))
            if found:
                return RateLimited(float(found.group(1)))
        return RateLimited()
    if e.code >= 500:
        return RateLimited(10)
    return RuntimeError(f"AI provider error {e.code} {e.status}")
