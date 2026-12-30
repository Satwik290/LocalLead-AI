# Any-city Discovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The loader files each business under its nearest city or town, taken from the map file itself.

**Architecture:** `load` reads the file twice: first the `place=city|town` points, then the businesses, each given to the closest centre within reach. The hand-drawn boxes in `places.json` go. The table, the app and the command stay as they are.

**Tech Stack:** Python 3.12, `osmium==4.4.0`, SQLAlchemy, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-29-any-city-discovery-design.md`

## Global Constraints

- Reach: 20 km for `place=city`, 8 km for `place=town`. Closeness is distance divided by reach.
- City name is `name` if in Latin letters, else `name:en`, else `name`.
- `python -m app.discovery load FILE.osm.pbf --country IN` is unchanged.
- No public OpenStreetMap services; the app never downloads the file.
- No city or country values in code.
- No app, API or database schema change.
- Run tests from `apps/api` with `docker compose up -d postgres`.

## Review Focus

- A file with businesses but no named city or town: refused, and what was loaded is kept.
- A town just outside a city: its own businesses stay with the town.
- A city with a native-script `name` and an English `name:en`: filed under the English one.
- A `place` point with no name: ignored; the business goes to the next centre in reach.
- A whole-India file: the load finishes on this PC without running out of memory (Task 2, by hand).

---

### Task 1: Nearest-city loader

**Files:**
- Modify: `apps/api/app/modules/discovery/osm.py`, `apps/api/app/discovery.py`, `apps/api/pyproject.toml:42` (remove the `app.modules.discovery` package-data line), `apps/api/tests/fixtures/puri.osm`, `apps/api/tests/test_discovery_load.py`
- Delete: `apps/api/app/modules/discovery/places.json`

**Interfaces:**
- Produces: `load(session, path: Path, country: str) -> Counter[tuple[str, str]]`, signature and return unchanged. `REACH_KM = {"city": 20, "town": 8}`.

- [ ] **Step 1: Update the fixture and tests.**

Add to `puri.osm`, before the way:

```xml
 <node id="10" lat="19.810" lon="85.835"><tag k="place" v="city"/><tag k="name" v="Puri"/></node>
```

In `test_discovery_load.py`, replace `osm_file` so every file has a Puri centre unless told otherwise:

```python
PURI = (19.80, 85.83, {"place": "city", "name": "Puri"})


def osm_at(tmp_path, *nodes):
    """nodes: (lat, lon, tags)."""
    body = "".join(
        f'<node id="{n}" lat="{lat}" lon="{lon}">'
        + "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
        + "</node>"
        for n, (lat, lon, tags) in enumerate(nodes, start=1)
    )
    path = tmp_path / "x.osm"
    path.write_text(f'<?xml version="1.0"?><osm version="0.6">{body}</osm>', encoding="utf-8")
    return path


def osm_file(tmp_path, *businesses):
    return osm_at(tmp_path, *((19.80, 85.83, tags) for tags in businesses), PURI)
```

Delete `test_unknown_country_is_refused`. Add:

```python
def hotel(lat, lon, name):
    return (lat, lon, {"tourism": "hotel", "name": name})


def cities(owner_engine, path):
    with Session(owner_engine) as s, s.begin():
        load(s, path, "IN")
        return dict(s.execute(select(Place.name, Place.city)).all())


def test_nearest_centre_weighted_by_reach(owner_engine, tmp_path):
    # 0.09 degrees of latitude is about 10 km.
    path = osm_at(
        tmp_path,
        (20.00, 85.00, {"place": "city", "name": "Bigton"}),
        (20.09, 85.00, {"place": "town", "name": "Smallby"}),
        hotel(20.08, 85.00, "By The Town"),
        hotel(20.05, 85.00, "Halfway"),  # 5.6 km / 20 beats 4.4 km / 8
        hotel(19.85, 85.00, "Edge Of City"),  # 17 km
        hotel(19.70, 85.00, "Far Away"),  # 33 km
    )
    assert cities(owner_engine, path) == {
        "By The Town": "Smallby",
        "Halfway": "Bigton",
        "Edge Of City": "Bigton",
    }


def test_english_name_wins_and_unnamed_centres_are_ignored(owner_engine, tmp_path):
    path = osm_at(
        tmp_path,
        (20.00, 85.00, {"place": "town"}),
        (20.05, 85.00, {"place": "city", "name": "ପୁରୀ", "name:en": "Puri"}),
        hotel(20.00, 85.00, "A"),
    )
    assert cities(owner_engine, path) == {"A": "Puri"}


def test_a_file_with_no_cities_keeps_what_was_loaded(owner_engine, tmp_path):
    loaded(owner_engine)
    with pytest.raises(ValueError, match="Kept"), Session(owner_engine) as s, s.begin():
        load(s, osm_at(tmp_path, hotel(19.80, 85.83, "A")), "IN")
    with Session(owner_engine) as s:
        assert s.scalar(select(func.count()).select_from(Place)) == 4
```

- [ ] **Step 2: Run** `.venv\Scripts\python -m pytest tests/test_discovery_load.py -q`. Expected: the new tests FAIL (the boxes put these businesses nowhere).

- [ ] **Step 3: Implement in `osm.py`.**

Remove `CITIES`, `json` and the boxes. The first pass uses `osmium.filter.KeyFilter("place")` and keeps named nodes whose `place` is in `REACH_KM`, names cut to `MAX_LENGTH["city"]` (`_row` must never have to blank a city). Comparing every business with every centre is too slow for a country, so centres go in a grid:

```python
CELL = 0.5  # degrees: wider than the longest reach up to 68 degrees of latitude


def _cell(lat: float, lon: float) -> tuple[int, int]:
    return int(lat // CELL), int(lon // CELL)


def _city(grid: dict, point: tuple[float, float]) -> str | None:
    lat, lon = point
    row, col = _cell(lat, lon)
    best, name = 1.0, None
    for r in (row - 1, row, row + 1):
        for c in (col - 1, col, col + 1):
            for city, at_lat, at_lon, reach in grid.get((r, c), ()):
                # ponytail: flat-earth distance, fine over 20 km
                km = 111.2 * hypot(at_lat - lat, (at_lon - lon) * cos(radians(lat)))
                if km / reach <= best:
                    best, name = km / reach, city
    return name
```

`grid` is a `defaultdict(list)` keyed by `_cell`, holding `(name, lat, lon, reach_km)`. Keep the "Nothing found … Kept what was loaded" error for a file with no matches. Insert rows with `session.execute(insert(Place), batch)` in batches of 5000 instead of one `session.add` each.

In `app/discovery.py`, print `"{n} cities and towns"` then one total per category, in place of the line per city and category.

- [ ] **Step 4: Run** `.venv\Scripts\python -m pytest -q` and `.venv\Scripts\ruff check .`, then `npx playwright test discover` in `apps/web` (its server loads `puri.osm`). Expected: all pass.

- [ ] **Step 5: Commit** `feat: find businesses in any city the map file covers`.

---

### Task 2: A real file, and the README

**Files:**
- Modify: `README.md` (lines 289-302 and the "Does it work outside India?" answer)

- [ ] **Step 1: Ask the owner** for the path to a downloaded Geofabrik extract that covers Odisha (India's eastern zone, or all of India). Do not fetch it by script.
- [ ] **Step 2: Load it** with the README command, timing it with `Measure-Command`. Expected: it finishes and prints the counts. This replaces the loaded `IN` places.
- [ ] **Step 3: Check the reach values.** Count places for Bhubaneswar, Cuttack, Puri and Rourkela:

```sql
select city, count(*) from places where city in ('Bhubaneswar','Cuttack','Puri','Rourkela') group by city;
```

Expected: all four present. Report the counts to the owner; change `REACH_KM` only with their agreement.
- [ ] **Step 4: Update the README:** cities come from the file, `places.json` is gone, one spelling per city, two towns with one name are merged, and the measured load time and row count.
- [ ] **Step 5: Commit** `docs: any-city discovery`.
