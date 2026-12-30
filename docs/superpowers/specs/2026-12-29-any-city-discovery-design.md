# Any-city discovery

## Intent

A campaign can find businesses in any city the loaded map file covers, not only the four
cities listed by hand in `places.json`.

This replaces "filtered to the four cities" in section 5.8 of the
[main design](2026-12-24-locallead-ai-design.md). The rest of 5.8 stands.

## Approaches

- **Load the whole file, assign each business to its nearest city or town. Chosen.** Any city
  works from the app after one load. City edges are approximate and a large file loads slowly.
- **Name the cities when loading.** Smaller database, but every new city needs the loader run
  again in a terminal.

## Design

- `python -m app.discovery load FILE.osm.pbf --country IN` stays the same command.
- The loader first reads the file's `place=city` and `place=town` points and their names
  (`name` if it is in Latin letters, else `name:en`, else `name`), then the businesses.
- Each business goes to the closest centre within reach: 20 km for a city, 8 km for a town.
  Closeness is distance divided by that reach, so a city draws from further than a town.
  A business out of reach of every centre is left out. The two distances are first guesses,
  to be checked against Bhubaneswar, Cuttack, Puri and Rourkela.
- `places.json` is deleted.
- The loader prints the number of cities and the total per category, not a line per city.
- The app is unchanged: it already matches the campaign's city, ignoring case, and already
  says when a city has no data.

## Limits

- One spelling per city. If the map says "Bengaluru", typing "Bangalore" finds nothing.
- Two towns with the same name in one country are treated as one.
- Loading still replaces everything held for that country.

## Not included

- Downloading the map file from the app.
- Public OpenStreetMap search services.
- Choosing a city from a list, or alternative spellings.

## Done when

- A test file with a city and a town that are not in the old list loads, and each business
  lands under the right one; a business far from both is left out.
- One real regional file loads, and the README states how long it took and how many rows.

## Left to the builder

Reading a large file without running out of memory, inserting rows in batches, and indexes.
