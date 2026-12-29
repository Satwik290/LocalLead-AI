# Milestone 4c: OpenStreetMap discovery and Langfuse tracing

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (or superpowers:subagent-driven-development) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A campaign can pull real businesses for its city and categories from a downloaded OpenStreetMap extract, and every AI call can be seen in Langfuse.

**Architecture:** A command-line loader reads a `.osm.pbf` file into a shared `places` table; the campaign screen turns matching places into leads through the existing `importer.add_lead`. Tracing is a wrapper round the existing `LLM` interface, so every call passes one point, and it does nothing without keys.

**Tech Stack:** `osmium==4.4.0` (pyosmium), `langfuse==5.3.0`, both checked against the installed packages on 29 December 2026.

**Spec:** `docs/superpowers/specs/2026-12-24-locallead-ai-design.md` (5.8, 9, 11 item 4).

## Global Constraints

- Spec 5.8: "a downloaded regional extract, filtered to the four cities and target categories and loaded into a local table. Attribution is shown." No Google Places, no public Nominatim or Overpass.
- The app never downloads the extract. Geofabrik's robots.txt disallows `*.osm.pbf` for general clients; the owner downloads it in a browser.
- ODbL share-alike duties are checked against the licence text before any OSM-derived data is published. Nothing in this milestone publishes it.
- Spec 9: only public business information and the service profile go to outside services. Tracing sends exactly what already goes to the AI provider.
- No new city or country values in code: cities live in `places.json`.
- Tracing is off unless both Langfuse keys are set. Keys go in `.env`, put there by the owner.
- Tests make no outside calls.

## Review Focus

- The same discovery run twice: no second copy of any business (Task 2 test).
- A CSV-imported business that OpenStreetMap also lists: merged or flagged, never silently doubled (Task 2 test).
- A phone tag holding two numbers or junk: the business is still added, with the first good number or none (Task 1 test).
- Langfuse unreachable or rejecting the keys: the AI call still succeeds (Task 3 test).
- A campaign city or category with no data: the screen says so, not "0 added" (Task 2 test).

---

### Task 1: Places table and loader

**Files:**
- Create: `apps/api/migrations/versions/0006_places.py`, `apps/api/app/modules/discovery/__init__.py`, `apps/api/app/modules/discovery/osm.py`, `apps/api/app/modules/discovery/places.json`, `apps/api/app/discovery.py`, `apps/api/tests/fixtures/puri.osm`, `apps/api/tests/test_discovery_load.py`
- Modify: `apps/api/app/models.py`, `apps/api/pyproject.toml` (add `osmium==4.4.0`; add `places.json` to setuptools package data so the Docker image has it)

**Interfaces:**
- Produces: model `Place(osm_id: str [primary key, "node/1"], country: str, city: str, category: str, name: str, website: str, phone: str, email: str, address: str)`, empty string for unknown; not workspace-owned, no row-level security.
- Produces: `category_of(tags: dict[str, str]) -> str | None` and `load(session, path: Path, country: str) -> Counter[tuple[str, str]]` (counts per city and category).

`places.json` (boxes are `[south, west, north, east]`, chosen for this plan):

```json
{"IN": {
  "Bhubaneswar": [20.18, 85.72, 20.40, 85.92],
  "Cuttack": [20.42, 85.80, 20.53, 85.95],
  "Puri": [19.77, 85.78, 19.85, 85.88],
  "Rourkela": [22.17, 84.76, 22.30, 84.95]
}}
```

Categories, first match wins:

| Category | Tags |
|---|---|
| hotel | `tourism=hotel\|guest_house\|motel` |
| restaurant | `amenity=restaurant\|cafe\|fast_food` |
| clinic | `amenity=clinic\|hospital\|dentist\|doctors` |
| education | `amenity=school\|college`, `office=educational_institution` |
| salon | `shop=beauty\|hairdresser` |
| retail | any other `shop=*` |
| professional services | `office=company\|lawyer\|accountant\|architect\|estate_agent\|consulting\|it` |

Field rules: name is `name:en`, else `name`; unnamed elements are skipped. Website is the first of `website`, `contact:website`, `url`; phone of `phone`, `contact:phone`, `contact:mobile`; email of `email`, `contact:email`. Address is `addr:full`, else housenumber, street, suburb, postcode joined by ", ". Phone and email take the first value of a `;` list. A value that would fail `importer.check_row` (bad phone, email without `@`, over `MAX_LENGTH`) is emptied; a too-long name is cut. A way's point is the mean of its nodes. Relations are skipped (`# ponytail:` comment).

- [ ] **Step 1: Write the fixture and the failing test.** `puri.osm` (OSM XML) holds, inside the Puri box unless said: a named hotel node with `website`; a hotel way; a cafe with `phone="+91 98765 43210;12"`; a clothes shop with `phone="call us"`; an unnamed hotel; a hotel at Delhi's coordinates; a bench.

```python
def test_load_keeps_named_wanted_places_in_known_cities(owner_engine):
    with Session(owner_engine) as s, s.begin():
        counts = load(s, FIXTURE, "IN")
    assert counts == {("Puri", "hotel"): 2, ("Puri", "restaurant"): 1, ("Puri", "retail"): 1}

def test_bad_phone_is_dropped_not_the_business(owner_engine):
    # after load: cafe.phone == "+91 98765 43210", shop.phone == "", both rows exist

def test_loading_twice_replaces(owner_engine):
    # load twice; count(Place) == 4

def test_unknown_country_is_refused(owner_engine):
    with pytest.raises(ValueError, match="places.json"), Session(owner_engine) as s:
        load(s, FIXTURE, "ZZ")

def test_app_role_can_read_places_but_not_write(migrated):
    # through workspace_session: select works; insert raises ProgrammingError
```

- [ ] **Step 2:** `cd apps/api; .venv/Scripts/python -m pip install -e ".[dev]"; .venv/Scripts/python -m pytest tests/test_discovery_load.py -q`. Expected: FAIL (no module `app.modules.discovery`).
- [ ] **Step 3: Implement.** Migration revision `0006`, down `0005`: create `places`, index on `(country, city, category)`, `GRANT SELECT ON places TO ll_app`. `load` reads with `osmium.FileProcessor(path).with_locations().with_filter(osmium.filter.KeyFilter("tourism", "amenity", "shop", "office"))`, deletes that country's rows, inserts. `app/discovery.py`: `python -m app.discovery load FILE --country IN`, connects with `migration_database_url`, prints the counts, one line per city and category, and "Nothing found: is this the right region's file?" when empty.
- [ ] **Step 4:** Run the same pytest command. Expected: PASS.
- [ ] **Step 5:** Commit `feat: load OpenStreetMap places for known cities`.

---

### Task 2: Discover into a campaign

**Files:**
- Create: `apps/api/app/modules/discovery/add.py`, `apps/api/tests/test_discovery_add.py`, `apps/web/components/discover.tsx`, `apps/web/e2e/discover.spec.ts`
- Modify: `apps/api/app/api/v1/leads.py`, `apps/api/app/workflows/lead_workflow.py:96-202`, `apps/api/app/modules/outreach/opportunity.py:24`, `apps/api/app/quality.py:210`, `apps/api/tests/e2e_server.py`, `apps/web/app/(app)/campaigns/[id]/page.tsx`, `apps/web/app/(app)/layout.tsx`, `apps/web/lib/` generated API types (same command as earlier milestones, see `package.json`)

**Interfaces:**
- Consumes: `Place`, `load` (Task 1); `importer.add_lead(session, campaign_id, LeadRow, source)`, `importer.add_to_campaign`.
- Produces: `POST /api/v1/campaigns/{campaign_id}/discover` returning `DiscoverOut(found: int, added: int, merged: int, flagged: int)`.

Rules:
- Match: workspace country, `city` equal to the campaign's ignoring case, category equal to one of the campaign's ignoring case and a trailing "s".
- Room is `campaign.target_count` minus the campaign's lead count; never pass it. Order: has website, then has phone, then name.
- Each lead's source is `"openstreetmap:" + osm_id`. A place whose source already exists in the workspace is not added again; its lead only joins the campaign (counts as `merged` if it was not already in it, else not counted).
- A lead whose sources are all `openstreetmap:` has imported evidence with source `"from OpenStreetMap"`. Define `IMPORTED_SOURCES = ("provided by user", "from OpenStreetMap")` in `lead_workflow.py`, and use it in `opportunity.py` and `quality.py`, so these facts are not mistaken for things read on a page.

- [ ] **Step 1: Write the failing tests** (seed `Place` rows through `owner_engine`):

```python
def test_discover_adds_matching_places_only(...):      # other city, other category left out
def test_second_run_adds_nothing(...):                 # found == n, added == merged == flagged == 0
def test_csv_business_is_not_doubled(...):             # same name and phone: merged == 1, lead count unchanged
def test_stops_at_target_count_websites_first(...):    # target_count=2, three places
def test_nothing_for_this_city(...):                   # {"found": 0, "added": 0, "merged": 0, "flagged": 0}
def test_other_workspaces_campaign_is_404(...):
def test_evidence_says_openstreetmap(...):             # run the worker with fakes, as test_workflow does
```

- [ ] **Step 2:** `.venv/Scripts/python -m pytest tests/test_discovery_add.py -q`. Expected: FAIL (404 on the route).
- [ ] **Step 3: Implement** `discover(session, campaign_id) -> DiscoverOut` fields in `add.py` and the route.
- [ ] **Step 4:** Full suite `.venv/Scripts/python -m pytest -q`. Expected: all pass.
- [ ] **Step 5: Screen.** `<Discover campaignId onDone />` under the import section: heading "Find on OpenStreetMap", button "Find businesses". Result text: `found == 0` → "No OpenStreetMap data for this campaign's city and categories. Use CSV import instead."; otherwise "{added} leads added" plus ", {merged} already there" and ", {flagged} possible duplicates to check" when above zero. Footer on every signed-in screen: "Some business data © OpenStreetMap contributors (ODbL)", linking to `https://www.openstreetmap.org/copyright`.
- [ ] **Step 6: Browser test.** `e2e_server.reset()` loads `tests/fixtures/puri.osm` for `IN`. `discover.spec.ts`: new user, service, campaign "Puri hotels", press "Find businesses", expect "2 leads added" and both hotel names; press again, expect "0 leads added".
- [ ] **Step 7:** In `apps/web`: `npm run lint; npx tsc --noEmit; npm run test:e2e`. Expected: clean, all pass.
- [ ] **Step 8:** Commit `feat: find businesses from OpenStreetMap in a campaign`.

---

### Task 3: Langfuse tracing

**Files:**
- Create: `apps/api/app/integrations/llm/traced.py`, `apps/api/tests/test_tracing.py`
- Modify: `apps/api/app/integrations/llm/factory.py`, `apps/api/app/core/config.py`, `apps/api/tests/conftest.py` (set both key variables to "" so a developer's `.env` never traces tests), `apps/api/pyproject.toml` (`langfuse==5.3.0`), `.env.example`, `README.md`

**Interfaces:**
- Produces: `Settings.langfuse_public_key`, `langfuse_secret_key` (both `""`), `langfuse_base_url = "https://cloud.langfuse.com"`; `TracedLLM(inner: LLM, client)` with the `LLM.generate` signature.

Each call records one `client.start_observation(name=schema.__name__, as_type="generation", input={"system": ..., "prompt": ...})`, then `.update(...)` with `output` (the answer as JSON), `model`, `usage_details={"input": n, "output": n}`, or `level="ERROR"` and `status_message` (exception class name only) on failure, then `.end()`. The provider's exception is re-raised unchanged. Any exception from the client is logged and ignored.

- [ ] **Step 1: Write the failing tests** with a fake client that records calls:

```python
def test_call_is_recorded_with_answer_and_tokens(): ...
def test_failed_call_is_recorded_and_still_raises(): ...   # RateLimited passes through
def test_broken_tracing_does_not_break_the_call(): ...     # start_observation raises; answer returned
def test_no_keys_no_wrapper(monkeypatch): ...              # make_llm() is not a TracedLLM
```

- [ ] **Step 2:** `.venv/Scripts/python -m pytest tests/test_tracing.py -q`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** `make_llm` wraps its result (after any fallback) when both keys are set, building `Langfuse(public_key=..., secret_key=..., base_url=...)` once per process (`lru_cache`). The client sends in the background and flushes on exit.
- [ ] **Step 4:** Full suite, `ruff check .; ruff format --check .`. Expected: all pass.
- [ ] **Step 5: Docs.** `.env.example`: the three `LANGFUSE_` lines with a comment that keys turn tracing on and send prompts to that server. README: how to download the extract in a browser, load it, and turn on tracing; drop "No business discovery yet".
- [ ] **Step 6:** Commit `feat: trace AI calls to Langfuse when keys are set`.

---

## Owner steps after the build

1. Download the India eastern zone extract (about 237 MB) from `https://download.geofabrik.de/asia/india/eastern-zone/` in a browser. That it contains Odisha is not confirmed by the page; the loader's counts will show.
2. `python -m app.discovery load <file> --country IN`.
3. Optional: create a free Langfuse Cloud account and put the two keys in `.env`.

## Not in this plan

AI campaign planning (one AI call proposing categories), which the milestone 1 plan moved "to milestone 4, alongside discovery". Categories are still typed by hand.
