import re
import time
import signal
import builtins as _builtins
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from storage import store
from auth_util import require_auth

lambda_bp = Blueprint("lambda", __name__)

FUNCTIONS_HASH = "lambda:functions"
NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
TIMEOUT_SECONDS = 3

# Deliberately small allowlist. This is a *demo* sandbox, not a security boundary —
# exec() in Python is never fully safe regardless of the builtins you strip. Don't
# run this with untrusted, adversarial code in a real deployment.
#
# The in-process timeout below (signal.alarm) is best-effort: it only works in the
# main thread of the main interpreter, and some WSGI setups run requests off that
# thread, in which case it silently doesn't fire. The real backstop against runaway
# code is Vercel's own function-level timeout (see vercel.json's maxDuration) — it
# will kill the whole request, just later and less gracefully than an in-process
# timeout would. Don't treat this as a hard resource guarantee.
ALLOWED_BUILTINS = [
    "abs", "all", "any", "bool", "dict", "enumerate", "filter", "float", "int",
    "len", "list", "map", "max", "min", "range", "reversed", "round", "set",
    "sorted", "str", "sum", "tuple", "zip", "True", "False", "None",
    "Exception", "ValueError", "TypeError", "KeyError", "IndexError", "StopIteration",
]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


@lambda_bp.route("/functions", methods=["POST"])
@require_auth
def deploy_function():
    data = request.get_json(silent=True) or {}
    name = data.get("name", "")
    code = data.get("code", "")
    if not NAME_RE.match(name):
        return jsonify(error="name must be alphanumeric/dash/underscore, max 64 chars"), 400
    if "def handler" not in code:
        return jsonify(error="code must define a top-level function: def handler(event): ..."), 400
    store.hset(FUNCTIONS_HASH, name, code)
    return jsonify(name=name, deployedAt=now_iso()), 201


@lambda_bp.route("/functions", methods=["GET"])
@require_auth
def list_functions():
    return jsonify(functions=list(store.hgetall(FUNCTIONS_HASH).keys()))


@lambda_bp.route("/functions/<name>", methods=["GET"])
@require_auth
def get_function(name):
    code = store.hget(FUNCTIONS_HASH, name)
    if code is None:
        return jsonify(error="function not found"), 404
    return jsonify(name=name, code=code)


@lambda_bp.route("/functions/<name>", methods=["DELETE"])
@require_auth
def delete_function(name):
    if store.hget(FUNCTIONS_HASH, name) is None:
        return jsonify(error="function not found"), 404
    store.hdel(FUNCTIONS_HASH, name)
    return jsonify(deleted=name)


@lambda_bp.route("/functions/<name>/invoke", methods=["POST"])
@require_auth
def invoke_function(name):
    code = store.hget(FUNCTIONS_HASH, name)
    if code is None:
        return jsonify(error="function not found"), 404

    event = request.get_json(silent=True) or {}
    logs = []

    def sandboxed_print(*args, **kwargs):
        logs.append(" ".join(str(a) for a in args))

    safe_builtins = {n: getattr(_builtins, n) for n in ALLOWED_BUILTINS if hasattr(_builtins, n)}
    safe_globals = {"__builtins__": safe_builtins, "print": sandboxed_print}
    local_ns = {}

    start = time.time()
    alarm_set = False
    old_handler = None
    # Best-effort timeout: signal.alarm only works in the main thread of the main
    # interpreter. Some WSGI servers (including Flask's dev server in some modes)
    # handle requests off the main thread, so this can fail to set up — in that case
    # we just skip the hard timeout rather than fail the invocation over it.
    try:
        if hasattr(signal, "SIGALRM"):
            def _on_timeout(signum, frame):
                raise TimeoutError(f"execution timed out ({TIMEOUT_SECONDS}s limit)")
            old_handler = signal.signal(signal.SIGALRM, _on_timeout)
            signal.alarm(TIMEOUT_SECONDS)
            alarm_set = True
    except (ValueError, RuntimeError):
        alarm_set = False

    try:
        exec(code, safe_globals, local_ns)
        handler_fn = local_ns.get("handler")
        if not callable(handler_fn):
            raise ValueError("code must define a callable named handler(event)")
        result = handler_fn(event)

        return jsonify(
            result=result,
            logs=logs,
            durationMs=int((time.time() - start) * 1000),
            invokedAt=now_iso(),
        )
    except Exception as e:
        return jsonify(
            error=str(e),
            logs=logs,
            durationMs=int((time.time() - start) * 1000),
        ), 500
    finally:
        if alarm_set:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)
