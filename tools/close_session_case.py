"""Isolated session directories and mocked cleanup for driver close tests."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))
import fman_ui
from cleanup_stages import CleanupResult, CleanupStage, CleanupStages
import session_reaper
import session_select

SESSION_ID = 'a' * 32
OTHER_ID = 'b' * 32
ALREADY_REMOVED = 'Session directory already removed; cleanup complete.'


def recycled(count):
	return CleanupResult(CleanupStage.RECYCLE_BIN, 0, count)


class CloseSessionCase(TestCase):
	def setUp(self) -> None:
		self.temp = Path(self.enterContext(TemporaryDirectory())).resolve()
		self.root = self.temp / 'fman-ui'
		self.target = self.root / SESSION_ID
		self.metadata = self.target / session_reaper.SESSION_FILE
		self.current = self.root / session_select.CURRENT_FILE
		self.enterContext(patch.dict(os.environ, {'TEMP': str(self.temp)}))
		self.stages = Mock(spec=CleanupStages, wraps=CleanupStages())
		self.recycle = self.stages.clean_recycle_bin
		self.recycle.return_value = recycled(0)
		self.enterContext(patch.object(session_reaper, 'CleanupStages',
			return_value=self.stages))
		self.kill = self.enterContext(patch.object(
			session_reaper, 'kill_process', autospec=True))
		self.unmap = self.enterContext(patch.object(
			session_reaper, 'unmap_session_drive', autospec=True))
		self.stop_phone = self.enterContext(patch.object(
			session_reaper, 'stop_virtual_phone', autospec=True))

	def _data(self, session_id: str, **fields) -> dict:
		return {'session_id': session_id,
			'profile': str(self.root / session_id / 'profile'),
			'pid': 123, 'start_time': 4.5, **fields}

	def _write_session(self, session_id: str = SESSION_ID, **fields) -> Path:
		root = self.root / session_id
		root.mkdir(parents=True)
		(root / session_reaper.SESSION_FILE).write_text(
			json.dumps(self._data(session_id, **fields)), encoding='utf-8')
		return root

	def _write_current(self, session_id: str = SESSION_ID, **fields) -> None:
		session_reaper.write_json_atomic(self.current, self._data(session_id, **fields))

	def _cli(self, *args: str) -> tuple[int, dict]:
		output = StringIO()
		with redirect_stdout(output):
			status = fman_ui.main(list(args))
		return status, json.loads(output.getvalue())

	def _assert_already_removed(self, status: int, output: dict,
			removed: int = 0) -> None:
		self.assertEqual(0, status, output)
		self.assertEqual({'ok': True, 'recycle_bin_entries_removed': removed,
			'message': ALREADY_REMOVED}, output)
