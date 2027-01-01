"""Draws docs/hunts.svg out of results/:  python docs/hunts.py"""

import json
import math
from pathlib import Path

from nearmiss.hunt import Result, Round, average
from nearmiss.store import Store

HERE = Path(__file__).parent
INK, SOFT, GRID = '#191919', '#666666', '#e6e6e6'
ROWS = [('queue', 'The queue', 'exactly 1 in 2,097,151', '#8a8a8a'),
        ('drone', 'A program steers', 'PX4 1.18.0', '#f47230'), ('drone-fixed', '', 'with the fix', '#257de0'),
        ('drone-auto', 'PX4 flies by itself', 'PX4 1.18.0', '#f47230'), ('drone-auto-fixed', '', 'with the fix', '#257de0')]
WIDE, LEFT, RIGHT, TOP, HIGH, R = 960, 200, 740, 84, 66, 3.2     # where the dots are, how high a row is, how big a dot


def results(project):
    """The results of all hunts for a project that are kept in results/."""
    found = []
    for path in sorted((HERE.parent / 'results').glob(f'{project}-' + '?' * 12 + '.db')):
        store = Store(path)
        said = [json.loads(store.note(name, 'result')) for name in store.hunts()]
        found += [Result('', [Round(**r) for r in one['rounds']], one['steps']) for one in said]
        store.close()
    return found


def swarm(xs):
    """Every dot beside the others, as near to the middle of its row as it gets."""
    placed = []
    for x in sorted(xs):
        ways = sorted((side * n for n in range(200) for side in (1, -1)), key=abs)
        placed.append((x, next(y for y in ways if all((x - a) ** 2 + (y - b) ** 2 >= (2 * R + 0.8) ** 2 for a, b in placed[-60:]))))
    return placed


def text(x, y, said, size=14, fill=INK, anchor='start', weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{said}</text>'


def one_in(odds):
    n = 1 / odds
    return f'1 in {n / 1e6:.1f} million' if n >= 1e6 else f'1 in {round(n, -3):,.0f}'


def draw():
    rows = [(row, found) for row in ROWS if (found := results(row[0]))]
    seen = [-math.log10(r.odds) for _, found in rows for r in found if r.odds]
    low, most = math.floor(min(seen) * 2) / 2, math.ceil(max(seen) * 2) / 2
    bottom = TOP + HIGH * len(rows)

    def across(odds):
        return LEFT + (-math.log10(odds) - low) / (most - low) * (RIGHT - LEFT)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDE} {bottom + 34}" '
           'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
           f'<rect width="{WIDE}" height="{bottom + 34}" rx="8" fill="#ffffff"/>',
           text(24, 34, 'How often it happens: what every single hunt says, and all of them together', 17, weight=600),
           text(24, 56, 'Each dot is a hunt, and each hunt about a thousand virtual machines. The black lines are the averages.', 13, SOFT)]
    for power in range(math.ceil(low), math.floor(most) + 1):
        x = across(10.0 ** -power)
        out += [f'<line x1="{x:.1f}" y1="{TOP}" x2="{x:.1f}" y2="{bottom}" stroke="{GRID}"/>',
                text(x, bottom + 20, f'1 in {10 ** power:,}' if power < 6 else f'1 in {10 ** (power - 6)} million', 12, SOFT, 'middle')]
    for n, ((_, title, what, color), found) in enumerate(rows):
        y, (mean, off) = TOP + HIGH * (n + 0.5), average(found)
        out += [text(24, y - 3, title, 14, weight=600), text(24, y + 15, what, 13, SOFT)]
        out += [f'<circle cx="{x:.1f}" cy="{y + dy:.1f}" r="{R}" fill="{color}"/>' for x, dy in swarm([across(r.odds) for r in found if r.odds])]
        out += [f'<line x1="{across(mean):.1f}" y1="{y - 24}" x2="{across(mean):.1f}" y2="{y + 24}" stroke="{color_}" stroke-width="{wide}"/>'
                for color_, wide in (('#ffffff', 5), (INK, 2))]
        none = sum(not r.odds for r in found)
        out += [text(WIDE - 24, y - 3, one_in(mean), 14, INK, 'end', 600),
                text(WIDE - 24, y + 15, f'give or take {100 * off / mean:.0f}%, {len(found)} hunts', 12, SOFT, 'end')]
        if none:
            out.append(text(WIDE - 24, y + 30, f'{none} of them saw no crash', 12, SOFT, 'end'))
    (HERE / 'hunts.svg').write_text('\n'.join([*out, '</svg>']) + '\n')


if __name__ == '__main__':
    draw()
