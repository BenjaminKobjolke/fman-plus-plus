"""The messages between fman and the context menu helper, and their limits."""

from enum import Enum
from fman.impl.system_context_menu.models import ActionSelected, \
	Activity, FailureStage, MenuCancelled, MenuEntry, MenuFailed, MenuRequest, \
	MenuResult, Modifiers, SEPARATOR_CAPTION, ShellInvoked, ShellTarget, \
	TargetKind
from fman.impl.system_context_menu.targets import MAX_TARGET_CHARACTERS, \
	is_valid_target
from secrets import compare_digest
from typing import Any, Callable, Collection, Iterator, TypeVar, Union

import json
import struct

MAX_REPLY_BYTES = 4096
# JSON needs up to 12 bytes for one character. The rest is for the captions.
MAX_REQUEST_BYTES = 12 * MAX_TARGET_CHARACTERS + 1024 * 1024

_LENGTH = struct.Struct('>I')
_T = TypeVar('_T')

class ProtocolError(Exception):
	"""Never quotes the message, because that may contain file names."""

class ResultType(Enum):
	CANCELLED = 'cancelled'
	ACTION = 'action'
	SHELL_INVOKED = 'shell_invoked'
	FAILED = 'failed'

class FrameReader:
	"""Splits a stream into frames: a four byte length, then the content."""
	def __init__(self, max_bytes: int) -> None:
		self._max_bytes = max_bytes
		self._buffer = bytearray()
	def frames(self, data: bytes) -> Iterator[bytes]:
		"""Lazy, so that frames before an invalid one are still delivered."""
		self._buffer += data
		while len(self._buffer) >= _LENGTH.size:
			size, = _LENGTH.unpack_from(self._buffer)
			if size > self._max_bytes:
				raise ProtocolError('Message is too large')
			end = _LENGTH.size + size
			if len(self._buffer) < end:
				return
			frame = bytes(self._buffer[_LENGTH.size:end])
			del self._buffer[:end]
			yield frame

def encode_frame(message: Any, max_bytes: int) -> bytes:
	# ASCII, because Windows file names may contain characters invalid in UTF-8.
	content = json.dumps(message, ensure_ascii=True).encode('ascii')
	if len(content) > max_bytes:
		raise ProtocolError('Message is too large')
	return _LENGTH.pack(len(content)) + content

def encode_hello(token: str) -> bytes:
	return encode_frame({'token': token}, MAX_REPLY_BYTES)

def is_valid_hello(frame: Union[bytes, str], token: str) -> bool:
	try:
		received = _decode(frame, lambda message: message['token'].encode())
	except ProtocolError:
		return False
	return compare_digest(received, token.encode())

def encode_request(request: MenuRequest) -> bytes:
	return encode_frame({
		'kind': request.target.kind.value,
		'paths': request.target.paths,
		'entries': [
			(entry.caption, entry.shortcut, entry.action_id)
			for entry in request.entries
		],
		'position': request.position,
		'modifiers': request.modifiers.value
	}, MAX_REQUEST_BYTES)

def decode_request(frame: Union[bytes, str]) -> MenuRequest:
	return _decode(frame, _to_request)

def encode_activity(activity: Activity) -> bytes:
	return encode_frame({'activity': activity.value}, MAX_REPLY_BYTES)

def encode_action_accepted() -> bytes:
	"""fman's answer to ShellInvoked. Until then, no action may start."""
	return encode_frame({'accepted': True}, MAX_REPLY_BYTES)

def encode_result(result: MenuResult) -> bytes:
	match result:
		case MenuCancelled():
			message = {'result': ResultType.CANCELLED.value}
		case ActionSelected(action_id):
			message = {'result': ResultType.ACTION.value, 'id': action_id}
		case ShellInvoked():
			message = {'result': ResultType.SHELL_INVOKED.value}
		case MenuFailed(stage):
			message = {'result': ResultType.FAILED.value, 'stage': stage.value}
	return encode_frame(message, MAX_REPLY_BYTES)

def decode_reply(
	frame: Union[bytes, str], action_ids: Collection[int]
) -> Union[Activity, MenuResult]:
	"""Only accepts the given IDs: those this session's menu handed out."""
	return _decode(frame, lambda message: _to_reply(message, action_ids))

def _decode(frame: Union[bytes, str], convert: Callable[[Any], _T]) -> _T:
	try:
		return convert(json.loads(frame))
	except (
		AttributeError, LookupError, RecursionError, TypeError, ValueError
	):
		raise ProtocolError('Message is malformed') from None

def _to_request(message: Any) -> MenuRequest:
	paths = _list_of(str, message['paths'])
	entries = tuple(
		MenuEntry(_typed(str, caption), _typed(str, shortcut), action_id)
		for caption, shortcut, action_id in message['entries']
	)
	if any(
		(entry.action_id is None) != (entry.caption == SEPARATOR_CAPTION)
		for entry in entries
	):
		raise ValueError
	target = ShellTarget(TargetKind(message['kind']), paths)
	ids = [e.action_id for e in entries if e.action_id is not None]
	x, y = _list_of(int, message['position'])
	# Native menus report 0 for "cancelled".
	if not is_valid_target(target) or len(set(ids)) != len(ids) \
		or any(_typed(int, id_) < 1 for id_ in ids):
		raise ValueError
	return MenuRequest(
		target, entries, (x, y), Modifiers(_typed(int, message['modifiers']))
	)

def _to_reply(
	message: Any, action_ids: Collection[int]
) -> Union[Activity, MenuResult]:
	if 'activity' in message:
		return Activity(message['activity'])
	match ResultType(message['result']):
		case ResultType.CANCELLED:
			return MenuCancelled()
		case ResultType.ACTION:
			action_id = _typed(int, message['id'])
			if action_id not in action_ids:
				raise ValueError
			return ActionSelected(action_id)
		case ResultType.SHELL_INVOKED:
			return ShellInvoked()
		case ResultType.FAILED:
			return MenuFailed(FailureStage(message['stage']))

def _typed(type_: type[_T], value: Any) -> _T:
	# Not isinstance(...), because JSON's true would then pass for 1.
	if type(value) is not type_:
		raise TypeError
	return value

def _list_of(type_: type[_T], values: Any) -> tuple[_T, ...]:
	return tuple(_typed(type_, value) for value in _typed(list, values))
