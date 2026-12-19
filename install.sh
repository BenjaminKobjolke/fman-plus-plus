#!/bin/bash
# macOS/Linux counterpart of install.bat: create .venv from uv.lock, then run
# the unit tests.
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
# uv warns about an unrelated active venv; only the project's .venv matters.
unset VIRTUAL_ENV

if ! command -v uv >/dev/null; then
	echo "ERROR: uv is not installed or not in PATH" >&2
	echo "See https://docs.astral.sh/uv/getting-started/installation/" >&2
	exit 1
fi
# fbs Pro is not on PyPI and uv cannot use its URL; see vendor/README.md.
if ! uv run --no-project python tools/fbs_pro.py; then
	echo "ERROR: Failed to download fbs Pro" >&2
	exit 1
fi
if ! uv sync; then
	echo "ERROR: Failed to sync dependencies" >&2
	exit 1
fi
exec tools/run_tests.sh
