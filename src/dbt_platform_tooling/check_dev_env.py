"""Check whether the shared development environment matches the tooling project."""

import json
import subprocess
import sys
import sysconfig
import tomllib
from importlib import metadata
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname


def check(tooling_root: Path) -> bool:
    try:
        from packaging.requirements import Requirement
    except ModuleNotFoundError:
        print("Development dependencies are not installed.")
        return False

    project = tomllib.loads((tooling_root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    try:
        tooling = metadata.distribution(project["name"])
        direct_url = json.loads(tooling.read_text("direct_url.json") or "{}")
        url = urlparse(direct_url.get("url", ""))
        if (
            not direct_url.get("dir_info", {}).get("editable")
            or url.scheme != "file"
            or Path(url2pathname(url.path)).resolve() != tooling_root.resolve()
        ):
            print("The editable platform tooling installation is missing or points elsewhere.")
            return False

        requirements = project["dependencies"] + project.get("optional-dependencies", {}).get("dev", [])
        for value in requirements:
            requirement = Requirement(value)
            if requirement.marker and not requirement.marker.evaluate({"extra": "dev"}):
                continue
            installed = metadata.version(requirement.name)
            if installed not in requirement.specifier:
                print(f"Development dependency {requirement} is not satisfied.")
                return False

        scripts = {entry.name: entry.value for entry in tooling.entry_points if entry.group == "console_scripts"}
        scripts_dir = Path(sysconfig.get_path("scripts"))
        for name, value in project.get("scripts", {}).items():
            filename = f"{name}.exe" if sys.platform == "win32" else name
            if scripts.get(name) != value or not (scripts_dir / filename).is_file():
                print(f"Development command {name} is missing or outdated.")
                return False
    except metadata.PackageNotFoundError as error:
        print(f"Development dependency is missing: {error.name}")
        return False

    result = subprocess.run([sys.executable, "-m", "pip", "check"], capture_output=True, text=True)
    if result.returncode:
        print(result.stdout or result.stderr)
        return False
    print("Development dependencies are already installed.")
    return True


if __name__ == "__main__":
    raise SystemExit(0 if check(Path(sys.argv[1])) else 2)
