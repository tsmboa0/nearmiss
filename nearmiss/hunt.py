"""The hunt: rounds of copies, each round started from the near misses of the one before, and the odds that come out.

Nothing in here knows what is being hunted, or where the machines are. It asks a world for three things:

    ready(name)                        a run that stands still at its first step, with a snapshot of it
    fly(name, parent, bar, keep)       a copy of PARENT's snapshot, run on with new luck until the bar, a failure or the end
    forget(snapshot)                   nobody will start from that snapshot any more; it may be gone already

The odds are right on average because of three rules. The bars are fixed before the hunt begins. Every near miss is copied
equally often, and what is left over goes by lot. And a failure counts as having reached every bar.
"""

import math
import random
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

REACHED = 'bar', 'failed'


@dataclass(frozen=True)
class Run:
    """One stretch of a run: from where its parent stood still to where it stands still itself."""
    name: str                       # also decides its luck, see luck_of
    parent: str
    end: str                        # ready, bar, until, failed or finished
    step: int                       # where it stands, counted from the first step of the first machine
    score: float | None = None      # how close to a failure it is there
    names: tuple[str, ...] = ()     # what the world says at every step
    rows: bytes = b''               # that, for every step of this stretch, as float64s
    snapshot: str | None = None
    drawn: int = 0                  # how many numbers its programs took from their own rand()
    seconds: float = 0.0            # how long it took


@dataclass(frozen=True)
class Round:
    bar: float | None               # None is the failure itself
    copies: int
    reached: int
    failed: int


@dataclass(frozen=True)
class Result:
    hunt: str
    rounds: list[Round]
    steps: int                      # all the steps of all its runs

    @property
    def odds(self):
        """The chance of a failure: the shares that got through each round, multiplied."""
        return math.prod(r.reached / r.copies for r in self.rounds)


def luck_of(name):
    """Whose luck a run has: that of its name, up to a double dash. What comes after that only tells apart two runs with the same
    luck, such as a flight and the same flight once more."""
    return name.split('--')[0]


def share(parents, copies, lot):
    """Which parent each of COPIES gets: the same number for everybody, and what is left over by lot."""
    each, left = divmod(copies, len(parents))
    drawn = set(lot.sample(range(len(parents)), left))
    return [p for n, p in enumerate(parents) for _ in range(each + (n in drawn))]


def hunt(world, store, name, bars, copies, at_once=16, tell=lambda round_, runs: None):
    """One whole hunt. If a hunt of this name was broken off, it goes on from there: a run's name decides its luck, so
    what has to be done again comes out the same."""
    done = {run.name: run for run in store.runs(name)}
    start = done.get(f'{name}-start')
    if start is None:
        start = store.add(name, 0, world.ready(f'{name}-start'))
    parents, rounds, steps = [start], [], 0
    pool, lock = ThreadPoolExecutor(at_once), threading.Lock()
    try:
        for number, bar in enumerate([*bars, None], 1):
            def one(n, parent):
                run = f'{name}-r{number:02}-c{n:03}'
                run = done.get(run) or store.add(name, number, follow(world, run, parent, bar))
                with lock:
                    to_come[parent.snapshot] -= 1
                    last = not to_come[parent.snapshot]
                if last and parent.snapshot not in (run.snapshot, start.snapshot, None):
                    world.forget(parent.snapshot)       # at once, because snapshots take a lot of room
                return run
            starts = share(parents, copies, random.Random(f'{name} round {number}'))
            to_come = Counter(parent.snapshot for parent in starts)
            runs = list(pool.map(one, range(1, copies + 1), starts))
            reached = [r for r in runs if r.end in REACHED]
            rounds.append(Round(bar, copies, len(reached), sum(r.end == 'failed' for r in runs)))
            steps += sum(run.step - parent.step for run, parent in zip(runs, starts))
            tell(rounds[-1], runs)
            if not reached:
                break
            parents = reached
    finally:
        pool.shutdown(cancel_futures=True)      # when it is broken off, don't begin anything new
    return Result(name, rounds, steps)


def follow(world, name, parent, bar):
    """The run that goes on from PARENT. Where the parent is past the bar already, there is nothing left to fly."""
    if parent.end == 'failed' or bar is not None and parent.score is not None and parent.end == 'bar' and parent.score >= bar:
        return replace(parent, name=name, parent=parent.name, rows=b'', drawn=0, seconds=0.0)
    return world.fly(name, parent, bar, keep=bar is not None)


def average(results):
    """The odds from several hunts, and how far off they may be: their mean, and the standard error of that mean."""
    odds = [r.odds for r in results]
    mean = sum(odds) / len(odds)
    if len(odds) < 2:
        return mean, math.inf
    return mean, math.sqrt(sum((o - mean) ** 2 for o in odds) / (len(odds) - 1) / len(odds))
