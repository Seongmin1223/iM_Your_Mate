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
class RentVsJeonse:
    months: int
    loan_needed: int
    rent_monthly_total: int
    rent_opp_monthly: int
    rent_total_cost: int
    jeonse_interest_monthly: int
    jeonse_opp_monthly: int
    jeonse_fee_monthly: int
    jeonse_monthly_total: int
    jeonse_total_cost: int
    diff_monthly: int       # 전세 - 월세 (양수면 전세 비용이 더 큼)
    diff_total: int


def rent_vs_jeonse(
    *,
    monthly_rent: int,
    current_deposit: int,
    target_deposit: int,
    own_cash: int,
    loan_rate: float,
    opportunity_rate: float,
    insurance_fee: int,
    moving_fee: int,
    months: int = 24,
) -> RentVsJeonse:
    """월세 유지 vs 전세 이동 비용 비교 (단리·세전·원금만기상환 예시)."""
    if months <= 0:
        raise ValueError("예상 거주기간(months)은 1개월 이상이어야 함")
    if min(monthly_rent, current_deposit, target_deposit, own_cash, insurance_fee, moving_fee) < 0:
        raise ValueError("금액 항목은 0 이상이어야 함")
    if loan_rate < 0 or opportunity_rate < 0:
        raise ValueError("금리 항목은 0 이상이어야 함")

    loan_needed = max(0, target_deposit - own_cash)
    rent_opp_monthly = current_deposit * opportunity_rate / 100 / 12
    rent_monthly_total = monthly_rent + rent_opp_monthly
    rent_total_cost = rent_monthly_total * months

    jeonse_interest_monthly = loan_needed * loan_rate / 100 / 12
    jeonse_opp_monthly = min(own_cash, target_deposit) * opportunity_rate / 100 / 12
    jeonse_fee_total = insurance_fee + moving_fee
    jeonse_fee_monthly = jeonse_fee_total / months
    jeonse_monthly_total = jeonse_interest_monthly + jeonse_opp_monthly + jeonse_fee_monthly
    jeonse_total_cost = jeonse_monthly_total * months

    return RentVsJeonse(
        months=months,
        loan_needed=round(loan_needed),
        rent_monthly_total=round(rent_monthly_total),
        rent_opp_monthly=round(rent_opp_monthly),
        rent_total_cost=round(rent_total_cost),
        jeonse_interest_monthly=round(jeonse_interest_monthly),
        jeonse_opp_monthly=round(jeonse_opp_monthly),
        jeonse_fee_monthly=round(jeonse_fee_monthly),
        jeonse_monthly_total=round(jeonse_monthly_total),
        jeonse_total_cost=round(jeonse_total_cost),
        diff_monthly=round(jeonse_monthly_total) - round(rent_monthly_total),
        diff_total=round(jeonse_total_cost) - round(rent_total_cost),
    )


def savings_custom(
    *,
    monthly: int,
    months_paid: int,
    months_remaining: int,
    rate: float,
    cancel_rate: float,
    need: int,
    loan_rate: float,
    days: int,
    ltv: float = 0.95,
) -> SavingsVsLoan:
    """사용자 조정 파라미터 기반 적금 중도해지 vs 예적금담보대출 비교 (단리·세전 예시)."""
    if min(monthly, months_paid, need, days) <= 0 or months_remaining < 0:
        raise ValueError("납입액·납입개월·필요자금·상환일수는 양수, 잔여기간은 0 이상이어야 함")
    balance = monthly * months_paid
    term_months = months_paid + months_remaining
    maturity = installment_interest(monthly, rate, [term_months - i for i in range(months_paid)])
    cancel = installment_interest(monthly, cancel_rate, [months_paid - i for i in range(months_paid)])
    loan_interest = need * loan_rate / 100 * days / 365
    return SavingsVsLoan(
        balance=balance,
        monthly=monthly,
        months_paid=months_paid,
        term_months=term_months,
        rate=rate,
        cancel_rate=cancel_rate,
        maturity_interest=round(maturity),
        cancel_interest=round(cancel),
        loss_if_cancel=round(maturity) - round(cancel),
        need=need,
        days=days,
        loan_rate=round(loan_rate, 2),
        loan_interest=round(loan_interest),
        loan_limit=int(balance * ltv),
    )
