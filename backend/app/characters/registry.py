"""캐릭터 설정 로더.

캐릭터의 말투·역할·스티커·전환 대사는 전부 data/*.yaml 에 있다.
분야 역할 분배를 바꿀 때는 YAML 의 domains 만 고치면 라우팅까지 따라간다.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from ..schemas import CHARACTER_IDS, CharacterPublic, Domain

DATA_DIR = Path(__file__).parent / "data"


def has_jongseong(word: str) -> bool:
    """마지막 글자가 받침으로 끝나는지. 한글이 아니면 받침 없음으로 본다."""
    if not word:
        return False
    ch = word[-1]
    code = ord(ch) - 0xAC00
    if 0 <= code <= 11171:
        return code % 28 != 0
    return False


JOSA = {"이가": ("이", "가"), "은는": ("은", "는"), "이랑": ("이랑", "랑"), "과와": ("과", "와")}


def josa(word: str, kind: str) -> str:
    """josa('iM꺽정', '이가') -> 'iM꺽정이', josa('단디 선배', '이랑') -> '단디 선배랑'"""
    with_batchim, without = JOSA[kind]
    return word + (with_batchim if has_jongseong(word) else without)


# 친밀도(케미) 단계별 해금 표정: 편해질수록(Lv.2 졸림, Lv.3 녹초) 새로운 속마음 표정이 열린다
STICKER_UNLOCK_LEVEL_BY_SUFFIX: dict[str, int] = {
    "sleepy": 2,  # Lv.2 편한 사이 (케미 20+)
    "melt": 3,    # Lv.3 찐친 메이트 (케미 50+)
}


def sticker_unlock_level(sticker_id: str) -> int:
    for suffix, lv in STICKER_UNLOCK_LEVEL_BY_SUFFIX.items():
        if sticker_id.endswith(f"_{suffix}"):
            return lv
    return 1


def chemi_stage_for(score: int) -> tuple[int, str, str]:
    """케미 점수(0~100)를 4단계 등급(레벨, 키, 표시명)으로 변환한다."""
    if score >= 80:
        return 4, "lv4", "Lv.4 단골 파트너"
    if score >= 50:
        return 3, "lv3", "Lv.3 찐친 메이트"
    if score >= 20:
        return 2, "lv2", "Lv.2 편한 사이"
    return 1, "lv1", "Lv.1 첫 만남"


def effective_memory_limit(base_limit: int, chemi: dict[str, int]) -> int:
    """케미 Lv.3(50+) 달성 시 기억 노트 +4칸(16칸), Lv.4(80+) 시 +8칸(20칸) 자동 확장."""
    peak = max(chemi.values(), default=0)
    if peak >= 80:
        return base_limit + 8
    if peak >= 50:
        return base_limit + 4
    return base_limit


@dataclass(frozen=True)
class Character:
    id: str
    name: str
    title: str
    tone: str
    area: str
    area_name: str
    temperature: float
    domains: tuple[Domain, ...]
    persona: str
    specialist_role: str
    guardrails: tuple[str, ...]
    stickers: dict[str, str]
    default_sticker: str
    bridge_sticker: str
    intro_on_handoff: tuple[str, ...]
    bridge_out: tuple[str, ...]
    bridge_out_to: dict[str, tuple[str, ...]]
    bridge_return: str
    offer_lines: tuple[str, ...]
    offer_urgent: tuple[str, ...]
    daily_touch: str
    daily_opener: str
    entry_line: str
    daily_handover: str     # 일상 메이트 자리를 넘겨줄 때
    daily_greeting: str     # 새 일상 메이트로 뽑혔을 때
    quick_tasks: tuple[str, ...]
    welcome_back: str
    chemi_stages: dict[str, str]

    def chemi_guide(self, score: int) -> tuple[str, str]:
        _, key, label = chemi_stage_for(score)
        return label, self.chemi_stages.get(key, "")

    def public(self) -> CharacterPublic:
        return CharacterPublic(
            id=self.id,  # type: ignore[arg-type]
            name=self.name,
            title=self.title,
            tone=self.tone,
            area=self.area,
            area_name=self.area_name,
            domains=list(self.domains),
            quick_tasks=list(self.quick_tasks),
            stickers=list(self.stickers),
            default_sticker=self.default_sticker,
        )

    def valid_sticker(self, sticker_id: str | None) -> str:
        return sticker_id if sticker_id in self.stickers else self.default_sticker

    def unlocked_stickers(self, score: int) -> dict[str, str]:
        lv, _, _ = chemi_stage_for(score)
        out = {sid: desc for sid, desc in self.stickers.items() if sticker_unlock_level(sid) <= lv}
        return out or dict(self.stickers)

    def locked_stickers(self, score: int) -> list[tuple[str, int]]:
        lv, _, _ = chemi_stage_for(score)
        return [
            (sid, sticker_unlock_level(sid))
            for sid in self.stickers
            if sticker_unlock_level(sid) > lv
        ]

    def bridge_template(self, to_id: str, rng: random.Random) -> str:
        pool = self.bridge_out_to.get(to_id) or self.bridge_out
        return rng.choice(pool)

    def intro_template(self, rng: random.Random) -> str:
        return rng.choice(self.intro_on_handoff)

    def offer_template(self, urgent: bool, rng: random.Random) -> str:
        return rng.choice(self.offer_urgent if urgent else self.offer_lines)


def fill_names(template: str, *, to: str | None = None, frm: str | None = None) -> str:
    values: dict[str, str] = {}
    for prefix, name in (("to", to), ("from", frm)):
        if name is not None:
            values[prefix] = name
            values.update({f"{prefix}_{k}": josa(name, k) for k in JOSA})
    return template.format(**values)


_NARRATION_RE = re.compile(r"^\s*\(([^)]*)\)\s*(.*)$", re.S)


def split_narration(line: str) -> tuple[str, str]:
    """'(안경을 올리며) 안녕!' -> ('안경을 올리며', '안녕!')"""
    m = _NARRATION_RE.match(line)
    return (m.group(1).strip(), m.group(2).strip()) if m else ("", line.strip())


def _load(path: Path) -> Character:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    stickers = dict(raw["stickers"])
    for key in ("default_sticker", "bridge_sticker"):
        if raw[key] not in stickers:
            raise ValueError(f"{path.name}: {key}={raw[key]} 가 stickers 목록에 없음")
    return Character(
        id=raw["id"],
        name=raw["name"],
        title=raw["title"],
        tone=raw["tone"],
        area=raw["area"],
        area_name=raw["area_name"],
        temperature=float(raw.get("temperature", 0.4)),
        domains=tuple(Domain(d) for d in raw["domains"]),
        persona=" ".join(raw["persona"].split()),
        specialist_role=" ".join(raw["specialist_role"].split()),
        guardrails=tuple(raw.get("guardrails", [])),
        stickers=stickers,
        default_sticker=raw["default_sticker"],
        bridge_sticker=raw["bridge_sticker"],
        intro_on_handoff=tuple(raw["intro_on_handoff"]),
        bridge_out=tuple(raw["bridge_out"]),
        bridge_out_to={k: tuple(v) for k, v in (raw.get("bridge_out_to") or {}).items()},
        bridge_return=raw["bridge_return"],
        offer_lines=tuple(raw["offer_lines"]),
        offer_urgent=tuple(raw["offer_urgent"]),
        daily_touch=raw["daily_touch"],
        daily_opener=raw["daily_opener"],
        entry_line=raw["entry_line"],
        daily_handover=raw["daily_handover"],
        daily_greeting=raw["daily_greeting"],
        quick_tasks=tuple(raw["quick_tasks"]),
        welcome_back=raw["welcome_back"],
        chemi_stages=dict(raw.get("chemi_stages") or {}),
    )


class CharacterRegistry:
    def __init__(self, characters: dict[str, Character]) -> None:
        missing = set(CHARACTER_IDS) - set(characters)
        if missing:
            raise ValueError(f"캐릭터 설정 누락: {sorted(missing)}")
        self._chars = characters
        self._owner: dict[Domain, str] = {}
        for c in characters.values():
            for d in c.domains:
                if d in self._owner:
                    raise ValueError(f"분야 {d.value} 담당이 중복됨: {self._owner[d]}, {c.id}")
                self._owner[d] = c.id

    def __contains__(self, cid: str) -> bool:
        return cid in self._chars

    def __getitem__(self, cid: str) -> Character:
        return self._chars[cid]

    def all(self) -> list[Character]:
        return [self._chars[c] for c in CHARACTER_IDS]

    def owner_of(self, domain: Domain) -> str | None:
        """전문 영역 담당 캐릭터. smalltalk·daily_money 는 담당이 없다 (일상 메이트가 직접)."""
        return self._owner.get(domain)


@lru_cache(maxsize=1)
def load_registry() -> CharacterRegistry:
    chars = {c.id: c for c in (_load(p) for p in sorted(DATA_DIR.glob("*.yaml")))}
    return CharacterRegistry(chars)
