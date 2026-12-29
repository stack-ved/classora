"""Automated health check test suite for NyayaMath AI FastAPI backend."""

import sys
from pathlib import Path

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_check_v1() -> None:
    """Verify that /api/v1/health returns HTTP 200 with correct payload."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "NyayaMath AI"
    assert data["version"] == "0.1.0"


def test_health_check_root() -> None:
    """Verify that root /health returns HTTP 200 with correct payload."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "NyayaMath AI"
    assert data["version"] == "0.1.0"

