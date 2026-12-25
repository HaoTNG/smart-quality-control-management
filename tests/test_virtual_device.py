import sys
from pathlib import Path

from fastapi.testclient import TestClient

TERMINAL_ROOT = Path(__file__).parents[1] / "addons" / "t4_sqc_terminal"
sys.path.insert(0, str(TERMINAL_ROOT))

from virtual_device.main import app  # noqa: E402


def test_status_endpoint_reports_virtual_reader_state():
    with TestClient(app) as client:
        response = client.get("/api/status")

    assert response.status_code == 200
    payload = response.json()
    assert {"connected", "mode", "inventory_running"} <= payload.keys()


def test_openapi_document_is_available():
    with TestClient(app) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/api/status" in response.json()["paths"]
