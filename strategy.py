"""Bounded, actor-local forecasting. Never read another actor's future decisions."""
from engine import change


def feasible(person, option):
    facts = set(person["knows"])
    return (option["at"] == person["at"]
            and set(option.get("requires", [])) <= facts
            and set(option.get("uses", [])) <= set(person["skills"])
            and not set(option.get("unless", [])) & facts
            and ("fact" not in option or (option["fact"] in facts) != option.get("lie", False)))


def utility(person, option):
    score = option.get("priority", 0) + 20 * (option.get("goal") == person["goal"])
    score += sum(person.get("traits", {}).get(k, 0) * v
                 for k, v in option.get("affinity", {}).items())
    return score + person.get("trust", {}).get(option.get("tells"), 0)


def forecast(person, pool, first, depth):
    """Beam search over solitary follow-ups. Messages require live presence."""
    beam = [(0, person, ())]
    best = None
    for step in range(depth):
        frontier = []
        for score, current, path in beam:
            for key in ([first] if step == 0 else pool):
                move = pool[key]
                if key in path or (step and "tells" in move) or not feasible(current, move):
                    continue
                value = score + utility(current, move) * (0.85 ** step)
                child = dict(current, at=move.get("move", current["at"]),
                             traits=current.get("traits", {}).copy(),
                             trust=current.get("trust", {}).copy())
                child["knows"] = set(current["knows"]).union(move.get("learns", []), move.get("assumes", []))
                for field in ("traits", "trust"):
                    change(child, field, move.get(field, {}))
                frontier.append((value, child, path + (key,)))
        if not frontier:
            break
        beam = sorted(frontier, key=lambda row: -row[0])[:6]
        if best is None or beam[0][0] > best[0]:
            best = beam[0]
    return best[0], [i+1 for i in best[2]]
