# Sourced by the Mac release scripts to locate the release-tool checkout.
#
# find_release_tool_dir <fman root> exports RELEASE_TOOL_DIR as an absolute path.
# An explicit RELEASE_TOOL_DIR wins. Otherwise it tries the documented
# $HOME/GIT location, then a checkout next to this repository, where a clone
# into one shared folder (as on Windows' D:\GIT) puts it.

find_release_tool_dir() {
	local candidate
	local candidates=()
	if [[ -n ${RELEASE_TOOL_DIR:-} ]]; then
		candidates=("$RELEASE_TOOL_DIR")
	else
		candidates=("$HOME/GIT/BenjaminKobjolke/release-tool" "$1/../release-tool")
	fi
	for candidate in "${candidates[@]}"; do
		if [[ -d $candidate ]]; then
			RELEASE_TOOL_DIR=$(cd "$candidate" && pwd)
			export RELEASE_TOOL_DIR
			return 0
		fi
	done
	echo "ERROR: release-tool checkout not found (tried: ${candidates[*]});" \
		"set RELEASE_TOOL_DIR" >&2
	return 1
}
