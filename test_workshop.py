import json
from pathlib import Path
import sqlite3
import sys
import unittest

from engine import review, run
from workshop import generate, plan


class WorkshopTests(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads(Path(__file__).with_name("scenario.json").read_text())
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.start = run(self.db, "show")["state"]

    def packet(self):
        return plan(self.start, self.spec)

    def test_decisions(self):
        packet = self.packet()
        events = packet["scene"]["events"]
        self.assertEqual([e["time"] for e in events], [1, 1, 2, 2, 3])
        self.assertEqual(events[-1]["action"], "Hold the ferry")
        self.assertEqual(packet["unselected"], [6])
        self.assertEqual(self.start["cast"], {})
        self.assertEqual(packet, self.packet())

    def test_pov(self):
        prompt = self.packet()["prompt"]
        self.assertNotIn("envelope torn", prompt)
        self.assertNotIn("Recover mail", prompt)
        self.assertIn("channel blocked", prompt)

    def test_no_skill_changes_outcome(self):
        self.spec["cast"]["Mara"]["skills"] = []
        packet = self.packet()
        self.assertEqual(packet["unselected"], [1, 3, 4])
        self.assertNotIn("channel blocked", packet["prompt"])

    def test_stale(self):
        scene = self.packet()["scene"]
        run(self.db, "commit", scene, expected=0)
        with self.assertRaisesRegex(ValueError, "Stale"):
            run(self.db, "commit", scene, expected=0)

    def test_no_spoilers(self):
        self.spec["ticks"] = 1
        self.assertNotIn("channel blocked", self.packet()["prompt"])

    def test_range(self):
        original = self.packet()["target"]
        self.spec["kind"] = "discovery"
        self.assertLess(self.packet()["target"], original)
        self.spec["ticks"] = 1
        self.assertNotEqual(self.packet()["target"], 200)

    def test_no_feasible_move(self):
        self.spec["options"] = self.spec["options"][2:]
        with self.assertRaisesRegex(ValueError, "No feasible"):
            self.packet()

    def test_writer(self):
        prompt = self.packet()["prompt"]
        self.assertEqual(generate(prompt, [sys.executable, "-c",
                         "import sys;print(sys.stdin.read())"]), prompt)

    def test_editor(self):
        flags = review("As you know, she walked along the beach. As you know, she walked along the beach.\n\nEveryone stared.\n\nA pause.\n\nSilence.")
        for code in ("RF-08", "RF-11", "RF-15", "RF-17"):
            self.assertTrue(any(code in f for f in flags))
