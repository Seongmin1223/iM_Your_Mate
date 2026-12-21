"""외부 공유용 접속 코드: 코드를 넣은 브라우저만 화면·API 를 쓴다."""
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app

FAST = dict(llm_provider="demo", typing_min_ms=0, typing_ms_per_char=0, typing_max_ms=0, session_backend="memory")


def _client(code: str = "") -> TestClient:
    return TestClient(create_app(Settings(**FAST, access_code=code), generator=DemoGenerator(), serve_frontend=True))


def test_no_code_means_open_but_noindex():
    c = _client()
    r = c.get("/api/characters")
    assert r.status_code == 200 and "noindex" in r.headers["x-robots-tag"]
    assert "Disallow: /" in c.get("/robots.txt").text


def test_code_locks_screen_and_api_until_entered():
    c = _client("mate2026")
    assert c.get("/api/health").status_code == 200                       # 상태 확인은 항상 열림
    page = c.get("/")
    assert page.status_code == 401 and "접속 코드" in page.text and "실제 iM뱅크 서비스가 아닙니다" in page.text
    assert c.post("/api/chat", json={"message": "안녕"}).status_code == 401

    wrong = c.post("/access", data={"code": "nope", "next": "/"}, follow_redirects=False)
    assert wrong.status_code == 401 and "맞지 않아요" in wrong.text

    ok = c.post("/access", data={"code": "mate2026", "next": "/"}, follow_redirects=False)
    assert ok.status_code == 303 and "mate_access" in ok.headers["set-cookie"]
    assert c.post("/api/chat", json={"message": "안녕", "daily_mate": "dandi"}).status_code == 200
    assert c.get("/").status_code == 200


def test_next_cannot_redirect_off_site():
    c = _client("mate2026")
    r = c.post("/access", data={"code": "mate2026", "next": "//evil.example"}, follow_redirects=False)
    assert r.headers["location"] == "/"


def test_icons_and_manifest_open_but_assets_locked():
    c = _client("mate2026")
    assert c.get("/favicon.ico").status_code == 200
    assert c.get("/manifest.webmanifest").status_code == 200
    assert c.get("/assets/icons/icon-192.png").status_code == 200
    assert c.get("/assets/avatars/woody.jpg").status_code == 401      # 그 밖의 화면 자원은 잠김
    assert c.get("/assets/icons/../avatars/woody.jpg").status_code in (401, 404)
