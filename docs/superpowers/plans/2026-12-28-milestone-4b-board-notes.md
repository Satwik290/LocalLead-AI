# Milestone 4b: Stage Board and Notes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** See every lead on a board by stage, move it, and keep notes on it.

**Architecture:** The stage is the existing `leads.status` column. Notes are one new workspace table. Moving a lead also writes an `Activity` row, so the lead page can show what happened.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, Next.js 16, pytest, Playwright. No new dependencies; no drag-and-drop library.

**Spec:** `docs/superpowers/specs/2026-12-24-locallead-ai-design.md` section 7.

## Global Constraints

- Ten stages, fixed, in order: New, Researched, Qualified, Drafted, Approved, Contacted, Replied, Meeting, Won, Lost. Stored as `NEW`, `RESEARCHED`, and so on. Chosen by the owner on 2026-12-28, because the FRD's list was not available.
- The person moves leads. Research, drafting and the simulated send never change a stage: a simulated send has contacted nobody.
- Works by keyboard and at 375px: a stage is changed with a select box, not by dragging.
- Notes are never sent to the AI.
- Every new table has `workspace_id`, forced row-level security and the `workspace_only` policy.
- No AI calls in this milestone.

## Review Focus

- Two tabs move the same lead: the last move wins and both show up in the history.
- Merging leads: notes and history are kept, and the kept lead takes the later of the two stages (`LOST` only if both are lost).
- A note that is empty, only spaces or over 2,000 characters is refused.
- A note containing HTML is shown as text.
- Another workspace's lead or note: 404.

---

### Task 1: Stages and notes on the server

**Files:** Create `apps/api/migrations/versions/0005_notes.py`, `apps/api/app/modules/leads/stages.py`, `apps/api/app/api/v1/board.py`; modify `models.py`, `main.py`, `modules/leads/importer.py`; test `apps/api/tests/test_board.py`.

**Interfaces — Produces:**
- `STAGES: tuple[str, ...]`, `later(a: str, b: str) -> str`.
- `Note(lead_id, body, author_id)`; `Activity.detail: str | None` (new column).
- `PUT /leads/{id}/stage {stage}` (writes `Activity(kind="stage", detail="NEW → WON")` only when it changes); `GET /leads/{id}/timeline` returns notes and activities, newest first; `POST /leads/{id}/notes {body}`.
- The board reads the existing `GET /leads`, which already returns `status`.

- [ ] **Step 1: Failing tests:** a move is saved and recorded once; moving to the same stage records nothing; an unknown stage is 422; note limits; merge keeps notes and takes the later stage; `later("LOST", "MEETING") == "MEETING"`; another workspace gets 404; the draft prompt does not contain a note's text.
- [ ] **Step 2:** `pytest tests/test_board.py -q`, expect failures.
- [ ] **Step 3:** Implement. The migration repeats the policy and grant statements of `0004_drafts.py`.
- [ ] **Step 4:** Run the whole suite, expect pass.
- [ ] **Step 5:** Commit `feat: lead stages and notes`.

### Task 2: Board and lead page

**Files:** Create `apps/web/app/(app)/board/page.tsx`, `apps/web/components/timeline.tsx`; modify the lead page, `layout.tsx`, `openapi.json`, `lib/api-types.ts`, `README.md`; test `apps/web/e2e/board.spec.ts`.

- [ ] **Step 1: Failing browser test:** add a lead; it is under "New" on the board; choose "Meeting" by keyboard and it moves; on the lead page the stage shows, the history reads "New → Meeting", and an added note appears; no sideways page scroll at 375px.
- [ ] **Step 2:** `npx playwright test board`, expect failure.
- [ ] **Step 3:** Implement. Columns stack on narrow screens; an empty stage shows its name and a count of 0. An unresearched lead still has a stage and notes.
- [ ] **Step 4:** `npm run test:e2e`, `npm run lint`, `npx next typegen`, `npx tsc --noEmit`, all clean.
- [ ] **Step 5:** Commit `feat: stage board and notes on screen`.
