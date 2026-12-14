#!/usr/bin/env python3
"""Exercise binary installation without network access or a Rust toolchain.

Run: python3 tests/cli/binary_install_smoke.py

Only curl and uname are fixtures. Archive extraction, SHA-256 verification,
filesystem ownership, PATH lookup, and launching installed commands are real.
"""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "scripts/install.sh"
RELEASES = "https://github.com/SMU-DIGA/optimize-anything/releases"
TARGETS = {
    ("Darwin", "arm64"): "aarch64-apple-darwin",
    ("Darwin", "x86_64"): "x86_64-apple-darwin",
    ("Linux", "x86_64"): "x86_64-unknown-linux-musl",
    ("Linux", "aarch64"): "aarch64-unknown-linux-musl",
}


class BinaryInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="oa-binary-install-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.prefix = self.directory / "installation"
        self.tools = self.directory / "tools"
        self.tools.mkdir()
        self.assets = self.directory / "assets"
        self.assets.mkdir()
        self.calls = self.directory / "curl-calls.jsonl"
        self.cargo_calls = self.directory / "cargo-called"
        self.allow_cargo = False
        self.installer = INSTALLER
        self.env = dict(os.environ)
        for name in ("BASH_ENV", "ENV", "OA_RELEASE_BASE_URL", "OA_INSTALL_PREFIX"):
            self.env.pop(name, None)
        self.env.update({
            "PATH": os.pathsep.join((str(self.tools), "/usr/bin", "/bin")),
            "OA_TEST_ASSETS": str(self.assets),
            "OA_TEST_DOWNLOADS": str(self.calls),
            "OA_TEST_CARGO_CALLED": str(self.cargo_calls),
            "OA_TEST_OS": "Darwin",
            "OA_TEST_ARCH": "arm64",
        })
        self.fixture("curl", r'''
import json, os, shutil, sys
from pathlib import Path
from urllib.parse import urlparse
args = sys.argv[1:]
url = next((arg for arg in args if arg.startswith(("https://", "file://"))), "")
with open(os.environ["OA_TEST_DOWNLOADS"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"url": url, "args": args}) + "\n")
if "--output" in args:
    output = args[args.index("--output") + 1]
elif "-o" in args:
    output = args[args.index("-o") + 1]
else:
    raise SystemExit("curl fixture expected --output: " + repr(args))
asset = Path(urlparse(url).path).name
if os.environ.get("OA_TEST_FAIL_DOWNLOAD") in (asset, "all"):
    raise SystemExit(22)
source = Path(os.environ["OA_TEST_ASSETS"]) / asset
if not source.is_file():
    raise SystemExit(22)
shutil.copyfile(source, output)
''')
        self.fixture("uname", r'''
import os, sys
if sys.argv[1:] == ["-s"]:
    print(os.environ["OA_TEST_OS"])
elif sys.argv[1:] == ["-m"]:
    print(os.environ["OA_TEST_ARCH"])
else:
    raise SystemExit("unexpected uname invocation: " + repr(sys.argv))
''')
        self.fixture("cargo", r'''
import os
from pathlib import Path
Path(os.environ["OA_TEST_CARGO_CALLED"]).write_text("unexpected Rust dependency")
raise SystemExit(91)
''')
        for target in TARGETS.values():
            self.release(target)

    def tearDown(self):
        if not self.allow_cargo:
            self.assertFalse(self.cargo_calls.exists(), "binary installation invoked Cargo")

    def fixture(self, name, body):
        path = self.tools / name
        path.write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
        path.chmod(0o755)

    def program(self, version="0.1.0"):
        return (f"#!{sys.executable}\nimport json, sys\n"
                "if sys.argv[1:] == ['--version']:\n"
                f"    print('optimize-anything {version}')\n"
                "else:\n    print(json.dumps(sys.argv[1:], ensure_ascii=False))\n").encode()

    def release(self, target="aarch64-apple-darwin", version="0.1.0", entries=None):
        archive = self.assets / f"optimize-anything-{target}.tar.gz"
        if entries is None:
            member = tarfile.TarInfo("optimize-anything")
            member.mode = 0o755
            entries = [(member, self.program(version))]
        with tarfile.open(archive, "w:gz") as package:
            for member, content in entries:
                member.size = len(content)
                package.addfile(member, io.BytesIO(content))
        self.checksum(archive)
        return archive

    def checksum(self, archive):
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        Path(str(archive) + ".sha256").write_text(f"{digest}  {archive.name}\n")

    def install(self, *arguments, default_prefix=False, success=True):
        args = [] if default_prefix else ["--prefix", str(self.prefix)]
        result = subprocess.run(
            ["/bin/bash", str(self.installer), *args, *arguments],
            cwd=self.directory, env=self.env, capture_output=True, text=True,
            timeout=15,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def downloaded_urls(self):
        if not self.calls.exists():
            return []
        return [json.loads(line)["url"] for line in self.calls.read_text().splitlines()]

    def assert_installed(self, version="0.1.0", shortcut=True):
        main = self.prefix / "bin/optimize-anything"
        self.assertTrue(main.is_symlink())
        self.assertEqual(os.readlink(main), "../lib/optimize-anything/optimize-anything")
        self.assertEqual(main.resolve(), (self.prefix / "lib/optimize-anything/optimize-anything").resolve())
        self.assertTrue(os.access(main, os.X_OK))
        actual = subprocess.run([str(main), "--version"], capture_output=True,
                                text=True, check=True, timeout=5)
        self.assertEqual(actual.stdout.strip(), f"optimize-anything {version}")
        if shortcut:
            alias = self.prefix / "bin/oa"
            self.assertTrue(alias.is_symlink())
            self.assertEqual(os.readlink(alias), "optimize-anything")

    def assert_not_installed(self):
        self.assertFalse(os.path.lexists(self.prefix / "bin/optimize-anything"))
        self.assertFalse(os.path.lexists(self.prefix / "bin/oa"))

    def test_downloaded_script_installs_and_launches_both_commands_outside_repo(self):
        self.installer = self.directory / "downloaded-installer.sh"
        self.installer.write_bytes(INSTALLER.read_bytes())
        self.env["PATH"] = str(self.prefix / "bin") + os.pathsep + self.env["PATH"]
        self.install()
        self.assert_installed()
        for name in ("optimize-anything", "oa"):
            launched = subprocess.run([name, "--demo", "production", "中文参数"],
                                      cwd=self.directory, env=self.env,
                                      capture_output=True, text=True, check=True, timeout=5)
            self.assertEqual(json.loads(launched.stdout), ["--demo", "production", "中文参数"])

    def test_local_release_uses_real_curl_tar_and_checksum(self):
        (self.tools / "curl").unlink()
        local_release = self.directory / "local release" / "latest/download"
        local_release.mkdir(parents=True)
        for asset in self.assets.iterdir():
            (local_release / asset.name).write_bytes(asset.read_bytes())
        self.env["OA_RELEASE_BASE_URL"] = (self.directory / "local release").as_uri()
        self.install()
        self.assert_installed()

    def test_explicit_source_without_other_arguments_delegates_to_cargo(self):
        self.allow_cargo = True
        self.env["CARGO_INSTALL_ROOT"] = str(self.prefix)
        self.fixture("cargo", r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
Path(os.environ["OA_TEST_CARGO_CALLED"]).write_text(json.dumps(args))
prefix = Path(args[args.index("--root") + 1])
binary = prefix / "bin/optimize-anything"
binary.parent.mkdir(parents=True, exist_ok=True)
binary.write_bytes(''' + repr(self.program()) + r''')
binary.chmod(0o755)
''')
        self.install("--source", default_prefix=True)
        args = json.loads(self.cargo_calls.read_text())
        self.assertEqual(args[0], "install")
        self.assertEqual(args[args.index("--root") + 1], str(self.prefix))
        self.assertTrue(os.access(self.prefix / "bin/optimize-anything", os.X_OK))
        self.assertEqual(self.downloaded_urls(), [])

    def test_downloaded_script_explains_source_mode_requires_checkout(self):
        self.installer = self.directory / "downloaded-installer.sh"
        self.installer.write_bytes(INSTALLER.read_bytes())
        result = self.install("--source", default_prefix=True, success=False)
        self.assertIn("install-source.sh", result.stdout + result.stderr)
        self.assertEqual(self.downloaded_urls(), [])

    def test_all_supported_platforms_select_matching_release(self):
        for index, ((system, architecture), target) in enumerate(TARGETS.items()):
            with self.subTest(system=system, architecture=architecture):
                self.prefix = self.directory / f"platform-{index}"
                self.env.update(OA_TEST_OS=system, OA_TEST_ARCH=architecture)
                self.install()
                self.assert_installed()
                asset = f"optimize-anything-{target}.tar.gz"
                self.assertIn(f"{RELEASES}/latest/download/{asset}", self.downloaded_urls())
                self.assertIn(f"{RELEASES}/latest/download/{asset}.sha256", self.downloaded_urls())

    def test_pinned_version_accepts_optional_v_prefix(self):
        for index, version in enumerate(("0.1.0", "v0.1.0")):
            with self.subTest(version=version):
                self.prefix = self.directory / f"version-{index}"
                self.install("--version", version)
                self.assert_installed()
        self.assertTrue(all("/download/v0.1.0/" in url for url in self.downloaded_urls()))

    def test_reinstallation_upgrades_owned_binary_and_preserves_links(self):
        self.env["PATH"] = str(self.prefix / "bin") + os.pathsep + self.env["PATH"]
        self.install()
        self.release(version="0.2.0")
        self.install("--version", "v0.2.0")
        self.assert_installed(version="0.2.0")

    def test_external_oa_in_path_is_preserved_without_shadowing(self):
        external = self.tools / "oa"
        external.write_text("#!/bin/sh\necho existing oa\n")
        external.chmod(0o755)
        self.env["PATH"] = str(self.prefix / "bin") + os.pathsep + self.env["PATH"]
        self.install()
        self.assert_installed(shortcut=False)
        self.assertFalse(os.path.lexists(self.prefix / "bin/oa"))
        self.assertEqual(external.read_text(), "#!/bin/sh\necho existing oa\n")

    def test_existing_shortcut_file_and_dangling_link_are_preserved(self):
        for index, is_link in enumerate((False, True)):
            with self.subTest(is_link=is_link):
                self.prefix = self.directory / f"occupied-shortcut-{index}"
                alias = self.prefix / "bin/oa"
                alias.parent.mkdir(parents=True)
                if is_link:
                    alias.symlink_to("missing-foreign-program")
                else:
                    alias.write_text("foreign non-executable file")
                self.install()
                self.assert_installed(shortcut=False)
                if is_link:
                    self.assertEqual(os.readlink(alias), "missing-foreign-program")
                else:
                    self.assertEqual(alias.read_text(), "foreign non-executable file")

    def test_foreign_canonical_command_is_not_overwritten(self):
        main = self.prefix / "bin/optimize-anything"
        main.parent.mkdir(parents=True)
        main.write_text("foreign binary")
        self.install(success=False)
        self.assertEqual(main.read_text(), "foreign binary")
        self.assertFalse(os.path.lexists(self.prefix / "bin/oa"))

    def test_foreign_canonical_symlink_is_not_followed(self):
        victim = self.directory / "foreign executable"
        victim.write_text("leave me intact")
        main = self.prefix / "bin/optimize-anything"
        main.parent.mkdir(parents=True)
        main.symlink_to(victim)
        self.install(success=False)
        self.assertEqual(victim.read_text(), "leave me intact")
        self.assertEqual(os.readlink(main), str(victim))

    def test_managed_target_directory_is_not_mistaken_for_an_upgradable_binary(self):
        for index, is_link in enumerate((False, True)):
            with self.subTest(is_link=is_link):
                self.prefix = self.directory / f"managed-target-{index}"
                main = self.prefix / "bin/optimize-anything"
                target = self.prefix / "lib/optimize-anything/optimize-anything"
                main.parent.mkdir(parents=True)
                target.parent.mkdir(parents=True)
                directory = self.directory / "foreign-directory" if is_link else target
                directory.mkdir()
                if is_link:
                    target.symlink_to(directory)
                marker = directory / "foreign-data"
                marker.write_text("preserve directory contents")
                main.symlink_to("../lib/optimize-anything/optimize-anything")
                self.install(success=False)
                self.assertEqual(list(directory.iterdir()), [marker])
                self.assertEqual(marker.read_text(), "preserve directory contents")
                if is_link:
                    self.assertEqual(os.readlink(target), str(directory))
                self.assertFalse(os.path.lexists(self.prefix / "bin/oa"))

    def test_no_shortcut_and_custom_default_prefix(self):
        self.env["OA_INSTALL_PREFIX"] = str(self.prefix)
        self.install("--no-shortcut", default_prefix=True)
        self.assert_installed(shortcut=False)
        self.assertFalse(os.path.lexists(self.prefix / "bin/oa"))

    def test_path_instruction_handles_spaces_and_quotes(self):
        self.prefix = self.directory / "owner's install folder"
        result = self.install()
        self.assert_installed()
        commands = [line.strip() for line in (result.stdout + result.stderr).splitlines()
                    if line.strip().startswith("export PATH=")]
        self.assertEqual(len(commands), 1, result.stdout + result.stderr)
        located = subprocess.run(["/bin/bash", "-c", commands[0] + "\ncommand -v optimize-anything"],
                                 cwd=self.directory, env=self.env, capture_output=True,
                                 text=True, check=True, timeout=5)
        self.assertEqual(Path(located.stdout.strip()), self.prefix / "bin/optimize-anything")

    def test_bad_checksum_does_not_change_existing_installation(self):
        self.install()
        main = self.prefix / "lib/optimize-anything/optimize-anything"
        original = main.read_bytes()
        archive = self.release(version="0.2.0")
        Path(str(archive) + ".sha256").write_text("0" * 64 + "  " + archive.name + "\n")
        self.install(success=False)
        self.assertEqual(main.read_bytes(), original)
        self.assert_installed()

    def test_missing_archive_or_checksum_does_not_install(self):
        asset = "optimize-anything-aarch64-apple-darwin.tar.gz"
        for missing in (asset, asset + ".sha256"):
            with self.subTest(missing=missing):
                self.env["OA_TEST_FAIL_DOWNLOAD"] = missing
                self.install(success=False)
                self.assert_not_installed()

    def test_malformed_checksum_is_rejected(self):
        checksum = self.assets / "optimize-anything-aarch64-apple-darwin.tar.gz.sha256"
        checksum.write_text("not a sha256 manifest\n")
        self.install(success=False)
        self.assert_not_installed()

    def test_unsafe_archives_are_rejected_before_installing(self):
        unsafe = []
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
            member = tarfile.TarInfo("optimize-anything")
            member.type = kind
            member.linkname = "../outside"
            unsafe.append([(member, b"")])
        traversal = tarfile.TarInfo("../escaped")
        unsafe.append([(traversal, b"must not escape")])
        regular = tarfile.TarInfo("optimize-anything")
        regular.mode = 0o755
        extra = tarfile.TarInfo("unexpected-file")
        unsafe.append([(regular, self.program()), (extra, b"extra payload")])
        directory = tarfile.TarInfo("optimize-anything")
        directory.type = tarfile.DIRTYPE
        unsafe.append([(directory, b"")])
        for index, entries in enumerate(unsafe):
            with self.subTest(archive=index):
                self.release(entries=entries)
                self.install(success=False)
                self.assert_not_installed()
        self.assertFalse((self.directory / "escaped").exists())

    def test_unsupported_platform_fails_without_downloading(self):
        self.env.update(OA_TEST_OS="Linux", OA_TEST_ARCH="riscv64")
        self.install(success=False)
        self.assertEqual(self.downloaded_urls(), [])
        self.assert_not_installed()

    def test_help_and_invalid_arguments_do_not_download(self):
        help_result = self.install("--help", default_prefix=True)
        self.assertIn("--version", help_result.stdout)
        for arguments in (("--unknown",), ("--prefix",), ("--version",),
                          ("--version", "../../escape")):
            with self.subTest(arguments=arguments):
                self.install(*arguments, default_prefix=True, success=False)
        self.assertEqual(self.downloaded_urls(), [])
        self.assert_not_installed()


if __name__ == "__main__":
    unittest.main(verbosity=2)
