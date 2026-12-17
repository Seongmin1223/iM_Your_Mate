"""메이트 꾸미기 상점 카탈로그 및 포인트·장착 로직 (목업).

- 현금 결제가 아니라 대화 케미·iM뱅크 기능 체험(프리필)·친구 초대로 모은 '민트 포인트'로 이용한다.
- 채팅방 테마(실제 UI 스타일 반영), 캐릭터 코스튬(배지·목업), 메이트 에너지 회복(커피 한 잔)을 제공한다.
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


WELCOME_POINTS = 100
SHARE_POINTS = 100
PREFILL_POINTS = 40
CHEMI_POINT_UNIT = 15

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


def total_points(chemi: dict[str, int], shares: int, bonus_points: int, spent_points: int) -> int:
    earned = WELCOME_POINTS + sum(chemi.values()) * CHEMI_POINT_UNIT + shares * SHARE_POINTS + bonus_points
    return max(0, earned - spent_points)
