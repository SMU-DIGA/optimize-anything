#!/usr/bin/env python3
"""Source installer regression tests without changes to a user's PATH.

Run: python3 tests/cli/install_smoke.py

A temporary Cargo stand-in exercises the actual installer, command discovery,
and filesystem collision handling. CLI behavior is covered by the Rust tests.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "scripts/install-source.sh"


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="oa-install-test-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.prefix = self.directory / "installation"
        self.tools = self.directory / "tools"
        self.tools.mkdir()
        self.calls = self.directory / "cargo-calls.jsonl"
        self.env = dict(os.environ)
        for name in ("CARGO_HOME", "CARGO_INSTALL_ROOT", "BASH_ENV", "ENV"):
            self.env.pop(name, None)
        self.env.update({
            "PATH": os.pathsep.join((str(self.tools), "/usr/bin", "/bin")),
            "CARGO_HOME": str(self.directory / "cargo-home"),
            "OA_INSTALL_TEST_CALLS": str(self.calls),
        })
        cargo = self.tools / "cargo"
        cargo.write_text(f"#!{sys.executable}\n" + r'''
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
with open(os.environ["OA_INSTALL_TEST_CALLS"], "a", encoding="utf-8") as output:
    output.write(json.dumps(args) + "\n")
if os.environ.get("OA_INSTALL_TEST_FAIL") == "1":
    print("fixture Cargo installation failed", file=sys.stderr)
    sys.exit(37)
if not args or args[0] != "install" or "--root" not in args:
    raise SystemExit("unexpected Cargo invocation: " + repr(args))
prefix = Path(args[args.index("--root") + 1])
destination = prefix / "bin" / "optimize-anything"
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_text("#!" + sys.executable + "\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
destination.chmod(0o755)
''', encoding="utf-8")
        cargo.chmod(0o755)

    def install(self, *arguments, default_prefix=False, success=True):
        args = [] if default_prefix else ["--prefix", str(self.prefix)]
        result = subprocess.run(
            ["/bin/bash", str(INSTALLER), *args, *arguments],
            cwd=self.directory, env=self.env, capture_output=True,
            text=True, timeout=15,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def cargo_calls(self):
        if not self.calls.exists():
            return []
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def assert_canonical_install(self, prefix=None):
        prefix = prefix or self.prefix
        self.assertTrue(os.access(prefix / "bin/optimize-anything", os.X_OK))
        calls = self.cargo_calls()
        self.assertTrue(calls)
        for args in calls:
            self.assertEqual(args[0], "install")
            self.assertIn("--locked", args)
            self.assertNotIn("--force", args)
            self.assertEqual(args[args.index("--bin") + 1], "optimize-anything")
            self.assertEqual(Path(args[args.index("--path") + 1]).resolve(),
                             ROOT / "crates/optimize-cli")
            self.assertEqual(Path(args[args.index("--root") + 1]).resolve(),
                             prefix.resolve())

    def assert_shortcut(self):
        shortcut = self.prefix / "bin/oa"
        self.assertTrue(shortcut.is_symlink())
        self.assertEqual(os.readlink(shortcut), "optimize-anything")
        self.assertTrue(shortcut.is_file())

    def test_fresh_install_launches_both_names_from_another_directory(self):
        self.env["PATH"] = str(self.prefix / "bin") + os.pathsep + self.env["PATH"]
        self.install()
        self.assert_canonical_install()
        self.assert_shortcut()
        for name in ("optimize-anything", "oa"):
            result = subprocess.run(
                [name, "--demo", "production", "中文参数"],
                cwd=self.directory, env=self.env, capture_output=True,
                text=True, timeout=5, check=True,
            )
            self.assertEqual(json.loads(result.stdout),
                             ["--demo", "production", "中文参数"])

    def test_existing_path_command_is_not_shadowed(self):
        external = self.tools / "oa"
        content = "#!/bin/sh\nprintf 'another command\\n'\n"
        external.write_text(content)
        external.chmod(0o755)
        # Even when the installation directory would precede the other command,
        # installing must not introduce a new executable that shadows it.
        self.env["PATH"] = str(self.prefix / "bin") + os.pathsep + self.env["PATH"]
        result = self.install()
        self.assert_canonical_install()
        self.assertFalse(os.path.lexists(self.prefix / "bin/oa"))
        self.assertEqual(external.read_text(), content)
        self.assertIn("oa", result.stdout + result.stderr)

    def test_existing_destination_file_is_preserved_outside_path(self):
        shortcut = self.prefix / "bin/oa"
        shortcut.parent.mkdir(parents=True)
        shortcut.write_text("not even executable; still belongs to someone else")
        self.install()
        self.assert_canonical_install()
        self.assertFalse(shortcut.is_symlink())
        self.assertEqual(shortcut.read_text(),
                         "not even executable; still belongs to someone else")

    def test_dangling_destination_symlink_is_preserved(self):
        shortcut = self.prefix / "bin/oa"
        shortcut.parent.mkdir(parents=True)
        shortcut.symlink_to("missing-other-program")
        self.install()
        self.assert_canonical_install()
        self.assertTrue(shortcut.is_symlink())
        self.assertEqual(os.readlink(shortcut), "missing-other-program")

    def test_owned_shortcut_survives_reinstallation(self):
        self.env["PATH"] = str(self.prefix / "bin") + os.pathsep + self.env["PATH"]
        self.install()
        self.install()
        self.assert_canonical_install()
        self.assert_shortcut()
        self.assertEqual(len(self.cargo_calls()), 2)

    def test_no_shortcut_installs_only_canonical_command(self):
        self.install("--no-shortcut")
        self.assert_canonical_install()
        self.assertFalse(os.path.lexists(self.prefix / "bin/oa"))

    def test_path_instruction_handles_spaces_and_quotes(self):
        self.prefix = self.directory / "owner's installation folder"
        result = self.install()
        self.assert_canonical_install()
        self.assert_shortcut()
        instructions = [line.strip() for line in (result.stdout + result.stderr).splitlines()
                        if line.strip().startswith("export PATH=")]
        self.assertEqual(len(instructions), 1, result.stdout + result.stderr)
        check = subprocess.run(
            ["/bin/bash", "-c", instructions[0] + "\ncommand -v optimize-anything"],
            cwd=self.directory, env=self.env, capture_output=True, text=True,
            timeout=5, check=True,
        )
        self.assertEqual(Path(check.stdout.strip()), self.prefix / "bin/optimize-anything")

    def test_failed_cargo_does_not_create_a_shortcut(self):
        self.env["OA_INSTALL_TEST_FAIL"] = "1"
        self.install(success=False)
        self.assertFalse(os.path.lexists(self.prefix / "bin/oa"))

    def test_help_does_not_invoke_cargo(self):
        result = self.install("--help", default_prefix=True)
        self.assertIn("--prefix", result.stdout)
        self.assertIn("--no-shortcut", result.stdout)
        self.assertEqual(self.cargo_calls(), [])

    def test_invalid_arguments_do_not_invoke_cargo(self):
        for arguments in (("--unknown",), ("--prefix",), ("--prefix", "")):
            with self.subTest(arguments=arguments):
                self.install(*arguments, default_prefix=True, success=False)
        self.assertEqual(self.cargo_calls(), [])

    def test_default_prefix_respects_cargo_home(self):
        self.install(default_prefix=True)
        self.assert_canonical_install(Path(self.env["CARGO_HOME"]))

    def test_cargo_install_root_takes_precedence(self):
        prefix = self.directory / "explicit cargo root"
        self.env["CARGO_INSTALL_ROOT"] = str(prefix)
        self.install(default_prefix=True)
        self.assert_canonical_install(prefix)


if __name__ == "__main__":
    unittest.main(verbosity=2)
