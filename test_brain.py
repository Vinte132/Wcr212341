import json
from pathlib import Path
import unittest

from brain import merge, shard, snapshot
from engine import simulate


class BrainTest(unittest.TestCase):
    def setUp(self):
        self.book = json.loads(Path(__file__).with_name("calibration.json").read_text())
        self.current, self.history = snapshot(":memory:")

    def split(self, workers):
        return [shard(self.book, self.current, workers, i, 83) for i in range(workers)]

    def combine(self, parts, workers=2):
        return merge(self.book, self.current, self.history, parts, workers, 83)

    def test_partition(self):
        one = self.combine(self.split(1), 1)
        for n in (3, 20):
            self.assertEqual(one, self.combine(self.split(n)[::-1], n))
        self.assertGreater(one["distinct"], 1)
        self.assertGreater(one["perspectives"]["family"], one["perspectives"]["consequences"])
        self.assertTrue(one["editorial"][0]["phrasing"])
        self.assertFalse(one["editorial"][1]["phrasing"])
        for route in one["routes"]:
            packet = route["packet"]
            simulate(self.current["state"], packet["scene"])
            self.assertNotIn("Look for the car keys", packet["prompt"])

    def test_reject(self):
        a, b = self.split(2)
        for parts in ([a], [b,b], [dict(a, counts={}), b], [a, dict(b, input="old")]):
            with self.assertRaises(ValueError):
                self.combine(parts)
        self.current["revision"] += 1
        with self.assertRaises(ValueError):
            self.combine([a,b])

    def test_bounds(self):
        for n in (0, 21):
            with self.assertRaises(ValueError):
                shard(self.book, self.current, n, 0, 83)
