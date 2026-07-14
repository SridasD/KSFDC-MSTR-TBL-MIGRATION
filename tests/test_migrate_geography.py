import os

from ksfdc_mstr_tbl_migration.migrate_geography import (
    LOCAL_BODY_TYPE_MAP,
    NAMESPACE_DISTRICT,
    build_lb_type_id_to_code_map,
    load_dotenv_file,
    make_uuid,
)


def test_make_uuid_is_deterministic():
    assert make_uuid(NAMESPACE_DISTRICT, 42) == make_uuid(NAMESPACE_DISTRICT, 42)


def test_build_lb_type_id_to_code_map_uses_known_mapping():
    lb_types = [{"localbody_type_id": 1, "localbody_type": "Municipality"}]

    mapping = build_lb_type_id_to_code_map(lb_types)

    assert mapping[1] == LOCAL_BODY_TYPE_MAP["Municipality"]


def test_load_dotenv_file_sets_missing_env_values(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "SOURCE_DSN=host=src dbname=karuthal\nTARGET_PASSWORD=root\n",
        encoding="utf-8",
    )

    monkeypatch.delenv("SOURCE_DSN", raising=False)
    monkeypatch.delenv("TARGET_PASSWORD", raising=False)

    load_dotenv_file(str(env_file))

    assert os.getenv("SOURCE_DSN") == "host=src dbname=karuthal"
    assert os.getenv("TARGET_PASSWORD") == "root"