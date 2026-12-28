"""Milestone 3: a worker that dies part way loses nothing and repeats nothing."""

import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.database import workspace_session
from app.integrations.llm.demo import DemoLLM
from app.models import AiCall, Execution, LeadScore, RunEvent
from app.modules.research.fetcher import FixtureFetcher
from app.workers.worker import run_once
from app.workflows.lead_workflow import Deps
from tests.test_worker import drain, expire_leases, queued
from tests.test_workflow import SITES

API_DIR = Path(__file__).parents[1]
WEBSITES = ["hotel-example.in", "endless-example.in", "injection-example.in"]


class Crash(BaseException):
    """The process dies: nothing may catch it."""


def events_of(ids, kind):
    with workspace_session(ids.workspace_id) as s:
        query = select(RunEvent.lead_id).where(
            RunEvent.execution_id == ids.execution_id, RunEvent.type == kind
        )
        return Counter(s.scalars(query))


def assert_each_lead_once(ids):
    once = Counter(ids.lead_ids)
    with workspace_session(ids.workspace_id) as s:
        run = s.get(Execution, ids.execution_id)
        assert (run.status, run.reserved_usd) == ("COMPLETED", 0)
        assert Counter(s.scalars(select(LeadScore.lead_id))) == once
        ok = select(AiCall.job_id, AiCall.step_key).where(AiCall.status == "ok")
        assert max(Counter(s.execute(ok).all()).values()) == 1
    assert events_of(ids, "lead_started") == once
    assert events_of(ids, "lead_scored") == once
    assert max(events_of(ids, "page_read").values()) <= 1  # only the hotel has a second page


@pytest.mark.parametrize("node", ["start", "decide", "act", "qualify", "score"])
def test_a_crash_after_any_step_loses_and_repeats_nothing(ws_a, node):
    ids = queued(ws_a, leads=2, websites=WEBSITES)

    def die(name):
        if name == node:
            raise Crash

    deps = Deps(llm=DemoLLM(), fetcher=FixtureFetcher(SITES), after_node=die)
    with pytest.raises(Crash):
        run_once(deps, "w1")
    expire_leases(ws_a)
    drain(DemoLLM())
    assert_each_lead_once(ids)


def test_killing_the_worker_process_loses_and_repeats_nothing(ws_a):
    ids = queued(ws_a, leads=3, websites=WEBSITES)
    doomed = subprocess.Popen([sys.executable, "-m", "tests.crash_worker"], cwd=API_DIR)
    try:
        deadline = time.monotonic() + 90
        while not events_of(ids, "lead_scored"):
            assert doomed.poll() is None and time.monotonic() < deadline, "no lead was scored"
            time.sleep(0.2)
    finally:
        doomed.kill()
        doomed.wait()
    time.sleep(3)  # long enough for a survivor to show itself
    assert sum(events_of(ids, "lead_scored").values()) < 3, "the worker was not killed mid-run"
    expire_leases(ws_a)
    drain(DemoLLM())
    assert_each_lead_once(ids)
