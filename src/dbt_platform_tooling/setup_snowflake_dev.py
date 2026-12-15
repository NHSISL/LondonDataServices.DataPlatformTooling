"""Configure Windows user environment variables for Snowflake development."""

import os
import re
import sys


VARIABLES = {
    "DBT_SNOWFLAKE_USER": "Snowflake username",
    "DBT_DEV_SUFFIX": "Personal database suffix (letters, digits and underscores)",
}


def configure(environ: dict[str, str], read_user, write_user, prompt=input) -> None:
    for name, label in VARIABLES.items():
        value = environ.get(name)
        if not value or not value.strip():
            value = read_user(name)
        if value and not value.strip():
            value = None
        if not value:
            while True:
                value = prompt(f"{label}: ").strip()
                if not value:
                    print(f"{name} must not be empty. Please try again.")
                elif name == "DBT_DEV_SUFFIX" and not re.fullmatch(r"[A-Za-z0-9_]+", value):
                    print("Use only letters, digits and underscores. Please try again.")
                else:
                    break
            write_user(name, value)
        elif name == "DBT_DEV_SUFFIX" and not re.fullmatch(r"[A-Za-z0-9_]+", value):
            raise ValueError("DBT_DEV_SUFFIX must contain only letters, digits and underscores")


def main() -> int:
    if sys.platform != "win32":
        print("Developer environment setup currently requires Windows.", file=sys.stderr)
        return 1

    import winreg

    def read_user(name: str) -> str | None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                value, _ = winreg.QueryValueEx(key, name)
        except FileNotFoundError:
            return None
        return value

    def write_user(name: str, value: str) -> None:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    try:
        configure(os.environ, read_user, write_user)
    except (EOFError, KeyboardInterrupt, OSError, ValueError) as error:
        print(f"Developer environment setup failed: {error}", file=sys.stderr)
        return 1
    print("Developer environment configured. Other applications may need a new Windows session.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
