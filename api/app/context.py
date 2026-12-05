"""Frozen city data: zone outline and roads. Loaded once per directory, then read only."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path

import shapely
from shapely.geometry import Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.geometry import to_utm

ZONE_SLACK_M = 0.5


class DataError(Exception):
    pass


@dataclass(frozen=True)
class Road:
    road_id: str
    name: str | None
    width_m: float | None
    surface_width_m: float | None
    source: str
    line: BaseGeometry


class Context:
    def __init__(self, zone: BaseGeometry, zone_code: str, roads: list[Road], data_version: str):
        self.zone_code = zone_code
        self.data_version = data_version
        self.roads = tuple(roads)
        self._by_id = {r.road_id: r for r in roads}
        self._zone = zone.buffer(ZONE_SLACK_M)
        shapely.prepare(self._zone)
        self._tree = shapely.STRtree([r.line for r in roads])
        # Thread safety of prepared geometries and the spatial index is not confirmed,
        # so queries go through one lock. They are short.
        self._query_lock = threading.Lock()
        self.zone_covers(self._zone.representative_point().buffer(1.0))  # warm both
        self.roads_near(self._zone.representative_point().buffer(1.0))

    def road(self, road_id: str | None) -> Road | None:
        return self._by_id.get(road_id)

    @property
    def zone(self) -> BaseGeometry:
        return self._zone

    def zone_covers(self, plot_utm: Polygon) -> bool:
        with self._query_lock:
            return bool(self._zone.covers(plot_utm))

    def roads_near(self, plot_utm: Polygon, radius_m: float = 40.0) -> list[Road]:
        with self._query_lock:
            found = self._tree.query(plot_utm, predicate="dwithin", distance=radius_m)
        near = [self.roads[int(i)] for i in found]
        return sorted(near, key=lambda r: (r.line.distance(plot_utm), r.road_id))


def _features(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["features"]


def _read(data_dir: Path) -> Context:
    try:
        zone_features = _features(data_dir / "zone.geojson")
        road_features = _features(data_dir / "roads.geojson")
        version = json.loads((data_dir / "meta.json").read_text(encoding="utf-8"))["data_version"]
        if not zone_features or not road_features:
            raise DataError("City data is empty.")
        zone = unary_union([to_utm(shape(f["geometry"])) for f in zone_features])
        roads = [
            Road(
                road_id=p["road_id"], name=p.get("name"), width_m=p.get("width_m"),
                surface_width_m=p.get("surface_width_m"), source=p.get("source", ""),
                line=to_utm(shape(f["geometry"])),
            )
            for f in road_features
            for p in [f["properties"]]
        ]
        return Context(zone, zone_features[0]["properties"]["subzone"], roads, version)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DataError(f"City data could not be read: {type(error).__name__}") from error


_cache: dict[Path, Context] = {}
_load_lock = threading.Lock()


def load_context(data_dir: Path) -> Context:
    key = Path(data_dir).resolve()
    found = _cache.get(key)
    if found is None:
        with _load_lock:
            found = _cache.get(key)
            if found is None:
                found = _cache[key] = _read(key)
    return found
