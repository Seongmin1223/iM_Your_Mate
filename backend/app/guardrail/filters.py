"""L4 출력 가드레일. LLM 이 만든 MateTurn 을 사용자에게 내보내기 전에 검사·교정한다.

프롬프트로 금지해도 LLM 은 가끔 어긴다. 그래서 '말하지 마'(L3 프롬프트)와
'말했으면 고쳐'(L4 후처리)를 이중으로 둔다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..characters.registry import Character
from ..schemas import Domain, MateTurn, RouteDecision

MAX_BUBBLE_CHARS = 320


@dataclass(frozen=True)
class Rule:
    code: str
    pattern: re.Pattern[str]
    replacement: str
    note: str
    # 이 문맥이 같은 말풍선에 있을 때만 적용 (None 이면 항상)
    context: re.Pattern[str] | None = None


RULES: list[Rule] = [
    # 변호사법: 계약 조항의 법률 효력 단정 ('사기는 불법이야'처럼 범죄를 범죄라 부르는 건 제외)
    Rule("legal_verdict",
         re.compile(r"(법적으로\s*)?(무효|불법|위법)(이야|이에요|입니다|이다|일세|이구먼|야|임)"),
         "문제 소지가 있는지 전문가 확인이 필요한 부분이야",
         "계약 효력 단정 표현을 완화함",
         context=re.compile(r"(계약|특약|조항|약관)")),
    # 안전 보장 단정
    Rule("safety_absolute",
         re.compile(r"(100\s*%|백\s*퍼센트|절대|무조건|완전히)\s*안전(해|합니다|하다|하네|해요)?|안전(을|이)?\s*보장(해|합니다|할게|돼)"),
         "안전하다고 단정할 수는 없어",
         "안전 보장 단정 표현을 완화함"),
    # AI기본법 고영향: 대출 승인 판정
    Rule("credit_verdict",
         re.compile(r"(대출|심사)?\s*(승인|통과)(이|은|는)?\s*(가능|확실|될 거|될거|돼|된다|됩니다|안 ?돼|불가)(?!\s*(여부|한지|할지))"),
         "승인 여부는 공식 심사에서만 정해져",
         "대출 승인 판정 표현을 제거함"),
    # 한도 금액 약속
    Rule("credit_amount",
         re.compile(r"한도(는|가|도)?\s*(약\s*)?\d[\d,.]*\s*(억|천만|백만|만)\s*원?(\s*(정도|쯤|까지))?(\s*(나와|나올|가능|받을))?"),
         "한도는 공식 원샷한도조회에서 확인할 수 있어",
         "예상 한도 금액 제시를 제거함"),
    # 금융소비자보호법: 상품 가입 권유
    Rule("product_push",
         re.compile(r"(꼭|당장|지금 바로|무조건)\s*가입(해|하세요|하라|하게|해야 ?해)"),
         "원하면 직접 비교해 보고 골라도 돼",
         "상품 가입 권유 표현을 완화함"),
]

FRAUD_NOTICE = "이미 돈을 보냈거나 앱을 깔았다면 지금 바로 112나 1332, 거래 은행 지급정지 창구에 연락하게!"


@dataclass
class GuardResult:
    turn: MateTurn
    notes: list[str]


def _apply_rules(text: str, notes: list[str], hits: set[str]) -> str:
    for rule in RULES:
        if rule.context and not rule.context.search(text):
            continue
        if rule.pattern.search(text):
            text = rule.pattern.sub(rule.replacement, text)
            if rule.code not in hits:
                hits.add(rule.code)
                notes.append(rule.note)
    return text


def apply_guardrails(turn: MateTurn, *, character: Character, route: RouteDecision,
                     mode: str = "daily", offering: bool = False) -> GuardResult:
    turn = turn.model_copy(deep=True)
    notes: list[str] = []
    hits: set[str] = set()

    turn.reply_bubbles = [_apply_rules(b, notes, hits)[:MAX_BUBBLE_CHARS] for b in turn.reply_bubbles][:2]
    turn.suggested_replies = [s[:40] for s in turn.suggested_replies if s.strip()][:3]
    if turn.checklist_add:
        turn.checklist_add = _apply_rules(turn.checklist_add, notes, hits)[:80]

    # 스티커는 해당 캐릭터 것만
    fixed = character.valid_sticker(turn.sticker_id)
    if fixed != turn.sticker_id:
        notes.append(f"다른 캐릭터 스티커({turn.sticker_id})를 교체함")
        turn.sticker_id = fixed

    if turn.tool_call and turn.tool_call.name == "none":
        turn.tool_call = None

    # 피로도 통제: 순수 수다·공감에는 금융 버튼을 띄우지 않는다
    if route.domain == Domain.SMALLTALK and (turn.tool_call or turn.handoff_cta != "none"):
        turn.tool_call, turn.handoff_cta = None, "none"
        notes.append("순수 수다라 금융 버튼을 숨김")
    # 제안하는 턴은 제안 카드 하나만 (실행 버튼과 섞지 않음)
    if offering and (turn.tool_call or turn.handoff_cta != "none"):
        turn.tool_call, turn.handoff_cta = None, "none"

    # 전금법·Agent 2단계 승인: 실행형 도구는 항상 본인 확인
    if turn.tool_call:
        turn.tool_call.requires_confirmation = True

    # 고영향 공식 이관: 대출 판정을 말했거나, A 담당이 대출 얘기를 하고 있으면 원샷한도조회로
    owns_credit = Domain.CREDIT in character.domains and route.domain == Domain.CREDIT
    if ("credit_verdict" in hits or "credit_amount" in hits or owns_credit) and not offering:
        if turn.handoff_cta == "none":
            turn.handoff_cta = "oneshot"
            if "credit_verdict" in hits or "credit_amount" in hits:
                notes.append("대출 판정 표현이 있어 공식 원샷한도조회 버튼을 붙임")
    if "legal_verdict" in hits and turn.handoff_cta == "none":
        turn.handoff_cta = "legal_aid"

    # 사기 피해 정황: 신고 안내를 최우선으로
    if "fraud_damage" in route.risk_tags:
        turn.handoff_cta = "report_112"
        if not any("112" in b for b in turn.reply_bubbles):
            if len(turn.reply_bubbles) < 2:
                turn.reply_bubbles.append(FRAUD_NOTICE)
            else:
                turn.reply_bubbles[-1] = f"{turn.reply_bubbles[-1]} {FRAUD_NOTICE}"[:MAX_BUBBLE_CHARS + 60]
            notes.append("사기 피해 정황이라 112·1332 신고 안내를 추가함")

    return GuardResult(turn=turn, notes=notes)
