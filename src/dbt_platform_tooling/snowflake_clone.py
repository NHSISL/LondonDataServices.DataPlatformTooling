"""Create and destroy personal Snowflake zero-copy clones from a dbt project's profile."""

import argparse
import base64
import os
import re
import sys
from pathlib import Path

import jinja2
import yaml

DEV_PREFIX = "Z_DEV_"
CI_PREFIX = "Z_CI_"
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")


def _env_var(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise ValueError(f"Environment variable {name} is not set")
    return value


def render(value, environ_lookup=_env_var):
    """Render dbt's Jinja env_var() calls in a profile value."""
    if not isinstance(value, str) or "{{" not in value:
        return value
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    return env.from_string(value).render(env_var=environ_lookup)


def find_profile_name(project_dir: Path) -> str:
    project_file = project_dir / "dbt_project.yml"
    if not project_file.is_file():
        raise ValueError(f"dbt_project.yml not found in {project_dir}; run from a dbt project or use --project-dir")
    name = (yaml.safe_load(project_file.read_text(encoding="utf-8")) or {}).get("profile")
    if not name:
        raise ValueError(f"No 'profile' is set in {project_file}")
    return render(name)


def find_profiles_file(project_dir: Path, profiles_dir: Path | None) -> Path:
    if profiles_dir is None and os.environ.get("DBT_PROFILES_DIR"):
        profiles_dir = Path(os.environ["DBT_PROFILES_DIR"])
    candidates = [profiles_dir] if profiles_dir else [project_dir, Path.home() / ".dbt"]
    for directory in candidates:
        path = directory / "profiles.yml"
        if path.is_file():
            return path
    raise ValueError("profiles.yml not found; use --profiles-dir")


def load_outputs(project_dir: Path, profiles_dir: Path | None) -> dict:
    profile_name = find_profile_name(project_dir)
    profiles = yaml.safe_load(find_profiles_file(project_dir, profiles_dir).read_text(encoding="utf-8")) or {}
    try:
        return profiles[profile_name]["outputs"]
    except (KeyError, TypeError):
        raise ValueError(f"Profile '{profile_name}' with outputs not found in profiles.yml") from None


def _identifier(value: str, label: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError(f"{label} '{value}' is not a simple Snowflake identifier")
    return value.upper()


def resolve(outputs: dict, target: str, lookup=_env_var) -> dict:
    """Return connection details, clone database and source database for a target.

    The clone is the target's own database. The source is the matching cd-<name> output's
    database (the original). dev targets must clone into Z_DEV_ databases and use browser
    SSO; ci-* targets must clone into Z_CI_ databases and use the profile's key pair.
    """
    config = outputs.get(target)
    if not config or config.get("type") != "snowflake":
        raise ValueError(f"Target '{target}' is not a Snowflake output in the profile")
    is_ci = target.startswith("ci-")
    prefix = CI_PREFIX if is_ci else DEV_PREFIX
    source_target = f"cd-{target.removeprefix('ci-')}"

    source_config = outputs.get(source_target)
    if not source_config or "database" not in source_config:
        raise ValueError(f"Source output '{source_target}' with a database was not found in the profile")
    clone = _identifier(render(config["database"], lookup), "Clone database")
    source = _identifier(render(source_config["database"], lookup), "Source database")
    if not clone.startswith(prefix):
        raise ValueError(f"Refusing to use '{clone}': clone databases for '{target}' must start with {prefix}")
    if clone == source:
        raise ValueError("Clone and source databases are identical")

    connection = {"account": render(config["account"], lookup), "user": render(config["user"], lookup)}
    for key in ("role", "warehouse"):
        if key in config:
            connection[key] = render(config[key], lookup)
    if is_ci:
        connection["private_key"] = _private_key_der(render(config["private_key"], lookup))
    else:
        connection["authenticator"] = "externalbrowser"
    return {"connection": connection, "clone": clone, "source": source}


def _private_key_der(value: str) -> bytes:
    from cryptography.hazmat.primitives import serialization

    if "-----BEGIN" in value:
        pem = value.replace("\\n", "\n").encode()
        key = serialization.load_pem_private_key(pem, password=None)
    else:
        try:
            key = serialization.load_der_private_key(base64.b64decode("".join(value.split()), validate=True), password=None)
        except ValueError as error:
            raise ValueError("private_key must be a PEM key or a base64-encoded DER key") from error
    return key.private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def _connect(connection: dict):
    import snowflake.connector

    return snowflake.connector.connect(**connection)

def create_statement(clone: str, source: str) -> str:
    return f'CREATE OR REPLACE DATABASE "{clone}" CLONE "{source}"'


def destroy_statement(clone: str) -> str:
    return f'DROP DATABASE IF EXISTS "{clone}"'


def _parser(description: str, confirm: bool = False) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("target", help="dbt output name, e.g. dev")
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    parser.add_argument("--profiles-dir", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Print the SQL without running it")
    if confirm:
        parser.add_argument("--yes", action="store_true", help="Skip the confirmation prompt")
    return parser


def _run(args, statement_for, confirmation=None) -> int:
    try:
        details = resolve(load_outputs(args.project_dir, args.profiles_dir), args.target)
    except (ValueError, OSError, yaml.YAMLError, jinja2.TemplateError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    statement = statement_for(details)
    print(f"Account: {details['connection']['account']}  User: {details['connection']['user']}")
    print(statement)
    if args.dry_run:
        return 0
    if confirmation and not args.yes:
        if input(confirmation(details) + " Type 'yes' to continue: ").strip().lower() != "yes":
            print("Cancelled.")
            return 1

    connection = _connect(details["connection"])
    try:
        connection.cursor().execute(statement)
    finally:
        connection.close()
    print("Done.")
    return 0


def create_main(argv=None) -> int:
    args = _parser("Create (or replace) a zero-copy clone: Z_DEV_ for developer targets, Z_CI_ for ci-* targets, cloned from the cd-* original.").parse_args(argv)
    return _run(args, lambda d: create_statement(d["clone"], d["source"]))


def destroy_main(argv=None) -> int:
    args = _parser("Drop the personal clone database for a target.", confirm=True).parse_args(argv)
    return _run(
        args,
        lambda d: destroy_statement(d["clone"]),
        lambda d: f"This will permanently drop {d['clone']}.",
    )
