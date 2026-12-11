import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

import file_contents
import fixtures
from parser import parser


def _session(root):
	profile = root / 'profile'
	profile.mkdir(parents=True, exist_ok=True)
	return {'profile': str(profile)}


class FileContentsTest(TestCase):
	def test_reads_text_and_reports_digest(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session = _session(root)
			path = root / 'right' / 'hello.txt'
			path.parent.mkdir()
			text = 'héllo\n'
			path.write_text(text, encoding='utf-8')
			result = file_contents.read_file_contents(path, session, 4096)
		self.assertEqual((len(text.encode()), hashlib.sha256(text.encode()).hexdigest(),
			text, False), (result.size, result.sha256, result.text, result.truncated))

	def test_preview_is_limited_but_digest_covers_the_file(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session = _session(root)
			path = root / 'right' / 'long.txt'
			path.parent.mkdir()
			content = b'abcdefghij'
			path.write_bytes(content)
			result = file_contents.read_file_contents(path, session, 4)
		self.assertEqual((10, hashlib.sha256(content).hexdigest(), 'abcd', True),
			(result.size, result.sha256, result.text, result.truncated))

	def test_decodes_invalid_utf8_with_replacement(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session = _session(root)
			path = root / 'right' / 'broken.txt'
			path.parent.mkdir()
			path.write_bytes(b'a\xffb')
			result = file_contents.read_file_contents(path, session, 4096)
		self.assertEqual('a\ufffdb', result.text)

	def test_refuses_paths_outside_session_missing_directories_and_links(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session_root = root / 'session'
			session_root.mkdir()
			session = _session(session_root)
			outside = root / 'outside.txt'
			outside.write_text('outside', encoding='utf-8')
			folder = session_root / 'folder'
			folder.mkdir()
			for path in (outside, root / 'missing', folder):
				with self.subTest(path=path), self.assertRaises(ValueError):
					file_contents.read_file_contents(path, session, 4096)
			inside = session_root / 'real.txt'
			inside.write_text('inside', encoding='utf-8')
			link = root / 'link.txt'
			try:
				os.symlink(inside, link)
			except (OSError, NotImplementedError) as error:
				self.skipTest('symlinks are not available: %s' % error)
			with self.assertRaises(ValueError):
				file_contents.read_file_contents(link, session, 4096)

	def test_compares_archive_member_and_handles_missing_member(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session = _session(root)
			archive = fixtures.make_archive_fixture(root / 'left', 6)
			session['archive'] = str(archive)
			copy = root / 'right' / 'file_00005.txt'
			copy.parent.mkdir()
			copy.write_text('archive fixture 5\n', encoding='utf-8')
			result = file_contents.read_file_contents(copy, session, 4096)
			self.assertEqual({'name': 'file_00005.txt', 'size': 18,
				'sha256': hashlib.sha256(b'archive fixture 5\n').hexdigest(),
				'matches': True}, result.archive_member.__dict__)
			copy.write_text('changed', encoding='utf-8')
			self.assertFalse(file_contents.read_file_contents(
				copy, session, 4096).archive_member.matches)
			other = root / 'right' / 'not-in-archive.txt'
			other.write_text('other', encoding='utf-8')
			self.assertIsNone(file_contents.read_file_contents(
				other, session, 4096).archive_member)
			session.pop('archive')
			self.assertIsNone(file_contents.read_file_contents(
				copy, session, 4096).archive_member)

	def test_resolves_pane_relative_names_and_refuses_archive_panes(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			session = _session(root)
			file = root / 'left' / 'file_00000.txt'
			file.parent.mkdir()
			file.write_text('archive fixture 0\n', encoding='utf-8')
			state = {'panes': [{'path': file.parent.as_uri()}]}
			self.assertEqual(file, file_contents.resolve_file(
				'file_00000.txt', session, state))
			with self.assertRaisesRegex(ValueError, 'regular folders'):
				file_contents.resolve_file('x.txt', session,
					{'panes': [{'path': 'zip:///archive.zip'}]})


class FileContentsParserTest(TestCase):
	def test_accepts_defaults_and_options(self):
		args = parser().parse_args(['file-contents', 'x.txt'])
		self.assertEqual((0, 4096), (args.pane, args.bytes))
		args = parser().parse_args([
			'file-contents', '--pane', '1', '--bytes', '10', 'x.txt'])
		self.assertEqual((1, 10), (args.pane, args.bytes))
