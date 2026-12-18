"""실행 카드(tool)·공식 이관 버튼(link) 레지스트리. 정의는 registry.yaml 하나뿐이다."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

REGISTRY_PATH = Path(__file__).with_name("registry.yaml")


@dataclass(frozen=True)
class Tool:
    id: str
    label: str
    when: str
    llm: bool = True              # LLM 이 고를 수 있는지 (false 면 엔진만 붙임)
    requires_auth: bool = True    # 항상 본인 확인 후 실행


@dataclass(frozen=True)
class Link:
    id: str
    tag: str
    text: str
    button: str
    when: str
    urgent: bool = False


@dataclass(frozen=True)
class ToolRegistry:
    tools: dict[str, Tool]
    links: dict[str, Link]

    def llm_tool_ids(self) -> list[str]:
        return [t.id for t in self.tools.values() if t.llm]

    def prompt_tools(self) -> str:
        """LLM 프롬프트용 한 줄 목록."""
        return " / ".join(f"{t.id} {t.when}" for t in self.tools.values() if t.llm)

    def prompt_links(self) -> str:
        return " / ".join(f"{l.id} {l.when}" for l in self.links.values())


@lru_cache(maxsize=1)
def load_tools() -> ToolRegistry:
    raw = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))
    tools = {tid: Tool(id=tid, label=t["label"], when=t["when"], llm=t.get("llm", True))
             for tid, t in raw["tools"].items()}
    links = {lid: Link(id=lid, tag=l["tag"], text=l["text"], button=l["button"], when=l["when"],
                       urgent=l.get("urgent", False))
             for lid, l in raw["links"].items()}
    return ToolRegistry(tools=tools, links=links)
