"""iM꺽정 1단계 MVP: 국토부·HUG 공적 체크리스트 대화형 점검 & 직접 판정 차단 보조.

법적 효력·안전/위험 단정 없이 3문항을 순차 질문하고, 미확인 항목만 모아
'직접 확인할 항목 + 임대인·중개인에게 물어볼 질문 목록'과 공식 확인 경로를 안내한다.
2단계(OCR 발췌·누락 대조)는 설계 문서 범위이며 본 모듈에 파일/OCR 처리는 포함하지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from .schemas import MateTurn

AnswerKind = Literal["checked", "unchecked", "unsure"]
CHECKLIST_REPLIES = ["확인했어", "아직 안 봤어", "잘 몰라"]
RESUME_REPLIES = ["체크리스트 이어서 하기", "처음부터 다시 점검", "공식 확인 경로 안내"]
DONE_REPLIES = ["처음부터 다시 점검", "다른 질문할래", "일상 대화로 돌아갈래"]

_OFFICIAL_CLOSE = "정확한 권리관계·보증·법률·금융 심사는 인터넷등기소·HUG 안심전세앱·대한법률구조공단(132)·iM뱅크 공식 심사에서 직접 확인하게!"
_DISCLAIMER = "AI 점검은 참고용이며 안전·법률 판정이 아니니 원본 서류를 꼭 대조하게!"


@dataclass(frozen=True)
class ChecklistItem:
    id: str
    short_label: str
    question: str
    check_point: str
    ask_question: str
    criteria_hint: str
    topic_pattern: re.Pattern[str]


LEASE_ITEMS: tuple[ChecklistItem, ...] = (
    ChecklistItem(
        id="owner_match",
        short_label="소유자·임대인 일치",
        question="1/3 · 등기부등본 갑구의 집주인(소유자)과 계약서 임대인이 같은 사람인지, 대리 계약이면 위임장·인감증명서를 확인하셨나요?",
        check_point="등기부 소유자=임대인(신분증·위임장)",
        ask_question="실제 소유자 본인이신가요? 대리 계약이면 위임장·인감증명서 확인 가능할까요?",
        criteria_hint="당사자 일치 여부는 대법원 인터넷등기소 열람과 신분증 대조로 직접 확인하세요.",
        topic_pattern=re.compile(r"(집주인|임대인|소유자|갑구|대리|위임장|신분증)"),
    ),
    ChecklistItem(
        id="encumbrance_hug",
        short_label="근저당·신탁·보증보험",
        question="2/3 · 을구의 근저당·압류·신탁 여부와 HUG 안심전세앱에서 전세보증보험 가입 가능 여부는 확인하셨나요?",
        check_point="근저당·신탁 및 보증보험 가능 여부",
        ask_question="근저당·신탁 설정 내역과 말소 계획, 보증보험 가입 조건이 어떻게 되나요?",
        criteria_hint="선순위 채권·신탁과 보증 가능 여부는 등기소·HUG 안심전세앱에서 직접 조회하세요.",
        topic_pattern=re.compile(r"(근저당|신탁|압류|을구|보증보험|hug|안심전세|선순위)", re.I),
    ),
    ChecklistItem(
        id="movein_clauses",
        short_label="전입·확정일자·특약",
        question="3/3 · 잔금일 전입신고·확정일자 일정과 주요 특약(근저당 변동 금지·보증보험 불가 시 반환 등) 협의 여부는 확인하셨나요?",
        check_point="전입·확정일자 일정 및 주요 특약",
        ask_question="잔금일 전입·확정일자 진행과 보증보험 불가 시 반환 특약 협의가 가능할까요?",
        criteria_hint="특약 문구·반환 조건·효력은 국토부 표준계약서·대한법률구조공단(132)에서 직접 확인하세요.",
        topic_pattern=re.compile(r"(특약|전입|확정일자|대항력|반환|가계약)"),
    ),
)

CHECKLISTS: dict[str, tuple[ChecklistItem, ...]] = {"lease": LEASE_ITEMS}

_PHISHING_OR_PRESET_RE = re.compile(
    r"(피싱|스미싱|보이스피싱|택배|문자|링크|검찰|안전계좌|지연이체|이체한도|해외결제|보안\s*프리셋|안심\s*보안|스파링|끊었|대표번호)"
)
_NON_LEASE_RE = re.compile(
    r"(근로계약|연봉계약|첫\s*출근|수습|포괄임금|"
    r"피싱|스미싱|보이스피싱|택배|문자|링크|검찰|안전계좌|지연이체|이체한도|해외결제|보안\s*프리셋|안심\s*보안|스파링|끊었|대표번호)"
)
_LEASE_START_RE = re.compile(
    r"(임대차|전세\s*계약|월세\s*계약|자취방.*(?:계약|체크리스트|등기부)|"
    r"(?:계약서|등기부).*체크리스트|체크리스트.*(?:확인|점검|봐줘|하자|시작|다시)|"
    r"처음부터\s*다시\s*점검)"
)
_RESUME_RE = re.compile(r"(체크리스트\s*이어서|이어서\s*점검|이어서\s*확인|계속\s*점검)")
_CONTRACT_WORD_RE = re.compile(
    r"(계약서?|특약|조항|약관|등기부|갑구|을구|근저당|신탁|보증보험|임대차|집주인|임대인|가계약|ocr|오씨알)", re.I
)
_VERDICT_Q_RE = re.compile(
    r"(?:계약|사인|서명|도장|날인)(?:을|를)?\s*(?:해도|하셔도|찍어도)\s*(?:돼|되|될까|되나|되냐|괜찮)|"
    r"(?:법적으로\s*)?(?:유효|무효|불법|위법|효력)(?:해|해요|한가|한지|있어|있나|있어요|인가|인지|일까|맞아)|"
    r"(?:안전한|안전해|안전할까|문제\s*없어|문제\s*없는|특이\s*사항\s*없|괜찮은|괜찮아|괜찮을까)"
    r".{0,6}(?:\?|까|나|냐|지|맞아|거야|가요)"
)
_UNCHECKED_RE = re.compile(r"(아직|안\s*봤|못\s*봤|확인\s*안|체크\s*안|안\s*했|못\s*했|미확인|^아니(?:\s|$|[.!])|^노\b)")
_UNSURE_RE = re.compile(r"(잘\s*몰라|모르겠|몰라|헷갈|애매|긴가민가|건너뛰|패스|다음\s*질문|일단\s*넘어가)")
_CHECKED_RE = re.compile(r"(확인\s*했|봤어|봤습|체크\s*했|완료|다\s*봤|맞아|일치|협의\s*했|알고\s*있|^(?:응|네|예|ㅇㅇ|어)(?:\s|[!.~])*$)")


@dataclass(frozen=True)
class SecurityStep:
    directive: str
    demo_turn: MateTurn
    checklist_add: str | None = None


def detect_lease_start(text: str) -> bool:
    s = text.strip()
    if not s or _NON_LEASE_RE.search(s):
        return False
    return bool(_LEASE_START_RE.search(s))


def detect_resume(text: str) -> bool:
    return bool(_RESUME_RE.search(text.strip()))


def detect_verdict_question(text: str, *, active: bool = False) -> bool:
    s = text.strip()
    if not s or _PHISHING_OR_PRESET_RE.search(s):
        return False
    if not (active or _CONTRACT_WORD_RE.search(s)):
        return False
    return bool(_VERDICT_Q_RE.search(s))


def classify_answer(text: str) -> AnswerKind | None:
    s = text.strip()
    if not s or len(s) > 40:
        return None
    if _UNCHECKED_RE.search(s):
        return "unchecked"
    if _UNSURE_RE.search(s):
        return "unsure"
    if _CHECKED_RE.search(s):
        return "checked"
    return None


def is_active_checklist_turn(checklist_state: dict[str, Any] | None, text: str) -> bool:
    if not checklist_state or not checklist_state.get("active"):
        return False
    return (
        classify_answer(text) is not None
        or detect_resume(text)
        or detect_verdict_question(text, active=True)
        or detect_lease_start(text)
    )


def _criteria_for(text: str) -> str:
    for item in LEASE_ITEMS:
        if item.topic_pattern.search(text):
            return item.criteria_hint
    return "① 등기부 소유자·선순위 권리 ② 보증보험 가입 가능 여부 ③ 전입·확정일자·반환 특약 협의 여부를 공식 경로에서 확인하세요."


def _summary_turn(answers: dict[str, str]) -> tuple[MateTurn, str | None]:
    missing = [it for it in LEASE_ITEMS if answers.get(it.id) != "checked"]
    if not missing:
        b1 = "3가지 공적 체크리스트를 모두 확인했구먼! 다만 자가점검만으로 안전이나 법적 효력이 보장되진 않네."
        b2 = _OFFICIAL_CLOSE
        add = "임대차 공적 체크리스트 3항목 자가점검 완료 (공식 기관 재확인)"
    else:
        checks = "\n".join(f"{idx}. {it.check_point}" for idx, it in enumerate(missing, 1))
        asks = "\n".join(f"- {it.ask_question}" for it in missing)
        b1 = f"아직 확인 전인 항목만 정리했네!\n{checks}\n{_DISCLAIMER}"
        b2 = f"임대인·중개인에게 물어볼 질문 목록일세!\n{asks}\n{_OFFICIAL_CLOSE}"
        add = "임대차 미확인 항목: " + ", ".join(it.short_label for it in missing)
    return (
        MateTurn(
            action_narration="돋보기와 체크리스트를 정리해 건네며",
            sticker_id="kkeokjeong_check",
            reply_bubbles=[b1, b2],
            suggested_replies=DONE_REPLIES,
            checklist_add=add[:80],
            handoff_cta="legal_aid",
        ),
        add[:80],
    )


def _question_turn(idx: int, *, restarted: bool = False) -> MateTurn:
    item = LEASE_ITEMS[idx]
    prefix = (
        "공적 체크리스트로 하나씩 같이 점검해 보세! "
        if idx == 0 or restarted
        else ""
    )
    return MateTurn(
        action_narration="돋보기로 공공 표준 체크리스트를 짚으며",
        sticker_id="kkeokjeong_check",
        reply_bubbles=[f"{prefix}{item.question}"],
        suggested_replies=CHECKLIST_REPLIES,
        checklist_add=("임대차 공적 체크리스트 3단계 점검 시작" if idx == 0 else None),
        handoff_cta="legal_aid",
    )


def _verdict_turn(text: str, *, active_step: int | None) -> MateTurn:
    criteria = _criteria_for(text)
    if active_step is not None and 0 <= active_step < len(LEASE_ITEMS):
        b2 = f"{criteria} 진행 중이던 {active_step + 1}/3 점검으로 바로 돌아가도 되네!"
        replies = RESUME_REPLIES
    else:
        b2 = f"{criteria} {_OFFICIAL_CLOSE}"
        replies = ["자취방 임대차 체크리스트 확인", "공식 확인 경로 안내", "일상 대화로 돌아갈래"]
    return MateTurn(
        action_narration="민트 방패를 들어 보이며 차분히",
        sticker_id="kkeokjeong_check",
        reply_bubbles=[
            "안전·위험 여부나 법적 효력, 계약 가능 여부는 내가 단정할 수 없네!",
            b2,
        ],
        suggested_replies=replies,
        handoff_cta="legal_aid",
    )


def _build_directive(kind: str, detail: str) -> str:
    return (
        "[iM꺽정 1단계 공적 체크리스트 지시 — 반드시 준수]\n"
        f"- 현재 단계: {kind}\n"
        f"- 안내 내용: {detail}\n"
        "- 절대 금지: '안전합니다/특이사항 없음/문제없어/계약해도 돼/법적으로 유효·무효' 같은 단정 출력 금지.\n"
        "- 말풍선은 1~2개로 짧게 유지하고, 법률·권리관계·보증·금융 심사는 공식 경로(인터넷등기소·HUG 안심전세앱·대한법률구조공단 132·iM뱅크 공식 심사) 확인으로 연결한다.\n"
        "- handoff_cta 는 legal_aid 로 둔다."
    )


def step_security_checklist(
    cl_state: dict[str, Any] | None,
    user_text: str,
) -> tuple[dict[str, Any] | None, SecurityStep | None]:
    """iM꺽정 대화 턴에서 임대차 3문항 상태 전이와 응답 가이드를 계산한다."""
    text = user_text.strip()
    if not text or _PHISHING_OR_PRESET_RE.search(text):
        return cl_state, None

    active = bool(cl_state and cl_state.get("active") and cl_state.get("kind") == "lease")
    step = int(cl_state.get("step", 0)) if active else 0
    answers = dict(cl_state.get("answers", {})) if active else {}

    # 1) 직접 판정 질문 우선 차단 (근로계약 특약 질문 포함, 진행 중 임대차 체크리스트는 보존)
    if detect_verdict_question(text, active=active):
        active_step = step if active and 0 <= step < len(LEASE_ITEMS) else None
        demo = _verdict_turn(text, active_step=active_step)
        directive = _build_directive(
            "직접 판정 질문 차단 및 확인 기준 안내",
            f"확인 기준: {_criteria_for(text)} 진행 중인 체크리스트가 있다면 이어서 점검할 수 있다고 안내하라.",
        )
        return (cl_state if active else None), SecurityStep(
            directive=directive, demo_turn=demo,
        )

    if _NON_LEASE_RE.search(text):
        return cl_state, None

    # 2) 체크리스트 시작 / 처음부터 다시
    if detect_lease_start(text):
        new_state = {"kind": "lease", "step": 0, "answers": {}, "active": True}
        demo = _question_turn(0, restarted=True)
        directive = _build_directive(
            "임대차 체크리스트 1/3 질문",
            f"다음 1번 질문만 먼저 물어보고(답변 선택지: 확인했어 / 아직 안 봤어 / 잘 몰라), 한 번에 3개를 다 나열하지 마라: {LEASE_ITEMS[0].question}",
        )
        return new_state, SecurityStep(
            directive=directive, demo_turn=demo,
            checklist_add=demo.checklist_add,
        )

    # 3) 진행 중 재개 요청
    if active and detect_resume(text) and 0 <= step < len(LEASE_ITEMS):
        demo = _question_turn(step)
        directive = _build_directive(
            f"임대차 체크리스트 {step + 1}/3 재개",
            f"이어서 이 질문만 묻는다: {LEASE_ITEMS[step].question}",
        )
        return cl_state, SecurityStep(directive=directive, demo_turn=demo)

    # 4) 진행 중 답변 분류 → 다음 문항 또는 미확인 항목 정리
    if active and 0 <= step < len(LEASE_ITEMS):
        ans = classify_answer(text)
        if ans is None:
            return None, None
        answers[LEASE_ITEMS[step].id] = ans
        next_step = step + 1
        if next_step < len(LEASE_ITEMS):
            new_state = {"kind": "lease", "step": next_step, "answers": answers, "active": True}
            demo = _question_turn(next_step)
            directive = _build_directive(
                f"임대차 체크리스트 {next_step + 1}/3 질문",
                f"직전 응답({ans})을 짧게 수용한 뒤 다음 질문 1개만 묻는다: {LEASE_ITEMS[next_step].question}",
            )
            return new_state, SecurityStep(directive=directive, demo_turn=demo)

        demo, add = _summary_turn(answers)
        missing = [it for it in LEASE_ITEMS if answers.get(it.id) != "checked"]
        if missing:
            detail = (
                "미확인 항목만 추려 2말풍선으로 정리한다. "
                "말풍선1(직접 확인할 항목): " + ", ".join(it.check_point for it in missing)
                + " / 말풍선2(임대인·중개인 질문): " + " / ".join(it.ask_question for it in missing)
            )
        else:
            detail = "3항목 모두 확인했음을 짧게 인정하되, 자가점검만으로 안전·법적 효력이 보장되지 않으니 4대 공식 경로에서 재확인하라고 안내한다."
        return None, SecurityStep(
            directive=_build_directive("임대차 체크리스트 완료 요약", detail),
            demo_turn=demo, checklist_add=add,
        )

    return cl_state, None
