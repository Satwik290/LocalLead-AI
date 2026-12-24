from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.database import workspace_session
from app.integrations.llm import budget
from app.integrations.llm.base import (
    BudgetReached,
    InvalidOutput,
    LeadTokenLimit,
    QuotaExhausted,
    RateLimited,
)
from app.integrations.llm.fake import FakeLLM
from app.models import AiCall, Execution
from tests.conftest import make_run


class Answer(BaseModel):
    text: str


GOOD = Answer(text="ok")


@pytest.fixture
def ids(ws_a):
    return make_run(ws_a)


def context(ids, answers, sleeps=None):
    llm = FakeLLM({"Answer": list(answers)})
    return budget.RunContext(
        ids.workspace_id,
        ids.execution_id,
        ids.job_id,
        llm,
        sleep=(sleeps if sleeps is not None else []).append,
    )


def run(ctx, step_key="step", prompt="p"):
    return budget.run_ai(
        ctx, step_key=step_key, prompt_version="1", system="s", prompt=prompt, schema=Answer
    )


def calls(ids):
    with workspace_session(ids.workspace_id) as s:
        return list(s.scalars(select(AiCall).order_by(AiCall.created_at)))


def execution(ids):
    with workspace_session(ids.workspace_id) as s:
        return s.get(Execution, ids.execution_id)


def test_answer_cost_is_recorded(ids):
    assert run(context(ids, [GOOD])) == GOOD
    (call,) = calls(ids)
    assert call.status == "ok" and call.input_tokens > 0 and call.cost > 0
    assert call.model == "fake" and call.answer == {"text": "ok"}
    e = execution(ids)
    assert e.spent_usd == call.cost and e.reserved_usd == 0


def test_invalid_output_is_retried_with_the_error(ids):
    ctx = context(ids, [InvalidOutput("field text is missing"), GOOD])
    assert run(ctx) == GOOD
    assert "field text is missing" in ctx.llm.prompts[1] and len(calls(ids)) == 2


def test_invalid_output_retries_twice_then_fails(ids):
    bad = InvalidOutput("bad")
    with pytest.raises(InvalidOutput):
        run(context(ids, [bad, bad, bad, GOOD]))
    assert [c.status for c in calls(ids)] == ["invalid"] * 3


def test_parallel_reservations_cannot_overshoot(ws_a):
    ids = make_run(ws_a, budget="0.10")

    def reserve(n):
        try:
            budget.reserve(context(ids, []), f"s{n}", "1", Decimal("0.06"))
            return "ok"
        except BudgetReached:
            return "BudgetReached"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(reserve, range(2))) == ["BudgetReached", "ok"]
    assert execution(ids).reserved_usd == Decimal("0.06")


def test_no_call_is_made_beyond_the_budget(ws_a):
    ids = make_run(ws_a, budget="0.00")
    ctx = context(ids, [GOOD])
    with pytest.raises(BudgetReached):
        run(ctx)
    assert ctx.llm.prompts == []


def test_saved_answer_is_reused_after_a_restart(ids):
    run(context(ids, [GOOD]), step_key="qualify")
    assert run(context(ids, []), step_key="qualify") == GOOD
    assert len(calls(ids)) == 1


def test_abandoned_reservation_is_charged_in_full(ids):
    ctx = context(ids, [])
    budget.reserve(ctx, "lost", "1", Decimal("0.05"))
    budget.release_abandoned(ctx)
    e = execution(ids)
    assert (e.spent_usd, e.reserved_usd) == (Decimal("0.05"), 0)
    budget.release_abandoned(ctx)
    assert execution(ids).spent_usd == Decimal("0.05")


def test_rate_limit_waits_then_succeeds(ids):
    sleeps = []
    ctx = context(ids, [RateLimited(7), RateLimited(9), GOOD], sleeps)
    assert run(ctx) == GOOD and sleeps == [7, 9]
    assert execution(ids).reserved_usd == 0


def test_rate_limit_gives_up(ids):
    with pytest.raises(RateLimited):
        run(context(ids, [RateLimited(1)] * 4))
    with workspace_session(ids.workspace_id) as s:
        assert s.scalar(select(func.count()).select_from(AiCall)) == 3


def test_quota_exhausted_passes_through_without_cost(ids):
    with pytest.raises(QuotaExhausted):
        run(context(ids, [QuotaExhausted()]))
    e = execution(ids)
    assert (e.spent_usd, e.reserved_usd) == (0, 0)


def test_lead_token_limit(ids):
    ctx = context(ids, [GOOD, GOOD])
    ctx.max_lead_tokens = 1
    run(ctx, step_key="a")
    with pytest.raises(LeadTokenLimit):
        run(ctx, step_key="b")
