"""응답의 카드(cards) 읽기 도우미."""


def card(body: dict, kind: str) -> dict | None:
    """그 종류의 첫 카드 (없으면 None)."""
    return next((c for c in body["cards"] if c["type"] == kind), None)


def kinds(body: dict) -> list[str]:
    return [c["type"] for c in body["cards"]]


def link(body: dict) -> str:
    """붙은 공식 이관 버튼 id (없으면 'none')."""
    c = card(body, "link")
    return c["id"] if c else "none"
