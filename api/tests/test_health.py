from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from conftest import RULES_PATH

MINI = Path(__file__).parent / "fixtures" / "mini"


def test_health():
    assert TestClient(create_app(MINI, RULES_PATH)).get("/health").json()["ok"] is True
