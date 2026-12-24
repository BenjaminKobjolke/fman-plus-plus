# Build and publish the macOS release

fman++ ships two Mac disk images on the same GitHub Release as the Windows build:
`fman-arm64.dmg` for Apple Silicon and `fman-x86_64.dmg` for Intel Macs. The
update check picks the one that matches the Mac it runs on (an Intel build under
Rosetta is offered the arm64 image). When a release has no arm64 image, as one
built on an Intel Mac with `tools/release_mac.sh`, an Apple Silicon Mac updates to
`fman-x86_64.dmg` and runs it under Rosetta; only a missing image (404) falls back.
The Mac build uses the Windows release's version label and does not bump it.

There are two ways to build: GitHub Actions (both architectures, recommended) or
a local build on one Mac (that Mac's architecture only).

## GitHub Actions

`.github/workflows/macos.yml` runs on every push to `main` or `feat/**` and on
pull requests. On `macos-15` (arm64) and `macos-15-intel` (x86_64) it:

1. runs `tools/run_tests.sh`, `tools/run_core_tests.sh`, `tools/run_zip_tests.sh`
   and the Mac build tool tests;
2. freezes fman and builds the disk image with `build.py installer`;
3. mounts the image, checks the app's signature and runs
   `tools/frozen_smoke_test.py` against the app inside it (no startup error,
   a full command palette, opening a zip archive);
4. keeps the disk image as a workflow artifact.

These builds are signed ad hoc, so macOS reports them as damaged when downloaded;
use them for testing only.

When the Windows release tooling pushes a version tag to the source repository,
the workflow builds that tag, signs the app with hardened runtime and the entitlements in
`src/sign/mac/entitlements.plist`, notarizes and staples the app and the disk
image (`tools/sign_mac_ci.sh`), and uploads both images to the existing release in
`BenjaminKobjolke/fman`. If that release has not been published by the time the
build completes, run the workflow by hand with the tag after publication.

### Repository secrets

| Secret | Value |
| --- | --- |
| `MACOS_CERTIFICATE_P12_BASE64` | Developer ID Application certificate and key, `.p12`, base64 encoded |
| `MACOS_CERTIFICATE_PASSWORD` | Password of that `.p12` |
| `MACOS_SIGN_IDENTITY` | For example `Developer ID Application: Name (TEAMID)` |
| `MACOS_NOTARY_KEY_P8_BASE64` | App Store Connect API key, `.p8`, base64 encoded |
| `MACOS_NOTARY_KEY_ID` | Key ID of that API key |
| `MACOS_NOTARY_ISSUER_ID` | Issuer ID of that API key |
| `MACOS_RELEASE_TOKEN` | Token with Contents write permission in the distribution repository `BenjaminKobjolke/fman` |

Encode a file with `base64 -i file.p12 | pbcopy`. Without these secrets a release
run stops before uploading: an unsigned image would only show "damaged" to users.

## Local build

### One-time setup

1. Install Xcode Command Line Tools.
2. Install [uv](https://docs.astral.sh/uv/) and create the build venv from the fman checkout:

   ```sh
   uv run --no-project python tools/fbs_pro.py
   uv sync
   ```

   `tools/build_mac.sh` uses `.venv/bin/python` unless `FMAN_PYTHON` is set. The
   venv's architecture decides the build's: an arm64 Python builds
   `fman-arm64.dmg`, an x86_64 Python `fman-x86_64.dmg`.

3. Install and authenticate the GitHub CLI with `gh auth login`.
4. Check out [release-tool](https://github.com/BenjaminKobjolke/release-tool) and run `uv sync`. The scripts look for it at `$HOME/GIT/BenjaminKobjolke/release-tool`, then next to the fman checkout (`../release-tool`); set `RELEASE_TOOL_DIR` if it is elsewhere.
5. Follow release-tool's [Mac signing setup](https://github.com/BenjaminKobjolke/release-tool/blob/main/docs/MAC_PACKAGE_COMMAND.md): install the Developer ID Application certificate, store the notarization credentials with `xcrun notarytool store-credentials cmdai`, and configure `mac_signing.ini` with `app_identity` and `keychain_profile`. fman does not need a Developer ID Installer certificate. The signing command is release-tool's `mac-sign` (#11517); fman passes its app entitlements to that command.

Install mpv with `brew install mpv` to enable video previews.

### Build and publish in one command

After the Windows release is pushed, run this from the fman checkout on the Mac,
on `main` with no uncommitted changes:

```sh
./tools/release_mac.sh
```

It pulls, checks out the newest release tag, and unlocks the login keychain if it
is locked. Over SSH the keychain stays locked even while it is open on the
desktop, and notarization then cannot read its profile, so the script asks for
the password in the terminal. It then runs `tools/build_mac.sh` and
`tools/github_release_mac.sh`, and returns to the branch it started on, also when
a step fails. Pass a version, such as `./tools/release_mac.sh 1.10.0`, to attach
the build to an older release instead of the newest one.

### Build and publish step by step

1. Complete and push the Windows release first. Its tag is the plain version, such as `1.8.0`. The release tooling bumps the patch automatically and rolls over after 10: `1.8.10` is followed by `1.9.0`.
2. In the fman checkout on the Mac, fetch and check out that tag:

   ```sh
   git fetch --tags && git checkout <version>
   ```

3. Build the app and disk image:

   ```sh
   ./tools/build_mac.sh
   ```

   This freezes fman, signs and notarizes the app, builds `target/fman-<arch>.dmg`
   with `hdiutil` (the app plus a link to `/Applications`), signs and notarizes the
   disk image, and records the label in `target/release_version.txt` and in
   `target/fman-<arch>.dmg.version`. The release script uploads only the disk
   images stamped with the release's label and names any it skips, so an image
   left in `target/` by an older build is never published as this version.
   Each signing and notarization operation runs through release-tool.

4. Optional local checks:

   ```sh
   spctl -a -vv target/fman.app
   xcrun stapler validate target/fman-$(uname -m).dmg
   .venv/bin/python tools/frozen_smoke_test.py target/fman.app
   ```

5. Attach the disk images to the existing GitHub Release:

   ```sh
   ./tools/github_release_mac.sh
   ```

   It uploads every `target/fman-*.dmg`. The script uses the recorded version.
   Pass a version explicitly only when publishing a build that predates the
   record, for example `./tools/github_release_mac.sh 1.8.0`.
6. Return the checkout to the main branch with `git checkout main`.

The upload adds the disk images to the same release as `fmanSetup.exe` and keeps
its title and notes unchanged.

## Unsigned builds

`build.py freeze` seals `target/fman.app` ad hoc as its last step (fbs and the
freeze step change the bundle after PyInstaller signed it), and
`build.py installer` builds `target/fman-<arch>.dmg` from it. Such a build runs on
the Mac that built it. Downloaded elsewhere, macOS calls it damaged until it is
signed with a Developer ID and notarized.

## Testing on a Mac

The Windows `.bat` runners have shell equivalents:

| Windows | macOS |
| --- | --- |
| `tools\run_tests.bat` | `tools/run_tests.sh` |
| `tools\run_core_tests.bat [module]` | `tools/run_core_tests.sh [module]` |
| `tools\run_zip_tests.bat` | `tools/run_zip_tests.sh` |
| `tools\unittest_with_timeout.bat` | `tools/unittest_with_timeout.sh` |
| `tools\fman_ui.bat` | `tools/fman_ui.sh` |

`tools/fman_ui.sh launch --frozen-exe target/fman.app` drives a frozen build; see
[UI_AUTOMATION.md](UI_AUTOMATION.md).
