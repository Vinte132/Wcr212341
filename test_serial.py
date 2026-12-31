import tempfile
from pathlib import Path
import unittest

from serial import assemble, begin, read, resume, restore, wrap


class Serials(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a = Path(temp.name) / "a"
        self.b = self.a.parent / "b"
        self.book = dict(read(Path(__file__).parent / "examples/harbour/book.json"),
                         series="Port", threads=["Replace the spare"])
        self.views = begin(self.book, self.a)
        (self.a / "01.txt").write_text("Sela replaced the pin.")
        (self.a / "02.txt").write_text("Ivo took the lamp.")

    def first(self):
        assemble(self.a, True)
        return read(self.a / "finished/continuity.json")

    def test_carry(self):
        one = self.first()
        self.assertEqual(resume(one)["threads"], self.book["threads"])
        spec = dict(kind="emotion", pov="Ivo", options=[dict(actor="Ivo", at="landing",
                    action="Wave", requires=["lock open"], learns=["fleet safe"])])
        begin(dict(series="Port", title="The Fleet", scenes=[dict(scenario=spec)]), self.b, one)
        (self.b / "01.txt").write_text("Ivo waved.")
        self.assertEqual(assemble(self.b, True)["chapter"], 2)
        two = resume(read(self.b / "finished/continuity.json"))
        self.assertIn("fleet safe", two["state"]["cast"]["Ivo"]["knows"])
        self.assertEqual(len(resume(one)["titles"]), 1)

    def follow(self, record, title, folder, **lists):
        spec = dict(kind="emotion", pov="Ivo", options=[dict(actor="Ivo", at="landing", action="Wave")])
        begin(dict(series="Port", title=title, scenes=[dict(scenario=spec)], **lists), folder, record)
        (folder / "01.txt").write_text(f"Ivo waved in {title}.")
        report = assemble(folder, True)
        return report, read(folder / "finished/continuity.json")

    def test_dropped_thread(self):
        report, two = self.follow(self.first(), "Two", self.b)
        self.assertEqual(report["dropped_threads"],
                         ["Replace the spare (opened in chapter 1, last listed in chapter 1)"])
        report, three = self.follow(two, "Three", self.a.parent / "c", threads=["New lamp"])
        self.assertEqual(len(report["dropped_threads"]), 1)
        report, four = self.follow(three, "Four", self.a.parent / "d",
                                   threads=["New lamp"], resolved=["Replace the spare"])
        self.assertEqual(report["dropped_threads"], [])
        self.assertEqual(resume(four)["ledger"]["Replace the spare"]["status"], "resolved")

    def test_resolved_must_be_open(self):
        one = self.first()
        with self.assertRaisesRegex(ValueError, "never open"):
            self.follow(one, "Two", self.b, resolved=["Replace the spar"])
        self.assertFalse(self.b.exists())
        with self.assertRaisesRegex(ValueError, "both"):
            self.follow(one, "Two", self.b, threads=["Replace the spare"], resolved=["Replace the spare"])

    def test_older_record(self):
        body = self.first()["body"]
        for chapter in body["chapters"]:
            del chapter["resolved"]
        self.assertEqual(resume(wrap(body))["dropped_threads"], [])

    def test_no_publish_during_review(self):
        self.assertTrue(assemble(self.a)["valid"])
        self.assertFalse((self.a / "finished").exists())
        self.assertNotIn("roof leaks", str(self.views))

    def test_guard(self):
        (self.a / "01.txt").write_text("Sela forgot.")
        self.assertFalse(assemble(self.a)["valid"])
        with self.assertRaises(ValueError):
            assemble(self.a, True)

    def test_cross_series(self):
        with self.assertRaisesRegex(ValueError, "Wrong series"):
            begin(dict(self.book, series="Elsewhere"), self.b, self.first())

    def test_corrupt_record(self):
        record = self.first()
        record["body"]["state"]["time"] += 1
        with self.assertRaisesRegex(ValueError, "Changed"):
            resume(record)
        with self.assertRaisesRegex(ValueError, "disagree"):
            restore(wrap(record["body"]))

    def test_no_overwrite(self):
        self.first()
        with self.assertRaises(FileExistsError):
            assemble(self.a, True)
