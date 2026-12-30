<div align="center">

<img src="docs/assets/hero.svg" alt="LocalLead AI banner: an animated scanner sweeps business nodes and lights up the matches" width="100%"/>

# LocalLead AI

### Find the local businesses worth pitching. Check every claim. Decide with evidence.

[![Next.js 16](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.3-7c3aed)](https://langchain-ai.github.io/langgraph/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![Gemini](https://img.shields.io/badge/Gemini-free%20tier-4285F4?logo=googlegemini&logoColor=white)](https://ai.google.dev)
[![Langfuse](https://img.shields.io/badge/Langfuse-tracing-0b0b0b)](https://langfuse.com)
[![License: MIT](https://img.shields.io/badge/license-MIT-22d3ee)](LICENSE)

**[Demo](#-try-the-demo) · [Quick start](#-quick-start) · [How it works](#-how-it-works) · [Agents](#-agents-and-orchestration) · [Architecture](#-architecture) · [Evidence rules](#-evidence-rules) · [Roadmap](#-roadmap) · [References](#-references)**

</div>

---

> **LocalLead AI** is an applied-AI prospecting tool. It reads a business's public website, asks an
> LLM a fixed set of questions, and keeps only the answers it can prove with a quote from the page.
> Code, not the model, turns those answers into a fit score. A person then decides who to contact.
> **Nothing is sent to any business.**

## ✨ At a glance

| | |
|---|---|
| 🔎 **Discover** | Import a CSV, type leads by hand, or load OpenStreetMap places per campaign |
| 🧭 **Research** | A LangGraph agent per lead reads pages, picks the next one, records evidence |
| 🧾 **Prove** | Every observation carries an excerpt that is checked against the live page |
| 📊 **Score** | A rubric in code, using `Decimal`. The model never sets the number |
| 🗂️ **Decide** | Stage board, notes, drafts that cite evidence, approval, simulated send |
| 🛡️ **Protect** | Row-level security per workspace, safe fetcher, masked contacts, spend caps |
| 🔭 **Observe** | Optional Langfuse tracing of every prompt and answer |
| ♻️ **Recover** | A killed worker resumes from its last finished step: nothing lost, nothing repeated |

---

## 🧠 How it works

<div align="center">
<img src="docs/assets/pipeline.svg" alt="Seven-step research pipeline with animated signal dots" width="100%"/>
</div>

<details open>
<summary><b>The loop, in plain words</b></summary>

1. **Import.** A CSV, a typed lead, or an OpenStreetMap place becomes a lead in a campaign.
2. **Read.** The worker fetches the home page through a safe fetcher (public addresses only).
3. **Choose.** The AI picks the next page to read, or records what it found.
4. **Cite.** Each observation must quote the page. Code checks the quote exists.
5. **Score.** Code turns the answers into points using the rubric. No AI call is needed to rescore.
6. **Decide.** A person moves the lead through the stages and approves any outreach draft.

</details>

### Lead lifecycle

Only people move leads. The worker never does.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NEW
    NEW --> RESEARCHED: worker finishes
    RESEARCHED --> QUALIFIED: person agrees
    QUALIFIED --> DRAFTED: draft written
    DRAFTED --> APPROVED: person approves
    APPROVED --> CONTACTED: simulated send
    CONTACTED --> REPLIED
    REPLIED --> MEETING
    MEETING --> WON
    NEW --> LOST
    RESEARCHED --> LOST
    QUALIFIED --> LOST
    CONTACTED --> LOST
```

---

## 🤖 Agents and orchestration

There is **one agent**: the research agent, run once per lead. Everything around it is ordinary code.

<div align="center">
<img src="docs/assets/orchestration.svg" alt="Animated view of the graph: start, a decide and act loop, then qualify and score, with the AI and checkpoints underneath" width="100%"/>
</div>

### Who calls the AI

| Call | When | What it may return | What code checks |
|---|---|---|---|
| **Research agent** (`decide`) | Each step of the loop | One action: `fetch_page`, `record_evidence` or `finish` | Same website only, quote is on the page, page and step limits |
| **Qualifier** (`qualify`) | Once, after the loop | An option and evidence ids for each of six rubric questions | Made-up ids are dropped; code does the scoring |
| **Draft writer** (not an agent) | When a person asks for a draft | Subject, body, cited evidence ids | Cites this lead's evidence, no links or contacts, length limit |

### The research workflow

The graph is in [`lead_workflow.py`](apps/api/app/workflows/lead_workflow.py).

| Node | Who works | What happens |
|---|---|---|
| `start` | Code | Saves imported facts as evidence and reads the home page |
| `decide` | AI | Sees the newest page, unread links, evidence and notes, then picks one action |
| `act` | Code | Reads the page or checks the evidence. A rejection becomes a note the agent sees next |
| `qualify` | Code, then AI | Re-checks "not seen" claims against all pages, then asks the rubric questions |
| `score` | Code | Turns the saved answers into points and a status |

If there is no readable website, `start` goes straight to `qualify`.

**Limits per lead:** 10 steps, 6 pages (a campaign can set fewer), 120 seconds of research, and
50,000 AI tokens for research out of 60,000. Scoring is never blocked by the token share.

### One turn of the loop

```mermaid
sequenceDiagram
    autonumber
    participant G as Graph
    participant B as Budget gate
    participant M as Model
    participant S as Website
    participant DB as PostgreSQL
    G->>B: decide (step n)
    B->>DB: saved answer for this step?
    B->>DB: reserve the largest possible cost
    B->>M: prompt, with page text marked untrusted
    M-->>B: one action
    B->>DB: record answer and real cost
    alt fetch_page
        G->>S: safe fetch
        G->>DB: store page, contacts masked
    else record_evidence
        G->>G: check each quote
        G->>DB: keep what passes
    end
    G->>DB: checkpoint
```

### When something goes wrong

| Problem | What the orchestration does |
|---|---|
| Answer does not match the schema | Asks again, three attempts in all |
| Provider refuses | Tries OpenRouter if a key is set; waits and retries; then **pauses the run** |
| Budget or daily quota reached | **Pauses the run** with the reason. A person resumes it |
| Any other error on a lead | Retries after 10 s and 60 s, then marks the lead failed |
| Worker dies | Another worker claims the job after the lease ends and continues from the checkpoint |
| Person pauses or cancels | The graph stops before its next node |

---

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph Browser
        UI[Next.js 16<br/>screens and board]
    end
    subgraph Server
        API[FastAPI<br/>accounts, campaigns,<br/>imports, live progress]
        WK[Worker<br/>one lead at a time]
        GR[LangGraph<br/>one thread per lead]
    end
    subgraph Data
        PG[(PostgreSQL<br/>data, queue,<br/>checkpoints, RLS)]
    end
    subgraph Outside
        LLM[Gemini<br/>free tier]
        FB[OpenRouter<br/>backup model]
        OSM[OpenStreetMap<br/>extract]
        SITES[Business websites<br/>untrusted]
        LF[Langfuse<br/>optional tracing]
    end

    UI -- "/api forwarded" --> API
    API --> PG
    WK -- claims a job --> PG
    WK --> GR
    GR -- fetch --> SITES
    GR -- questions --> LLM
    LLM -. refused .-> FB
    GR -. traces .-> LF
    OSM -- loaded by command --> PG
```

| Part | What it does |
|---|---|
| `apps/web` | Next.js screens. Forwards `/api` to the API, so login cookies stay on one site |
| `apps/api` | FastAPI: accounts, campaigns, imports, results, live progress |
| `apps/api/app/modules/leads` | CSV import, normalising, duplicate matching, stages |
| `apps/api/app/modules/research` | The LangGraph research agent |
| `apps/api/app/modules/qualification` | The rubric and scoring in code |
| `apps/api/app/modules/outreach` | Opportunities, drafts, approval, simulated send |
| `apps/api/app/modules/discovery` | OpenStreetMap loader and per-campaign "Find businesses" |
| `apps/api/app/modules/quality` | Labelled-set runner and the Quality screen |
| worker | Takes one lead at a time from a PostgreSQL queue |
| PostgreSQL | Data, the queue and the research checkpoints |

### Recovery sequence

A lead whose worker is killed is picked up after its **2-minute lease** and continues from its last
finished step.

```mermaid
sequenceDiagram
    autonumber
    participant W1 as Worker A
    participant DB as PostgreSQL
    participant W2 as Worker B
    W1->>DB: claim lead (lease 120 s)
    W1->>DB: save checkpoint after step 2
    Note over W1: process killed
    W2->>DB: lease expired, claim lead
    DB-->>W2: last checkpoint (step 2)
    W2->>DB: continue from step 3, no repeats
```

---

## 🛡️ Evidence rules

These rules are the heart of the project. They are enforced in code, and the tests check them.

| Rule | Why it matters |
|---|---|
| 🧮 **The AI never sets the score.** It answers fixed questions and cites evidence; code does the maths | Numbers stay explainable and reproducible |
| 🔗 **Quotes are checked.** An observation is kept only if its excerpt is on the page | A claim without a source cannot reach a person |
| 🔍 **"Not found" means "not seen on the pages read"** | Absence on one page is never presented as a fact |
| 🧱 **Websites are untrusted.** Public addresses only, pinned after the check, robots.txt obeyed, size and time limited | A hostile page cannot reach internal services or steer the run |
| 🙈 **Emails and phone numbers are masked** before text reaches the AI | Free tiers may be read by people; contacts stay private |
| 💸 **Spending is reserved before each call.** A run pauses when a budget or quota is reached | No surprise bills |
| 🏢 **Workspaces are separated by the database** (row-level security), not only by code | One customer's rows cannot leak into another's |

---

## 🎬 Try the demo

A read-only copy with 12 **made-up** businesses. No AI key, no worker, nothing to set up inside it.
The research is the real pipeline reading made-up websites; the AI's answers are scripted.
See the [walkthrough with screenshots](docs/walkthrough.md). It runs on your own computer.

![Demo dashboard](docs/assets/demo/2-dashboard.png)

Copy `.env.demo.example` to `.env.demo`, fill the blanks with long random letters and digits, then:

```powershell
docker compose --env-file .env.demo -f compose.demo.yaml up -d --build
```

Open <http://localhost:3200> and press **View demo**.

To rebuild the demo data, run `down -v` with the same file options, then `up` again.

---

## 🚀 Quick start

**You need:** Docker Desktop, and a free [Google AI Studio](https://aistudio.google.com) key
(do **not** enable billing).

```mermaid
flowchart LR
    A[Copy .env.example to .env] --> B[Add passwords,<br/>SECRET_KEY, LLM_API_KEY]
    B --> C[docker compose up -d --build]
    C --> D[Open localhost:3000]
    D --> E[Create account, service,<br/>campaign, import CSV]
    E --> F[Press Start research]
```

1. Copy `.env.example` to `.env`. Fill in the database passwords and a long random `SECRET_KEY`.
2. Put your free key in `.env` as `LLM_API_KEY`. **Never commit `.env`.**
3. Run `docker compose up -d --build`.
4. Open <http://localhost:3000>, create an account, describe a service, create a campaign, import a
   CSV (name and city are required) and press **Start research**.

> 💡 Without a key everything works **except research**. The worker logs why and stops.

**Optional backup model:** add a free [OpenRouter](https://openrouter.ai) key as
`OPENROUTER_API_KEY`. It is used only when Gemini refuses. Free providers may keep or train on what
is sent: public page text with contacts masked, and your service profile.

---

## 🗺️ Find businesses on OpenStreetMap

1. Download a regional extract (`.osm.pbf`) from [Geofabrik](https://download.geofabrik.de) in a
   browser. The site does not allow scripts to fetch these files.
2. With the app running and the setup under *Work on it* done, from `apps/api`:

```powershell
.venv\Scripts\python -m app.discovery load path\to\region-latest.osm.pbf --country IN
```

It prints how many cities and towns it found and the number of businesses per category, and replaces
what was loaded for that country before. Each campaign then has a **Find businesses** button.

Cities come from the map file itself. Each business goes to the nearest city (within 20 km) or town
(within 8 km); one out of reach of both is left out. So city edges are approximate. A city has one
spelling (the map's local name if in Latin letters, else its English one), and two towns with the
same name are treated as one. India's eastern zone (December 2026 extract) loaded 18,705 businesses
in 543 cities and towns in about 12 seconds on a Windows 11 PC.

Limits: a whole-country file has not been tried and may need more than 10 GB of memory, so prefer
zone extracts. Check the file and `--country` before loading: any extract with cities replaces that
country's places. Accented names must be typed with their accents.

> ⚖️ Data © OpenStreetMap contributors, under the [ODbL](https://opendatacommons.org/licenses/odbl/).
> Check the share-alike terms before publishing any of it.

---

## 🔭 See each AI call

Add `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` from a free [Langfuse](https://langfuse.com)
project to `.env`, then restart. Every prompt and answer is then sent there. Without keys, nothing is.

---

## 🧪 Work on it

```powershell
cd apps/api
py -3.12 -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m pytest -q          # needs: docker compose up -d postgres
.venv\Scripts\ruff check .

cd ..\web
npm ci
npx playwright install chromium
npm run test:e2e                           # no AI calls, no real websites
```

`scripts/check_llm.py` sends one made-up page to the real provider, to prove the key works.

### Measure the judgement

Label the set first (see [`evaluation/README.md`](evaluation/README.md)). Empty
`OPENROUTER_API_KEY` so one model is used, then from `apps/api`:

```powershell
docker compose stop worker
.venv\Scripts\python -m app.quality tune --country IN
docker compose start worker
```

- A run that hits the daily quota **pauses**; the same command carries on later.
- If a lead fails, nothing is published until it succeeds, or you add `--accept-misses`.
- To publish how many claims are backed, write `yes` or `no` in the `backed` column of the claims
  file and run the command again.
- `tune --rescore` tries new weights on saved answers with **no AI calls**.
- `final` runs once, after the pass mark is saved in `evaluation/pass-mark.json`.

Totals appear on the Quality screen after the web app is rebuilt.

---

## 📈 Results

First real run on free tiers, **24 to 26 December 2026**. The first 4 businesses used
`gemini-3.6-flash` and then hit its daily quota. For the other 6, Gemini was often refusing, so most
calls went to the OpenRouter backup, `nvidia/nemotron-3.5-super-vl:free`.

| Measure | Result |
|---|---|
| Businesses imported | **10** |
| Finished | **10** |
| Outcome | **3 qualified**, 7 need review |
| Quotes checked against the live pages | **18 of 18** found |
| "Not seen" claims | *Not yet checked by a person* |
| Websites that could not be read | 2 |
| Cost | Nothing charged |

> 🧭 The run mixes two models, so it shows that the **pipeline works end to end**, not how well either
> model judges. The 50-business set in `evaluation/` is labelled, but its quality run is still in progress on the
> free daily quota, so judgement quality is **not measured yet**. Automated tests use a scripted stand-in for the AI: they prove the pipeline,
> not the model.

---

## ⚠️ Known limits

- Pages that need JavaScript are not rendered. They are reported as unreadable.
- OpenStreetMap lists only some businesses, often without contacts.
- Stages are moved by hand. Nothing moves a lead on its own.
- Sending is **simulated**. Recipients are the imported or typed email or phone. Contacts on websites
  are not collected.
- The AI cost shown is an estimate from list prices.
- A run researches only leads that have no score in that campaign yet.
- Duplicates cannot be merged while research on either one is unfinished.
- One worker handles one lead at a time.
- Masking is pattern-based and can miss unusual ways of writing contacts.

---

## 🗓️ Roadmap

Each milestone ends with something you can show. Plans live in
[`docs/superpowers/plans`](docs/superpowers/plans) and the design in
[`docs/superpowers/specs`](docs/superpowers/specs/2026-12-24-locallead-ai-design.md).


| # | Milestone | Status | Done when |
|---|---|---|---|
| 1 | **Thin path**: login, campaigns, CSV, research, evidence, scoring | ✅ Built | A 10-row CSV becomes scored leads with checkable evidence |
| 2 | **Proof**: labelled set, quality runner, rubric tuning, Quality screen | 🟡 50 labelled, quality run in progress | One command produces the results table |
| 3 | **Resilience**: crash recovery, retries, pause, resume, cancel, history | ✅ Built | Killing the worker mid-campaign loses and repeats nothing |
| 4 | **Full journey**: opportunities, drafts, approval, simulated send, board, notes, OSM discovery, Langfuse | ✅ Built | All ten steps of the success definition work |
| 5 | **Show it**: fictional demo and walkthrough, run locally | ✅ Built | Someone can clone the project and try the demo without help |

---

## 🧭 Tech stack

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white"/>
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white"/>
  <img alt="Playwright" src="https://img.shields.io/badge/tested%20with-Playwright-2EAD33?logo=playwright&logoColor=white"/>
  <img alt="Ruff" src="https://img.shields.io/badge/lint-Ruff-D7FF64?logo=ruff&logoColor=black"/>
  <img alt="Docker" src="https://img.shields.io/badge/run%20with-Docker-2496ED?logo=docker&logoColor=white"/>
  <img alt="Alembic" src="https://img.shields.io/badge/migrations-Alembic-6BA81E"/>
</p>

---

## 📚 References

**Models and AI**
- Google Gemini API and free tier: <https://ai.google.dev>
- OpenRouter (backup model routing): <https://openrouter.ai>
- LangGraph, stateful agent graphs with checkpoints: <https://langchain-ai.github.io/langgraph/>
- Langfuse, open-source LLM tracing: <https://langfuse.com>

**Platform**
- Next.js: <https://nextjs.org> · FastAPI: <https://fastapi.tiangolo.com>
- PostgreSQL row-level security: <https://www.postgresql.org/docs/current/ddl-rowsecurity.html>
- `SELECT … FOR UPDATE SKIP LOCKED` for queues: <https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE>

**Data**
- OpenStreetMap and the ODbL licence: <https://www.openstreetmap.org/copyright>
- Geofabrik regional extracts: <https://download.geofabrik.de>

**Project documents**
- Design spec: [`docs/superpowers/specs/2026-12-24-locallead-ai-design.md`](docs/superpowers/specs/2026-12-24-locallead-ai-design.md)
- Milestone plans: [`docs/superpowers/plans`](docs/superpowers/plans)
- Evaluation method: [`evaluation/README.md`](evaluation/README.md)
- Design system: [`DESIGN.md`](DESIGN.md) · Product: [`PRODUCT.md`](PRODUCT.md)

---

## ❓ FAQ

<details>
<summary><b>Does it send emails to businesses?</b></summary>

No. Sending is simulated. Nothing leaves the app.
</details>

<details>
<summary><b>Can the AI invent a claim?</b></summary>

It can propose one, but a claim is kept only if its quote is found on the page the agent actually read.
</details>

<details>
<summary><b>Does it cost money?</b></summary>

The default setup uses free tiers. Spending is reserved before each call and capped, and the cost
shown is an estimate from list prices.
</details>

<details>
<summary><b>Does it work outside India?</b></summary>

The data loader takes a `--country` flag and reads cities and towns from the map file, so any
country's extract can be loaded without editing anything.
</details>

<details>
<summary><b>Is my data shared?</b></summary>

Only public page text (with contacts masked) and your service profile go to the AI providers. If you
set Langfuse keys, prompts and answers also go there. Without keys, nothing is sent to Langfuse.
</details>

---

## 📌 Status

A **personal open-source project** built to show applied AI engineering. It is made to run locally; there is no hosted version. The code is
under the [MIT License](LICENSE). OpenStreetMap data stays under the ODbL.

<div align="center">

<sub>Built on evidence, not guesses · map data © OpenStreetMap contributors</sub>

</div>
