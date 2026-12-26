"""Validates citation markers against the passages that were actually retrieved."""

import re

from app.models.domain import RetrievedPassage

_MARKER = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def resolve_citations(
    answer: str, passages: list[RetrievedPassage]
) -> tuple[str, list[RetrievedPassage], int]:
    """Return (answer without invalid markers, cited passages, number of markers removed).

    `[1, 2]` is normalised to `[1][2]` so the interface can link each number.
    """
    by_rank = {p.rank: p for p in passages}
    cited: dict[int, RetrievedPassage] = {}
    removed = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal removed
        valid = []
        for number in map(int, re.findall(r"\d+", match.group(1))):
            if number in by_rank:
                cited[number] = by_rank[number]
                valid.append(f"[{number}]")
            else:
                removed += 1
        return "".join(valid)

    cleaned = _MARKER.sub(replace, answer)
    if removed:
        cleaned = re.sub(r"[ \t]+([.,;:])", r"\1", cleaned)
    return cleaned, [cited[n] for n in sorted(cited)], removed
