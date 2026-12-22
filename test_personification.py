import unittest

from engine import review
from memory import TIPS


class PersonificationTests(unittest.TestCase):
    def flags(self, text):
        return [f for f in review(text) if f.startswith("RF-21")]

    def test_phrases(self):
        for text in ("That tuning gave middle C a thin, reproachful voice.",
                     "The chord had a reproachful tone.",
                     "The kettle complained.", "The machine protested.",
                     "The house held its breath.", "Silence demanded an answer.",
                     "His right hand stopped out of sympathy."):
            with self.subTest(text=text):
                self.assertEqual(len(self.flags(text)), 1)

    def test_literal_descriptions(self):
        for text in ("Middle C rang louder than the surrounding notes.",
                     "The piano had a bright tone.", "The hinge squeaked.",
                     "The singer had an accusing voice.",
                     "She held her breath.", "The engine stalled. He protested.",
                     "The piano teacher spoke in a reproachful voice.",
                     "She played middle C. An accusing voice interrupted her."):
            with self.subTest(text=text):
                self.assertEqual(self.flags(text), [])

    def test_locations(self):
        flags = self.flags("Overture.\n\nThe door complained. The city held its breath.")
        self.assertEqual(len(flags), 2)
        self.assertIn("line 3", flags[0])
        self.assertIn("door complained", flags[0])
        self.assertIn("RF-21", TIPS)
