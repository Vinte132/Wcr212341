"""Rule sweep: try every order of events under every rule set.

A generic called ride: an owner, a guest, a sealed room and an open hall. The
sweep lists the bad endings each rule set allows, with the shortest way there.
It also reports how many rule sets really differ and which rules did the work,
so a long list of near-identical results is not mistaken for evidence.
"""
import argparse
import itertools
import json
import random
from collections import Counter, defaultdict, deque, namedtuple

RULES = {
    "wall": ["anyone", "ride_only"],                    # who crosses while it is open
    "guest": ["cannot_call", "open_areas", "rescue"],   # when a guest can call the ride
    "recall": ["ignore", "turn_back"],                  # owner calls while a guest rides
    "leave": ["vanish", "finish"],                      # owner disconnects mid-trip
    "build": ["push", "go_round"],                      # someone's build is in the way
    "exit": ["none", "always"],                         # sealed room has a way out on foot
    "seat": ["anyone", "caller_first"],                 # who may take a ride the owner called
}
State = namedtuple("State", "owner guest ride target wall build called")
STARTS = {
    "guest outside": State("room", "hall", "away", None, "shut", "ok", False),
    "both inside": State("room", "room", "away", None, "shut", "ok", False),
    "both in the open": State("hall", "hall", "away", None, "shut", "ok", False),
}
PLACES = {"room", "hall", "seat", "home", "gone", "dropped"}


def rule_sets():
    for combo in itertools.product(*RULES.values()):
        yield dict(zip(RULES, combo))


def cross(state, rules):
    """The ride goes through the wall."""
    return state._replace(wall="open", build="broken" if rules["build"] == "push" else state.build)


def moves(s, rules):
    """Yield (who, what happens, next state)."""
    present = s.owner != "gone"
    if s.owner in ("room", "hall"):
        if s.ride == "away":
            yield "owner", "calls the ride", s._replace(ride="coming", target=s.owner, called=True)
        elif s.guest == "seat" and s.ride in ("room", "hall") and rules["recall"] == "turn_back":
            yield "owner", "calls again while the guest is riding", s._replace(
                ride="coming", target=s.owner)
    if present and s.ride == "away" and s.guest in ("hall", "room"):
        if rules["guest"] == "rescue" or (rules["guest"] == "open_areas" and s.guest == "hall"):
            yield "guest", "calls the ride", s._replace(ride="coming", target=s.guest)
    if s.ride == "coming":
        n = s._replace(ride=s.target)
        yield "world", f"the ride arrives in the {s.target}", cross(n, rules) if s.target == "room" else n
    if s.wall == "open":
        yield "world", "the wall closes", s._replace(wall="shut")
    for who in ("owner", "guest"):
        here = getattr(s, who)
        if s.wall == "open" and rules["wall"] == "anyone" and here in ("room", "hall"):
            there = "hall" if here == "room" else "room"
            yield who, f"walks through the open wall into the {there}", s._replace(**{who: there})
        if here == "room" and rules["exit"] == "always":
            yield who, "leaves by the exit", s._replace(**{who: "hall"})
        if s.ride in ("room", "hall"):
            held = who == "guest" and s.called and rules["seat"] == "caller_first"
            if here == s.ride and "seat" not in (s.owner, s.guest) and not held:
                yield who, "gets in", s._replace(**{who: "seat"})
            if here == "seat":
                yield who, "gets out", s._replace(**{who: s.ride})
                n = s._replace(**{who: "home"}, ride="away", target=None,
                               called=False if who == "owner" else s.called)
                yield who, "rides home", cross(n, rules) if s.ride == "room" else n
    if present:
        n = s._replace(owner="gone", called=False)
        if rules["leave"] == "vanish" or s.guest != "seat":
            n = n._replace(ride="lost", target=None, wall="shut")
            if s.guest == "seat":
                n = n._replace(guest="dropped" if s.ride == "coming" else s.ride)
        yield "owner", "disconnects", n


def explore(rules, start):
    """Every reachable situation, nearest first, with how it was reached."""
    seen, queue = {start: None}, deque([start])
    while queue:
        s = queue.popleft()
        for who, what, n in moves(s, rules):
            if n not in seen:
                seen[n] = (s, who, what)
                queue.append(n)
    return seen


def can_leave(s, rules, helpers):
    """Can the guest get out of the room using only these actors?"""
    seen, queue = {s}, deque([s])
    while queue:
        s = queue.popleft()
        if s.guest in ("hall", "home"):
            return True
        for who, _, n in moves(s, rules):
            if who in helpers and n not in seen:
                seen.add(n)
                queue.append(n)
    return False


def endings(s, rules):
    found = set()
    if s.guest == "room":
        if not can_leave(s, rules, {"guest", "world", "owner"}):
            found.add("guest trapped for good")
        elif not can_leave(s, rules, {"guest", "world"}):
            found.add("guest stuck until the owner helps")
    if s.guest == "dropped":
        found.add("rider dropped mid-trip")
    if s.build == "broken":
        found.add("someone's build broken")
    if s.called and s.owner in ("room", "hall") and s.guest == "seat":
        found.add("guest takes the ride the owner called")
    if s.ride == "coming" and s.guest == "seat":
        found.add("rider carried back against their will")
    return found


def trace(seen, s):
    steps = []
    while seen[s]:
        s, who, what = seen[s]
        steps.append([who, what])
    return steps[::-1]


def replay(rules, start, steps):
    """Walk a reported path again from the start. Fails if any step is not allowed."""
    s = start
    for who, what in steps:
        options = [n for w, t, n in moves(s, rules) if (w, t) == (who, what)]
        if len(options) != 1:
            raise ValueError(f"step not possible: {who} {what}")
        s = options[0]
    return s


def random_endings(rules, start, seed, walks=300, length=16):
    """A second way to look for bad endings, by wandering at random."""
    rng, found = random.Random(seed), set()
    for _ in range(walks):
        s = start
        for _ in range(length):
            options = list(moves(s, rules))
            if not options:
                break
            s = rng.choice(options)[2]
            found |= endings(s, rules)
    return found


def sweep():
    results = []
    for rules in rule_sets():
        for label, start in STARTS.items():
            seen, bad = explore(rules, start), {}
            for s in seen:
                for e in sorted(endings(s, rules)):
                    bad.setdefault(e, trace(seen, s))
            results.append({"rules": rules, "start": label, "situations": len(seen), "bad": bad})
    return results


def signature(bad):
    """Same endings reached the same way count as the same result."""
    return json.dumps(bad, sort_keys=True)


def summary(results):
    grouped = defaultdict(dict)
    for x in results:
        grouped[tuple(x["rules"].values())][x["start"]] = x["bad"]
    kinds = {k: tuple(sorted((s, e) for s, bad in v.items() for e in bad)) for k, v in grouped.items()}
    effect = {}
    for i, name in enumerate(RULES):
        pairs = defaultdict(lambda: defaultdict(set))
        for key, kind in kinds.items():
            pairs[key[:i] + key[i+1:]][kind].add(key[i])
        changed = [p for p in pairs.values() if len(p) > 1]
        effect[name] = {"changed": len(changed), "of": len(pairs)}
    safe = [dict(zip(RULES, k)) for k, v in kinds.items() if not v]
    needed = {n: sorted({r[n] for r in safe}) for n in RULES} if safe else {}
    return {"rule_sets": len(kinds), "distinct_results": len(set(kinds.values())),
            "distinct_with_paths": len({signature(v) for v in grouped.values()}),
            "largest_group": max(Counter(kinds.values()).values()),
            "situations": sum(x["situations"] for x in results),
            "effect": effect, "safe": len(safe), "safe_choices": needed}


def findings(results):
    """One entry per different path to each ending, with how many rule sets allow it."""
    seen = defaultdict(list)
    for x in results:
        for e, steps in x["bad"].items():
            seen[e, x["start"], json.dumps(steps)].append(x["rules"])
    return sorted(({"ending": e, "start": start, "steps": json.loads(steps), "rule_sets": len(r),
                    "always": {k: r[0][k] for k in RULES if len({y[k] for y in r}) == 1}}
                   for (e, start, steps), r in seen.items()), key=lambda f: (f["ending"], len(f["steps"])))


def report(results, limit=2):
    s = summary(results)
    out = ["## Rule sweep", "", f"- {s['rule_sets']} rule sets, {len(STARTS)} starts, {s['situations']} situations",
           f"- **{s['distinct_results']} different results** (the biggest group of look-alikes has {s['largest_group']})",
           f"- {s['safe']} rule sets have no bad ending", "", "| Rule | Changes the result in |", "|---|---|"]
    out += [f"| {k} | {v['changed']} of {v['of']} comparisons |" for k, v in s["effect"].items()]
    idle = [k for k, v in s["effect"].items() if not v["changed"]]
    if idle:
        out += ["", f"These rules changed nothing, so this sweep says nothing about them: {', '.join(idle)}"]
    if s["safe"]:
        out += ["", "Safe rule sets use: " + "; ".join(f"{k} = {' or '.join(v)}" for k, v in s["safe_choices"].items())]
    shown = Counter()
    for f in findings(results):
        if shown[f["ending"]] < limit:
            shown[f["ending"]] += 1
            path = "; ".join(t if w == "world" else f"{w} {t}" for w, t in f["steps"]) or "true from the start"
            out += ["", f"**{f['ending']}** ({f['start']}, {f['rule_sets']} rule sets): {path}"]
    return "\n".join(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print full results")
    args = parser.parse_args()
    data = sweep()
    print(json.dumps({"summary": summary(data), "findings": findings(data)}, indent=1) if args.json else report(data))
