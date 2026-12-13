"""L2 PII 마스커. LLM 으로 가기 전에 정형 개인정보를 정규식으로 가린다.

한글 바로 뒤에 숫자가 붙는 경우(예: '010-1234-5678이야')도 잡도록
\\b 대신 숫자 경계 lookaround 를 쓴다. 순서가 중요하다: 긴/구체적 패턴 먼저.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_ND = r"(?<!\d)"   # 앞이 숫자가 아님
_NA = r"(?!\d)"    # 뒤가 숫자가 아님

_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("rrn", "[주민번호]", re.compile(_ND + r"\d{6}\s*-\s*[1-8]\d{6}" + _NA)),
    ("card", "[카드번호]", re.compile(_ND + r"\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{4}" + _NA)),
    ("phone", "[전화번호]", re.compile(_ND + r"01[016789][- ]?\d{3,4}[- ]?\d{4}" + _NA)),
    ("account", "[계좌번호]", re.compile(_ND + r"\d{2,6}-\d{2,6}-\d{2,8}(?:-\d{1,3})?" + _NA)),
    ("email", "[이메일]", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("address", "[상세주소]", re.compile(r"\d{1,4}\s*동\s*\d{1,5}\s*호|\d{1,5}(?:-\d{1,5})?\s*번지")),
]

# 이 유형이 나오면 LLM 진입 전에 경고 태그를 단다 (마스킹은 항상 함)
HIGH_RISK = {"rrn", "card", "account"}


@dataclass
class MaskResult:
    text: str
    found: list[str] = field(default_factory=list)

    @property
    def high_risk(self) -> bool:
        return any(f in HIGH_RISK for f in self.found)


def mask_pii(text: str) -> MaskResult:
    found: list[str] = []
    for kind, token, pattern in _PATTERNS:
        text, n = pattern.subn(token, text)
        if n:
            found.append(kind)
    return MaskResult(text=text, found=found)
