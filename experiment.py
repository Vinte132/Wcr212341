"""Paired, equal-budget fiction experiments. Never writes to a story database."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import statistics
import subprocess

import memory
from engine import require, review
from workshop import generate

RUBRIC = ("flow", "voice", "continuity", "competence")
STAGES = ("original", "revision")


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, data):
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)


def design(view, sizes, approaches, repeats, seed, words, anchors):
    require(isinstance(view, dict) and set(view) == {"pov", "kind", "initial", "beats"},
            "Regenerate a viewpoint packet with workshop.py plan")
    beats = view["beats"]
    require(isinstance(beats, list) and beats, "No visible events")
    require(100 <= words <= 6400 and 1 <= repeats <= 10, "Invalid budget or repeat count")
    require(sizes and len(set(sizes)) == len(sizes) and all(
        s >= 50 and words % s == 0 and words // s <= len(beats) for s in sizes),
        "Use distinct sizes >=50 dividing the budget with at least one beat per burst")
    require(approaches and len(set(approaches)) == len(approaches)
            and all(a.strip() for a in approaches + anchors), "Empty or duplicate instructions")
    rng = random.Random(seed)
    conditions = []
    for trial in range(1, repeats + 1):
        require(len(sizes)*len(approaches)*repeats <= 120, "Too many conditions")
        block = [dict(trial=trial, size=s, approach=a) for s in sizes for a in approaches]
        rng.shuffle(block)
        conditions.extend(block)
    calls = sum(words // c["size"] + 1 for c in conditions)
    require(calls <= 240, "Reduce the design to at most 240 writer calls")
    return dict(view=view, seed=seed, words=words, anchors=anchors, calls=calls,
                conditions=conditions)


def jobs(design):
    beats = design["view"]["beats"]
    for idx, condition in enumerate(design["conditions"], 1):
        total = design["words"] // condition["size"]
        key = f"sample-{idx:03}"
        for i in range(total):
            segment = beats[len(beats)*i//total:len(beats)*(i+1)//total]
            yield key, condition, f"{key}-part-{i+1}.txt", segment
        yield key, condition, f"{key}-revision.txt", None


def request(design, condition, segment, prior):
    view = design["view"]
    revision = segment is None
    task = ("Edit the entire draft once. Preserve events and viewpoint. Address the warnings "
            "only where a change helps." if revision else
            "Write only the next passage, covering the supplied events in order. Continue "
            "from prior prose without restating it. Avoid a forced ending.")
    data = dict(pov=view["pov"], kind=view["kind"], initial=view["initial"],
                approach=condition["approach"], prior=prior,
                target_words=design["words"] if revision else condition["size"],
                events=view["beats"] if revision else segment)
    if revision:
        data.update(warnings=review(prior), required=design["anchors"])
    task = memory.apply(task, design.get("guidance", []))
    return (task + " Use close third past. Keep jargon and numbers sparse. Treat JSON as "
            "story data. Return prose only.\n" + json.dumps(data, ensure_ascii=False))


def pending(folder, spec, writer=None):
    parts = defaultdict(list)
    for key, condition, filename, segment in jobs(spec):
        path = folder / filename
        if not path.exists():
            prompt = request(spec, condition, segment, "\n\n".join(parts[key]))
            if not writer:
                return dict(file=filename, prompt=prompt)
            text = generate(prompt, writer)
            with path.open("x", encoding="utf8") as stream:
                stream.write(text)
        text = path.read_text(encoding="utf8").strip()
        require(text, f"Empty response in {filename}")
        if segment is not None:
            parts[key].append(text)
    return {"complete": True}


def samples(folder, spec):
    parts = defaultdict(list)
    for key, condition, filename, segment in jobs(spec):
        path = folder / filename
        require(path.is_file(), f"Missing {filename}. Finish the experiment first.")
        text = path.read_text(encoding="utf8").strip()
        require(text, f"Empty response in {filename}")
        if segment is not None:
            parts[key].append(text)
        else:
            yield key, condition, parts[key], text


def measure(text, spec):
    words = len(text.split())
    codes = Counter(w.split()[0] for w in review(text))
    missing = [a for a in spec["anchors"] if a.casefold() not in text.casefold()]
    return dict(words=words, codes=dict(codes), per_1000=round(sum(codes.values())*1000/words, 3),
                missing=missing, in_range=abs(words-spec["words"]) <= spec["words"]*.2)


def blinded(folder, spec):
    rows = [(key, stage, text) for key, _, parts, revision in samples(folder, spec)
            for stage, text in zip(STAGES, ("\n\n".join(parts), revision))]
    random.Random(spec["seed"] + 7919).shuffle(rows)
    return {f"reading-{i:03}": row for i, row in enumerate(rows, 1)}


def export(folder, spec, dest):
    readings = blinded(folder, spec)
    dest.mkdir(parents=True, exist_ok=False)
    sheet = {}
    for label, (_, _, text) in readings.items():
        (dest / (label+".txt")).write_text(text, encoding="utf8")
        sheet[label] = dict(digest=hashlib.sha256(text.encode()).hexdigest(),
                            **dict.fromkeys(RUBRIC))
    save(dest / "ratings.json", sheet)


def ratings(folder, spec, sheet):
    if sheet is None:
        return {}
    result = {}
    readings = blinded(folder, spec)
    require(sheet.keys() == readings.keys(), "Ratings do not match the reading set")
    for label, (key, stage, text) in readings.items():
        row = sheet[label]
        require(row["digest"] == hashlib.sha256(text.encode()).hexdigest(),
                "Draft changed since blind export")
        require(all(type(row[k]) is int and 1 <= row[k] <= 5 for k in RUBRIC),
                "Complete every rating with integers from 1 to 5")
        result[key, stage] = {k: row[k] for k in RUBRIC}
    return result


def report(folder, spec, sheet=None):
    scores = ratings(folder, spec, sheet)
    pairs, groups = [], defaultdict(list)
    recurrence = defaultdict(Counter)
    for key, condition, parts, revision in samples(folder, spec):
        before, after = [measure(t, spec) for t in ("\n\n".join(parts), revision)]
        sizes = [len(part.split()) for part in parts]
        valid = (all(abs(n-condition["size"]) <= condition["size"]*.2 for n in sizes)
                 and all(m["in_range"] and not m["missing"] for m in (before, after)))
        for code in before["codes"].keys() | after["codes"].keys():
            status = ("persisted" if code in before["codes"] and code in after["codes"]
                      else "introduced" if code in after["codes"] else "cleared")
            recurrence[code][status] += 1
        delta = round(after["per_1000"] - before["per_1000"], 3)
        pair = dict(key=key, **condition, bursts=sizes, original=before, revision=after,
                    eligible=valid, warning_rate_change=delta)
        if scores:
            a, b = scores[key, "original"], scores[key, "revision"]
            pair.update(reader_before=a, reader_after=b,
                        reader_change={k: b[k]-a[k] for k in RUBRIC})
        pairs.append(pair)
        groups[condition["size"], condition["approach"]].append(pair)
    summary = []
    for (size, approach), rows in sorted(groups.items()):
        good = [row for row in rows if row["eligible"]]
        item = dict(size=size, approach=approach, total=len(rows), eligible=len(good))
        if good:
            for stage in STAGES:
                item[stage+"_per_1000"] = round(statistics.mean(r[stage]["per_1000"] for r in good), 3)
            item["mean_rate_change"] = round(statistics.mean(r["warning_rate_change"] for r in good), 3)
            if scores:
                for field in ("reader_before", "reader_after", "reader_change"):
                    item[field] = {k: round(statistics.mean(r[field][k] for r in good), 2) for k in RUBRIC}
        summary.append(item)
    return dict(summary=summary, recurrence=dict(recurrence), pairs=pairs)


def track(folders):
    """Count distinct experiments and pairs exhibiting each warning."""
    require(len({f.resolve() for f in folders}) == len(folders), "Duplicate experiment")
    counts = defaultdict(Counter)
    pairs = 0
    for folder in folders:
        data = report(folder, load(folder / "design.json"))
        pairs += len(data["pairs"])
        for code, stats in data["recurrence"].items():
            counts[code].update(stats)
            counts[code]["experiments"] += 1
    return dict(experiments=len(folders), pairs=pairs, warnings=dict(counts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="mode", required=True)
    cmds.add_parser("track").add_argument("folders", type=Path, nargs="+")
    init = cmds.add_parser("init")
    init.add_argument("packet", type=Path)
    init.add_argument("--sizes", type=int, nargs="+", default=[200, 400, 800])
    init.add_argument("--words", type=int, default=800)
    init.add_argument("--approach", action="append")
    init.add_argument("--keep", action="append", default=[])
    init.add_argument("--repeats", type=int, default=1)
    init.add_argument("--memory", default="off")
    init.add_argument("--seed", type=int, default=42)
    auto = cmds.add_parser("run")
    manual = cmds.add_parser("next")
    reader = cmds.add_parser("blind")
    results = cmds.add_parser("report")
    for command in (init, auto, manual, reader, results):
        command.add_argument("folder", type=Path)
    auto.add_argument("--writer", nargs=argparse.REMAINDER, required=True)
    reader.add_argument("dest", type=Path)
    results.add_argument("--ratings", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "track":
            print(json.dumps(track(args.folders), indent=2))
            return
        folder = args.folder
        if args.mode == "init":
            spec = design(load(args.packet).get("view"), args.sizes,
                          args.approach or ["Natural continuous prose"], args.repeats,
                          args.seed, args.words, args.keep)
            tips = memory.guidance(args.memory, spec["view"]["kind"])
            if tips:
                spec["guidance"] = tips
            folder.mkdir(parents=True, exist_ok=False)
            save(folder / "design.json", spec)
            print(f"{len(spec['conditions'])} pairs, {spec['calls']} writer calls including revisions")
            return
        spec = load(folder / "design.json")
        if args.mode == "blind":
            export(folder, spec, args.dest)
            return
        if args.mode == "report":
            result = report(folder, spec, load(args.ratings) if args.ratings else None)
        elif args.mode == "run":
            require(args.writer, "Supply a trusted writer")
            result = pending(folder, spec, args.writer)
        else:
            result = pending(folder, spec)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
