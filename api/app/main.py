"""HTTP routes. Routes are plain functions, so the framework runs them on its thread pool."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware

from app.analyze import TIME_LIMIT_S, Service, nearby_roads
from app.concurrency import Busy, OutOfTime
from app.context import DataError
from app.geometry import PlotError
from app.guard import MAX_IN_FLIGHT, QUEUE_WAIT_S, Guard, error_response
from app.schemas import AnalyzeRequest, RoadsRequest

ROOT = Path(__file__).resolve().parents[2]


def create_app(data_dir: Path, rules_path: Path, admission_wait_s: float = 5.0,
               max_in_flight: int = MAX_IN_FLIGHT, queue_wait_s: float = QUEUE_WAIT_S,
               time_limit_s: float = TIME_LIMIT_S) -> FastAPI:
    app = FastAPI(title="Bangkok Buildability", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(Guard, max_in_flight=max_in_flight, queue_wait_s=queue_wait_s)
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.state.max_in_flight = max_in_flight
    service = app.state.service = Service(data_dir, rules_path, admission_wait_s, time_limit_s)

    @app.exception_handler(PlotError)
    def plot_error(_: Request, error: PlotError):
        return error_response(422, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    def bad_request(_: Request, error: RequestValidationError):
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"][1:]) or "request"
        return error_response(422, "bad_request", f"{where}: {first['msg']}")

    @app.exception_handler(Busy)
    def busy(_: Request, error: Busy):
        return error_response(503, "busy", str(error))

    @app.exception_handler(OutOfTime)
    def out_of_time(_: Request, error: OutOfTime):
        return error_response(422, "too_complex", "This outline is too detailed to finish in time. Use fewer corners.")

    @app.exception_handler(DataError)
    def data_error(_: Request, error: DataError):
        return error_response(503, "data", str(error))

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "rules_version": service.rules().version, "data_version": service.context().data_version}

    @app.post("/api/roads")
    def roads(request: RoadsRequest) -> dict:
        return nearby_roads(service.context(), request.plot)

    @app.post("/api/analyze")
    def analyze(request: AnalyzeRequest) -> dict:
        return service.analyze(request)

    return app


app = create_app(Path(os.environ.get("DATA_DIR", ROOT / "data")),
                 Path(os.environ.get("RULES_PATH", ROOT / "data" / "rules.json")))
