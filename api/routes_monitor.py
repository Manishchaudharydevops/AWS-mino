from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from storage import store
from auth_util import require_auth

monitor_bp = Blueprint("monitor", __name__)

LOGS_LIST = "monitor:logs"
SERVICES_SET = "monitor:services"
MAX_LOGS = 5000


def iso_now():
    return datetime.now(timezone.utc).isoformat()


def append_log(service, level, message):
    """Called internally by every route module (and the after_request hook) to
    record activity — this is the in-process equivalent of the Node version's
    HTTP call from the gateway to the monitor service."""
    try:
        store.lpush(LOGS_LIST, {
            "service": service,
            "level": level,
            "message": message,
            "timestamp": iso_now(),
        })
        store.ltrim(LOGS_LIST, 0, MAX_LOGS - 1)
        store.sadd(SERVICES_SET, service)
        store.hincrby(f"monitor:metrics:{service}", "total")
        if level == "error":
            store.hincrby(f"monitor:metrics:{service}", "errors")
    except Exception:
        pass  # never let logging break the actual request


@monitor_bp.route("/logs", methods=["POST"])
@require_auth
def post_log():
    data = request.get_json(silent=True) or {}
    service = data.get("service")
    message = data.get("message")
    level = data.get("level", "info")
    if not service or not message:
        return jsonify(error="service and message required"), 400
    append_log(service, level, message)
    return jsonify(ok=True), 201


@monitor_bp.route("/logs", methods=["GET"])
@require_auth
def get_logs():
    limit = min(int(request.args.get("limit", 100)), MAX_LOGS)
    logs = store.lrange(LOGS_LIST, 0, limit - 1)  # already newest-first (lpush)
    service = request.args.get("service")
    level = request.args.get("level")
    if service:
        logs = [l for l in logs if l["service"] == service]
    if level:
        logs = [l for l in logs if l["level"] == level]
    return jsonify(logs=logs)


@monitor_bp.route("/metrics", methods=["GET"])
@require_auth
def get_metrics():
    services = store.smembers(SERVICES_SET)
    metrics = {}
    total_logs = 0
    for svc in services:
        m = store.hgetall(f"monitor:metrics:{svc}")
        total = int(m.get("total", 0))
        errors = int(m.get("errors", 0))
        metrics[svc] = {"total": total, "errors": errors}
        total_logs += total
    return jsonify(metrics=metrics, totalLogs=total_logs)
