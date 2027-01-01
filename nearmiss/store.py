"""Keeps every run in one SQLite file, the moment it is over. So a hunt that is broken off can go on where it was."""

import sqlite3
import threading
import zlib

from .hunt import Run

TABLES = '''
create table if not exists runs (
    name text primary key, hunt text not null, round integer not null, parent text not null, end text not null,
    step integer not null, score real, names text not null, rows blob not null, snapshot text, drawn text not null,
    seconds real not null, at text not null default current_timestamp);
create index if not exists runs_of_a_hunt on runs (hunt, round);
create table if not exists notes (hunt text not null, key text not null, value text not null, primary key (hunt, key));
'''


class Store:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute('pragma journal_mode = wal')
        self.db.executescript(TABLES)

    def add(self, hunt, round_, run):
        with self.lock:
            self.db.execute('insert into runs (name, hunt, round, parent, end, step, score, names, rows, snapshot, drawn, seconds) '
                            'values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                            (run.name, hunt, round_, run.parent, run.end, run.step, run.score, ' '.join(run.names),
                             zlib.compress(run.rows), run.snapshot, str(run.drawn), run.seconds))
        return run

    def runs(self, hunt):
        """The runs of a hunt, in the order of their names."""
        with self.lock:
            rows = self.db.execute('select name, parent, end, step, score, names, rows, snapshot, drawn, seconds from runs '
                                   'where hunt = ? order by round, name', (hunt,)).fetchall()
        return [Run(name, parent, end, step, score, tuple(names.split()), zlib.decompress(rows), snapshot, int(drawn), seconds)
                for name, parent, end, step, score, names, rows, snapshot, drawn, seconds in rows]

    def take_in(self, path):
        """Adds what another file has, such as the hunts that were done on another computer."""
        with self.lock:
            self.db.execute('attach ? as other', (str(path),))
            for table in 'runs', 'notes':
                self.db.execute(f'insert or ignore into {table} select * from other.{table}')
            self.db.execute('detach other')

    def drop(self, hunt):
        """Forgets a hunt that was broken off."""
        with self.lock:
            self.db.execute('delete from runs where hunt = ?', (hunt,))
            self.db.execute('delete from notes where hunt = ?', (hunt,))

    def hunts(self):
        with self.lock:
            return [hunt for hunt, in self.db.execute('select hunt from runs group by hunt order by min(rowid)')]

    def hunt_of(self, run):
        """The hunt that a run belongs to."""
        with self.lock:
            found = self.db.execute('select hunt from runs where name = ?', (run,)).fetchone()
        if not found:
            raise SystemExit(f'there is no run called {run}')
        return found[0]

    def note(self, hunt, key, value=None):
        """Reads what was noted about a hunt, or notes it."""
        with self.lock:
            if value is not None:
                self.db.execute('insert or replace into notes values (?, ?, ?)', (hunt, key, value))
                return value
            found = self.db.execute('select value from notes where hunt = ? and key = ?', (hunt, key)).fetchone()
            return found and found[0]

    def close(self):
        self.db.close()
