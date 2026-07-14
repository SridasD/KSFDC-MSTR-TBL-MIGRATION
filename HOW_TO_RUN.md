# KSFDC Geography Migration - How To Run

This document explains how to run the Karuthal (ams) -> CDTAP (mst) geography migration safely and consistently.

## 1. Prerequisites

- Python 3.11+
- Network access to both PostgreSQL databases
- Valid credentials for:
  - Source DB: Karuthal
  - Target DB: CDTAP (`cdtap_idp`)
- Virtual environment available at `.venv` (recommended)

## 2. Configure Environment

Create or update the `.env` file in project root.

Example:

```env
SOURCE_DSN=host=localhost port=5432 dbname=karuthal user=postgres
SOURCE_PASSWORD=your_source_password

TARGET_DSN=host=3.6.98.50 port=5436 dbname=cdtap_idp user=postgres
TARGET_PASSWORD=your_target_password
```

Notes:

- Keep `.env` private; it is already ignored by git.
- Do not commit real passwords.

## 3. Install Dependencies

From project root:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## 4. Dry Run (Mandatory Before Execute)

Run a read-only preview:

```powershell
.\.venv\Scripts\python.exe .\migrate_geography.py --dry-run
```

What to check:

- Source and target connections succeed.
- Counts look correct for districts, local body types, local bodies, and wards.
- No connection/authentication errors.

## 5. Execute Migration

Run actual migration:

```powershell
.\.venv\Scripts\python.exe .\migrate_geography.py
```

What this does:

- Truncates target tables in FK-safe order.
- Inserts transformed rows.
- Commits transaction.
- Prints final verification counts.

## 6. Post-Run Validation

Expected output sections:

- `Migration committed`
- `Verification`
- Row counts for:
  - `mst_district`
  - `mst_local_body_type`
  - `mst_local_body`
  - `mst_ward`

If counts do not match expected source totals, stop and investigate before downstream usage.

## 7. Common Issues

- `fe_sendauth: no password supplied`
  - Ensure `SOURCE_PASSWORD` and/or `TARGET_PASSWORD` are set in `.env`.
- Connection timeout/refused
  - Verify host, port, firewall, and VPN.
- `Kerala not found in mst.mst_state`
  - Seed `mst_state` with Kerala record before migration.

## 8. Optional: CLI Overrides

You can override `.env` with flags:

```powershell
.\.venv\Scripts\python.exe .\migrate_geography.py --dry-run `
	--source "host=... dbname=... user=..." `
	--target "host=... dbname=... user=..." `
	--source-password "..." `
	--target-password "..."
```

## 9. Recommended Run Order

1. Update `.env`.
2. Run `--dry-run`.
3. Review counts.
4. Run actual migration.
5. Confirm verification counts.
