import sys
from pathlib import Path


def bin_dir(venv):
    return Path(venv) / ("Scripts" if sys.platform == "win32" else "bin")


def exe(venv, name):
    return bin_dir(venv) / (f"{name}.exe" if sys.platform == "win32" else name)
