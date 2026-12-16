"""Names fman and the desktop driver share for the command-error fixture.

Standard library only: the driver loads this file by path, without the fman package.
"""

import os
from pathlib import Path
import tempfile


FIXTURE_MARKER = 'FMAN_UI_COMMAND_ERROR_FIXTURE'
COMMAND_NAME = 'ui_command_error_fixture'
CONFIG_NAME = 'CommandErrorFixtureConfig.json'
METADATA_NAME = 'CommandErrorFixture.json'
RECEIPTS_NAME = 'CommandErrorReports.json'


def driver_root() -> Path:
	return Path(os.environ.get('TEMP') or tempfile.gettempdir()) / 'fman-ui'
