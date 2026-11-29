"""Keyword matching, scoring and tagging. All rules live in the taxonomy config; this file is only the algorithm."""
from __future__ import annotations

import re

from .text import to_trad

ASCII_KW = re.compile(r"[A-Za-z0-9 .\-]+")
UPPER_DOTTED = re.compile(r"[A-Z](\.[A-Z])+\.?")


def matches(kw: str, text: str) -> bool:
    """Does keyword `kw` occur in `text`?

    - CJK keywords: substring match, both sides converted to Traditional first.
    - ASCII keywords: word boundaries. ALL-CAPS acronyms (SEC, DID, U.S.) are
      case-sensitive so the verb "did" does not hit "DID"; others are case-insensitive.
    - A trailing * marks a stem and only relaxes the right boundary (tokeniz* hits tokenized).
    """
    stem = kw.endswith("*")
    k = kw[:-1] if stem else kw
    if not ASCII_KW.fullmatch(k):
        return to_trad(k.lower()) in to_trad(text.lower())
    right = "" if stem else r"(?![A-Za-z0-9])"
    if k.isupper() or UPPER_DOTTED.fullmatch(k):
        return re.search(rf"(?<![A-Za-z0-9]){re.escape(k)}{right}", text) is not None
    return re.search(rf"(?<![a-z0-9]){re.escape(k.lower())}{right}", text.lower()) is not None


def score(title: str, summary: str, tier: str, sc: dict, assume_core: bool = False):
    """Return (points, matched weight keywords).

    1. Weighted keywords count double in the title. `generic` words only count when the
       title also hits a `core` word (e.g. "Polygon" the geometry vs the network).
    2. Combos: bonus when both group a and group b hit.
    3. Cap, then subtract noise words.
    4. Tier bonus only if a core word hit (or the feed is a topic query: assume_core);
       otherwise core_miss_penalty.
    """
    text = f"{title} {summary}"
    core = sc.get("core") or []
    title_core = any(matches(c, title) for c in core)
    generic = set(sc.get("generic") or [])
    hits, s = [], 0
    for kw, w in (sc.get("weights") or {}).items():
        in_t, in_s = matches(kw, title), matches(kw, summary)
        if not (in_t or in_s):
            continue
        if kw in generic and not title_core:
            continue
        s += w * 2 if in_t else w
        hits.append(kw.rstrip("*"))
    for c in sc.get("combos") or []:
        if any(matches(x, text) for x in c["a"]) and any(matches(y, text) for y in c["b"]):
            s += c["bonus"]
    s = min(s, sc.get("cap", 20))
    s += sc.get("noise_penalty", -6) * sum(1 for n in sc.get("noise") or [] if matches(n, text))
    core_hit = assume_core or any(matches(c, text) for c in core)
    s += (sc.get("tier_bonus") or {}).get(tier, 0) if core_hit else sc.get("core_miss_penalty", -8)
    return s, hits


def tags_for(title: str, summary: str, tax: dict) -> dict:
    """Topic and watchlist tags for one story."""
    text = f"{title} {summary}"
    topic_map = (tax.get("scoring") or {}).get("topic_map") or {}
    topics = [t for t, kws in topic_map.items() if any(matches(k, text) for k in kws)]
    watch = [w["id"] for w in tax.get("watchlist") or [] if any(matches(a, text) for a in w.get("aliases") or [])]
    return {"topics": topics, "watch": watch}
