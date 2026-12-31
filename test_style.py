import unittest

from engine import review
from memory import TIPS
from style import narration


def codes(text):
    return [flag.split()[0] for flag in review(text)]


class StyleTests(unittest.TestCase):
    def test_patterns(self):
        cases = {
            "RF-19": ["It was not fear but hunger.", "It wasn't anger. It was older than that.",
                      "He doesn't run. No, he walks.", "The door wasn't locked; it was welded.",
                      "He didn't hate the city. He hated what it had made of him."],
            "RF-22": ["And now? Now he was feared.", "Safe? Safe was a word for others."],
            "RF-23": ["He knew it the way you know a joke.", "It hung there like a threat."],
            "RF-24": ["The room smelled of dust, old paper, and regret."],
            "RF-25": ["A vibrant street.", "His face was unreadable."],
            "RF-26": ["She exhaled.", "He let go of a breath he didn’t know he’d held."],
            "RF-27": ["It was the kind of silence that had weight."],
            "RF-28": ["He turned — slowly — and saw the door — open."],
            "RF-29": ["Her stomach dropped.", "Dread settled in her stomach.", "His chest tightened."],
            "RF-30": ["He searched the whole house for the letter.\n\nIt was gone."],
            "RF-31": ["He had broad shoulders under a faded jacket. Later she saw broad shoulders "
                      "under a faded jacket again."],
        }
        for code, texts in cases.items():
            self.assertIn(code, TIPS)
            for text in texts:
                with self.subTest(text=text):
                    self.assertIn(code, codes(text))

    def test_plain_prose(self):
        for text in ("They were not at home, so she left the parcel.",
                     "He dropped the chest on the floor.", "He dropped his bag in the hall.",
                     "He poured the coffee, sat down and read the letter.",
                     "She put a steady ladder against the wall.", "The way home was long."):
            with self.subTest(text=text):
                self.assertEqual(codes(text), [])

    def test_speech_is_exempt(self):
        for text in ('“It wasn’t me. It was Tom,” she said.',
                     '"The kind of car that breaks down," he said.',
                     "“I know. I was there. I saw.”",
                     "“Stop.” He looked up. “Why?” She laughed. “Go.” He went."):
            with self.subTest(text=text):
                self.assertEqual(codes(text), [])

    def test_narration_runs(self):
        self.assertEqual(codes("He ran. She fell. They stopped. It rained."), ["RF-02"])
        self.assertEqual(codes("“Go,” he said. She ran. He fell."), [])

    def test_clipped_exchange(self):
        lines = ["“Where?”", "“Here.”"]
        self.assertEqual(codes("\n\n".join(lines * 3)), [])
        self.assertEqual(codes("\n\n".join(lines * 4)), ["RF-16"])

    def test_open_speech_ends_with_its_paragraph(self):
        text = "“First part of a long speech.\n\n“Second part.”\n\nShe exhaled at last and sat down again."
        self.assertEqual(len(narration(text)), len(text))
        self.assertEqual(codes(text), ["RF-26"])

    def test_line_numbers_and_chapters(self):
        text = ("## Chapter 1\n\nHe searched the whole house for it.\n\nIt was gone.\n\n"
                "## Chapter 2\n\nShe drove north until the road gave out.")
        flags = review(text)
        self.assertEqual(len(flags), 1)
        self.assertIn("RF-30 curt closing line on line 5", flags[0])


if __name__ == "__main__":
    unittest.main()
