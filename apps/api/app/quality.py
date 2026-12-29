"""One command that measures the app against a person's labels.

    python -m app.quality tune --country IN      (stop the Docker worker first)
    python -m app.quality tune --rescore         (today's weights on saved answers, no AI)

Per-business files stay in evaluation/private; only totals leave it.
"""

import argparse
import csv
import json
import os
import random
import time
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, select, text

from app.core.config import get_settings
from app.core.database import system_session, workspace_session
from app.models import (
    AiCall,
    Campaign,
    Evidence,
    Execution,
    Job,
    LeadScore,
    ResearchReport,
    ServiceProfile,
    Workspace,
)
from app.modules import runs
from app.modules.leads.importer import LeadRow, add_lead, check_row, read_csv
from app.modules.qualification import scoring
from app.modules.quality.measure import read_labels, totals
from app.modules.research.evidence import IMPORTED_SOURCES
from app.workers.worker import run_once
from app.workflows.lead_workflow import Deps

ROOT = Path(__file__).resolve().parents[3]
TOTALS_FILE = ROOT / "apps" / "web" / "app" / "(app)" / "quality" / "results.json"
CLAIMS = 30
BUDGET_PER_LEAD = Decimal("0.50")  # above the most one lead's token limit can cost


def _businesses(folder: Path, split: str) -> list[dict]:
    _, rows = read_csv((folder / "businesses.csv").read_bytes())
    return [r for r in rows if r["split"] == split]


def _write(path: Path, content: str) -> None:
    """All or nothing: an interrupted write leaves the old file."""
    partial = path.with_name(path.name + ".partial")
    partial.write_text(content, encoding="utf-8")
    os.replace(partial, path)


def _refuse_other_work(folder: Path, split: str) -> None:
    """The queue is shared, so other people's queued leads would use this run's quota."""
    remembered = folder / f"run-{split}.json"
    own = json.loads(remembered.read_text())["workspace_id"] if remembered.exists() else None
    engine = create_engine(get_settings().migration_database_url)
    with engine.connect() as c:
        waiting = c.execute(
            text(
                "select count(*) from jobs j join executions e on e.id = j.execution_id "
                "where j.status in ('QUEUED', 'RUNNING') and e.status in ('QUEUED', 'RUNNING') "
                "and j.workspace_id::text is distinct from :own"
            ),
            {"own": own},
        ).scalar()
    engine.dispose()
    if waiting:
        raise SystemExit(f"{waiting} other leads are queued: finish or cancel their runs first")


def _set_up(folder: Path, split: str, rows: list[dict], country: str) -> dict:
    """A workspace of its own holding the split, remembered so a later call carries on."""
    remembered = folder / f"run-{split}.json"
    if remembered.exists():
        return json.loads(remembered.read_text(encoding="utf-8"))
    for row in rows:
        lead = LeadRow(name=row["name"], city=row["city"])
        if problem := check_row(lead, country):
            raise SystemExit(f"businesses.csv id {row['id']}: {problem[1]}")

    with system_session() as s:
        workspace = Workspace(name=f"Quality {split}", country=country)
        s.add(workspace)
        s.flush()
        workspace_id = workspace.id
    cities = sorted({r["city"] for r in rows})
    categories = sorted({r["category"] for r in rows if r["category"]})
    with workspace_session(workspace_id) as s:
        service = ServiceProfile(
            workspace_id=workspace_id,
            name="Website design and development",
            description="Websites with online enquiry, booking or ordering",
            target_industries=categories,
            coverage=cities,
            problems_solved=["no website", "bookings or enquiries only by phone"],
        )
        s.add(service)
        s.flush()
        campaign = Campaign(
            workspace_id=workspace_id,
            name=f"Quality {split}",
            city=cities[0],
            categories=categories,
            service_profile_id=service.id,
            target_count=len(rows),
        )
        s.add(campaign)
        s.flush()
        leads = {}
        for row in rows:
            added = add_lead(
                s,
                campaign.id,
                LeadRow(**{k: row[k] for k in ("name", "city", "category", "website")}),
                "csv",
            )
            leads[row["id"]] = str(added.lead_id)
        state = {"workspace_id": str(workspace_id), "campaign_id": str(campaign.id), "leads": leads}
    _write(remembered, json.dumps(state))
    return state


def _research(
    workspace_id: uuid.UUID, campaign_id: uuid.UUID, deps: Deps, retry_failed: bool
) -> Execution:
    """Start or resume the run and work until it stops."""
    with workspace_session(workspace_id) as s:
        campaign = s.get(Campaign, campaign_id)
        campaign.budget_usd = BUDGET_PER_LEAD * campaign.target_count
        run = s.scalars(select(Execution).where(Execution.campaign_id == campaign_id)).first()
        if run is None:
            run = runs.start_run(s, campaign)
        elif run.status == "PAUSED":
            runs.resume(s, campaign)
        if retry_failed:
            for job in _failed(s, run.id):
                job.status, job.attempts, job.error, job.run_after = "QUEUED", 0, None, None
                run.status, run.completed_at = "RUNNING", None
        run_id = run.id
    while True:
        if run_once(deps, "quality"):
            continue
        with workspace_session(workspace_id) as s:
            run = s.get(Execution, run_id)
            if run.status not in ("QUEUED", "RUNNING"):
                s.expunge(run)
                return run
        deps.sleep(1)  # a retry is waiting, or a stopped runner's lease has not run out


def _failed(session, execution_id: uuid.UUID) -> list[Job]:
    query = select(Job).where(Job.execution_id == execution_id, Job.status == "FAILED")
    return list(session.scalars(query))


def _marks(path: Path) -> dict:
    """What a person has written in the claims file's `backed` column."""
    _, rows = read_csv(path.read_bytes())
    marks = [m for r in rows if (m := r.get("backed", "").casefold()) in ("yes", "no")]
    return {
        "claims_checked": len(marks),
        "claims_backed": marks.count("yes") / len(marks) if marks else None,
    }


def _result(session, key: str, lead_id: uuid.UUID, execution_id: uuid.UUID) -> dict:
    score = session.scalars(
        select(LeadScore)
        .where(LeadScore.lead_id == lead_id, LeadScore.execution_id == execution_id)
        .order_by(LeadScore.revision.desc())
    ).first()
    calls = session.scalars(
        select(AiCall)
        .join(Job, Job.id == AiCall.job_id)
        .where(Job.lead_id == lead_id, Job.execution_id == execution_id)
    ).all()
    steps = {c.step_key for c in calls}
    return {
        "id": key,
        "status": score.status if score else None,
        "fit": str(score.fit) if score else None,
        "opportunity": str(score.opportunity) if score else None,
        "total": str(score.total) if score else None,
        "cost_usd": str(sum((c.cost for c in calls), scoring.Decimal(0))),
        "seconds": sum(c.latency_ms for c in calls) / 1000,
        "steps": len(steps),
        "valid_steps": len({c.step_key for c in calls if c.status == "ok"}),
        "models": sorted({c.model for c in calls if c.model}),
        "snapshot": score.snapshot if score else None,
    }


def _write_claims(session, path: Path, execution_id: uuid.UUID) -> None:
    """A sample of claims for a person to check against their sources."""
    if path.exists():
        return  # it may already hold the person's marks
    found = session.scalars(
        select(Evidence)
        .join(ResearchReport, ResearchReport.id == Evidence.report_id)
        .where(
            ResearchReport.execution_id == execution_id,
            Evidence.source.not_in(IMPORTED_SOURCES),
            Evidence.classification != "missing",
        )
        .order_by(Evidence.lead_id, Evidence.dedupe_key)
    ).all()
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["claim", "classification", "source_url", "excerpt", "pages_read", "backed"]
        )
        for e in random.Random(1).sample(found, min(CLAIMS, len(found))):
            pages = " ".join(e.pages_read)
            writer.writerow([e.claim, e.classification, e.source_url, e.excerpt, pages, ""])


def rescored(results: list[dict]) -> list[dict]:
    """The saved answers judged with today's weights and points."""
    weights = {k: str(v) for k, v in scoring.DEFAULT_WEIGHTS.items()}
    again = []
    for row in results:
        if row["snapshot"]:
            new = scoring.rescore({**row["snapshot"], "weights": weights})
            row = {**row, "status": new.status, "fit": str(new.fit),
                   "opportunity": str(new.opportunity), "total": str(new.total)}  # fmt: skip
        again.append(row)
    return again


def run(
    split: str,
    folder: Path,
    deps: Deps,
    country: str,
    totals_file: Path | None = None,
    model: str | None = None,
    accept_misses: bool = False,
) -> dict | None:
    """Research one split and return the totals, or None if the run paused."""
    pass_mark = None
    if split == "final":
        mark = folder.parent / "pass-mark.json"
        if not mark.exists():
            raise SystemExit("Fix the pass mark in evaluation/pass-mark.json before the final run")
        pass_mark = json.loads(mark.read_text(encoding="utf-8"))["status_agreement"]
        if (folder / "results-final.json").exists():
            raise SystemExit("The final set has already been run")

    rows = _businesses(folder, split)
    labels = read_labels((folder / "labels.csv").read_bytes(), {r["id"] for r in rows})
    if missing := {r["id"] for r in rows} - labels.keys():
        raise SystemExit(f"labels.csv has no row for: {', '.join(sorted(missing))}")
    _refuse_other_work(folder, split)
    state = _set_up(folder, split, rows, country)
    if model and state.setdefault("model", model) != model:
        raise SystemExit(f"This run started with the model {state['model']}, not {model}")
    _write(folder / f"run-{split}.json", json.dumps(state))
    workspace_id = uuid.UUID(state["workspace_id"])

    campaign_id = uuid.UUID(state["campaign_id"])
    execution = _research(workspace_id, campaign_id, deps, not accept_misses)
    if execution.status == "PAUSED":
        print(f"Paused: {execution.pause_reason}. Run the same command again later.")
        return None

    claims = folder / f"claims-{split}.csv"
    with workspace_session(workspace_id) as s:
        failed = _failed(s, execution.id)
        if failed and not accept_misses:
            errors = ", ".join(sorted({j.error or "unknown" for j in failed}))
            raise SystemExit(
                f"{len(failed)} leads failed ({errors}); nothing was published. Fix the cause and "
                "run again, or add --accept-misses to count them as misses"
            )
        results = [
            _result(s, key, uuid.UUID(lead), execution.id) for key, lead in state["leads"].items()
        ]
        _write_claims(s, claims, execution.id)

    out = {**totals(labels, results), **_marks(claims)}
    if len(out["models"]) > 1:
        raise SystemExit(f"More than one model answered ({out['models']}); nothing was published")
    if totals_file:
        saved = json.loads(totals_file.read_text()) if totals_file.exists() else {}
        saved[split] = {**out, "date": date.today().isoformat(), "pass_mark": pass_mark}
        _write(totals_file, json.dumps(saved, indent=2) + "\n")
    # Written last: for the final set this file is what stops a second run.
    _write(folder / f"results-{split}.json", json.dumps(results))
    return out


def table(out: dict) -> str:
    lines = [f"{out['scored']} of {out['businesses']} scored"]
    for name in ("status_agreement", "fit_agreement", "opportunity_agreement", "valid_output"):
        if out[name] is not None:
            lines.append(f"{name:<24}{out[name]:.0%}")
    lines.append(f"{'duplicates left':<24}{out['duplicates_left']:.1%}")
    if out.get("claims_backed") is not None:
        lines.append(f"{'claims backed':<24}{out['claims_backed']:.0%} of {out['claims_checked']}")
    lines.append(f"{'cost per lead':<24}${out['cost_per_lead_usd']:.4f}")
    lines.append(f"{'AI call seconds':<24}{out['seconds_per_lead']:.0f}")
    lines.append(f"{'models':<24}{', '.join(out['models'])}")
    for person, app in out["confusion"].items():
        lines.append(f"  person said {person}: app said {app}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.quality")
    parser.add_argument("split", choices=["tune", "final"])
    parser.add_argument("--country", help="two letters, for reading phone numbers")
    parser.add_argument("--rescore", action="store_true")
    parser.add_argument("--accept-misses", action="store_true")
    args = parser.parse_args()
    folder = ROOT / "evaluation" / "private"

    if args.rescore:
        if args.split == "final":
            raise SystemExit("The final set is never used for tuning")
        results = json.loads((folder / "results-tune.json").read_text(encoding="utf-8"))
        labels = read_labels((folder / "labels.csv").read_bytes(), {r["id"] for r in results})
        print(table(totals(labels, rescored(results))))
        return

    if not args.country:
        parser.error("--country is required")
    settings = get_settings()
    if settings.openrouter_api_key:
        raise SystemExit("Empty OPENROUTER_API_KEY in .env: a quality run uses one model")
    from app.integrations.llm.factory import make_llm
    from app.modules.research.fetcher import SafeFetcher

    deps = Deps(llm=make_llm(), fetcher=SafeFetcher(), sleep=time.sleep)
    out = run(
        args.split,
        folder,
        deps,
        args.country.upper(),
        TOTALS_FILE,
        model=settings.llm_model,
        accept_misses=args.accept_misses,
    )
    if out:
        print(table(out))


if __name__ == "__main__":
    main()
