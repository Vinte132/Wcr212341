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


def review(text):
    """Return prose observations, never editorial verdicts."""
    sentences = [re.findall(r"[\w'’]+", s.lower())
                 for s in re.split(r'[.!?]+\s*', text)]
    sentences = [s for s in sentences if s]
    flags = list(personification_flags(text))
    for i in range(2, len(sentences)):
        group = sentences[i-2:i+1]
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


def simulate(previous, scene, *, setup=False):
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
                {"at", "goal", "knows", "skills", "traits", "trust"}, f"Bad profile for {who}")
        cast[who] = dict(at=name(person, "at"), goal=name(person, "goal"),
                         knows=strings(person, "knows"), skills=strings(person, "skills"))
        for field in ("traits", "trust"):
            if field in person:
                cast[who][field] = weights(person[field]).copy()
    for who in additions:
        require(set(cast[who].get("trust", {})) <= cast.keys() - {who}, "Unknown trust target")
    events = scene.get("events")
    require(isinstance(events, list) and (events or setup), "Provide at least one event")
    for index, event in enumerate(events, 1):
        require(isinstance(event, dict) and set(event) <= {
            "time", "actor", "at", "requires", "uses", "learns", "tells",
            "fact", "move", "action", "trust", "traits"}, f"Bad event {index}")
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
        if "tells" in event:
            target = name(event, "tells")
            fact = name(event, "fact")
            require(target in cast and cast[target]["at"] == p["at"],
                    f"{target} is unavailable at {p['at']}")
            require(fact in p["knows"], f"RF-07 {actor} cannot pass on {fact}")
            cast[target]["knows"] = sorted(set(cast[target]["knows"]) | {fact})
        p["knows"] = sorted(set(p["knows"]) | set(strings(event, "learns")))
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
        result, flags = simulate(state, scene)
        if mode == "commit":
            db.execute("INSERT INTO history(scene,state) VALUES (?,?)",
                       (json.dumps(scene), json.dumps(result)))
        return {"mode": mode, "revision": len(rows) + int(mode == "commit"),
                "state": result, "review": flags}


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
