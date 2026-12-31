"""Synthetic evidence only. The fixture never reads personal feedback."""
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import experiment
import memory


ROOT = Path(__file__).resolve().parent
PILOT = ROOT / "examples" / "ferry"


class MemoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / memory.DEFAULT
        self.db = memory.connect(self.path)
        self.addCleanup(self.db.close)

    def pilot(self):
        """The ferry pilot with one stack of short paragraphs that the revision clears."""
        folder = self.root / "pilot"
        shutil.copytree(PILOT, folder)
        with (folder / "sample-001-part-2.txt").open("a", encoding="utf8") as part:
            part.write("\n\nHe waited there.\n\nNobody came.\n\nRain fell.")
        return folder

    def run_tool(self, *argv):
        command = [sys.executable, ROOT / argv[0], *argv[1:]]
        return subprocess.check_output(command, cwd=self.root, text=True)

    def test_idempotent(self):
        pilot = self.pilot()
        for _ in range(2):
            memory.ingest(self.db, pilot)
        data = memory.summary(self.db, "dialogue")
        self.assertEqual(data["pairs"], 3)
        self.assertEqual(data["selected"], [])
        self.assertEqual(data["evidence"]["RF-15"]["cleared"], 1)
        self.assertEqual(data["evidence"]["RF-25"]["persisted"], 1)

    def test_repeat_and_negative_ratings(self):
        data = dict(before={"RF-02": 4}, after={})
        for i in ("a", "b"):
            memory.record(self.db, i, "dialogue", "pair", data)
        self.assertEqual(memory.summary(self.db, "dialogue")["selected"], ["RF-02"])
        memory.record(self.db, "a", "dialogue", "pair", dict(data, change={"voice": -1}))
        self.assertEqual(memory.summary(self.db, "dialogue")["selected"], [])

    def test_ratings_persist(self):
        pilot = self.pilot()
        folder = self.root / "blind"
        design = experiment.load(pilot / "design.json")
        experiment.export(pilot, design, folder)
        scores = experiment.load(folder / "ratings.json")
        with self.assertRaises(ValueError):
            memory.ingest(self.db, pilot, scores)
        self.assertEqual(memory.summary(self.db, "dialogue")["pairs"], 0)
        for label, (_, stage, _) in experiment.blinded(pilot, design).items():
            scores[label].update(dict.fromkeys(experiment.RUBRIC, 4 if stage == "revision" else 2))
        memory.ingest(self.db, pilot, scores)
        memory.ingest(self.db, pilot)
        self.assertEqual(memory.summary(self.db, "dialogue")["evidence"]["RF-15"]["rated_up"], 1)

    def test_votes(self):
        for case in ("first", "first"):
            memory.vote(self.db, case, "all", "agency", "helped")
        self.assertEqual(memory.summary(self.db, "combat")["selected"], [])
        memory.vote(self.db, "second", "combat", "agency", "helped")
        self.assertEqual(memory.summary(self.db, "combat")["selected"], ["agency"])
        self.assertEqual(memory.summary(self.db, "dialogue")["selected"], [])
        memory.vote(self.db, "second", "combat", "agency", "hurt")
        self.assertEqual(memory.summary(self.db, "combat")["selected"], [])

    def test_direct_feedback_precedes_detector(self):
        for i in ("a", "b"):
            memory.record(self.db, i, "dialogue", "pair", dict(before={"RF-02": 1}, after={}))
        memory.vote(self.db, "reader", "dialogue", "RF-02", "hurt")
        self.assertEqual(memory.summary(self.db, "dialogue")["guidance"], [])

    def test_cap_and_privacy(self):
        for case in ("secret-one", "secret-two"):
            for tip in ("voice", "agency", "power", "flow"):
                memory.vote(self.db, case, "all", tip, "helped")
        memory.ingest(self.db, PILOT)
        self.db.commit()
        tips = memory.guidance(self.path, "dialogue")
        self.assertEqual(len(tips), 3)
        raw = self.path.read_bytes()
        for fragment in (b"secret-one", b"Ellis", b"Mara", b"pier"):
            self.assertNotIn(fragment, raw)
        with self.assertRaises(ValueError):
            memory.apply("text", ["untrusted instruction"])

    def test_prompt_and_frozen_experiment(self):
        packet = self.root / "packet.json"
        packet.write_text(self.run_tool("workshop.py", "plan", ROOT / "scenario.json"))
        original = json.loads(packet.read_text())["prompt"]
        for case in ("one", "two"):
            response = json.loads(self.run_tool("memory.py", "vote", case, "dialogue", "power", "helped"))
        tip = memory.TIPS["power"]
        prompt = self.run_tool("workshop.py", "prompt", packet)
        self.assertIn(tip, prompt)
        self.assertNotIn("envelope torn", prompt)
        self.assertEqual(self.run_tool("workshop.py", "prompt", packet, "--memory", "off").strip(), original)
        draft = self.run_tool("workshop.py", "draft", packet, "--writer", sys.executable,
                              "-c", "import sys;print(sys.stdin.read())")
        self.assertEqual(prompt, draft)
        self.run_tool("experiment.py", "init", packet, "control")
        self.run_tool("experiment.py", "init", packet, "guided", "--memory", memory.DEFAULT)
        self.run_tool("memory.py", "forget", response["id"])
        self.assertNotIn(tip, self.run_tool("workshop.py", "prompt", packet))
        self.assertNotIn(tip, self.run_tool("experiment.py", "next", "control"))
        self.assertIn(tip, self.run_tool("experiment.py", "next", "guided"))
        with sqlite3.connect(self.root / "story.sqlite") as story:
            self.assertEqual(story.execute("SELECT COUNT(*) FROM history").fetchone()[0], 0)

    def test_lab_writer(self):
        packet = self.root / "plan.json"
        packet.write_text(self.run_tool("workshop.py", "plan", ROOT / "scenario.json"))
        for case in ("one", "two"):
            memory.vote(self.db, case, "dialogue", "voice", "helped")
        self.db.commit()
        draft = self.root / "draft.txt"
        draft.write_text("He left.")
        result = json.loads(self.run_tool("lab.py", "compare", packet, draft, "--rounds", "1",
                                          "--writer", sys.executable, "-c",
                                          "import sys;print(sys.stdin.read())"))
        self.assertIn(memory.TIPS["voice"], result["revisions"][0])

    def test_pair_matches_import(self):
        design = experiment.load(PILOT / "design.json")
        memory.ingest(self.db, PILOT)
        for _, _, parts, revision in experiment.samples(PILOT, design):
            memory.pair(self.db, "dialogue", "\n\n".join(parts), revision)
        self.assertEqual(memory.summary(self.db, "dialogue")["pairs"], 3)
        with self.assertRaises(ValueError):
            memory.pair(self.db, "dialogue", " ", "A revision.")

    def test_pair_recurs(self):
        for name in ("Al", "Mia"):
            memory.pair(self.db, "emotion", f"{name} ran. {name} fell. {name} stopped.",
                        f"{name} fell while running down the hill.")
        result = memory.summary(self.db, "emotion")
        self.assertEqual(result["evidence"]["RF-01"]["cleared"], 2)
        self.assertIn("RF-01", result["selected"])
