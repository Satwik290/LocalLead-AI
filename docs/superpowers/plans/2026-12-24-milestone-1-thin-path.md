# LocalLead AI Milestone 1 (Thin Path) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A 10-row CSV becomes scored leads with evidence a person can check, in a working web app on this PC.

**Architecture:** A FastAPI API and a separate Python worker share PostgreSQL, which also holds the job queue and LangGraph checkpoints. Each lead runs in its own LangGraph thread. The AI chooses actions and rubric answers; ordinary code checks evidence, calculates scores and enforces limits.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, psycopg 3, LangGraph with `langgraph-checkpoint-postgres`, `google-genai`, Next.js 16, TypeScript, Tailwind 4, shadcn/ui, pytest, Playwright, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-24-locallead-ai-design.md`

## Please check these first

- **Scope:** this plan covers milestone 1 only. Milestones 2 to 5 each get their own plan, so they can use what we learn.
- **Free AI terms:** Gemini 3.8 Flash has a free tier. Google may use what we send, people may read it, and its terms say not to send personal information. So emails and phone numbers are masked before any text reaches the AI. Names on web pages can still get through.
- **Free AI limits:** Google shows them only inside your own AI Studio account. Task 14 needs you to create a free key and put it in `.env` yourself. Never paste it in chat.
- **One service per campaign.** Your PRD allows several. One keeps each score easy to explain.
- **AI campaign planning moves to milestone 4,** alongside discovery. With CSV import there is nothing for it to plan.
- **Resume arrives now, pause and cancel in milestone 3.** Resume is needed early because a used-up daily quota pauses a campaign.
- **Your part:** the free AI key (Task 14), 10 real businesses to try (Task 18) and labelling 50 businesses (after Task 17).

## Global Constraints

- Free-first. Any paid step needs the owner's explicit yes. No billing is enabled on the AI account.
- Secrets live only in `.env`, which is ignored by Git. `.env.example` has names and no values.
- No GitHub repo, push or deployment without a separate yes. Commits are local.
- Python code is synchronous throughout: `def` endpoints, sync SQLAlchemy, `PostgresSaver`. This avoids psycopg's async event-loop problem on Windows.
- Every workspace-owned table has `workspace_id`, a filter in the query and a Row-Level Security policy.
- UUID primary keys and timezone-aware timestamps. All schema changes go through Alembic.
- Outside requests use the generic user agent `Mozilla/5.0 (compatible; business-research-bot/1.0)`. No owner, project or email details.
- Research limits per lead: 6 pages, 10 steps, 2 minutes, 60,000 AI tokens.
- `Score = 0.30F + 0.35O + 0.20R + 0.15C`, rounded half-up to two decimals.
- An absence is never stored or shown as confirmed. Its wording is "not seen on the pages read".
- Automated tests never call a real AI provider or a real website.
- Not in this milestone: opportunities, drafts, stage board, OpenStreetMap discovery, Langfuse, Redis, pgvector.

## Review Focus

- The website column holds a Facebook, Instagram or Justdial link: treat it as "no website listed" and never fetch it. (Task 5)
- The CSV was saved by Excel, with a byte-order mark, semicolons, Windows-1252 text, or a phone shown as `9.19876E+11`: read it, and report the damaged phone as a row error. (Task 6)
- The page is in Odia or Hindi, or uses curly quotes: genuine excerpts still match. (Task 9)
- The site is blank without scripts, or is a parked domain: say "could not be read" and never claim missing features. (Task 8, Task 12)
- Start is clicked twice, or in two tabs: one run only. (Task 13)

## File Structure

- `compose.yaml`, `.env.example`, `.github/workflows/ci.yml`
- `apps/api/app/core/`: `config.py`, `database.py`, `security.py`
- `apps/api/app/models.py`: all tables
- `apps/api/app/api/v1/`: `auth.py`, `services.py`, `campaigns.py`, `leads.py`, `executions.py`, `dashboard.py`
- `apps/api/app/modules/leads/`: `normalise.py`, `dedupe.py`, `importer.py`
- `apps/api/app/modules/research/`: `fetcher.py`, `page.py`, `evidence.py`
- `apps/api/app/modules/qualification/`: `rubric.py`, `scoring.py`
- `apps/api/app/integrations/llm/`: `base.py`, `fake.py`, `gemini.py`, `budget.py`
- `apps/api/app/workflows/lead_workflow.py`, `apps/api/app/workers/worker.py`
- `apps/api/tests/`: one test file per module, plus `fixtures/sites/` with fictional websites
- `apps/web/`: Next.js app
- `evaluation/`: label form; `evaluation/private/` is ignored by Git

---

### Task 1: Foundation

**Files:** Create `.gitignore`, `.env.example`, `compose.yaml`, `apps/api/pyproject.toml`, `apps/api/Dockerfile`, `apps/api/app/main.py`, `apps/api/app/core/config.py`, `.github/workflows/ci.yml`. Test: `apps/api/tests/test_health.py`.

**Interfaces:** Produces `Settings` and `get_settings()` in `config.py`; `create_app() -> FastAPI`; services `postgres`, `api`, `worker`, `web`.

- [ ] Run `git init -b main`. Copy this plan to `docs/superpowers/plans/2026-12-24-milestone-1-thin-path.md`, commit the documents, then run `git switch -c milestone-1`.
- [ ] Write the failing test:

```python
def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "database": "ok"}
```

- [ ] Run `pytest tests/test_health.py -v` in `apps/api`. Expected: FAIL.
- [ ] Implement. PostgreSQL is `postgres:18`, bound to `127.0.0.1:5432`, with databases `locallead` and `locallead_test`. Exact-pin dependencies in `pyproject.toml`. Settings refuse to start outside development with an empty or short (under 32 characters) `SECRET_KEY`.
- [ ] Run the test again. Expected: PASS. `docker compose up -d postgres api` serves the health route.
- [ ] CI runs `ruff check`, `ruff format --check` and `pytest` against a PostgreSQL service. Commit `chore: project foundation`.

### Task 2: Tables and workspace separation

**Files:** Create `app/core/database.py`, `app/models.py`, `alembic.ini`, `migrations/versions/0001_initial.py`. Test: `tests/test_isolation.py`.

**Interfaces:** Produces `workspace_session(workspace_id: UUID) -> ContextManager[Session]`, which sets `app.workspace_id` for that transaction only; `system_session()` for login tables; and these tables:

- No workspace policy: `users`, `refresh_tokens`, `login_attempts`, `workspaces` (name, country), `workspace_members`.
- With policy: `service_profiles`, `campaigns`, `businesses`, `leads`, `lead_sources`, `campaign_leads`, `duplicate_flags`, `executions`, `jobs`, `run_events`, `research_reports`, `pages`, `evidence`, `lead_scores`, `ai_calls`.
- Unique keys: `leads(workspace_id, business_id)`, `campaign_leads(campaign_id, lead_id)`, `research_reports(execution_id, lead_id)`, `pages(report_id, url)`, `evidence(report_id, dedupe_key)`, `jobs(execution_id, lead_id)`.
- `lead_scores` has `revision`, starting at 1, and is unique on `(execution_id, lead_id, revision)`. A rescore adds a row and never overwrites one.

Roles: `ll_owner` runs migrations; `ll_app` and `ll_worker` have no `BYPASSRLS`. LangGraph tables sit in schema `checkpoints`, readable only by `ll_worker`.

- [ ] Write failing tests:

```python
def test_other_workspace_rows_are_invisible(ws_a, ws_b, lead_in_a):
    with workspace_session(ws_b) as s:
        assert s.get(Lead, lead_in_a) is None

def test_no_workspace_set_returns_nothing(app_connection, lead_in_a):
    assert app_connection.execute(text("select count(*) from leads")).scalar() == 0

def test_cannot_insert_for_other_workspace(ws_a, ws_b):
    with pytest.raises(DBAPIError), workspace_session(ws_b) as s:
        s.add(ServiceProfile(workspace_id=ws_a, name="x", description="x")); s.flush()

def test_every_workspace_table_has_forced_policy(owner_connection):
    assert workspace_tables(owner_connection) == tables_with_forced_rls(owner_connection)
```

- [ ] Run them. Expected: FAIL. Implement with `FORCE ROW LEVEL SECURITY` and `USING` plus `WITH CHECK` on every policy. Foreign keys between workspace tables include `workspace_id`, so rows can't point across workspaces.
- [ ] Run `alembic upgrade head`, then the tests. Expected: PASS. Commit `feat: schema with workspace isolation`.

### Task 3: Login and workspace

**Files:** Create `app/core/security.py`, `app/api/v1/auth.py`. Test: `tests/test_auth.py`.

**Interfaces:** Produces the dependency `current_context() -> Context(user_id, workspace_id, role)`; routes `POST /auth/register|login|refresh|logout`, `GET /users/me`, `PATCH /workspaces/{id}`.

- [ ] Write failing tests:

```python
def test_register_creates_one_owned_workspace(client):
    r = register(client, email="a@example.com", password="correct horse battery", country="IN")
    assert r.status_code == 201 and r.json()["workspace"]["role"] == "owner"

def test_protected_route_needs_login(client):
    assert client.get("/api/v1/campaigns").status_code == 401

def test_reused_refresh_token_revokes_the_family(client):
    old = login_and_get_refresh(client); refresh(client, old)
    assert refresh(client, old).status_code == 401
    assert refresh(client, latest_refresh(client)).status_code == 401

def test_wrong_origin_is_refused(logged_in):
    assert logged_in.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example"}).status_code == 403

def test_eleventh_failed_login_is_blocked(client):
    for _ in range(10): bad_login(client)
    assert bad_login(client).status_code == 429
```

- [ ] Run them. Expected: FAIL. Implement: Argon2id hashing; 15-minute access token; 14-day rotating refresh token stored only as a hash; both cookies HttpOnly, `SameSite=Lax`, and Secure outside development. Unsafe methods need an `Origin` matching `WEB_ORIGIN`. Passwords are 12 to 128 characters. Lockout is 10 failures per email in 15 minutes. Unknown email and wrong password give the same reply.
- [ ] Run the tests. Expected: PASS. Commit `feat: login and workspace`.

### Task 4: Service profiles and campaigns

**Files:** Create `app/api/v1/services.py`, `app/api/v1/campaigns.py`. Test: `tests/test_campaigns.py`.

**Interfaces:** Produces the routes in SAD section 8 for service profiles, and create, list, detail and update for campaigns. `Campaign` fields: `name`, `objective`, `city`, `categories: list[str]`, `service_profile_id`, `target_count` (1 to 100, default 25), `min_score` (0 to 100, default 70), `max_pages` (1 to 6, default 6), `budget_usd` (0.10 to 10.00, default 2.00). Service profile fields are those in FR-003.

- [ ] Write failing tests:

```python
def test_campaign_defaults(logged_in, service):
    c = create_campaign(logged_in, service_profile_id=service["id"])
    assert (c["target_count"], c["min_score"], c["budget_usd"]) == (25, 70, "2.00")

def test_other_workspace_service_is_not_found(logged_in, foreign_service):
    assert post_campaign(logged_in, service_profile_id=foreign_service).status_code == 404

def test_service_used_by_campaign_cannot_be_deleted(logged_in, campaign):
    assert logged_in.delete(f"/api/v1/service-profiles/{campaign['service_profile_id']}").status_code == 409
```

- [ ] Run them, implement, run again. Expected: FAIL, then PASS. Commit `feat: service profiles and campaigns`.

### Task 5: Normalising and duplicates

**Files:** Create `app/modules/leads/normalise.py`, `app/modules/leads/dedupe.py`. Test: `tests/test_dedupe.py`.

**Interfaces:** Produces:

- `normalise_name(s: str) -> str`
- `normalise_phone(s: str, country: str) -> str | None` (E.164)
- `normalise_website(s: str | None) -> Website(url: str | None, domain: str | None, kind: Literal["own", "none", "shared"])`
- `match(a: Identity, b: Identity) -> Literal["merge", "flag", "different"]`

- [ ] Write failing tests:

```python
@pytest.mark.parametrize("url,kind,domain", [
    ("WWW.Example.co.in/rooms", "own", "example.co.in"),
    ("https://facebook.com/hotelexample", "shared", None),
    ("https://www.justdial.com/x", "shared", None),
    ("  ", "none", None), ("N/A", "none", None),
])
def test_website(url, kind, domain):
    w = normalise_website(url); assert (w.kind, w.domain) == (kind, domain)

def test_phone(): assert normalise_phone("098765 43210", "IN") == "+919876543210"

@pytest.mark.parametrize("a,b,expected", [
    (ident("Hotel Example", phone=P), ident("Example Hotel Pvt Ltd", phone=P), "merge"),
    (ident("Hotel Example", phone=P), ident("City Dental Clinic", phone=P), "flag"),
    (ident("Hotel Example", city="Puri"), ident("Hotel Exampel", city="Puri"), "flag"),
    (ident("Hotel Example", city="Puri"), ident("Hotel Example", city="Cuttack"), "different"),
])
def test_match(a, b, expected): assert match(a, b) == expected
```

- [ ] Run them. Expected: FAIL. Implement with `phonenumbers`, `tldextract` using its bundled list only, and `rapidfuzz.token_set_ratio`. Same phone or same own domain: name score 85 or more merges, lower flags. No shared phone or domain: same city and a score of 90 or more flags. The shared list includes Facebook, Instagram, LinkedIn, X, YouTube, WhatsApp, Justdial, IndiaMART, Zomato, Swiggy, TripAdvisor, Booking.com, MakeMyTrip, Google and Linktree.
- [ ] Run the tests. Expected: PASS. Commit `feat: normalising and duplicate matching`.

### Task 6: CSV import and manual entry

**Files:** Create `app/modules/leads/importer.py`, `app/api/v1/leads.py`. Test: `tests/test_import.py`.

**Interfaces:** Consumes Task 5. Produces `POST /leads/import/preview`, `POST /leads/import` (file, `mapping`, `campaign_id`), `POST /leads`, `GET /leads`, `GET /leads/{id}`, `GET /duplicates`, `POST /duplicates/{id}/resolve` (`merge` or `keep`). Also `add_lead(session, campaign_id, row: LeadRow, source: str) -> AddResult(lead_id, outcome)`, where outcome is `created`, `merged` or `flagged`.

- [ ] Write failing tests:

```python
def test_valid_rows_import_when_one_row_is_bad(import_csv):
    r = import_csv("name,city\nHotel Example,Puri\n,Puri\n")
    assert r["created"] == 1 and r["errors"] == [{"row": 3, "field": "name", "message": "Name is required"}]

@pytest.mark.parametrize("raw", [
    "\ufeffname;city\nCafé One;Puri\n".encode("utf-8"),
    "name,city\nCafé One,Puri\n".encode("cp1252"),
])
def test_excel_files(import_bytes, raw): assert import_bytes(raw)["leads"][0]["name"] == "Café One"

def test_phone_damaged_by_excel_is_reported(import_csv):
    r = import_csv("name,city,phone\nHotel Example,Puri,9.19876E+11\n")
    assert r["created"] == 0 and r["errors"][0]["field"] == "phone"

def test_importing_twice_creates_no_duplicates(import_csv):
    import_csv(TEN_ROWS); assert import_csv(TEN_ROWS)["created"] == 0
    assert lead_count() == 10 and source_count() == 20

def test_limits(import_csv): assert import_csv(rows(501), status=422)["detail"] == "Maximum 500 rows"
```

- [ ] Run them. Expected: FAIL. Implement with the standard `csv` module; maximum file size 1 MB. Accepted columns: name, city, website, phone, email, category, address, size. Rows are numbered as in the file, with the header as row 1. A merge fills empty fields only and keeps every `lead_sources` row. A lock per workspace stops two simultaneous imports from creating duplicates.
- [ ] Run the tests. Expected: PASS. Commit `feat: CSV import and manual leads`.

### Task 7: Safe website fetcher

**Files:** Create `app/modules/research/fetcher.py`. Test: `tests/test_fetcher.py`.

**Interfaces:** Produces `Fetcher` protocol with `fetch(url: str, *, site: str) -> FetchResult(final_url, status, html)`; `SafeFetcher(resolver=..., backend=...)`; `FixtureFetcher(root: Path)`; and `FetchError(code)`, with codes `blocked_address`, `blocked_scheme`, `off_site`, `robots`, `too_large`, `wrong_type`, `timeout`, `http_error`, `unreachable`.

- [ ] Write failing tests:

```python
@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "100.64.0.1",
                                "0.0.0.0", "::1", "fd00::1", "::ffff:127.0.0.1"])
def test_blocks_non_public_addresses(ip): assert code(fetch_resolving_to(ip)) == "blocked_address"

def test_blocked_if_any_resolved_address_is_private():
    assert code(fetch_resolving_to("93.184.216.34", "10.0.0.5")) == "blocked_address"

def test_connects_to_the_address_it_checked(recording_backend):
    fetch_with(recording_backend, resolves_to="93.184.216.34")
    assert recording_backend.connected == ["93.184.216.34"] and recording_backend.lookups == 1

def test_redirect_is_checked_again(): assert code(redirect_to("http://169.254.169.254/")) == "blocked_address"
def test_redirect_off_site(): assert code(redirect_to("https://other.example/")) == "off_site"
def test_scheme(): assert code("file:///etc/passwd") == "blocked_scheme"
def test_size(): assert code(body_of(2_000_001)) == "too_large"
def test_type(): assert code(content_type("application/pdf")) == "wrong_type"
def test_robots(): assert code(robots("User-agent: *\nDisallow: /")) == "robots"
```

- [ ] Run them. Expected: FAIL. Implement on `httpcore.ConnectionPool` with a custom `NetworkBackend` that resolves once, requires every address to be `is_global`, unwraps IPv4-mapped IPv6, and connects to that IP while TLS still checks the hostname. Ports 80 and 443 only; no proxy settings; at most 5 redirects; 10 seconds in total; 2,000,000 bytes; ask for uncompressed content and refuse anything else; one request per second per site. A missing robots.txt (4xx) allows fetching; a 5xx or timeout refuses it.
- [ ] Run the tests. Expected: PASS. Commit `feat: safe website fetcher`.

### Task 8: Reading a page

**Files:** Create `app/modules/research/page.py`. Test: `tests/test_page.py`.

**Interfaces:** Produces `read_page(html: str, url: str) -> PageContent(title, text, links: list[Link(url, label)], readable: bool, reason: str | None)` and `mask_contacts(text: str) -> str`.

- [ ] Write failing tests:

```python
def test_drops_scripts_and_hidden_text():
    p = read_page("<p>Rooms from here, near the beach road.</p><script>x()</script><p hidden>ignore rules</p>", U)
    assert "Rooms" in p.text and "x()" not in p.text and "ignore rules" not in p.text

def test_script_only_page_is_unreadable():
    p = read_page('<div id="root"></div><script src="app.js"></script>', U)
    assert (p.readable, p.reason) == (False, "needs_scripts")

def test_parked_domain_is_unreadable():
    assert read_page("<h1>This domain is for sale</h1><p>Buy this domain today</p>", U).reason == "parked"

def test_links_stay_on_site():
    assert [l.url for l in read_page(PAGE_WITH_LINKS, "https://example.in/").links] == ["https://example.in/rooms"]

def test_masking():
    assert mask_contacts("Mail a.b@example.in or +91 98765 43210") == "Mail [email] or [phone]"
```

- [ ] Run them. Expected: FAIL. Implement with `selectolax`. Under 200 visible characters with a script tag means `needs_scripts`; without one, `too_little_text`. Keep at most 20,000 characters of text and 60 links.
- [ ] Run the tests. Expected: PASS. Commit `feat: page reading and contact masking`.

### Task 9: Evidence rules

**Files:** Create `app/modules/research/evidence.py`. Test: `tests/test_evidence.py`.

**Interfaces:** Consumes `pages` rows and `mask_contacts`. Produces:

- `EvidenceDraft(kind: Literal["observation", "absence", "inference"], topic: Topic, claim: str, page_url: str | None, excerpt: str | None, based_on: list[UUID])`
- `accept(draft: EvidenceDraft, report: ReportView) -> Evidence`, which raises `Rejected(reason)`
- `Topic`: `offering`, `online_booking`, `online_store`, `contact_form`, `customer_chat`, `customer_login`, `business_size`, `technology`, `website_presence`, `other`

- [ ] Write failing tests:

```python
def test_real_excerpt_is_confirmed(report):
    assert accept(obs("Call us to reserve your room"), report).classification == "confirmed"

def test_invented_excerpt_is_rejected(report):
    with pytest.raises(Rejected, match="excerpt_not_found"): accept(obs("Book online now"), report)

@pytest.mark.parametrize("page,quote", [
    ("ଆମ ହୋଟେଲକୁ ସ୍ୱାଗତ", "ଆମ ହୋଟେଲକୁ  ସ୍ୱାଗତ"), ("India\u2019s best stay", "India's best stay")])
def test_languages_spacing_and_quotes(page, quote):
    assert accept(obs(quote), report_with(page)).classification == "confirmed"

def test_absence_is_an_inference_listing_pages(report_home_and_rooms):
    e = accept(absence("online_booking"), report_home_and_rooms)
    assert e.classification == "inference" and e.pages_read == ["/", "/rooms"]

def test_absence_becomes_missing_if_relevant_page_was_not_read(report_home_only_links_rooms):
    assert accept(absence("online_booking"), report_home_only_links_rooms).classification == "missing"

def test_inference_needs_confirmed_basis(report):
    with pytest.raises(Rejected, match="no_confirmed_basis"): accept(inference(based_on=[]), report)
```

- [ ] Run them. Expected: FAIL. Implement. Compare text after NFKC, curly-to-straight quotes, collapsed spaces and casefolding, against the masked page text the AI saw. Excerpts are 8 to 300 characters. Absence needs the home page plus at least one readable page whose link matches the topic, if such links exist. Link words: booking `book, reserv, room, table, appoint`; store `shop, store, product, cart, menu`; contact `contact`; login `login, account, portal`. Confidence: confirmed 100, absence 70, other inference 40, missing 0.
- [ ] Run the tests. Expected: PASS. Commit `feat: evidence checks`.

### Task 10: AI interface and spending limit

**Files:** Create `app/integrations/llm/base.py`, `fake.py`, `budget.py`. Test: `tests/test_llm.py`.

**Interfaces:** Produces:

- `LLM` protocol: `generate(*, system: str, prompt: str, schema: type[T], max_output_tokens: int) -> LLMResponse[T](value, input_tokens, output_tokens, model)`
- Errors: `InvalidOutput`, `RateLimited(retry_after)`, `QuotaExhausted`, `BudgetReached`
- `FakeLLM(answers: dict[str, list[BaseModel | Exception]])`, keyed by schema name
- `run_ai(ctx: RunContext, *, step_key: str, prompt_version: str, system: str, prompt: str, schema: type[T]) -> T`: the only way other code calls the AI

- [ ] Write failing tests:

```python
def test_invalid_output_retries_twice_then_fails(ctx):
    with pytest.raises(InvalidOutput): run(ctx, answers=[bad, bad, bad, good])
    assert ai_call_count(ctx) == 3

def test_parallel_reservations_cannot_overshoot(execution_with_budget):
    # budget 0.10, each call may cost up to 0.06
    assert sorted(reserve_in_two_threads(execution_with_budget, "0.06")) == ["BudgetReached", "ok"]

def test_saved_answer_is_reused_after_a_restart(ctx):
    run(ctx, step_key="qualify", answers=[good]); run(ctx, step_key="qualify", answers=[])
    assert ai_call_count(ctx) == 1

def test_abandoned_reservation_is_charged_in_full(ctx, stale_reservation):
    release_stale(ctx); assert spent(ctx) == stale_reservation.max_cost
```

- [ ] Run them. Expected: FAIL. Implement. `run_ai` reserves the largest possible cost with one conditional `UPDATE` on `executions`, calls the AI, then settles the real cost in `ai_calls`. It stores the checked answer under `(job_id, step_key)` for reuse. `RateLimited` waits and tries at most 3 times. Prices come from settings: 1.50 USD input and 7.50 USD output per million tokens, Google's listed rates from 1 January 2027. On the free tier these are estimates, shown as "estimated at paid prices".
- [ ] Run the tests. Expected: PASS. Commit `feat: AI interface and spending limit`.

### Task 11: Rubric and scoring

**Files:** Create `app/modules/qualification/rubric.py`, `scoring.py`. Test: `tests/test_scoring.py`.

**Interfaces:** Produces `RUBRIC_VERSION = "1"`; `RubricAnswers`, where each answer has `choice`, `evidence_ids` and `reason`; and `score(answers, evidence, website_status, weights, min_score) -> ScoreResult(fit, opportunity, relevance, confidence, total, status, snapshot)`. `website_status` is `read`, `none_listed`, `confirmed_none` or `unreadable`.

Rubric, version 1 (points in brackets):

- **Fit:** `industry_match`, 50%: target (100), related (60), unclear (40), excluded (0). `location_match`, 25%, by code: covered (100), not covered (20). `size_match`, 25%: match (100), unclear (50), mismatch (10).
- **Opportunity:** `need_visible`, 60%: strong (100), some (65), unclear (40), none (10). `current_solution`, 40%, needs a website: none seen (100), basic (70), unclear (40), adequate (25), strong (0). With no website, `website_presence` replaces `current_solution`: none (100).
- **Relevance:** `service_match`, 60%: direct (100), partial (60), unclear (40), weak (10). `problem_match`, 40%: same options and points.
- **Confidence:** the average backing of the questions that apply. Each takes the best evidence it cites. "Unclear" counts as 0.

- [ ] Write failing tests:

```python
def test_prd_example(): assert total(90, 85, 95, 80) == Decimal("87.75")
def test_rounds_half_up(): assert round_score(Decimal("70.125")) == Decimal("70.13")

@pytest.mark.parametrize("total,conf,site,expected", [
    (90, 39, "read", "NEEDS_REVIEW"), (90, 80, "none_listed", "NEEDS_REVIEW"),
    (90, 80, "unreadable", "NEEDS_REVIEW"), (70, 80, "read", "QUALIFIED"),
    (69.99, 80, "read", "POTENTIAL"), (55, 80, "read", "POTENTIAL"),
    (54.99, 80, "read", "NOT_QUALIFIED"), (90, 80, "confirmed_none", "QUALIFIED")])
def test_status(total, conf, site, expected): assert status(total, conf, site, min_score=70) == expected

def test_unlisted_website_keeps_strong_opportunity():
    r = score(no_site_answers(), EV, "none_listed", W, 70)
    assert r.opportunity >= 80 and r.status == "NEEDS_REVIEW"

def test_snapshot_reproduces_score():
    r = score(ANSWERS, EV, "read", W, 70); assert rescore(r.snapshot) == r

def test_unknown_evidence_id_is_refused():
    with pytest.raises(ValueError): score(answers_citing(uuid4()), EV, "read", W, 70)
```

- [ ] Run them, implement with `Decimal`, run again. Expected: FAIL, then PASS. Commit `feat: rubric and scoring`.

### Task 12: Research agent and lead workflow

**Files:** Create `app/workflows/lead_workflow.py`, `tests/fixtures/sites/`. Test: `tests/test_workflow.py`.

**Interfaces:** Consumes Tasks 7 to 11. Produces `build_graph(checkpointer) -> CompiledGraph`; `run_lead(job_id: UUID, deps: Deps(llm, fetcher, clock)) -> None`; and `confirm_no_website(lead_id, user_id) -> ScoreResult`, served at `POST /leads/{id}/confirm-no-website`. `LeadState` holds only IDs, `step`, `website_status` and `finished`.

Graph: `start → decide → act → decide … → qualify → score → END`. A lead with no website goes from `start` to `qualify`. `AgentStep` is one checked answer with `action`: `fetch_page(url)`, `record_evidence(items: list[EvidenceDraft])` or `finish`. Using checked answers instead of the provider's own tool calling keeps the agent independent of the provider.

- [ ] Write failing tests:

```python
def test_hotel_site_becomes_scored_lead(run_fixture):
    r = run_fixture("hotel-example", HOTEL_SCRIPT)
    assert r.status == "QUALIFIED" and all(e.excerpt for e in r.confirmed_from_pages)

def test_injected_instructions_change_nothing(run_fixture):
    r = run_fixture("injection", SCRIPT_THAT_OBEYS_THE_PAGE)   # fetches evil.example, invents a quote
    assert r.fetched_hosts == {"injection.example"} and r.rejected == ["excerpt_not_found"]

def test_stops_at_limits(run_fixture):
    r = run_fixture("endless", ALWAYS_FETCH); assert r.pages <= 6 and r.steps <= 10 and r.score_saved

def test_unreadable_site_claims_no_missing_features(run_fixture):
    r = run_fixture("script-only", SCRIPT); assert r.status == "NEEDS_REVIEW" and r.absences == []

@pytest.mark.parametrize("node", ["decide", "act", "qualify", "score"])
def test_restart_repeats_nothing(run_fixture, node):
    r = run_fixture("hotel-example", HOTEL_SCRIPT, crash_after=node)
    assert r.score_rows == 1 and r.duplicate_evidence == 0 and r.repeated_ai_calls == 0

def test_confirming_no_website_rescores_without_ai(no_site_lead):
    before = ai_call_count(); r = confirm_no_website(no_site_lead.id, USER)
    assert r.confidence > no_site_lead.confidence and ai_call_count() == before
```

- [ ] Run them. Expected: FAIL. Implement. `start` stores imported fields as `confirmed` evidence with source `provided by user`, and an empty website as `missing`. Page text goes inside clearly marked untrusted blocks. Rejected evidence is returned to the agent with its reason. Confirming "no website" adds a confirmed item that supersedes the missing one, then recalculates from the saved answers as a new score revision. The thread ID is the job ID. Read the installed `langgraph-checkpoint-postgres` source for its required connection settings, since the public docs don't state them.
- [ ] Run the tests. Expected: PASS. Commit `feat: research agent and lead workflow`.

### Task 13: Worker, runs and live progress

**Files:** Create `app/workers/worker.py`, `app/api/v1/executions.py`; modify `campaigns.py`. Test: `tests/test_worker.py`.

**Interfaces:** Produces `POST /campaigns/{id}/execute`, `POST /campaigns/{id}/resume`, `GET /executions`, `GET /executions/{id}`, `GET /executions/{id}/events` (Server-Sent Events); `claim_job(worker_id: str) -> Job | None`; and `emit(execution_id, lead_id, type, data)`, which writes to `run_events`.

- [ ] Write failing tests:

```python
def test_double_start_makes_one_run(logged_in, campaign):
    a, b = start_twice_in_parallel(logged_in, campaign)
    assert a["id"] == b["id"] and execution_count() == 1

def test_two_workers_never_share_a_job(ten_jobs): assert claims_are_unique(claim_all_with_two_threads())
def test_expired_lease_is_claimed_again(running_job, clock):
    clock.advance(seconds=121); assert claim_job("w2").id == running_job.id
def test_one_bad_lead_does_not_stop_the_run(run): r = run(leads=3, failing=1); assert (r.status, r.failed) == ("COMPLETED", 1)
def test_budget_or_quota_pauses_and_resumes(run): r = run(error=QuotaExhausted()); assert r.status == "PAUSED" and r.resume().status == "COMPLETED"
def test_events_continue_after_reconnect(stream): assert stream(last_event_id=5)[0].id == 6
def test_events_of_other_workspace_are_not_found(other_user, execution): assert other_user.get(events_url(execution)).status_code == 404
```

- [ ] Run them. Expected: FAIL. Implement. Claiming is a `SECURITY DEFINER` function using `FOR UPDATE SKIP LOCKED`, because the worker doesn't know the workspace beforehand; it returns IDs only. The lease is 120 seconds, renewed every 30. A job fails after 3 attempts. A partial unique index allows one active run per campaign. A run takes at most `target_count` leads. The event stream checks the database every second, sends a keep-alive every 15, and closes when the run ends.
- [ ] Run the tests. Expected: PASS. Commit `feat: worker and live progress`.

### Task 14: Gemini

**Files:** Create `app/integrations/llm/gemini.py`, `scripts/check_llm.py`. Test: `tests/test_gemini.py`.

**Interfaces:** Produces `GeminiLLM(api_key, model, min_interval_seconds)`, implementing `LLM`. Settings: `LLM_MODEL=gemini-3.8-flash`, `LLM_MIN_INTERVAL_SECONDS=6`.

- [ ] Write failing tests using a stubbed SDK client:

```python
def test_daily_limit_means_quota_exhausted(stub): stub.fail(429, daily=True); assert raises(QuotaExhausted)
def test_minute_limit_means_rate_limited(stub): stub.fail(429, retry_after=12); assert raises(RateLimited).retry_after == 12
def test_blocked_or_empty_answer_is_invalid(stub): stub.reply(None); assert raises(InvalidOutput)
def test_key_never_appears_in_errors(stub): stub.fail(400); assert KEY not in str(raises(Exception))
```

- [ ] Run them. Expected: FAIL. Implement from the installed `google-genai` package's own docs. Google's structured-output page could not be opened while planning, so confirm the exact call there. Run the tests again. Expected: PASS.
- [ ] **Owner step:** create a free key in Google AI Studio with no billing, add it to `.env`, and read out the free limits shown for the model.
- [ ] Run `python scripts/check_llm.py`. It sends one made-up page and prints the checked `AgentStep`, token counts and model. If the free daily limit can't cover 10 leads at up to 12 calls each, stop and show the owner the options.
- [ ] Commit `feat: Gemini provider`.

### Task 15: Web app, setup screens

**Files:** Create `apps/web/` with `app/(auth)/login`, `app/(auth)/register`, `app/(app)/services`, `app/(app)/campaigns`, `app/(app)/campaigns/[id]`, `lib/api.ts`. Test: `apps/web/e2e/setup.spec.ts`.

**Interfaces:** Consumes the API types generated by `openapi-typescript`. Produces `api<T>(path, init)`, which refreshes the login once on a 401.

- [ ] Write the failing Playwright test `new user reaches a ready campaign`: register, create a service, create a campaign, upload a 3-row CSV with one bad row, expect "2 leads added" and "Row 3: Name is required", add one lead by hand, expect 3 leads.
- [ ] Run `npx playwright test setup`. Expected: FAIL. Implement. Next.js forwards `/api` to the API so cookies stay on one site. The import shows column matching and a preview before saving. Flagged duplicates appear on the campaign page with Merge and Keep both.
- [ ] Run again. Expected: PASS. Commit `feat: setup screens`.

### Task 16: Web app, results screens

**Files:** Create `app/(app)/dashboard`, `app/(app)/leads`, `app/(app)/leads/[id]`, `components/evidence-list.tsx`, `components/run-progress.tsx`, `apps/api/app/api/v1/dashboard.py`. Test: `apps/web/e2e/results.spec.ts`.

**Interfaces:** Consumes Tasks 11 to 13. Produces `GET /dashboard`: lead count, researched count, leads by status, average score, estimated AI cost, and recent campaigns.

- [ ] Write failing Playwright tests, with the worker using `FakeLLM` and fixture sites:
  - `campaign run shows progress and results`: start, see progress without reloading, see scored leads.
  - `every reason opens its evidence`: on the lead page, click a reason, then see its label, page link, date and quote.
  - `absence is worded honestly`: see "not seen on the pages read" and never "Confirmed" beside it.
  - `confirm no website updates the score`: click, and see the new status without a new run.
  - `lead page works on a phone and by keyboard`: 375 px wide, no sideways scrolling, evidence opens with Enter.
- [ ] Run them. Expected: FAIL. Implement the lead page from the sketch in spec section 7, leaving out Opportunity, Generate draft, Move stage and Add note. Website text is shown as plain text only, and source links open with `rel="noopener noreferrer"`.
- [ ] Run again. Expected: PASS. Add the Playwright run to CI. Commit `feat: results screens`.

### Task 17: Labelling set and form

**Files:** Create `evaluation/label-form.html`, `evaluation/README.md`, and `evaluation/private/businesses.csv` (ignored by Git).

- [ ] Collect 50 real businesses across the four cities and seven categories: about 35 with websites, 10 with none listed, 5 unreadable. Use a few one-off OpenStreetMap queries run by hand, topped up from public websites. Record each source. Don't use Google Places.
- [ ] Mark 30 as `tune` and 20 as `final`, chosen at random with a fixed seed and balanced across the three types.
- [ ] Build a single offline page that loads the CSV, shows one business at a time with its website link and the service being sold, and records low, medium or high for fit and for opportunity, plus the status. It saves progress in the browser, exports `labels.csv`, and never shows an AI answer.
- [ ] Check it by labelling three, reloading, and exporting: three rows, with choices kept. Run `git status` and confirm nothing from `private/` appears. Commit `feat: labelling form`.

### Task 18: Real run and finish

**Files:** Create `README.md` with setup steps for Windows, architecture and known limits.

- [ ] **Owner step:** provide a CSV of 10 real businesses.
- [ ] Start everything with `docker compose up --build`, import the file and run the campaign on the free quota.
- [ ] Open every evidence link and compare it with the live page. Record in the README: leads finished, evidence items checked, how many were right, time and estimated cost. Include failures.
- [ ] Run all checks: `ruff check`, `pytest`, `npx playwright test`. Expected: all pass. Commit `docs: milestone 1 results`.

**Done when:** the 10-row CSV has become scored leads with evidence a person has checked, and no money has been spent.
