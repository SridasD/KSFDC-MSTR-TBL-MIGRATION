# KSFDC MSTR TBL MIGRATION

Minimal Python package scaffold for the migration workspace.

The migration implementation lives in `src/ksfdc_mstr_tbl_migration/migrate_geography.py`, and a thin top-level wrapper is available as `migrate_geography.py` for direct execution.

## Setup

Install the package in editable mode:

```bash
python -m pip install -e .[dev]
```

## Run

```bash
ksfdc-migration
```

```bash
python migrate_geography.py --dry-run
```

You can also keep connection settings in a `.env` file at the project root:

```env
SOURCE_DSN=host=localhost port=5432 dbname=karuthal user=postgres
TARGET_DSN=host=3.6.98.50 port=5436 dbname=cdtap_idp user=postgres
SOURCE_PASSWORD=your_source_password
TARGET_PASSWORD=your_target_password
```

The script auto-loads `.env` and uses these values as defaults.

## Test

```bash
pytest
```
