import json
from pathlib import Path
import sqlite3
import sys
import unittest

from editorial import chapters, compare, patterns
from engine import run
from lab import explore
from workshop import plan


class LabTests(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads(Path(__file__).with_name("choices.json").read_text())
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.original = run(self.db, "show")
        self.state = self.original["state"]
        self.packet = plan(self.state, self.spec)

    def test_forecast(self):
        self.assertEqual(self.packet["scene"]["events"][0]["action"], "Inspect the lock gearing")
        self.assertEqual(self.packet["forecasts"][1]["path"], [2, 3])
        self.assertNotIn("roof leaks", self.packet["prompt"])
        self.spec["depth"] = 1
        self.assertEqual(plan(self.state, self.spec)["scene"]["events"][0]["move"], "sea")

    def test_parallel(self):
        results = explore(self.original, self.spec)
        self.assertEqual(results, explore(self.original, self.spec, workers=1))
        self.assertEqual(run(self.db, "show"), self.original)
        self.assertTrue(results["2"]["matches_default"])
        self.assertNotIn("lock open", results["1"]["outcome"]["cast"]["Sela"]["knows"])
        for key in ("2", "1"):
            packet = results[key]["packet"]
            if key == "2":
                result = run(self.db, "commit", packet["scene"], expected=packet["revision"])
                self.assertEqual(result["state"], results[key]["outcome"])
            else:
                with self.assertRaisesRegex(ValueError, "Stale"):
                    run(self.db, "commit", packet["scene"], expected=packet["revision"])

    def test_persistent_traits(self):
        state = run(self.db, "commit", self.packet["scene"])["state"]
        self.assertEqual(state["cast"]["Sela"]["traits"]["curiosity"], 3)
        self.assertEqual(state["cast"]["Sela"]["trust"]["Ivo"], 3)
        self.assertNotIn("trust", state["cast"]["Ivo"])
        option = dict(actor="Sela", at="tower", action="Climb", affinity={"curiosity": 1})
        other = dict(actor="Sela", at="tower", action="Stay", priority=2)
        packet = plan(state, dict(kind="emotion", ticks=1, pov="Sela", options=[other, option]))
        self.assertEqual(packet["scene"]["events"][0]["action"], "Climb")

    def test_trust_bias(self):
        self.spec["cast"]["Sela"]["knows"] = ["low tide"]
        self.spec.update(ticks=1, options=[
            dict(actor="Sela", at="quay", action="Wait"),
            dict(actor="Sela", at="quay", action="Tell", tells="Ivo", fact="low tide")])
        self.assertEqual(plan(self.state, self.spec)["scene"]["events"][0]["action"], "Tell")

    def test_unknown_relationship(self):
        self.spec["options"][1]["trust"] = {"Ghost": 2}
        with self.assertRaisesRegex(ValueError, "Unknown trust"):
            plan(self.state, self.spec)

    def test_chapter_memory(self):
        text = "On the first day of spring she arrived."
        run(self.db, "commit", dict(self.packet["scene"], draft=text))
        event = dict(time=8, actor="Sela", at="tower", action="Read")
        run(self.db, "commit", dict(chapter="Hill", events=[event], draft=text))
        history = chapters(self.db)
        self.assertEqual(patterns(history)["echoes"]["on the first day of spring"], ["Harbour", "Hill"])
        result = compare([text, "Sela hauled the heavy bell rope and listened."], self.packet, history)
        self.assertEqual(result["selected"], 2)

    def test_revise(self):
        writer = [sys.executable, "-c", "print('Sela studied the lock in the cold rain.')"]
        result = compare(["Sela waited. Sela stared. Sela sat."], self.packet, {}, ["Sela"], writer, 2)
        self.assertEqual(result["selected"], 2)
        self.assertEqual(len(result["revisions"]), 2)
        self.assertEqual(run(self.db, "show"), self.original)

    def test_required_phrase(self):
        writer = [sys.executable, "-c", "print('She left the dock.')"]
        result = compare(["Sela waited. Sela stared. Sela sat."], self.packet, {}, ["Sela"], writer, 1)
        self.assertEqual(result["selected"], 1)
        self.assertEqual(result["reviews"][1]["missing"], ["Sela"])
        self.assertIsNone(compare(["She left."], self.packet, {}, ["Sela"])["selected"])

    def test_speakers_depart_together(self):
        for actor in self.spec["cast"].values():
            actor["knows"] = ["bell"]
        self.spec["options"] = [dict(actor=a, at="quay", tells=b, fact="bell",
                                     action="Call out", move="boat")
                                for a, b in [("Ivo", "Sela"), ("Sela", "Ivo")]]
        packet = plan(self.state, self.spec)
        result = run(self.db, "preview", packet["scene"])
        self.assertTrue(all(p["at"] == "boat" for p in result["state"]["cast"].values()))

    def test_limits(self):
        for depth in (0, 5, True):
            with self.assertRaises(ValueError):
                plan(self.state, dict(self.spec, depth=depth))
