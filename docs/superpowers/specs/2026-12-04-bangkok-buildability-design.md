# Bangkok Buildability: design

Date: 4 Dec 2026. **Hard deadline: Sun 6 Dec 2026, 19:11 IST.** Status: approved by owner 4 Dec, with two changes: parking left out of the first build (section 6), and thread-safe parallel computation (section 7a).

Items marked **(call)** were decided by the agent and can be overruled.

## 1. Intent

A developer owns a plot in Bangkok and wants to know, before paying an architect, what can be built on it. The tool leads with: **what can I build, and what stops me from building more?**

It is also a hiring assignment for General Machines. It will be judged on research depth, accuracy, finish, live behaviour and clear decisions, and reviewers will try to break it.

## 2. Goals, non-goals, anti-goals

**Goals**
- Draw any simple plot polygon on a map; choose the road it faces and a building type.
- Show the rules that apply (each with source and clause), the allowed space in 3D, and at least two designs that fit, each with a checklist.
- Name the limit that binds, and what would change if it moved (for example, a wider road).
- Show the real surrounding buildings and roads in 3D.
- Update on every change without reload, smoothly on a normal laptop.

**Non-goals:** parking calculation; permit approval; architectural plans; FAR bonuses; sale value or cost; zones other than ย.9; the draft 4th plan as a rule source.

**Anti-goals** (any of these is failure)
- A PASS from a missing, guessed or unverified rule.
- Any LLM or random step in the running tool. Same input and data version give the same output.
- A rule on screen that does not change the geometry or a check.
- A designs panel that invents a "fit" when nothing fits.

## 3. Approaches considered

| | What | Trade-off |
|---|---|---|
| A | All in the browser (TypeScript, JSTS) | Instant updates, one language; less familiar to the owner |
| **B (chosen)** | Python server (FastAPI, Shapely), thin web front end | Owner is stronger in Python and must explain and change the code live; every edit costs a network round trip |
| C | A plus a Three.js layer over the map | Best visuals; fitting 3D to the map is slow and bug-prone |

Cost of B is handled by: all rule logic in Python; server region in Singapore **(call)**; debounced requests with stale ones cancelled; context data served as static files so it never waits on the server.

## 4. Scope

- **Zone:** ย.9 (high-density residential). Demo and data snapshot: subzone ย.9-5, Ratchadaphisek / Huai Khwang. A plot outside ย.9, or crossing its edge, is reported unsupported.
- **Building types:** condominium (primary), including high-rise and extra-large buildings. **Office** as the second type **(call)**: it makes "change the building type" real, and its ย.9 road/station condition and 10% building-control open space are already read from the legal text.

## 5. Stack and layout

| Part | Choice |
|---|---|
| API | Python 3.12, FastAPI, Pydantic, Shapely, pyproj, managed with uv **(call: 3.12 over local 3.14, for library support)** |
| Web | Vite, React, TypeScript, MapLibre GL JS, Terra Draw. Draws and displays only |
| Base map | A free vector tile source with attribution **(call)** |
| Data | Frozen GeoJSON snapshot plus versioned `rules.json` |
| Tests | pytest; a few Playwright browser checks |
| Hosting | Vercel: static web plus the FastAPI function, one project |

```text
api/app/   main.py schemas.py geometry.py rules.py regimes.py envelope.py designs.py checks.py explain.py
api/tests/
web/src/   components/ map/ api.ts types.ts
data/      zone.geojson roads.geojson buildings.geojson stations.geojson rules.json demo_plots.json
scripts/   fetch_context.py
research/  notes and legal source PDFs
```

## 6. Rules

Full extracts: `research/notes-2026-12-04.md`. Source PDFs: `research/sources/`.

Every rule record: `id, building_types, applicability, value, unit, source_url, clause, effective_date, verified (bool), notes`. Only `verified: true` rules can produce PASS or FAIL. Statuses: PASS, FAIL, UNKNOWN, N/A.

**Read from legal text**

| Rule | Value | Source |
|---|---|---|
| FAR | ≤ 7:1 | 2013 plan cl.16 |
| Open space / floor area (OSR) | ≥ 4.5%, not below building-control minimum | 2013 plan cl.16 |
| Permeable planted area | ≥ 50% of the open space | 2013 plan cl.16 |
| Open space / land | residential ≥ 30%, other ≥ 10% | BMA ordinance 2544 cl.52; MR33 cl.6 |
| Height plane | height ≤ 2 × distance to the far side of the public road | BMA cl.49; MR55 cl.44 |
| Road setback | road < 6 m: 3 m from centreline. Over 2 storeys or 8 m, large and commercial buildings (homes up to 3 storeys, 10 m and 1,000 m² excepted): < 10 m: 6 m from centreline; 10–20 m: width/10; > 20 m: 2 m | BMA cl.50; MR55 cl.41 |
| Neighbour boundary, ordinary building | walls with openings: 2 m up to 9 m high, 3 m above. Clear space 1 m up to 15 m, 2 m above | BMA cl.54, 55 |
| High-rise (≥ 23 m) or extra-large (≥ 10,000 m²) | 6 m from others' land and public road; 6 m clear fire road around | MR33 cl.3, 4 |
| Road access for those | plot side ≥ 12 m on right-of-way ≥ 10 m (floor area ≤ 30,000 m²) or ≥ 18 m (above); road continuity; 12 m width to the building | MR33 cl.2 |
| FAR cap for those | ≤ 10:1 | MR33 cl.5 |
| Office over 10,000 m² | road ≥ 16 m or within 500 m of a mass transit station | 2013 plan cl.16(10) |

**Parking:** left out of the first build (owner, 4 Dec). Every design lists it as UNKNOWN, "not checked".

**To verify before enabling; shown as UNKNOWN until then:** environmental impact assessment threshold; rules for "large" buildings below 10,000 m²; MR55 clauses not yet read (including water-body setbacks and the two-road rule, cl.45); BMA cl.49 wide-road case (≥ 80 m); corner chamfer (cl.51); front open space of 6 m or 12 m (BMA cl.52(6); the wording leaves unclear which buildings it covers); later amendments to the 2544 ordinance; general clauses of the 2013 plan; the legal definition of floor area and what counts as open and permeable space.

**Stated interpretations (call):** floor area = sum of modelled floor plates, nothing excluded; all walls assumed to have openings; the neighbour-boundary distance is applied floor by floor; ground level equals road level; open space = plot minus ground footprint; the permeable share is measured against the required open space; for high-rise, the 6 m fire road is not counted as permeable.

**Road access for high/large buildings:** frontage length and road width are computed and can close the regime. Road continuity and the 12 m width to the building cannot be verified from the data; they show as UNKNOWN beside the result and do not close it **(call)**.

## 7. Geometry and calculation

1. **Validate:** closed, simple, finite, sensible area. Concave and rotated shapes supported. Never silently repair; reject with a reason.
2. **Project** WGS84 to UTM 47N (EPSG:32647). All maths in metres.
3. **Frontage:** user picks the road; edges facing it are proposed as frontage and can be toggled. Frontage edges are taken to lie on the road boundary; a visible gap or overlap raises a warning. Corner plots: each frontage road applies its own limits, stricter wins, labelled conservative **(call)**.
4. **Road width** means right-of-way. Prefilled from city data, editable, with provenance shown. Missing width makes road-dependent checks UNKNOWN.
5. **Two regimes**, computed separately because their rules differ:
   - *Ordinary:* height < 23 m and floor area < 10,000 m². Smaller setbacks.
   - *High/large:* 6 m setbacks; allowed only if road access passes; floor area capped at 30,000 m² when the road is under 18 m.
6. **Allowed space:** for each floor, plot minus neighbour setbacks minus road setback minus the strip the height plane forbids. With road width W and floor top z, the forbidden strip along the frontage is `z/2 − W` deep. Use true distance buffers; keep all resulting pieces. Floors stack into slices. Floor height editable, default 3.0 m. The UI says the space is a geometric limit: filling it all may break FAR or open space.
7. **Designs:** deterministic search, no randomness. Candidate families: low block (ordinary), tower (high/large), podium plus tower (high/large). Vary floor count; shrink footprint by inward offset with a fixed-step bisection until FAR and open space pass. Minimum floor plate and width are labelled assumptions. If the high/large regime is closed, offer two different ordinary forms. Fewer than two fits: show the attempts and why they failed.
8. **Checks:** a separate module re-tests every design from its geometry, never trusting the generator. Compare unrounded values with one documented tolerance. A design "fits" when all verified checks pass; UNKNOWN items stay listed beside it.
9. **What stops you** (the headline): maximum floor area allowed by FAR alone, by the allowed space, and by open space; the smallest is binding. Then rerun with one thing changed (road width past 10 m and 18 m; the other building type) and report the difference.

## 7a. Concurrency

FastAPI runs plain `def` endpoints on a thread pool, and one hosted instance can serve several requests at once, so shared state must be thread-safe even without extra parallelism.

**Parallel work:** the two regimes, each design family and each what-if rerun are independent. They run on one bounded thread pool. Size comes from `ANALYSIS_WORKERS` (default: CPU count, at most 4); 1 means serial. Only the top layer submits work, and a worker never submits or waits, so the pool cannot deadlock. Results are collected in submission order.

| Shared thing | Protection |
|---|---|
| Rules and context data, unchanged after load | Loaded and warmed once under a lock; read freely afterwards |
| Spatial index and prepared geometries | Built at load; queried under a lock, because their thread safety is not confirmed |
| Result cache (bounded, least recently used) | Lock around get and put only |
| Identical requests in flight | One computes; the others wait for its result. Errors reach all waiters and are not cached |
| Number of analyses running at once | Bounded semaphore; if full after a short wait, answer 503 "busy" |
| Coordinate transformer | Shared; thread-safe from pyproj 3.1 |
| Geometries | Never mutated in shared arrays |

No lock is held while computing or while waiting for another lock. Iteration counts are fixed, so timing never changes a result: a request either returns the full answer or an error.

**Browser:** only the latest request counts (about 200 ms debounce, abort, sequence number). The server cannot stop an abandoned calculation; the concurrency limit bounds the pile-up.

**Snapshot script:** at most four downloads at once; each file is written to a temporary name and then renamed.

**Expectation (call):** the free hosting plan gives one CPU, so threads there add safety and little or no speed. A multi-core laptop may gain, since Shapely releases Python's global lock during geometry calls. Measure serial against parallel and report the numbers. No process pools.

## 8. API

`POST /api/analyze`: `{plot, building_type, frontages:[{edge_indexes, road_id, width_m}], floor_height_m}`
returns `{plot_area_m2, zone, rules, setbacks, regimes:[{id, allowed, reasons, slices}], designs:[{id, floors, height_m, gfa_m2, footprint_m2, open_space_m2, geometry, checks}], binding, what_if, warnings, rules_version, data_version}`

`POST /api/roads` lists nearby roads with width, source and suggested frontage edges (added at planning). `GET /api/rules`, `GET /health`. Stateless. No database.

## 9. Screen

```text
┌───────────────┬──────────────────────────────┬────────────────────┐
│ Plot: draw /  │                              │ WHAT STOPS YOU     │
│  edit / sample│     3D map: real buildings,  │ headline + numbers │
│ Building type │     roads, plot, setbacks,   │ If road were 18 m… │
│ Road + width  │     see-through allowed      ├────────────────────┤
│ Floor height  │     space, chosen design     │ Designs: tabs      │
│ Assumptions   │     [2D/3D] [layers]         │ Checklist + source │
└───────────────┴──────────────────────────────┴────────────────────┘
```

The server's last good answer stays visible, marked stale, while recalculating or if it fails.

## 10. Data

Source: BMA GIS (`cpudgiapp.bangkok.go.th/arcgis/rest/services`): zoning `GI_Platform/BMAGI_Planing/1`, roads `ROAD/ROAD_BMA/0`, `/1` and `/2` (side streets are in layer 1), buildings `EXTERNAL/BUILDING/0` (or the 2568 basemap). The zone filter uses Thai digits (`ย.๙-๕`). Fetch once into `data/`, kept out of git until the reuse question is settled; the running tool does not depend on that server.

- Request only geometry, building height and storeys. Never owner, tax, resident or address fields.
- Station locations for the 500 m test: source to be chosen; UNKNOWN without it.
- **Open risk:** reuse terms not checked, and the repo and site will be public. Check in the first hour of building. If reuse is not clearly acceptable, the owner decides between publishing with attribution and falling back to OpenStreetMap buildings and roads.

## 11. Tests that must exist

Rectangle with hand-calculated setbacks and floor area; L-shape, rotated, narrow sliver; bow-tie, duplicate points, zero area; setbacks consuming the plot; plot outside or crossing the zone; road width missing, negative, 9.99 / 10 / 18 m; heights at 22.99 / 23 m; floor area at 9,999 / 10,000 and 30,000 m²; FAR and open space exactly at the limit; multiple frontages; rapid edits show only the latest answer; server failure is visible; serial and parallel runs give identical output; many identical requests compute once; many different requests at once give the same answers as one at a time; a failed calculation releases its locks and slot. Exact-number tests use synthetic rule fixtures.

## 12. Order of work (about 44 h left at approval, including sleep)

| When (IST) | Work |
|---|---|
| Fri night | Repo; empty app deployed end to end; data licence; data snapshot |
| Sat morning | Remaining rule verification; validation, projection, setbacks, tests |
| Sat afternoon | Regimes, height slices, designs, checks |
| Sat evening | Map, drawing, 3D, panels, live updates |
| Sun morning | Break-it tests, polish, redeploy |
| Sun by 13:00 | Feature freeze; owner writes the write-up |
| Sun by 16:00 | Submit, leaving 3 h spare |

Cut in this order if late: podium design family, office type, corner plots. Never cut: rule sources, UNKNOWN handling, tests.

## 13. Submission constraints

- The write-up and answers about setup are written by the owner. Agents may help build and submit.
- Transcripts required are the first two or three research and planning sessions, raw. **Coding starts in a new session.**
- Public repo contains no access key, phone number or other secrets.
- Other applicants' public repos are not opened or copied.
- Submitting through the server needs the owner's email in the call; this environment's privacy guard blocked one such script. Settle the method well before Sunday.

## 14. Left to the builder

Visual style, component structure, libraries for small tasks, floor-plate minimums (labelled), tolerance value, snapshot margin around ย.9-5, exact warning wording.
