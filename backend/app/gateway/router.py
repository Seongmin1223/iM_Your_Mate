"""L2 Intent & Risk 라우터.

1차: 키워드 가중치 룰 (빠르고, 비용 0, 결과 설명 가능)
2차(실제 LLM 연결 시): 매 턴 LLM 분류기가 주 판단을 하고, 룰은 안전장치로 남는다.
     - 룰이 위험 신호(사기 피해·서명/클릭 직전)를 잡으면 LLM 판단과 상관없이 룰을 따른다.
     - LLM 호출이 실패하거나 느리면 룰 결과를 그대로 쓴다.

분야는 '역할 정리 및 분담 기획안(12.11)'의 4축 + 공통 일상 메이트를 따른다.
  A 빌리는 돈·신용(credit) / B 나가는 돈(spending) / C 모으는 돈(asset) / D 계약·사기 방어(security)
  일상 메이트: 순수 수다·용어 통역(smalltalk), 축의금·회비·충동소비·고정비(daily_money)
"""
from __future__ import annotations

import re
from typing import Awaitable, Callable

from ..schemas import Domain, RouteDecision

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
    "전세사기": (D.SECURITY, 5), "보이스피싱": (D.SECURITY, 4), "명의도용": (D.SECURITY, 4), "임대차": (D.SECURITY, 3), "근로계약": (D.SECURITY, 3),
    "연봉계약": (D.SECURITY, 3), "보증보험": (D.SECURITY, 3), "안전계좌": (D.SECURITY, 4), "대포통장": (D.SECURITY, 4),
    "지연이체": (D.SECURITY, 3), "이체한도": (D.SECURITY, 2), "확정일자": (D.SECURITY, 2), "전입신고": (D.SECURITY, 2),
    "계약서": (D.SECURITY, 3), "특이사항": (D.SECURITY, 3), "스미싱": (D.SECURITY, 4), "피싱": (D.SECURITY, 4), "특약": (D.SECURITY, 3),
    "근저당": (D.SECURITY, 3), "사기": (D.SECURITY, 3), "검찰": (D.SECURITY, 3), "해킹": (D.SECURITY, 3),
    "등기부": (D.SECURITY, 2), "집주인": (D.SECURITY, 2), "임대인": (D.SECURITY, 2), "금감원": (D.SECURITY, 2),
    "원격": (D.SECURITY, 2), "수상한": (D.SECURITY, 2), "의심": (D.SECURITY, 2), "가계약금": (D.SECURITY, 2),
    "링크": (D.SECURITY, 2), "서명": (D.SECURITY, 2), "보안": (D.SECURITY, 2), "택배": (D.SECURITY, 1),
    "문자": (D.SECURITY, 1), "도장": (D.SECURITY, 1), "중개사": (D.SECURITY, 1),
    # 공통 일상 메이트가 직접 처리하는 생활 속 돈 문제
    "축의금": (D.DAILY_MONEY, 4), "조의금": (D.DAILY_MONEY, 4), "부조금": (D.DAILY_MONEY, 4), "더치페이": (D.DAILY_MONEY, 4),
    "n빵": (D.DAILY_MONEY, 4), "엔빵": (D.DAILY_MONEY, 4), "살까": (D.DAILY_MONEY, 4), "지를까": (D.DAILY_MONEY, 4), "경조사": (D.DAILY_MONEY, 3),
    "모임통장": (D.DAILY_MONEY, 3), "데이트통장": (D.DAILY_MONEY, 3), "회비": (D.DAILY_MONEY, 3), "정산": (D.DAILY_MONEY, 3),
    "자동이체": (D.DAILY_MONEY, 3), "고정비": (D.DAILY_MONEY, 3), "잔액": (D.DAILY_MONEY, 3), "통장 괜찮": (D.DAILY_MONEY, 4), "나가는데": (D.DAILY_MONEY, 2),
    "사도 될까": (D.DAILY_MONEY, 3), "동호회": (D.DAILY_MONEY, 2), "용돈": (D.DAILY_MONEY, 3), "송금": (D.DAILY_MONEY, 3), "이체": (D.DAILY_MONEY, 3),
    "보내줘": (D.DAILY_MONEY, 3), "보내 줘": (D.DAILY_MONEY, 3), "부쳐줘": (D.DAILY_MONEY, 3), "부쳐 줘": (D.DAILY_MONEY, 3),
    "입금해": (D.DAILY_MONEY, 3), "비상금박스": (D.DAILY_MONEY, 3), "참았음": (D.DAILY_MONEY, 3), "참았어": (D.DAILY_MONEY, 3),
    "채워줘": (D.DAILY_MONEY, 3), "채워 줘": (D.DAILY_MONEY, 3), "통장 쪼개기": (D.DAILY_MONEY, 4), "쪼개줘": (D.DAILY_MONEY, 3),
    "빼놔줘": (D.DAILY_MONEY, 3), "모아줘": (D.DAILY_MONEY, 3), "짠테크": (D.DAILY_MONEY, 3), "구독료": (D.DAILY_MONEY, 3),
    "정기결제": (D.DAILY_MONEY, 3), "관리비": (D.DAILY_MONEY, 3), "공과금": (D.DAILY_MONEY, 3), "전기세": (D.DAILY_MONEY, 3), "가스비": (D.DAILY_MONEY, 3),
    "충동": (D.DAILY_MONEY, 2), "생활비": (D.DAILY_MONEY, 2), "월급": (D.DAILY_MONEY, 2),
}
_KEYWORD_RE = re.compile("|".join(re.escape(k) for k in sorted(KEYWORDS, key=len, reverse=True)))
# 키워드로 못 잡는 패턴형 신호 ('3박 4일' → 여행 예산, '엄마한테 만원 보내줘' / '월세 내줘' / '커피 참았어' → 일상 금융)
PATTERNS: list[tuple[re.Pattern[str], Domain, float]] = [
    (re.compile(r"\d+\s*박\s*\d+\s*일"), D.SPENDING, 3),
    (re.compile(r"(?:한테|에게|께).{0,16}(?:보내|송금|이체|부쳐|입금)"), D.DAILY_MONEY, 4),
    (re.compile(r"(?:만\s*원|천\s*원|\d[\d,]*\s*원).{0,12}(?:보내|송금|이체|부쳐|입금|넣어|저축|모아|빼놔|내줘)"), D.DAILY_MONEY, 3),
    (re.compile(r"(?:월세|관리비|공과금|전기세|가스비|수도세).{0,10}(?:보내|이체|송금|내줘|납부|부쳐)"), D.DAILY_MONEY, 4),
    (re.compile(r"(?:커피|배달|야식|치킨|택시|쇼핑).{0,12}(?:참았|안\s*먹|안\s*시켰|안\s*샀|아꼈)"), D.DAILY_MONEY, 4),
    (re.compile(r"(?:매달|매월|월급날).{0,16}(?:자동이체|적금|저축|넣어|이체)"), D.DAILY_MONEY, 4),
]

# 사기 단서 (계약 검증 키워드와 구분) + 이미 피해가 난 정황
_FRAUD_RE = re.compile(r"(피싱|피씽|스미싱|사기|링크|문자|검찰|금감원|안전계좌|원격|대포통장|택배|해킹|명의도용|수상|의심)")
# 받침 ㅆ→ㅅ 같은 흔한 오타도 잡는다 (당햇, 눌럿, 보냇 …)
_DAMAGE_RE = re.compile(
    r"(보[냈냇]|송금[했햇]|이체[했햇]|입금[했햇]|깔[았앗]|설치[했햇]|눌[렀럿]|클릭[했햇]|알려[줬줫]|넘겨[줬줫]"
    r"|당[했햇한]|털[렸릿]|뜯[겼깃]|빼[갔갓]|빠져나[갔갓])")
# 사기 키워드가 없어도 그 자체로 피해 정황인 표현
_STRONG_DAMAGE_RE = re.compile(r"(털렸|해킹당|모르는\s*(출금|결제|이체)|내가 안 한\s*(출금|결제|이체))")
# 서명·클릭 '직전' 신호 → D 제안을 긴급으로
_IMMINENT_RE = re.compile(r"(눌러도|클릭해도|사인해도|서명해도|도장 찍어도|사인할까|서명할까|찍을까|계약해도|계약할까|보내도 [돼되]|입금해도)")
# 금융 용어 통역 ('DSR이 뭐야?') → 일상 메이트가 2줄로 풀어줌, 전문 제안 안 함
_TERM_Q_RE = re.compile(r"(뭐야|뭐예요|뭐에요|뭐임|뭔데|무슨 뜻|뜻이 뭐|가 뭐지|이 뭐지)\s*\??\s*$")

# 전문 상담을 마무리하고 일상으로 돌아가려는 말
_RETURN_DAILY_RE = re.compile(r"((일상|수다|원래|처음).{0,6}(돌아|가자|갈래|할래|가고))|그만할래|그만 할래|끝낼래|이제 됐어|나갈래")
# 마무리 인사 (전문 메이트가 한 번 받아주고 '일상으로' 칩을 띄운다)
_CLOSING_RE = re.compile(r"^(고마워|고맙|감사|땡큐|ㄱㅅ|알겠어|알았어|오케이|ㅇㅋ|됐어|그래|좋아)")

# 명시적 캐릭터 직접 소환 ("우디 불러줘", "똑디 바꿔줘", "iM꺽정 나와", "단디야")
_CHAR_ALIASES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ttokdi", re.compile(r"똑디\s*선배|똑띠\s*선배|똑디|똑띠")),
    ("dandi", re.compile(r"단디\s*선배|단디")),
    ("woody", re.compile(r"우디\s*비서|우디")),
    ("kkeokjeong", re.compile(r"im\s*꺽정|아이엠\s*꺽정|꺽정")),
)
_SUMMON_INTENT_RE = re.compile(
    r"(불러|데려와|바꿔|바꾸|연결|넘겨|호출|소환|나와|나오라|한테\s*갈|한테\s*가|"
    r"(?:이)?랑\s*(?:얘기|대화|말|상담)|보고\s*싶|찾아)"
)
_SUMMON_EXCLUDE_RE = re.compile(
    r"(누구|뭐\s*해|뭐하는|무슨\s*역할|소개|말고|싫어|필요\s*없|담당|영역|분야|아니야|아닌가|맞아|맞지|어때|잘해)"
)
_LEADING_NAME_RE = re.compile(r"^(똑디|똑띠|단디|우디|im\s*꺽정|아이엠\s*꺽정|꺽정)\s*(선배|비서)?\s*(야|아)?\s*")
_BARE_CALL_REST_RE = re.compile(r"^(?:안녕|하이|헬로|있어|있나|어디야|어딨어|컴온|이리와)?$")


def wants_daily(text: str) -> bool:
    return bool(_RETURN_DAILY_RE.search(text))


def is_closing(text: str) -> bool:
    return bool(_CLOSING_RE.search(text.strip()))


def detect_character_summon(text: str) -> str | None:
    """사용자가 특정 메이트 이름을 직접 부르며 전환을 요청했으면 해당 character_id 를 반환."""
    s = text.strip()
    if not s or _SUMMON_EXCLUDE_RE.search(s):
        return None
    low = s.lower()
    matched = [cid for cid, pat in _CHAR_ALIASES if pat.search(low)]
    if len(matched) != 1:
        return None
    if _SUMMON_INTENT_RE.search(s):
        return matched[0]
    m_lead = _LEADING_NAME_RE.match(low)
    if m_lead:
        rest = low[m_lead.end():].strip(" ?!.~")
        if _BARE_CALL_REST_RE.match(rest):
            return matched[0]
    return None


MIN_SCORE = 2.0  # 최고 점수가 이보다 낮으면 잡담으로 본다

# (이번 발화, 직전 대화 몇 줄) -> (분야, 확신도)
LlmClassifier = Callable[[str, str], Awaitable[tuple[Domain, float] | None]]

# 룰이 이걸 잡으면 LLM 판단보다 룰을 따른다 (위험 쪽은 놓치지 않는 게 우선)
SAFETY_TAGS = {"fraud_damage", "imminent"}


def has_damage(text: str) -> bool:
    return bool(_DAMAGE_RE.search(text))


def has_fraud_signal(text: str) -> bool:
    return bool(_FRAUD_RE.search(text))


def score(text: str) -> dict[Domain, float]:
    scores: dict[Domain, float] = {}
    for m in _KEYWORD_RE.finditer(text.lower()):
        domain, w = KEYWORDS[m.group(0)]
        scores[domain] = scores.get(domain, 0.0) + w
    for pattern, domain, w in PATTERNS:
        if pattern.search(text):
            scores[domain] = scores.get(domain, 0.0) + w
    return scores


def rule_route(text: str) -> RouteDecision:
    lowered = text.lower()
    scores = score(text)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_domain, top = ranked[0] if ranked else (Domain.SMALLTALK, 0.0)
    second = ranked[1][1] if len(ranked) > 1 else 0.0

    if top < MIN_SCORE:
        domain, conf = Domain.SMALLTALK, 0.5 if top == 0 else 0.4
    else:
        margin = (top - second) / top
        conf = min(1.0, top / 4) * (0.5 + 0.5 * margin)
        domain = top_domain

    risk: list[str] = []
    fraud = has_fraud_signal(lowered)
    if (fraud and has_damage(lowered)) or _STRONG_DAMAGE_RE.search(lowered):
        # '링크 눌렀어', '문자 보고 앱 깔았어' → 단서가 약해도 바로 D
        risk.append("fraud_damage")
        domain, conf = Domain.SECURITY, max(conf, 0.7)
    elif _IMMINENT_RE.search(lowered) and (fraud or domain == Domain.SECURITY):
        risk.append("imminent")
        domain, conf = Domain.SECURITY, max(conf, 0.7)
    elif len(text) <= 30 and _TERM_Q_RE.search(text) and domain != Domain.DAILY_MONEY:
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
        scores={d.value: s for d, s in scores.items()},
        risk_tags=risk,
    )


async def route(
    text: str,
    *,
    classifier: LlmClassifier | None = None,
    context: str = "",
    mode: str = "always",
    llm_below: float = 0.55,
) -> RouteDecision:
    """mode=always: 매 턴 LLM 판단 / mode=fallback: 룰이 애매할 때만 LLM."""
    decision = rule_route(text)
    if classifier is None or SAFETY_TAGS & set(decision.risk_tags):
        return decision
    if mode == "fallback" and not (decision.scores and decision.confidence < llm_below):
        return decision
    try:
        result = await classifier(text, context)
    except Exception:
        result = None
    if not result:
        return decision
    domain, conf = result
    risk = [r for r in decision.risk_tags if r not in ("high_impact_credit", "fraud_signal", "term_explain")]
    if domain == Domain.SECURITY and has_fraud_signal(text.lower()):
        risk.append("fraud_signal")
    if domain == Domain.SMALLTALK and "term_explain" in decision.risk_tags:
        risk.append("term_explain")
    if domain == Domain.CREDIT:
        risk.append("high_impact_credit")
    return decision.model_copy(update={
        "domain": domain, "confidence": round(conf, 3), "source": "llm", "risk_tags": risk,
    })
