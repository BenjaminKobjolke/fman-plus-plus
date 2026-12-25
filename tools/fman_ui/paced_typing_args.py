"""Command-line options for one bounded paced typing run."""

import argparse
from dataclasses import dataclass
from enum import StrEnum
from typing import Callable


ACTION = 'type-paced'
DEFAULT_INTERVAL_MS = 100
DEFAULT_SETTLE_MS = 1000
MAX_DELAY_MS = 10000
MAX_DURATION_MS = 60000
MAX_TEXT_LENGTH = 64


class TypingTarget(StrEnum):
	"""Select the displayed model that supplies the evidence."""

	POPUP = 'popup'
	PANE = 'pane'


@dataclass(frozen=True)
class PacedTypingOptions:
	"""Validated text, destination and requested timing."""

	text: str
	target: TypingTarget
	interval_ms: int
	settle_ms: int

	def __post_init__(self) -> None:
		if not isinstance(self.text, str) or not (
			1 <= len(self.text) <= MAX_TEXT_LENGTH and self.text.isprintable()
		):
			raise ValueError(
				f'Text must contain 1–{MAX_TEXT_LENGTH} printable characters.')
		if not isinstance(self.target, TypingTarget):
			raise ValueError('--target must be popup or pane.')
		_check_delay('--interval', self.interval_ms, 1)
		_check_delay('--settle', self.settle_ms, 0)
		duration_ms = (len(self.text) - 1) * self.interval_ms + self.settle_ms
		if duration_ms > MAX_DURATION_MS:
			raise ValueError(
				f'Typing duration plus settle must be at most {MAX_DURATION_MS} ms.')

	@classmethod
	def from_args(cls, args: argparse.Namespace) -> 'PacedTypingOptions':
		return cls(args.text, args.target, args.interval, args.settle)


def _check_delay(option: str, value: int, minimum: int) -> None:
	if type(value) is not int or not minimum <= value <= MAX_DELAY_MS:
		raise ValueError(f'{option} must be between {minimum} and {MAX_DELAY_MS} ms.')


def add_paced_typing_parser(
		add_parser: Callable[..., argparse.ArgumentParser],
		bounded_int: Callable[[int, int], Callable[[str], int]],
) -> None:
	"""Register the action using the driver's existing integer parser."""
	command = add_parser(ACTION,
		help='type one character at a time and record the displayed results')
	command.add_argument('text')
	command.add_argument('--target', type=TypingTarget, choices=tuple(TypingTarget),
		required=True)
	command.add_argument('--interval', type=bounded_int(1, MAX_DELAY_MS),
		default=DEFAULT_INTERVAL_MS, metavar='MS')
	command.add_argument('--settle', type=bounded_int(0, MAX_DELAY_MS),
		default=DEFAULT_SETTLE_MS, metavar='MS')
