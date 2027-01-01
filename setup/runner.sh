#!/bin/bash
# Gets one of GitHub's machines ready for Nearmiss.
set -euo pipefail
sudo chmod 666 /dev/kvm
# virtax and the snapshots need room, and these are the largest things here that nobody will miss
docker system prune -af > /dev/null            # what the builds needed
sudo rm -rf /usr/local/lib/android /usr/share/dotnet /opt/ghc /opt/hostedtoolcache/CodeQL /usr/share/swift
df -h / | tail -1
"$(dirname "$0")/virtax.sh"
