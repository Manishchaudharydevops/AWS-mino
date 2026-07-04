import re
import base64
import hashlib
import mimetypes
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify, Response
from storage import store
from auth_util import require_auth

s3_bp = Blueprint("s3", __name__)

BUCKETS_SET = "s3:buckets"
BUCKET_NAME_RE = re.compile(r"^[a-z0-9-]{3,63}$")


def obj_index_key(bucket):
    return f"s3:index:{bucket}"


def obj_content_key(bucket, key):
    return f"s3:content:{bucket}:{key}"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


@s3_bp.route("/buckets", methods=["POST"])
@require_auth
def create_bucket():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    if not BUCKET_NAME_RE.match(name):
        return jsonify(error="bucket name must be lowercase alphanumeric + hyphens, 3-63 chars"), 400
    if store.sismember(BUCKETS_SET, name):
        return jsonify(error="bucket already exists"), 409
    store.sadd(BUCKETS_SET, name)
    return jsonify(bucket=name, createdAt=now_iso()), 201


@s3_bp.route("/buckets", methods=["GET"])
@require_auth
def list_buckets():
    return jsonify(buckets=sorted(store.smembers(BUCKETS_SET)))


@s3_bp.route("/buckets/<bucket>", methods=["DELETE"])
@require_auth
def delete_bucket(bucket):
    if not store.sismember(BUCKETS_SET, bucket):
        return jsonify(error="bucket not found"), 404
    if store.hlen(obj_index_key(bucket)) > 0:
        return jsonify(error="bucket not empty"), 400
    store.srem(BUCKETS_SET, bucket)
    return jsonify(deleted=bucket)


@s3_bp.route("/buckets/<bucket>/objects/<path:key>", methods=["PUT"])
@require_auth
def upload_object(bucket, key):
    if not store.sismember(BUCKETS_SET, bucket):
        return jsonify(error="bucket not found"), 404

    if "file" in request.files:
        content = request.files["file"].read()
    elif request.data:
        content = request.data
    else:
        import json as _json
        content = _json.dumps(request.get_json(silent=True) or {}).encode()

    MAX_SIZE = 4 * 1024 * 1024  # keep well under Vercel's request body limit
    if len(content) > MAX_SIZE:
        return jsonify(error=f"object exceeds {MAX_SIZE} byte limit for this demo backend"), 413

    store.set_raw(obj_content_key(bucket, key), base64.b64encode(content).decode())
    meta = {
        "key": key,
        "size": len(content),
        "etag": hashlib.md5(content).hexdigest()[:16],
        "modified": now_iso(),
    }
    store.hset(obj_index_key(bucket), key, meta)
    return jsonify(bucket=bucket, **meta)


@s3_bp.route("/buckets/<bucket>/objects/<path:key>", methods=["GET"])
@require_auth
def download_object(bucket, key):
    raw = store.get_raw(obj_content_key(bucket, key))
    if raw is None:
        return jsonify(error="object not found"), 404
    content = base64.b64decode(raw)
    mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
    return Response(content, mimetype=mime)


@s3_bp.route("/buckets/<bucket>/objects", methods=["GET"])
@require_auth
def list_objects(bucket):
    if not store.sismember(BUCKETS_SET, bucket):
        return jsonify(error="bucket not found"), 404
    index = store.hgetall(obj_index_key(bucket))
    return jsonify(bucket=bucket, objects=list(index.values()))


@s3_bp.route("/buckets/<bucket>/objects/<path:key>", methods=["DELETE"])
@require_auth
def delete_object(bucket, key):
    if store.hget(obj_index_key(bucket), key) is None:
        return jsonify(error="object not found"), 404
    store.hdel(obj_index_key(bucket), key)
    store.delete_raw(obj_content_key(bucket, key))
    return jsonify(deleted=key)
