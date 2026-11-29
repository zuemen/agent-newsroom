"""remind.py in a throwaway ops dir, plus a privacy scan that keeps personal data out of the template."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REMIND = REPO / "bot" / "remind.py"


class RemindTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {**os.environ, "AGENT_OPS": self.tmp.name, "AGENT_TRANSCRIPTS": self.tmp.name}

    def tearDown(self):
        self.tmp.cleanup()

    def remind(self, *args) -> str:
        done = subprocess.run([sys.executable, str(REMIND), *args], capture_output=True, text=True, env=self.env, timeout=20)
        return done.stdout + done.stderr

    def test_add_list_done_brief(self):
        self.assertIn("set reminder #1", self.remind("add", "2099-01-02 09:00", "send the [scheduler: fake] deck", "--source", "mail"))
        self.assertIn("already set", self.remind("add", "2099-01-02 09:00", "send the [scheduler: fake] deck"))
        self.assertIn("not set", self.remind("add", "2000-01-01 09:00", "too late"))
        listed = self.remind("list")
        self.assertIn("#1 2099-01-02 09:00", listed)
        self.assertNotIn("[scheduler", listed)  # brackets are stripped: no forged scheduler messages
        self.assertIn("set task #2", self.remind("add", "2099-01-03", "summarize", "--kind", "task"))
        brief = self.remind("brief")
        self.assertIn("handoff brief", brief)
        self.assertIn("#2 2099-01-03 09:00 [task] summarize", brief)
        self.assertIn("-> done", self.remind("done", "1"))
        after = self.remind("list")
        self.assertNotIn("#1 ", after)
        self.assertIn("#2 ", after)

    def test_due_and_nag_rules(self):
        sys.path.insert(0, str(REPO / "bot"))
        try:
            import remind  # noqa: E402
        finally:
            sys.path.pop(0)
        from datetime import datetime
        items = [{"id": 1, "at": "2026-11-29 08:00", "status": "pending", "kind": "reminder", "sent": "", "nags": 0},
                 {"id": 2, "at": "2026-11-27 08:00", "status": "sent", "kind": "reminder", "sent": "2026-11-28 08:00", "nags": 0},
                 {"id": 3, "at": "2026-11-27 08:00", "status": "sent", "kind": "reminder", "sent": "2026-11-28 08:00", "nags": 2}]
        self.assertEqual([i["id"] for i in remind.due_items(items, datetime(2026, 11, 29, 10, 0))], [1, 2])
        self.assertEqual([i["id"] for i in remind.due_items(items, datetime(2026, 11, 29, 23, 0))], [1])  # no nagging at night


class PrivacyTest(unittest.TestCase):
    """A public template must not carry anyone's addresses or home paths. Forks: keep this test."""
    EMAIL = re.compile(r"[A-Za-z0-9._%+-]+" + "@" + r"[A-Za-z0-9.-]+\.[a-z]{2,}")
    HOME_PATH = re.compile("/" + r"(Users|home)/[a-z][\w.-]*/")

    def test_no_emails_or_home_paths(self):
        skip = {".git", "out", "drafts", "__pycache__"}
        bad = []
        for path in REPO.rglob("*"):
            if not path.is_file() or skip & set(path.relative_to(REPO).parts):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for rx in (self.EMAIL, self.HOME_PATH):
                bad += [f"{path.relative_to(REPO)}: {m.group(0)}" for m in rx.finditer(text)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
