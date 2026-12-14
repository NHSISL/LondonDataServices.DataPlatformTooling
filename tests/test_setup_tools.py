import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

from dbt_platform_tooling import setup_tools


@unittest.skipUnless(shutil.which("git") and shutil.which("pre-commit"), "git and pre-commit are required")
class AttachPrecommitHooksTests(unittest.TestCase):
    def test_reuses_current_hooks_and_repairs_missing_hook(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = root / "repo"
            repository.mkdir()
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
            tooling = root / "tooling"
            tooling.mkdir()
            (tooling / "pre-commit-config.yaml").write_text(
                "repos:\n  - repo: local\n    hooks:\n"
                "      - id: local-check\n        name: local-check\n"
                "        entry: echo\n        language: system\n",
                encoding="utf-8",
            )
            (tooling / ".infisical.toml").touch()
            with patch.object(setup_tools, "__file__", str(tooling / "setup_tools.py")):
                setup_tools.attach_precommit_hooks(repository)
                hooks = repository / ".git" / "hooks"
                pre_commit = hooks / "pre-commit"
                commit_msg = hooks / "commit-msg"
                first_mtime = pre_commit.stat().st_mtime_ns
                second_mtime = commit_msg.stat().st_mtime_ns
                setup_tools.attach_precommit_hooks(repository)
                self.assertEqual(pre_commit.stat().st_mtime_ns, first_mtime)
                self.assertEqual(commit_msg.stat().st_mtime_ns, second_mtime)
                commit_msg.unlink()
                setup_tools.attach_precommit_hooks(repository)
                self.assertEqual(pre_commit.stat().st_mtime_ns, first_mtime)
                self.assertTrue(commit_msg.is_file())


class StaleHookTests(unittest.TestCase):
    def test_non_utf8_hook_is_treated_as_stale(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            hook = root / "pre-commit"
            hook.write_bytes(b"#!/bin/sh\n# caf\xe9 legacy hook\n")
            self.assertFalse(
                setup_tools._precommit_hook_is_current(hook, root / "config.yaml", root, "pre-commit")
            )


class UpdateInfisicalTests(unittest.TestCase):
    @patch("dbt_platform_tooling.setup_tools.subprocess.run")
    @patch("dbt_platform_tooling.setup_tools.platform.system", return_value="Windows")
    @patch("dbt_platform_tooling.setup_tools.shutil.which", return_value="infisical")
    def test_updates_on_windows(self, _which, _system, run):
        setup_tools.update_infisical()

        run.assert_called_once_with(
            [
                "winget",
                "upgrade",
                "--id",
                "infisical.infisical",
                "--exact",
                "--accept-source-agreements",
                "--accept-package-agreements",
            ],
            check=True,
        )

    @patch("dbt_platform_tooling.setup_tools.subprocess.run")
    @patch("dbt_platform_tooling.setup_tools.platform.system", return_value="Linux")
    @patch("dbt_platform_tooling.setup_tools.shutil.which", return_value="/usr/bin/infisical")
    def test_updates_on_linux(self, _which, _system, run):
        setup_tools.update_infisical()

        self.assertEqual(
            run.call_args_list,
            [
                call(["sudo", "apt-get", "update"], check=True),
                call(
                    ["sudo", "apt-get", "install", "--only-upgrade", "-y", "infisical"],
                    check=True,
                ),
            ],
        )

    @patch("dbt_platform_tooling.setup_tools.subprocess.run")
    @patch("dbt_platform_tooling.setup_tools.shutil.which", return_value=None)
    def test_skips_when_infisical_is_not_installed(self, _which, run):
        setup_tools.update_infisical()

        run.assert_not_called()

    @patch("dbt_platform_tooling.setup_tools.subprocess.run")
    @patch("dbt_platform_tooling.setup_tools.platform.system", return_value="Darwin")
    @patch("dbt_platform_tooling.setup_tools.shutil.which", return_value="/usr/local/bin/infisical")
    def test_warns_on_unsupported_operating_system(self, _which, _system, run):
        setup_tools.update_infisical()

        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
