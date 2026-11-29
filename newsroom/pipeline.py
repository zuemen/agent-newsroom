"""The newsroom run: fetch -> score -> tag -> dedupe -> write -> sign -> publish (+ social drafts behind the gate)."""
from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path

from . import ROOT, config, dedupe, fetch, publish
from . import sign as signing
from .scoring import tags_for
from .text import normalize_url
from .write import ClaudeWriter, TemplateWriter, WriteSkipped, validate

FIXTURE_FEEDS = "examples/feeds.fixture.yaml"


def story_id(url: str) -> str:
    return hashlib.sha256(normalize_url(url).encode("utf-8")).hexdigest()[:12]


def pick_writer(kind: str, cfg: dict, log=print):
    if kind == "template":
        return TemplateWriter(cfg["voice"])
    if not ClaudeWriter.available():
        log("ANTHROPIC_API_KEY is not set; skipping the write step (use --writer template or --dry-run to run offline).")
        return None
    return ClaudeWriter(cfg["voice"], cfg["writer"])


def run(dry_run: bool = False, feeds_path: str | None = None, out_dir: str | None = None, hours: int | None = None,
        writer_kind: str | None = None, now: dt.datetime | None = None, reader=fetch.read_source, writer=None,
        settings_path: str | None = None, log=print) -> dict:
    cfg = config.settings(settings_path)
    tax = config.taxonomy()
    registry = config.agents()
    feeds = config.feeds(feeds_path or (FIXTURE_FEEDS if dry_run else None))
    now = now or dt.datetime.now(dt.timezone.utc)
    tz = dt.timezone(dt.timedelta(hours=float(cfg.get("timezone_offset_hours") or 0)))
    out = Path(out_dir) if out_dir else ROOT / (Path(cfg["output_dir"]) / "dry-run" if dry_run else cfg["output_dir"])
    drafts = out / "drafts" if dry_run else (Path(out_dir) / "drafts" if out_dir else ROOT / cfg["drafts_dir"])
    # fixtures have fixed dates, so a dry run ignores the lookback window
    lookback = None if dry_run and hours is None else (hours or int(cfg["lookback_hours"]))

    items, stats = fetch.collect(feeds, tax["scoring"], lookback, now, reader)
    kept = [i for i in items if i["score"] >= int(cfg["min_score"])]
    # a dry run is repeatable: it does not skip stories already in its own output
    known = set() if dry_run else publish.known_urls(out)
    candidates = dedupe.merge(kept, known)[: int(cfg["top"])]
    failed = [f"{name} ({err})" for name, (_, _, err) in stats.items() if err]
    log(f"feeds {len(stats)} · entries {len(items)} · above threshold {len(kept)} · new stories {len(candidates)}"
        + (f" · problem feeds: {', '.join(failed[:10])}" if failed else ""))

    writer = writer or pick_writer(writer_kind or ("template" if dry_run else "claude"), cfg, log)
    report = {"stories": [], "drafts": [], "skipped": [], "stats": stats, "out": str(out)}
    if writer is None:
        return report

    stories = []
    for item in candidates:
        try:
            draft = writer.write(item)
        except WriteSkipped as exc:
            report["skipped"].append(f"{item['title'][:60]}: {exc}")
            continue
        problems = validate(draft, item, cfg["voice"])
        if problems:
            report["skipped"].append(f"{item['title'][:60]}: {'; '.join(problems)}")
            continue
        sources = [item["url"], *[a["url"] for a in item.get("also", [])]]
        tags = tags_for(item["title"], item.get("rss_summary", ""), tax)
        story = {"id": story_id(item["url"]), "headline": draft["headline"], "summary": draft["summary"],
                 "points": draft.get("points", []), "url": item["url"], "source": item["outlet"], "sources": sources,
                 "tier": item["tier"], "score": item["score"], "topics": tags["topics"], "watch": tags["watch"],
                 "published_at": item["published_at"], "writer": writer.name, "agent": "news-agent"}
        # news-agent stories go straight to the site, so the reviewer is "auto"
        story["signature"] = signing.signature(registry, "news-agent", len(sources), reviewer="auto")
        stories.append(story)

    day = now.astimezone(tz).date().isoformat()
    publish.write_news(out, stories, int(cfg["keep"]))
    publish.write_digest(out, cfg["name"], day, stories)
    report["stories"] = stories
    report["digest"] = str(out / f"digest-{day}.md")

    if cfg["social"].get("enabled"):
        for story in stories[: int(cfg["social"].get("per_run", 1))]:
            try:
                post = writer.social(story)
            except WriteSkipped as exc:
                report["skipped"].append(f"social draft for {story['headline'][:50]}: {exc}")
                continue
            report["drafts"].append(str(publish.write_social_draft(drafts, registry, story, post, now)))
    return report
