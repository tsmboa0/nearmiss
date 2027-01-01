"""Draws docs/hunts.svg out of results/:  python docs/hunts.py"""

import json
import math
from pathlib import Path

from nearmiss.hunt import Result, Round, average
from nearmiss.store import Store

HERE = Path(__file__).parent
INK, SOFT, GRID = '#191919', '#666666', '#e4e4e4'
BEFORE, AFTER, KNOWN = '#f47230', '#257de0', '#8a8a8a'
ROWS = [('queue', 'the queue, with odds that are known', KNOWN),
        ('drone', 'a program steers, PX4 1.18.0', BEFORE), ('drone-fixed', 'a program steers, with the fix', AFTER),
        ('drone-auto', 'PX4 flies by itself, PX4 1.18.0', BEFORE), ('drone-auto-fixed', 'PX4 flies by itself, with the fix', AFTER)]
LEFT, RIGHT, TOP, HIGH, R = 250, 930, 74, 78, 4.0       # where the dots are, how high a row is, and how big a dot
LOW, MOST = 4, 8.6                                      # from 1 in 10 to the 4th on


def results(project):
    """The odds of all hunts for a project that are kept in results/."""
    found = []
    for path in sorted((HERE.parent / 'results').glob(f'{project}-' + '?' * 12 + '.db')):
        store = Store(path)
        said = [json.loads(store.note(name, 'result')) for name in store.hunts()]
        found += [Result('', [Round(**r) for r in one['rounds']], one['steps']) for one in said]
        store.close()
    return found


def across(odds):
    return LEFT + (-math.log10(odds) - LOW) / (MOST - LOW) * (RIGHT - LEFT)


def swarm(xs):
    """How far above or below the middle of its row each dot goes, so that none covers another."""
    placed = []
    for x in sorted(xs):
        tries = sorted((side * n * 1.5 for n in range(40) for side in (1, -1)), key=abs)
        placed.append((x, next((y for y in tries if all((x - a) ** 2 + (y - b) ** 2 >= (2 * R + 1) ** 2 for a, b in placed)), 0)))
    return placed


def text(x, y, said, size=14, fill=INK, anchor='start', weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{said}</text>'


def one_in(odds):
    n = 1 / odds
    return f'1 in {n / 1e6:.1f} million' if n >= 1e6 else f'1 in {round(n, -3):,.0f}'


def draw():
    rows = [(label, color, project, found) for project, label, color in ROWS if (found := results(project))]
    high = TOP + HIGH * len(rows) + 30
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {high}" font-family="system-ui, -apple-system, Segoe UI, sans-serif">',
           f'<rect width="960" height="{high}" rx="8" fill="#ffffff"/>',
           text(24, 34, 'How often it happens, by every single hunt', 17, weight=600),
           text(24, 54, 'Every dot is a hunt of up to 1,000 virtual machines. The black line is the average of all hunts in its row.', 13, SOFT)]
    bottom = TOP + HIGH * len(rows)
    for power in range(LOW, 9):
        x = across(10.0 ** -power)
        label = f'1 in {10 ** power:,}' if power < 6 else f'1 in {10 ** (power - 6)} million'
        out += [f'<line x1="{x:.1f}" y1="{TOP}" x2="{x:.1f}" y2="{bottom}" stroke="{GRID}"/>', text(x, bottom + 20, label, 12, SOFT, 'middle')]
    for n, (label, color, project, found) in enumerate(rows):
        y = TOP + HIGH * (n + 0.5)
        seen = [r.odds for r in found if r.odds]
        mean, off = average(found)
        first, rest = label.split(', ')
        out += [text(24, y - 2, first, 14), text(24, y + 16, rest, 13, SOFT)]
        out += [f'<circle cx="{x:.1f}" cy="{y + dy:.1f}" r="{R}" fill="{color}"/>' for x, dy in swarm([across(o) for o in seen])]
        at = across(mean)
        out += [f'<line x1="{at:.1f}" y1="{y - 27}" x2="{at:.1f}" y2="{y + 27}" stroke="{INK}" stroke-width="2"/>',
                text(at - 6, y - 23, one_in(mean), 13, INK, 'end', 600)]
        if len(seen) < len(found):
            out.append(text(RIGHT, y + 30, f'{len(found) - len(seen)} of {len(found)} hunts saw no crash', 12, SOFT, 'end'))
    (HERE / 'hunts.svg').write_text('\n'.join([*out, '</svg>']) + '\n')


if __name__ == '__main__':
    draw()
