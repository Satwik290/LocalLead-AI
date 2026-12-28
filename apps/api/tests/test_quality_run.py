import json
import uuid
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import text

from app import quality
from app.core.database import workspace_session
from app.integrations.llm.base import QuotaExhausted
from app.integrations.llm.demo import DemoLLM
from app.modules.qualification import scoring
from app.modules.research.fetcher import FixtureFetcher
from app.workflows.lead_workflow import Deps
from tests.conftest import make_run, make_workspace

SITES = Path(__file__).parent / "fixtures" / "sites"


class OneQuotaStop(DemoLLM):
    calls = 0

    def generate(self, **kwargs):
        self.calls += 1
        if self.calls == 2:
            raise QuotaExhausted()
        return super().generate(**kwargs)


@pytest.fixture
def folder(tmp_path):
    private = tmp_path / "private"
    private.mkdir()
    (private / "businesses.csv").write_text(
        "id,name,city,category,website,type,split,source\n"
        "1,Hotel Example,Puri,hotel,https://hotel-example.in,own,tune,x\n"
        "2,Blue Door Lodge,Puri,hotel,,none,tune,x\n"
        "3,Sea View Stay,Puri,hotel,,none,final,x\n",
        encoding="utf-8",
    )
    (private / "labels.csv").write_text(
        "id,fit,opportunity,status\n1,high,high,QUALIFIED\n2,high,high,NEEDS_REVIEW\n"
        "3,nonsense,high,QUALIFIED\n",
        encoding="utf-8",
    )
    return private


def deps(llm=None):
    return Deps(llm=llm or DemoLLM(), fetcher=FixtureFetcher(SITES), sleep=lambda s: None)


def test_one_run_scores_every_business_and_saves_results(folder, tmp_path):
    out = quality.run("tune", folder, deps(), "IN", tmp_path / "totals.json")
    saved = json.loads((folder / "results-tune.json").read_text())
    assert out["scored"] == 2 and [r["id"] for r in saved] == ["1", "2"]
    assert (folder / "claims-tune.csv").read_text(encoding="utf-8-sig").startswith("claim,")


def rows_of_the_run(folder, query):
    """Read as the run's own workspace: other roles cannot see these rows."""
    state = json.loads((folder / "run-tune.json").read_text())
    with workspace_session(uuid.UUID(state["workspace_id"])) as s:
        return s.execute(text(query)).all()


def test_a_quota_stop_resumes_without_repeating_calls(folder):
    llm = OneQuotaStop()
    assert quality.run("tune", folder, deps(llm), "IN") is None
    assert quality.run("tune", folder, deps(llm), "IN")["scored"] == 2
    answered = rows_of_the_run(folder, "select job_id, step_key from ai_calls where status = 'ok'")
    assert answered and len(answered) == len(set(answered))
    assert len(rows_of_the_run(folder, "select id from executions")) == 1


def test_totals_file_has_no_business_details(folder, tmp_path):
    quality.run("tune", folder, deps(), "IN", tmp_path / "totals.json")
    written = (tmp_path / "totals.json").read_text()
    for secret in ("Hotel Example", "Blue Door", "hotel-example", "telephone"):
        assert secret not in written
    assert json.loads(written)["tune"]["businesses"] == 2


def test_rescore_uses_todays_weights(folder, monkeypatch):
    quality.run("tune", folder, deps(), "IN")
    saved = json.loads((folder / "results-tune.json").read_text())
    everything_on_fit = {k: scoring.Decimal(k == "fit") for k in scoring.DEFAULT_WEIGHTS}
    monkeypatch.setattr(scoring, "DEFAULT_WEIGHTS", everything_on_fit)
    again = quality.rescored(saved)
    assert again[0]["total"] == again[0]["fit"] != saved[0]["total"]


def test_final_needs_a_pass_mark(folder):
    with pytest.raises(SystemExit, match="pass-mark.json"):
        quality.run("final", folder, deps(), "IN")


def test_final_runs_once(folder):
    (folder.parent / "pass-mark.json").write_text('{"status_agreement": 0.5}')
    (folder / "results-final.json").write_text("[]")
    with pytest.raises(SystemExit, match="already"):
        quality.run("final", folder, deps(), "IN")


class BrokenKey(DemoLLM):
    def generate(self, **kwargs):
        raise RuntimeError("the provider rejected the key")


def test_provider_errors_publish_nothing_and_are_retried(folder, tmp_path):
    (folder.parent / "pass-mark.json").write_text('{"status_agreement": 0.5}')
    (folder / "labels.csv").write_text(
        "id,fit,opportunity,status\n3,high,high,NEEDS_REVIEW\n", encoding="utf-8"
    )
    totals_file = tmp_path / "totals.json"
    with pytest.raises(SystemExit, match="failed"):
        quality.run("final", folder, deps(BrokenKey()), "IN", totals_file)
    assert not totals_file.exists() and not (folder / "results-final.json").exists()
    assert quality.run("final", folder, deps(), "IN", totals_file)["scored"] == 1


def test_accept_misses_publishes_the_failures(folder):
    out = quality.run("tune", folder, deps(BrokenKey()), "IN", accept_misses=True)
    assert (out["businesses"], out["scored"]) == (2, 0)


def test_hand_marks_survive_and_are_published(folder):
    quality.run("tune", folder, deps(), "IN")
    claims = folder / "claims-tune.csv"
    lines = claims.read_text(encoding="utf-8-sig").splitlines()
    assert len(lines) > 1
    marked = [lines[0]] + [line + "yes" for line in lines[1:]]
    claims.write_text("\n".join(marked) + "\n", encoding="utf-8-sig")
    out = quality.run("tune", folder, deps(), "IN")
    assert (out["claims_backed"], out["claims_checked"]) == (1.0, len(lines) - 1)
    assert claims.read_text(encoding="utf-8-sig").splitlines() == marked


def test_other_queued_work_stops_the_run(folder):
    make_run(make_workspace())
    with pytest.raises(SystemExit, match="queued"):
        quality.run("tune", folder, deps(), "IN")


def test_a_changed_model_is_refused(folder):
    quality.run("tune", folder, deps(), "IN", model="one")
    with pytest.raises(SystemExit, match="model"):
        quality.run("tune", folder, deps(), "IN", model="two")


def test_the_budget_grows_with_the_set(folder):
    quality.run("tune", folder, deps(), "IN")
    assert rows_of_the_run(folder, "select budget_usd from campaigns") == [(1,)]


class TwoModels(DemoLLM):
    calls = 0

    def generate(self, **kwargs):
        self.calls += 1
        answer = super().generate(**kwargs)
        return replace(answer, model=f"demo-{self.calls % 2}")


def test_mixed_models_are_not_published(folder, tmp_path):
    with pytest.raises(SystemExit, match="model"):
        quality.run("tune", folder, deps(TwoModels()), "IN", tmp_path / "totals.json")
    assert not (tmp_path / "totals.json").exists()


def test_final_stays_open_if_totals_cannot_be_written(folder, tmp_path):
    (folder.parent / "pass-mark.json").write_text('{"status_agreement": 0.5}')
    (folder / "labels.csv").write_text(
        "id,fit,opportunity,status\n3,high,high,NEEDS_REVIEW\n", encoding="utf-8"
    )
    totals_file = tmp_path / "totals.json"
    totals_file.write_text("not json")
    with pytest.raises(ValueError):
        quality.run("final", folder, deps(), "IN", totals_file)
    totals_file.write_text("{}")
    assert quality.run("final", folder, deps(), "IN", totals_file)["businesses"] == 1
