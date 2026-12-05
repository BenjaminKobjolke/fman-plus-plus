from io import BytesIO
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from core.fs.local.windows.mtp import (
	MtpFileSystem, _normalize_com_errors, _ShellNamespace
)


class MtpFileSystemTest(TestCase):

	def setUp(self):
		self.shell = Mock(spec=_ShellNamespace)
		self.fs = MtpFileSystem(shell=self.shell)

	def test_lists_connected_devices(self):
		self.shell.devices.return_value = ['Virtual Phone']

		self.assertEqual(['Virtual Phone'], self.fs.get_devices())

	def test_shell_discovery_excludes_non_usb_shell_folders(self):
		shell = _ShellNamespace()
		items = [
			('Virtual Phone', None, True, False, 'usb#vid_1209&pid_0010', None),
			('Media server', None, True, False, 'uuid:media-server', None),
		]

		with patch.object(shell, '_children', return_value=items):
			self.assertEqual(['Virtual Phone'], shell.devices())

	def test_lists_devices_and_nested_folders(self):
		self.shell.iterdir.side_effect = lambda path: {
			'': ['Virtual Phone'],
			'Virtual Phone': ['Internal storage'],
			'Virtual Phone/Internal storage': ['DCIM'],
			'Virtual Phone/Internal storage/DCIM': ['photo.jpg'],
		}[path]

		self.assertEqual(['Virtual Phone'], list(self.fs.iterdir('')))
		self.assertEqual(
			['DCIM'], list(self.fs.iterdir('Virtual Phone/Internal storage'))
		)
		self.assertEqual(
			['photo.jpg'],
			list(self.fs.iterdir('Virtual Phone/Internal storage/DCIM')),
		)

	def test_resolve_returns_stable_url_for_device_and_child(self):
		self.shell.resolve.side_effect = lambda path: path

		url = self.fs.resolve('Virtual Phone/Internal storage/hello world.txt')

		self.assertEqual(
			'mtp://Virtual%20Phone/Internal%20storage/hello%20world.txt', url
		)
		self.assertEqual(
			url,
			self.fs.resolve('Virtual Phone/Internal storage/hello world.txt'),
		)

	def test_resolve_decodes_url_escaped_shell_item_names(self):
		self.shell.resolve.side_effect = lambda path: path

		url = self.fs.resolve('Virtual%20Phone/Internal storage')

		self.assertEqual('mtp://Virtual%20Phone/Internal%20storage', url)
		self.shell.resolve.assert_called_once_with(
			'Virtual Phone/Internal storage'
		)

	def test_detects_directories_and_files(self):
		self.shell.exists.side_effect = lambda path: path in {
			'Virtual Phone/Internal storage',
			'Virtual Phone/Internal storage/photo.jpg',
		}
		self.shell.is_dir.side_effect = lambda path: path.endswith('storage')

		self.assertTrue(self.fs.is_dir('Virtual Phone/Internal storage'))
		self.assertTrue(self.fs.exists('Virtual Phone/Internal storage/photo.jpg'))
		self.assertFalse(self.fs.is_dir('Virtual Phone/Internal storage/photo.jpg'))

	def test_open_returns_binary_read_stream(self):
		stream = BytesIO(b'photo data')
		self.shell.open.return_value = stream

		with self.fs.open('Virtual Phone/Internal storage/photo.jpg', 'rb') as result:
			self.assertEqual(b'photo data', result.read())

		self.shell.open.assert_called_once_with(
			'Virtual Phone/Internal storage/photo.jpg', 'rb'
		)

	def test_open_does_not_support_writing_to_device(self):
		with self.assertRaisesRegex(ValueError, "Mode must be 'rb'"):
			self.fs.open('Virtual Phone/Internal storage/photo.jpg', 'wb')

	def test_disconnected_device_is_reported_as_missing(self):
		self.shell.exists.return_value = False
		self.shell.iterdir.side_effect = FileNotFoundError

		self.assertFalse(self.fs.exists('Virtual Phone/Internal storage'))
		with self.assertRaises(FileNotFoundError):
			self.fs.iterdir('Virtual Phone/Internal storage')

	def test_inaccessible_item_errors_are_preserved(self):
		self.shell.iterdir.side_effect = PermissionError('Access denied')

		with self.assertRaisesRegex(PermissionError, 'Access denied'):
			list(self.fs.iterdir('Virtual Phone/Internal storage'))

	def test_disconnected_shell_com_error_becomes_missing_item(self):
		self.assert_com_error_maps_to(0x8007048F, FileNotFoundError)

	def test_access_denied_shell_com_error_becomes_permission_error(self):
		self.assert_com_error_maps_to(0x80070005, PermissionError)

	def assert_com_error_maps_to(self, hresult, expected_error):
		class ShellError(Exception):
			def __init__(self):
				self.hresult = hresult

		class Boundary:
			@_normalize_com_errors
			def call(self, path):
				raise ShellError()

		with patch.dict('sys.modules', {
			'pywintypes': SimpleNamespace(com_error=ShellError),
		}):
			with self.assertRaises(expected_error) as raised:
				Boundary().call('device/file')

		self.assertEqual(('device/file',), raised.exception.args)

	def test_unrelated_shell_com_error_is_preserved(self):
		class ShellError(Exception):
			hresult = 0x80004005

		class Boundary:
			@_normalize_com_errors
			def call(self, path):
				raise ShellError('unexpected')

		with patch.dict('sys.modules', {
			'pywintypes': SimpleNamespace(com_error=ShellError),
		}):
			with self.assertRaisesRegex(ShellError, 'unexpected'):
				Boundary().call('device/file')
