"""결정론적 금융 계산. 같은 입력이면 항상 같은 숫자가 나온다 (LLM 은 이 결과를 말로 옮기기만 한다).

모든 이자는 단리·세전 기준이다. 이자소득세는 화면에서 별도로 고지한다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class SavingsVsLoan:
    balance: int            # 지금까지 모은 돈
    monthly: int            # 월 납입액 (balance / months_paid)
    months_paid: int
    term_months: int
    rate: float             # 적금 금리 (연 %)
    cancel_rate: float      # 중도해지 이율 (연 %)
    maturity_interest: int  # 지금까지 넣은 돈을 만기까지 두면 받을 이자
    cancel_interest: int    # 지금 해지하면 받는 이자
    loss_if_cancel: int     # 해지로 줄어드는 이자
    need: int               # 급하게 필요한 돈
    days: int               # 필요한 기간
    loan_rate: float        # 예적금담보대출 금리 (연 %, 앱)
    loan_interest: int      # 대출 이자
    loan_limit: int         # 담보대출 한도 (잔액 × LTV)

    @property
    def within_limit(self) -> bool:
        return self.need <= self.loan_limit

    @property
    def saving_by_loan(self) -> int:
        """해지 대신 담보대출을 쓰면 아끼는 돈 (음수면 해지가 더 나음)."""
        return self.loss_if_cancel - self.loan_interest


def installment_interest(monthly: float, rate_pct: float, months_held: list[int]) -> float:
    """매달 같은 금액을 넣는 적금의 단리 이자. months_held[i] = i번째 납입분이 예치된 개월 수."""
    return monthly * rate_pct / 100 * sum(months_held) / 12


def savings_vs_loan(*, balance: int, need: int, days: int, term_months: int, rate: float,
                    cancel_rate: float, monthly_max: int, ltv: float, spread_app: float) -> SavingsVsLoan:
    if balance <= 0 or need <= 0 or days <= 0:
        raise ValueError("balance, need, days 는 양수여야 함")
    months_paid = min(term_months - 1, max(1, math.ceil(balance / monthly_max)))
    monthly = balance / months_paid
    # 만기까지 두면: 1회차는 term 개월, 2회차는 term-1 개월 ...
    maturity = installment_interest(monthly, rate, [term_months - i for i in range(months_paid)])
    # 지금 해지하면: 1회차는 months_paid 개월, ... 마지막 회차는 1개월
    cancel = installment_interest(monthly, cancel_rate, [months_paid - i for i in range(months_paid)])
    loan_rate = round(rate + spread_app, 2)
    loan_interest = need * loan_rate / 100 * days / 365
    return SavingsVsLoan(
        balance=balance, monthly=round(monthly), months_paid=months_paid, term_months=term_months,
        rate=rate, cancel_rate=cancel_rate,
        maturity_interest=round(maturity), cancel_interest=round(cancel),
        loss_if_cancel=round(maturity) - round(cancel),
        need=need, days=days, loan_rate=loan_rate, loan_interest=round(loan_interest),
        loan_limit=int(balance * ltv),
    )


@dataclass(frozen=True)
class MoimRate:
    balance_ok: bool
    auto_members: int
    base: float
    with_balance: float
    with_members: float
    best: float


def moim_rate(*, auto_members: int, base_rate: float, balance_bonus: float, member_bonus: float,
              member_bonus_max_count: int, balance: int | None = None,
              balance_min: int = 0, balance_max: int = 0) -> MoimRate:
    n = max(0, min(auto_members, member_bonus_max_count))
    balance_ok = balance is None or balance_min <= balance <= balance_max
    with_balance = round(base_rate + balance_bonus, 2)
    with_members = round(with_balance + member_bonus * n, 2)
    best = round(with_balance + member_bonus * member_bonus_max_count, 2)
    return MoimRate(balance_ok=balance_ok, auto_members=n, base=base_rate,
                    with_balance=with_balance, with_members=with_members, best=best)
