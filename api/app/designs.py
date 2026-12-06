"""Deterministic design families. Each returns a design that passes the checker, or says why not."""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from shapely.geometry import Polygon

from app.checks import Check, check_design, classify, fits
from app.concurrency import check_time
from app.envelope import Slice
from app.geometry import HIGH, FloorPlate, Site, pieces
from app.regimes import RegimeStatus
from app.rules import RuleBook

# Planning assumptions, not law. They are reported with every result.
TOWER_MAX_PLATE_M2 = 1200.0
MIN_PLATE_M2 = 100.0
MIN_WIDTH_M = 6.0
PODIUM_FLOORS = (2, 3, 4, 5)
PODIUM_RATIO = 1.2
GARDEN_SHARE = 0.75
OFFSET_PRECISION_M = 1e-6
GAIN_M2 = 0.5  # a candidate must beat the best by this much; ties keep fewer floors


@dataclass(frozen=True)
class Design:
    id: str
    label: str
    regime: str
    plates: list[FloorPlate]
    checks: list[Check]
    footprint_m2: float
    open_space_m2: float

    @property
    def floors(self) -> int:
        return len(self.plates)

    @property
    def height_m(self) -> float:
        return max(p.top_m for p in self.plates)

    @property
    def gfa_m2(self) -> float:
        return sum(p.geom.area for p in self.plates)


@dataclass(frozen=True)
class Attempt:
    id: str
    reason: str


def _usable(p: Polygon) -> bool:
    return p.area >= MIN_PLATE_M2 and not p.buffer(-MIN_WIDTH_M / 2).is_empty


class Seen:
    """Shapes already worked out during one search.

    Floors often share an outline, so the same offsets and cuts come up again and again, and they are
    the costly steps. One instance per design form, so it is never shared between threads. Each entry
    keeps its inputs, so an id cannot be reused while the entry lives.
    """

    def __init__(self):
        self._offsets: dict = {}
        self._usable: dict = {}
        self._cuts: dict = {}

    def offset(self, base: Polygon, depth: float) -> Polygon | None:
        """The largest part of `base` moved inward by `depth`."""
        key = (id(base), depth)
        if key not in self._offsets:
            found = pieces(base.buffer(-depth, join_style="mitre"))
            self._offsets[key] = (base, found[0] if found else None)
        return self._offsets[key][1]

    def usable(self, p: Polygon) -> bool:
        if id(p) not in self._usable:
            self._usable[id(p)] = (p, _usable(p))
        return self._usable[id(p)][1]

    def cut(self, a: Polygon, b: Polygon) -> list[Polygon]:
        """The parts of `a` that lie on `b`."""
        key = (id(a), id(b))
        if key not in self._cuts:
            self._cuts[key] = (a, b, pieces(a.intersection(b)))
        return self._cuts[key][2]


def shrink_until(base: Polygon, ok: Callable[[Polygon], bool], seen: Seen | None = None) -> Polygon | None:
    """The largest inward offset of `base` that satisfies `ok` and is still a usable floor."""
    seen = seen or Seen()
    if ok(base):
        return base if seen.usable(base) else None
    min_x, min_y, max_x, max_y = base.bounds
    low, high, passing = 0.0, min(max_x - min_x, max_y - min_y) / 2, []
    while high - low > OFFSET_PRECISION_M:
        check_time()
        mid = (low + high) / 2
        found = seen.offset(base, mid)
        if found is None:
            high = mid
        elif ok(found):
            high = mid
            passing.append(found)
        else:
            low = mid
    # Usability is the costly test, so only ask from the largest passing floor downwards.
    return next((p for p in reversed(passing) if seen.usable(p)), None)


class _Limits:
    """Whole-building area limits, used while shaping. The checker measures them again."""

    def __init__(self, rules: RuleBook, site: Site, building_type: str, status: RegimeStatus):
        self.land = site.plot.area
        self.site = site
        self.cap = min(status.gfa_cap_m2, rules.value("far_max") * self.land)
        self.osr = rules.value("osr_min_pct") / 100
        land_rule = "open_land_residential_pct" if building_type == "condo" else "open_land_other_pct"
        self.land_open = rules.value(land_rule) / 100 * self.land
        self.share = rules.value("permeable_share_pct") / 100
        self.fire = rules.value("fire_road_m")
        self.high = status.id == HIGH
        self._fire_roads: dict = {}

    def _fire_road_m2(self, cover: Polygon) -> float:
        """Plot ground taken by the fire road around `cover`, a floor that lies on the plot."""
        if id(cover) not in self._fire_roads:
            outer = cover.buffer(self.fire, quad_segs=16)
            if cover.distance(self.site.plot.exterior) >= self.fire - 1e-6:
                area = outer.area - cover.area  # the whole ring is on the plot: no need to clip it
            else:
                area = outer.difference(cover).intersection(self.site.plot).area
            self._fire_roads[id(cover)] = (cover, area)
        return self._fire_roads[id(cover)][1]

    def ok(self, area: float, cover: Polygon) -> bool:
        if area > self.cap:
            return False
        open_ground = self.land - cover.area
        required = max(self.osr * area, self.land_open)
        if open_ground < required:
            return False
        planting = self.share * required
        if not self.high:
            return open_ground >= planting
        # The ring around any simple outline is at most perimeter x depth plus one circle.
        if open_ground - (cover.length * self.fire + math.pi * self.fire ** 2) >= planting:
            return True
        return open_ground - self._fire_road_m2(cover) >= planting


def _finish(rules, site, building_type, ident, label, regime, plates) -> Design | Attempt:
    results = check_design(rules, site, building_type, plates)
    if not fits(results):
        failed = ", ".join(c.label for c in results if c.status == "FAIL")
        return Attempt(ident, f"Did not pass: {failed or 'no rule could be verified'}.")
    if classify(rules, plates) != regime:
        return Attempt(ident, "The best shape found falls under the other set of rules.")
    cover = max(plates, key=lambda p: p.geom.area).geom
    return Design(ident, label, regime, plates, results, cover.area, site.plot.area - cover.area)


def _stack(cut: list[Slice], shapes: list[Polygon]) -> list[FloorPlate]:
    return [FloorPlate(s.level, s.top_m, g) for s, g in zip(cut, shapes)]


def _closed(ident: str, status: RegimeStatus, cut: list[Slice]) -> Attempt | None:
    if not status.allowed:
        return Attempt(ident, status.reasons[0])
    if not cut:
        return Attempt(ident, "The setbacks leave no buildable ground.")
    return None


def _no_room(ident: str) -> Attempt:
    return Attempt(ident, f"No floor of at least {MIN_PLATE_M2:.0f} m² and {MIN_WIDTH_M:.0f} m wide "
                          "satisfies the area and open space limits.")


def _single_plate(rules, site, building_type, status, cut, ident, label, max_plate: float, tall_only: bool):
    """Same plate on every floor: try each floor count and keep the one with most floor area."""
    closed = _closed(ident, status, cut)
    if closed:
        return closed
    limits, seen = _Limits(rules, site, building_type, status), Seen()
    best: tuple[float, int, Polygon] | None = None
    for s in cut:
        n, base = s.level, s.pieces[0]
        if best and min(n * min(base.area, max_plate), limits.cap) <= best[0] + GAIN_M2:
            continue
        plate = shrink_until(base, lambda a, n=n: a.area <= max_plate and limits.ok(n * a.area, a), seen)
        if plate is None:
            continue
        area = n * plate.area
        if tall_only and classify(rules, _stack(cut[:n], [plate] * n)) != HIGH:
            continue
        if best is None or area > best[0] + GAIN_M2:
            best = (area, n, plate)
    if best is None:
        return _no_room(ident)
    _, n, plate = best
    return _finish(rules, site, building_type, ident, label, status.id, _stack(cut[:n], [plate] * n))


def low_block(rules, site, building_type, status, cut):
    return _single_plate(rules, site, building_type, status, cut, "low_block", "Low block", float("inf"), False)


def tower(rules, site, building_type, status, cut):
    return _single_plate(rules, site, building_type, status, cut, "tower", "Tower", TOWER_MAX_PLATE_M2, True)


def second_ordinary(rules, site, building_type, status, cut, first):
    """A second low form that leaves clearly more open ground than the first."""
    if not isinstance(first, Design):
        return Attempt("garden_block", "There is no first low block to vary.")
    return _single_plate(rules, site, building_type, status, cut, "garden_block", "Low block, more garden",
                         GARDEN_SHARE * first.footprint_m2, False)


def podium_tower(rules, site, building_type, status, cut):
    """The widest low podium that leaves enough open ground, then a slim tower standing on it.

    The podium is sized once, for the full permitted floor area, so it never depends on how
    tall the tower grows.
    """
    ident, label = "podium_tower", "Podium and tower"
    closed = _closed(ident, status, cut)
    if closed:
        return closed
    limits, seen = _Limits(rules, site, building_type, status), Seen()
    best: tuple[float, int, int, Polygon, Polygon] | None = None
    for p in PODIUM_FLOORS:
        if p >= len(cut):
            break
        podium = shrink_until(cut[p - 1].pieces[0], lambda a: limits.ok(limits.cap, a), seen)
        if podium is None:
            continue
        top_max = min(TOWER_MAX_PLATE_M2, podium.area / PODIUM_RATIO)
        for s in cut[p:]:
            n = s.level
            upper = seen.cut(s.pieces[0], podium)
            if not upper:
                continue
            bound = min(p * podium.area + (n - p) * min(upper[0].area, top_max), limits.cap)
            if best and not _better(bound, n, best[0], best[2]):
                continue
            top = shrink_until(upper[0], lambda a, n=n: a.area <= top_max
                               and p * podium.area + (n - p) * a.area <= limits.cap, seen)
            if top is None:
                continue
            area = p * podium.area + (n - p) * top.area
            if best and not _better(area, n, best[0], best[2]):
                continue
            if classify(rules, _stack(cut[:n], [podium] * p + [top] * (n - p))) == HIGH:
                best = (area, p, n, podium, top)
    if best is None:
        return Attempt(ident, "No podium wider than its tower satisfies the limits on this plot.")
    _, p, n, podium, top = best
    return _finish(rules, site, building_type, ident, label, status.id,
                   _stack(cut[:n], [podium] * p + [top] * (n - p)))


def _better(area: float, floors: int, best_area: float, best_floors: int) -> bool:
    """More floor area wins; for the same area, fewer floors."""
    if area > best_area + GAIN_M2:
        return True
    return area > best_area - GAIN_M2 and floors < best_floors


FAMILIES = {"tower": tower, "podium_tower": podium_tower, "low_block": low_block}
