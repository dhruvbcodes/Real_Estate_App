"""The fetch script must leave a fresh clone with everything the page asks for (no network here)."""
import importlib.util
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_script():
    spec = importlib.util.spec_from_file_location("fetch_context", ROOT / "scripts" / "fetch_context.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_fetch(layer, fields, *args, **kwargs):
    ring = [[100.0, 13.0], [100.0, 13.001], [100.001, 13.001], [100.001, 13.0], [100.0, 13.0]]
    if "Planing" in layer:
        return [{"attributes": {"LUP_ZONE": "z", "LUP_SUBZON": "s", "LUP_FAR": "7", "LUP_OSR": "4.5"},
                 "geometry": {"rings": [ring]}}]
    return []


def test_page_gets_the_sample_plots_and_city_files(tmp_path, monkeypatch):
    script = load_script()
    data, public = tmp_path / "data", tmp_path / "public"
    data.mkdir()
    shutil.copy(ROOT / "data" / "demo_plots.json", data / "demo_plots.json")
    monkeypatch.setattr(script, "DATA", data)
    monkeypatch.setattr(script, "PUBLIC", public)
    monkeypatch.setattr(script, "fetch", fake_fetch)
    script.main()
    assert {p.name for p in public.iterdir()} == {
        "zone.geojson", "roads.geojson", "buildings.geojson", "meta.json", "demo_plots.json"}
    assert (public / "demo_plots.json").read_bytes() == (data / "demo_plots.json").read_bytes()
