"""Explore parallel alternatives and compare drafts without committing any scene."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

import memory
from editorial import chapters, compare, patterns
from engine import run, require, simulate
from strategy import feasible
from workshop import plan


def explore(current, spec, workers=2):
    require(type(workers) is int and 1 <= workers <= 4, "Use 1..4 workers")
    previous = current["state"]
    normal = plan(previous, spec)
    cast = simulate(previous, {"cast": spec.get("cast", {}), "events": []}, setup=True)[0]["cast"]
    pov = spec["pov"]
    options = [i for i, opt in enumerate(spec["options"])
               if opt["actor"] == pov and feasible(cast[pov], opt)
               and ("tells" not in opt or cast[opt["tells"]]["at"] == opt["at"])]
    require(1 <= len(options) <= 12, "Provide 1..12 feasible first choices for the viewpoint")
    with ProcessPoolExecutor(max_workers=min(workers, len(options))) as pool:
        jobs = [pool.submit(plan, previous, spec, i) for i in options]
        packets = [job.result() for job in jobs]
    results = {}
    for idx, packet in zip(options, packets):
        packet.update(revision=current["revision"],
                      baseline=hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest())
        results[str(idx+1)] = {"packet": packet, "matches_default": packet["scene"] == normal["scene"],
                               "outcome": simulate(previous, packet["scene"])[0]}
    return results


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="story.sqlite")
    commands = parser.add_subparsers(dest="mode", required=True)
    branches = commands.add_parser("explore")
    branches.add_argument("scenario", type=Path)
    branches.add_argument("destination", type=Path)
    branches.add_argument("--workers", type=int, default=2)
    commands.add_parser("patterns")
    editor = commands.add_parser("compare")
    editor.add_argument("packet", type=Path)
    editor.add_argument("drafts", nargs="+", type=Path)
    editor.add_argument("--keep", action="append", default=[])
    editor.add_argument("--rounds", type=int, default=0)
    editor.add_argument("--memory", default=memory.DEFAULT)
    editor.add_argument("--writer", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        db = sqlite3.connect(args.db)
        current = run(db, "show")
        if args.mode == "explore":
            results = explore(current, read(args.scenario), args.workers)
            args.destination.mkdir(parents=True, exist_ok=False)
            for key, result in results.items():
                path = args.destination / f"option-{key}.json"
                path.write_text(json.dumps(result.pop("packet"), indent=2), encoding="utf8")
        elif args.mode == "patterns":
            results = patterns(chapters(db))
        else:
            packet = read(args.packet)
            baseline = hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()
            require(packet["revision"] == current["revision"] and packet["baseline"] == baseline,
                    "Story advanced. Plan again.")
            run(db, "preview", packet["scene"])
            if args.writer:
                tips = memory.guidance(args.memory, packet.get("view", {}).get("kind"))
                packet["prompt"] = memory.apply(packet["prompt"], tips)
            results = compare([p.read_text(encoding="utf8") for p in args.drafts],
                              packet, chapters(db), args.keep, args.writer, args.rounds)
        print(json.dumps(results, indent=2, ensure_ascii=False))
    except (ValueError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
