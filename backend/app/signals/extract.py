"""신호 추출. 사용자 발화 하나를 한 번만 읽어서 아래 네 가지를 만든다.

- intents : intents.yaml 에 정의된 의도 (적금 해지 고민, 모임통장 고르기 …)
- cues    : 대화 흐름·위험 단서 (사기 단서, 피해 정황, 서명 직전, 용어 질문, 마무리 인사, 일상 복귀 요청)
- slots   : 숫자 (모은 돈, 필요한 돈, 기간, 인원)
- scores  : 영역(A~D·일상) 키워드 점수 → 라우터가 쓴다
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from ..schemas import Domain
from .domain_keywords import domain_scores

INTENTS_PATH = Path(__file__).with_name("intents.yaml")

# ---------- 흐름·위험 단서 ----------

CUES: dict[str, re.Pattern[str]] = {
    # 사기 단서 (계약 검증 키워드와 구분)
    "fraud": re.compile(r"(피싱|피씽|스미싱|사기|링크|문자|검찰|금감원|안전계좌|원격|대포통장|택배|해킹|명의도용|수상|의심)"),
    # 이미 뭔가 해버린 정황. 받침 ㅆ→ㅅ 같은 흔한 오타도 잡는다 (당햇, 눌럿, 보냇 …)
    "damage": re.compile(
        r"(보[냈냇]|송금[했햇]|이체[했햇]|입금[했햇]|깔[았앗]|설치[했햇]|눌[렀럿]|클릭[했햇]|알려[줬줫]|넘겨[줬줫]"
        r"|당[했햇한]|털[렸릿]|뜯[겼깃]|빼[갔갓]|빠져나[갔갓])"),
    # 사기 키워드가 없어도 그 자체로 피해 정황인 표현
    "strong_damage": re.compile(r"(털렸|해킹당|모르는\s*(출금|결제|이체)|내가 안 한\s*(출금|결제|이체))"),
    # 서명·클릭 '직전'
    "imminent": re.compile(r"(눌러도|클릭해도|사인해도|서명해도|도장 찍어도|사인할까|서명할까|찍을까|보내도 [돼되]|입금해도)"),
    # 금융 용어 질문 ('DSR이 뭐야?')
    "term_question": re.compile(r"(뭐야|뭐예요|뭐에요|뭐임|뭔데|무슨 뜻|뜻이 뭐|가 뭐지|이 뭐지)\s*\??\s*$"),
    # 전문 상담을 마치고 일상으로 돌아가려는 말
    "wants_daily": re.compile(r"((일상|수다|원래|처음).{0,6}(돌아|가자|갈래|할래|가고))|그만할래|그만 할래|끝낼래|이제 됐어|나갈래"),
    # 마무리 인사
    "closing": re.compile(r"^(고마워|고맙|감사|땡큐|ㄱㅅ|알겠어|알았어|오케이|ㅇㅋ|됐어|그래|좋아)"),
}


def has_cue(text: str, cue: str) -> bool:
    """이번 발화가 아닌 텍스트(직전 대화 등)에 단서가 있는지 볼 때."""
    return bool(CUES[cue].search(text.lower().strip()))


# ---------- 의도 ----------

@dataclass(frozen=True)
class IntentRule:
    id: str
    any: tuple[str, ...] = ()
    all_of: tuple[tuple[str, ...], ...] = ()
    regex: tuple[re.Pattern[str], ...] = ()

    def matches(self, lowered: str) -> bool:
        if self.any and any(k in lowered for k in self.any):
            return True
        if self.all_of and all(any(k in lowered for k in g) for g in self.all_of):
            return True
        return any(p.search(lowered) for p in self.regex)


@lru_cache(maxsize=1)
def load_intents() -> tuple[IntentRule, ...]:
    raw = yaml.safe_load(INTENTS_PATH.read_text(encoding="utf-8"))["intents"]
    return tuple(
        IntentRule(id=iid, any=tuple(r.get("any", [])), all_of=tuple(tuple(g) for g in r.get("all_of", [])),
                   regex=tuple(re.compile(p) for p in r.get("regex", [])))
        for iid, r in raw.items())


def intent_ids() -> set[str]:
    return {r.id for r in load_intents()}


# ---------- 숫자 슬롯 ----------

_AMOUNT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(억|천만|백만|만)?\s*원?")
_UNIT = {"억": 100_000_000, "천만": 10_000_000, "백만": 1_000_000, "만": 10_000, None: 1}
_HAVE_RE = re.compile(r"모았|모아|쌓|넣었|있|들어")
_NEED_RE = re.compile(r"필요|급전|급하게|빌|써야|쓸|모자|부족")


def parse_amounts(text: str) -> list[tuple[int, int, int]]:
    """(금액, 시작, 끝). 1만 원 미만 숫자나 기간·인원 숫자는 버린다."""
    out = []
    for m in _AMOUNT_RE.finditer(text):
        tail = text[m.end():m.end() + 2]
        if not m.group(2) and not m.group(0).rstrip().endswith("원"):
            continue  # 단위 없는 숫자 (2주, 15명 등)
        if re.match(r"\s*(명|주|일|개월|달|%)", tail):
            continue
        value = int(float(m.group(1).replace(",", "")) * _UNIT[m.group(2)])
        if value >= 10_000:
            out.append((value, m.start(), m.end()))
    return out


def parse_days(text: str) -> int | None:
    if m := re.search(r"(\d+)\s*주", text):
        return int(m.group(1)) * 7
    if "보름" in text:
        return 15
    if m := re.search(r"(\d+)\s*일\s*(동안|만|정도|쯤|간|이면|필요|쓸|빌)", text):
        return int(m.group(1))
    if re.search(r"한\s*달\s*(동안|만|정도|쯤|간)", text):
        return 30
    return None


def parse_members(text: str) -> int | None:
    m = re.search(r"(\d+)\s*명", text)
    return int(m.group(1)) if m else None


def _role(text: str, start: int, end: int) -> str | None:
    """금액 바로 뒤(또는 바로 앞)에 붙은 말로 '모은 돈'인지 '필요한 돈'인지 가른다."""
    after, before = text[end:end + 10], text[max(0, start - 4):start]
    have, need = _HAVE_RE.search(after), _NEED_RE.search(after)
    if _NEED_RE.search(before):
        return "need"
    if have and (not need or have.start() < need.start()):
        return "have"
    return "need" if need else None


def split_amounts(text: str) -> tuple[int | None, int | None]:
    """(모은 돈, 필요한 돈)."""
    amounts = parse_amounts(text)
    balance = need = None
    for value, s, e in amounts:
        role = _role(text, s, e)
        if role == "have" and balance is None:
            balance = value
        elif role == "need" and need is None:
            need = value
    rest = [v for v, _, _ in amounts if v not in (balance, need)]
    if balance is None and rest:
        balance = rest.pop(0)
    if need is None and rest:
        need = rest.pop(0)
    return balance, need


@dataclass(frozen=True)
class Slots:
    balance: int | None = None     # 모은 돈·가진 돈
    need: int | None = None        # 필요한 돈
    days: int | None = None        # 필요한 기간
    members: int | None = None     # 인원


# ---------- 한 번에 ----------

@dataclass(frozen=True)
class Signals:
    text: str
    intents: frozenset[str] = frozenset()
    cues: frozenset[str] = frozenset()
    slots: Slots = field(default_factory=Slots)
    scores: dict[Domain, float] = field(default_factory=dict)

    def has(self, *names: str) -> bool:
        """의도나 단서 중 하나라도 있는지."""
        return any(n in self.intents or n in self.cues for n in names)

    @property
    def fraud_damage(self) -> bool:
        """'링크 눌렀어', '사기 당했어', '계좌 털렸어' → 이미 피해가 난 정황."""
        return ("fraud" in self.cues and "damage" in self.cues) or "strong_damage" in self.cues


EMPTY = Signals(text="")


def extract(text: str) -> Signals:
    if not text.strip():
        return EMPTY
    lowered = text.lower()
    stripped = lowered.strip()
    cues = {name for name, p in CUES.items() if p.search(stripped)}
    if "term_question" in cues and len(text) > 30:
        cues.discard("term_question")   # 긴 문장 끝의 '뭐야'는 용어 질문이 아님
    balance, need = split_amounts(text)
    return Signals(
        text=text,
        intents=frozenset(r.id for r in load_intents() if r.matches(lowered)),
        cues=frozenset(cues),
        slots=Slots(balance=balance, need=need, days=parse_days(text), members=parse_members(text)),
        scores=domain_scores(text),
    )
