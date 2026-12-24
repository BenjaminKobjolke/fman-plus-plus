"""Exercise the Mac release handoff without Apple tools or a release-tool checkout."""

import configparser
import importlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_PYTHON = ROOT / "src" / "build" / "python"


def load_mac_module():
    sys.path.insert(0, str(BUILD_PYTHON))
    fbs = types.ModuleType("fbs")
    fbs.SETTINGS = {}
    fbs.path = lambda value: value
    fbs_cmdline = types.ModuleType("fbs.cmdline")
    fbs_cmdline.command = lambda function: function
    fbs_freeze = types.ModuleType("fbs.freeze")
    fbs_freeze.__path__ = []
    fbs_freeze_mac = types.ModuleType("fbs.freeze.mac")
    fbs_freeze_mac.freeze_mac = lambda: None
    fbs.SETTINGS["display_name"] = "fman++"
    fbs_runtime = types.ModuleType("fbs_runtime")
    fbs_runtime.__path__ = []
    fbs_platform = types.ModuleType("fbs_runtime.platform")
    fbs_platform.is_windows = lambda: False
    fbs_platform.is_mac = lambda: False
    fbs_platform.is_linux = lambda: False
    sys.modules.update({
        "fbs": fbs,
        "fbs.cmdline": fbs_cmdline,
        "fbs.freeze": fbs_freeze,
        "fbs.freeze.mac": fbs_freeze_mac,
        "fbs_runtime": fbs_runtime,
        "fbs_runtime.platform": fbs_platform,
    })
    import build_impl
    return importlib.import_module("build_impl.mac"), build_impl


def check_python_behavior():
    mac, build_impl = load_mac_module()
    calls = []
    mac.run = lambda args, **kwargs: calls.append((args, kwargs))
    mac.sign()
    assert calls == [([
        "tools/sign_mac.sh", "${freeze_dir}", "--entitlements",
        "src/sign/mac/entitlements.plist",
    ], {"check": True})], calls
    calls.clear()
    mac.sign_installer()
    dmg = "target/fman-%s.dmg" % platform.machine()
    assert mac.disk_image_path() == dmg, mac.disk_image_path()
    assert calls == [(["tools/sign_mac.sh", dmg], {"check": True})], calls
    assert not hasattr(mac, "_run_notarytool")
    assert not hasattr(mac, "_run_codesign")
    assert not hasattr(mac, "_zip_mac")
    source = (ROOT / "src/build/python/build_impl/mac.py").read_text()
    assert all(tool not in source for tool in ("codesign", "notarytool", "stapler"))
    calls.clear()
    mac.upload()
    assert calls == []

    with tempfile.TemporaryDirectory(prefix="fman-release-notes-") as temporary:
        base = Path(temporary)
        source_notes = base / "release_notes"
        source_notes.mkdir()
        (source_notes / "1.0.0").mkdir()
        (source_notes / "1.0.0" / "en.json").write_text("{}")
        build_impl.path = lambda value: (
            str(source_notes) if value == "release_notes" else value
        )
        destination = base / "bundle" / "release_notes"
        destination.parent.mkdir()
        build_impl.copy_release_notes(str(destination))
        assert (destination / "1.0.0" / "en.json").read_text() == "{}"
        shutil.rmtree(source_notes)
        build_impl.copy_release_notes(str(base / "not-created"))
        assert not (base / "not-created").exists()


def check_bash_scripts():
    bash = shutil.which("bash")
    if not bash:
        print("bash script checks skipped (bash is not on PATH)")
        return
    if os.name == "nt" and (
        "\\windows\\system32\\bash.exe" in bash.lower()
        or "\\windowsapps\\bash.exe" in bash.lower()
    ):
        print("bash script checks skipped (PATH bash is the WSL launcher)")
        return
    probe = subprocess.run([bash, "--version"], capture_output=True, text=True,
                           timeout=10)
    if probe.returncode != 0 or "GNU bash" not in probe.stdout:
        print("bash script checks skipped (PATH bash is not a local GNU Bash)")
        return

    with tempfile.TemporaryDirectory(prefix="fman-mac-scripts-") as temporary:
        root = Path(temporary) / "fman"
        tools = root / "tools"
        tools.mkdir(parents=True)
        release_tool = Path(temporary) / "release-tool"
        release_tool.mkdir()
        fake_bin = Path(temporary) / "bin"
        fake_bin.mkdir()
        for name in ("sign_mac.sh", "build_mac.sh", "release_tool_dir.sh"):
            shutil.copy2(ROOT / "tools" / name, tools / name)
        record_args = Path(temporary) / "uv-args"
        uv = fake_bin / "uv"
        uv.write_text(
            "#!/bin/bash\n"
            "printf '%s\\n' \"$@\" > \"$UV_ARGS\"\n"
            "exit \"${UV_EXIT:-0}\"\n"
        )
        uv.chmod(0o755)
        app = Path(temporary) / "fman.app"
        app.mkdir()

        def bash_path(path):
            cygpath = shutil.which("cygpath")
            if cygpath:
                return subprocess.run(
                    [cygpath, "-u", str(path)], capture_output=True, text=True,
                    check=True, timeout=10,
                ).stdout.strip()
            return str(path)

        env = dict(os.environ, RELEASE_TOOL_DIR=str(release_tool),
                   PATH=str(fake_bin) + os.pathsep + os.environ.get("PATH", ""),
                   UV_ARGS=str(record_args), UV_EXIT="7")
        result = subprocess.run([bash, str(tools / "sign_mac.sh"), str(app),
                                 "--entitlements", "x"], env=env,
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 7, result.stdout + result.stderr
        assert record_args.read_text().splitlines() == [
            "run", "python", "-m", "release_tool", "mac-sign", bash_path(app),
            "--entitlements", "x",
        ], record_args.read_text()
        record_args.unlink()
        result = subprocess.run([bash, str(tools / "sign_mac.sh"),
                                 str(app / "missing")], env=env,
                                capture_output=True, text=True, timeout=30)
        assert result.returncode != 0 and not record_args.exists()

        for name in ("build_mac.sh",):
            shutil.copy2(ROOT / "tools" / name, tools / name)
        release_scripts = tools / "release"
        release_scripts.mkdir()
        (release_scripts / "build_number.py").write_text("stub")
        (root / "build.py").write_text("stub")
        fake_python = fake_bin / "python3"
        fake_python.write_text(
            "#!/bin/bash\n"
            "if [[ $1 == tools/release/build_number.py ]]; "
            "then echo 1.0.0; exit 0; fi\n"
            "if [[ $1 == -c ]]; then echo arm64; exit 0; fi\n"
            "mkdir -p target; touch target/fman-arm64.dmg\n"
        )
        fake_python.chmod(0o755)
        git = shutil.which("git")
        if not git:
            print("build_mac.sh git checks skipped (git is not on PATH)")
            return
        def git_call(*args):
            return subprocess.run([git, "-C", str(root), *args], check=True,
                                  capture_output=True, text=True, timeout=30)
        git_call("init", "-q")
        git_call("config", "user.email", "test@example.invalid")
        git_call("config", "user.name", "Test")
        (root / "placeholder").write_text("test")
        git_call("add", "placeholder")
        git_call("commit", "-qm", "initial")
        env["FMAN_PYTHON"] = bash_path(fake_python)
        result = subprocess.run([bash, str(tools / "build_mac.sh")], env=env,
                                capture_output=True, text=True, timeout=30)
        assert result.returncode != 0 and "checkout" in result.stderr.lower(), (
            result.stdout + result.stderr
        )
        git_call("tag", "1.0.0")
        result = subprocess.run([bash, str(tools / "build_mac.sh")], env=env,
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr
        assert (root / "target/release_version.txt").read_text().strip() == "1.0.0"
        # Each disk image names its version, so the release uploads none
        # left over from an older build of another architecture.
        assert (root / "target/fman-arm64.dmg.version").read_text().strip() \
            == "1.0.0"
        check_release_skips_stale_images(bash, root, tools, env, bash_path)


def check_release_skips_stale_images(bash, root, tools, env, bash_path):
    shutil.copy2(ROOT / "tools" / "github_release_mac.sh",
                 tools / "github_release_mac.sh")
    target = root / "target"
    (target / "fman-x86_64.dmg").write_text("old")
    (target / "fman-x86_64.dmg.version").write_text("0.9.0\n")
    (target / "fman-old.dmg").write_text("unstamped")
    notes = root / "release_notes/1.0.0"
    notes.mkdir(parents=True)
    (notes / "en.json").write_text("{}")
    fake_bin = Path(env["PATH"].split(os.pathsep)[0])
    git = fake_bin / "git"
    git.write_text("#!/bin/bash\nexit 0\n")
    git.chmod(0o755)
    record = Path(env["UV_ARGS"])
    record.unlink(missing_ok=True)
    result = subprocess.run(
        [bash, str(tools / "github_release_mac.sh")],
        env=dict(env, UV_EXIT="0"), capture_output=True, text=True, timeout=30,
    )
    git.unlink()
    assert result.returncode == 0, result.stdout + result.stderr
    uploaded = [line for line in record.read_text().splitlines()
                if line.endswith(".dmg")]
    assert uploaded == [bash_path(target / "fman-arm64.dmg")], uploaded
    assert "fman-x86_64.dmg" in result.stderr, result.stderr


def check_ad_hoc_seal():
    """Reseal a bundle that was changed after signing, with the real codesign."""
    if sys.platform != "darwin":
        print("ad-hoc seal check skipped (codesign needs macOS)")
        return
    from build_impl.mac_seal import seal_ad_hoc
    with tempfile.TemporaryDirectory(prefix="fman-seal-") as temporary:
        app = Path(temporary) / "fman.app"
        (app / "Contents" / "MacOS").mkdir(parents=True)
        executable = app / "Contents" / "MacOS" / "fman"
        shutil.copyfile("/usr/bin/true", executable)
        executable.chmod(0o755)
        (app / "Contents" / "Info.plist").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>'
            "<key>CFBundleExecutable</key><string>fman</string>"
            "<key>CFBundleIdentifier</key><string>test.fman</string></dict></plist>")
        subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True,
                       capture_output=True, timeout=60)
        # As fbs does after PyInstaller has signed:
        (app / "Contents" / "Info.plist").write_text(
            (app / "Contents" / "Info.plist").read_text().replace("test.fman", "x.fman"))
        verify = ["codesign", "--verify", "--deep", "--strict", str(app)]
        assert subprocess.run(verify, capture_output=True).returncode != 0
        seal_ad_hoc(str(app))
        result = subprocess.run(verify, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr


def check_ci_signing():
    """sign_mac_ci.sh with the real codesign (ad hoc) and a fake notarytool."""
    if sys.platform != "darwin":
        print("CI signing check skipped (codesign needs macOS)")
        return
    with tempfile.TemporaryDirectory(prefix="fman-ci-sign-") as temporary:
        base = Path(temporary)
        app = base / "fman.app"
        (app / "Contents" / "MacOS").mkdir(parents=True)
        executable = app / "Contents" / "MacOS" / "fman"
        shutil.copyfile("/usr/bin/true", executable)
        executable.chmod(0o755)
        fake_bin = base / "bin"
        fake_bin.mkdir()
        calls = base / "xcrun-calls"
        (fake_bin / "xcrun").write_text(
            "#!/bin/bash\n"
            "echo \"$*\" >> \"$XCRUN_CALLS\"\n"
            "if [[ $1 == notarytool ]]; then "
            "echo \"{\\\"status\\\": \\\"$NOTARY_STATUS\\\"}\"; fi\n")
        (fake_bin / "xcrun").chmod(0o755)
        env = dict(os.environ, PATH=str(fake_bin) + os.pathsep + os.environ["PATH"],
                   XCRUN_CALLS=str(calls), MACOS_SIGN_IDENTITY="-",
                   MACOS_NOTARY_KEY_PATH="key.p8", MACOS_NOTARY_KEY_ID="id",
                   MACOS_NOTARY_ISSUER_ID="issuer")
        script = str(ROOT / "tools" / "sign_mac_ci.sh")
        result = subprocess.run([script, str(app)], env=dict(env, NOTARY_STATUS="Accepted"),
                                capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
        flags = subprocess.run(["codesign", "-dv", str(app)], capture_output=True,
                               text=True).stderr
        assert "runtime" in flags, flags
        submitted, stapled = calls.read_text().splitlines()
        assert submitted.startswith("notarytool submit ") and \
            submitted.split()[2].endswith("fman.zip"), submitted
        assert stapled == "stapler staple " + str(app), stapled
        calls.unlink()
        result = subprocess.run([script, str(app)], env=dict(env, NOTARY_STATUS="Invalid"),
                                capture_output=True, text=True, timeout=120)
        assert result.returncode != 0 and "Invalid" in result.stderr, result.stderr
        assert "stapler" not in calls.read_text()


def check_ci_release_destination():
    """The source tag builds assets for the existing distribution release."""
    config = configparser.ConfigParser()
    config.read(ROOT / "tools" / "release_create.ini")
    release_repo = config["GitHubRelease"]["repo"]
    workflow = (ROOT / ".github" / "workflows" / "macos.yml").read_text()
    assert f"RELEASE_REPO: {release_repo}" in workflow
    assert "tags: ['[0-9]+.[0-9]+.[0-9]+']" in workflow
    assert "github.ref_type == 'tag'" in workflow
    assert "GH_TOKEN: ${{ secrets.MACOS_RELEASE_TOKEN }}" in workflow
    assert 'gh release view "$RELEASE_TAG" --repo "$RELEASE_REPO"' in workflow
    assert '--clobber --repo "$RELEASE_REPO"' in workflow


def check_disk_image():
    """Build a disk image from a stand-in app with the real hdiutil."""
    if sys.platform != "darwin":
        print("disk image check skipped (hdiutil needs macOS)")
        return
    from build_impl.mac_dmg import create_disk_image
    with tempfile.TemporaryDirectory(prefix="fman-dmg-") as temporary:
        base = Path(temporary)
        app = base / "fman.app"
        (app / "Contents" / "MacOS").mkdir(parents=True)
        (app / "Contents" / "MacOS" / "fman").write_text("app")
        dmg = base / "out" / "fman-test.dmg"
        dmg.parent.mkdir()
        dmg.write_text("stale image from an earlier build")
        create_disk_image(str(app), str(dmg), "fman++")
        mount = base / "mount"
        mount.mkdir()
        subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse",
                        "-mountpoint", str(mount), str(dmg)], check=True,
                       capture_output=True, timeout=120)
        try:
            assert (mount / "fman.app" / "Contents" / "MacOS" / "fman").read_text() == "app"
            assert os.readlink(mount / "Applications") == "/Applications"
        finally:
            subprocess.run(["hdiutil", "detach", str(mount)], check=True,
                           capture_output=True, timeout=120)
        assert not list(dmg.parent.glob("*.staging*")), list(dmg.parent.iterdir())


if __name__ == "__main__":
    check_python_behavior()
    check_bash_scripts()
    check_ad_hoc_seal()
    check_ci_signing()
    check_ci_release_destination()
    check_disk_image()
    print("Mac release checks OK")
