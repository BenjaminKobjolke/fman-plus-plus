from core.commands import pane_view
from core.commands import window as window_commands
from core.commands.pane_view import ShowAllPanes, ShowOnlyActivePane, \
	AddPane, RemovePane, SwitchPanes
from core.folder_tree_view import FolderTreeView
from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtGui import QFont
from core.tests.commands import FakeWindow
from PyQt5.QtWidgets import QApplication
from unittest.mock import call, patch, Mock
from unittest import TestCase

# ShowOnlyActivePane is decorated with @run_in_main_thread, which needs a
# QApplication instance to exist (even though it never enters its event
# loop here, since the test runs on the same thread it dispatches to).
# Keep a module-level reference so it isn't garbage-collected:
_APP = QApplication.instance() or QApplication([])

class _FakeWidget:
	def __init__(self, visible=True):
		self._visible = visible
	def isVisible(self):
		return self._visible
	def isHidden(self):
		return not self._visible
	def setVisible(self, visible):
		self._visible = visible

class _FakeWindowWidget:
	def __init__(self):
		self.title = ''
		self.has_tool_window = False
		self.tool_window_focused = False
	def focus_next_tool_window(self):
		self.tool_window_focused = self.has_tool_window
		return self.has_tool_window
	def setWindowTitle(self, title):
		self.title = title

class _FakePane:
	def __init__(self, window, path='file:///current'):
		self.window = window
		self._widget = _FakeWidget()
		self.focused = False
		self.path = path
		self.set_path_calls = []
	def focus(self):
		self.focused = True
	def get_path(self):
		return self.path
	def set_path(self, path, callback=None):
		self.set_path_calls.append(path)
		if callback:
			callback()

def _two_pane_window():
	window = FakeWindow()
	window._widget = _FakeWindowWidget()
	active, other = _FakePane(window), _FakePane(window)
	active.path, other.path = 'active-folder', 'other-folder'
	window._panes = [active, other]
	return window, active, other

class ShowOnlyActivePaneTest(TestCase):
	def test_hides_other_panes(self):
		window, active, other = _two_pane_window()
		ShowOnlyActivePane(active)()
		self.assertTrue(active._widget.isVisible())
		self.assertFalse(other._widget.isVisible())
		self.assertTrue(active.focused)
	def test_title_contains_only_the_active_pane(self):
		window, active, other = _two_pane_window()
		with patch.object(
			window_commands, '_path_for_title', side_effect=lambda pane: pane.path
		):
			ShowOnlyActivePane(active)()

		self.assertEqual('active-folder - fman++', window._widget.title)

	def test_visible_only_with_multiple_panes_all_shown(self):
		window, active, other = _two_pane_window()
		self.assertTrue(ShowOnlyActivePane(active).is_visible())
		other._widget.setVisible(False)
		self.assertFalse(ShowOnlyActivePane(active).is_visible())
		window._panes = [active]
		self.assertFalse(ShowOnlyActivePane(active).is_visible())

class SwitchPanesTest(TestCase):
	def test_switches_to_visible_pane(self):
		window, active, other = _two_pane_window()
		SwitchPanes(active)()
		self.assertTrue(other.focused)
	def test_does_not_switch_to_hidden_pane(self):
		window, active, other = _two_pane_window()
		ShowOnlyActivePane(active)()
		SwitchPanes(active)()
		self.assertFalse(other.focused)
	def test_ignores_out_of_range_pane_index(self):
		window, active, other = _two_pane_window()
		SwitchPanes(active)(pane_index=2)
		self.assertFalse(active.focused)
		self.assertFalse(other.focused)
	def test_last_pane_switches_to_open_tool_window(self):
		window, first, last = _two_pane_window()
		window._widget.has_tool_window = True
		SwitchPanes(last)()
		self.assertTrue(window._widget.tool_window_focused)
		self.assertFalse(first.focused)
	def test_first_pane_switches_to_next_pane_despite_tool_window(self):
		window, first, last = _two_pane_window()
		window._widget.has_tool_window = True
		SwitchPanes(first)()
		self.assertTrue(last.focused)
		self.assertFalse(window._widget.tool_window_focused)
	def test_single_pane_mode_switches_to_open_tool_window(self):
		window, active, other = _two_pane_window()
		ShowOnlyActivePane(active)()
		window._widget.has_tool_window = True
		SwitchPanes(active)()
		self.assertTrue(window._widget.tool_window_focused)
	def test_last_pane_wraps_to_first_without_tool_window(self):
		window, first, last = _two_pane_window()
		SwitchPanes(last)()
		self.assertTrue(first.focused)

class AddPaneTest(TestCase):
	def test_adds_pane_at_current_path_and_focuses_it(self):
		window, active, _ = _two_pane_window()
		def add_pane():
			pane = _FakePane(window)
			window._panes.append(pane)
			return pane
		window.add_pane = add_pane
		command = AddPane(active)
		command()
		self.assertEqual(3, len(window._panes))
		new_pane = window._panes[-1]
		self.assertEqual([active.get_path()], new_pane.set_path_calls)
		self.assertTrue(new_pane.focused)
	def test_hidden_pane_hides_command(self):
		window, active, other = _two_pane_window()
		other._widget.setVisible(False)
		self.assertFalse(AddPane(active).is_visible())

class RemovePaneTest(TestCase):
	def test_removes_active_and_focuses_next_pane(self):
		window, active, other = _two_pane_window()
		third = _FakePane(window)
		window._panes.append(third)
		window.remove_pane = lambda pane: window._panes.remove(pane)
		RemovePane(other)()
		self.assertEqual([active, third], window._panes)
		self.assertTrue(third.focused)
	def test_removing_last_pane_focuses_first(self):
		window = FakeWindow()
		active, other = _FakePane(window), _FakePane(window)
		window._panes = [active, other]
		window.remove_pane = lambda pane: window._panes.remove(pane)
		RemovePane(other)()
		self.assertTrue(active.focused)
	def test_one_pane_is_hidden_and_call_is_noop(self):
		window = FakeWindow()
		pane = _FakePane(window)
		window._panes = [pane]
		window.remove_pane = lambda pane: self.fail('must not remove')
		command = RemovePane(pane)
		self.assertFalse(command.is_visible())
		command()
		self.assertFalse(pane.focused)
	def test_hidden_pane_hides_command(self):
		window, active, other = _two_pane_window()
		other._widget.setVisible(False)
		self.assertFalse(RemovePane(active).is_visible())

class RememberBasePaneFontSizeTest(TestCase):
	def test_uses_polished_view_font(self):
		class FileView:
			def __init__(self):
				self.polished = False
			def ensurePolished(self):
				self.polished = True
			def font(self):
				return QFont(_APP.font().family(), 20 if self.polished else 9)

		class Widget:
			def __init__(self):
				self._file_view = FileView()

		class Pane:
			def __init__(self):
				self._widget = Widget()

		previous_base_size = pane_view._base_pane_font_size
		try:
			pane_view._base_pane_font_size = None
			with patch.object(
				pane_view, 'effective_font_size',
				side_effect=lambda get_font: get_font().pointSize()
			):
				pane_view._remember_base_pane_font_size(Pane())
			self.assertEqual(20, pane_view._base_pane_font_size)
		finally:
			pane_view._base_pane_font_size = previous_base_size


class PaneFontSizeCommandThumbnailRoutingTest(TestCase):
	def test_increase_resizes_active_thumbnail_views(self):
		pane = Mock()
		pane.is_thumbnail_view.return_value = True
		with patch('core.commands.pane_view.change_thumbnail_size') as change, \
				patch('core.commands.pane_view._change_pane_font_size') as font:
			pane_view.IncreasePaneFontSize(pane)()

		change.assert_called_once_with(pane.window, +1)
		font.assert_not_called()

	def test_decrease_resizes_active_thumbnail_views(self):
		pane = Mock()
		pane.is_thumbnail_view.return_value = True
		with patch('core.commands.pane_view.change_thumbnail_size') as change, \
				patch('core.commands.pane_view._change_pane_font_size') as font:
			pane_view.DecreasePaneFontSize(pane)()

		change.assert_called_once_with(pane.window, -1)
		font.assert_not_called()

	def test_keeps_font_zoom_for_other_view_modes(self):
		for command in (
				pane_view.IncreasePaneFontSize,
				pane_view.DecreasePaneFontSize):
			with self.subTest(command=command.__name__):
				pane = Mock()
				pane.is_thumbnail_view.return_value = False
				with patch(
					'core.commands.pane_view.change_thumbnail_size'
				) as change, patch(
					'core.commands.pane_view._change_pane_font_size'
				) as font:
					command(pane)()
				change.assert_not_called()
				font.assert_called_once_with(
					pane.window,
					+1 if command is pane_view.IncreasePaneFontSize else -1
				)

class ApplyPaneFontSizeTest(TestCase):
	def test_applies_font_size_to_a_mounted_folder_tree(self):
		pane = Mock()
		tree = Mock(spec=FolderTreeView)
		pane.get_mounted_widget.return_value = tree

		pane_view._apply_pane_font_size(pane, 16)

		tree.set_font_size.assert_called_once_with(16)
	def test_ignores_other_or_missing_mounted_widgets(self):
		for mounted in (None, object()):
			with self.subTest(mounted=mounted):
				pane = Mock()
				pane.get_mounted_widget.return_value = mounted

				pane_view._apply_pane_font_size(pane, None)

				pane._widget.set_file_list_style_sheet.assert_called_once_with('')
				pane.get_mounted_widget.assert_called_once_with()

	def test_styles_both_file_view_modes_through_the_pane_widget(self):
		pane = Mock()

		pane_view._apply_pane_font_size(pane, 16)

		pane._widget.set_file_list_style_sheet.assert_called_once_with(
			'FileListView, CompactFileView, FileListView #editor, '
			'CompactFileView #editor { font-size: 16pt; }'
		)
	def test_clears_the_override_through_the_pane_widget(self):
		pane = Mock()

		pane_view._apply_pane_font_size(pane, None)

		pane._widget.set_file_list_style_sheet.assert_called_once_with('')

class ApplyZoomScaleTest(TestCase):
	def setUp(self):
		self.previous_base_size = pane_view._base_pane_font_size
		self.addCleanup(self._restore_base_size)
	def _restore_base_size(self):
		pane_view._base_pane_font_size = self.previous_base_size
	def test_uses_point_offset_and_keeps_icon_scaling_proportional(self):
		pane_view._base_pane_font_size = 9
		with patch.object(pane_view, 'set_icon_scale') as set_icon_scale, \
				patch.object(pane_view, 'set_palette_font_offset') as set_font_offset:
			pane_view._apply_zoom_scale(12)
		set_icon_scale.assert_called_once_with(12 / 9)
		set_font_offset.assert_called_once_with(3)
	def test_zero_offset_keeps_proportional_icon_scaling(self):
		pane_view._base_pane_font_size = 12
		with patch.object(pane_view, 'set_icon_scale') as set_icon_scale, \
				patch.object(pane_view, 'set_palette_font_offset') as set_font_offset:
			pane_view._apply_zoom_scale(12)
		set_icon_scale.assert_called_once_with(1.0)
		set_font_offset.assert_called_once_with(0)
	def test_unavailable_zoom_resets_both_scales(self):
		pane_view._base_pane_font_size = None
		with patch.object(pane_view, 'set_icon_scale') as set_icon_scale, \
				patch.object(pane_view, 'set_palette_font_offset') as set_font_offset:
			pane_view._apply_zoom_scale(18)
		set_icon_scale.assert_called_once_with(1.0)
		set_font_offset.assert_called_once_with(0)

class ZoomDebounceTest(TestCase):
	def setUp(self):
		self.saved = {'pane_font_size': 10}
		self.window = FakeWindow([Mock()])
		self.window._widget = QObject()
		for patcher in (
			patch.object(pane_view, '_base_pane_font_size', 9),
			patch(
				'core.font_size.get_setting',
				side_effect=lambda _json, key: self.saved.get(key)
			),
			patch(
				'core.font_size.save_setting',
				side_effect=lambda _json, key, value:
					self.saved.update({key: value})
			),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		patcher = patch.object(pane_view, '_apply_to_all_panes')
		self.apply = patcher.start()
		self.addCleanup(patcher.stop)
		patcher = patch.object(pane_view, 'show_status_message', autospec=True)
		self.show_status = patcher.start()
		self.addCleanup(patcher.stop)
	def test_quick_steps_show_each_target_before_applying(self) -> None:
		for _ in range(3):
			pane_view._change_pane_font_size(self.window, +1)
		self.assertEqual([
			call('Font size 11', timeout_secs=3),
			call('Font size 12', timeout_secs=3),
			call('Font size 13', timeout_secs=3),
		], self.show_status.call_args_list)
		self.apply.assert_not_called()
	def test_step_at_maximum_shows_clamped_target(self) -> None:
		self.saved['pane_font_size'] = 40
		pane_view._change_pane_font_size(self.window, +1)
		self.show_status.assert_called_once_with('Font size 40', timeout_secs=3)
	def test_reset_shows_confirmation_before_applying(self) -> None:
		pane_view._reset_pane_font_size(self.window)
		self.show_status.assert_called_once_with('Font size reset', timeout_secs=3)
		self.apply.assert_not_called()
	def test_quick_steps_are_saved_at_once_but_applied_together(self):
		for _ in range(5):
			pane_view._change_pane_font_size(self.window, +1)
		self.assertEqual(15, self.saved['pane_font_size'])
		self.apply.assert_not_called()
		timer, = self.window._widget.findChildren(QTimer)
		self.assertTrue(timer.isActive())
		self.assertTrue(timer.isSingleShot())
		timer.timeout.emit()
		self.apply.assert_called_once_with(self.window, 15)
	def test_reset_replaces_a_pending_step(self):
		pane_view._change_pane_font_size(self.window, +1)
		pane_view._reset_pane_font_size(self.window)
		timer, = self.window._widget.findChildren(QTimer)
		timer.timeout.emit()
		self.apply.assert_called_once_with(self.window, None)

class ShowAllPanesTest(TestCase):
	def test_restores_all_panes(self):
		window, active, other = _two_pane_window()
		other._widget.setVisible(False)
		ShowAllPanes(active)()
		self.assertTrue(active._widget.isVisible())
		self.assertTrue(other._widget.isVisible())
		self.assertTrue(active.focused)
	def test_title_contains_all_panes_again(self):
		window, active, other = _two_pane_window()
		other._widget.setVisible(False)
		with patch.object(
			window_commands, '_path_for_title', side_effect=lambda pane: pane.path
		):
			ShowAllPanes(active)()

		self.assertEqual(
			'active-folder | other-folder - fman++', window._widget.title
		)
	def test_visible_only_when_a_pane_is_hidden(self):
		window, active, other = _two_pane_window()
		self.assertFalse(ShowAllPanes(active).is_visible())
		other._widget.setVisible(False)
		self.assertTrue(ShowAllPanes(active).is_visible())
