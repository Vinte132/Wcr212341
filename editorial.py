"""Chapter-aware comparisons and bounded, opt-in writer revisions."""
from collections import defaultdict
import json
import re

from engine import review, require
from workshop import generate


def chapters(db):
    groups = defaultdict(list)
    for row, in db.execute("SELECT scene FROM history ORDER BY id"):
        scene = json.loads(row)
        groups[scene.get("chapter", "unlabelled")].append(scene.get("draft", ""))
    return {key: "\n\n".join(parts) for key, parts in groups.items()}


def openings(text):
    for sentence in re.split(r'[.!?]+', text):
        words = re.findall(r"[\w'’]+", sentence.casefold())
        if len(words) >= 6:
            yield " ".join(words[:6])


def patterns(history):
    locations = defaultdict(list)
    report = {}
    for chapter, text in history.items():
        report[chapter] = {"words": len(text.split()), "warnings": review(text)}
        for phrase in sorted(set(openings(text))):
            locations[phrase].append(chapter)
    return {"chapters": report,
            "echoes": {p: ids for p, ids in locations.items() if len(ids) > 1}}


def assess(text, packet, history, anchors):
    require(text.strip(), "Empty candidate")
    warnings = review(text)
    old = packet["scene"].get("chapter", "unlabelled")
    repeated = sorted(set(openings(text)).intersection(
        phrase for label, draft in history.items() if label != old for phrase in openings(draft)))
    missing = [word for word in anchors if word.casefold() not in text.casefold()]
    size = len(text.split())
    distance = abs(size - packet["target"]) / packet["target"]
    penalty = len(warnings) + len(repeated) + round(distance, 3)
    return dict(words=size, warnings=warnings, echoes=repeated, missing=missing, penalty=penalty)


def compare(candidates, packet, history, anchors=(), writer=None, rounds=0):
    require(1 <= len(candidates) <= 12, "Supply 1..12 drafts")
    require(0 <= rounds <= 3 and bool(rounds) == bool(writer), "Use 1..3 rounds with a writer")
    drafts = list(candidates)
    reports = [assess(text, packet, history, anchors) for text in drafts]

    def best():
        valid = [i for i, report in enumerate(reports) if not report["missing"]]
        return min(valid, key=lambda i: reports[i]["penalty"], default=None)

    for _ in range(rounds):
        idx = best()
        if idx is None:
            break
        prompt = (packet["prompt"] + "\nRevise this draft without changing events, names or "
                  "viewpoint. Preserve the required phrases. Return only the edited passage.\n"
                  + json.dumps(dict(draft=drafts[idx], diagnostics=reports[idx], required=anchors)))
        new = generate(prompt, writer)
        drafts.append(new)
        before = reports[idx]["penalty"]
        reports.append(assess(new, packet, history, anchors))
        if reports[best()]["penalty"] >= before:
            break
    idx = best()
    return {"reviews": reports, "revisions": drafts[len(candidates):],
            "selected": idx + 1 if idx is not None else None,
            "prose": drafts[idx] if idx is not None else None}
