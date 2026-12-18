"""L2 Intent & Risk 라우터.

문장은 직접 읽지 않고 signals.extract() 가 뽑은 신호(영역 점수·위험 단서)만 본다.

1차: 키워드 가중치 룰 (빠르고, 비용 0, 결과 설명 가능)
2차(실제 LLM 연결 시): 매 턴 LLM 분류기가 주 판단을 하고, 룰은 안전장치로 남는다.
     - 룰이 위험 신호(사기 피해·서명/클릭 직전)를 잡으면 LLM 판단과 상관없이 룰을 따른다.
     - LLM 호출이 실패하거나 느리면 룰 결과를 그대로 쓴다.

분야는 '역할 정리 및 분담 기획안(12.11)'의 4축 + 공통 일상 메이트를 따른다.
  A 빌리는 돈·신용(credit) / B 나가는 돈(spending) / C 모으는 돈(asset) / D 계약·사기 방어(security)
  일상 메이트: 순수 수다·용어 통역(smalltalk), 축의금·회비·충동소비·고정비(daily_money)
"""
from __future__ import annotations

from typing import Awaitable, Callable

from ..schemas import Domain, RouteDecision
from ..signals import Signals, extract

MIN_SCORE = 2.0  # 최고 점수가 이보다 낮으면 잡담으로 본다

# (이번 발화, 직전 대화 몇 줄) -> (분야, 확신도)
LlmClassifier = Callable[[str, str], Awaitable[tuple[Domain, float] | None]]

# 룰이 이걸 잡으면 LLM 판단보다 룰을 따른다 (위험 쪽은 놓치지 않는 게 우선)
SAFETY_TAGS = {"fraud_damage", "imminent"}


def _signals(s: Signals | str) -> Signals:
    return extract(s) if isinstance(s, str) else s


def rule_route(s: Signals | str) -> RouteDecision:
    s = _signals(s)
    ranked = sorted(s.scores.items(), key=lambda kv: kv[1], reverse=True)
    top_domain, top = ranked[0] if ranked else (Domain.SMALLTALK, 0.0)
    second = ranked[1][1] if len(ranked) > 1 else 0.0

    if top < MIN_SCORE:
        domain, conf = Domain.SMALLTALK, 0.5 if top == 0 else 0.4
    else:
        margin = (top - second) / top
        conf = min(1.0, top / 4) * (0.5 + 0.5 * margin)
        domain = top_domain

    risk: list[str] = []
    fraud = "fraud" in s.cues
    if s.fraud_damage:
        # '링크 눌렀어', '문자 보고 앱 깔았어' → 단서가 약해도 바로 D
        risk.append("fraud_damage")
        domain, conf = Domain.SECURITY, max(conf, 0.7)
    elif "imminent" in s.cues and (fraud or domain == Domain.SECURITY):
        risk.append("imminent")
        domain, conf = Domain.SECURITY, max(conf, 0.7)
    elif "term_question" in s.cues and domain != Domain.DAILY_MONEY:
        risk.append("term_explain")
        domain, conf = Domain.SMALLTALK, 0.6

    if fraud and domain == Domain.SECURITY and "fraud_damage" not in risk:
        risk.append("fraud_signal")
    if domain == Domain.CREDIT:
        risk.append("high_impact_credit")

    return RouteDecision(
        domain=domain,
        confidence=round(conf, 3),
        source="rule",
        scores={d.value: v for d, v in s.scores.items()},
        risk_tags=risk,
    )


async def route(
    s: Signals | str,
    *,
    classifier: LlmClassifier | None = None,
    context: str = "",
    mode: str = "always",
    llm_below: float = 0.55,
) -> RouteDecision:
    """mode=always: 매 턴 LLM 판단 / mode=fallback: 룰이 애매할 때만 LLM."""
    s = _signals(s)
    decision = rule_route(s)
    if classifier is None or SAFETY_TAGS & set(decision.risk_tags):
        return decision
    if mode == "fallback" and not (decision.scores and decision.confidence < llm_below):
        return decision
    try:
        result = await classifier(s.text, context)
    except Exception:
        result = None
    if not result:
        return decision
    domain, conf = result
    risk = [r for r in decision.risk_tags if r not in ("high_impact_credit", "fraud_signal", "term_explain")]
    if domain == Domain.SECURITY and "fraud" in s.cues:
        risk.append("fraud_signal")
    if domain == Domain.SMALLTALK and "term_explain" in decision.risk_tags:
        risk.append("term_explain")
    if domain == Domain.CREDIT:
        risk.append("high_impact_credit")
    return decision.model_copy(update={
        "domain": domain, "confidence": round(conf, 3), "source": "llm", "risk_tags": risk,
    })
