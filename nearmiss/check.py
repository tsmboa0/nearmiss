"""Finds out whether a project repeats exactly: whether the same luck always gives the same run, to the last digit.

A hunt's odds are right without this. But when it holds, two copies can only part ways because of their luck, a run that broke
off can be had again, and any near miss can be flown once more from the start, from nothing but a short list of names.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Finding:
    what: str
    good: bool
    detail: str


def same(a, b):
    """Whether two runs, or two lines of runs, are the same in everything: every number, and how much luck was used."""
    return [(r.end, r.step, r.rows, r.drawn) for r in a] == [(r.end, r.step, r.rows, r.drawn) for r in b]


def apart(a, b):
    """The first step at which two runs are not the same, or None."""
    wide = 8 * len(a.names)
    for n in range(max(len(a.rows), len(b.rows)) // wide):
        if a.rows[n * wide:(n + 1) * wide] != b.rows[n * wide:(n + 1) * wide]:
            return n
    return None


def check(world, deep=10, stretch=50):
    """Yields what it finds. DEEP copies of copies are made, each after STRETCH steps."""
    start = world.ready('check-start')

    def line(which):
        """A copy of a copy of a copy, each with luck of its own. Every line gets the same luck as the others."""
        runs = [start]
        for n in range(1, deep + 1):
            before = runs[-1]
            until = before.step + stretch if n < deep else None
            runs.append(world.fly(f'check-{n}--{which}', before, None, keep=n < deep, until=until))
            if before is not start:
                world.forget(before.snapshot)
            if runs[-1].end != 'until':
                break
        return runs[1:]

    with ThreadPoolExecutor(4) as pool:
        lines = pool.map(line, 'ab')
        one, two, other = pool.map(lambda name: world.fly(name, start, None, keep=False),
                                   ('check-twin--1', 'check-twin--2', 'check-other'))
        a, b = lines
    yield Finding('two copies with the same luck give the same run', same([one], [two]), tell(one, two))
    yield Finding('a copy with other luck gives another', one.rows != other.rows, tell(one, other))
    yield Finding(f'so do two lines of copies of copies, {len(a)} deep', same(a, b),
                  '; '.join(filter(None, (tell(x, y) for x, y in zip(a, b)))) if not same(a, b) else tell(a[-1], b[-1]))

    again = world.ready('check-start--again')
    after = world.fly('check-twin--3', again, None, keep=False)
    yield Finding('a fresh machine that starts with the same luck comes to the same first step, and goes on the same',
                  same([start, one], [again, after]), tell(one, after) if same([start], [again]) else tell(start, again))
    world.forget(again.snapshot)

    turns = [(f'check-{n}', before.step) for n, before in enumerate([start, *a[:-1]], 1)]
    again = world.fly('check-again', start, None, keep=False, luck=turns)
    whole = replace(a[-1], rows=b''.join(r.rows for r in a))
    yield Finding(f'flown again from the start in one go, from its {len(turns)} names, that line is the same',
                  again.rows == whole.rows and again.end == whole.end, f'{again.step} steps, {len(whole.rows) // 8:,} numbers compared'
                  if again.rows == whole.rows else f'they part at step {apart(again, whole)} of {again.step}')
    world.forget(start.snapshot)


def tell(a, b):
    n = apart(a, b)
    if n is not None:
        return f'{a.name} and {b.name} part ' + (f'after {n} steps' if n else 'at once')
    if a.drawn != b.drawn:
        return f'{a.name} drew {a.drawn} random numbers of its own, {b.name} {b.drawn}'
    return f'{len(a.rows) // 8 // max(1, len(a.names))} steps, {len(a.rows) // 8:,} numbers and {a.drawn:,} draws compared, {a.end}'
