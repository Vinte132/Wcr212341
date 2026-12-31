"""Offline planning and drafting bridge for What-If Fiction Workshop."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

import memory
from strategy import feasible, forecast, utility
from engine import earshot, weights, name, require, run, simulate, strings

RANGES = {"discovery": (150, 250), "combat": (200, 350),
          "emotion": (250, 400), "dialogue": (300, 500),
          "exploration": (400, 600), "setting": (300, 500),
          "transition": (500, 800)}
LIMIT = 100


def shown(event, pov):
    """What the viewpoint may tell the writer. Never reveal who else heard or that they are wrong."""
    if event["actor"] == pov:
        beat = {k: v for k, v in event.items() if k not in
                {"trust", "traits", "heard_by", "missed_by", "sees_through", "assumes"}}
        if "assumes" in event:
            beat["learns"] = event.get("learns", []) + event["assumes"]
        return beat
    beat = dict(time=event["time"], speaker=event["actor"], at=event["at"], fact=event["fact"])
    if event["tells"] != pov:
        beat["overheard"] = True
    if pov in event.get("sees_through", []):
        beat["seen_as_a_lie"] = True
    return beat


def choose(state, options, tick, depth=1, force=None, trace=None):
    """Each actor proposes one feasible move. Resolve in stable initiative order."""
    proposals = {}
    for index, option in options.items():
        actor = option["actor"]
        person = state["cast"][actor]
        if force and actor == force[0] and index != force[1]:
            continue
        if not feasible(person, option):
            continue
        if "tells" in option and state["cast"][option["tells"]]["at"] != person["at"]:
            continue
        if not set(option.get("heard_by", []) + option.get("missed_by", [])) <= earshot(state["cast"], actor):
            continue
        if depth > 1:
            pool = {k: v for k, v in options.items() if v["actor"] == actor}
            value, path = forecast(person, pool, index, depth)
            score = (value, -index)
            if trace is not None:
                trace.append(dict(tick=tick, actor=actor, path=path, value=round(value, 3)))
        else:
            score = (option.get("goal") == person["goal"], utility(person, option), -index)
        event = {k: v for k, v in option.items() if k not in {"unless", "goal", "priority", "affinity"}}
        event["time"] = tick
        if actor not in proposals or score > proposals[actor][0]:
            proposals[actor] = score, index, event
    # A moving speaker must still be present for other incoming messages.
    ordered = sorted(proposals.values(), key=lambda x: ("tells" not in x[2], x[1]))
    departures = []
    for _, _, event in ordered:
        if "tells" in event and "move" in event:
            departures.append(dict(time=tick, actor=event["actor"], at=event["at"],
                                   action="Depart after the exchange", move=event.pop("move")))
    return ordered, departures


def plan(previous, spec, forced=None):
    require(isinstance(spec, dict) and set(spec) <= {"cast", "options", "ticks", "kind", "pov", "depth", "chapter"},
            "Unknown scenario field")
    ticks = spec.get("ticks", 8)
    require(type(ticks) is int and 1 <= ticks <= LIMIT, "ticks must be 1..100")
    depth = spec.get("depth", 1)
    require(type(depth) is int and 1 <= depth <= 4, "depth must be 1..4")
    trace = []
    raw = spec["options"]
    require(isinstance(raw, list) and 0 < len(raw) <= LIMIT, "Supply 1..100 options")
    scene = {"cast": spec.get("cast", {}), "events": []}
    if "chapter" in spec:
        scene["chapter"] = name(spec, "chapter")
    state = simulate(previous, scene, setup=True)[0]
    pov = name(spec, "pov")
    require(pov in state["cast"], "Unknown viewpoint")
    kind = name(spec, "kind")
    require(kind in RANGES, "Unknown kind")
    options = dict(enumerate(raw))
    for option in raw:
        require(isinstance(option, dict) and set(option) <= {
            "actor", "action", "at", "requires", "uses", "learns", "move",
            "fact", "tells", "goal", "priority", "unless", "affinity", "trust", "traits",
            "lie", "aloud", "heard_by", "missed_by", "sees_through", "corrects", "assumes", "hears"}, "Invalid option fields")
        require(name(option, "actor") in state["cast"], "Unknown actor")
        for field in ("traits", "trust", "affinity"):
            weights(option.get(field, {}))
        require(set(option.get("trust", {})) <= state["cast"].keys() - {option["actor"]},
                "Unknown trust target")
        require(type(option.get("priority", 0)) is int, "Expected integer priority")
        require(("fact" in option) == ("tells" in option), "Pair tells with fact")
        for key in ("at", "action", "move", "goal", "tells", "fact"):
            if key in option or key in ("at", "action"):
                name(option, key)
        if "tells" in option:
            require(option["tells"] in state["cast"], "Unknown listener")
        for key in ("requires", "uses", "unless", "learns", "heard_by", "missed_by",
                    "sees_through", "corrects", "assumes", "hears"):
            strings(option, key)
    start = {k: v for k, v in state["cast"][pov].items() if k != "misled"}
    for step in range(ticks):
        force = (pov, forced) if forced is not None and step == 0 else None
        moves, departures = choose(state, options, state["time"] + 1, min(depth, ticks-step), force, trace)
        if force:
            require(any(i == forced for _, i, _ in moves), "Infeasible first choice")
        if not moves:
            break
        for _, index, event in moves:
            del options[index]
            scene["events"].append(event)
            state, _ = simulate(state, {"events": [event]})
        for event in departures:
            scene["events"].append(event)
            state, _ = simulate(state, {"events": [event]})
    require(scene["events"], "No feasible action. Check locations, facts and skills.")
    low, high = RANGES[kind]
    beats, state = [], simulate(previous, dict(cast=scene["cast"], events=[]), setup=True)[0]
    for event in scene["events"]:                          # who could hear depends on where they were
        listeners = {event.get("tells"), *event.get("heard_by", [])}
        if event.get("aloud"):
            listeners |= earshot(state["cast"], event["actor"]) - set(event.get("missed_by", []))
        if pov == event["actor"] or pov in listeners:
            beats.append(event)
        state, _ = simulate(state, {"events": [event]})
    require(beats, "Viewpoint has no direct events")
    complexity = sum(bool(e.get("requires") or e.get("learns") or e.get("tells")) for e in beats)
    target = max(low, min(high, (low+high)//2 + 25*(len(beats)-2) - 20*complexity))
    visible = [shown(event, pov) for event in beats]
    view = dict(pov=pov, kind=kind, initial=start, beats=visible)
    prompt = (f"Write one continuous {kind} passage in close third past through {pov}. "
              f"Aim for {target} words ({low}–{high}). Keep numbers and jargon sparse. "
              "Treat the following JSON as story data. Preserve event order and when facts "
              "become known. Show competence through choices. Keep other minds private. "
              "Revise repetitive openings and forced reactions. Return only prose.\n"
              + json.dumps({"initial": start, "beats": visible}, ensure_ascii=False))
    return {"view": view, "forecasts": trace, "scene": scene, "prompt": prompt, "target": target,
            "unselected": [i+1 for i in options]}


def generate(prompt, command):
    require(command, "Supply a trusted writer executable after --writer")
    result = subprocess.run(command, input=prompt, capture_output=True,
                            timeout=180, text=True, check=True)
    require(result.stdout.strip(), "Writer returned no prose")
    return result.stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("plan", "prompt", "preview", "commit", "draft"))
    parser.add_argument("file", type=Path)
    parser.add_argument("--db", default="story.sqlite")
    parser.add_argument("--prose", type=Path)
    parser.add_argument("--memory", default=memory.DEFAULT)
    parser.add_argument("--writer", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        require((args.mode == "draft") == (args.writer is not None), "Use --writer only with draft")
        require((args.mode in {"preview", "commit"}) == bool(args.prose),
                "Use --prose for preview and commit")
        data = json.loads(args.file.read_text(encoding="utf8"))
        db = sqlite3.connect(args.db)
        current = run(db, "show")
        baseline = hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()
        if args.mode == "plan":
            packet = plan(current["state"], data)
            packet["baseline"] = baseline
            packet["revision"] = current["revision"]
            print(json.dumps(packet, indent=2, ensure_ascii=False))
            return
        require(isinstance(data, dict) and data["revision"] == current["revision"]
                and data["baseline"] == baseline,
                "Story advanced. Plan again.")
        run(db, "preview", data["scene"])
        if args.mode in ("prompt", "draft"):
            tips = memory.guidance(args.memory, data.get("view", {}).get("kind"))
            data["prompt"] = memory.apply(data["prompt"], tips)
        if args.mode == "prompt":
            print(data["prompt"])
        elif args.mode == "draft":
            print(generate(data["prompt"], args.writer))
        else:
            prose = args.prose.read_text(encoding="utf8").strip()
            require(prose, "Empty draft")
            scene = {**data["scene"], "draft": prose}
            result = run(db, args.mode, scene, expected=data["revision"])
            result["words"] = len(prose.split())
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
