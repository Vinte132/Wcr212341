"""A world with space, time and linked systems for the scene simulator.

Three separate parts: the world says what is there, a brain picks an action from
what its walker can see, and a job says what the walker wants. Runs become scenes
that engine.py checks and workshop.py turns into writing prompts.
Distances are inches (s&box units), with sizes centred on each position. Time inside
a run is in whole tenths of a second.
"""
import argparse
from collections import Counter, defaultdict, deque
import copy
import hashlib
import heapq
import itertools
import json
import math
from pathlib import Path
import random
import sqlite3

from engine import name, require, run as story, simulate

NEVER = 10 ** 9
FIELDS = {
    "world": {"name", "source", "home", "places", "links", "systems", "controls", "whatifs", "changes"},
    "place": {"pos", "size", "look", "moves", "holds", "sees"},
    "link": {"name", "from", "to", "length", "needs", "one_way"},
    "system": {"start", "states", "runs_while", "follows", "seen_from", "broken"},
    "control": {"name", "at", "system", "press", "needs", "labelled"},
    "whatif": {"name", "at", "set", "leaves", "adds"},
    "change": {"name", "links", "controls", "systems"},
    "brain": {"speed", "patience_s", "watching_s", "presses", "retries", "knows_map", "tells", "fixes"},
    "job": {"who", "start", "goal", "why", "brain"},
}


def fields(kind, item):
    require(isinstance(item, dict) and set(item) <= FIELDS[kind],
            f"Unknown {kind} field {sorted(set(item) - FIELDS[kind]) if isinstance(item, dict) else item}")
    return item


def gap(a, b):
    """Shortest straight distance between two boxes."""
    return math.sqrt(sum(max(0, abs(p - q) - (m + n) / 2) ** 2 for p, q, m, n in
                         zip(a["pos"], b["pos"], a["size"], b["size"])))


def amend(data, change):
    """Return the world with one proposed fix applied."""
    fields("change", change)
    data = copy.deepcopy(data)
    data["links"] += copy.deepcopy(change.get("links", []))
    new = copy.deepcopy(change.get("controls", []))             # same name and place replaces the old one
    data["controls"] = [c for c in data.get("controls", [])
                        if (c["name"], c["at"]) not in {(n["name"], n["at"]) for n in new}] + new
    for key, patch in change.get("systems", {}).items():
        require(key in data["systems"], f"Unknown system {key}")
        data["systems"][key].update(copy.deepcopy(patch))
    return data


class World:
    """The fixed part: places, links, systems and controls. Holds no walkers."""

    def __init__(self, data):
        fields("world", data)
        self.data, self.name = data, name(data, "name")
        self.places, self.systems = data["places"], data["systems"]
        self.controls = data.get("controls", [])
        self.home = set(data["home"])
        require(self.home and self.home <= self.places.keys(), "Home must list known places")
        for key, place in self.places.items():
            fields("place", place)
            require(all(len(place.get(f, [])) == 3 for f in ("pos", "size")) and min(place["size"]) > 0,
                    f"{key} needs a position and a size")
            require(set(place.get("sees", [])) <= self.places.keys(), f"{key} sees an unknown place")
        still = [k for k, p in self.places.items() if not p.get("moves")]
        for a, b in itertools.combinations(still, 2):
            p, q = self.places[a], self.places[b]
            require(any(abs(p["pos"][i] - q["pos"][i]) * 2 >= p["size"][i] + q["size"][i]
                        for i in range(3)), f"{a} and {b} overlap")
        for key, system in self.systems.items():
            fields("system", system)
            require(system["start"] in system["states"], f"{key} starts in an unknown state")
            for state in system["states"].values():
                require(set(state) in (set(), {"for", "then"}), f"{key}: pair for with then")
                require(not state or (state["for"] > 0 and state["then"] in system["states"]),
                        f"{key} has a bad timer")
            self.known(system.get("runs_while", {}))
            for rule in system.get("follows", []):
                self.known(rule["when"])
                require(rule["set"] in system["states"], f"{key} follows into an unknown state")
            require(set(system.get("broken", [])) <= system["states"].keys(), f"{key}: unknown broken state")
            require(set(system.get("seen_from", [])) <= self.places.keys(), f"{key} seen from unknown place")
        self.edges = []
        for link in data["links"]:
            fields("link", link)
            a, b = link["from"], link["to"]
            require({a, b} <= self.places.keys(), f"Unknown place in {link['name']}")
            self.known(link.get("needs", {}))
            p, q = self.places[a], self.places[b]
            moving = p.get("moves") or q.get("moves")
            require(not moving or "length" in link, f"{link['name']} needs a length")
            length = link.get("length", 0 if moving else math.dist(p["pos"], q["pos"]))
            require(length > 0 and (moving or length >= gap(p, q)),
                    f"{link['name']} is shorter than the gap it crosses")
            for x, y in [(a, b)] if link.get("one_way") else [(a, b), (b, a)]:
                self.edges.append(dict(id=len(self.edges), name=link["name"], at=x, to=y,
                                       length=length, needs=link.get("needs", {})))
        for control in self.controls:
            fields("control", control)
            require(control["at"] in self.places and control["system"] in self.systems,
                    f"{control['name']} is not connected")
            states = self.systems[control["system"]]["states"]
            require(set(control["press"]) | set(control["press"].values()) <= states.keys(),
                    f"{control['name']} sets an unknown state")
            self.known(control.get("needs", {}))
        for change in data.get("changes", []):
            fields("change", change)
        for case in data.get("whatifs", []):
            fields("whatif", case)
            self.known(case.get("set", {}))
            require(all(isinstance(v, str) for v in case.get("set", {}).values()), "Set one state at a time")
        self.start = self.settle({k: s["start"] for k, s in self.systems.items()})

    def known(self, needs):
        for key, value in needs.items():
            wanted = value if isinstance(value, list) else [value]
            require(key in self.systems and wanted and set(wanted) <= self.systems[key]["states"].keys(),
                    f"Unknown system state {key}: {value}")

    def idle(self):
        """Systems that change nothing else. Scenery is fine, a forgotten link is not."""
        used = set()
        for item in self.edges + self.controls:
            used |= item.get("needs", {}).keys()
        for system in self.systems.values():
            used |= system.get("runs_while", {}).keys()
            for rule in system.get("follows", []):
                used |= rule["when"].keys()
        return [k for k in self.systems if k not in used]

    def settle(self, states):
        """Apply rules that make one system follow another until nothing changes."""
        states = dict(states)
        for _ in range(len(self.systems) + 1):
            before = dict(states)
            for key, system in self.systems.items():
                for rule in system.get("follows", []):
                    if met(rule["when"], states):
                        states[key] = rule["set"]
                        break
            if states == before:
                return states
        raise ValueError("Systems keep changing each other")

    def running(self, key, states):
        system = self.systems[key]
        return bool(system["states"][states[key]]) and met(system.get("runs_while", {}), states)

    def next_state(self, key, states):
        return self.settle(dict(states, **{key: self.systems[key]["states"][states[key]]["then"]}))

    def pressed(self, control, states):
        """What a press does. A press that does nothing returns the same states."""
        now = states[control["system"]]
        if not met(control.get("needs", {}), states) or now not in control["press"]:
            return states
        return self.settle(dict(states, **{control["system"]: control["press"][now]}))

    def view(self, place, states, full=()):
        """Everything a walker standing here is told. Brains get nothing else."""
        return dict(place=place,
                    exits=[dict(id=e["id"], name=e["name"], at=place, to=e["to"], length=e["length"],
                                systems=sorted(e["needs"]),
                                open=met(e["needs"], states) and e["to"] not in full)
                           for e in self.edges if e["at"] == place],
                    cues={k: states[k] for k, s in self.systems.items() if place in s.get("seen_from", [])},
                    moving=[k for k, s in self.systems.items()
                            if place in s.get("seen_from", []) and self.running(k, states)],
                    stopped=[k for k, s in self.systems.items() if place in s.get("seen_from", [])
                             and s["states"][states[k]] and not self.running(k, states)],
                    broken=[k for k, s in self.systems.items()
                            if place in s.get("seen_from", []) and states[k] in s.get("broken", [])],
                    controls=[dict(name=c["name"], system=c["system"], labelled=c.get("labelled", False))
                              for c in self.controls if c["at"] == place],
                    sees={p: self.places[p]["pos"] for p in [place, *self.places[place].get("sees", [])]})


def met(needs, states):
    """A need names one state, or a list of states that will do."""
    return all(states[k] in (v if isinstance(v, list) else [v]) for k, v in needs.items())


# ---- Exhaustive check: every place, every system state, one thing going wrong ----

def audit(world, case=None, start=None):
    """Find every situation a lone walker cannot leave. Ignores crowding and patience."""
    shock = (case or {}).get("set")
    keys = list(world.systems)
    size = len(world.places) * 2 * math.prod(len(s["states"]) for s in world.systems.values())
    require(size <= 500000, "Too many situations to check. Split the world")

    def pack(place, states, hit):
        return place, tuple(states[k] for k in keys), hit

    def steps(node, helper=False):
        place, values, hit = node
        states = dict(zip(keys, values))
        for e in world.edges:
            if e["at"] == place and met(e["needs"], states):
                yield f"walks to {e['to']}", pack(e["to"], states, hit)
        for c in world.controls:
            if c["at"] == place or helper:
                after = world.pressed(c, states)
                if after != states:
                    yield f"uses {c['name']}", pack(place, after, hit)
        for k in keys:
            if world.running(k, states):
                after = world.next_state(k, states)
                yield f"{k}: {after[k]}", pack(place, after, hit)
        if shock and not hit:
            yield f"WHAT IF {case['name']}", pack(place, world.settle({**states, **shock}), True)

    first = pack(start or sorted(world.home)[0], world.start, False)
    seen, queue = {first: None}, deque([first])
    while queue:
        node = queue.popleft()
        for text, after in steps(node):
            if after not in seen:
                seen[after] = (node, text)
                queue.append(after)

    def escapes(helper):
        """Situations with some way home, working backwards. The shock never helps."""
        back, nodes, todo = defaultdict(set), set(seen), list(seen)
        while todo:
            node = todo.pop()
            for text, after in steps(node, helper):
                if text.startswith("WHAT IF"):
                    continue
                back[after].add(node)
                if after not in nodes:
                    nodes.add(after)
                    todo.append(after)
        good = {n for n in nodes if n[0] in world.home}
        todo = list(good)
        while todo:
            for node in back[todo.pop()] - good:
                good.add(node)
                todo.append(node)
        return good

    alone, helped = escapes(False), escapes(True)
    found = {}
    for node in seen:                                    # nearest first
        if node not in alone:
            kind = "stuck until someone else helps" if node in helped else "trapped for good"
            if (node[0], kind) not in found:
                path, at = [], node
                while seen[at]:
                    at, text = seen[at]
                    path.append(text)
                found[node[0], kind] = dict(place=node[0], ending=kind, steps=path[::-1],
                                            systems=dict(zip(keys, node[1])))
    never = sorted(world.places.keys() - {n[0] for n in seen})
    return dict(situations=len(seen), traps=list(found.values()), unreachable=never)


# ---- Brain: sees a view and its own memory, nothing else ----

def new_mind(goal, brain, world):
    mind = dict(goal=goal, exits={}, blocked={}, visited=Counter(), spots={}, waiting=None,
                pressed=Counter(), retries=brain.get("retries", 0))
    if brain.get("knows_map"):
        mind["exits"] = {e["id"]: dict(e, systems=sorted(e["needs"])) for e in world.edges}
        mind["spots"] = {k: p["pos"] for k, p in world.places.items()}
    return mind


def route(mind, place):
    """First exit on the best known way, or toward somewhere unexplored."""
    ways = defaultdict(list)
    for e in mind["exits"].values():
        if e["id"] not in mind["blocked"]:
            ways[e["at"]].append(e)
    best, queue, ends = {}, [(0, place, None)], []
    while queue:
        cost, here, first = heapq.heappop(queue)
        if here in best:
            continue
        best[here] = first
        if here == mind["goal"]:
            return first
        if not ways[here] and here != place and not mind["visited"][here]:
            far = math.dist(mind["spots"][here], mind["spots"][mind["goal"]]) \
                if {here, mind["goal"]} <= mind["spots"].keys() else 0
            ends.append((cost + far, here))
        for e in ways[here]:
            if e["to"] not in best:
                heapq.heappush(queue, (cost + e["length"], e["to"], e["id"] if first is None else first))
    return best[min(ends)[1]] if ends else None


def decide(view, mind, brain, now, rng):
    """Return (action, detail). A waiting walker says when to ask again."""
    for e in view["exits"]:
        mind["exits"][e["id"]] = e
    mind["spots"].update(view["sees"])
    if view["place"] == mind["goal"]:
        return "done", None
    for c in view["controls"]:
        if (brain.get("fixes") or c["labelled"]) and c["system"] in view["broken"] and mind["pressed"][c["name"]] < 1:
            mind["pressed"][c["name"]] += 1
            return "press", c["name"]
    pick = route(mind, view["place"])
    if pick is None:
        if mind["blocked"] and mind["retries"] > 0:
            mind["retries"] -= 1
            mind["blocked"].clear()
            mind["pressed"].clear()
            return "retry", now + 10
        return "give_up", None
    way = next(e for e in view["exits"] if e["id"] == pick)
    if way["open"]:
        mind["waiting"] = None
        return "go", pick
    if not mind["waiting"] or mind["waiting"][0] != pick:
        mind["waiting"] = [pick, now, now, False]
    watching = bool(set(way["systems"]) & set(view["moving"]))
    if mind["waiting"][3] and not watching:                    # it was moving and has just stopped
        mind["waiting"][1:3] = [now, now]
    mind["waiting"][3] = watching
    _, since, last, _ = mind["waiting"]
    buttons = [c["name"] for c in view["controls"] if c["system"] in way["systems"]]
    patience = round(10 * brain["patience_s"])
    if buttons and not watching:
        button = min(buttons, key=lambda b: mind["pressed"][b])    # try each one before repeating
        fresh = not any(mind["pressed"][b] for b in buttons)
        if fresh or (now - last >= patience and
                     mind["pressed"][button] < (brain.get("presses", 1) if len(buttons) == 1 else 1)):
            mind["pressed"][button] += 1
            mind["waiting"][2] = now
            return "press", button
    if watching and not any(e["open"] for e in view["exits"]):
        return "wait", now + round(10 * brain["watching_s"])       # on a moving ride, nowhere else to go
    until = since + round(10 * brain["watching_s"]) if watching else max(since, last) + patience
    if now >= until:
        mind["blocked"][pick] = way["name"]
        mind["waiting"] = None
        return "block", pick
    return "wait", until + rng.randint(0, 3)


# ---- A run: walkers, clock and systems together ----

def walk(world, jobs, brains, case=None, *, limit_s=600, seed=0, delay_s=0):
    """Play one trip. Returns what happened, for people and for engine.py."""
    case = case or {}
    jobs = list(jobs) + list(case.get("adds", []))
    names = [name(fields("job", j), "who") for j in jobs]
    require(len(set(names)) == len(names) and jobs, "Each walker needs their own name")
    require("leaves" not in case or case["leaves"] in names, "Unknown walker leaves")
    states, left, now, end = dict(world.start), {}, 0, round(limit_s * 10)
    rng = random.Random(seed)
    people, events, trip, notes = {}, [], [], []
    for job in jobs:
        require({job["start"], job["goal"]} <= world.places.keys(), f"Unknown place for {job['who']}")
        brain = fields("brain", brains[job["brain"]])
        require(brain["speed"] > 0 and brain["patience_s"] > 0 and brain["watching_s"] > 0, "Bad brain")
        people[job["who"]] = dict(place=job["start"], going=None, wake=round(delay_s * 10), brain=brain,
                                  mind=new_mind(job["goal"], brain, world), knows=set(), status="walking",
                                  waited=0, idle=None, shut=None, broken=set())
    cast = {j["who"]: dict(at=j["start"], goal=j["why"]) for j in jobs}

    def say(who, what, action=None, **extra):
        place = extra.pop("at", people[who]["place"])
        trip.append(dict(t=now / 10, who=who, what=what, place=place))
        if action:
            events.append(dict(time=now, actor=who, at=place, action=action,
                               **{k: v for k, v in extra.items() if v}))

    def note(who, problem, **extra):
        notes.append(dict(t=now / 10, who=who, place=people[who]["place"], problem=problem, **extra))

    def full():
        there = Counter(p["going"][1] if p["going"] else p["place"]
                        for p in people.values() if p["status"] != "left")
        return {k for k, p in world.places.items() if there[k] >= p.get("holds", NEVER)}

    def look(who, always=None, **extra):
        """Turn what is newly noticed into facts the story engine can check."""
        p = people[who]
        v = world.view(p["place"], states, full())
        facts = {f"{k}: {s}" for k, s in v["cues"].items()} | {f"found {c['name']}" for c in v["controls"]}
        facts |= {f"{k} has stopped" for k in v["stopped"]}
        fresh = sorted(facts - p["knows"])
        p["knows"] |= facts
        if always:
            say(who, *always, learns=fresh, **extra)
        elif fresh:
            say(who, "noticed", "Notice " + ", ".join(fresh), learns=fresh)
        return v

    def shift(after, cause=None):
        for key in world.systems:
            if after[key] != states[key]:
                left.pop(key, None)
                trip.append(dict(t=now / 10, what=f"{key}: {after[key]}", **({"by": cause} if cause else {})))
        states.update(after)
        for key in world.systems:
            timer = world.systems[key]["states"][states[key]]
            if timer and key not in left:
                left[key] = round(timer["for"] * 10)
        for who, p in people.items():
            if p["status"] not in ("walking", "gave up") or p["going"]:
                continue
            v = look(who)
            mended = p["broken"] - set(v["broken"])
            p["broken"] = set(v["broken"])
            if p["status"] == "gave up":
                if not mended and not any(e["open"] and e["id"] in p["mind"]["blocked"] for e in v["exits"]):
                    continue
                p["status"] = "walking"
                p["mind"]["blocked"].clear()
                say(who, "tried_again", "Try again from the " + p["place"])
            if mended:
                p["mind"]["blocked"].clear()
                p["mind"]["pressed"].clear()
            p["wake"] = min(p["wake"], max(now, round(delay_s * 10)))

    def act(who):
        p = people[who]
        for _ in range(50):
            v = world.view(p["place"], states, full())
            what, detail = decide(v, p["mind"], p["brain"], now, rng)
            if p["idle"] is not None and what != "wait":
                p["waited"] += now - p["idle"]
                p["idle"] = None
            if what == "done":
                p.update(status="arrived", wake=NEVER)
                say(who, "arrived", "Stop at the " + p["place"])
            elif what == "give_up":
                p.update(status="gave up", wake=NEVER)
                say(who, "gave_up", "Run out of ideas in the " + p["place"])
                note(who, "gave up", blocked=sorted(set(p["mind"]["blocked"].values())))
            elif what == "go":
                e = world.edges[detail]
                took = max(1, round(10 * e["length"] / p["brain"]["speed"]))
                seen = [f"{k}: {states[k]}" for k in e["needs"] if k in v["cues"]]
                p.update(going=(detail, e["to"], now, seen), wake=now + took)
            elif what == "press":
                c = next(c for c in world.controls if c["at"] == p["place"] and c["name"] == detail)
                again = p["mind"]["pressed"][detail] > 1
                after = world.pressed(c, states)
                say(who, "pressed_again" if again else "pressed",
                    f"Use the {detail}" + (" again" if again else ""), requires=[f"found {detail}"])
                if after == states:
                    note(who, "pressed it and nothing happened", control=detail)
                else:
                    shift(after, who)
                    if c["system"] not in world.view(p["place"], states)["cues"]:
                        note(who, "it worked but nothing showed it", control=detail)
                p["wake"] = now
                continue
            elif what == "block":
                fact = f"no way through: {p['mind']['blocked'][detail]}"
                p["knows"].add(fact)
                say(who, "turned_back", f"Give up on the {p['mind']['blocked'][detail]}", learns=[fact])
                note(who, "waited and turned back" if any(e["open"] for e in v["exits"])
                     else "waited with no way out", link=p["mind"]["blocked"][detail],
                     needs=dict(world.edges[detail]["needs"]))
                share()
                continue
            else:
                if p["idle"] is None:
                    p["idle"] = now
                    if what == "wait":
                        say(who, "waiting", "Wait in the " + p["place"])
                p["wake"] = detail
            return
        raise ValueError(f"{who} cannot settle on an action")

    def share():
        """Walkers who tell others pass on dead ends to anyone standing with them."""
        for a, p in people.items():
            if not p["brain"].get("tells") or p["going"] or p["status"] == "left":
                continue
            for b, q in people.items():
                if a == b or q["going"] or q["place"] != p["place"] or q["status"] != "walking":
                    continue
                for link, label in p["mind"]["blocked"].items():
                    fact = f"no way through: {label}"
                    if fact in p["knows"] and fact not in q["knows"]:
                        q["knows"].add(fact)
                        q["mind"]["blocked"][link] = label
                        q["mind"]["waiting"] = None
                        q["wake"] = now
                        say(a, "told", f"Tell {b} about the {label}", tells=b, fact=fact)

    for who in people:
        look(who, ("started", "Set off for the " + people[who]["mind"]["goal"]))
        people[who]["mind"]["visited"][people[who]["place"]] += 1
    shift(dict(states))
    shock = round(case["at"] * 10) if "at" in case else NEVER
    # Someone who gave up may get another chance, so the world keeps going for them.
    while now < end and any(p["status"] in ("walking", "gave up") for p in people.values()):
        for who, p in people.items():
            if p["wake"] <= now and p["status"] == "walking":
                if p["going"]:
                    link, to, began, seen = p["going"]
                    e, here = world.edges[link], p["place"]
                    p.update(place=to, going=None)
                    took = f" ({(now - began) / 10:.0f} s)" if now - began >= 20 else ""
                    v = look(who, ("walked", f"Take the {e['name']} to the {to}{took}"),
                         at=here, move=to, requires=seen)
                    p["broken"] = set(v["broken"])
                    p["mind"]["visited"][to] += 1
                    if p["mind"]["visited"][to] == 3:
                        note(who, "came back a third time, may be lost")
                    share()
                act(who)
        # Someone boxed in by a system, whatever they plan to do about it.
        for who, p in people.items():
            if p["status"] in ("walking", "gave up") and not p["going"]:
                closed = not any(e["open"] for e in world.view(p["place"], states, full())["exits"])
                if not closed:
                    p["shut"] = None
                elif p["shut"] is None:
                    p["shut"] = now
        times = [p["wake"] for p in people.values() if p["status"] == "walking"] + [end]
        times += [now + left[k] for k in left if world.running(k, states)] + [shock]
        after = max(now, min(times))
        for k in left:
            if world.running(k, states):
                left[k] -= after - now
        now = after
        if now >= end:
            break
        for k in [k for k in world.systems if left.get(k, 1) <= 0]:
            if left.get(k, 1) <= 0 and world.running(k, states):   # an earlier shift may have reset it
                left.pop(k)
                shift(world.next_state(k, states))
        if now >= shock:
            shock = NEVER
            trip.append(dict(t=now / 10, what="what_if", text=case["name"]))
            if "leaves" in case and people[case["leaves"]]["status"] != "left":
                people[case["leaves"]].update(status="left", wake=NEVER, going=None)
                trip.append(dict(t=now / 10, who=case["leaves"], what="left"))
            shift(world.settle({**states, **case.get("set", {})}))
    result = {}
    for who, p in people.items():
        if p["idle"] is not None:
            p["waited"] += now - p["idle"]
        if p["status"] == "walking":
            p["status"] = "ran out of time"
        shut = (now - p["shut"]) / 10 if p["shut"] is not None else 0
        if p["status"] in ("gave up", "ran out of time") and shut:
            note(who, "no open exit at the end", systems={k: states[k] for e in world.edges
                 if e["at"] == p["place"] for k in e["needs"]})
        result[who] = dict(status=p["status"], place=p["place"], waited_s=p["waited"] / 10)
    return dict(source="simulated, not recorded in game", seconds=now / 10, people=result, notes=notes,
                trip=trip, scene=dict(cast=cast, events=events))


# ---- Many runs ----

def sweep(world, jobs, brains, delays=range(0, 100, 5), limit_s=600):
    """Every brain, what-if and starting moment. Each distinct problem is listed once."""
    rows, found, checked = [], {}, 0
    for case in [None, *world.data.get("whatifs", [])]:
        for kind in brains:
            for job in jobs:
                tally = Counter()
                for d in delays:
                    crew = [dict(job, brain=kind)]
                    if (case or {}).get("leaves") not in (None, job["who"]):
                        crew += [j for j in jobs if j["who"] == case["leaves"]]
                    if case and any(a["who"] == job["who"] for a in case.get("adds", [])):
                        continue
                    r = walk(world, crew, brains, case, seed=d, delay_s=d, limit_s=limit_s)
                    simulate({"time": 0, "cast": {}}, r["scene"])      # independent check
                    checked += 1
                    tally[r["people"][job["who"]]["status"]] += 1
                    for n in r["notes"]:
                        detail = n.get("control") or n.get("link") or ", ".join(n.get("blocked", []))
                        key = n["problem"], n["place"], detail
                        f = found.setdefault(key, dict(problem=n["problem"], place=n["place"], about=detail,
                                                       runs=set(), brains=set(), cases=set(), example=None))
                        f["runs"].add(checked)
                        f["brains"].add(kind if n["who"] == job["who"] else "companion")
                        f["cases"].add(case["name"] if case else "normal day")
                        f["example"] = f["example"] or dict(job=job["who"], brain=kind, delay_s=d,
                                                            whatif=case and case["name"])
                if tally:
                    rows.append(dict(whatif=case["name"] if case else "normal day", brain=kind,
                                     who=job["who"], runs=sum(tally.values()), **tally))
    issues = [dict(f, runs=len(f["runs"]), brains=sorted(f["brains"]), cases=sorted(f["cases"]))
              for f in found.values()]
    return dict(checked=checked, rows=rows, issues=sorted(issues, key=lambda f: -f["runs"]))


def packet(world, result, pov, kind, current):
    """Package a run for workshop.py prompt, draft, preview and commit."""
    from workshop import brief
    scene = result["scene"]
    before, _ = simulate(current["state"], dict(cast=scene["cast"], events=[]), setup=True)
    offset = current["state"]["time"]
    scene = dict(scene, events=[dict(e, time=e["time"] + offset) for e in scene["events"]])
    simulate(current["state"], scene)
    require(pov in scene["cast"], "Unknown viewpoint")
    been = {scene["cast"][pov]["at"]} | {e["move"] for e in scene["events"] if e["actor"] == pov and "move" in e}
    setting = {p: world.places[p]["look"] for p in sorted(been) if "look" in world.places[p]}
    out = brief(scene, before["cast"][pov], pov, kind, setting)
    return dict(out, scene=scene, forecasts=[], unselected=[], revision=current["revision"],
                baseline=hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest())


def load(folder, changes=()):
    folder = Path(folder)
    data, brains, jobs = (json.loads((folder / f"{n}.json").read_text(encoding="utf8"))
                          for n in ("world", "brains", "jobs"))
    options = {c["name"]: c for c in data.get("changes", [])}
    for label in options if list(changes) == ["all"] else changes:
        require(label in options, f"Unknown change {label}. Try: {', '.join(options)}")
        data = amend(data, options[label])
    return World(data), brains, jobs


def pick(items, label, key="name"):
    found = [x for x in items if x[key] == label]
    require(found, f"Unknown {label}. Try: {', '.join(x[key] for x in items)}")
    return found[0]


def shocks(world):
    """A normal day, then each distinct system failure. The check tries every moment itself."""
    cases = [None]
    for c in world.data.get("whatifs", []):
        if "set" in c and all(c["set"] != (x or {}).get("set") for x in cases):
            cases.append(c)
    return cases


def audit_report(world):
    out = ["## Can everyone get home?", ""]
    for case in shocks(world):
        r = audit(world, case)
        out.append(f"**{case['name'] if case else 'normal day'}**: {r['situations']} situations, "
                   f"{len(r['traps'])} places to get stuck")
        out += [f"- {t['place']}, {t['ending']}: {'; '.join(t['steps'])}" for t in r["traps"]]
        out += [f"- nobody can reach the {p}" for p in r["unreachable"]] + [""]
    return "\n".join(out)


def sweep_report(r, limit=12):
    out = ["## Walks", "", f"{r['checked']} trips, each one checked by engine.py", "",
           "| What if | Brain | Arrived | Gave up or ran out of time |", "|---|---|---|---|"]
    rows = {}
    for x in r["rows"]:
        t = rows.setdefault((x["whatif"], x["brain"]), Counter())
        t.update({k: v for k, v in x.items() if isinstance(v, int)})
    out += [f"| {w} | {b} | {t['arrived']} of {t['runs']} | {t['gave up'] + t['ran out of time']} |"
            for (w, b), t in rows.items()]
    out += ["", "Problems, most common first:", ""]
    for f in r["issues"][:limit]:
        about = f" ({f['about']})" if f["about"] else ""
        out.append(f"- **{f['place']}: {f['problem']}**{about}. {f['runs']} trips, {', '.join(f['brains'])}")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["check", "audit", "walk", "sweep", "packet"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--change", action="append", default=[], help="apply a named fix, or all")
    parser.add_argument("--whatif")
    parser.add_argument("--who", action="append", help="default is everyone in jobs.json")
    parser.add_argument("--brain", help="give every chosen walker this brain")
    parser.add_argument("--delay", type=float, default=0)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--limit", type=float, default=600)
    parser.add_argument("--kind", default="exploration")
    parser.add_argument("--db", default=":memory:")
    parser.add_argument("--json", action="store_true")
    a = parser.parse_args()
    try:
        world, brains, jobs = load(a.folder, a.change)
        if a.mode == "check":
            print(f"{world.name}: {len(world.places)} places, {len(world.edges)} one-way routes, "
                  f"{len(world.systems)} systems, {len(world.controls)} controls. No errors.")
            if world.idle():
                print("These systems change nothing else: " + ", ".join(world.idle()))
            return
        if a.mode == "audit":
            print(json.dumps({c["name"] if c else "normal day": audit(world, c) for c in shocks(world)}, indent=1)
                  if a.json else audit_report(world))
            return
        if a.mode == "sweep":
            data = sweep(world, jobs, brains, limit_s=a.limit)
            print(json.dumps(data, indent=1) if a.json else sweep_report(data))
            return
        require(a.brain is None or a.brain in brains, f"Unknown brain. Try: {', '.join(brains)}")
        crew = [pick(jobs, w, "who") for w in a.who] if a.who else jobs
        crew = [dict(j, brain=a.brain or j["brain"]) for j in crew]
        case = pick(world.data.get("whatifs", []), a.whatif) if a.whatif else None
        result = walk(world, crew, brains, case, seed=a.seed, delay_s=a.delay, limit_s=a.limit)
        if a.mode == "walk":
            simulate({"time": 0, "cast": {}}, result["scene"])
            print(json.dumps(result, indent=1, ensure_ascii=False))
        else:
            current = story(sqlite3.connect(a.db), "show")
            print(json.dumps(packet(world, result, crew[0]["who"], a.kind, current),
                             indent=2, ensure_ascii=False))
    except (ValueError, KeyError, OSError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
