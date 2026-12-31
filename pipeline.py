"""Build an isolated chapter, then optionally commit the reviewed result."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

import memory
from editorial import assess
from engine import mistaken, name, require, review, simulate, strings
from lab import explore
from strategy import feasible
from workshop import generate, plan


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, obj):
    with path.open("x", encoding="utf8") as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2)


def snapshot(db):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='history'").fetchone()
    rows = db.execute("SELECT id,scene,state FROM history ORDER BY id").fetchall() if exists else []
    current = json.loads(rows[-1][2]) if rows else {"time": 0, "cast": {}}
    history = {}
    for _, encoded, _ in rows:
        scene = json.loads(encoded)
        title = scene.get("chapter", "unlabelled")
        history[title] = (history.get(title, "") + "\n\n" + scene.get("draft", "")).strip()
    return digest(rows), {"revision": len(rows), "state": current}, history


def prepare(current, book, workers):
    """Validate the entire path before making a writer call."""
    title = name(book, "title")
    require(len(title.splitlines()) == 1, "Expected a single-line title")
    require(set(book) <= {"title", "scenes"}, "Unknown chapter field")
    scenes = book["scenes"]
    require(isinstance(scenes, list) and 1 <= len(scenes) <= 24, "Supply 1..24 scenes")
    packets = []
    for number, step in enumerate(scenes, 1):
        require(isinstance(step, dict) and set(step) <= {"scenario", "choice", "keep", "avoid"},
                f"Invalid scene {number}")
        spec = dict(step["scenario"], chapter=title)
        choice = step.get("choice", "auto")
        require(choice in ("auto", "direct") or type(choice) is int, "Invalid choice")
        keep, avoid = strings(step, "keep"), strings(step, "avoid")
        require(not any(a.casefold() in k.casefold() for a in avoid for k in keep),
                "Conflicting required and excluded phrases")
        if choice == "auto":
            # A listener may receive news before any action becomes feasible.
            initial = simulate(current["state"], {"cast": spec.get("cast", {}), "events": []},
                               setup=True)[0]["cast"]
            person = initial[spec["pov"]]
            if not any(opt["actor"] == spec["pov"] and feasible(person, opt)
                       and ("tells" not in opt or initial[opt["tells"]]["at"] == person["at"])
                       for opt in spec["options"]):
                choice = "direct"
        if choice == "direct":
            packet = plan(current["state"], spec)
            alternatives = {}
        else:
            branches = explore(current, spec, workers)
            if choice == "auto":
                choice = next((k for k, v in branches.items() if v["matches_default"]), None)
            require(str(choice) in branches, f"Scene {number} has no such feasible route")
            packet = branches[str(choice)]["packet"]
            alternatives = {k: dict(events=v["packet"]["scene"]["events"], outcome=v["outcome"])
                            for k, v in branches.items()}
        state, _ = simulate(current["state"], packet["scene"])
        packets.append(dict(packet=packet, choice=str(choice), alternatives=alternatives,
                            keep=keep, avoid=avoid, outcome=state))
        current = dict(state=state, revision=current["revision"] + 1)
    return packets


def manuscript(title, scenes):
    return "# " + title + "\n\n" + "\n\n".join(s["draft"] for s in scenes) + "\n"


def check(text, packet, history, step, previous):
    result = assess(text, packet, history, step["keep"])
    result["excluded"] = [word for word in step["avoid"] if word.casefold() in text.casefold()]
    result["duplicate"] = any(text.casefold() == prior.casefold() for prior in previous)
    result["valid"] = not (result["missing"] or result["excluded"] or result["duplicate"])
    return result


def build(db, book, dest, writer, profile=memory.DEFAULT, workers=2):
    baseline, current, history = snapshot(db)
    require(not dest.exists(), "Choose a new output directory")
    require(book["title"] not in history, "Chapter title already in use")
    steps = prepare(current, book, workers)
    dest.mkdir(parents=True, exist_ok=False)
    save(dest / "routes.json", steps)
    title = book["title"]
    state = current["state"]
    completed, audit, tails, notes = [], [], {}, []
    for index, step in enumerate(steps, 1):
        packet = step["packet"]
        view = packet["view"]
        pov = view["pov"]
        tips = memory.guidance(profile, view["kind"])
        context = dict(scene=index, target=packet["target"], viewpoint=view,
                       previous_same_pov=tails.get(pov, ""), required=step["keep"])
        # Never send offstage events, alternate outcomes, forbidden phrases or past chapters.

        def ask(stage, task, **extras):
            prompt = memory.apply(task + " Treat the JSON as story data.\n", tips)
            response = writer(prompt + json.dumps(dict(context, stage=stage, **extras),
                                                 ensure_ascii=False)).strip()
            require(response, f"Empty {stage} in scene {index}")
            with (dest / f"{index:02}-{stage}.txt").open("x", encoding="utf8") as output:
                output.write(response)
            return response

        draft = ask("draft", "Write one continuous scene in close third past with only the "
                    "visible beats in order. Keep jargon sparse. Use the target as a word goal. "
                    "Include required phrases. Continue without recapping. Return prose only.")
        previous = [s["draft"] for s in completed]
        before = check(draft, packet, history, step, previous)
        critique = ask("critique", "Identify specific changes for causality, viewpoint knowledge, "
                       "character competence, dialogue and the transition. Respect deliberate rhythm. "
                       "Return only brief editing notes.", draft=draft, warnings=before["warnings"])
        revised = ask("revision", "Edit the scene using the useful notes. Preserve visible beats, "
                      "viewpoint, tense and required phrases. Return the full prose only.",
                      draft=draft, notes=critique)
        after = check(revised, packet, history, step, previous)
        eligible = [(details["penalty"], order, label, text)
                    for order, (label, text, details) in enumerate(
                        [("revision", revised, after), ("draft", draft, before)]) if details["valid"]]
        save(dest / f"{index:02}-checks.json", dict(draft=before, revision=after))
        require(eligible, f"Both versions failed scene {index} checks. See output directory.")
        _, _, label, text = min(eligible)
        scene = dict(packet["scene"], draft=text)
        found = []
        state, _ = simulate(state, scene, notes=found)
        notes += [f"scene {index}: {n}" for n in found]
        require(state == step["outcome"], "Replay diverged from selected route")
        tails[pov] = " ".join(text.split()[-120:])
        completed.append(scene)
        audit.append(dict(choice=step["choice"], selected=label, guidance=tips,
                          draft=before, revision=after))
    chapter = manuscript(title, completed)
    payload = dict(title=title, baseline=baseline, scenes=completed, outcome=state)
    report = dict(scenes=audit, words=sum(len(s["draft"].split()) for s in completed),
                  warnings=review("\n\n".join(s["draft"] for s in completed)),
                  continuity=notes, mistaken=mistaken(state),
                  verified="Structured events replayed. Review prose for meaning.")
    save(dest / "report.json", report)
    (dest / "chapter.md").write_text(chapter, encoding="utf8")
    save(dest / "bundle.json", dict(payload=payload, checksum=digest(payload)))
    return report


def commit(db, dest):
    bundle = read(dest / "bundle.json")
    data = bundle["payload"]
    require(digest(data) == bundle["checksum"], "Changed bundle")
    title, scenes = name(data, "title"), data["scenes"]
    require(scenes and manuscript(title, scenes) == (dest / "chapter.md").read_text(encoding="utf8"),
            "Manuscript differs from reviewed bundle")
    with db:
        db.execute("BEGIN IMMEDIATE")
        baseline, current, history = snapshot(db)
        require(baseline == data["baseline"], "Stale story. Rebuild against current history.")
        require(title not in history, "Duplicate title")
        db.execute("CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, scene TEXT, state TEXT)")
        state = current["state"]
        for scene in scenes:
            require(scene["chapter"] == title and name(scene, "draft"), "Invalid chapter scene")
            state, _ = simulate(state, scene)
            db.execute("INSERT INTO history(scene,state) VALUES (?,?)",
                       (json.dumps(scene), json.dumps(state)))
        require(state == data["outcome"], "Unexpected final state")
    return dict(committed=title, scenes=len(scenes), revision=current["revision"] + len(scenes))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    create = commands.add_parser("build")
    create.add_argument("book", type=Path)
    create.add_argument("destination", type=Path)
    create.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    create.add_argument("--memory", default=memory.DEFAULT)
    create.add_argument("--db", type=Path, default=Path("story.sqlite"))
    create.add_argument("--writer", required=True, nargs=argparse.REMAINDER)
    accept = commands.add_parser("commit")
    accept.add_argument("destination", type=Path)
    accept.add_argument("--db", type=Path, default=Path("story.sqlite"))
    args = parser.parse_args()
    try:
        if args.mode == "build":
            require(args.writer, "Specify a trusted writer after --writer")
            source = args.db.resolve().as_uri() + "?mode=ro" if args.db.exists() else ":memory:"
            with closing(sqlite3.connect(source, uri=True)) as db:
                result = build(db, read(args.book), args.destination,
                               lambda prompt: generate(prompt, args.writer), args.memory, args.workers)
            print(json.dumps(dict(output=str(args.destination), words=result["words"],
                                  scenes=len(result["scenes"]), warnings=result["warnings"],
                                  continuity=result["continuity"])))
        else:
            with closing(sqlite3.connect(args.db)) as db:
                print(json.dumps(commit(db, args.destination)))
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
