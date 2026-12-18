#!/bin/bash
# macOS/Linux counterpart of unittest_with_timeout.bat: the shared entry point
# of the run_*_tests.sh commands. Runs unittest_with_timeout.py offscreen on
# the project's uv .venv (FMAN_PYTHON wins when set).
set -uo pipefail

TOOLS_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# A caller's own venv (such as the Tickets Watcher's) must not leak into the
# child processes; fman's tests run on the project .venv.
unset VIRTUAL_ENV
PYTHON=${FMAN_PYTHON:-$TOOLS_DIR/../.venv/bin/python}
if [[ ! -x "$PYTHON" ]]; then
	echo "ERROR: no .venv python at $PYTHON - run: uv sync" >&2
	exit 1
fi
export QT_QPA_PLATFORM=offscreen
exec "$PYTHON" "$TOOLS_DIR/unittest_with_timeout.py" "$@"
