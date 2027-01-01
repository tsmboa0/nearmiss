"""Worlds without machines, for testing. They live in this process, and take a second instead of an hour."""

import hashlib
import math
import operator
import struct
from copy import copy

from .hunt import Run, luck_of


class Luck:
    """The random numbers that belong to a name. They are the same that the agent in a machine gets from it, see agent/luck.go."""

    def __init__(self, name):
        self.key, self.count = int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], 'little'), 0

    def random(self):
        self.count += 1
        x = (self.key + self.count * 0x9e3779b97f4a7c15) % 2**64
        x = (x ^ x >> 30) * 0xbf58476d1ce4e5b9 % 2**64
        x = (x ^ x >> 27) * 0x94d049bb133111eb % 2**64
        return ((x ^ x >> 31) >> 11) / 2**53

    def gauss(self):
        return math.sqrt(-2 * math.log(1 - self.random())) * math.cos(2 * math.pi * self.random())


class Pretend:
    """What the worlds in here have in common. A state is a tuple of numbers, of which the first ones have NAMES and are told to
    everybody. A snapshot holds a state and the luck that goes on from there."""
    names, first = (), ()

    def __init__(self):
        self.snapshots, self.flown = {}, 0

    def ready(self, name):
        return self._stand(name, '', 'ready', 0, [self.first], Luck(luck_of(name)), keep=True)

    def fly(self, name, parent, bar, keep, until=None, luck=None, say=''):
        self.flown += 1
        (state, lot), step, rows = self.snapshots[parent.snapshot], parent.step, []
        lot, turns = copy(lot), {at: n for n, at in ([(luck_of(name), step)] if luck is None else luck)}
        if say:
            state = self.told(state, say)
        while True:
            if step in turns:
                lot = Luck(turns[step])
            state, step = self.move(state, lot), step + 1
            rows.append(state)
            end = (self.end(state, step) or ('bar' if bar is not None and self.score(state) >= bar else '')
                   or ('until' if until is not None and step >= until else ''))
            if end:
                return self._stand(name, parent.name, end, step, rows, lot, keep and end in ('bar', 'until'))

    def forget(self, snapshot):
        self.snapshots.pop(snapshot, None)

    def _stand(self, name, parent, end, step, rows, lot, keep):
        if keep:
            self.snapshots[name] = rows[-1], lot
        flat = [float(number) for row in rows for number in row[:len(self.names)]]
        return Run(name, parent, end, step, self.score(rows[-1]), self.names, struct.pack(f'<{len(flat)}d', *flat), name if keep else None)


class PretendQueue(Pretend):
    """The queue of projects/queue. Its true odds are known exactly, and its hunts come out the same as those on virtax. It can be
    told another chance for the next event to be a request, and not one that is done."""
    names, first = ('waiting',), (1, 1 / 3)

    def __init__(self, full=21):
        super().__init__()
        self.full, self.exact = full, 1 / (2**full - 1)

    def move(self, state, lot):
        waiting, chance = state
        return waiting + (1 if lot.random() < chance else -1), chance

    def told(self, state, say):
        return state[0], float(say)

    def end(self, state, step):
        return 'failed' if state[0] >= self.full else 'finished' if state[0] <= 0 else ''

    def score(self, state):
        return float(state[0])


class PretendDrone(Pretend):
    """A weight on a spring, pushed about by gusts: a drone that holds its place, without the drone. It has only so much STRENGTH."""
    names, first = ('place', 'speed', 'gust'), (0.0, 0.0, 0.0)

    def __init__(self, wall, strength=math.inf, steps=200):
        super().__init__()
        self.wall, self.strength, self.steps, self.sums = wall, strength, steps, []
        self.failure = f'place >= {wall} or place <= {-wall}'

    def judge(self, score):
        names = [*self.names, *(one['name'] for one in score)]
        self.sums = [([[names.index(name) for name in product.split('*')] for product in one['on']], one['lines']) for one in score]

    def move(self, state, lot):
        place, speed, gust = state
        gust = 0.9 * gust + math.sqrt(0.2) * lot.gauss()
        speed += 0.1 * (gust + min(self.strength, max(-self.strength, -place - 0.8 * speed)))
        return place + 0.1 * speed, speed, gust

    def end(self, state, step):
        return 'failed' if abs(state[0]) >= self.wall else 'finished' if step >= self.steps else ''

    def score(self, state):
        numbers = list(state)
        for on, lines in self.sums:
            made = [1, *(math.prod(numbers[i] for i in product) for product in on)]
            numbers.append(max(sum(map(operator.mul, line, made)) for line in lines))
        return numbers[-1] if self.sums else None
