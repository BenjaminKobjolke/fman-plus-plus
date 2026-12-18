from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from fman import PLATFORM

if PLATFORM == 'Windows':
	# The module needs pywin32.
	from core.commands import explorer_properties


@skipUnless(PLATFORM == 'Windows', 'Explorer properties are a Windows dialog')
class ShowFilePropertiesTest(TestCase):
	def _show(self, filenames):
		with (
			patch.object(explorer_properties, 'PropertiesPlacer') as placer,
			patch.object(
				explorer_properties, '_show_properties_via_shellexecute'
			) as single,
			patch.object(
				explorer_properties, '_show_multi_file_properties'
			) as multi,
		):
			explorer_properties._show_file_properties(Mock(), 'C:\\d', filenames)
		placer.assert_called_once()
		self.assertEqual(1, placer.call_args.kwargs['expected'])
		return single, multi

	def test_several_files_share_one_dialog(self):
		single, multi = self._show(['a.jpg', 'b.jpg'])
		multi.assert_called_once_with(['C:\\d\\a.jpg', 'C:\\d\\b.jpg'])
		single.assert_not_called()

	def test_one_file_keeps_its_own_dialog(self):
		single, multi = self._show(['a.jpg'])
		single.assert_called_once_with('C:\\d\\a.jpg')
		multi.assert_not_called()
