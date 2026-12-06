#!/bin/sh
# Build the patched Tracktion Engine tree ("the fork") under build/tracktion_fork.
#
#   sh daw_bench/tracktion_patches/apply.sh [path-to-tracktion_engine-clone]
#
# The fork is the pinned upstream commit plus the patches in this directory, applied
# in order on a branch named feature/agent_daw. JUCE is not cloned again: the fork
# links to the JUCE submodule of the upstream clone. Point the probes at it with
#   -DTRACKTION_ENGINE_DIR=$PWD/build/tracktion_fork
set -e

BASE=e42d82f06e553771477eabd1dd0d561fe2cbe573
UPSTREAM="${1:-$HOME/Documents/third_party/tracktion_engine}"
HERE="$(cd "$(dirname "$0")" && pwd)"
FORK="$(cd "$HERE/../.." && pwd)/build/tracktion_fork"

if [ -d "$FORK" ]; then
    echo "apply.sh: $FORK already exists; delete it to rebuild the fork" >&2
    exit 1
fi

git clone --quiet "$UPSTREAM" "$FORK"
git -C "$FORK" checkout --quiet -b feature/agent_daw "$BASE"
rmdir "$FORK/modules/juce"
ln -s "$UPSTREAM/modules/juce" "$FORK/modules/juce"
git -C "$FORK" am --quiet "$HERE"/*.patch
git -C "$FORK" log --oneline "$BASE..HEAD"
