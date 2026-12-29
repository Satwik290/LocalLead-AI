"""Record each AI call in Langfuse. Tracing never decides whether a call succeeds."""

import logging
from contextlib import contextmanager

from app.integrations.llm.base import LLM

log = logging.getLogger(__name__)


@contextmanager
def _safely():
    try:
        yield
    except Exception as e:
        log.warning("tracing failed: %s", type(e).__name__)


class TracedLLM:
    def __init__(self, inner: LLM, client):
        self.inner, self.client = inner, client

    def generate(self, **request):
        seen = None
        with _safely():
            seen = self.client.start_observation(
                name=request["schema"].__name__,
                as_type="generation",
                input={"system": request["system"], "prompt": request["prompt"]},
            )
        try:
            response = self.inner.generate(**request)
        except Exception as e:
            with _safely():
                seen and seen.update(level="ERROR", status_message=type(e).__name__)
            raise
        else:
            with _safely():
                seen and seen.update(
                    output=response.value.model_dump(mode="json"),
                    model=response.model,
                    usage_details={
                        "input": response.input_tokens,
                        "output": response.output_tokens,
                    },
                )
            return response
        finally:
            with _safely():
                seen and seen.end()
