import secrets
import time
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from storage import store
from auth_util import require_auth

sqs_bp = Blueprint("sqs", __name__)

QUEUES_SET = "sqs:queues"
VISIBILITY_TIMEOUT = 30  # seconds


def msgs_key(queue):
    return f"sqs:msgs:{queue}"


@sqs_bp.route("/queues", methods=["POST"])
@require_auth
def create_queue():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    if not name:
        return jsonify(error="name required"), 400
    if store.sismember(QUEUES_SET, name):
        return jsonify(error="queue already exists"), 409
    store.sadd(QUEUES_SET, name)
    return jsonify(queue=name), 201


@sqs_bp.route("/queues", methods=["GET"])
@require_auth
def list_queues():
    names = store.smembers(QUEUES_SET)
    return jsonify(queues=[{"name": n, "approxSize": store.hlen(msgs_key(n))} for n in sorted(names)])


@sqs_bp.route("/queues/<name>", methods=["DELETE"])
@require_auth
def delete_queue(name):
    if not store.sismember(QUEUES_SET, name):
        return jsonify(error="queue not found"), 404
    store.delete_hash(msgs_key(name))
    store.srem(QUEUES_SET, name)
    return jsonify(deleted=name)


@sqs_bp.route("/queues/<name>/messages", methods=["POST"])
@require_auth
def send_message(name):
    if not store.sismember(QUEUES_SET, name):
        return jsonify(error="queue not found"), 404
    data = request.get_json(silent=True) or {}
    body = data.get("body", data)
    msg_id = secrets.token_hex(8)
    store.hset(msgs_key(name), msg_id, {
        "id": msg_id,
        "body": body,
        "visibleAt": 0,
        "receiveCount": 0,
        "sentAt": datetime.now(timezone.utc).isoformat(),
    })
    return jsonify(messageId=msg_id), 201


@sqs_bp.route("/queues/<name>/messages", methods=["GET"])
@require_auth
def receive_messages(name):
    if not store.sismember(QUEUES_SET, name):
        return jsonify(error="queue not found"), 404
    max_msgs = min(int(request.args.get("max", 1)), 10)
    now = time.time()
    all_msgs = store.hgetall(msgs_key(name))
    available = [m for m in all_msgs.values() if m["visibleAt"] <= now][:max_msgs]
    for m in available:
        m["visibleAt"] = now + VISIBILITY_TIMEOUT
        m["receiveCount"] += 1
        store.hset(msgs_key(name), m["id"], m)
    return jsonify(messages=[
        {"id": m["id"], "body": m["body"], "receiveCount": m["receiveCount"], "sentAt": m["sentAt"]}
        for m in available
    ])


@sqs_bp.route("/queues/<name>/messages/<msg_id>", methods=["DELETE"])
@require_auth
def delete_message(name, msg_id):
    if store.hget(msgs_key(name), msg_id) is None:
        return jsonify(error="message not found"), 404
    store.hdel(msgs_key(name), msg_id)
    return jsonify(deleted=msg_id)
