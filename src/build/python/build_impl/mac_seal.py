"""Reseal the frozen fman.app with an ad-hoc signature.

PyInstaller signs the bundle ad hoc, but fbs then rewrites Info.plist and
build_impl/mac.py removes frameworks and moves 7zz and osxtrash in. The
broken seal makes Gatekeeper call a downloaded build "damaged". A release is
signed again with the Developer ID by release-tool's mac-sign
(tools/sign_mac.sh); this keeps every other build, such as CI artifacts,
consistent. The ad-hoc identity '-' needs no certificate.
"""

from subprocess import check_call, DEVNULL


def seal_ad_hoc(app: str) -> None:
	check_call(
		['codesign', '--force', '--deep', '--sign', '-', app],
		stdout=DEVNULL, stderr=DEVNULL
	)
