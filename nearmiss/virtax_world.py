"""The world on virtax: every run is a virtual machine of its own, started from the snapshot that its parent left behind.

A snapshot holds a whole machine at one instant: its memory, its processor and its disk, with every program in the middle of
what it was doing. This file is the only one that knows virtax.
"""

import json
import threading
import time
from base64 import b64decode
from collections import defaultdict
from contextlib import contextmanager

import virtax

from .hunt import Run, luck_of
from .project import BUILD

CONTROL = '/run/nearmiss/control'
WAITS = 'until [ -e /nearmiss/config.json ]; do sleep 0.02; done; exec /nearmiss/agent /nearmiss/config.json'


class Broken(Exception):
    """Something other than the project went wrong with a run. The run can be had again: its name decides its luck."""


class VirtaxWorld:
    def __init__(self, project, hunt, flying=8, patience=300):
        self.project, self.score, self.patience = project, [], patience
        self.label = {'nearmiss': project.name, 'hunt': hunt}
        self.client = virtax.Client()
        self.air = threading.BoundedSemaphore(flying)    # how many runs may use a processor at once
        self.spent, self.lock = defaultdict(list), threading.Lock()

    # what a hunt asks for

    def judge(self, score):
        """How to work out the score of a moment from here on. See luck.py."""
        self.score = score

    def ready(self, name):
        """A fresh machine with the project's programs in it, once they stand still at their first step."""
        disk = self.client.disk.copy(self._image(), name=name, labels=self.label, wait=True)
        machine = self._start(virtax.FromOci(disk=disk), name, cpus=1, memory=self.project.bytes,
                              command=['sh', '-c', WAITS], user='root')
        try:
            for path, (contents, mode) in self.project.contents(BUILD).items():
                self.client.fs.write(machine, path, contents, mode=mode, user='root')
            self.client.fs.write(machine, '/nearmiss/config.json', self.project.config(luck_of(name)), user='root')
            return self._run(machine, name, '', {'do': 'wait'}, keep=True)
        except Broken as why:
            raise Broken(f'{why}. The machine said:\n{self._log(machine)}') from why
        finally:
            self._away(machine)

    def fly(self, name, parent, bar, keep, until=None, luck=None, say=''):
        """A copy of PARENT that goes on with new luck: its own, or that of LUCK, a list of (name, from which step on). Until the
        first of those steps it keeps the luck it had. SAY is something to tell the world on the way."""
        turns = [{'name': n, 'from': step} for n, step in ([(luck_of(name), parent.step)] if luck is None else luck)]
        order = {'do': 'go', 'luck': turns, 'failure': self.project.failure, 'finished': self.project.finished,
                 'score': self.score, 'bar': bar, 'until': until, 'say': say}
        for left in reversed(range(3)):
            try:
                machine = self._copy(parent.snapshot, name)
                try:
                    return self._run(machine, name, parent.name, order, keep)
                finally:
                    self._away(machine)
            except (Broken, virtax.VirtaxError) as why:
                if not left:
                    raise
                print(f'{name}: {why}; once more', flush=True)

    def forget(self, snapshot):
        self._patiently(lambda: self.client.point.remove(snapshot))

    def clean(self, snapshots=True):
        """Removes everything this hunt has left on the cluster. Without its snapshots, a hunt that is not over cannot go on."""
        for machine in self.client.machine.list(labels=self.label):
            self._away(machine)
        for snapshot in self.client.point.list(labels=self.label) if snapshots else ():
            self.forget(snapshot.id)
        for disk in self.client.disk.list(labels=self.label, frozen=False):
            self._patiently(lambda: self.client.disk.remove(disk))

    # how it is done

    def _run(self, machine, name, parent, order, keep):
        with self.air, self._timed('fly'):
            begun = time.perf_counter()
            said = self._ask(machine, order)
            seconds = time.perf_counter() - begun
        if said['end'] in ('died', 'refused'):
            raise Broken(f"it {said['end']}: {said['error']}")
        snapshot = self._snapshot(machine, name) if keep and said['end'] in ('ready', 'bar', 'until') else None
        return Run(name, parent, said['end'], said['step'], said['score'], tuple(said['names']), b64decode(said['rows'] or ''),
                   snapshot, said['drawn'], seconds)

    def _snapshot(self, machine, name):
        with self._timed('snapshot'):
            point, until = self.client.machine.capture(machine, name=name, labels=self.label), time.monotonic() + self.patience
            while not point.ready and point.failed is None and time.monotonic() < until:
                time.sleep(0.05)
                point = self.client.point.get(point.id)
        if not point.ready:                             # when its storage is full, virtax waits for room, for as long as it takes
            why = point.failed or self.client.machine.get(machine).waiting
            self.forget(point.id)
            raise Broken(f'no snapshot: {why}')
        return point.id

    def _copy(self, snapshot, name):
        with self._timed('copy the disk'):
            start = self.client.image.point(snapshot)
        with self._timed('start the copy'):
            return self._start(start, name)

    def _start(self, start, name, **given):
        """A new machine, once it runs. virtax would wait for one that never does, so after a minute we stop it."""
        def give_up():
            for machine in self.client.machine.list(name=name, labels=self.label):
                self.client.machine.stop(machine, force=True)
        late = threading.Timer(60, give_up)
        late.start()
        try:
            arrival = self.client.machine.create(start, name=name, labels=self.label, wait=True, **given)
        finally:
            late.cancel()
        if isinstance(arrival, virtax.Arrived):
            return arrival.machine
        for machine in self.client.machine.list(name=name, labels=self.label):
            self._away(machine)
        raise Broken(f'the machine did not start within a minute: {arrival}')

    def _ask(self, machine, order):
        """Gives the agent in the machine an order, over virtax's own line into it, and waits for its report.

        A machine that has only just been started has no agent yet, or is too busy starting its programs to answer. So to hear
        that it is ready we ask as often as it takes: the report stays there until the next order."""
        begun, waits = time.monotonic(), order['do'] == 'wait'
        while True:
            try:
                with self.client.inside.tunnel(machine, socket=CONTROL) as line:
                    late = threading.Timer(min(60, self.patience) if waits else self.patience, line.close)
                    late.start()
                    try:
                        line.send(virtax.Chunk(bytes=json.dumps(order).encode()))
                        return json.loads(b''.join(piece.bytes for piece in line))
                    finally:
                        late.cancel()
            except (virtax.VirtaxError, json.JSONDecodeError) as why:
                took = time.monotonic() - begun
                if not waits or took > self.patience:
                    raise Broken(f'no report after {took:.0f} s ({why})') from why
                time.sleep(0.05)

    def _log(self, machine):
        """The last lines that the machine's programs wrote."""
        with self.client.inside.logs(machine, tail=30) as said:
            return '\n'.join(line.line.rstrip() for line in said)

    def _away(self, machine):
        with self._timed('remove'):
            self._patiently(lambda: self.client.machine.stop(machine, force=True, wait=True))
            self._patiently(lambda: self.client.machine.remove(machine, disks='all'))

    def _image(self):
        """The image's disk, fetched once and then kept. Machines boot from copies of it, which take no time."""
        name = 'nearmiss-image-' + ''.join(c if c.isalnum() else '-' for c in self.project.image.lower())
        kept = [d for d in self.client.disk.list(name=name) if d.name == name]
        return self.client.disk.ready(kept[0]) if kept else self.client.disk.from_image(self.project.image, name=name, wait=True)

    @staticmethod
    def _patiently(act, seconds=20):
        """Does it again for a while when the cluster is still busy with the thing. What is gone already is fine."""
        until = time.monotonic() + seconds
        while True:
            try:
                return act()
            except virtax.Missing:
                return None
            except virtax.Conflict:
                if time.monotonic() > until:
                    raise
                time.sleep(0.2)

    @contextmanager
    def _timed(self, what):
        begun = time.perf_counter()
        yield
        with self.lock:
            self.spent[what].append(time.perf_counter() - begun)

    def close(self):
        self.client.close()
