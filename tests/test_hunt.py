"""The sums, tested against a problem whose answer is known. No machines, a few seconds."""

import json
import random
import shutil
from collections import Counter
from itertools import product
from pathlib import Path

import pytest

from nearmiss.hunt import average, hunt, share
from nearmiss.last_chance import last_chance
from nearmiss.pretend import Luck, PretendQueue
from nearmiss.replay import again, compare, write_down
from nearmiss.store import Store, by_number

RESULTS = Path(__file__).parent.parent / 'results'


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / 'runs.db')
    yield store
    store.close()


def odds_of(store, bars, copies, hunts, full):
    world = PretendQueue(full)
    results = [hunt(world, store, f'h{n}', bars, copies, at_once=1) for n in range(hunts)]
    assert len(world.snapshots) == hunts                    # only the starts are left
    return (*average(results), world.exact, results)


def test_the_odds_are_right(store):
    mean, off, exact, _ = odds_of(store, bars=[3, 5, 7], copies=60, hunts=250, full=9)
    assert abs(mean - exact) < 3.5 * off and off < 0.08 * exact


def test_the_odds_are_right_even_with_poor_bars(store):
    mean, off, exact, _ = odds_of(store, bars=[2, 7], copies=100, hunts=250, full=9)
    assert abs(mean - exact) < 3.5 * off and off < 0.25 * exact


def test_the_hunts_on_virtax_were_right_in_every_round(tmp_path):
    """A hundred hunts for the queue, done by GitHub's computers with a virtual machine for each of the 100,000 copies. Here they come
    out the same without any."""
    kept = shutil.copy(next(RESULTS.glob('queue-*.db')), tmp_path)
    found, world = Store(kept), PretendQueue(21)
    assert len(found.hunts()) == 100
    for name in found.hunts():
        (copies, score, bars), said = (json.loads(found.note(name, key)) for key in ('plan', 'result'))
        here = hunt(world, Store(':memory:'), name, bars, copies, at_once=1)
        assert [vars(r) for r in here.rounds] == said['rounds'] and here.steps == said['steps']


def test_bars_that_are_passed_already_cost_nothing(store):
    world = PretendQueue(9)
    result = hunt(world, store, 'h', [3, 3, 3, 5, 5], 60, at_once=1)
    assert [r.reached for r in result.rounds[1:3]] == [60, 60] and result.rounds[4].reached == 60
    assert world.flown == 3 * 60                            # rounds 1, 4 and 6


def test_a_broken_off_hunt_goes_on_and_comes_out_the_same(store, tmp_path):
    whole = hunt(PretendQueue(9), Store(tmp_path / 'whole.db'), 'h', [3, 5, 7], 40, at_once=4)
    world, fly, left = PretendQueue(9), PretendQueue.fly, [75]

    def fails_after_a_while(name, parent, bar, keep):
        left[0] -= 1
        if left[0] < 0:
            raise ConnectionError('the server went away')
        return fly(world, name, parent, bar, keep)
    world.fly = fails_after_a_while
    with pytest.raises(ConnectionError):
        hunt(world, store, 'h', [3, 5, 7], 40, at_once=4)
    del world.fly
    again = hunt(world, store, 'h', [3, 5, 7], 40, at_once=4)
    assert again == whole and world.flown < 4 * 40 + 1


def test_the_same_name_gives_the_same_hunt_however_many_run_at_once(tmp_path):
    results = [hunt(PretendQueue(9), Store(tmp_path / f'{n}.db'), 'h', [3, 5, 7], 40, at_once=n) for n in (1, 2, 9)]
    assert results[0] == results[1] == results[2]


def test_copies_are_shared_out_equally():
    counts = Counter()
    for n in range(3000):
        got = Counter(share('abcdefg', 24, random.Random(n)))
        assert set(got.values()) == {3, 4} and sum(got.values()) == 24
        counts.update(got)
    assert all(abs(c / 3000 - 24 / 7) < 0.05 for c in counts.values())


def test_a_crash_can_be_had_again_from_its_names(store):
    hunt(PretendQueue(9), store, 'h', [3, 5, 5, 7], 60, at_once=1)
    runs = store.runs('h')
    crashes = [run for run in runs if run.end == 'failed'][:5]
    for crash in crashes:
        said = json.loads(json.dumps(write_down(runs, crash.name, 'version')))
        waiting = [n for n, in said['rows']]
        assert len(waiting) == crash.step + 1 and waiting[0] == 1 and waiting[-1] == 9
        assert all(abs(a - b) == 1 for a, b in zip(waiting, waiting[1:]))
        assert compare(said, again(PretendQueue(9), said)) is None
        name, step = said['luck'][-1]
        said['luck'][-1] = 'other luck', step
        assert compare(said, again(PretendQueue(9), said)) in (None, *range(step + 1, crash.step + 1))
    assert crashes


def test_many_hunts_go_into_a_small_file(store, tmp_path):
    """It keeps every hunt's result, and the crashes of the first few. A hunt that was broken off stays out."""
    for n in range(1, 13):
        hunt(PretendQueue(9), store, f'h-{n}', [3, 5, 7], 60, at_once=1)
        store.note(f'h-{n}', 'plan', 'the bars')
        if n < 12:
            store.note(f'h-{n}', 'result', f'the odds of {n}')
    assert store.small(tmp_path / 'small.db', flights=2) == 11
    small = Store(tmp_path / 'small.db')
    assert [small.note(hunt, 'result') for hunt in sorted(small.hunts(), key=by_number)] == [f'the odds of {n}' for n in range(1, 12)]
    for name in 'h-1', 'h-2':
        crashes, kept = ([run.name for run in s.runs(name) if run.end == 'failed' and run.rows] for s in (store, small))
        assert crashes == kept != []
        said = write_down(small.runs(name), kept[0], 'version')
        assert compare(said, again(PretendQueue(9), said)) is None
    assert [run.end for run in small.runs('h-3')] == ['ready']


def test_the_last_chance_is_right_at_every_moment(store):
    """Tells a queue at many moments that fewer requests come in, and works out by hand what has to become of it."""
    hunt(PretendQueue(9), store, 'h', [3, 5, 5, 7], 60, at_once=1)
    runs, seen = store.runs('h'), set()
    for crash, back in product([run for run in runs if run.end == 'failed'][:8], (1, 12)):
        said, world = write_down(runs, crash.name, 'version'), PretendQueue(9)
        tries = last_chance(world, said, rescue='0.1', back=back, stride=4)
        steps = [one.step for one in tries]
        good = [one.step for one in tries if one.saved]
        assert steps == sorted(set(steps)) and not world.snapshots
        assert not good or set(range(good[-1], min(good[-1] + 2, crash.step))) <= set(steps)       # every step after it was tried
        for one in tries:
            assert (one.run.end, one.run.step) == by_hand(said, one.step)
        seen.add(bool(good))
    assert seen == {True, False}


def by_hand(said, told):
    turns, waiting, step = {at: name for name, at in said['luck']}, 1, 0
    while 0 < waiting < 9:
        lot = Luck(turns[step]) if step in turns else lot
        waiting += 1 if lot.random() < (0.1 if step >= told else 1 / 3) else -1
        step += 1
    return 'failed' if waiting else 'finished', step
