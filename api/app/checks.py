"""Re-tests a design from its floor shapes alone.

Deliberately shares no setback or limit code with the code that builds candidates: it reads the
same rule numbers and measures the result again.
"""
from __future__ import annotations

from dataclasses import dataclass

from shapely.ops import unary_union

from app.concurrency import check_time
from app.geometry import HIGH, ORDINARY, TOL_AREA_M2, TOL_M, FloorPlate, Site
from app.rules import RuleBook, UnverifiedRule

PASS, FAIL, UNKNOWN, NA = "PASS", "FAIL", "UNKNOWN", "N/A"


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    status: str
    required: float | None = None
    actual: float | None = None
    unit: str | None = None
    rule_id: str = ""
    note: str | None = None


def fits(checks) -> bool:
    return not any(c.status == FAIL for c in checks) and any(c.status == PASS for c in checks)


def classify(rules: RuleBook, plates: list[FloorPlate]) -> str:
    height = max(p.top_m for p in plates)
    area = sum(p.geom.area for p in plates)
    high = height >= rules.value("high_height_m") - 1e-9 or area >= rules.value("large_area_m2") - 1e-9
    return HIGH if high else ORDINARY


class _Facts:
    def __init__(self, rules: RuleBook, site: Site, building_type: str, plates: list[FloorPlate]):
        self.rules, self.site, self.type, self.plates = rules, site, building_type, plates
        self.floors = len({p.level for p in plates})
        self.height = max(p.top_m for p in plates)
        self.area = sum(p.geom.area for p in plates)
        # Stacked floors often reuse one outline: measure each distinct outline once.
        self.outlines = list({id(p.geom): p.geom for p in plates}.values())
        self.cover = unary_union(self.outlines)
        self._gaps: dict = {}
        self.land = site.plot.area
        self.open = self.land - self.cover.intersection(site.plot).area
        self.widths = {i: f.width_m for f in site.frontages for i in f.edge_indexes}
        self.width_known = bool(self.widths) and all(w is not None for w in self.widths.values())

    def gap(self, outline, name, line) -> float:
        """Distance from one floor outline to one line, remembered under `name`."""
        key = (id(outline), name)
        if key not in self._gaps:
            check_time()
            self._gaps[key] = outline.distance(line)
        return self._gaps[key]

    def value(self, rule_id: str) -> float:
        return self.rules.value(rule_id)

    def is_large(self) -> bool:
        return self.area > self.value("large_area_any_m2") or (
            self.height >= self.value("large_tall_height_m") and self.area > self.value("large_tall_area_m2"))

    def takes_taller_road_rule(self) -> bool:
        if self.type == "office":
            return True
        low = (self.floors <= self.value("road_low_floors") and self.height <= self.value("road_low_height_m")
               and not self.is_large())
        home = (self.floors <= self.value("home_floors") and self.height <= self.value("home_height_m")
                and self.area <= self.value("home_area_m2"))
        return not (low or home)

    def road_depth(self, width: float) -> float:
        depth = 0.0
        if width < self.value("road_narrow_width_m"):
            depth = max(0.0, self.value("road_narrow_centre_m") - width / 2)
        if self.takes_taller_road_rule():
            if width < self.value("road_mid_from_m"):
                depth = max(depth, self.value("road_taller_centre_m") - width / 2)
            elif width <= self.value("road_mid_to_m"):
                depth = max(depth, width * self.value("road_mid_fraction"))
            else:
                depth = max(depth, self.value("road_wide_setback_m"))
        return depth

    def land_open_pct_rule(self) -> str:
        return "open_land_residential_pct" if self.type == "condo" else "open_land_other_pct"

    def required_open(self) -> float:
        return max(self.value("osr_min_pct") / 100 * self.area,
                   self.value(self.land_open_pct_rule()) / 100 * self.land)


def _at_least(cid, label, required, actual, unit, rule_id, tolerance, note=None) -> Check:
    return Check(cid, label, PASS if actual >= required - tolerance else FAIL, required, actual, unit, rule_id, note)


def _at_most(cid, label, required, actual, unit, rule_id, tolerance, note=None) -> Check:
    return Check(cid, label, PASS if actual <= required + tolerance else FAIL, required, actual, unit, rule_id, note)


def _worst(pairs):
    """(required, actual) with the smallest margin."""
    return min(pairs, key=lambda p: (p[1] - p[0], -p[0]))


def _within_plot(f: _Facts) -> Check:
    allowed = f.site.plot.buffer(TOL_M)
    ok = all(allowed.covers(outline) for outline in f.outlines)
    return Check("within_plot", "Building stays inside the plot", PASS if ok else FAIL)


def _far(f):
    return _at_most("far", "Total floor area within the floor area ratio", f.value("far_max") * f.land, f.area,
                    "m²", "far_max", TOL_AREA_M2)


def _open_land(f):
    rule = f.land_open_pct_rule()
    return _at_least("open_space_land", "Open ground as a share of the land", f.value(rule) / 100 * f.land, f.open,
                     "m²", rule, TOL_AREA_M2)


def _osr(f):
    return _at_least("osr", "Open space against total floor area (OSR)", f.value("osr_min_pct") / 100 * f.area, f.open,
                     "m²", "osr_min_pct", TOL_AREA_M2)


def _permeable(f):
    need = f.value("permeable_share_pct") / 100 * f.required_open()
    fire = 0.0
    note = None
    if classify(f.rules, f.plates) == HIGH:
        ring = f.cover.buffer(f.value("fire_road_m"), quad_segs=64).difference(f.cover)
        fire = ring.intersection(f.site.plot).area
        note = "The fire road around the building is not counted as planting area."
    return _at_least("permeable", "Open ground left for planting", need, f.open - fire, "m²",
                     "permeable_share_pct", TOL_AREA_M2, note)


def _road_setback(f):
    if not f.width_known:
        return Check("road_setback", "Distance from the road", UNKNOWN, rule_id="road_mid_fraction",
                     note="Road width is not known.")
    pairs = [(f.road_depth(w), min(f.gap(g, ("road", i), f.site.road_line(i)) for g in f.outlines))
             for i, w in f.widths.items()]
    required, actual = _worst(pairs)
    return _at_least("road_setback", "Distance from the road", required, actual, "m", "road_mid_fraction", TOL_M)


def _neighbour_setback(f):
    sides = f.site.neighbour_edges()
    if not sides:
        return Check("neighbour_setback", "Distance from neighbouring land", NA, rule_id="neighbour_low_m")
    pairs = []
    for p in f.plates:
        low = p.top_m <= f.value("neighbour_low_top_m") + 1e-9
        required = f.value("neighbour_low_m" if low else "neighbour_high_m")
        pairs.append((required, min(f.gap(p.geom, ("edge", i), f.site.edges[i]) for i in sides)))
    required, actual = _worst(pairs)
    return _at_least("neighbour_setback", "Distance from neighbouring land (walls with openings)", required, actual,
                     "m", "neighbour_low_m" if required == f.value("neighbour_low_m") else "neighbour_high_m", TOL_M)


def _height_plane(f):
    if not f.width_known:
        return Check("height_plane", "Height against distance across the road", UNKNOWN, rule_id="plane_ratio",
                     note="Road width is not known.")
    ratio = f.value("plane_ratio")
    lines = {i: f.site.road_line(i) for i in f.widths}
    pairs = [(max(0.0, p.top_m / ratio - w), f.gap(p.geom, ("road", i), lines[i]))
             for p in f.plates for i, w in f.widths.items()]
    required, actual = _worst(pairs)
    return _at_least("height_plane", "Height against distance across the road", required, actual, "m",
                     "plane_ratio", TOL_M, "Distance needed behind the road boundary at the tightest floor.")


def _road_access(f):
    rule = "access_row_big_m" if f.area > f.value("access_big_area_m2") + TOL_AREA_M2 else "access_row_m"
    label = "Plot side on a wide enough road"
    if not f.width_known:
        return Check("road_access", label, UNKNOWN, rule_id=rule, note="Road width is not known.")
    grouped: dict[object, list] = {}
    for n, front in enumerate(f.site.frontages):
        grouped.setdefault(front.road_id if front.road_id is not None else n, []).append(front)
    need_side, need_width = f.value("access_side_m"), f.value(rule)
    usable = [min(x.width_m for x in fs) for fs in grouped.values()
              if sum(f.site.frontage_length(x) for x in fs) >= need_side - TOL_M]
    best = max(usable, default=0.0)
    return _at_least("road_access", label, need_width, best, "m", rule, 0.0,
                     f"Needs a side of {need_side:g} m or more on the road. Value shown is the road right-of-way.")


def _high_setback(f):
    actual = min(f.gap(g, ("edge", i), edge) for g in f.outlines for i, edge in enumerate(f.site.edges))
    return _at_least("high_setback", "Distance from other land and public road (tall or very large)",
                     f.value("high_setback_m"), actual, "m", "high_setback_m", TOL_M)


def _far_high(f):
    return _at_most("far_high", "Floor area ratio cap for tall or very large buildings",
                    f.value("far_high_max") * f.land, f.area, "m²", "far_high_max", TOL_AREA_M2)


def _office_road(f):
    limit = f.value("office_area_m2")
    label = "Road needed for a large office"
    if f.area <= limit + TOL_AREA_M2:
        return Check("office_road", label, NA, rule_id="office_area_m2", note=f"Applies above {limit:,.0f} m².")
    widest = max((w for w in f.widths.values() if w is not None), default=None)
    if widest is not None and widest >= f.value("office_row_m"):
        return Check("office_road", label, PASS, f.value("office_row_m"), widest, "m", "office_row_m")
    return Check("office_road", label, UNKNOWN, f.value("office_row_m"), widest, "m", "office_row_m",
                 "Also allowed within 500 m of a mass transit station, which is not checked.")


def check_design(rules: RuleBook, site: Site, building_type: str, plates: list[FloorPlate]) -> list[Check]:
    f = _Facts(rules, site, building_type, plates)
    high = classify(rules, plates) == HIGH
    wanted = [
        ("within_plot", _within_plot), ("far", _far), ("open_space_land", _open_land), ("osr", _osr),
        ("permeable", _permeable), ("road_setback", _road_setback), ("neighbour_setback", _neighbour_setback),
        ("height_plane", _height_plane),
    ]
    if high:
        wanted += [("road_access", _road_access), ("high_setback", _high_setback), ("far_high", _far_high)]
    if building_type == "office":
        wanted.append(("office_road", _office_road))

    results: list[Check] = []
    for check_id, build in wanted:
        try:
            results.append(build(f))
        except UnverifiedRule as missing:
            results.append(Check(check_id, check_id.replace("_", " "), UNKNOWN, rule_id=str(missing),
                                 note="This rule is not verified."))

    def not_checked(rule_id: str, note: str | None = None) -> None:
        r = rules.get(rule_id)
        results.append(Check(rule_id, r.label, UNKNOWN, rule_id=rule_id, note=note or r.notes))

    if high:
        not_checked("road_continuity")
        not_checked("access_width_to_building")
    elif f.is_large():
        not_checked("large_building_other")
    if f.floors > rules.value("road_low_floors"):
        not_checked("front_open_space")
    if len({front.road_id for front in site.frontages}) > 1:
        not_checked("two_road_rule")
    not_checked("parking", "Not checked in this version.")
    not_checked("eia")
    return results
