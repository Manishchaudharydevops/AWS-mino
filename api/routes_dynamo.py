from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from storage import store
from auth_util import require_auth

dynamo_bp = Blueprint("dynamo", __name__)

TABLES_SET = "dynamo:tables"


def items_key(table):
    return f"dynamo:items:{table}"


@dynamo_bp.route("/tables", methods=["POST"])
@require_auth
def create_table():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    if not name:
        return jsonify(error="name required"), 400
    if store.sismember(TABLES_SET, name):
        return jsonify(error="table already exists"), 409
    store.sadd(TABLES_SET, name)
    return jsonify(table=name), 201


@dynamo_bp.route("/tables", methods=["GET"])
@require_auth
def list_tables():
    names = store.smembers(TABLES_SET)
    return jsonify(tables=[{"name": n, "itemCount": store.hlen(items_key(n))} for n in sorted(names)])


@dynamo_bp.route("/tables/<table>", methods=["DELETE"])
@require_auth
def delete_table(table):
    if not store.sismember(TABLES_SET, table):
        return jsonify(error="table not found"), 404
    store.delete_hash(items_key(table))
    store.srem(TABLES_SET, table)
    return jsonify(deleted=table)


@dynamo_bp.route("/tables/<table>/items/<key>", methods=["PUT"])
@require_auth
def put_item(table, key):
    if not store.sismember(TABLES_SET, table):
        return jsonify(error="table not found"), 404
    item = request.get_json(silent=True) or {}
    item["_key"] = key
    item["_updatedAt"] = datetime.now(timezone.utc).isoformat()
    store.hset(items_key(table), key, item)
    return jsonify(item)


@dynamo_bp.route("/tables/<table>/items/<key>", methods=["GET"])
@require_auth
def get_item(table, key):
    item = store.hget(items_key(table), key)
    if item is None:
        return jsonify(error="item not found"), 404
    return jsonify(item)


@dynamo_bp.route("/tables/<table>/items", methods=["GET"])
@require_auth
def list_items(table):
    if not store.sismember(TABLES_SET, table):
        return jsonify(error="table not found"), 404
    items = list(store.hgetall(items_key(table)).values())
    field = request.args.get("field")
    value = request.args.get("value")
    if field and value is not None:
        items = [i for i in items if str(i.get(field)) == value]
    return jsonify(items=items)


@dynamo_bp.route("/tables/<table>/items/<key>", methods=["DELETE"])
@require_auth
def delete_item(table, key):
    if store.hget(items_key(table), key) is None:
        return jsonify(error="item not found"), 404
    store.hdel(items_key(table), key)
    return jsonify(deleted=key)
