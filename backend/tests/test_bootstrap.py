"""로컬 원클릭 부트스트랩 스크립트(scripts/bootstrap.py) 단위 테스트."""
from __future__ import annotations

import socket
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import bootstrap  # noqa: E402


def test_check_python_version_accepts_310_plus_and_rejects_39():
    ok_old, msg_old = bootstrap.check_python_version((3, 9, 18))
    assert not ok_old and "3.10" in msg_old

    ok_new, msg_new = bootstrap.check_python_version((3, 12, 1))
    assert ok_new and "3.12.1" in msg_new


def test_venv_python_path_by_os(tmp_path):
    assert bootstrap.venv_python_path(tmp_path, is_windows=True) == tmp_path / "Scripts" / "python.exe"
    assert bootstrap.venv_python_path(tmp_path, is_windows=False) == tmp_path / "bin" / "python"


def test_ensure_env_file_creates_once_and_preserves_existing(tmp_path):
    example = tmp_path / ".env.example"
    env_file = tmp_path / ".env"
    example.write_text("LLM_PROVIDER=auto\nGEMINI_API_KEY=\n", encoding="utf-8")

    assert bootstrap.ensure_env_file(env_file, example) is True
    assert env_file.read_text(encoding="utf-8") == example.read_text(encoding="utf-8")

    env_file.write_text("GEMINI_API_KEY=keep-me\n", encoding="utf-8")
    assert bootstrap.ensure_env_file(env_file, example) is False
    assert "keep-me" in env_file.read_text(encoding="utf-8")


def test_resolve_mode_summary_priority_and_never_leaks_secret(tmp_path):
    env_file = tmp_path / ".env"
    secret = "AIzaSECRET_DO_NOT_PRINT_12345"

    env_file.write_text("LLM_PROVIDER=auto\n", encoding="utf-8")
    assert bootstrap.resolve_mode_summary(env_file, {})[0] == "demo"

    env_file.write_text(f"LLM_PROVIDER=auto\nGEMINI_API_KEY={secret}\n", encoding="utf-8")
    provider, label = bootstrap.resolve_mode_summary(env_file, {})
    assert provider == "gemini"
    assert secret not in label

    # BAZE > Solar > Gemini 우선순위 확인
    env_file.write_text(
        f"LLM_PROVIDER=auto\nGEMINI_API_KEY={secret}\nUPSTAGE_API_KEY=up_secret\n",
        encoding="utf-8",
    )
    assert bootstrap.resolve_mode_summary(env_file, {})[0] == "solar"

    provider, label = bootstrap.resolve_mode_summary(env_file, {"BAZE_API_KEY": "baze_secret"})
    assert provider == "baze"
    assert "baze_secret" not in label


def test_find_available_port_skips_occupied_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy_port = blocker.getsockname()[1]

        chosen = bootstrap.find_available_port("127.0.0.1", start_port=busy_port, max_tries=5)
        assert chosen != busy_port
        assert busy_port < chosen < busy_port + 5


def test_ensure_dependencies_reuses_matching_stamp(tmp_path, monkeypatch):
    req = tmp_path / "requirements.txt"
    req.write_text("fastapi>=0.115\n", encoding="utf-8")
    venv_dir = tmp_path / ".venv"
    venv_dir.mkdir()
    fake_py = venv_dir / "python"
    fake_py.write_text("", encoding="utf-8")

    stamp = bootstrap.stamp_path(venv_dir, dev=False)
    stamp.write_text(bootstrap.requirements_hash(req), encoding="utf-8")

    called = False

    def fail_if_called(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("pip install should not run when stamp matches")

    monkeypatch.setattr(bootstrap.subprocess, "run", fail_if_called)
    assert bootstrap.ensure_dependencies(fake_py, req, venv_dir=venv_dir) is False
    assert not called


def test_find_available_port_raises_when_all_exhausted(monkeypatch):
    monkeypatch.setattr(bootstrap, "_port_is_free", lambda host, port: False)
    with pytest.raises(RuntimeError, match="모두 사용 중"):
        bootstrap.find_available_port("127.0.0.1", start_port=8000, max_tries=3)


def test_should_open_setup_only_on_unconfigured_first_run(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_PROVIDER=auto\n", encoding="utf-8")
    assert bootstrap.should_open_setup(env_file, {}) is True

    env_file.write_text("LLM_PROVIDER=demo\n", encoding="utf-8")
    assert bootstrap.should_open_setup(env_file, {}) is False
    assert bootstrap.should_open_setup(env_file, {}, force=True) is True

    env_file.write_text("LLM_PROVIDER=auto\nGEMINI_API_KEY=fake_key\n", encoding="utf-8")
    assert bootstrap.should_open_setup(env_file, {}) is False
