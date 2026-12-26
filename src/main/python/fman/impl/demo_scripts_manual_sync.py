"""Stills for status and dialog feedback from both manual sync commands."""

from dataclasses import dataclass
from enum import Enum

from automated_screenshot_connector import DemoScript


MANUAL_SYNC_DEMO_ID = 73
MANUAL_SYNC_DEMO_NAME = 'visual-manual-sync'


class SyncTarget(Enum):
	SETTINGS = 'settings'
	PLUGINS = 'plugins'


@dataclass(frozen=True)
class SyncRun:
	target: SyncTarget
	result: str
	dialog: bool = False

	@property
	def command(self) -> str:
		return f'sync_{self.target.value}'

	@property
	def start(self) -> str:
		return f'Syncing {self.target.value}...'

	@property
	def stills(self) -> tuple[str, str]:
		mode = 'dialog' if self.dialog else 'status'
		prefix = f'manual-sync-{self.target.value}-{mode}'
		return f'{prefix}-start', f'{prefix}-result'


@dataclass(frozen=True)
class ToggleSyncDialog:
	enabled: bool

	@property
	def command(self) -> str:
		return 'toggle_sync_result_dialog'

	@property
	def state(self) -> str:
		return 'on' if self.enabled else 'off'

	@property
	def result(self) -> str:
		return f'Sync result dialog: {self.state}'

	@property
	def stills(self) -> tuple[str]:
		return (f'manual-sync-dialog-{self.state}',)


MANUAL_SYNC_STEPS = (SyncRun, ToggleSyncDialog)
_PLUGINS_UP_TO_DATE = 'Plugins are up to date'
MANUAL_SYNC_CLIPS = {
	MANUAL_SYNC_DEMO_ID: DemoScript(
		id=MANUAL_SYNC_DEMO_ID, name=MANUAL_SYNC_DEMO_NAME,
		steps=(
			SyncRun(SyncTarget.SETTINGS, 'Settings sync: updated command keywords'),
			SyncRun(SyncTarget.PLUGINS, _PLUGINS_UP_TO_DATE),
			ToggleSyncDialog(True),
			SyncRun(SyncTarget.SETTINGS, 'Settings are up to date', dialog=True),
			SyncRun(SyncTarget.PLUGINS, _PLUGINS_UP_TO_DATE, dialog=True),
			ToggleSyncDialog(False),
		),
	),
}
