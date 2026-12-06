"""Allowed space: for each floor, the plot minus boundary setbacks, road setback and height plane."""
from __future__ import annotations

from dataclasses import dataclass

from shapely.geometry import MultiLineString, Polygon
from shapely.ops import unary_union

from app.concurrency import check_time
from app.geometry import HIGH, ORDINARY, Site, pieces
from app.rules import RuleBook

MAX_FLOORS = 100
BUFFER_SEGMENTS = 64  # round caps stay within 8 mm of true distance up to 100 m


def road_setback_m(rules: RuleBook, width_m: float, taller: bool) -> float:
    """Depth behind the road boundary. `taller` is the wider rule of BMA cl.50."""
    narrow = 0.0
    if width_m < rules.value("road_narrow_width_m"):
        narrow = max(0.0, rules.value("road_narrow_centre_m") - width_m / 2)
    if not taller:
        return narrow
    if width_m < rules.value("road_mid_from_m"):
        return max(narrow, rules.value("road_taller_centre_m") - width_m / 2)
    if width_m <= rules.value("road_mid_to_m"):
        return width_m * rules.value("road_mid_fraction")
    return rules.value("road_wide_setback_m")


def neighbour_setback_m(rules: RuleBook, top_m: float, regime: str) -> float:
    if regime == HIGH:
        return rules.value("high_setback_m")
    if top_m <= rules.value("neighbour_low_top_m") + 1e-9:
        return rules.value("neighbour_low_m")
    return rules.value("neighbour_high_m")


def plane_depth_m(rules: RuleBook, top_m: float, width_m: float) -> float:
    return max(0.0, top_m / rules.value("plane_ratio") - width_m)


def front_depth_m(rules: RuleBook, width_m: float, top_m: float, regime: str, taller: bool = True) -> float:
    depth = max(road_setback_m(rules, width_m, taller), plane_depth_m(rules, top_m, width_m))
    return max(depth, rules.value("high_setback_m")) if regime == HIGH else depth


def edge_depths(rules: RuleBook, site: Site, regime: str, top_m: float) -> list[float]:
    widths: dict[int, float] = {}
    for f in site.frontages:
        if f.width_m is None:
            raise ValueError("Road width is needed to compute the allowed space.")
        for i in f.edge_indexes:
            widths[i] = f.width_m
    return [
        front_depth_m(rules, widths[i], top_m, regime) if i in widths else neighbour_setback_m(rules, top_m, regime)
        for i in range(len(site.edges))
    ]


def _strips(site: Site, sides: tuple[tuple[int, float], ...], road: bool):
    """The ground lost to these (side, depth) pairs: one buffer per distinct depth, far quicker than one
    per side on many-sided plots. Sides stay separate parts, so no side is smoothed into another."""
    by_depth: dict[float, list] = {}
    for i, depth in sides:
        if depth > 0:
            by_depth.setdefault(depth, []).append(site.road_line(i) if road else site.edges[i])
    return unary_union([MultiLineString(lines).buffer(depth, quad_segs=BUFFER_SEGMENTS)
                        for depth, lines in by_depth.items()])


def _region(site: Site, depths: tuple[float, ...], kept: dict) -> list[Polygon]:
    """`kept` remembers the plot minus its boundary strips, which floors share while road depths change."""
    roads = set(site.frontage_edges())
    boundary = tuple((i, d) for i, d in enumerate(depths) if i not in roads)
    if boundary not in kept:
        kept[boundary] = site.plot.difference(_strips(site, boundary, road=False))
    front = tuple((i, d) for i, d in enumerate(depths) if i in roads)
    return pieces(kept[boundary].difference(_strips(site, front, road=True)))


def floor_region(rules: RuleBook, site: Site, regime: str, top_m: float) -> list[Polygon]:
    return _region(site, tuple(edge_depths(rules, site, regime, top_m)), {})


@dataclass(frozen=True)
class Slice:
    level: int
    top_m: float
    pieces: tuple[Polygon, ...]


def slices(rules: RuleBook, site: Site, regime: str, floor_height_m: float) -> list[Slice]:
    found: list[Slice] = []
    depths: tuple[float, ...] | None = None
    region: list[Polygon] = []
    kept: dict = {}
    for level in range(1, MAX_FLOORS + 1):
        check_time()
        top = level * floor_height_m
        if regime == ORDINARY and top >= rules.value("high_height_m") - 1e-9:
            break
        needed = tuple(edge_depths(rules, site, regime, top))
        if needed != depths:  # lower floors often share their setbacks
            depths, region = needed, _region(site, needed, kept)
        if not region:
            break
        found.append(Slice(level, top, tuple(region)))
    return found
