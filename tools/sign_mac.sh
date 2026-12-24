#!/bin/bash
set -euo pipefail

# Sign, notarize and staple one .app or .dmg via release-tool's mac-sign.
# Usage: sign_mac.sh <path> [mac-sign options]

if [[ $# -lt 1 ]]; then
    echo "ERROR: no app or dmg path given." >&2
    echo "Usage: sign_mac.sh <path> [mac-sign options]" >&2
    exit 1
fi
if [[ ! -e "$1" ]]; then
    echo "ERROR: app or dmg not found: $1" >&2
    exit 1
fi

file_path=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
tools_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=release_tool_dir.sh
source "$tools_dir/release_tool_dir.sh"
find_release_tool_dir "$tools_dir/.."

cd "$RELEASE_TOOL_DIR"
uv run python -m release_tool mac-sign "$file_path" "${@:2}"
echo "Signed: $file_path"
