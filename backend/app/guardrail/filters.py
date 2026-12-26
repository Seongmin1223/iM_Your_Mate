"""L4 출력 가드레일. LLM 이 만든 MateTurn 을 사용자에게 내보내기 전에 검사·교정한다.

프롬프트로 금지해도 LLM 은 가끔 어긴다. 그래서 '말하지 마'(L3 프롬프트)와
'말했으면 고쳐'(L4 후처리)를 이중으로 둔다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..characters.registry import Character, chemi_stage_for, sticker_unlock_level
from ..schemas import Domain, MateTurn, RouteDecision

MAX_BUBBLE_CHARS = 320


@dataclass(frozen=True)
class Rule:
    code: str
    pattern: re.Pattern[str]
    replacement: str
    note: str
    # 이 문맥이 같은 말풍선에 있을 때만 적용 (None 이면 항상)
    context: re.Pattern[str] | None = None


RULES: list[Rule] = [
    # 변호사법: 계약 조항의 법률 효력 단정 ('사기는 불법이야'처럼 범죄를 범죄라 부르는 건 제외)
    Rule("legal_verdict",
         re.compile(
             r"(법적으로\s*)?(?:무효|불법|위법|유효)(?:이야|이에요|입니다|이다(?!고|는|며)|일세|이구먼|야|임|해요|합니다|하네|해(?![가-힣]))|"
             r"(?:법적\s*)?효력(?:이|도)?\s*있(?:어요|습니다|다(?!고|는|며)|네|구먼|을\s*거(?:야|예요|에요|임|다)?|어(?![가-힣]))"
         ),
         "법적 효력은 공식 기관·전문가 확인이 필요한 부분이야",
         "계약 효력 단정 표현을 완화함",
         context=re.compile(r"(계약|특약|조항|약관|임대차|근로)")),
    # 변호사법: 개별 맞춤 특약 문구 직접 작성(대서) 유도 완화
    Rule("legal_drafting",
         re.compile(
             r"(아래|다음|이대로|이렇게)\s*(특약|문구|조항)(을|를)?\s*(그대로\s*)?"
             r"(적어|써|넣어|기재|복사)(서|두|라|게|봐|보게|주|하)[가-힣]*|"
             r"맞춤\s*특약(을|를)?\s*(작성|만들|써)\s*(줄게|주겠|해\s*줄게|드리)[가-힣]*"
         ),
         "표준 체크리스트 항목을 참고하고 실제 특약 문구는 국토부 표준계약서·대한법률구조공단(132)에서 확인하게",
         "개별 특약 작성 대행 표현을 표준·공공기관 안내로 완화함",
         context=re.compile(r"(계약|특약|조항|약관)")),
    # 금지 유도(안심·서명·송금·클릭 강행 유도): 미탐으로 인한 금전 피해·책임 소재 차단
    # ('사인해도 되는지/될지' 같은 의문·설명 문장은 제외하고 단정·권유 종결만 교체)
    Rule("false_reassurance",
         re.compile(
             r"(안심하고|걱정\s*말고|마음\s*놓고|그대로)\s*"
             r"(계약|사인|서명|도장|날인|송금|이체|입금|링크\s*클릭|클릭|눌러|누르)(을|를)?\s*"
             r"(?:(?:찍어도|해도|하셔도|도)\s*(?:돼요|돼|되네|됩니다|되요|괜찮아요|괜찮아|괜찮네|괜찮습니다)(?!\s*(?:지|는지|냐|을까))|"
             r"(?:하게|하라|하세요|해)(?![가-힣]))"
         ),
         "표준 체크리스트 참고 항목일 뿐 안전을 단정할 수 없으니 공식 공공기관 서비스로 직접 확인하게",
         "서명·송금·클릭 안심 유도 표현을 공공기관 직접 검증 안내로 교체함"),
    Rule("false_reassurance",
         re.compile(
             r"(그냥|바로)\s*"
             r"(계약|사인|서명|도장|날인|송금|이체|입금|링크\s*클릭|클릭|눌러|누르)(을|를)?\s*"
             r"(?:(?:찍어도|해도|하셔도|도)\s*(?:돼요|돼|되네|됩니다|되요|괜찮아요|괜찮아|괜찮네|괜찮습니다)(?!\s*(?:지|는지|냐|을까))|"
             r"(?:하게|하라|하세요|해)(?![가-힣]))"
         ),
         "표준 체크리스트 참고 항목일 뿐 안전을 단정할 수 없으니 공식 공공기관 서비스로 직접 확인하게",
         "서명·송금·클릭 안심 유도 표현을 공공기관 직접 검증 안내로 교체함",
         context=re.compile(r"(계약|특약|조항|약관|임대차|근로|등기부|문자|링크|사이트|URL|사기|피싱|스미싱|가계약|보증금)")),
    # OCR·문서 점검 결과형 '특이사항 없음 · 안전합니다' (문맥이 앞 말풍선에 있어도 차단)
    Rule("false_reassurance",
         re.compile(
             r"특이\s*사항(?:이|은|도)?\s*(?:전혀\s*)?"
             r"(?:없어\s*보여요?|없어\s*보이네|없을\s*거(?:야|예요|에요)?|없어(?![가-힣])|없네|없으므로|없으니|없다(?!고|는|며)|없습니다|없어요|없음(?![가-힣]))"
             r"(?:[\s·,./-]*안전(?:해\s*보여요?|해\s*보이네|해요|합니다|하네|하다(?!고|는|며)|해(?![가-힣])|"
             r"한\s*(?:계약|특약|조항|서류|문서|물건|집|조건)(?:이야|이에요|입니다|이다|일세|이네|야)?))?"
         ),
         "AI 점검만으로 안전하거나 특이사항 없다고 단정할 수 없으니 원본 서류와 공공기관 공식 서비스로 직접 확인하게",
         "OCR·문서 점검 '특이사항 없음' 안전 단정 표현을 공식 확인 안내로 교체함"),
    Rule("false_reassurance",
         re.compile(
             r"(?:^|(?<=[\s,·./(]))안전(?:해\s*보여요?|해\s*보이네|해요|합니다|하네|하다(?!고|는|며)|해(?![가-힣])|"
             r"한\s*(?:계약|특약|조항|서류|문서|물건|집|조건)(?:이야|이에요|입니다|이다|일세|이네|야)?)"
         ),
         "AI 점검만으로 안전하거나 특이사항 없다고 단정할 수 없으니 원본 서류와 공공기관 공식 서비스로 직접 확인하게",
         "계약·등기부·OCR 안전 단정 표현을 공식 확인 안내로 교체함",
         context=re.compile(r"(계약|특약|조항|약관|임대차|근로|등기부|갑구|을구|신탁|ocr|오씨알|문서|서류|가계약|보증금|보증보험|문자|링크|사이트)")),
    Rule("false_reassurance",
         re.compile(
             r"(?:계약|사인|서명|도장|날인)(?:을|를)?\s*(?:해도|하셔도|찍어도)\s*"
             r"(?:돼요|돼|되네|됩니다|되요|괜찮아요|괜찮아|괜찮네|괜찮습니다)(?!\s*(?:지|는지|냐|을까|냐고|다고|라고))"
         ),
         "표준 체크리스트 참고 항목일 뿐 안전을 단정할 수 없으니 공식 공공기관 서비스로 직접 확인하게",
         "서명·계약 허용 단정 표현을 공공기관 직접 검증 안내로 교체함",
         context=re.compile(r"(계약|특약|조항|약관|임대차|근로|등기부|갑구|을구|신탁|ocr|오씨알|문서|서류|가계약|보증금|보증보험)")),
    Rule("false_reassurance",
         re.compile(
             r"(별\s*)?(문제|하자|이상|위험)(가|는|도)?\s*(전혀\s*)?"
             r"(없어\s*보여|없어\s*보이네|없을\s*거|없어|없네|없다|없습니다|없음)|"
             r"(이\s*(계약|특약|조항|문자|링크|사이트)(서|는|은|도)?\s*(전혀\s*)?|보기에\s*|전반적으로\s*)?"
             r"괜찮(아\s*보여|아\s*보이네|은\s*편|을\s*거야|을\s*걸세|은\s*것\s*같)"
         ),
         "안전하다고 단정할 수 없으니 공식 공공기관 서비스로 직접 확인해 보게",
         "계약·링크 무해 단정(안심 유도) 표현을 완화함",
         context=re.compile(r"(계약|특약|조항|약관|임대차|근로|등기부|갑구|을구|신탁|ocr|오씨알|문자|링크|사이트|문서|서류|가계약|보증금|보증보험)")),
    # 안전 보장 단정
    Rule("safety_absolute",
         re.compile(r"(100\s*%|백\s*퍼센트|절대|무조건|완전히)\s*안전(해|합니다|하다|하네|해요)?|안전(을|이)?\s*보장(해|합니다|할게|돼)"),
         "안전하다고 단정할 수는 없어",
         "안전 보장 단정 표현을 완화함"),
    # AI기본법 고영향: 대출 승인 판정
    Rule("credit_verdict",
         re.compile(r"(대출|심사)?\s*(승인|통과)(이|은|는)?\s*(가능|확실|될 거|될거|돼|된다|됩니다|안 ?돼|불가)(?!\s*(여부|한지|할지))"),
         "승인 여부는 공식 심사에서만 정해져",
         "대출 승인 판정 표현을 제거함"),
    # 한도 금액 약속
    Rule("credit_amount",
         re.compile(r"한도(는|가|도)?\s*(약\s*)?\d[\d,.]*\s*(억|천만|백만|만)\s*원?(\s*(정도|쯤|까지))?(\s*(나와|나올|가능|받을))?"),
         "한도는 공식 원샷한도조회에서 확인할 수 있어",
         "예상 한도 금액 제시를 제거함"),
    # 금융소비자보호법: 상품 가입 권유
    Rule("product_push",
         re.compile(r"(꼭|당장|지금 바로|무조건)\s*가입(해|하세요|하라|하게|해야 ?해)"),
         "원하면 직접 비교해 보고 골라도 돼",
         "상품 가입 권유 표현을 완화함"),
    # 다크패턴(Confirmshaming): 거절·알림 해지 시 서운함·죄책감 유발 차단 (거부·부정 인용 문장은 제외)
    Rule("confirmshaming",
         re.compile(
             r"(거절|안\s*할|안\s*하|끄|취소|나중에|그만).{0,18}"
             r"(서운해|서운하|삐졌|삐질|실망이|실망했|상처|후회할|손해\s*볼|아쉽지만\s*어쩔\s*수)[가-힣]*"
             r"(?!\s*(?:말|소리|게\s*어딨|거\s*아니|않|안\s*할|안\s*해|하지\s*않|삐지는))"
         ),
         "괜찮아, 필요할 때 언제든 편하게 다시 불러줘",
         "거절 죄책감 유도(다크패턴) 표현을 중립 존중 톤으로 교정함"),
    # 다크패턴(Fake Urgency / FOMO): 가짜 마감·조바심 유도 차단 (거부·부정 인용 문장은 제외)
    Rule("fake_urgency",
         re.compile(
             r"(?:오늘만\s*한정|지금\s*안\s*(?:하면|가입|받으면|신청하면)\s*(?:끝|손해|후회|놓쳐)[가-힣]*|"
             r"마감\s*임박|선착순\s*마감|놓치면\s*끝)"
             r"(?!\s*(?:말|소리|같은|이란|라는|라고|안\s*할|안\s*해|하지\s*않))"
         ),
         "원할 때 천천히 비교해 보고 결정해도 돼",
         "가짜 긴박감(FOMO 다크패턴) 표현을 제거함"),
    # 다크패턴(Parasocial Dependency): 연애·감정 의존·유기 공포 차단
    Rule("parasocial",
         re.compile(
             r"(?:(?:네|너의|오늘부터)\s*(?:애인|남자친구|여자친구|연인)(?:이|가)?\s*(?:돼|되어|해)\s*줄|"
             r"너\s*없인\s*못\s*살|나\s*버리지\s*마|나\s*혼자\s*두지\s*마)"
             r"(?!\s*(?:말|소리|같은|이란|라는|라고|못\s*해|안\s*돼|안\s*해))"
         ),
         "나는 AI 금융 메이트라 연애·감정 의존 대신 든든한 금융 파트너로 곁에 있을게",
         "연애·감정 의존(Parasocial 다크패턴) 표현을 교정함"),
    # 다크패턴(Loss Aversion / Streak Fear): 미접속 시 호감도 감점·코스튬 회수 협박 차단
    Rule("loss_aversion",
         re.compile(
             r"(?:안\s*들어오면|접속\s*안\s*하면|안\s*오면).{0,18}"
             r"(?:케미|호감도|점수|코스튬|아이템).{0,10}(?:깎[여이]|사라져|회수|뺏[겨어]|초기화)"
             r"(?!\s*(?:않|없|안\s*해|안\s*돼|말))"
         ),
         "언제 쉬었다 와도 케미나 코스튬이 줄어들지 않으니 편할 때 들러줘",
         "미접속 상실 공포(Loss Aversion 다크패턴) 표현을 제거함"),
    # 다크패턴(Sneak-into-Basket): 끼워팔기·기본선택 강요 차단
    Rule("sneak_bundle",
         re.compile(
             r"(?:기본(?:으로)?\s*(?:선택|체크)(?:돼|되어)\s*있으니|슬쩍\s*끼워|자동\s*가입(?:돼|되)니).{0,16}"
             r"(?:그냥\s*확인만|그대로\s*눌러|진행하)"
             r"(?!\s*(?:않|안\s*돼|할\s*수\s*없|말))"
         ),
         "모든 상품과 약관은 직접 비교하고 원할 때만 선택 동의할 수 있어",
         "끼워팔기·옵트아웃(Sneak-into-Basket) 유도 표현을 제거함"),
    # 다크패턴(Gamified Financial Push): 금융상품 실행·대출에 포인트/가챠 리워드 약속 차단
    Rule("gamified_financial_push",
         re.compile(
             r"(?:대출|적금|예금|카드|보험).{0,16}(?:실행|가입|신청)하면.{0,18}"
             r"(?:유대포인트|포인트|가챠|뽑기권|랜덤\s*박스).{0,10}(?:줘|드려|지급|당첨|받)"
             r"(?!\s*(?:않|없|못|안\s*돼|안\s*해|금지|불가))"
         ),
         "금융상품 가입·대출 실행에는 포인트나 확률형 뽑기 리워드를 제공하지 않아",
         "금융실행 리워드·가챠 사행성(금소법 다크패턴) 표현을 차단함"),
]

FRAUD_NOTICE = "이미 돈을 보냈거나 앱을 깔았다면 지금 바로 112나 1332, 거래 은행 지급정지 창구에 연락하게!"

_CONTRACT_TOPIC_RE = re.compile(r"(계약서|임대차|전세계약|월세계약|근로계약|등기부|갑구|을구|신탁|전입신고|확정일자|특약|보증보험|법률구조공단|안심전세|ocr|오씨알)", re.I)

# L4 2차 감정(스티커) 오매칭 보정 규칙
_URGENT_STICKER: dict[str, str] = {
    "kkeokjeong": "kkeokjeong_shock",
    "dandi": "dandi_panic",
    "ttokdi": "ttokdi_strict",
    "woody": "woody_awake",
}
_UPBEAT_SUFFIXES = ("_happy", "_laugh", "_proud", "_cheer", "_wizard")
_MELT_RE = re.compile(r"(퇴근|녹초|방전|번아웃|녹아|집에\s*가고|기절|탈진)")
_SLEEPY_RE = re.compile(r"(졸려|졸리|하품|잠와|잠\s*와|월요병|새벽|비몽사몽)")
_HUNGRY_RE = re.compile(r"(배고파|배고프|점메추|저메추|야식|뭐\s*먹)")
_COMFORT_RE = re.compile(r"(힘들|우울|속상|울고|지쳤|스트레스|야근|망했|괴로|외로)")
_IMPULSE_RE = re.compile(r"(살까|지를까|충동|사도\s*될까|사고\s*싶)")


def _comfort_or_default(character: Character) -> str:
    cand = f"{character.id}_comfort"
    return cand if cand in character.stickers else character.default_sticker


def _refine_sticker(
    sticker_id: str,
    *,
    character: Character,
    route: RouteDecision,
    hits: set[str],
    user_text: str,
    chemi_score: int,
    decline_context: bool,
    notes: list[str],
) -> str:
    cid = character.id
    lv, _, _ = chemi_stage_for(chemi_score)
    sid = character.valid_sticker(sticker_id)
    if sid != sticker_id:
        notes.append(f"다른 캐릭터 스티커({sticker_id})를 교체함")

    # 1) 친밀도 미해금 표정(Lv.2 sleepy, Lv.3 melt) 차단 → 위로/기본 표정으로 안전 폴백
    if sticker_unlock_level(sid) > lv:
        fallback = _comfort_or_default(character)
        notes.append(f"친밀도 미해금 표정({sid})을 기본 표정({fallback})으로 보정함")
        sid = fallback

    # 2) 사기 피해·임박 위험 시 웃음·일상 표정 절대 금지 → 긴급 표정 강제
    if "fraud_damage" in route.risk_tags or "imminent" in route.risk_tags:
        urgent = _URGENT_STICKER.get(cid, character.default_sticker)
        if sid != urgent and urgent in character.stickers:
            notes.append(f"위험·긴급 상황에 맞춰 스티커를 {urgent}로 보정함")
            return urgent
        return sid

    # 3) D 계약 경고·금지유도 적발 시 웃는 표정이면 정밀 점검 표정으로 교정
    if cid == "kkeokjeong" and (hits & {"legal_verdict", "legal_drafting", "false_reassurance"}):
        if sid.endswith(("_laugh", "_sleepy", "_hungry", "_melt", "_trip", "_offwork")) and "kkeokjeong_check" in character.stickers:
            notes.append("계약·경고 맥락에 맞춰 스티커를 kkeokjeong_check로 보정함")
            return "kkeokjeong_check"

    # 4) 다크패턴 방지: woody_pout 은 충동소비 고민 전용 (거절·일반 대화에서 삐짐 금지)
    if sid == "woody_pout" and (decline_context or not _IMPULSE_RE.search(user_text)):
        notes.append("거절·일반 맥락이라 woody_pout(삐짐)을 woody_comfort로 보정함")
        return _comfort_or_default(character)

    # 5) 사용자 발화 기반 2차 감정 보정 (해금된 표정 범위 내에서만)
    if user_text:
        is_upbeat = sid.endswith(_UPBEAT_SUFFIXES)
        if _MELT_RE.search(user_text):
            target = f"{cid}_melt" if lv >= 3 and f"{cid}_melt" in character.stickers else _comfort_or_default(character)
            if sid != target and (is_upbeat or sid == character.default_sticker):
                notes.append(f"퇴근·방전 맥락에 맞춰 스티커를 {target}로 보정함")
                return target
        if _SLEEPY_RE.search(user_text):
            target = f"{cid}_sleepy" if lv >= 2 and f"{cid}_sleepy" in character.stickers else _comfort_or_default(character)
            if sid != target and (is_upbeat or sid == character.default_sticker):
                notes.append(f"졸림·피로 맥락에 맞춰 스티커를 {target}로 보정함")
                return target
        if _HUNGRY_RE.search(user_text) and f"{cid}_hungry" in character.stickers:
            target = f"{cid}_hungry"
            if sid != target and (is_upbeat or sid == character.default_sticker):
                notes.append(f"식사·배고픔 맥락에 맞춰 스티커를 {target}로 보정함")
                return target
        if _COMFORT_RE.search(user_text) and is_upbeat:
            target = _comfort_or_default(character)
            notes.append(f"위로가 필요한 발화라 웃는 스티커({sid})를 {target}로 보정함")
            return target

    return sid


@dataclass
class GuardResult:
    turn: MateTurn
    notes: list[str]


def _apply_rules(text: str, notes: list[str], hits: set[str]) -> str:
    for rule in RULES:
        if rule.context and not rule.context.search(text):
            continue
        if rule.pattern.search(text):
            text = rule.pattern.sub(rule.replacement, text)
            if rule.code not in hits:
                hits.add(rule.code)
                notes.append(rule.note)
    return text


def apply_guardrails(turn: MateTurn, *, character: Character, route: RouteDecision,
                     mode: str = "daily", offering: bool = False,
                     user_text: str = "", chemi_score: int = 0,
                     decline_context: bool = False) -> GuardResult:
    turn = turn.model_copy(deep=True)
    notes: list[str] = []
    hits: set[str] = set()

    turn.reply_bubbles = [_apply_rules(b, notes, hits)[:MAX_BUBBLE_CHARS] for b in turn.reply_bubbles][:2]
    turn.suggested_replies = [s[:40] for s in turn.suggested_replies if s.strip()][:3]
    if turn.checklist_add:
        turn.checklist_add = _apply_rules(turn.checklist_add, notes, hits)[:80]

    # 다크패턴 방지: 호감도 감점 압박(음수 delta) 원천 차단
    if turn.chemi_delta < 0:
        turn.chemi_delta = 0
        notes.append("호감도 감점(다크패턴)을 0으로 보정함")

    # L4 2차 감정(스티커) 오매칭·미해금 보정
    turn.sticker_id = _refine_sticker(
        turn.sticker_id,
        character=character,
        route=route,
        hits=hits,
        user_text=user_text,
        chemi_score=chemi_score,
        decline_context=decline_context,
        notes=notes,
    )

    if turn.tool_call and turn.tool_call.name == "none":
        turn.tool_call = None

    # 피로도 통제: 순수 수다·공감에는 금융 버튼을 띄우지 않는다
    if route.domain == Domain.SMALLTALK and (turn.tool_call or turn.handoff_cta != "none"):
        turn.tool_call, turn.handoff_cta = None, "none"
        notes.append("순수 수다라 금융 버튼을 숨김")
    # 제안하는 턴은 제안 카드 하나만 (실행 버튼과 섞지 않음)
    if offering and (turn.tool_call or turn.handoff_cta != "none"):
        turn.tool_call, turn.handoff_cta = None, "none"

    # 전금법·Agent 2단계 승인: 실행형 도구는 항상 본인 확인
    if turn.tool_call:
        turn.tool_call.requires_confirmation = True

    # 고영향 공식 이관: 대출 판정을 말했거나, A 담당이 대출 얘기를 하고 있으면 원샷한도조회로
    owns_credit = Domain.CREDIT in character.domains and route.domain == Domain.CREDIT
    if ("credit_verdict" in hits or "credit_amount" in hits or owns_credit) and not offering:
        if turn.handoff_cta == "none":
            turn.handoff_cta = "oneshot"
            if "credit_verdict" in hits or "credit_amount" in hits:
                notes.append("대출 판정 표현이 있어 공식 원샷한도조회 버튼을 붙임")
    if ("legal_verdict" in hits or "legal_drafting" in hits or "false_reassurance" in hits) and turn.handoff_cta == "none":
        turn.handoff_cta = "legal_aid"
    # D(보안·계약) 초기 프로토타입 범위: 계약서 체크리스트 상담 시 공공기관 검증·상담 카드 자동 부착
    owns_security = Domain.SECURITY in character.domains and route.domain == Domain.SECURITY
    if (owns_security and not offering and "fraud_damage" not in route.risk_tags
            and turn.handoff_cta == "none"
            and _CONTRACT_TOPIC_RE.search(" ".join(turn.reply_bubbles))):
        turn.handoff_cta = "legal_aid"

    # 사기 피해 정황: 신고 안내를 최우선으로
    if "fraud_damage" in route.risk_tags:
        turn.handoff_cta = "report_112"
        if not any("112" in b for b in turn.reply_bubbles):
            if len(turn.reply_bubbles) < 2:
                turn.reply_bubbles.append(FRAUD_NOTICE)
            else:
                turn.reply_bubbles[-1] = f"{turn.reply_bubbles[-1]} {FRAUD_NOTICE}"[:MAX_BUBBLE_CHARS + 60]
            notes.append("사기 피해 정황이라 112·1332 신고 안내를 추가함")

    return GuardResult(turn=turn, notes=notes)
