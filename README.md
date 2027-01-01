# Nearmiss

**Finds the failure that happens once in a million runs, says how often it happens, and lets you have it again.**

![A drone in a street, and 24 copies of it that have just been made in mid-air](docs/copies.jpg)

*Every drone in this picture is a virtual machine that was copied in mid-flight.*

A drone flies down a street in gusty wind. Its autopilot is [PX4](https://px4.io), which flies real drones. In 200 test flights it never comes near a wall. Nearmiss found a crash anyway, in «MINUTES» minutes, and how rare it is: about **1 in «DRONE»** flights. To see it by flying, you would have to fly for «MONTHS» months, day and night.

The crash led to a weakness in PX4 itself: when the wind asks for more than the drone can give, PX4 spends part of its strength on staying on schedule while it is being blown into the wall. [Ten lines](projects/drone-fixed/px4.patch) change that, and make the crash «TIMES» times as rare.

## How it works

Waiting for a rare crash takes forever, but on the way to every crash there is a near miss, and near misses are not rare. So Nearmiss never waits for a crash. It waits for a near miss, and copies it.

1. One virtual machine on [virtax](https://virtax.dev) takes off, with the autopilot, the program that steers the drone and the simulated world in it. A hundred copies of it fly down the street, each in other wind.
2. When one of them gets into a little trouble, everything in its machine is frozen in mid-air, and virtax takes a snapshot of the whole machine.
3. A hundred new copies start from those snapshots, again in other wind. Most of them recover. Some get into more trouble.
4. Those are copied again, and so on. Every round gets through about one time in four, so ten rounds reach something that happens one time in a million. The shares of all rounds, multiplied, are the odds.

![One hunt as a family tree: 978 virtual machines, ten rounds deep](docs/tree.jpg)

*One real hunt for the drone. Every dot is a virtual machine. The blue ones got through their round and were copied again. The red line leads to one of the 61 crashes.*

The method is called splitting, and it is from 1951: Kahn and Harris used it for particles that get through a wall. It needs one thing that software doesn't normally offer, which is to stop a running system at any moment and go on from there many times. A simulator can perhaps save its own state, but the autopilot, the steering program, their connections and the kernel under them all have theirs. virtax copies the lot, and none of the programs has to know.

## What virtax does here

Ten times a second, the simulated world tells our [agent](agent), which is the first program in every machine, how things are. Then it waits for the answer, which is the next bit of wind. When a flight has reached the bar, the agent doesn't answer. It freezes everything else in the machine and reports that it stands still. That is when Nearmiss asks virtax for the snapshot.

So a copy wakes up as an agent that waits for its next order. It gets the order through virtax, over a tunnel into the machine, with a new name that decides its luck. It answers the world, lets everything go, and PX4 flies on without knowing that it is now one of a hundred.

One hunt for the drone, on one server with 8 processors, with 16 copies on their way at a time:

| what happens | call | times | each takes |
|---|---|---|---|
| A snapshot of a flying machine: memory, processor and disk | `machine.capture` | 205 | 1.5 s |
| A disk for a copy, out of the snapshot | `image.point` | 979 | 0.03 s |
| The copy starts, in the middle of what it was doing | `machine.create` | 979 | 3.6 s |
| The agent in it gets its orders and its luck, lets go, and reports | `inside.tunnel` | 980 | 6.0 s, flight included |
| The machine goes, and its disk with it | `machine.stop`, `machine.remove` | 980 | 1.0 s |

All of it goes through virtax's Python library. Nothing in virtax was changed, and nothing in the copies is asked to restart.

Three things for its makers, which cost us a night and two hangs:

- When the storage pool is down to its reserve, a snapshot waits for room without an end and without an error, and `capture(wait=True)` with it. Why only stands in the machine's `waiting`. Nearmiss looks for itself, gives up after five minutes, and says why.
- `create(wait=True)` has no time limit either. With 64 MiB of memory a machine never starts, and the call never comes back. Nearmiss stops such a machine after a minute, which ends the call.
- A line into a machine (`inside.tunnel`) can break while the machine's programs need all of its processor, as real-time threads do when they start. A report that was on its way is then lost. So our agent keeps each report until the next order, and Nearmiss asks again.

## Is the number right?

An answer like "1 in two million" is easy to get wrong, and nobody can check it by counting. So there is a second project, [`projects/queue`](projects/queue), whose answer is known exactly: a queue that grows to 21 before it is empty, which happens 1 in 2,097,151 times (the gambler's ruin). It goes through the same engine as the drone, and a virtual machine for every copy.

| | chance |
|---|---|
| what mathematics says | 1 in 2,097,151 |
| a hundred hunts on virtax, with 100,000 machines | 1 in 2,096,496, give or take 7% |

That could still be luck. But a copy's luck comes from its name, so the same hundred hunts can be done without any machines, in plain Python. They come out the same, every one of them, in each of their 1,000 rounds and in the number of steps, which is 2,118,673. So no copy ever woke up in a wrong place, and none went on with luck that wasn't its own. That check is [one of the tests](tests/test_hunt.py), and takes seven seconds.

You can have hunts of your own without installing anything: fork this repository, open **Actions**, choose **hunt**, and press **Run workflow**. GitHub's machines each install a virtax of their own, hunt, and put the odds on the summary page. All hunts on this page were done [that way](«RUN»).

The odds are right on average whatever Nearmiss believes about danger, because of three rules. The bars that a run has to reach are fixed before the hunt begins. Every near miss is copied equally often. And a crash counts as having reached every bar. A poor idea of danger only makes the answer less exact.

## How it learns what danger is

For the queue, danger is a number. For a drone it isn't: of two that are equally far off course, one may be drifting back and the other out, into a gust that is still growing. So before the first hunt, Nearmiss practices.

It flies 200 ordinary flights, and from these it guesses where things lead: how unusual would the gusts have to be from here on, for the drone to hit a wall? By that guess it does a hunt for practice, whose flights have seen everything from calm to crash. Now each moment of them is an example of what came after it, and Nearmiss fits the chance of a crash to all of them, as a formula in the drone's place, drift, tilt and gust.

The guess has a blind spot. It is made from flights in which the drone never needs all its strength, so it doesn't know that strength has an end. Judged by what was learned, the same flights teach something better, so Nearmiss goes over them five times. «SPREAD»

## Have the crash again

Every copy gets its luck from its name, and the same luck gives the same flight, to the last digit. So a crash that came out of ten rounds of copies can be written down as eleven names, one for the take-off and one for each round, and flown again from take-off in one go, in a fresh machine, on another computer:

```
$ nearmiss replay projects/drone projects/drone/crashes/drone-1-r10-c033.json
drone-1-r10-c033 failed after 190 steps, with the luck of 11 names. Here it comes again, in a fresh machine ...
The same to the last digit: 2,101 numbers compared
```

The same goes for a whole hunt. We had the first one twice: 1,001 runs in 977 virtual machines, in another order each time, because that is up to the server. Of the 2,436,016 numbers they recorded, not one is different.

This doesn't come by itself. PX4 and the steering program are a few dozen threads that talk over the network, and normally no two flights are alike. What makes them so:

- **One processor for each machine.** Nothing in it ever happens at the same time as something else.
- **The world moves last.** PX4's simulator thread has the lowest priority, and everything else is a real-time thread. So simulated time only goes on once everybody has done what there was to do. Linux has two safety nets that would let the last thread through anyway when the computer is busy; the agent switches both off.
- **Time doesn't come from a clock.** What the other threads see as time is the number of steps that the simulator has done.
- **Luck is handed out.** The wind, and the noise of every simulated sensor, come from the agent, and from a generator that is started from the run's name.
- **Nothing waits for a disk.** PX4 flies once for practice, before the flight that counts, so that all its files are in memory.

`nearmiss check projects/drone` tries all of this out: twins, two lines of copies of copies ten deep, a second take-off, and a line of copies flown again in one go.

## The last chance

For a crash, Nearmiss can also find the last moment at which something could still have prevented it. The crash is flown again, and stands still here and there on its way. At each of these moments, a copy is told what is supposed to help, and flies on in the same gusts. For the drone, that is the permission to lean 60 degrees instead of 45:

```
$ nearmiss chance projects/drone projects/drone/crashes/drone-1-r10-c033.json
...
told MPC_TILTMAX_AIR=60  20 steps before the failure, it finished after 595 steps
told MPC_TILTMAX_AIR=60  10 steps before the failure, it finished after 595 steps
told MPC_TILTMAX_AIR=60   9 steps before the failure, it failed after 190 steps
...
The last chance was 10 steps before the failure, at step 180 of 190
```

A step is a tenth of a second. So one second before the wall, this drone could still be saved.

## What it found in PX4

The drone flies north at 5 metres a second, and has to push forward all the time to hold that speed against the air. It may lean 45 degrees at most, which gives it 9.8 m/s² to push with, in all directions together. When a gust from the side asks for more than that, something has to give.

PX4 shrinks the whole push in proportion ([`PositionControl::_accelerationControl`](https://github.com/PX4/PX4-Autopilot/blob/v1.18.0/src/modules/mc_pos_control/PositionControl/PositionControl.cpp)). So while the drone is being carried into a wall, a part of its strength still goes into keeping its schedule. All 61 crashes of a practice hunt look like this: for the last three seconds the drone leans as far as it may, pushes forward with 3.6 m/s², and has 8.9 of its 9.8 left against the wind.

The fix gives the push across the path first, and what is left goes to the speed. PX4 already has a function for this, `ControlMath::constrainXY`, which it uses for speeds. ArduPilot, the other big autopilot, [does the same](https://github.com/ArduPilot/ardupilot/blob/master/libraries/AP_Math/control.cpp) for pushes. With the fix, the drone falls behind in such a gust, and catches up when it is over.

| | PX4 1.18.0 | with the fix |
|---|---|---|
| chance of a crash | 1 in 456,184 (three hunts) | being hunted |
| the 61 crashes of the first hunt, flown again in the same gusts | 61 crash, the same to the last digit | 1 crashes |

To be sure that it is the fix and nothing else, we also built PX4 without it, in the same way. That one flies exactly like the official one. PX4's own tests of this controller pass with the fix, and so do [two new ones](projects/drone-fixed/px4-tests.patch), of which the first fails without it.

PX4's development version has the same code (looked at on 1 January 2027).

Our drone gets its path from a program outside PX4, which is PX4's offboard mode, and the schedule of that program doesn't wait for the drone. When PX4 flies by itself, the same controller is at work, but PX4 [holds its schedule back](https://github.com/PX4/PX4-Autopilot/blob/v1.18.0/src/lib/motion_planning/PositionSmoothing.cpp) while the drone is off it. The hunt for that is on its way, in [`projects/drone-auto`](projects/drone-auto).

## Try it

You need a Linux server that virtax can run on: Ubuntu 26.04 on x86-64 with `/dev/kvm`, and Docker to build in. [`setup/virtax.sh`](setup/virtax.sh) installs virtax as a cluster of this one server.

```
setup/virtax.sh && . ~/virtax/env.sh
make
pip install -e .

nearmiss hunt projects/queue --hunts 1        # the one with a known answer, 9 minutes on 8 processors
nearmiss hunt projects/drone                  # the drone
nearmiss show projects/drone
nearmiss chance projects/drone RUN            # the last moment at which a flight could still have been saved
```

Everybody's build comes out the same, to the last byte. So the hunts behind the numbers on this page are yours to look into, without virtax: `nearmiss show projects/drone --runs results`. And if you do more hunts on a server of your own, they can be counted together with ours.

## Hunt your own system

A project is a folder with a `nearmiss.toml`. This is the whole of the queue's:

```toml
name     = "queue"
image    = "docker.io/library/busybox:1.37"
files    = { "/nearmiss/queue" = "queue" }
start    = ["/nearmiss/queue"]

failure  = "waiting >= 21"
finished = "waiting <= 0"
danger   = "waiting"                          # the higher this number, the closer to a failure
bars     = [3, 5, 7, 9, 11, 13, 15, 17, 19]
```

Nearmiss can start any public image. Your system needs one place where chance comes in, such as the wind, the next request or a lost packet. There, instead of drawing a random number, it writes a line that says how things are, such as `waiting=3`, to a Unix socket, and reads the random number that comes back. That line is also where a run can stand still and be copied. [`projects/queue/main.go`](projects/queue/main.go) is an example in 30 lines.

If one number doesn't tell how close a failure is, name several, as the drone does: `danger = ["east", "drift", "gust", "lean"]`. Then `nearmiss practice` learns from ordinary runs, and from a practice hunt, how likely a failure is from any moment, and sets the bars by that.

## What is new, and what isn't

Not new: splitting, copying virtual machines, and looking for the last moment to prevent a failure.

New, as far as we can find: splitting whole running computers, with software in them that wasn't written for it, ten copies deep, and getting odds out that can be checked. And the weakness in PX4, with its odds.

All the code here was written for the [virtax holiday hackathon](https://virtax.dev/hackathon), between 31 December 2026 and 2 January 2027. PX4, virtax and NumPy are the work of others.

## Limits

- The odds are those of the simulated world: this wind, this street, this model of a drone. They are good for comparing two versions of the same software, and for finding crashes that are worth a look.
- One hunt says little, because all of its crashes are related. It takes about ten, and their spread says how far off the average may be.
- The system has to ask for its chance step by step. Something that fails because of real time, such as a slow disk, is out of reach.
- It has only run on clusters of a single server so far.
- Nothing here has been tried on a real drone.

## The code

| | |
|---|---|
| [`nearmiss/`](nearmiss) | The hunt, the practice, what it learns, replay and last chance, in Python. Only [`virtax_world.py`](nearmiss/virtax_world.py) knows virtax |
| [`agent/`](agent) | The first program in every machine, in Go: hands out luck, watches for the bar, freezes and releases everything |
| [`preload/`](preload) | 90 lines of C that answer a program's own calls to `rand()`, and put the simulator last |
| [`projects/`](projects) | The queue, the drone, the drone with the fix, and the drone that PX4 flies by itself |
| [`tests/`](tests) | The sums, against problems with known answers, without virtual machines: `make test` |
| [`results/`](results) | The hunts behind the numbers on this page |

Apache-2.0. The patch for PX4 is under PX4's own licence, BSD-3-Clause.
