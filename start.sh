#!/bin/bash
# macOS/Linux counterpart of start.bat: sync .venv, then run fman from source.
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
# uv warns about an unrelated active venv; only the project's .venv matters.
unset VIRTUAL_ENV

if ! command -v uv >/dev/null; then
	echo "ERROR: uv is not installed or not in PATH" >&2
	echo "See https://docs.astral.sh/uv/getting-started/installation/" >&2
	exit 1
fi
# The sync also validates URL dependencies over the network; if it fails, start anyway.
uv sync --quiet || echo "WARNING: uv sync failed, starting with the existing .venv" >&2
exec uv run --no-sync python build.py run
