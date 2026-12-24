# LocalLead AI: Version 1 Design

Date: 24 December 2026
Status: Draft, awaiting owner approval
Source: the owner's PRD, FRD and SAD v1.0. Where this document differs, this document wins for version 1.

Items marked **[call]** were decided by Claude, not the owner, and are open to correction.

## 1. Intent

LocalLead AI finds local businesses worth pitching, researches them, shows the evidence, scores the fit and drafts a message for a person to approve. Its intended users are freelancers and small agencies selling software and digital services, starting with Bhubaneswar, Cuttack, Puri and Rourkela.

It is the owner's personal project. Its purpose is to **prove their AI engineering skills** to employers or clients. Paying customers are a possible later step, not a version 1 goal.

Success: a stranger opens a link, understands the product within minutes, and finds real engineering and honest measured results underneath.

## 2. Goals, non-goals, anti-goals

**Goals**
- The full journey works: register, set up a service, create a campaign, import or discover businesses, research, score, review opportunities, manage leads, draft, approve or reject.
- Every factual claim links to stored evidence.
- Scores are explainable and reproducible.
- Work resumes safely after a worker crash.
- AI quality and cost are measured and published.

**Non-goals for version 1 [call]**
- Real email sending, reply handling, follow-up scheduling.
- Team invites, role management screens, platform admin screens.
- Billing, multi-channel outreach, learning from outcomes, analytics beyond simple dashboard totals.
- Redis, pgvector and embeddings: nothing in version 1 needs them.
- LinkedIn or social automation, unrestricted scraping, mobile apps.

**Anti-goals (failure even if it works)**
- A wide set of half-finished features.
- Claims of quality with no measurements, or measurements that hide poor results.
- Publicly criticising real businesses.
- "Agents" that are only labels on ordinary code.

## 3. Constraints

- Free-first. Any paid step needs the owner's explicit yes.
- Python and FastAPI backend, LangGraph, PostgreSQL, SQLAlchemy 2, Alembic; Next.js, TypeScript, Tailwind and shadcn/ui frontend; Docker Compose locally; GitHub Actions for CI.
- Developed on a Windows 11 PC with Docker, Python 3.12, Node and Git.
- Secrets stay in ignored environment files, never in the repo.
- Code and documents live in this folder, backed up to a private GitHub repo. Creating the repo, making it public and deploying each need a separate yes.

## 4. Approaches

| Approach | Gain | Cost |
|---|---|---|
| **A. Thin path end to end, then deepen (chosen by owner)** | Demoable early; every step improves something that works | Some early parts are reworked |
| B. The 10 sprints in the SAD | Closest to the documents; widest feature list | AI work starts around Sprint 4 |
| C. AI engine first, web app last | Deepest AI work soonest | Little to show until late |

The owner chose A because it is worth showing at whatever point work stops.

## 5. How it works

### 5.1 Parts

- **Web:** Next.js app. Talks only to the API.
- **API:** FastAPI under `/api/v1`. Handles login, data and starting work. Never runs research itself.
- **Worker:** separate Python process that runs LangGraph workflows.
- **PostgreSQL:** application data, job queue and LangGraph checkpoints.

Jobs are claimed with `FOR UPDATE SKIP LOCKED` and a time-limited lease that the worker renews. If a worker dies, the lease expires and another worker resumes from the last checkpoint.

### 5.2 Workflow

A campaign execution creates one job per lead. Each lead has its own LangGraph thread, so one bad website cannot stop a campaign. Campaign progress is totalled from its lead jobs.

`plan (once per campaign) → import/discover → normalise → deduplicate → per lead: research → qualify → score → strategy → save`

Drafting is a separate workflow, started by the user from a scored lead. It pauses at approval and resumes on the user's decision.

Pause and cancel take effect between steps. Steps are safe to repeat: results are written with a unique key per execution, lead and step.

### 5.3 What is really an agent [call]

| Spec agent | Version 1 form |
|---|---|
| Planning | One checked AI call that proposes categories and search terms; code enforces all limits |
| Discovery | Ordinary code; no AI judgement needed |
| Research | **A real agent**: chooses which page to read next and when to stop |
| Qualification | One checked AI call that answers a fixed rubric |
| Strategy | One checked AI call |
| Outreach | One checked AI call |

"Checked" means the output must match a typed schema. Invalid output is retried at most twice with the error included, then recorded as a failure.

### 5.4 Research agent

Tools: `fetch_page` (same website only), `record_evidence`, `finish`. Default limits per lead: 6 pages, 10 steps, 2 minutes, plus a token limit. The agent gets no tool that can send, change leads or reach other tenants.

Website text is passed as clearly marked untrusted data. The main protection is that the tools cannot do harm, not that the prompt asks nicely.

The fetcher must:
- allow only http and https, and text or HTML content;
- block private, local and cloud metadata addresses, connecting to the exact address it checked, and re-check every redirect;
- respect robots.txt, limit size and time, and never run scripts.

If a page has little readable text because it needs scripts, that is recorded as "could not be read", never as a missing feature.

### 5.5 Evidence

Each item has: type, claim, classification (confirmed, inference, missing, conflicting, outdated), source, excerpt, confidence and collection time.

**Code checks every excerpt against the stored page text.** If it does not appear there, the item is rejected. Inferences must point to the confirmed items they rest on.

**Absences [call].** "No online booking" can't be proven by a quote, so it is never stored as confirmed. It is an **inference**, worded "not seen on the pages read", and lists those pages. Code allows it only if the home page and the pages relevant to that question (for example rooms or contact, where linked) were read successfully. Otherwise it is missing information. In quality checks, an absence counts as backed only if a person finds the feature is not on the listed pages.

**Imported facts [call].** Values the user imports or types, such as category or phone, are stored as evidence with source "provided by user". They can back Fit and Relevance answers.

**No website.** A blank website field means "none listed", not "none exists". It is stored as missing information. The lead can still show strong opportunity, but stays at Needs review until the user presses "Confirm no website", which records a confirmed observation in their name. This keeps strong web-development prospects visible without treating a gap as proof.

### 5.6 Scoring

`Score = 0.30F + 0.35O + 0.20R + 0.15C`, each 0 to 100, rounded half-up to two decimals.

- F, O and R come from rubric answers chosen by the AI from fixed options, each citing evidence. Code turns the answers into points.
- C is calculated entirely by code, as the average backing of the rubric questions that apply: confirmed or user-provided evidence 100, a permitted absence 70, any other inference 40, missing 0 **[call; tuned in milestone 2]**.
- Once the user confirms there is no website, questions about website content stop applying, the "has no website" question counts as confirmed, and the lead is rescored without new research. If little else is known, for example no category, it can still stay at Needs review, and the screen says what to add.
- Every score stores its rubric answers, factors, weights, rubric version and service profile, so it can be recalculated exactly.

Status, in this order **[call]**: C below 40, or website status unconfirmed → Needs review. Score at or above the campaign minimum (default 70) → Qualified. Up to 15 points below → Potential. Otherwise → Not qualified.

The rubric itself is written in milestone 1 and tuned in milestone 2.

### 5.7 Opportunities and drafts

Each opportunity shows observed facts and inferred needs separately, and names a service from the user's profile.

A draft is either an email or a short phone-message text, chosen by the user **[call]**. The recipient comes from an imported email or phone, or a public business contact found during research and stored as evidence. Optional email and phone columns are therefore in the CSV from milestone 1. A draft can be written without a recipient, but can't be approved until one is added.

Drafts cite the evidence they use. A draft that cites missing or rejected evidence is not saved. Editing creates a new version.

Approval is tied to a hash of content, recipient, channel and version. Any change cancels it. Version 1 has a **simulated send** that runs the full pre-send checks and writes an activity record, but contacts nobody. A unique key ensures it can happen only once per approval.

### 5.8 Discovery

1. **CSV import** (milestone 1): preview, column matching, row-level errors, up to 500 rows. Name and city are required.
2. **Manual entry** (milestone 1).
3. **OpenStreetMap** (milestone 4): a downloaded regional extract, filtered to the four cities and target categories and loaded into a local table. Attribution is shown. ODbL share-alike duties must be checked against the licence text before any of this data is published.

Google Places is excluded: its policy forbids saving business names and addresses. Public Nominatim and Overpass servers are excluded: the first bans systematic searches, and the second strongly discourages use by apps.

Expect patchy OpenStreetMap coverage. CSV remains the dependable path.

### 5.9 Duplicates

Normalise name, domain and phone (default country from the workspace). Same phone, or same non-shared domain, plus a similar name → merge. Similar name in the same city only → flag for the user. Social media and directory domains never count as a match. All sources are kept after a merge.

## 6. Data and privacy

Based on the SAD's tables, with these corrections:

- **Research belongs to a workspace.** `research_reports`, `evidence`, `lead_scores`, `opportunities`, drafts and approvals all carry `workspace_id`. The SAD's `evidence` table did not.
- **Businesses are private to each workspace in version 1 [call, changes FRD BR-005].** The spec shares one business record between customers. That means one customer's merge or import could alter or reveal another's data. `businesses` and `leads` stay separate tables, so a shared directory can be added later. Matching and merging happen only inside a workspace.
- Raw imported rows are kept in `lead_sources`.
- **A lead can be in several campaigns** through a `campaign_leads` table. Scores record the campaign and service profile used.
- `businesses.country` has no India default; the workspace sets its country.

Every query filters by workspace, and PostgreSQL Row-Level Security enforces the same rule as a second barrier. The app connects with a database role that cannot bypass it.

Each user has one workspace and is its owner. Membership tables exist from the start so teams can be added later.

Login uses hashed passwords, short-lived access tokens and rotating refresh tokens in HttpOnly cookies, with CSRF protection.

## 7. Screens

1. **Dashboard:** totals, recent campaigns, AI cost.
2. **Service profile.**
3. **Campaigns:** create, import, start, pause, cancel; live progress through Server-Sent Events.
4. **Leads:** table and stage board, using the FRD's ten stages as a fixed list.
5. **Lead detail**, the centrepiece:

```text
Hotel Example · Puri                    Score 87.75  QUALIFIED
Fit 90   Opportunity 85   Relevance 95   Confidence 80
--------------------------------------------------------------
Why this score         | Evidence
- Books by phone [2]   | [2] Confirmed · /rooms · 24 Dec
- No online booking    |     "Call us to reserve your room"
  seen [3]             | [3] Inference · not seen on the
Missing: business size |     pages read: /, /rooms, /contact
--------------------------------------------------------------
Opportunity: online booking   Observed [2] / Inferred: ...
[Generate draft]   [Move stage]   [Add note]
```

6. **Drafts and approvals.**
7. **Run history:** steps, retries, errors, time, tokens and cost. Never private model reasoning.
8. **Quality:** published test results.

Accessible by keyboard, readable on a phone. Visual style is left to the builder.

## 8. Proving quality

- **Lead set (owner agreed to label 50):** 50 real businesses. 30 are used for tuning, 20 are kept back for the final result. The set stays private; only totals are published.
  - Claude prepares the list and a simple form **[call]**: about 35 with websites, 10 with none listed and 5 with unreadable sites, spread across the cities and categories.
  - The owner picks low, medium or high for fit and for opportunity, plus the correct status, without seeing the AI's answer **[call]**.
  - The main result is how often the status matches. There is no pass mark until the tuning set shows what is realistic; it is then fixed before the final 20 are run **[call]**.
  - The list and form are ready during milestone 1. If labels are late, milestone 3 goes ahead of milestone 2.
- **Evidence:** a person checks a sample of claims against their sources.
- **Duplicates:** a separate set of synthetic matching and non-matching pairs.
- **Attacks:** fictional web pages containing prompt injection, unsafe redirects and malicious HTML.

| Measure | Target |
|---|---|
| Valid structured output after retries | at least 99% |
| Factual claims backed by evidence | at least 95% |
| Duplicates left in the test set | under 2% |
| Cross-workspace access, unapproved sends | zero |
| Recovery after killing the worker mid-run | no lost or repeated results |

Agreement with the owner's labels, cost per lead and time per lead are also reported. Results are published even when a target is missed, with the sample size and its limits.

Automated tests use a fake AI provider with saved answers, so CI is free and repeatable. Quality runs use the real provider and are started by hand.

## 9. AI provider and cost

One small interface with two implementations: the real provider and the fake one. The model name comes from configuration. Every call records model, prompt version, tokens, time and estimated cost.

Each campaign has a hard spending limit. Before each call the worker reserves the largest possible cost, so parallel leads cannot overshoot. At the limit the campaign pauses and says why.

**Decided by the owner:** start on a hosted free quota. Any paid run needs its cost shown first and an explicit yes.

**[call]** Gemini is the first candidate, because the owner's SimplifIQ project already used it. Its current free limits, data-use terms and tool support must be checked before milestone 1 starts. If they don't fit, another free provider takes its place behind the same interface. Because a free provider may use submitted data, only public business information and the service profile are sent, never account details or notes. Lead concurrency starts at 1 and rises only if the quota allows. Reaching a daily quota pauses the campaign, and it can be resumed later.

## 10. Public demo

A hosted, read-only demo with a ready-made campaign of about 12 **fictional** businesses. Visitors can explore every screen and replay a recorded run. It makes no AI calls, needs no worker and has registration switched off.

It hosts the real web app, API and database, not a static copy **[call]**. "View demo" opens a guest session, and the API and a read-only database role both refuse changes. Visitors see finished drafts and approvals but can't create them. Replay uses the run events the worker stores from milestone 1.

The results are produced by the real pipeline reading fictional websites kept in the repo, and are labelled as fictional. The full product runs locally with Docker Compose. A README covers architecture, trade-offs, results and limits.

## 11. Milestones

Each ends with something that can be shown.

1. **Thin path.** Login, service profile, campaign, CSV and manual entry, duplicates, research, evidence, scoring, dashboard and lead detail. Includes workspace separation, fetcher safety and spending limits from the start. *Done when:* a 10-row CSV becomes scored leads with checkable evidence.
2. **Proof.** Labelled set, quality runner, rubric tuning, Quality screen. *Done when:* one command produces the results table.
3. **Resilience.** Crash recovery, retries with backoff, pause, resume, cancel, run history. *Done when:* killing the worker mid-campaign loses and repeats nothing.
4. **Full journey.** Opportunities, drafts, approval, simulated send, stage board, notes, OpenStreetMap discovery, Langfuse tracing. *Done when:* all ten steps in the PRD's definition of success work.
5. **Show it.** Fictional demo, hosting, README, short walkthrough. *Done when:* a stranger can use the link without help.

## 12. Left to the builder

Folder layout within the SAD's module boundaries, exact table columns, rubric wording, prompts, libraries for HTML extraction and name matching, chart and visual details, and test layout.
