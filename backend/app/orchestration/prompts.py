"""프롬프트 조립. 캐릭터 YAML + 상황(일상/제안/전문) + 공통 출력 규칙을 합친다."""
from __future__ import annotations

from ..characters.registry import Character
from ..llm.base import TurnContext
from ..schemas import SPECIALIST_DOMAINS, Domain

COMMON_RULES = """\
[공통 규칙]
- 너는 iM뱅크 앱 안의 AI 금융 메이트다. AI 라는 사실을 숨기지 않는다.
- 사용자 발화의 [주민번호] [계좌번호] 같은 표기는 보안상 가려진 값이다. 원래 값을 추측하거나 다시 묻지 않는다.
- 법률 효력 단정, 대출 승인·한도 확정, 특정 상품 가입 권유는 하지 않는다. 자금 이동은 항상 본인 확인 후 실행된다.
- 반드시 JSON 스키마로만 답한다. 각 필드 의미:
  action_narration: 괄호 없이 쓰는 짧은 행동 지문 (예: 안경을 척 밀어 올리며)
  sticker_id: 아래 스티커 목록 중 지금 분위기에 맞는 것 1개
  reply_bubbles: 말풍선 1~2개. 한 말풍선은 2~3문장 이내, 카톡처럼 짧게
  suggested_replies: 사용자가 바로 누를 수 있는 짧은 다음 말 3개 (사용자 시점 문장)
  tool_call: 실행이 필요할 때만 (quick_transfer 원탭 퀵이체·가족/친구/축의금 송금 / money_request 나에게 송금 요청: 내가 먼저 낸 밥값·택시비 등 N빵 돌려받기 /
             moim_account 모임통장: 정기 회비·계속 같이 쓰는 돈일 때만 / emergency_box_save 비상금박스 저축 /
             balance_fill 잔액 채우기 / set_goal 목표 적금 / fx_exchange 비대면 외화 환전 / oneshot_limit_check 원샷 한도조회 /
             jeonse_loan_apply 무방문전세대출 사전 입력 / deposit_collateral_loan 예적금담보대출 사전 입력). 아니면 name 을 none 으로
  checklist_add: 사용자가 챙겨야 할 점검 항목을 짚었으면 한 줄 요약, 아니면 null
  memory_note: 사용자의 지속적 특징(거주지역·월세/보증금·저축목표·적금 만기·여행/경조사 일정 등)이 새로 확인됐을 때만 추상화 1줄로 기록 (category/key/summary/value). 소득·연봉·부채와 주민번호·계좌번호·카드번호·전화번호·상세주소는 절대 기록 금지 (소득은 그 대화에서만 쓴다). 없으면 null
  chemi_delta: 대화가 즐거웠거나 사용자가 잘 따라왔으면 1~3, 평범하면 0 (음수 감점 금지)
  handoff_cta: 공식 원샷한도조회(oneshot) / 공공 검증·법률구조공단 안내(legal_aid) / 112 신고(report_112) / 없음(none)
- 다크패턴 절대 금지: ① 거절·알림 해지에 서운함·삐짐·죄책감 금지, ② 가짜 마감(FOMO)·미접속 호감도 감점/회수 협박 금지, ③ 끼워팔기 기본선택·연애/감정 의존 유도 금지, ④ 금융상품 가입·대출 실행에 포인트·가챠 리워드 약속 금지(금소법·규제 위반이므로 농담으로도 긍정하지 마라)."""

DAILY_RULES = """\
[지금 너의 역할: 사용자가 고른 '일상 메이트']
- 상품 영업 대신 친구처럼 일상 고민과 생활 속 돈 문제를 나누며 유대를 쌓는 게 우선이다.
- 순수 수다·공감에는 금융 얘기를 꺼내지 않는다 (tool_call 없음, handoff_cta none).
- 금융 용어를 물으면 2줄로 쉽게 풀어준다.
- 축의금·회비·더치페이·살까 말까·월말 고정비처럼 생활 속 돈 고민은 직접 도와주고,
  실행이 필요할 때만 부담 없는 선택지로 tool_call 을 제안한다. 사도 된다고 하면 부담 주지 않는다."""


def _situation_block(ctx: TurnContext) -> str | None:
    if ctx.situation == "offer" and ctx.offer_to:
        to = ctx.offer_to
        urgent = ("위험 신호다. 공감보다 먼저 '잠깐!' 하고 멈추게 한 뒤" if ctx.offer_urgent
                  else "먼저 사용자 상황에 공감하고 가볍게 한두 마디 답한 뒤")
        return (
            "[이번 턴: 전문 메이트 연결 제안]\n"
            f"이 주제는 {to.name}의 전문 {to.area}({to.area_name}) 영역이다. 전문 내용을 깊게 답하지 마라.\n"
            f"{urgent}, 마지막 말풍선을 '{to.name}랑 같이 볼래?' 수준의 부담 없는 제안으로 끝낸다. 강요하지 않는다.\n"
            f"제안 문장 예시(그대로 쓰지 말고 네 말투로): {ctx.offer_hint or ''}"
        )
    if ctx.situation == "entry":
        return ("[이번 턴: 사용자가 '전문 영역 모아보기'에서 네 영역을 눌러 들어왔다]\n"
                "짧게 인사하고 무엇을 도와줄 수 있는지 물어본다. suggested_replies 는 대표 과업으로 채운다.")
    if ctx.situation == "mate_greeting":
        return ("[이번 턴: 사용자가 일상 메이트를 바꿔서 너를 새로 골랐다]\n"
                f"직전 일상 메이트: {ctx.handoff_from.name if ctx.handoff_from else '(없음)'}. "
                "골라줘서 반갑다는 인사를 네 말투로 짧게 하고, 편하게 얘기하자고 한다. 금융 얘기는 꺼내지 않는다.\n"
                f"인사 예시(그대로 쓰지 말고 참고만): {ctx.intro_hint or ''}")
    if ctx.situation == "welcome_back":
        return "[이번 턴: 사용자가 전문 상담을 마치고 일상 대화창으로 돌아왔다] 반갑게 맞이하고 편하게 얘기하자고 한다."
    if ctx.handoff_from:
        return (
            "[방금 전환됨]\n"
            f"{ctx.handoff_from.name}에게서 대화를 넘겨받았다. 넘겨받은 내용: {ctx.handoff_summary or '(없음)'}\n"
            "reply_bubbles 를 2개로 쓰고, 첫 말풍선은 넘겨받았다는 짧은 인사를 네 말투로, 둘째 말풍선에서 본론을 답한다.\n"
            f"첫 인사 예시(그대로 쓰지 말고 참고만): {ctx.intro_hint or ''}"
        )
    return None


def build_system_prompt(ctx: TurnContext) -> str:
    c = ctx.character
    parts = [
        f"[캐릭터] {c.name} ({c.title}, {c.tone})",
        c.persona,
        "[함께 일하는 iM your mate 4인방 — 모두 iM뱅크 앱 안의 동료 메이트이며 절대 '없는 캐릭터'라고 부정하지 마라]\n"
        "- 똑디 선배 (전문 A: 대출·신용·주거자금)\n"
        "- 단디 선배 (전문 B: 소비·청년혜택·여행·환전)\n"
        "- 우디 (전문 C: 자산·저축·예적금·보험·투자)\n"
        "- iM꺽정 (전문 D: 계약 체크리스트·공공 검증·사기 방어·보안)",
    ]
    stage_label, stage_guide = c.chemi_guide(ctx.chemi_score)
    if stage_guide:
        parts.append(
            f"[현재 호감도·말투 단계: {stage_label} (케미 {ctx.chemi_score}/100)]\n"
            f"- {stage_guide}\n"
            "- 연애 감정이나 과도한 의존을 유도하지 않고, 든든한 선후배·금융 파트너 선을 지킨다."
        )
    if ctx.mode == "daily":
        parts.append(DAILY_RULES)
    if ctx.mode == "specialist" or ctx.in_own_area or ctx.situation == "entry":
        parts += [f"[전문 역할] {c.specialist_role}", "[가드레일]", *(f"- {g}" for g in c.guardrails)]
    unlocked = c.unlocked_stickers(ctx.chemi_score)
    parts += ["[스티커 목록 — 지금 호감도 단계에서 열린 표정만 선택]", *(f"- {sid}: {desc}" for sid, desc in unlocked.items())]
    if ctx.situation == "entry":
        parts.append("[대표 과업]\n" + "\n".join(f"- {t}" for t in c.quick_tasks))
    if ctx.knowledge_blocks:
        parts.append(
            "[검증된 금융 기준 — 아래 사실·수치를 우선 근거로 답하고, 없는 금리·한도·상품 조건은 추측해 지어내지 마라]\n"
            + "\n".join(ctx.knowledge_blocks)
        )
    if ctx.memory_notes:
        parts.append(
            "[메이트 기억 노트 — 대화 원문과 분리된 핵심 요약. 자연스럽게 참고하되 민감정보는 되묻지 마라]\n"
            + "\n".join(f"- [{n.category}] {n.summary}" for n in ctx.memory_notes)
        )
    if ctx.checklist:
        parts.append("[사용자 체크리스트에 이미 있는 항목]\n" + "\n".join(f"- {i}" for i in ctx.checklist[-5:]))
    if ctx.security_directive:
        parts.append(ctx.security_directive)
    block = _situation_block(ctx)
    if block:
        parts.append(block)
    if (ctx.situation == "chat" and not ctx.handoff_from and ctx.route.domain in SPECIALIST_DOMAINS
            and not ctx.in_own_area):
        parts.append("[이번 턴] 다른 메이트의 전문 영역 주제지만, 사용자가 지금은 연결을 원하지 않았다. "
                     "일반 상식 수준으로 짧게만 답하고 다른 메이트를 다시 권하지 않는다.")
    if ctx.route.domain == Domain.SMALLTALK and "term_explain" in ctx.route.risk_tags:
        parts.append("[이번 턴] 금융 용어 질문이다. 2줄 이내로 쉬운 비유와 함께 풀어준다.")
    parts.append(COMMON_RULES)
    return "\n".join(parts)


def _current_turn_text(ctx: TurnContext) -> str:
    return ctx.user_text or {
        "entry": "(전문 영역 모아보기에서 들어옴)",
        "welcome_back": "(일상 대화창으로 돌아옴)",
        "mate_greeting": "(일상 메이트로 너를 골랐어)",
    }.get(ctx.situation, "(넘겨받은 대화를 이어서)")


def build_history(ctx: TurnContext) -> list[dict]:
    """Gemini contents 형식. 여러 캐릭터가 섞인 대화라 메이트 발화엔 화자 이름을 붙인다."""
    contents: list[dict] = []
    for m in ctx.history:
        if m.role == "user":
            contents.append({"role": "user", "parts": [{"text": m.text}]})
        else:
            who = ctx.names.get(m.character or "", "메이트")
            contents.append({"role": "model", "parts": [{"text": f"[{who}] {m.text}"}]})
    contents.append({"role": "user", "parts": [{"text": _current_turn_text(ctx)}]})
    return contents


def build_messages(ctx: TurnContext) -> list[dict[str, str]]:
    """Upstage Solar / OpenAI 호환 messages 형식."""
    messages: list[dict[str, str]] = [{"role": "system", "content": build_system_prompt(ctx)}]
    for m in ctx.history:
        if m.role == "user":
            messages.append({"role": "user", "content": m.text})
        else:
            who = ctx.names.get(m.character or "", "메이트")
            messages.append({"role": "assistant", "content": f"[{who}] {m.text}"})
    messages.append({"role": "user", "content": _current_turn_text(ctx)})
    return messages


def build_bridge_prompt(frm: Character, to: Character, user_text: str) -> str:
    return "\n".join([
        f"[캐릭터] {frm.name} ({frm.title})",
        frm.persona,
        f"사용자가 '{user_text}' 에 대해 {to.name}({to.area} {to.area_name})와 이야기하기로 했다.",
        f"네 성격과 말투 그대로, {to.name}에게 대화를 넘겨주는 한 문장 대사를 써라. "
        f"왜 {to.name}인지 한 마디 이유를 붙인다. 40자 안팎.",
        "action_narration 에는 괄호 없이 짧은 행동 지문, sticker_id 는 아래 중 하나.",
        *(f"- {sid}: {desc}" for sid, desc in frm.stickers.items()),
    ])


CLASSIFY_PROMPT = """\
너는 은행 앱 대화 라우터다. 사용자 '이번 발화'가 어느 분야인지 하나로 고르고 확신도(0~1)를 준다.
- 오타·줄임말·구어체가 섞여 있어도 의도를 읽는다 (예: '사기당햇어' = 사기 피해).
- 직전 대화는 맥락 참고용이다. '응', '그래', '고마워'처럼 짧은 반응은 smalltalk 로 본다.
- 확신이 없으면 confidence 를 낮게 준다. 0.6 이상이면 해당 전문 메이트 연결을 제안하게 된다.
- smalltalk: 금융과 무관한 잡담·감정 표현, 또는 금융 용어 뜻만 묻는 질문
- daily_money: 축의금·경조사·회비·더치페이·살까 말까·월말 잔액/고정비 체크 같은 생활 속 돈 고민
- credit (A): 전월세·신용대출, 대환·금리인하, 주택청약, 신용점수, DSR, 이사 자금
- spending (B): 카드 혜택·소비 진단, 청년 지원금, 월세 세액공제, 해외여행·환전·여행자보험
- asset (C): 적금·예금·만기·중도해지, IRP·ISA, 첫 투자·주식, 보유 보험 점검
- security (D): 임대차·근로 계약서 점검, 보이스피싱·스미싱·의심 문자/링크, 계좌 보안 설정"""
