"""사전 입력(Pre-fill) 엔진: L6 목 뱅킹 데이터 + L5 기억 노트 + 대화/알림 슬롯 결합.

모든 자금 이동·한도조회·설정 실행 전에 각 필드가 '어디서 채워졌는지(기억 노트 / iM계좌 목업 / 대화 맥락 / 알림 조건)'
출처를 투명하게 보여주고, 사용자가 직접 수정·확인한 뒤 실행하도록 돕는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence

from ..schemas import MemoryNote, PrefillField, PrefillPayload, ToolName

_AMT_MAN_RE = re.compile(r"(\d{1,4})\s*만\s*원?")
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
    upcoming_rent_default: str = "500,000원"
    shortfall_default: str = "120,000원"
    credit_score_kcb: str = "812점 (데모)"
    unused_minus_limit: str = "500만 원 (미사용 약정)"
    fx_jpy_rate: str = "100엔 = 889원 (비대면 우대 데모)"


MOCK_BANK = MockBankSnapshot()


def _mem_map(notes: Sequence[MemoryNote]) -> dict[str, MemoryNote]:
    return {n.key: n for n in notes}


def _extract_amount(text: str) -> str | None:
    if m := _AMT_MAN_RE.search(text or ""):
        return f"{int(m.group(1)) * 10000:,}원"
    return None


def _f(key: str, label: str, value: str, source: str, source_label: str) -> PrefillField:
    return PrefillField(
        key=key, label=label, value=value,
        source=source,  # type: ignore[arg-type]
        source_label=source_label,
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
        inc = mem.get("profile.income_band")
        dep = mem.get("housing.deposit")
        reg = mem.get("profile.region")
        fields = [
            _f("income", "연 소득 (참고)", inc.value if inc else "직접 입력 필요",
               "memory_note" if inc else "mock_bank", "기억 노트" if inc else "직접 입력"),
            _f("deposit", "희망 보증금·자금", dep.value if dep else (chat_amt or "직접 입력 필요"),
               "memory_note" if dep else ("chat_context" if chat_amt else "mock_bank"),
               "기억 노트" if dep else ("대화 맥락" if chat_amt else "직접 입력")),
            _f("credit_score", "참고 신용점수", bank.credit_score_kcb, "mock_bank", "iM계좌(목업)"),
            _f("minus_limit", "보유 마통 약정(참고)", bank.unused_minus_limit, "mock_bank", "iM계좌(목업)"),
        ]
        if reg:
            fields.append(_f("region", "거주 지역", reg.value, "memory_note", "기억 노트"))
        return PrefillPayload(
            title="iM 원샷한도조회 사전 입력 (참고용)",
            fields=fields,
            disclaimer="사전 입력 값은 조회 편의를 위한 초안이며, 실제 한도·금리는 공식 원샷한도조회 심사 결과로 확정돼요.",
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
