import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from venv_layout import bin_dir, exe


ROOT_SCRIPT = Path(__file__).resolve().parents[2] / "setup.ps1"
PROJECT_HELPER = Path(__file__).resolve().parents[1] / "scripts" / "setup-project-dev.ps1"
PROJECT_SCRIPT = ROOT_SCRIPT.parent / "LondonDataServices.Transform.TPP_OLIDS" / "setup.ps1"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")


@unittest.skipUnless(POWERSHELL, "PowerShell is required")
@unittest.skipUnless(ROOT_SCRIPT.is_file(), "Platform root setup script is unavailable")
class PlatformBootstrapTests(unittest.TestCase):
    def run_setup(self, dirty, missing=False, dot_sourced=True, real_venv=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(os.path.realpath(directory))
            shutil.copyfile(ROOT_SCRIPT, root / "setup.ps1")
            scripts = root / "LondonDataServices.DataPlatformTooling" / "scripts"
            scripts.mkdir(parents=True)
            (scripts / "setup-dev-env.ps1").write_text(
                "param([string]$VenvDir)\n"
                "if (-not [System.IO.Path]::IsPathRooted($VenvDir)) "
                "{ $VenvDir = Join-Path (Split-Path (Split-Path $PSScriptRoot)) $VenvDir }\n"
                "$env:DBT_SNOWFLAKE_USER = 'test-user'\n"
                "$env:DBT_DEV_SUFFIX = 'TEST'\n"
                "Write-Output 'DEV_SETUP'\n", encoding="utf-8"
            )
            venv_scripts = bin_dir(root / "custom-venv")
            if real_venv:
                subprocess.run(
                    [sys.executable, "-m", "venv", "--without-pip", str(root / "custom-venv")],
                    check=True, capture_output=True, text=True,
                )
            else:
                venv_scripts.mkdir(parents=True)
                (venv_scripts / "Activate.ps1").write_text(
                    "$env:VIRTUAL_ENV = Split-Path $PSScriptRoot\n"
                    "function deactivate { 'DEACTIVATED' }\n",
                    encoding="utf-8",
                )
            env = os.environ.copy()
            env.pop("VIRTUAL_ENV", None)
            env.update(TEST_ROOT=str(root), TEST_DIRTY=str(dirty), TEST_MISSING=str(missing))
            command = (
                "$ErrorActionPreference='Stop'; "
                "function git { "
                "Write-Host 'GIT_CALLED'; "
                "$global:LASTEXITCODE=0; "
                "if ($args[0] -eq 'status' -and $env:TEST_DIRTY -eq 'True') { ' M file' }; "
                "if ($args[0] -eq 'submodule' -and $args[1] -eq 'status' "
                "-and $env:TEST_MISSING -eq 'True') { '-missing submodule' }; "
                "if ($args[0] -eq 'submodule' -and $args[1] -eq 'update') { 'SUBMODULE_UPDATE' } "
                "}; "
                f"{'.' if dot_sourced else '&'} (Join-Path $env:TEST_ROOT 'setup.ps1') "
                "-VenvDir 'custom-venv'; "
                "Write-Output \"VENV_MATCH=$($env:VIRTUAL_ENV -eq "
                "(Resolve-Path (Join-Path $env:TEST_ROOT 'custom-venv')).ProviderPath)\"; "
                "Write-Output \"USER=$env:DBT_SNOWFLAKE_USER\"; "
                "Write-Output \"SUFFIX=$env:DBT_DEV_SUFFIX\"; "
                "if (Get-Command deactivate -ErrorAction SilentlyContinue) { 'DEACTIVATE_AVAILABLE' }"
            )
            return subprocess.run(
                [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                env=env,
                capture_output=True,
                text=True,
            )

    def test_dirty_checkout_skips_updates_but_runs_developer_setup(self):
        result = self.run_setup(dirty=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("SUBMODULE_UPDATE", result.stdout)
        self.assertIn("DEV_SETUP", result.stdout)

    def test_dirty_checkout_with_missing_submodule_fails(self):
        result = self.run_setup(dirty=True, missing=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("required submodule is not initialised", result.stderr)
        self.assertNotIn("DEV_SETUP", result.stdout)

    def test_clean_checkout_updates_submodules(self):
        result = self.run_setup(dirty=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SUBMODULE_UPDATE", result.stdout)
        self.assertIn("DEV_SETUP", result.stdout)

    def test_dot_sourced_setup_activates_and_exposes_developer_variables(self):
        result = self.run_setup(dirty=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("VENV_MATCH=True", result.stdout)
        self.assertIn("USER=test-user", result.stdout)
        self.assertIn("SUFFIX=TEST", result.stdout)
        self.assertIn("DEACTIVATE_AVAILABLE", result.stdout)

    def test_dot_sourced_setup_uses_real_venv_activation(self):
        result = self.run_setup(dirty=False, real_venv=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("VENV_MATCH=True", result.stdout)
        self.assertIn("DEACTIVATE_AVAILABLE", result.stdout)

    def test_normal_setup_exits_before_doing_setup(self):
        result = self.run_setup(dirty=False, dot_sourced=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(r". .\setup.ps1", result.stderr)
        self.assertNotIn("GIT_CALLED", result.stdout)
        self.assertNotIn("DEV_SETUP", result.stdout)
        self.assertNotIn("DEACTIVATE_AVAILABLE", result.stdout)


@unittest.skipUnless(POWERSHELL, "PowerShell is required")
class ProjectBootstrapTests(unittest.TestCase):
    def run_setup(self, existing):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scripts = root / "LondonDataServices.DataPlatformTooling" / "scripts"
            scripts.mkdir(parents=True)
            for helper in (PROJECT_HELPER, PROJECT_HELPER.with_name("venv-layout.ps1")):
                shutil.copyfile(helper, scripts / helper.name)
            (root / "setup.ps1").write_text(
                "param([string]$VenvDir,[switch]$NoActivate)\n"
                "if (-not $NoActivate) { throw 'Unexpected activation' }\n"
                "Write-Output 'PLATFORM_BOOTSTRAP'\n", encoding="utf-8"
            )
            (scripts / "setup-dev-env.ps1").write_text(
                "param([string]$VenvDir,[switch]$UseExisting)\nWrite-Output 'DEV_REUSE'\n",
                encoding="utf-8",
            )
            (scripts / "use-platform-venv.ps1").write_text(
                "param([string]$VenvDir)\nWrite-Output 'VENV_VALIDATION'\n", encoding="utf-8"
            )
            venv = root / "venv"
            if existing:
                venv_scripts = bin_dir(venv)
                venv_scripts.mkdir(parents=True)
                for name in (exe(venv, "python").name, exe(venv, "dbt").name, "Activate.ps1"):
                    (venv_scripts / name).touch()
            env = os.environ.copy()
            env.update(TEST_HELPER=str(scripts / PROJECT_HELPER.name), TEST_VENV=str(venv))
            return subprocess.run(
                [
                    POWERSHELL,
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    ". $env:TEST_HELPER -VenvDir $env:TEST_VENV",
                ],
                env=env,
                capture_output=True,
                text=True,
            )

    def test_missing_venv_bootstraps_platform(self):
        result = self.run_setup(existing=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PLATFORM_BOOTSTRAP", result.stdout)
        self.assertIn("VENV_VALIDATION", result.stdout)
        self.assertNotIn("DEV_REUSE", result.stdout)

    def test_existing_venv_uses_developer_setup(self):
        result = self.run_setup(existing=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DEV_REUSE", result.stdout)
        self.assertIn("VENV_VALIDATION", result.stdout)
        self.assertNotIn("PLATFORM_BOOTSTRAP", result.stdout)

    @unittest.skipUnless(PROJECT_SCRIPT.is_file(), "Project setup script is unavailable")
    def test_standalone_project_warns_without_bootstrapping(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "setup.ps1"
            shutil.copyfile(PROJECT_SCRIPT, script)
            env = os.environ.copy()
            env["TEST_PROJECT_SETUP"] = str(script)
            result = subprocess.run(
                [
                    POWERSHELL,
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "function git { $global:LASTEXITCODE=0 }; . $env:TEST_PROJECT_SETUP",
                ],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("not a platform submodule", result.stdout)
