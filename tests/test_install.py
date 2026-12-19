import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "ios-icloud-sync"


class InstallTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory(prefix="skill test ")
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.codex = self.home / ".agents/skills" / SKILL.name
        self.legacy = self.home / ".codex/skills" / SKILL.name
        self.claude = self.home / ".claude/skills" / SKILL.name

    def install(self, *args):
        return subprocess.run(
            [ROOT / "install.sh", *args], cwd=self.home, capture_output=True,
            env={"HOME": str(self.home), "PATH": os.environ["PATH"]},
        )

    def test_both_share_the_same_skill_after_reinstall(self):
        self.install().check_returncode()
        self.install("both").check_returncode()
        for target in (self.codex, self.claude):
            self.assertTrue(target.is_symlink())
            self.assertTrue((target / "SKILL.md").samefile(SKILL / "SKILL.md"))
        self.assertFalse(self.legacy.exists())

    def test_single_install_and_existing_codex_link(self):
        self.install("claude").check_returncode()
        self.assertTrue(self.claude.samefile(SKILL))
        self.assertFalse(self.codex.exists())
        self.legacy.parent.mkdir(parents=True)
        self.legacy.symlink_to(SKILL)
        self.install("codex").check_returncode()
        self.assertTrue(self.legacy.samefile(SKILL))
        self.assertFalse(self.codex.exists())

    def test_conflict_preserves_previous_copy_and_skips_other_target(self):
        self.claude.mkdir(parents=True)
        original = self.claude / "SKILL.md"
        original.write_text("local edits")
        self.assertNotEqual(self.install().returncode, 0)
        self.assertEqual(original.read_text(), "local edits")
        self.assertFalse(self.codex.exists())

    def test_broken_link_is_preserved(self):
        self.legacy.parent.mkdir(parents=True)
        self.legacy.symlink_to("missing")
        self.assertNotEqual(self.install().returncode, 0)
        self.assertEqual(os.readlink(self.legacy), "missing")
        self.assertFalse(self.codex.exists())

    def test_comparator_runs_from_another_directory(self):
        self.install("codex").check_returncode()
        script = self.codex / "scripts/compare_snapshots.py"
        expected = self.home / "expected.json"
        actual = self.home / "actual.json"
        data = dict(outcome="read", records=[], files={"file": "a" * 64}, pending=0)
        expected.write_text(json.dumps(data))
        for pending, code in [(0, 0), (1, 1), (-1, 2)]:
            actual.write_text(json.dumps(dict(data, pending=pending)))
            result = subprocess.run(
                [sys.executable, script, expected, actual], cwd=self.home, capture_output=True,
            )
            self.assertEqual(result.returncode, code, result.stderr)

    def test_transitions_from_both_installed_locations(self):
        self.install("both").check_returncode()
        expected = self.home / "expected.json"
        actual = self.home / "actual.json"
        trace = {"complete": True, "steps": [
            {"actor": "A", "event": "paused", "pending": ["p"], "state": {}},
            {"actor": "A", "event": "resumed", "pending": [], "state": {"accepted": 1}},
        ]}
        for path in (expected, actual):
            path.write_text(json.dumps(trace))
        for target in (self.codex, self.claude):
            script = target / "scripts/compare_transitions.py"
            result = subprocess.run(
                [sys.executable, script, expected, actual], cwd=self.home, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)["match"])
