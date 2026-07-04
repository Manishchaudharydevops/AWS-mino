import secrets
import random
import time
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from storage import store
from auth_util import require_auth

ec2_bp = Blueprint("ec2", __name__)

INSTANCES_HASH = "ec2:instances"
BOOT_SECONDS = 2  # simulated time to go from "pending" to "running"

INSTANCE_TYPES = {
    "mc.small": {"vcpu": 1, "memMB": 512},
    "mc.medium": {"vcpu": 2, "memMB": 1024},
    "mc.large": {"vcpu": 4, "memMB": 2048},
}


def fake_ip():
    return f"10.{random.randint(0,255)}.{random.randint(0,255)}.{random.randint(0,255)}"


def with_computed_status(inst):
    """Vercel Functions don't keep a background process alive to run setTimeout-style
    transitions, so instance status is derived from elapsed wall-clock time on every
    read instead of being pushed by a timer. Stopped state is explicit; pending/running
    is computed from how long ago the instance was created."""
    out = dict(inst)
    if inst.get("stopped"):
        out["status"] = "stopped"
    else:
        created = datetime.fromisoformat(inst["createdAt"])
        elapsed = (datetime.now(timezone.utc) - created).total_seconds()
        out["status"] = "pending" if elapsed < BOOT_SECONDS else "running"
    return out


@ec2_bp.route("/instance-types", methods=["GET"])
@require_auth
def instance_types():
    return jsonify(INSTANCE_TYPES)


@ec2_bp.route("/instances", methods=["POST"])
@require_auth
def launch_instance():
    data = request.get_json(silent=True) or {}
    itype = data.get("type", "mc.small")
    image = data.get("image", "alpine")
    if itype not in INSTANCE_TYPES:
        return jsonify(error=f"unknown type. valid: {list(INSTANCE_TYPES)}"), 400

    inst_id = "i-" + secrets.token_hex(6)
    inst = {
        "id": inst_id,
        "type": itype,
        "image": image,
        "spec": INSTANCE_TYPES[itype],
        "ip": fake_ip(),
        "stopped": False,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    store.hset(INSTANCES_HASH, inst_id, inst)
    return jsonify(with_computed_status(inst)), 201


@ec2_bp.route("/instances", methods=["GET"])
@require_auth
def list_instances():
    all_inst = store.hgetall(INSTANCES_HASH)
    return jsonify(instances=[with_computed_status(i) for i in all_inst.values()])


@ec2_bp.route("/instances/<inst_id>", methods=["GET"])
@require_auth
def get_instance(inst_id):
    inst = store.hget(INSTANCES_HASH, inst_id)
    if not inst:
        return jsonify(error="instance not found"), 404
    return jsonify(with_computed_status(inst))


@ec2_bp.route("/instances/<inst_id>/stop", methods=["POST"])
@require_auth
def stop_instance(inst_id):
    inst = store.hget(INSTANCES_HASH, inst_id)
    if not inst:
        return jsonify(error="instance not found"), 404
    inst["stopped"] = True
    store.hset(INSTANCES_HASH, inst_id, inst)
    return jsonify(with_computed_status(inst))


@ec2_bp.route("/instances/<inst_id>/start", methods=["POST"])
@require_auth
def start_instance(inst_id):
    inst = store.hget(INSTANCES_HASH, inst_id)
    if not inst:
        return jsonify(error="instance not found"), 404
    inst["stopped"] = False
    inst["createdAt"] = datetime.now(timezone.utc).isoformat()  # re-"boot"
    store.hset(INSTANCES_HASH, inst_id, inst)
    return jsonify(with_computed_status(inst))


@ec2_bp.route("/instances/<inst_id>", methods=["DELETE"])
@require_auth
def terminate_instance(inst_id):
    inst = store.hget(INSTANCES_HASH, inst_id)
    if not inst:
        return jsonify(error="instance not found"), 404
    store.hdel(INSTANCES_HASH, inst_id)
    return jsonify(terminated=inst_id)
