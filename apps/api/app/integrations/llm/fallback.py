"""Ask a second provider when the first one refuses."""

import logging

from app.integrations.llm.base import LLM, InvalidOutput, QuotaExhausted, RateLimited

log = logging.getLogger(__name__)


class FallbackLLM:
    def __init__(self, first: LLM, backup: LLM):
        self.first, self.backup = first, backup

    def generate(self, **request):
        try:
            return self.first.generate(**request)
        except (RateLimited, QuotaExhausted) as refusal:
            try:
                return self.backup.generate(**request)
            except InvalidOutput:
                raise
            except Exception as e:
                # The first refusal decides the pause, so a bad backup never fails a lead.
                log.warning("backup provider failed: %s", e)
                raise refusal from None
