"""로컬 전용 최초 실행 설정 화면(/setup) 및 API 키 안전 관리 라우트.

보안 원칙:
- loopback(127.0.0.1 / ::1 / localhost) 직접 접속만 허용하며, 리버스 프록시(ngrok 등)
  헤더(X-Forwarded-For / X-Forwarded-Host)가 붙은 요청은 모두 403 으로 차단한다.
- API 키 원문은 응답 본문·로그·브라우저 저장소에 절대 노출하지 않는다(끝 4자리만 마스킹).
- 사용자가 persist=true 를 명시적으로 선택한 경우에만 backend/.env 에 원자적으로 저장한다.
"""
from __future__ import annotations

import logging
import os
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .config import DEFAULT_BAZE_MODELS, Settings
from .llm.base import TurnGenerator
from .llm.demo import DemoGenerator
from .llm.gemini import API_URL as GEMINI_API_URL
from .llm.gemini import is_gemini4
from .orchestration.orchestrator import Orchestrator
from .session import SessionStore

log = logging.getLogger("app.setup")

SetupProvider = Literal["demo", "gemini", "solar", "baze"]
DEFAULT_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

_LOOPBACK_CLIENTS = {"127.0.0.1", "::1", "localhost", "testclient"}
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testserver"}
_SENSITIVE_ENV_KEYS = ("BAZE_API_KEY", "UPSTAGE_API_KEY", "SOLAR_API_KEY", "GEMINI_API_KEY")

PROVIDER_CATALOG: dict[str, dict[str, str]] = {
    "demo": {
        "label": "API 키 없이 데모 체험",
        "key_env": "",
        "default_model": "offline-mock",
        "default_base_url": "",
        "hint": "오프라인 목업 응답으로 모든 주요 화면과 대표 시나리오를 체험합니다.",
    },
    "gemini": {
        "label": "Google Gemini",
        "key_env": "GEMINI_API_KEY",
        "default_model": "gemini-4-hydrogen",
        "default_base_url": "",
        "hint": "Gemini API 키 1개만으로 바로 실시간 LLM 상담을 실행합니다.",
    },
    "solar": {
        "label": "Upstage Solar",
        "key_env": "UPSTAGE_API_KEY",
        "default_model": "solar-pro-4",
        "default_base_url": "https://api.upstage.ai/v1",
        "hint": "Upstage Solar API 키 1개로 한국어 특화 Structured Outputs 상담을 실행합니다.",
    },
    "baze": {
        "label": "BAZE Gateway",
        "key_env": "BAZE_API_KEY",
        "default_model": DEFAULT_BAZE_MODELS[0],
        "default_base_url": "https://api.baze.co/v1/gateway",
        "hint": "BAZE API 키 1개로 6종 모델 우선순위 자동 폴백 체인을 사용합니다.",
    },
}


class SetupTestRequest(BaseModel):
    provider: SetupProvider
    api_key: str = Field(default="", max_length=512)
    use_saved: bool = True
    model: str = Field(default="", max_length=120)
    base_url: str = Field(default="", max_length=300)
    timeout_sec: float = Field(default=12.0, ge=2.0, le=60.0)


class SetupApplyRequest(BaseModel):
    provider: SetupProvider
    api_key: str = Field(default="", max_length=512)
    use_saved: bool = True
    model: str = Field(default="", max_length=120)
    base_url: str = Field(default="", max_length=300)
    timeout_sec: float = Field(default=25.0, ge=5.0, le=120.0)
    persist: bool = False


class SetupResetRequest(BaseModel):
    clear_sessions: bool = False


def mask_key(key: str) -> str:
    """저장된 키의 앞부분·길이를 드러내지 않고 끝 4자리만 마스킹한다."""
    clean = (key or "").strip()
    if not clean:
        return ""
    if len(clean) <= 6:
        return "****"
    return f"****{clean[-4:]}"


def _sanitize_detail(text: str, secret: str) -> str:
    out = (text or "").replace("\r", " ").replace("\n", " ").strip()[:180]
    if secret:
        out = out.replace(secret, "***")
    return out


def _host_without_port(host_header: str) -> str:
    raw = (host_header or "").strip().lower()
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end != -1 else raw
    return raw.split(":", 1)[0]


def is_local_request(request: Request) -> bool:
    """직접 loopback 접속만 True. ngrok 등 프록시 경유 요청은 차단한다."""
    if request.headers.get("x-forwarded-for") or request.headers.get("x-forwarded-host"):
        return False
    host = _host_without_port(request.headers.get("host", ""))
    if host and host not in _LOOPBACK_HOSTS:
        return False
    client_host = (request.client.host if request.client else "").lower()
    return client_host in _LOOPBACK_CLIENTS


def require_local_request(request: Request) -> None:
    if not is_local_request(request):
        raise HTTPException(
            status_code=403,
            detail="보안을 위해 로컬 환경(127.0.0.1) 직접 접속에서만 설정을 열거나 변경할 수 있습니다.",
        )


def _validate_base_url(url: str) -> str:
    clean = (url or "").strip().rstrip("/")
    parsed = urlparse(clean)
    if parsed.scheme == "https" and parsed.netloc:
        return clean
    if parsed.scheme == "http" and (parsed.hostname in {"127.0.0.1", "localhost", "::1"}):
        return clean
    raise HTTPException(status_code=400, detail="Base URL은 https:// 또는 로컬 http:// 주소만 허용됩니다.")


def _clean_env_value(value: str) -> str:
    # 개행·제어문자 제거로 .env 인젝션 방지
    return value.replace("\r", "").replace("\n", "").strip()


def save_env_updates(env_file: Path, updates: dict[str, str]) -> None:
    """기존 .env 주석과 다른 설정은 보존하고 지정 키만 원자적으로 갱신한다."""
    env_file.parent.mkdir(parents=True, exist_ok=True)
    lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.is_file() else []
    cleaned = {k: _clean_env_value(v) for k, v in updates.items()}
    remaining = dict(cleaned)
    out: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                out.append(f"{key}={remaining.pop(key)}")
                continue
        out.append(line)

    if remaining:
        if out and out[-1].strip():
            out.append("")
        for key, val in remaining.items():
            out.append(f"{key}={val}")

    content = "\n".join(out) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".env.tmp.", dir=str(env_file.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp_name, env_file)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _saved_key_for(settings: Settings, provider: SetupProvider) -> str:
    if provider == "gemini":
        return settings.gemini_api_key
    if provider == "solar":
        return settings.upstage_api_key
    if provider == "baze":
        return settings.baze_api_key
    return ""


def _resolve_model(settings: Settings, provider: SetupProvider, model: str) -> str:
    m = (model or "").strip()
    if m:
        return m
    if provider == "gemini":
        return settings.gemini_model
    if provider == "solar":
        return settings.solar_model
    if provider == "baze":
        return settings.baze_models[0] if settings.baze_models else DEFAULT_BAZE_MODELS[0]
    return "offline-mock"


def _resolve_base_url(settings: Settings, provider: SetupProvider, base_url: str) -> str:
    b = (base_url or "").strip().rstrip("/")
    if b:
        return _validate_base_url(b)
    if provider == "solar":
        return settings.solar_base_url.rstrip("/")
    if provider == "baze":
        return settings.baze_base_url.rstrip("/")
    return ""


def _classify_http_error(status: int, body: str, secret: str) -> tuple[str, str]:
    low = (body or "").lower()
    if status in (401, 403) or "api_key_invalid" in low or "invalid api key" in low:
        return "auth", "API 키 인증에 실패했습니다. 키를 정확히 붙여넣었는지, 만료/권한 제한이 없는지 확인해 주세요."
    if status == 429:
        return "rate_limit", "요청 한도(Rate Limit/크레딧)에 걸렸습니다. 잠시 후 다시 시도하거나 API 계정 한도를 확인해 주세요."
    if status == 404:
        return "model_not_found", "선택한 모델 또는 Base URL을 찾을 수 없습니다. 고급 설정의 모델명·주소를 확인해 주세요."
    detail = _sanitize_detail(body, secret)
    return "http_error", f"API 서버가 오류를 반환했습니다 (HTTP {status}). {detail}".strip()


async def probe_provider(
    provider: SetupProvider,
    api_key: str,
    *,
    model: str,
    base_url: str = "",
    timeout_sec: float = 12.0,
    client: httpx.AsyncClient | None = None,
) -> dict:
    """실제 제공사 엔드포인트에 최소 핑을 보내 인증·네트워크·모델 상태를 분류한다."""
    if provider == "demo":
        return {
            "ok": True,
            "provider": "demo",
            "model": "offline-mock",
            "latency_ms": 0,
            "error_type": "",
            "message": "API 키 없이 오프라인 데모 모드로 바로 체험할 수 있습니다.",
        }

    key = (api_key or "").strip()
    if not key:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": 0,
            "error_type": "missing_key",
            "message": "API 키를 입력해 주세요.",
        }

    started = time.perf_counter()
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=timeout_sec, follow_redirects=True)
    try:
        if provider == "gemini":
            payload: dict = {
                "contents": [{"role": "user", "parts": [{"text": "ping"}]}],
                "generationConfig": {"maxOutputTokens": 64 if is_gemini4(model) else 8},
            }
            if is_gemini4(model):
                payload["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "low"}
            resp = await http.post(
                GEMINI_API_URL.format(model=model),
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json=payload,
            )
        elif provider == "solar":
            resp = await http.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 16,
                },
            )
        else:  # baze
            resp = await http.post(
                f"{base_url.rstrip('/')}/chat/completions/",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 64,
                },
            )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        if resp.status_code == 200:
            return {
                "ok": True,
                "provider": provider,
                "model": model,
                "latency_ms": elapsed_ms,
                "error_type": "",
                "message": f"연결 확인 완료 ({PROVIDER_CATALOG[provider]['label']} · {model}, {elapsed_ms}ms)",
            }
        err_type, msg = _classify_http_error(resp.status_code, resp.text, key)
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": elapsed_ms,
            "error_type": err_type,
            "message": msg,
        }
    except httpx.TimeoutException:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error_type": "timeout",
            "message": "응답 시간이 초과되었습니다. 네트워크 상태 또는 고급 설정의 타임아웃을 확인해 주세요.",
        }
    except (httpx.ConnectError, httpx.NetworkError, OSError):
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error_type": "network",
            "message": "네트워크 연결에 실패했습니다. 인터넷 연결과 방화벽·프록시 설정을 확인해 주세요.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error_type": "unknown",
            "message": f"연결 확인 중 오류가 발생했습니다: {_sanitize_detail(str(exc), key)}",
        }
    finally:
        if owns_client:
            await http.aclose()


def _build_updated_settings(base: Settings, req: SetupApplyRequest, active_key: str,
                            model: str, base_url: str) -> tuple[Settings, dict[str, str]]:
    updates: dict[str, str] = {"LLM_PROVIDER": req.provider}
    if req.provider == "demo":
        new_settings = replace(base, llm_provider="demo")
    elif req.provider == "gemini":
        new_settings = replace(
            base,
            llm_provider="gemini",
            gemini_api_key=active_key,
            gemini_model=model,
            classify_model=model,
            llm_timeout_sec=req.timeout_sec,
        )
        updates.update({
            "GEMINI_API_KEY": active_key,
            "GEMINI_MODEL": model,
            "CLASSIFY_MODEL": model,
            "LLM_TIMEOUT_SEC": str(req.timeout_sec),
        })
    elif req.provider == "solar":
        new_settings = replace(
            base,
            llm_provider="solar",
            upstage_api_key=active_key,
            solar_model=model,
            solar_base_url=base_url,
            llm_timeout_sec=req.timeout_sec,
        )
        updates.update({
            "UPSTAGE_API_KEY": active_key,
            "SOLAR_MODEL": model,
            "SOLAR_BASE_URL": base_url,
            "LLM_TIMEOUT_SEC": str(req.timeout_sec),
        })
    else:  # baze
        models_chain = (model, *(m for m in base.baze_models if m != model))
        new_settings = replace(
            base,
            llm_provider="baze",
            baze_api_key=active_key,
            baze_base_url=base_url,
            baze_models=models_chain,
            baze_light_models=models_chain,
            baze_classify_models=models_chain,
            llm_timeout_sec=req.timeout_sec,
        )
        csv_models = ",".join(models_chain)
        updates.update({
            "BAZE_API_KEY": active_key,
            "BAZE_BASE_URL": base_url,
            "BAZE_MODELS": csv_models,
            "BAZE_LIGHT_MODELS": csv_models,
            "LLM_TIMEOUT_SEC": str(req.timeout_sec),
        })
    return new_settings, updates


def status_payload(settings: Settings, generator: TurnGenerator, env_file: Path) -> dict:
    providers = {}
    for pid, meta in PROVIDER_CATALOG.items():
        saved = _saved_key_for(settings, pid)  # type: ignore[arg-type]
        providers[pid] = {
            **meta,
            "configured": pid == "demo" or bool(saved),
            "masked_key": mask_key(saved),
            "current_model": _resolve_model(settings, pid, ""),  # type: ignore[arg-type]
            "current_base_url": _resolve_base_url(settings, pid, "") if pid in ("solar", "baze") else "",
        }
    return {
        "active_provider": settings.resolved_provider,
        "configured_provider": settings.llm_provider,
        "engine": generator.mode,
        "is_live": bool(generator.is_live),
        "timeout_sec": settings.llm_timeout_sec,
        "has_env_file": env_file.is_file(),
        "providers": providers,
    }


def install_setup_routes(
    app: FastAPI,
    *,
    orchestrator: Orchestrator,
    store: SessionStore,
    build_generator: Callable[[Settings], TurnGenerator],
    frontend_dir: Path,
    env_file: Path = DEFAULT_ENV_FILE,
    probe_client: httpx.AsyncClient | None = None,
) -> None:
    setup_html = frontend_dir / "setup.html"

    @app.get("/setup", include_in_schema=False)
    async def setup_page(request: Request):
        require_local_request(request)
        if not setup_html.is_file():
            return JSONResponse({"detail": "setup.html 파일을 찾을 수 없습니다."}, status_code=404)
        return FileResponse(setup_html, headers={"Cache-Control": "no-store"})

    @app.get("/api/setup/status")
    async def setup_status(request: Request) -> dict:
        require_local_request(request)
        return status_payload(orchestrator.settings, orchestrator.generator, env_file)

    @app.post("/api/setup/test")
    async def setup_test(request: Request, req: SetupTestRequest) -> dict:
        require_local_request(request)
        cur = orchestrator.settings
        key = req.api_key.strip() or (_saved_key_for(cur, req.provider) if req.use_saved else "")
        model = _resolve_model(cur, req.provider, req.model)
        base_url = _resolve_base_url(cur, req.provider, req.base_url) if req.provider in ("solar", "baze") else ""
        return await probe_provider(
            req.provider, key, model=model, base_url=base_url,
            timeout_sec=req.timeout_sec, client=probe_client,
        )

    @app.post("/api/setup/apply")
    async def setup_apply(request: Request, req: SetupApplyRequest) -> dict:
        require_local_request(request)
        cur = orchestrator.settings
        key = req.api_key.strip() or (_saved_key_for(cur, req.provider) if req.use_saved else "")
        if req.provider != "demo" and not key:
            raise HTTPException(status_code=400, detail="선택한 제공사의 API 키를 입력해 주세요.")

        model = _resolve_model(cur, req.provider, req.model)
        base_url = _resolve_base_url(cur, req.provider, req.base_url) if req.provider in ("solar", "baze") else ""
        new_settings, updates = _build_updated_settings(cur, req, key, model, base_url)
        new_gen = build_generator(new_settings)

        orchestrator.settings = new_settings
        orchestrator.generator = new_gen
        orchestrator.fallback = DemoGenerator() if new_gen.is_live else None

        if req.persist:
            save_env_updates(env_file, updates)
            log.info("setup saved to .env (provider=%s, persist=true)", req.provider)
        else:
            log.info("setup applied in memory only (provider=%s, persist=false)", req.provider)

        return {
            "ok": True,
            "persisted": req.persist,
            **status_payload(new_settings, new_gen, env_file),
        }

    @app.post("/api/setup/reset")
    async def setup_reset(request: Request, req: SetupResetRequest) -> dict:
        require_local_request(request)
        cur = orchestrator.settings
        cleared_settings = replace(
            cur,
            llm_provider="demo",
            baze_api_key="",
            upstage_api_key="",
            gemini_api_key="",
        )
        new_gen = DemoGenerator()
        orchestrator.settings = cleared_settings
        orchestrator.generator = new_gen
        orchestrator.fallback = None

        if env_file.is_file():
            updates = {k: "" for k in _SENSITIVE_ENV_KEYS}
            updates["LLM_PROVIDER"] = "auto"
            save_env_updates(env_file, updates)

        cleared_sessions = False
        if req.clear_sessions and hasattr(store, "clear_all"):
            store.clear_all()  # type: ignore[attr-defined]
            cleared_sessions = True

        log.info("setup reset completed (clear_sessions=%s)", cleared_sessions)
        return {
            "ok": True,
            "cleared_sessions": cleared_sessions,
            **status_payload(cleared_settings, new_gen, env_file),
        }
