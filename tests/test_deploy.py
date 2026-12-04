"""Deployment-readiness checks that run without network access."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from src import model_info

ROOT = Path(__file__).resolve().parent.parent


def test_model_info_is_safe_without_credentials(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.setattr(model_info, "_load_env", lambda: None)
    assert model_info.get_model_info() is None
    assert "not reported" in model_info.describe_model("simonbb")


def test_model_info_unreachable_endpoint_returns_none(monkeypatch):
    monkeypatch.setattr(model_info, "_load_env", lambda: None)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9/v1")  # nothing listens here
    assert model_info.get_model_info(timeout=1) is None


def test_required_files_exist():
    for rel in ("app.py", "requirements.txt", ".streamlit/config.toml", "scripts/run_app.sh",
                "scripts/check_env.py", "data/appointments.csv", "data/provider_capacity.csv",
                "data/operational_events.csv", "data/answer_key.json"):
        assert (ROOT / rel).exists(), rel


def test_no_secrets_in_repository():
    suspicious = ("sk-", "github_pat_", "OPENAI_API_KEY=sk")
    for path in ROOT.rglob("*"):
        if path.name == "test_deploy.py" or not path.is_file():
            continue
        if path.suffix in {".py", ".md", ".toml", ".txt", ".sh", ".json", ".example"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert not any(s in text for s in suspicious), path


def test_check_env_runs_without_credentials():
    env = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "CLINICOPS_DISABLE_LLM": "1"}
    out = subprocess.run([sys.executable, "scripts/check_env.py"], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=120)
    assert "Python version" in out.stdout and "data/appointments.csv" in out.stdout
