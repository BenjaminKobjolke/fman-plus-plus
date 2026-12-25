from fbs_runtime.platform import is_windows
from fman.impl.system_context_menu.models import MenuRequest, Modifiers, \
	ShellTarget, TargetKind
from unittest import TestCase, skipUnless
from unittest.mock import patch

if is_windows():
	from fman.impl.system_context_menu.invocation import CommandInfo, \
		create_command_info, get_pressed_modifiers
	from fman.impl.system_context_menu.shell_menu import ShellMenu
	from fman_unittest.impl.system_context_menu.fake_extension import \
		E_FAIL, FakeExtension, Invocation
	import ctypes

ITEMS, BACKGROUND = TargetKind.ITEMS, TargetKind.BACKGROUND
_OWNER = 0x12345


@skipUnless(is_windows(), 'Windows shell extensions')
class CommandInfoTest(TestCase):
	def test_size_that_windows_expects(self):
		self.assertEqual(104, ctypes.sizeof(CommandInfo))
		self.assertEqual(104, self._create().cbSize)

	def test_names_the_verb_and_owner(self):
		info = self._create(verb=0x7FFE)
		self.assertEqual((0x7FFE, 0x7FFE), (info.lpVerb, info.lpVerbW))
		self.assertEqual(_OWNER, info.hwnd)
		self.assertEqual((-1900, 20), (info.ptInvoke.x, info.ptInvoke.y))
		self.assertEqual(1, info.nShow)

	def test_directory(self):
		for kind, path, expected in (
			(ITEMS, 'C:\\日本\\ä.txt', 'C:\\日本'),
			(ITEMS, 'C:\\', 'C:\\'),
			(ITEMS, '\\\\server\\share\\a', '\\\\server\\share\\'),
			(BACKGROUND, 'C:\\日本', 'C:\\日本')
		):
			with self.subTest(kind=kind, path=path):
				info = self._create(kind, path)
				self.assertEqual(expected, info.lpDirectoryW)

	def test_ansi_directory_is_never_another_one(self):
		self.assertEqual(b'C:\\a', self._create(path='C:\\a\\b').lpDirectory)
		# In no ANSI code page. Windows must not get "C:\\??" instead.
		self.assertIsNone(self._create(path='C:\\😀日ä\\b').lpDirectory)

	def test_flags(self):
		shift, control = 0x10000000, 0x40000000
		for modifiers, expected in (
			(Modifiers.NONE, 0), (Modifiers.SHIFT, shift),
			(Modifiers.CONTROL, control),
			(Modifiers.SHIFT | Modifiers.CONTROL, shift | control)
		):
			with self.subTest(modifiers=modifiers):
				self.assertEqual(
					0x20004100 | expected, self._create(modifiers=modifiers).fMask
				)

	def test_reads_the_keys_that_are_held(self):
		for keys, expected in (
			((), Modifiers.NONE), ((0x10,), Modifiers.SHIFT),
			((0x11,), Modifiers.CONTROL),
			((0x10, 0x11), Modifiers.SHIFT | Modifiers.CONTROL)
		):
			with self.subTest(keys=keys):
				with patch.object(
					ctypes.windll.user32, 'GetKeyState',
					side_effect=lambda key: 0x8000 if key in keys else 0
				):
					self.assertEqual(expected, get_pressed_modifiers())

	def test_reaches_the_extension(self):
		extension = FakeExtension()
		ShellMenu(extension.pointer, 0).invoke(self._create(verb=2))
		self.assertEqual(
			[Invocation(_OWNER, 2, 'C:\\日本')], extension.invocations
		)

	def test_failure_is_raised_and_not_repeated(self):
		extension = FakeExtension()
		extension.invoke_error = E_FAIL
		with self.assertRaises(OSError):
			ShellMenu(extension.pointer, 0).invoke(self._create())
		self.assertEqual(1, len(extension.invocations))

	def _create(
		self, kind=ITEMS, path='C:\\日本\\ä.txt', verb=0,
		modifiers=Modifiers.NONE
	):
		request = MenuRequest(
			ShellTarget(kind, (path,)), (), (-1900, 20),
			# Only decide which entries the menu shows:
			Modifiers.SHIFT | Modifiers.CONTROL
		)
		return create_command_info(request, verb, _OWNER, modifiers)
