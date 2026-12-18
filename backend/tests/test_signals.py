"""신호 추출: 문장을 한 번 읽어 의도·단서·숫자를 뽑는다. 라우터·알림·비교표는 이 결과만 본다."""
import pytest

from app.signals import extract
from app.signals.extract import parse_days, split_amounts
from app.triggers.engine import load_catalog
from app.products.engine import load_products
from app.signals.extract import intent_ids

SAVINGS_TEXT = "세븐적금에 180만 원 모았는데 만기 1개월 전에 급전 100만 원이 2주 필요해. 적금 깰까?"


@pytest.mark.parametrize("text,expected", [
    (SAVINGS_TEXT, (1_800_000, 1_000_000)),
    ("100만원 2주 필요한데 적금에 150만 있어", (1_500_000, 1_000_000)),
    ("세븐적금에 180만 원 모았는데 급전 100만 원이 2주 필요해", (1_800_000, 1_000_000)),
    ("급하게 50만 원 빌려야 하는데 적금 200만 원 깰까", (2_000_000, 500_000)),
    ("적금 깨야 하나", (None, None)),
])
def test_split_amounts(text, expected):
    assert split_amounts(text) == expected


@pytest.mark.parametrize("text,days", [("2주 필요해", 14), ("보름만 쓸 거야", 15), ("10일 동안 필요", 10),
                                       ("만기 1개월 전이야", None)])
def test_parse_days(text, days):
    assert parse_days(text) == days


def test_slots_come_with_signals():
    s = extract(SAVINGS_TEXT)
    assert "savings_cancel" in s.intents
    assert (s.slots.balance, s.slots.need, s.slots.days) == (1_800_000, 1_000_000, 14)
    assert extract("동호회 15명인데 총무 통장 뭐로 하지").slots.members == 15


def test_dues_and_moim_choice_are_separate_intents():
    """'회비 얼마로 해?'는 회비일 알림, '총무 통장 뭐로 하지'는 모임통장 비교표. 둘 다면 카드 정책이 고른다."""
    assert extract("축구 동호회 회비 얼마로 해?").intents == {"dues"}
    assert extract("회비 걷을 총무 통장 뭐로 하지").intents == {"dues", "moim_account_choice"}


@pytest.mark.parametrize("text,cue", [
    ("택배 문자 링크 눌렀어", "damage"), ("이 링크 눌러도 돼?", "imminent"), ("DSR이 뭐야?", "term_question"),
    ("이제 일상으로 돌아갈래", "wants_daily"), ("고마워!", "closing"), ("검찰이라는데", "fraud"),
])
def test_cues(text, cue):
    assert cue in extract(text).cues


def test_fraud_damage_needs_cue_and_damage_or_strong_phrase():
    assert extract("택배 문자 링크 눌렀어").fraud_damage
    assert extract("계좌 털렸어").fraud_damage
    assert not extract("링크 받았는데 이상해").fraud_damage


def test_long_sentence_ending_with_question_is_not_term_question():
    assert "term_question" not in extract("어제 친구랑 밥 먹다가 갑자기 생각난 건데 이번 달 생활비 남은 게 뭐야?").cues


def test_every_consumer_points_to_a_defined_intent():
    """알림·비교표가 쓰는 의도는 모두 intents.yaml 에 있어야 한다 (오타 방지)."""
    kinds, _ = load_catalog()
    used = {k.intent for k in kinds.values()} | {c["intent"] for c in load_products()["comparisons"].values()}
    assert used <= intent_ids()
