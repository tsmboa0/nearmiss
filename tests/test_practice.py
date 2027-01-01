"""Learning the danger and setting the bars, tested on a drone that is only a few lines of arithmetic."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from nearmiss.hunt import Run, average, hunt
from nearmiss.luck import guess, largest, learn, limits, mirrored, work_out
from nearmiss.practice import ordinary, practice, prepare
from nearmiss.pretend import PretendDrone
from nearmiss.replay import again, compare, write_down
from nearmiss.store import Store

ON = ['place', 'speed', 'gust']


@pytest.fixture(scope='module')
def ready(tmp_path_factory):
    """A drone that has practiced: its ordinary runs, the score learned from the practice, and the bars."""
    store, world = Store(tmp_path_factory.mktemp('runs') / 'runs.db'), PretendDrone(wall=3.4)
    start, runs = ordinary(world, store, 'ordinary', 150, at_once=1)
    score, bars = prepare(world, store, 'practice', start, runs, 100, ON, world.failure, mirror=True, at_once=1)
    assert list(world.snapshots) == [start.snapshot]                                    # the others are gone
    yield store, world, runs, score, bars
    store.close()


@pytest.fixture(scope='module')
def hunts(ready):
    store, world, _, _, bars = ready
    return [hunt(world, store, f'h{n}', bars, 100, at_once=1) for n in range(20)]


def test_the_score_is_the_risk(ready):
    """Takes moments from ordinary runs, and counts in how many of their futures the drone hits a wall."""
    _, world, runs, score, _ = ready
    moments = dangerous(world, runs, share=0.03)
    counted = np.log([futures(world, m, 150, 20000) for m in moments])
    learned = np.array([world.score(m) for m in moments])
    assert np.corrcoef(counted, learned)[0, 1] > 0.8
    assert abs(np.mean(learned - counted)) < math.log(2)                                # right to a factor of two
    assert world.score((2, 1, 1)) == pytest.approx(world.score((-2, -1, -1)), rel=0.01)    # both walls count alike
    guessed = guess(runs, ON, world.failure)
    assert np.corrcoef(counted, [work_out(at(m), [*guessed, largest(guessed)])[1][0, -1] for m in moments])[0, 1] > 0.9


def test_it_learns_that_strength_has_an_end():
    """The guess goes by ordinary runs, and in those the drone never needs all the strength it has. The learned score knows."""
    store, world = Store(':memory:'), PretendDrone(wall=8, strength=2.2)
    start, flown = ordinary(world, store, 'ordinary', 150, at_once=1)
    guessed = guess(flown, ON, world.failure)
    first = [*guessed, largest(guessed)]
    _, rounds = practice(world, store, 'first', start, flown, 100, first, at_once=1)
    score = learn([[*runs, *(mirrored(run, ON) for run in runs)] for runs in rounds], ON, guessed, first)
    moments = dangerous(world, [run for runs in rounds[1:] for run in runs], share=0.5)
    counted = np.log([futures(world, m, 150, 20000) + 1e-5 for m in moments])
    right = [np.corrcoef(counted, [work_out(at(m), s)[1][0, -1] for m in moments])[0, 1] for s in (first, score)]
    assert right[0] < 0.6 and right[1] > 0.9


def dangerous(world, runs, share):
    """Forty moments out of the most dangerous SHARE of these runs, as far as the score of the world can tell."""
    moments = np.concatenate([np.frombuffer(run.rows).reshape(-1, 3)[:-1] for run in runs])
    moments = moments[np.argsort([world.score(m) for m in moments])]
    return moments[np.linspace((1 - share) * len(moments), len(moments) - 1, 40).astype(int)]


def at(moment):
    return Run('run', '', 'finished', 0, names=PretendDrone.names, rows=np.array(moment, '<f8').tobytes())


def test_everybody_works_the_score_out_the_same_way(ready):
    """This file, the pretend worlds and the agent. The agent has a test with the same example."""
    _, world, runs, score, _ = ready
    theirs = [world.score(row) for row in np.frombuffer(runs[0].rows).reshape(-1, 3)]
    assert np.allclose(work_out(runs[0], score)[1][:, -1], theirs, rtol=1e-9)
    said = json.loads((Path(__file__).parent.parent / 'agent' / 'testdata' / 'score.json').read_text())
    run = Run('run', '', 'finished', 0, names=tuple(said['names']), rows=np.array(said['rows'], '<f8').tobytes())
    assert np.allclose(work_out(run, said['score'])[1][:, -1], said['scores'], rtol=1e-9)


def test_a_practice_that_was_broken_off_goes_on(ready):
    store, world, runs, score, bars = ready
    start = next(run for run in store.runs('ordinary') if run.end == 'ready')
    flown = world.flown
    again, _ = practice(world, store, 'practice-second', start, runs, 100, score, at_once=1)
    assert again == bars and world.flown == flown                                       # nothing had to be flown again


def test_a_crash_of_a_practice_can_be_had_again(ready):
    """Although its forefathers were flown twice, under two names."""
    store, world, *_ = ready
    runs = [*store.runs('ordinary'), *store.runs('practice-second')]
    crashes = [run for run in runs if run.end == 'failed']
    for crash in crashes[::20]:
        said = write_down(runs, crash.name, '')
        assert compare(said, again(PretendDrone(wall=3.4), said)) is None
    assert crashes


def test_the_bars_rise_and_let_about_a_quarter_through(ready, hunts):
    *_, bars = ready
    assert bars == sorted(bars) and 3 <= len(bars) <= 8
    shares = np.mean([[r.reached / r.copies for r in one.rounds] for one in hunts if len(one.rounds) == len(bars) + 1], axis=0)
    assert all(0.1 < share < 0.5 for share in shares[:-1])


def test_the_odds_agree_with_counting(ready, hunts):
    _, world, *_ = ready
    mean, off = average(hunts)
    counted = futures(world, (0, 0, 0), world.steps, 100_000)
    spread = np.hypot(off, np.sqrt(counted / 100_000))
    assert counted > 0 and abs(mean - counted) < 3.5 * spread, (mean, counted, spread)


def futures(world, moment, steps, copies):
    """In which share of its futures a moment ends in a wall: PretendDrone.move, for many copies at once."""
    rng, failed = np.random.default_rng(4), np.zeros(copies, bool)
    place, speed, gust = (np.full(copies, float(number)) for number in moment)
    for _ in range(steps):
        gust = 0.9 * gust + np.sqrt(0.2) * rng.standard_normal(copies)
        speed = speed + 0.1 * (gust + np.clip(-place - 0.8 * speed, -world.strength, world.strength))
        place = place + 0.1 * speed
        failed |= abs(place) >= world.wall
    return failed.mean()


def test_limits():
    assert list(limits('east >= 9.65 or up <= 0.5')) == [('east', 1, 9.65), ('up', -1, 0.5)]
