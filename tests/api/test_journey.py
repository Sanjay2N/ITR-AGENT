"""Integration tests for the journey API."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app


@pytest.fixture
def client(tmp_path: str) -> TestClient:
    """Create a test app with an isolated temp database."""
    db_path = str(Path(tmp_path) / "test.db")
    os.environ["DATABASE_PATH"] = db_path
    os.environ["LLM_PROVIDER"] = "mock"

    get_settings.cache_clear()

    app = create_app()

    with TestClient(app) as test_client:
        yield test_client


class TestJourneyAPI:
    def test_create_journey(self, client: TestClient):
        payload = {
            "taxpayer": {
                "pan": "ABCDE1234F",
                "name": "Test User",
                "date_of_birth": "1990-01-01",
            }
        }
        resp = client.post("/api/v1/journeys/", json=payload)
        assert resp.status_code == 200
        data = resp.json()
        assert data["state"] == "eligibility"
        assert data["taxpayer_name"] == "Test User"

    def test_get_journey(self, client: TestClient):
        payload = {
            "taxpayer": {
                "pan": "ABCDE1234F",
                "name": "Test User",
                "date_of_birth": "1990-01-01",
            }
        }
        resp = client.post("/api/v1/journeys/", json=payload)
        journey_id = resp.json()["id"]

        resp2 = client.get(f"/api/v1/journeys/{journey_id}")
        assert resp2.status_code == 200
        data2 = resp2.json()
        assert data2["id"] == journey_id
        assert data2["state"] == "eligibility"

    def test_journey_not_found(self, client: TestClient):
        resp = client.get("/api/v1/journeys/nonexistent-id")
        assert resp.status_code == 404

    def test_list_journeys(self, client: TestClient):
        resp = client.get("/api/v1/journeys/")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_full_flow(self, client: TestClient):
        """End-to-end: create journey → audit → complete."""
        # 1. Create journey
        payload = {
            "taxpayer": {
                "pan": "ABCDE1234F",
                "name": "Full Flow Test",
                "date_of_birth": "1990-01-01",
            }
        }
        resp = client.post("/api/v1/journeys/", json=payload)
        journey_id = resp.json()["id"]

        # 2. Get audit trail
        resp = client.get(f"/api/v1/journeys/{journey_id}/audit")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)
        assert len(resp.json()) >= 1  # at least the profile_set event

        # 3. Complete
        resp = client.post(f"/api/v1/journeys/{journey_id}/complete")
        assert resp.status_code == 200

        # 4. Verify state
        resp = client.get(f"/api/v1/journeys/{journey_id}")
        assert resp.status_code == 200
        assert resp.json()["state"] == "complete"

    def test_get_allowed_next_states(self, client: TestClient):
        payload = {
            "taxpayer": {
                "pan": "ABCDE1234F",
                "name": "Test User",
                "date_of_birth": "1990-01-01",
            }
        }
        resp = client.post("/api/v1/journeys/", json=payload)
        journey_id = resp.json()["id"]

        resp = client.get(f"/api/v1/journeys/{journey_id}/allowed-next")
        assert resp.status_code == 200
        states = resp.json()
        assert isinstance(states, list)
        assert len(states) > 0


class TestHealthEndpoint:
    def test_health(self, client: TestClient):
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
