#!/bin/sh
# Starts the autopilot with its simulator, the program that steers the drone, and the street.

# A rehearsal first, at the pace of a real drone, which brings everything that PX4 reads into memory. The real start then never
# waits for a disk, which takes a different time on every computer. So a drone with the same luck always takes off the same way.
export XDG_DATA_HOME=/run/nearmiss/px4     # where PX4 keeps its files: in memory
env -u LD_PRELOAD PX4_SIM_SPEED_FACTOR=1 /opt/px4/bin/px4 -d > /dev/null 2>&1 &
until [ -e /run/nearmiss/started ]; do sleep 0.1; done
sleep 1
kill -9 $!
wait
cat /nearmiss/* > /dev/null
rm -rf /run/nearmiss/px4 /run/nearmiss/started /tmp/px4*

/opt/px4/bin/px4 -d &
/nearmiss/navigator &
/nearmiss/street &
wait
