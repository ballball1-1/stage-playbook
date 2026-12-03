"""In-process HTTP response boundary for GET /items/{id}."""
import json

ROWS = {
    "historic": {"id": "historic", "title": "Imported before ranks"},
    "null": {"id": "null", "title": "Migrated row", "rank": None},
    "zero": {"id": "zero", "title": "Highest priority", "rank": 0},
    "current": {"id": "current", "title": "Current row", "rank": 3},
}


def get_item(item_id, headers=None):
    """Return (status, JSON text). Both client versions hit this entry point."""
    row = ROWS.get(item_id)
    if row is None:
        return 404, json.dumps({"error": "not_found"})
    body = {"id": row["id"], "title": row["title"]}
    return 200, json.dumps(body)


def old_client(response):
    status, wire = response
    body = json.loads(wire)
    if status != 200 or set(body) != {"id", "title"}:
        raise ValueError((status, body))
    return body["title"]
