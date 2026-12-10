from unittest import TestCase
from unittest.mock import patch

from core.disguised_programs import confirm_open, disguised_as, make_colorer
from fman import NO, YES
from fman.impl.themes import FILE_DISGUISED_FG


class DisguisedAsTest(TestCase):
	def test_document_extension_before_program_extension(self):
		self.assertEqual('pdf', disguised_as('invoice.pdf.exe'))
		self.assertEqual('jpg', disguised_as('PHOTO.JPG.SCR'))
		self.assertEqual('docx', disguised_as('report.docx.bat'))

	def test_space_before_the_last_dot_still_counts(self):
		self.assertEqual('pdf', disguised_as('invoice.pdf .exe'))

	def test_ordinary_names_are_not_disguised(self):
		for name in ('setup.exe', 'archive.tar.gz', 'my.app.exe', 'notes.pdf'):
			with self.subTest(name=name):
				self.assertIsNone(disguised_as(name))


class MakeColorerTest(TestCase):
	@patch('core.disguised_programs.get_setting', return_value=False)
	def test_no_colorer_when_flag_is_off(self, get_setting):
		self.assertIsNone(make_colorer())

	@patch('core.disguised_programs.get_setting', return_value=True)
	def test_colors_only_disguised_programs(self, get_setting):
		colorer = make_colorer()
		self.assertEqual(FILE_DISGUISED_FG, colorer('file:///C:/x/invoice.pdf.exe'))
		self.assertIsNone(colorer('file:///C:/x/setup.exe'))

	@patch('core.disguised_programs.get_setting', return_value='no')
	def test_invalid_setting_falls_back_to_on(self, get_setting):
		self.assertIsNotNone(make_colorer())


_FAKE = 'C:\\x\\invoice.pdf.exe'


@patch('core.disguised_programs.get_setting', return_value=True)
class ConfirmOpenTest(TestCase):
	def test_no_drops_the_disguised_path_and_keeps_the_rest(self, get_setting):
		with patch('core.disguised_programs.show_alert', return_value=NO) as alert:
			paths = confirm_open(['C:\\a.txt', _FAKE, 'C:\\b.exe'])
		self.assertEqual(['C:\\a.txt', 'C:\\b.exe'], paths)
		self.assertEqual(NO, alert.call_args.args[2])
		self.assertIn('invoice.pdf.exe', alert.call_args.args[0])

	def test_yes_keeps_the_disguised_path(self, get_setting):
		with patch('core.disguised_programs.show_alert', return_value=YES):
			self.assertEqual([_FAKE], confirm_open([_FAKE]))

	def test_no_alert_when_confirmation_is_off(self, get_setting):
		get_setting.return_value = False
		with patch('core.disguised_programs.show_alert') as alert:
			self.assertEqual([_FAKE], confirm_open([_FAKE]))
		alert.assert_not_called()

	def test_ordinary_paths_skip_alert_and_setting(self, get_setting):
		with patch('core.disguised_programs.show_alert') as alert:
			self.assertEqual(['C:\\a.txt'], confirm_open(['C:\\a.txt']))
		alert.assert_not_called()
		get_setting.assert_not_called()
