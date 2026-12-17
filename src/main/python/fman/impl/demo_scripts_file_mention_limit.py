"""Focused FileMention result captures for the capped and default index sizes."""

from automated_screenshot_connector import (
	DemoScript, Pause, Screenshot, TypeText,
)

from fman.impl.demo_file_mention_steps import (
	CaptureFileMentionResult, FileMentionExpectation, OpenFileMentionSearch,
	PrepareFileMentionDemo,
)


FILE_MENTION_LIMIT_CLIPS = {
	62: DemoScript(
		id=62,
		name='visual-file-mention-limit',
		steps=(
			Pause(1.0),
			PrepareFileMentionDemo(62),
			Pause(1.0), OpenFileMentionSearch(FileMentionExpectation.CAPPED),
			Screenshot('file-mention-limit-goto'), Pause(0.5),
			TypeText('@'), Pause(1.0), TypeText('file_'), Pause(6.0),
			CaptureFileMentionResult(FileMentionExpectation.CAPPED),
		),
	),
	63: DemoScript(
		id=63,
		name='visual-file-mention-default',
		steps=(
			Pause(1.0),
			PrepareFileMentionDemo(63),
			Pause(1.0), OpenFileMentionSearch(FileMentionExpectation.DEFAULT),
			Screenshot('file-mention-default-goto'), Pause(0.5),
			TypeText('@'), Pause(1.0), TypeText('file_'), Pause(6.0),
			CaptureFileMentionResult(FileMentionExpectation.DEFAULT),
		),
	),
}
