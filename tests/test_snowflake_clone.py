import pytest

from dbt_platform_tooling import snowflake_clone as sc

ENV = {"DBT_SNOWFLAKE_USER": "me@nhs.net", "DBT_DEV_SUFFIX": "mj"}


def lookup(name, default=None):
    if name not in ENV:
        raise ValueError(name)
    return ENV[name]


OUTPUTS = {
    "dev": {
        "type": "snowflake",
        "account": "ACC-DEV",
        "user": "{{ env_var('DBT_SNOWFLAKE_USER') }}",
        "database": "Z_DEV_DATAMARTS_{{ env_var('DBT_DEV_SUFFIX') }}",
        "role": "LDS_DEVELOPER",
    },
    "cd-dev": {"type": "snowflake", "account": "{{ env_var('MISSING') }}", "database": "DATAMARTS"},
}


def test_resolve_renders_env_vars_and_ignores_unneeded_cd_fields():
    details = sc.resolve(OUTPUTS, "dev", lookup)
    assert details["clone"] == "Z_DEV_DATAMARTS_MJ"
    assert details["source"] == "DATAMARTS"
    assert details["connection"]["user"] == "me@nhs.net"
    assert details["connection"]["role"] == "LDS_DEVELOPER"


@pytest.mark.parametrize("target", ["dev", "test", "release"])
def test_human_targets_use_z_dev_prefix_and_cd_source(target):
    outputs = {
        target: {"type": "snowflake", "account": "A", "user": "u", "database": f"Z_DEV_{target}_X"},
        f"cd-{target}": {"type": "snowflake", "database": f"ORIG_{target}"},
    }
    details = sc.resolve(outputs, target, lookup)
    assert details["clone"] == f"Z_DEV_{target.upper()}_X"
    assert details["source"] == f"ORIG_{target.upper()}"
    assert details["connection"]["authenticator"] == "externalbrowser"


def test_duckdb_local_target_is_rejected():
    outputs = {"local": {"type": "duckdb", "path": "datamarts.duckdb"}}
    with pytest.raises(ValueError, match="not a Snowflake output"):
        sc.resolve(outputs, "local", lookup)


def test_resolve_refuses_non_dev_clone_database():
    outputs = {**OUTPUTS, "dev": {**OUTPUTS["dev"], "database": "DATAMARTS_TEST"}}
    with pytest.raises(ValueError, match="must start with"):
        sc.resolve(outputs, "dev", lookup)


def test_resolve_requires_cd_source():
    with pytest.raises(ValueError, match="cd-dev"):
        sc.resolve({"dev": OUTPUTS["dev"]}, "dev", lookup)


def test_resolve_rejects_unsafe_identifier():
    outputs = {**OUTPUTS, "cd-dev": {"database": 'X"; DROP'}}
    with pytest.raises(ValueError, match="identifier"):
        sc.resolve(outputs, "dev", lookup)


def test_ci_target_clones_from_cd_with_key_pair():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    pem = rsa.generate_private_key(65537, 2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    outputs = {
        "ci-dev": {"type": "snowflake", "account": "A", "user": "svc", "private_key": pem, "database": "Z_CI_DATAMARTS"},
        "cd-dev": {"type": "snowflake", "database": "DATAMARTS"},
    }
    details = sc.resolve(outputs, "ci-dev", lookup)
    assert details["clone"] == "Z_CI_DATAMARTS"
    assert details["source"] == "DATAMARTS"
    assert isinstance(details["connection"]["private_key"], bytes)
    assert "authenticator" not in details["connection"]


def test_ci_target_accepts_base64_der_key():
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    der = rsa.generate_private_key(65537, 2048).private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    assert sc._private_key_der(base64.b64encode(der).decode()) == der


def test_invalid_private_key_gives_clear_error():
    with pytest.raises(ValueError, match="PEM key or a base64-encoded DER"):
        sc._private_key_der("not a key")


def test_templated_profile_name_is_rendered(tmp_path, monkeypatch):
    (tmp_path / "dbt_project.yml").write_text("name: x\nprofile: \"{{ env_var('PROFILE_X') }}\"\n")
    monkeypatch.setenv("PROFILE_X", "p")
    assert sc.find_profile_name(tmp_path) == "p"


def test_ci_target_refuses_original_database():
    outputs = {
        "ci-dev": {"type": "snowflake", "database": "DATAMARTS"},
        "cd-dev": {"type": "snowflake", "database": "DATAMARTS"},
    }
    with pytest.raises(ValueError, match="must start with"):
        sc.resolve(outputs, "ci-dev", lookup)

def test_statements():
    assert sc.create_statement("Z_DEV_A", "B") == 'CREATE OR REPLACE DATABASE "Z_DEV_A" CLONE "B"'
    assert sc.destroy_statement("Z_DEV_A") == 'DROP DATABASE IF EXISTS "Z_DEV_A"'


def test_dry_run_from_project_dir(tmp_path, monkeypatch, capsys):
    (tmp_path / "dbt_project.yml").write_text("name: x\nprofile: p\n")
    (tmp_path / "profiles.yml").write_text(
        "p:\n  outputs:\n    dev:\n      type: snowflake\n      account: A\n      user: u\n      database: Z_DEV_X\n"
        "    cd-dev:\n      type: snowflake\n      database: DATAMARTS\n"
    )
    monkeypatch.delenv("DBT_PROFILES_DIR", raising=False)
    assert sc.create_main(["dev", "--project-dir", str(tmp_path), "--dry-run"]) == 0
    assert 'CLONE "DATAMARTS"' in capsys.readouterr().out
