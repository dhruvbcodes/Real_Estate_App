import json
import shutil
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import analyze as analyze_module
from app.concurrency import Busy
from app.main import create_app
from app.schemas import AnalyzeRequest
from conftest import RULES_PATH, geojson_of, rect_geojson, utm_poly

MINI = Path(__file__).parent / "fixtures" / "mini"


def body(w=40, d=50, width=12.0, building_type="condo", x=0.0, **more):
    return {"plot": rect_geojson(w, d, x), "building_type": building_type,
            "frontages": [{"edge_indexes": [0], "road_id": "south", "width_m": width}], **more}


@pytest.fixture
def app():
    return create_app(MINI, RULES_PATH, admission_wait_s=60)


@pytest.fixture
def client(app):
    return TestClient(app)


def post(client, payload):
    r = client.post("/api/analyze", json=payload)
    assert r.status_code == 200, r.text
    return r.json()


def test_full_answer(client):
    got = post(client, body())
    assert got["status"] == "ok" and got["zone"] == {"supported": True, "code": "ย.๙-๕"}
    assert got["plot_area_m2"] == pytest.approx(2000, abs=1)
    ids = [d["id"] for d in got["designs"]]
    assert len(ids) >= 2 and "tower" in ids and "low_block" in ids
    assert all(d["fits"] for d in got["designs"])
    assert got["binding"]["regime"] == "high_large" and got["binding"]["limit"] == "far"
    assert got["binding"]["best_design_m2"] <= got["binding"]["achievable_m2"] + 1
    assert {r["id"] for r in got["regimes"]} == {"ordinary", "high_large"}
    assert got["regimes"][0]["slices"][0]["geometry"]["type"] == "Polygon"
    assert got["setbacks"][0] == {"edge_index": 0, "kind": "road", "ordinary_low_m": pytest.approx(1.2),
                                  "ordinary_high_m": pytest.approx(1.2), "high_large_m": 6, "rule_id": "road_mid_fraction"}


def test_closed_tall_path_gives_two_low_designs(client):
    got = post(client, body(width=9.0))
    assert [d["id"] for d in got["designs"]] == ["low_block", "garden_block"]
    assert any("10 m" in a["reason"] for a in got["attempts"])


def test_wider_road_what_if(client):
    got = post(client, body(width=9.0))
    wider = [w for w in got["what_if"] if "10 m" in w["label"]]
    assert wider and wider[0]["delta_m2"] > 0
    assert any("office" in w["label"].lower() for w in got["what_if"])


def test_change_of_type_changes_rules(client):
    condo, office = post(client, body()), post(client, body(building_type="office"))
    assert {r["id"] for r in condo["rules"]} != {r["id"] for r in office["rules"]}
    assert condo["designs"][-1]["footprint_m2"] < office["designs"][-1]["footprint_m2"]


def test_no_width_no_designs(client):
    got = post(client, body(width=None))
    assert got["status"] == "needs_road_width" and got["designs"] == [] and got["regimes"] == []
    assert got["binding"] is None


def test_no_frontage(client):
    got = post(client, {**body(), "frontages": []})
    assert got["status"] == "needs_frontage" and got["designs"] == []


@pytest.mark.parametrize("x", [2000.0, 480.0])
def test_outside_or_crossing_zone(client, x):
    got = post(client, body(x=x))
    assert got["status"] == "unsupported_zone" and got["designs"] == [] and got["zone"]["supported"] is False


def test_gap_to_road_warns(client):
    got = post(client, {**body(), "frontages": [{"edge_indexes": [2], "road_id": "south", "width_m": 12}]})
    assert any("road boundary" in w for w in got["warnings"])


def test_overridden_width_is_reported(client):
    assert any("city data" in w for w in post(client, body(width=20.0))["warnings"])


@pytest.mark.parametrize("payload,code", [
    ({**body(), "plot": geojson_of(utm_poly([(0, 0), (40, 40), (40, 0), (0, 40)]))}, "self_intersecting"),
    (body(width=-3), "bad_road_width"),
    ({**body(), "frontages": [{"edge_indexes": [12], "width_m": 10}]}, "bad_frontage"),
    ({**body(), "floor_height_m": 1.0}, "bad_request"),
    ({**body(), "building_type": "casino"}, "bad_request"),
])
def test_bad_input_is_422(client, payload, code):
    r = client.post("/api/analyze", json=payload)
    assert r.status_code == 422 and r.json()["code"] == code and r.json()["message"]


def test_missing_data_is_503(tmp_path):
    broken = TestClient(create_app(tmp_path, RULES_PATH))
    assert broken.get("/health").status_code == 503
    r = broken.post("/api/analyze", json=body())
    assert r.status_code == 503 and r.json()["code"] == "data"


def test_busy_is_503(client, app, monkeypatch):
    def refuse(*a, **k):
        raise Busy("The server is busy.")

    monkeypatch.setattr(app.state.service.flight, "do", refuse)
    r = client.post("/api/analyze", json=body(w=33))
    assert r.status_code == 503 and r.json()["code"] == "busy"


def test_health_and_rules(client):
    h = client.get("/health").json()
    assert h["ok"] and h["data_version"] == "test-1" and h["rules_version"]
    assert any(r["id"] == "far_max" for r in client.get("/api/rules").json()["rules"])


def test_roads_preselects_narrowest(client):
    got = client.post("/api/roads", json={"plot": rect_geojson(40, 50)}).json()
    by = {r["road_id"]: r for r in got["roads"]}
    assert got["zone"]["supported"] and "far" not in by
    assert by["west-40"]["suggested_edges"] == by["west-100"]["suggested_edges"] == [3]
    assert by["west-40"]["preselected"] and not by["west-100"]["preselected"]
    assert by["south"]["preselected"] and by["north"]["preselected"] and by["north"]["width_m"] is None


def test_serial_equals_parallel(client, app, monkeypatch):
    monkeypatch.setenv("ANALYSIS_WORKERS", "1")
    one = client.post("/api/analyze", json=body(width=9.0)).content
    two = client.post("/api/analyze", json=body()).content
    app.state.service.cache.clear()
    monkeypatch.setenv("ANALYSIS_WORKERS", "4")
    assert client.post("/api/analyze", json=body(width=9.0)).content == one
    assert client.post("/api/analyze", json=body()).content == two


def together(n, work):
    out, gate = [None] * n, threading.Barrier(n)

    def go(i):
        gate.wait(timeout=10)
        out[i] = work(i)

    threads = [threading.Thread(target=go, args=(i,), daemon=True) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(90)
    assert not any(t.is_alive() for t in threads) and all(x is not None for x in out)
    return out


def test_many_identical_compute_once(app, monkeypatch):
    calls, real = [], analyze_module.compute

    def spy(*a):
        calls.append(1)
        time.sleep(0.2)
        return real(*a)

    monkeypatch.setattr(analyze_module, "compute", spy)
    service = app.state.service
    results = together(20, lambda i: json.dumps(service.analyze(AnalyzeRequest(**body(w=37)))))
    assert len(calls) == 1 and len(set(results)) == 1


def test_many_different_match_serial(app):
    service = app.state.service
    requests = [AnalyzeRequest(**body(w=25 + i, width=9.0 + i % 3)) for i in range(12)]
    alone = [json.dumps(service.analyze(r)) for r in requests]
    service.cache.clear()
    assert together(12, lambda i: json.dumps(service.analyze(requests[i]))) == alone


def test_failed_calculation_releases_everything(app, monkeypatch):
    service, real = app.state.service, analyze_module.compute

    def explode(*a):
        raise RuntimeError("boom")

    monkeypatch.setattr(analyze_module, "compute", explode)
    for _ in range(10):
        with pytest.raises(RuntimeError):
            service.analyze(AnalyzeRequest(**body(w=41)))
    monkeypatch.setattr(analyze_module, "compute", real)
    assert service.analyze(AnalyzeRequest(**body(w=41)))["status"] == "ok"


def test_headline_does_not_promise_room_when_nothing_fits(client):
    got = post(client, body(w=40, d=8))
    assert got["designs"] == [] and got["binding"]["achievable_m2"] > 100
    text = got["binding"]["text"]
    assert text.startswith("No building form fits this plot. No floor of at least 100 m² and 6 m wide")
    assert "fits." not in text.split("plot.", 1)[1]


def test_headline_says_when_setbacks_leave_nothing(client):
    got = post(client, body(w=40, d=1))
    assert got["designs"] == []
    assert got["binding"]["text"].startswith("No building form fits this plot. The setbacks leave no buildable ground.")
