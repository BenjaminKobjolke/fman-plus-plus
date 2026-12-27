"""Typed identity, evidence and CLI output for a held sync check."""

from dataclasses import asdict, dataclass, field, replace
from typing import TYPE_CHECKING

from global_hotkey_models import Outcome
from status_check import StatusCheckResult, StatusSnapshot
from sync_result_check_args import SyncResultOptions

if TYPE_CHECKING:
	from tools.create_media.DemoAccount.demo_account.driver_sync_names import (
		SyncCommandEvent, SyncDialog, SyncRuntimeState,
	)


class CheckStopped(RuntimeError):
	"""The observation ended before a pass could be established."""

	def __init__(self, reason: str, outcome: Outcome = Outcome.INCONCLUSIVE) -> None:
		super().__init__(reason)
		self.outcome = outcome


@dataclass(frozen=True)
class DialogReadout:
	"""Live dialog fields shared with the fixture's message box history."""

	type: str
	title: str
	text: str

	@classmethod
	def from_response(cls, response: object) -> 'DialogReadout | None':
		match response:
			case {'dialog': None}:
				return None
			case {'dialog': {
				'type': str(kind), 'title': str(title), 'text': str(text),
			}}:
				return cls(kind, title, text)
		raise CheckStopped('The dialog endpoint returned a malformed response.')

	def matches(self, event: 'SyncDialog') -> bool:
		return (self.type in ('MessageBox', 'QMessageBox')
			and (self.title, self.text) == (event.title, event.text))


@dataclass(frozen=True)
class SyncCheckIdentity:
	"""The requested session and command evidence the driver confirmed."""

	session_id: str
	hold_id: str
	start_id: str | None = None
	pid: int | None = None
	invocation: int | None = None


@dataclass
class SyncCheckResult:
	"""Collect raw evidence as it arrives, including on an inconclusive check."""

	options: SyncResultOptions
	identity: SyncCheckIdentity = field(init=False)
	status: Outcome = Outcome.INCONCLUSIVE
	reason: str | None = None
	baseline: StatusSnapshot | None = None
	dialog_count: int = 0
	command_sequence: int = 0
	command_ended: bool = False
	timing: StatusCheckResult | None = None
	dialog: DialogReadout | None = None
	dialog_status: StatusSnapshot | None = None

	def __post_init__(self) -> None:
		self.identity = SyncCheckIdentity(self.options.session_id, self.options.hold_id)

	def identify(self, state: 'SyncRuntimeState') -> None:
		self.identity = replace(self.identity, start_id=state.start_id, pid=state.pid)

	def accept(self, invocation: 'SyncCommandEvent', state: 'SyncRuntimeState') -> None:
		self.identity = replace(self.identity, invocation=invocation.invocation)
		self.command_sequence = max(event.sequence for event in state.commands)
		self.dialog_count = len(state.dialogs)

	def to_dict(self) -> dict[str, object]:
		return {
			'identity': asdict(self.identity),
			'target': self.options.target.value, 'expect': self.options.expect.value,
			'status': self.status.value, 'reason': self.reason,
			'baseline': None if self.baseline is None else self.baseline.to_dict(),
			'dialog_count_before_release': self.dialog_count,
			'command_sequence_before_release': self.command_sequence,
			'command_ended': self.command_ended,
			'timing': None if self.timing is None else self.timing.to_dict(),
			'dialog': None if self.dialog is None else asdict(self.dialog),
			'dialog_status': (
				None if self.dialog_status is None else self.dialog_status.to_dict()),
		}
