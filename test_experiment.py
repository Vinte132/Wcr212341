"""Synthetic fixtures check the experiment machinery, never literary quality."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

from experiment import (RUBRIC, blinded, design, export, jobs, load, pending,
                        report, samples, save, track)
from workshop import plan


def fixture():
    data = json.loads(sys.stdin.read().split("\n", 1)[1])
    prefix = "Ellis walked down to the pier." if "warnings" in data else "Ellis ran. Ellis sat. Ellis stood."
    print(prefix + " tide" * (data["target_words"] - len(prefix.split())))


class Experiments(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        spec = load(Path(__file__).with_name("scenario.json"))
        self.view = plan({"time": 0, "cast": {}}, spec)["view"]
        self.spec = design(self.view, [200, 400, 800], ["free"], 1, 7, 800, ["Ellis"])

    def fill(self):
        for _, c, filename, segment in jobs(self.spec):
            n = 800 if segment is None else c["size"]
            start = "Ellis walked down to the pier." if segment is None else "Ellis ran. Ellis sat. Ellis stood."
            (self.path / filename).write_text(start + " tide" * (n-6))

    def test_equal_budget(self):
        self.assertEqual(self.spec["calls"], 10)
        for size in [200, 400, 800]:
            parts = [s for _, c, _, s in jobs(self.spec) if c["size"] == size and s]
            self.assertEqual(sum(parts, []), self.view["beats"])
            self.assertEqual(len(parts)*size, 800)

    def test_random_blocks(self):
        args = (self.view, [200, 800], ["quick", "slow"], 3, 3, 800, [])
        spec = design(*args)
        self.assertEqual(spec, design(*args))
        for trial in (1, 2, 3):
            self.assertEqual(len({(c["size"], c["approach"]) for c in spec["conditions"]
                                  if c["trial"] == trial}), 4)

    def test_privacy_and_continuation(self):
        first = pending(self.path, self.spec)
        self.assertNotIn("envelope torn", first["prompt"])
        (self.path / first["file"]).write_text("Ellis crossed the bridge.")
        second = pending(self.path, self.spec)
        self.assertIn("Ellis crossed the bridge.", second["prompt"])
        with self.assertRaisesRegex(ValueError, "Missing"):
            report(self.path, self.spec)

    def test_bad_design(self):
        for sizes in ([100], [201], [400, 400], [0]):
            with self.assertRaises(ValueError):
                design(self.view, sizes, ["a"], 1, 0, 800, [])

    def test_paired_changes(self):
        self.fill()
        outcome = report(self.path, self.spec)
        self.assertEqual(outcome["recurrence"]["RF-01"]["cleared"], 3)
        for row in outcome["summary"]:
            self.assertLess(row["mean_rate_change"], 0)
            self.assertEqual(row["eligible"], 1)
            self.assertNotIn("reader_change", row)

    def test_missing_anchor(self):
        self.fill()
        (self.path / "sample-001-revision.txt").write_text("sky " * 800)
        pair = report(self.path, self.spec)["pairs"][0]
        self.assertEqual(pair["revision"]["missing"], ["Ellis"])
        self.assertFalse(pair["eligible"])

    def test_length_gate(self):
        self.fill()
        (self.path / "sample-001-part-1.txt").write_text("Ellis left.")
        self.assertFalse(report(self.path, self.spec)["pairs"][0]["eligible"])

    def test_blind_scores(self):
        self.fill()
        dest = self.path / "reader"
        export(self.path, self.spec, dest)
        sheet = load(dest / "ratings.json")
        self.assertEqual(len(sheet), 6)
        with self.assertRaisesRegex(ValueError, "rating"):
            report(self.path, self.spec, sheet)
        for label, (_, stage, _) in blinded(self.path, self.spec).items():
            sheet[label].update(dict.fromkeys(RUBRIC, 4 if stage == "original" else 2))
        row = report(self.path, self.spec, sheet)["summary"][0]
        self.assertEqual(row["reader_change"]["flow"], -2)
        self.assertLess(row["mean_rate_change"], 0)
        (self.path / "sample-001-revision.txt").write_text("Ellis left.")
        with self.assertRaisesRegex(ValueError, "changed"):
            report(self.path, self.spec, sheet)

    def test_recurring_across_experiments(self):
        self.fill()
        other = self.path / "another"
        other.mkdir()
        for path in self.path.glob("*.txt"):
            (other / path.name).write_text(path.read_text())
        for d in [self.path, other]:
            save(d / "design.json", self.spec)
        stats = track([self.path, other])
        self.assertEqual(stats["warnings"]["RF-01"], {"experiments": 2, "cleared": 6})
        with self.assertRaises(ValueError):
            track([other, other])

    def test_writer_and_resume(self):
        spec = design(self.view, [800], ["a"], 1, 2, 800, [])
        pending(self.path, spec, [sys.executable, __file__, "fixture"])
        self.assertEqual(pending(self.path, spec, ["never-executed"]), {"complete": True})
        self.assertEqual(len(list(samples(self.path, spec))), 1)


if __name__ == "__main__":
    if sys.argv[1:] == ["fixture"]:
        fixture()
    else:
        unittest.main()
