"""Plot validation, projection, edges and frontage. All maths is in metres (UTM 47N)."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Point, Polygon

TOL_M = 0.02
TOL_AREA_M2 = 0.5
MIN_PLOT_M2 = 20.0
MAX_PLOT_M2 = 200_000.0
MIN_POINTS = 3
MAX_POINTS = 200
MAX_ROAD_WIDTH_M = 200.0
FRONTAGE_SLACK_M = 5.0
FRONTAGE_ANGLE_DEG = 30.0
UNKNOWN_WIDTH_SEARCH_M = 10.0
ORDINARY, HIGH = "ordinary", "high_large"

# pyproj Transformers (3.1 and later) are safe to share between threads.
_TO_UTM = Transformer.from_crs(4326, 32647, always_xy=True)
_TO_WGS = Transformer.from_crs(32647, 4326, always_xy=True)


class PlotError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _project(geom, transformer: Transformer):
    def f(coords: np.ndarray) -> np.ndarray:
        x, y = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    return shapely.transform(geom, f)


def to_utm(geom):
    return _project(geom, _TO_UTM)


def to_wgs(geom):
    return _project(geom, _TO_WGS)


def _number(v) -> bool:
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:  # a whole number too large for a float
        return False


def parse_plot(geojson: dict) -> Polygon:
    """Validate a GeoJSON polygon (WGS84). Vertex order is kept; nothing is repaired."""
    if not isinstance(geojson, dict) or geojson.get("type") != "Polygon":
        raise PlotError("not_polygon", "The plot must be a single polygon.")
    rings = geojson.get("coordinates")
    if not isinstance(rings, list) or not rings or not isinstance(rings[0], list):
        raise PlotError("not_polygon", "The plot has no outline.")
    if len(rings) > 1:
        raise PlotError("has_holes", "Plots with holes are not supported.")
    ring: list[tuple[float, float]] = []
    for p in rings[0]:
        if not (isinstance(p, (list, tuple)) and len(p) >= 2 and _number(p[0]) and _number(p[1])
                and -180 <= p[0] <= 180 and -90 <= p[1] <= 90):
            raise PlotError("bad_coordinates", "A corner has invalid coordinates.")
        q = (round(float(p[0]), 8), round(float(p[1]), 8))
        if not ring or ring[-1] != q:
            ring.append(q)
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring.pop()
    if len(set(ring)) < MIN_POINTS:
        raise PlotError("too_few_points", "A plot needs at least three different corners.")
    if len(ring) > MAX_POINTS:
        raise PlotError("too_many_points", f"A plot may have at most {MAX_POINTS} corners.")
    poly = Polygon(ring)
    metric = to_utm(poly)
    if not all(math.isfinite(v) for v in metric.bounds):
        raise PlotError("bad_coordinates", "The plot is outside the supported map area.")
    if not metric.is_valid:
        if metric.convex_hull.area < MIN_PLOT_M2:
            raise PlotError("too_small", f"The plot is smaller than {MIN_PLOT_M2:.0f} m².")
        raise PlotError("self_intersecting", "The plot outline crosses or touches itself.")
    if metric.area < MIN_PLOT_M2:
        raise PlotError("too_small", f"The plot is smaller than {MIN_PLOT_M2:.0f} m².")
    if metric.area > MAX_PLOT_M2:
        raise PlotError("too_large", f"The plot is larger than {MAX_PLOT_M2:,.0f} m².")
    return poly


@dataclass(frozen=True)
class Frontage:
    edge_indexes: tuple[int, ...]
    road_id: str | None
    width_m: float | None


@dataclass(frozen=True)
class Site:
    plot: Polygon
    edges: tuple[LineString, ...]
    frontages: tuple[Frontage, ...]

    def frontage_edges(self) -> list[int]:
        return sorted(i for f in self.frontages for i in f.edge_indexes)

    def neighbour_edges(self) -> list[int]:
        front = set(self.frontage_edges())
        return [i for i in range(len(self.edges)) if i not in front]

    def road_line(self, index: int) -> LineString:
        """A road side, carried on straight past either end that does not meet more of the same road side.

        The road does not stop where the plot side stops, so distances to it are measured square
        to this line. Used by the road setback and the height-across-the-road rule.
        """
        own = next(set(f.edge_indexes) for f in self.frontages if index in f.edge_indexes)
        (x1, y1), (x2, y2) = self.edges[index].coords
        length = math.hypot(x2 - x1, y2 - y1)
        min_x, min_y, max_x, max_y = self.plot.bounds
        reach = math.hypot(max_x - min_x, max_y - min_y)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        if (index - 1) % len(self.edges) not in own:
            x1, y1 = x1 - ux * reach, y1 - uy * reach
        if (index + 1) % len(self.edges) not in own:
            x2, y2 = x2 + ux * reach, y2 + uy * reach
        return LineString([(x1, y1), (x2, y2)])

    def frontage_length(self, f: Frontage) -> float:
        return sum(self.edges[i].length for i in f.edge_indexes)


@dataclass(frozen=True)
class FloorPlate:
    level: int
    top_m: float
    geom: Polygon


def edges_of(plot: Polygon) -> tuple[LineString, ...]:
    c = list(plot.exterior.coords)
    return tuple(LineString([c[i], c[i + 1]]) for i in range(len(c) - 1))


def build_site(plot_utm: Polygon, frontages) -> Site:
    edges = edges_of(plot_utm)
    seen: set[int] = set()
    for f in frontages:
        if not f.edge_indexes:
            raise PlotError("bad_frontage", "A road frontage has no plot edge.")
        for i in f.edge_indexes:
            if not 0 <= i < len(edges):
                raise PlotError("bad_frontage", f"The plot has no edge number {i}.")
            if i in seen:
                raise PlotError("bad_frontage", f"Edge {i} is assigned to more than one road.")
            seen.add(i)
        w = f.width_m
        if w is not None and not (math.isfinite(w) and 0 < w <= MAX_ROAD_WIDTH_M):
            raise PlotError("bad_road_width", f"Road width must be above 0 and at most {MAX_ROAD_WIDTH_M:.0f} m.")
    return Site(plot_utm, edges, tuple(frontages))


def pieces(geom, min_area: float = 1.0) -> list[Polygon]:
    """All polygons inside a geometry that are at least min_area, largest first."""
    found: list[Polygon] = []
    stack = [geom]
    while stack:
        g = stack.pop()
        if g.is_empty:
            continue
        if g.geom_type == "Polygon":
            if g.area >= min_area:
                found.append(g)
        elif hasattr(g, "geoms"):
            stack.extend(g.geoms)
    return sorted(found, key=lambda p: (-p.area, p.bounds))


def _bearing(line: LineString, at: float) -> tuple[float, float]:
    a = line.interpolate(max(0.0, at - 0.5))
    b = line.interpolate(min(line.length, at + 0.5))
    return b.x - a.x, b.y - a.y


def suggest_edges(plot_utm: Polygon, road_line, width_m: float | None) -> list[int]:
    """Edges that face a road centreline: near it, roughly parallel, and on the outward side."""
    reach = (width_m or UNKNOWN_WIDTH_SEARCH_M) / 2 + FRONTAGE_SLACK_M
    parts = list(road_line.geoms) if hasattr(road_line, "geoms") else [road_line]
    ccw = plot_utm.exterior.is_ccw
    out: list[int] = []
    for i, edge in enumerate(edges_of(plot_utm)):
        mid: Point = edge.interpolate(0.5, normalized=True)
        part = min(parts, key=mid.distance)
        if part.distance(mid) > reach:
            continue
        at = part.project(mid)
        near = part.interpolate(at)
        (x1, y1), (x2, y2) = edge.coords
        ex, ey = x2 - x1, y2 - y1
        rx, ry = _bearing(part, at)
        norm = math.hypot(ex, ey) * math.hypot(rx, ry)
        if norm == 0:
            continue
        angle = math.degrees(math.acos(min(1.0, abs(ex * rx + ey * ry) / norm)))
        nx, ny = (ey, -ex) if ccw else (-ey, ex)
        outward = nx * (near.x - mid.x) + ny * (near.y - mid.y) >= 0
        if angle <= FRONTAGE_ANGLE_DEG and outward:
            out.append(i)
    return out
