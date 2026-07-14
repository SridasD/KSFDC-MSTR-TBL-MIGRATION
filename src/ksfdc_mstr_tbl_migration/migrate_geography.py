#!/usr/bin/env python3
"""
CDTAP Geography Data Migration: Karuthal (ams) → CDTAP (mst)
=============================================================

Reads geography master data from Karuthal database (ams schema),
transforms integer PKs to deterministic UUIDs, and inserts into
CDTAP database (mst schema).

Prerequisites:
    pip install psycopg2-binary

Usage:
    # Dry run (read-only, prints what would be inserted):
    python migrate_geography.py --dry-run

    # Execute migration:
    python migrate_geography.py

    # With explicit connection strings:
    python migrate_geography.py \
        --source "host=karuthal-host dbname=karuthal user=readonly" \
        --target "host=cdtap-host dbname=cdtap_idp user=deployer"

Author:  Sri (Solution Architect, CDIPD)
Date:    July 2026
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid

import psycopg2
import psycopg2.extras

# ════════════════════════════════════════════════════════════════════
# Configuration
# ════════════════════════════════════════════════════════════════════

# Deterministic UUID namespace for Karuthal → CDTAP mapping
# Using a fixed namespace so the same source ID always produces
# the same UUID across re-runs. This is uuid5(namespace, name).
NAMESPACE_DISTRICT = uuid.UUID("10000000-0000-0000-0000-000000000001")
NAMESPACE_LOCAL_BODY = uuid.UUID("10000000-0000-0000-0000-000000000002")
NAMESPACE_WARD = uuid.UUID("10000000-0000-0000-0000-000000000003")

# System actor for created_by
SYSTEM_ACTOR = "00000000-0000-0000-0000-000000000000"

# Karuthal localbody_type → CDTAP type_code mapping
# Update this mapping based on actual Karuthal localbody_type values
LOCAL_BODY_TYPE_MAP = {
    "Corporation": "CORPORATION",
    "Municipality": "MUNICIPALITY",
    "Block Panchayat": "BLOCK_PANCHAYAT",
    "Grama Panchayat": "GRAMA_PANCHAYAT",
    "District Panchayat": "DISTRICT_PANCHAYAT",
    # Add more mappings as discovered from Karuthal data
}

# Default connection strings (override via CLI args)
DEFAULT_SOURCE = "host=localhost port=5432 dbname=karuthal user=postgres"
DEFAULT_TARGET = "host=3.6.98.50 port=5436 dbname=cdtap_idp user=postgres"


def load_dotenv_file(path: str = ".env") -> None:
    """Load KEY=VALUE pairs from a .env file into os.environ if present."""
    if not os.path.exists(path):
        return

    with open(path, "r", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :]
            if "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)


def apply_password(dsn: str, password: str | None) -> str:
    """Append a password to a libpq DSN if one is provided."""
    if not password:
        return dsn
    return f"{dsn} password={password}"


# ════════════════════════════════════════════════════════════════════
# UUID generation (deterministic from source integer IDs)
# ════════════════════════════════════════════════════════════════════

def make_uuid(namespace: uuid.UUID, source_id: int) -> str:
    """Generate a deterministic UUID5 from a source integer ID."""
    return str(uuid.uuid5(namespace, str(source_id)))


# ════════════════════════════════════════════════════════════════════
# Source data readers
# ════════════════════════════════════════════════════════════════════

def read_source_districts(src_conn):
    """Read all districts from Karuthal."""
    with src_conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute(
            """
            SELECT district_id, district_name, district_code
            FROM ams.master_district
            ORDER BY district_id
        """
        )
        return cur.fetchall()


def read_source_local_body_types(src_conn):
    """Read distinct local body types from Karuthal."""
    with src_conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute(
            """
            SELECT DISTINCT localbody_type_id, localbody_type
            FROM ams.master_localbody_type
            ORDER BY localbody_type_id
        """
        )
        return cur.fetchall()


def read_source_local_bodies(src_conn):
    """Read all local bodies from Karuthal."""
    with src_conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute(
            """
            SELECT localbody_id, localbody_name, localbody_type,
                   localbody_type_id, district_id
            FROM ams.master_localbody
            ORDER BY district_id, localbody_name
        """
        )
        return cur.fetchall()


def read_source_wards(src_conn):
    """Read all wards from Karuthal."""
    with src_conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
        cur.execute(
            """
            SELECT ward_id, localbody_id, ward_name, ward_no
            FROM ams.master_ward
            ORDER BY localbody_id, ward_no
        """
        )
        return cur.fetchall()


# ════════════════════════════════════════════════════════════════════
# Target: resolve Kerala state_id
# ════════════════════════════════════════════════════════════════════

def get_kerala_state_id(tgt_conn):
    """Get Kerala's UUID from mst_state. Fail hard if not found."""
    with tgt_conn.cursor() as cur:
        cur.execute(
            """
            SELECT state_id FROM mst.mst_state
            WHERE state_code = 'KL' OR state_name ILIKE 'Kerala'
            LIMIT 1
        """
        )
        row = cur.fetchone()
        if not row:
            print("ERROR: Kerala not found in mst.mst_state.")
            print("       Seed mst_state with Kerala before running this migration.")
            sys.exit(1)
        return str(row[0])


# ════════════════════════════════════════════════════════════════════
# Target: truncate existing geography data
# ════════════════════════════════════════════════════════════════════

def truncate_target_tables(tgt_conn):
    """
    Truncate target geography tables in FK-safe order.
    CASCADE handles any referencing tables.
    """
    with tgt_conn.cursor() as cur:
        print("  Truncating mst.mst_ward ...")
        cur.execute("TRUNCATE mst.mst_ward CASCADE")

        print("  Truncating mst.mst_local_body ...")
        cur.execute("TRUNCATE mst.mst_local_body CASCADE")

        print("  Truncating mst.mst_local_body_type ...")
        cur.execute("TRUNCATE mst.mst_local_body_type CASCADE")

        print("  Truncating mst.mst_district ...")
        cur.execute("TRUNCATE mst.mst_district CASCADE")

        # NOTE: mst_state is NOT truncated — Kerala row must remain
        print("  (mst_state preserved — Kerala row intact)")


# ════════════════════════════════════════════════════════════════════
# Target: insert transformed data
# ════════════════════════════════════════════════════════════════════

def insert_districts(tgt_conn, districts, kerala_state_id):
    """Insert districts with UUID PKs, linked to Kerala state."""
    rows = []
    for d in districts:
        rows.append(
            (
                make_uuid(NAMESPACE_DISTRICT, d["district_id"]),
                kerala_state_id,
                d["district_code"].strip() if d["district_code"] else f"D{d['district_id']:02d}",
                d["district_name"].strip(),
                SYSTEM_ACTOR,
            )
        )

    with tgt_conn.cursor() as cur:
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO mst.mst_district
               (district_id, state_id, district_code, district_name, created_by)
               VALUES %s""",
            rows,
            template="(%s::uuid, %s::uuid, %s, %s, %s::uuid)",
        )
    return len(rows)


def insert_local_body_types(tgt_conn, lb_types):
    """Insert local body types with code mapping."""
    rows = []
    unmapped = []

    for lbt in lb_types:
        type_name = lbt["localbody_type"].strip() if lbt["localbody_type"] else f"Type_{lbt['localbody_type_id']}"
        type_code = LOCAL_BODY_TYPE_MAP.get(type_name)

        if type_code is None:
            # Auto-generate code from name: "Block Panchayat" → "BLOCK_PANCHAYAT"
            type_code = type_name.upper().replace(" ", "_").replace("-", "_")
            unmapped.append(f"  WARNING: Auto-mapped '{type_name}' → '{type_code}' (not in LOCAL_BODY_TYPE_MAP)")

        rows.append(
            (
                type_code,
                type_name,
                lbt["localbody_type_id"],  # use source ID as display_order
                SYSTEM_ACTOR,
            )
        )

    for msg in unmapped:
        print(msg)

    with tgt_conn.cursor() as cur:
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO mst.mst_local_body_type
               (type_code, type_name, display_order, created_by)
               VALUES %s
               ON CONFLICT (type_code) DO NOTHING""",
            rows,
            template="(%s, %s, %s, %s::uuid)",
        )
    return len(rows)


def build_lb_type_id_to_code_map(lb_types):
    """Build Karuthal localbody_type_id → CDTAP type_code mapping."""
    mapping = {}
    for lbt in lb_types:
        type_name = lbt["localbody_type"].strip() if lbt["localbody_type"] else f"Type_{lbt['localbody_type_id']}"
        type_code = LOCAL_BODY_TYPE_MAP.get(type_name)
        if type_code is None:
            type_code = type_name.upper().replace(" ", "_").replace("-", "_")
        mapping[lbt["localbody_type_id"]] = type_code
    return mapping


def insert_local_bodies(tgt_conn, local_bodies, lb_type_map):
    """Insert local bodies with UUID PKs and mapped type codes."""
    rows = []
    for lb in local_bodies:
        type_code = lb_type_map.get(lb["localbody_type_id"], "UNKNOWN")

        rows.append(
            (
                make_uuid(NAMESPACE_LOCAL_BODY, lb["localbody_id"]),
                make_uuid(NAMESPACE_DISTRICT, lb["district_id"]),
                type_code,
                f"KL-{lb['localbody_id']}",  # placeholder LGD code
                lb["localbody_name"].strip() if lb["localbody_name"] else f"LocalBody_{lb['localbody_id']}",
                SYSTEM_ACTOR,
            )
        )

    with tgt_conn.cursor() as cur:
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO mst.mst_local_body
               (local_body_id, district_id, type_code, lgd_code, local_body_name, created_by)
               VALUES %s""",
            rows,
            template="(%s::uuid, %s::uuid, %s, %s, %s, %s::uuid)",
        )
    return len(rows)


def insert_wards(tgt_conn, wards):
    """Insert wards with UUID PKs, linked to local bodies."""
    rows = []
    for w in wards:
        rows.append(
            (
                make_uuid(NAMESPACE_WARD, w["ward_id"]),
                make_uuid(NAMESPACE_LOCAL_BODY, w["localbody_id"]),
                w["ward_no"] if w["ward_no"] else 0,
                w["ward_name"].strip() if w["ward_name"] else None,
                SYSTEM_ACTOR,
            )
        )

    with tgt_conn.cursor() as cur:
        psycopg2.extras.execute_values(
            cur,
            """INSERT INTO mst.mst_ward
               (ward_id, local_body_id, ward_number, ward_name, created_by)
               VALUES %s""",
            rows,
            template="(%s::uuid, %s::uuid, %s, %s, %s::uuid)",
        )
    return len(rows)


# ════════════════════════════════════════════════════════════════════
# Dry run (read-only preview)
# ════════════════════════════════════════════════════════════════════

def dry_run(src_conn, tgt_conn):
    """Print what would be migrated without writing anything."""
    kerala_state_id = get_kerala_state_id(tgt_conn)
    print(f"\n  Kerala state_id: {kerala_state_id}")

    districts = read_source_districts(src_conn)
    print(f"\n  Districts to migrate: {len(districts)}")
    for d in districts[:5]:
        print(f"    {d['district_id']} → {make_uuid(NAMESPACE_DISTRICT, d['district_id'])}  {d['district_name']}")
    if len(districts) > 5:
        print(f"    ... and {len(districts) - 5} more")

    lb_types = read_source_local_body_types(src_conn)
    lb_type_map = build_lb_type_id_to_code_map(lb_types)
    print(f"\n  Local body types to migrate: {len(lb_types)}")
    for lbt in lb_types:
        code = lb_type_map.get(lbt["localbody_type_id"], "???")
        print(f"    {lbt['localbody_type_id']} → '{code}'  ({lbt['localbody_type']})")

    local_bodies = read_source_local_bodies(src_conn)
    print(f"\n  Local bodies to migrate: {len(local_bodies)}")

    wards = read_source_wards(src_conn)
    print(f"\n  Wards to migrate: {len(wards)}")

    print(f"\n  Total rows: {len(districts) + len(lb_types) + len(local_bodies) + len(wards)}")
    print("\n  DRY RUN — no data written. Remove --dry-run to execute.\n")


# ════════════════════════════════════════════════════════════════════
# Main migration
# ════════════════════════════════════════════════════════════════════

def migrate(src_conn, tgt_conn):
    """Execute the full migration."""
    print("\n═══ CDTAP Geography Migration: Karuthal → CDTAP ═══\n")

    # 1. Resolve Kerala
    kerala_state_id = get_kerala_state_id(tgt_conn)
    print(f"  Kerala state_id: {kerala_state_id}")

    # 2. Read all source data
    print("\n── Reading source data from Karuthal ──")
    districts = read_source_districts(src_conn)
    lb_types = read_source_local_body_types(src_conn)
    local_bodies = read_source_local_bodies(src_conn)
    wards = read_source_wards(src_conn)
    print(f"  Districts:        {len(districts)}")
    print(f"  Local body types: {len(lb_types)}")
    print(f"  Local bodies:     {len(local_bodies)}")
    print(f"  Wards:            {len(wards)}")

    # 3. Build type mapping
    lb_type_map = build_lb_type_id_to_code_map(lb_types)

    # 4. Truncate target tables (FK-safe order)
    print("\n── Truncating target tables ──")
    truncate_target_tables(tgt_conn)

    # 5. Insert in FK order (parent → child)
    print("\n── Inserting into CDTAP ──")

    n = insert_districts(tgt_conn, districts, kerala_state_id)
    print(f"  mst_district:        {n} rows inserted")

    n = insert_local_body_types(tgt_conn, lb_types)
    print(f"  mst_local_body_type: {n} rows inserted")

    n = insert_local_bodies(tgt_conn, local_bodies, lb_type_map)
    print(f"  mst_local_body:      {n} rows inserted")

    n = insert_wards(tgt_conn, wards)
    print(f"  mst_ward:            {n} rows inserted")

    # 6. Commit
    tgt_conn.commit()
    print("\n── Migration committed ──")

    # 7. Verify
    print("\n── Verification ──")
    with tgt_conn.cursor() as cur:
        for table in ["mst_district", "mst_local_body_type", "mst_local_body", "mst_ward"]:
            cur.execute(f"SELECT count(*) FROM mst.{table}")
            count = cur.fetchone()[0]
            print(f"  mst.{table}: {count} rows")

    print("\n═══ Migration complete ═══\n")


# ════════════════════════════════════════════════════════════════════
# Entry point
# ════════════════════════════════════════════════════════════════════

def main():
    load_dotenv_file()

    default_source = os.getenv("SOURCE_DSN", DEFAULT_SOURCE)
    default_target = os.getenv("TARGET_DSN", DEFAULT_TARGET)

    parser = argparse.ArgumentParser(
        description="Migrate geography data from Karuthal (ams) to CDTAP (mst)"
    )
    parser.add_argument(
        "--source",
        default=default_source,
        help="Source DB connection string (Karuthal)",
    )
    parser.add_argument(
        "--target",
        default=default_target,
        help="Target DB connection string (CDTAP cdtap_idp)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read-only preview — no data written",
    )
    parser.add_argument(
        "--source-password",
        default=os.getenv("SOURCE_PASSWORD"),
        help="Source DB password. Defaults to SOURCE_PASSWORD if set.",
    )
    parser.add_argument(
        "--target-password",
        default=os.getenv("TARGET_PASSWORD"),
        help="Target DB password. Defaults to TARGET_PASSWORD if set.",
    )
    args = parser.parse_args()

    source_dsn = apply_password(args.source, args.source_password)
    target_dsn = apply_password(args.target, args.target_password)

    print(f"  Source: {args.source}")
    print(f"  Target: {args.target}")

    src_conn = psycopg2.connect(source_dsn)
    src_conn.set_session(readonly=True)

    tgt_conn = psycopg2.connect(target_dsn)
    tgt_conn.set_session(autocommit=False)

    try:
        if args.dry_run:
            dry_run(src_conn, tgt_conn)
        else:
            migrate(src_conn, tgt_conn)
    except Exception as e:
        tgt_conn.rollback()
        print(f"\n  ERROR: {e}")
        print("  Transaction rolled back. No data changed.\n")
        raise
    finally:
        src_conn.close()
        tgt_conn.close()


if __name__ == "__main__":
    main()