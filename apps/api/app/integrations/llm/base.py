from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel


class InvalidOutput(Exception):
    def __init__(self, message: str, input_tokens: int = 0, output_tokens: int = 0):
        super().__init__(message)
        self.input_tokens, self.output_tokens = input_tokens, output_tokens


class RateLimited(Exception):
    def __init__(self, retry_after: float = 30):
        super().__init__(f"rate limited; retry after {retry_after}s")
        self.retry_after = retry_after


class QuotaExhausted(Exception):
    """The daily quota is used up."""


class BudgetReached(Exception):
    """The campaign's spending limit would be passed."""


class LeadTokenLimit(Exception):
    """This lead has used its share of tokens."""


@dataclass(frozen=True)
class LLMResponse[T: BaseModel]:
    value: T
    input_tokens: int
    output_tokens: int
    model: str


class LLM(Protocol):
    def generate[T: BaseModel](
        self, *, system: str, prompt: str, schema: type[T], max_output_tokens: int
    ) -> LLMResponse[T]: ...
