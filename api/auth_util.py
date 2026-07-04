from functools import wraps
from flask import request, jsonify, g
from storage import store

USERS_HASH = "auth:users"  # apiKey -> {username, createdAt}


def require_auth(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        api_key = request.headers.get("x-api-key")
        if not api_key:
            return jsonify(error="missing x-api-key header"), 401
        user = store.hget(USERS_HASH, api_key)
        if not user:
            return jsonify(error="invalid api key"), 401
        g.username = user["username"]
        g.api_key = api_key
        return fn(*args, **kwargs)
    return wrapper
