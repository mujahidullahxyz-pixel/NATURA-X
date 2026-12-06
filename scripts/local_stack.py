"""Start the production-shaped stack locally for verification.

This is a development/verification harness, not part of the production runtime:

* embedded PostgreSQL (``pgserver``) instead of the ``db`` container,
* the API, a separate job worker and the built Next.js server as local processes.

Equivalent production commands are in ``docs/infrastructure/deployment.md``.

Usage:
    python scripts/local_stack.py --pgdata /tmp/nx-pg --start
    python scripts/local_stack.py --check      # health + workflow smoke test
    python scripts/local_stack.py --stop
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = Path(os.environ.get("NATURAX_LOG_DIR", "/tmp/naturax-logs"))
STATE = Path(os.environ.get("NATURAX_STACK_STATE", "/tmp/naturax-stack.json"))
API_PORT = int(os.environ.get("NATURAX_SMOKE_API_PORT", "8010"))
WEB_PORT = int(os.environ.get("NATURAX_SMOKE_WEB_PORT", "3000"))
PGDATA = Path(os.environ.get("NATURAX_SMOKE_PGDATA", "/tmp/nx-pg-live"))
STORAGE = Path(os.environ.get("NATURAX_SMOKE_STORAGE", "/tmp/naturax-storage-live"))


def _pg():
    from pgserver import get_server

    # cleanup_mode=None lets the embedded server survive this short-lived
    # launcher process; --stop calls cleanup() explicitly.
    return get_server(str(PGDATA), cleanup_mode=None)


def _env() -> dict:
    url = _pg().get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
    env = dict(os.environ)
    env.update(
        {
            "PYTHONPATH": f"{ROOT / 'services' / 'api'}:{ROOT}",
            "NATURAX_ENV": "development",
            "NATURAX_DATABASE_URL": url,
            "NATURAX_STORAGE_DIR": str(STORAGE),
            "NATURAX_SEED_DEMO": "1",
            "NATURAX_DEMO_PASSWORD": "naturax-demo",
            "NATURAX_EMBEDDED_WORKER": "0",
            "NATURAX_INFERENCE_SERVICE_URL": "",
            "NATURAX_WORKER_ID": "local-worker",
            "NATURAX_ALLOWED_ORIGINS": f"http://localhost:{WEB_PORT},http://127.0.0.1:{WEB_PORT}",
            "NATURAX_API_URL": f"http://127.0.0.1:{API_PORT}",
            "NEXT_TELEMETRY_DISABLED": "1",
        }
    )
    return env


def _wait(url: str, timeout: float = 90.0, expect: int = 200) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                if response.status == expect:
                    return True
        except urllib.error.HTTPError as exc:
            if exc.code == expect:
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1)
    return False


def _spawn(name: str, env: dict) -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = open(LOG_DIR / f"{name}.log", "ab")
    if name == "api":
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "naturax_api.main:app",
             "--host", "0.0.0.0", "--port", str(API_PORT)],
            cwd=ROOT, env=env, stdout=log, stderr=log, start_new_session=True,
        )
    elif name == "worker":
        proc = subprocess.Popen(
            [sys.executable, "-m", "naturax_api.worker"],
            cwd=ROOT, env=env, stdout=log, stderr=log, start_new_session=True,
        )
    elif name == "web":
        proc = subprocess.Popen(
            ["npm", "run", "start"],
            cwd=ROOT / "apps" / "web", env=env, stdout=log, stderr=log,
            start_new_session=True,
        )
    else:  # pragma: no cover - guarded by CLI choices
        raise ValueError(name)
    return proc.pid


def start() -> dict:
    STORAGE.mkdir(parents=True, exist_ok=True)
    env = _env()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    procs = {}
    for name in ("api", "worker", "web"):
        if not state.get(name):
            state[name] = _spawn(name, env)
            procs[name] = state[name]
    STATE.write_text(json.dumps(state, indent=2))
    api_ok = _wait(f"http://127.0.0.1:{API_PORT}/api/health")
    web_ok = _wait(f"http://127.0.0.1:{WEB_PORT}/")
    return {"processes": procs, "api_ready": api_ok, "web_ready": web_ok, "log_dir": str(LOG_DIR)}


def restart(name: str) -> dict:
    if not STATE.exists():
        return {"error": "stack is not running"}
    state = json.loads(STATE.read_text())
    old = state.get(name)
    if old:
        try:
            os.killpg(os.getpgid(old), signal.SIGTERM)
        except ProcessLookupError:
            pass
        time.sleep(3)
    state[name] = _spawn(name, _env())
    STATE.write_text(json.dumps(state, indent=2))
    if name == "api":
        ready = _wait(f"http://127.0.0.1:{API_PORT}/api/health")
    elif name == "web":
        ready = _wait(f"http://127.0.0.1:{WEB_PORT}/")
    else:
        ready = _wait(f"http://127.0.0.1:{API_PORT}/api/health/ready")
    return {"restarted": name, "old_pid": old, "new_pid": state[name], "ready": ready}


def stop() -> dict:
    stopped = []
    if STATE.exists():
        state = json.loads(STATE.read_text())
        for name, pid in state.items():
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
                stopped.append(name)
            except ProcessLookupError:
                pass
        STATE.unlink(missing_ok=True)
    try:
        _pg().cleanup()
    except Exception:  # noqa: BLE001
        pass
    return {"stopped": stopped}


def check() -> dict:
    import httpx

    results: dict = {"steps": [], "ok": True}

    def step(name: str, ok: bool, detail=None):
        results["steps"].append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            results["ok"] = False

    base = f"http://127.0.0.1:{API_PORT}"
    with httpx.Client(base_url=base, timeout=120) as client:
        health = client.get("/api/health")
        step("api_health", health.status_code == 200, health.json())

        ready = client.get("/api/health/ready")
        body = ready.json() if ready.headers.get("content-type", "").startswith("application/json") else {}
        checks = body.get("checks", {})
        step(
            "readiness",
            ready.status_code == 200 and checks.get("database", {}).get("ok"),
            {"status": body.get("status"), "workers": checks.get("workers"), "migrations": checks.get("migrations")},
        )

        login = client.post("/api/auth/login", json={"email": "demo@natura-x.org", "password": "naturax-demo"})
        step("cookie_login", login.status_code == 200, login.status_code)
        csrf = client.cookies.get("naturax_csrf")

        csrf_blocked = client.post("/api/projects", json={"name": "no-csrf"})
        step("csrf_enforced", csrf_blocked.status_code == 403, csrf_blocked.status_code)

        datasets = client.get("/api/datasets").json()
        # Uploads sort first; the seeded demo dataset is the one with perturbations.
        dataset = next(
            (d for d in datasets if d.get("source") == "synthetic-demo"),
            datasets[0] if datasets else None,
        )
        step(
            "seeded_dataset",
            bool(dataset) and dataset.get("n_cells", 0) > 100,
            {"count": len(datasets), "name": (dataset or {}).get("name")},
        )
        if not dataset:  # pragma: no cover - only on a broken deployment
            return results
        detail = client.get(f"/api/datasets/{dataset['id']}").json()
        step("perturbations", detail["perturbation_count"] == 5, detail["perturbation_count"])

        predictions = client.get("/api/predictions").json()
        step("seeded_prediction", len(predictions) >= 1, len(predictions))

        if predictions:
            prediction_id = predictions[0]["id"]
            csv = client.get(f"/api/predictions/{prediction_id}/report.csv")
            step("report_download", csv.status_code == 200 and "predicted_lfc" in csv.text,
                 len(csv.content))

        header = "cell_id," + ",".join(f"G{i}" for i in range(20))
        rows = [header] + [
            f"upload-{cell}," + ",".join(str((cell + i) % 7) for i in range(20))
            for cell in range(12)
        ]
        upload = client.post(
            "/api/datasets/upload",
            files={"file": ("smoke.csv", "\n".join(rows).encode(), "text/csv")},
            data={"name": "Smoke upload", "source": "smoke-test"},
            headers={"X-CSRF-Token": csrf or ""},
        )
        step("upload", upload.status_code == 201, upload.status_code)
        if upload.status_code == 201:
            uploaded = upload.json()
            step("upload_persisted", uploaded["n_cells"] == 12 and uploaded["n_genes"] == 20,
                 {"cells": uploaded["n_cells"], "genes": uploaded["n_genes"]})

        signature = client.get("/api/signatures").json()[0]
        perturbation = detail["perturbations"][0]
        submitted = client.post(
            "/api/jobs",
            json={
                "dataset_version_id": dataset["version_id"],
                "signature_id": signature["id"],
                "perturbation_id": perturbation["id"],
                "backend": "simulated",
                "seed": 21,
            },
            headers={"X-CSRF-Token": csrf or ""},
        )
        step("job_submitted_to_queue", submitted.status_code == 201, submitted.status_code)
        job_id = submitted.json().get("id") if submitted.status_code == 201 else None

        completed = False
        job_state = None
        if job_id:
            deadline = time.time() + 120
            while time.time() < deadline:
                job_state = client.get(f"/api/jobs/{job_id}").json()
                if job_state.get("status") in {"completed", "failed"}:
                    completed = job_state.get("status") == "completed"
                    break
                time.sleep(1)
        step("worker_executed_job", completed, {k: (job_state or {}).get(k) for k in ("status", "stage", "error")})

        if job_state and job_state.get("prediction_id"):
            rep = client.get(f"/api/predictions/{job_state['prediction_id']}/report.json")
            step("new_prediction_report", rep.status_code == 200, rep.status_code)

    results["api_port"] = API_PORT
    results["web_port"] = WEB_PORT
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--restart", choices=["api", "worker", "web"])
    args = parser.parse_args()
    if args.restart:
        print(json.dumps(restart(args.restart), indent=2))
        return 0
    if args.stop:
        print(json.dumps(stop(), indent=2))
        return 0
    if args.start:
        print(json.dumps(start(), indent=2))
        return 0
    if args.check:
        result = check()
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
