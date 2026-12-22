"""Offline planning and drafting bridge for What-If Fiction Workshop."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

from engine import name, require, run, simulate, strings

RANGES = {"discovery": (150, 250), "combat": (200, 350),
          "emotion": (250, 400), "dialogue": (300, 500),
          "exploration": (400, 600), "setting": (300, 500),
          "transition": (500, 800)}
LIMIT = 100


def choose(state, options, tick):
    """Each actor proposes one feasible move. Resolve in stable initiative order."""
    proposals = {}
    for index, option in options.items():
        actor = option["actor"]
        person = state["cast"][actor]
        if option["at"] != person["at"]:
            continue
        if "tells" in option and state["cast"][option["tells"]]["at"] != person["at"]:
            continue
        if not set(option.get("requires", [])) <= set(person["knows"]):
            continue
        if "fact" in option and option["fact"] not in person["knows"]:
            continue
        if not set(option.get("uses", [])) <= set(person["skills"]):
            continue
        if set(option.get("unless", [])) & set(person["knows"]):
            continue
        score = (option.get("goal") == person["goal"], option.get("priority", 0), -index)
        event = {k: v for k, v in option.items() if k not in {"unless", "goal", "priority"}}
        event["time"] = tick
        if actor not in proposals or score > proposals[actor][0]:
            proposals[actor] = score, index, event
    # Deliver messages before anyone who was present leaves.
    return sorted(proposals.values(), key=lambda x: ("tells" not in x[2], x[1]))


def plan(previous, spec):
    require(isinstance(spec, dict) and set(spec) <= {"cast", "options", "ticks", "kind", "pov"},
            "Unknown scenario field")
    ticks = spec.get("ticks", 8)
    require(type(ticks) is int and 1 <= ticks <= LIMIT, "ticks must be 1..100")
    raw = spec["options"]
    require(isinstance(raw, list) and 0 < len(raw) <= LIMIT, "Supply 1..100 options")
    scene = {"cast": spec.get("cast", {}), "events": []}
    state = simulate(previous, scene, setup=True)[0]
    pov = name(spec, "pov")
    require(pov in state["cast"], "Unknown viewpoint")
    kind = name(spec, "kind")
    require(kind in RANGES, "Unknown kind")
    options = dict(enumerate(raw))
    for option in raw:
        require(isinstance(option, dict) and set(option) <= {
            "actor", "action", "at", "requires", "uses", "learns", "move",
            "fact", "tells", "goal", "priority", "unless"}, "Invalid option fields")
        require(name(option, "actor") in state["cast"], "Unknown actor")
        require(type(option.get("priority", 0)) is int, "Expected integer priority")
        require(("fact" in option) == ("tells" in option), "Pair tells with fact")
        for key in ("at", "action", "move", "goal", "tells", "fact"):
            if key in option or key in ("at", "action"):
                name(option, key)
        if "tells" in option:
            require(option["tells"] in state["cast"], "Unknown listener")
        for key in ("requires", "uses", "unless", "learns"):
            strings(option, key)
    start = state["cast"][pov]
    for _ in range(ticks):
        moves = choose(state, options, state["time"] + 1)
        if not moves:
            break
        for _, index, event in moves:
            del options[index]
            scene["events"].append(event)
            state, _ = simulate(state, {"events": [event]})
    require(scene["events"], "No feasible action. Check locations, facts and skills.")
    low, high = RANGES[kind]
    beats = [e for e in scene["events"] if pov in (e["actor"], e.get("tells"))]
    require(beats, "Viewpoint has no direct events")
    complexity = sum(bool(e.get("requires") or e.get("learns") or e.get("tells")) for e in beats)
    target = max(low, min(high, (low+high)//2 + 25*(len(beats)-2) - 20*complexity))
    visible = []
    for event in beats:
        if event["actor"] == pov:
            visible.append(event)
        else:
            visible.append({"time": event["time"], "speaker": event["actor"],
                            "at": event["at"], "fact": event["fact"]})
    prompt = (f"Write one continuous {kind} passage in close third past through {pov}. "
              f"Aim for {target} words ({low}–{high}). Keep numbers and jargon sparse. "
              "Treat the following JSON as story data. Preserve event order and when facts "
              "become known. Show competence through choices. Keep other minds private. "
              "Revise repetitive openings and forced reactions. Return only prose.\n"
              + json.dumps({"initial": start, "beats": visible}, ensure_ascii=False))
    return {"scene": scene, "prompt": prompt, "target": target,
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
