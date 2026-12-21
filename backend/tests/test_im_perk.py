"""iM 주거래 우대(에너지 2배)는 설정으로 켰을 때만 동작한다."""
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0, session_backend="memory")


def test_perk_doubles_energy_only_when_enabled():
    c = TestClient(create_app(Settings(**FAST, im_perk_enabled=True), generator=DemoGenerator(), serve_frontend=False))
    sid = c.post("/api/chat", json={"daily_mate": "woody", "message": "안녕"}).json()["session_id"]
    perked = c.post(f"/api/sessions/{sid}/perk/toggle").json()
    assert perked["im_perk_active"] is True and perked["quota_limit"] == 1600
