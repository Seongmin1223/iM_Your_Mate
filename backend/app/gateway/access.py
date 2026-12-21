"""외부 공유용 접속 코드 (ngrok·배포 시연용).

ACCESS_CODE 가 비어 있으면 아무것도 하지 않는다 (로컬 개발 그대로).
값이 있으면 코드를 입력한 브라우저만 화면과 API 를 쓸 수 있다.
- 화면 요청 → 접속 코드 입력 페이지
- API 요청  → 401
- /api/health, /robots.txt, 앱 아이콘·manifest 는 항상 열어 둔다 (내용 없는 정적 파일)
모든 응답에 검색엔진 수집 차단 헤더를 붙인다.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

COOKIE = "mate_access"
OPEN_PATHS = {"/api/health", "/robots.txt", "/access", "/favicon.ico", "/manifest.webmanifest"}
OPEN_PREFIXES = ("/assets/icons/",)
NOINDEX = "noindex, nofollow, noarchive"

LOGIN_PAGE = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>iM your mate · 시연용 프로토타입</title>
<link rel="icon" href="/favicon.ico"><meta name="theme-color" content="#00a497">
<style>
  body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#f2f4f6;
       font-family:-apple-system,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;color:#191f28}}
  .box{{width:min(340px,88vw);background:#fff;border-radius:20px;padding:28px 24px;box-shadow:0 8px 30px rgba(0,0,0,.08)}}
  h1{{font-size:20px;margin:0 0 6px}} p{{font-size:13.5px;color:#4e5968;line-height:1.55;margin:0 0 18px}}
  .warn{{background:#fff4e5;color:#8a5300;border-radius:12px;padding:10px 12px;font-size:12.5px;margin-bottom:18px}}
  input{{width:100%;box-sizing:border-box;font-size:16px;padding:12px 14px;border:1.5px solid #d1d6db;border-radius:12px}}
  button{{margin-top:12px;width:100%;padding:13px;border:0;border-radius:12px;background:#00a597;color:#fff;font-size:15px;font-weight:700}}
  .err{{color:#d1495b;font-size:13px;margin-top:10px}}
</style></head><body>
<form class="box" method="post" action="/access">
  <h1>iM your mate</h1>
  <p>팀 iM your mate의 AI 금융 메이트 시연용 프로토타입입니다.</p>
  <div class="warn">실제 iM뱅크 서비스가 아닙니다. 계좌·금액은 모두 가짜 데이터이며, 실제 개인정보나 비밀번호를 입력하지 마세요.</div>
  <input name="code" type="password" placeholder="접속 코드" autocomplete="off" autofocus required>
  <input name="next" type="hidden" value="{next}">
  <button type="submit">입장하기</button>
  {error}
</form></body></html>"""


def _token(code: str) -> str:
    return hmac.new(code.encode(), b"iM-your-mate-access", hashlib.sha256).hexdigest()


def install_access_gate(app: FastAPI, access_code: str) -> None:
    @app.middleware("http")
    async def gate(request: Request, call_next):
        path = request.url.path
        if access_code and path not in OPEN_PATHS and not path.startswith(OPEN_PREFIXES):
            ok = hmac.compare_digest(request.cookies.get(COOKIE, ""), _token(access_code))
            if not ok:
                if path.startswith("/api/"):
                    response = JSONResponse({"detail": "접속 코드가 필요합니다"}, status_code=401)
                else:
                    response = HTMLResponse(LOGIN_PAGE.format(next=path, error=""), status_code=401)
                response.headers["X-Robots-Tag"] = NOINDEX
                return response
        response = await call_next(request)
        response.headers["X-Robots-Tag"] = NOINDEX
        return response

    @app.get("/robots.txt", include_in_schema=False)
    async def robots() -> PlainTextResponse:
        return PlainTextResponse("User-agent: *\nDisallow: /\n")

    @app.post("/access", include_in_schema=False)
    async def enter(request: Request):
        form = parse_qs((await request.body()).decode())
        code = (form.get("code") or [""])[0]
        nxt = (form.get("next") or ["/"])[0]
        if not nxt.startswith("/") or nxt.startswith("//"):
            nxt = "/"
        if not access_code:
            return RedirectResponse(nxt, status_code=303)
        if not hmac.compare_digest(code, access_code):
            await asyncio.sleep(0.6)   # 무차별 대입을 늦춘다
            return HTMLResponse(LOGIN_PAGE.format(next=nxt, error='<div class="err">접속 코드가 맞지 않아요.</div>'),
                                status_code=401)
        response = RedirectResponse(nxt, status_code=303)
        secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie(COOKIE, _token(access_code), max_age=60 * 60 * 24 * 14, httponly=True,
                            samesite="lax", secure=secure)
        return response
