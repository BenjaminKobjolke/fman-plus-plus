"""One plain sentence per key of Core Settings.json, shown by Reset Core settings.

Keys whose owner names them `*_SETTING` use that constant, which
core/tests/test_setting_descriptions.py also scans for: a new one without a
description fails that test. The rest are written out, because their owners
use generic names (`SETTING_KEY`), keep them private, or build them at run
time (folder refresh, viewer navigation).
"""
from core.auto_update import AUTO_UPDATE_INTERVAL_SETTING, AUTO_UPDATE_SETTING
from core.color_menu_settings import MANUAL_COLOR_MENU_STYLE_SETTING
from core.commands.describe_changes import DESCRIBE_CHANGES_HISTORY_SETTING
from core.disguised_programs import CONFIRM_SETTING, FLAG_SETTING
from core.document_text import (
	SEARCH_DOCUMENTS_ENTER_SETTING, SEARCH_DOCUMENTS_SETTING,
)
from core.file_age import FILE_AGE_FULL_DAYS_SETTING, FILE_AGE_SCALE_SETTING, \
	FILE_AGE_SHADING_SETTING, FILE_AGE_STYLE_SETTING
from core.file_colors import FILE_COLOR_RULES_SETTING, FILE_COLORING_SETTING
from core.folder_colors import FOLDER_COLORS_SETTING
from core.plugin_hosts import PLUGIN_HOSTS_SETTING
from core.plugin_updates import (
	CHECK_ON_STARTUP_SETTING, INSTALL_FROM_SOURCE_SETTING
)
from core.sync_result import SYNC_RESULT_DIALOG_SETTING

UNKNOWN_SETTING_DESCRIPTION = 'Not a known Core setting (hand edit or plugin).'

SETTING_DESCRIPTIONS: dict[str, str] = {
	'archive_handlers': 'Which file endings open as archives, and how.',
	'ask_before_replacing_read_only':
		'Ask before overwriting a read-only file.',
	AUTO_UPDATE_SETTING: 'Install new fman versions automatically.',
	AUTO_UPDATE_INTERVAL_SETTING: 'Hours between automatic update checks.',
	'check_locked_files': 'Check for files locked by other programs first.',
	CHECK_ON_STARTUP_SETTING: 'Check for plugin updates when fman starts.',
	CONFIRM_SETTING: 'Ask before opening a program named like a document.',
	'confirm_copy': 'Ask before copying.',
	'confirm_delete_permanently': 'Ask before deleting permanently.',
	'confirm_move': 'Ask before moving.',
	'confirm_move_to_trash': 'Ask before moving to the trash.',
	'copy_paths_with_forward_slashes': 'Copy paths with / instead of \\.',
	DESCRIBE_CHANGES_HISTORY_SETTING: 'Recent requests entered in Describe changes.',
	'deselect_after_transfer': 'Clear the selection after a copy or move.',
	'detect_local_folder_changes':
		'Show files other programs add to or remove from local folders.',
	'dim_hidden_files': 'Draw hidden files faded while they are shown.',
	'drive_space_refresh_seconds': 'Seconds between free-space updates.',
	'editor': 'The external text editor fman opens files in.',
	FILE_AGE_FULL_DAYS_SETTING: 'Days until a file counts as fully old.',
	FILE_AGE_SCALE_SETTING: 'How file age maps to shading.',
	FILE_AGE_SHADING_SETTING: 'Shade files by how old they are.',
	FILE_AGE_STYLE_SETTING: 'What file-age shading changes.',
	FILE_COLOR_RULES_SETTING: 'Your own rules for coloring files by name.',
	FILE_COLORING_SETTING: 'Color files by their type.',
	'file_mention_excluded': 'Files and folders the @ mention skips.',
	'file_index_validate':
		'Check cached file listings in the background or while walking.',
	'file_index_check_seconds':
		'Seconds before cached file listings are checked again.',
	'file_index_max_entries': 'Most files and folders the @ and # search index.',
	'file_index_max_age_days':
		'Days before unused cached file listings are removed.',
	'fit_name_column': 'Widen the name column to fit the pane.',
	FLAG_SETTING: 'Mark programs named like documents.',
	FOLDER_COLORS_SETTING: 'Name colors you gave to files and folders.',
	'folder_tree_lines': 'Draw guide lines in the folder tree.',
	'ftp_folder_refresh_seconds': 'Seconds between FTP folder refreshes.',
	'go_up_first_press_waits': 'Wait before loading on the first Go up press too.',
	'goto_seed_default_paths': 'Offer common folders in Go to.',
	'hidden_columns': 'Columns you hid in the panes.',
	'image_viewer_advance_same_type':
		'Image viewer: next and previous skip other file types.',
	'image_viewer_zoom': 'Zoom of the image viewer.',
	'local_folder_refresh_seconds': 'Seconds between local folder refreshes.',
	'miller_columns_previews': 'Show previews in the column view.',
	'miller_columns_tab_switches_pane':
		'Tab switches panes in the column view.',
	MANUAL_COLOR_MENU_STYLE_SETTING:
		'Show Set colour and Clear colour (commands) or a Colour submenu (submenu).',
	'modified_date_use_locale_format': 'Show dates in your system format.',
	'name_without_extension': 'Show names without the file extension.',
	'native_file_manager': 'The system file manager fman opens folders in.',
	'network_file_icons': 'Show real file icons on network drives.',
	'network_folder_refresh_seconds':
		'Seconds between network folder refreshes.',
	'os_icons_for_executables': 'Show the real icons of programs.',
	'pane_font_size': 'Font size of the file panes.',
	'pane_terminal_follow_cwd':
		'When you close the terminal in the pane (Shift+F9), '
		'the pane goes to the shell\'s last folder.',
	'quicksearch_progress':
		'Progress in @ and # popups: counts, bar only, or off.',
	INSTALL_FROM_SOURCE_SETTING:
		'Install the newest source commit when a plugin has no release.',
	PLUGIN_HOSTS_SETTING: 'Extra sites to search for plugins.',
	'queue_transfers': 'Run copies and moves one after the other.',
	'refresh_ftp_folders': 'Refresh FTP folders on a timer.',
	'refresh_local_folders': 'Refresh local folders on a timer.',
	'refresh_network_folders': 'Refresh network folders on a timer.',
	'remember_last_visited': 'Reopen the last folders at start.',
	SEARCH_DOCUMENTS_SETTING: 'Include Office documents and PDFs in # searches.',
	SEARCH_DOCUMENTS_ENTER_SETTING:
		'Press Enter on a document result to select or open the file.',
	'selection_mask_history': 'Recent patterns you selected files by.',
	'selection_summary_folder_sizes': 'Count folder sizes in the selection.',
	'selection_summary_location': 'Where the selection summary shows.',
	'shell_overlay_icons': 'Show overlay icons such as sync status.',
	'show_overwrite_details': 'Show size and date when asking to overwrite.',
	SYNC_RESULT_DIALOG_SETTING:
		'Show the result of Sync settings and Sync plugins in a dialog.',
	'taskbar_pinned_folders': 'Folders pinned to the taskbar jump list.',
	'terminal': '"auto" picks the first installed of Windows Terminal, PowerShell 7, '
		'Windows PowerShell and Command Prompt; or a full Popen dict '
		'({curr_dir} is the folder). Use Select terminal to choose. '
		'The pane terminal uses its shell when it is PowerShell or Command Prompt.',
	'text_viewer_advance_same_type':
		'Text viewer: next and previous skip other file types.',
	'text_viewer_font_size':
		'Font size of the text viewer. When unset, follows the pane font size.',
	'text_viewer_line_numbers': 'Show line numbers in the text viewer.',
	'thumbnail_locations': 'Folders that show thumbnails.',
	'thumbnail_previews': 'Show thumbnail previews.',
	'thumbnail_size': 'Size of thumbnails.',
	'tree_follow_cursor': 'The folder tree follows the pane.',
	'tree_root': 'The folder the folder tree starts at.',
	'typing_delay_ms':
		'Milliseconds to wait for a pause in @, #, the live filter, '
		'or repeated Go up presses.',
	'video_viewer_advance_same_type':
		'Video viewer: next and previous skip other file types.',
	'video_viewer_muted': 'Video viewer sound is muted.',
	'video_viewer_volume': 'Volume of the video viewer.',
	'viewer_close_after_delete': 'Close the viewer after deleting its file.',
	'windrop_path': 'Where the WinDrop helper for drag and drop is.',
}
