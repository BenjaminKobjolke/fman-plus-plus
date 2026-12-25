from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import MenuSource, Modifiers, \
	ShellTarget, TargetKind
from fman.impl.system_context_menu.targets import MAX_TARGET_CHARACTERS, \
	MAX_TARGET_COUNT, resolve_target
from unittest import TestCase, skipUnless
from unittest.mock import patch


def make_source(
	directory='file://C:/dir', selected=(), clicked=None, cursor=None,
	by_keyboard=False
):
	return MenuSource(
		directory, tuple(selected), clicked, cursor, by_keyboard, (10, 20),
		Modifiers.NONE
	)


def items(*paths):
	return ShellTarget(TargetKind.ITEMS, paths)


def background(path):
	return ShellTarget(TargetKind.BACKGROUND, (path,))


@skipUnless(is_windows(), 'Windows shell targets')
class ResolveTargetTest(TestCase):
	def test_clicked_selected_item_targets_whole_selection(self):
		selected = ['file://C:/dir/a.txt', 'file://C:/dir/sub']
		self.assertEqual(
			items(r'C:\dir\a.txt', r'C:\dir\sub'),
			resolve_target(make_source(selected=selected, clicked=selected[1]))
		)

	def test_item_click_outside_selection_is_not_guessed(self):
		self.assertIsNone(resolve_target(make_source(
			selected=['file://C:/dir/a'], clicked='file://C:/dir/b',
			cursor='file://C:/dir/b'
		)))

	def test_background_click_ignores_selection_and_cursor(self):
		self.assertEqual(background(r'C:\dir'), resolve_target(make_source(
			selected=['file://C:/dir/a'], cursor='file://C:/dir/b'
		)))

	def test_keyboard_prefers_selection_over_cursor(self):
		self.assertEqual(items(r'C:\dir\a'), resolve_target(make_source(
			selected=['file://C:/dir/a'], clicked='file://C:/dir/b',
			cursor='file://C:/dir/b', by_keyboard=True
		)))

	def test_keyboard_falls_back_to_cursor_even_when_scrolled_away(self):
		self.assertEqual(items(r'C:\dir\b'), resolve_target(make_source(
			cursor='file://C:/dir/b', by_keyboard=True
		)))

	def test_keyboard_in_empty_directory_targets_background(self):
		self.assertEqual(
			background(r'C:\dir'), resolve_target(make_source(by_keyboard=True))
		)

	def test_drive_root(self):
		self.assertEqual(
			background('C:\\'), resolve_target(make_source('file://C:'))
		)
		self._check_item('file://C:', 'C:\\')
		self._check_item('file://C:/a', r'C:\a')

	def test_unc_paths(self):
		self.assertEqual(
			background(r'\\server\share'),
			resolve_target(make_source('file:////server/share'))
		)
		self._check_item('file:////server/share/a', r'\\server\share\a')
		self._check_item('file:////server/share', r'\\server\share')

	def test_characters_are_kept_literally(self):
		for name in (
			'100%25 & %PATH%.txt', 'a#b', 'Grüße 日本語 🎉.txt',
			' leading', "it's (1); ^x", '.gitignore'
		):
			with self.subTest(name=name):
				self._check_item('file://C:/dir/' + name, 'C:\\dir\\' + name)

	def test_other_schemes_are_unsupported(self):
		for url in (
			'zip://C:/a.zip/x', 'ftp://host/x', 'drives://C:', 'network://srv'
		):
			with self.subTest(url=url):
				self._check_unsupported(url)

	def test_paths_the_shell_would_not_read_literally_are_unsupported(self):
		for path in (
			'', 'relative/x', 'C:x', '/x', '//server', '//?/C:/x', '//./C:',
			'C:/dir/../x', 'C:/dir//x', 'C:/dir/x.', 'C:/dir/x ',
			'C:/dir/x:stream', 'C:/dir/a\\b', 'C:/dir/NUL'
		):
			with self.subTest(path=path):
				self._check_unsupported('file://' + path)

	def test_one_unsupported_item_rejects_whole_selection(self):
		for other in (
			'zip://C:/dir/b', 'file://C:/elsewhere/b', 'file://C:', 'file://D:/dir/b'
		):
			with self.subTest(other=other):
				selected = ['file://C:/dir/a', other]
				self.assertIsNone(resolve_target(
					make_source(selected=selected, clicked=selected[0])
				))

	def test_root_and_its_child_do_not_share_a_parent(self):
		selected = ['file://C:', 'file://C:/a']
		self.assertIsNone(resolve_target(
			make_source(selected=selected, clicked=selected[0])
		))

	def test_too_many_items_are_unsupported(self):
		selected = ['file://C:/dir/%d' % i for i in range(MAX_TARGET_COUNT + 1)]
		self.assertIsNone(resolve_target(
			make_source(selected=selected, clicked=selected[0])
		))
		del selected[-1]
		self.assertEqual(MAX_TARGET_COUNT, len(resolve_target(
			make_source(selected=selected, clicked=selected[0])
		).paths))

	def test_too_many_characters_are_unsupported(self):
		self._check_unsupported('file://C:/' + 'x' * MAX_TARGET_CHARACTERS)

	def _check_item(self, url, path):
		self.assertEqual(
			items(path), resolve_target(make_source(selected=[url], clicked=url))
		)

	def _check_unsupported(self, url):
		self.assertIsNone(
			resolve_target(make_source(selected=[url], clicked=url)), 'item'
		)
		self.assertIsNone(resolve_target(make_source(url)), 'background')


class OtherPlatformTest(TestCase):
	def test_no_target_outside_windows(self):
		with patch(
			'fman.impl.system_context_menu.targets.is_windows', return_value=False
		):
			self.assertIsNone(resolve_target(make_source()))
