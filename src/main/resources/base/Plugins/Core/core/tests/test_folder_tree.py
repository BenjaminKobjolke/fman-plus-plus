from core.folder_tree import (
	can_drop, guide_line_segments, list_subfolders, rooted_ancestors,
	tree_ancestors,
)
from unittest import TestCase
from unittest.mock import patch


class TreeAncestorsTest(TestCase):
	def test_local_url_has_root_first(self):
		self.assertEqual(
			['file:///', 'file:///a', 'file:///a/b', 'file:///a/b/c'],
			tree_ancestors('file:///a/b/c'),
		)
	def test_zip_url_stops_at_archive_root(self):
		self.assertEqual(
			['zip:///', 'zip:///archive.zip', 'zip:///archive.zip/folder',
			 'zip:///archive.zip/folder/subfolder'],
			tree_ancestors('zip:///archive.zip/folder/subfolder'),
		)
	def test_root_url_has_no_repeated_ancestor(self):
		self.assertEqual(['file:///'], tree_ancestors('file:///'))


class RootedAncestorsTest(TestCase):
	def test_without_root_returns_every_ancestor(self):
		for root in (None, '', False):
			with self.subTest(root=root):
				self.assertEqual(
					tree_ancestors('file:///C:/a/b'),
					rooted_ancestors('file:///C:/a/b', root),
				)
	def test_url_below_root_starts_at_root(self):
		self.assertEqual(
			['file:///C:/a', 'file:///C:/a/b', 'file:///C:/a/b/c'],
			rooted_ancestors('file:///C:/a/b/c', 'file:///C:/a'),
		)
	def test_url_equal_to_root_is_the_only_row(self):
		self.assertEqual(
			['file:///C:/a'], rooted_ancestors('file:///C:/a', 'file:///C:/a')
		)
	def test_url_outside_root_returns_every_ancestor(self):
		for url in ('file:///C:/x', 'file:///C:/ab'):
			with self.subTest(url=url):
				self.assertEqual(
					tree_ancestors(url), rooted_ancestors(url, 'file:///C:/a')
				)
	def test_root_matches_without_case_sensitivity(self):
		self.assertEqual(
			['file:///C:/a', 'file:///C:/a/b'],
			rooted_ancestors('file:///C:/a/b', 'file:///c:/A'),
		)


class ListSubfoldersTest(TestCase):
	def test_lists_only_folders_in_case_insensitive_order(self):
		entries = ['zulu', 'beta.txt', 'Alpha', 'charlie']
		with patch('core.folder_tree.fs.iterdir', return_value=entries), \
			patch('core.folder_tree.fs.is_dir',
			      side_effect=lambda url: not url.endswith('.txt')):
			self.assertEqual(
				['file:///parent/Alpha', 'file:///parent/charlie',
				 'file:///parent/zulu'],
				list_subfolders('file:///parent', show_hidden=True),
			)
	def test_filters_hidden_folders(self):
		entries = ['.hidden', 'visible']
		with patch('core.folder_tree.fs.iterdir', return_value=entries), \
			patch('core.folder_tree.fs.is_dir', return_value=True), \
			patch('core.folder_tree._is_hidden_file',
			      side_effect=lambda url: url.endswith('.hidden')):
			self.assertEqual(
				['file:///parent/visible'],
				list_subfolders('file:///parent', show_hidden=False),
			)
	def test_skips_entries_that_disappear_or_cannot_be_read(self):
		entries = ['missing', 'denied', 'error', 'folder']
		def is_dir(url):
			if url.endswith('missing'):
				raise FileNotFoundError()
			if url.endswith('denied'):
				raise PermissionError()
			if url.endswith('error'):
				raise OSError()
			return True
		with patch('core.folder_tree.fs.iterdir', return_value=entries), \
			patch('core.folder_tree.fs.is_dir', side_effect=is_dir):
			self.assertEqual(
				['file:///parent/folder'],
				list_subfolders('file:///parent', show_hidden=True),
			)
	def test_returns_empty_when_directory_cannot_be_listed(self):
		with patch('core.folder_tree.fs.iterdir', side_effect=PermissionError()), \
			patch('core.folder_tree.fs.is_dir') as is_dir:
			self.assertEqual([], list_subfolders('file:///parent', show_hidden=True))
		is_dir.assert_not_called()
	def test_returns_empty_when_lazy_directory_listing_fails(self):
		def names():
			raise FileNotFoundError()
			yield
		with patch('core.folder_tree.fs.iterdir', return_value=names()), \
			patch('core.folder_tree.fs.resolve', side_effect=OSError()):
			self.assertEqual(
				[], list_subfolders('file:///parent', show_hidden=True)
			)
	def test_lists_resolved_location_when_virtual_url_cannot_be_listed(self):
		with patch('core.folder_tree.fs.iterdir', side_effect=[
			FileNotFoundError(), ['folder']
		]) as iterdir, \
			patch('core.folder_tree.fs.resolve', return_value='file://D:/'), \
			patch('core.folder_tree.fs.is_dir', return_value=True):
			self.assertEqual(
				['file://D:/folder'],
				list_subfolders('drives://D:', show_hidden=True)
			)
		self.assertEqual(
			['drives://D:', 'file://D:/'],
			[c.args[0] for c in iterdir.call_args_list]
		)


class CanDropTest(TestCase):
	def test_refuses_when_all_files_are_already_in_destination(self):
		self.assertFalse(can_drop(
			['file:///dest/one.txt', 'file:///dest/two.txt'], 'file:///dest'
		))
	def test_refuses_drop_into_a_dragged_folder_or_its_descendant(self):
		self.assertFalse(can_drop(['file:///source'], 'file:///source'))
		self.assertFalse(can_drop(['file:///source'], 'file:///source/child'))
	def test_accepts_other_drops(self):
		self.assertTrue(can_drop(['file:///source/item.txt'], 'file:///dest'))
		self.assertTrue(can_drop(['zip:///archive/item.txt'], 'file:///dest'))


class GuideLineSegmentsTest(TestCase):
	def test_leaf_with_following_sibling_gets_full_line_and_stub(self):
		self.assertEqual(
			[(30, 0, 30, 19), (30, 9, 38, 9)],
			guide_line_segments(39, 0, 19, 20, [True], False),
		)
	def test_last_child_line_stops_at_the_middle(self):
		self.assertEqual(
			[(30, 0, 30, 9), (30, 9, 38, 9)],
			guide_line_segments(39, 0, 19, 20, [False], False),
		)
	def test_only_continuing_ancestor_levels_get_a_line(self):
		self.assertEqual(
			[(10, 0, 10, 19), (50, 0, 50, 19), (50, 9, 58, 9)],
			guide_line_segments(59, 0, 19, 20, [True, False, True], False),
		)
	def test_row_with_children_leaves_a_gap_for_the_arrow(self):
		self.assertEqual(
			[(30, 0, 30, 4), (30, 14, 30, 19)],
			guide_line_segments(39, 0, 19, 20, [True], True),
		)
