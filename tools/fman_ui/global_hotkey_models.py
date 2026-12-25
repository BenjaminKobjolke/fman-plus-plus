"""Typed evidence, outcomes and fixture chords of the global hotkey check."""

from dataclasses import asdict, dataclass, field
from enum import StrEnum

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_ALT = 0x12
_CHORD_MODIFIERS = MOD_CONTROL | MOD_ALT | MOD_SHIFT
_CHORD_MODIFIER_KEYS = (VK_CONTROL, VK_ALT, VK_SHIFT)

SETTING = 'global_hotkey'
REMOVE_KEY = 'Backspace'
SHORTCUT_DIALOG = '_ShortcutDialog'
# The texts fman.impl.global_hotkey shows; importing it would pull in Qt.
SET_MESSAGE = 'Global hotkey set to %s.'
REMOVED_MESSAGE = 'Global hotkey removed.'
IN_USE_MESSAGE = 'Global hotkey is already in use: %s'


@dataclass(frozen=True)
class Chord:
	name: str
	function_key: int

	@property
	def modifiers(self) -> int:
		return _CHORD_MODIFIERS

	@property
	def virtual_keys(self) -> tuple[int, ...]:
		return (*_CHORD_MODIFIER_KEYS, self.function_key)


# F12 is reserved for debuggers and Windows-key chords belong to the shell.
FIXTURE_CHORDS = (
	Chord('Ctrl+Alt+Shift+F11', 0x7A),
	Chord('Ctrl+Alt+Shift+F10', 0x79),
	Chord('Ctrl+Alt+Shift+F9', 0x78),
)


class Outcome(StrEnum):
	PASSED = 'passed'
	FAILED = 'failed'
	INCONCLUSIVE = 'inconclusive'


class Reason(StrEnum):
	UNSAFE_SESSION = 'unsafe_session'
	SHORTCUT_ALREADY_SET = 'shortcut_already_set'
	DIALOG_OPEN = 'dialog_open'
	OWNERSHIP_LOST = 'ownership_lost'
	CHECK_RUNNING = 'check_running'
	DESKTOP_UNAVAILABLE = 'desktop_unavailable'
	KEYS_HELD = 'keys_held'
	NO_FREE_CHORD = 'no_free_chord'
	CHORD_TAKEN = 'chord_taken'
	FOREGROUND_DENIED = 'foreground_denied'
	FOREGROUND_LOST = 'foreground_lost'
	INPUT_BLOCKED = 'input_blocked'
	NOT_OBSERVED = 'not_observed'
	CONFLICT_ACCEPTED = 'conflict_accepted'
	SETTING_NOT_SAVED = 'setting_not_saved'
	SETTINGS_CHANGED = 'settings_changed'
	NOT_ACTIVATED = 'not_activated'
	NOT_MINIMIZED = 'not_minimized'
	QUIT_FORCED = 'quit_forced'
	QUIT_EXIT_CODE = 'quit_exit_code'
	EXIT_CODE_UNKNOWN = 'exit_code_unknown'
	CHORD_NOT_RELEASED = 'chord_not_released'
	RESTART_FAILED = 'restart_failed'
	CLEANUP_FAILED = 'cleanup_failed'
	DRIVER_ERROR = 'driver_error'


class CheckStop(Exception):
	"""End the check early with a known outcome."""

	def __init__(self, outcome: Outcome, reason: Reason, detail: str = ''):
		super().__init__(detail or reason.value)
		self.outcome = outcome
		self.reason = reason
		self.detail = detail


def failed(reason: Reason, detail: str = '') -> CheckStop:
	return CheckStop(Outcome.FAILED, reason, detail)


def inconclusive(reason: Reason, detail: str = '') -> CheckStop:
	return CheckStop(Outcome.INCONCLUSIVE, reason, detail)


@dataclass(frozen=True)
class ProcessIdentity:
	pid: int
	created: float


@dataclass(frozen=True)
class FmanTarget:
	process: ProcessIdentity
	hwnd: int


@dataclass(frozen=True)
class ShutdownObservation:
	process: ProcessIdentity
	elapsed_seconds: float
	exit_code: int | None
	request_error: str | None
	forced: bool


@dataclass(frozen=True)
class RegistrationProbe:
	acquired: bool
	released: bool


@dataclass(frozen=True)
class WindowObservation:
	hwnd: int
	pid: int | None
	visible: bool
	minimized: bool
	foreground: bool


@dataclass(frozen=True)
class SetterObservation:
	message_id: int
	message: str
	saved_chord: str | None


@dataclass
class ActivationEvidence:
	background: WindowObservation | None = None
	activated: WindowObservation | None = None
	minimized: WindowObservation | None = None


@dataclass
class RestartEvidence:
	startup_dialog: dict | None = None
	startup_message: str | None = None
	saved_chord: str | None = None
	other_settings_kept: bool = False


@dataclass
class CleanupEvidence:
	shortcut_removed: bool = False
	chord_released: bool = False
	fman_terminated: bool = False
	errors: list[str] = field(default_factory=list)


@dataclass
class HotkeyCheckResult:
	session_id: str
	build: dict | None
	status: Outcome = Outcome.INCONCLUSIVE
	reason: Reason | None = None
	detail: str = ''
	chord: str | None = None
	original_process: ProcessIdentity | None = None
	new_process: ProcessIdentity | None = None
	conflict: SetterObservation | None = None
	setup: SetterObservation | None = None
	before_restart: ActivationEvidence | None = None
	shutdown: ShutdownObservation | None = None
	release_probe: RegistrationProbe | None = None
	restart: RestartEvidence | None = None
	after_restart: ActivationEvidence | None = None
	cleanup: CleanupEvidence | None = None

	def record_stop(self, stop: CheckStop) -> None:
		self.status = stop.outcome
		self.reason = stop.reason
		self.detail = stop.detail

	def to_dict(self) -> dict:
		return asdict(self)
