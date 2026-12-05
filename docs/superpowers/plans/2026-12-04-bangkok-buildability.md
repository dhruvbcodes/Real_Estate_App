# Bangkok Buildability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A browser tool that takes a drawn plot in Bangkok zone ย.9, its road and building type, and shows the rules, the allowed space in 3D, designs with pass/fail checklists, and what stops you from building more.

**Architecture:** A stateless Python API does all rule and geometry work in metres and is the only place rules are applied. A thin React/MapLibre page draws the plot and displays results. City data is a frozen snapshot; rules live in one JSON file; a separate checker re-tests every design.

**Tech Stack:** Python 3.12, uv, FastAPI, Pydantic v2, Shapely 2, pyproj, pytest · Vite, React, TypeScript, MapLibre GL JS, Terra Draw, Vitest, Playwright · Vercel (region `sin1`)

**Spec:** `docs/superpowers/specs/2026-12-04-bangkok-buildability-design.md` (read it, and `research/notes-2026-12-04.md`)

## Global Constraints

- Deadline **Sun 6 Dec 2026 19:11 IST**. Feature freeze Sun 13:00.
- No LLM and no randomness in the running tool. Same input, rules and data give byte-identical output.
- A missing, guessed or unverified rule never gives PASS or FAIL. It gives UNKNOWN.
- Never invent a fit. With no road width or no frontage there are no designs.
- Geometry in EPSG:32647 (metres). API in and out is GeoJSON WGS84, coordinates rounded to 8 decimals.
- `TOL_M = 0.02`, `TOL_AREA_M2 = 0.5`. Compare unrounded values; round only for display.
- From city layers request only geometry, road name and widths, building height and storeys, zone code, FAR and OSR. Never owner, tax, resident or address fields.
- Zone filter value uses Thai digits: `LUP_SUBZON = 'ย.๙-๕'`.
- Downloaded city data and legal PDFs stay out of git until the owner says otherwise.
- Secrets never enter the repo, logs or output: the assignment access key, phone number. Do not read or print `~/.config/general-machines/`.
- Do not open or copy other applicants' repositories.
- The write-up is the owner's. Do not draft it.
- Ask the owner before the first push, repo creation or public deploy, unless already approved.

## Review Focus

1. Setbacks split the plot into pieces: all pieces are drawn; a design uses one connected footprint and never counts area across a gap (Task 6).
2. Same plot drawn clockwise or anticlockwise: same area, same setbacks on the same edges (Task 3).
3. Edge numbers go stale after a vertex edit: the page clears frontages; the server answers 422 `bad_frontage` for an out-of-range edge (Tasks 3, 10).
4. Data files missing or empty after deploy: `/health` and analysis answer 503 with a reason, never an "ok" result (Tasks 2, 8).
5. One road stored as segments with different widths (40 and 100 m): each candidate is listed with its width, the narrowest is preselected and labelled (Task 3).

## File Structure

```text
api/pyproject.toml
api/index.py                 # hosting entry point, imports app.main:app
api/app/main.py              # routes, error mapping
api/app/schemas.py           # request and response models
api/app/context.py           # snapshot loading, zone test, road lookup
api/app/rules.py             # rules.json loading
api/app/geometry.py          # validation, projection, edges, frontage
api/app/envelope.py          # setbacks, height plane, floor slices
api/app/regimes.py           # ordinary vs high/large gates and caps
api/app/checks.py            # independent re-test of a design
api/app/designs.py           # deterministic design families
api/app/explain.py           # limits, binding limit, what-if
api/app/concurrency.py       # pool, locks, cache, single-flight, admission
api/app/analyze.py           # orchestration
api/tests/                   # one test file per module, conftest.py
data/                        # zone.geojson roads.geojson meta.json (fetched), rules.json, demo_plots.json
scripts/fetch_context.py
scripts/bench.py             # serial vs parallel timing
web/src/                     # App.tsx api.ts types.ts latest.ts map/ components/
web/public/data/             # buildings.geojson roads.geojson zone.geojson (fetched)
web/e2e/
vercel.json .gitignore .vercelignore README.md
```

## Schedule

| When (IST) | Tasks |
|---|---|
| Fri night | 1, 2 |
| Sat morning | 3, 4, 5 |
| Sat afternoon | 6, 7, 8 |
| Sat evening | 9, 10, 11 |
| Sun morning | 12 |

If late, cut in order: `podium_tower`, office type, multiple frontages. Never cut: rule sources, UNKNOWN handling, tests.

---

### Task 1: Repository, empty app, first deploy

**Files:** Create `.gitignore`, `.vercelignore`, `vercel.json`, `README.md`, `api/pyproject.toml`, `api/index.py`, `api/app/main.py`, `api/tests/test_health.py`, `web/` (Vite React TS template).

**Interfaces:** Produces `app: FastAPI` in `api/app/main.py`; `GET /health` → `{"ok": true}` (extended in Task 8).

- [ ] **Step 1:** `git init`; branch `main`. `.gitignore` covers: `data/*.geojson`, `data/meta.json`, `web/public/data/`, `research/sources/`, `.env*`, `.vercel/`, `node_modules/`, `dist/`, `.venv/`, `__pycache__/`.
- [ ] **Step 2:** Write the failing test:

```python
from fastapi.testclient import TestClient
from app.main import app

def test_health():
    assert TestClient(app).get("/health").json()["ok"] is True
```

- [ ] **Step 3:** Run `cd api && uv run pytest -q`. Expected: FAIL (no `app.main`).
- [ ] **Step 4:** `uv init` with `requires-python = ">=3.12,<3.13"`; add fastapi, pydantic, shapely, pyproj; dev: pytest, httpx, uvicorn. Implement the route. Run again. Expected: PASS.
- [ ] **Step 5:** Scaffold `web/` with Vite `react-ts`; dev server proxies `/api` and `/health` to `localhost:8000`. `npm run build` succeeds.
- [ ] **Step 6:** One Vercel project: static `web/dist`, `/api/*` and `/health` to the Python function, region `sin1`. Use the vercel skills for the current config shape. `.vercelignore` must NOT exclude `data/` or `web/public/data/`.
- [ ] **Step 7:** With owner approval, deploy. Verify `curl -s <url>/health` shows `"ok":true` and `<url>/` returns the page, signed out.
- [ ] **Step 8:** Check `git status` lists no ignored data or PDFs, then commit `chore: scaffold api and web`. With owner approval, create the public repo and push.

### Task 2: Data snapshot and context loader

**Files:** Create `scripts/fetch_context.py`, `api/app/context.py`, `api/tests/test_context.py`, `api/tests/fixtures/mini/{zone,roads}.geojson,meta.json`, `data/demo_plots.json`. Reference: `research/gis.py` (curl-based client; Python's TLS check fails on this server — do not disable verification).

**Interfaces:**
- `Road(road_id: str, name: str|None, width_m: float|None, surface_width_m: float|None, source: str, line: BaseGeometry)` (UTM)
- `load_context(data_dir: Path) -> Context` — loads once per directory under a lock; raises `DataError`
- `Context.data_version: str`; `Context.zone_covers(plot_utm: Polygon) -> bool` (zone buffered 0.5 m); `Context.roads_near(plot_utm, radius_m: float = 40.0) -> list[Road]` sorted by `(distance, road_id)`

**Sources** (base `https://cpudgiapp.bangkok.go.th/arcgis/rest/services`):

| Output | Layer | Fields |
|---|---|---|
| zone | `GI_Platform/BMAGI_Planing/MapServer/1`, `LUP_SUBZON='ย.๙-๕'` | LUP_ZONE, LUP_SUBZON, LUP_FAR, LUP_OSR |
| roads | `ROAD/ROAD_BMA/MapServer/0`, `/1` and `/2` (layer 1 holds the sois) | OBJECTID, ROAD_NAME, ROAD_WIDTH, SURFACE_WIDTH |
| buildings | `EXTERNAL/BUILDING/MapServer/0` (about 22,000 in the area) | BL_HEIGHT, BL_NSTOREY |

Area: bounding box `100.5649,13.7543,100.5796,13.8018` plus 0.003° margin. `road_id = "L{layer}-{OBJECTID}"`. Width null or ≤ 0 stays null.

- [ ] **Step 1:** Failing tests on the mini fixture:

```python
def test_loads_once(mini_dir):
    assert load_context(mini_dir) is load_context(mini_dir)

def test_missing_file_raises(tmp_path):
    with pytest.raises(DataError): load_context(tmp_path)

def test_empty_zone_raises(empty_zone_dir):
    with pytest.raises(DataError): load_context(empty_zone_dir)

def test_null_width_kept(mini_dir, plot_inside):
    assert any(r.width_m is None for r in load_context(mini_dir).roads_near(plot_inside))
```

Add a test that 16 threads calling `load_context` get the same object and the file is parsed once.

- [ ] **Step 2:** Run `uv run pytest tests/test_context.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `context.py`: double-checked lock around loading; build the `STRtree` and prepared zone during load; guard tree queries with a lock.
- [ ] **Step 4:** Tests PASS.
- [ ] **Step 5:** Implement `fetch_context.py`: paged queries (`resultOffset`, page 2000 buildings / 1000 roads, `orderByFields=OBJECTID`), at most 4 concurrent requests, 3 retries, write `*.tmp` then `os.replace`, coordinates to 6 decimals, buildings as `{h, floors}`. Writes `data/{zone,roads}.geojson`, `data/meta.json` (`data_version` = SHA-256 of the outputs, fetch time, layer URLs, counts) and copies to `web/public/data/`.
- [ ] **Step 6:** Run it. Verify: fetched count per layer equals the layer's `returnCountOnly`; `buildings.geojson` ≤ 10 MB (if larger, drop to 5 decimals); no property other than those listed.
- [ ] **Step 7:** Choose three real demo plots inside the zone from the data — on a road ≥ 20 m, a road 10–20 m, and a soi < 10 m — into `data/demo_plots.json` as `{id, label, plot, building_type}`.
- [ ] **Step 8:** Commit `feat: context snapshot and loader`.

### Task 3: Plot geometry and frontage

**Files:** Create `api/app/geometry.py`, `api/tests/conftest.py`, `api/tests/test_geometry.py`.

**Interfaces:**
- `PlotError(code: str, message: str)`; codes `not_polygon`, `has_holes`, `too_few_points`, `too_many_points`, `bad_coordinates`, `self_intersecting`, `too_small`, `too_large`, `bad_frontage`, `bad_road_width`
- `parse_plot(geojson: dict) -> Polygon` (WGS84, vertex order kept, closing point and consecutive duplicates removed)
- `to_utm(geom)`, `to_wgs(geom)` — one shared `Transformer` each way
- `Frontage(edge_indexes: tuple[int,...], road_id: str|None, width_m: float|None)`
- `Site(plot: Polygon, edges: tuple[LineString,...], frontages: tuple[Frontage,...])`; `Site.neighbour_edges() -> list[int]`; `Site.frontage_length(f) -> float`
- `build_site(plot_utm, frontages) -> Site`; edge `i` runs from vertex `i` to `i+1` as sent
- `pieces(geom, min_area: float = 1.0) -> list[Polygon]`, largest first
- `suggest_edges(plot_utm, road_line, width_m: float|None) -> list[int]`: edge midpoint within `(width_m or 10)/2 + 5` m of the centreline and within 30° of parallel

Limits: 3–200 vertices; area 20–200,000 m²; road width `0 < w ≤ 200`; an edge may belong to one frontage.

Fixtures in `conftest.py`: `rect_utm(w, d)` is a rectangle with south-west corner at UTM of (100.5740, 13.7785), edge 0 the south side, going anticlockwise; `rect_geojson(w, d)` its WGS84 form.

- [ ] **Step 1:** Failing tests:

```python
def test_rectangle_area():
    assert to_utm(parse_plot(rect_geojson(40, 50))).area == pytest.approx(2000, abs=1)

@pytest.mark.parametrize("ring,code", [(BOW_TIE, "self_intersecting"), (TWO_POINTS, "too_few_points"),
    (COLLINEAR, "too_small"), (NAN_POINT, "bad_coordinates")])
def test_rejects(ring, code):
    with pytest.raises(PlotError) as e: parse_plot(ring)
    assert e.value.code == code

def test_duplicate_points_removed():
    assert len(parse_plot(rect_with_repeated_vertex()).exterior.coords) == 5

def test_orientation_does_not_matter():
    a, b = site_anticlockwise(), site_clockwise()
    assert a.plot.area == pytest.approx(b.plot.area)
    assert a.frontage_length(a.frontages[0]) == pytest.approx(b.frontage_length(b.frontages[0]))

@pytest.mark.parametrize("front", [((9,), 12.0), ((-1,), 12.0)])
def test_bad_edge(front): ...  # code == "bad_frontage"

@pytest.mark.parametrize("w", [0, -3, 201])
def test_bad_width(w): ...      # code == "bad_road_width"

def test_suggests_south_edge():
    road = line_parallel_to_south_edge(offset=6)
    assert suggest_edges(rect_utm(40, 50), road, 12.0) == [0]
```

Plus: L-shape and 30°-rotated rectangle keep their area; two road segments of width 40 and 100 both suggest edge 0.

- [ ] **Step 2:** Run `uv run pytest tests/test_geometry.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. Never repair an invalid ring (`make_valid`, `buffer(0)` are forbidden on input).
- [ ] **Step 4:** PASS. Commit `feat: plot validation and frontage`.

### Task 4: Rules, setbacks, height plane, regimes

**Files:** Create `data/rules.json`, `api/app/rules.py`, `api/app/envelope.py`, `api/app/regimes.py`, tests for each.

**Interfaces:**
- `Rule(id, building_types, applicability, value: float|None, unit, source_url, clause, effective_date: str|None, verified: bool, notes)`
- `load_rules(path) -> RuleBook`; `RuleBook.value(rule_id) -> float` raises `UnverifiedRule` if not verified; `RuleBook.get(id)`, `.all()`, `.version` (SHA-256 of file)
- `envelope.road_setback_m(rules, width_m, taller: bool) -> float` (depth from the road boundary)
- `envelope.neighbour_setback_m(rules, top_m, regime) -> float`
- `envelope.plane_depth_m(rules, top_m, width_m) -> float` = `max(0, top/2 − width)`
- `envelope.floor_region(rules, site, regime, top_m) -> list[Polygon]`
- `Slice(level: int, top_m: float, pieces: tuple[Polygon,...])`; `envelope.slices(rules, site, regime, floor_height_m) -> list[Slice]`
- `RegimeStatus(id, allowed: bool, reasons: list[str], gfa_cap_m2: float|None, unknowns: list[str])`; `regimes.evaluate(rules, site, building_type, regime) -> RegimeStatus`
- regime ids `"ordinary"`, `"high_large"`; building types `"condo"`, `"office"`

**rules.json, verified true** (S1 `https://download.asa.or.th/03media/04law/cpa/mr56-bma.pdf`, S2 `.../cba/bb/bb44-03.pdf`, S3 `.../cba/mr/mr35-33-upd69.pdf`):

| id | value | source, clause |
|---|---|---|
| far_max | 7 | S1 cl.16 |
| osr_min_pct | 4.5 | S1 cl.16 |
| permeable_share_pct | 50 | S1 cl.16 |
| office_area_m2 / office_row_m | 10000 / 16 | S1 cl.16(10) |
| open_land_residential_pct / open_land_other_pct | 30 / 10 | S2 cl.52 |
| plane_ratio | 2 | S2 cl.49 |
| road_narrow_width_m / road_narrow_centre_m | 6 / 3 | S2 cl.50 |
| road_taller_centre_m (width < 10) | 6 | S2 cl.50(1) |
| road_mid_fraction (10 ≤ width ≤ 20) | 0.1 | S2 cl.50(2) |
| road_wide_setback_m (width > 20) | 2 | S2 cl.50(3) |
| neighbour_low_m (top ≤ 9 m) / neighbour_high_m | 2 / 3 | S2 cl.54 |
| high_height_m / large_area_m2 | 23 / 10000 | S3 cl.1 |
| access_side_m / access_row_m / access_row_big_m / access_big_area_m2 | 12 / 10 / 18 / 30000 | S3 cl.2 |
| fire_road_m | 6 | S3 cl.3 |
| high_setback_m | 6 | S3 cl.4 |
| far_high_max | 10 | S3 cl.5 |

**verified false, value null:** `front_open_space` (S2 cl.52(6)), `parking`, `eia`, `large_building_other`, `road_continuity`, `access_width_to_building`, `corner_chamfer`, `two_road_rule`, `water_setback`, `wide_road_plane`.

**Behaviour**
- Envelope always uses the taller-building road rule (conservative). The checker applies the exception (Task 5).
- Front depth on a frontage edge = max(road setback, plane depth, and for `high_large` `high_setback_m`). Neighbour edge depth: ordinary → by floor top; high/large → `high_setback_m`.
- Region = plot minus `unary_union` of `edge.buffer(depth, quad_segs=64)`. Several frontages: each edge uses its own road width.
- Slices: ordinary while `top < 23`; high/large until the region is empty, at most 100 floors.
- Gates: `ordinary` allowed, cap `9999`. `high_large` allowed if some road has summed frontage length ≥ 12 and width ≥ 10; cap = far_max × area, and ≤ 30000 unless such a road is ≥ 18. Office without a road ≥ 16 m: cap ≤ 10000, reason "station distance unknown". High/large `unknowns`: road_continuity, access_width_to_building.

- [ ] **Step 1:** Failing tests (40 × 50 m plot, edge 0 on the road):

```python
@pytest.mark.parametrize("w,expected", [(5.0, 3.5), (6.0, 3.0), (9.99, 1.005), (10.0, 1.0), (20.0, 2.0), (20.01, 2.0)])
def test_road_setback_taller(rules, w, expected):
    assert road_setback_m(rules, w, True) == pytest.approx(expected)

@pytest.mark.parametrize("w,expected", [(5.0, 0.5), (8.0, 0.0)])
def test_road_setback_low(rules, w, expected):
    assert road_setback_m(rules, w, False) == pytest.approx(expected)

@pytest.mark.parametrize("regime,width,top,area", [
    ("ordinary", 12, 3, 1684.8), ("ordinary", 12, 9, 1684.8), ("ordinary", 12, 12, 1557.2),
    ("ordinary", 6, 21, 1445.0), ("high_large", 12, 3, 1064.0)])
def test_floor_area(rules, regime, width, top, area):
    got = sum(p.area for p in floor_region(rules, site(40, 50, width), regime, top))
    assert got == pytest.approx(area, abs=1)

def test_ordinary_has_seven_floors(rules):
    assert [s.top_m for s in slices(rules, site(40, 50, 12), "ordinary", 3.0)][-1] == 21.0

@pytest.mark.parametrize("width,allowed,cap", [(9.99, False, None), (10, True, 14000), (18, True, 14000)])
def test_high_gate(...): ...

def test_cap_30000_below_18m():   # 100 x 100 plot: cap 30000 at width 17.9, 70000 at 18
def test_short_frontage_closes_high():  # 11.9 m side on a 20 m road
def test_unverified_value_raises(rules):
    with pytest.raises(UnverifiedRule): rules.value("parking")
```

Also: a corner plot with two frontages (widths 6 and 20) applies each width to its own edge; a 4 × 50 m sliver gives no pieces; every verified rule has a source URL and clause.

- [ ] **Step 2:** Run the three test files. Expected: FAIL.
- [ ] **Step 3:** Write `rules.json` after rereading each clause in `research/sources/`. If a clause does not say what the table says, stop and tell the owner. Fill `effective_date` from the PDF or leave null.
- [ ] **Step 4:** Implement `rules.py`, `envelope.py`, `regimes.py`.
- [ ] **Step 5:** PASS. Commit `feat: rules, envelope and regimes`.

### Task 5: Independent checker

**Files:** Create `api/app/checks.py`, `api/tests/test_checks.py`; modify `api/app/geometry.py`. `checks.py` must not import `envelope`, `designs`, `regimes` or `explain`.

**Interfaces:**
- `FloorPlate(level: int, top_m: float, geom: Polygon)` (define in `geometry.py`)
- `Check(id: str, label: str, status: "PASS"|"FAIL"|"UNKNOWN"|"N/A", required: float|None, actual: float|None, unit: str|None, rule_id: str, note: str|None)`
- `check_design(rules, site, building_type, plates: list[FloorPlate]) -> list[Check]`
- `fits(checks) -> bool`: no FAIL and at least one PASS
- `classify(rules, plates) -> regime`: high/large if height ≥ 23 or floor area ≥ 10000

**Checks:** `within_plot`, `far`, `open_space_land`, `osr`, `permeable`, `road_setback`, `neighbour_setback`, `height_plane`; high/large also `road_access`, `high_setback`, `far_high`, and UNKNOWN `road_continuity`, `access_width_to_building`; office `office_road`; always UNKNOWN `parking` ("not checked in this version"), `eia`; floors > 2 UNKNOWN `front_open_space`; ordinary UNKNOWN `large_building_other` when area ≥ 2000.

**Formulas**
- floor area `G` = Σ plate areas; ground cover = union of all plates; open = plot area − ground cover
- required open = max(osr_min_pct% × G, land pct × plot area)
- permeable room = open − (for high/large: area of `(cover.buffer(6) − cover) ∩ plot`, else 0); PASS if ≥ 50% × required open
- road rule exception: office always takes the taller rule; condo takes the lesser rule only if (floors ≤ 2 and height ≤ 8 and G ≤ 2000) or (floors ≤ 3 and height ≤ 10 and G ≤ 1000)
- distances are plate-to-edge distances, compared with `TOL_M`
- office: G > 10000 and no frontage road ≥ 16 → UNKNOWN (station distance not available)

- [ ] **Step 1:** Failing tests with hand-built plates on the 40 × 50 plot, road 12 m: a 35 × 40 footprint × 7 floors passes all verified checks; same × 11 floors fails `far`; footprint 1.9 m from a side fails `neighbour_setback`; exactly 2.0 m passes; floor area exactly 7 × plot area passes `far`; floor top 12 at 2.5 m fails; footprint 1401 m² fails `open_space_land`, 1400 passes; 30 m tall block 2 m from the road on a 6 m road fails `height_plane`; heights 22.99 / 23.0 and areas 9999 / 10000 switch `classify`; `parking` is UNKNOWN and `fits` is still true; a rule flipped to unverified turns its check UNKNOWN.

```python
def test_checker_is_independent():
    src = Path("app/checks.py").read_text()
    for name in ("envelope", "designs", "regimes", "explain"):
        assert name not in src
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. Commit `feat: independent design checks`.

### Task 6: Design families

**Files:** Create `api/app/designs.py`, `api/tests/test_designs.py`.

**Interfaces:**
- `Design(id: str, label: str, regime: str, plates: list[FloorPlate], checks: list[Check])` with properties `floors, height_m, gfa_m2, footprint_m2, open_space_m2`
- `Attempt(id: str, reason: str)`
- `shrink_until(base: Polygon, ok: Callable[[Polygon], bool]) -> Polygon|None`: if `ok(base)` return it; else 40 bisection steps on inward offset `t` in `[0, T]`, `T` = half the bounding-box short side; offset keeps the largest piece; return the largest passing polygon with area ≥ `MIN_PLATE_M2 = 100` and non-empty `buffer(-MIN_WIDTH_M / 2)`, `MIN_WIDTH_M = 6`
- `low_block(rules, site, building_type, status, slices) -> Design|Attempt`
- `tower(...)`, `podium_tower(...)` same signature
- `second_ordinary(rules, site, building_type, status, slices, first: Design) -> Design|Attempt`
- `FAMILIES: dict[str, Callable]`

**Behaviour**
- `low_block`: for each floor count n, base = largest piece of slice n; shrink until `n·A ≤ min(cap, far_max × plot)`, open ≥ required, permeable room ≥ half required. Keep the n with most floor area; ties take fewer floors.
- `tower`: same with plate ≤ `TOWER_MAX_PLATE_M2 = 1200`; only candidates that classify as high/large.
- `podium_tower`: podium floors p = 2..5, total n > p; tower plate = shrink of `slice[n] ∩ podium` to ≤ 1200; shrink the podium until the whole building passes the area limits; only high/large.
- `second_ordinary` (used when high/large is closed or gives nothing): best ordinary candidate whose footprint differs from the first by ≥ 10%.
- Every returned design is run through `check_design`; one that does not fit becomes an `Attempt` naming the failed checks.
- Labelled assumptions returned with results: floor height, 1200 m² tower plate, 100 m² and 6 m minimums, all walls have openings.

- [ ] **Step 1:** Failing tests:

```python
def test_low_block_hand_case(rules):          # 40 x 50, road 12, condo
    d = run("low_block", 40, 50, 12)
    assert (d.floors, round(d.footprint_m2), round(d.gfa_m2)) == (7, pytest.approx(1400, abs=2), pytest.approx(9800, abs=10))
    assert fits(d.checks)

def test_tower_beats_low_block(rules):
    t = run("tower", 40, 50, 12)
    assert t.height_m >= 23 and 9800 < t.gfa_m2 <= 14000 and fits(t.checks)

def test_tower_closed_on_narrow_road(rules):
    assert isinstance(run("tower", 40, 50, 9.99), Attempt)

def test_dumbbell_uses_one_piece(rules):      # two squares joined by a 3 m neck
    d = run("low_block", plot=DUMBBELL)
    assert all(p.geom.geom_type == "Polygon" for p in d.plates)

def test_tiny_plot_never_invents(rules):      # 5 x 5
    assert isinstance(run("low_block", 5, 5, 12), Attempt)

def test_repeatable(rules):
    assert dump(run("tower", 40, 50, 12)) == dump(run("tower", 40, 50, 12))
```

Property test over 8 fixed shapes (rectangle, L, rotated, sliver, concave U, triangle, pentagon, dumbbell) × road widths {5, 9.99, 10, 18, 30} × both types: every `Design` fits; no plate leaves the plot.

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS in under 60 s. Commit `feat: deterministic designs`.

### Task 7: Concurrency primitives

**Files:** Create `api/app/concurrency.py`, `api/tests/test_concurrency.py`.

**Interfaces:**
- `worker_count() -> int`: env `ANALYSIS_WORKERS`, else `min(4, os.cpu_count() or 1)`, never below 1
- `parallel_map(fn, items) -> list`: results in input order; first error by input order is raised after all finish; 1 worker runs inline; a call from inside a worker runs inline
- `LockedLRU(maxsize: int = 128)`: `get(key)`, `put(key, value)`
- `SingleFlight.do(key: str, fn: Callable[[], T], wait_s: float = 25.0) -> T`: one leader; followers get its result or its exception; the key is removed on success and failure; follower timeout raises `Busy`
- `Admission(slots: int, wait_s: float)`: `with admission.slot():` raises `Busy`
- `Busy(Exception)`

Rule: no lock is held while running `fn` or while acquiring another lock.

- [ ] **Step 1:** Failing tests:

```python
def test_order_kept():
    assert parallel_map(slow_square_reverse_delay, [1,2,3,4]) == [1,4,9,16]

def test_nested_does_not_deadlock(monkeypatch):
    monkeypatch.setenv("ANALYSIS_WORKERS", "2")
    assert parallel_map(lambda i: sum(parallel_map(lambda j: j, range(3))), range(8)) == [3]*8

def test_single_flight_computes_once():       # 32 threads, same key, gate with threading.Barrier
    assert calls == 1 and len(set(results)) == 1

def test_error_reaches_all_and_is_not_kept(): # next call after failure runs fn again

def test_admission_busy_then_free():          # slot released even when body raises

def test_lru_under_threads():                 # 8 threads x 1000 ops, size never exceeds maxsize
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement with `threading.Lock`, `BoundedSemaphore`, `concurrent.futures`. One lazily created executor, creation under a lock. Every test joins with a timeout so a deadlock fails instead of hanging.
- [ ] **Step 4:** PASS 20 runs in a row. Commit `feat: locks, single-flight and bounded pool`.

### Task 8: Orchestration, limits and API

**Files:** Create `api/app/schemas.py`, `api/app/explain.py`, `api/app/analyze.py`, `scripts/bench.py`; modify `main.py`; tests `test_explain.py`, `test_api.py`.

**Interfaces**
- `POST /api/roads` `{plot}` → `{zone:{supported, code}, roads:[{road_id, name, width_m, source, distance_m, suggested_edges, preselected}]}`; only roads with suggested edges; preselect the narrowest known width among segments suggesting the same edges
- `POST /api/analyze` `{plot, building_type, frontages:[{edge_indexes, road_id, width_m}], floor_height_m = 3.0}` (floor height 2.4–6.0) →

```text
{status: ok | unsupported_zone | needs_frontage | needs_road_width,
 plot_area_m2, zone:{supported, code}, rules:[Rule], assumptions:[str],
 setbacks:[{edge_index, kind: road|neighbour, ordinary_low_m, ordinary_high_m, high_large_m, rule_id}],
 regimes:[{id, allowed, reasons, unknowns, limits, slices:[{level, base_m, top_m, geometry}]}],
 designs:[{id, label, regime, floors, height_m, gfa_m2, far, footprint_m2, open_space_m2,
           blocks:[{base_m, top_m, geometry}], checks, fits}],
 attempts:[{id, reason}],
 binding:{regime, limit, achievable_m2, far_m2, space_m2, open_space_m2, cap_m2, text} | null,
 what_if:[{label, achievable_m2, delta_m2, limit}],
 warnings:[str], rules_version, data_version}
```

- `GET /api/rules`; `GET /health` → `{ok, rules_version, data_version}`, 503 on `DataError`
- Errors: `PlotError` → 422 `{code, message}`; `Busy` → 503 `{code:"busy"}`; `DataError` → 503 `{code:"data"}`
- Routes are plain `def`
- `explain.limits(rules, site, status, slices) -> Limits(far_m2, space_m2, open_space_m2, cap_m2, achievable_m2, limit)`

**Limits** per allowed regime: `far` = far_max × plot; `space` = Σ slice areas (all pieces); `open_space` = max over n of Σ_{i≤n} min(largest piece i, F(n)) where F(n) = min(plot × (1 − land pct), plot / (1 + 0.045 n)); `cap` from the gate. `achievable` = min(far, open_space, cap). `limit` = `far`, else `regime_cap`, else `open_space` if open_space < space − 1, else `setbacks_height`. Headline = regime with most achievable. Say beside it that this is an upper bound; the designs show what was actually fitted.

**What-if:** each frontage road below 10 m raised to 10, below 18 m raised to 18; and the other building type.

**Orchestration:** key = SHA-256 of canonical request JSON + both versions → cache → single-flight → admission slot (`slots = worker_count()`, wait 5 s) → one flat list of regime jobs (main and what-if), then design jobs, each list through `parallel_map` → cache. Frontage warning when an edge midpoint is more than 3 m from half the road width off its road centreline.

- [ ] **Step 1:** Failing tests:

```python
def test_limits_hand_case(rules):             # 40 x 50, road 12, ordinary
    l = limits_for("ordinary")
    assert l.far_m2 == pytest.approx(14000, abs=10)
    assert l.space_m2 == pytest.approx(11283.2, abs=10)
    assert l.open_space_m2 == pytest.approx(9800, abs=5)
    assert (l.cap_m2, l.limit) == (9999, "open_space")

def test_wider_road_what_if(client):          # road 9: a what-if raises achievable area
def test_no_width_no_designs(client):         # status needs_road_width, designs == []
def test_no_frontage(client):                 # status needs_frontage
def test_outside_zone(client):                # fully outside and crossing the edge: unsupported_zone, designs == []
def test_roads_preselects_narrowest(client):  # 40 m and 100 m segments: both listed, 40 preselected
def test_bad_plot_is_422(client):
def test_missing_data_is_503(broken_client):  # /health and /api/analyze
def test_serial_equals_parallel(monkeypatch): # bytes equal with ANALYSIS_WORKERS 1 and 4, cache cleared
def test_many_identical_compute_once():       # 20 threads, spy on the compute function
def test_many_different_match_serial():       # 20 distinct plots concurrently
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** Full `uv run pytest -q` PASS.
- [ ] **Step 5:** `scripts/bench.py` times 20 analyses of the demo plots with 1 and 4 workers, cache off, and prints median and p95. Record the output in `README.md`. Target: median under 800 ms locally. If parallel is not faster, set the deployed `ANALYSIS_WORKERS=1` and say so in the README.
- [ ] **Step 6:** Commit `feat: analysis API`.

### Task 9: Map, site context and drawing

**Files:** `web/src/{App.tsx,types.ts,api.ts}`, `web/src/map/{MapView.tsx,layers.ts,draw.ts}`.

**Interfaces:** `types.ts` mirrors Task 8. `api.ts`: `getRoads(plot, signal)`, `analyze(req, signal)`. `MapView` props: `{plot, onPlotChange, roads, frontages, onToggleEdge, result, selectedDesignId, view: "2d"|"3d"}`.

- [ ] **Step 1:** MapLibre with a free vector base map, attribution visible (include BMA Department of City Planning for buildings and roads). Centre on the demo area; draw the zone outline.
- [ ] **Step 2:** Buildings from `/data/buildings.geojson` as `fill-extrusion` using `h`, and roads from `/data/roads.geojson` labelled with width; load once, never re-set the sources.
- [ ] **Step 3:** Terra Draw: draw, edit vertices, delete, load a demo plot. Edge lengths and area labelled.
- [ ] **Step 4:** Frontage edges highlighted and clickable to toggle.
- [ ] **Step 5:** Verify in a browser: draw, edit, pitch to 3D among buildings. `npm run build` passes. Commit `feat: map and drawing`.

### Task 10: Live updates and inputs

**Files:** `web/src/latest.ts`, `web/src/latest.test.ts`, `web/src/components/InputsPanel.tsx`.

**Interfaces:** `createLatest<I, O>(run: (i: I, s: AbortSignal) => Promise<O>, onState: (s: {data?: O; stale: boolean; error?: string}) => void, delayMs = 200) => {submit(i: I): void; dispose(): void}`

- [ ] **Step 1:** Failing Vitest tests with fake timers: five quick submits call `run` once; a slow earlier answer arriving after a later one is dropped; the earlier signal is aborted; on error the last good data stays with `stale: true` and an error message.
- [ ] **Step 2:** FAIL. **Step 3:** Implement with abort plus a sequence number. **Step 4:** PASS.
- [ ] **Step 5:** Inputs: building type, candidate roads with editable width and source label, floor height, assumptions list. Changing plot geometry clears frontages, refetches roads and preselects. Road width missing shows an input, not a guess.
- [ ] **Step 6:** Commit `feat: live inputs`.

### Task 11: Results, allowed space and designs

**Files:** `web/src/components/{StopsPanel,DesignsPanel,Checklist,RulesPanel}.tsx`, `map/layers.ts`.

- [ ] **Step 1:** Allowed space as see-through extrusions per slice, per regime switch; chosen design as solid blocks; setback areas shaded.
- [ ] **Step 2:** "What stops you": headline sentence, the four numbers (smallest marked), what-if lines.
- [ ] **Step 3:** Design tabs with figures; checklist with PASS, FAIL, UNKNOWN as text plus icon (not colour alone), required and actual values, source link and clause. Attempts shown with reasons when fewer than two fit.
- [ ] **Step 4:** All four statuses of the response have their own plain message. Disclaimer: early study, not permit advice.
- [ ] **Step 5:** Use the frontend-design skill for visual quality. Verify on a 1440 × 900 window with the three demo plots. Commit `feat: results and designs`.

### Task 12: Break it, measure, ship

**Files:** `web/e2e/app.spec.ts`, `README.md`.

- [ ] **Step 1:** Playwright: load demo → designs appear; change road width → numbers change with no reload; bow-tie plot → readable error; API blocked → last result marked stale; 20 fast edits → final panel matches the final input.
- [ ] **Step 2:** By hand: huge plot, sliver, plot across the zone edge, soi with no width, office on a 15 m road, slow 3G.
- [ ] **Step 3:** Measure on the deployed site: first load size and time, analysis median and p95, frame rate while orbiting. Fix anything over 2 s per analysis.
- [ ] **Step 4:** README: run, test, refetch data, sources with attribution, known limits (parking and every UNKNOWN), measured numbers.
- [ ] **Step 5:** Secret scan: `git log -p` contains no access key, phone number or email beyond git authorship.
- [ ] **Step 6:** Run all tests; deploy production; check live and repo links signed out. Commit and, with approval, push.
- [ ] **Step 7:** Hand to the owner: links, measured numbers, list of open limits, for them to write the document.
