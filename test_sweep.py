"""Checks that the sweep's results are real, repeatable and different for a reason."""
import unittest

import sweep

SAFE = dict(wall="ride_only", guest="open_areas", recall="ignore", leave="finish",
            build="go_round", exit="always", seat="caller_first")
RESULTS = sweep.sweep()


def bad(start="guest outside", **changes):
    seen = sweep.explore({**SAFE, **changes}, sweep.STARTS[start])
    return {e for s in seen for e in sweep.endings(s, {**SAFE, **changes})}


class KnownAnswers(unittest.TestCase):
    """Worked out by hand, so a broken model cannot agree with itself."""

    def test_safe_rules_are_safe(self):
        for start in sweep.STARTS:
            self.assertEqual(bad(start), set())

    def test_open_wall_without_exit_traps_guest(self):
        self.assertIn("guest trapped for good", bad(wall="anyone", exit="none"))

    def test_ride_only_wall_keeps_guest_out(self):
        self.assertNotIn("guest trapped for good", bad(exit="none"))

    def test_turning_back_traps_a_rider_even_with_ride_only_wall(self):
        self.assertIn("guest trapped for good", bad(recall="turn_back", exit="none"))

    def test_guest_invited_inside_needs_an_exit(self):
        self.assertIn("guest trapped for good", bad("both inside", exit="none"))
        self.assertIn("guest trapped for good", bad("both inside", exit="none", guest="rescue"))

    def test_stuck_and_trapped_are_told_apart(self):
        inside = sweep.STARTS["both inside"]
        rules = {**SAFE, "exit": "none", "guest": "cannot_call", "seat": "anyone"}
        self.assertEqual(sweep.endings(inside, rules), {"guest stuck until the owner helps"})
        held = {**rules, "seat": "caller_first"}  # the owner cannot give up the seat
        self.assertEqual(sweep.endings(inside, held), {"guest trapped for good"})
        alone = inside._replace(owner="gone", ride="lost")
        self.assertEqual(sweep.endings(alone, rules), {"guest trapped for good"})

    def test_pushing_breaks_builds(self):
        self.assertEqual(bad(build="push"), {"someone's build broken"})

    def test_guest_can_take_the_ride_unless_it_is_held(self):
        taken = "guest takes the ride the owner called"
        for start in ("both inside", "both in the open"):
            self.assertIn(taken, bad(start, seat="anyone"))
            self.assertNotIn(taken, bad(start))

    def test_drop_needs_both_turn_back_and_vanish(self):
        drop = "rider dropped mid-trip"
        self.assertIn(drop, bad(recall="turn_back", leave="vanish"))
        self.assertNotIn(drop, bad(recall="turn_back"))
        self.assertNotIn(drop, bad(leave="vanish"))


class Validity(unittest.TestCase):
    def test_every_reported_path_replays(self):
        for x in RESULTS:
            for ending, steps in x["bad"].items():
                end = sweep.replay(x["rules"], sweep.STARTS[x["start"]], steps)
                self.assertIn(ending, sweep.endings(end, x["rules"]))

    def test_replay_rejects_a_false_path(self):
        with self.assertRaises(ValueError):
            sweep.replay(SAFE, sweep.STARTS["guest outside"], [["guest", "gets in"]])

    def test_random_search_agrees(self):
        found = missed = 0
        for i, x in enumerate(RESULTS):
            wandered = sweep.random_endings(x["rules"], sweep.STARTS[x["start"]], seed=i)
            self.assertLessEqual(wandered, set(x["bad"]))
            found += len(wandered)
            missed += len(set(x["bad"]) - wandered)
        self.assertGreater(found, 20 * missed)

    def test_people_are_never_in_impossible_places(self):
        for x in RESULTS:
            for s in sweep.explore(x["rules"], sweep.STARTS[x["start"]]):
                self.assertFalse(s.owner == s.guest == "seat")
                self.assertLessEqual({s.owner, s.guest}, sweep.PLACES)
                if s.guest == "seat":
                    self.assertIn(s.ride, ("room", "hall", "coming"))

    def test_same_input_gives_same_result(self):
        self.assertEqual(sweep.sweep(), RESULTS)


class Variety(unittest.TestCase):
    def test_every_rule_matters_somewhere(self):
        for rule, effect in sweep.summary(RESULTS)["effect"].items():
            self.assertGreater(effect["changed"], 0, f"{rule} never changes the result")

    def test_every_start_adds_something(self):
        views = {start: [sorted(x["bad"].items()) for x in RESULTS if x["start"] == start] for start in sweep.STARTS}
        self.assertEqual(len({repr(v) for v in views.values()}), len(sweep.STARTS))

    def test_results_are_neither_all_good_nor_all_bad(self):
        s = sweep.summary(RESULTS)
        self.assertTrue(0 < s["safe"] < s["rule_sets"])


if __name__ == "__main__":
    unittest.main()
