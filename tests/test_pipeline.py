"""End-to-end and unit tests for the newsroom package. Offline: no test touches the network."""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from newsroom import ROOT, cli, config, dedupe, fetch, miniyaml, pipeline, publish
from newsroom import sign as signing
from newsroom.scoring import matches, score
from newsroom.text import clean_summary, normalize_url, to_trad
from newsroom.write import ClaudeWriter, WriteSkipped, number_errors

NOW = dt.datetime(2026, 11, 29, 0, 0, tzinfo=dt.timezone.utc)


def no_network(*_a, **_k):
    raise AssertionError("tests must not use the network")


class YamlTest(unittest.TestCase):
    def test_subset_parser_reads_every_config(self):
        for path in [*sorted((ROOT / "config").glob("*.yaml")), ROOT / "examples" / "feeds.fixture.yaml"]:
            with self.subTest(path=path.name):
                data = miniyaml.parse(path.read_text(encoding="utf-8"))
                self.assertIsInstance(data, dict)
                try:
                    import yaml  # type: ignore
                except ImportError:
                    continue
                self.assertEqual(data, yaml.safe_load(path.read_text(encoding="utf-8")))

    def test_subset_features(self):
        text = ('a: 1\nb: "x: y"  # comment\nc: [p, "q r", {k: [1, 2]}]\nd:\n  - e: 1\n    f: no\n  - plain\n'
                'g:\n- 1\n- 2.5\nh: true\ni: ~\nlong: [a,\n  b]\n"quoted*": 3\n')
        self.assertEqual(miniyaml.parse(text), {
            "a": 1, "b": "x: y", "c": ["p", "q r", {"k": [1, 2]}], "d": [{"e": 1, "f": "no"}, "plain"],
            "g": [1, 2.5], "h": True, "i": None, "long": ["a", "b"], "quoted*": 3})

    def test_unsupported_feature_is_an_error(self):
        with self.assertRaises(miniyaml.YamlError):
            miniyaml.parse("a: |\n  text\n")


class ScoringTest(unittest.TestCase):
    def test_matches_rules(self):
        self.assertTrue(matches("tokeniz*", "Bank tokenized a bond"))
        self.assertFalse(matches("DID", "the bank did it"))
        self.assertTrue(matches("DID", "W3C DID standard"))
        self.assertTrue(matches("穩定幣", "稳定币新规"))  # simplified text, traditional keyword
        self.assertFalse(matches("SEC", "second"))

    def test_s2t_table_is_paired(self):
        self.assertEqual(to_trad("稳定币监管"), "穩定幣監管")

    def test_score_core_and_noise(self):
        sc = config.taxonomy()["scoring"]
        good, hits = score("Bank settles tokenized bond", "", "trade", sc)
        noise, _ = score("Token price prediction", "airdrop on the blockchain", "trade", sc)
        off, _ = score("City marathon", "runners", "primary", sc)
        self.assertGreater(good, 3)
        self.assertIn("tokeniz", hits)
        self.assertLess(noise, 3)
        self.assertLess(off, 0)

    def test_text_helpers(self):
        self.assertEqual(normalize_url("HTTPS://Ex.COM/a/?utm_source=x&id=1#frag"), "https://ex.com/a?id=1")
        self.assertEqual(clean_summary("&lt;b&gt;Hi&lt;/b&gt; there. The post X appeared first on Y."), "Hi there.")


class FetchTest(unittest.TestCase):
    def test_parses_rss_and_atom(self):
        rss = fetch.parse_feed(fetch.read_source("examples/feeds/wire.rss.xml"))
        atom = fetch.parse_feed(fetch.read_source("examples/feeds/regulator.atom.xml"))
        self.assertEqual(len(rss), 3)
        self.assertEqual(len(atom), 2)
        self.assertTrue(atom[0]["link"].startswith("https://"))
        self.assertIsNotNone(rss[0]["published"])

    def test_refuses_entities_and_outside_paths(self):
        with self.assertRaises(ValueError):
            fetch.parse_feed(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>')
        with self.assertRaises(ValueError):
            fetch.read_source("../outside.xml")

    def test_lookback_window(self):
        tax = config.taxonomy()
        feeds = config.feeds(pipeline.FIXTURE_FEEDS)
        all_items, _ = fetch.collect(feeds, tax["scoring"], None, NOW)
        recent, _ = fetch.collect(feeds, tax["scoring"], 24, NOW)
        self.assertEqual(len(all_items), 8)
        self.assertLess(len(recent), len(all_items))

    def test_broken_feed_is_reported_not_fatal(self):
        def reader(url):
            if "wire" in url:
                raise OSError("boom")
            return fetch.read_source(url)
        items, stats = fetch.collect(config.feeds(pipeline.FIXTURE_FEEDS), config.taxonomy()["scoring"], None, NOW, reader)
        self.assertIn("boom", stats["Example Wire"][2])
        self.assertTrue(items)


class DedupeTest(unittest.TestCase):
    def test_similar_titles_merge(self):
        self.assertTrue(dedupe.similar_titles("Example Bank settles first tokenized bond on a public blockchain",
                                              "Example Bank settles first tokenized bond on public blockchain in 4 minutes"))
        self.assertFalse(dedupe.similar_titles("Example Bank settles bond", "City marathon draws record crowd"))


class SignTest(unittest.TestCase):
    def setUp(self):
        self.reg = config.agents()

    def test_signature_has_all_parts(self):
        line = signing.signature(self.reg, "news-agent", 3, "auto")
        for part in ("📰", "news-agent", "compiled", "3 sources", "reviewer: auto", "AGENTS.md#news-agent"):
            self.assertIn(part, line)
        self.assertIn("1 source ", signing.signature(self.reg, "news-agent", 1))

    def test_sign_is_idempotent_and_replaces(self):
        once = signing.sign("Body text.", self.reg, "post-writer", 2, "pending")
        twice = signing.sign(once, self.reg, "post-writer", 2, "Alex")
        self.assertEqual(twice.count("✍️ post-writer"), 1)
        self.assertIn("reviewer: Alex", twice)
        self.assertTrue(twice.startswith("Body text."))
        self.assertEqual(signing.signed_by(twice, self.reg), "post-writer")
        self.assertIsNone(signing.signed_by("unsigned", self.reg))

    def test_alias_and_unknown(self):
        self.assertIn("assistant-bot", signing.signature(self.reg, "zuezue_bot", 0))
        with self.assertRaises(signing.UnknownAgent):
            signing.signature(self.reg, "nobody", 1)

    def test_agents_md_has_an_anchor_per_id_and_alias(self):
        text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        for agent in self.reg["agents"]:
            for name in [agent["id"], *(agent.get("aliases") or [])]:
                with self.subTest(anchor=name):
                    self.assertIn(f'<a id="{name}"></a>', text)


class PipelineTest(unittest.TestCase):
    def run_dry(self, out):
        with mock.patch.object(urllib.request, "urlopen", no_network):
            return pipeline.run(dry_run=True, out_dir=str(out), now=NOW, log=lambda *_: None)

    def test_dry_run_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            report = self.run_dry(out)
            stories = json.loads((out / "news.json").read_text(encoding="utf-8"))
            self.assertEqual(len(stories), 4)  # 8 entries: 2 noise/off-topic, 1 holiday, 1 duplicate merged
            reg = config.agents()
            for s in stories:
                self.assertEqual(signing.signature(reg, "news-agent", len(s["sources"]), "auto"), s["signature"])
            merged = [s for s in stories if len(s["sources"]) == 2]
            self.assertEqual(len(merged), 1)
            digest = Path(report["digest"]).read_text(encoding="utf-8")
            self.assertEqual(digest.count("📰 news-agent"), 4)
            # the social draft waits for a human
            draft = Path(report["drafts"][0])
            meta, body = publish.parse_draft(draft.read_text(encoding="utf-8"))
            self.assertEqual(meta["status"], "needs_review")
            self.assertIn("✍️ post-writer", body)
            self.assertIn("reviewer: pending", body)
            # running again does not duplicate stories
            self.run_dry(out)
            self.assertEqual(len(json.loads((out / "news.json").read_text(encoding="utf-8"))), 4)

    def test_review_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(self.run_dry(Path(tmp))["drafts"][0])
            reg = config.agents()
            for bad in ("", "auto", "pending"):
                with self.assertRaises(ValueError):
                    publish.review(draft, reg, bad)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["approve", str(draft), "--reviewer", "Alex"]), 0)
            meta, body = publish.parse_draft(draft.read_text(encoding="utf-8"))
            self.assertEqual((meta["status"], meta["reviewer"]), ("approved", "Alex"))
            self.assertIn("reviewer: Alex", body)
            self.assertEqual(body.count("✍️ post-writer"), 1)
            with self.assertRaises(ValueError):
                publish.review(draft, reg, "Alex")  # already reviewed

    def test_no_key_skips_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": ""}):
            report = pipeline.run(feeds_path=pipeline.FIXTURE_FEEDS, out_dir=tmp, hours=10_000, now=NOW, log=lambda *_: None)
            self.assertEqual(report["stories"], [])
            self.assertFalse((Path(tmp) / "news.json").exists())


class FakeClient:
    """Stands in for anthropic.Anthropic(); returns queued replies."""
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.messages = self.beta = self
        self.beta.messages = self

    def create(self, **params):
        self.calls.append(params)
        text = self.replies.pop(0)
        return mock.Mock(stop_reason="end_turn", content=[mock.Mock(type="text", text=text)])


class ClaudeWriterTest(unittest.TestCase):
    ITEM = {"title": "Bank settles 250 million euro tokenized bond", "rss_summary": "Settlement took 4 minutes.",
            "outlet": "Example Wire", "published_at": "2026-11-28T07:30:00Z", "also": []}

    def writer(self, replies, **cfg):
        settings = config.settings()
        return ClaudeWriter(settings["voice"], {**settings["writer"], **cfg}, client=FakeClient(replies))

    def test_retries_with_validator_notes(self):
        bad = json.dumps({"headline": "Bank settles 300 million bond", "summary": "x" * 40, "points": []})
        good = json.dumps({"headline": "Bank settles 250 million euro tokenized bond",
                           "summary": "The bank settled a tokenized bond in 4 minutes, using a public blockchain.", "points": []})
        w = self.writer([bad, good])
        draft = w.write(self.ITEM)
        self.assertIn("250", draft["headline"])
        self.assertEqual(len(w.client().calls), 2)
        self.assertIn("300", w.client().calls[1]["messages"][0]["content"])  # the retry note names the bad number
        self.assertEqual(w.client().calls[0]["fallbacks"], "default")

    def test_gives_up_and_respects_call_cap(self):
        bad = json.dumps({"headline": "", "summary": ""})
        with self.assertRaises(WriteSkipped):
            self.writer([bad] * 3).write(self.ITEM)
        with self.assertRaises(WriteSkipped):
            self.writer([bad] * 3, max_calls=1).write(self.ITEM)

    def test_number_check(self):
        self.assertEqual(number_errors(["250 and 4"], "250 million, 4 minutes"), [])
        self.assertTrue(number_errors(["it grew 12%"], "it grew"))


if __name__ == "__main__":
    unittest.main()
