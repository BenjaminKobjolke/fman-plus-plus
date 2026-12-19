# macOS setup

fman++ works without these steps, but macOS restricts what apps may read and control. These settings can avoid repeated permission prompts.

## Full Disk Access

Full Disk Access lets fman++ read protected folders and stops macOS from asking for permission folder by folder. Open **System Settings > Privacy & Security > Full Disk Access**, click **+**, add **fman** from the Applications folder, switch it on, then restart fman++. The application bundle is `fman.app`.

On older macOS versions, open **System Preferences > Security & Privacy** to find these controls.

Full Disk Access is optional. Without it, allow folders when macOS asks, and review those choices under **Privacy & Security > Files & Folders**.

## Get Info

Press `Cmd+I` in fman++ to ask Finder to open the information window. The first time, macOS asks whether fman++ may control Finder; allow it. If you refused, enable Finder for fman under **System Settings > Privacy & Security > Automation**.

Deleting files does not need this permission.

## Function keys

fman++ uses `F5` to copy, `F6` to move and `F10` to open Finder. Hold `fn` while pressing a function key, or turn on **Use F1, F2, etc. keys as standard function keys** under **System Settings > Keyboard > Keyboard Shortcuts > Function Keys**.

## Video previews

Install mpv to enable video previews:

```sh
brew install mpv
```
