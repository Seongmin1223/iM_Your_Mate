"""LLM 연결 점검 (BAZE Gateway / Upstage Solar / Gemini). backend 폴더에서: python -m app.check_llm

키 값은 출력하지 않는다. 서버가 실제로 하는 호출을 그대로 해보고, 결과·오류·걸린 시간을 보여준다.
"""
from __future__ import annotations

import asyncio
import time

from .characters.registry import load_registry
from .config import Settings
from .llm.base import TurnContext
from .main import build_generator
from .schemas import Domain, RouteDecision
from .session import Message


async def timed(label: str, coro) -> None:
    started = time.perf_counter()
    try:
        result = await coro
        print(f"{label}: 성공 {time.perf_counter() - started:.1f}초 → {result}")
    except Exception as e:  # noqa: BLE001
        print(f"{label}: 실패 {time.perf_counter() - started:.1f}초 → {type(e).__name__}: {str(e)[:400]}")


async def main() -> None:
    s = Settings.from_env()
    provider = s.resolved_provider
    if provider == "baze":
        key = s.baze_api_key
        model = f"Tier1({' → '.join(s.baze_light_models)}) / Tier2({' → '.join(s.baze_models)})"
        cls_model = " → ".join(s.baze_classify_models)
    elif provider == "solar":
        key, model, cls_model = s.upstage_api_key, s.solar_model, s.solar_classify_model
    else:
        key, model, cls_model = s.gemini_api_key, s.gemini_model, s.classify_model
    print(f"키: {'설정됨 (' + str(len(key)) + '자)' if key else '비어 있음 → 목업 모드'}")
    print(f"엔진: {provider} / 답변: {model} / 분류: {cls_model} / 시간 한도: {s.llm_timeout_sec}초")
    if provider == "demo":
        return
    gen = build_generator(s)
    if provider == "baze":
        await timed("0) BAZE 허용 모델 목록", gen.list_available_models())  # type: ignore[attr-defined]
    reg = load_registry()
    names = {c.id: c.name for c in reg.all()}
    smalltalk = RouteDecision(domain=Domain.SMALLTALK, confidence=1.0)

    await timed("1) 분류", gen.classify("안녕~"))

    async def reply(history):
        ctx = TurnContext(character=reg["dandi"], user_text="안녕~", history=history, route=smalltalk, names=names)
        return (await gen.generate_turn(ctx)).reply_bubbles

    await timed("2) 답변 (대화 기록 없음)", reply([]))

    # 서버처럼 최근 10턴이 쌓인 상황
    history = []
    for i in range(10):
        history.append(Message(role="user", text=f"오늘 있었던 일 {i}번째 얘기야"))
        history.append(Message(role="mate", text="응응 그랬구나! 더 얘기해줘!", character="dandi"))
    await timed("3) 답변 (최근 10턴 포함)", reply(history))


if __name__ == "__main__":
    asyncio.run(main())
