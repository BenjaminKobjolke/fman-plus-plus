"""Types shared with the fman API for Describe Changes."""
from enum import Enum


class ChangeOperationType(Enum):
	"""A file operation proposed in a Describe Changes response."""

	COPY = 'copy'
	DELETE = 'delete'
	MOVE = 'move'
	RENAME = 'rename'
