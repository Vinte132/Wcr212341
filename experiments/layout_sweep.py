"""Seeded island layout experiment using the scene engine and geometric proxies."""
import json
import math
import random
import engine

COUNT = 2000
KEEP = 20
ANGLES = [math.radians(i) for i in range(-40, 41, 4)]


def sample(seed, index):
    rng = random.Random(seed * COUNT + index)
    radius = rng.randint(50, 78)
    inner = rng.randint(16, 35)
    width = rng.randint(4, 10)
    n = rng.randint(3, 6)
    offset = rng.uniform(-0.24, 0.24)
    arc = rng.uniform(1.7, 3.4)
    towers = []
    for i in range(n):
        angle = offset + arc * (i / (n - 1) - 0.5)
        distance = (inner + radius) / 2 + rng.uniform(-3, 3)
        towers.append((round(distance * math.sin(angle), 2),
                       round(distance * math.cos(angle), 2), rng.randint(30, 95)))
    # A direct crossing is available when there is space for both abutments.
    direct = radius - inner >= width + 18
    path = ['landing', 'bridge' if direct else 'gallery', 'court', 'hall']
    events = [dict(time=i, at=start, actor='Visitor', move=end,
                   action='Follow route to ' + end, learns=[end + ' reached'],
                   requires=[] if i == 0 else [start + ' reached'])
              for i, (start, end) in enumerate(zip(path, path[1:]))]
    scene = dict(cast={'Visitor': dict(at=path[0], goal='Reach hall')}, events=events)
    state, _ = engine.simulate(dict(time=0, cast={}), scene)
    assert state['cast']['Visitor']['at'] == 'hall'
    # Compare projected tower spacing against a 14-unit facade.
    views = []
    for angle in ANGLES:
        axis = sorted(x * math.cos(angle) + y * math.sin(angle) for x, y, _ in towers)
        views.append(sum(min(1, (b - a) / 14) for a, b in zip(axis, axis[1:])) / (n - 1))
    heights = sorted(h for _, _, h in towers)
    score = (sum(views) / len(views) + 0.4 * min(views)
             + 0.15 * direct + min(20, heights[-1] - heights[-2]) / 100
             - abs(inner / radius - 0.4) - abs(width - 7) / 50 - abs(n - 5) / 20)
    return dict(seed=seed, index=index, score=round(score, 6), route=path[1],
                radius=radius, inner=inner, width=width, towers=towers)


def sweep(seed):
    rows = [sample(seed, i) for i in range(COUNT)]
    assert len({tuple(row['towers']) for row in rows}) == COUNT
    best = sorted(rows, key=lambda row: -row['score'])[:KEEP]
    print('SWEEP_RESULT', json.dumps(dict(seed=seed, completed=len(rows),
                                         retained=len(best), winner=best[0])), flush=True)
    return best
