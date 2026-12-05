"""Fetch the frozen city snapshot used by the tool.

Only geometry and the listed fields are requested. Building layers on this server also hold
owner, tax, resident and address fields: they are never asked for.

Run: uv run --project api python scripts/fetch_context.py
Uses curl because the server's certificate chain fails Python's check (curl verifies it).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from shapely.geometry import MultiPolygon, Polygon, mapping

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PUBLIC = ROOT / "web" / "public" / "data"
BASE = "https://cpudgiapp.bangkok.go.th/arcgis/rest/services"
ZONE_LAYER = "GI_Platform/BMAGI_Planing/MapServer/1"
ROAD_LAYERS = ("ROAD/ROAD_BMA/MapServer/0", "ROAD/ROAD_BMA/MapServer/1", "ROAD/ROAD_BMA/MapServer/2")
BUILDING_LAYER = "EXTERNAL/BUILDING/MapServer/0"
SUBZONE = "ย.๙-๕"
MARGIN = 0.003
BOX = (100.5649 - MARGIN, 13.7543 - MARGIN, 100.5796 + MARGIN, 13.8018 + MARGIN)
PARALLEL = 4  # be polite to a public server
DECIMALS = 6
BUILDING_DECIMALS = 5  # about 1 m: context only, keeps the download small

_log_lock = threading.Lock()


def log(message: str) -> None:
    with _log_lock:
        print(message, flush=True)


def query(layer: str, **params) -> dict:
    params.setdefault("f", "json")
    url = f"{BASE}/{urllib.parse.quote(layer)}/query?{urllib.parse.urlencode(params)}"
    for attempt in range(1, 4):
        run = subprocess.run(["curl", "-sS", "-m", "90", "-A", "mcp-client/1.0", url],
                             capture_output=True, text=True)
        if run.returncode == 0:
            try:
                body = json.loads(run.stdout)
                if "error" not in body:
                    return body
                problem = str(body["error"])
            except ValueError:
                problem = "reply was not JSON"
        else:
            problem = run.stderr.strip()
        log(f"  retry {attempt} on {layer}: {problem[:150]}")
        time.sleep(2 * attempt)
    raise SystemExit(f"Giving up on {layer}")


def in_box() -> dict:
    return dict(geometry=",".join(f"{v:.6f}" for v in BOX), geometryType="esriGeometryEnvelope",
                inSR=4326, spatialRel="esriSpatialRelIntersects")


def fetch(layer: str, fields: str, page: int, where: str = "1=1", boxed: bool = True,
          decimals: int = DECIMALS) -> list[dict]:
    area = in_box() if boxed else {}
    total = query(layer, where=where, returnCountOnly="true", **area)["count"]

    def one(offset: int) -> list[dict]:
        body = query(layer, where=where, outFields=fields, returnGeometry="true", outSR=4326,
                     geometryPrecision=decimals, orderByFields="OBJECTID", resultOffset=offset,
                     resultRecordCount=page, **area)
        log(f"  {layer.split('/')[-3]}/{layer.split('/')[-1]} {offset + len(body['features'])}/{total}")
        return body["features"]

    with ThreadPoolExecutor(PARALLEL) as pool:
        found = [f for batch in pool.map(one, range(0, total, page)) for f in batch]
    unique = len({f["attributes"]["OBJECTID"] for f in found})
    if len(found) != total or unique != total:
        raise SystemExit(f"{layer}: expected {total} records, got {len(found)} ({unique} unique)")
    return found


def polygon(geometry: dict):
    """Esri rings to GeoJSON: clockwise rings are outlines, anticlockwise rings are holes."""
    rings = [Polygon(r) for r in geometry.get("rings", []) if len(r) >= 4]
    outers = [r for r in rings if not r.exterior.is_ccw]
    holes = [r for r in rings if r.exterior.is_ccw]
    if not outers:
        outers, holes = rings, []
    if not outers:
        return None
    built = []
    for outer in outers:
        inside = [h.exterior.coords for h in holes if outer.covers(h.representative_point())]
        built.append(Polygon(outer.exterior.coords, inside))
    return mapping(built[0] if len(built) == 1 else MultiPolygon(built))


def line(geometry: dict):
    paths = [p for p in geometry.get("paths", []) if len(p) >= 2]
    if not paths:
        return None
    if len(paths) == 1:
        return {"type": "LineString", "coordinates": paths[0]}
    return {"type": "MultiLineString", "coordinates": paths}


def positive(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, 2) if number > 0 else None


def collection(features: list[dict]) -> bytes:
    return json.dumps({"type": "FeatureCollection", "features": features},
                      ensure_ascii=False, separators=(",", ":")).encode()


def feature(geometry, properties: dict) -> dict:
    return {"type": "Feature", "geometry": geometry, "properties": properties}


def write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(payload)
    os.replace(temporary, path)


def main() -> None:
    zone = []
    for f in fetch(ZONE_LAYER, "OBJECTID,LUP_ZONE,LUP_SUBZON,LUP_FAR,LUP_OSR", 1000,
                   where=f"LUP_SUBZON='{SUBZONE}'", boxed=False):
        a = f["attributes"]
        zone.append(feature(polygon(f["geometry"]), {"code": a["LUP_ZONE"], "subzone": a["LUP_SUBZON"],
                                                    "far": a["LUP_FAR"], "osr": a["LUP_OSR"]}))
    if not zone:
        raise SystemExit("Zone not found")

    roads = []
    for layer in ROAD_LAYERS:
        number = layer.rsplit("/", 1)[1]
        for f in fetch(layer, "OBJECTID,ROAD_NAME,ROAD_WIDTH,SURFACE_WIDTH", 1000):
            a, shape_ = f["attributes"], line(f.get("geometry") or {})
            if shape_ is None:
                continue
            name = (a.get("ROAD_NAME") or "").strip() or None
            roads.append(feature(shape_, {
                "road_id": f"L{number}-{a['OBJECTID']}", "name": name,
                "width_m": positive(a.get("ROAD_WIDTH")),
                "surface_width_m": positive(a.get("SURFACE_WIDTH")),
                "source": f"BMA GIS ROAD_BMA layer {number}"}))

    buildings = []
    for f in fetch(BUILDING_LAYER, "OBJECTID,BL_HEIGHT,BL_NSTOREY", 2000,
                   decimals=BUILDING_DECIMALS):
        a, shape_ = f["attributes"], polygon(f.get("geometry") or {})
        if shape_ is None:
            continue
        storeys = str(a.get("BL_NSTOREY") or "").strip()
        height = positive(a.get("BL_HEIGHT"))
        buildings.append(feature(shape_, {"h": None if height is None else round(height, 1),
                                          "floors": int(storeys) if storeys.isdigit() else None}))

    outputs = {"zone.geojson": collection(zone), "roads.geojson": collection(roads),
               "buildings.geojson": collection(buildings)}
    digest = hashlib.sha256(b"".join(outputs[k] for k in sorted(outputs))).hexdigest()[:16]
    meta = {"data_version": digest,
            "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "source": BASE, "layers": [ZONE_LAYER, *ROAD_LAYERS, BUILDING_LAYER],
            "counts": {"zone": len(zone), "roads": len(roads), "buildings": len(buildings)},
            "credit": "Department of City Planning and Urban Development, Bangkok Metropolitan Administration"}
    write(DATA / "zone.geojson", outputs["zone.geojson"])
    write(DATA / "roads.geojson", outputs["roads.geojson"])
    write(DATA / "meta.json", json.dumps(meta, indent=1).encode())
    PUBLIC.mkdir(parents=True, exist_ok=True)
    for name, payload in outputs.items():
        write(PUBLIC / name, payload)
    shutil.copy(DATA / "meta.json", PUBLIC / "meta.json")
    shutil.copy(DATA / "demo_plots.json", PUBLIC / "demo_plots.json")
    for name, payload in outputs.items():
        log(f"{name}: {len(payload) / 1e6:.2f} MB")
    log(json.dumps(meta["counts"]) + f" version {digest}")


if __name__ == "__main__":
    main()
