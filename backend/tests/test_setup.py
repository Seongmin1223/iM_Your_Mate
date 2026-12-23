"""로컬 전용 설정 화면(/setup) 및 API 키 보호 테스트."""
from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.session import MemorySessionStore
from app.setup import install_setup_routes, mask_key, probe_provider, save_env_updates


def _make_isolated_client(tmp_path, settings: Settings | None = None, transport=None):
    from fastapi import FastAPI
    from app.characters.registry import load_registry
    from app.main import FRONTEND_DIR, build_generator
    from app.orchestration.orchestrator import Orchestrator

    st = settings or Settings(llm_provider="auto", session_backend="memory")
    store = MemorySessionStore()
    gen = DemoGenerator()
    orch = Orchestrator(st, load_registry(), gen, fallback=None)
    env_file = tmp_path / ".env"
    app = FastAPI()
    pclient = httpx.AsyncClient(transport=transport) if transport else None
    install_setup_routes(
        app, orchestrator=orch, store=store, build_generator=build_generator,
        frontend_dir=FRONTEND_DIR, env_file=env_file, probe_client=pclient,
    )
    return TestClient(app), orch, store, env_file


def test_mask_key_hides_prefix_and_short_keys():
    assert mask_key("") == ""
    assert mask_key("short") == "****"
    assert mask_key("AIzaSyEXAMPLE_KEY_1234") == "****1234"


def test_save_env_updates_preserves_comments_and_other_keys(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\nLLM_PROVIDER=auto\nCUSTOM_FLAG=keep\n", encoding="utf-8")

    save_env_updates(env_file, {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "AIzaNEW\nINJECT=1"})
    text = env_file.read_text(encoding="utf-8")
    assert "# comment" in text
    assert "CUSTOM_FLAG=keep" in text
    assert "LLM_PROVIDER=gemini" in text
    assert "\nINJECT=1" not in text  # 개행 인젝션 차단


def test_setup_blocks_forwarded_proxy_requests(tmp_path):
    client, *_ = _make_isolated_client(tmp_path)
    r1 = client.get("/api/setup/status", headers={"X-Forwarded-For": "203.0.113.9"})
    assert r1.status_code == 403
    r2 = client.get("/setup", headers={"Host": "demo.ngrok-free.app"})
    assert r2.status_code == 403


def test_setup_apply_memory_only_vs_persist_and_reset(tmp_path):
    secret = "AIzaSyFAKE_SECRET_KEY_9876"
    client, orch, store, env_file = _make_isolated_client(tmp_path)
    sess = store.create("dandi")
    assert store.get(sess.id) is not None

    # 기본(persist=false): 메모리에서만 전환되고 .env 파일은 생성되지 않음
    r = client.post("/api/setup/apply", json={
        "provider": "gemini", "api_key": secret, "persist": False,
    })
    assert r.status_code == 200
    body = r.json()
    assert body["active_provider"] == "gemini"
    assert body["persisted"] is False
    assert secret not in str(body)
    assert body["providers"]["gemini"]["masked_key"] == "****9876"
    assert not env_file.exists()
    assert orch.generator.is_live is True

    # persist=true: .env 저장
    r2 = client.post("/api/setup/apply", json={
        "provider": "gemini", "api_key": "", "use_saved": True, "persist": True,
    })
    assert r2.status_code == 200 and r2.json()["persisted"] is True
    assert env_file.exists() and secret in env_file.read_text(encoding="utf-8")

    # reset: 키 제거 + demo 전환 + 세션 초기화
    r3 = client.post("/api/setup/reset", json={"clear_sessions": True})
    assert r3.status_code == 200
    assert r3.json()["active_provider"] == "demo"
    assert r3.json()["cleared_sessions"] is True
    assert store.get(sess.id) is None
    assert secret not in env_file.read_text(encoding="utf-8")
    assert orch.generator.is_live is False


def test_setup_test_classifies_auth_and_rate_limit_without_leaking_key(tmp_path):
    secret = "AIzaSyBAD_KEY_5555"

    def handler(request: httpx.Request) -> httpx.Response:
        if "401" in str(request.headers.get("x-goog-api-key", "")):
            return httpx.Response(401, text=f"unauthorized {secret}")
        return httpx.Response(429, text="quota exceeded")

    transport = httpx.MockTransport(handler)
    client, *_ = _make_isolated_client(tmp_path, transport=transport)

    r_auth = client.post("/api/setup/test", json={"provider": "gemini", "api_key": secret + "401"})
    assert r_auth.status_code == 200
    d_auth = r_auth.json()
    assert not d_auth["ok"] and d_auth["error_type"] == "auth"
    assert secret not in d_auth["message"]

    r_lim = client.post("/api/setup/test", json={"provider": "gemini", "api_key": secret})
    assert r_lim.status_code == 200
    assert r_lim.json()["error_type"] == "rate_limit"


def test_setup_page_served_via_main_app():
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    res = client.get("/setup")
    assert res.status_code == 200 and "iM your mate" in res.text
    st = client.get("/api/setup/status")
    assert st.status_code == 200 and st.json()["active_provider"] == "demo"
    # SSRF 방지: 비로컬 http:// Base URL 거부
    bad = client.post("/api/setup/test", json={
        "provider": "solar", "api_key": "k", "base_url": "http://169.254.169.254/latest",
    })
    assert bad.status_code == 400


@pytest.mark.anyio
async def test_probe_provider_demo_and_missing_key():
    ok = await probe_provider("demo", "", model="offline-mock")
    assert ok["ok"] is True
    miss = await probe_provider("gemini", "", model="gemini-4-hydrogen")
    assert miss["ok"] is False and miss["error_type"] == "missing_key"
