#!/bin/bash
# macOS/Linux counterpart of run_core_tests.bat: the Core plugin's own tests.
# Pass a dotted module name to run only that module, for example
# tools/run_core_tests.sh core.tests.fs.test_drives
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
CORE="$ROOT/src/main/resources/base/Plugins/Core"
export PYTHONPATH="$ROOT/src/main/python:$ROOT/src/unittest/python:$CORE"
if [[ $# -gt 0 ]]; then
	echo "Running Core test module: $*"
	exec "$ROOT/tools/unittest_with_timeout.sh" -v "$@"
fi
echo "Running Core test suite: discovering Core tests..."
exec "$ROOT/tools/unittest_with_timeout.sh" discover -v -s "$CORE/core" -t "$CORE"
