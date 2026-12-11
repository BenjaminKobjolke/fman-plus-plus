---
name: release-plugins
description: Check every fman++ plugin under %APPDATA%\fman\Plugins\User for commits since its last GitHub release and publish a new vX.Y.Z release where needed. Use when asked to release plugins, check plugins for changes, "are the plugins up to date", or after plugin work so Install plugin ships the current code.
---

# release-plugins — release changed plugins

fman++ *Install plugin* downloads the source of a repository's **latest GitHub release**. It
takes the latest commit only when the repository has no release at all. Commits pushed after a
release do not reach users until there is a new release. This skill finds those plugins and
releases them.

## Constants

- Tool: `D:\GIT\BenjaminKobjolke\fman-plus-plus-plugin-release-tool\start.bat`
  (repo `BenjaminKobjolke/fman-plus-plus-plugin-release-tool`; its README documents every option).
- Plugin root: `%APPDATA%\fman\Plugins\User` (the tool's default).
- The tool skips `Settings` and `fman-plus-plus-plugin-scaffold`. It ignores changes to
  `tools/tickets-watcher.json` and never commits them.

## Steps

1. Audit:
   ```
   D:/GIT/BenjaminKobjolke/fman-plus-plus-plugin-release-tool/start.bat audit
   ```
   Exit 0 with every row `ok` means nothing to do: say so in one line and stop.

2. For each `blocked` row, show why. Run `git -C <plugin dir> status --porcelain` and
   `git -C <plugin dir> rev-list --count @{u}..HEAD`. Never commit, stash, push or revert
   another session's work to unblock a plugin. List the plugin and its files in the report.

3. For each `needs release` row, show the commits that will ship:
   `git -C <plugin dir> log --oneline <release tag>..@{u}`, or the last 10 commits when the
   release column is `-`.

4. Release every `needs release` plugin. Invoking this skill is the request, so do not ask again:
   ```
   D:/GIT/BenjaminKobjolke/fman-plus-plus-plugin-release-tool/start.bat release --stale
   ```
   The patch number is bumped (`1.0.0` becomes `1.0.1`). When the user asked for a minor or major
   release of one plugin, release it alone:
   `start.bat release "<plugin dir>" --minor` (or `--major`, `--set X.Y.Z`).

5. Audit again. Every released plugin must be `ok`. Spot-check one with
   `gh api repos/<owner>/<repo>/releases/latest -q .tag_name`, which is the call fman++ makes.

## Report

- One line per released plugin: name, new tag, number of commits shipped.
- Blocked plugins with their uncommitted or unpushed files, and the command to run once they
  are clean: `start.bat release --stale`.
- Errors quoted with the decisive line only (for example a failed `gh release create`).

## Gotchas

- Run `start.bat` by absolute path. It changes to its own directory, so the current directory
  does not matter.
- A plugin without a GitHub `origin`, or without an upstream branch, is reported as blocked
  (unpushed). Fix its remote; do not work around it.
- `--set` and `--asset` apply to one plugin. The tool refuses them with `--stale`.
