"""Offer the latest GitHub release through the command palette or timer."""
import os
import sys
import tempfile
import zipfile
from subprocess import Popen

from core import auto_update, net
from core.mac_architecture import mac_architecture
from core.portable_update import PORTABLE_ASSET, extract_update, start_swap
from core.updates import check_for_update
from fman import APP_NAME, ApplicationCommand, NO, PLATFORM, Task, YES, \
	clear_status_message, links, load_json, save_json, show_alert, \
	show_status_message, submit_task
from fman.impl.portable import portable_app_dir
from fman.impl.update_countdown import show_update_countdown
from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QDesktopServices
from urllib.error import HTTPError, URLError

__all__ = ['CheckForUpdates']

UPDATE_CHECK_FILE = 'Update Check.json'
CHECKING_MESSAGE = 'Checking for updates…'
UPDATE_MESSAGE = APP_NAME + ' %s is available (installed: %s). Open the download page?'
INSTALLER_ASSETS = {'Windows': 'fmanSetup.exe'}
# One disk image per architecture: fman-arm64.dmg, fman-x86_64.dmg.
MAC_DISK_IMAGE = 'fman-%s.dmg'
# The Intel image also runs on Apple Silicon under Rosetta, and a release built
# on an Intel Mac has only that image, so arm64 Macs fall back to it.
MAC_ROSETTA_ARCHITECTURE = 'x86_64'
HTTP_NOT_FOUND = 404
DOWNLOAD_URL = 'https://github.com/%s/releases/download/%s/%s'
INSTALL_MESSAGE = (
	APP_NAME + ' %s is available (installed: %s). '
	'Download and install it now?'
)
PORTABLE_INSTALL_MESSAGE = (
	APP_NAME + ' %s is available (installed: %s). '
	'Download it and replace this portable copy now?'
)
AUTO_UPDATE_COUNTDOWN_MESSAGE = (
	APP_NAME + ' {0} is available (installed: {1}). Updating in %d s.'
)
DOWNLOAD_ERROR = 'Could not download the update: %s'
CURRENT_MESSAGE = APP_NAME + ' %s is up to date.'
ERROR_MESSAGE = 'Could not check for updates: %s'
PORTABLE_UPDATE_DIR = 'fman-portable-update'


class CheckForUpdates(ApplicationCommand):
	aliases = ('Check for updates',)

	def __call__(self, silent=False):
		automatic_silent = silent and auto_update.is_enabled() and \
			auto_update.is_supported()
		if silent and not auto_update.is_check_due():
			return
		if not silent:
			show_status_message(CHECKING_MESSAGE)
		try:
			try:
				status = check_for_update()
			except (URLError, LookupError, ValueError, KeyError) as error:
				if not silent:
					show_alert(ERROR_MESSAGE % error)
				return
			if not status.update_available:
				if not silent:
					show_alert(CURRENT_MESSAGE % status.installed)
				return
			settings = load_json(UPDATE_CHECK_FILE, default={})
			if silent and not automatic_silent and \
					settings.get('announced') == status.latest:
				return
			settings['announced'] = status.latest
			save_json(UPDATE_CHECK_FILE)
			portable_dir = (
				portable_app_dir() if PLATFORM == 'Windows' else None
			)
			if portable_dir is not None:
				message = PORTABLE_INSTALL_MESSAGE
			elif _installer_assets():
				message = INSTALL_MESSAGE
			else:
				message = UPDATE_MESSAGE
			if automatic_silent:
				if not show_update_countdown(
					AUTO_UPDATE_COUNTDOWN_MESSAGE.format(
						status.latest, status.installed
					),
					auto_update.COUNTDOWN_SECONDS
				):
					return
				_install(status.latest, portable_dir, silent=True)
				return
			answer = show_alert(
				message % (status.latest, status.installed),
				YES | NO, YES
			)
			if answer & YES:
				_install(
					status.latest, portable_dir,
					silent=auto_update.is_enabled() and auto_update.is_supported()
				)
		finally:
			if not silent:
				clear_status_message()


def _installer_assets():
	"""The release assets to try in order, or () to open the releases page."""
	if PLATFORM == 'Mac':
		architectures = [mac_architecture()]
		if architectures[0] != MAC_ROSETTA_ARCHITECTURE:
			architectures.append(MAC_ROSETTA_ARCHITECTURE)
		return tuple(MAC_DISK_IMAGE % arch for arch in architectures)
	asset = INSTALLER_ASSETS.get(PLATFORM)
	return (asset,) if asset is not None else ()


def _install(latest, portable_dir=None, silent=False):
	assets = (PORTABLE_ASSET,) if portable_dir is not None else _installer_assets()
	if not assets:
		QDesktopServices.openUrl(QUrl(links.RELEASES))
		return

	paths = [os.path.join(tempfile.gettempdir(), asset) for asset in assets]
	for stale in paths:
		if os.path.exists(stale):
			os.remove(stale)
	downloaded = []
	error = []

	task = None

	def download_update():
		for asset, candidate in zip(assets, paths):
			url = DOWNLOAD_URL % (links.GITHUB_REPO, latest, asset)
			try:
				net.download(url, candidate, task)
			except HTTPError as e:
				# Only a missing asset moves on; a fallback must not hide
				# an outage or a server error.
				if e.code != HTTP_NOT_FOUND or candidate == paths[-1]:
					error.append(e)
					return
				continue
			except (URLError, OSError) as e:
				error.append(e)
				return
			downloaded.append(candidate)
			return

	task = Task('Downloading ' + assets[0], fn=download_update)
	submit_task(task)
	if error:
		show_alert(DOWNLOAD_ERROR % error[0])
		QDesktopServices.openUrl(QUrl(links.RELEASES))
		return
	if not downloaded or not os.path.exists(downloaded[0]):
		return
	path = downloaded[0]

	if portable_dir is not None:
		try:
			source_dir = extract_update(
				path,
				os.path.join(tempfile.gettempdir(), PORTABLE_UPDATE_DIR)
			)
			start_swap(source_dir, portable_dir)
		except (OSError, ValueError, zipfile.BadZipFile) as e:
			show_alert(DOWNLOAD_ERROR % e)
			QDesktopServices.openUrl(QUrl(links.RELEASES))
			return
		sys.exit(0)
		return

	if PLATFORM == 'Windows':
		parameters = auto_update.installer_parameters() if silent else None
		if auto_update.start_installer(path, parameters):
			sys.exit(0)
	else:
		Popen(['open', path])
