"""Record active and canceled batch deletion tasks in demos 36 and 37."""

from automated_screenshot_connector import DemoScript, Pause, PressKey, Screenshot

from fman.impl.demo import ScreenStill


def _delete_progress_demo(demo_id, action, folder_index, delete_key):
	name = f'delete-{action}-progress'
	steps = [Pause(1.5), PressKey('Return')]
	if folder_index:
		steps.append(PressKey('Down'))
	steps += [
		Pause(0.8), PressKey('Return'), Pause(0.8), PressKey('Ctrl+A'),
		PressKey(delete_key), Pause(1.0), PressKey('Return'), Pause(3.0),
		Screenshot(f'{name}-window'), Pause(1.0),
		ScreenStill(f'{name}-screen'), PressKey('Escape'), Pause(2.0),
		ScreenStill(f'{name}-canceled'), Pause(1.0),
	]
	return DemoScript(id=demo_id, name=name, steps=tuple(steps))


DELETE_PROGRESS_CLIPS = {
	36: _delete_progress_demo(36, 'trash', 0, 'F8'),
	37: _delete_progress_demo(37, 'permanent', 1, 'Shift+Delete'),
}
