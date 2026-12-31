"""Reviewed GitHub plugins from the fman API, usable like other GitHub repos."""
from core.fman_api import FmanApiClient, FmanApiError
from core.fman_api_models import GitHubPluginInfo
from core.github import GitHubRepo
from core.net import get_bytes
from urllib.parse import quote


class ListedRepo(GitHubRepo):
	"""A GitHub repo whose version was approved and pinned to one commit."""

	def __init__(self, client: FmanApiClient, info: GitHubPluginInfo) -> None:
		super().__init__({
			'name': info.repo.split('/')[1], 'full_name': info.repo,
			'description': info.description, 'stargazers_count': info.stars,
			'url': 'https://api.github.com/repos/' + info.repo
		})
		self._client = client
		self._info = info

	def get_latest_release(self) -> str:
		return self._info.ref

	def get_latest_commit(self) -> str:
		return self._info.commit_sha

	def download_zipball(self, ref: str) -> bytes:
		# A tag can be moved to other code after the review, a commit cannot.
		reviewed = ref == self._info.ref
		version = self._info.commit_sha if reviewed else ref
		return get_bytes(
			'https://github.com/%s/archive/%s.zip' % (self, quote(version))
		)

	def fetch_description(self) -> str | None:
		try:
			details = self._client.get_github_plugin(str(self))
		except FmanApiError:
			return None
		return details.long_description if details else None


def search(client: FmanApiClient, query: str) -> tuple[ListedRepo, ...]:
	return tuple(
		ListedRepo(client, info) for info in client.search_github_plugins(query)
	)


def fetch_repo(repo: str) -> GitHubRepo:
	"""Look up `owner/name`, using GitHub directly only for unlisted plugins.

	Raises FmanApiError when the API fails: falling back to GitHub then would
	install versions that were not reviewed.
	"""
	client = FmanApiClient()
	info = client.get_github_plugin(repo)
	return GitHubRepo.fetch(repo) if info is None else ListedRepo(client, info)
