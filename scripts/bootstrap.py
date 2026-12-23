"""iM your mate 로컬 원클릭 실행 부트스트랩 (Windows / macOS / Linux 공통).

- 관리자 권한 없이 backend/.venv 가상환경을 생성·재사용하고 requirements.txt 를 설치한다.
- backend/.env 가 없을 때만 .env.example 에서 생성하고, 기존 설정 파일은 덮어쓰지 않는다.
- 기본 바인딩은 127.0.0.1 이며, 포트 충돌 시 대체 포트(8001~8010)를 자동 선택한다.
- API 키 원문은 콘솔에 절대 출력하지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Mapping

MIN_PYTHON = (3, 10)
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MAX_PORT_TRIES = 11
REQUIRED_MODULES = ("fastapi", "uvicorn", "httpx", "pydantic", "yaml", "dotenv")

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
VENV_DIR = BACKEND_DIR / ".venv"
REQ_FILE = BACKEND_DIR / "requirements.txt"
REQ_DEV_FILE = BACKEND_DIR / "requirements-dev.txt"
ENV_FILE = BACKEND_DIR / ".env"
ENV_EXAMPLE = BACKEND_DIR / ".env.example"


def check_python_version(version_info: tuple[int, ...] | None = None) -> tuple[bool, str]:
    info = tuple(version_info or sys.version_info)
    current = f"{info[0]}.{info[1]}.{info[2] if len(info) > 2 else 0}"
    minimum = f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]}"
    if info[:2] < MIN_PYTHON:
        return False, (
            f"Python {minimum} 이상이 필요합니다 (현재: {current}).\n"
            "https://www.python.org/downloads/ 에서 최신 Python을 설치한 뒤 다시 실행해 주세요."
        )
    return True, f"Python {current}"


def venv_python_path(venv_dir: Path, *, is_windows: bool | None = None) -> Path:
    win = (os.name == "nt") if is_windows is None else is_windows
    return venv_dir / ("Scripts/python.exe" if win else "bin/python")


def stamp_path(venv_dir: Path, *, dev: bool = False) -> Path:
    return venv_dir / (".requirements-dev.sha256" if dev else ".requirements.sha256")


def requirements_hash(req_file: Path, *, dev: bool = False) -> str:
    h = hashlib.sha256()
    if dev and req_file.name == "requirements-dev.txt":
        base = req_file.with_name("requirements.txt")
        if base.is_file():
            h.update(base.read_bytes())
    h.update(req_file.read_bytes())
    return h.hexdigest()


def ensure_env_file(env_file: Path, env_example: Path) -> bool:
    """기존 .env 는 절대 덮어쓰지 않고, 없을 때만 .env.example 을 복사한다."""
    if env_file.exists():
        return False
    if not env_example.is_file():
        raise FileNotFoundError(f"설정 템플릿을 찾을 수 없습니다: {env_example}")
    env_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(env_example, env_file)
    return True


def parse_env_file(env_file: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_file.is_file():
        return values
    for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        values[key] = val
    return values


def resolve_mode_summary(env_file: Path, environ: Mapping[str, str] | None = None) -> tuple[str, str]:
    """키 원문을 노출하지 않고 (provider_id, 안내 문구)를 반환한다."""
    merged = parse_env_file(env_file)
    if environ is not None:
        for k, v in environ.items():
            if v:
                merged[k] = v
    explicit = merged.get("LLM_PROVIDER", "auto").strip().lower()
    has_baze = bool(merged.get("BAZE_API_KEY", "").strip())
    has_solar = bool((merged.get("UPSTAGE_API_KEY") or merged.get("SOLAR_API_KEY") or "").strip())
    has_gemini = bool(merged.get("GEMINI_API_KEY", "").strip())

    labels = {
        "baze": "실시간 LLM · BAZE Gateway",
        "solar": "실시간 LLM · Upstage Solar",
        "gemini": "실시간 LLM · Google Gemini",
        "demo": "데모 모드 (API 키 없이 체험 가능)",
    }
    if explicit in labels:
        if explicit == "baze" and not has_baze:
            return "baze", "BAZE Gateway 선택됨 (키 미입력 → 데모 폴백 가능)"
        if explicit == "solar" and not has_solar:
            return "solar", "Upstage Solar 선택됨 (키 미입력 → 데모 폴백 가능)"
        if explicit == "gemini" and not has_gemini:
            return "gemini", "Google Gemini 선택됨 (키 미입력 → 데모 폴백 가능)"
        return explicit, labels[explicit]
    if has_baze:
        return "baze", labels["baze"]
    if has_solar:
        return "solar", labels["solar"]
    if has_gemini:
        return "gemini", labels["gemini"]
    return "demo", labels["demo"]


def _port_is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def find_available_port(host: str = DEFAULT_HOST, start_port: int = DEFAULT_PORT,
                        max_tries: int = MAX_PORT_TRIES) -> int:
    for offset in range(max_tries):
        port = start_port + offset
        if port > 65535:
            break
        if _port_is_free(host, port):
            return port
    end_port = min(65535, start_port + max_tries - 1)
    raise RuntimeError(
        f"{host}:{start_port}~{end_port} 포트가 모두 사용 중입니다. "
        "실행 중인 다른 서버를 종료하거나 --port 옵션으로 다른 포트를 지정해 주세요."
    )


def _modules_available(venv_py: Path, modules: tuple[str, ...] = REQUIRED_MODULES) -> bool:
    probe = f"import {', '.join(modules)}"
    proc = subprocess.run(
        [str(venv_py), "-c", probe],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return proc.returncode == 0


def ensure_venv(venv_dir: Path = VENV_DIR) -> Path:
    venv_py = venv_python_path(venv_dir)
    if venv_py.is_file():
        return venv_py
    print(f"[준비] 가상환경 생성 중: {venv_dir}")
    venv_dir.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=False)
    if proc.returncode != 0 or not venv_py.is_file():
        raise RuntimeError(
            "가상환경(.venv) 생성에 실패했습니다. "
            "Debian/Ubuntu라면 'python3-venv' 패키지를 설치한 뒤 다시 실행해 주세요."
        )
    return venv_py


def ensure_dependencies(venv_py: Path, req_file: Path, *, venv_dir: Path = VENV_DIR,
                        dev: bool = False) -> bool:
    """설치/갱신을 수행했으면 True, 기존 환경을 재사용했으면 False."""
    stamp = stamp_path(venv_dir, dev=dev)
    expected = requirements_hash(req_file, dev=dev)
    if stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == expected:
        return False
    # 기존 개발용 .venv 에 필수 패키지가 이미 있으면 오프라인에서도 재설치를 건너뛴다
    if not dev and not stamp.is_file() and _modules_available(venv_py):
        stamp.write_text(expected, encoding="utf-8")
        return False

    print(f"[준비] 필수 패키지 설치 중 ({req_file.name})...")
    proc = subprocess.run(
        [str(venv_py), "-m", "pip", "install", "--disable-pip-version-check", "-r", str(req_file)],
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "필수 패키지 설치에 실패했습니다. 인터넷 연결과 방화벽(프록시) 설정을 확인한 뒤 다시 실행해 주세요."
        )
    stamp.write_text(expected, encoding="utf-8")
    return True


def wait_for_health(base_url: str, *, timeout_sec: float = 25.0, poll_sec: float = 0.25) -> bool:
    deadline = time.monotonic() + timeout_sec
    health_url = f"{base_url.rstrip('/')}/api/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(poll_sec)
    return False


def _open_browser_when_ready(health_url: str, open_url: str) -> None:
    if wait_for_health(health_url):
        print(f"[실행] 브라우저를 엽니다: {open_url}")
        webbrowser.open(open_url)
    else:
        print(f"[안내] 서버 응답 대기가 길어지고 있습니다. 준비되면 브라우저에서 {open_url} 로 접속해 주세요.")


def should_open_setup(env_file: Path, environ: Mapping[str, str] | None = None, *, force: bool = False) -> bool:
    """최초 실행(키 미설정·LLM_PROVIDER=auto)일 때 /setup 설정 화면으로 안내한다."""
    if force:
        return True
    merged = parse_env_file(env_file)
    if environ is not None:
        for k, v in environ.items():
            if v:
                merged[k] = v
    explicit = merged.get("LLM_PROVIDER", "auto").strip().lower()
    provider, _ = resolve_mode_summary(env_file, environ)
    return provider == "demo" and explicit in ("", "auto")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="iM your mate 로컬 원클릭 실행 스크립트")
    parser.add_argument("--host", default=os.environ.get("HOST", DEFAULT_HOST),
                        help="바인딩 호스트 (기본: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", str(DEFAULT_PORT))),
                        help="시작 포트 (충돌 시 +10 범위에서 자동 탐색)")
    parser.add_argument("--no-browser", action="store_true", help="브라우저 자동 실행 생략")
    parser.add_argument("--setup", action="store_true", help="시작 시 설정 화면(/setup) 열기")
    parser.add_argument("--check-only", action="store_true", help="환경 점검·준비만 수행하고 서버는 띄우지 않음")
    parser.add_argument("--dev", action="store_true", help="requirements-dev.txt 포함 설치")
    args = parser.parse_args(argv)

    print("=" * 56)
    print("  iM your mate · 로컬 프로토타입 실행기")
    print("=" * 56)

    ok, msg = check_python_version()
    if not ok:
        print(f"[오류] {msg}", file=sys.stderr)
        return 1
    print(f"[확인] {msg}")

    if not BACKEND_DIR.is_dir():
        print(f"[오류] backend 폴더를 찾을 수 없습니다: {BACKEND_DIR}", file=sys.stderr)
        return 1

    try:
        created_env = ensure_env_file(ENV_FILE, ENV_EXAMPLE)
        if created_env:
            print("[준비] backend/.env 파일이 없어 기본 설정(.env.example)으로 생성했습니다.")
        else:
            print("[확인] 기존 backend/.env 설정을 그대로 유지합니다.")

        venv_py = ensure_venv(VENV_DIR)
        req_file = REQ_DEV_FILE if args.dev else REQ_FILE
        installed = ensure_dependencies(venv_py, req_file, venv_dir=VENV_DIR, dev=args.dev)
        print("[준비] 패키지 설치/갱신 완료" if installed else "[확인] 기존 가상환경(.venv) 패키지를 재사용합니다.")

        provider, mode_label = resolve_mode_summary(ENV_FILE, os.environ)
        print(f"[모드] {mode_label} (resolved={provider})")

        port = find_available_port(args.host, args.port)
        if port != args.port:
            print(f"[안내] 포트 {args.port} 사용 중 → 대체 포트 {port}로 실행합니다.")
        base_url = f"http://{args.host}:{port}"

        open_setup = should_open_setup(ENV_FILE, os.environ, force=args.setup)
        open_url = f"{base_url}/setup" if open_setup else base_url

        if args.check_only:
            print(f"[완료] 사전 점검 통과 (예정 주소: {open_url})")
            return 0

        print("-" * 56)
        print(f"  접속 주소 : {base_url}")
        print(f"  실행 설정 : {base_url}/setup")
        print(f"  API 문서  : {base_url}/docs")
        print("  종료 방법 : 이 창에서 Ctrl+C 를 누르세요.")
        print("-" * 56)

        if not args.no_browser:
            threading.Thread(target=_open_browser_when_ready, args=(base_url, open_url), daemon=True).start()

        cmd = [
            str(venv_py), "-m", "uvicorn", "app.main:app",
            "--host", args.host, "--port", str(port),
        ]
        return subprocess.run(cmd, cwd=str(BACKEND_DIR), check=False).returncode

    except KeyboardInterrupt:
        print("\n[종료] 서버를 정상적으로 종료했습니다.")
        return 0
    except Exception as exc:
        print(f"\n[실행 실패] {exc}", file=sys.stderr)
        print("해결 팁: ZIP 파일이 완전히 압축 해제되었는지, 한글/공백 경로에 읽기·쓰기 권한이 있는지 확인해 주세요.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
