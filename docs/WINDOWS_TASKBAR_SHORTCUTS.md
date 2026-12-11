# Windows taskbar shortcut investigation

## Result

The existing legacy taskbar shortcut on the investigated Windows account has a broken executable target: it points to the removed fman 1.7.3 executable. Its `IconLocation` is `,0`, which means the shortcut has no explicit icon-file override and Windows uses the target's icon. The shortcut's AppUserModel ID and relaunch properties are empty.

A controlled per-user install and update from fman 1.9.6 to 1.9.7 did not reproduce a broken file reference. The retained installer-created shortcut and the recreated Start-menu shortcut both continued to point to the same executable path, and the 1.9.7 executable replaced the 1.9.6 executable at that path. Both shortcuts kept `IconLocation` at `,0` and had empty Shell identity properties. This experiment did not pin the app to the Windows taskbar, so it does not test taskbar pin creation, the icon cache, or the reported white icon.

## Environment and releases

- Windows 11 Enterprise, version 10.0.26300, build 26300.
- fman++ 1.9.6 installer: PE version 1.9.6.0; SHA-256 `0e27e8e3b4d79bd4244a94e9a79b571c6a2b0faa2bb47345ff457d4c1ad93c06`.
- fman++ 1.9.7 installer: PE version 1.9.7.0; SHA-256 `766f723566d22406e1721f0e58907defb84f2989a865da0fd7bbd476cf357947`.

The existing legacy pin was read through Windows shortcut and Shell APIs without saving or changing it. The published installers were checksum-verified and used by the existing isolated per-user installer driver. The 1.9.6 setup exited successfully after about 281 seconds. The 1.9.7 update exited successfully after about 282 seconds, and the driver observed fman restart from the disposable install directory. Cleanup restored the user PATH and both snapshotted Start-menu links; the disposable directory, installer session, installer processes, and temporary fman registry key were absent afterward. The original taskbar link's SHA-256 still matched its starting value.

## Measured shortcut references

Personal absolute paths are normalized below. The disposable installer path is shown as `%TEMP%\fman-ui\installer\<session>\app`.

| Artifact and point in lifecycle | Target and target status | Arguments / working directory | Icon and Shell identity | Shortcut SHA-256 |
| --- | --- | --- | --- | --- |
| Existing legacy taskbar pin, before and after the experiment | `%LOCALAPPDATA%\fman\Versions\1.7.3\fman.exe`; missing | Empty / `%LOCALAPPDATA%\fman\Versions\1.7.3` (missing) | `,0`; AppUserModel ID, relaunch command, and relaunch icon resource empty | `337343a85d6a0fec42a680040611bd5e3affdb88a9b9fcdb6dab95a6ad9c8eb9` |
| Installer-created Start-menu shortcut, on 1.9.6 | `%TEMP%\fman-ui\installer\<session>\app\fman.exe`; exists, version 1.9.6.0 | Empty / `%TEMP%\fman-ui\installer\<session>\app` | `,0`; the three Shell identity properties empty | `034bb79309e27acb7008ff905492bf2f565c78c945c3434ad4c7e49e53f9cc26` |
| Retained copy of that shortcut, after the update | Same path; exists, version 1.9.7.0 | Empty / same app directory | `,0`; the three Shell identity properties empty | `034bb79309e27acb7008ff905492bf2f565c78c945c3434ad4c7e49e53f9cc26` |
| Recreated Start-menu shortcut, after the update | Same path; exists, version 1.9.7.0 | Empty / same app directory | `,0`; the three Shell identity properties empty | `047543a0cc9e712d587d17231c9d8d43001eebb568ba2ef18a21879310f0c948` |
| Installed executable | Same app path; 1.9.6.0 before and 1.9.7.0 after | N/A | N/A | N/A |

The recreated Start-menu link's file hash changed, while its measured target, arguments, working directory, icon reference, and Shell identity properties stayed the same. The retained copy's target still existed after the version replacement. A changed link-file hash alone does not establish a changed launch or icon reference.

## Conclusions and limits

- **Legacy target:** confirmed missing for this particular old taskbar pin. This does not establish which update removed it.
- **Current installer update:** did not change the measured executable target or icon reference. The reported taskbar failure was not reproduced in the Start-menu shortcut lifecycle.
- **Actual taskbar behavior:** not tested. No real pin was created or launched, and Windows' taskbar icon cache was not inspected. The result cannot determine whether a real pin retains a stale path or displays a stale white icon.

## Real-taskbar validation

On a separate disposable Windows account or test computer, install fman++ 1.9.6 and pin the installed app through Windows. Before updating, record the pin's executable target and icon reference and take a screenshot of the taskbar. Upgrade to 1.9.7 in the same install folder, leave the original pin in place, then check whether its icon and launch behavior still work. If it breaks, preserve the pin and collect its before-and-after properties and a taskbar screenshot before re-pinning.

The upstream #750 entry remains deferred until that real-taskbar behavior is checked or another reproducible cause is established.
