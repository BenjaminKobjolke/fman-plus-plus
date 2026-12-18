from core.folder_tree_view import (
	FolderTreeActions, FolderTreeModel, FolderTreeView, URL_ROLE,
)
from fman import PLATFORM
from fman.impl.util.qt import CopyAction, MoveAction, get_urls, set_urls
from PyQt5.QtCore import QEvent, QMimeData, QPersistentModelIndex, Qt
from PyQt5.QtGui import QColor, QIcon, QKeyEvent, QPixmap
from PyQt5.QtWidgets import QApplication
from unittest import TestCase
from unittest.mock import Mock, call, patch
from threading import Event
from concurrent.futures import Future
import sip


_app = QApplication.instance() or QApplication([])


def _icon_provider():
	provider = Mock()
	provider.get_icon.return_value = QIcon()
	return provider


class SynchronousThread:
	def __init__(self, target, daemon):
		self._target = target
	def start(self):
		self._target()


class DeferredThread:
	threads = []
	def __init__(self, target, daemon):
		self._target = target
		self.threads.append(self)
	def start(self):
		pass


class DeferredExecutor:
	def __init__(self):
		self.tasks = []
	def submit(self, fn, *args):
		future = Future()
		self.tasks.append((future, fn, args))
		return future
	def run_next(self):
		future, fn, args = self.tasks.pop(0)
		if future.set_running_or_notify_cancel():
			future.set_result(fn(*args))
	def cancel(self, future):
		future.cancel()


class SynchronousExecutor:
	def submit(self, fn, *args):
		future = Future()
		if future.set_running_or_notify_cancel():
			future.set_result(fn(*args))
		return future
	def cancel(self, future):
		future.cancel()


class FolderTreeModelTest(TestCase):
	def test_icon_executor_shutdown_cancels_queued_work(self):
		from core.folder_tree_model import _IconExecutor
		started = Event()
		release = Event()
		executor = _IconExecutor(1)
		try:
			active = executor.submit(lambda: (started.set(), release.wait()))
			self.assertTrue(started.wait(1))
			queued = executor.submit(lambda: None)

			executor.shutdown()

			self.assertTrue(queued.cancelled())
		finally:
			release.set()
			for thread in executor._threads:
				thread.join(1)
		self.assertTrue(active.done())
		self.assertTrue(all(not thread.is_alive() for thread in executor._threads))

	def load_children(self, model, parent, children):
		with patch('core.folder_tree_model.Thread', SynchronousThread), \
				patch('core.folder_tree_model._ICON_EXECUTOR', SynchronousExecutor()), \
				patch('core.folder_tree_model.list_subfolders', return_value=children):
			model.load(parent)

	def test_load_inserts_children_in_order_around_an_existing_child(self):
		model = FolderTreeModel(True, Mock(), _icon_provider())
		parent = model.add_folder(model.invisibleRootItem(), 'file:///p')
		existing_child = model.add_folder(parent, 'file:///p/b')

		self.load_children(
			model, parent,
			['file:///p/a', 'file:///p/b', 'file:///p/c']
		)

		self.assertEqual(3, parent.rowCount())
		self.assertEqual(
			['file:///p/a', 'file:///p/b', 'file:///p/c'],
			[parent.child(row).data(URL_ROLE)
			 for row in range(parent.rowCount())]
		)
		self.assertIs(existing_child, parent.child(1))

	def test_load_keeps_the_loaded_subtree_of_an_existing_child(self):
		model = FolderTreeModel(True, Mock(), _icon_provider())
		parent = model.add_folder(model.invisibleRootItem(), 'file:///p')
		existing_child = model.add_folder(parent, 'file:///p/b')
		grandchild = model.add_folder(existing_child, 'file:///p/b/c')

		self.load_children(model, parent, ['file:///p/a', 'file:///p/b'])

		self.assertIn(
			grandchild,
			[existing_child.child(row) for row in range(existing_child.rowCount())]
		)
	def test_load_clears_placeholder_when_listing_raises(self):
		model = FolderTreeModel(True, Mock(), _icon_provider())
		parent = model.add_folder(model.invisibleRootItem(), 'file:///p')

		with patch('core.folder_tree_model.Thread', SynchronousThread), \
				patch('core.folder_tree_model._ICON_EXECUTOR', SynchronousExecutor()), \
			patch('core.folder_tree_model.list_subfolders', side_effect=RuntimeError):
			model.load(parent)

		self.assertEqual(0, parent.rowCount())
		self.assertNotIn('file:///p', model._loading)
		self.assertIn('file:///p', model._loaded)
	def test_refresh_reloads_a_loaded_parent_and_merges_children(self):
		model = FolderTreeModel(True, Mock(), _icon_provider())
		parent = model.add_folder(model.invisibleRootItem(), 'file:///p')
		removed = model.add_folder(parent, 'file:///p/removed')
		retained = model.add_folder(parent, 'file:///p/retained')
		model._loaded.add('file:///p')

		with patch('core.folder_tree_model.Thread', SynchronousThread), \
				patch('core.folder_tree_model._ICON_EXECUTOR', SynchronousExecutor()), \
				patch(
					'core.folder_tree_model.list_subfolders',
					return_value=['file:///p/added', 'file:///p/retained']
				) as list_subfolders:
			model.refresh('file:///p')

		list_subfolders.assert_called_once_with('file:///p', True)
		self.assertEqual(
			['file:///p/added', 'file:///p/retained'],
			[parent.child(row).data(URL_ROLE)
			 for row in range(parent.rowCount())]
		)
		self.assertIs(retained, parent.child(1))
		self.assertNotIn(removed, [
			parent.child(row) for row in range(parent.rowCount())
		])
	def test_refresh_ignores_an_unloaded_parent(self):
		model = FolderTreeModel(True, Mock(), _icon_provider())
		model.add_folder(model.invisibleRootItem(), 'file:///p')

		with patch.object(model, 'load') as load:
			model.refresh('file:///p')

		load.assert_not_called()
	def test_refresh_during_load_relists_after_the_in_flight_listing(self):
		model = FolderTreeModel(True, Mock(), _icon_provider())
		parent = model.add_folder(model.invisibleRootItem(), 'file:///p')
		DeferredThread.threads = []
		with patch('core.folder_tree_model.Thread', DeferredThread), \
				patch(
					'core.folder_tree_model._ICON_EXECUTOR', DeferredExecutor()
				) as executor, \
				patch(
					'core.folder_tree_model.list_subfolders',
					side_effect=[['file:///p/stale'], ['file:///p/fresh']]
				) as list_subfolders:
			model.load(parent)
			model.refresh('file:///p')

			DeferredThread.threads[0]._target()
			executor.run_next()

			self.assertEqual(2, len(DeferredThread.threads))
			self.assertIn('file:///p', model._loading)
			DeferredThread.threads[1]._target()
			executor.run_next()

		self.assertEqual(2, list_subfolders.call_count)
		self.assertEqual(
			['file:///p/fresh'],
			[parent.child(row).data(URL_ROLE)
			 for row in range(parent.rowCount())]
		)
	def test_icon_failure_clears_loading_and_processes_pending_refresh(self):
		icons = _icon_provider()
		icons.get_icon.side_effect = [RuntimeError('icon lookup failed'),
			QIcon(), QIcon()]
		model = FolderTreeModel(True, Mock(), icons)
		parent = model.add_folder(model.invisibleRootItem(), 'file:///p')
		executor = DeferredExecutor()

		with patch('core.folder_tree_model.Thread', SynchronousThread), \
				patch('core.folder_tree_model._ICON_EXECUTOR', executor), \
				patch(
					'core.folder_tree_model.list_subfolders',
					return_value=['file:///p/a']
				):
			model.load(parent)
			model.refresh('file:///p')

			with self.assertRaisesRegex(RuntimeError, 'icon lookup failed'):
				executor.run_next()

			self.assertEqual(1, len(executor.tasks))
			executor.run_next()

		self.assertNotIn('file:///p', model._loading)
		self.assertIn('file:///p', model._loaded)
		self.assertNotIn('file:///p', model._pending_refresh)
	def test_add_folder_does_not_ask_the_icon_provider(self):
		icons = Mock()
		model = FolderTreeModel(True, Mock(), icons)

		item = model.add_folder(model.invisibleRootItem(), 'file:///p')

		icons.get_icon.assert_not_called()
		self.assertFalse(item.icon().isNull())
	def test_add_folder_uses_the_given_icon(self):
		model = FolderTreeModel(True, Mock(), _icon_provider())
		pixmap = QPixmap(1, 1)
		pixmap.fill(Qt.red)
		icon = QIcon(pixmap)

		item = model.add_folder(
			model.invisibleRootItem(), 'file:///p', icon=icon
		)

		self.assertEqual(icon.cacheKey(), item.icon().cacheKey())
	def test_stop_before_the_listing_returns_skips_icons_and_rows(self):
		icons = _icon_provider()
		model = FolderTreeModel(True, Mock(), icons)
		item = model.add_folder(model.invisibleRootItem(), 'file:///p')
		DeferredThread.threads = []

		with patch('core.folder_tree_model.Thread', DeferredThread), \
				patch(
					'core.folder_tree_model.list_subfolders',
					return_value=['file:///p/a']
				):
			model.load(item)
			model.stop()
			DeferredThread.threads[0]._target()

		icons.get_icon.assert_not_called()
		self.assertEqual(1, item.rowCount())
	def test_rows_are_inserted_before_shell_icon_lookups(self):
		icons = _icon_provider()
		model = FolderTreeModel(True, Mock(), icons)
		item = model.add_folder(model.invisibleRootItem(), 'file:///p')
		executor = DeferredExecutor()

		with patch('core.folder_tree_model.Thread', SynchronousThread), \
				patch('core.folder_tree_model._ICON_EXECUTOR', executor, create=True), \
				patch(
					'core.folder_tree_model.list_subfolders',
					return_value=['file:///p/a', 'file:///p/b']
				):
			model.load(item)

		self.assertEqual(2, item.rowCount())
		self.assertEqual(
			['file:///p/a', 'file:///p/b'],
			[item.child(row).data(URL_ROLE) for row in range(item.rowCount())]
		)
		icons.get_icon.assert_not_called()
		self.assertEqual(1, len(executor.tasks))

		executor.run_next()

		icons.get_icon.assert_has_calls([
			call('file:///p/a'), call('file:///p/b'), call('file:///p')
		])
	def test_stop_cancels_queued_icon_work(self):
		icons = _icon_provider()
		model = FolderTreeModel(True, Mock(), icons)
		item = model.add_folder(model.invisibleRootItem(), 'file:///p')
		executor = DeferredExecutor()

		with patch('core.folder_tree_model.Thread', SynchronousThread), \
				patch('core.folder_tree_model._ICON_EXECUTOR', executor, create=True), \
				patch(
					'core.folder_tree_model.list_subfolders',
					return_value=['file:///p/a']
				):
			model.load(item)
			model.stop()

		self.assertTrue(executor.tasks[0][0].cancelled())
		executor.run_next()
		icons.get_icon.assert_not_called()
		self.assertEqual('file:///p/a', item.child(0).data(URL_ROLE))
	def test_stop_during_icon_lookup_stops_the_remaining_work(self):
		icons = _icon_provider()
		model = FolderTreeModel(True, Mock(), icons)
		item = model.add_folder(model.invisibleRootItem(), 'file:///p')
		executor = DeferredExecutor()
		icons.get_icon.side_effect = lambda _url: model.stop()

		with patch('core.folder_tree_model.Thread', SynchronousThread), \
				patch('core.folder_tree_model._ICON_EXECUTOR', executor, create=True), \
				patch(
					'core.folder_tree_model.list_subfolders',
					return_value=['file:///p/a', 'file:///p/b']
				):
			model.load(item)
			executor.run_next()

		icons.get_icon.assert_called_once_with('file:///p/a')
		self.assertEqual(2, item.rowCount())
	def test_load_fetches_icons_on_the_worker_thread(self):
		worker_state = {'running': False}
		icons = Mock()
		icon_by_url = {}
		for url, color in zip(
				['file:///p', 'file:///p/a', 'file:///p/b'],
				[Qt.red, Qt.green, Qt.blue]):
			pixmap = QPixmap(1, 1)
			pixmap.fill(color)
			icon_by_url[url] = QIcon(pixmap)
		calls = []
		def get_icon(url):
			calls.append((url, worker_state['running']))
			return icon_by_url[url]
		icons.get_icon.side_effect = get_icon
		class WorkerThread:
			def __init__(self, target, daemon):
				self._target = target
			def start(self):
				worker_state['running'] = True
				try:
					self._target()
				finally:
					worker_state['running'] = False
		model = FolderTreeModel(True, Mock(), icons)
		parent = model.add_folder(model.invisibleRootItem(), 'file:///p')
		executor = DeferredExecutor()

		with patch('core.folder_tree_model.Thread', WorkerThread), \
				patch('core.folder_tree_model._ICON_EXECUTOR', executor), \
				patch(
					'core.folder_tree_model.list_subfolders',
					return_value=['file:///p/a', 'file:///p/b']
				):
			model.load(parent)
		worker_state['running'] = True
		executor.run_next()
		worker_state['running'] = False

		self.assertEqual([
			('file:///p/a', True),
			('file:///p/b', True),
			('file:///p', True),
		], calls)
		self.assertEqual(
			[icon_by_url[url].cacheKey() for url in
			 ['file:///p/a', 'file:///p/b']],
			[parent.child(row).icon().cacheKey() for row in range(2)]
		)
		self.assertEqual(
			icon_by_url['file:///p'].cacheKey(), parent.icon().cacheKey()
		)
	def test_icon_executor_has_a_fixed_worker_limit(self):
		from core.folder_tree_model import _ICON_WORKERS

		self.assertEqual(2, _ICON_WORKERS)
	def test_load_updates_the_icon_of_a_kept_row(self):
		icons = Mock()
		pixmap = QPixmap(1, 1)
		pixmap.fill(Qt.green)
		loaded_icon = QIcon(pixmap)
		icons.get_icon.side_effect = OSError()
		model = FolderTreeModel(True, Mock(), icons)
		parent = model.add_folder(model.invisibleRootItem(), 'file:///p')
		child = model.add_folder(parent, 'file:///p/a')
		icons.get_icon.side_effect = lambda url: loaded_icon
		persistent = QPersistentModelIndex(child.index())

		self.load_children(model, parent, ['file:///p/a'])

		self.assertTrue(persistent.isValid())
		self.assertEqual(child.index(), persistent)
		self.assertEqual(loaded_icon.cacheKey(), child.icon().cacheKey())

	def test_drag_urls_and_drop_to_folder(self):
		drop = Mock()
		model = FolderTreeModel(True, drop, _icon_provider())
		root = model.invisibleRootItem()
		folder = model.add_folder(root, 'file:///dest')
		mime = model.mimeData([folder.index()])
		self.assertEqual(['file:///dest'], get_urls(mime))
		incoming = QMimeData()
		set_urls(incoming, ['file:///source/file.txt'])
		self.assertTrue(model.canDropMimeData(
			incoming, MoveAction, -1, 0, folder.index()
		))
		self.assertTrue(model.dropMimeData(
			incoming, CopyAction, -1, 0, folder.index()
		))
		drop.assert_called_once_with(
			['file:///source/file.txt'], 'file:///dest', True
		)
	def test_rejects_drop_into_a_dragged_folder(self):
		model = FolderTreeModel(True, Mock(), _icon_provider())
		folder = model.add_folder(model.invisibleRootItem(), 'file:///source')
		incoming = QMimeData()
		set_urls(incoming, ['file:///source'])
		self.assertFalse(model.canDropMimeData(
			incoming, MoveAction, -1, 0, folder.index()
		))


# Qt reports Cmd as ControlModifier on macOS and the physical Control key
# as MetaModifier; fman's binding files call them 'Cmd' and 'Ctrl' there.
_PHYSICAL_CTRL = Qt.MetaModifier if PLATFORM == 'Mac' else Qt.ControlModifier
_PALETTE_KEY = ('Cmd' if PLATFORM == 'Mac' else 'Ctrl') + '+Shift+P'

class FolderTreeViewTest(TestCase):
	def setUp(self):
		# Keep these tests off fman's real application context: unpatched,
		# fman.load_json (keyPressEvent) and fman.fs (the model's listing
		# thread) build it - from a worker thread for the listing. Qt on macOS
		# then no longer treats the test's thread as the GUI thread, and the
		# next run_in_main_thread waits forever.
		for target, value in (
			('core.folder_tree_view.load_json', []),
			('core.folder_tree_model.list_subfolders', []),
		):
			patcher = patch(target, return_value=value)
			patcher.start()
			self.addCleanup(patcher.stop)

	def test_destroying_the_view_stops_its_model(self):
		view = FolderTreeView(
			True, FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock()
			), False, _icon_provider()
		)
		stopped = view._model._stopped

		sip.delete(view)

		self.assertTrue(stopped.is_set())

	def test_edit_name_opens_editor_for_the_matching_row(self):
		view = FolderTreeView(
			True, FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock(),
				renamed=Mock()
			), False, _icon_provider()
		)
		item = view._model.add_folder(
			view._model.invisibleRootItem(), 'file:///folder'
		)
		view.show()
		view.edit_name('file:///folder', 0, 3)
		QApplication.processEvents()

		self.assertEqual(item.index(), view.currentIndex())
		self.assertEqual(view.EditingState, view.state())
		self.assertEqual('fol', QApplication.focusWidget().selectedText())
		view.close()

	def test_edit_name_scrolls_the_row_into_view(self):
		view = FolderTreeView(
			True, FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock(), renamed=Mock()
			), False, _icon_provider()
		)
		root = view._model.invisibleRootItem()
		for i in range(200):
			view._model.add_folder(root, 'file:///f%d' % i)
		view.resize(200, 100)
		view.show()
		QApplication.processEvents()

		item = view._find_item('file:///f199')
		view.setCurrentIndex(item.index())
		view.scrollTo(root.child(0).index())
		QApplication.processEvents()
		view.edit_name('file:///f199')
		QApplication.processEvents()

		self.assertTrue(
			view.viewport().rect().intersects(view.visualRect(item.index()))
		)
		self.assertEqual(view.EditingState, view.state())
		view.close()

	def test_edit_name_commit_reports_only_changed_nonempty_names(self):
		renamed = Mock()
		view = FolderTreeView(
			True, FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock(), renamed=renamed
			), False, _icon_provider()
		)
		item = view._model.add_folder(
			view._model.invisibleRootItem(), 'file:///folder'
		)
		view.show()
		view.edit_name('file:///folder')
		QApplication.processEvents()
		delegate = view.itemDelegate()
		index = item.index()
		editor = QApplication.focusWidget()
		editor.setText('new')

		delegate.setModelData(editor, view.model(), index)

		renamed.assert_called_once_with('file:///folder', 'new')
		self.assertEqual('folder', item.text())
		renamed.reset_mock()
		editor.setText('folder')
		delegate.setModelData(editor, view.model(), index)
		renamed.assert_not_called()
		editor.setText('')
		delegate.setModelData(editor, view.model(), index)
		renamed.assert_not_called()
		view.close()
		self.assertFalse(item.isEditable())

	def test_escape_during_editing_does_not_close_tree(self):
		close = Mock()
		try_shortcut = Mock(return_value=True)
		view = FolderTreeView(
			True, FolderTreeActions(
				Mock(), close, Mock(), Mock(), Mock(), try_shortcut,
				renamed=Mock()
			), False, _icon_provider()
		)
		item = view._model.add_folder(
			view._model.invisibleRootItem(), 'file:///folder'
		)
		view.show()
		view.edit_name('file:///folder')
		QApplication.processEvents()

		with patch('core.folder_tree_view.load_json', return_value=[]):
			view.keyPressEvent(QKeyEvent(
				QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier
			))

		close.assert_not_called()
		try_shortcut.assert_not_called()
		self.assertEqual(item.index(), view.currentIndex())
		view.close()

	def test_enter_during_editing_does_not_navigate(self):
		navigate = Mock()
		try_shortcut = Mock(return_value=True)
		view = FolderTreeView(
			True, FolderTreeActions(
				navigate, Mock(), Mock(), Mock(), Mock(), try_shortcut,
				renamed=Mock()
			), False, _icon_provider()
		)
		item = view._model.add_folder(
			view._model.invisibleRootItem(), 'file:///folder'
		)
		view.show()
		view.edit_name('file:///folder')
		QApplication.processEvents()

		with patch('core.folder_tree_view.load_json', return_value=[]):
			view.keyPressEvent(QKeyEvent(
				QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier
			))

		navigate.assert_not_called()
		try_shortcut.assert_not_called()
		self.assertEqual(item.index(), view.currentIndex())
		view.close()

	def test_other_keys_are_offered_to_shortcut_handler(self):
		try_shortcut = Mock(return_value=True)
		event = QKeyEvent(QEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier)
		view = FolderTreeView(
			True,
			FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock(), try_shortcut
			),
			False, _icon_provider()
		)

		view.keyPressEvent(event)

		try_shortcut.assert_called_once_with(event)

	def test_tree_navigation_keys_stay_in_tree(self):
		try_shortcut = Mock(return_value=True)
		view = FolderTreeView(
			True,
			FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock(), try_shortcut
			),
			False, _icon_provider()
		)
		parent = view._model.add_folder(
			view._model.invisibleRootItem(), 'file:///parent'
		)
		view._model.add_folder(parent, 'file:///parent/child')
		view.setCurrentIndex(parent.index())
		with patch.object(view._model, 'load'):
			view.keyPressEvent(QKeyEvent(
				QEvent.KeyPress, Qt.Key_Right, Qt.NoModifier
			))
			self.assertTrue(view.isExpanded(parent.index()))
			view.keyPressEvent(QKeyEvent(
				QEvent.KeyPress, Qt.Key_Left, Qt.NoModifier
			))
			self.assertFalse(view.isExpanded(parent.index()))
			view.keyPressEvent(QKeyEvent(
				QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier
			))

		try_shortcut.assert_not_called()

	def test_modified_navigation_key_is_offered_to_shortcuts(self):
		try_shortcut = Mock(return_value=True)
		view = FolderTreeView(
			True,
			FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock(), try_shortcut
			),
			False, _icon_provider()
		)
		event = QKeyEvent(
			QEvent.KeyPress, Qt.Key_Left, Qt.ControlModifier
		)

		view.keyPressEvent(event)

		try_shortcut.assert_called_once_with(event)

	def test_move_cursor_shortcut_moves_tree_cursor_without_dispatch(self):
		try_shortcut = Mock(return_value=True)
		view = FolderTreeView(
			True,
			FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock(), try_shortcut
			),
			False, _icon_provider()
		)
		first = view._model.add_folder(
			view._model.invisibleRootItem(), 'file:///first'
		)
		second = view._model.add_folder(
			view._model.invisibleRootItem(), 'file:///second'
		)
		view.setCurrentIndex(first.index())
		bindings = [{'keys': ['Ctrl+J'], 'command': 'move_cursor_down'}]

		with patch('core.folder_tree_view.load_json', return_value=bindings):
			view.keyPressEvent(QKeyEvent(
				QEvent.KeyPress, Qt.Key_J, _PHYSICAL_CTRL
			))

		self.assertEqual(second.index(), view.currentIndex())
		try_shortcut.assert_not_called()

	def test_unmatched_letter_is_offered_and_falls_through(self):
		try_shortcut = Mock(return_value=False)
		view = FolderTreeView(
			True,
			FolderTreeActions(
				Mock(), Mock(), Mock(), Mock(), Mock(), try_shortcut
			),
			False, _icon_provider()
		)
		event = QKeyEvent(QEvent.KeyPress, Qt.Key_X, Qt.NoModifier)

		view.keyPressEvent(event)

		try_shortcut.assert_called_once_with(event)

	def test_file_added_notification_refreshes_its_parent(self):
		fs = Mock()
		actions = FolderTreeActions(Mock(), Mock(), Mock(), Mock(), Mock())
		view = FolderTreeView(
			True, actions, False, _icon_provider(), fs=fs
		)

		with patch.object(view._model, 'refresh') as refresh:
			fs.file_added.add_callback.call_args.args[0]('file:///parent/child')

		refresh.assert_called_once_with('file:///parent')
		added_callback = fs.file_added.add_callback.call_args.args[0]
		removed_callback = fs.file_removed.add_callback.call_args.args[0]
		self.assertIs(added_callback, removed_callback)
		view._unsubscribe()
		fs.file_added.remove_callback.assert_called_once_with(added_callback)
		fs.file_removed.remove_callback.assert_called_once_with(added_callback)
	def test_current_change_to_invalid_index_stops_follow_navigation(self):
		navigate = Mock()
		view = FolderTreeView(
			True,
			FolderTreeActions(navigate, Mock(), Mock(), Mock(), Mock()),
			True, _icon_provider()
		)

		view._current_changed(view.model().index(-1, -1), view.currentIndex())
		view._navigate_current()

		navigate.assert_not_called()

	def test_cursor_methods_report_the_current_folder_as_pane_location(self):
		actions = FolderTreeActions(Mock(), Mock(), Mock(), Mock(), Mock())
		view = FolderTreeView(True, actions, False, _icon_provider())
		view.open_to(['file:///', 'file:///parent', 'file:///parent/target'])

		self.assertEqual('file:///parent/target', view.get_file_under_cursor())
		self.assertEqual([], view.get_selected_files())
		self.assertEqual('file:///parent/target', view.get_location())

	def test_top_level_cursor_location_is_its_own_url(self):
		actions = FolderTreeActions(Mock(), Mock(), Mock(), Mock(), Mock())
		view = FolderTreeView(True, actions, False, _icon_provider())
		view.open_to(['file:///'])

		self.assertEqual('file:///', view.get_location())

	def test_place_cursor_at_finds_loaded_rows_and_ignores_unknown_urls(self):
		actions = FolderTreeActions(Mock(), Mock(), Mock(), Mock(), Mock())
		view = FolderTreeView(True, actions, False, _icon_provider())
		view.open_to(['file:///', 'file:///parent', 'file:///parent/target'])
		root = view._find_child(view._model.invisibleRootItem(), 'file:///')
		other = view._model.add_folder(root, 'file:///other')

		view.place_cursor_at('file:///other')

		self.assertEqual(other.index(), view.currentIndex())
		view.place_cursor_at('file:///missing')
		self.assertEqual(other.index(), view.currentIndex())

	def test_set_font_size_styles_tree_or_clears_override(self):
		actions = FolderTreeActions(Mock(), Mock(), Mock(), Mock(), Mock())
		view = FolderTreeView(True, actions, False, _icon_provider())

		view.set_font_size(14)

		self.assertEqual(
			'FolderTreeView, FolderTreeView #editor { font-size: 14pt; }',
			view.styleSheet()
		)
		view.set_font_size(None)
		self.assertEqual('', view.styleSheet())

	def test_open_to_keeps_the_target_visible_after_parents_load(self):
		children = ['file:///f%02d' % i for i in range(60)] + ['file:///m']
		def list_children(url, show_hidden):
			return children if url == 'file:///' else []
		actions = FolderTreeActions(Mock(), Mock(), Mock(), Mock(), Mock())
		with patch('core.folder_tree_model.Thread', SynchronousThread), \
				patch(
					'core.folder_tree_model.list_subfolders',
					side_effect=list_children
				):
			view = FolderTreeView(
				True, actions, False, _icon_provider()
			)
			view.resize(300, 200)
			view.show()
			view.open_to(['file:///', 'file:///m'])
			QApplication.processEvents()

		self.assertTrue(
			view.viewport().rect().intersects(view.visualRect(view.currentIndex()))
		)
		self.assertEqual('file:///m', view.currentIndex().data(URL_ROLE))

	def test_open_to_expands_the_target_folder(self):
		actions = FolderTreeActions(Mock(), Mock(), Mock(), Mock(), Mock())
		with patch.object(FolderTreeModel, 'load') as load:
			view = FolderTreeView(
				True, actions, False, _icon_provider()
			)
			view.show()
			view.open_to(['file:///', 'file:///a'])
			QApplication.processEvents()
			root = view._model.invisibleRootItem()
			root_folder = view._find_child(root, 'file:///')
			target_folder = view._find_child(root_folder, 'file:///a')
			self.assertEqual(
				[call(root_folder), call(target_folder)],
				load.call_args_list
			)

		self.assertTrue(view.isExpanded(root_folder.index()))
		self.assertTrue(view.isExpanded(target_folder.index()))
		self.assertEqual(target_folder.index(), view.currentIndex())

	def test_tab_and_backtab_switch_panes(self):
		switch_panes, close, navigate = Mock(), Mock(), Mock()
		view = FolderTreeView(
			True,
			FolderTreeActions(navigate, close, Mock(), switch_panes, Mock()),
			False, _icon_provider()
		)
		for key in (Qt.Key_Tab, Qt.Key_Backtab):
			view.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))

		self.assertEqual(2, switch_panes.call_count)
		close.assert_not_called()
		navigate.assert_not_called()
	def test_navigation_ignores_placeholder_row(self):
		navigate = Mock()
		view = FolderTreeView(
			True, FolderTreeActions(navigate, Mock(), Mock(), Mock(), Mock()),
			False, _icon_provider()
		)
		parent = view._model.add_folder(
			view._model.invisibleRootItem(), 'file:///p'
		)
		view.setCurrentIndex(parent.child(0).index())

		view._navigate_current()

		navigate.assert_not_called()
	def test_command_palette_key_opens_palette(self):
		open_palette = Mock()
		actions = FolderTreeActions(
			Mock(), Mock(), Mock(), Mock(), open_palette
		)
		view = FolderTreeView(
			True, actions, False, _icon_provider()
		)
		with patch('core.folder_tree_view.load_json', return_value=[{
			'keys': [_PALETTE_KEY], 'command': 'command_palette'
		}]):
			view.keyPressEvent(QKeyEvent(
				QEvent.KeyPress, Qt.Key_P,
				Qt.ControlModifier | Qt.ShiftModifier
			))

		open_palette.assert_called_once_with()
	def test_platform_palette_key_opens_palette_without_bindings(self):
		# Ctrl+Shift+P, or Cmd+Shift+P on macOS (ControlModifier there),
		# still opens the palette when the bindings cannot be read.
		open_palette = Mock()
		view = FolderTreeView(
			True, FolderTreeActions(Mock(), Mock(), Mock(), Mock(), open_palette),
			False, _icon_provider()
		)
		view.keyPressEvent(QKeyEvent(
			QEvent.KeyPress, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier
		))

		open_palette.assert_called_once_with()


class FolderTreeGuideLinesTest(TestCase):
	def _shown_tree(self):
		view = FolderTreeView(
			True, FolderTreeActions(Mock(), Mock(), Mock(), Mock(), Mock()),
			False, _icon_provider()
		)
		root = view._model.invisibleRootItem()
		first = view._model.add_folder(root, 'file:///a')
		view._model.add_folder(root, 'file:///b')
		view.guideLineColor = QColor('#ff0000')
		view.resize(200, 100)
		view.show()
		QApplication.processEvents()
		return view, first
	def test_lines_off_draws_no_segments(self):
		view, _ = self._shown_tree()
		with patch(
			'core.folder_tree_view.guide_line_segments', return_value=[]
		) as segments:
			view.viewport().grab()
			self.assertTrue(segments.called)
			segments.reset_mock()
			view.set_guide_lines(False)
			view.viewport().grab()
		segments.assert_not_called()
		view.close()
	def test_sibling_line_has_the_theme_color(self):
		view, first = self._shown_tree()
		row = view.visualRect(first.index())
		image = view.viewport().grab().toImage()
		self.assertEqual(
			QColor('#ff0000'),
			image.pixelColor(view.indentation() // 2, row.bottom())
		)
		view.close()
