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
