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
    character: str = ""          # 코스튬 대상 캐릭터 id (dandi|ttokdi|woody|kkeokjeong)
    asset_key: str = ""          # frontend/assets/costumes/<asset_key>/
    chemi_required: int = 0      # 해당 캐릭터 케미 도달 시 무료 해금 기준 점수 (Lv.2=20, Lv.3=50)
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
        id="costume_dandi_santa",
        kind="costume",
        name="산타 버전 단디",
        desc="단디 케미 Lv.2(20점) 달성 시 무료 해금! 민트 잎으로 먼저 입혀줄 수도 있어요.",
        price=100,
        badge="산타 룩",
        character="dandi",
        asset_key="dandi_santa",
        chemi_required=20,
    ),
    ShopItem(
        id="costume_woody_pajama",
        kind="costume",
        name="잠옷 버전 우디",
        desc="우디 케미 Lv.2(20점) 또는 친구 1명 초대 시 무료 해금되는 한정 잠옷 룩이에요.",
        price=0,
        badge="잠옷 룩",
        character="woody",
        asset_key="woody_pajama",
        chemi_required=20,
        invite_required=1,
    ),
    ShopItem(
        id="costume_ttokdi_hanbok",
        kind="costume",
        name="한복 버전 똑디",
        desc="똑디 케미 Lv.3(50점) 달성 시 무료 해금! 민트 잎으로 먼저 교환할 수도 있어요.",
        price=150,
        badge="한복 룩",
        character="ttokdi",
        asset_key="ttokdi_hanbok",
        chemi_required=50,
    ),
    ShopItem(
        id="costume_kkeokjeong_suit",
        kind="costume",
        name="정장 버전 iM꺽정",
        desc="iM꺽정 케미 Lv.3(50점) 달성 시 무료 해금! 민트 잎으로 먼저 교환할 수도 있어요.",
        price=150,
        badge="정장 룩",
        character="kkeokjeong",
        asset_key="kkeokjeong_suit",
        chemi_required=50,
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


def is_free_unlocked(item: ShopItem, chemi: dict[str, int], shares: int) -> bool:
    """케미 레벨 도달 또는 친구 초대 조건으로 무료 해금됐는지 판단."""
    by_chemi = item.chemi_required > 0 and item.character and chemi.get(item.character, 0) >= item.chemi_required
    by_invite = item.invite_required > 0 and shares >= item.invite_required
    return bool(by_chemi or by_invite)


def total_leaves(chemi: dict[str, int], shares: int, bonus_leaves: int, spent_leaves: int) -> int:
    earned = WELCOME_LEAVES + sum(chemi.values()) * CHEMI_LEAF_UNIT + shares * SHARE_LEAVES + bonus_leaves
    return max(0, earned - spent_leaves)
