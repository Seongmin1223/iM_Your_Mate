"""금융 의사결정 시뮬레이터(월세 vs 전세 · 적금 해지 vs 예담대) 계산식 및 API 테스트."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.demo import DemoGenerator
from app.main import create_app
from app.products.calc import rent_vs_jeonse, savings_custom


def test_rent_vs_jeonse_deterministic_and_zero_loan_edge():
    r = rent_vs_jeonse(
        monthly_rent=500_000, current_deposit=10_000_000, target_deposit=200_000_000,
        own_cash=80_000_000, loan_rate=3.8, opportunity_rate=3.0,
        insurance_fee=400_000, moving_fee=1_200_000, months=24,
    )
    assert r.loan_needed == 120_000_000
    assert r.rent_opp_monthly == 25_000
    assert r.rent_monthly_total == 525_000
    assert r.jeonse_interest_monthly == 380_000
    assert r.jeonse_opp_monthly == 200_000
    assert r.jeonse_fee_monthly == round(1_600_000 / 24)
    assert r.diff_total == r.jeonse_total_cost - r.rent_total_cost

    # 자기자금이 목표 보증금 이상이면 필요 대출 0원
    r2 = rent_vs_jeonse(
        monthly_rent=500_000, current_deposit=0, target_deposit=100_000_000,
        own_cash=120_000_000, loan_rate=4.0, opportunity_rate=3.0,
        insurance_fee=0, moving_fee=0, months=12,
    )
    assert r2.loan_needed == 0 and r2.jeonse_interest_monthly == 0

    with pytest.raises(ValueError):
        rent_vs_jeonse(
            monthly_rent=500_000, current_deposit=0, target_deposit=100_000_000,
            own_cash=0, loan_rate=3.0, opportunity_rate=3.0,
            insurance_fee=0, moving_fee=0, months=0,
        )


def test_savings_custom_matches_catalog_example():
    r = savings_custom(
        monthly=300_000, months_paid=6, months_remaining=1,
        rate=4.5, cancel_rate=0.4, need=1_000_000, loan_rate=5.5, days=14,
    )
    assert r.balance == 1_800_000 and r.term_months == 7
    assert r.within_limit is True
    assert r.loss_if_cancel == r.maturity_interest - r.cancel_interest


def test_simulator_endpoints_and_page():
    app = create_app(settings=Settings(llm_provider="demo", session_backend="memory"), generator=DemoGenerator())
    client = TestClient(app)
    assert client.get("/simulator").status_code == 200
    assert client.get("/api/simulator/defaults").status_code == 200

    rj = client.post("/api/simulator/rent-vs-jeonse", json={"monthly_rent": 600_000}).json()
    assert rj["included_items"] and rj["excluded_items"] and "권유하지 않습니다" in rj["notice"]

    sv = client.post("/api/simulator/savings-vs-loan", json={"loan_rate": 6.2}).json()
    assert "담보대출금리" in sv["user_overridden_fields"]
