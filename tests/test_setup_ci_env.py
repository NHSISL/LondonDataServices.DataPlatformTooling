import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "setup-ci-env.ps1"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")


@unittest.skipUnless(POWERSHELL, "PowerShell is required")
class CiEnvironmentTests(unittest.TestCase):
    def run_setup(self, target, variables):
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("SVC_DEV_ACCOUNT_PIPELINE_", "SVC_PID_ACCOUNT_PIPELINE_"))
        }
        env.update(variables)
        command = f". '{SCRIPT}' -Target '{target}'; Write-Output $env:SVC_DEV_ACCOUNT_PIPELINE_ACCOUNT"
        return subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
            env=env,
            capture_output=True,
            text=True,
        )

    def test_dev_populates_missing_account_without_pid_credentials(self):
        result = self.run_setup(
            "ci-dev",
            {"SVC_DEV_ACCOUNT_PIPELINE_USER": "service", "SVC_DEV_ACCOUNT_PIPELINE_PRIVATE_KEY": "dummy"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ATKJNCU-LDS_DEV", result.stdout)

    def test_dev_preserves_existing_account_and_requires_credentials(self):
        result = self.run_setup(
            "ci-dev",
            {
                "SVC_DEV_ACCOUNT_PIPELINE_ACCOUNT": "existing-account",
                "SVC_DEV_ACCOUNT_PIPELINE_USER": "service",
                "SVC_DEV_ACCOUNT_PIPELINE_PRIVATE_KEY": "dummy",
            },
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("existing-account", result.stdout)
        result = self.run_setup("ci-dev", {"SVC_DEV_ACCOUNT_PIPELINE_USER": "service"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SVC_DEV_ACCOUNT_PIPELINE_PRIVATE_KEY", result.stderr)

    def test_pid_targets_require_only_pid_credentials(self):
        credentials = {
            "SVC_PID_ACCOUNT_PIPELINE_ACCOUNT": "pid",
            "SVC_PID_ACCOUNT_PIPELINE_USER": "service",
            "SVC_PID_ACCOUNT_PIPELINE_PRIVATE_KEY": "dummy",
        }
        for target in ("ci-test", "ci-release"):
            with self.subTest(target=target):
                result = self.run_setup(target, credentials)
                self.assertEqual(result.returncode, 0, result.stderr)
                result = self.run_setup(target, {})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("SVC_PID_ACCOUNT_PIPELINE_PRIVATE_KEY", result.stderr)

    def test_wrong_python_version_fails_before_creating_venv(self):
        with tempfile.TemporaryDirectory() as directory:
            venv = Path(directory) / "ci-venv"
            env = os.environ.copy()
            env.update(
                SVC_DEV_ACCOUNT_PIPELINE_USER="service",
                SVC_DEV_ACCOUNT_PIPELINE_PRIVATE_KEY="dummy",
                TEST_VENV=str(venv),
                TEST_SCRIPT=str(SCRIPT),
            )
            command = (
                "function fakepython { $global:LASTEXITCODE=0; '0.0' }; "
                ". $env:TEST_SCRIPT -Target ci-dev -VenvDir $env:TEST_VENV -Python fakepython"
            )
            result = subprocess.run(
                [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("CI setup requires Python", result.stderr)
            self.assertFalse(venv.exists())

    def test_relative_venv_path_is_resolved_from_powershell_location(self):
        required_version = (SCRIPT.parents[1] / "PYTHON_VERSION").read_text().strip()
        if f"{sys.version_info.major}.{sys.version_info.minor}" != required_version:
            self.skipTest(f"Python {required_version} is required")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake_modules = root / "fake_modules"
            fake_modules.mkdir()
            (fake_modules / "pip.py").write_text(
                "import json, os, sys\n"
                "with open(os.environ['TEST_PIP_ARGS'], 'w') as result:\n"
                "    json.dump(sys.argv[1:], result)\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env.update(
                SVC_DEV_ACCOUNT_PIPELINE_USER="service",
                SVC_DEV_ACCOUNT_PIPELINE_PRIVATE_KEY="dummy",
                TEST_ROOT=str(root),
                TEST_SCRIPT=str(SCRIPT),
                TEST_PYTHON=sys.executable,
                TEST_PIP_ARGS=str(root / "pip_args.json"),
                PYTHONPATH=str(fake_modules),
            )
            result = subprocess.run(
                [
                    POWERSHELL,
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "Set-Location $env:TEST_ROOT; "
                    ". $env:TEST_SCRIPT -Target ci-dev -VenvDir 'relative-venv' -Python $env:TEST_PYTHON",
                ],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((root / "relative-venv" / "pyvenv.cfg").is_file())
            self.assertEqual(
                json.loads((root / "pip_args.json").read_text()),
                ["install", "-e", str(SCRIPT.parents[1])],
            )
