# Milestone 2: Proof Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One command produces the results table that says how often the app agrees with a person.

**Architecture:** A small command-line runner loads one split of the labelled set into its own workspace, runs the normal research pipeline in-process, and saves per-lead results to the private folder. Pure functions turn results and labels into totals, which a new Quality screen shows. Rubric tuning re-scores the saved answers, so it costs no AI calls.

**Tech Stack:** Python 3.12, SQLAlchemy 2, pytest; Next.js 16; Playwright. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-24-locallead-ai-design.md` section 8 and milestone 2 in section 11.

## Global Constraints

- 50 businesses: 30 `tune`, 20 `final`. The set and every per-business result stay in `evaluation/private/` (ignored by Git). Only totals are committed.
- Tuning never reads `final` labels or results.
- The main result is how often the status matches. The pass mark is fixed before the final 20 are run.
- Quality runs use the real provider, are started by hand, and use one model: no OpenRouter backup.
- Automated tests use the fake provider and no real websites.
- Targets: valid structured output after retries ≥ 99%; claims backed by evidence ≥ 95%; duplicates left < 2%.
- Misses are published too, with the sample size and limits.
- Any paid run needs its cost shown first and an explicit yes.

## Review Focus

- The daily quota runs out part way: the same command later resumes and pays for nothing twice.
- A business has no score (failed or cancelled): it counts as a miss and is listed, never dropped from the total.
- `labels.csv` saved by Excel (BOM, other separator, changed case): read correctly or refused with the row named.
- A second run of `final` after it has finished: refused.
- Totals file contains no business name, website or excerpt.

---

### Task 1: Totals from labels and results

**Files:** Create `apps/api/app/modules/quality/__init__.py`, `apps/api/app/modules/quality/measure.py`; test `apps/api/tests/test_measure.py`.

**Interfaces — Produces:**
- `read_labels(raw: bytes) -> dict[str, Label]`, `Label(fit: str, opportunity: str, status: str)`; raises `ValueError` naming the row.
- `level(score: Decimal) -> str`: `< 40` "low", `< 70` "medium", else "high".
- `totals(labels, results: list[dict]) -> dict` with keys `businesses`, `scored`, `status_agreement`, `fit_agreement`, `opportunity_agreement`, `confusion` (label status → app status → count, app status `NO_SCORE` when unscored), `valid_output`, `cost_per_lead_usd`, `seconds_per_lead`, `models`. Agreements are fractions 0–1 over all businesses.
- A result is `{"id", "status", "fit", "opportunity", "cost_usd", "seconds", "steps": int, "valid_steps": int, "models": [str]}`; `status`, `fit`, `opportunity` are `None` when unscored.

- [ ] **Step 1: Write failing tests**

```python
def test_an_unscored_business_counts_as_a_miss():
    labels = {"1": Label("high", "high", "QUALIFIED"), "2": Label("low", "low", "NOT_QUALIFIED")}
    out = totals(labels, [result("1", "QUALIFIED", "80", "80"), result("2", None, None, None)])
    assert (out["businesses"], out["scored"], out["status_agreement"]) == (2, 1, 0.5)
    assert out["confusion"]["NOT_QUALIFIED"] == {"NO_SCORE": 1}

def test_level_boundaries():
    assert [level(Decimal(v)) for v in ("39.99", "40", "69.99", "70")] == ["low", "medium", "medium", "high"]

def test_labels_from_excel_are_read():
    assert read_labels("﻿ID;Fit;Opportunity;Status\r\n1;High;low;Qualified\r\n".encode())["1"] == Label("high", "low", "QUALIFIED")

def test_a_bad_label_names_the_row():
    with pytest.raises(ValueError, match="row 2"):
        read_labels(b"id,fit,opportunity,status\n1,huge,low,QUALIFIED\n")
```

- [ ] **Step 2:** `.venv\Scripts\python -m pytest tests/test_measure.py -q` — expect import failure.
- [ ] **Step 3:** Implement. Reuse `importer.read_csv` for decoding and separators.
- [ ] **Step 4:** Same command — expect all pass.
- [ ] **Step 5:** Commit `feat: quality totals from labels and results`.

### Task 2: The runner

**Files:** Create `apps/api/app/quality.py`; test `apps/api/tests/test_quality_run.py`.

**Interfaces — Consumes:** `read_labels`, `totals`. **Produces:**
- `run(split: str, folder: Path, deps: Deps, country: str) -> dict | None` — returns totals, or `None` when the run paused.
- Command: `python -m app.quality {tune|final} --country IN`.

Behaviour: the service profile is "Website design and development" / "Websites with online enquiry, booking or ordering", with target industries and coverage taken from the categories and cities in `businesses.csv`, and problems "no website", "bookings or enquiries only by phone". `folder/run-<split>.json` holds `workspace_id` and `campaign_id`; if present, the runner resumes that run (`runs.resume`) instead of starting another. Jobs are processed with `worker.run_once(deps, "quality")`. It writes `folder/results-<split>.json` (result fields from Task 1 plus the score `snapshot`), and `folder/claims-<split>.csv` with 30 randomly chosen claims (seed 1: claim, classification, source_url, excerpt, pages_read, empty `backed` column). Cost and calls come from `ai_calls`; a step is valid if any call for its `(job_id, step_key)` has status `ok`. The command refuses to start if `openrouter_api_key` is set.

- [ ] **Step 1: Write failing tests** with `DemoLLM`, `FixtureFetcher` and a temporary folder holding two businesses (`hotel-example.in`, one with no website) and their labels:
  - `test_one_run_scores_every_business_and_saves_results` — `out["scored"] == 2`, both ids in `results-tune.json`.
  - `test_a_quota_stop_resumes_without_repeating_calls` — a model that raises `QuotaExhausted` on its second call; first `run` returns `None`; second returns totals; `count(ai_calls where status='ok')` per `(job_id, step_key)` is 1.
  - `test_tune_never_reads_final_rows` — a `final` row with an unreadable label does not raise.
- [ ] **Step 2:** `.venv\Scripts\python -m pytest tests/test_quality_run.py -q` — expect import failure.
- [ ] **Step 3:** Implement. Reuse `add_lead`, `runs.start_run`, `runs.resume`, `worker.run_once`.
- [ ] **Step 4:** Same command — expect pass.
- [ ] **Step 5:** Commit `feat: one command runs the labelled set`.

### Task 3: Tune without AI calls, fix the pass mark, guard the final run

**Files:** Modify `apps/api/app/quality.py`, `measure.py`; create `evaluation/pass-mark.json` only when the user names the number; extend `test_quality_run.py`.

**Interfaces — Produces:**
- `rescored(results: list[dict]) -> list[dict]` — re-scores each saved snapshot with the current `DEFAULT_WEIGHTS` and `POINTS`.
- `python -m app.quality tune --rescore` prints the table and changes no database row.

- [ ] **Step 1: Failing tests:** `test_rescore_uses_todays_weights` (monkeypatch weights to all on `fit`; totals change, no AI call); `test_final_needs_a_pass_mark` (`SystemExit` mentioning `pass-mark.json`); `test_final_runs_once` (`SystemExit` when `results-final.json` is complete).
- [ ] **Step 2:** Run — expect failures.
- [ ] **Step 3:** Implement. `evaluation/pass-mark.json` is `{"status_agreement": <fraction>}`.
- [ ] **Step 4:** Run — expect pass.
- [ ] **Step 5:** Commit `feat: rescore saved answers and guard the final run`.

### Task 4: Duplicate set

**Files:** Test `apps/api/tests/test_quality_duplicates.py`.

- [ ] **Step 1:** Write at least 60 made-up pairs as `(Identity, Identity, is_same)`: spelling and punctuation variants, legal suffixes, shared domain, branches in two cities, different businesses with close names. Assert that pairs with `is_same` and result `different` are under 2% of all true pairs, and that no false pair returns `merge`.
- [ ] **Step 2:** Run. If it fails, the failing pairs are findings: fix `dedupe.match` test-first, do not remove pairs.
- [ ] **Step 3:** Commit `test: measure duplicate matching on a fixed set`.

### Task 5: Quality screen

**Files:** Create `apps/web/app/(app)/quality/page.tsx` and `results.json` (`{}` until a run); modify `apps/web/app/(app)/layout.tsx`, `apps/api/app/quality.py` (writes totals into `results.json`, keyed by split); test `apps/web/e2e/quality.spec.ts`, `test_quality_run.py`.

- [ ] **Step 1: Failing tests:** API — `test_totals_file_has_no_business_details` (no name, domain or excerpt from the fixtures appears in the file). Browser — sign in, open "Quality", expect the heading, and "No quality run yet" for a split with no results.
- [ ] **Step 2:** Run — expect failures.
- [ ] **Step 3:** Implement. The page imports the JSON file; it shows sample size, models, date, each measure against its target, the confusion table, and the limits (small set, one labeller, one model).
- [ ] **Step 4:** `npm run test:e2e`, `npm run lint`, `npx next typegen`, `npx tsc --noEmit` — expect all clean.
- [ ] **Step 5:** Commit `feat: quality screen`. Update `README.md` with the command and its limits.

### Task 6: Real runs (by hand, with the user)

Not automated. Stop the Docker worker first so only the runner takes jobs:

```
docker compose stop worker
cd apps/api
.venv\Scripts\python -m app.quality tune --country IN
docker compose start worker
```

- [ ] Run `tune`; repeat the same command after each quota reset until it completes.
- [ ] Person marks `claims-tune.csv`.
- [ ] Tune with `--rescore`; bump `RUBRIC_VERSION` once, after tuning.
- [ ] User fixes the pass mark.
- [ ] Run `final` once. Publish totals in the README whether or not the mark is met.
