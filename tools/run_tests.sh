#!/bin/bash
# macOS/Linux counterpart of run_tests.bat: the whole fman_unittest suite.
# The phases live in run_tests.py, which streams the output, saves all of it
# to tmp/run_tests.log and ends with a summary of what failed.
set -uo pipefail

TOOLS_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
unset VIRTUAL_ENV
PYTHON=${FMAN_PYTHON:-$TOOLS_DIR/../.venv/bin/python}
if [[ ! -x "$PYTHON" ]]; then
	echo "ERROR: no .venv python at $PYTHON - run: uv sync" >&2
	exit 1
fi
exec "$PYTHON" "$TOOLS_DIR/run_tests.py"
