import re
import secrets
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from storage import store
from auth_util import USERS_HASH

auth_bp = Blueprint("auth", __name__)

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_-]{2,32}$")


@auth_bp.route("/signup", methods=["POST"])
def signup():
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    if not username or not USERNAME_RE.match(username):
        return jsonify(error="username required (2-32 chars, alphanumeric/dash/underscore)"), 400

    existing = store.hgetall(USERS_HASH)
    if any(u.get("username") == username for u in existing.values()):
        return jsonify(error="username already exists"), 409

    api_key = "MC_" + secrets.token_hex(24)
    store.hset(USERS_HASH, api_key, {
        "username": username,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    })
    return jsonify(
        username=username,
        apiKey=api_key,
        message="Store this API key securely — it will not be shown again.",
    ), 201


@auth_bp.route("/verify", methods=["GET"])
def verify():
    api_key = request.headers.get("x-api-key")
    if not api_key:
        return jsonify(valid=False, error="missing x-api-key header"), 401
    user = store.hget(USERS_HASH, api_key)
    if not user:
        return jsonify(valid=False, error="invalid api key"), 401
    return jsonify(valid=True, username=user["username"])
