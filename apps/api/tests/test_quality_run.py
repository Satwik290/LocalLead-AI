import json
from pathlib import Path

import pytest
from sqlalchemy import text

from app import quality
from app.integrations.llm.base import QuotaExhausted
from app.integrations.llm.demo import DemoLLM
from app.modules.qualification import scoring
from app.modules.research.fetcher import FixtureFetcher
from app.workflows.lead_workflow import Deps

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


def test_a_quota_stop_resumes_without_repeating_calls(folder, owner_connection):
    llm = OneQuotaStop()
    assert quality.run("tune", folder, deps(llm), "IN") is None
    assert quality.run("tune", folder, deps(llm), "IN")["scored"] == 2
    repeats = owner_connection.execute(
        text(
            "select count(*) from (select 1 from ai_calls where status = 'ok' "
            "group by job_id, step_key having count(*) > 1) d"
        )
    ).scalar()
    assert repeats == 0
    assert owner_connection.execute(text("select count(*) from executions")).scalar() == 1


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
