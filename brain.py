"""Replayable scene experiments. Only the synthetic fixture belongs in Actions."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import random
import re
import sqlite3

from editorial import assess, chapters
from engine import require, run
from workshop import plan

ROLES = ("reasoning emotion family peers psychology government civilians economy "
         "system skills combat magic diplomacy rivals ecology consequences "
         "dialogue prose naming continuity").split()
STYLE = ("Use ordinary contemporary names where appropriate. Ground a reaction in "
         "what the speaker noticed. Give each speaker a reason to talk. "
         "Read the passage aloud and check for explanations after the point lands.")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def snapshot(path):
    with closing(sqlite3.connect(path)) as db:
        return run(db, "show"), chapters(db)


def experiment(book, current, index):
    """Independent draws within authored bounds. Forecast only actor-local moves."""
    rng = random.Random(book["seed"] + index)
    scenario = book["scenario"]
    moves = []
    for move, (low, high) in zip(scenario["options"], book["ranges"], strict=True):
        moves.append(dict(move, priority=rng.randint(low, high)))
    packet = plan(current["state"], dict(scenario, options=moves))
    packet.update(revision=current["revision"], baseline=digest(current))
    packet["prompt"] += "\n" + STYLE
    return packet


def signature(packet):
    return digest(packet["scene"])


def check_text(book, history, packet):
    reviews = []
    for draft in book.get("samples", []):
        report = assess(draft, packet, history, book.get("anchors", []))
        report["phrasing"] = re.findall(
            r"\b(?:under the assumption that|couldn't help but|little did \w+ know)\b",
            draft, re.I)
        report["names"] = [word for word in book.get("watch", [])
                           if re.search(r"\b" + re.escape(word) + r"\b", draft, re.I)]
        report["speech"] = re.findall(r'["“]([^"”]+)["”]', draft)
        reviews.append(report)
    return reviews


def shard(book, current, workers, index, trials):
    require(1 <= workers <= len(ROLES) and 0 <= index < workers, "Bad worker")
    require(workers <= trials <= 1000000, "Invalid trial count")
    counts, first = Counter(), {}
    focus = book.get("focus", {})
    available = {m["action"] for m in book["scenario"]["options"]}
    require(set(focus) <= set(ROLES) and all(actions and set(actions) <= available
            for actions in focus.values()), "Unknown role or action")
    hits = Counter({role: 0 for role in focus})
    for n in range(index, trials, workers):
        packet = experiment(book, current, n)
        actions = {e["action"] for e in packet["scene"]["events"]}
        hits.update(role for role, choices in focus.items() if actions.intersection(choices))
        key = signature(packet)
        counts[key] += 1
        first.setdefault(key, n)
    return dict(input=digest([book, current]), workers=workers, index=index,
                trials=trials, hits=hits, counts=counts, first=first)


def merge(book, current, history, parts, workers, trials):
    require(1 <= workers <= len(ROLES) and workers <= trials <= 1000000, "Bad size")
    require(sorted(p["index"] for p in parts) == list(range(workers)), "Missing or duplicate shard")
    counts, first = Counter(), {}
    hits = Counter()
    for part in parts:
        i = part["index"]
        require((part["input"], part["workers"], part["trials"]) ==
                (digest([book, current]), workers, trials), "Mixed runs")
        require(part["counts"].keys() == part["first"].keys() and
                all(type(x) is int and x > 0 for x in part["counts"].values()) and
                sum(part["counts"].values()) == len(range(i, trials, workers)), "Bad counts")
        require(set(part["hits"]) == set(book.get("focus", {})) and
                all(type(v) is int and 0 <= v <= sum(part["counts"].values())
                    for v in part["hits"].values()), "Invalid role counts")
        hits.update(part["hits"])
        counts.update(part["counts"])
        for key, n in part["first"].items():
            require(n in range(i, trials, workers), "Bad sample index")
            first[key] = min(n, first.get(key, n))
    routes = []
    for key in sorted(counts, key=lambda k: (-counts[k], first[k]))[:10]:
        packet = experiment(book, current, first[key])
        require(signature(packet) == key, "Replay mismatch")
        routes.append(dict(sample=first[key], frequency=counts[key], packet=packet))
    return dict(trials=trials, distinct=len(counts), routes=routes,
                editorial=check_text(book, history, routes[0]["packet"]),
                perspectives=hits)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["run", "shard", "merge"])
    parser.add_argument("book", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--index", type=int, default=0)
    parser.add_argument("--trials", type=int, default=400)
    parser.add_argument("--db", default=":memory:")
    a = parser.parse_args()
    book = json.loads(a.book.read_text())
    current, history = snapshot(a.db)
    a.out.mkdir(parents=True, exist_ok=True)
    if a.mode == "shard":
        part = shard(book, current, a.workers, a.index, a.trials)
        (a.out / f"part-{a.index}.json").write_text(json.dumps(part))
        return
    if a.mode == "merge":
        parts = [json.loads(f.read_text()) for f in a.out.glob("part-*.json")]
    else:
        parts = [shard(book, current, a.workers, i, a.trials) for i in range(a.workers)]
    result = merge(book, current, history, parts, a.workers, a.trials)
    dest = a.out / "report"
    dest.mkdir()
    (dest / "results.json").write_text(json.dumps(result, indent=2))
    for i, route in enumerate(result["routes"], 1):
        (dest / f"route-{i}.json").write_text(json.dumps(route["packet"], indent=2))
    print(f'{a.trials} trials, {result["distinct"]} distinct timelines, {a.workers} shards')


if __name__ == "__main__":
    main()
