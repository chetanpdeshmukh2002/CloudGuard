"""Lightweight controlled test server for demonstrating CloudGuard monitoring and incidents."""

import os
import time

from flask import Flask, jsonify, request

app = Flask(__name__)

# In-memory simulation state for the local demonstration service.
STATE = {
    "mode": "healthy",  # healthy | error_500 | error_503 | slow | timeout
    "delay_seconds": 2.5,
}


def get_admin_token():
    """Return configured token protecting local test-server mode changes."""
    return os.environ.get("TEST_SERVER_ADMIN_TOKEN", "local-test-lab-token")


@app.route("/", methods=["GET"])
@app.route("/health", methods=["GET"])
def service_endpoint():
    """Simulate real HTTP responses based on current test mode."""
    mode = STATE["mode"]
    if mode == "healthy":
        return jsonify({"service": "CloudGuard Test Target", "status": "healthy", "mode": mode}), 200
    if mode == "error_500":
        return jsonify({"service": "CloudGuard Test Target", "status": "error", "mode": mode}), 500
    if mode == "error_503":
        return jsonify({"service": "CloudGuard Test Target", "status": "unavailable", "mode": mode}), 503
    if mode == "slow":
        time.sleep(STATE["delay_seconds"])
        return jsonify({"service": "CloudGuard Test Target", "status": "slow", "mode": mode}), 200
    if mode == "timeout":
        time.sleep(10)
        return jsonify({"service": "CloudGuard Test Target", "status": "timed_out", "mode": mode}), 504
    return jsonify({"status": "unknown"}), 500


@app.route("/admin/state", methods=["GET", "POST"])
def admin_state():
    """Token-protected local control endpoint used by CloudGuard Test Lab."""
    token = request.headers.get("X-Test-Admin-Token", "")
    if not token or token != get_admin_token():
        return jsonify({"error": "Unauthorized test-server control request."}), 401

    if request.method == "GET":
        return jsonify(STATE), 200

    data = request.get_json(silent=True) or {}
    new_mode = data.get("mode", "").strip()
    allowed_modes = {"healthy", "error_500", "error_503", "slow", "timeout"}
    if new_mode not in allowed_modes:
        return jsonify({"error": f"Invalid mode. Choose one of: {sorted(allowed_modes)}"}), 400

    STATE["mode"] = new_mode
    if "delay_seconds" in data:
        try:
            delay = float(data["delay_seconds"])
            STATE["delay_seconds"] = max(0.5, min(delay, 4.0))
        except (TypeError, ValueError):
            pass
    return jsonify({"message": f"Test server mode changed to '{new_mode}'.", "state": STATE}), 200


if __name__ == "__main__":
    port = int(os.environ.get("TEST_SERVER_PORT", "5001"))
    app.run(host="0.0.0.0", port=port)
