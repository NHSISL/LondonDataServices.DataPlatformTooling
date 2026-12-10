import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dbt_platform_tooling import check_dev_env


class CheckDevEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "tooling"\ndependencies = ["example>=2"]\n'
            '[project.optional-dependencies]\ndev = ["pytest"]\n'
            '[project.scripts]\ntooling = "tooling:main"\n',
            encoding="utf-8",
        )
        self.scripts = self.root / "scripts"
        self.scripts.mkdir()
        suffix = ".exe" if check_dev_env.sys.platform == "win32" else ""
        (self.scripts / f"tooling{suffix}").touch()
        self.distribution = SimpleNamespace(
            read_text=lambda name: json.dumps({"dir_info": {"editable": True}, "url": self.root.as_uri()}),
            entry_points=[SimpleNamespace(group="console_scripts", name="tooling", value="tooling:main")],
        )
        self.distribution_patch = patch.object(
            check_dev_env.metadata, "distribution", return_value=self.distribution
        )
        self.version_patch = patch.object(check_dev_env.metadata, "version", return_value="2.0")
        self.scripts_patch = patch.object(check_dev_env.sysconfig, "get_path", return_value=str(self.scripts))
        self.pip_patch = patch.object(check_dev_env.subprocess, "run", return_value=SimpleNamespace(returncode=0))
        for item in (self.distribution_patch, self.version_patch, self.scripts_patch, self.pip_patch):
            item.start()
            self.addCleanup(item.stop)

    def test_complete_environment_is_reused(self):
        self.assertTrue(check_dev_env.check(self.root))

    def test_missing_or_outdated_requirement_needs_installation(self):
        with patch.object(check_dev_env.metadata, "version", return_value="1.0"):
            self.assertFalse(check_dev_env.check(self.root))
        with patch.object(
            check_dev_env.metadata, "version",
            side_effect=check_dev_env.metadata.PackageNotFoundError("pytest"),
        ):
            self.assertFalse(check_dev_env.check(self.root))

    def test_other_editable_checkout_and_missing_entrypoint_need_installation(self):
        self.distribution.read_text = lambda name: json.dumps(
            {"dir_info": {"editable": True}, "url": self.root.parent.as_uri()}
        )
        self.assertFalse(check_dev_env.check(self.root))
        self.distribution.read_text = lambda name: json.dumps(
            {"dir_info": {"editable": True}, "url": self.root.as_uri()}
        )
        self.distribution.entry_points = []
        self.assertFalse(check_dev_env.check(self.root))

    def test_broken_transitive_dependency_needs_installation(self):
        with patch.object(
            check_dev_env.subprocess, "run",
            return_value=SimpleNamespace(returncode=1, stdout="broken", stderr=""),
        ):
            self.assertFalse(check_dev_env.check(self.root))
