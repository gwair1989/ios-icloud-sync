"""Exercise the installed CLI contracts with synthetic observations only."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "skills/ios-icloud-sync/scripts"
TRACE = {
    "complete": True,
    "steps": [
        {"actor": "A", "event": "deferred", "state": {"copy": None}, "pending": ["edit1"]},
        {"actor": "B", "event": "published", "state": {"copy": "v1"}, "pending": []},
        {"actor": "B", "event": "purged", "state": {"copy": None}, "pending": []},
        {"actor": "A", "event": "resumed", "state": {"copy": None, "writeAttempts": 0},
         "pending": ["edit1"]},
    ],
}


class ComparatorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="synthetic checks ")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def compare(self, expected, *observations, code, script="compare_transitions.py", flags=()):
        paths = []
        for index, sample in enumerate((expected, *observations)):
            path = self.directory / f"private-input-{index}.json"
            if isinstance(sample, bytes):
                path.write_bytes(sample)
            elif isinstance(sample, Path):
                path = sample
            else:
                path.write_text(json.dumps(sample), encoding="utf-8")
            paths.append(path)
        result = subprocess.run(
            [sys.executable, SCRIPTS / script, *flags, *paths],
            cwd=self.directory, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, code, result)
        for private in ("private-input", "edit1", "PRIVATE"):
            self.assertNotIn(private, result.stdout + result.stderr)
        return [json.loads(row) for row in result.stdout.splitlines()]

    def test_same_final_state_does_not_hide_intermediate_publication(self):
        quiet = copy.deepcopy(TRACE)
        del quiet["steps"][1:3]
        rows = self.compare(quiet, TRACE, quiet, code=1)
        self.assertEqual([row["match"] for row in rows], [False, True])
        self.assertEqual(rows[0]["first_difference"]["step"], 2)
        self.assertEqual(rows[0]["actual_steps"], 4)
        self.assertIsNone(rows[1]["first_difference"])

    def test_preserves_order_and_detects_missing_or_repeated_steps(self):
        for steps, number in [
            (TRACE["steps"][:-1], 4),
            (TRACE["steps"] + TRACE["steps"][-1:], 5),
            (TRACE["steps"][:1] + TRACE["steps"][2:0:-1] + TRACE["steps"][-1:], 2),
        ]:
            with self.subTest(number=number):
                row, = self.compare(TRACE, dict(TRACE, steps=steps), code=1)
                self.assertEqual(row["first_difference"]["step"], number)

    def test_distinguishes_operation_identity_actor_and_attempts(self):
        for field, value in (
            ("pending", ["PRIVATE"]),
            ("pending", None),
            ("state", {"copy": None, "writeAttempts": 1}),
            ("state", {"copy": None, "writeAttempts": False}),
            ("actor", "PRIVATE"),
            ("event", "PRIVATE"),
        ):
            with self.subTest(field=field):
                trace = copy.deepcopy(TRACE)
                trace["steps"][-1][field] = value
                row, = self.compare(TRACE, trace, code=1)
                self.assertEqual(row["first_difference"], {"step": 4, "fields": [field]})

    def test_unknown_pending_is_reported_separately(self):
        trace = copy.deepcopy(TRACE)
        trace["steps"][2]["pending"] = None
        row, = self.compare(trace, trace, code=0)
        self.assertTrue(row["match"])
        self.assertEqual(row["pending_observed_steps"], 3)

    def test_refuses_partial_or_invalid_observations(self):
        raw = json.dumps(TRACE).encode()
        cases = [
            {}, dict(TRACE, complete=False), dict(TRACE, complete=1),
            dict(TRACE, steps=TRACE["steps"][:1]), dict(TRACE, unexpected=True),
            b"not-json", b"\xff", self.directory / "missing",
            raw.replace(b'"complete": true', b'"complete": false, "complete": true'),
            raw.replace(b'"writeAttempts": 0', b'"writeAttempts": NaN'),
            raw.replace(b'"deferred"', b'"\\ud800"'),
        ]
        for field, value in (("pending", ["x", "x"]), ("pending", [False]), ("pending", 1),
                             ("state", []), ("actor", " "), ("event", 0), ("extra", 5)):
            trace = copy.deepcopy(TRACE)
            trace["steps"][0][field] = value
            cases.append(trace)
        for index, invalid in enumerate(cases):
            with self.subTest(index=index):
                self.assertEqual(self.compare(TRACE, invalid, code=2), [])
        self.assertEqual(self.compare(cases[1], TRACE, code=2), [])
        self.compare(TRACE, dict(TRACE, steps=TRACE["steps"][:-1]), cases[1], code=2)

    def test_refuses_same_file_via_another_name(self):
        path = self.directory / "expected"
        path.write_text(json.dumps(TRACE))
        alias = self.directory / "other"
        alias.symlink_to(path)
        self.assertEqual(self.compare(path, alias, code=2), [])

    def test_snapshot_detects_lost_field_extra_record_and_changed_order(self):
        row = {"type": "card", "id": "1", "fields": {"title": "X", "author": "Z",
                                                    "attachments": ["first", "second"]}}
        expected = {"outcome": "restored", "records": [row], "files": {}, "pending": 0}
        missing = copy.deepcopy(expected)
        del missing["records"][0]["fields"]["author"]
        extra = dict(expected, records=[row, dict(row, id="2")])
        reordered = copy.deepcopy(expected)
        reordered["records"][0]["fields"]["attachments"].reverse()
        results = self.compare(expected, missing, extra, reordered,
                               code=1, script="compare_snapshots.py")
        self.assertEqual([r["records"]["changed"] for r in results], [1, 0, 1])
        self.assertEqual(results[1]["records"]["extra"], 1)

    def test_same_rounded_date_can_hide_loss_of_local_precision(self):
        def snapshot(timestamp):
            record = {"type": "card", "id": "1", "fields": {"timestamp": timestamp}}
            return {"outcome": "read", "records": [record], "files": {}, "pending": 0}

        self.compare(snapshot(123), snapshot(123), code=0, script="compare_snapshots.py")
        self.compare(snapshot(123400), snapshot(123000), code=1, script="compare_snapshots.py")

    def test_empty_snapshot_requires_explicit_opt_in(self):
        empty = {"outcome": "read", "records": [], "files": {}, "pending": 0}
        self.compare(empty, empty, code=2, script="compare_snapshots.py")
        self.compare(empty, empty, code=0, script="compare_snapshots.py", flags=["--allow-empty"])
