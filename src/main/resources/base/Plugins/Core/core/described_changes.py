"""Types shared with the fman API for Describe Changes."""
from core.fman_api_models import FmanApiError
from dataclasses import asdict, dataclass
from enum import Enum


class ChangeOperationType(Enum):
	"""A file operation proposed in a Describe Changes response."""

	COPY = 'copy'
	DELETE = 'delete'
	MOVE = 'move'
	RENAME = 'rename'


@dataclass(frozen=True)
class DescribedItem:
	"""File or folder metadata sent with the user's description."""

	name: str
	is_directory: bool
	size_bytes: int | None
	modified_at: str | None

	def to_json(self) -> dict[str, object]:
		return asdict(self)


@dataclass(frozen=True)
class DescribeChangesRequest:
	"""The first message and the metadata needed to propose changes."""

	message: str
	current_time: str
	folder_name: str
	other_folder_name: str | None
	items: tuple[DescribedItem, ...]

	def to_json(self) -> dict[str, object]:
		return {
			'message': self.message,
			'current_time': self.current_time,
			'folder_name': self.folder_name,
			'other_folder_name': self.other_folder_name,
			'items': [item.to_json() for item in self.items]
		}


@dataclass(frozen=True)
class ChangeOperation:
	"""A proposed operation before validation against local folders."""

	type: ChangeOperationType
	source: str
	target: str | None
	other_pane: bool

	@classmethod
	def from_json(cls, data: object) -> 'ChangeOperation | None':
		if not isinstance(data, dict):
			return None
		try:
			kind = ChangeOperationType(data['type'])
			source = data['from']
			target = data['to']
			other_pane = data['other_pane']
		except (KeyError, ValueError):
			return None
		if not isinstance(source, str) or not isinstance(other_pane, bool):
			return None
		if kind == ChangeOperationType.DELETE:
			if target is not None:
				return None
		elif not isinstance(target, str):
			return None
		return cls(kind, source, target, other_pane)


@dataclass(frozen=True)
class DescribedChanges:
	"""The supported operations and optional message from a completed answer."""

	operations: tuple[ChangeOperation, ...]
	message: str | None

	@classmethod
	def from_json(cls, data: object) -> 'DescribedChanges':
		if not isinstance(data, dict):
			raise FmanApiError('Invalid Describe changes response: expected an object')
		rows = data.get('operations')
		if not isinstance(rows, list):
			raise FmanApiError(
				'Invalid Describe changes response: operations must be a list'
			)
		message = data.get('message')
		if message is not None and not isinstance(message, str):
			raise FmanApiError(
				'Invalid Describe changes response: message must be text'
			)
		operations = []
		for row in rows:
			operation = ChangeOperation.from_json(row)
			if operation is not None:
				operations.append(operation)
		return cls(tuple(operations), message)


def describe_changes_error_message(data: dict[str, object]) -> str | None:
	"""Prefer a validation detail to the general message."""
	details = data.get('details')
	if isinstance(details, dict):
		for detail in details.values():
			if isinstance(detail, str) and detail.strip():
				return detail
	message = data.get('message')
	return message if isinstance(message, str) and message.strip() else None
