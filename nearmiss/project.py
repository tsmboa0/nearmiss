"""Reads a project: a folder whose nearmiss.toml says how to start a system, where its chance comes in, and when it has failed."""

import hashlib
import json
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

BUILD = Path(__file__).parent.parent / 'build'         # what make has built
UNITS = {'M': 2**20, 'G': 2**30}


@dataclass(frozen=True)
class Project:
    name: str
    image: str                                          # a public image with the system in it
    start: list[str]                                    # the command that starts it
    failure: str                                        # such as "wall <= 0"
    finished: str                                       # when a run is over and nothing happened
    danger: str | list[str]                             # a number that rises towards a failure, or the ones to learn that from
    memory: str = '256M'
    files: dict[str, str] = field(default_factory=dict)  # what to put into the machine: path there = path here
    env: dict[str, str] = field(default_factory=dict)
    mirror: bool = False                                # a run with the sign of all those numbers turned round is as likely
    dice: int = 1                                       # how many random numbers the world gets for every step
    rand: bool = False                                  # answer the programs' own calls to rand() as well
    last: str = ''                                      # the thread that moves the world, if it doesn't wait for its answer
    bars: list[float] = field(default_factory=list)     # where to copy, if that is not for a practice hunt to find out
    exact: str = ''                                     # the true odds, where mathematics knows them
    rescue: str = ''                                    # what to tell the world to save a run, such as a setting to change
    folders: tuple[Path, ...] = ()                      # its own, and then those of the projects that it is like

    @classmethod
    def read(cls, folder):
        folder = Path(folder)
        with open(folder / 'nearmiss.toml', 'rb') as file:
            said = tomllib.load(file)
        unknown = said.keys() - cls.__dataclass_fields__.keys() - {'like'}
        if unknown:
            raise ValueError(f"{folder / 'nearmiss.toml'}: nobody knows what {', '.join(sorted(unknown))} means")
        if 'like' not in said:
            return cls(folders=(folder,), **said)
        other = cls.read(folder / said.pop('like'))     # the same as this one, except for what is said here
        for table in 'files', 'env':
            said[table] = {**getattr(other, table), **said.get(table, {})}
        return replace(other, folders=(folder, *other.folders), **said)

    @property
    def folder(self):
        return self.folders[0]

    @property
    def bytes(self):
        """The memory of its machines."""
        return int(self.memory[:-1]) * UNITS[self.memory[-1]]

    def score(self):
        """How to work out the danger of a moment, see luck.py, and the bars."""
        if isinstance(self.danger, str):
            return [{'name': 'score', 'on': [self.danger], 'lines': [[0, 1]]}], self.bars
        try:
            said = json.loads((self.folder / 'learned.json').read_text())
        except FileNotFoundError:
            raise SystemExit(f'{self.name} has not practiced yet: run nearmiss practice {self.folder}') from None
        if said['for'] != self._learned_for():
            raise SystemExit(f'{self.name} has changed since it practiced: run nearmiss practice {self.folder} again')
        return said['score'], said['bars']

    def begin(self):
        """The score to begin a practice with: what the project that this one is like has learned, if there is one."""
        for folder in self.folders[1:]:
            if (folder / 'learned.json').exists():
                said = json.loads((folder / 'learned.json').read_text())
                if [said['for'][key] for key in ('failure', 'danger')] == [self.failure, self.danger]:
                    return said['score']
        return None

    def learn(self, score, bars):
        """Keeps what a practice hunt has found out. From here on it is fixed."""
        sums = ',\n    '.join(map(json.dumps, score))
        (self.folder / 'learned.json').write_text(
            f'{{"for": {json.dumps(self._learned_for())},\n "score": [\n    {sums}],\n "bars": {json.dumps(bars)}}}\n')

    def _learned_for(self):
        return {'failure': self.failure, 'finished': self.finished, 'danger': self.danger, 'mirror': self.mirror, 'env': self.env}

    def contents(self, build):
        """Every file that goes into the machine. A path is looked for in the project's folders, then among what was built."""
        found = {}
        for there, here in {'/nearmiss/agent': 'agent', '/nearmiss/preload.so': 'preload.so', **self.files}.items():
            path = next((folder / here for folder in (*self.folders, Path(build)) if (folder / here).is_file()), None)
            if path is None:
                raise SystemExit(f'{here} is neither in {self.folder} nor in {build}: it has to be built first, see README.md')
            found[there] = path.read_bytes(), 0o755 if path.stat().st_mode & 0o100 else 0o644
        return found

    def config(self, luck):
        """What the agent in the machine needs to know. LUCK names the luck its programs have until their first step."""
        return json.dumps({'start': self.start, 'env': self.env, 'dice': self.dice, 'rand': self.rand, 'last': self.last,
                           'luck': luck}, sort_keys=True).encode()

    def print(self, build):
        """A short sum of everything that decides how a run goes. The runs of one print can be counted together."""
        sum_ = hashlib.sha256(json.dumps([self.image, self.memory, self.failure, self.finished]).encode() + self.config(''))
        for there, (bytes_, mode) in sorted(self.contents(build).items()):
            sum_.update(f'{there} {mode} {len(bytes_)} '.encode() + bytes_)
        return sum_.hexdigest()[:12]
