"""Merge duplicates: same URL, or the same event covered by several outlets (similar titles)."""
from __future__ import annotations

import re

from .text import normalize_url


def title_grams(title: str) -> set:
    """Latin words (lowercase) plus CJK bigrams. Numbers are ignored: dates and amounts collide too often."""
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]+", title)}
    for run in re.findall(r"[一-鿿]+", title):
        words |= {run[i:i + 2] for i in range(len(run) - 1)}
    return words


def similar_titles(left: str, right: str) -> bool:
    """Same event? Shared words > half of the shorter title and Dice >= 0.45 (prefer missing a merge to a wrong one)."""
    a, b = title_grams(left), title_grams(right)
    if not a or not b:
        return False
    common = len(a & b)
    return common / min(len(a), len(b)) > 0.5 and 2 * common / (len(a) + len(b)) >= 0.45


def merge(items: list, known_urls: set = frozenset()) -> list:
    """Best item per URL, then fold similar titles into the higher-scored story (other URLs go to `also`)."""
    best = {}
    for row in items:
        key = normalize_url(row["url"])
        if key in known_urls:
            continue
        if key not in best or row["score"] > best[key]["score"]:
            best[key] = row
    rows = sorted(best.values(), key=lambda r: (r["score"], r["published_at"]), reverse=True)
    merged = []
    for row in rows:
        twin = next((old for old in merged if similar_titles(old["title"], row["title"])), None)
        if twin:
            twin.setdefault("also", []).append({"url": row["url"], "outlet": row["outlet"], "title": row["title"]})
        else:
            merged.append(dict(row))
    return merged
