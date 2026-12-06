# What can this plot hold? (Bangkok, zone ย.9)

A browser tool for an early study of one plot: draw it on the map, mark the side on a road, choose
condominium or office, and see which rules apply, the space they allow, at least two building forms
that fit (where two exist), and a pass / fail / not-checked list for each.

**Live:** <https://bangkok-buildability.vercel.app>

It is **not permit advice**. Several rules are not checked (listed below).

- Scope: zone ย.9-5 of the 2013 Bangkok Comprehensive Plan, the area around Huai Khwang.
- Deterministic: rules and geometry only. No language model runs in the tool.
- A rule that is not verified is never reported as a pass, and a form that does not fit is never invented.

## Run it

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22 or newer, and `curl`.

```sh
cd api && uv sync && cd ..
uv run --project api python scripts/fetch_context.py    # downloads the city snapshot (not in git)

cd api && uv run uvicorn app.main:app --port 8000       # terminal 1
cd web && npm install && npm run dev                    # terminal 2, then open the printed address
```

## Test it

```sh
cd api && uv run pytest -q                              # needs no downloaded data
cd web && npm test
cd web && npx playwright install chromium && npx playwright test    # needs the city snapshot
```

The browser tests start both servers themselves. Their GPU flags (`playwright.config.ts`) are for macOS.

Other scripts: `uv run --project api python scripts/bench.py` times a full analysis of the sample plots.

## How it is put together

| Path | What it does |
|---|---|
| `api/app/geometry.py` | Checks the outline (never repairs it), projects to metres (UTM 47N), works out road sides |
| `api/app/envelope.py` | Allowed space floor by floor: plot minus boundary setbacks, road setback and height plane |
| `api/app/regimes.py` | Whether the "tall or very large" path is open, and its floor area cap |
| `api/app/designs.py` | Building forms: tower, podium and tower, low block, low block with more garden |
| `api/app/checks.py` | Measures each finished form again, sharing no setback or limit code with the builder |
| `api/app/explain.py` | The ceiling from each limit, which one stops you, and the what-if figures |
| `api/app/concurrency.py` | Worker pool, locked cache, one computation per identical request, admission limit |
| `api/app/guard.py` | Caps on request size and on requests in flight, before a request takes a thread |
| `data/rules.json` | Every legal number, with document, clause, link and whether it is verified |
| `web/src` | React, MapLibre GL and Terra Draw |
| `vercel.json`, `index.py`, `requirements.txt`, `.vercelignore` | Hosting: static page plus one Python function |
| `docs/superpowers` | Design document and implementation plan written before the code |
| `research` | Research log and the small script used to explore the city map server |

## Rules and sources

| Source | Used for |
|---|---|
| [Bangkok Comprehensive Plan, B.E. 2556 (2013)](https://download.asa.or.th/03media/04law/cpa/mr56-bma.pdf), cl.16 | Floor area ratio 7, open space ratio 4.5%, planting share, road needed for large offices |
| [BMA Building Control Ordinance B.E. 2544](https://download.asa.or.th/03media/04law/cba/bb/bb44-03.pdf), cl.49, 50, 52, 54 | Height against road width, road setbacks, open land, distance from neighbours |
| [Ministerial Regulation 33](https://download.asa.or.th/03media/04law/cba/mr/mr35-33-upd69.pdf) | Buildings of 23 m or 10,000 m² and over: road access, 6 m fire road and setbacks, ratio cap |
| [Ministerial Regulation 55](https://download.asa.or.th/03media/04law/cba/mr/mr43-55-upd68(bm).pdf), cl.1 | Definition of a large building |

The draft fourth revision of the comprehensive plan is not in force and is not applied.

## City data

Zone outline, roads (with right-of-way widths) and existing buildings come from the map server of the
**Department of City Planning and Urban Development, Bangkok Metropolitan Administration**
(`cpudgiapp.bangkok.go.th/arcgis/rest/services`). The page credits it on the map. No reuse licence
was found for these layers, so the downloaded files are kept out of git.

Only geometry, road name and widths, building height and storeys, and zone attributes are requested.
The building layers also hold owner, tax, resident and address fields; those are never asked for.
The base map is [OpenFreeMap](https://openfreemap.org) with OpenStreetMap data; without it the tool
still works on a plain background.

`data/meta.json` records when the snapshot was taken. Running the fetch script again replaces it.

## What is not checked

Shown as "not checked" in the tool:

- Parking.
- Environmental impact assessment thresholds.
- Front open space, ordinance cl.52(6): the wording does not settle whether it covers buildings that front a public road.
- Tall or very large buildings: that the road stays wide enough as far as it connects to another such road, and that the 12 m access width is kept up to the building (MR33 cl.2).
- Large buildings below 23 m and 10,000 m²: their other specific rules.
- Plots on two roads: the combined rule (MR55) is only partly read; each road applies its own limits.
- A large office without a 16 m road: the alternative of being within 500 m of a mass transit station.

Listed in the rules panel and not applied: corner splay (cl.51), setbacks from water, and the special
height case for roads of 80 m or more.

## Simplifications

- Ground level equals road level; every modelled floor counts toward floor area (no exclusions, no bonuses).
- Every wall is assumed to have windows, so the larger boundary distance applies.
- Sides marked as road lie on the road boundary. The road is taken to run straight on past the ends of
  each road side, which can be stricter than reality on the inside of a bend.
- Forms are simple and deterministic, not an optimum: one outline per block, tower floors at most
  1,200 m², no floor under 100 m² or 6 m wide, at most 100 floors.
- Existing buildings standing on the drawn plot are hidden by default, as if cleared.
- Road widths come from city data, differ between segments of one road, and can be overridden.
- Built and tested at a desktop window size in Chromium. Firefox and WebKit were only checked for loading
  and switching samples. Phone layouts are untested.

## Hostile input and load

- A request body over 64 KB is refused (413). The largest plot the tool accepts is under 20 KB.
- At most 32 requests are handled at once. Others wait up to 2 s without holding a thread, then get
  "busy" (503); the page tries once more after 2 s.
- At most two analyses compute at once (more with more workers), and only one of them for an outline
  with more than 50 corners, so complex plots cannot take every place.
- An analysis is given up after 60 s with a message asking for fewer corners (422). The limit only
  decides whether there is an answer, never what the answer is.
- No API documentation pages and no routes the page does not use.
- The headers in `vercel.json` include a content security policy; the browser tests run under it.
- Pasted coordinates are checked in the page: swapped latitude and longitude, corners off the map and
  more than 200 corners get a message. If showing a reply ever fails, the page offers a reload.

A Vercel Firewall rule (in the project's settings, not in this repo) limits each visitor to 200 requests
a minute on `/api/`; more get 429 and the page says to wait. Checked on the host: of 260 quick requests
194 were answered and 66 refused, while the page and `/health` stayed up. It was made with
`vercel firewall rules add "Limit API requests per visitor" --condition '{"type":"path","op":"pre","value":"/api/"}' --action rate_limit --rate-limit-window 60 --rate-limit-requests 200 --rate-limit-keys ip --rate-limit-action rate_limit`.

Not done: while one very heavy outline is being worked on, the host's single CPU slows everyone else
(a browser test timed out once during it, and passed when repeated alone).

The slowest accepted outline found (a 200-corner comb with every side on a road) took 32 s on the laptop
below and 139 s on the host, where the connection had already dropped at 135 s, so no answer arrived.
That is why the 60 s limit exists. A 200-corner jagged plot took 3.9 s on the host.

## On a poor connection

A new plot is shown on the map at once, without waiting for the server. After four seconds of waiting
the page says so and keeps the previous figures marked as old. Answers already received are kept in
the page (the 40 most recent), and the other sample plots are asked for in advance, so returning to a
plot needs no connection.

## Measured

### Hosted site

Measured on 5 Dec 2026 from India against the function in Singapore, with an Apple M5 laptop as the
client. "Before" is the first deployment, "now" is after the speed change below.

| What | Before | Now |
|---|---|---|
| Full analysis of the sample plots, not cached, 30 requests on new connections: median / 95th percentile | 0.37 / 0.43 s | 0.20 / 0.57 s |
| A bare health request on a new connection, for comparison: median | 0.27 s | 0.16 s |
| Plot with 4, 8, 12 corners | 0.26, 0.32, 0.41 s | 0.21, 0.24, 0.30 s |
| Jagged plot with 24 corners | 3.5 s | 1.9 s |
| Jagged plot with 60 corners | 11.9 s | 5.2 s |
| Plot with 100 corners | 3.5 s | 1.2 s |
| Jagged plot with 200 corners, tall path open | 14 s | 4.2 s |
| 200-corner plot with every side on a road | 17 s | 8.1 s |

Also on the current deployment: first result on screen 1.1 to 3.3 s over 9 page loads; frame time while
turning the 3D view median 16.7 ms, 95th percentile 16.7 ms; surrounding buildings 1.06 MB and roads
79 KB as transferred (compressed, measured on the first deployment). The jagged plots are synthetic
random outlines. The network was quicker during the second run (see the health request), so small
differences are not the code.

**The connection from this laptop to the host stalls now and then.** On 5 Dec some requests reached
the host up to about 40 s late while other sites answered normally, and one of 15 browser tests against
the current deployment failed once because the page did not load within 60 s (it passed 5 reruns).
The cause is not established.

### Speed change for many-cornered plots

Floors often share an outline, so offsets, cuts and distances already worked out are now reused, and
the what-if for the other building type reuses the allowed space. Over 85 sample, synthetic and
random plots the results match the previous build: same outlines, same text and checks, areas within
0.003 m². Laptop, one worker, battery with Low Power Mode on, 5 Dec:

| Plot | Before | After |
|---|---|---|
| Jagged, 24 corners | 1.35 s | 0.66 s |
| Jagged, 60 corners | 4.95 s | 1.99 s |
| Jagged, 200 corners | 5.55 s | 1.53 s |
| 200 corners, every side on a road | 6.61 s | 3.17 s |

The last shape is still the slowest: nearly all its time is building one road strip per side per floor.

### Flood, threads and processes

Laptop, one server process with one worker, 5 Dec. "Heavy" is a 200-corner jagged plot.

| What | Before | Now |
|---|---|---|
| `/health` while 200 different heavy requests arrive at once: slowest | 22 s | 0.10 s |
| The same flood: slowest reply | 26 s | 6.6 s |
| 400 sample requests, 80 at once | all answered | all answered, slowest 0.25 s |
| 80 identical heavy requests at once | all answered | all answered, slowest 1.0 s |

The cause of the first row: a request waiting for a computation held one of the framework's 40 threads.

Four different heavy analyses on 10 cores: one after another 2.9 s, four threads 1.4 s, four processes
1.0 s. The host has one CPU, where neither can add anything, so the server keeps threads and no process
pool. The page never froze for more than 86 ms (316 ms with the CPU slowed four times), once, while
loading, so no extra browser worker was added.

### Laptop, local servers

Apple M5 (10 cores), measured on 4 Dec 2026, before the speed change.

| What | Result |
|---|---|
| Full analysis of the sample plots, one worker | median 19 ms, 95th percentile 28 ms |
| Same, four workers | median 24 ms, 95th percentile 36 ms |
| 200-corner jagged plot, tall path open | 1.8 s |
| 200-corner plot with every side on a road | 1.9 s |
| First result on screen, no network limit | 0.9 s |
| Throttled to 1.6 Mbit/s: first figures / map / surrounding buildings | 3.8 s / 12 s / 56 s |
| Throttled to 0.4 Mbit/s: first figures / map / surrounding buildings | 13 s / 36 s / 222 s |

On 5 Dec, on battery in Low Power Mode and still before the speed change, the same two 200-corner
plots took 3.6 to 3.8 s with the default workers and 5.5 to 6.5 s with one worker. Extra workers gain
nothing on the sample plots but did help these heavy ones. The hosted function runs with one (`ANALYSIS_WORKERS=1`, set in `index.py`)
because it has one CPU.

The throttled runs used the local preview server, which sends the city files uncompressed, so the
hosted site should load the buildings much sooner. It has not been measured throttled.

## Hosting

`vercel.json` defines two [Vercel Services](https://vercel.com/docs/services) (in beta): the Vite page
and the Python API, region Singapore. Deploy from a machine that has already run the fetch script,
because the city files are not in git:

```sh
vercel deploy --prod
```

Do not connect the Vercel project to Git for automatic deploys: a build from the repository alone
would have no city data.

`.vercelignore` decides what is uploaded. `requirements.txt` is generated from `api/uv.lock`; the
command is in its first line.
