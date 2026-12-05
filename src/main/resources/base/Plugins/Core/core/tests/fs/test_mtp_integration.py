from fman import PLATFORM
from unittest import TestCase, skipIf

from core.fs.local.windows.mtp import MtpFileSystem


@skipIf(PLATFORM != 'Windows', 'MTP Shell namespace only exists on Windows')
class MtpIntegrationTest(TestCase):

	def test_browses_virtual_phone_and_reads_a_file(self):
		fs = MtpFileSystem()
		if 'Virtual Phone' not in fs.get_devices():
			self.skipTest('Virtual Phone MTP test device is not connected')

		device_path = 'Virtual Phone'
		device_items = fs.iterdir(device_path)
		if 'Internal storage' in device_items:
			device_path += '/Internal storage'
			device_items = fs.iterdir(device_path)

		self.assertIn('Documents', device_items)
		self.assertIn('Empty folder', device_items)
		unicode_name = next(
			name for name in device_items if 'Ü' in name or 'ü' in name
		)
		self.assertTrue(fs.exists(device_path + '/' + unicode_name))
		self.assertTrue(fs.is_dir(device_path + '/Empty folder'))
		self.assertEqual([], list(fs.iterdir(device_path + '/Empty folder')))

		documents = device_path + '/Documents'
		self.assertIn('Notes', fs.iterdir(documents))
		self.assertIn('todo.txt', fs.iterdir(documents + '/Notes'))
		with fs.open(device_path + '/README.txt', 'rb') as stream:
			self.assertIn(b'Sample file on the virtual phone.', stream.read())
