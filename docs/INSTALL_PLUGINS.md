# Install plugin

*Install plugin* is the command palette entry that finds third-party plugins
on GitHub, GitLab, Forgejo and in the fman catalog, downloads one, unpacks it into your data
directory and loads it — without a restart. This page documents how it does
that, including the GitHub endpoints it talks to.

For where plugins live, load order and the other plugin commands, see
[`docs/PLUGINS.md`](PLUGINS.md). For writing one, see
[`docs/PLUGINS_API.md`](PLUGINS_API.md).

Implementation: `core/commands/plugins.py` (`InstallPlugin`),
`core/plugin_catalog.py`, `core/plugin_hosts.py`, `core/github.py`,
`core/gitlab.py`, `core/forgejo.py`, `core/net.py`.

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

1. **Discover** — with no argument, fman queries GitHub's repository search
   for repos carrying *both* topics `fman` and `plugin`, excluding archived
   repos. It also searches GitLab and Forgejo hosts, then the fman catalog for
   the current query. Catalog search
   is sent to the fman API; fman does not download the full catalog to search
   it. Search results are cached for the lifetime of the command object.
   Archived GitHub repos are read-only, so installing one
   would pin a plugin that can never receive an update.
2. **Pick** — the results are shown together in a quicksearch picker. GitHub
   results show the repo description and star count (`123 ★`); GitLab and
   Forgejo results show their host and star count; catalog results show their
   description and the *fman catalog* source. Installed plugins remain in the
   results and show `installed <ref> · latest <ref>`; when refs differ, the
   row also says `update available`. See
   [Ordering](#ordering) for the sort.

3. **Review** — after a selection, fman loads `description.md` from the
   repository's default branch and renders it with Markdown formatting. If the file is missing, the request fails or the
   user is offline, the screen shows the plugin name, its short repository summary
   when available and *No description available.* Back (or Escape) returns to
   the picker with the search text kept; Install continues with installation
   or offers an update when the plugin is already installed.
   This screen is only part of the picker flow. Passing `github_repo` directly
   still installs without it.
4. **Resolve a ref** — fman asks for the repo's *latest release* tag. If the
   repo has never published a release (HTTP 404), installation stops by
   default. Set `plugin_install_from_source` to `true` in `Core Settings.json`
   to allow installing the newest commit on the default branch instead.

5. **Download** — GitHub, GitLab and Forgejo plugins use the archive for that
   ref. Catalog plugins use the release selected from the catalog; fman checks the downloaded ZIP
   against the SHA-256 value returned by the API before installing it.
6. **Unpack** — into `%APPDATA%\fman\Plugins\Third-party\<repo name>`.
7. **Record** — the repository URL and installed ref are recorded in
   `Plugin.json` with the source (`github`, `gitlab` or `forgejo`). A catalog
   plugin records its catalog source and release version there.

8. **Load** — the plugin is loaded in place, at its correct position in the
   load order, and you get a *Plugin 'X' was successfully installed.* alert.

Steps 1, 3 and 5–6 show a status message (*Fetching available plugins…*,
*Downloading X…*) while they block.

## The GitHub endpoints

All of it is the public GitHub REST API over HTTPS, in `core/github.py`.
No API token, no `Authorization` header, no OAuth — every request is
anonymous.

| Step | Endpoint |
|------|----------|
| Search | `GET https://api.github.com/search/repositories?q=topic:fman+topic:plugin+archived:false` |
| Fetch one repo (`github_repo` argument) | `GET https://api.github.com/repos/<owner>/<name>` |
| Plugin description | `GET https://raw.githubusercontent.com/<owner>/<name>/<default-branch>/description.md` |
| Latest release | `GET .../repos/<owner>/<name>/releases/latest` |
| Latest commit | `GET .../repos/<owner>/<name>/commits` (first entry's `sha`) |
| Zipball | `GET .../repos/<owner>/<name>/zipball/<ref>` |

The last three URLs are not hardcoded: fman takes the `releases_url`,
`commits_url` and `archive_url` **URL templates** out of the repo JSON and
fills them in (`GitHubRepo._url`). Required placeholders such as
`{archive_format}` must be supplied; optional ones such as `{/id}` and
`{/sha}` are dropped when no value is given. So fman follows whatever URLs the
API hands it instead of assuming a URL shape.

Search results are paginated with `per_page=100`, looping `page=1,2,…` until
`page * 100 >= total_count`. GitHub's search API caps out at 1000 results, so
in practice this is a single page and the loop exists only for the day there
are more than 100 fman plugins.

The zipball URL redirects to `codeload.github.com`; the redirect is followed
transparently by the HTTP layer.

The description request uses `raw.githubusercontent.com`, not the GitHub REST
API, so it does not use the anonymous API request limit.

### Plugin authors

To show an explanation in fman's install screen, put a `description.md` file
in the repository root on its default branch. fman renders it as Markdown;
the file is optional.

### GitLab and Forgejo hosts

fman always searches GitLab.com for projects with both the `fman` and `plugin`
topics. It searches Codeberg (which runs Forgejo) for `fman`-topic repositories
and keeps those that also have the `plugin` topic. GitLab search uses the
current picker text; Forgejo's search API cannot combine a topic and text
query, so fman downloads its first page once per host and filters names in the
picker. GitLab and Codeberg are queried before any configured hosts, in that
order. GitHub results come first and the fman catalog comes last; the first
result with a given plugin name wins.

To search self-hosted GitLab or Forgejo servers, add a `plugin_hosts` array to
`Core Settings.json`:

```json
{
  "plugin_hosts": [
    {"type": "gitlab", "url": "https://gitlab.example.com"},
    {"type": "forgejo", "url": "https://git.example.org"}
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

GitHub results list **most recently modified first, most-starred first among
equally recent ones**. `find_repos` sorts the results on the tuple
`(pushed_at, stargazers_count)`, descending, before handing them to the picker:

- `pushed_at` — the timestamp of the last commit pushed to any branch.
- Stars break ties only. A 900-star plugin last touched in 2019 still ranks
  below a one-star plugin pushed this morning; recency is the primary key and
  stars never override it.

The quicksearch dialog does no sorting of its own; it renders the order it is
given.

Two things this deliberately is not:

- **Not GitHub's own order.** The search URL carries no `sort=` parameter, so
  GitHub answers with its *best match* relevance ranking. For a query that is
  nothing but two topics, relevance is near-uniform and the resulting order is
  effectively arbitrary.
- **Not `sort=updated`.** GitHub's search API can sort, but only by the repo's
  `updated_at`, which any metadata change bumps — renaming the repo or editing
  its description would float an abandoned plugin to the top. `pushed_at` moves
  only when someone commits.

After GitHub, host results follow the configured host order and use each
provider's search order. Catalog results follow host results.

`pushed_at` is an ISO-8601 UTC string, so sorting it as text is already
chronological; no date parsing is involved. A repo that has never been pushed
to has no `pushed_at` and sorts to the bottom — where the star count then
decides the order among such repos.

Because `pushed_at` has second precision, ties are rare in practice: the star
tie-break mostly matters for plugins pushed by the same automation, or for the
never-pushed group. To rank by stars first instead, swap the two fields in the
`sorted` key in `find_repos`.

### Rate limits and privacy

- Anonymous GitHub API calls are limited to **60 requests/hour** per IP, and
  the **search** endpoint to **10 requests/minute**. A normal install is three
  or four requests. There is no way to configure a token, so on a shared or
  NAT'd IP a rate-limited response surfaces as an `HTTPError`.
- fman sends no identifying data with these requests — no token, no user id,
  nothing in the URL but the query. GitHub sees your IP and the default user
  agent.
- Opening *Install plugin* or running *Check for plugin updates* makes one
  release lookup request per installed third-party plugin. The check command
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
| *Could not fetch available plugins: `<reason>`.* | Network, DNS or TLS failure during the search. Only the picker path catches this; passing `github_repo` explicitly lets the error propagate. |
| Nothing in the picker | No repo carries both the `fman` and `plugin` topics without being archived, or no installed/repository name matches the search. |
| HTTP 403 | GitHub rate limit — wait, or install by `github_repo` to spend fewer requests. |

## Catalog plugins and account sync

Catalog results come from the fman API and appear alongside GitHub results in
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
