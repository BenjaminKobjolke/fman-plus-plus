#!/bin/bash
# macOS/Linux counterpart of run_zip_tests.bat: the 7-Zip and RAR filesystem
# tests, kept apart because they spawn 7-Zip as a real subprocess.
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
CORE="$ROOT/src/main/resources/base/Plugins/Core"
export PYTHONPATH="$ROOT/src/main/python:$ROOT/src/unittest/python"
exec "$ROOT/tools/unittest_with_timeout.sh" discover -v -p "*_test.py" \
	-s "$CORE/core/tests/fs" -t "$CORE"
