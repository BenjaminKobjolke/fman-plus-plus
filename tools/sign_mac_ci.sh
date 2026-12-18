#!/bin/bash
# Sign, notarize and staple fman.app or a disk image on a GitHub Actions
# runner, where release-tool's mac-sign (tools/sign_mac.sh) is not installed.
# The workflow imports the Developer ID certificate into a keychain first.
#
# Usage: sign_mac_ci.sh <fman.app | fman-<arch>.dmg>
# Needs: MACOS_SIGN_IDENTITY (the Developer ID Application identity) and an
# App Store Connect API key for notarytool: MACOS_NOTARY_KEY_PATH (.p8 file),
# MACOS_NOTARY_KEY_ID and MACOS_NOTARY_ISSUER_ID.
set -euo pipefail

if [[ $# -ne 1 || ! -e "$1" ]]; then
	echo "Usage: sign_mac_ci.sh <fman.app | fman-<arch>.dmg>" >&2
	exit 1
fi
: "${MACOS_SIGN_IDENTITY:?}" "${MACOS_NOTARY_KEY_PATH:?}"
: "${MACOS_NOTARY_KEY_ID:?}" "${MACOS_NOTARY_ISSUER_ID:?}"

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
TARGET=$1
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

if [[ "$TARGET" == *.app ]]; then
	# Notarization requires the hardened runtime; the entitlements keep
	# ctypes and plugins' own native libraries working under it.
	codesign --force --deep --options runtime --timestamp \
		--entitlements "$ROOT_DIR/src/sign/mac/entitlements.plist" \
		--sign "$MACOS_SIGN_IDENTITY" "$TARGET"
	codesign --verify --deep --strict "$TARGET"
	SUBMISSION="$WORK/fman.zip"
	ditto -c -k --keepParent "$TARGET" "$SUBMISSION"
else
	codesign --force --timestamp --sign "$MACOS_SIGN_IDENTITY" "$TARGET"
	SUBMISSION=$TARGET
fi

# --wait returns once Apple has decided, also when it rejected the upload,
# so the status decides.
xcrun notarytool submit "$SUBMISSION" --wait --output-format json \
	--key "$MACOS_NOTARY_KEY_PATH" --key-id "$MACOS_NOTARY_KEY_ID" \
	--issuer "$MACOS_NOTARY_ISSUER_ID" > "$WORK/notary.json"
STATUS=$(plutil -extract status raw -o - "$WORK/notary.json")
if [[ "$STATUS" != "Accepted" ]]; then
	echo "ERROR: notarization of $TARGET ended as '$STATUS':" >&2
	cat "$WORK/notary.json" >&2
	exit 1
fi
xcrun stapler staple "$TARGET"
echo "Signed and notarized: $TARGET"
