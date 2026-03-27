"""
Flask REST API — Sample application for AWS DevOps Pro certification practice.

Endpoints:
  GET  /health          — ALB / CodeDeploy health check
  GET  /                — Application info
  GET  /items           — List all items
  POST /items           — Create a new item
  GET  /items/<item_id> — Get a single item
  PUT  /items/<item_id> — Update an item
  DELETE /items/<item_id> — Delete an item
  GET  /version         — Return app version (useful for verifying blue/green switch)

Run locally:
  pip install -r requirements.txt
  FLASK_ENV=development python -m flask --app src/app run --port 5000
"""

import os
import uuid
import logging
from datetime import datetime, timezone

from flask import Flask, jsonify, request, abort

# ---------------------------------------------------------------------------
# App factory — using a factory makes unit testing cleaner
# ---------------------------------------------------------------------------


def create_app(config: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)

    # Default config
    app.config.update(
        APP_VERSION=os.environ.get("APP_VERSION", "1.0.0"),
        APP_ENV=os.environ.get("FLASK_ENV", "production"),
        DEBUG=os.environ.get("FLASK_ENV") == "development",
    )

    if config:
        app.config.update(config)

    # ---------------------------------------------------------------------------
    # In-memory data store (replace with DynamoDB/RDS in a real project)
    # ---------------------------------------------------------------------------
    app.items = {}

    # ---------------------------------------------------------------------------
    # Logging
    # ---------------------------------------------------------------------------
    logging.basicConfig(
        level=logging.DEBUG if app.config["DEBUG"] else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger = logging.getLogger(__name__)

    # ---------------------------------------------------------------------------
    # Helper utilities
    # ---------------------------------------------------------------------------

    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _item_not_found(item_id: str):
        abort(404, description=f"Item '{item_id}' not found")

    # ---------------------------------------------------------------------------
    # Routes
    # ---------------------------------------------------------------------------

    @app.route("/health", methods=["GET"])
    def health():
        """Health check endpoint polled by ALB every 30 seconds.

        CodeDeploy also uses this to confirm the green task set is healthy
        before shifting production traffic.
        """
        return jsonify(
            status="healthy",
            timestamp=_now_iso(),
            version=app.config["APP_VERSION"],
            environment=app.config["APP_ENV"],
        ), 200

    @app.route("/", methods=["GET"])
    def index():
        """Return application metadata."""
        return jsonify(
            name="AWS CI/CD Demo API",
            version=app.config["APP_VERSION"],
            environment=app.config["APP_ENV"],
            docs="/items",
        ), 200

    @app.route("/version", methods=["GET"])
    def version():
        """Return the current image version.

        Useful for verifying which task set (blue or green) is serving traffic
        after a CodeDeploy blue/green deployment.
        """
        return jsonify(
            version=app.config["APP_VERSION"],
            deployed_at=os.environ.get("DEPLOY_TIMESTAMP", "unknown"),
        ), 200

    @app.route("/items", methods=["GET"])
    def list_items():
        """Return all items."""
        logger.info("Listing %d items", len(app.items))
        return jsonify(
            items=list(app.items.values()),
            count=len(app.items),
        ), 200

    @app.route("/items", methods=["POST"])
    def create_item():
        """Create a new item. Expects JSON body: {name: str, description: str}"""
        data = request.get_json(silent=True)
        if not data:
            abort(400, description="Request body must be valid JSON")

        name = data.get("name", "").strip()
        if not name:
            abort(400, description="'name' is required and cannot be empty")

        item_id = str(uuid.uuid4())
        item = {
            "id": item_id,
            "name": name,
            "description": data.get("description", ""),
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        app.items[item_id] = item
        logger.info("Created item id=%s name=%s", item_id, name)

        return jsonify(item), 201

    @app.route("/items/<item_id>", methods=["GET"])
    def get_item(item_id: str):
        """Retrieve a single item by ID."""
        item = app.items.get(item_id)
        if not item:
            _item_not_found(item_id)
        return jsonify(item), 200

    @app.route("/items/<item_id>", methods=["PUT"])
    def update_item(item_id: str):
        """Update an existing item."""
        item = app.items.get(item_id)
        if not item:
            _item_not_found(item_id)

        data = request.get_json(silent=True)
        if not data:
            abort(400, description="Request body must be valid JSON")

        if "name" in data:
            name = data["name"].strip()
            if not name:
                abort(400, description="'name' cannot be empty")
            item["name"] = name

        if "description" in data:
            item["description"] = data["description"]

        item["updated_at"] = _now_iso()
        app.items[item_id] = item

        logger.info("Updated item id=%s", item_id)
        return jsonify(item), 200

    @app.route("/items/<item_id>", methods=["DELETE"])
    def delete_item(item_id: str):
        """Delete an item."""
        if item_id not in app.items:
            _item_not_found(item_id)

        del app.items[item_id]
        logger.info("Deleted item id=%s", item_id)
        return jsonify(message=f"Item '{item_id}' deleted"), 200

    # ---------------------------------------------------------------------------
    # Error handlers
    # ---------------------------------------------------------------------------

    @app.errorhandler(400)
    def bad_request(e):
        return jsonify(error="Bad Request", message=str(e.description)), 400

    @app.errorhandler(404)
    def not_found(e):
        return jsonify(error="Not Found", message=str(e.description)), 404

    @app.errorhandler(405)
    def method_not_allowed(e):
        return jsonify(error="Method Not Allowed", message=str(e.description)), 405

    @app.errorhandler(500)
    def internal_error(e):
        logger.exception("Internal server error")
        return jsonify(error="Internal Server Error", message="An unexpected error occurred"), 500

    return app


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("APP_PORT", 5000))
    app.run(host="0.0.0.0", port=port)
