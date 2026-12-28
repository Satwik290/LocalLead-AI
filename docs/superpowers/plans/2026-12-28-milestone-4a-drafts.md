# Milestone 4a: Drafts and Approval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From a scored lead, see the opportunity, draft a message that cites evidence, approve it and "send" it without contacting anyone.

**Architecture:** The opportunity is worked out from the stored score and evidence, with no AI call. A draft is one checked AI call made by the API through the existing spending guard, booked to the run that scored the lead. Drafts, approvals and activities are three workspace tables; approval is a hash of what was approved.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL row-level security, Next.js 16, pytest, Playwright. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-24-locallead-ai-design.md` sections 5.7, 6 and 7.

Milestone 4 is split: **4a** this plan; **4b** stage board and notes; **4c** OpenStreetMap discovery and tracing.

## Departures from the spec (approve with the plan)

1. No `opportunities` table and no strategy AI call: derived from evidence already stored.
2. No LangGraph pause for approval: an approval row does the same job and survives restarts.
3. The recipient is the imported email or phone, or typed by the user. Contacts found on websites are not collected in 4a, because research masks them today.

## Global Constraints

- Channels: `email` or `message` (short phone-message text), chosen by the user.
- A draft citing missing, rejected or superseded evidence is not saved.
- Editing creates a new version. Any change cancels approval.
- A draft with no recipient cannot be approved.
- The send is simulated: no code in this milestone opens a connection to a recipient. It happens at most once per approval.
- Every new table has `workspace_id`, forced row-level security and the `workspace_only` policy.
- AI calls go only through `budget.run_ai`. Automated tests use the demo AI.

## Review Focus

- A website's text tries to steer the draft (prompt injection): the draft still cites only real evidence and the recipient never comes from the AI.
- The free quota or budget is used up: a plain message, nothing half saved.
- Two quick clicks on Generate or Send: one draft version, one send.
- The lead is rescored or merged after a draft is approved: the old approval cannot be sent.
- Another workspace's draft id: 404.

---

### Task 1: Tables

**Files:** Create `apps/api/migrations/versions/0004_drafts.py`; modify `apps/api/app/models.py`; test `apps/api/tests/test_isolation.py`; modify `apps/api/app/modules/leads/importer.py` (`merge_leads` moves drafts and activities to the kept lead).

**Interfaces — Produces:**
- `Draft(lead_id, execution_id, channel, version: int, recipient: str | None, subject: str | None, body, evidence_ids: list[str], service_name)`, unique `(workspace_id, lead_id, channel, version)`.
- `Approval(draft_id unique, content_hash, approved_by)`.
- `Activity(lead_id, kind, approval_id: uuid | None unique)`.

- [ ] **Step 1: Failing tests:** each new table hides another workspace's rows; a second `Activity` with the same `approval_id` raises `IntegrityError`; after `merge_leads`, the kept lead has the drafts.
- [ ] **Step 2:** `pytest tests/test_isolation.py tests/test_dedupe.py -q`, expect failures.
- [ ] **Step 3:** Migration repeats the RLS, policy and grant statements from `0001_initial.py`.
- [ ] **Step 4:** Run, expect pass.
- [ ] **Step 5:** Commit `feat: draft, approval and activity tables`.

### Task 2: Opportunity and draft generation

**Files:** Create `apps/api/app/modules/outreach/{__init__,opportunity,draft}.py`, `apps/api/app/api/v1/drafts.py`; modify `workflows/prompts.py`, `integrations/llm/demo.py`, `main.py`; test `tests/test_drafts.py`.

**Interfaces — Produces:**
- `opportunity(score: LeadScore, evidence: list[Evidence]) -> Opportunity(service: str, observed: list[id], inferred: list[id])`: confirmed evidence cited by `need_visible`, `current_solution` or `problem_match` is observed; inference and absence are inferred.
- `generate(ctx: RunContext, lead_id, channel) -> Draft`; AI schema `DraftText(subject: str | None, body: str, evidence_ids: list[uuid.UUID])`.
- `GET /leads/{id}/drafts`, `POST /leads/{id}/drafts {channel}`, dependency `get_llm()` so tests inject a fake.

- [ ] **Step 1: Failing tests:** a draft cites only current non-missing evidence; an unknown, missing or superseded id gives 502 and no row; an unscored lead gives 409; `QuotaExhausted` and `BudgetReached` give 409 with the reason and no row; the recipient is `lead.email` or `business.phone` and never AI text; the prompt wraps website text in the existing untrusted markers; another workspace's lead gives 404.
- [ ] **Step 2:** Run, expect failures.
- [ ] **Step 3:** Implement. `message` bodies are at most 500 characters. `step_key` is `draft:{channel}:{version}`, so a double click reuses the saved answer.
- [ ] **Step 4:** Run, expect pass.
- [ ] **Step 5:** Commit `feat: opportunity and evidence-backed drafts`.

### Task 3: Edit, approve, simulated send

**Files:** Create `apps/api/app/modules/outreach/approval.py`; modify `api/v1/drafts.py`; test `tests/test_approval.py`.

**Interfaces — Produces:**
- `content_hash(draft) -> str`: SHA-256 of the JSON list `[subject, body, recipient, channel, version]`.
- `PUT /drafts/{id} {subject, body, recipient}` returns the new version; `POST /drafts/{id}/approve`; `POST /drafts/{id}/send`.

- [ ] **Step 1: Failing tests:** no recipient cannot be approved; an edit makes a new unapproved version and the old one cannot be sent; send without approval is 409; a second send is 409 and one `Activity` exists; a draft whose evidence has been superseded cannot be approved or sent; an older version cannot be edited or approved.
- [ ] **Step 2:** Run, expect failures.
- [ ] **Step 3:** Implement. All checks and the insert happen in one transaction with the draft row locked.
- [ ] **Step 4:** Run, expect pass.
- [ ] **Step 5:** Commit `feat: approval and simulated send`.

### Task 4: Screens

**Files:** Create `apps/web/components/drafts.tsx`, `apps/web/app/(app)/drafts/page.tsx`; modify the lead page, `layout.tsx`, `openapi.json` and `lib/api-types.ts`; test `apps/web/e2e/drafts.spec.ts`; modify `apps/api/tests/e2e_server.py` (the API uses the demo AI).

- [ ] **Step 1: Failing browser test:** research a lead, see "Observed" and "Inferred", generate an email, add a recipient, approve, send, see "Simulated send recorded. Nothing was sent to anyone."; edit and see approval removed; works at 375px wide and by keyboard.
- [ ] **Step 2:** `npm run test:e2e`, expect failure.
- [ ] **Step 3:** Implement. Buttons are disabled while a request is running.
- [ ] **Step 4:** `npm run test:e2e`, `npm run lint`, `npx next typegen`, `npx tsc --noEmit`, all clean.
- [ ] **Step 5:** Commit `feat: drafts and approvals on screen`. Update `README.md` known limits.
