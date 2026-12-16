"""Focused screenshots of the real opt-in command-error report flow."""

from automated_screenshot_connector import (
	Command, DemoScript, Pause, PressKey,
)

from fman.impl.demo_command_error import (
	CaptureCommandErrorState, CommandErrorState,
)
from fman.impl.ui_command_error_names import (
	COMMAND_PALETTE_TEXT, RECORDING_DEMO_ID, RECORDING_DEMO_NAME,
	RECORDING_STILL_DIALOG, RECORDING_STILL_DISMISSED,
	RECORDING_STILL_SEND_FOCUSED, RECORDING_STILL_SENT,
)


def command_error_report_steps():
	return (
		Pause(1.0),
		PressKey('Ctrl+Shift+P'), Pause(1.6), Command('select theme'),
		Pause(1.6), Command('Dark'), Pause(1.6),
		PressKey('Escape'), Pause(1.6),
		PressKey('Ctrl+Shift+P'), Pause(1.6),
		Command(COMMAND_PALETTE_TEXT),
		CaptureCommandErrorState(
			CommandErrorState.DIALOG, RECORDING_STILL_DIALOG,
		),
		Pause(1.0),
		PressKey('Escape'),
		CaptureCommandErrorState(
			CommandErrorState.DISMISSED, RECORDING_STILL_DISMISSED,
		),
		Pause(1.0),
		PressKey('Ctrl+Shift+P'),
		Pause(1.6), Command(COMMAND_PALETTE_TEXT),
		CaptureCommandErrorState(
			CommandErrorState.SEND_FOCUSED, RECORDING_STILL_SEND_FOCUSED,
		),
		Pause(1.0),
		PressKey('Return'),
		CaptureCommandErrorState(
			CommandErrorState.SENT, RECORDING_STILL_SENT,
		),
		# Leave the app and its local receiver alive while the async report arrives.
		Pause(12.0),
	)


COMMAND_ERROR_CLIPS = {
	RECORDING_DEMO_ID: DemoScript(
		id=RECORDING_DEMO_ID,
		name=RECORDING_DEMO_NAME,
		steps=command_error_report_steps(),
	),
}
