"""Orchestration: cache, single-flight, admission, then one flat set of parallel jobs."""
from __future__ import annotations

import hashlib
import json
from contextlib import nullcontext
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from shapely.geometry import MultiPolygon, mapping

from app.concurrency import Admission, LockedLRU, SingleFlight, parallel_map, time_limit, worker_count
from app.context import Context, load_context
from app.designs import (FAMILIES, GARDEN_SHARE, MIN_PLATE_M2, MIN_WIDTH_M, TOWER_MAX_PLATE_M2, Attempt, Design,
                         second_ordinary)
from app.envelope import MAX_FLOORS, road_setback_m, slices
from app.explain import limits, sentence
from app.geometry import HIGH, ORDINARY, Frontage, Site, build_site, parse_plot, suggest_edges, to_utm, to_wgs
from app.regimes import evaluate
from app.rules import RuleBook, load_rules
from app.schemas import AnalyzeRequest

REGIMES = (ORDINARY, HIGH)
ROAD_SEARCH_M = 60.0
GAP_WARNING_M = 3.0
FOLLOWER_WAIT_S = 60.0
TIME_LIMIT_S = 60.0  # a connection to the host was seen to drop at 135 s
MANY_CORNERS = 50  # above this one analysis can take tens of seconds, so only one runs at a time
SIMPLIFY_M = 0.02
WHAT_IF_WIDTHS = ("access_row_m", "access_row_big_m")
TYPE_NAMES = {"condo": "condominium", "office": "office"}


class Service:
    def __init__(self, data_dir: Path, rules_path: Path, admission_wait_s: float = 5.0,
                 time_limit_s: float = TIME_LIMIT_S):
        self.data_dir, self.rules_path = Path(data_dir), Path(rules_path)
        self.time_limit_s = time_limit_s
        self.cache = LockedLRU(128)
        self.flight = SingleFlight()
        self.admission = Admission(max(2, worker_count()), admission_wait_s)
        self.complex = Admission(1, admission_wait_s)  # leaves a slot for ordinary plots

    def context(self) -> Context:
        return load_context(self.data_dir)

    def rules(self) -> RuleBook:
        return load_rules(self.rules_path)

    def analyze(self, request: AnalyzeRequest) -> dict:
        """The returned dict is shared through the cache: treat it as read only."""
        context, rules = self.context(), self.rules()
        plot = parse_plot(request.plot)
        payload = {**request.model_dump(), "plot": list(plot.exterior.coords),
                   "versions": [rules.version, context.data_version]}
        key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        found = self.cache.get(key)
        if found is not None:
            return found

        def work() -> dict:
            again = self.cache.get(key)
            if again is not None:
                return again
            queue = self.complex.slot() if len(plot.exterior.coords) - 1 > MANY_CORNERS else nullcontext()
            with queue, self.admission.slot(), time_limit(self.time_limit_s):
                result = compute(request, context, rules)
            self.cache.put(key, result)
            return result

        return self.flight.do(key, work, wait_s=FOLLOWER_WAIT_S)


def geojson(polygons) -> dict:
    shapes = [p.simplify(SIMPLIFY_M) for p in polygons]
    geometry = to_wgs(shapes[0] if len(shapes) == 1 else MultiPolygon(shapes))
    return json.loads(json.dumps(mapping(geometry)), parse_float=lambda v: round(float(v), 8))


@dataclass(frozen=True)
class Case:
    label: str
    site: Site
    building_type: str


def _what_if_cases(rules: RuleBook, site: Site, building_type: str) -> list[Case]:
    cases = []
    for rule_id in WHAT_IF_WIDTHS:
        target = rules.value(rule_id)
        if any(f.width_m < target for f in site.frontages):
            roads = tuple(replace(f, width_m=max(f.width_m, target)) for f in site.frontages)
            cases.append(Case(f"If the road were {target:g} m wide", replace(site, frontages=roads), building_type))
    other = "office" if building_type == "condo" else "condo"
    article = "an" if other == "office" else "a"
    cases.append(Case(f"If you built {article} {TYPE_NAMES[other]} instead", site, other))
    return cases


def _space_key(job: tuple[Case, str]) -> tuple[Site, str]:
    """The allowed space depends on the site and the path, not on the building type."""
    return job[0].site, job[1]


def _regime_job(rules: RuleBook, spaces: dict, job: tuple[Case, str]):
    case, regime = job
    status = evaluate(rules, case.site, case.building_type, regime)
    cut = spaces[_space_key(job)] if status.allowed else []
    bound = limits(rules, case.site, case.building_type, status, cut) if status.allowed else None
    return status, cut, bound


def _best(results):
    """The open path with the most achievable floor area; ordinary wins a tie."""
    open_ones = [r for r in results if r[2] is not None]
    return max(open_ones, key=lambda r: (r[2].achievable_m2, r[0].id == ORDINARY))


def _blocks(design: Design) -> list[dict]:
    blocks: list[dict] = []
    below, previous = 0.0, None
    for plate in design.plates:
        if previous is not None and plate.geom.equals_exact(previous, 0.001):
            blocks[-1]["top_m"] = plate.top_m
        else:
            blocks.append({"base_m": below, "top_m": plate.top_m, "geometry": geojson([plate.geom])})
        below, previous = plate.top_m, plate.geom
    return blocks


def _design_json(design: Design, land: float) -> dict:
    return {"id": design.id, "label": design.label, "regime": design.regime, "floors": design.floors,
            "height_m": design.height_m, "gfa_m2": design.gfa_m2, "far": design.gfa_m2 / land,
            "footprint_m2": design.footprint_m2, "open_space_m2": design.open_space_m2,
            "blocks": _blocks(design), "checks": [asdict(c) for c in design.checks], "fits": True}


def _setbacks(rules: RuleBook, site: Site) -> list[dict]:
    widths = {i: f.width_m for f in site.frontages for i in f.edge_indexes}
    high = rules.value("high_setback_m")
    found = []
    for i in range(len(site.edges)):
        if i in widths:
            depth = road_setback_m(rules, widths[i], True)
            found.append({"edge_index": i, "kind": "road", "ordinary_low_m": depth, "ordinary_high_m": depth,
                          "high_large_m": max(depth, high), "rule_id": "road_mid_fraction"})
        else:
            found.append({"edge_index": i, "kind": "neighbour", "ordinary_low_m": rules.value("neighbour_low_m"),
                          "ordinary_high_m": rules.value("neighbour_high_m"), "high_large_m": high,
                          "rule_id": "neighbour_low_m"})
    return found


def _warnings(context: Context, site: Site) -> list[str]:
    found = []
    for f in site.frontages:
        road = context.road(f.road_id)
        if road is None:
            continue
        if f.width_m is not None and road.width_m is not None and abs(f.width_m - road.width_m) > 0.005:
            found.append(f"Road width {f.width_m:g} m was entered; city data says {road.width_m:g} m.")
        width = f.width_m or road.width_m
        if width is None:
            continue
        for i in f.edge_indexes:
            gap = road.line.distance(site.edges[i].interpolate(0.5, normalized=True)) - width / 2
            if abs(gap) > GAP_WARNING_M:
                found.append(f"Edge {i + 1} is {abs(gap):.0f} m {'short of' if gap > 0 else 'inside'} the road "
                             "boundary implied by the road width. Setbacks assume the edge is on the road boundary.")
    return found


def _assumptions(floor_height: float) -> list[str]:
    return [
        f"Floor to floor height {floor_height:g} m; ground level equals road level.",
        "Floor area is every modelled floor, nothing excluded.",
        "Every wall has windows, so the larger boundary distance applies.",
        "Plot edges marked as road lie on the road boundary; road width means right-of-way.",
        "The road is taken to carry on straight past the ends of each road side.",
        f"Tower floor at most {TOWER_MAX_PLATE_M2:,.0f} m²; any floor at least {MIN_PLATE_M2:.0f} m² and "
        f"{MIN_WIDTH_M:.0f} m wide.",
        f"The garden variant keeps its floor at {GARDEN_SHARE:.0%} of the low block.",
    ]


def compute(request: AnalyzeRequest, context: Context, rules: RuleBook) -> dict:
    plot = to_utm(parse_plot(request.plot))
    frontages = [Frontage(tuple(f.edge_indexes), f.road_id, f.width_m) for f in request.frontages]
    site = build_site(plot, frontages)
    kind = request.building_type
    supported = context.zone_covers(plot)
    result = {
        "status": "ok", "plot_area_m2": plot.area,
        "zone": {"supported": supported, "code": context.zone_code if supported else None},
        "rules": [asdict(r) for r in rules.all() if kind in r.building_types],
        "assumptions": _assumptions(request.floor_height_m),
        "setbacks": [], "regimes": [], "designs": [], "attempts": [], "binding": None, "what_if": [],
        "warnings": [], "rules_version": rules.version, "data_version": context.data_version,
    }
    if not supported:
        return {**result, "status": "unsupported_zone"}
    if not frontages:
        return {**result, "status": "needs_frontage"}
    result["warnings"] = _warnings(context, site)
    if any(f.width_m is None for f in frontages):
        return {**result, "status": "needs_road_width"}
    result["setbacks"] = _setbacks(rules, site)

    cases = [Case("", site, kind), *_what_if_cases(rules, site, kind)]
    jobs = [(case, regime) for case in cases for regime in REGIMES]
    wanted = list(dict.fromkeys(_space_key(job) for job in jobs
                                if evaluate(rules, job[0].site, job[0].building_type, job[1]).allowed))
    spaces = dict(zip(wanted, parallel_map(lambda k: slices(rules, k[0], k[1], request.floor_height_m), wanted)))
    answers = parallel_map(lambda job: _regime_job(rules, spaces, job), jobs)
    per_case = [answers[i:i + len(REGIMES)] for i in range(0, len(answers), len(REGIMES))]
    main = {status.id: (status, cut, bound) for status, cut, bound in per_case[0]}

    height, drawn = request.floor_height_m, {}

    def outline(polygons) -> dict:  # floors with the same outline are converted once
        key = tuple(map(id, polygons))
        if key not in drawn:
            drawn[key] = geojson(polygons)
        return drawn[key]

    for regime in REGIMES:
        status, cut, bound = main[regime]
        result["regimes"].append({
            "id": regime, "allowed": status.allowed, "reasons": status.reasons, "unknowns": status.unknowns,
            "limits": asdict(bound) if bound else None,
            "slices": [{"level": s.level, "base_m": s.top_m - height, "top_m": s.top_m, "geometry": outline(s.pieces)}
                       for s in cut],
        })
        if len(cut) == MAX_FLOORS:
            result["warnings"].append(f"The allowed space was cut off at {MAX_FLOORS} floors.")

    def design_job(name: str):
        status, cut, _ = main[ORDINARY if name == "low_block" else HIGH]
        return FAMILIES[name](rules, site, kind, status, cut)

    names = list(FAMILIES)
    made = dict(zip(names, parallel_map(design_job, names)))
    outcomes = [made[n] for n in names]
    if not any(isinstance(made[n], Design) for n in names if n != "low_block"):
        status, cut, _ = main[ORDINARY]
        outcomes.append(second_ordinary(rules, site, kind, status, cut, made["low_block"]))
    designs = [o for o in outcomes if isinstance(o, Design)]
    result["designs"] = [_design_json(d, plot.area) for d in designs]
    result["attempts"] = [asdict(o) for o in outcomes if isinstance(o, Attempt)]

    status, _, bound = _best(per_case[0])
    tall = main[HIGH][0]
    nothing = None if designs else next(a["reason"] for a in result["attempts"] if a["id"] == "low_block")
    result["binding"] = {
        **asdict(bound), "text": sentence(rules, bound, status, None if tall.allowed else tall.reasons[0], nothing),
        "best_design_m2": max((d.gfa_m2 for d in designs), default=0.0),
    }
    for case, results in zip(cases[1:], per_case[1:]):
        other = _best(results)[2]
        result["what_if"].append({"label": case.label, "achievable_m2": other.achievable_m2,
                                  "delta_m2": other.achievable_m2 - bound.achievable_m2, "limit": other.limit})
    return result


def nearby_roads(context: Context, plot_geojson: dict) -> dict:
    plot = to_utm(parse_plot(plot_geojson))
    supported = context.zone_covers(plot)
    found = []
    for road in context.roads_near(plot, ROAD_SEARCH_M):
        edges = suggest_edges(plot, road.line, road.width_m)
        if edges:
            found.append({"road_id": road.road_id, "name": road.name, "width_m": road.width_m,
                          "source": road.source, "distance_m": road.line.distance(plot), "suggested_edges": edges})
    # Where several road records claim the same edges, preselect the narrowest known width.
    claimed: set[int] = set()
    for road in sorted(found, key=lambda r: (r["width_m"] is None, r["width_m"] or 0, r["distance_m"], r["road_id"])):
        road["preselected"] = not claimed.intersection(road["suggested_edges"])
        if road["preselected"]:
            claimed.update(road["suggested_edges"])
    found.sort(key=lambda r: (not r["preselected"], r["distance_m"], r["road_id"]))
    return {"zone": {"supported": supported, "code": context.zone_code if supported else None}, "roads": found}
