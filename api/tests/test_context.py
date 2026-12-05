import shutil
import threading
from pathlib import Path

import pytest

from app import context
from app.context import DataError, load_context
from conftest import rect_utm

MINI = Path(__file__).parent / "fixtures" / "mini"


@pytest.fixture
def mini_dir(tmp_path):
    return Path(shutil.copytree(MINI, tmp_path / "mini"))


def test_loads_once(mini_dir):
    assert load_context(mini_dir) is load_context(mini_dir)


def test_sixteen_threads_parse_once(mini_dir, monkeypatch):
    calls = []
    real = context._read
    monkeypatch.setattr(context, "_read", lambda d: (calls.append(d), real(d))[1])
    gate, got = threading.Barrier(16), []

    def work():
        gate.wait(timeout=5)
        got.append(load_context(mini_dir))

    threads = [threading.Thread(target=work) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert len(got) == 16 and len(set(map(id, got))) == 1 and len(calls) == 1


def test_missing_file_raises(tmp_path):
    with pytest.raises(DataError):
        load_context(tmp_path)


def test_empty_zone_raises(mini_dir):
    (mini_dir / "zone.geojson").write_text('{"type":"FeatureCollection","features":[]}')
    with pytest.raises(DataError):
        load_context(mini_dir)


def test_corrupt_file_raises(mini_dir):
    (mini_dir / "roads.geojson").write_text('{"type":')
    with pytest.raises(DataError):
        load_context(mini_dir)


def test_version_and_zone(mini_dir):
    ctx = load_context(mini_dir)
    assert ctx.data_version == "test-1" and ctx.zone_code == "ย.๙-๕"
    assert ctx.zone_covers(rect_utm(40, 50))
    assert not ctx.zone_covers(rect_utm(40, 50, 480, 0))   # crosses the edge
    assert not ctx.zone_covers(rect_utm(40, 50, 2000, 0))  # outside


def test_roads_near_sorted_and_null_width_kept(mini_dir):
    roads = load_context(mini_dir).roads_near(rect_utm(40, 50))
    ids = [r.road_id for r in roads]
    assert ids[:2] == ["north", "south"] and "far" not in ids
    assert roads[0].width_m is None
