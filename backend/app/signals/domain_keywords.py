"""영역(A~D·일상) 키워드 가중치. 라우터의 1차 룰 점수에 쓰인다."""
from __future__ import annotations

import re

from ..schemas import Domain

D = Domain
# 키워드 -> (분야, 가중치). 긴 키워드부터 소비하므로 '전세대출'은 '전세'로 이중 집계되지 않는다.
KEYWORDS: dict[str, tuple[Domain, float]] = {
    # A 대출·신용·주거자금
    "전세자금대출": (D.CREDIT, 4), "전세대출": (D.CREDIT, 4), "월세대출": (D.CREDIT, 3), "주택청약": (D.CREDIT, 4),
    "마이너스통장": (D.CREDIT, 3), "금리인하": (D.CREDIT, 3), "신용점수": (D.CREDIT, 3), "중도상환": (D.CREDIT, 3),
    "대출": (D.CREDIT, 3), "대환": (D.CREDIT, 3), "마통": (D.CREDIT, 3), "dsr": (D.CREDIT, 3), "청약": (D.CREDIT, 3),
    "버팀목": (D.CREDIT, 3), "디딤돌": (D.CREDIT, 3), "한도": (D.CREDIT, 2), "금리": (D.CREDIT, 2),
    "심사": (D.CREDIT, 2), "신용": (D.CREDIT, 2), "보증금": (D.CREDIT, 2), "이사": (D.CREDIT, 3), "자취방": (D.CREDIT, 1),
    "캐피탈": (D.CREDIT, 2), "전세": (D.CREDIT, 1), "할부": (D.CREDIT, 1),
    # B 소비·청년혜택·여행
    "여행자보험": (D.SPENDING, 4), "해외여행": (D.SPENDING, 4), "카드혜택": (D.SPENDING, 4), "마이태그": (D.SPENDING, 4),
    "세액공제": (D.SPENDING, 3), "연말정산": (D.SPENDING, 3), "청년월세": (D.SPENDING, 3), "제휴카드": (D.SPENDING, 3),
    "환전": (D.SPENDING, 4), "워홀": (D.SPENDING, 4), "dcc": (D.SPENDING, 4), "환율": (D.SPENDING, 3),
    "지원금": (D.SPENDING, 3), "이사비": (D.SPENDING, 3), "여행": (D.SPENDING, 3), "항공권": (D.SPENDING, 2),
    "교통비": (D.SPENDING, 2), "혜택": (D.SPENDING, 2), "실적": (D.SPENDING, 2), "카드값": (D.SPENDING, 3),
    "지출": (D.SPENDING, 2), "소비": (D.SPENDING, 2), "카드": (D.SPENDING, 1),
    # C 자산·저축·보험
    "예적금담보": (D.ASSET, 4), "중도해지": (D.ASSET, 4), "예담대": (D.ASSET, 4), "irp": (D.ASSET, 4),
    "isa": (D.ASSET, 4), "재예치": (D.ASSET, 3), "적금": (D.ASSET, 3), "주식": (D.ASSET, 3), "투자": (D.ASSET, 3),
    "펀드": (D.ASSET, 3), "etf": (D.ASSET, 3), "목돈": (D.ASSET, 3), "예금": (D.ASSET, 2), "해지": (D.ASSET, 2),
    "만기": (D.ASSET, 2), "연금": (D.ASSET, 2), "보험": (D.ASSET, 2), "파킹": (D.ASSET, 2), "저축": (D.ASSET, 2),
    # D 계약 검증·사기 방어·보안
    "전세사기": (D.SECURITY, 5), "보이스피싱": (D.SECURITY, 4), "명의도용": (D.SECURITY, 4), "근로계약": (D.SECURITY, 3),
    "연봉계약": (D.SECURITY, 3), "보증보험": (D.SECURITY, 3), "안전계좌": (D.SECURITY, 4), "대포통장": (D.SECURITY, 4),
    "지연이체": (D.SECURITY, 3), "이체한도": (D.SECURITY, 2), "확정일자": (D.SECURITY, 2), "전입신고": (D.SECURITY, 2),
    "계약서": (D.SECURITY, 3), "스미싱": (D.SECURITY, 4), "피싱": (D.SECURITY, 4), "특약": (D.SECURITY, 3),
    "근저당": (D.SECURITY, 3), "사기": (D.SECURITY, 3), "검찰": (D.SECURITY, 3), "해킹": (D.SECURITY, 3),
    "등기부": (D.SECURITY, 2), "집주인": (D.SECURITY, 2), "임대인": (D.SECURITY, 2), "금감원": (D.SECURITY, 2),
    "원격": (D.SECURITY, 2), "수상한": (D.SECURITY, 2), "의심": (D.SECURITY, 2), "가계약금": (D.SECURITY, 2),
    "링크": (D.SECURITY, 2), "서명": (D.SECURITY, 2), "보안": (D.SECURITY, 2), "택배": (D.SECURITY, 1),
    "문자": (D.SECURITY, 1), "도장": (D.SECURITY, 1), "중개사": (D.SECURITY, 1),
    # 공통 일상 메이트가 직접 처리하는 생활 속 돈 문제
    "축의금": (D.DAILY_MONEY, 4), "조의금": (D.DAILY_MONEY, 4), "부조금": (D.DAILY_MONEY, 4), "더치페이": (D.DAILY_MONEY, 4),
    "n빵": (D.DAILY_MONEY, 4), "살까": (D.DAILY_MONEY, 4), "지를까": (D.DAILY_MONEY, 4), "경조사": (D.DAILY_MONEY, 3),
    "모임통장": (D.DAILY_MONEY, 3), "데이트통장": (D.DAILY_MONEY, 3), "회비": (D.DAILY_MONEY, 3), "정산": (D.DAILY_MONEY, 3),
    "자동이체": (D.DAILY_MONEY, 3), "고정비": (D.DAILY_MONEY, 3), "잔액": (D.DAILY_MONEY, 3), "통장 괜찮": (D.DAILY_MONEY, 4), "나가는데": (D.DAILY_MONEY, 2),
    "사도 될까": (D.DAILY_MONEY, 3), "동호회": (D.DAILY_MONEY, 2), "용돈": (D.DAILY_MONEY, 2), "송금": (D.DAILY_MONEY, 2), "이체": (D.DAILY_MONEY, 2),
    "충동": (D.DAILY_MONEY, 2), "생활비": (D.DAILY_MONEY, 2), "월급": (D.DAILY_MONEY, 1),
}
_KEYWORD_RE = re.compile("|".join(re.escape(k) for k in sorted(KEYWORDS, key=len, reverse=True)))
# 키워드로 못 잡는 패턴형 신호 ('3박 4일' → 여행 예산)
PATTERNS: list[tuple[re.Pattern[str], Domain, float]] = [
    (re.compile(r"\d+\s*박\s*\d+\s*일"), D.SPENDING, 3),
]


def domain_scores(text: str) -> dict[Domain, float]:
    scores: dict[Domain, float] = {}
    for m in _KEYWORD_RE.finditer(text.lower()):
        domain, w = KEYWORDS[m.group(0)]
        scores[domain] = scores.get(domain, 0.0) + w
    for pattern, domain, w in PATTERNS:
        if pattern.search(text):
            scores[domain] = scores.get(domain, 0.0) + w
    return scores
