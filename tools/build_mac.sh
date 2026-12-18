#!/bin/bash
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT_DIR"

PYTHON=${FMAN_PYTHON:-.venv/bin/python}
LABEL=$("$PYTHON" tools/release/build_number.py label)
if ! TAG_COMMIT=$(git rev-parse "$LABEL^{commit}" 2>/dev/null) || \
	[[ "$TAG_COMMIT" != "$(git rev-parse HEAD)" ]]; then
	echo "ERROR: finish and push the Windows release, then run: git fetch --tags && git checkout $LABEL" >&2
	exit 1
fi

# The freeze holds the build interpreter's architecture; build_impl/mac.py
# names the disk image after it.
ARCH=$("$PYTHON" -c 'import platform; print(platform.machine())')
DMG="target/fman-$ARCH.dmg"
rm -f target/release_version.txt "$DMG.version"
"$PYTHON" build.py release_build
if [[ ! -f "$DMG" ]]; then
	echo "ERROR: build reported success but $DMG is missing." >&2
	exit 1
fi
# github_release_mac.sh uploads only the disk images of this version.
printf '%s\n' "$LABEL" > "$DMG.version"
printf '%s\n' "$LABEL" > target/release_version.txt
