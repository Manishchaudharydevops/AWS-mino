"""
MiniCloud on Vercel — single Flask app, deployed as one Vercel Function.
"""
import sys
import os
import time
from flask import Flask, request, jsonify, send_from_directory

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
PUBLIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")

app.register_blueprint(auth_bp, url_prefix="/auth")
app.register_blueprint(s3_bp, url_prefix="/s3")
app.register_blueprint(ec2_bp, url_prefix="/ec2")
app.register_blueprint(lambda_bp, url_prefix="/lambda")
app.register_blueprint(sqs_bp, url_prefix="/sqs")
app.register_blueprint(dynamo_bp, url_prefix="/dynamo")
app.register_blueprint(monitor_bp, url_prefix="/monitor")


@app.route("/")
def serve_dashboard():
    return send_from_directory(PUBLIC_DIR, "index.html")


@app.route("/style.css")
def serve_css():
    return send_from_directory(PUBLIC_DIR, "style.css")


@app.route("/app.js")
def serve_js():
    return send_from_directory(PUBLIC_DIR, "app.js")


@app.route("/health", methods=["GET"])
def health():
    return jsonify(status="ok", service="minicloud", storage=store.backend, routes=sorted(KNOWN_SERVICES))


@app.before_request
def rate_limit_and_options():
    if request.method == "OPTIONS":
        return "", 204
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
    if service in KNOWN_SERVICES and service != "monitor":
        append_log(service, "error" if resp.status_code >= 400 else "info",
                   f"{request.method} {request.path} -> {resp.status_code}")
    return resp


if __name__ == "__main__":
    app.run(debug=True, port=5000, threaded=True)
