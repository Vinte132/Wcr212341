import copy
import json
from pathlib import Path
import tempfile
import unittest

from engine import mistaken, review, simulate
from serial import assemble, begin, follow, ledger, read, resume
from workshop import plan

EMPTY = {"time": 0, "cast": {}}


def who(at, *knows, **more):
    return dict(at=at, goal="Get through dinner", knows=list(knows), **more)


def say(actor, target, fact, at="kitchen", time=1, **more):
    return dict(time=time, actor=actor, at=at, action="Speak", tells=target, fact=fact, **more)


class Hearing(unittest.TestCase):
    def setUp(self):
        self.cast = {"Nell": who("kitchen", "leaving"), "Ruth": who("kitchen"), "Abe": who("kitchen"),
                     "Kit": who("attic", hears=["kitchen"]), "Lou": who("attic")}

    def play(self, *events):
        notes = []
        state, _ = simulate(EMPTY, dict(cast=self.cast, events=list(events)), notes=notes)
        return state, notes

    def knowers(self, state, fact="leaving"):
        return {k for k, p in state["cast"].items() if fact in p["knows"]}

    def test_everyone_in_reach_is_named(self):
        state, notes = self.play(say("Nell", "Ruth", "leaving"))
        self.assertEqual([n.split(":")[1].split()[0] for n in notes], ["Abe", "Kit"])
        self.assertEqual(self.knowers(state), {"Nell", "Ruth"})             # flagged, never assumed

    def test_author_settles_it(self):
        state, notes = self.play(say("Nell", "Ruth", "leaving", heard_by=["Kit"], missed_by=["Abe"]))
        self.assertEqual((notes, self.knowers(state)), ([], {"Nell", "Ruth", "Kit"}))
        state, notes = self.play(say("Nell", "Ruth", "leaving", aloud=True))
        self.assertEqual((notes, self.knowers(state)), ([], {"Nell", "Ruth", "Abe", "Kit"}))

    def test_out_of_reach(self):
        with self.assertRaisesRegex(ValueError, "RF-22"):
            self.play(say("Nell", "Ruth", "leaving", heard_by=["Lou"]))

    def test_speaker_who_should_know_better(self):
        gain = dict(time=0, actor="Lou", at="kitchen", action="Repeat a whisper", hears=["kitchen"])
        go = dict(time=1, actor="Lou", at="kitchen", action="Go up", move="attic")
        self.cast["Lou"]["at"] = "kitchen"
        line = say("Nell", "Ruth", "leaving", time=2, missed_by=["Abe", "Kit"], heard_by=["Lou"])
        _, notes = self.play(gain, go, line)
        self.assertEqual([n[:5] for n in notes], ["RF-23"])
        _, notes = self.play(gain, go, dict(line, aloud=True))
        self.assertEqual(notes, [])
        self.cast["Nell"]["at"] = "attic"                                   # she never saw it happen
        back = dict(time=1, actor="Nell", at="attic", action="Come down", move="kitchen")
        _, notes = self.play(gain, go, back, line)
        self.assertEqual(notes, [])


class Lies(unittest.TestCase):
    def setUp(self):
        self.cast = {"Kit": who("hall", "fell"), "Nell": who("hall"), "Ruth": who("hall")}
        self.lie = say("Kit", "Nell", "went well", "hall", lie=True, heard_by=["Ruth"], sees_through=["Ruth"])

    def play(self, *events):
        self.notes = []
        return simulate(EMPTY, dict(cast=self.cast, events=list(events)), notes=self.notes)[0]

    def test_who_is_wrong(self):
        state = self.play(self.lie)
        self.assertEqual(mistaken(state), [dict(who="Nell", believes="went well", source="lie from Kit")])
        self.assertNotIn("went well", state["cast"]["Kit"]["knows"])
        self.assertIn("Kit lied about went well", state["cast"]["Ruth"]["knows"])

    def test_acting_on_it_and_finding_out(self):
        act = dict(time=2, actor="Nell", at="hall", action="Send him out again", requires=["went well"])
        self.play(self.lie, act)
        self.assertEqual([n[:5] for n in self.notes], ["RF-24"])
        truth = say("Kit", "Nell", "fell", "hall", 3, corrects=["went well"], missed_by=["Ruth"])
        state = self.play(self.lie, act, truth)
        self.assertEqual(mistaken(state), [])
        self.assertNotIn("misled", state["cast"]["Nell"])
        with self.assertRaisesRegex(ValueError, "RF-07"):
            self.play(self.lie, truth, dict(act, time=4))

    def test_a_lie_spreads_honestly(self):
        self.lie.update(missed_by=["Ruth"])
        del self.lie["heard_by"], self.lie["sees_through"]
        state = self.play(self.lie, say("Nell", "Ruth", "went well", "hall", 2))
        self.assertIn(dict(who="Ruth", believes="went well", source="passed on by Nell"), mistaken(state))

    def test_not_a_lie(self):
        with self.assertRaisesRegex(ValueError, "RF-24"):
            self.play(say("Kit", "Nell", "fell", "hall", lie=True))
        with self.assertRaisesRegex(ValueError, "RF-07"):
            self.play(say("Kit", "Nell", "went well", "hall"))

    def test_own_mistake(self):
        state = self.play(dict(time=1, actor="Nell", at="hall", action="Guess", assumes=["bus is late"]))
        self.assertEqual(mistaken(state)[0]["source"], "own assumption")

    def test_corrects_leaves_true_facts(self):
        state = self.play(dict(time=1, actor="Kit", at="hall", action="Think", corrects=["fell"]))
        self.assertIn("fell", state["cast"]["Kit"]["knows"])


class Prompts(unittest.TestCase):
    def spec(self, pov, **more):
        cast = {"Kit": who("hall", "fell"), "Nell": who("hall"), "Ruth": who("attic", hears=["hall"])}
        line = dict(actor="Kit", at="hall", action="Shrug it off", tells="Nell", fact="went well", lie=True,
                    heard_by=["Ruth"], **more)
        return dict(cast=cast, options=[line], ticks=1, kind="dialogue", pov=pov)

    def test_nobody_is_told_too_much(self):
        prompt = plan(EMPTY, self.spec("Nell"))["prompt"]
        self.assertIn("went well", prompt)
        for leak in ("lie", "Ruth", "misled", "Shrug"):
            self.assertNotIn(leak, prompt)
        self.assertNotIn("Ruth", plan(EMPTY, self.spec("Kit"))["prompt"])
        self.assertIn('"overheard": true', plan(EMPTY, self.spec("Ruth"))["prompt"])
        self.assertIn("seen_as_a_lie", plan(EMPTY, self.spec("Ruth", sees_through=["Ruth"]))["prompt"])

    def test_earlier_lie_stays_hidden_from_the_writer(self):
        first = plan(EMPTY, self.spec("Nell"))["scene"]
        state, _ = simulate(EMPTY, first)
        spec = dict(options=[dict(actor="Nell", at="hall", action="Nod")], ticks=1, kind="dialogue", pov="Nell")
        self.assertNotIn("misled", json.dumps(plan(state, spec)["view"]))

    def test_infeasible_when_nobody_is_there_to_overhear(self):
        spec = self.spec("Nell")
        spec["cast"]["Ruth"]["hears"] = []
        with self.assertRaisesRegex(ValueError, "No feasible"):
            plan(EMPTY, spec)


class Threads(unittest.TestCase):
    def chapter(self, threads=(), touched=(), settled=()):
        return dict(threads=list(threads), touched=list(touched), settled=list(settled))

    def test_nothing_vanishes(self):
        past = [self.chapter(["lamp", "debt"])]
        for n in range(2, 5):
            scenes, here, late = follow(dict(scenes=[dict(threads=["debt"])]), past)
            self.assertEqual(here["threads"], ["lamp", "debt"])
            self.assertEqual([x["thread"] for x in late], ["lamp"] if n > 2 else [])
            past.append(here)
        self.assertEqual(late[0]["ignored"], 3)
        self.assertEqual(scenes, [{}])

    def test_settled_by_a_scene(self):
        _, here, _ = follow(dict(scenes=[dict(settles=["lamp"])]), [self.chapter(["lamp"])])
        self.assertEqual(ledger([self.chapter(["lamp"]), here]), {})
        for bad in ([dict(settles=["lmap"])], [dict(settles=["lamp"]), dict(threads=["lamp"])]):
            with self.assertRaises(ValueError):
                follow(dict(scenes=bad), [self.chapter(["lamp"])])

    def test_old_files_and_full_run(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = Path(temp) / "a", Path(temp) / "b"
            book = dict(read(Path(__file__).parent / "examples/harbour/book.json"), series="Port", threads=["Spare"])
            begin(book, a)
            for n in ("01", "02"):
                (a / f"{n}.txt").write_text("Sela replaced the pin. Ivo took the lamp.\n" + n)
            self.assertEqual(assemble(a, True)["open_threads"], ["Spare"])
            one = read(a / "finished/continuity.json")
            old = copy.deepcopy(one["body"])
            for chapter in old["chapters"]:
                del chapter["touched"], chapter["settled"]
            from serial import wrap
            self.assertEqual(resume(wrap(old))["threads"], ["Spare"])
            step = dict(settles=["Spare"], scenario=dict(kind="emotion", pov="Ivo", options=[
                dict(actor="Ivo", at="landing", action="Wave", assumes=["fleet safe"])]))
            begin(dict(series="Port", title="Two", scenes=[step]), b, one)
            (b / "01.txt").write_text("Ivo waved.")
            done = assemble(b, True)
            self.assertEqual((done["open_threads"], len(done["mistaken"])), ([], 1))
            self.assertEqual(resume(read(b / "finished/continuity.json"))["threads"], [])


class Dialogue(unittest.TestCase):
    def codes(self, text):
        return [f[:5] for f in review(text)]

    def test_speech_is_left_alone(self):
        for text in ("“No. Not yet. Maybe later.”", '"No. Not yet. Maybe later."', "‘No. Don’t. It’s late.’",
                     "“I’m fine.”\n\n“You’re not.”\n\n“I am.”", "“I saw. I ran. I hid.”"):
            self.assertEqual([c for c in self.codes(text) if c in ("RF-01", "RF-02")], [], text)

    def test_narration_is_still_checked(self):
        self.assertIn("RF-02", self.codes("“Go,” she said to all of them. He ran. She fell. Rain came."))
        self.assertIn("RF-01", self.codes("He's late, and he knew it well. He's sorry about it now. He's gone from here."))
        # An unclosed quotation must not hide the rest of the chapter.
        self.assertIn("RF-02", self.codes("“Go on, she said.\n\nHe ran. She fell. Rain came."))


if __name__ == "__main__":
    unittest.main()
