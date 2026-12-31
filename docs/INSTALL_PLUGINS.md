# Install plugin

*Install plugin* is the command palette entry that finds third-party plugins,
downloads one, unpacks it into your data directory and loads it — without a
restart. The plugins come from a reviewed list in the fman API, so new plugins
and new versions appear only after the fman++ maintainer approved them. The
code itself is downloaded from GitHub.

For where plugins live, load order and the other plugin commands, see
[`docs/PLUGINS.md`](PLUGINS.md). For writing one, see
[`docs/PLUGINS_API.md`](PLUGINS_API.md).

Implementation: `core/commands/plugins.py` (`InstallPlugin`),
`core/listed_plugins.py`, `core/fman_api.py`, `core/github.py`,
`core/plugin_catalog.py`, `core/plugin_hosts.py`, `core/gitlab.py`,
`core/forgejo.py`, `core/net.py`.

## Running it

- **Palette:** `Ctrl+Shift+P` → *Install plugin*. No default key binding.
  The name is derived from the class name `InstallPlugin` — the command has no
  `aliases`.
- **Command id:** `install_plugin`, an `ApplicationCommand`, so it is
  available regardless of which pane has focus.
- **With an argument:** `install_plugin` takes an optional `github_repo`
  parameter of the form `owner/name`. Passing it skips the picker and installs
  that repo directly. fman itself uses this — the "you pressed a key that does
  nothing" dialog offers `mherrmann/ArrowNavigation` and
  `mherrmann/SwitchPanesWithArrowKeys` that way
  (`fman/impl/nonexistent_shortcut_handler.py`).

## What happens, step by step

1. **Discover** — with no argument, fman asks the fman API for the reviewed
   GitHub plugins. Typing sends the text to the API, which finds every word in
   the repository name, its owner or the short description. fman then adds
   results from the servers you configured in
   [`plugin_hosts`](#gitlab-and-forgejo-hosts) and from the fman catalog.
   Search results are cached for the lifetime of the command object.
2. **Pick** — the results are shown together in a quicksearch picker. GitHub
   results show the repo description and star count (`123 ★`); GitLab and
   Forgejo results show their host and star count; catalog results show their
   description and the *fman catalog* source. Installed plugins remain in the
   results and show `installed <ref> · latest <ref>`; when refs differ, the
   row also says `update available`. See
   [Ordering](#ordering) for the sort.

3. **Review** — after a selection, fman shows the plugin's description with
   Markdown formatting. For reviewed plugins it comes from the fman API: the
   repository's `description.md`, or its README without images when that file is
   missing. If there is no description or the request fails, the screen shows
   the plugin name, its short summary when available and *No description
   available.* Back (or Escape) returns to the picker with the search text kept;
   Install continues with installation or offers an update when the plugin is
   already installed.
   This screen is only part of the picker flow. Passing `github_repo` directly
   still installs without it.
4. **Resolve a version** — a reviewed plugin has exactly one version: the
   approved release tag, or the approved commit when the repository has no
   release. For plugins that are not on the list, fman asks the host for the
   *latest release*. If there is none, installation stops by default. Set
   `plugin_install_from_source` to `true` in `Core Settings.json` to allow
   installing the newest commit on the default branch instead.

5. **Download** — a reviewed plugin is downloaded from GitHub by its approved
   commit, even when it is shown with a tag: a tag can be moved to other code
   later, a commit cannot. Catalog plugins come from the fman API; fman checks
   the ZIP against the SHA-256 value returned by the API before installing it.
6. **Unpack** — into `%APPDATA%\fman\Plugins\Third-party\<repo name>`.
7. **Record** — the repository URL and installed ref are recorded in
   `Plugin.json` with the source (`github`, `gitlab` or `forgejo`). A catalog
   plugin records its catalog source and release version there.

8. **Load** — the plugin is loaded in place, at its correct position in the
   load order, and you get a *Plugin 'X' was successfully installed.* alert.

Steps 1, 3 and 5–6 show a status message (*Fetching available plugins…*,
*Downloading X…*) while they block.

## The endpoints

All requests use HTTPS and are anonymous: no token, no `Authorization` header.

| Step | Endpoint |
|------|----------|
| Search | `GET https://fman.workflow-tools.com/api/v1/github-plugins?q=<text>&limit=200` |
| Description, one reviewed plugin | `GET https://fman.workflow-tools.com/api/v1/github-plugins/<owner>/<name>` |
| Download of the reviewed version | `GET https://github.com/<owner>/<name>/archive/<commit>.zip` |

fman checks the repository name and the commit in every answer and skips
entries that do not have the expected form, because the name becomes a folder
name. The list is limited to the first 200 matches; typing narrows it.

`api.github.com` is used only for plugins that are not on the list, for example
after `install_plugin` with a `github_repo` nobody reviewed, or when an
installed plugin was removed from the list:

| Step | Endpoint |
|------|----------|
| Fetch one repo | `GET https://api.github.com/repos/<owner>/<name>` |
| Latest release | `GET .../repos/<owner>/<name>/releases/latest` |
| Latest commit | `GET .../repos/<owner>/<name>/commits` (first entry's `sha`) |
| Zipball | `GET .../repos/<owner>/<name>/zipball/<ref>` |

The last three URLs are not hardcoded: fman takes the `releases_url`,
`commits_url` and `archive_url` **URL templates** out of the repo JSON and
fills them in (`GitHubRepo._url`).

When the fman API cannot be reached, fman reports an error. It never falls back
to GitHub then, because that would install versions nobody reviewed.

### Plugin authors

To get a plugin into the list, set the topics `fman` and `plugin` on its GitHub
repository and publish a release. It appears after the maintainer found and
approved it. New releases are approved the same way, so they reach users with a
delay.

To show an explanation in fman's install screen, put a `description.md` file
in the repository root on its default branch. fman renders it as Markdown.
Without the file, users see the README.

### Forks

A fork is considered only with the topic `fman-plus-plus`. To publish a fork of
a plugin, set the topics `fman`, `plugin` and `fman-plus-plus` and publish a
release. After approval, it replaces the original in the list, unless the
original has the topic as well.

If the original is already installed, picking a fork with the same name still
reports on the installed original. Run *Remove plugin* first, then install the
fork.

### GitLab and Forgejo hosts

By default, only reviewed plugins and the fman catalog are listed. You can add
GitLab and Forgejo servers yourself. **Nobody reviews the plugins found there.**
fman lists GitLab projects with both the `fman` and `plugin` topics, and Forgejo
repositories with the `fman` topic that also have the `plugin` topic. GitLab
search uses the current picker text; Forgejo's search API cannot combine a topic
and text query, so fman downloads its first page once per server and filters
names in the picker. Reviewed plugins come first and the fman catalog comes
last; the first result with a given plugin name wins.

Add a `plugin_hosts` array to `Core Settings.json`, for example for GitLab.com,
Codeberg (which runs Forgejo) and a server of your own:

```json
{
  "plugin_hosts": [
    {"type": "gitlab", "url": "https://gitlab.com"},
    {"type": "forgejo", "url": "https://codeberg.org"},
    {"type": "gitlab", "url": "https://gitlab.example.com"}
  ]
}
```

Each URL is the HTTPS server root. Invalid entries and duplicate server URLs
are ignored. Self-hosted GitLab installations served below a URL sub-path are
not supported. A host that is offline or returns an invalid response is
skipped so results from the other sources remain available. Bitbucket has no
public topic search and remains available through the fman catalog when its
author publishes a catalog release.

### Ordering

The fman API returns reviewed plugins **most recently modified first,
most-starred first among equally recent ones**. *Modified* is GitHub's
`pushed_at`, the last commit pushed to any branch, as of the maintainer's last
scan. A 900-star plugin last touched in 2019 ranks below a one-star plugin
pushed this morning. The quicksearch dialog does no sorting of its own; it
renders the order it is given.

Results from configured hosts follow in the configured host order and use each
provider's search order. Catalog results follow host results.

### Rate limits and privacy

- Downloads of reviewed plugins do not count towards GitHub's API limit.
  Plugins that are not on the list use the anonymous GitHub API, which allows
  **60 requests/hour** per IP.
- fman sends no identifying data with these requests — no token, no user id.
  The fman API sees your IP address and the text you type in the picker. GitHub
  sees your IP address when you download a plugin.
- Opening *Install plugin* or running *Check for plugin updates* makes one
  request per installed third-party plugin, to the fman API for GitHub plugins. The check command
  can also run silently at startup when `check_plugin_updates_on_startup` is
  enabled; it is off by default. Otherwise fman does not poll in the
  background.

### Plugin update settings

Both settings live in `Core Settings.json` and default to `false`:

- `plugin_install_from_source` allows installation from the newest commit
  when a repository has no published release.
- `check_plugin_updates_on_startup` enables the silent update check at startup.

Run *Toggle plugin update check on startup* from the command palette to change
the second setting while fman is running. Run *Check for plugin updates* to
compare all installed third-party plugins with their latest release. It shows
both the installed and server refs, then offers to update outdated plugins.

### How the request is made

`core/net.py::get_bytes` tries `urllib.request.urlopen` first. If that raises
`URLError` — in practice `SSL: CERTIFICATE_VERIFY_FAILED`, which some users
hit because the bundled Python's certificate store does not match the
system's — it retries the same URL with `requests`, which ships its own CA
bundle. A non-200 from the fallback is re-raised as an `HTTPError`, so callers
see one exception type either way. `HTTPError` is never swallowed by the
fallback: a 404 stays a 404, which is what the latest-release detection relies
on.

## Unpacking the zipball

The download is written to a temporary file and extracted through fman's own
`zip://` file system, **not** Python's `zipfile`. The reason is in a comment
in the source: `ZipFile` does not preserve the executable bit, which breaks
plugins that ship their own binaries. See [`docs/ARCHIVES.md`](ARCHIVES.md).

A GitHub zipball contains exactly one top-level directory
(`owner-repo-<sha>`); fman copies *that directory* to the destination, so the
SHA-suffixed wrapper does not end up in your plugins folder. If the
destination already exists the install aborts with *Plugin X seems to already
be installed.* — nothing is overwritten.

## Plugin.json

After a successful copy, fman merges two keys into the plugin's
`Plugin.json`, creating the file if the plugin does not ship one:

```json
{ "url": "https://api.github.com/repos/mherrmann/ArrowNavigation", "ref": "v1.0.2" }
```

`ref` is normally a release tag. It is a 40-character commit SHA only when
`plugin_install_from_source` is enabled and the plugin had no release. *List
plugins* reads it back and shows it as the hint next to each third-party
plugin, abbreviating a SHA to its first 8 characters. *Install plugin* shows
installed and latest refs together and offers an update when they differ.
*Check for plugin updates* checks all installed third-party plugins and can
apply their latest releases without removing them first.

## Loading without a restart

The new plugin is inserted into the running load order rather than appended:
every plugin that sorts *after* it is unloaded, the new one is loaded, then
those are loaded again. Pane paths are saved and restored around the whole
operation (`PreservePanePaths`), because a pane sitting in a file system
provided by a reloaded plugin would otherwise lose its location.

If loading fails, no success alert is shown — but the files are already on
disk, so remove the directory (or use *Remove plugin*) before retrying.

## Failure modes

| Symptom | Cause |
|---------|-------|
| *Could not fetch available plugins: `<reason>`.* | The fman API cannot be reached or answered with an error. |
| *Could not fetch `<owner/name>`: `<reason>`.* | The same, after passing `github_repo` explicitly. |
| A plugin is missing in the picker | It was not approved yet, the author removed the topics, or no name or description contains every word you typed. A fork also needs the `fman-plus-plus` topic, see [Forks](#forks). |
| *latest* is older than the newest GitHub release | The new release waits for approval. fman does not offer it, and does not offer a downgrade when you already have it. |
| HTTP 403 | GitHub rate limit for plugins that are not on the list — wait and try again. |

## Catalog plugins and account sync

The fman catalog holds plugin archives that authors uploaded to the fman API.
Its results appear after the GitHub plugins in
the same picker. Their description comes from the catalog, and fman installs
the selected catalog release version. The downloaded release is checked
against its SHA-256 header before it is unpacked. Catalog plugin metadata
stores its source, catalog name and installed version in `Plugin.json`.

When signed in to a fman account, a successful plugin install adds or updates
that plugin in the account's shared list, and *Remove plugin* deletes it from
the list. Existing GitHub installations recorded with `url` and `ref` are
recognized. Plugins with no recorded source are local-only and are not
uploaded. Sync behavior, sign-in and removal confirmations are described in
[`docs/PLUGIN_SYNC.md`](PLUGIN_SYNC.md).

## Installing without GitHub

Nothing about fman's plugin loader requires GitHub. Copy a plugin directory
into `%APPDATA%\fman\Plugins\User\` and run *Reload plugins*. On macOS and
Linux that path is `~/Library/Application Support/fman/Plugins/User` and
`~/.config/fman/Plugins/User`; setting `FMAN_DATA_DIRECTORY` moves it
anywhere.
