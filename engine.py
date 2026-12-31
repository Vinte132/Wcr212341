"""Local scene simulator. The only persistent operation is commit."""
import argparse
import json
import re
import sqlite3
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def strings(obj, key):
    values = obj.get(key, [])
    require(isinstance(values, list) and all(isinstance(v, str) and v.strip()
            for v in values), f"Expected a list of names for {key}")
    return values


def name(obj, key):
    value = obj[key]
    require(isinstance(value, str) and value.strip(), f"Missing {key}")
    return value


# Advisory only. Require an object and a nearby human trait in the same phrase.
_PERSONIFICATION = re.compile(
    r"\b(?:"
    r"(?:middle\s+c|(?:the|a)\s+(?:note|chord|piano|violin|bell|engine|machine|motor))"
    r"(?:\s+(?:had|has|found|with|in|spoke|inherited|gave|a|an|its|own|bright|low|thin|high|deep|soft|sharp|almost|oddly),?){0,6}"
    r"\s+(?:accusing|reproachful|resentful|indignant|sullen|impatient|petulant|judgmental)\s+(?:voice|tone)"
    r"|(?:engine|motor|machine|gearbox|hinge|hinges|floorboards?|stairs|door|chair|kettle|piano)"
    r"\s+(?:protest(?:s|ed|ing)?|complain(?:s|ed|ing)?|sulk(?:s|ed|ing)?)"
    r"|(?:house|building|city|hallway|corridor|ceiling|sky)\s+(?:held|holds|was holding)\s+its\s+breath"
    r"|silence\s+demand(?:s|ed|ing)?\s+(?:an?\s+)?(?:answer|attention|response)"
    r"|(?:left|right)(?:\s+hand)?\s+(?:would\s+)?(?:stop|stopped|pause|paused)\s+out\s+of\s+sympathy"
    r")\b", re.I)


def personification_flags(text):
    for line_number, line in enumerate(text.splitlines(), 1):
        for match in _PERSONIFICATION.finditer(line):
            yield (f"RF-21 possible personification on line {line_number} "
                   f"({match.group()}). Check viewpoint or describe the physical effect.")


# A quotation ends at its closing mark or at the end of the paragraph.
_SPEECH = re.compile(r'“[^”]*?(?:”|(?=\n\s*\n)|\Z)|"[^"]*?(?:"|(?=\n\s*\n)|\Z)|‘[^‘]*?’(?!\w)')


def split_sentences(text):
    """Pair each sentence's words with whether any of it is spoken aloud."""
    spoken = [m.span() for m in _SPEECH.finditer(text)]
    result, start = [], 0
    for match in re.finditer(r"[.!?]+\s*|\Z", text):
        words = [(m.group().lower(), start + m.start())
                 for m in re.finditer(r"[\w'’]+", text[start:match.start()])]
        if words:
            result.append(([w for w, _ in words],
                           any(a <= at < b for _, at in words for a, b in spoken)))
        start = match.end()
    return result


def review(text):
    """Return prose observations, never editorial verdicts."""
    tagged = split_sentences(text)
    sentences = [words for words, _ in tagged]
    flags = list(personification_flags(text))
    for i in range(2, len(sentences)):
        group = sentences[i-2:i+1]
        # People speak in short lines and start with the same word. Judge narration only.
        if any(spoken for _, spoken in tagged[i-2:i+1]):
            continue
        if len({s[0] for s in group}) == 1:
            flags.append(f"RF-01 repeated opening near sentence {i+1}")
        if all(len(s) <= 4 for s in group):
            flags.append(f"RF-02 short sentence run near sentence {i+1}")
    if len(re.findall(r'\b\d+\b', text)) >= 4:
        flags.append("RF-12 check whether every number matters")
    if re.search(r'\bnot\b[^.!?]{1,60}\bbut\b', text, re.I):
        flags.append("RF-19 check contrast phrasing")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    for i in range(2, len(paragraphs)):
        if all(len(p.split()) <= 5 for p in paragraphs[i-2:i+1]):
            flags.append(f"RF-15 stacked short paragraphs ending at {i+1}")
    seen = {}
    for number, words in enumerate(sentences, 1):
        if len(words) >= 6:
            phrase = tuple(words[:6])
            if phrase in seen:
                flags.append(f"RF-11 repeated phrase in sentences {seen[phrase]} and {number}")
            seen[phrase] = number
    if re.search(r"\b(everyone|everybody|the entire room|all of them) (stared|gasped|gaped)\b", text, re.I):
        flags.append("RF-17 check for a stock group reaction")
    if re.search(r"\b(as you (?:already )?know|as I (?:already )?explained)\b", text, re.I):
        flags.append("RF-08 check dialogue for redundant explanation")
    return flags


def weights(value):
    require(isinstance(value, dict) and all(k.strip() and type(v) is int and
            -10 <= v <= 10 for k, v in value.items()), "Expected named weights from -10 to 10")
    return value


def change(person, field, delta):
    scores = person.setdefault(field, {})
    for key, amount in weights(delta).items():
        scores[key] = max(-10, min(10, scores.get(key, 0) + amount))


def earshot(cast, speaker):
    """Everyone who could hear the speaker, by sharing the place or by reach."""
    place = cast[speaker]["at"]
    return {who for who, p in cast.items() if who != speaker
            and (p["at"] == place or place in p.get("hears", []))}


def reach(who, place):
    return f"{who} can hear the {place}"


def mistaken(state):
    """False things people still believe, and where each belief came from."""
    return [dict(who=who, believes=fact, source=source) for who, p in sorted(state["cast"].items())
            for fact, source in sorted(p.get("misled", {}).items())]


def believe(person, fact, source=None):
    """Learn a fact. A source marks it false. Learning it as true clears that mark."""
    person["knows"] = sorted(set(person["knows"]) | {fact})
    if source:
        person.setdefault("misled", {})[fact] = source
    else:
        clear(person, fact)


def clear(person, fact):
    """Drop the false mark. Returns whether there was one."""
    was = person.get("misled", {}).pop(fact, None)
    if not person.get("misled", True):
        del person["misled"]
    return was is not None


def correct(person, facts):
    """Stop believing false things. True facts are left alone."""
    for fact in facts:
        if clear(person, fact):
            person["knows"].remove(fact)


def speak(cast, actor, event, index, notes):
    """Deliver a line to its listener and to anyone who overhears it."""
    p, target, fact = cast[actor], name(event, "tells"), name(event, "fact")
    require(target in cast and target != actor and cast[target]["at"] == p["at"],
            f"{target} is unavailable at {p['at']}")
    lie, aloud = event.get("lie", False), event.get("aloud", False)
    require(type(lie) is bool and type(aloud) is bool, "lie and aloud are true or false")
    if lie:
        require(fact not in p["knows"], f"RF-24 {actor} believes {fact}, so it is not a lie")
    else:
        require(fact in p["knows"], f"RF-07 {actor} cannot pass on {fact}")
    near = earshot(cast, actor) - {target}
    heard, missed = set(strings(event, "heard_by")), set(strings(event, "missed_by"))
    require(not heard & missed, "Someone cannot both hear and miss a line")
    require(heard | missed <= near, f"RF-22 {sorted((heard | missed) - near)} cannot hear {actor}")
    if aloud:
        heard = near - missed
    doubters = set(strings(event, "sees_through"))
    require(lie or not doubters, "Only a lie can be seen through")
    require(doubters <= heard | {target}, "Only someone who heard it can see through it")
    for who in sorted(near - missed):
        if fact in cast[who]["knows"]:
            continue
        if who not in heard:
            notes.append(f"RF-22 event {index}: {who} is close enough to hear {actor} say "
                         f"“{fact}”. Use heard_by, missed_by or aloud")
        if cast[who]["at"] != p["at"] and reach(who, p["at"]) in p["knows"] and not aloud:
            notes.append(f"RF-23 event {index}: {actor} knows {who} can hear the {p['at']}, "
                         f"but says “{fact}” anyway. Change it, or use aloud if it is deliberate")
    source = f"lie from {actor}" if lie else (
        f"passed on by {actor}" if fact in p.get("misled", {}) else None)
    fixes = strings(event, "corrects")
    for who in heard | {target}:
        if who in doubters:
            believe(cast[who], f"{actor} lied about {fact}")
        elif fact not in cast[who]["knows"] or not source:
            believe(cast[who], fact, source)
        if who not in doubters:
            correct(cast[who], fixes)


def simulate(previous, scene, *, setup=False, notes=None):
    notes = [] if notes is None else notes
    require(isinstance(scene, dict), "Expected a scene object")
    require(set(scene) <= {'cast', 'events', 'draft', 'chapter'}, "Unknown scene field")
    if "chapter" in scene:
        name(scene, "chapter")
    state = json.loads(json.dumps(previous))
    cast = state["cast"]
    additions = scene.get("cast", {})
    require(isinstance(additions, dict), "Expected cast object")
    for who, person in additions.items():
        require(who.strip() and who not in cast, f"Duplicate or blank actor {who}")
        require(isinstance(person, dict) and set(person) <=
                {"at", "goal", "knows", "skills", "traits", "trust", "hears"}, f"Bad profile for {who}")
        cast[who] = dict(at=name(person, "at"), goal=name(person, "goal"),
                         knows=strings(person, "knows"), skills=strings(person, "skills"))
        for field in ("traits", "trust"):
            if field in person:
                cast[who][field] = weights(person[field]).copy()
        if "hears" in person:
            cast[who]["hears"] = sorted(set(strings(person, "hears")))
    for who in additions:
        require(set(cast[who].get("trust", {})) <= cast.keys() - {who}, "Unknown trust target")
    events = scene.get("events")
    require(isinstance(events, list) and (events or setup), "Provide at least one event")
    for index, event in enumerate(events, 1):
        require(isinstance(event, dict) and set(event) <= {
            "time", "actor", "at", "requires", "uses", "learns", "tells",
            "fact", "move", "action", "trust", "traits", "lie", "aloud", "heard_by", "missed_by",
            "sees_through", "corrects", "assumes", "hears"}, f"Bad event {index}")
        t = event["time"]
        require(type(t) is int and t >= state["time"], f"RF-18 invalid time at event {index}")
        state["time"] = t
        actor = name(event, "actor")
        name(event, "action")
        require(actor in cast, f"Unknown actor {actor}")
        p = cast[actor]
        require(p["at"] == name(event, "at"), f"{actor} is at {p['at']}")
        for field, attr, code in [("requires", "knows", "RF-07"), ("uses", "skills", "RF-14")]:
            missing = set(strings(event, field)) - set(p[attr])
            require(not missing, f"{code} {actor} lacks {sorted(missing)}")
        require(("tells" in event) == ("fact" in event), "Pair tells with fact")
        for fact in strings(event, "requires"):
            if fact in p.get("misled", {}):
                notes.append(f"RF-24 event {index}: {actor} acts on “{fact}”, which is false "
                             f"({p['misled'][fact]})")
        if "tells" in event:
            speak(cast, actor, event, index, notes)
        else:
            require(not set(event) & {"lie", "aloud", "heard_by", "missed_by", "sees_through"},
                    "Overhearing and lies need tells and fact")
            correct(p, strings(event, "corrects"))
        for fact in strings(event, "learns"):
            believe(p, fact)
        for fact in strings(event, "assumes"):
            require(fact not in p["knows"], f"{actor} already believes {fact}")
            believe(p, fact, "own assumption")
        if "hears" in event:
            places = strings(event, "hears")
            p["hears"] = sorted(set(p.get("hears", [])) | set(places))
            for who, other in cast.items():                # anyone watching sees what they can do
                if who == actor or other["at"] == p["at"]:
                    for place in places:
                        believe(other, reach(actor, place))
        require(set(weights(event.get("trust", {}))) <= cast.keys() - {actor}, "Unknown trust target")
        for field in ("traits", "trust"):
            if field in event:
                change(p, field, event[field])
        if "move" in event:
            p["at"] = name(event, "move")
    draft = scene.get("draft", "")
    require(isinstance(draft, str), "Expected draft text")
    return state, review(draft)


def run(db, mode, scene=None, *, expected=None):
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, scene TEXT, state TEXT)")
        if mode == "commit":
            db.execute("BEGIN IMMEDIATE")
        rows = db.execute("SELECT id,scene,state FROM history ORDER BY id").fetchall()
        require(expected is None or expected == len(rows), "Stale story revision")
        state = json.loads(rows[-1][2]) if rows else {"time": 0, "cast": {}}
        if mode == "show":
            return {"revision": len(rows), "state": state}
        drafts = [json.loads(row[1]).get("draft", "") for row in rows]
        if mode == "chapter":
            text = "\n\n".join(filter(None, drafts))
            return {"chapter": text, "review": review(text)}
        require(mode in {"preview", "commit"}, "Unknown mode")
        notes = []
        result, flags = simulate(state, scene, notes=notes)
        if mode == "commit":
            db.execute("INSERT INTO history(scene,state) VALUES (?,?)",
                       (json.dumps(scene), json.dumps(result)))
        return {"mode": mode, "revision": len(rows) + int(mode == "commit"),
                "state": result, "review": flags, "continuity": notes, "mistaken": mistaken(result)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["preview", "commit", "show", "chapter"])
    parser.add_argument("file", nargs="?", type=Path)
    parser.add_argument("--db", default="story.sqlite")
    args = parser.parse_args()
    if bool(args.file) != (args.mode in {"preview", "commit"}):
        parser.error("Supply a scene file only for preview or commit")
    try:
        data = json.loads(args.file.read_text(encoding="utf8")) if args.file else None
        print(json.dumps(run(sqlite3.connect(args.db), args.mode, data),
                         indent=2, ensure_ascii=False))
    except (ValueError, KeyError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
