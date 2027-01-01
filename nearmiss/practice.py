"""Gets a project ready to be hunted: ordinary runs and a practice hunt to learn the danger from, and another one to set the bars.

Nothing in here can make the odds of a later hunt wrong. A poor score or poor bars only make each hunt less exact, so that it
takes more of them. But they have to be fixed before a hunt that counts, which is why this is a step of its own.
"""

import math
import random
from concurrent.futures import ThreadPoolExecutor

from .hunt import share
from .luck import furthest, guess, largest, learn, limits, mirrored


def ordinary(world, store, name, copies, at_once=16):
    """The start, and whole runs from there to the end, each with luck of its own."""
    done = {run.name: run for run in store.runs(name)}
    start = done.get(f'{name}-start') or store.add(name, 0, world.ready(f'{name}-start'))

    def one(n):
        run = f'{name}-{n:04}'
        return done.get(run) or store.add(name, 1, world.fly(run, start, None, keep=False))
    pool = ThreadPoolExecutor(at_once)
    try:
        return start, list(pool.map(one, range(1, copies + 1)))
    finally:
        pool.shutdown(cancel_futures=True)


def prepare(world, store, name, start, flown, copies, on, failure, mirror=False, begin=None, at_once=16, tell=lambda *_: None):
    """All that a hunt needs to know: the score to judge danger by, and the bars. FLOWN are ordinary runs from START, and MIRROR
    says that a run with the sign of every number in ON turned round is just as likely. BEGIN is the score of a project like this
    one, to begin with in place of a guess."""
    def seen(runs):
        return [*runs, *(mirrored(run, on) for run in runs)] if mirror else runs
    guessed = begin[:len(list(limits(failure)))] if begin else guess(seen(flown), on, failure)
    first = begin or [*guessed, largest(guessed)]
    _, rounds = practice(world, store, f'{name}-first', start, flown, copies, first, at_once=at_once, tell=tell)
    score = learn([seen(runs) for runs in rounds], on, guessed, first)
    bars, _ = practice(world, store, f'{name}-second', start, flown, copies, score, at_once=at_once, tell=tell)
    return score, bars


def practice(world, store, name, start, flown, copies, score, keep=0.25, at_once=16, tell=lambda *_: None):
    """Finds bars that about KEEP of the copies get over. FLOWN are ordinary runs from START, which make the first round.

    Every round flies its copies to the end and looks how close each of them came. The bar goes where the best quarter got to.
    Then those are flown once more, with the same luck, and stand still at the bar, for the next round to start from. This works
    because the same luck gives the same run. Returns the bars, and the runs of every round."""
    world.judge(score)
    done = {run.name: run for run in store.runs(name)}

    def fly(round_, run, parent, bar, keep):
        return done.get(run) or store.add(name, round_, world.fly(run, parent, bar, keep))
    starts, rounds, bars = [start] * len(flown), [flown], []
    pool = ThreadPoolExecutor(at_once)
    try:
        while True:
            best = [furthest(run, score) for run in rounds[-1]]
            bar = sorted(best, reverse=True)[max(1, round(keep * len(best))) - 1]
            tell(name, len(rounds), None if bar == math.inf else bar, sum(run.end == 'failed' for run in rounds[-1]), len(best))
            if bar < math.inf:
                bars.append(round(max(bar, bars[-1] + 0.05) if bars else bar, 3))
                again = [(run, parent) for run, parent, b in zip(rounds[-1], starts, best) if b >= bars[-1]]
                if not again or len(bars) > 50:
                    raise RuntimeError('the practice leads nowhere: the runs that look the most dangerous never get any further. '
                                       'More copies or other numbers to judge the danger by may help')
                held = list(pool.map(lambda job: fly(len(bars), f'{job[0].name}--{name}', job[1], bars[-1], keep=True), again))
            for old in {parent.snapshot for parent in starts} - {start.snapshot}:
                world.forget(old)
            if bar == math.inf:
                return bars, rounds
            parents = [run for run in held if run.end == 'bar']                 # some may go from below the bar straight into a failure
            if not parents or any(run.end == 'finished' for run in held):
                raise RuntimeError('a run that was flown again took another way: this project does not repeat exactly')
            number = len(bars) + 1
            starts = share(parents, copies, random.Random(f'{name} {number}'))
            rounds.append(list(pool.map(lambda n, parent: fly(number, f'{name}-r{number:02}-c{n:03}', parent, None, keep=False),
                                        range(1, copies + 1), starts)))
    finally:
        pool.shutdown(cancel_futures=True)
