"""Publish signed stories and park social drafts behind the human-review gate.

Outputs (paths relative to output_dir / drafts_dir):
  news.json               signed stories, newest first (your site reads this; auto-published)
  digest-YYYY-MM-DD.md    the day's digest, every story signed
  social/YYYY-MM-DD-*.md  social post drafts with `status: needs_review` (never posted by this repo)
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from . import sign as signing
from .text import normalize_url, slugify

REVIEW_STATES = ("needs_review", "approved", "rejected")


def read_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def known_urls(out_dir: Path) -> set:
    rows = read_json(Path(out_dir) / "news.json", [])
    urls = set()
    for r in rows if isinstance(rows, list) else []:
        for u in [r.get("url", ""), *r.get("sources", [])]:
            if u:
                urls.add(normalize_url(u))
    return urls


def write_news(out_dir: Path, stories: list, keep: int) -> Path:
    path = Path(out_dir) / "news.json"
    old = read_json(path, [])
    old = old if isinstance(old, list) else []
    ids = {s["id"] for s in stories}
    rows = stories + [r for r in old if r.get("id") not in ids]
    rows.sort(key=lambda r: r.get("published_at", ""), reverse=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows[:keep], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def digest_markdown(title: str, day: str, stories: list) -> str:
    lines = [f"# {title} — {day}", ""]
    for s in stories:
        lines += [f"## {s['headline']}", "", s["summary"], ""]
        lines += [f"- {p}" for p in s.get("points", [])]
        if s.get("points"):
            lines.append("")
        lines += [f"Source: [{s['source']}]({s['url']})" + (f" · also: {len(s['sources']) - 1} more" if len(s["sources"]) > 1 else ""), "",
                  s["signature"], ""]
    if not stories:
        lines += ["No new stories passed the threshold today.", ""]
    return "\n".join(lines)


def write_digest(out_dir: Path, title: str, day: str, stories: list) -> Path:
    path = Path(out_dir) / f"digest-{day}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(digest_markdown(title, day, stories), encoding="utf-8")
    return path


# ---------- social drafts and the review gate ----------

def _front_matter(meta: dict) -> str:
    return "---\n" + "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in meta.items()) + "---\n"


def parse_draft(text: str):
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, flags=re.S)
    if not m:
        raise ValueError("draft has no front matter")
    meta = {}
    for line in m[1].splitlines():
        key, _, value = line.partition(":")
        try:
            meta[key.strip()] = json.loads(value.strip())
        except ValueError:
            meta[key.strip()] = value.strip()
    return meta, m[2]


def write_social_draft(drafts_dir: Path, registry: dict, story: dict, post: str, now: dt.datetime) -> Path:
    n = len(story["sources"])
    meta = {"status": "needs_review", "agent": "post-writer", "reviewer": "", "sources": n,
            "story_id": story["id"], "story_url": story["url"], "created": now.isoformat(timespec="seconds")}
    body = signing.sign(post, registry, "post-writer", n, reviewer="pending")
    path = Path(drafts_dir) / "social" / f"{now:%Y-%m-%d}-{slugify(story['headline'])}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_front_matter(meta) + "\n" + body, encoding="utf-8")
    return path


def review(path: Path, registry: dict, reviewer: str, decision: str = "approved", now: dt.datetime | None = None) -> str:
    """Human gate: mark a draft approved/rejected and re-sign it with the reviewer's name."""
    reviewer = (reviewer or "").strip()
    if not reviewer or reviewer.lower() in ("auto", "pending", "none"):
        raise ValueError("a real reviewer name is required")
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be approved or rejected")
    meta, body = parse_draft(Path(path).read_text(encoding="utf-8"))
    if meta.get("status") != "needs_review":
        raise ValueError(f"draft is already {meta.get('status')}")
    meta.update({"status": decision, "reviewer": reviewer,
                 "reviewed": (now or dt.datetime.now(dt.timezone.utc)).isoformat(timespec="seconds")})
    agent = meta.get("agent") or signing.signed_by(body, registry) or "post-writer"
    body = signing.sign(body.lstrip("\n"), registry, agent, int(meta.get("sources") or 0), reviewer=reviewer)
    Path(path).write_text(_front_matter(meta) + "\n" + body, encoding="utf-8")
    return decision
