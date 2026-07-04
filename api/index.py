"""
MiniCloud on Vercel — single Flask app, deployed as one Vercel Function.

Unlike the Node/Express version (separate microservices behind a gateway), this
collapses everything into one process with route-prefix "services", because Vercel
Functions are stateless and short-lived: there's no benefit to inter-service HTTP
hops here, and a single app is what Vercel's Flask framework preset expects.

Routes are grouped exactly like the original services, just as Flask blueprints:
  /auth/*    - IAM-like API keys
  /s3/*      - S3-like object storage
  /ec2/*     - EC2-like instances
  /lambda/*  - Lambda-like functions
  /sqs/*     - SQS-like queues
  /dynamo/*  - DynamoDB-like tables
  /monitor/* - CloudWatch-like logs/metrics
"""
import sys
import os
import time
from flask import Flask, request, jsonify

# Make sibling modules (storage.py, routes_*.py, auth_util.py) importable regardless
# of what working directory Vercel invokes this entrypoint from. Without this, plain
# `from storage import store` style imports can fail at runtime on Vercel with
# ModuleNotFoundError even though they work fine with `python api/index.py` locally.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from storage import store
from routes_auth import auth_bp
from routes_s3 import s3_bp
from routes_ec2 import ec2_bp
from routes_lambda import lambda_bp
from routes_sqs import sqs_bp
from routes_dynamo import dynamo_bp
from routes_monitor import monitor_bp, append_log

app = Flask(__name__)

KNOWN_SERVICES = {"auth", "s3", "ec2", "lambda", "sqs", "dynamo", "monitor"}
RATE_LIMIT_PER_MINUTE = 120

app.register_blueprint(auth_bp, url_prefix="/auth")
app.register_blueprint(s3_bp, url_prefix="/s3")
app.register_blueprint(ec2_bp, url_prefix="/ec2")
app.register_blueprint(lambda_bp, url_prefix="/lambda")
app.register_blueprint(sqs_bp, url_prefix="/sqs")
app.register_blueprint(dynamo_bp, url_prefix="/dynamo")
app.register_blueprint(monitor_bp, url_prefix="/monitor")


@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok", service="minicloud", storage=store.backend, routes=sorted(KNOWN_SERVICES))


@app.before_request
def rate_limit():
    if request.method == "OPTIONS":
        return
    key = request.headers.get("x-api-key") or request.remote_addr or "anonymous"
    bucket = f"ratelimit:{key}:{int(time.time() // 60)}"
    count = store.incr(bucket, ex=65)
    if count > RATE_LIMIT_PER_MINUTE:
        return jsonify(error="rate limit exceeded, slow down"), 429


@app.after_request
def add_cors_and_log(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, x-api-key"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"

    service = request.path.strip("/").split("/")[0]
    if service in KNOWN_SERVICES and service != "monitor":  # avoid logging-about-logging noise
        append_log(service, "error" if resp.status_code >= 400 else "info",
                   f"{request.method} {request.path} -> {resp.status_code}")
    return resp


@app.route("/<path:_any>", methods=["OPTIONS"])
@app.route("/", methods=["OPTIONS"], defaults={"_any": ""})
def cors_preflight(_any):
    return "", 204


if __name__ == "__main__":
    # Local dev: `python api/index.py` (or use `vercel dev` from the project root)
    # threaded=True so one slow/misbehaving request (e.g. a runaway Lambda invoke)
    # doesn't block the whole dev server from handling anything else.
    app.run(debug=True, port=5000, threaded=True)
