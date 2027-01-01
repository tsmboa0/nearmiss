"""Finds the last moment at which a run that failed could still have been saved.

The run is had again with the same luck, and stands still here and there on its way to the failure. From each of these moments
goes a copy that is told what is supposed to help, and still has the same luck. Some of the copies come through. The latest
moment that one of them started from was the last chance.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from .hunt import Run


@dataclass(frozen=True)
class Try:
    step: int                       # when it was told
    run: Run                        # what became of it from there

    @property
    def saved(self):
        return self.run.end != 'failed'


def last_chance(world, said, rescue, back=100, stride=10, tell=lambda try_: None):
    """All that was tried, in the order of time: first every STRIDE steps in the last BACK steps, then every step after the last
    one of these that was a success. SAID is a run that was written down, see replay.py."""
    name = said['run']
    start = world.ready(f"{said['start']}--chance")

    def goes_on(parent, run, **how):
        return world.fly(run, parent, None, luck=[turn for turn in said['luck'] if turn[1] >= parent.step], **how)

    def rescued(parent):
        run = goes_on(parent, f'{name}--chance-{parent.step}-told', keep=False, say=rescue)
        tell(found := Try(parent.step, run))
        return found

    def look(parent, steps):
        """The run stands still at each of STEPS, one after the other. While it goes on, copies are told."""
        stood, tries = [], []
        for step in steps:
            parent = goes_on(parent, f'{name}--chance-{step}', keep=True, until=step)
            if parent.end != 'until':
                break
            stood.append(parent)
            tries.append(pool.submit(rescued, parent))
        return stood, [one.result() for one in tries]
    end = said['step']
    with ThreadPoolExecutor(8) as pool:
        stood, tries = look(start, range(max(1, end - back), end, stride))
        good = [n for n, one in enumerate(tries) if one.saved]
        near, more = [], []
        if good:
            from_ = stood[good[-1]]
            near, more = look(from_, range(from_.step + 1, min(from_.step + stride, end)))
    for one in (start, *stood, *near):
        world.forget(one.snapshot)
    return sorted([*tries, *more], key=lambda one: one.step)
