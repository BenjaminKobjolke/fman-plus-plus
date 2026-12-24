"""Exercise tools/release_mac.sh with stub build, upload and keychain tools.

Each case runs the script in a throwaway clone of a throwaway origin, so the
real checkout, keychain, Apple tools and GitHub are never touched.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git")
BASH = shutil.which("bash")

# Stubs committed at the release tag, as build_mac.sh and
# github_release_mac.sh are; each records the checkout it ran in.
BUILD_STUB = (
	"#!/bin/bash\n"
	'echo "build $(git describe --tags --exact-match) $RELEASE_TOOL_DIR"'
	' >> "$CALLS"\n'
	'exit "${BUILD_EXIT:-0}"\n'
)
UPLOAD_STUB = (
	"#!/bin/bash\n"
	'echo "upload $1 $(git describe --tags --exact-match)" >> "$CALLS"\n'
)
SECURITY_STUB = (
	"#!/bin/bash\n"
	'case $1 in\n'
	'\tdefault-keychain) echo \'    "/fake/login.keychain-db"\' ;;\n'
	'\tshow-keychain-info) exit "${KEYCHAIN_LOCKED:-0}" ;;\n'
	'\tunlock-keychain) echo "unlock $2" >> "$CALLS" ;;\n'
	"esac\n"
)


def git(cwd, *args):
	return subprocess.run(
		[GIT, "-C", str(cwd), *args], check=True, capture_output=True,
		text=True, timeout=30,
	).stdout.strip()


def write_executable(path, text):
	path.write_text(text)
	path.chmod(0o755)


class Sandbox:
	"""An origin with release tags, a clone of it and a sibling release-tool."""

	def __init__(self, base):
		self.base = base
		self.calls = base / "calls"
		self.release_tool = base / "release-tool"
		self.release_tool.mkdir()
		origin = base / "origin.git"
		git(base, "init", "-q", "--bare", "-b", "main", str(origin))
		self.work = base / "fman"
		git(base, "clone", "-q", str(origin), str(self.work))
		git(self.work, "config", "user.email", "test@example.invalid")
		git(self.work, "config", "user.name", "Test")
		tools = self.work / "tools"
		tools.mkdir()
		for name in ("release_mac.sh", "release_tool_dir.sh"):
			shutil.copy2(ROOT / "tools" / name, tools / name)
		write_executable(tools / "build_mac.sh", BUILD_STUB)
		write_executable(tools / "github_release_mac.sh", UPLOAD_STUB)
		self.commit_and_tag("1.0.0")
		self.commit_and_tag("1.1.0")
		git(self.work, "push", "-q", "origin", "main", "--tags")
		fake_bin = base / "bin"
		fake_bin.mkdir()
		write_executable(fake_bin / "security", SECURITY_STUB)
		self.env = dict(
			os.environ, CALLS=str(self.calls), HOME=str(base / "home"),
			PATH=str(fake_bin) + os.pathsep + os.environ["PATH"],
		)
		self.env.pop("RELEASE_TOOL_DIR", None)

	def commit_and_tag(self, tag):
		(self.work / "version").write_text(tag)
		git(self.work, "add", "-A")
		git(self.work, "commit", "-qm", "RELEASE " + tag)
		git(self.work, "tag", tag)

	def run(self, *args, **env):
		self.calls.unlink(missing_ok=True)
		return subprocess.run(
			[BASH, str(self.work / "tools" / "release_mac.sh"), *args],
			env=dict(self.env, **env), capture_output=True, text=True,
			timeout=60,
		)

	def recorded(self):
		if not self.calls.exists():
			return []
		return self.calls.read_text().splitlines()

	def branch(self):
		return git(self.work, "rev-parse", "--abbrev-ref", "HEAD")


def check_newest_tag_is_built_and_uploaded(box):
	result = box.run()
	assert result.returncode == 0, result.stdout + result.stderr
	tool = str(box.release_tool)
	assert box.recorded() == [
		"build 1.1.0 " + tool, "upload 1.1.0 1.1.0",
	], box.recorded()
	assert box.branch() == "main", box.branch()


def check_explicit_version(box):
	result = box.run("1.0.0")
	assert result.returncode == 0, result.stdout + result.stderr
	assert box.recorded()[1] == "upload 1.0.0 1.0.0", box.recorded()


def check_locked_keychain_is_unlocked(box):
	result = box.run(KEYCHAIN_LOCKED="1")
	assert result.returncode == 0, result.stdout + result.stderr
	assert box.recorded()[0] == "unlock /fake/login.keychain-db", box.recorded()


def check_failed_build_uploads_nothing(box):
	result = box.run(BUILD_EXIT="3")
	assert result.returncode == 3, result.stdout + result.stderr
	assert len(box.recorded()) == 1 and box.recorded()[0].startswith("build ")
	assert box.branch() == "main", box.branch()


def check_dirty_checkout_is_refused(box):
	(box.work / "version").write_text("local edit")
	result = box.run()
	git(box.work, "checkout", "--", "version")
	assert result.returncode != 0 and "commit or stash" in result.stderr, (
		result.stdout + result.stderr
	)
	assert box.recorded() == []


def check_missing_release_tool(box):
	result = box.run(RELEASE_TOOL_DIR=str(box.base / "nowhere"))
	assert result.returncode != 0 and "release-tool" in result.stderr, (
		result.stdout + result.stderr
	)
	assert box.recorded() == []


if __name__ == "__main__":
	if not GIT or not BASH or sys.platform == "win32":
		print("release_mac.sh checks skipped (needs git and bash on macOS/Linux)")
		raise SystemExit(0)
	with tempfile.TemporaryDirectory(prefix="fman-release-mac-") as temporary:
		box = Sandbox(Path(temporary))
		check_newest_tag_is_built_and_uploaded(box)
		check_explicit_version(box)
		check_locked_keychain_is_unlocked(box)
		check_failed_build_uploads_nothing(box)
		check_dirty_checkout_is_refused(box)
		check_missing_release_tool(box)
	print("release_mac.sh checks OK")
