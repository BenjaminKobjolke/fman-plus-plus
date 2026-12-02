from fman import PLATFORM
from fman.url import as_os_path, as_url, join, splitscheme
from core import LocalFileSystem
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipIf


@skipIf(PLATFORM != 'Windows', 'Windows-only long-path integration test')
class LongPathsIntegrationTest(TestCase):
	def test_navigate_and_copy_deep_tree(self):
		with TemporaryDirectory() as tmp_dir:
			root_url = as_url(tmp_dir)
			source_url = join(root_url, 'source')
			Path(as_os_path(source_url)).mkdir()
			current_url = source_url
			segments = []
			for index in range(7):
				name = 'level_%d_%s' % (index, 'x' * 34)
				segments.append(name)
				current_url = join(current_url, name)
				Path(as_os_path(current_url)).mkdir()
			file_url = join(current_url, 'payload.txt')
			Path(as_os_path(file_url)).write_text('deep tree contents')
			self.assertGreater(len(as_os_path(file_url)), 260)

			fs = LocalFileSystem()
			current_path = splitscheme(source_url)[1]
			for name in segments:
				self.assertIn(name, fs.iterdir(current_path))
				current_url = join(as_url(current_path), name)
				self.assertNotIn('\\\\?\\', current_url)
				current_path = splitscheme(current_url)[1]
			self.assertIn('payload.txt', fs.iterdir(current_path))
			self.assertEqual(
				file_url,
				fs.resolve(splitscheme(file_url)[1]),
			)

			copy_url = join(root_url, 'copy')
			fs.copy(source_url, copy_url)
			copied_file_url = join(copy_url, *segments, 'payload.txt')
			self.assertNotIn('\\\\?\\', copied_file_url)
			with fs.open(splitscheme(copied_file_url)[1], 'rb') as stream:
				self.assertEqual(b'deep tree contents', stream.read())
