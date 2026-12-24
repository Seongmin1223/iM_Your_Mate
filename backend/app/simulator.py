"""결정론적 금융 의사결정 시뮬레이터 라우트 (/simulator).

- 모든 숫자는 products/calc.py 코드 계산식에서만 산출된다 (LLM 미사용).
- 공식 상품 기준표(catalog.yaml) 예시치와 사용자 변경 가정값을 구분해 반환한다.
- 가입·대출 유도 표현 없이 중립 비교 수치·포함/제외 항목만 제공한다.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .products.calc import rent_vs_jeonse, savings_custom
from .products.compare import load_products

CATALOG = load_products()

class RentJeonseInput(BaseModel):
    monthly_rent: int = Field(500_000, ge=0, le=50_000_000)
    current_deposit: int = Field(10_000_000, ge=0, le=2_000_000_000)
    target_deposit: int = Field(200_000_000, ge=0, le=3_000_000_000)
    own_cash: int = Field(80_000_000, ge=0, le=3_000_000_000)
    loan_rate: float = Field(3.8, ge=0.0, le=20.0)
    opportunity_rate: float = Field(3.0, ge=0.0, le=15.0)
    insurance_fee: int = Field(400_000, ge=0, le=20_000_000)
    moving_fee: int = Field(1_200_000, ge=0, le=50_000_000)
    months: int = Field(24, ge=1, le=120)


class SavingsCustomInput(BaseModel):
    monthly: int = Field(300_000, ge=10_000, le=50_000_000)
    months_paid: int = Field(6, ge=1, le=120)
    months_remaining: int = Field(1, ge=0, le=120)
    rate: float = Field(default_factory=lambda: float(CATALOG["savings"]["seven"]["rate"]), ge=0.0, le=20.0)
    cancel_rate: float = Field(default_factory=lambda: float(CATALOG["savings"]["seven"]["cancel_rate"]), ge=0.0, le=20.0)
    need: int = Field(default_factory=lambda: int(CATALOG["defaults"]["need"]), ge=10_000, le=200_000_000)
    loan_rate: float = Field(
        default_factory=lambda: round(
            float(CATALOG["savings"]["seven"]["rate"]) + float(CATALOG["deposit_loan"]["spread_app"]), 2
        ),
        ge=0.0, le=25.0,
    )
    days: int = Field(default_factory=lambda: int(CATALOG["defaults"]["days"]), ge=1, le=3650)


def install_simulator_routes(app: FastAPI, *, frontend_dir: Path) -> None:
    sim_html = frontend_dir / "simulator.html"

    @app.get("/simulator", include_in_schema=False)
    async def simulator_page():
        if not sim_html.is_file():
            return JSONResponse({"detail": "simulator.html 없음"}, status_code=404)
        return FileResponse(sim_html, headers={"Cache-Control": "no-store"})

    @app.get("/api/simulator/defaults")
    async def simulator_defaults() -> dict:
        seven = CATALOG["savings"]["seven"]
        dl = CATALOG["deposit_loan"]
        return {
            "basis_date": CATALOG["basis_date"],
            "basis_note": CATALOG["basis_note"],
            "tax_rate": CATALOG["tax_rate"],
            "savings": {
                "name": seven["name"],
                "monthly": int(seven["monthly_max"]),
                "months_paid": max(1, int(CATALOG["defaults"]["balance"]) // int(seven["monthly_max"])),
                "months_remaining": max(0, int(seven["term_months"]) - max(1, int(CATALOG["defaults"]["balance"]) // int(seven["monthly_max"]))),
                "rate": float(seven["rate"]),
                "cancel_rate": float(seven["cancel_rate"]),
                "need": int(CATALOG["defaults"]["need"]),
                "days": int(CATALOG["defaults"]["days"]),
                "loan_rate": round(float(seven["rate"]) + float(dl["spread_app"]), 2),
                "ltv": float(dl["ltv"]),
            },
            "rent_vs_jeonse": RentJeonseInput().model_dump(),
        }

    @app.post("/api/simulator/rent-vs-jeonse")
    async def calc_rent_vs_jeonse(req: RentJeonseInput) -> dict:
        r = rent_vs_jeonse(**req.model_dump())
        return {
            **asdict(r),
            "basis_label": "사용자 입력 가정값 기준 (단리·세전·만기일시상환 예시)",
            "included_items": ["월세", "대출 이자", "보증금·자기자금 기회비용", "보증보험료", "중개보수·이사비용(거주기간 균등 배분)"],
            "excluded_items": ["관리비·공과금", "월세 세액공제·청년지원금", "중도금리 변동·중도상환수수료", "실제 대출 심사 한도·승인 금리"],
            "notice": "예시 계산 결과이며 특정 주거 방식이나 대출 실행을 권유하지 않습니다. 실제 금리·한도는 공식 심사로 확인하세요.",
        }

    @app.post("/api/simulator/savings-vs-loan")
    async def calc_savings_vs_loan(req: SavingsCustomInput) -> dict:
        seven = CATALOG["savings"]["seven"]
        dl = CATALOG["deposit_loan"]
        std_loan_rate = round(float(seven["rate"]) + float(dl["spread_app"]), 2)
        r = savings_custom(**req.model_dump(), ltv=float(dl["ltv"]))
        overrides = []
        if req.rate != float(seven["rate"]):
            overrides.append("약정금리")
        if req.cancel_rate != float(seven["cancel_rate"]):
            overrides.append("중도해지이율")
        if req.loan_rate != std_loan_rate:
            overrides.append("담보대출금리")
        return {
            **asdict(r),
            "within_limit": r.within_limit,
            "saving_by_loan": r.saving_by_loan,
            "basis_date": CATALOG["basis_date"],
            "basis_note": CATALOG["basis_note"],
            "user_overridden_fields": overrides,
            "included_items": ["기존 납입분 만기 유지 예상 이자(단리·세전)", "중도해지 시 예상 이자(단리·세전)", "예적금담보대출 기간 이자"],
            "excluded_items": [f"이자소득세({CATALOG['tax_rate']}%)", "추가 납입 예정 회차 이자", "실제 보유 상품 약관별 우대조건·한도"],
            "notice": "세전 예시 계산이며 특정 선택지를 추천하지 않습니다. 실제 적용 금리·가능 한도는 보유 상품 약관과 앱 조회 화면에서 확인하세요.",
        }
