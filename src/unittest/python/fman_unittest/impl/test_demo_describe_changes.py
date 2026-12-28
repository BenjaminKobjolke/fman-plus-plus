"""Verify the Describe changes recording and its production prompt states."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from automated_screenshot_connector import Screenshot
from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialogButtonBox, QLabel, QLineEdit
from PyQt5.QtWidgets import QListView, QWidget

from fman import DirectoryPane
from fman.impl.prompt_popup import Prompt
from fman.impl.theme import Theme
from fman.impl.themes import build_palette, build_tokens, load_font, load_theme


ROOT = Path(__file__).resolve().parents[5]
MEDIA = ROOT / 'tools/create_media'
RESOURCES = ROOT / 'src/main/resources/base'
CORE = RESOURCES / 'Plugins/Core'
HISTORY = [
	"Add today's date to the name",
	'Prefix invoice names',
	'Copy receipts into the archive',
]
STILLS = tuple(
	f'describe-changes-{theme}-{state}'
	for theme in ('dark', 'light')
	for state in ('history', 'filtered', 'empty', 'filled')
)


class DescribeChangesRegistryTest(TestCase):
	def test_focused_demo_matches_the_recorder_catalogue(self) -> None:
		from fman.impl.demo_scripts import get_script

		script = get_script(74, [])
		catalogue = json.loads((MEDIA / 'fman.json').read_text('utf-8'))
		entry, = [demo for demo in catalogue['demos'] if demo['id'] == 74]
		self.assertEqual((74, 'visual-describe-changes'), (script.id, script.name))
		self.assertEqual({
			'id': script.id, 'name': script.name, 'fps': 2, 'formats': [],
			'width': 1920, 'height': 1080,
		}, entry)
		self.assertEqual(STILLS, tuple(
			step.name for step in script.steps if isinstance(step, Screenshot)
		))
		fixture = MEDIA / 'DemoDescribeChanges/Core Settings.json'
		self.assertEqual(
			{'describe_changes_history': HISTORY},
			json.loads(fixture.read_text('utf-8')),
		)


class DescribeChangesPromptTest(TestCase):
	@classmethod
	def setUpClass(cls) -> None:
		cls.app = QApplication.instance() or QApplication([])

	def test_history_wrapping_filtering_fill_and_cancel_in_both_themes(self) -> None:
		self.enterContext(patch.object(sys, 'path', [str(CORE), *sys.path]))
		from core import text_history
		from core.commands import describe_changes
		from core.fman_api import FmanApiClient

		self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
		self.addCleanup(self.app.setPalette, self.app.palette())
		pane = Mock(spec=DirectoryPane)
		pane.get_path.return_value = 'file:///examples'
		pane.get_selected_files.return_value = [
			'file:///examples/a.txt', 'file:///examples/b.txt',
		]
		command = describe_changes.DescribeChanges(pane)
		client = Mock(spec=FmanApiClient)
		self.enterContext(patch.object(
			describe_changes, 'is_signed_in', return_value=True,
		))
		get_setting = self.enterContext(patch.object(
			text_history, 'get_setting', return_value=HISTORY,
		))
		save_setting = self.enterContext(patch.object(text_history, 'save_setting'))
		signed_in_client = self.enterContext(patch.object(
			describe_changes, 'signed_in_client', return_value=client,
		))
		self.assertTrue(command.is_visible())
		for theme_name in ('Dark', 'Windows 11 Light'):
			with self.subTest(theme=theme_name):
				css = self._apply_demo_theme(theme_name)
				get_setting.reset_mock()
				with patch.object(
					describe_changes, 'show_input',
					side_effect=lambda message, *, get_completions:
						self._exercise_prompt(css, message, get_completions),
				) as show_input:
					command()
				show_input.assert_called_once()
				get_setting.assert_called_once_with(
					'Core Settings.json', 'describe_changes_history', [],
				)
		save_setting.assert_not_called()
		signed_in_client.assert_not_called()
		client.start_describe_changes.assert_not_called()

	def _apply_demo_theme(self, name):
		theme_dirs = [str(RESOURCES / 'Themes')]
		colors = load_theme(name, theme_dirs)
		self.app.setPalette(build_palette(colors))
		theme = Theme(
			SimpleNamespace(set_style_sheet=self.app.setStyleSheet),
			[str(RESOURCES / 'styles.qss')],
			build_tokens(colors, load_font(name, theme_dirs)),
		)
		theme.load(str(CORE / 'Theme.css'))
		theme.load(str(MEDIA / 'demo_Theme_default.css'))
		theme.enable_updates()
		return theme.get_quicksearch_item_css()

	def _exercise_prompt(self, css, message, get_completions):
		parent = QWidget()
		parent.resize(1200, 700)
		parent.show()
		prompt = Prompt(
			parent, self.app, css, message, get_completions=get_completions,
		)
		try:
			prompt.show()
			query = prompt.findChild(QLineEdit)
			items = prompt.findChild(QListView)
			self._wait_for_rows(items, HISTORY)
			self.assertEqual('', query.text())
			self.assertEqual(18, query.font().pointSize())
			self._assert_layout(prompt, items)

			QTest.keyClicks(query, 'NAME DATE')
			self._wait_for_rows(items, HISTORY[:1])
			self.assertEqual('NAME DATE', query.text())
			self._assert_layout(prompt, items)

			QTest.keyClick(query, Qt.Key_A, Qt.ControlModifier)
			QTest.keyClicks(query, 'zzzz-no-description-match')
			self._wait_for_rows(items, [])
			self.assertEqual('zzzz-no-description-match', query.text())
			self._assert_layout(prompt, items)

			QTest.keyClick(query, Qt.Key_A, Qt.ControlModifier)
			QTest.keyClicks(query, 'NAME DATE')
			self._wait_for_rows(items, HISTORY[:1])
			QTest.keyClick(query, Qt.Key_Down)
			self.assertEqual(HISTORY[0], query.text())
			self.assertTrue(prompt.isVisible())
			self.assertIsNone(prompt.get_result())
			self._assert_layout(prompt, items)

			QTest.keyClick(query, Qt.Key_Escape)
			self.assertFalse(prompt.isVisible())
			return prompt.get_result()
		finally:
			prompt.close()
			parent.close()

	def _wait_for_rows(self, items, expected) -> None:
		model = items.model()
		for _ in range(400):
			QTest.qWait(5)
			actual = [
				model.index(row, 0).data(Qt.AccessibleTextRole)
				for row in range(model.rowCount())
			]
			if actual == expected:
				return
		self.assertEqual(expected, actual)

	def _assert_layout(self, prompt, items) -> None:
		header = prompt.findChild(QLabel, 'header')
		query = prompt.findChild(QLineEdit)
		buttons = prompt.findChild(QDialogButtonBox, 'buttons').buttons()
		self.assertEqual(2, len(buttons))
		self.assertTrue(header.text().startswith('Describe changes for 2 files.'))
		self.assertTrue(header.text().endswith('go to the fman AI service.'))
		self.assertTrue(header.wordWrap())
		self.assertLess(header.width(), header.fontMetrics().horizontalAdvance(
			header.text(),
		))
		self.assertGreaterEqual(header.height(), header.heightForWidth(header.width()))
		self.assertLess(prompt.width(), prompt.parentWidget().width() * 3 / 4)
		for widget in (header, query, *buttons):
			self.assertTrue(widget.isVisible())
			rect = widget.rect().translated(widget.mapTo(prompt, QPoint()))
			self.assertTrue(prompt.rect().contains(rect), widget.objectName())
		for row in range(items.model().rowCount()):
			index = items.model().index(row, 0)
			row_rect = items.visualRect(index)
			self.assertFalse(row_rect.isEmpty())
			self.assertTrue(items.viewport().rect().contains(row_rect))
			self.assertTrue(prompt.rect().contains(row_rect.translated(
				items.viewport().mapTo(prompt, QPoint()),
			)))
