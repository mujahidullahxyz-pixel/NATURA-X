"""Production configuration guards (finding F-4 remediation)."""

from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _run(extra: dict) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update({"PYTHONPATH": f"{ROOT}/services/api:{ROOT}"})
    env.update(extra)
    return subprocess.run(
        [sys.executable, "-c", "import naturax_api.config as c; print(c.SEED_DEMO)"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def test_production_refuses_default_demo_password(tmp_path):
    result = _run(
        {
            "NATURAX_ENV": "production",
            "NATURAX_SEED_DEMO": "1",
            "NATURAX_DEMO_PASSWORD": "naturax-demo",
            "NATURAX_DATABASE_URL": f"sqlite:///{tmp_path / 'guard.db'}",
        }
    )
    assert result.returncode != 0
    assert "Refusing to start" in result.stderr


def test_production_with_seeding_disabled_starts(tmp_path):
    result = _run(
        {
            "NATURAX_ENV": "production",
            "NATURAX_SEED_DEMO": "0",
            "NATURAX_DATABASE_URL": f"sqlite:///{tmp_path / 'guard.db'}",
        }
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"
