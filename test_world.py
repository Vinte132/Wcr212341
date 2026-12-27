import copy
import json
from pathlib import Path
import unittest

from engine import simulate
from world import World, amend, audit, decide, load, new_mind, packet, sweep, walk
import workshop

YARD = Path(__file__).with_name("worlds") / "cloudyard"
EMPTY = {"time": 0, "cast": {}}
BRAIN = {"speed": 100, "patience_s": 5, "watching_s": 30, "presses": 2, "knows_map": True}


def box(x, **more):
    return dict(pos=[x, 0, 0], size=[100, 100, 100], **more)


def tiny():
    """Two rooms 1000 apart. The door works only with power, and has a button inside."""
    return {"name": "tiny", "home": ["hall"], "places": {"hall": box(0), "vault": box(1000)},
            "systems": {"power": {"start": "on", "states": {"on": {}, "off": {}}, "seen_from": ["hall"]},
                        "door": {"start": "open", "states": {"open": {}, "shut": {}}, "seen_from": ["hall", "vault"],
                                 "follows": [{"when": {"power": "off"}, "set": "shut"}]}},
            "links": [{"name": "vault door", "from": "hall", "to": "vault", "needs": {"door": "open"}}],
            "controls": [{"name": "breaker", "at": "hall", "system": "power", "press": {"off": "on"}},
                         {"name": "plate", "at": "vault", "system": "door", "press": {"shut": "open"},
                          "needs": {"power": "on"}}],
            "whatifs": [{"name": "cut", "at": 12, "set": {"power": "off"}}]}


def job(who="Kit", start="hall", goal="vault", **more):
    return dict(dict(who=who, start=start, goal=goal, why="Look", brain="b"), **more)


def times(result, what):
    return [e["t"] for e in result["trip"] if e["what"] == what]


class WorldTest(unittest.TestCase):
    def test_travel_takes_distance_over_speed(self):
        r = walk(World(tiny()), [job()], {"b": BRAIN})
        self.assertEqual(times(r, "arrived"), [10.0])
        self.assertEqual(r["people"]["Kit"]["place"], "vault")

    def test_space_is_checked(self):
        for path, value in [(("places", "vault", "pos"), [50, 0, 0]),             # overlap
                            (("links", 0, "length"), 300),                        # shorter than the gap
                            (("links", 0, "needs"), {"door": "ajar"}),            # no such state
                            (("links", 0, "to"), "attic"),
                            (("places", "vault", "size"), [1, 1]),
                            (("systems", "door", "start"), "ajar")]:
            data = tiny()
            at = data
            for key in path[:-1]:
                at = at[key]
            at[path[-1]] = value
            with self.assertRaises(ValueError, msg=str(path)):
                World(data)

    def test_systems_that_fight_are_rejected(self):
        data = tiny()
        data["systems"]["power"]["follows"] = [{"when": {"door": "shut"}, "set": "on"},
                                               {"when": {"door": "open"}, "set": "off"}]
        data["systems"]["door"]["follows"].append({"when": {"power": "on"}, "set": "open"})
        with self.assertRaises(ValueError):
            World(data)

    def test_audit_hand_worked(self):
        world = World(tiny())
        self.assertEqual(audit(world)["traps"], [])
        trap, = audit(world, tiny()["whatifs"][0])["traps"]
        self.assertEqual((trap["place"], trap["ending"]), ("vault", "stuck until someone else helps"))
        self.assertEqual(trap["steps"], ["walks to vault", "WHAT IF cut"])
        data = tiny()
        data["controls"] = data["controls"][1:]                                   # nobody can restore it
        self.assertEqual(audit(World(data), tiny()["whatifs"][0])["traps"][0]["ending"], "trapped for good")

    def test_a_fix_must_really_work(self):
        crank = {"name": "crank", "at": "vault", "system": "door", "press": {"shut": "open"}}
        weak = amend(tiny(), {"name": "x", "controls": [crank]})
        cut = tiny()["whatifs"][0]
        self.assertTrue(audit(World(weak), cut)["traps"])                         # power rule shuts it again
        good = amend(tiny(), {"name": "x", "controls": [crank], "systems": {"door": {"follows": []}}})
        self.assertFalse(audit(World(good), cut)["traps"])

    def test_timer_pauses_without_power(self):
        data = tiny()
        data["systems"]["ride"] = {"start": "away", "states": {"away": {"for": 20, "then": "here"}, "here": {}},
                                   "runs_while": {"power": "on"}}
        data["links"][0]["needs"] = {"ride": "here"}
        slow = dict(BRAIN, patience_s=100)
        r = walk(World(data), [job()], {"b": slow})
        self.assertEqual(times(r, "ride: here"), [20.0])
        r = walk(World(data), [job()], {"b": slow}, tiny()["whatifs"][0], limit_s=90)
        self.assertEqual(times(r, "ride: here"), [])
        self.assertNotEqual(r["people"]["Kit"]["status"], "arrived")

    def test_brain_gets_only_what_it_can_see(self):
        world = World(tiny())
        view = world.view("vault", {"power": "off", "door": "shut"})
        self.assertNotIn("power", json.dumps(view))
        mind = new_mind("hall", dict(BRAIN, knows_map=False), world)
        self.assertFalse(mind["exits"])

        class Fixed:
            def randint(self, a, b):
                return a
        self.assertEqual(decide(view, mind, BRAIN, 0, Fixed()), ("press", "plate"))

    def test_full_place_blocks_the_next_person(self):
        data = tiny()
        data["places"]["vault"]["holds"] = 1
        r = walk(World(data), [job(), job("Lou")], {"b": BRAIN}, limit_s=60)
        self.assertEqual(sorted(p["place"] for p in r["people"].values()), ["hall", "vault"])

    def test_someone_can_leave(self):
        r = walk(World(tiny()), [job(), job("Lou")], {"b": BRAIN}, {"name": "x", "at": 5, "leaves": "Lou"})
        self.assertEqual({k: v["status"] for k, v in r["people"].items()}, {"Kit": "arrived", "Lou": "left"})

    def test_warning_is_passed_on_and_checked(self):
        data = tiny()
        data["systems"]["door"]["start"] = "shut"
        r = walk(World(data), [job(), job("Lou")], {"b": dict(BRAIN, tells=True)}, limit_s=30)
        told = [e for e in r["scene"]["events"] if "tells" in e]
        self.assertEqual(len(told), 1)
        state, _ = simulate(EMPTY, r["scene"])
        self.assertIn("no way through: vault door", state["cast"][told[0]["tells"]]["knows"])


class CloudyardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world, cls.brains, cls.jobs = load(YARD)
        cls.cut = cls.world.data["whatifs"][0]
        cls.crew = [next(j for j in cls.jobs if j["who"] == w) for w in ("Tomas", "Rin", "Abe")]

    def test_fixes_clear_every_trap(self):
        names = [c["name"] for c in self.world.data["changes"]]
        self.assertEqual(len(audit(self.world, self.cut)["traps"]), 5)
        self.assertFalse(audit(load(YARD, ["all"])[0], self.cut)["traps"])
        without = {"clear label on the breaker": set(),                           # helps people, not the map
                   "cellar stairs": {"cellar", "lift", "cave room"},
                   "hand crank on the room door": {"cave room"},
                   "ladder in the lift shaft": {"lift"},
                   "ferry runs on its own battery": {"ferry", "test yard"}}
        self.assertEqual(set(without), set(names))
        for skip, stuck in without.items():
            left = audit(load(YARD, [n for n in names if n != skip])[0], self.cut)["traps"]
            self.assertEqual({t["place"] for t in left}, stuck, skip)

    def test_label_saves_all_three(self):
        def ends(world):
            r = walk(world, self.crew, self.brains, self.cut, delay_s=40)
            return {p["status"] for p in r["people"].values()}
        self.assertEqual(ends(self.world), {"gave up"})
        self.assertEqual(ends(load(YARD, ["clear label on the breaker"])[0]), {"arrived"})

    def test_same_seed_same_trip(self):
        a, b = (walk(self.world, self.crew, self.brains, self.cut, seed=3, delay_s=40) for _ in range(2))
        self.assertEqual(a, b)

    def test_walkers_only_get_stuck_where_the_check_says(self):
        """Two separate methods. A walker shut in at the end must be somewhere the check lists."""
        fixed, seen = load(YARD, ["all"])[0], set()
        for world in (self.world, fixed):
            traps = {t["place"] for t in audit(world, self.cut)["traps"]}
            for who in self.jobs:
                for d in range(0, 100, 5):
                    r = walk(world, [who], self.brains, self.cut, delay_s=d)
                    if any(n["problem"] == "no open exit at the end" for n in r["notes"]):
                        place = r["people"][who["who"]]["place"]
                        self.assertIn(place, traps)
                        seen.add(place)
        self.assertGreater(len(seen), 1)
        self.assertEqual(sweep(self.world, self.jobs[:1], self.brains, delays=[0])["checked"], 16)

    def test_story_packet_round_trip(self):
        import sqlite3
        from engine import run
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        result = walk(self.world, self.crew, self.brains, self.cut, delay_s=40)
        p = packet(self.world, result, "Tomas", "exploration", run(db, "show"))
        self.assertIn("breaker box", p["prompt"])
        self.assertNotIn("Rin", p["prompt"])                                      # he never learns about her
        prose = (YARD / "story-power.txt").read_text(encoding="utf8")
        state = run(db, "commit", dict(p["scene"], draft=prose), expected=0)
        self.assertEqual(state["review"], [])
        later = walk(self.world, [dict(self.jobs[2], who="Hana")], self.brains)
        second = packet(self.world, later, "Hana", "transition", run(db, "show"))
        run(db, "commit", second["scene"], expected=1)                            # a story can continue

    def test_workshop_prompt_unchanged_without_a_world(self):
        spec = json.loads(Path(__file__).with_name("scenario.json").read_text())
        self.assertNotIn('"setting"', workshop.plan(EMPTY, spec)["prompt"])


if __name__ == "__main__":
    unittest.main()
