import argparse
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'fman_ui'))

import editor_file
import fixtures
from parser import parser
import test_editor
from test_fman_ui_theme_reload import FakeLinksApi


def _session(root):
	profile = root / 'profile'
	profile.mkdir(exist_ok=True)
	return {'profile': str(profile)}


def _symlink_or_skip(test, link, target):
	try:
		os.symlink(target, link)
	except (OSError, NotImplementedError) as error:
		test.skipTest('symlinks are not available: %s' % error)


class TestEditorSettingTest(TestCase):
	def test_runs_the_stand_in_with_the_session_root_and_file(self):
		with TemporaryDirectory() as temp:
			python = Path(temp) / 'python.exe'
			python.write_text('', encoding='utf-8')
			with patch.dict(os.environ, {'FMAN_PYTHON': str(python)}), \
				patch.object(test_editor, '_IS_WINDOWS', False):
				setting = test_editor.test_editor_setting(Path('C:/s'))
		self.assertEqual({'args': [
			str(python), str(Path(test_editor.__file__).resolve()),
			'--session-root', str(Path('C:/s')), '{file}',
		]}, setting)

	def test_doubles_braces_in_the_session_root(self):
		with patch.dict(os.environ, {'FMAN_PYTHON': 'python'}):
			setting = test_editor.test_editor_setting(Path('C:/a{b}'))
		self.assertEqual(str(Path('C:/a{{b}}')), setting['args'][3])
		self.assertEqual(str(Path('C:/a{b}')),
			setting['args'][3].format(file='x'))

	def test_prefers_a_sibling_pythonw_on_windows(self):
		with TemporaryDirectory() as temp:
			python = Path(temp) / 'python.exe'
			pythonw = Path(temp) / 'pythonw.exe'
			with patch.dict(os.environ, {'FMAN_PYTHON': str(python)}), \
				patch.object(test_editor, '_IS_WINDOWS', True):
				self.assertEqual(str(python), test_editor.editor_python())
				pythonw.write_text('', encoding='utf-8')
				self.assertEqual(str(pythonw), test_editor.editor_python())

	def test_adds_the_editor_to_missing_or_editorless_core_settings(self):
		root = Path('C:/s')
		self.assertIn('editor', test_editor.with_test_editor(None, root))
		original = {'theme': 'Dark'}
		merged = test_editor.with_test_editor(original, root)
		self.assertEqual('Dark', merged['theme'])
		self.assertEqual(
			test_editor.test_editor_setting(root), merged['editor'])
		self.assertNotIn('editor', original)

	def test_refuses_an_editor_from_core_settings(self):
		with self.assertRaisesRegex(ValueError, '--test-editor'):
			test_editor.with_test_editor({'editor': {'args': ['x']}}, 'C:/s')


class TestEditorRecordTest(TestCase):
	def test_records_a_profile_file(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			theme = root / 'profile' / 'Themes' / 'Dark.json'
			theme.parent.mkdir(parents=True)
			theme.write_text('{}', encoding='utf-8')
			test_editor.record_file(theme, root)
			receipt = json.loads((root / fixtures.TEST_EDITOR_RECEIPT)
				.read_text(encoding='utf-8'))
			self.assertEqual(str(theme.resolve()), receipt['path'])
			self.assertEqual([], [
				p.name for p in root.rglob('.*')])

	def test_refuses_files_outside_the_profile_missing_or_directories(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			(root / 'profile' / 'Themes').mkdir(parents=True)
			outside = Path(temp) / 'personal.json'
			outside.write_text('{}', encoding='utf-8')
			for requested in (outside, root / 'profile' / 'missing.json',
					root / 'profile' / 'Themes'):
				with self.assertRaises(ValueError):
					test_editor.record_file(requested, root)
			self.assertFalse((root / fixtures.TEST_EDITOR_RECEIPT).exists())

	def test_refuses_a_symlink(self):
		with TemporaryDirectory() as temp:
			root = Path(temp)
			target = root / 'profile' / 'real.json'
			target.parent.mkdir()
			target.write_text('{}', encoding='utf-8')
			link = root / 'profile' / 'link.json'
			_symlink_or_skip(self, link, target)
			with self.assertRaisesRegex(ValueError, 'linked'):
				test_editor.record_file(link, root)

	def test_main_reports_a_refusal_on_stderr(self):
		with TemporaryDirectory() as temp:
			stderr = io.StringIO()
			with patch.object(sys, 'stderr', stderr):
				code = test_editor.main([
					'--session-root', temp, str(Path(temp) / 'missing.json')])
		self.assertEqual(1, code)
		self.assertTrue(stderr.getvalue().strip())


class EditorFileTest(TestCase):
	def _opened(self, root, content='{"name": "Dark"}'):
		session = _session(root)
		theme = root / 'profile' / 'Themes' / 'Dark.json'
		theme.parent.mkdir(exist_ok=True)
		theme.write_text(content, encoding='utf-8')
		test_editor.record_file(theme, root)
		return session, theme

	def test_needs_a_receipt(self):
		with TemporaryDirectory() as temp:
			with self.assertRaisesRegex(RuntimeError, '--test-editor.*Edit'):
				editor_file.edit_file(_session(Path(temp)), [], [])

	def test_refuses_a_receipt_outside_the_profile(self):
		with TemporaryDirectory() as temp:
			root = Path(temp) / 'session'
			root.mkdir()
			session = _session(root)
			outside = Path(temp) / 'personal.json'
			outside.write_text('{}', encoding='utf-8')
			(root / fixtures.TEST_EDITOR_RECEIPT).write_text(
				json.dumps({'path': str(outside)}), encoding='utf-8')
			with self.assertRaises(ValueError):
				editor_file.edit_file(session, ['a=1'], [])
			self.assertEqual('{}', outside.read_text(encoding='utf-8'))

	def test_refuses_json_that_is_not_an_object(self):
		with TemporaryDirectory() as temp:
			session, _ = self._opened(Path(temp), '[1]')
			self.assertIsNone(editor_file.edit_file(session, [], [])['contents'])
			with self.assertRaisesRegex(ValueError, 'object'):
				editor_file.edit_file(session, ['a=1'], [])

	def test_reads_without_changes(self):
		with TemporaryDirectory() as temp:
			session, theme = self._opened(Path(temp))
			result = editor_file.edit_file(session, [], [])
		self.assertEqual({
			'path': str(theme.resolve()), 'changed': False, 'removed': {},
			'contents': {'name': 'Dark'}, 'text': '{"name": "Dark"}',
			'atomic': True,
		}, result)

	def test_reads_a_broken_file_as_text(self):
		with TemporaryDirectory() as temp:
			session, _ = self._opened(Path(temp), '{ broken')
			result = editor_file.edit_file(session, [], [])
			with self.assertRaisesRegex(ValueError, '--text'):
				editor_file.edit_file(session, ['a=1'], [])
			with self.assertRaisesRegex(ValueError, '--text'):
				editor_file.edit_file(session, [], ['a'])
		self.assertEqual(('{ broken', None, False), (
			result['text'], result['contents'], result['changed']))

	def test_writes_exact_text(self):
		with TemporaryDirectory() as temp:
			session, theme = self._opened(Path(temp))
			result = editor_file.edit_file(session, [], [], text='{ broken')
			saved = theme.read_text(encoding='utf-8')
		self.assertEqual('{ broken', saved)
		self.assertEqual(('{ broken', None, True), (
			result['text'], result['contents'], result['changed']))

	def test_refuses_text_with_sets_or_removes(self):
		with TemporaryDirectory() as temp:
			session, theme = self._opened(Path(temp))
			for sets, removes in ((['a=1'], []), ([], ['name'])):
				with self.assertRaisesRegex(ValueError, '--text'):
					editor_file.edit_file(session, sets, removes, text='{}')
			saved = theme.read_text(encoding='utf-8')
		self.assertEqual('{"name": "Dark"}', saved)

	def test_saves_atomically_by_default_and_in_place_on_request(self):
		with TemporaryDirectory() as temp:
			session, theme = self._opened(Path(temp))
			with patch.object(editor_file, 'write_text_atomic',
					wraps=test_editor.write_text_atomic) as atomic:
				editor_file.edit_file(session, [], [], text='{"a": 1}')
				self.assertEqual(1, atomic.call_count)
				result = editor_file.edit_file(
					session, ['b=2'], [], atomic=False)
				self.assertEqual(1, atomic.call_count)
			saved = json.loads(theme.read_text(encoding='utf-8'))
		self.assertFalse(result['atomic'])
		self.assertEqual({'a': 1, 'b': 2}, saved)

	def test_sets_strings_numbers_and_missing_parents(self):
		with TemporaryDirectory() as temp:
			session, theme = self._opened(Path(temp))
			result = editor_file.edit_file(
				session, ['colors.a=#112233', 'opacity=0.9'], [])
			text = theme.read_text(encoding='utf-8')
			leftovers = [p.name for p in theme.parent.iterdir()]
		expected = {'name': 'Dark', 'colors': {'a': '#112233'}, 'opacity': 0.9}
		self.assertTrue(result['changed'])
		self.assertEqual(expected, result['contents'])
		self.assertEqual(json.dumps(expected, indent=2) + '\n', text)
		self.assertEqual(['Dark.json'], leftovers)

	def test_removes_keys_and_reports_missing_ones(self):
		with TemporaryDirectory() as temp:
			session, theme = self._opened(
				Path(temp), '{"colors": {"a": "#112233", "b": "#000000"}}')
			result = editor_file.edit_file(
				session, [], ['colors.a', 'colors.zz', 'missing.key'])
			saved = json.loads(theme.read_text(encoding='utf-8'))
		self.assertEqual({'colors.a': True, 'colors.zz': False,
			'missing.key': False}, result['removed'])
		self.assertEqual({'colors': {'b': '#000000'}}, saved)

	def test_refuses_malformed_assignments(self):
		for text in ('colors.a', '=1', 'colors..a=1'):
			with self.assertRaises(ValueError):
				editor_file.parse_assignment(text)

	def test_run_waits_for_the_reload_only_after_a_write(self):
		with TemporaryDirectory() as temp:
			session, _ = self._opened(Path(temp))
			api = FakeLinksApi([[], ["Theme 'Dark' reloaded."]])
			read = editor_file.run_editor_file(argparse.Namespace(
				set=None, remove=None, text=None, in_place=False, settle=500),
				session, api)
			self.assertEqual([], api.calls)
			written = editor_file.run_editor_file(argparse.Namespace(
				set=['a=1'], remove=None, text=None, in_place=True,
				settle=500), session, api)
		self.assertIsNone(read['reload'])
		self.assertFalse(written['atomic'])
		self.assertEqual(True, written['reload']['ok'])
		self.assertEqual("Theme 'Dark' reloaded.", written['reload']['text'])


class TestEditorParserTest(TestCase):
	def test_accepts_test_editor_and_editor_file(self):
		self.assertTrue(parser().parse_args(
			['launch', '--test-editor']).test_editor)
		self.assertFalse(parser().parse_args(['launch']).test_editor)
		args = parser().parse_args([
			'editor-file', '--set', 'a=b', '--set', 'c=d', '--remove', 'e',
			'--settle', '0'])
		self.assertEqual(('editor-file', ['a=b', 'c=d'], ['e'], 0), (
			args.action, args.set, args.remove, args.settle))
		self.assertEqual(5000, parser().parse_args(['editor-file']).settle)

	def test_accepts_text_and_in_place(self):
		args = parser().parse_args([
			'editor-file', '--text', 'x', '--in-place', '--settle', '100'])
		self.assertEqual(('x', True, 100), (
			args.text, args.in_place, args.settle))
		args = parser().parse_args(['editor-file'])
		self.assertEqual((None, False), (args.text, args.in_place))


if __name__ == '__main__':
	from unittest import main
	main()
