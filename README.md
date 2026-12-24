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

Without a key everything works except research: the worker logs why and stops.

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

## How it is built

| Part | What it does |
|---|---|
| `apps/web` | Next.js screens. Forwards `/api` to the API, so login cookies stay on one site |
| `apps/api` | FastAPI: accounts, campaigns, imports, results, live progress |
| worker | Takes one lead at a time from a PostgreSQL queue and runs its research |
| PostgreSQL | Data, the queue and the research checkpoints |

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
- No cancel button, run history screen, drafts, approvals or business discovery yet.
- The AI cost shown is an estimate from list prices.
- A run researches only leads that have no score in that campaign yet.
- Duplicates cannot be merged while research on either one is unfinished.
- One worker handles one lead at a time.
- The masking is pattern-based and can miss unusual ways of writing contacts.

## Results

First real run, 24 December 2026, on the free tier of `gemini-3.6-flash`. It is **not finished**.

| | |
|---|---|
| Businesses imported | 10 |
| Finished | 4, then the daily free quota ran out |
| Successful AI calls | 16 (about 20 seconds each) |
| Time until the pause | 7 minutes |
| Estimated cost at list prices | $0.10 (nothing was charged) |
| Outcome of the 4 | 1 qualified, 3 need review |
| Quotes checked against the live pages | 4 of 4 found |
| "Not seen" claims | Not yet checked by a person |
| Failures | 1 website timed out and was reported as unreadable |

So the free quota covers roughly 4 businesses a day. The 50-business set in `evaluation/` is
not labelled yet, so how good the judgement is has not been measured. Automated tests use a
scripted stand-in for the AI: they show the pipeline works, not how well the model judges.
