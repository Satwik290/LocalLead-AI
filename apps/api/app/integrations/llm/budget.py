"""The only route to the AI provider: spending limit, retries, saved answers, records."""

import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.database import workspace_session
from app.integrations.llm.base import (
    LLM,
    BudgetReached,
    InvalidOutput,
    LeadTokenLimit,
    RateLimited,
)
from app.models import AiCall, Execution

MAX_OUTPUT_TOKENS = 4000
MAX_LEAD_TOKENS = 60_000
INVALID_ATTEMPTS = 3  # the first answer and two retries
RATE_ATTEMPTS = 3


@dataclass
class RunContext:
    workspace_id: uuid.UUID
    execution_id: uuid.UUID
    job_id: uuid.UUID
    llm: LLM
    sleep: Callable[[float], None] = time.sleep
    max_lead_tokens: int = MAX_LEAD_TOKENS


def cost_of(input_tokens: int, output_tokens: int) -> Decimal:
    s = get_settings()
    total = input_tokens * s.llm_input_usd_per_mtok + output_tokens * s.llm_output_usd_per_mtok
    return (Decimal(total) / 1_000_000).quantize(Decimal("0.000001"))


def reserve(ctx: RunContext, step_key: str, prompt_version: str, max_cost: Decimal) -> uuid.UUID:
    """Set aside the largest this call could cost, or refuse. Atomic across workers."""
    with workspace_session(ctx.workspace_id) as s:
        room = s.execute(
            update(Execution)
            .where(
                Execution.id == ctx.execution_id,
                Execution.spent_usd + Execution.reserved_usd + max_cost <= Execution.budget_usd,
            )
            .values(reserved_usd=Execution.reserved_usd + max_cost)
        )
        if room.rowcount == 0:
            raise BudgetReached()
        call = AiCall(
            workspace_id=ctx.workspace_id,
            execution_id=ctx.execution_id,
            job_id=ctx.job_id,
            step_key=step_key,
            prompt_version=prompt_version,
            status="reserved",
            max_cost=max_cost,
        )
        s.add(call)
        s.flush()
        return call.id


def _settle(ctx: RunContext, call_id: uuid.UUID, status: str, cost: Decimal, **record) -> None:
    with workspace_session(ctx.workspace_id) as s:
        call = s.get(AiCall, call_id, with_for_update=True)
        if call.status != "reserved":
            return
        call.status, call.cost = status, cost
        for name, value in record.items():
            setattr(call, name, value)
        s.execute(
            update(Execution)
            .where(Execution.id == ctx.execution_id)
            .values(
                reserved_usd=Execution.reserved_usd - call.max_cost,
                spent_usd=Execution.spent_usd + cost,
            )
        )


def release_abandoned(ctx: RunContext) -> None:
    """A worker died mid-call: assume the call was made and charge its largest cost.

    Only the worker holding this job's lease calls this, so nothing of ours is in flight.
    """
    with workspace_session(ctx.workspace_id) as s:
        lost = s.execute(
            select(AiCall.id, AiCall.max_cost).where(
                AiCall.job_id == ctx.job_id, AiCall.status == "reserved"
            )
        ).all()
    for call_id, max_cost in lost:
        _settle(ctx, call_id, "failed", max_cost)


def run_ai[T: BaseModel](
    ctx: RunContext,
    *,
    step_key: str,
    prompt_version: str,
    system: str,
    prompt: str,
    schema: type[T],
) -> T:
    with workspace_session(ctx.workspace_id) as s:
        saved = s.scalars(
            select(AiCall.answer).where(
                AiCall.job_id == ctx.job_id, AiCall.step_key == step_key, AiCall.status == "ok"
            )
        ).first()
        used = s.scalar(
            select(func.coalesce(func.sum(AiCall.input_tokens + AiCall.output_tokens), 0)).where(
                AiCall.job_id == ctx.job_id
            )
        )
    if saved is not None:
        return schema.model_validate(saved)
    if used >= ctx.max_lead_tokens:
        raise LeadTokenLimit()

    invalid = limited = 0
    asked = prompt
    while True:
        # Upper bound: no tokenizer averages under two characters a token on this text.
        size = len(system) + len(asked) + len(json.dumps(schema.model_json_schema()))
        call_id = reserve(ctx, step_key, prompt_version, cost_of(size // 2, MAX_OUTPUT_TOKENS))
        started = time.monotonic()
        try:
            response = ctx.llm.generate(
                system=system, prompt=asked, schema=schema, max_output_tokens=MAX_OUTPUT_TOKENS
            )
        except InvalidOutput as e:
            _settle(
                ctx, call_id, "invalid", cost_of(e.input_tokens, e.output_tokens),
                input_tokens=e.input_tokens, output_tokens=e.output_tokens,
            )  # fmt: skip
            invalid += 1
            if invalid >= INVALID_ATTEMPTS:
                raise
            asked = f"{prompt}\n\nYour previous answer was not accepted: {e}. Answer again."
        except RateLimited as e:
            _settle(ctx, call_id, "failed", Decimal(0))
            limited += 1
            if limited >= RATE_ATTEMPTS:
                raise
            ctx.sleep(e.retry_after)
        except Exception:
            _settle(ctx, call_id, "failed", Decimal(0))
            raise
        else:
            _settle(
                ctx, call_id, "ok", cost_of(response.input_tokens, response.output_tokens),
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                model=response.model,
                latency_ms=int((time.monotonic() - started) * 1000),
                answer=response.value.model_dump(mode="json"),
            )  # fmt: skip
            return response.value
