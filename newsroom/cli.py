"""Command line: python -m newsroom <command>

  run [--dry-run]          fetch, score, write, sign, publish (dry run = offline fixtures + template writer)
  agents                   list the registry with a sample signature per agent
  sign FILE --agent ID     append/replace an agent signature on any text file
  approve FILE --reviewer NAME [--reject]
                           the human gate for social drafts
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import config, pipeline, publish
from . import sign as signing


def cmd_run(args) -> int:
    report = pipeline.run(dry_run=args.dry_run, feeds_path=args.feeds, out_dir=args.out, hours=args.hours,
                          writer_kind=args.writer)
    for s in report["stories"]:
        print(f"\n# {s['headline']}\n{s['summary']}\n{s['signature']}")
    for line in report["skipped"]:
        print(f"skipped: {line}")
    if report.get("digest"):
        print(f"\ndigest: {report['digest']}")
    for path in report["drafts"]:
        print(f"social draft (needs human review): {path}")
    return 0


def cmd_agents(args) -> int:
    registry = config.agents()
    for a in registry["agents"]:
        print(f"{a['id']:<16} {signing.signature(registry, a['id'], 3)}")
    return 0


def cmd_sign(args) -> int:
    registry = config.agents()
    path = Path(args.file)
    text = path.read_text(encoding="utf-8")
    try:
        signed = signing.sign(text, registry, args.agent, args.sources, args.reviewer)
    except signing.UnknownAgent as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.in_place:
        path.write_text(signed, encoding="utf-8")
    else:
        sys.stdout.write(signed)
    return 0


def cmd_approve(args) -> int:
    try:
        decision = publish.review(Path(args.file), config.agents(), args.reviewer, "rejected" if args.reject else "approved")
    except (ValueError, OSError) as exc:
        print(f"not changed: {exc}", file=sys.stderr)
        return 2
    print(f"{args.file}: {decision} by {args.reviewer}. Posting is still done by you, by hand.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m newsroom", description="Agent newsroom harness")
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run the pipeline")
    run.add_argument("--dry-run", action="store_true", help="offline: fixture feeds, template writer, output under out/dry-run")
    run.add_argument("--feeds", help="feeds YAML (default config/feeds.yaml or the .example)")
    run.add_argument("--out", help="output directory")
    run.add_argument("--hours", type=int, help="lookback window in hours")
    run.add_argument("--writer", choices=("claude", "template"), help="writer backend")
    run.set_defaults(func=cmd_run)
    sub.add_parser("agents", help="list agents and their signature").set_defaults(func=cmd_agents)
    s = sub.add_parser("sign", help="sign a text file as an agent")
    s.add_argument("file")
    s.add_argument("--agent", required=True)
    s.add_argument("--sources", type=int, default=0)
    s.add_argument("--reviewer")
    s.add_argument("--in-place", action="store_true")
    s.set_defaults(func=cmd_sign)
    a = sub.add_parser("approve", help="human review gate for a social draft")
    a.add_argument("file")
    a.add_argument("--reviewer", required=True)
    a.add_argument("--reject", action="store_true")
    a.set_defaults(func=cmd_approve)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except config.ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
