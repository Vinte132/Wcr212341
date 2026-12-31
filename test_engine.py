import json
from pathlib import Path
import sqlite3
import unittest

from engine import run, review


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.scene = json.loads(Path(__file__).with_name("example.json").read_text(encoding="utf8"))
        self.events = self.scene["events"]

    def test_preview_isolated(self):
        result = run(self.db, "preview", self.scene)
        self.assertIn("channel blocked", result["state"]["cast"]["Ellis"]["knows"])
        self.assertEqual(run(self.db, "show")["state"]["cast"], {})

    def test_no_warning(self):
        del self.events[2]
        with self.assertRaisesRegex(ValueError, "RF-07"):
            run(self.db, "commit", self.scene)
        self.assertEqual(run(self.db, "show")["revision"], 0)

    def test_absent_listener(self):
        del self.events[1]
        with self.assertRaisesRegex(ValueError, "unavailable"):
            run(self.db, "commit", self.scene)

    def test_skill(self):
        self.events[0]["uses"] = ["fly"]
        with self.assertRaisesRegex(ValueError, "RF-14"):
            run(self.db, "preview", self.scene)

    def test_bad_time_preserves_prior_revision(self):
        run(self.db, "commit", self.scene)
        before = run(self.db, "show")
        with self.assertRaisesRegex(ValueError, "RF-18"):
            run(self.db, "commit", {"events": [self.events[0]]})
        self.assertEqual(before, run(self.db, "show"))

    def test_cross_scene_review(self):
        self.scene["draft"] = "He ran. He fell."
        run(self.db, "commit", self.scene)
        run(self.db, "commit", {"events": [self.events[-1]], "draft": "He stood."})
        chapter = run(self.db, "chapter")
        self.assertEqual(chapter["chapter"], "He ran. He fell.\n\nHe stood.")
        self.assertEqual([flag.split()[0] for flag in chapter["review"]], ["RF-02", "RF-01", "RF-30"])

    def test_unsupported_field(self):
        self.events[0]["learn"] = ["secret"]
        with self.assertRaisesRegex(ValueError, "Bad event"):
            run(self.db, "preview", self.scene)

    def test_prose(self):
        self.assertEqual(len(review("Not 1 but 2, 3, 4.")), 2)
