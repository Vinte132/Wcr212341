"""End-to-end tests with deterministic writer responses."""
from pathlib import Path
import json
import sqlite3
import sys
import tempfile
import unittest

import memory
from engine import run
from pipeline import build, commit, digest, read
from workshop import generate

DEMO = Path(__file__).resolve().parent / "examples" / "harbour"


class PipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dest = self.root / "chapter"
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.book = read(DEMO / "book.json")
        self.calls = []

    def writer(self, prompt):
        self.calls.append(prompt)
        request = json.loads(prompt.splitlines()[-1])
        if request["stage"] == "critique":
            return "Check the transition."
        return "Sela replaced the pin." if request["scene"] == 1 else "Ivo held the lamp."

    def build(self, writer=None, profile="off"):
        return build(self.db, self.book, self.dest, writer or self.writer, profile)

    def test_complete_demo(self):
        result = self.build(lambda prompt: generate(prompt, [sys.executable, str(DEMO / "fixture.py")]))
        self.assertEqual([r["selected"] for r in result["scenes"]], ["revision", "revision"])
        self.assertEqual([r["choice"] for r in result["scenes"]], ["2", "1"])
        self.assertEqual(len(read(self.dest / "routes.json")[0]["alternatives"]), 2)
        self.assertEqual(run(self.db, "show")["revision"], 0)
        self.assertEqual(commit(self.db, self.dest)["revision"], 2)
        self.assertIn("lock open", run(self.db, "show")["state"]["cast"]["Ivo"]["knows"])
        self.assertEqual((self.dest / "chapter.md").read_text().strip(),
                         "# The Spare Pin\n\n" + run(self.db, "chapter")["chapter"])
        with self.assertRaisesRegex(ValueError, "Stale"):
            commit(self.db, self.dest)

    def test_preflight(self):
        self.book["scenes"][0]["choice"] = 1
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.calls)
        self.assertFalse(self.dest.exists())

    def test_filtering(self):
        self.build()
        self.assertEqual(len(self.calls), 6)
        self.assertNotIn("roof leaks", " ".join(self.calls))
        self.assertNotIn("Catch the departing launch", " ".join(self.calls))
        self.assertIn("Sela replaced the pin.", self.calls[3])
        self.assertIn("Check the transition.", self.calls[2])

    def test_switch_viewpoint(self):
        self.book["scenes"][1].update(scenario=dict(kind="emotion", pov="Ivo", options=[
            dict(actor="Ivo", at="shed", action="Carry the lamp to shelter")]))
        self.build()
        self.assertNotIn("Sela replaced the pin.", self.calls[3])

    def test_invalid_revision_falls_back(self):
        def writer(prompt):
            output = self.writer(prompt)
            if json.loads(prompt.splitlines()[-1])["stage"] == "revision":
                return output + " The roof leaks."
            return output
        result = self.build(writer)
        self.assertEqual(result["scenes"][0]["selected"], "draft")
        self.assertNotIn("roof leaks", (self.dest / "chapter.md").read_text())

    def test_partial_failure(self):
        self.book["scenes"][1]["keep"].append("unobtainable")
        with self.assertRaisesRegex(ValueError, "scene 2 checks"):
            self.build()
        self.assertFalse((self.dest / "bundle.json").exists())
        self.assertEqual(run(self.db, "show")["revision"], 0)

    def test_rollback(self):
        self.build()
        path = self.dest / "bundle.json"
        data = read(path)
        data["payload"]["scenes"][1]["events"][0]["time"] = 0
        data["checksum"] = digest(data["payload"])
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "RF-18"):
            commit(self.db, self.dest)
        self.assertEqual(run(self.db, "show")["revision"], 0)

    def test_edited_file(self):
        self.build()
        (self.dest / "chapter.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "Manuscript differs"):
            commit(self.db, self.dest)

    def test_feedback(self):
        path = self.root / "notes.sqlite"
        notes = memory.connect(path)
        with notes:
            for case in ("first", "second"):
                memory.vote(notes, case, "dialogue", "voice", "helped")
        notes.close()
        self.build(profile=path)
        self.assertNotIn(memory.TIPS["voice"], self.calls[0])
        self.assertIn(memory.TIPS["voice"], self.calls[3])

    def test_continuation(self):
        self.build()
        commit(self.db, self.dest)
        self.dest = self.root / "next"
        self.book = dict(title="Signal", scenes=[dict(scenario=dict(
            pov="Sela", kind="dialogue", options=[dict(actor="Ivo", at="landing",
            action="Report", tells="Sela", fact="first boat through")]))])
        result = self.build()
        self.assertEqual(result["scenes"][0]["choice"], "direct")
        self.assertEqual(commit(self.db, self.dest)["revision"], 3)
