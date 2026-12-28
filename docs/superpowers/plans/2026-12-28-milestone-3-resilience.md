# Milestone 3: Resilience Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A run can be paused, cancelled and inspected, retries wait before trying again, and killing the worker mid-campaign loses and repeats nothing.

**Architecture:** The PostgreSQL queue, leases and LangGraph checkpoints from milestone 1 stay. A retry delay is a column that `claim_job` respects. Pause and cancel change the run's status, and the graph checks it before each node. Run events get a unique key so a replayed step records nothing twice.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, LangGraph, PostgreSQL 18, Next.js, pytest, Playwright. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-24-locallead-ai-design.md` (sections 5.1, 5.2, 7.7, 8, 11)

## Global Constraints

- "Pause and cancel take effect between steps. Steps are safe to repeat."
- Run history shows "steps, retries, errors, time, tokens and cost. Never private model reasoning." `ai_calls.answer` and evidence claim text are never returned by history.
- "Recovery after killing the worker mid-run: no lost or repeated results."
- Automated tests use the fake AI provider and fixture websites: no real AI calls, no real websites.
- Free only. No new dependencies, no Redis.
- Every query filters by workspace; another workspace gets 404.
- Do not push or open a pull request without the owner's yes.

## Setup

Start Docker Desktop, then from the repo root:

```
git switch -c milestone-3 openrouter-fallback
docker compose up -d postgres
cd apps/api
.venv\Scripts\python -m pytest -q     # must pass before any change
```

All pytest and ruff commands below run from `apps/api` with `.venv\Scripts\python -m ...`.

## Review Focus

1. A quota or budget error arrives after the user cancelled: the run stays Cancelled (Task 3).
2. Cancel while the worker is dead: no job stays Running for ever (Task 3).
3. Pause then Resume while the lead is still inside a step: it finishes once (Task 3).
4. Start again after Cancel: a new run with only the leads that have no score (Task 3).
5. Cancel pressed twice, or on another workspace's campaign: 409 and 404, never 500 (Task 3).

---

### Task 1: Retries wait before trying again

**Files:**
- Create: `apps/api/migrations/versions/0003_resilience.py`
- Modify: `apps/api/app/models.py` (`Job`, `RunEvent`), `apps/api/app/workers/worker.py`, `apps/api/tests/conftest.py`
- Test: `apps/api/tests/test_worker.py`

**Interfaces:**
- Produces: `Job.run_after: Mapped[datetime | None]`; `RunEvent.key: Mapped[str | None]` with `UniqueConstraint("execution_id", "key")`; `worker.RETRY_SECONDS = (10, 60)` (wait after attempt 1, after attempt 2).

- [ ] **Step 1: Write the failing test.** Add to `conftest.py` so existing tests do not wait:

```python
@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch):
    from app.workers import worker

    monkeypatch.setattr(worker, "RETRY_SECONDS", (0, 0), raising=False)
```

Add to `test_worker.py` (`from app.workers import worker`):

```python
def test_a_failed_lead_waits_before_the_next_try(logged_in, monkeypatch):
    monkeypatch.setattr(worker, "RETRY_SECONDS", (60, 60))
    ids = queued(logged_in.workspace_id)
    drain(ScoringLLM(failing="Hotel AAAAAA"))
    with workspace_session(ids.workspace_id) as s:
        job = s.get(Job, ids.job_id)
        assert (job.status, job.attempts) == ("QUEUED", 1)
    assert claim_job("w2") is None
    with workspace_session(ids.workspace_id) as s:
        s.execute(text("update jobs set run_after = now() - interval '1 second'"))
    assert claim_job("w2").id == ids.job_id
```

- [ ] **Step 2:** Run `pytest tests/test_worker.py -q`. Expected: the new test FAILS (attempts is 3, job FAILED).
- [ ] **Step 3: Implement.** Migration `0003` (`down_revision = "0002"`): add `jobs.run_after timestamptz null`, `run_events.key text null`, the unique constraint `uq_run_events_execution_id_key`, and `CREATE OR REPLACE FUNCTION claim_job` identical to `0002` plus `AND (j.run_after IS NULL OR j.run_after <= now())` in the inner `WHERE`. `downgrade` restores the `0002` body and drops both columns. In `process`, when re-queuing after an exception, set `job.run_after` to now + `RETRY_SECONDS[claim.attempts - 1]` seconds.
- [ ] **Step 4:** Run `pytest -q`. Expected: all pass, including the migration check.
- [ ] **Step 5:** `git commit -am "feat: wait before retrying a failed lead"` (add the new migration file first).

### Task 2: A replayed step records nothing twice, proven by crashes

**Files:**
- Modify: `apps/api/app/workers/events.py`, `apps/api/app/workflows/lead_workflow.py`, `apps/api/app/workers/worker.py`
- Create: `apps/api/tests/test_recovery.py`, `apps/api/tests/crash_worker.py`

**Interfaces:**
- Consumes: `RunEvent.key` (Task 1).
- Produces: `emit(session, workspace_id, execution_id, lead_id, kind: str, *, key: str | None = None, **data) -> None`, inserting with `on_conflict_do_nothing(index_elements=["execution_id", "key"])`.
- Keys: `{lead_id}:started`, `{lead_id}:page:{step}`, `{lead_id}:rejected:{step}:{index}`, `{lead_id}:scored`, `{lead_id}:failed`, `{lead_id}:retry:{attempts}`. Run-level events keep `key=None`.
- A new event `lead_retry` (data: `name`, `error` = exception type name) is emitted when `process` re-queues a failed job.

- [ ] **Step 1: Write the failing tests** in `test_recovery.py`:

```python
class Crash(BaseException):
    """The process dies: nothing may catch it."""


@pytest.mark.parametrize("node", ["start", "decide", "act", "qualify", "score"])
def test_a_crash_after_any_step_loses_and_repeats_nothing(logged_in, node):
    ids = queued(logged_in.workspace_id, leads=2, website="hotel-example.in")

    def die(name):
        if name == node:
            raise Crash

    deps = Deps(llm=DemoLLM(), fetcher=FixtureFetcher(SITES), after_node=die)
    with pytest.raises(Crash):
        run_once(deps, "w1")
    expire_leases(ids.workspace_id)
    drain(DemoLLM())
    assert_each_lead_once(logged_in, ids)


def test_killing_the_worker_process_loses_and_repeats_nothing(logged_in):
    ids = queued(logged_in.workspace_id, leads=3, website="hotel-example.in")
    worker = subprocess.Popen([sys.executable, "-m", "tests.crash_worker"], cwd=API_DIR)
    try:
        wait_for_events(ids, "lead_scored", 1, timeout=60)
    finally:
        worker.kill()
        worker.wait()
    expire_leases(ids.workspace_id)
    drain(DemoLLM())
    assert_each_lead_once(logged_in, ids)
```

`assert_each_lead_once` asserts: run `COMPLETED` with done 3 or 2 (= `ids.lead_ids`), one `LeadScore` per lead, one `lead_started` and one `lead_scored` event per lead, no `(job_id, step_key)` with two `ok` rows in `ai_calls`, `reserved_usd == 0`. `add_lead` merges identical websites, so give each lead its own name and, if `make_run` merges them, add an optional `websites: list[str]` argument to it using the four fixture sites. Import `DemoLLM` from `app.integrations.llm.demo`.

`crash_worker.py`: sleeps 0.3s inside a `DemoLLM` subclass before each answer, then loops `run_once(deps, "doomed")` until it returns False. It inherits the `_test` database URLs from the environment and must assert that they end with `_test`.

- [ ] **Step 2:** Run `pytest tests/test_recovery.py -q`. Expected: FAIL on repeated `lead_started` or `lead_scored` events. If `DemoLLM` cannot score these leads, fix the test's setup, not `DemoLLM`.
- [ ] **Step 3: Implement** the keyed `emit` and the `lead_retry` event, and pass the keys above at every call site.
- [ ] **Step 4:** Run `pytest -q`. Expected: all pass. A failure here other than duplicate events is a real recovery bug: fix it in the workflow and keep the test.
- [ ] **Step 5:** `git commit -m "test: prove a killed worker loses and repeats nothing"`

### Task 3: Pause and cancel

**Files:**
- Modify: `apps/api/app/modules/runs.py`, `apps/api/app/workflows/lead_workflow.py`, `apps/api/app/workers/worker.py`, `apps/api/app/api/v1/executions.py`
- Test: `apps/api/tests/test_worker.py`

**Interfaces:**
- Produces in `runs.py`: `pause_by_user(session, campaign) -> Execution` (run must be QUEUED or RUNNING, else `NothingToDo("There is no running research to pause")`; reason `"Paused by you"`); `cancel(session, campaign) -> Execution` (run in `ACTIVE`, else `NothingToDo("There is no run to cancel")`).
- Produces in `lead_workflow.py`: `class Stopped(Exception)`; `Deps.should_stop: Callable[[], bool] = lambda: False`, checked in `_node` before the node function runs.
- Produces API: `POST /campaigns/{id}/pause`, `POST /campaigns/{id}/cancel` returning `ExecutionOut`; `ExecutionOut.cancelled: int`. Event `run_cancelled`.

Rules:
- `cancel` locks the run, sets `CANCELLED` and `completed_at`, clears `pause_reason`, and marks every `QUEUED` and `RUNNING` job `CANCELLED` with its lease cleared.
- `process` gives each job `dataclasses.replace(deps, should_stop=...)`, true when the run is neither `QUEUED` nor `RUNNING`.
- On `Stopped`: if the run is `PAUSED`, re-queue the job without using up an attempt; if `CANCELLED`, leave it.
- `runs.pause` (quota and budget) changes nothing about the run unless it is `QUEUED` or `RUNNING`, and never re-queues a `CANCELLED` job. The exception path in `process` follows the same rule.
- `close_job` on a `CANCELLED` run records the job's result and leaves the run alone.

- [ ] **Step 1: Write the failing tests:**

```python
def during(client, ids, action, llm=None, at="decide"):
    """Press a button while the first lead is inside a step."""
    pressed = []

    def press(node):
        if node == at and not pressed:
            pressed.append(post_run(client, ids, action).status_code)

    deps = Deps(llm=llm or ScoringLLM(), fetcher=FixtureFetcher(SITES), after_node=press)
    run_once(deps, "w1")
    assert pressed == [200]
```

with `queued(..., website="hotel-example.in")` and `DemoLLM` where a `decide` node is needed, and these tests:
  - `test_pause_stops_between_steps_and_resume_finishes`: after `during(..., "pause")` the run is `PAUSED`, the job `QUEUED` with `attempts == 0`, no `LeadScore`; `resume` then drain gives `COMPLETED` with one score.
  - `test_resume_before_the_step_ends_runs_the_lead_once`: press `pause` then `resume` in the same hook; the lead finishes, one score.
  - `test_cancel_stops_the_run`: run `CANCELLED`, `done == 0`, `cancelled == 2`, no score, `claim_job` returns `None`.
  - `test_cancel_with_a_dead_worker_leaves_nothing_running`: `claim_job("dead")`, cancel, no job has status `RUNNING`.
  - `test_a_late_quota_error_does_not_revive_a_cancelled_run`: cancel inside the hook with an LLM that raises `QuotaExhausted` on its next call; status stays `CANCELLED`.
  - `test_start_after_cancel_takes_only_unscored_leads`: finish one of two, cancel, `execute` returns 201 with `total == 1`.
  - `test_pause_and_cancel_need_a_run`: cancel twice gives 200 then 409; pause with no run gives 409; another user gets 404 for both (extend `test_events_of_other_workspace_are_not_found`).

- [ ] **Step 2:** Run `pytest tests/test_worker.py -q`. Expected: new tests FAIL with 404 on `/pause` and `/cancel`.
- [ ] **Step 3: Implement** the signatures and rules above. Add `# ponytail: a call in flight from a dead worker on a cancelled run is not charged` beside `cancel`.
- [ ] **Step 4:** Run `pytest -q` and `ruff check . && ruff format --check .`. Expected: all pass.
- [ ] **Step 5:** `git commit -m "feat: pause and cancel a run"`

### Task 4: Run history and the buttons

**Files:**
- Modify: `apps/api/app/api/v1/executions.py`, `apps/web/components/run-progress.tsx`, `apps/web/openapi.json`, `apps/web/lib/api-types.ts`, `README.md`
- Create: `apps/web/app/(app)/runs/[id]/page.tsx`, `apps/web/e2e/resilience.spec.ts`
- Test: `apps/api/tests/test_results_api.py`

**Interfaces:**
- Consumes: `ExecutionOut`, event keys and `lead_retry` (Tasks 2 and 3).
- Produces: `GET /executions/{id}/history -> list[LeadRunOut]`, one per job in queue order:
  `lead_id, name, status, attempts: int, error: str | None, input_tokens: int, output_tokens: int, cost_usd: Decimal, ai_seconds: float, ai_failures: int, steps: list[StepOut]`;
  `StepOut = {type: str, at: datetime, detail: str | None}`. `detail` is the url for `page_read`, the reason for `evidence_rejected`, the error for `lead_retry` and `lead_failed`, the score and status for `lead_scored`, otherwise null. `ai_failures` counts `ai_calls` with status `invalid` or `failed`.

- [ ] **Step 1: Write the failing API test:** after a drain with `ScoringLLM(failing="Hotel BBBBBB")` on 2 leads: two entries; the first is `DONE` with tokens > 0, `cost_usd` > 0 and a `lead_scored` step; the second is `FAILED` with `attempts == 3`, `error == "RuntimeError"` and two `lead_retry` steps. Assert the response text contains neither `"answer"` nor `"claim"`. Another user gets 404.
- [ ] **Step 2:** Run `pytest tests/test_results_api.py -q`. Expected: FAIL with 404.
- [ ] **Step 3: Implement** the endpoint with one grouped `ai_calls` query and one `run_events` query, not one per lead. Run it to green.
- [ ] **Step 4: Write the failing browser test** `resilience.spec.ts`: create two leads, press **Start research**, wait for "2 of 2 done", follow **Run history**, expect both business names, "Lead scored" and "tokens". The demo AI is too fast to press Pause reliably, so Pause and Cancel are proven by the API tests; here assert only that both buttons are absent once the run has completed.
- [ ] **Step 5: Export types and build the screens.** From `apps/api`:
  `.venv\Scripts\python -c "import json,pathlib; from app.main import create_app; pathlib.Path('../web/openapi.json').write_text(json.dumps(create_app().openapi(), indent=2)+'\n')"`, check the diff is only additions, then `npm run types` in `apps/web`.
  `RunProgress`: **Pause** and **Cancel** while queued or running, **Cancel** beside Resume while paused, Cancel asks `window.confirm("Cancel this run? Leads not yet researched stay unscored.")`; add `run_cancelled` and `lead_retry` to `EVENTS`; show `N cancelled` when above 0; list the campaign's runs, each linking to `/runs/{id}` as **Run history**. The history page: one block per lead with status, attempts, error, tokens, cost, AI time and its steps; readable at 375px wide.
- [ ] **Step 6:** In `apps/web` run `npm run lint`, `npx next typegen`, `npx tsc --noEmit`, `npm run test:e2e`. Expected: all pass.
- [ ] **Step 7:** README: remove "No cancel button, run history screen" from Known limits (keep the rest of that line), and add one line under "How it is built": a killed worker's lead resumes from its last step after its 2-minute lease.
- [ ] **Step 8:** `git commit -m "feat: run history, pause and cancel on screen"`
