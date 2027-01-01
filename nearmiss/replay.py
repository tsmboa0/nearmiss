"""Writes a run down as the luck it had, and has it again.

A run at the end of a hunt has come down a long line of copies. But each of them got its luck from its name, and the same luck
gives the same run. So the names, and the steps at which they took over, are all there is to it. Anybody can fly it again from a
fresh machine, on any computer, or give the same luck to a system that has been changed.
"""

import numpy as np

from .hunt import Run, luck_of


def line(runs, name):
    """The stretches that led up to the end of a run, the start first. RUNS are all the runs of its hunt."""
    runs = {run.name: run for run in runs}
    stretches = [runs[name]]
    while stretches[-1].parent:
        stretches.append(runs[stretches[-1].parent])
    return [run for run in reversed(stretches) if run.rows]         # some had nothing left to fly, and used no luck


def write_down(runs, name, print_):
    """A run as a dict that can be kept in a file. PRINT_ says which version of the project it is a run of."""
    start, *flown = line(runs, name)
    whole = np.concatenate([np.frombuffer(run.rows, '<f8') for run in (start, *flown)]).reshape(-1, len(start.names))
    return {'run': name, 'print': print_, 'end': flown[-1].end, 'step': flown[-1].step, 'start': luck_of(start.name),
            'luck': [[luck_of(run.name), before.step] for before, run in zip([start, *flown], flown)],
            'names': list(start.names), 'rows': whole.tolist()}


def again(world, said):
    """Has a run again that was written down, from nothing but its luck."""
    start = world.ready(f"{said['start']}--again")
    try:
        run = world.fly(f"{said['run']}--again", start, None, keep=False, luck=said['luck'])
    finally:
        world.forget(start.snapshot)
    return Run(run.name, '', run.end, run.step, names=run.names, rows=start.rows + run.rows)


def compare(said, run):
    """The first step at which a run isn't the one that was written down, or None if every number is the same."""
    if tuple(said['names']) != run.names:
        return 0
    then, now = np.array(said['rows']), np.frombuffer(run.rows, '<f8').reshape(-1, len(run.names))
    both = min(len(then), len(now))
    apart = np.flatnonzero((then[:both] != now[:both]).any(axis=1))
    return int(apart[0]) if len(apart) else both if len(then) != len(now) or said['end'] != run.end else None
