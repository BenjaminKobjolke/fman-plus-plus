from core.textviewer_zoom import (
	change_view_font_size, reset_view_font_size, wheel_zoom_for, zoom_actions,
	zoom_delta_for, get_saved_view_font_size,
)
from core.key_bindings import format_shortcut_hint
from core.viewer_navigation import ViewerAction
from core.tests.viewer_stubs import StubPane
from fman import PLATFORM
from fman.impl.util.qt.key_event import QtKeyEvent
from PyQt5.QtCore import Qt
from pathlib import Path
import json
from unittest import TestCase
from unittest.mock import patch

class SavedViewFontSizeTest(TestCase):
	def test_uses_pane_font_size_when_viewer_size_is_unset(self):
		with patch('core.textviewer_zoom.get_saved_font_size',
				side_effect=[None, 14]):
			self.assertEqual(14, get_saved_view_font_size())

	def test_returns_none_when_neither_size_is_saved(self):
		with patch('core.textviewer_zoom.get_saved_font_size',
				side_effect=[None, None]):
			self.assertIsNone(get_saved_view_font_size())

class ViewFontSizeFallbackTest(TestCase):
	class _FakeView:
		def __init__(self):
			self._nav = type('Nav', (), {'pane': StubPane([])})()
			self.font = lambda: None

	def test_step_starts_from_saved_pane_size(self):
		view = self._FakeView()
		with patch('core.textviewer_zoom.change_font_size', return_value=15) as change:
			change_view_font_size(view, lambda _size: None, +1)
		change.assert_called_once()
		self.assertEqual('pane_font_size', change.call_args.kwargs['fallback_key'])

	def test_reset_clears_viewer_key_and_applies_pane_size(self):
		view = self._FakeView()
		with patch('core.textviewer_zoom.save_view_font_size') as save, \
				patch('core.textviewer_zoom.get_saved_view_font_size', return_value=14):
			applied = []
			reset_view_font_size(view, applied.append)
		save.assert_called_once_with(None)
		self.assertEqual([14], applied)

# Qt reports Cmd as ControlModifier on macOS, and fman's Mac binding files
# call that key 'Cmd' ('Ctrl' there is the physical Control key):
_CONTROL_MODIFIER = 'Cmd' if PLATFORM == 'Mac' else 'Ctrl'

class ZoomDeltaForTest(TestCase):
	# Fake merged Key Bindings.json content, standing in for whatever the
	# user actually has configured (defaults or a rebind) - zoom_delta_for
	# must key off this, never a hardcoded Alt+Up/Alt+Down.
	_BINDINGS = [
		{'keys': ['Alt+Up'], 'command': 'increase_pane_font_size'},
		{'keys': ['Alt+Down'], 'command': 'decrease_pane_font_size'},
	]

	def test_matches_configured_increase_shortcut(self):
		event = QtKeyEvent(Qt.Key_Up, Qt.AltModifier)
		self.assertEqual(+1, zoom_delta_for(event, self._BINDINGS))

	def test_matches_configured_decrease_shortcut(self):
		event = QtKeyEvent(Qt.Key_Down, Qt.AltModifier)
		self.assertEqual(-1, zoom_delta_for(event, self._BINDINGS))

	def test_unrelated_key_does_not_match(self):
		event = QtKeyEvent(Qt.Key_A, Qt.NoModifier)
		self.assertIsNone(zoom_delta_for(event, self._BINDINGS))

	def test_follows_a_user_rebind(self):
		# The whole point: if the user rebinds the shortcut, the OLD default
		# must stop matching and the NEW one must work instead.
		rebound = [
			{'keys': [_CONTROL_MODIFIER + '+K'], 'command': 'increase_pane_font_size'},
		]
		old_default = QtKeyEvent(Qt.Key_Up, Qt.AltModifier)
		new_shortcut = QtKeyEvent(Qt.Key_K, Qt.ControlModifier)
		self.assertIsNone(zoom_delta_for(old_default, rebound))
		self.assertEqual(+1, zoom_delta_for(new_shortcut, rebound))

	def test_matches_control_plus_zoom_shortcuts(self):
		bindings = self._BINDINGS + [
			{'keys': [_CONTROL_MODIFIER + '+='], 'command': 'increase_pane_font_size'},
			{'keys': [_CONTROL_MODIFIER + '++'], 'command': 'increase_pane_font_size'},
		]
		for key in (Qt.Key_Equal, Qt.Key_Plus):
			with self.subTest(key=key):
				event = QtKeyEvent(key, Qt.ControlModifier)
				self.assertEqual(+1, zoom_delta_for(event, bindings))

	def test_matches_control_minus_zoom_shortcut(self):
		bindings = self._BINDINGS + [
			{'keys': [_CONTROL_MODIFIER + '+-'], 'command': 'decrease_pane_font_size'},
		]
		event = QtKeyEvent(Qt.Key_Minus, Qt.ControlModifier)
		self.assertEqual(-1, zoom_delta_for(event, bindings))

	def test_platform_files_define_zoom_shortcuts(self):
		plugin_dir = Path(__file__).resolve().parents[2]
		for platform, modifier in (
			('Windows', 'Ctrl'), ('Linux', 'Ctrl'), ('Mac', 'Cmd'),
		):
			with self.subTest(platform=platform):
				path = plugin_dir / ('Key Bindings (%s).json' % platform)
				bindings = json.loads(path.read_text(encoding='utf-8'))
				for shortcut, command in (
					('%s+=' % modifier, 'increase_pane_font_size'),
					('%s++' % modifier, 'increase_pane_font_size'),
					('%s+-' % modifier, 'decrease_pane_font_size'),
				):
					self.assertTrue(any(
						shortcut in binding['keys']
						and binding['command'] == command
						for binding in bindings
					))

class ZoomActionsTest(TestCase):
	# Same fake merged Key Bindings.json as above.
	_BINDINGS = ZoomDeltaForTest._BINDINGS

	def _entries(self):
		# zoom_actions only reads `view` from inside its lambdas, so a bare
		# object stands in for the widget here.
		return [
			ViewerAction(*entry)
			for entry in zoom_actions(object(), lambda _size: None, self._BINDINGS)
		]

	def test_step_entries_edit_the_global_bindings_file(self):
		# Shift+Enter on these must rebind the pane font-size shortcut they
		# follow, which lives in Key Bindings.json - not the viewer file.
		increase, decrease, _reset = self._entries()
		self.assertEqual('increase_pane_font_size', increase.command_name)
		self.assertEqual('Key Bindings.json', increase.bindings_file)
		self.assertEqual('decrease_pane_font_size', decrease.command_name)
		self.assertEqual('Key Bindings.json', decrease.bindings_file)

	def test_step_entries_hint_at_their_configured_shortcut(self):
		increase, decrease, _reset = self._entries()
		# Mac hints show key symbols (⌥↑) instead of the binding text:
		self.assertEqual(format_shortcut_hint(['Alt+Up']), increase.hint)
		self.assertEqual(format_shortcut_hint(['Alt+Down']), decrease.hint)

	def test_reset_is_a_viewer_command_with_no_key(self):
		_increase, _decrease, reset = self._entries()
		self.assertEqual('text_reset_font_size', reset.command_name)
		self.assertEqual('', reset.hint)
		# Empty: the viewer file is open_viewer_palette's own default.
		self.assertEqual('', reset.bindings_file)

class ZoomStatusMessageTest(TestCase):
	# Reported from change/reset rather than from the palette entry, so the
	# Alt+Up/Alt+Down key path confirms the step too.
	class _FakeView:
		# Only `font` is read, and only to hand it to change_font_size -
		# which is patched out here, so it is never called.
		font = None
		def __init__(self):
			self._nav = type('Nav', (), {'pane': StubPane([])})()

	def test_a_step_reports_the_size_it_settled_on(self):
		view = self._FakeView()
		with patch('core.textviewer_zoom.change_font_size', return_value=15):
			change_view_font_size(view, lambda size: None, +1)
		self.assertEqual([('Font size 15', 3)], view._nav.pane.status_messages)

	def test_reset_says_so(self):
		view = self._FakeView()
		with patch('core.textviewer_zoom.save_view_font_size'), \
				patch('core.textviewer_zoom.get_saved_view_font_size'):
			reset_view_font_size(view, lambda size: None)
		self.assertEqual([('Font size reset', 3)], view._nav.pane.status_messages)

class WheelZoomTest(TestCase):
	class _WheelEvent:
		def modifiers(self):
			return Qt.ControlModifier
		def angleDelta(self):
			return type('Delta', (), {'y': lambda _self: 120})()

	def test_ctrl_wheel_changes_text_view_font_size(self):
		view = object()
		with patch('core.textviewer_zoom.change_view_font_size') as change:
			wheel = wheel_zoom_for(view, 'apply size')
			self.assertTrue(wheel.handle(self._WheelEvent()))
		change.assert_called_once_with(view, 'apply size', +1)
