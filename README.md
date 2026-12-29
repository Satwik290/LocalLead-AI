# LocalLead AI

Finds local businesses worth pitching, researches their websites, shows the evidence for every
claim and scores the fit, so a person can decide whom to contact.

A personal project built to show applied AI engineering. Nothing is sent to any business.

## Run it on Windows

You need Docker Desktop.

1. Copy `.env.example` to `.env` and fill in the database passwords and `SECRET_KEY` with long
   random text.
2. Create a free API key in Google AI Studio (do not enable billing) and put it in `.env` as
   `LLM_API_KEY`. Never commit `.env`.
3. `docker compose up -d --build`
4. Open <http://localhost:3000>, create an account, describe a service, create a campaign,
   import a CSV (name and city are required) and press **Start research**.

Optional: put a free [OpenRouter](https://openrouter.ai) key in `.env` as `OPENROUTER_API_KEY`.
Its model is then used only when Gemini refuses. Free providers may keep or train on what is
sent: public page text with contacts masked, and your service profile.

Without a key everything works except research: the worker logs why and stops.

### Find businesses on OpenStreetMap

Download a regional extract (`.osm.pbf`) from [Geofabrik](https://download.geofabrik.de) in a
browser; the site does not allow scripts to fetch these files. Then, with the app running and the
setup under "Work on it" done, from `apps/api`:

```
.venv\Scripts\python -m app.discovery load path\to\region-latest.osm.pbf --country IN
```

It prints how many businesses it found per city and category, and replaces what was loaded for
that country before. The cities it looks in are in `app/modules/discovery/places.json`. Each
campaign then has a **Find businesses** button. The data is © OpenStreetMap contributors (ODbL);
check the licence's share-alike terms before publishing any of it.

### See each AI call

Put `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` from a free [Langfuse](https://langfuse.com)
project in `.env` and restart. Every prompt and answer is then sent there. Without keys, nothing
is.

### Work on it

```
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

`scripts/check_llm.py` sends one made-up page to the real provider to prove the key works.

### Measure the judgement

Label the set first (see `evaluation/README.md`), empty `OPENROUTER_API_KEY` so one model is used,
then run it from `apps/api`:

```
docker compose stop worker
.venv\Scripts\python -m app.quality tune --country IN
docker compose start worker
```

A run that hits the daily quota pauses; the same command carries on later. If a lead fails,
nothing is published until it succeeds, or you add `--accept-misses`. To publish how many claims
are backed, write yes or no in the `backed` column of the claims file and run the command again. `tune --rescore` tries
new weights on the saved answers with no AI calls. `final` runs once, after the pass mark is saved in
`evaluation/pass-mark.json`. Totals appear on the Quality screen after the web app is rebuilt.

## How it is built

| Part | What it does |
|---|---|
| `apps/web` | Next.js screens. Forwards `/api` to the API, so login cookies stay on one site |
| `apps/api` | FastAPI: accounts, campaigns, imports, results, live progress |
| worker | Takes one lead at a time from a PostgreSQL queue and runs its research |
| PostgreSQL | Data, the queue and the research checkpoints |

A lead whose worker is killed is picked up again after its 2-minute lease and carries on from its
last finished step. A run can be paused or cancelled between steps.

Research is a LangGraph thread per lead: read the home page, let the AI choose the next page or
record evidence, then judge and score. Choices worth explaining:

- **The AI never sets the score.** It answers fixed questions and cites evidence; code turns
  the answers into numbers. Confirming "there is no website" rescores with no AI call.
- **Quotes are checked.** An observation is kept only if its excerpt is on the page. "Not found"
  is recorded as *not seen on the pages read*, never as a fact.
- **Websites are untrusted.** The fetcher allows only public addresses, pins the address it
  checked, obeys robots.txt and limits size and time. Page text is shown to the AI as data.
- **Email addresses and phone numbers are masked** before text reaches the AI, because the free
  tier may be read by people.
- **Spending is reserved before each call**, and a run pauses when a budget or quota is reached.
- **Workspaces are separated by the database** (row-level security), not only by the code.

## Known limits

- Pages that need JavaScript are not rendered; they are reported as unreadable.
- OpenStreetMap lists only some businesses, often without contacts. Stages are moved by hand; nothing moves a lead on its own.
- Sending is simulated. Recipients are the imported or typed email or phone; contacts on websites
  are not collected.
- The AI cost shown is an estimate from list prices.
- A run researches only leads that have no score in that campaign yet.
- Duplicates cannot be merged while research on either one is unfinished.
- One worker handles one lead at a time.
- The masking is pattern-based and can miss unusual ways of writing contacts.

## Results

First real run on free tiers, 24 to 26 December 2026. The first 4 businesses used
`gemini-3.6-flash` and then hit its daily quota. For the other 6, Gemini was often refusing, so
most calls went to the OpenRouter backup, `nvidia/nemotron-3.5-super-vl:free`.

| | |
|---|---|
| Businesses imported | 10 |
| Finished | 10 |
| Outcome | 3 qualified, 7 need review |
| Quotes checked against the live pages | 18 of 18 found |
| "Not seen" claims | Not yet checked by a person |
| Websites that could not be read | 2 |
| Cost | Nothing charged |

The run mixes two models, so it shows that the pipeline works end to end, not how well either
model judges. The 50-business set in `evaluation/` is
not labelled yet, so how good the judgement is has not been measured. Automated tests use a
scripted stand-in for the AI: they show the pipeline works, not how well the model judges.
