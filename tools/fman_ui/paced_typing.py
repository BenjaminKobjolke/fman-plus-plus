"""Send one key request at a time and observe its effect on the chosen list."""

from functools import partial
import time
from typing import Callable, Mapping

from paced_typing_args import PacedTypingOptions, TypingTarget
from paced_typing_readout import (
	DIALOG_PATH, KEYS_PATH, PANE_FILES_PATH, LetterObservation, PacedTypingResult,
	PaneReadout, PopupReadout, TimedObservation, require_no_dialog, validate_key_reply,
)


def run_paced_typing(
		options: PacedTypingOptions, session: Mapping[str, object], api: Callable,
		*, clock: Callable[[], float] = time.monotonic,
		sleep: Callable[[float], None] = time.sleep,
) -> PacedTypingResult:
	"""Collect evidence after dispatch has applied the session input fence."""
	session_id = session.get('session_id')
	if not isinstance(session_id, str) or not session_id:
		raise RuntimeError('Paced typing requires a named session.')

	get = partial(api, session, 'GET')
	baseline = _observe(options.target, get, clock)
	interval = options.interval_ms / 1000
	previous_start = None
	letters = []
	for index, character in enumerate(options.text):
		due = baseline.end if previous_start is None else previous_start + interval
		_wait_until(due, clock, sleep)
		_check_target(options.target, get)
		send_start = clock()
		reply = api(session, 'POST', KEYS_PATH, {'text': character})
		send_end = clock()
		validate_key_reply(reply)
		snapshot = _observe(options.target, get, clock)
		letters.append(LetterObservation(
			character, options.text[:index + 1], send_start, send_end,
			None if previous_start is None else send_start - previous_start,
			max(0.0, send_start - due), snapshot,
		))
		# A slow read moves the next deadline forward with the actual send.
		previous_start = send_start

	_wait_until(letters[-1].send_start + options.settle_ms / 1000, clock, sleep)
	return PacedTypingResult(session_id, options, baseline, tuple(letters),
		_observe(options.target, get, clock))


def _wait_until(deadline: float, clock: Callable[[], float],
		sleep: Callable[[float], None]) -> None:
	remaining = deadline - clock()
	if remaining > 0:
		sleep(remaining)


def _check_target(target: TypingTarget, get: Callable[[str], object]) -> None:
	response = get(DIALOG_PATH)
	if target is TypingTarget.POPUP:
		PopupReadout.from_response(response)
	else:
		require_no_dialog(response)


def _observe(target: TypingTarget, get: Callable[[str], object],
		clock: Callable[[], float]) -> TimedObservation:
	if target is TypingTarget.POPUP:
		start = clock()
		readout = PopupReadout.from_response(get(DIALOG_PATH))
	else:
		require_no_dialog(get(DIALOG_PATH))
		start = clock()
		readout = PaneReadout.from_response(get(PANE_FILES_PATH))
	return TimedObservation(start, clock(), readout)
