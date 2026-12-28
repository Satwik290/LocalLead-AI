import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.core.database import worker_engine, workspace_session
from app.integrations.llm.base import LLMResponse, QuotaExhausted
from app.integrations.llm.demo import DemoLLM
from app.models import Execution, Job, LeadScore
from app.modules.research.fetcher import FixtureFetcher
from app.workers import worker
from app.workers.worker import claim_job, run_once
from app.workflows.lead_workflow import Deps
from tests.conftest import ORIGIN, make_run, register
from tests.test_workflow import SITES, rubric


class ScoringLLM:
    """Scores any lead; can fail for one business, or raise given errors first."""

    def __init__(self, failing=None, errors=()):
        self.failing, self.errors = failing, list(errors)

    def generate(self, *, system, prompt, schema, max_output_tokens):
        if self.errors:
            raise self.errors.pop(0)
        if self.failing and self.failing in prompt:
            raise RuntimeError("provider broke")
        return LLMResponse(rubric(prompt), 100, 20, "fake")


def drain(llm, limit=50):
    deps = Deps(llm=llm, fetcher=FixtureFetcher(SITES))
    for _ in range(limit):
        if not run_once(deps, "w1"):
            return
    raise AssertionError("the queue never emptied")


def post_run(client, ids, action="execute"):
    return client.post(f"/api/v1/campaigns/{ids.campaign_id}/{action}")


def queued(ws, **kw):
    ids = make_run(ws, **kw)
    with workspace_session(ws) as s:
        s.get(Execution, ids.execution_id).status = "QUEUED"
    return ids


def view(client, execution_id):
    return client.get(f"/api/v1/executions/{execution_id}").json()


def test_a_run_researches_every_lead(logged_in):
    ids = queued(logged_in.workspace_id, leads=3)
    drain(ScoringLLM())
    r = view(logged_in, ids.execution_id)
    assert (r["status"], r["total"], r["done"], r["failed"]) == ("COMPLETED", 3, 3, 0)
    assert float(r["spent_usd"]) > 0 and r["completed_at"]


def test_double_start_makes_one_run(logged_in, campaign):
    body = {"campaign_id": campaign["id"], "name": "Hotel", "city": "Puri"}
    logged_in.post("/api/v1/leads", json=body)
    url = f"/api/v1/campaigns/{campaign['id']}/execute"
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: logged_in.post(url), range(2))
    assert a.status_code < 300 and b.status_code < 300, (a.text, b.text)
    assert a.json()["id"] == b.json()["id"]
    with workspace_session(logged_in.workspace_id) as s:
        assert s.scalar(select(func.count()).select_from(Execution)) == 1
        assert s.scalar(select(func.count()).select_from(Job)) == 1


def test_start_needs_leads_and_skips_researched_ones(logged_in, campaign):
    url = f"/api/v1/campaigns/{campaign['id']}/execute"
    assert logged_in.post(url).status_code == 409
    body = {"campaign_id": campaign["id"], "name": "Hotel", "city": "Puri"}
    logged_in.post("/api/v1/leads", json=body)
    assert logged_in.post(url).status_code == 201
    drain(ScoringLLM())
    assert logged_in.post(url).status_code == 409
    logged_in.post("/api/v1/leads", json=body | {"name": "Another Lodge"})
    assert logged_in.post(url).json()["total"] == 1


def test_two_workers_never_share_a_job(ws_a):
    queued(ws_a, leads=10)

    def take(worker):
        return [job.id for job in iter(lambda: claim_job(worker), None)]

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(take, ["w1", "w2"])
    assert len(a) + len(b) == 10 and not set(a) & set(b)


def expire_leases(ws):
    with workspace_session(ws) as s:
        s.execute(text("update jobs set lease_expires_at = now() - interval '1 second'"))


def test_expired_lease_is_claimed_again(ws_a):
    queued(ws_a)
    first = claim_job("w1")
    assert claim_job("w2") is None
    expire_leases(ws_a)
    assert claim_job("w2").id == first.id


def test_a_job_that_keeps_killing_workers_is_given_up(logged_in):
    ids = queued(logged_in.workspace_id)
    for _ in range(3):
        claim_job("dead")
        expire_leases(ids.workspace_id)
    drain(ScoringLLM())
    r = view(logged_in, ids.execution_id)
    assert (r["status"], r["failed"]) == ("FAILED", 1)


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


def test_one_bad_lead_does_not_stop_the_run(logged_in):
    ids = queued(logged_in.workspace_id, leads=3)
    drain(ScoringLLM(failing="Hotel BBBBBB"))
    r = view(logged_in, ids.execution_id)
    assert (r["status"], r["done"], r["failed"]) == ("COMPLETED", 2, 1)


def test_quota_pauses_and_resumes(logged_in):
    ids = queued(logged_in.workspace_id, leads=2)
    llm = ScoringLLM(errors=[QuotaExhausted()])
    drain(llm)
    r = view(logged_in, ids.execution_id)
    assert r["status"] == "PAUSED" and "quota" in r["pause_reason"].lower()
    assert post_run(logged_in, ids, "resume").status_code == 200
    drain(llm)
    r = view(logged_in, ids.execution_id)
    assert (r["status"], r["done"], r["pause_reason"]) == ("COMPLETED", 2, None)


def test_budget_pauses_until_it_is_raised(logged_in):
    ids = queued(logged_in.workspace_id, budget="0.00")
    drain(ScoringLLM())
    assert view(logged_in, ids.execution_id)["status"] == "PAUSED"
    logged_in.patch(f"/api/v1/campaigns/{ids.campaign_id}", json={"budget_usd": "1.00"})
    post_run(logged_in, ids, "resume")
    drain(ScoringLLM())
    assert view(logged_in, ids.execution_id)["status"] == "COMPLETED"


def test_resume_without_a_paused_run(logged_in, campaign):
    url = f"/api/v1/campaigns/{campaign['id']}/resume"
    assert logged_in.post(url).status_code == 409


def events(client, execution_id, last=None):
    headers = {"Last-Event-ID": str(last)} if last else {}
    r = client.get(f"/api/v1/executions/{execution_id}/events", headers=headers)
    assert r.headers["content-type"].startswith("text/event-stream"), r.text
    found = []
    for block in r.text.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "data" in fields:
            found.append(
                (int(fields.get("id", 0)), fields.get("event"), json.loads(fields["data"]))
            )
    return found


def test_events_end_with_the_run_and_continue_after_reconnect(logged_in):
    ids = queued(logged_in.workspace_id, leads=3)
    drain(ScoringLLM())
    everything = events(logged_in, ids.execution_id)
    kinds = [kind for _, kind, _ in everything]
    assert kinds.count("lead_scored") == 3 and kinds[-2:] == ["run_finished", "end"]
    assert events(logged_in, ids.execution_id, last=5)[0][0] == 6


def test_events_of_other_workspace_are_not_found(logged_in):
    ids = queued(logged_in.workspace_id)
    with TestClient(logged_in.app, headers={"Origin": ORIGIN}) as other:
        register(other, email="other@example.com")
        for path in ("", "/events"):
            url = f"/api/v1/executions/{ids.execution_id}{path}"
            assert other.get(url).status_code == 404
        for action in ("pause", "cancel"):
            assert post_run(other, ids, action).status_code == 404
        assert other.get("/api/v1/executions").json() == []
        assert post_run(other, ids).status_code == 404


def test_only_the_worker_may_claim():
    role_sql = "select claim_job('x', 120)"
    from app.core.database import engine

    with pytest.raises(Exception, match="permission denied"), engine().connect() as c:
        c.execute(text(role_sql))
    with worker_engine().begin() as c:
        assert c.execute(text(role_sql)).all() == []


def with_site(ws, leads=1):
    sites = ["hotel-example.in", "endless-example.in"]
    return queued(ws, leads=leads, websites=sites[:leads])


def during(client, ids, *actions, llm=None, at="decide"):
    """Press buttons while the first lead is inside a step."""
    pressed = []

    def press(node):
        if node == at and not pressed:
            pressed.extend(post_run(client, ids, a).status_code for a in actions)

    deps = Deps(llm=llm or DemoLLM(), fetcher=FixtureFetcher(SITES), after_node=press)
    run_once(deps, "w1")
    assert pressed == [200] * len(actions)


def job_states(ids):
    with workspace_session(ids.workspace_id) as s:
        return [(j.status, j.attempts) for j in s.scalars(select(Job).order_by(Job.id))]


def scores(ids):
    with workspace_session(ids.workspace_id) as s:
        return s.scalar(select(func.count()).select_from(LeadScore))


def test_pause_stops_between_steps_and_resume_finishes(logged_in):
    ids = with_site(logged_in.workspace_id)
    during(logged_in, ids, "pause")
    r = view(logged_in, ids.execution_id)
    assert (r["status"], r["pause_reason"]) == ("PAUSED", "Paused by you")
    assert job_states(ids) == [("QUEUED", 0)] and scores(ids) == 0
    assert post_run(logged_in, ids, "resume").status_code == 200
    drain(DemoLLM())
    assert view(logged_in, ids.execution_id)["status"] == "COMPLETED" and scores(ids) == 1


def test_resume_before_the_step_ends_runs_the_lead_once(logged_in):
    ids = with_site(logged_in.workspace_id)
    during(logged_in, ids, "pause", "resume")
    assert view(logged_in, ids.execution_id)["status"] == "COMPLETED" and scores(ids) == 1


def test_cancel_stops_the_run(logged_in):
    ids = with_site(logged_in.workspace_id, leads=2)
    during(logged_in, ids, "cancel")
    r = view(logged_in, ids.execution_id)
    assert (r["status"], r["done"], r["cancelled"]) == ("CANCELLED", 0, 2)
    assert r["completed_at"] and scores(ids) == 0
    assert claim_job("w2") is None
    assert events(logged_in, ids.execution_id)[-2][1] == "run_cancelled"


def test_cancel_with_a_dead_worker_leaves_nothing_running(logged_in):
    ids = with_site(logged_in.workspace_id, leads=2)
    claim_job("dead")
    assert post_run(logged_in, ids, "cancel").status_code == 200
    assert [status for status, _ in job_states(ids)] == ["CANCELLED", "CANCELLED"]


def test_a_late_quota_error_does_not_revive_a_cancelled_run(logged_in):
    ids = with_site(logged_in.workspace_id)

    class QuotaAfterCancel(DemoLLM):
        def generate(self, **request):
            assert post_run(logged_in, ids, "cancel").status_code == 200
            raise QuotaExhausted()

    run_once(Deps(llm=QuotaAfterCancel(), fetcher=FixtureFetcher(SITES)), "w1")
    assert view(logged_in, ids.execution_id)["status"] == "CANCELLED"
    assert job_states(ids) == [("CANCELLED", 1)]


def test_start_after_cancel_takes_only_unscored_leads(logged_in):
    ids = with_site(logged_in.workspace_id, leads=2)
    run_once(Deps(llm=DemoLLM(), fetcher=FixtureFetcher(SITES)), "w1")
    assert post_run(logged_in, ids, "cancel").status_code == 200
    r = post_run(logged_in, ids)
    assert r.status_code == 201 and r.json()["total"] == 1


def test_pause_and_cancel_need_a_run(logged_in):
    ids = with_site(logged_in.workspace_id)
    assert post_run(logged_in, ids, "cancel").status_code == 200
    assert post_run(logged_in, ids, "cancel").status_code == 409
    assert post_run(logged_in, ids, "pause").status_code == 409


def overtaken(ids, then=None, finish=True):
    """w1 stalls past its lease inside a step, w2 takes the lead over, then w1 wakes up."""
    done = []

    def stall(node):
        if node != "decide" or done:
            return
        done.append(True)
        expire_leases(ids.workspace_id)
        other = Deps(llm=DemoLLM(), fetcher=FixtureFetcher(SITES))
        with ThreadPoolExecutor(1) as pool:  # its own context, as another process would have
            if finish:
                pool.submit(run_once, other, "w2").result()
            else:
                pool.submit(claim_job, "w2").result()
        if then:
            raise then

    run_once(Deps(llm=DemoLLM(), fetcher=FixtureFetcher(SITES), after_node=stall), "w1")
    assert done


@pytest.mark.parametrize("then", [None, QuotaExhausted(), RuntimeError("late")])
def test_a_stale_worker_cannot_undo_a_finished_run(logged_in, then):
    ids = with_site(logged_in.workspace_id)
    overtaken(ids, then)
    assert view(logged_in, ids.execution_id)["status"] == "COMPLETED"
    assert job_states(ids) == [("DONE", 2)]


@pytest.mark.parametrize("then", [None, QuotaExhausted(), RuntimeError("late")])
def test_a_stale_worker_leaves_the_new_owners_lease_alone(logged_in, then):
    ids = with_site(logged_in.workspace_id)
    overtaken(ids, then, finish=False)
    with workspace_session(ids.workspace_id) as s:
        job = s.get(Job, ids.job_id)
        assert (job.status, job.lease_owner) == ("RUNNING", "w2")
    assert view(logged_in, ids.execution_id)["status"] == "RUNNING"


def test_giving_up_respects_a_cancel(logged_in, monkeypatch):
    ids = with_site(logged_in.workspace_id)
    for _ in range(3):
        claim_job("dead")
        expire_leases(ids.workspace_id)
    claim = claim_job("w1")
    assert post_run(logged_in, ids, "cancel").status_code == 200
    worker.process(claim, Deps(llm=DemoLLM(), fetcher=FixtureFetcher(SITES)), "w1")
    assert job_states(ids) == [("CANCELLED", 4)]
