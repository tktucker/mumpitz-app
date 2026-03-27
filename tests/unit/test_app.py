"""
Unit tests for the Flask API.

Scope: In-process tests using Flask's test client (no network, no AWS).
Coverage target: >= 80% (enforced by CodeBuild buildspec-test.yml)

Run locally:
  cd app
  pip install -r requirements-dev.txt
  pytest tests/unit/ -v --cov=src --cov-report=term-missing
"""

import json
import pytest

# Adjust the import path depending on how you run tests
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../"))

from src.app import create_app  # noqa: E402


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def app():
    """Create a fresh app instance with test config for each test."""
    test_app = create_app(config={
        "TESTING": True,
        "APP_VERSION": "test-1.0.0",
        "APP_ENV": "testing",
    })
    yield test_app


@pytest.fixture
def client(app):
    """Flask test client."""
    return app.test_client()


@pytest.fixture
def sample_item(client):
    """Helper that creates one item and returns its data."""
    response = client.post(
        "/items",
        data=json.dumps({"name": "Widget", "description": "A test widget"}),
        content_type="application/json",
    )
    assert response.status_code == 201
    return response.get_json()


# ---------------------------------------------------------------------------
# Health & Info
# ---------------------------------------------------------------------------


class TestHealth:
    def test_health_returns_200(self, client):
        response = client.get("/health")
        assert response.status_code == 200

    def test_health_contains_status_healthy(self, client):
        data = client.get("/health").get_json()
        assert data["status"] == "healthy"

    def test_health_contains_version(self, client):
        data = client.get("/health").get_json()
        assert "version" in data
        assert data["version"] == "test-1.0.0"

    def test_health_contains_timestamp(self, client):
        data = client.get("/health").get_json()
        assert "timestamp" in data

    def test_health_contains_environment(self, client):
        data = client.get("/health").get_json()
        assert "environment" in data


class TestIndex:
    def test_index_returns_200(self, client):
        response = client.get("/")
        assert response.status_code == 200

    def test_index_returns_app_name(self, client):
        data = client.get("/").get_json()
        assert "name" in data

    def test_index_returns_version(self, client):
        data = client.get("/").get_json()
        assert data["version"] == "test-1.0.0"


class TestVersion:
    def test_version_returns_200(self, client):
        response = client.get("/version")
        assert response.status_code == 200

    def test_version_contains_version_field(self, client):
        data = client.get("/version").get_json()
        assert "version" in data


# ---------------------------------------------------------------------------
# Items — List
# ---------------------------------------------------------------------------


class TestListItems:
    def test_list_empty_returns_200(self, client):
        response = client.get("/items")
        assert response.status_code == 200

    def test_list_empty_returns_zero_count(self, client):
        data = client.get("/items").get_json()
        assert data["count"] == 0
        assert data["items"] == []

    def test_list_after_create_returns_one(self, client, sample_item):
        data = client.get("/items").get_json()
        assert data["count"] == 1
        assert len(data["items"]) == 1

    def test_list_returns_all_items(self, client):
        for i in range(3):
            client.post(
                "/items",
                data=json.dumps({"name": f"Item {i}"}),
                content_type="application/json",
            )
        data = client.get("/items").get_json()
        assert data["count"] == 3


# ---------------------------------------------------------------------------
# Items — Create
# ---------------------------------------------------------------------------


class TestCreateItem:
    def test_create_returns_201(self, client):
        response = client.post(
            "/items",
            data=json.dumps({"name": "Gadget"}),
            content_type="application/json",
        )
        assert response.status_code == 201

    def test_create_returns_item_with_id(self, client):
        data = client.post(
            "/items",
            data=json.dumps({"name": "Gadget"}),
            content_type="application/json",
        ).get_json()
        assert "id" in data
        assert len(data["id"]) == 36  # UUID format

    def test_create_persists_name(self, client, sample_item):
        assert sample_item["name"] == "Widget"

    def test_create_persists_description(self, client, sample_item):
        assert sample_item["description"] == "A test widget"

    def test_create_sets_created_at(self, client, sample_item):
        assert "created_at" in sample_item

    def test_create_sets_updated_at(self, client, sample_item):
        assert "updated_at" in sample_item

    def test_create_without_description_uses_empty_string(self, client):
        data = client.post(
            "/items",
            data=json.dumps({"name": "No Desc Item"}),
            content_type="application/json",
        ).get_json()
        assert data["description"] == ""

    def test_create_without_body_returns_400(self, client):
        response = client.post("/items", content_type="application/json")
        assert response.status_code == 400

    def test_create_with_invalid_json_returns_400(self, client):
        response = client.post(
            "/items",
            data="not json",
            content_type="application/json",
        )
        assert response.status_code == 400

    def test_create_without_name_returns_400(self, client):
        response = client.post(
            "/items",
            data=json.dumps({"description": "no name"}),
            content_type="application/json",
        )
        assert response.status_code == 400

    def test_create_with_empty_name_returns_400(self, client):
        response = client.post(
            "/items",
            data=json.dumps({"name": "   "}),
            content_type="application/json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Items — Get Single
# ---------------------------------------------------------------------------


class TestGetItem:
    def test_get_existing_item_returns_200(self, client, sample_item):
        response = client.get(f"/items/{sample_item['id']}")
        assert response.status_code == 200

    def test_get_existing_item_returns_correct_data(self, client, sample_item):
        data = client.get(f"/items/{sample_item['id']}").get_json()
        assert data["id"] == sample_item["id"]
        assert data["name"] == "Widget"

    def test_get_nonexistent_item_returns_404(self, client):
        response = client.get("/items/nonexistent-id-12345")
        assert response.status_code == 404

    def test_get_nonexistent_item_returns_error_json(self, client):
        data = client.get("/items/nonexistent-id").get_json()
        assert "error" in data


# ---------------------------------------------------------------------------
# Items — Update
# ---------------------------------------------------------------------------


class TestUpdateItem:
    def test_update_name_returns_200(self, client, sample_item):
        response = client.put(
            f"/items/{sample_item['id']}",
            data=json.dumps({"name": "Updated Widget"}),
            content_type="application/json",
        )
        assert response.status_code == 200

    def test_update_name_persists(self, client, sample_item):
        client.put(
            f"/items/{sample_item['id']}",
            data=json.dumps({"name": "Updated Widget"}),
            content_type="application/json",
        )
        data = client.get(f"/items/{sample_item['id']}").get_json()
        assert data["name"] == "Updated Widget"

    def test_update_description_persists(self, client, sample_item):
        client.put(
            f"/items/{sample_item['id']}",
            data=json.dumps({"description": "New description"}),
            content_type="application/json",
        )
        data = client.get(f"/items/{sample_item['id']}").get_json()
        assert data["description"] == "New description"

    def test_update_updates_updated_at(self, client, sample_item):
        original_updated_at = sample_item["updated_at"]
        import time
        time.sleep(0.01)  # ensure timestamp changes
        client.put(
            f"/items/{sample_item['id']}",
            data=json.dumps({"name": "New Name"}),
            content_type="application/json",
        )
        data = client.get(f"/items/{sample_item['id']}").get_json()
        assert data["updated_at"] >= original_updated_at

    def test_update_nonexistent_returns_404(self, client):
        response = client.put(
            "/items/nonexistent-id",
            data=json.dumps({"name": "x"}),
            content_type="application/json",
        )
        assert response.status_code == 404

    def test_update_without_body_returns_400(self, client, sample_item):
        response = client.put(
            f"/items/{sample_item['id']}",
            content_type="application/json",
        )
        assert response.status_code == 400

    def test_update_with_empty_name_returns_400(self, client, sample_item):
        response = client.put(
            f"/items/{sample_item['id']}",
            data=json.dumps({"name": ""}),
            content_type="application/json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Items — Delete
# ---------------------------------------------------------------------------


class TestDeleteItem:
    def test_delete_existing_item_returns_200(self, client, sample_item):
        response = client.delete(f"/items/{sample_item['id']}")
        assert response.status_code == 200

    def test_delete_removes_item(self, client, sample_item):
        client.delete(f"/items/{sample_item['id']}")
        response = client.get(f"/items/{sample_item['id']}")
        assert response.status_code == 404

    def test_delete_decrements_count(self, client, sample_item):
        client.delete(f"/items/{sample_item['id']}")
        data = client.get("/items").get_json()
        assert data["count"] == 0

    def test_delete_nonexistent_returns_404(self, client):
        response = client.delete("/items/nonexistent-id")
        assert response.status_code == 404

    def test_delete_returns_confirmation_message(self, client, sample_item):
        data = client.delete(f"/items/{sample_item['id']}").get_json()
        assert "message" in data


# ---------------------------------------------------------------------------
# Error Handling
# ---------------------------------------------------------------------------


class TestErrorHandling:
    def test_404_for_unknown_route(self, client):
        response = client.get("/nonexistent/route")
        assert response.status_code == 404

    def test_405_for_wrong_method(self, client):
        response = client.delete("/health")
        assert response.status_code == 405

    def test_error_response_is_json(self, client):
        response = client.get("/nonexistent")
        assert response.content_type == "application/json"
