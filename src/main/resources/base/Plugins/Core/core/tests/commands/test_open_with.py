from core.commands.open_with import EditApp, OpenWith, _add_app, _open_files_with_app
from core.file_type_actions import AppEntry, command_line_for
from fman import PLATFORM
from fman.url import as_url
from unittest import TestCase
from unittest.mock import patch


class OpenWithArgumentsTest(TestCase):
	def setUp(self):
		self.apps = {}
		self.patches = [
			patch('core.commands.open_with._load_apps', return_value=self.apps),
			patch('core.commands.open_with._save_apps'),
			patch('core.commands.open_with._load_file_associations', return_value={}),
			patch('core.commands.open_with._save_file_associations'),
		]
		for patcher in self.patches:
			patcher.start()
			self.addCleanup(patcher.stop)

	def test_add_app_saves_parameterized_value(self):
		with patch(
			'core.commands.open_with._show_app_open_dialog',
			return_value='C:/Program Files/VideoLAN/vlc.exe'
		), patch('core.commands.open_with.show_input', return_value='VLC'), patch(
			'core.commands.open_with.ask_arguments',
			return_value=['--fullscreen', '{file}']
		):
			self.assertEqual('VLC', _add_app())
		# Saved in the platform's own shell syntax: CommandLineToArgvW quoting
		# on Windows, shlex quoting elsewhere.
		if PLATFORM == 'Windows':
			expected = '"C:/Program Files/VideoLAN/vlc.exe" --fullscreen {file}'
		else:
			expected = "'C:/Program Files/VideoLAN/vlc.exe' --fullscreen '{file}'"
		self.assertEqual({'VLC': expected}, self.apps)

	def test_add_app_saves_plain_path_when_arguments_are_default(self):
		with patch(
			'core.commands.open_with._show_app_open_dialog',
			return_value='C:/Program Files/VLC/vlc.exe'
		), patch('core.commands.open_with.show_input', return_value='VLC'), patch(
			'core.commands.open_with.ask_arguments', return_value=['{file}']
		):
			_add_app()
		self.assertEqual({'VLC': 'C:/Program Files/VLC/vlc.exe'}, self.apps)

	def test_cancelled_arguments_do_not_save_app(self):
		with patch(
			'core.commands.open_with._show_app_open_dialog', return_value='vlc'
		), patch('core.commands.open_with.show_input', return_value='VLC'), patch(
			'core.commands.open_with.ask_arguments', return_value=None
		):
			self.assertIsNone(_add_app())
		self.assertEqual({}, self.apps)

	def test_edit_parses_existing_command_and_saves_new_arguments(self):
		self.apps['VLC'] = 'flatpak run org.videolan.VLC {file}'
		with patch(
			'core.commands.open_with.show_input', return_value='Video Player'
		), patch(
			'core.commands.open_with.show_file_open_dialog', return_value='flatpak'
		) as dialog, patch(
			'core.commands.open_with.ask_arguments',
			return_value=['--new', '{file}']
		) as ask, patch('core.commands.open_with.rename_app') as rename, patch(
			'core.commands.open_with._remap_app_associations'
		), patch('core.commands.open_with.show_alert'):
			EditApp([]).on_selected('VLC')
		dialog.assert_called_once()
		self.assertEqual('flatpak', dialog.call_args.args[1])
		# shlex quotes the braces off Windows; shlex.split reads them back.
		ask.assert_called_once_with(
			'run org.videolan.VLC {file}' if PLATFORM == 'Windows'
			else "run org.videolan.VLC '{file}'"
		)
		saved = 'flatpak --new {file}' if PLATFORM == 'Windows' \
			else "flatpak --new '{file}'"
		self.assertEqual({'Video Player': saved}, self.apps)
		rename.assert_called_once_with('VLC', 'Video Player', saved)

	def test_edit_plain_app_prompts_with_file_placeholder(self):
		self.apps['VLC'] = 'C:/Program Files/VLC/vlc.exe'
		with patch(
			'core.commands.open_with.show_input', return_value='VLC'
		), patch(
			'core.commands.open_with.show_file_open_dialog', return_value='vlc'
		), patch(
			'core.commands.open_with.ask_arguments', return_value=['{file}']
		) as ask, patch('core.commands.open_with._remap_app_associations'), patch(
			'core.commands.open_with.rename_app'
		), patch('core.commands.open_with.show_alert'), patch(
			'core.file_type_actions.exists', return_value=True
		):
			EditApp([]).on_selected('VLC')
		ask.assert_called_once_with('{file}')

	def test_open_plain_app_passes_all_files_in_one_call(self):
		self.apps['VLC'] = 'C:/Program Files/VLC/vlc.exe'
		with patch('core.file_type_actions.exists', return_value=True), patch(
			'core.commands.open_with.Popen'
		) as popen:
			_open_files_with_app(['a', 'b'], 'VLC')
		app = 'C:/Program Files/VLC/vlc.exe'
		# A plain Mac app is opened through LaunchServices, like a double click.
		prefix = ['/usr/bin/open', '-a'] if PLATFORM == 'Mac' else []
		popen.assert_called_once_with(prefix + [app, 'a', 'b'])

	def test_mac_bundle_with_arguments_launches_through_open(self):
		# A .app bundle is a folder: running it directly fails, so custom
		# arguments go to a new instance via `open --args`.
		self.apps['VLC'] = AppEntry.from_parts(
			'/Applications/VLC.app', ['--fullscreen', '{file}']
		).to_json()
		with patch('core.file_type_actions.PLATFORM', 'Mac'), patch(
			'core.commands.open_with.Popen'
		) as popen:
			_open_files_with_app(['/a', '/b'], 'VLC')
		popen.assert_called_once_with([
			'/usr/bin/open', '-n', '-a', '/Applications/VLC.app', '--args',
			'--fullscreen', '/a', '/b'
		])

	def test_mac_bundle_file_type_command_line_opens_through_launch_services(self):
		with patch('core.file_type_actions.PLATFORM', 'Mac'):
			self.assertEqual(
				('/usr/bin/open', '-a', '/Applications/VLC.app', '{file}'),
				command_line_for('/Applications/VLC.app', ['{file}'])
			)
			self.assertEqual(
				('/usr/local/bin/vlc', '--x', '{file}'),
				command_line_for('/usr/local/bin/vlc', ['--x'])
			)

	def test_open_embedded_placeholder_launches_once_per_file(self):
		self.apps['VLC'] = 'vlc --file={file}'
		with patch('core.commands.open_with.Popen') as popen:
			_open_files_with_app(['a', 'b'], 'VLC')
		self.assertEqual(
			[(["vlc", "--file=a"],), (["vlc", "--file=b"],)],
			[call.args for call in popen.call_args_list],
		)

	def test_non_string_app_value_shows_configuration_alert(self):
		self.apps['VLC'] = ['vlc', '{file}']
		with patch('core.commands.open_with.show_alert') as alert:
			_open_files_with_app(['a'], 'VLC')
		alert.assert_called_once_with('Could not find the configuration for VLC.')

	def test_start_error_shows_alert(self):
		self.apps['VLC'] = 'missing-app --open {file}'
		with patch(
			'core.commands.open_with.Popen', side_effect=FileNotFoundError('missing')
		), patch('core.commands.open_with.show_alert') as alert:
			_open_files_with_app(['a'], 'VLC')
		self.assertIn('Could not start VLC', alert.call_args.args[0])


class OpenWithMappedDriveTest(TestCase):
	def test_mapped_drive_path_is_passed_without_resolving_to_unc(self):
		url = as_url(r'u:\filename.txt')
		command = OpenWith(None)
		command.get_chosen_files = lambda: [url]
		with patch('core.commands.open_with.resolve', return_value=as_url(
			r'\\server\share\filename.txt'
		)) as resolve:
			files, error = command._get_chosen_files()

		self.assertEqual('', error)
		self.assertEqual([r'u:\filename.txt'], files)
		resolve.assert_not_called()
