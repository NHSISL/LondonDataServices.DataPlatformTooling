import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from venv_layout import bin_dir, exe


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "setup-dev-env.ps1"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")


@unittest.skipUnless(POWERSHELL, "PowerShell is required")
class DeveloperSetupTests(unittest.TestCase):
    def test_repairs_missing_dependencies_once_and_reuses_snowflake_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(os.path.realpath(directory))
            tooling = root / "tooling"
            scripts = tooling / "scripts"
            scripts.mkdir(parents=True)
            shutil.copyfile(SCRIPT, scripts / SCRIPT.name)
            shutil.copyfile(SCRIPT.with_name("venv-layout.ps1"), scripts / "venv-layout.ps1")
            (tooling / "PYTHON_VERSION").write_text(
                f"{sys.version_info.major}.{sys.version_info.minor}\n", encoding="utf-8"
            )
            (scripts / "use-platform-venv.ps1").write_text(
                "param([string]$VenvDir)\n. (Join-Path $PSScriptRoot 'venv-layout.ps1')\n"
                "$venvPython = (Get-VenvLayout $VenvDir).Python\n",
                encoding="utf-8",
            )
            venv = root / "venv"
            subprocess.run(
                [sys.executable, "-m", "venv", "--without-pip", str(venv)],
                check=True, capture_output=True, text=True,
            )
            venv_scripts = bin_dir(venv)
            hook_command = exe(venv, "attach-precommit-hooks")
            checker = tooling / "src" / "dbt_platform_tooling" / "check_dev_env.py"
            checker.parent.mkdir(parents=True)
            checker.write_text(
                "import os, pathlib, sys\n"
                "with open(os.environ['TEST_LOG'], 'a') as log: log.write('check\\n')\n"
                "sys.exit(0 if pathlib.Path(os.environ['TEST_READY']).exists() else 2)\n",
                encoding="utf-8",
            )
            fake_modules = root / "fake_modules"
            fake_modules.mkdir()
            (fake_modules / "pip.py").write_text(
                "import os, pathlib\n"
                "with open(os.environ['TEST_LOG'], 'a') as log: log.write('install\\n')\n"
                "pathlib.Path(os.environ['TEST_READY']).touch()\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env.update(
                TEST_SCRIPT=str(scripts / SCRIPT.name),
                TEST_VENV=str(venv_scripts.parent),
                TEST_HOOKS=str(hook_command),
                TEST_LOG=str(root / "events.txt"),
                TEST_READY=str(root / "ready"),
                DBT_SNOWFLAKE_USER="developer",
                DBT_DEV_SUFFIX="DEV",
                PYTHONPATH=str(fake_modules),
            )
            if sys.platform == "win32":
                hook_stub = r"""Set-Item -Path ("function:" + $env:TEST_HOOKS) -Value {
                    Add-Content $env:TEST_LOG 'hooks'
                    $global:LASTEXITCODE = 0
                }"""
            else:
                hook_command.write_text('#!/bin/sh\necho hooks >> "$TEST_LOG"\n', encoding="utf-8")
                hook_command.chmod(0o755)
                hook_stub = ""
            command = f"""
                $ErrorActionPreference = 'Stop'
                function infisical {{}}
                {hook_stub}
                . $env:TEST_SCRIPT -VenvDir $env:TEST_VENV -UseExisting
                . $env:TEST_SCRIPT -VenvDir $env:TEST_VENV -UseExisting
            """
            result = subprocess.run(
                [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", command],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                (root / "events.txt").read_text().splitlines(),
                ["check", "install", "check", "hooks", "check", "hooks"],
            )
