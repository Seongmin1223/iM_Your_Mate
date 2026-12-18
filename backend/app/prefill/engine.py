"""사전 입력(Pre-fill) 엔진: L6 목 뱅킹 데이터 + L5 기억 노트 + 대화/알림 슬롯 결합.

모든 자금 이동·한도조회·설정 실행 전에 각 필드가 '어디서 채워졌는지(기억 노트 / iM계좌 목업 / 대화 맥락 / 알림 조건)'
출처를 투명하게 보여주고, 사용자가 직접 수정·확인한 뒤 실행하도록 돕는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence

from ..schemas import MemoryNote, PrefillField, PrefillPayload, PrefillSuggestion, ToolName

_AMT_MAN_RE = re.compile(r"(\d{1,4})\s*만\s*원?")
_AMT_EOK_RE = re.compile(r"(\d)\s*억(?:\s*(\d{1,4})\s*천\s*만?)?")
_TERM_DAYS_RE = re.compile(r"(\d{1,2})\s*(주|일|개월|달)")
_RECIPIENT_RE = re.compile(r"(엄마|아빠|어머니|아버지|형|누나|오빠|언니|동생|친구|집주인|총무)(?:한테|에게|께)")
_MEMBER_COUNT_RE = re.compile(r"(\d{1,2})\s*명")


@dataclass(frozen=True)
class MockBankSnapshot:
    """프론트엔드 홈 화면(index.html)의 데모 계좌·카드 수치와 일치하는 목 뱅킹 프로필."""
    main_account: str = "저축예금(iM스마트통장)(4821)"
    main_balance_krw: int = 1_284_500
    moim_account: str = "모임통장 우리끼리(1102)"
    moim_balance_krw: int = 320_000
    moim_members: str = "15명"
    moim_dues: str = "30,000원"
    external_account: str = "오픈뱅킹 타행 통장(3309)"
    external_balance_krw: int = 850_000
    emergency_box: str = "iM 비상금박스"
    emergency_box_balance_krw: int = 450_000
    savings_product: str = "iM 세븐적금(7개월)"
    savings_balance_krw: int = 1_800_000
    savings_rate_label: str = "약정 연 4.05~4.50% 예시"
    upcoming_rent_default: str = "500,000원"
    shortfall_default: str = "120,000원"
    credit_score_kcb: str = "812점 (데모)"
    unused_minus_limit: str = "500만 원 (미사용 약정)"
    fx_jpy_rate: str = "100엔 = 889원 (비대면 우대 데모)"


MOCK_BANK = MockBankSnapshot()


def _mem_map(notes: Sequence[MemoryNote]) -> dict[str, MemoryNote]:
    return {n.key: n for n in notes}


def _find_note(
    notes: Sequence[MemoryNote],
    exact_key: str,
    keywords: Sequence[str] = (),
) -> MemoryNote | None:
    """정확한 key 우선 조회 후, LLM이 다른 key로 저장한 기억 노트도 summary/key 키워드로 매칭."""
    for n in reversed(notes):
        if n.key == exact_key:
            return n
    if keywords:
        for n in reversed(notes):
            hay = f"{n.key} {n.summary} {n.value}".lower()
            if any(k.lower() in hay for k in keywords):
                return n
    return None


def _note_val(note: MemoryNote | None) -> str:
    if not note:
        return ""
    return (note.value or note.summary).strip()


def _extract_amount(text: str) -> str | None:
    if m := _AMT_MAN_RE.search(text or ""):
        return f"{int(m.group(1)) * 10000:,}원"
    return None


def _extract_eok_amount(text: str) -> str | None:
    if m := _AMT_EOK_RE.search(text or ""):
        eok = int(m.group(1))
        cheon = int(m.group(2)) if m.group(2) else 0
        return f"{eok}억 {cheon}천만 원" if cheon else f"{eok}억 원"
    return None


def _extract_term(text: str) -> str | None:
    if m := _TERM_DAYS_RE.search(text or ""):
        n, unit = int(m.group(1)), m.group(2)
        if unit == "주":
            return f"{n * 7}일 ({n}주)"
        if unit == "달":
            return f"{n}개월"
        return f"{n}{unit}"
    return None


def _s(value: str, hint: str = "", source: str = "mock_bank", source_label: str = "") -> PrefillSuggestion:
    return PrefillSuggestion(
        value=value, hint=hint,
        source=source,  # type: ignore[arg-type]
        source_label=source_label,
    )


def _f(
    key: str,
    label: str,
    value: str,
    source: str,
    source_label: str,
    *,
    placeholder: str = "",
    suggestions: Sequence[PrefillSuggestion] = (),
    required: bool = True,
) -> PrefillField:
    return PrefillField(
        key=key, label=label, value=value,
        source=source,  # type: ignore[arg-type]
        source_label=source_label,
        placeholder=placeholder,
        suggestions=list(suggestions),
        required=required,
    )


def build_prefill(
    tool_name: ToolName,
    *,
    memory_notes: Sequence[MemoryNote] = (),
    user_text: str = "",
    slots: Mapping[str, str] | None = None,
    bank: MockBankSnapshot = MOCK_BANK,
) -> PrefillPayload | None:
    """실행 도구별 사전 입력 필드 목록을 생성한다. 우선순위: 알림 슬롯 > 기억 노트 / 대화 > 목 계좌."""
    if tool_name == "none":
        return None
    mem = _mem_map(memory_notes)
    sl = dict(slots or {})
    chat_amt = _extract_amount(user_text)

    if tool_name == "quick_transfer":
        recip_m = _RECIPIENT_RE.search(user_text or "")
        if recip_m:
            recipient = _f("recipient", "받는 분", recip_m.group(1), "chat_context", "대화 맥락")
        elif "schedule.event" in mem:
            recipient = _f("recipient", "받는 분", "결혼식 친구 (직접 확인)", "memory_note", "기억 노트")
        else:
            recipient = _f("recipient", "받는 분", "받는 분 선택 필요", "mock_bank", "iM계좌(목업)")

        if chat_amt:
            amount = _f("amount", "송금 금액", chat_amt, "chat_context", "대화 맥락")
        elif "amount" in sl:
            amount = _f("amount", "송금 금액", sl["amount"], "trigger_slot", "알림 조건")
        else:
            amount = _f("amount", "송금 금액", "50,000원", "mock_bank", "기본 추천")

        memo_val = sl.get("memo") or (
            "결혼 진심으로 축하해!" if ("축의금" in user_text or "schedule.event" in mem) else "메이트 퀵이체"
        )
        memo_src = "trigger_slot" if "memo" in sl else ("memory_note" if "schedule.event" in mem else "chat_context")
        memo_lbl = {"trigger_slot": "알림 조건", "memory_note": "기억 노트", "chat_context": "대화 맥락"}[memo_src]
        return PrefillPayload(
            title="원탭 퀵이체 사전 입력",
            fields=[
                _f("from_account", "출금 계좌", f"{bank.main_account} · 잔액 {bank.main_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)"),
                recipient,
                amount,
                _f("memo", "받는 분 통장 표기", memo_val, memo_src, memo_lbl),
            ],
        )

    if tool_name == "moim_account":
        club_note = mem.get("spending.moim")
        dues = sl.get("dues") or chat_amt or bank.moim_dues
        dues_src = "trigger_slot" if "dues" in sl else ("chat_context" if chat_amt else "mock_bank")
        dues_lbl = {"trigger_slot": "알림 조건", "chat_context": "대화 맥락", "mock_bank": "iM계좌(목업)"}[dues_src]
        m_cnt = _MEMBER_COUNT_RE.search(user_text or "")
        members = f"{m_cnt.group(1)}명" if m_cnt else bank.moim_members
        return PrefillPayload(
            title="AI 모임통장 · 회비 정산 사전 입력",
            fields=[
                _f("account", "연결 모임통장", f"{bank.moim_account} · 잔액 {bank.moim_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)"),
                _f("moim_name", "모임 이름", club_note.value if club_note else "우리끼리 모임",
                   "memory_note" if club_note else "mock_bank", "기억 노트" if club_note else "iM계좌(목업)"),
                _f("dues", "1인 회비", dues, dues_src, dues_lbl),
                _f("members", "대상 인원", members, "chat_context" if m_cnt else "mock_bank",
                   "대화 맥락" if m_cnt else "iM계좌(목업)"),
            ],
        )

    if tool_name == "emergency_box_save":
        amt = chat_amt or "180,000원"
        return PrefillPayload(
            title="비상금박스 '참았음 저축' 사전 입력",
            fields=[
                _f("from_account", "출금 계좌", f"{bank.main_account} · 잔액 {bank.main_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)"),
                _f("to_box", "입금 대상", f"{bank.emergency_box} · 현재 {bank.emergency_box_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)"),
                _f("amount", "저축 금액", amt, "chat_context" if chat_amt else "mock_bank",
                   "대화 맥락" if chat_amt else "기본 추천"),
                _f("memo", "저축 메모", "참았음 저축", "chat_context", "대화 맥락"),
            ],
        )

    if tool_name == "balance_fill":
        rent_note = mem.get("housing.rent_amount")
        day_note = mem.get("housing.rent_day")
        shortfall = sl.get("short") or bank.shortfall_default
        bill_desc = (
            f"월세 {rent_note.value}" + (f" ({day_note.value})" if day_note else "")
            if rent_note else f"예정 출금(월세 {sl.get('rent', bank.upcoming_rent_default)} + 카드값)"
        )
        return PrefillPayload(
            title="오픈뱅킹 잔액 채우기 사전 입력",
            fields=[
                _f("to_account", "입금 계좌", f"{bank.main_account} · 잔액 {bank.main_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)"),
                _f("from_account", "출금 타행 계좌", f"{bank.external_account} · 잔액 {bank.external_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)"),
                _f("amount", "채울 금액", shortfall, "trigger_slot" if "short" in sl else "mock_bank",
                   "알림 조건" if "short" in sl else "iM계좌(목업)"),
                _f("schedule", "출금 예정 내역", bill_desc,
                   "memory_note" if rent_note else "mock_bank", "기억 노트" if rent_note else "iM계좌(목업)"),
            ],
        )

    if tool_name == "set_goal":
        goal_note = mem.get("goal.saving_target")
        target_val = goal_note.value if goal_note else (chat_amt or "6개월 / 300만 원")
        target_src = "memory_note" if goal_note else ("chat_context" if chat_amt else "mock_bank")
        target_lbl = {"memory_note": "기억 노트", "chat_context": "대화 맥락", "mock_bank": "기본 추천"}[target_src]
        payday_note = mem.get("schedule.payday")
        return PrefillPayload(
            title="목표 적금 설정 사전 입력",
            fields=[
                _f("product", "추천 구조", bank.savings_product, "mock_bank", "iM계좌(목업)"),
                _f("from_account", "자동이체 계좌", bank.main_account, "mock_bank", "iM계좌(목업)"),
                _f("target", "목표 기간·금액", target_val, target_src, target_lbl),
                _f("transfer_day", "자동이체 희망일", payday_note.value if payday_note else "매달 25일 (급여일 다음 날 권장)",
                   "memory_note" if payday_note else "mock_bank", "기억 노트" if payday_note else "기본 추천"),
            ],
        )

    if tool_name == "oneshot_limit_check":
        inc = _find_note(memory_notes, "profile.income_band", ("income", "salary", "연봉", "소득"))
        dep = _find_note(memory_notes, "housing.deposit", ("deposit", "보증금", "전세금"))
        reg = _find_note(memory_notes, "profile.region", ("region", "거주", "지역"))
        inc_val = _note_val(inc)
        dep_val = _note_val(dep) or _extract_eok_amount(user_text) or chat_amt or ""
        dep_src = "memory_note" if dep else ("chat_context" if dep_val else "mock_bank")
        dep_lbl = "기억 노트" if dep else ("대화 맥락" if dep_val else "직접 선택")
        fields = [
            _f("income", "연 소득 (참고)", inc_val,
               "memory_note" if inc_val else "mock_bank", "기억 노트" if inc_val else "직접 선택",
               placeholder="연 소득 구간을 입력하거나 고르세요",
               suggestions=[
                   *([_s(inc_val, "기억 노트 저장값", "memory_note", "기억 노트")] if inc_val else []),
                   _s("3,500만 원", "사회초년생 평균 구간", "mock_bank", "추천 구간"),
                   _s("5,000만 원", "3년 차 직장인 구간", "mock_bank", "추천 구간"),
               ]),
            _f("deposit", "희망 보증금·자금", dep_val, dep_src, dep_lbl,
               placeholder="필요 금액을 입력하거나 고르세요",
               suggestions=[
                   *([_s(_note_val(dep), "기억 노트 저장값", "memory_note", "기억 노트")] if dep else []),
                   _s("1억 5,000만 원", "청년 원룸·오피스텔 평균", "mock_bank", "추천 예시"),
                   _s("2억 원", "청년 전세 보증금 구간", "mock_bank", "추천 예시"),
                   _s("3,000만 원", "생활·신용 자금 조회", "mock_bank", "추천 예시"),
               ]),
            _f("credit_score", "참고 신용점수", bank.credit_score_kcb, "mock_bank", "iM계좌(목업)",
               suggestions=[_s(bank.credit_score_kcb, "마이데이터 참고값", "mock_bank", "iM계좌(목업)")]),
            _f("minus_limit", "보유 마통 약정(참고)", bank.unused_minus_limit, "mock_bank", "iM계좌(목업)",
               suggestions=[
                   _s(bank.unused_minus_limit, "현재 보유 약정", "mock_bank", "iM계좌(목업)"),
                   _s("0원 (해지 예정)", "한도 정리 시뮬레이션", "chat_context", "비교 옵션"),
               ]),
        ]
        if reg:
            fields.append(_f("region", "거주 지역", _note_val(reg), "memory_note", "기억 노트"))
        return PrefillPayload(
            title="iM 원샷한도조회 사전 입력 (참고용)",
            fields=fields,
            disclaimer="사전 입력 값은 조회 편의를 위한 초안이며, 실제 한도·금리는 공식 원샷한도조회 심사 결과로 확정돼요.",
            scope_ai="상담·기억 노트 기반 조회 조건 초안 입력 (빈칸 자동완성 · 수정 가능)",
            scope_user="개인신용정보 조회 동의 · 본인 인증 · 은행 코어 한도·금리 확정",
            confirm_label="공식 원샷한도조회로 넘기기 (데모)",
        )

    if tool_name == "jeonse_loan_apply":
        inc = _find_note(memory_notes, "profile.income_band", ("income", "salary", "연봉", "소득"))
        dep = _find_note(memory_notes, "housing.deposit", ("deposit", "보증금", "전세금"))
        inc_val = _note_val(inc)
        dep_val = _note_val(dep) or _extract_eok_amount(user_text) or ""
        dep_src = "memory_note" if dep else ("chat_context" if dep_val else "mock_bank")
        dep_lbl = "기억 노트" if dep else ("대화 맥락" if dep_val else "직접 선택")
        return PrefillPayload(
            title="iM 무방문전세대출 사전 입력 초안",
            fields=[
                _f("product_track", "상품 경로 선택", "", "mock_bank", "직접 선택",
                   placeholder="원하는 상품 경로를 선택하세요",
                   suggestions=[
                       _s("iM 무방문전세대출 (HF · 보증금 80~90% 최대 2.2억)", "비대면 즉시 완결", "mock_bank", "비대면 즉시"),
                       _s("iM 무방문전세대출 (SGI · 아파트 최대 5억)", "고액 보증금 비대면", "mock_bank", "비대면 고액"),
                       _s("청년 버팀목 기금 (기금e든든 + 지점 방문)", "요건 충족 시 최저금리 우선 비교", "chat_context", "정책기금 비교"),
                   ]),
                _f("deposit", "임차 보증금", dep_val, dep_src, dep_lbl,
                   placeholder="임차 보증금을 입력하거나 고르세요",
                   suggestions=[
                       *([_s(_note_val(dep), "기억 노트 저장값", "memory_note", "기억 노트")] if dep else []),
                       _s("1억 5,000만 원", "2030 원룸·투룸 예시", "mock_bank", "추천 예시"),
                       _s("2억 원", "청년 전세 주요 구간", "mock_bank", "추천 예시"),
                   ]),
                _f("loan_amount", "희망 대출 금액", chat_amt or "", "chat_context" if chat_amt else "mock_bank",
                   "대화 맥락" if chat_amt else "직접 선택",
                   placeholder="희망 대출액을 입력하거나 고르세요",
                   suggestions=[
                       _s("1억 2,000만 원", "보증금 1.5억의 80% 이내", "mock_bank", "추천 예시"),
                       _s("1억 6,000만 원", "보증금 2억의 80% 이내", "mock_bank", "추천 예시"),
                   ]),
                _f("income", "연 소득 (참고)", inc_val,
                   "memory_note" if inc_val else "mock_bank", "기억 노트" if inc_val else "직접 선택",
                   placeholder="연 소득을 입력하거나 고르세요",
                   suggestions=[
                       *([_s(inc_val, "기억 노트 저장값", "memory_note", "기억 노트")] if inc_val else []),
                       _s("3,500만 원", "청년 버팀목·일반 비교 구간", "mock_bank", "추천 구간"),
                       _s("5,000만 원", "일반 직장인 구간", "mock_bank", "추천 구간"),
                   ]),
                _f("move_in_date", "잔금 예정일", "", "mock_bank", "직접 선택",
                   placeholder="잔금 예정일을 입력하거나 고르세요", required=False,
                   suggestions=[
                       _s("다음 달 말 (약 30일 후)", "임대차 잔금 D-30", "mock_bank", "추천 일정"),
                       _s("2개월 후", "이사 사전 한도 확인", "mock_bank", "추천 일정"),
                       _s("일정 미정 · 한도 먼저 확인", "사전 가조회용", "chat_context", "선택 옵션"),
                   ]),
            ],
            disclaimer="AI기본법 고영향 AI 경계에 따라 확정 금리·한도 산출과 승인은 은행 공식 심사 엔진에서만 이뤄져요.",
            scope_ai="상품 경로·보증금·소득 초안 입력 (빈칸 자동완성 · 모든 항목 수정 가능)",
            scope_user="보증기관(HF/SGI) 심사 · 신용조회 동의 · 임대차계약서 진위확인 · 전자서명",
            confirm_label="공식 전세대출 심사 화면으로 (데모)",
            consent_text="초안 항목을 직접 확인·선택했으며, 공식 심사 화면으로 이동할게요.",
        )

    if tool_name == "deposit_collateral_loan":
        all_man = _AMT_MAN_RE.findall(user_text or "")
        amt = f"{int(all_man[-1]) * 10000:,}원" if all_man else "1,000,000원"
        amt_src = "chat_context" if all_man else "mock_bank"
        amt_lbl = "대화 맥락" if chat_amt else "예시 제안"
        term = _extract_term(user_text) or "14일 (2주)"
        term_src = "chat_context" if _extract_term(user_text) else "mock_bank"
        term_lbl = "대화 맥락" if _extract_term(user_text) else "예시 제안"
        return PrefillPayload(
            title="iM 예적금담보대출 사전 입력 초안",
            fields=[
                _f("collateral", "담보 대상 적금·예금",
                   f"{bank.savings_product} · 납입 {bank.savings_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)",
                   suggestions=[
                       _s(f"{bank.savings_product} · 납입 {bank.savings_balance_krw:,}원", "현재 보유 적금 (담보 95% 이내)", "mock_bank", "iM계좌(목업)"),
                       _s("iM 정기예금(1년) · 잔액 5,000,000원", "보유 예금 예시", "mock_bank", "iM계좌(목업)"),
                   ]),
                _f("loan_amount", "희망 대출 금액", amt, amt_src, amt_lbl,
                   placeholder="필요 금액을 입력하거나 고르세요",
                   suggestions=[
                       _s("1,000,000원", "14일 단기 급전 예시", "chat_context", "대화 맥락"),
                       _s("500,000원", "소액 단기 자금", "mock_bank", "추천 금액"),
                       _s("1,710,000원", "납입액 180만 원의 95% 한도", "mock_bank", "최대 한도"),
                   ]),
                _f("expected_term", "예상 이용 기간", term, term_src, term_lbl,
                   placeholder="이용 기간을 입력하거나 고르세요",
                   suggestions=[
                       _s("14일 (2주)", "앱 +1.0%p 기준 이자 약 2,000원대", "chat_context", "단기 추천"),
                       _s("30일 (1개월)", "만기일까지 단기 브릿지", "mock_bank", "추천 기간"),
                   ]),
                _f("repay_type", "상환 방식 선택", "", "mock_bank", "직접 선택",
                   placeholder="상환 방식을 선택하세요",
                   suggestions=[
                       _s("만기일시상환 (중도상환수수료 0원 · 앱 +1.0%p)", "단기 상환 유리 · 창구 대비 0.2%p 우대", "mock_bank", "추천 방식"),
                       _s("수시상환·통장대출 방식 (+2.0%p)", "필요한 날만 수시 인출", "mock_bank", "비교 옵션"),
                   ]),
                _f("deposit_account", "입금 받을 계좌",
                   f"{bank.main_account} · 잔액 {bank.main_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)",
                   suggestions=[
                       _s(f"{bank.main_account} · 잔액 {bank.main_balance_krw:,}원", "주거래 입출금 계좌", "mock_bank", "iM계좌(목업)"),
                       _s(f"{bank.emergency_box} · 현재 {bank.emergency_box_balance_krw:,}원", "비상금 파킹 계좌", "mock_bank", "iM계좌(목업)"),
                   ]),
            ],
            disclaimer="적용 금리(약정이율+앱 1.0%p)와 미상환 시 만기 예적금 상계 조건은 공식 신청 화면에서 반드시 확인해 주세요.",
            scope_ai="보유 적금·희망 금액·입금 계좌 초안 채움 (클릭해 수정 · 상환방식 직접 선택)",
            scope_user="확정 금리·담보 설정·상계 조건 확인 · 약관 동의 · 본인 인증 실행",
            confirm_label="공식 예적금담보대출 신청으로 (데모)",
            consent_text="가산금리 및 만기 상계 안내를 확인했고, 공식 신청 화면으로 이동할게요.",
        )

    if tool_name == "fx_exchange":
        travel = mem.get("goal.travel")
        budget = mem.get("goal.travel_budget")
        amount = sl.get("budget") or (budget.value if budget else None) or chat_amt or "50만 원"
        amount_src = (
            "trigger_slot" if "budget" in sl else ("memory_note" if budget else ("chat_context" if chat_amt else "mock_bank"))
        )
        amount_lbl = {"trigger_slot": "알림 조건", "memory_note": "기억 노트", "chat_context": "대화 맥락", "mock_bank": "기본 추천"}[amount_src]
        rate_str = f"100엔 = {sl['rate']}원" if "rate" in sl else bank.fx_jpy_rate
        return PrefillPayload(
            title="비대면 외화 환전 사전 입력",
            fields=[
                _f("from_account", "출금 계좌", f"{bank.main_account} · 잔액 {bank.main_balance_krw:,}원",
                   "mock_bank", "iM계좌(목업)"),
                _f("currency", "대상 통화 · 환율", f"JPY (엔화) · {rate_str}",
                   "trigger_slot" if "rate" in sl else "mock_bank", "알림 조건" if "rate" in sl else "iM계좌(목업)"),
                _f("budget", "환전 예산", amount, amount_src, amount_lbl),
                _f("trip", "여행 일정", travel.value if travel else "해외여행 (일정 직접 확인)",
                   "memory_note" if travel else "mock_bank", "기억 노트" if travel else "직접 입력"),
            ],
        )

    return None
