"""Names fman and the desktop driver share for the command-error fixture.

Standard library only: the driver loads this file by path, without the fman package.
"""

import os
from pathlib import Path
import tempfile


FIXTURE_MARKER = 'FMAN_UI_COMMAND_ERROR_FIXTURE'
COMMAND_NAME = 'ui_command_error_fixture'
COMMAND_PALETTE_TEXT = 'ui command error fixture'
CONFIG_NAME = 'CommandErrorFixtureConfig.json'
METADATA_NAME = 'CommandErrorFixture.json'
RECEIPTS_NAME = 'CommandErrorReports.json'
RECORDING_DEMO_ID = 60
RECORDING_DEMO_NAME = 'visual-command-error-report'
RECORDING_STILL_DIALOG = 'command-error-dialog'
RECORDING_STILL_DISMISSED = 'command-error-dismissed'
RECORDING_STILL_SEND_FOCUSED = 'command-error-send-focused'
RECORDING_STILL_SENT = 'command-error-sent'
RECORDING_ERROR_MARKER = 'UI_COMMAND_ERROR_FIXTURE'


def driver_root() -> Path:
	return Path(os.environ.get('TEMP') or tempfile.gettempdir()) / 'fman-ui'
