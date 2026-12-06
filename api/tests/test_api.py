import json
import math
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


def test_health(client):
    h = client.get("/health").json()
    assert h["ok"] and h["data_version"] == "test-1" and h["rules_version"]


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


# --- protection against hostile or excessive requests ---

@pytest.mark.parametrize("path", ["/api/roads", "/api/analyze"])
def test_enormous_number_as_coordinate_is_refused_not_a_crash(app, path):
    client = TestClient(app, raise_server_exceptions=False)
    payload = body()
    payload["plot"]["coordinates"][0][1][0] = 10 ** 400
    if path == "/api/roads":
        payload = {"plot": payload["plot"]}
    r = client.post(path, content=json.dumps(payload), headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["code"] == "bad_coordinates", r.text


def test_oversized_body_is_refused_before_it_is_read_as_json(client):
    big = json.dumps({**body(), "padding": "x" * 70_000})
    r = client.post("/api/analyze", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "too_large"


def test_oversized_body_without_a_declared_length_is_refused(client):
    def pieces():
        for _ in range(80):
            yield b" " * 1000

    r = client.post("/api/analyze", content=pieces(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_largest_legitimate_request_fits_under_the_size_limit(client):
    ring = [[100.572 + 0.0004 * math.cos(i / 200 * 2 * math.pi), 13.778 + 0.0004 * math.sin(i / 200 * 2 * math.pi)]
            for i in range(200)]
    sides = [{"edge_indexes": list(range(i, 200, 20)), "road_id": "south", "width_m": 12.0} for i in range(20)]
    payload = {"plot": {"type": "Polygon", "coordinates": [ring + ring[:1]]}, "building_type": "condo",
               "frontages": sides}
    assert len(json.dumps(payload)) < 64 * 1024
    r = client.post("/api/analyze", json=payload)
    assert r.status_code != 413


def test_requests_beyond_the_limit_are_turned_away_and_health_still_answers(monkeypatch):
    app = create_app(MINI, RULES_PATH, admission_wait_s=60, max_in_flight=3, queue_wait_s=0.2)
    started, release = threading.Semaphore(0), threading.Event()

    def stuck(*a, **k):
        started.release()
        assert release.wait(20)
        return {}

    monkeypatch.setattr(app.state.service, "analyze", stuck)
    with TestClient(app) as client:
        held = [threading.Thread(target=client.post, args=("/api/analyze",), kwargs={"json": body()})
                for _ in range(3)]
        for t in held:
            t.start()
        try:
            for _ in held:
                assert started.acquire(timeout=10)
            r = client.post("/api/analyze", json=body())
            assert r.status_code == 503 and r.json()["code"] == "busy" and r.headers["retry-after"]
            assert client.get("/health").status_code == 200
        finally:
            release.set()
            for t in held:
                t.join(20)
        assert client.post("/api/analyze", json=body()).status_code == 200


def test_a_short_burst_beyond_the_limit_waits_instead_of_failing(monkeypatch):
    app = create_app(MINI, RULES_PATH, admission_wait_s=60, max_in_flight=1, queue_wait_s=10)
    started, release = threading.Event(), threading.Event()

    def slow_first(*a, **k):
        if not started.is_set():
            started.set()
            assert release.wait(20)
        return {}

    monkeypatch.setattr(app.state.service, "analyze", slow_first)
    codes = []
    with TestClient(app) as client:
        first = threading.Thread(target=lambda: codes.append(client.post("/api/analyze", json=body()).status_code))
        first.start()
        assert started.wait(10)
        threading.Timer(0.3, release.set).start()
        codes.append(client.post("/api/analyze", json=body()).status_code)
        first.join(20)
    assert codes == [200, 200]


def test_default_limit_leaves_threads_free_for_health(app):
    import anyio.to_thread

    async def tokens():
        return anyio.to_thread.current_default_thread_limiter().total_tokens

    assert app.state.max_in_flight < anyio.run(tokens)


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/api/rules"])
def test_nothing_is_served_that_the_page_does_not_use(client, path):
    assert client.get(path).status_code == 404


def test_many_cornered_plots_never_take_every_slot(monkeypatch):
    app = create_app(MINI, RULES_PATH, admission_wait_s=0.3)
    service = app.state.service
    started, release = threading.Event(), threading.Event()

    def stuck_if_many_corners(request, *a):
        if len(request.plot["coordinates"][0]) > 50:
            started.set()
            assert release.wait(20)
        return {"status": "ok"}

    monkeypatch.setattr(analyze_module, "compute", stuck_if_many_corners)
    many = utm_poly([(20 * math.cos(i / 80 * 2 * math.pi), 20 * math.sin(i / 80 * 2 * math.pi)) for i in range(80)])

    def ask(height, plot=None):
        extra = {"plot": plot} if plot else {}
        return service.analyze(AnalyzeRequest(**{**body(floor_height_m=height), **extra}))

    held = threading.Thread(target=ask, args=(3.0, geojson_of(many)))
    held.start()
    try:
        assert started.wait(10)
        assert ask(3.1) == {"status": "ok"}  # an ordinary plot still gets through
        with pytest.raises(Busy):  # a second many-cornered one waits its turn
            ask(3.2, geojson_of(many))
    finally:
        release.set()
        held.join(20)


def test_an_analysis_that_runs_too_long_is_given_up_with_a_reason():
    app = create_app(MINI, RULES_PATH, admission_wait_s=60, time_limit_s=0.0)
    client, service = TestClient(app), app.state.service
    r = client.post("/api/analyze", json=body())
    assert r.status_code == 422, r.text
    assert r.json() == {"code": "too_complex",
                        "message": "This outline is too detailed to finish in time. Use fewer corners."}
    assert len(service.cache) == 0
    service.time_limit_s = 60  # nothing was left held or remembered
    assert post(client, body())["status"] == "ok"


def test_a_heavy_outline_stops_soon_after_the_limit():
    comb = utm_poly([((20 - 6 * (i % 2)) * math.cos(i / 200 * 2 * math.pi) + 22,
                      (20 - 6 * (i % 2)) * math.sin(i / 200 * 2 * math.pi) + 25) for i in range(200)])
    heavy = {**body(), "plot": geojson_of(comb),
             "frontages": [{"edge_indexes": list(range(100)), "road_id": None, "width_m": 30}]}
    client = TestClient(create_app(MINI, RULES_PATH, admission_wait_s=60, time_limit_s=0.2))
    started = time.perf_counter()
    r = client.post("/api/analyze", json=heavy)
    assert r.json().get("code") == "too_complex", r.text[:200]
    assert time.perf_counter() - started < 3


def test_the_time_limit_ends_before_a_connection_gives_up(app):
    assert 30 <= app.state.service.time_limit_s <= 90  # the host's connection was seen to drop at 135 s
