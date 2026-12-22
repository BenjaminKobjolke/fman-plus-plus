"""Tests for owned locked-delete recording fixtures."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock
from unittest.mock import patch

from fman.impl.demo_locked_delete_fixture import LockedDeleteFixture


@skipUnless(sys.platform == 'win32', 'requires Windows file sharing')
class LockedDeleteWindowsIntegrationTest(TestCase):
	def test_real_owned_helpers_lock_files_and_are_discoverable(self):
		from core.fs.local.lock_finder import find_locking_processes, list_files

		root = Path(__file__).resolve().parents[5]
		fixture = LockedDeleteFixture(
			root / 'tools/create_media/demo_lock_file.ps1')
		self.addCleanup(fixture.close)
		paths = fixture.start(2)
		for path in paths:
			with self.subTest(path=path.name):
				with self.assertRaises(PermissionError):
					path.unlink()
		observed = find_locking_processes(
			[str(path) for path in paths], list_files([str(path) for path in paths]))
		fixture.require_owned_lockers(process.pid for process in observed)
		self.assertEqual(2, len(observed))
		fixture.close()


class LockedDeleteFixtureTest(TestCase):
	def test_passes_paths_as_literal_arguments_and_checks_owned_pid_set(self):
		with TemporaryDirectory(prefix='fixture with spaces-') as root:
			factory = Mock()
			child = Mock(pid=1234)
			child.poll.return_value = None
			factory.return_value = child
			fixture = LockedDeleteFixture(Path(root) / 'helper script.ps1', factory)
			self.addCleanup(fixture.close)
			fixture._wait_until_ready = Mock()
			paths = fixture.start(1)
			args = factory.call_args.args[0]
			self.assertIn(str(paths[0]), args)
			self.assertIn(str(fixture.directory / 'ready-1.txt'), args)
			fixture.require_owned_lockers({1234})
			with self.assertRaisesRegex(RuntimeError, 'Unexpected lock owners'):
				fixture.require_owned_lockers({1234, 5678})

	def test_cleanup_terminates_only_owned_child_and_is_idempotent(self):
		factory = Mock()
		child = Mock(pid=99)
		child.poll.return_value = None
		fixture = LockedDeleteFixture('helper.ps1', factory)
		fixture._children.append((child, fixture.directory / 'ready'))
		fixture.close()
		fixture.close()
		child.terminate.assert_called_once_with()
		child.wait.assert_called_once_with(timeout=3)
		self.assertFalse(fixture.directory.exists())

	def test_close_retries_only_the_child_that_did_not_exit(self):
		stuck_timeout = subprocess.TimeoutExpired('helper', 3)
		stuck = Mock(pid=98)
		stuck.poll.return_value = None
		stuck.wait.side_effect = [stuck_timeout, stuck_timeout, None]
		ended = Mock(pid=99)
		ended.poll.return_value = None
		fixture = LockedDeleteFixture('helper.ps1', Mock())
		self.addCleanup(fixture.close)
		for child in (stuck, ended):
			fixture._children.append((child, fixture.directory / 'ready'))
		with self.assertRaisesRegex(RuntimeError, 'helper 98 did not exit'):
			fixture.close()
		fixture.close()
		self.assertEqual(2, stuck.terminate.call_count)
		ended.terminate.assert_called_once_with()
		self.assertFalse(fixture.directory.exists())

	def test_close_ends_other_children_when_one_cannot_be_terminated(self):
		denied = Mock(pid=98)
		denied.poll.return_value = None
		denied.terminate.side_effect = [PermissionError('denied'), None]
		other = Mock(pid=99)
		other.poll.return_value = None
		fixture = LockedDeleteFixture('helper.ps1', Mock())
		self.addCleanup(fixture.close)
		for child in (denied, other):
			fixture._children.append((child, fixture.directory / 'ready'))
		with self.assertRaisesRegex(RuntimeError, 'denied'):
			fixture.close()
		other.terminate.assert_called_once_with()
		fixture.close()
		self.assertEqual(2, denied.terminate.call_count)

	def test_close_retries_directory_removal(self):
		fixture = LockedDeleteFixture('helper.ps1', Mock())
		self.addCleanup(fixture.close)
		unexpected = fixture.directory / 'unexpected'
		unexpected.mkdir()
		with self.assertRaisesRegex(RuntimeError, 'unexpected fixture contents'):
			fixture.close()
		self.assertTrue(fixture.directory.exists())
		unexpected.rmdir()
		fixture.close()
		self.assertFalse(fixture.directory.exists())

	def test_start_rejects_unsupported_file_count(self):
		fixture = LockedDeleteFixture('helper.ps1')
		self.addCleanup(fixture.close)
		with self.assertRaises(ValueError):
			fixture.start(3)

	def test_early_child_exit_releases_the_fixture(self):
		factory = Mock()
		child = Mock(pid=51)
		child.poll.return_value = 7
		factory.return_value = child
		fixture = LockedDeleteFixture('helper.ps1', factory)
		with patch('fman.impl.demo_locked_delete_fixture.READY_TIMEOUT_S', 0.01):
			with self.assertRaisesRegex(RuntimeError, 'exited before readiness'):
				fixture.start(1)
		self.assertFalse(fixture.directory.exists())

	def test_readiness_must_publish_the_owned_process_id(self):
		factory = Mock()
		child = Mock(pid=51)
		child.poll.return_value = None
		factory.return_value = child
		fixture = LockedDeleteFixture('helper.ps1', factory)
		with patch('fman.impl.demo_locked_delete_fixture.READY_TIMEOUT_S', 0):
			with self.assertRaises(TimeoutError):
				fixture.start(1)
		self.assertFalse(fixture.directory.exists())
