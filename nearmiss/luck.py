"""Learns how dangerous a moment is.

Distance alone is a poor guide. Of two drones that are equally far off course, one may be drifting back and the other out. So we
learn from runs where things lead, in two steps.

First comes a guess, from ordinary runs, none of which need come close to a failure. For every number that can fail, we forecast
where it will be a little later from how things are now: a weighted sum of the numbers that the project names, with an error whose
spread we know. The gap between the forecast and the limit, counted in spreads, is how unusual the luck would have to be. We do
this for many moments ahead, and the smallest gap is the luck left.

That is good enough for a first practice hunt, and its runs have seen everything from a calm flight to a crash. From them we learn
the risk itself: the chance to fail from here. Every moment of every run is an example, and how far the run got after it is the
answer. We fit the logarithm of the chance with squares and products of the project's numbers and of the luck left. But "how far"
was judged by the guess, which doesn't know, say, that a drone has only so much strength. So we judge the same runs again by what
we have learned, learn from that, and so on. After a few times it no longer changes.

What comes out is a score, which rises towards a failure: a list of sums that the agent works out at every step, one after the
other. Each is a dict with a name, what it is made ON, which may be products such as east*gust or sums before it, and LINES of
weights, of which the largest result counts. The last sum is the score.
"""

import math
from dataclasses import replace

import numpy as np

AHEAD = 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 18, 22, 27, 33, 40, 50      # steps


def table(run):
    """What the world said in a run: one row for each step."""
    return np.frombuffer(run.rows, '<f8').reshape(-1, len(run.names))


def limits(failure):
    """Takes "east >= 9.65 or east <= -9.65" apart. The agent reads it the same way."""
    for one in failure.split(' or '):
        name, op, limit = one.split()
        yield name, 1 if op == '>=' else -1, float(limit)


def columns(names, rows, on):
    """For every row a 1, and then what ON asks for: numbers, or products of them."""
    return np.column_stack([np.ones(len(rows)), *(math.prod(rows[:, names.index(name)] for name in one.split('*')) for one in on)])


def work_out(run, score):
    """The names and the numbers of every step of a run, with those of the score added to them. The agent does it the same way."""
    names, rows = list(run.names), table(run)
    for one in score:
        rows = np.column_stack([rows, (columns(names, rows, one['on']) @ np.array(one['lines']).T).max(axis=1)])
        names.append(one['name'])
    return names, rows


def furthest(run, score):
    """The highest score that a run got to. A failure is higher than any score, and at its last step a run cannot stand still."""
    if run.end == 'failed':
        return math.inf
    return float(max(work_out(run, score)[1][:-1 if run.end == 'finished' else None, -1], default=-math.inf))


def guess(runs, on, failure):
    """For every limit, how much luck is left before it, with a minus sign. ON names the numbers to judge by."""
    runs = [run for run in runs if run.rows]
    now, then = [columns(run.names, table(run), on) for run in runs], [table(run) for run in runs]
    guessed = []
    for name, side, limit in limits(failure):
        lines, at = [], runs[0].names.index(name)
        for ahead in AHEAD:
            x = np.concatenate([n[:-ahead] for n in now if len(n) > ahead])
            y = np.concatenate([t[ahead:, at] for t in then if len(t) > ahead])
            weights, *_ = np.linalg.lstsq(x, y, rcond=None)
            spread = np.std(y - x @ weights)
            line = side * weights / spread
            line[0] -= side * limit / spread
            lines.append(short(line))
        guessed.append({'name': f'luck{len(guessed) + 1}', 'on': on, 'lines': lines})
    return guessed


def learn(rounds, on, guessed, score, looks=5):
    """A score that says how likely a failure is, as a logarithm. ROUNDS are the runs of a practice hunt that went by SCORE, which
    begins with the GUESSED sums. Each limit gets a sum of its own, learned from the moments at which that limit was the nearest."""
    made = [products([*on, one['name']]) for one in guessed]
    for _ in range(looks):
        found = examples(rounds, score, guessed, made)
        free = len(on) + 1, -1                      # the guess, and its square, may count for as much as they like
        learned = [{'name': f'risk{n}', 'on': ours, 'lines': [short(fit(x, y, free))]}
                   for n, (ours, (x, y)) in enumerate(zip(made, found), 1) if len(y)]
        score = [*guessed, *learned, largest(learned)]
    return score


def examples(rounds, score, guessed, made, deep=6):
    """For every limit, the moments to learn from: how things were, which is what MADE asks for, and the chance to fail from there."""
    worth, least = chances(rounds, score)
    x, y = [[] for _ in guessed], [[] for _ in guessed]
    for run in (run for runs in rounds for run in runs if run.rows):
        names, rows = work_out(run, score)
        here = worth(rows[:, -1])
        furthest_yet = np.zeros(len(here)) if run.end == 'failed' else np.maximum.accumulate(here[::-1])[::-1]
        # From a chance of w, a run gets as far as a chance of v in w out of v cases, whatever v is. So the furthest chance is
        # w (1 + log 1/w) on average, and to learn w we take the bracket off again.
        answer = furthest_yet - np.log1p(-here)
        nearest = rows[:, [names.index(one['name']) for one in guessed]].argmax(axis=1)
        for n, on in enumerate(made):
            # Calm moments teach nothing about danger, and every other step will do
            which = np.flatnonzero((answer > least - deep) & (nearest == n))[::2]
            x[n].append(columns(names, rows[which], on))
            y[n].append(np.exp(answer[which]))
    return [(np.concatenate(a), np.concatenate(b)) for a, b in zip(x, y)]


def chances(rounds, score):
    """What it means to have got to a score: the chance to fail from there, as a logarithm, going by how many of the runs in these
    ROUNDS got from bar to bar. And the chance at the first bar."""
    bars = []
    for runs in rounds:
        if (bar := next_bar([furthest(run, score) for run in runs], bars)) == math.inf:
            break
        bars.append(bar)
    shares = [np.mean([furthest(run, score) >= bar for run in runs]) for runs, bar in zip(rounds, [*bars, math.inf])]
    chance = np.log(shares)[::-1].cumsum()[::-1][1:]                # the shares that are still to come, multiplied
    slope = (chance[-1] - chance[0]) / (bars[-1] - bars[0]) if len(bars) > 1 else 1.0

    def worth(score):
        inside = np.interp(score, bars, chance)
        outside = np.where(score < bars[0], chance[0] + slope * (score - bars[0]), chance[-1] + slope * (score - bars[-1]))
        return np.minimum(0, np.where((score < bars[0]) | (score > bars[-1]), outside, inside))
    return worth, chance[0]


def next_bar(reached, bars, keep=0.25):
    """Where to put the next bar after BARS, when the runs of a round got as far as REACHED: a share of KEEP gets over it. It is
    infinite once that many fail."""
    bar = sorted(reached, reverse=True)[max(1, round(keep * len(reached))) - 1]
    return round(max(bar, bars[-1] + 0.05) if bars else bar, 3)


def fit(x, y, free=(), stiff=0.1):
    """Weights for which exp(x @ weights) is Y on average. A chance of 1 in a million counts as much as one of 1 in 10: what
    matters is by how many times it is off. STIFF keeps weights small that the examples say little about, all but the FREE ones."""
    middle, spread = x.mean(axis=0), x.std(axis=0)
    middle[0], spread[spread == 0] = 0, 1
    x = (x - middle) / spread
    pull = np.full(x.shape[1], stiff)
    pull[[0, *free]] = 0

    def cost(w):
        with np.errstate(over='ignore'):
            return np.mean(y * np.exp(-x @ w) + x @ w) + (pull * w * w).sum() / 2
    weights = np.zeros(x.shape[1])
    weights[0] = np.log(y.mean())
    for _ in range(100):                                                            # Newton's method, with a brake
        ratio = y * np.exp(-x @ weights)
        slope = x.T @ (1 - ratio) / len(y) + pull * weights
        bend = (x * ratio[:, None]).T @ x / len(y) + np.diag(pull + 1e-9)
        step, size, now = np.linalg.solve(bend, slope), 1.0, cost(weights)
        while size > 1e-6 and not cost(weights - size * step) < now:
            size /= 2
        if size <= 1e-6:
            break
        weights = weights - size * step
        if now - cost(weights) < 1e-9:
            break
    weights = weights / spread
    weights[0] -= weights @ middle
    return weights


def largest(sums):
    return {'name': 'score', 'on': [one['name'] for one in sums], 'lines': np.eye(len(sums), len(sums) + 1, 1).tolist()}


def products(on):
    """The numbers themselves, and every product of two of them."""
    return [*on, *(f'{a}*{b}' for i, a in enumerate(on) for b in on[i:])]


def mirrored(run, on):
    """The same run with left and right swapped: the sign of every number in ON turned round."""
    rows = table(run).copy()
    rows[:, [run.names.index(name) for name in on]] *= -1
    return replace(run, rows=rows.tobytes())


def short(line):
    """Numbers that are easy to read, and the same everywhere."""
    return [float(f'{w:.6g}') for w in line]
