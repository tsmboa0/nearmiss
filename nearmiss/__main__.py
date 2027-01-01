"""nearmiss check PROJECT         does the same luck always give the same run?
nearmiss practice PROJECT      learn from ordinary runs what danger looks like, and set the bars
nearmiss hunt PROJECT          hunt for the project's failure, and say how often it happens
nearmiss show PROJECT          what the hunts so far have found
nearmiss replay PROJECT RUN    have one run again from nothing but its luck; crashes are kept in the project's folder
nearmiss chance PROJECT RUN    find the last moment at which a run that failed could still have been saved
nearmiss clean PROJECT         remove every machine and snapshot that hunts have left on the cluster

PROJECT is a folder with a nearmiss.toml in it, such as projects/queue. RUN is the name of a run, or a file that keeps one."""

import argparse
import json
import math
import signal
import statistics
import time
from pathlib import Path

from .hunt import Result, Round, average, hunt
from .project import BUILD, Project
from .replay import again, compare, write_down
from .store import Store, by_number


def main():
    asked = argparse.ArgumentParser(prog='nearmiss', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    asked.add_argument('do', choices=['check', 'practice', 'hunt', 'show', 'replay', 'chance', 'clean'])
    asked.add_argument('project', type=Path)
    asked.add_argument('run', nargs='?')
    asked.add_argument('--ordinary', type=int, default=200, help='how many ordinary runs to learn from (200)')
    asked.add_argument('--hunts', type=int, default=10, help='how many hunts to do (10)')
    asked.add_argument('--first', type=int, default=1, help='the number of the first of them, to share them out among computers (1)')
    asked.add_argument('--copies', type=int, default=100, help='how many copies each round starts (100)')
    asked.add_argument('--flying', type=int, default=8, help='how many runs may use a processor at once (8)')
    asked.add_argument('--at-once', type=int, default=16, help='how many copies to work on at once (16)')
    asked.add_argument('--plain', action='store_true', help='copy nothing in mid-run: start every copy at the beginning, and count the failures')
    asked.add_argument('--name', help="what to call the hunts, to do new ones (the project's name)")
    asked.add_argument('--runs', type=Path, default=Path('runs'), help='where the results are kept (runs/)')
    asked.add_argument('--into', type=Path, help='with show: put the hunts into one small file in this folder as well')
    asked.add_argument('--json', action='store_true', help='answer in JSON')
    args = asked.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit('told to stop')))    # and clean up first
    project = Project.read(args.project)
    args.name = args.name or project.name + ('-plain' if args.plain else '')
    args.runs.mkdir(exist_ok=True)
    store = Store(args.runs / file_of(project))
    for other in sorted(args.runs.glob(f'*/{file_of(project)}')):       # hunts that other computers did
        store.take_in(other)
    try:
        {'check': do_check, 'practice': do_practice, 'hunt': do_hunt, 'show': do_show, 'replay': do_replay, 'chance': do_chance,
         'clean': do_clean}[args.do](args, project, store)
    finally:
        store.close()


def file_of(project):
    """Where its runs are kept. When anything in the machine changes, the counting starts over, in another file."""
    return f'{project.name}-{project.print(BUILD)}.db'


def do_check(args, project, store):
    from .check import check
    from .virtax_world import VirtaxWorld
    world, good = VirtaxWorld(project, 'check', flying=args.flying), True
    try:
        world.clean()
        for found in check(world):
            good &= found.good
            print(f"{'yes' if found.good else 'NO ':3}  {found.what}\n     ({found.detail})", flush=True)
    finally:
        world.clean()
        world.close()
    raise SystemExit(0 if good else 1)


def do_practice(args, project, store):
    from .luck import limits, table
    from .practice import ordinary, prepare
    from .virtax_world import VirtaxWorld
    if isinstance(project.danger, str):
        raise SystemExit(f'nothing to practice: {project.name} says itself how close it is to a failure')
    world, name = VirtaxWorld(project, 'practice', flying=args.flying), f'{project.name}-ordinary'
    begin = project.begin()
    try:
        world.clean(snapshots=False)
        if store.note(name, 'result'):              # an earlier practice is over, and its start is gone
            for old in name, f'{project.name}-practice-first', f'{project.name}-practice-second':
                store.drop(old)
        start, runs = ordinary(world, store, name, args.ordinary, args.at_once)
        failed = sum(run.end == 'failed' for run in runs)
        say(args, f'{len(runs)} ordinary runs, {failed} of them failed')
        if failed > len(runs) / 10:
            raise SystemExit(f'That is often enough to count: nearmiss hunt {project.folder} --plain')
        for number, side, limit in limits(project.failure):
            worst = sorted(max(side * table(run)[:, run.names.index(number)]) * side for run in runs)
            say(args, f'    {number} came to {statistics.median(worst):.2f} as a rule, and to {worst[-1 if side > 0 else 0]:.2f} at worst. '
                      f'The limit is {limit:g}')

        def tell(hunt_, round_, bar, failed, copies):
            guessed = hunt_.endswith('first') and not begin
            what = '' if bar is None else f'luck left {-bar:.2f}' if guessed else f'risk {one_in(math.exp(bar))}'
            say(args, f'{hunt_}  round {round_:2}  {what:>18}  {failed:3} of {copies} failed')
        score, bars = prepare(world, store, f'{project.name}-practice', start, runs, args.copies, project.danger, project.failure,
                              project.mirror, begin, args.at_once, tell)
    except BaseException:
        world.clean(snapshots=False)
        raise
    else:
        world.clean()
    finally:
        world.close()
    store.note(name, 'result', json.dumps(bars))
    project.learn(score, bars)
    say(args, f'{len(bars)} bars, kept in {project.folder / "learned.json"}')


def do_hunt(args, project, store):
    from .virtax_world import VirtaxWorld
    for n in range(args.first, args.first + args.hunts):
        name = f'{args.name}-{n}'
        if store.note(name, 'result'):
            continue
        # What a hunt begins with is fixed. If it is broken off, it goes on with the same.
        plan = store.note(name, 'plan')
        if not plan:
            plan = store.note(name, 'plan', json.dumps([args.copies, *(([], []) if args.plain else project.score())]))
        copies, score, bars = json.loads(plan)
        world, begun = VirtaxWorld(project, name, args.flying), time.perf_counter()
        world.judge(score)
        try:
            world.clean(snapshots=False)            # a hunt that was broken off may have left machines behind
            odds, passed = 1.0, 0

            def tell(round_, runs):
                nonlocal odds, passed
                passed += 1
                odds *= round_.reached / round_.copies
                bar = ('failed' if round_.bar is None else f'{project.danger} {round_.bar:g}' if isinstance(project.danger, str) else
                       f'risk {one_in(math.exp(round_.bar))}')
                say(args, f'{name}  round {passed:2}  {bar:>18}  {round_.reached:4} of {round_.copies}  {one_in(odds)}')
            result = hunt(world, store, name, bars, copies, args.at_once, tell)
            took = time.perf_counter() - begun
            store.note(name, 'result', json.dumps({'odds': result.odds, 'steps': result.steps, 'seconds': took,
                                                   'rounds': [vars(r) for r in result.rounds]}))
            say(args, f'{name}  {one_in(result.odds)}  in {took / 60:.1f} minutes, {result.steps:,} steps')
            for what, times in world.spent.items():
                say(args, f'    {what:16} {len(times):5} times, {statistics.median(times):6.3f} s as a rule, {max(times):6.2f} s at most')
        except BaseException:
            world.clean(snapshots=False)            # the same command goes on from its snapshots
            raise
        else:
            world.clean()
        finally:
            world.close()
    do_show(args, project, store)


def do_show(args, project, store):
    if args.into:
        args.into.mkdir(exist_ok=True)
        store.small(args.into / file_of(project), flights=3)
    found = []
    for name in sorted(store.hunts(), key=by_number):
        of, _, number = name.rpartition('-')
        said = store.note(name, 'result')
        if said and number.isdigit() and of == args.name:
            said = json.loads(said)
            found.append((Result(name, [Round(**r) for r in said['rounds']], said['steps']), said))
    mean, off = average([r for r, _ in found]) if found else (None, math.inf)
    if args.json:
        return print(json.dumps({'project': project.name, 'print': project.print(BUILD), 'odds': mean,
                                 'off': off if off < math.inf else None, 'hunts': [{'hunt': r.hunt, **said} for r, said in found]}))
    if not found:
        return print('no hunt is over yet')
    for r, said in found:
        print(f"{r.hunt:16} {one_in(r.odds):>18}   {len(r.rounds):2} rounds, {said['seconds'] / 60:5.1f} minutes")
    print(f"{args.name}: {one_in(mean)}" + (f', give or take {100 * off / mean:.0f}%' if 0 < off < math.inf else '')
          + (f'. Exactly it is {project.exact}.' if project.exact else ''))
    failed = next((run for r, _ in found for run in store.runs(r.hunt) if run.end == 'failed' and run.rows), None)
    if failed:
        print(f'To have a failure again: nearmiss replay {project.folder} {failed.name}'
              + (f' --runs {args.runs}' if args.runs != Path('runs') else ''))


def written_down(args, project, store):
    """The run that was asked for, from its file or from the hunt that it was a part of."""
    if args.run is None:
        raise SystemExit('which run? nearmiss show names one')
    if args.run.endswith('.json'):
        return json.loads(Path(args.run).read_text())
    return write_down(store.runs(store.hunt_of(args.run)), args.run, project.print(BUILD))


def do_replay(args, project, store):
    from .virtax_world import VirtaxWorld
    said = written_down(args, project, store)
    say(args, f"{said['run']} {said['end']} after {said['step']} steps, with the luck of {len(said['luck']) + 1} names. "
              'Here it comes again, in a fresh machine ...')
    world = VirtaxWorld(project, 'replay', flying=args.flying)
    try:
        world.clean()
        run = again(world, said)
    finally:
        world.clean()
        world.close()
    apart = compare(said, run)
    if apart is not None:
        say(args, f'It parts at step {apart}, and {run.end} after {run.step} steps')
        if project.print(BUILD) != said['print']:
            return say(args, 'That may well be, because something in this system is different from the one it happened to')
        raise SystemExit('That must not be: it is the very same system')
    say(args, f"The same to the last digit: {len(said['rows']) * len(said['names']):,} numbers compared")
    if run.end == 'failed' and not args.run.endswith('.json'):
        kept = project.folder / 'crashes' / f"{said['run']}.json"
        kept.parent.mkdir(exist_ok=True)
        kept.write_text(json.dumps(said, separators=(',', ':')).replace('],[', '],\n['))
        say(args, f'Kept in {kept}')


def do_chance(args, project, store):
    from .last_chance import last_chance
    from .virtax_world import VirtaxWorld
    if not project.rescue:
        raise SystemExit(f'{project.name} does not say what could save a run: give it a rescue in its nearmiss.toml')
    said = written_down(args, project, store)
    world, end = VirtaxWorld(project, 'chance', flying=args.flying), said['step']
    try:
        world.clean()
        tries = last_chance(world, said, project.rescue, tell=lambda one: say(
            args, f"told {project.rescue} {end - one.step:3} steps before the failure, it {one.run.end} after {one.run.step} steps"))
    finally:
        world.clean()
        world.close()
    good = [one.step for one in tries if one.saved]
    if args.json:
        print(json.dumps({'run': said['run'], 'rescue': project.rescue, 'failed': end, 'last': good[-1] if good else None,
                          'tries': [[one.step, one.run.end, one.run.step] for one in tries]}))
    elif good:
        print(f'The last chance was {end - good[-1]} steps before the failure, at step {good[-1]} of {end}')
    else:
        print(f'{project.rescue} did not help at any of the moments that were tried')


def do_clean(args, project, store):
    from .virtax_world import VirtaxWorld
    world = VirtaxWorld(project, '')
    del world.label['hunt']
    world.clean()
    world.close()
    for name in store.hunts():
        if not store.note(name, 'result'):
            store.drop(name)                        # its snapshots are gone, so it cannot go on


def say(args, text):
    if not args.json:
        print(text, flush=True)


def one_in(odds):
    return f'1 in {max(1, 1 / odds):,.0f}' if odds else 'never seen'       # a learned risk may come out above 1


if __name__ == '__main__':
    main()
