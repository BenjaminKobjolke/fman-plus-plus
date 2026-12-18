"""Which macOS build of fman fits this Mac: 'arm64' or 'x86_64'.

Each architecture has its own release disk image (fman-<arch>.dmg). An Intel
build running under Rosetta on Apple Silicon reports x86_64, yet the native
arm64 build is the one it should update to.
"""

from platform import machine
from subprocess import DEVNULL, CalledProcessError, check_output

ARM64 = 'arm64'


def mac_architecture() -> str:
	if _is_translated():
		return ARM64
	return machine()


def _is_translated() -> bool:
	try:
		# 1 under Rosetta, 0 natively; Intel Macs have no such key.
		output = check_output(
			['sysctl', '-n', 'sysctl.proc_translated'], stderr=DEVNULL
		)
	except (OSError, CalledProcessError):
		return False
	return output.strip() == b'1'
