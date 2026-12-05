"""HTTP routes. Routes are plain functions, so the framework runs them on its thread pool."""
from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.analyze import Service, nearby_roads
from app.concurrency import Busy
from app.context import DataError
from app.geometry import PlotError
from app.schemas import AnalyzeRequest, RoadsRequest

ROOT = Path(__file__).resolve().parents[2]


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status)


def create_app(data_dir: Path, rules_path: Path, admission_wait_s: float = 5.0) -> FastAPI:
    app = FastAPI(title="Bangkok Buildability")
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    service = app.state.service = Service(data_dir, rules_path, admission_wait_s)

    @app.exception_handler(PlotError)
    def plot_error(_: Request, error: PlotError):
        return _error(422, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    def bad_request(_: Request, error: RequestValidationError):
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"][1:]) or "request"
        return _error(422, "bad_request", f"{where}: {first['msg']}")

    @app.exception_handler(Busy)
    def busy(_: Request, error: Busy):
        return _error(503, "busy", str(error))

    @app.exception_handler(DataError)
    def data_error(_: Request, error: DataError):
        return _error(503, "data", str(error))

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "rules_version": service.rules().version, "data_version": service.context().data_version}

    @app.get("/api/rules")
    def rules() -> dict:
        book = service.rules()
        return {"rules": [asdict(r) for r in book.all()], "version": book.version}

    @app.post("/api/roads")
    def roads(request: RoadsRequest) -> dict:
        return nearby_roads(service.context(), request.plot)

    @app.post("/api/analyze")
    def analyze(request: AnalyzeRequest) -> dict:
        return service.analyze(request)

    return app


app = create_app(Path(os.environ.get("DATA_DIR", ROOT / "data")),
                 Path(os.environ.get("RULES_PATH", ROOT / "data" / "rules.json")))
