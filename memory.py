"""Private editorial evidence. Only fixed editorial suggestions can reach a writer."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from engine import require, review

DEFAULT = "private/editorial.sqlite"
KINDS = ("dialogue", "combat", "discovery", "emotion", "exploration", "setting", "transition")
TIPS = {
    "RF-01": "Vary repeated sentence openings where the rhythm feels accidental.",
    "RF-02": "Join choppy descriptions while preserving natural short replies.",
    "RF-08": "Cut dialogue that explains what both speakers already know.",
    "RF-11": "Recast recycled openings unless they carry an intentional motif.",
    "RF-12": "Keep exact numbers only when they affect a decision or image.",
    "RF-15": "Let movement continue through dialogue where stacked pauses slow the scene.",
    "RF-16": "Break up long exchanges of clipped lines with action or a fuller reply.",
    "RF-17": "Give witnesses individual responses grounded in their own concerns.",
    "RF-19": "Replace habitual rhetorical contrasts with a direct observation.",
    "RF-21": "Describe what the object does or how it sounds. Keep personification only when the viewpoint earns it.",
    "RF-22": "Cut the echoed fragment and state the thought once.",
    "RF-23": "Replace the vague simile with a concrete detail from the scene.",
    "RF-24": "Drop to one or two details where a list of three is only rhythm.",
    "RF-25": "Swap the stock word for the plain one the viewpoint would use.",
    "RF-26": "Cut the stock breath and let the next choice show the relief.",
    "RF-27": "Describe the thing itself without comparing it to a kind of thing.",
    "RF-28": "Rework most em dashes into connected sentences.",
    "RF-29": "Show the emotion through a choice or a specific thought.",
    "RF-30": "End on something happening rather than a curt closing line.",
    "RF-31": "Describe a returning character or place in fresh words.",
    "agency": "Let supporting characters pursue their own goals and use their expertise.",
    "competence": "Show intelligence through a consequential choice the reader can follow.",
    "voice": "Distinguish speakers through what each volunteers, asks for or withholds.",
    "flow": "Connect passages through ongoing action and avoid recapping the last beat.",
    "continuity": "Check what each character could know before acting.",
    "power": "Let established abilities solve problems promptly when they apply.",
    "humour": "Give serious exchanges room to end without a punchline.",
}


def fingerprint(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE IF NOT EXISTS editorial_evidence (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL, data TEXT NOT NULL)""")
    return db


def record(db, key, kind, source, data):
    require(kind in (*KINDS, "all"), "Unknown scene kind")
    db.execute("""INSERT INTO editorial_evidence VALUES (?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, data=excluded.data""",
               (key, kind, source, json.dumps(data, sort_keys=True)))


def vote(db, case, kind, tip, outcome):
    require(case.strip() and tip in TIPS and outcome in ("helped", "hurt"), "Invalid feedback")
    key = fingerprint("vote", case.strip(), kind, tip)
    record(db, key, kind, "vote", dict(tip=tip, outcome=outcome))
    return key


def pair(db, kind, original, revision, change=None):
    original, revision = original.strip(), revision.strip()
    require(original and revision, "Both passages must contain prose")
    key = fingerprint("pair", kind, original, revision)
    def codes(text):
        return dict(Counter(w.split()[0] for w in review(text)))
    data = dict(before=codes(original), after=codes(revision))
    if change is not None:
        data["change"] = change
    else:
        prior = db.execute("SELECT data FROM editorial_evidence WHERE id=?", (key,)).fetchone()
        if prior:
            data = json.loads(prior[0])
    record(db, key, kind, "pair", data)
    return key


def ingest(db, folder, sheet=None):
    # Delay the import so workshop, lab and experiments can use memory independently.
    from experiment import load, ratings, samples, measure
    spec = load(folder / "design.json")
    kind = spec["view"]["kind"]
    scores = ratings(folder, spec, sheet) if sheet is not None else {}
    records = []
    for key, condition, parts, revised in samples(folder, spec):
        original = "\n\n".join(parts)
        a, b = measure(original, spec), measure(revised, spec)
        if (any(m["missing"] or not m["in_range"] for m in (a, b))
                or any(abs(len(p.split()) - condition["size"]) > condition["size"]*.2
                       for p in parts)):
            continue
        delta = None
        if scores:
            first, last = (scores[key, stage] for stage in ("original", "revision"))
            delta = {k: last[k]-first[k] for k in first}
        records.append((original, revised, delta))
    identities = {pair(db, kind, *entry) for entry in records}
    return dict(eligible=len(records), excluded=len(spec["conditions"])-len(records),
                distinct=len(identities))


def summary(db, kind):
    require(kind in KINDS, "Select a scene kind")
    stats = defaultdict(Counter)
    rows = db.execute("""SELECT id, source, data FROM editorial_evidence
                         WHERE kind IN ('all', ?) ORDER BY id""", (kind,))
    pairs = 0
    for _, source, raw in rows:
        data = json.loads(raw)
        if source == "vote":
            stats[data["tip"]][data["outcome"]] += 1
            continue
        pairs += 1
        before, after = data["before"], data["after"]
        for code in set(before) | set(after):
            bucket = stats[code]
            bucket["seen"] += 1
            if code not in before:
                bucket["introduced"] += 1
            elif code in after:
                bucket["persisted"] += 1
            else:
                bucket["cleared"] += 1
                if "change" in data:
                    delta = sum(data["change"].values())
                    bucket["rated_up" if delta > 0 else "rated_down" if delta < 0 else "rated_tied"] += 1
    ranked = []
    for tip, counts in stats.items():
        if tip not in TIPS:
            continue
        balance = counts["helped"] - counts["hurt"]
        if counts["helped"] + counts["hurt"]:
            if balance < 2:
                continue
            rank = (3, balance)
        elif counts["seen"] >= 2 and not counts["rated_down"]:
            rank = (2 if counts["rated_up"] >= 2 else 1, counts["seen"])
        else:
            continue
        ranked.append((rank, tip))
    selected = [tip for _, tip in sorted(ranked, key=lambda item: (
        -item[0][0], -item[0][1], item[1]))[:3]]
    return dict(kind=kind, pairs=pairs, evidence=dict(sorted(stats.items())),
                selected=selected, guidance=[TIPS[k] for k in selected])


def guidance(path, kind):
    if not path or str(path) == "off" or not kind or not Path(path).is_file():
        return []
    with closing(connect(path)) as db:
        return summary(db, kind)["guidance"]


def apply(prompt, tips):
    if not tips:
        return prompt
    require(all(t in TIPS.values() for t in tips), "Invalid editorial suggestion")
    return ("Editorial reminders, where appropriate. Preserve event order and viewpoint.\n"
            + "\n".join("- " + t for t in tips) + "\n" + prompt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--memory", default=DEFAULT)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("tips")
    commands.add_parser("list")
    show = commands.add_parser("show")
    show.add_argument("kind", choices=KINDS)
    feedback = commands.add_parser("vote")
    feedback.add_argument("case")
    feedback.add_argument("kind", choices=(*KINDS, "all"))
    feedback.add_argument("tip", choices=sorted(TIPS))
    feedback.add_argument("outcome", choices=("helped", "hurt"))
    passages = commands.add_parser("pair")
    passages.add_argument("kind", choices=KINDS)
    passages.add_argument("original", type=Path)
    passages.add_argument("revision", type=Path)
    learn = commands.add_parser("import")
    learn.add_argument("folder", type=Path)
    learn.add_argument("--ratings", type=Path)
    commands.add_parser("forget").add_argument("id")
    args = parser.parse_args()
    if args.mode == "tips":
        print(json.dumps(TIPS, indent=2))
        return
    try:
        with closing(connect(args.memory)) as db, db:
            if args.mode == "import":
                sheet = json.loads(args.ratings.read_text(encoding="utf8")) if args.ratings else None
                result = ingest(db, args.folder, sheet)
            elif args.mode == "pair":
                result = {"id": pair(db, args.kind, args.original.read_text(encoding="utf8"),
                                     args.revision.read_text(encoding="utf8"))}
            elif args.mode == "vote":
                result = {"id": vote(db, args.case, args.kind, args.tip, args.outcome)}
            elif args.mode == "forget":
                count = db.execute("DELETE FROM editorial_evidence WHERE id=?", (args.id,)).rowcount
                require(count == 1, "Unknown evidence ID")
                result = {"removed": args.id}
            elif args.mode == "list":
                result = [dict(id=i, kind=k, source=s, data=json.loads(d))
                          for i, k, s, d in db.execute("SELECT * FROM editorial_evidence ORDER BY id")]
            else:
                result = summary(db, args.kind)
        print(json.dumps(result, indent=2))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
