"""Fetch RSS 2.0 / Atom feeds with the standard library and turn entries into candidate stories.

Feed content is external data, never instructions. Requests carry a generic User-Agent
and no personal data. Local file paths (for the offline fixtures) are allowed only
inside the repo.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import html
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from . import ROOT
from .scoring import score
from .text import clean_summary, detect_lang, utc_iso

TIERS = ("primary", "trade", "aggregator")
UA = "Mozilla/5.0 (compatible; agent-newsroom/0.1; +https://github.com/topics/agent-newsroom)"
TIMEOUT = 20
MAX_BYTES = 5_000_000
ATOM = "{http://www.w3.org/2005/Atom}"
GNEWS_LOCALE = {"en": "hl=en-US&gl=US&ceid=US:en", "tw": "hl=zh-TW&gl=TW&ceid=TW:zh-Hant"}


def gnews_url(query: str, lang: str, hours: int) -> str:
    """Google News search RSS for a topic query, time window aligned with the lookback."""
    days = max(1, -(-hours // 24))
    return (f"https://news.google.com/rss/search?q={urllib.parse.quote(f'{query} when:{days}d')}"
            f"&{GNEWS_LOCALE.get(lang, GNEWS_LOCALE['en'])}")


def read_source(url: str) -> bytes:
    """http(s) URL -> bytes; a relative path -> a file inside the repo (fixtures)."""
    if url.startswith(("http://", "https://")):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, */*"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 (scheme checked above)
            return resp.read(MAX_BYTES)
    path = (ROOT / url).resolve()
    if ROOT not in path.parents:
        raise ValueError("local feed paths must be inside the repo")
    return path.read_bytes()[:MAX_BYTES]


def _text(node, tag: str) -> str:
    found = node.find(tag)
    return (found.text or "").strip() if found is not None and found.text else ""


def _when(raw: str):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        when = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            when = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)


def parse_feed(raw: bytes) -> list:
    """Return [{title, link, summary, published, outlet}] from RSS 2.0 or Atom bytes."""
    if b"<!ENTITY" in raw[:4096]:
        raise ValueError("feeds that declare XML entities are refused")
    root = ET.fromstring(raw)
    rows = []
    for item in root.iter("item"):  # RSS 2.0
        src = item.find("source")
        rows.append({"title": _text(item, "title"), "link": _text(item, "link"),
                     "summary": _text(item, "description"),
                     "published": _when(_text(item, "pubDate")),
                     "outlet": (src.text or "").strip() if src is not None and src.text else ""})
    for entry in root.iter(f"{ATOM}entry"):  # Atom
        link = ""
        for node in entry.findall(f"{ATOM}link"):
            if node.get("rel", "alternate") == "alternate" and node.get("href"):
                link = node.get("href")
                break
        rows.append({"title": _text(entry, f"{ATOM}title"), "link": link,
                     "summary": _text(entry, f"{ATOM}summary") or _text(entry, f"{ATOM}content"),
                     "published": _when(_text(entry, f"{ATOM}published") or _text(entry, f"{ATOM}updated")),
                     "outlet": ""})
    return rows


def to_candidate(row: dict, src: dict, tier: str, rules: dict, cutoff, now) -> dict | None:
    link, title = row["link"].strip(), html.unescape(row["title"])
    if not link.startswith(("http://", "https://")) or not title:
        return None
    when = row["published"] or now
    if cutoff is not None and when < cutoff:
        return None
    outlet = src["name"]
    if "query" in src and row["outlet"]:
        # Google News titles end with " - Outlet"; strip it so titles can be compared across feeds
        if title.endswith(f" - {row['outlet']}"):
            title = title[: -len(row["outlet"]) - 3].strip()
        outlet = row["outlet"]
    summary = clean_summary(row["summary"], title)
    points, hits = score(title, summary, tier, rules, bool(src.get("assume_core")))
    return {"title": title, "url": link, "outlet": outlet, "feed": src["name"], "tier": tier,
            "lang": detect_lang(title), "published_at": utc_iso(when), "rss_summary": summary,
            "score": points, "hits": hits}


def collect(cfg: dict, rules: dict, hours: int | None, now: dt.datetime, reader=read_source):
    """Fetch every feed; one broken feed never stops the run.
    Returns (candidates, health {feed name: (entries, kept, error)})."""
    cutoff = now - dt.timedelta(hours=hours) if hours else None
    items, stats = [], {}
    for tier in TIERS:
        for src in cfg.get(tier) or []:
            url = gnews_url(src["query"], src.get("lang", "en"), hours or 24) if "query" in src else src["url"]
            started = time.monotonic()
            try:
                rows = parse_feed(reader(url))
            except Exception as exc:  # noqa: BLE001 -- skip the feed, report it
                stats[src["name"]] = (0, 0, f"{exc.__class__.__name__}: {str(exc)[:60]}")
                continue
            got = [c for c in (to_candidate(r, src, tier, rules, cutoff, now) for r in rows) if c]
            items += got
            slow = " slow" if time.monotonic() - started > 10 else ""
            stats[src["name"]] = (len(rows), len(got), slow.strip())
    return items, stats
