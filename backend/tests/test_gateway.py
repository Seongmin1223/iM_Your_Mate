import pytest

from app.gateway.pii import mask_pii
from app.gateway.router import rule_route
from app.schemas import Domain


class TestPii:
    def test_masks_korean_adjacent_numbers(self):
        r = mask_pii("주민번호 990101-1234567이고 폰은 010-1234-5678이야")
        assert "990101" not in r.text and "5678" not in r.text
        assert r.found == ["rrn", "phone"]
        assert r.high_risk

    def test_account_and_address(self):
        r = mask_pii("110-123-456789로 보내고 101동 1203호로 와")
        assert r.text == "[계좌번호]로 보내고 [상세주소]로 와"

    def test_plain_numbers_untouched(self):
        r = mask_pii("보증금 2억에 월세 50만 원, 2026년 3월 입주")
        assert r.found == []


# 기획안(12.11) 4·5장의 발화 예시 그대로
@pytest.mark.parametrize("text, domain", [
    ("오늘 야근 힘들어", Domain.SMALLTALK),
    ("DSR이 뭐야?", Domain.SMALLTALK),                       # 용어 통역은 일상 메이트
    ("분기 1번 보는 친구 축의금 얼마가 적당해?", Domain.DAILY_MONEY),
    ("축구 동호회 15명 월 회비 얼마로 해?", Domain.DAILY_MONEY),
    ("이 운동화 18만 원, 살까 말까 팩폭해 줘", Domain.DAILY_MONEY),
    ("이번 주 월세랑 카드값 나가는데 통장 괜찮아?", Domain.DAILY_MONEY),
    ("자취방 만기인데 이사 갈까?", Domain.CREDIT),
    ("신용점수 괜찮나?", Domain.CREDIT),
    ("전세대출 한도 얼마나 나와?", Domain.CREDIT),            # '전세'로 이중 집계되지 않아야 함
    ("카드값이 왜 이래?", Domain.SPENDING),
    ("다음 달 오사카 3박 4일 얼마 들까?", Domain.SPENDING),
    ("적금 깨야 하나?", Domain.ASSET),
    ("첫 주식은 어디서 시작해?", Domain.ASSET),
    ("자취방 계약서 괜찮나?", Domain.SECURITY),
    ("첫 출근 근로계약서 봐줘", Domain.SECURITY),
    ("검찰이라는데 안전계좌로 옮기래", Domain.SECURITY),
])
def test_rule_route_domain(text, domain):
    assert rule_route(text).domain == domain


def test_term_question_is_tagged():
    assert "term_explain" in rule_route("대항력이 뭐야?").risk_tags


def test_imminent_click_is_urgent_security():
    d = rule_route("이 택배 링크 눌러도 돼?")
    assert d.domain == Domain.SECURITY and "imminent" in d.risk_tags


def test_fraud_damage_escalates_weak_signal():
    d = rule_route("택배 문자 링크 눌렀어")
    assert d.domain == Domain.SECURITY and "fraud_damage" in d.risk_tags


def test_credit_tagged_high_impact():
    assert "high_impact_credit" in rule_route("대출 심사 통과할까").risk_tags


@pytest.mark.parametrize("text", ["사기를 당했어", "보이스피싱 당한 것 같아", "계좌 털렸어", "계좌에서 모르는 출금이 있어"])
def test_damage_reports_route_to_security(text):
    d = rule_route(text)
    assert d.domain == Domain.SECURITY and "fraud_damage" in d.risk_tags
