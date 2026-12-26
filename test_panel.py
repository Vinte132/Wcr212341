import json
from pathlib import Path
import unittest
from panel import ROLES, combine, context, review, snapshot


class ReviewTest(unittest.TestCase):
    def setUp(self):
        book = json.loads(Path(__file__).with_name("calibration.json").read_text())
        self.ctx = context(book, snapshot(":memory:")[0], 0)

    def test_blind(self):
        def pick(prompt, labels, model):
            self.assertNotIn("Look for the car keys", prompt)
            return dict(choice="A", reason="specific", reservation="caution")
        rows = [review(self.ctx, r, generate=pick) for r in ROLES]
        self.assertEqual([r["passage"] for r in rows], [1,2,1,2])
        self.assertEqual(len(combine(self.ctx, rows)["reviews"]), 4)
        for changed in (rows[:-1], rows + rows[:1], [dict(rows[0], source="old"), *rows[1:]]):
            with self.assertRaises(ValueError):
                combine(self.ctx, changed)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            review(self.ctx, "editor", generate=lambda *args: {})
