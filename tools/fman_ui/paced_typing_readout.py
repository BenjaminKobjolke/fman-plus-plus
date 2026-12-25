"""Validate local API replies and represent the evidence from one typing run."""

from dataclasses import asdict, dataclass

from paced_typing_args import PacedTypingOptions


DIALOG_PATH = '/v1/dialog'
PANE_FILES_PATH = '/v1/files?pane=0'
KEYS_PATH = '/v1/keys'
_QUICKSEARCH_TYPES = frozenset(('Quicksearch', 'QuicksearchWindow'))


def _dialog(response: object) -> dict | None:
	if isinstance(response, dict) and 'dialog' in response:
		dialog = response['dialog']
		if dialog is None or (
			isinstance(dialog, dict) and isinstance(dialog.get('type'), str)
		):
			return dialog
	raise RuntimeError(f'{DIALOG_PATH} returned a malformed dialog response.')


def require_no_dialog(response: object) -> None:
	dialog = _dialog(response)
	if dialog is not None:
		raise RuntimeError(
			f'Pane typing requires no open dialog. Found {dialog["type"]}.')


def validate_key_reply(response: object) -> None:
	if not isinstance(response, dict) or response.get('ok') is not True:
		raise RuntimeError(f'{KEYS_PATH} returned a malformed acknowledgement.')


@dataclass(frozen=True)
class PopupRow:
	"""One displayed Quicksearch result in the order sent by fman."""

	title: str
	hint: str
	description: str

	@classmethod
	def from_response(cls, item: object) -> 'PopupRow':
		match item:
			case {
				'title': str(title), 'hint': str(hint),
				'description': str(description),
			}:
				return cls(title, hint, description)
		raise RuntimeError(f'{DIALOG_PATH} returned a malformed Quicksearch row.')


@dataclass(frozen=True)
class PopupReadout:
	"""The query and exact list reported by the open Quicksearch dialog."""

	query: str
	title: str
	footer: str
	items: tuple[PopupRow, ...]
	current_index: int | None

	@classmethod
	def from_response(cls, response: object) -> 'PopupReadout':
		dialog = _dialog(response)
		if dialog is None or dialog['type'] not in _QUICKSEARCH_TYPES:
			found = 'no dialog' if dialog is None else dialog['type']
			raise RuntimeError(
				f'Popup typing requires an open Quicksearch dialog. Found {found}.')
		query, title, footer = (dialog.get(key) for key in ('value', 'title', 'text'))
		items = dialog.get('items')
		index = dialog.get('current_index')
		if (
			not all(isinstance(value, str) for value in (query, title, footer))
			or not isinstance(items, list)
			or 'current_index' not in dialog
			or (index is not None and (
				type(index) is not int or not 0 <= index < len(items)))
		):
			raise RuntimeError(
				f'{DIALOG_PATH} returned a malformed Quicksearch snapshot.')
		rows = tuple(PopupRow.from_response(item) for item in items)
		return cls(query, title, footer, rows, index)

	def to_dict(self) -> dict:
		return {
			'query': self.query, 'title': self.title, 'footer': self.footer,
			'items': [asdict(item) for item in self.items],
			'current_index': self.current_index, 'count': len(self.items),
		}


@dataclass(frozen=True)
class PaneReadout:
	"""Full displayed file URL list from the active pane."""

	files: tuple[str, ...]

	@classmethod
	def from_response(cls, response: object) -> 'PaneReadout':
		if isinstance(response, dict):
			pane = response.get('pane')
			files = response.get('files')
			if type(pane) is int and pane == 0 and isinstance(files, list) and all(
				isinstance(file, str) for file in files
			):
				return cls(tuple(files))
		raise RuntimeError(f'{PANE_FILES_PATH} returned a malformed file list.')

	def to_dict(self) -> dict:
		return {'files': list(self.files), 'count': len(self.files)}


def _milliseconds(seconds: float) -> float:
	return round(seconds * 1000, 3)


@dataclass(frozen=True)
class TimedObservation:
	"""A displayed list and the monotonic time bracket of its read."""

	start: float
	end: float
	readout: PopupReadout | PaneReadout

	def to_dict(self, origin: float) -> dict:
		return {'start_ms': _milliseconds(self.start - origin),
			'end_ms': _milliseconds(self.end - origin), **self.readout.to_dict()}


@dataclass(frozen=True)
class LetterObservation:
	"""One acknowledged send followed by an immediate list observation."""

	character: str
	text_sent: str
	send_start: float
	send_end: float
	gap: float | None
	lateness: float
	snapshot: TimedObservation

	def to_dict(self, origin: float) -> dict:
		return {
			'character': self.character, 'text_sent': self.text_sent,
			'send_start_ms': _milliseconds(self.send_start - origin),
			'send_end_ms': _milliseconds(self.send_end - origin),
			'actual_gap_ms': None if self.gap is None else _milliseconds(self.gap),
			'late_by_ms': _milliseconds(self.lateness),
			'snapshot': self.snapshot.to_dict(origin),
		}


@dataclass(frozen=True)
class PacedTypingResult:
	"""All list and timing evidence, with the baseline end as the time origin."""

	session_id: str
	options: PacedTypingOptions
	baseline: TimedObservation
	letters: tuple[LetterObservation, ...]
	final_observation: TimedObservation

	def to_dict(self) -> dict:
		origin = self.baseline.end
		return {
			'session_id': self.session_id, 'target': self.options.target.value,
			'interval_ms': self.options.interval_ms,
			'settle_ms': self.options.settle_ms,
			'elapsed_ms': _milliseconds(self.final_observation.end - origin),
			'baseline': self.baseline.to_dict(origin),
			'letters': [letter.to_dict(origin) for letter in self.letters],
			'final_observation': self.final_observation.to_dict(origin),
		}
