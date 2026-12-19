"""Focused recording of the first-run macOS setup prompt."""

from automated_screenshot_connector import DemoScript
from fman.impl.demo_macos_setup import StartMacOSSetupDemo

DEMO_ID = 65
DEMO_NAME = 'visual-macos-first-run-setup'
MACOS_SETUP_CLIPS = {
	DEMO_ID: DemoScript(id=DEMO_ID, name=DEMO_NAME, steps=(StartMacOSSetupDemo(),))
}
