"""
Integration tests — run against the live ECS service via ALB.

These tests are executed by the CodeBuild integration stage AFTER the
CodeDeploy blue/green deployment has completed.

Environment variables (set by CodeBuild buildspec):
  APP_BASE_URL  — ALB DNS name, e.g. "http://mumpitz-alb-1234.us-east-1.elb.amazonaws.com"
  APP_VERSION   — Expected application version (optional, for blue/green verification)

Run locally (with app running at localhost:5000):
  APP_BASE_URL=http://localhost:5000 pytest tests/integration/ -v
"""

import os
import time
import json
import pytest
import requests

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:5000").rstrip("/")
REQUEST_TIMEOUT = 10  # seconds
MAX_RETRIES = 5
RETRY_DELAY = 3  # seconds


# ---------------------------------------------------------------------------
# Session-scoped fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def api():
    """
    A thin wrapper around requests that targets the live ALB.
    Waits for the service to be ready before running tests.
    """
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})
    _wait_for_service(session)
    return session


def _wait_for_service(session: requests.Session):
    """Retry health check until the service is ready or timeout."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = session.get(f"{BASE_URL}/health", timeout=REQUEST_TIMEOUT)
            if resp.status_code == 200:
                print(f"\n✅ Service ready at {BASE_URL} (attempt {attempt})")
                return
        except requests.exceptions.ConnectionError as exc:
            print(f"⏳ Waiting for service... attempt {attempt}/{MAX_RETRIES} ({exc})")
        time.sleep(RETRY_DELAY)
    pytest.fail(f"Service at {BASE_URL} did not become ready after {MAX_RETRIES} attempts")


@pytest.fixture(scope="session")
def created_item(api):
    """Create one item used across multiple read tests, cleaned up at session end."""
    payload = {"name": "Integration Test Item", "description": "Created by integration tests"}
    resp = api.post(f"{BASE_URL}/items", data=json.dumps(payload), timeout=REQUEST_TIMEOUT)
    assert resp.status_code == 201, f"Setup failed: could not create item: {resp.text}"
    item = resp.json()
    yield item
    # Cleanup
    api.delete(f"{BASE_URL}/items/{item['id']}", timeout=REQUEST_TIMEOUT)


# ---------------------------------------------------------------------------
# Health & Info
# ---------------------------------------------------------------------------


class TestHealthEndpoint:
    def test_health_returns_200(self, api):
        resp = api.get(f"{BASE_URL}/health", timeout=REQUEST_TIMEOUT)
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"

    def test_health_json_contains_status(self, api):
        data = api.get(f"{BASE_URL}/health", timeout=REQUEST_TIMEOUT).json()
        assert data.get("status") == "healthy"

    def test_health_json_contains_version(self, api):
        data = api.get(f"{BASE_URL}/health", timeout=REQUEST_TIMEOUT).json()
        assert "version" in data

    def test_health_json_contains_timestamp(self, api):
        data = api.get(f"{BASE_URL}/health", timeout=REQUEST_TIMEOUT).json()
        assert "timestamp" in data

    def test_health_response_time_under_1s(self, api):
        start = time.time()
        api.get(f"{BASE_URL}/health", timeout=REQUEST_TIMEOUT)
        elapsed = time.time() - start
        assert elapsed < 1.0, f"Health check too slow: {elapsed:.2f}s"


class TestVersionEndpoint:
    def test_version_returns_200(self, api):
        resp = api.get(f"{BASE_URL}/version", timeout=REQUEST_TIMEOUT)
        assert resp.status_code == 200

    def test_version_matches_expected(self, api):
        """
        After a blue/green deployment, verifies the green task set is serving
        the new version before accepting traffic.
        """
        expected = os.environ.get("APP_VERSION")
        if expected:
            data = api.get(f"{BASE_URL}/version", timeout=REQUEST_TIMEOUT).json()
            assert data["version"] == expected, (
                f"Version mismatch: expected {expected}, got {data['version']}. "
                f"Blue/green switch may not have completed."
            )


# ---------------------------------------------------------------------------
# Items CRUD — end-to-end flows
# ---------------------------------------------------------------------------


class TestItemsCRUD:
    def test_list_items_returns_200(self, api):
        resp = api.get(f"{BASE_URL}/items", timeout=REQUEST_TIMEOUT)
        assert resp.status_code == 200

    def test_list_items_returns_count_field(self, api):
        data = api.get(f"{BASE_URL}/items", timeout=REQUEST_TIMEOUT).json()
        assert "count" in data
        assert isinstance(data["count"], int)

    def test_create_item_end_to_end(self, api):
        payload = {"name": "E2E Item", "description": "Created in integration test"}
        resp = api.post(f"{BASE_URL}/items", data=json.dumps(payload), timeout=REQUEST_TIMEOUT)
        assert resp.status_code == 201
        item = resp.json()
        assert item["name"] == "E2E Item"
        # Cleanup
        api.delete(f"{BASE_URL}/items/{item['id']}", timeout=REQUEST_TIMEOUT)

    def test_get_item_by_id(self, api, created_item):
        resp = api.get(f"{BASE_URL}/items/{created_item['id']}", timeout=REQUEST_TIMEOUT)
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == created_item["id"]

    def test_update_item_name(self, api, created_item):
        payload = {"name": "Updated Integration Item"}
        resp = api.put(
            f"{BASE_URL}/items/{created_item['id']}",
            data=json.dumps(payload),
            timeout=REQUEST_TIMEOUT,
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "Updated Integration Item"

    def test_delete_item(self, api):
        # Create then delete
        item = api.post(
            f"{BASE_URL}/items",
            data=json.dumps({"name": "To Be Deleted"}),
            timeout=REQUEST_TIMEOUT,
        ).json()
        resp = api.delete(f"{BASE_URL}/items/{item['id']}", timeout=REQUEST_TIMEOUT)
        assert resp.status_code == 200
        # Verify gone
        gone = api.get(f"{BASE_URL}/items/{item['id']}", timeout=REQUEST_TIMEOUT)
        assert gone.status_code == 404

    def test_get_nonexistent_item_returns_404(self, api):
        resp = api.get(f"{BASE_URL}/items/this-id-does-not-exist", timeout=REQUEST_TIMEOUT)
        assert resp.status_code == 404

    def test_create_item_missing_name_returns_400(self, api):
        resp = api.post(
            f"{BASE_URL}/items",
            data=json.dumps({"description": "no name"}),
            timeout=REQUEST_TIMEOUT,
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Concurrent load — lightweight smoke test
# ---------------------------------------------------------------------------


class TestConcurrentRequests:
    def test_multiple_sequential_health_checks(self, api):
        """
        Verifies the service handles rapid sequential requests without errors.
        For real load testing, consider AWS Load Testing solution or Artillery.
        """
        failures = 0
        for _ in range(10):
            resp = api.get(f"{BASE_URL}/health", timeout=REQUEST_TIMEOUT)
            if resp.status_code != 200:
                failures += 1
        assert failures == 0, f"{failures}/10 health checks failed"
