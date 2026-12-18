# TODO

## macOS compatibility and verification

- [ ] Confirm the complete Intel and Apple Silicon CI workflows pass on the release candidate, including the frozen app and disk image smoke tests.
- [ ] Verify in-pane video playback with a compatible native libmpv in the source and frozen apps. Check rendered frames, playback progress, pause and resume, seeking, volume and mute, and returning to the file list.
- [ ] Verify binary libmpv installation and library discovery on Intel macOS with MacPorts (`/opt/local/lib`). Document the supported setup in the [Mac release instructions](CREATE_NEW_RELEASE_MAC.md).
- [ ] Visually verify the app on an Apple Silicon Mac with a Retina display.
- [ ] Verify Windows builds and Windows-specific runtime behavior following the macOS port.

## macOS release

- [ ] Configure `MACOS_RELEASE_TOKEN` in the source repository with Contents write permission in `BenjaminKobjolke/fman` before automated publishing.
- [ ] Verify Developer ID signing, notarization, Gatekeeper acceptance and release asset uploads for both architectures using the [Mac release instructions](CREATE_NEW_RELEASE_MAC.md).
