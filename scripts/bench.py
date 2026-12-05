"""Time full analyses of the sample plots, serial against parallel, with the cache bypassed.

Run: uv run --project api python scripts/bench.py
"""
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.analyze import compute, nearby_roads  # noqa: E402
from app.context import load_context  # noqa: E402
from app.rules import load_rules  # noqa: E402
from app.schemas import AnalyzeRequest  # noqa: E402

RUNS = 21


def requests(context):
    for demo in json.loads((ROOT / "data" / "demo_plots.json").read_text()):
        roads = [r for r in nearby_roads(context, demo["plot"])["roads"] if r["preselected"]]
        yield demo["id"], AnalyzeRequest(
            plot=demo["plot"], building_type=demo["building_type"],
            frontages=[{"edge_indexes": r["suggested_edges"], "road_id": r["road_id"], "width_m": r["width_m"]}
                       for r in roads])


def main() -> None:
    context, rules = load_context(ROOT / "data"), load_rules(ROOT / "data" / "rules.json")
    cases = list(requests(context))
    for name, request in cases:
        got = compute(request, context, rules)
        binding = got["binding"] or {}
        print(f"{name}: {got['status']} area {got['plot_area_m2']:.0f} m2, roads "
              f"{[f.width_m for f in request.frontages]}, limit {binding.get('limit')} "
              f"{binding.get('achievable_m2', 0):.0f} m2")
        for d in got["designs"]:
            print(f"    {d['id']:13} {d['floors']:3} floors {d['gfa_m2']:8.0f} m2 footprint {d['footprint_m2']:6.0f}")
        for a in got["attempts"]:
            print(f"    no {a['id']}: {a['reason'][:90]}")
        print(f"    reply {len(json.dumps(got)) / 1024:.0f} KB, warnings {len(got['warnings'])}")
    for workers in ("1", "4"):
        os.environ["ANALYSIS_WORKERS"] = workers
        times = []
        for n in range(RUNS):
            start = time.perf_counter()
            compute(cases[n % len(cases)][1], context, rules)
            times.append((time.perf_counter() - start) * 1000)
        times.sort()
        print(f"workers {workers}: median {statistics.median(times):.0f} ms, p95 {times[int(0.95 * (RUNS - 1))]:.0f} ms")


if __name__ == "__main__":
    main()
