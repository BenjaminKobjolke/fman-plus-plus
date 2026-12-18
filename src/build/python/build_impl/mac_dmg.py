"""Build the macOS disk image with hdiutil alone.

fbs' installer runs create-dmg, whose AppleScript drives Finder to arrange
the icons. That needs Automation permission and times out on headless build
machines, so a release would hang or fail on the layout step. The image only
needs the app and a link to /Applications to drag it onto.
"""

from os import remove, symlink
from os.path import basename, exists, join
from shutil import rmtree
from subprocess import check_call, DEVNULL
from tempfile import mkdtemp


def create_disk_image(app: str, dmg: str, volume_name: str) -> None:
	staging = mkdtemp(prefix='fman-dmg-staging-')
	try:
		# ditto keeps the bundle's symlinks, extended attributes and code
		# signature exactly as they are.
		check_call(['ditto', app, join(staging, basename(app))])
		symlink('/Applications', join(staging, 'Applications'))
		if exists(dmg):
			remove(dmg)
		check_call([
			'hdiutil', 'create', '-volname', volume_name, '-srcfolder', staging,
			'-fs', 'HFS+', '-format', 'UDZO', dmg
		], stdout=DEVNULL)
	finally:
		rmtree(staging, ignore_errors=True)
