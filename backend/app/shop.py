"""메이트 꾸미기 상점 카탈로그 및 민트 잎(비금전 리워드)·장착 로직 (목업).

규제 준수 원칙:
- 현금 충전·환전·외부 결제가 불가능한 앱 내 꾸미기 전용 비금전 리워드(전금법 선불전자지급수단 비중첩).
- 금융상품 가입·대출 조회·이체 실행에는 적립하지 않고, 대화 케미·금융 학습·친구 초대로만 적립(금소법 부당권유 차단).
- 랜덤 뽑기(가챠) 없이 정가 확정 교환만 제공(확률형 아이템 규제 비중첩).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ShopKind = Literal["theme", "costume", "energy"]


@dataclass(frozen=True)
class ShopItem:
    id: str
    kind: ShopKind
    name: str
    desc: str
    price: int
    badge: str = ""
    theme_class: str = ""
    invite_required: int = 0
    energy_restore: int = 0


WELCOME_LEAVES = 100
SHARE_LEAVES = 100
CHEMI_LEAF_UNIT = 15

SHOP_ITEMS: tuple[ShopItem, ...] = (
    ShopItem(
        id="theme_mint_night",
        kind="theme",
        name="대구 야경 민트 테마",
        desc="차분한 딥민트 톤의 채팅방 배경으로 바꿔요.",
        price=80,
        badge="채팅 테마",
        theme_class="theme-mint-night",
    ),
    ShopItem(
        id="theme_warm_cream",
        kind="theme",
        name="포근한 크림 노트 테마",
        desc="따뜻한 종이 노트 느낌의 채팅방 배경이에요.",
        price=80,
        badge="채팅 테마",
        theme_class="theme-warm-cream",
    ),
    ShopItem(
        id="theme_hanji_shield",
        kind="theme",
        name="iM꺽정 한지 방패 테마",
        desc="든든한 전통 한지 톤으로 대화창을 꾸며요.",
        price=100,
        badge="채팅 테마",
        theme_class="theme-hanji",
    ),
    ShopItem(
        id="costume_dandi_varsity",
        kind="costume",
        name="단디 · 캠퍼스 과잠 룩",
        desc="열정 선배 단디의 한정 캠퍼스 룩 배지 (목업).",
        price=120,
        badge="과잠 룩",
    ),
    ShopItem(
        id="costume_woody_camping",
        kind="costume",
        name="우디 · 숲속 캠핑 니트",
        desc="친구 1명 초대 시 해금되는 한정 코스튬 (목업).",
        price=0,
        badge="캠핑 니트",
        invite_required=1,
    ),
    ShopItem(
        id="perk_energy_coffee",
        kind="energy",
        name="따뜻한 커피 한 잔",
        desc="메이트에게 커피를 건네 오늘 에너지를 바로 채워요 (+250).",
        price=60,
        badge="에너지 회복",
        energy_restore=250,
    ),
)

ITEMS_BY_ID: dict[str, ShopItem] = {it.id: it for it in SHOP_ITEMS}


def total_leaves(chemi: dict[str, int], shares: int, bonus_leaves: int, spent_leaves: int) -> int:
    earned = WELCOME_LEAVES + sum(chemi.values()) * CHEMI_LEAF_UNIT + shares * SHARE_LEAVES + bonus_leaves
    return max(0, earned - spent_leaves)
