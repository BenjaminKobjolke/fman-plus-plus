"""Arguments and timing requirements for the held sync result check."""

from argparse import ArgumentParser, ArgumentTypeError, Namespace
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from fman_impl_loader import load_driver_sync_names
from session_select import is_session_id
from status_check import DEFAULT_WAIT_MS

if TYPE_CHECKING:
	from tools.create_media.DemoAccount.demo_account.driver_sync_names import (
		SyncRequest,
	)


SYNC_RESULT_CHECK = 'sync-result-check'
SYNC_STATUS_OFFSETS_MS = (1500, 4200, 5600)
_MAX_WAIT_MS = 60000
_names = load_driver_sync_names()


class ResultMode(StrEnum):
	"""Select the expected presentation of the sync result."""

	STATUS = 'status'
	DIALOG = 'dialog'


@dataclass(frozen=True)
class SyncResultOptions:
	"""A specific held request and the evidence to wait for after its release."""

	session_id: str
	hold_id: str
	target: 'SyncRequest'
	expect: ResultMode
	contains: str
	wait_ms: int

	@classmethod
	def from_args(cls, args: Namespace) -> 'SyncResultOptions':
		return cls(args.session, args.hold_id, _names.SyncRequest(args.target),
			ResultMode(args.expect), args.contains, args.wait)


def add_sync_result_check_parser(add_parser: Callable[..., ArgumentParser]) -> None:
	command = add_parser(SYNC_RESULT_CHECK, help='release and observe one held sync')
	command.add_argument('--session', required=True, type=_session_id)
	command.add_argument('--hold-id', required=True, type=_hold_id)
	command.add_argument('--target', required=True,
		choices=[target.value for target in _names.SyncRequest])
	command.add_argument('--expect', required=True, choices=list(ResultMode))
	command.add_argument('--contains', required=True, type=_nonempty_text)
	command.add_argument('--wait', type=_wait_ms, default=DEFAULT_WAIT_MS,
		help='milliseconds to acquire the result after release (default: %(default)s)')


def _session_id(value: str) -> str:
	if not is_session_id(value):
		raise ArgumentTypeError('must be the session ID returned by launch')
	return value


def _hold_id(value: str) -> str:
	if not _names.is_sync_id(value):
		raise ArgumentTypeError('must be the hold ID returned by sync-fixture-hold')
	return value


def _nonempty_text(value: str) -> str:
	if not value.strip():
		raise ArgumentTypeError('must not be empty')
	return value


def _wait_ms(text: str) -> int:
	value = int(text)
	if not 1 <= value <= _MAX_WAIT_MS:
		raise ArgumentTypeError(f'must be between 1 and {_MAX_WAIT_MS} ms')
	return value
