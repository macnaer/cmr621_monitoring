import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PLUGINS = Path(__file__).resolve().parents[1] / "bootstrap" / "plugins"
sys.path.insert(0, str(PLUGINS))

from check_dhcp_pool_usage import CRITICAL, OK, UNKNOWN, WARNING, evaluate


def pool(used, capacity=200, name="fixture-a"):
    return {"name": name, "capacity": capacity, "used": used}


class TestPoolUsage(unittest.TestCase):
    def test_threshold_boundaries_and_recovery(self):
        for used, expected in [
            (200, CRITICAL), (199, WARNING), (160, WARNING), (159, OK), (0, OK)
        ]:
            with self.subTest(used=used):
                self.assertEqual(evaluate([pool(used)], ["fixture-a"], 80, 100)[0], expected)

    def test_configurable_critical_threshold(self):
        self.assertEqual(evaluate([pool(190)], ["fixture-a"], 80, 95)[0], CRITICAL)
        self.assertEqual(evaluate([pool(189)], ["fixture-a"], 80, 95)[0], WARNING)

    def test_percentage_display_stays_below_threshold(self):
        state, detail = evaluate([pool(79999, 100000)], ["fixture-a"], 80, 100)
        self.assertEqual(state, OK)
        self.assertIn("79.99%", detail)

    def test_missing_pool_hides_neither_valid_details_nor_data_error(self):
        state, detail = evaluate([pool(10)], ["fixture-a", "fixture-b"], 80, 100)
        self.assertEqual(state, UNKNOWN)
        self.assertIn("fixture-a: 10/200 used", detail)
        self.assertIn("fixture-b: missing pool data", detail)

    def test_empty_snapshot_marks_each_pool_missing(self):
        state, detail = evaluate([], ["fixture-a", "fixture-b"], 80, 100)
        self.assertEqual(state, UNKNOWN)
        self.assertEqual(detail.count("missing pool data"), 2)

    def test_unknown_takes_priority_over_warning(self):
        state, detail = evaluate([pool(160)], ["fixture-a", "fixture-b"], 80, 100)
        self.assertEqual(state, UNKNOWN)
        self.assertIn("WARNING fixture-a", detail)

    def test_critical_takes_priority_over_partial_data_errors(self):
        state, detail = evaluate(
            [pool(200), pool(0, capacity=0, name="fixture-b"), None],
            ["fixture-a", "fixture-b", "fixture-c"],
            80,
            100,
        )
        self.assertEqual(state, CRITICAL)
        self.assertTrue(detail.startswith("CRITICAL fixture-a"))
        self.assertIn("fixture-b: invalid capacity or used count", detail)
        self.assertIn("fixture-c: missing pool data", detail)
        self.assertIn("Malformed pool records: 1", detail)

    def test_other_named_pools_do_not_change_state(self):
        state, detail = evaluate(
            [pool(10), pool(200, name="fixture-b")], ["fixture-a"], 80, 100
        )
        self.assertEqual(state, OK)
        self.assertNotIn("fixture-b", detail)

    def test_duplicate_pool_is_ambiguous_even_if_one_record_is_critical(self):
        state, detail = evaluate([pool(200), pool(0)], ["fixture-a"], 80, 100)
        self.assertEqual(state, UNKNOWN)
        self.assertIn("fixture-a: duplicate pool records", detail)

    def test_invalid_counts(self):
        for record in [
            pool(-1), pool(201), pool(True), pool(0, False), pool(0, 0),
            pool(80.0), pool("80"), {"name": "fixture-a", "capacity": 200},
        ]:
            with self.subTest(record=record):
                self.assertEqual(evaluate([record], ["fixture-a"], 80, 100)[0], UNKNOWN)


class TestCheckCLI(unittest.TestCase):
    args = ("--warning", "80", "--critical", "100", "--pool", "fixture-a")
    snapshot = json.dumps([pool(160)]).encode("utf-8")

    def run_check(self, *args, payload=b""):
        return subprocess.run(
            [sys.executable, "-B", str(PLUGINS / "check_dhcp_pool_usage.py"), *args],
            input=payload,
            capture_output=True,
            timeout=5,
        )

    def assert_state(self, result, code, label):
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertTrue(result.stdout.startswith(f"{label} - ".encode()), result.stdout)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertEqual(result.stderr, b"")

    def test_reads_standard_input(self):
        self.assert_state(self.run_check(*self.args, payload=self.snapshot), WARNING, "WARNING")

    def test_reads_snapshot_file_and_accepts_multiple_expected_pools(self):
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "pools.json"
            snapshot.write_text(json.dumps([pool(10), pool(200, name="fixture-b")]), encoding="utf-8")
            result = self.run_check(*self.args, "--pool", "fixture-b", "--snapshot", str(snapshot))
        self.assert_state(result, CRITICAL, "CRITICAL")

    def test_missing_snapshot_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "missing.json")
            result = self.run_check(*self.args, "--snapshot", path, payload=self.snapshot)
        self.assert_state(result, UNKNOWN, "UNKNOWN")

    def test_damaged_snapshots(self):
        for payload in (
            b"", b"{", b"{}", b"null", b"[]", b"\xff", b"[null]",
            b'[{"name":"fixture-a","capacity":200,"used":1,"used":200}]',
            b'[{"name":"fixture-a","capacity":200,"used":NaN}]',
            b"[" * 2000 + b"]" * 2000,
        ):
            with self.subTest(payload=payload[:80]):
                self.assert_state(self.run_check(*self.args, payload=payload), UNKNOWN, "UNKNOWN")

    def test_missing_expected_pool_exit_code(self):
        result = self.run_check(*self.args, "--pool", "fixture-b", payload=self.snapshot)
        self.assert_state(result, UNKNOWN, "UNKNOWN")
        self.assertIn(b"fixture-b: missing pool data", result.stdout)

    def test_invalid_arguments_use_unknown_exit_code(self):
        for args in (
            (), self.args[:-2], self.args + ("--extra",), self.args + ("--snapshot",),
            self.args + ("--pool", "fixture-a"), self.args + ("--pool", "invalid\nname"),
            self.args + ("--warning", "x"), self.args + ("--warning", "0"),
            self.args + ("--warning", "100"), self.args + ("--critical", "79"),
            self.args + ("--critical", "101"), self.args + ("--critical", "99.5"),
            self.args + ("--crit", "90"),
        ):
            with self.subTest(args=args):
                self.assert_state(self.run_check(*args, payload=self.snapshot), UNKNOWN, "UNKNOWN")

    def test_argument_error_does_not_echo_input(self):
        result = self.run_check(*self.args, "--critical", "fixture\nprivate")
        self.assert_state(result, UNKNOWN, "UNKNOWN")
        self.assertNotIn(b"private", result.stdout)

    def test_help(self):
        result = self.run_check("--help")
        self.assertEqual(result.returncode, OK)
        self.assertIn(b"--critical", result.stdout)
        self.assertEqual(result.stderr, b"")
