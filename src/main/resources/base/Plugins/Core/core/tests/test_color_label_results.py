"Exercise snapshots of stored labels against real paths in a disposable profile."
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from core.color_label_results import Label, MoveKind, MoveResult, snapshot_labels
from core.folder_colors import set_colors
from fman import PLATFORM
from fman.impl.plugins.config import Config
from fman.url import as_url


class LabelProfileTestCase(TestCase):
	def setUp(self) -> None:
		self.folder = Path(self.enterContext(TemporaryDirectory()))
		self.profile = self.folder / 'profile'
		self.profile.mkdir()
		self.config = self.reopen_profile()
		self.enterContext(patch('fman._get_plugin_support', return_value=self.config))

	def reopen_profile(self) -> Config:
		config = Config(PLATFORM)
		config.add_dir(str(self.profile))
		return config

	def item(self, relative: str, color: str | None = None) -> Path:
		path = self.folder / relative
		path.parent.mkdir(exist_ok=True, parents=True)
		path.write_text(relative, encoding='utf-8')
		if color:
			set_colors([as_url(path)], color)
		return path


class ColorLabelResultsTest(LabelProfileTestCase):
	def test_snapshot_captures_root_and_unicode_child_without_neighbours(self) -> None:
		child = self.item('folder/café.txt', 'red')
		self.item('folder-backup/kept.txt', 'blue')
		root_url = as_url(child.parent)
		other_scheme = as_url(child, scheme='custom://')
		set_colors([root_url, other_scheme, 'malformed'], 'green')
		snapshot = snapshot_labels([root_url, as_url(child)])
		set_colors([as_url(child)], 'orange')
		self.assertCountEqual(
			(Label(root_url, 'green'), Label(as_url(child), 'red')),
			snapshot.labels
		)
		with self.assertRaises(FrozenInstanceError):
			snapshot.labels = ()
		with self.assertRaises(FrozenInstanceError):
			snapshot.labels[0].color = 'blue'

	def test_links_are_labelled_as_items_without_capturing_their_children(self) -> None:
		target = self.item('target/child.txt', 'blue')
		root = self.folder / 'folder'
		root.mkdir()
		link = root / 'link'
		try:
			link.symlink_to(target.parent, target_is_directory=True)
		except OSError as error:
			self.skipTest(f'Cannot create a directory symlink: {error}')
		set_colors([as_url(link)], 'orange')
		set_colors([as_url(link / target.name)], 'red')
		self.assertEqual(
			(Label(as_url(link), 'orange'),),
			snapshot_labels([as_url(root)]).labels
		)
		self.assertEqual(
			(Label(as_url(link), 'orange'),),
			snapshot_labels([as_url(link)]).labels
		)

	def test_result_is_immutable(self) -> None:
		source = self.item('in/file.txt')
		dest = self.folder / 'out.txt'
		source.rename(dest)
		result = MoveResult(as_url(source), as_url(dest), MoveKind.ITEM)
		self.assertTrue(dest.is_file())
		with self.assertRaises(FrozenInstanceError):
			result.destination = as_url(source)
