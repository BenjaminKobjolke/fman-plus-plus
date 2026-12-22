"""Custom steps and declarations for real locked-file delete recordings."""

from dataclasses import dataclass

from automated_screenshot_connector import DemoScript


@dataclass(frozen=True)
class RunLockedDeleteDemo:
	mode: str
	locker_count: int


LOCKED_DELETE_CLIPS = {
	demo_id: DemoScript(
		id=demo_id,
		name=name,
		steps=(
			RunLockedDeleteDemo(mode, 1),
			RunLockedDeleteDemo(mode, 2),
		),
	)
	for demo_id, name, mode in (
		(68, 'visual-locked-delete-trash', 'trash'),
		(69, 'visual-locked-delete-permanent', 'permanent'),
	)
}
