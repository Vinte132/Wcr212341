"""Private, assistant-written serials. No writer executable or network required."""
import argparse
import json
from pathlib import Path

from engine import mistaken, name, require, review, simulate, strings
from pipeline import check, digest, manuscript, prepare, read, save

FORMAT = "serial-1"


def restore(record):
    require(record["format"] == FORMAT, "Unknown serial format")
    body = record["body"]
    require(record["checksum"] == digest(body), "Changed continuity file")
    name(body, "series")
    state = {"time": 0, "cast": {}}
    history = {}
    revision = 0
    for chapter in body["chapters"]:
        title = name(chapter, "title")
        require(title not in history and chapter["scenes"], "Invalid saved chapter")
        passages = []
        for scene in chapter["scenes"]:
            require(scene["chapter"] == title, "Wrong chapter label")
            state, _ = simulate(state, scene)
            passages.append(name(scene, "draft"))
            revision += 1
        history[title] = "\n\n".join(passages)
    require(state == body["state"], "History and state disagree")
    return {"state": state, "revision": revision}, history


def ledger(chapters):
    """Follow each open thread: where it began and when a scene last touched it.

    A thread stays open until a scene settles it. Leaving it off a list never closes it.
    Files saved before scenes could settle threads keep every thread they mention.
    """
    threads = {}
    for number, chapter in enumerate(chapters, 1):
        for label in chapter["threads"]:
            threads.setdefault(label, dict(opened=number, touched=number))
        for label in chapter.get("touched", []):
            threads[label]["touched"] = number
        for label in chapter.get("settled", []):
            del threads[label]
    return threads


def overdue(threads, chapter, limit):
    return [dict(thread=k, last_chapter=v["touched"], ignored=chapter - v["touched"])
            for k, v in threads.items() if chapter - v["touched"] >= limit]


def follow(book, chapters):
    """Check this chapter's thread notes against what is already open."""
    limit = book.get("remind_after", 2)
    require(type(limit) is int and limit > 0, "remind_after is a whole number of chapters")
    carried = ledger(chapters)
    opened = [t for t in dict.fromkeys(strings(book, "threads")) if t not in carried]
    known = set(carried) | set(opened)
    touched, settled, scenes = [], [], []
    for number, step in enumerate(book["scenes"], 1):
        require(isinstance(step, dict), f"Invalid scene {number}")
        for label in strings(step, "threads") + strings(step, "settles"):
            require(label in known, f"Scene {number}: no open thread called {label}")
            require(label not in settled, f"Scene {number}: {label} was already settled")
        settled += dict.fromkeys(strings(step, "settles"))
        touched += [t for t in strings(step, "threads") + strings(step, "settles") if t not in touched]
        scenes.append({k: v for k, v in step.items() if k not in {"threads", "settles"}})
    here = dict(threads=[*carried, *opened], touched=touched, settled=settled)
    return scenes, here, overdue(ledger([*chapters, here]), len(chapters) + 1, limit)


def wrap(body):
    return dict(format=FORMAT, body=body, checksum=digest(body))


def begin(book, folder, previous=None):
    series = name(book, "series")
    base = previous if previous is not None else wrap(dict(
        series=series, state={"time": 0, "cast": {}}, chapters=[]))
    current, history = restore(base)
    require(base["body"]["series"] == series, "Wrong series or timeline")
    title = name(book, "title")
    require(title not in history, "Use a new chapter title or resume its parent")
    require(isinstance(book["scenes"], list), "Supply 1..24 scenes")
    scenes, threads, late = follow(book, base["body"]["chapters"])
    plan = prepare(current, {"title": title, "scenes": scenes}, 2)
    folder.mkdir(parents=True, exist_ok=False)
    session = dict(base=base, title=title, steps=plan, threads=threads, overdue=late)
    save(folder / "session.json", dict(session=session, checksum=digest(session)))
    return [dict(number=i, route=step["choice"], target=step["packet"]["target"],
                 view=step["packet"]["view"], required=step["keep"])
            for i, step in enumerate(plan, 1)]


def assemble(folder, finish=False):
    envelope = read(folder / "session.json")
    session = envelope["session"]
    require(envelope["checksum"] == digest(session), "Plan changed. Prepare a new session.")
    base, title = session["base"], session["title"]
    current, history = restore(base)
    state = current["state"]
    scenes, texts, checks, notes = [], [], [], []
    for i, step in enumerate(session["steps"], 1):
        text = (folder / f"{i:02}.txt").read_text(encoding="utf8").strip()
        packet = step["packet"]
        result = check(text, packet, history, step, texts)
        checks.append(result)
        scene = dict(packet["scene"], draft=text)
        found = []
        state, _ = simulate(state, scene, notes=found)
        notes += [f"scene {i}: {n}" for n in found]
        require(state == step["outcome"], "Replay failed")
        scenes.append(scene)
        texts.append(text)
    combined = "\n\n".join(texts)
    report = dict(scenes=checks, warnings=review(combined), words=len(combined.split()),
                  continuity=notes, mistaken=mistaken(state), valid=all(c["valid"] for c in checks))
    # Sessions planned by an older version hold a plain list.
    threads = session["threads"] if isinstance(session["threads"], dict) else dict(threads=session["threads"])
    here = dict(title=title, scenes=scenes, **threads)
    report.update(open_threads=list(ledger([*base["body"]["chapters"], here])),
                  overdue=session.get("overdue", []))
    if finish:
        require(report["valid"], "Check the scene guards before finishing")
        chapters = base["body"]["chapters"] + [here]
        record = wrap(dict(series=base["body"]["series"], chapters=chapters, state=state))
        restore(record)
        output = folder / "finished"
        output.mkdir(exist_ok=False)
        save(output / "continuity.json", record)
        (output / "chapter.md").write_text(manuscript(title, scenes), encoding="utf8")
        report["chapter"] = len(chapters)
    return report


def resume(record):
    current, history = restore(record)
    last = record["body"]["chapters"][-1]
    return dict(series=record["body"]["series"], titles=list(history), state=current["state"],
                threads=list(ledger(record["body"]["chapters"])), mistaken=mistaken(current["state"]),
                ending=last["scenes"][-1]["draft"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    start = commands.add_parser("plan")
    start.add_argument("book", type=Path)
    start.add_argument("folder", type=Path)
    start.add_argument("--previous", type=Path)
    commands.add_parser("resume").add_argument("record", type=Path)
    for mode in ("check", "finish"):
        commands.add_parser(mode).add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "plan":
            result = begin(read(args.book), args.folder, read(args.previous) if args.previous else None)
        elif args.mode == "resume":
            result = resume(read(args.record))
        else:
            result = assemble(args.folder, args.mode == "finish")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
