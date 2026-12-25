"""Drive fman's own global hotkey setting inside one disposable session."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable
from urllib.error import URLError

from bounded_wait import Phase, Timing
from global_hotkey_models import (
	FmanTarget, IN_USE_MESSAGE, ProcessIdentity, REMOVED_MESSAGE, Reason,
	REMOVE_KEY, SETTING, SET_MESSAGE, SHORTCUT_DIALOG, SetterObservation,
	ShutdownObservation, inconclusive,
)
from guards import check_inside_fixtures, fence_roots, regular_file_inside
from session_api import DEFAULT_REQUEST_TIMEOUT
from status_check import STATUS_PATH, StatusSnapshot

# The setter command answers only once its dialog closes. Waiting longer would
# leave the dialog open to keys typed by whoever is at the computer.
_COMMAND_ACK_SECONDS = .1


@dataclass(frozen=True)
class Lifecycle:
	"""What the check borrows from the driver to reach and restart fman."""
	root: Path
	api: Callable
	restart: Callable[[dict, Callable[[ShutdownObservation], None]], dict]
	identity: Callable[[dict], tuple[int, float] | None]
	kill: Callable[[int, float], None]


class HotkeySession:
	def __init__(self, session: dict, lifecycle: Lifecycle,
			timing: Timing) -> None:
		self._session = session
		self._lifecycle = lifecycle
		self._timing = timing

	def require_disposable(self) -> None:
		"""Refuse a session whose profile or fixtures leave its own folder."""
		root = self._lifecycle.root.resolve() / self._session['session_id']
		profile = Path(self._session['profile'])
		if profile.resolve() != root / 'profile':
			raise inconclusive(Reason.UNSAFE_SESSION,
				'The profile is outside the session folder.')
		if any(not Path(self._session[side]).resolve().is_relative_to(root)
				for side in ('left', 'right')):
			raise inconclusive(Reason.UNSAFE_SESSION,
				'The check needs the generated fixture folders.')
		if 'demo' in self._session:
			raise inconclusive(Reason.UNSAFE_SESSION,
				'A demo session sends its own keys.')

	def target(self) -> FmanTarget:
		"""Return fman's verified process and the window it reported."""
		pid = self._session.get('fman_pid')
		created = self._session.get('fman_start_time')
		if pid is None or created is None or \
				self._lifecycle.identity(self._session) != (pid, created):
			raise inconclusive(Reason.OWNERSHIP_LOST,
				'The session\'s fman process could not be verified.')
		hwnd = (self._session.get('window') or {}).get('hwnd')
		if not isinstance(hwnd, int) or isinstance(hwnd, bool) or hwnd <= 0:
			raise inconclusive(Reason.OWNERSHIP_LOST,
				'The session has no fman window handle.')
		return FmanTarget(ProcessIdentity(pid, created), hwnd)

	def require_idle(self) -> None:
		phase = self._timing.phase()
		state = self._request('GET', '/v1/state', phase)
		try:
			check_inside_fixtures(state, fence_roots(self._session))
		except RuntimeError as error:
			raise inconclusive(Reason.UNSAFE_SESSION, str(error)) from error
		dialog = self._dialog(phase)
		if dialog is not None:
			raise inconclusive(Reason.DIALOG_OPEN,
				'%s is open.' % dialog.get('type', 'A dialog'))

	def read_settings(self) -> dict:
		profile = Path(self._session['profile'])
		path = regular_file_inside(profile / 'Local' / 'Settings.json',
			profile, 'global-hotkey-check')
		settings = json.loads(path.read_text(encoding='utf-8'))
		if not isinstance(settings, dict):
			raise ValueError('The session settings are not a JSON object.')
		return settings

	def saved_chord(self) -> str | None:
		return self.read_settings().get(SETTING) or None

	def other_settings(self) -> dict:
		settings = self.read_settings()
		settings.pop(SETTING, None)
		return settings

	def last_message_id(self) -> int:
		return self._status(self._timing.phase()).message_id

	def last_message(self) -> str | None:
		return self._status(self._timing.phase()).message_text

	def record_shortcut(self, key: str) -> SetterObservation:
		"""Answer fman's Set global hotkey dialog and return its new message."""
		self.require_idle()
		phase = self._timing.phase()
		previous_id = self._status(phase).message_id
		self._start_setter(phase)
		if not phase.wait_until(lambda: self._shortcut_dialog_open(phase)):
			answered = self.last_message_id() > previous_id
			raise inconclusive(Reason.NOT_OBSERVED,
				'Something else answered the shortcut dialog.' if answered
				else 'The shortcut dialog did not open.')
		self._request('POST', '/v1/keys', phase, {'keys': [key]})
		expected = (REMOVED_MESSAGE,) if key == REMOVE_KEY else (
			SET_MESSAGE % key, IN_USE_MESSAGE % key)
		phase = self._timing.phase()
		def read_answer() -> StatusSnapshot | None:
			status = self._status(phase)
			is_answer = status.message_id > previous_id and \
				status.message_text in expected
			return status if is_answer else None
		answer = phase.poll(read_answer)
		if answer is None:
			raise inconclusive(Reason.NOT_OBSERVED,
				'fman showed no new global hotkey message.')
		return SetterObservation(
			answer.message_id, answer.message_text, self.saved_chord())

	def dismiss_shortcut_dialog(self) -> None:
		phase = self._timing.phase()
		if not self._shortcut_dialog_open(phase):
			return
		self._request('POST', '/v1/keys', phase, {'keys': ['Escape']})
		phase.wait_until(lambda: not self._shortcut_dialog_open(phase))

	def _start_setter(self, phase: Phase) -> None:
		payload = {'name': 'set_global_hotkey', 'args': {}, 'pane': 0}
		try:
			self._request('POST', '/v1/command', phase, payload,
				longest=_COMMAND_ACK_SECONDS)
		except TimeoutError:
			pass
		except URLError as error:
			if not isinstance(error.reason, TimeoutError):
				raise

	def _shortcut_dialog_open(self, phase: Phase) -> bool:
		return (self._dialog(phase) or {}).get('type') == SHORTCUT_DIALOG

	def _dialog(self, phase: Phase) -> dict | None:
		return self._request('GET', '/v1/dialog', phase).get('dialog')

	def _status(self, phase: Phase) -> StatusSnapshot:
		return StatusSnapshot.from_response(
			self._request('GET', STATUS_PATH, phase))

	def _request(self, method: str, path: str, phase: Phase,
			payload: dict | None = None,
			longest: float = DEFAULT_REQUEST_TIMEOUT) -> dict:
		timeout = min(longest, phase.remaining())
		if not timeout:
			raise inconclusive(Reason.NOT_OBSERVED,
				'fman answered too slowly for this phase.')
		return self._lifecycle.api(
			self._session, method, path, payload, timeout=timeout)
