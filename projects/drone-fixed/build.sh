#!/bin/bash
# Builds PX4 with the fix, in the container that PX4's makers build it in. Takes about five minutes, and needs Docker.
#   projects/drone-fixed/build.sh             build/px4-fixed
#   projects/drone-fixed/build.sh unchanged   build/px4-unchanged, to see that nothing but the fix makes the difference
set -euo pipefail
cd "$(dirname "$0")/../.."
VERSION=v1.18.0 WHAT=${1:-fixed} HERE=$PWD
CONTAINER=px4io/px4-dev:$VERSION@sha256:ef21afe21abd09b13b38b2045ceda42eebb73227e6322d00e0d1aa8ad744582d
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

git clone -q --depth 1 --branch $VERSION --recurse-submodules --shallow-submodules -j 8 https://github.com/PX4/PX4-Autopilot.git "$WORK/src"
[ "$WHAT" = unchanged ] || git -C "$WORK/src" apply "$HERE/projects/drone-fixed/px4.patch"
# PX4 writes the date of building into itself. We give it the date of its source, so that everybody gets the same file.
docker run --rm --entrypoint /bin/bash -u "$(id -u):$(id -g)" -e HOME=/tmp -e SOURCE_DATE_EPOCH="$(git -C "$WORK/src" log -1 --format=%ct)" \
	-v "$WORK/src:/src" -w /src "$CONTAINER" -c '
	git config --global --add safe.directory "*"
	make px4_sitl_sih && strip build/px4_sitl_sih/bin/px4'
mkdir -p build && cp "$WORK/src/build/px4_sitl_sih/bin/px4" "build/px4-$WHAT"
