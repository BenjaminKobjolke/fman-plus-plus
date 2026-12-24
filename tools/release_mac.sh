#!/bin/bash
set -euo pipefail

# Attach this Mac's signed disk image to a finished Windows release, in one go:
# pull, check out the release tag, unlock the keychain for notarization, build,
# sign and notarize (build_mac.sh), upload (github_release_mac.sh), and return
# to the branch it started on.
#
# Usage: tools/release_mac.sh [version]    (default: the newest release tag)

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck source=release_tool_dir.sh
source "$ROOT_DIR/tools/release_tool_dir.sh"
START_BRANCH=

newest_release_tag() {
	# sed, not head: head closing the pipe early fails it under pipefail.
	git tag --list --sort=-v:refname | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$' \
		| sed -n 1p || true
}

unlock_keychain() {
	local keychain
	keychain=$(security default-keychain | tr -d ' "')
	# Over SSH the login keychain stays locked even while it is open on the
	# desktop, and notarytool cannot read its stored profile then.
	if ! security show-keychain-info "$keychain" >/dev/null 2>&1; then
		echo "Unlocking $keychain for signing and notarization."
		security unlock-keychain "$keychain"
	fi
}

return_to_start_branch() {
	git -C "$ROOT_DIR" checkout --quiet "$START_BRANCH"
}

main() {
	cd "$ROOT_DIR"
	if ! START_BRANCH=$(git symbolic-ref --quiet --short HEAD); then
		echo "ERROR: check out a branch such as main first, not a detached HEAD." >&2
		exit 1
	fi
	if [[ -n $(git status --porcelain --untracked-files=no) ]]; then
		echo "ERROR: commit or stash your changes first;" \
			"the build checks out the release tag." >&2
		exit 1
	fi
	git pull --ff-only --quiet
	git fetch --tags --quiet
	local label=${1:-$(newest_release_tag)}
	if [[ -z $label ]]; then
		echo "ERROR: no release tag such as 1.10.0 found." >&2
		exit 1
	fi
	# Resolved here: an older tag's checkout may lack release_tool_dir.sh.
	find_release_tool_dir "$ROOT_DIR"
	unlock_keychain

	echo "Building and attaching the Mac release for $label."
	trap return_to_start_branch EXIT
	git checkout --quiet "$label"
	./tools/build_mac.sh
	./tools/github_release_mac.sh "$label"
	echo "Attached the Mac build to release $label."
}

# On one line, so bash has read it before the checkout changes this file.
main "$@"; exit
