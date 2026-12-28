"""FastAPI 진입점. 실행: uvicorn app.main:app --reload (backend 폴더에서)

- POST /api/chat         : 한 번에 응답 (테스트·서버 간 호출용)
- POST /api/chat/stream  : SSE 로 typing → bridge → typing → turn 순서 전달 (앱 화면용)
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import Body, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from .characters.registry import CharacterRegistry, chemi_stage_for, effective_memory_limit, load_registry
from .config import Settings
from .gateway.access import install_access_gate
from .gateway.quota import (
    PREFILL_CONFIRM_LABEL, PREFILL_CONFIRM_TOKENS, can_chat, quota_left, quota_limit, today_kst,
)
from .journeys import (
    JOURNEYS_BY_ID,
    serialize_journeys,
    track_journey_from_prefill_confirm,
    track_journey_from_prefill_draft,
    track_journey_from_subscription,
)
from .llm.base import TurnGenerator
from .llm.demo import DemoGenerator
from .memory.notes import remove_memory_note, upsert_memory_note
from .orchestration.orchestrator import Orchestrator, TurnResult
from .prefill.engine import build_prefill
from .schemas import Domain, MemoryNote, MemoryNoteDraft, PrefillPayload, RouteDecision, ToolName
from .schemas import (
    CharacterPublic, ChatRequest, ChatResponse, Notification, SessionMessage, SessionView, Subscription,
    TriggerEvent,
)
from .session import MemorySessionStore, SessionState, SessionStore, SqliteSessionStore
from .setup import install_setup_routes
from .simulator import install_simulator_routes
from .shop import ITEMS_BY_ID, SHOP_ITEMS, is_free_unlocked, total_leaves

# 콘솔에서 LLM 호출 시간·실패 이유를 볼 수 있게 app 로거 출력
_app_log = logging.getLogger("app")
if not _app_log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(levelname)s:     [%(name)s] %(message)s"))
    _app_log.addHandler(_h)
    _app_log.setLevel(logging.INFO)

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
QUOTA_MESSAGE = "오늘 메이트가 열심히 일해서 잠깐 쉬고 있어요. 내일 다시 충전되며, 혜택 탭에서 iM 주거래 우대나 커피 선물로 바로 회복할 수 있어요."


def build_generator(settings: Settings) -> TurnGenerator:
    if settings.resolved_provider == "baze":
        from .llm.baze import BazeGenerator
        return BazeGenerator(
            settings.baze_api_key,
            settings.baze_models,
            settings.llm_timeout_sec,
            base_url=settings.baze_base_url,
            light_models=settings.baze_light_models,
            classify_models=settings.baze_classify_models,
            reasoning_effort=settings.baze_reasoning_effort,
        )
    if settings.resolved_provider == "solar":
        from .llm.solar import SolarGenerator
        return SolarGenerator(
            settings.upstage_api_key,
            settings.solar_model,
            settings.llm_timeout_sec,
            base_url=settings.solar_base_url,
            classify_model=settings.solar_classify_model,
            reasoning_effort=settings.solar_reasoning_effort,
        )
    if settings.resolved_provider == "gemini":
        from .llm.gemini import GeminiGenerator
        return GeminiGenerator(settings.gemini_api_key, settings.gemini_model, settings.llm_timeout_sec,
                               classify_model=settings.classify_model)
    return DemoGenerator()


def build_store(settings: Settings) -> SessionStore:
    if settings.session_backend == "memory":
        return MemorySessionStore()
    return SqliteSessionStore(settings.session_db_path, ttl_days=settings.session_ttl_days)


def typing_ms(text: str, settings: Settings) -> int:
    """'입력 중' 표시를 최소 몇 ms 보여줄지. 실제 LLM 이 더 오래 걸리면 그만큼 자연히 길어진다."""
    return max(settings.typing_min_ms, min(settings.typing_max_ms, len(text) * settings.typing_ms_per_char))


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def create_app(settings: Settings | None = None, generator: TurnGenerator | None = None,
               registry: CharacterRegistry | None = None, serve_frontend: bool = True,
               store: SessionStore | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    registry = registry or load_registry()
    generator = generator or build_generator(settings)
    fallback = DemoGenerator() if generator.is_live else None
    orchestrator = Orchestrator(settings, registry, generator, fallback=fallback)
    store = store or build_store(settings)

    app = FastAPI(title="iM your mate API", version="0.2.0")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                       allow_methods=["*"], allow_headers=["*"])
    install_access_gate(app, settings.access_code)

    def view(state: SessionState) -> SessionView:
        cur = orchestrator.settings
        return SessionView(session_id=state.id, mode=state.mode,
                           daily_mate=state.daily_mate,  # type: ignore[arg-type]
                           active_character=state.active_character,  # type: ignore[arg-type]
                           return_stack=list(state.return_stack), checklist=state.checklist,
                           completed_checklist=list(state.completed_checklist),
                           journeys=serialize_journeys(state.journeys, state.prefill_drafts),
                           memory_notes=list(state.memory_notes),
                           memory_limit=effective_memory_limit(cur.memory_max_notes, state.chemi),
                           chemi=state.chemi,
                           quota_left=quota_left(state, cur),
                           quota_limit=quota_limit(state, cur))

    def to_response(state: SessionState, r: TurnResult) -> ChatResponse:
        cur = orchestrator.settings
        _, _, stage_label = chemi_stage_for(state.chemi.get(r.active, 0))
        return ChatResponse(
            session_id=state.id, mode=r.mode,  # type: ignore[arg-type]
            active_character=r.active,  # type: ignore[arg-type]
            daily_mate=state.daily_mate,  # type: ignore[arg-type]
            handoff=r.handoff, turn=r.turn, offer=r.offer,
            return_to=r.return_to,  # type: ignore[arg-type]
            route=r.route, guardrail_notes=r.notes,
            quota_left=quota_left(state, cur),
            quota_limit=quota_limit(state, cur),
            token_cost=r.token_cost,
            token_label=r.token_label,
            task_grace=r.task_grace,
            engine=r.engine,
            notification=r.notification,
            memory_saved=r.memory_saved, knowledge_refs=r.knowledge_refs,
            knowledge_sources=r.knowledge_sources,
            comparison=r.comparison,
            chemi_stage=stage_label,
            newly_unlocked=r.newly_unlocked,
            trace=r.trace,
        )

    def open_session(req: ChatRequest) -> SessionState:
        state = store.get_or_create(req.session_id, req.daily_mate)
        if not can_chat(state, orchestrator.settings, req):
            raise HTTPException(status_code=429, detail=QUOTA_MESSAGE)
        return state

    @app.get("/api/health")
    async def health() -> dict:
        return {"ok": True, "engine": orchestrator.generator.mode}

    @app.get("/api/characters", response_model=list[CharacterPublic])
    async def characters() -> list[CharacterPublic]:
        return [c.public() for c in registry.all()]

    @app.post("/api/chat", response_model=ChatResponse)
    async def chat(req: ChatRequest) -> ChatResponse:
        state = open_session(req)
        result = await orchestrator.run_turn(state, req)
        store.save(state)
        return to_response(state, result)

    @app.post("/api/chat/stream")
    async def chat_stream(req: ChatRequest) -> StreamingResponse:
        state = open_session(req)
        queue: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue()

        async def emit(event: str, data: dict[str, Any]) -> None:
            await queue.put((event, data))

        async def work() -> None:
            try:
                result = await orchestrator.run_turn(state, req, emit)
                store.save(state)
                await queue.put(("turn", to_response(state, result).model_dump(mode="json")))
            except Exception as e:  # 스트림 도중 오류도 이벤트로 알린다
                await queue.put(("error", {"detail": str(e)[:200]}))
            finally:
                await queue.put(("done", {}))

        async def events() -> AsyncIterator[str]:
            task = asyncio.create_task(work())
            typing_since = time.monotonic()
            try:
                yield _sse("session", {"session_id": state.id})
                while True:
                    event, data = await queue.get()
                    if event == "typing":
                        typing_since = time.monotonic()
                    elif event in ("bridge", "turn"):
                        text = (data["bridge"]["bubble"] if event == "bridge"
                                else " ".join(data["turn"]["reply_bubbles"]))
                        remain = typing_ms(text, settings) / 1000 - (time.monotonic() - typing_since)
                        if remain > 0:
                            await asyncio.sleep(remain)
                    yield _sse(event, data)
                    if event == "done":
                        break
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/sessions/{session_id}", response_model=SessionView)
    async def get_session(session_id: str) -> SessionView:
        state = store.get(session_id)
        if not state:
            raise HTTPException(status_code=404, detail="세션 없음")
        return view(state)

    @app.get("/api/sessions/{session_id}/messages", response_model=list[SessionMessage])
    async def get_messages(session_id: str, limit: int = 100) -> list[SessionMessage]:
        """새로고침 후 대화창 복원용. 저장된 건 마스킹된 텍스트뿐이다."""
        state = store.get(session_id)
        if not state:
            raise HTTPException(status_code=404, detail="세션 없음")
        msgs = list(state.history)[-max(1, min(limit, 200)):]
        return [SessionMessage(role=m.role, text=m.text, character=m.character) for m in msgs]  # type: ignore[arg-type]

    @app.post("/api/sessions/{session_id}/reset-context", response_model=SessionView)
    async def reset_context(session_id: str, clear: bool = False) -> SessionView:
        """'새 대화': AI 맥락을 끊는다. clear=true 면 이전 대화 기록도 지운다 (메이트·과업 보드·기억 노트·케미 유지)."""
        state = store.get(session_id)
        if not state:
            raise HTTPException(status_code=404, detail="세션 없음")
        state.reset_context(clear=clear)
        store.save(state)
        return view(state)

    # ---------- L5 보이는 기억 노트 (상한 저장 · 개별 삭제 · 물리적 단절) ----------

    @app.post("/api/sessions/{session_id}/checklist/toggle")
    async def toggle_checklist_item(session_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict:
        """진행 중 과업 보드 항목 완료/미완료 토글 (n/N 진행률 추적)."""
        state = must_get(session_id)
        item = str(body.get("item", "")).strip()
        if not item or item not in state.checklist:
            raise HTTPException(status_code=404, detail="과업 항목을 찾을 수 없음")
        if item in state.completed_checklist:
            state.completed_checklist.remove(item)
        else:
            state.completed_checklist.append(item)
        store.save(state)
        return {
            "checklist": list(state.checklist),
            "completed_checklist": list(state.completed_checklist),
        }

    @app.post("/api/sessions/{session_id}/journeys/{journey_id}/advance")
    async def advance_journey(session_id: str, journey_id: str) -> dict:
        """시연용: 은행 공식 심사·실행 단계가 다음 단계로 넘어간 상태를 반영한다."""
        state = must_get(session_id)
        j = JOURNEYS_BY_ID.get(journey_id)
        if not j:
            raise HTTPException(status_code=404, detail="없는 금융 과업")
        cur = state.journeys.get(journey_id, 0)
        state.journeys[journey_id] = min(len(j.steps), cur + 1)
        store.save(state)
        return {"journeys": serialize_journeys(state.journeys, state.prefill_drafts)}

    @app.get("/api/sessions/{session_id}/memory", response_model=list[MemoryNote])
    async def list_memory(session_id: str) -> list[MemoryNote]:
        return must_get(session_id).memory_notes

    @app.post("/api/sessions/{session_id}/memory", response_model=MemoryNote)
    async def add_memory(session_id: str, draft: MemoryNoteDraft) -> MemoryNote:
        state = must_get(session_id)
        saved = upsert_memory_note(
            state.memory_notes,
            draft,
            source_character=state.active_character,  # type: ignore[arg-type]
            turn=state.turns_used,
            max_notes=effective_memory_limit(settings.memory_max_notes, state.chemi),
        )
        if saved is None:
            raise HTTPException(status_code=422, detail="민감한 개인정보가 포함되어 기억 노트에 저장할 수 없어요.")
        store.save(state)
        return saved

    @app.delete("/api/sessions/{session_id}/memory/{note_id}")
    async def delete_memory_one(session_id: str, note_id: str) -> dict:
        state = must_get(session_id)
        removed = remove_memory_note(state.memory_notes, note_id)
        store.save(state)
        return {"removed": removed}

    @app.delete("/api/sessions/{session_id}/memory")
    async def clear_memory(session_id: str) -> dict:
        state = must_get(session_id)
        removed = remove_memory_note(state.memory_notes, None)
        store.save(state)
        return {"removed": removed}

    # ---------- L6 목 데이터 + 기억 노트 기반 Pre-fill 조회 ----------

    @app.get("/api/prefill/preview/{tool_name}", response_model=PrefillPayload)
    async def preview_prefill(tool_name: ToolName) -> PrefillPayload:
        """세션 생성 전에도 사전 입력(Pre-fill) 시트 UI를 바로 체험할 수 있는 목업 미리보기."""
        payload = build_prefill(tool_name, memory_notes=())
        if payload is None:
            raise HTTPException(status_code=404, detail="지원하지 않는 사전 입력 도구")
        return payload

    @app.get("/api/sessions/{session_id}/prefill/{tool_name}", response_model=PrefillPayload)
    async def get_prefill(session_id: str, tool_name: ToolName) -> PrefillPayload:
        state = must_get(session_id)
        # 소득처럼 저장하지 않는 값은 최근 사용자 발화에서만 읽는다
        recent = " ".join(m.text for m in list(state.history)[-6:] if m.role == "user")
        payload = build_prefill(tool_name, memory_notes=state.memory_notes, user_text=recent)
        if payload is None:
            raise HTTPException(status_code=404, detail="지원하지 않는 사전 입력 도구")
        saved_draft = state.prefill_drafts.get(tool_name)
        if saved_draft and isinstance(saved_draft.get("values"), dict):
            vals = saved_draft["values"]
            for f in payload.fields:
                v = str(vals.get(f.label, "")).strip()
                if v and v != f.value:
                    f.value = v
                    f.source = "memory_note"
                    f.source_label = "중간 저장 복원"
        return payload

    @app.post("/api/sessions/{session_id}/prefill/draft")
    async def save_prefill_draft(session_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict:
        """사전 입력 시트를 닫을 때 현재까지 입력한 항목과 과업 단계를 중간 저장한다."""
        state = must_get(session_id)
        tool_name = str(body.get("tool", "")).strip()
        if not tool_name:
            raise HTTPException(status_code=400, detail="tool 이름이 필요해요")
        raw_vals = body.get("values") or {}
        values = {str(k): str(v).strip() for k, v in raw_vals.items() if str(v).strip()}
        total = int(body.get("total", len(raw_vals) or 0))
        filled = int(body.get("filled", len(values)))
        draft = {
            "tool": tool_name,
            "title": str(body.get("title", "")).strip() or tool_name,
            "values": values,
            "filled": filled,
            "total": total,
            "updated_at": str(body.get("updated_at", "")).strip(),
        }
        state.prefill_drafts[tool_name] = draft
        journey_id = track_journey_from_prefill_draft(state.journeys, tool_name)
        store.save(state)
        return {
            "saved": True,
            "journey_id": journey_id,
            "draft": draft,
            "journeys": serialize_journeys(state.journeys, state.prefill_drafts),
        }

    @app.post("/api/sessions/{session_id}/prefill/confirm")
    async def confirm_prefill(session_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict:
        """사전 입력 확인 시트 실행(목업) 시 소량 에너지(+10) 점진 차감 및 금융 과업 단계 전진.

        금소법 부당권유·다크패턴 방지를 위해 실제 금융거래(이체·한도조회·저축) 확인에는 상점 리워드를 적립하지 않는다.
        """
        state = must_get(session_id)
        today = today_kst()
        before_left = quota_left(state, settings, today=today)
        state.sync_quota_day(today)
        state.daily_tokens_used += PREFILL_CONFIRM_TOKENS
        tool_name = str(body.get("tool", "")).strip()
        if tool_name:
            state.prefill_drafts.pop(tool_name, None)
            track_journey_from_prefill_confirm(state.journeys, tool_name)
        store.save(state)
        after_left = quota_left(state, settings, today=today)
        return {
            "quota_left": after_left,
            "quota_limit": quota_limit(state, settings, today=today),
            "token_cost": PREFILL_CONFIRM_TOKENS,
            "token_label": PREFILL_CONFIRM_LABEL,
            "task_grace": bool(after_left == 0 and (before_left == 0 or state.mode == "specialist")),
            "journeys": serialize_journeys(state.journeys, state.prefill_drafts),
        }

    # ---------- 메이트 꾸미기 상점 & iM뱅크 일상 거래 우대 (비금전 목업) ----------

    def shop_view(state: SessionState) -> dict:
        leaves = total_leaves(state.chemi, state.shares, state.shop_bonus_points, state.shop_spent_points)
        items = []
        for it in SHOP_ITEMS:
            owned = it.id in state.owned_items
            free_unlocked = is_free_unlocked(it, state.chemi, state.shares)
            unlocked = owned or free_unlocked
            if it.kind == "theme":
                equipped = state.equipped_theme == it.id
            elif it.kind == "costume":
                equipped = (
                    (it.character and state.equipped_costumes.get(it.character) == it.id)
                    or state.equipped_costume == it.id
                )
            else:
                equipped = False
            chemi_cur = state.chemi.get(it.character, 0) if it.character else 0
            items.append({
                "id": it.id, "kind": it.kind, "name": it.name, "desc": it.desc,
                "price": it.price, "badge": it.badge, "theme_class": it.theme_class,
                "character": it.character, "asset_key": it.asset_key,
                "chemi_required": it.chemi_required, "chemi_current": chemi_cur,
                "chemi_unlocked": bool(it.chemi_required > 0 and chemi_cur >= it.chemi_required),
                "invite_required": it.invite_required, "energy_restore": it.energy_restore,
                "owned": unlocked, "equipped": bool(equipped),
            })
        expr_unlocks = {}
        for c in registry.all():
            sc = state.chemi.get(c.id, 0)
            lv, _, stage_lbl = chemi_stage_for(sc)
            un = c.unlocked_stickers(sc)
            lk = c.locked_stickers(sc)
            expr_unlocks[c.id] = {
                "level": lv,
                "stage": stage_lbl,
                "score": sc,
                "unlocked_count": len(un),
                "total_count": len(c.stickers),
                "locked": [{"id": sid, "required_level": req_lv} for sid, req_lv in lk],
            }
        return {
            "leaves": leaves,
            "shares": state.shares,
            "im_perk_active": state.im_perk_active,
            "mascot_mode": state.mascot_mode,
            "equipped_theme": state.equipped_theme,
            "equipped_costume": state.equipped_costume,
            "equipped_costumes": dict(state.equipped_costumes),
            "chemi": dict(state.chemi),
            "expression_unlocks": expr_unlocks,
            "quota_left": quota_left(state, settings),
            "quota_limit": quota_limit(state, settings),
            "items": items,
        }

    @app.get("/api/sessions/{session_id}/shop")
    async def get_shop(session_id: str) -> dict:
        return shop_view(must_get(session_id))

    @app.post("/api/sessions/{session_id}/mascot/toggle")
    async def toggle_mascot_mode(session_id: str) -> dict:
        """원래 마스코트화 16종 ↔ 인간화 캐릭터 전환 (Lv.1~ 무료 토글)."""
        state = must_get(session_id)
        state.mascot_mode = not state.mascot_mode
        store.save(state)
        return {
            **shop_view(state),
            "message": ("🐾 원래 마스코트 모드가 켜졌어요! (단디새·똑디새·꿈나무 우디·SD 꺽정)"
                        if state.mascot_mode else "🧑 인간화 메이트 모드로 돌아왔어요."),
        }

    @app.post("/api/sessions/{session_id}/demo/chemi")
    async def demo_boost_chemi(session_id: str, body: dict[str, Any] = Body(default_factory=dict)) -> dict:
        """발표·시연 전용: 호감도(케미)를 빠르게 올려 표정·코스튬·기억노트 해금을 즉시 시연한다."""
        state = must_get(session_id)
        target = str(body.get("character", "all"))
        targets = list(state.chemi.keys()) if target == "all" else [target]
        if any(cid not in state.chemi for cid in targets):
            raise HTTPException(status_code=400, detail="알 수 없는 캐릭터")

        has_score = "score" in body and body["score"] is not None
        delta = int(body.get("delta", 20))
        newly_unlocked: list[str] = []
        for cid in targets:
            before = state.chemi.get(cid, 0)
            before_lv, _, _ = chemi_stage_for(before)
            after = max(0, min(100, int(body["score"]))) if has_score else max(0, min(100, before + max(0, delta)))
            state.chemi[cid] = after
            after_lv, _, _ = chemi_stage_for(after)
            c = registry[cid]
            if after_lv > before_lv:
                if before_lv < 2 <= after_lv:
                    newly_unlocked.append(f"{c.name} 😴졸림 표정")
                if before_lv < 3 <= after_lv:
                    newly_unlocked.append(f"{c.name} 🫠녹초 표정")
                for it in SHOP_ITEMS:
                    if it.kind == "costume" and it.character == cid and it.chemi_required > 0:
                        if before < it.chemi_required <= after:
                            newly_unlocked.append(f"'{it.name}' 무료 해금")
        store.save(state)
        if has_score and int(body["score"]) == 0:
            msg = "🧪 시연용: 호감도를 Lv.1(0점)으로 초기화했어요."
        elif newly_unlocked:
            msg = f"🎉 해금 완료: {' · '.join(newly_unlocked[:4])}"
        else:
            label = "전체 메이트" if target == "all" else registry[target].name
            msg = f"🧪 {label} 호감도를 올렸어요! (기억 노트 {effective_memory_limit(settings.memory_max_notes, state.chemi)}칸)"
        return {
            **shop_view(state),
            "memory_limit": effective_memory_limit(settings.memory_max_notes, state.chemi),
            "newly_unlocked": newly_unlocked,
            "message": msg,
        }

    @app.post("/api/sessions/{session_id}/shop/{item_id}")
    async def use_shop_item(session_id: str, item_id: str) -> dict:
        """아이템 확정 교환·착용 또는 에너지 회복(커피) 사용."""
        state = must_get(session_id)
        it = ITEMS_BY_ID.get(item_id)
        if not it:
            raise HTTPException(status_code=404, detail="없는 상점 아이템")

        leaves = total_leaves(state.chemi, state.shares, state.shop_bonus_points, state.shop_spent_points)

        if it.kind == "energy":
            if leaves < it.price:
                raise HTTPException(status_code=400, detail=f"민트 잎이 부족해요 ({leaves}잎 / 필요 {it.price}잎)")
            state.shop_spent_points += it.price
            state.sync_quota_day(today_kst())
            state.daily_tokens_used = max(0, state.daily_tokens_used - it.energy_restore)
            store.save(state)
            return {**shop_view(state), "message": f"☕ {it.name} 선물 완료! 메이트 에너지가 회복됐어요."}

        already = it.id in state.owned_items or is_free_unlocked(it, state.chemi, state.shares)
        if not already:
            if it.price == 0:
                conds = []
                if it.chemi_required > 0:
                    conds.append(f"케미 {it.chemi_required}점")
                if it.invite_required > 0:
                    conds.append(f"친구 {it.invite_required}명 초대")
                raise HTTPException(status_code=400, detail=f"{' 또는 '.join(conds)} 달성 시 무료 해금되는 아이템이에요.")
            if leaves < it.price:
                raise HTTPException(status_code=400, detail=f"민트 잎이 부족해요 ({leaves}잎 / 필요 {it.price}잎)")
            state.shop_spent_points += it.price
            state.owned_items.append(it.id)
        elif it.id not in state.owned_items:
            state.owned_items.append(it.id)

        # 보유 아이템 클릭 시 착용/해제 토글 (코스튬은 캐릭터별 독립 착용)
        if it.kind == "theme":
            state.equipped_theme = "" if state.equipped_theme == it.id else it.id
            msg = f"🎨 '{it.name}' 적용했어요!" if state.equipped_theme else "기본 채팅방 테마로 돌아왔어요."
        else:
            if it.character:
                cur = state.equipped_costumes.get(it.character, "")
                if cur == it.id:
                    state.equipped_costumes.pop(it.character, None)
                    state.equipped_costume = next(iter(state.equipped_costumes.values()), "")
                    msg = f"'{it.name}' 착용을 해제했어요."
                else:
                    state.equipped_costumes[it.character] = it.id
                    state.equipped_costume = it.id
                    state.mascot_mode = False  # 코스튬 입히면 인간화 코스튬이 바로 보이도록 전환
                    msg = f"✨ '{it.name}' 입혀줬어요! 채팅창에서 바로 확인할 수 있어요."
            else:
                state.equipped_costume = "" if state.equipped_costume == it.id else it.id
                msg = f"✨ '{it.name}' 착용했어요!" if state.equipped_costume else "기본 복장으로 돌아왔어요."
        store.save(state)
        return {**shop_view(state), "message": msg}

    @app.post("/api/sessions/{session_id}/perk/toggle")
    async def toggle_im_perk(session_id: str) -> dict:
        """시연용: iM뱅크 일상 거래 우대(예금·모임통장·보안설정 등, 대출 제외) ON/OFF."""
        if not settings.im_perk_enabled:
            raise HTTPException(404, "iM 주거래 우대 체험은 꺼져 있어요 (IM_PERK_ENABLED)")
        state = must_get(session_id)
        state.im_perk_active = not state.im_perk_active
        store.save(state)
        return {
            **shop_view(state),
            "message": ("🌟 iM 주거래 우대가 켜졌어요! 일일 메이트 에너지가 2배로 늘어나요."
                        if state.im_perk_active else "iM 주거래 우대를 기본 상태로 돌렸어요."),
        }

    # ---------- 트리거 레이어 ----------
    triggers = orchestrator.triggers

    def must_get(session_id: str) -> SessionState:
        state = store.get(session_id)
        if not state:
            raise HTTPException(status_code=404, detail="세션 없음")
        return state

    @app.get("/api/triggers/events", response_model=list[TriggerEvent])
    async def trigger_events() -> list[TriggerEvent]:
        """시연용 상황 목록 (실서비스에선 환율·잔액·일정 데이터가 이 자리를 대신한다)."""
        return triggers.events()

    @app.post("/api/sessions/{session_id}/subscriptions/accept")
    async def accept_subscription(session_id: str) -> dict:
        state = must_get(session_id)
        try:
            sub, reply = triggers.accept(state)
        except LookupError as e:
            raise HTTPException(status_code=409, detail=str(e)) from e
        track_journey_from_subscription(state.journeys, sub.kind)
        store.save(state)
        return {"subscription": sub.model_dump(), "reply": reply, "owner": sub.owner}

    @app.post("/api/sessions/{session_id}/subscriptions/decline")
    async def decline_subscription(session_id: str) -> dict:
        state = must_get(session_id)
        triggers.decline(state)
        store.save(state)
        return {"ok": True}

    @app.get("/api/sessions/{session_id}/subscriptions", response_model=list[Subscription])
    async def list_subscriptions(session_id: str) -> list[Subscription]:
        return must_get(session_id).subscriptions

    @app.delete("/api/sessions/{session_id}/subscriptions/{sub_id}")
    async def delete_subscription(session_id: str, sub_id: str) -> dict:
        state = must_get(session_id)
        removed = triggers.unsubscribe(state, sub_id, apply_cooldown=True)
        store.save(state)
        return {"removed": removed}

    @app.delete("/api/sessions/{session_id}/subscriptions")
    async def reset_subscriptions(session_id: str) -> dict:
        """기억 통제권: 대화로 만든 알림 구독을 한 번에 초기화 (거절·유예 기록도 지워 다시 제안받을 수 있음)."""
        state = must_get(session_id)
        removed = triggers.unsubscribe(state, None)
        state.declined_kinds = []
        state.trigger_cooldown_until = {}
        store.save(state)
        return {"removed": removed}

    @app.post("/api/sessions/{session_id}/simulate/{event_id}")
    async def simulate(session_id: str, event_id: str) -> dict:
        state = must_get(session_id)
        try:
            made = triggers.simulate(state, event_id)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        store.save(state)
        return {"notifications": [n.model_dump() for n in made],
                "message": "" if made else "이 상황을 구독한 알림이 없어서 아무것도 보내지 않았어요."}

    @app.get("/api/sessions/{session_id}/notifications", response_model=list[Notification])
    async def list_notifications(session_id: str) -> list[Notification]:
        return list(reversed(must_get(session_id).notifications))

    @app.post("/api/sessions/{session_id}/notifications/{nid}/open", response_model=ChatResponse)
    async def open_notification(session_id: str, nid: str) -> ChatResponse:
        """알림 클릭 → 그 캐릭터 대화창으로 직행. 알림 문구가 첫 말풍선."""
        state = must_get(session_id)
        try:
            turn = triggers.open(state, nid)
            n = triggers.find(state, nid)
        except LookupError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        store.save(state)
        result = TurnResult(active=state.active_character, mode=state.mode, handoff=None, turn=turn, offer=None,
                            return_to=None, route=RouteDecision(domain=Domain.SMALLTALK, confidence=1.0,
                                                                source="forced"),
                            notes=[], engine="trigger-template", notification=n)
        return to_response(state, result)

    @app.post("/api/sessions/{session_id}/share", response_model=SessionView)
    async def share(session_id: str) -> SessionView:
        state = store.get(session_id)
        if not state:
            raise HTTPException(status_code=404, detail="세션 없음")
        state.record_share(today_kst())
        store.save(state)
        return view(state)

    install_setup_routes(
        app, orchestrator=orchestrator, store=store,
        build_generator=build_generator, frontend_dir=FRONTEND_DIR,
    )
    install_simulator_routes(app, frontend_dir=FRONTEND_DIR)

    if serve_frontend and FRONTEND_DIR.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")

    return app


app = create_app()
