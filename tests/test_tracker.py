"""Offline tests for x402-ecosystem-growth.py.

Pins the summary math and the no-data rule against the bundled sample
history. No network access needed or used.
"""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "tracker", ROOT / "x402-ecosystem-growth.py")
tracker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tracker)


class TestFormatHelpers(unittest.TestCase):
    def test_fmt_num(self):
        self.assertEqual(tracker.fmt_num(None), "n/a")
        self.assertEqual(tracker.fmt_num(181462867), "181,462,867")
        self.assertEqual(tracker.fmt_num(1234.5), "1,234.50")

    def test_fmt_change(self):
        self.assertEqual(tracker.fmt_change(None, 5), "n/a")
        self.assertEqual(tracker.fmt_change(5, None), "n/a")
        self.assertEqual(tracker.fmt_change(110, 100), "+10 (+10.0%)")
        self.assertEqual(tracker.fmt_change(90, 100), "-10 (-10.0%)")


class TestSampleHistory(unittest.TestCase):
    def setUp(self):
        self.sample = json.loads((ROOT / "sample-history.json").read_text())

    def test_sample_is_marked_and_has_two_days(self):
        self.assertIn("SAMPLE DATA", self.sample["_note"])
        dates = [s["date"] for s in self.sample["snapshots"]]
        self.assertEqual(dates, ["2026-12-13", "2026-12-14"])

    def test_cardano_is_null_never_estimated(self):
        for snap in self.sample["snapshots"]:
            cardano = snap["chains"]["cardano"]
            self.assertIsNone(cardano["tx"])
            self.assertIsNone(cardano["volume_usd"])
            self.assertIn("do not estimate", cardano["note"])

    def test_base_grew_between_snapshots(self):
        first, last = self.sample["snapshots"]
        self.assertGreater(last["chains"]["base"]["tx"],
                           first["chains"]["base"]["tx"])


if __name__ == "__main__":
    unittest.main()
