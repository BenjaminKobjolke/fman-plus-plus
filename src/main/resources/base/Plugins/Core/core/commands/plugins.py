"""Installing, removing, listing and reloading fman plugins.

Installing unloads every plugin after the new one in the load order and loads
them again, so the new plugin lands in the right place. Pane paths are saved
across that (`PreservePanePaths`) because a filesystem that is reloaded takes
the location displaying it down with it.
"""
from core.github import GitHubRepo
from core.commands.pane_view import pane_font
from core.font_size import effective_font_size
from core.plugin_info_dialog import show_plugin_info
from core.fman_api import FmanApiClient, FmanApiError
from core.listed_plugins import fetch_repo, search as search_listed
from core.plugin_catalog import search as search_catalog
from core.plugin_hosts import HostSearch, configured_hosts
from core.ui_plugin_update_fixtures import (
	active_catalog, long_description as fixture_long_description
)
from core.plugin_list import entry_for_installed
from core.plugin_updates import (
	check_installed, display_ref, installed_ref, latest_ref, offer_update
)
from core.plugin_sync import record_install, record_remove
from core.quicksearch_matchers import contains_chars, contains_words
from core.plugin_installation import (
	PreservePanePaths, _get_plugins, _get_thirdparty_plugins,
	_get_user_plugins, install_zip, load_installed_plugin,
	record_installation, remove_plugin_dir
)
from fman import ApplicationCommand, DirectoryPaneCommand, \
	QuicksearchItem, clear_status_message, load_plugin, show_alert, \
	show_quicksearch, show_status_message, unload_plugin
from fman.url import as_url

import os
import os.path

__all__ = [
	'InstallPlugin', 'ListPlugins', 'PreservePanePaths', 'ReloadPlugins',
	'RemovePlugin', 'StatusMessage'
]

_NO_DESCRIPTION = 'No description available.'

def _matches_query(name, query):
	# The highlight for `name`, or None if it does not match. An empty query
	# matches everything - and contains_chars answers it with an empty
	# highlight, which is falsy, hence the explicit test.
	match = contains_chars(name.lower(), query.lower())
	if match or not query:
		return match
	return None

class InstallPlugin(ApplicationCommand):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._client = FmanApiClient()
		self._listed_plugins = {}
		self._catalog_results = {}
		self._host_search = None
		self._installed = {}
	def __call__(self, github_repo=None):
		if github_repo:
			with StatusMessage('Fetching GitHub repo %s...' % github_repo):
				try:
					repo = fetch_repo(github_repo)
				except FmanApiError as e:
					show_alert('Could not fetch %s: %s.' % (github_repo, e))
					return
		else:
			if not self._load_plugin_repos():
				return
			with StatusMessage('Checking installed plugins...'):
				self._installed = {
					status.name: status
					for status in check_installed(_get_thirdparty_plugins())
				}
			repo = self._pick_repo()
		if repo:
			status = self._installed_status(repo, github_repo)
			if status is not None:
				offer_update(status, self.window)
				return
			with StatusMessage('Downloading %s...' % repo.name):
				try:
					ref = latest_ref(repo)
				except LookupError:
					show_alert('Plugin %r has no released versions.' % repo.name)
					return
				zipball_contents = repo.download_zipball(ref)
			plugin_dir = install_zip(repo.name, zipball_contents)
			# Save some data in case we want to update the plugin later:
			if isinstance(repo, GitHubRepo):
				record_installation(plugin_dir, repo.url, ref)
			else:
				record_installation(
					plugin_dir, repo.location, ref, source=repo.source
				)
			success = load_installed_plugin(plugin_dir, self.window)
			if success:
				entry = entry_for_installed(plugin_dir)
				if entry is not None:
					record_install(entry)
				show_alert('Plugin %r was successfully installed.' % repo.name)
	def _load_plugin_repos(self):
		if '' in self._listed_plugins or active_catalog() is not None:
			return True
		with StatusMessage('Fetching available plugins...'):
			try:
				self._listed_plugins[''] = search_listed(self._client, '')
			except FmanApiError as e:
				show_alert('Could not fetch available plugins: %s.' % e)
				return False
		return True
	def _installed_status(self, repo, github_repo):
		if not github_repo:
			return self._installed.get(repo.name)
		plugin_dir = next((
			path for path in _get_thirdparty_plugins()
			if os.path.basename(os.path.normpath(path)) == repo.name
		), None)
		if plugin_dir is None:
			return None
		statuses = check_installed([plugin_dir])
		return statuses[0] if statuses else None
	def _pick_repo(self):
		query = ''
		while True:
			result = show_quicksearch(self._get_matching_repos, query=query)
			if not result:
				return None
			query, repo = result[0], result[1]
			with StatusMessage('Fetching description of %s...' % repo.name):
				description = fixture_long_description(repo.name) or \
					repo.fetch_description()
			font_pts = effective_font_size(
				lambda: pane_font(self.window.get_panes()[0])
			)
			if show_plugin_info(repo.name,
					description or _fallback_description(repo), font_pts):
				return repo
	def _get_matching_repos(self, query):
		shown_names = set()
		for repo in self._get_listed_plugins(query):
			stars = '%d ★' % repo.num_stars if repo.num_stars else ''
			# The API also finds words in descriptions, which have no highlight.
			match = contains_words(repo.name.lower(), query.lower())
			yield self._item(repo, match or [], stars, shown_names)
		for repo in self._get_host_repos(query):
			if repo.name not in shown_names:
				yield from self._matching_item(
					repo, query, repo.hint, shown_names
				)
		for plugin in self._get_catalog_plugins(query):
			if plugin.name not in shown_names:
				yield from self._matching_item(
					plugin, query, 'fman catalog', shown_names
				)
		for name, status in self._installed.items():
			if (name not in shown_names and status.repo is not None and
					_matches_query(name, query) is not None):
				match = _matches_query(name, query)
				shown_names.add(name)
				yield QuicksearchItem(
					status.repo, name, match, hint=status.hint()
				)
	def _matching_item(self, repo, query, hint, shown_names):
		match = _matches_query(repo.name, query)
		if match is not None:
			yield self._item(repo, match, hint, shown_names)
	def _item(self, repo, highlight, hint, shown_names):
		shown_names.add(repo.name)
		return QuicksearchItem(
			repo, repo.name, highlight,
			hint=self._versioned_hint(repo.name, hint),
			description=repo.description
		)
	def _versioned_hint(self, name, hint):
		status = self._installed.get(name)
		if status is None:
			return hint
		return ' · '.join(part for part in (hint, status.hint()) if part)
	def _get_listed_plugins(self, query):
		if query not in self._listed_plugins:
			if active_catalog() is not None:
				return ()
			try:
				self._listed_plugins[query] = search_listed(self._client, query)
			except FmanApiError:
				return ()
		return self._listed_plugins[query]
	def _get_host_repos(self, query):
		if active_catalog() is not None:
			return ()
		if self._host_search is None:
			self._host_search = HostSearch(configured_hosts())
		return self._host_search.search(query)
	def _get_catalog_plugins(self, query):
		if query not in self._catalog_results:
			try:
				self._catalog_results[query] = search_catalog(self._client, query)
			except FmanApiError:
				if active_catalog() is not None:
					raise
				self._catalog_results[query] = ()
		return self._catalog_results[query]

def _fallback_description(repo):
	parts = ['# ' + repo.name]
	if repo.description:
		parts.extend(('', repo.description))
	parts.extend(('', '*' + _NO_DESCRIPTION + '*'))
	return '\n'.join(parts)

class RemovePlugin(ApplicationCommand):

	aliases = ('Remove plugin',)

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._installed_plugins = None
	def __call__(self):
		self._installed_plugins = _get_thirdparty_plugins()
		if not self._installed_plugins:
			show_alert("You don't seem to have any plugins installed.")
		else:
			result = show_quicksearch(self._get_matching_plugins)
			if result:
				plugin_dir = result[1]
				if plugin_dir:
					plugin_name = os.path.basename(plugin_dir)
					remove_plugin_dir(plugin_dir)
					record_remove(plugin_name)
					show_alert(
						'Plugin %r was successfully removed.'
						% plugin_name
					)
	def _get_matching_plugins(self, query):
		for plugin_dir in self._installed_plugins:
			plugin_name = os.path.basename(plugin_dir)
			match = _matches_query(plugin_name, query)
			if match is not None:
				yield QuicksearchItem(plugin_dir, plugin_name, highlight=match)

class ReloadPlugins(ApplicationCommand):
	def __call__(self):
		plugins = _get_plugins()
		with PreservePanePaths(self.window):
			for plugin in reversed(plugins):
				try:
					unload_plugin(plugin)
				except ValueError:
					pass
			for plugin in plugins:
				load_plugin(plugin)
		num_plugins = len(plugins)
		plural = 's' if num_plugins > 1 else ''
		show_status_message(
			'Reloaded %d plugin%s.' % (num_plugins, plural), timeout_secs=2
		)

class ListPlugins(DirectoryPaneCommand):
	def __call__(self):
		result = show_quicksearch(self._get_matching_plugins)
		if result:
			plugin_dir = result[1]
			if plugin_dir:
				self.pane.set_path(as_url(plugin_dir), onerror=None)
	def _get_matching_plugins(self, query):
		result = []
		for plugin_dir in _get_thirdparty_plugins():
			plugin_name = os.path.basename(plugin_dir)
			match = _matches_query(plugin_name, query)
			if match is not None:
				ref = display_ref(installed_ref(plugin_dir))
				result.append(QuicksearchItem(
					plugin_dir, plugin_name, highlight=match, hint=ref
				))
		for plugin_dir in _get_user_plugins():
			plugin_name = os.path.basename(plugin_dir)
			match = _matches_query(plugin_name, query)
			if match is not None:
				result.append(
					QuicksearchItem(plugin_dir, plugin_name, highlight=match)
				)
		return sorted(result, key=lambda qsi: qsi.title)

class StatusMessage:
	def __init__(self, message):
		self._message = message
	def __enter__(self):
		show_status_message(self._message)
	def __exit__(self, *_):
		clear_status_message()
