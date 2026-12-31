"""Private, assistant-written serials. No writer executable or network required."""
import argparse
import json
from pathlib import Path
import sys

from engine import name, require, review, simulate, strings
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
    """Follow each plot thread from the chapter that opened it.

    A thread stays open while every chapter lists it. Resolved closes it. One that
    simply stops being listed is dropped, and stays reported until it is picked up
    again or resolved.
    """
    tracked = {}
    for number, chapter in enumerate(chapters, 1):
        listed, resolved = strings(chapter, "threads"), strings(chapter, "resolved")
        require(not set(listed) & set(resolved), "A thread cannot be both open and resolved")
        unknown = [t for t in resolved if tracked.get(t, {}).get("status") not in ("open", "dropped")]
        require(not unknown, f"Resolved a thread that was never open: {unknown}")
        for thread in listed:
            entry = tracked.setdefault(thread, dict(opened=number))
            if entry.get("status") == "resolved":
                entry["opened"] = number
            entry.update(status="open", last=number)
        for thread in resolved:
            tracked[thread].update(status="resolved", last=number)
        for thread, entry in tracked.items():
            if entry["status"] == "open" and thread not in listed:
                entry["status"] = "dropped"
    return tracked


def dropped(chapters):
    return [f"{thread} (opened in chapter {t['opened']}, last listed in chapter {t['last']})"
            for thread, t in ledger(chapters).items() if t["status"] == "dropped"]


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
    threads, resolved = strings(book, "threads"), strings(book, "resolved")
    ledger(base["body"]["chapters"] + [dict(threads=threads, resolved=resolved)])
    plan = prepare(current, {"title": title, "scenes": book["scenes"]}, 2)
    folder.mkdir(parents=True, exist_ok=False)
    session = dict(base=base, title=title, steps=plan, threads=threads, resolved=resolved)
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
    scenes, texts, checks = [], [], []
    for i, step in enumerate(session["steps"], 1):
        text = (folder / f"{i:02}.txt").read_text(encoding="utf8").strip()
        packet = step["packet"]
        result = check(text, packet, history, step, texts)
        checks.append(result)
        scene = dict(packet["scene"], draft=text)
        state, _ = simulate(state, scene)
        require(state == step["outcome"], "Replay failed")
        scenes.append(scene)
        texts.append(text)
    combined = "\n\n".join(texts)
    report = dict(scenes=checks, warnings=review(combined), words=len(combined.split()),
                  valid=all(c["valid"] for c in checks))
    chapter = dict(title=title, scenes=scenes, threads=session["threads"],
                   resolved=session.get("resolved", []))
    chapters = base["body"]["chapters"] + [chapter]
    report["dropped_threads"] = dropped(chapters)
    if finish:
        require(report["valid"], "Check the scene guards before finishing")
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
                threads=last["threads"], dropped_threads=dropped(record["body"]["chapters"]),
                ledger=ledger(record["body"]["chapters"]), ending=last["scenes"][-1]["draft"])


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
            session = read(args.folder / "session.json")["session"]
            for thread in dropped(session["base"]["body"]["chapters"] + [session]):
                print("Dropped thread: " + thread, file=sys.stderr)
        elif args.mode == "resume":
            result = resume(read(args.record))
        else:
            result = assemble(args.folder, args.mode == "finish")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
