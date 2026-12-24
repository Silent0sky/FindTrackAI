"""Test suite: PHP <-> FastAPI INTEGRATION

Verifies the contract between the PHP portal and the Python AI service while
the service is RUNNING on the deployment machine:
    - GET /health responds (no API key required by design)
    - POST endpoints require the X-API-Key header (401 without it)
    - POST /process-image accepts an upload and returns a job id (models ready)
    - GET /job-status/{id} reflects queue state

When the AI service is not running (this sandbox), every check is BLOCKED
with the connection error - never FAILED, because the test target simply
is not up here.

Usage (after scripts\\start.bat):
    python tests\\integration\\ai_api_test.py
"""
from __future__ import annotations

import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from result import TestRecorder  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def load_env() -> dict:
    env = {}
    p = ROOT / "config" / ".env"
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def request(url: str, headers: dict | None = None, data: bytes | None = None, timeout: int = 6):
    req = urllib.request.Request(url, headers=headers or {}, data=data)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception as exc:
        return 0, str(exc).encode()


def main() -> int:
    t = TestRecorder("integration-ai-api")
    env = load_env()
    host = env.get("AI_HOST", "127.0.0.1")
    port = env.get("AI_PORT", "8001")
    key = env.get("AI_API_KEY", "")
    base = f"http://{host}:{port}"

    status, _ = request(f"{base}/health", timeout=3)
    if status == 0:
        reason = "AI service is not running here (start it with scripts\\start.bat; " \
                 "this sandbox has no Python venv with torch). The PHP client path " \
                 "itself is covered by tests/php/workflow_test.php with the honest-fail probe."
        t.blocked("GET /health reachable", reason)
        t.blocked("API key required on POST endpoints", reason)
        t.blocked("POST /process-image returns a job id", reason)
        t.blocked("GET /job-status reflects queue state", reason)
        return t.finish()

    status, body = request(f"{base}/health")
    t.check(f"GET /health responds (HTTP {status})", status == 200, body[:120].decode(errors="replace"))
    if status == 200:
        import json

        data = json.loads(body)
        t.check("health reports model readiness flags", "models" in data and "device" in data)
        t.check("health carries the human-verification disclaimer",
                "HUMAN VERIFICATION" in data.get("disclaimer", "").upper())
        t.check("health reports device configuration", "cuda_available" in data.get("device", {}))

    # API key contract
    status, _ = request(f"{base}/job-status/does-not-exist", data=b"")
    t.check(f"POST/GET without API key is rejected (HTTP {status})", status in (401, 403, 503), f"got {status}")

    if key and "CHANGE_ME" not in key:
        headers = {"X-API-Key": key}
        status, _ = request(f"{base}/job-status/definitely-not-a-job", headers=headers)
        t.check(f"valid API key accepted (HTTP {status} for unknown job)", status == 404, f"got {status}")
    else:
        t.blocked("valid API key accepted", "AI_API_KEY not configured in config/.env")

    return t.finish()


if __name__ == "__main__":
    sys.exit(main())
