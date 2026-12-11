from fman.impl import window_glass
from fman.impl.glass import LIGHT, MEDIUM, OFF, STRONG
from fman.impl.window_glass import MIN_BUILD, REASON_NO_TRANSPARENCY, \
	REASON_OLD_WINDOWS, effective_opacity, glass_applies, unsupported_reason
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

import sys

# A list spec, not the winreg module: winreg exists only on Windows.
_WINREG_API = ['HKEY_CURRENT_USER', 'OpenKey', 'QueryValueEx']

class _Machine:
	"""
	Patches the three facts unsupported_reason reads: the platform, the
	Windows build and the Transparency effects registry value (None: the
	value is missing).
	"""
	def __init__(self, windows=True, build=MIN_BUILD, transparency=1):
		self._windows = windows
		self._build = build
		self._transparency = transparency
		self._patches = []
	def __enter__(self):
		registry = MagicMock(spec=_WINREG_API)
		if self._transparency is None:
			registry.OpenKey.side_effect = FileNotFoundError()
		else:
			registry.QueryValueEx.return_value = \
				(self._transparency, 4)  # 4: REG_DWORD
		self._patches = [
			patch.object(window_glass, 'is_windows', return_value=self._windows),
			patch.object(
				sys, 'getwindowsversion', create=True,
				return_value=SimpleNamespace(build=self._build)
			),
			patch.object(window_glass, 'winreg', registry)
		]
		for p in self._patches:
			p.start()
		return self
	def __exit__(self, *_):
		for p in reversed(self._patches):
			p.stop()

class UnsupportedReasonTest(TestCase):
	def test_supported(self):
		with _Machine():
			self.assertIsNone(unsupported_reason())
	def test_newer_build(self):
		with _Machine(build=26300):
			self.assertIsNone(unsupported_reason())
	def test_missing_registry_value_counts_as_on(self):
		with _Machine(transparency=None):
			self.assertIsNone(unsupported_reason())
	def test_old_build(self):
		with _Machine(build=MIN_BUILD - 1):
			self.assertEqual(REASON_OLD_WINDOWS, unsupported_reason())
	def test_not_windows(self):
		with _Machine(windows=False):
			self.assertEqual(REASON_OLD_WINDOWS, unsupported_reason())
	def test_transparency_off(self):
		with _Machine(transparency=0):
			self.assertEqual(REASON_NO_TRANSPARENCY, unsupported_reason())

class GlassAppliesTest(TestCase):
	def test_off(self):
		with _Machine():
			self.assertFalse(glass_applies(OFF, True))
	def test_title_bar_hidden(self):
		with _Machine(windows=False):
			self.assertFalse(glass_applies(MEDIUM, False))
	def test_title_bar_hidden_on_windows(self):
		with _Machine():
			self.assertTrue(glass_applies(MEDIUM, False))
	def test_unsupported(self):
		with _Machine(transparency=0):
			self.assertFalse(glass_applies(MEDIUM, True))
	def test_applies(self):
		with _Machine():
			for level in (LIGHT, MEDIUM, STRONG):
				self.assertTrue(glass_applies(level, True), level)

class EffectiveOpacityTest(TestCase):
	def test_glass_forces_opaque(self):
		with _Machine():
			self.assertEqual(1.0, effective_opacity(STRONG, 0.6, True))
	def test_opacity_without_glass(self):
		with _Machine():
			self.assertEqual(0.6, effective_opacity(OFF, 0.6, True))
	def test_opacity_with_hidden_title_bar(self):
		with _Machine(windows=False):
			self.assertEqual(0.6, effective_opacity(STRONG, 0.6, False))
	def test_opacity_with_hidden_title_bar_on_windows(self):
		with _Machine():
			self.assertEqual(1.0, effective_opacity(STRONG, 0.6, False))
	def test_opacity_when_unsupported(self):
		with _Machine(build=MIN_BUILD - 1):
			self.assertEqual(0.6, effective_opacity(STRONG, 0.6, True))
