"""
migrate_accounts.py — one-off migration of login accounts into the 3NF schema.

Run from the project folder while the server may still be running:
    py -3 -m backend.migrate_accounts

What it does:
  1. Backs up the current publicmarket.db to publicmarket.pre3nf.backup.db.
  2. Builds a fresh 3NF database at publicmarket.new.db (no demo seed accounts).
  3. Copies users, password hashes, vendor profiles, collector profiles and
     staff account documents from the old file into the new schema.

It does NOT copy stall assignments, leases, applications, bills, payments or
receipts, and it never modifies the live publicmarket.db. Swap the files only
after stopping the server (see the instructions printed at the end).
"""
import os
import sqlite3

from . import db_sqlite_backup

BASE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(BASE, "publicmarket.db")
BACKUP = os.path.join(BASE, "publicmarket.pre3nf.backup.db")
TARGET = os.path.join(BASE, "publicmarket.new.db")

VALID_ROLES = {"supervisor", "staff", "collector", "vendor"}
VALID_ACCOUNT_STATUS = {"Active", "Suspended", "Inactive"}
VALID_VENDOR_STATUS = {"Active", "Inactive", "Suspended", "Pending"}
VALID_COLLECTOR_STATUS = {"Active", "Suspended", "Inactive"}


def _columns(conn, table):
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _select(conn, table, wanted):
    """Select wanted columns; use a SQL default for any column the old file lacks."""
    present = _columns(conn, table)
    parts = [
        col if col in present else f"{default} AS {col}"
        for col, default in wanted.items()
    ]
    return conn.execute(f"SELECT {', '.join(parts)} FROM {table}").fetchall()


def _build_fresh_schema(conn):
    """Same schema setup as init_db(), but without the demo accounts."""
    conn.executescript(db_sqlite_backup.SCHEMA)
    db_sqlite_backup.seed_reference_data(conn)
    db_sqlite_backup._ensure_users_status_model(conn)
    conn.commit()
    db_sqlite_backup._ensure_market_plan_data(conn)
    conn.commit()


def migrate():
    if not os.path.isfile(SOURCE):
        raise SystemExit(f"Old database not found: {SOURCE}")

    # 1. Backup the old file (sqlite backup API is safe while the server runs).
    with sqlite3.connect(SOURCE) as source, sqlite3.connect(BACKUP) as backup:
        source.backup(backup)
    print(f"Backup saved: {BACKUP}")

    # 2. Fresh 3NF target.
    if os.path.exists(TARGET):
        os.remove(TARGET)
    target = sqlite3.connect(TARGET)
    target.row_factory = sqlite3.Row
    target.execute("PRAGMA foreign_keys = ON")
    _build_fresh_schema(target)

    # 3. Copy accounts from the old file (read-only).
    source = sqlite3.connect(f"file:{SOURCE}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row

    counts = {"users": 0, "vendors": 0, "collectors": 0, "staff_documents": 0}
    skipped = {"users": 0, "vendors": 0, "collectors": 0, "staff_documents": 0}
    migrated_user_ids = set()

    # Users (passwords are copied as stored hashes, so logins keep working).
    for row in _select(source, "users", {
        "id": "NULL", "name": "NULL", "username": "NULL", "email": "NULL",
        "password": "NULL", "role": "NULL", "contact": "NULL", "address": "NULL",
        "status": "'Active'", "is_archived": "0", "created_at": "datetime('now','localtime')",
    }):
        if not row["id"] or not row["username"] or not row["password"] or row["role"] not in VALID_ROLES:
            skipped["users"] += 1
            continue
        status = row["status"] if row["status"] in VALID_ACCOUNT_STATUS else "Active"
        cursor = target.execute(
            "INSERT OR IGNORE INTO users(id,name,username,email,password,role,contact,address,status,is_archived,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (row["id"], row["name"] or row["username"], row["username"], row["email"], row["password"],
             row["role"], row["contact"], row["address"], status, int(row["is_archived"] or 0), row["created_at"]),
        )
        if cursor.rowcount:
            counts["users"] += 1
            migrated_user_ids.add(row["id"])
        else:
            skipped["users"] += 1

    # Vendor profiles (personal details already live on users).
    for row in _select(source, "vendors", {
        "id": "NULL", "user_id": "NULL", "shop_type": "NULL", "id_status": "'None'",
        "status": "'Active'", "created_at": "datetime('now','localtime')",
        "updated_at": "datetime('now','localtime')",
    }):
        if not row["id"] or row["user_id"] not in migrated_user_ids:
            skipped["vendors"] += 1
            continue
        status = row["status"] if row["status"] in VALID_VENDOR_STATUS else "Active"
        id_status = row["id_status"] if row["id_status"] in {"None", "Pending", "Approved", "Rejected"} else "None"
        cursor = target.execute(
            "INSERT OR IGNORE INTO vendors(id,user_id,shop_type,id_status,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (row["id"], row["user_id"], row["shop_type"], id_status, status, row["created_at"], row["updated_at"]),
        )
        counts["vendors"] += cursor.rowcount
        skipped["vendors"] += 1 - cursor.rowcount

    # Collector profiles.
    for row in _select(source, "collectors", {
        "id": "NULL", "user_id": "NULL", "position": "'Market Collector'", "status": "'Active'",
        "created_at": "datetime('now','localtime')", "updated_at": "datetime('now','localtime')",
    }):
        if not row["id"] or row["user_id"] not in migrated_user_ids:
            skipped["collectors"] += 1
            continue
        status = row["status"] if row["status"] in VALID_COLLECTOR_STATUS else "Active"
        cursor = target.execute(
            "INSERT OR IGNORE INTO collectors(id,user_id,position,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (row["id"], row["user_id"], row["position"] or "Market Collector", status,
             row["created_at"], row["updated_at"]),
        )
        counts["collectors"] += cursor.rowcount
        skipped["collectors"] += 1 - cursor.rowcount

    # Staff hiring documents (file paths only; the files stay in backend/uploads).
    for row in _select(source, "staff_account_documents", {
        "user_id": "NULL", "valid_id_path": "NULL", "papers_path": "NULL",
        "submitted_by": "NULL", "created_at": "datetime('now','localtime')",
    }):
        if row["user_id"] not in migrated_user_ids or not row["valid_id_path"] or not row["papers_path"]:
            skipped["staff_documents"] += 1
            continue
        submitted_by = row["submitted_by"] if row["submitted_by"] in migrated_user_ids else None
        cursor = target.execute(
            "INSERT OR IGNORE INTO staff_account_documents(user_id,valid_id_path,papers_path,submitted_by,created_at) "
            "VALUES(?,?,?,?,?)",
            (row["user_id"], row["valid_id_path"], row["papers_path"], submitted_by, row["created_at"]),
        )
        counts["staff_documents"] += cursor.rowcount
        skipped["staff_documents"] += 1 - cursor.rowcount

    target.commit()

    # 4. Verify the target before anyone swaps files.
    fk_problems = target.execute("PRAGMA foreign_key_check").fetchall()
    admins = target.execute("SELECT COUNT(*) FROM users WHERE role='supervisor' AND status='Active'").fetchone()[0]
    source.close()
    target.close()

    print()
    print("Migrated:", ", ".join(f"{k}={v}" for k, v in counts.items()))
    print("Skipped:", ", ".join(f"{k}={v}" for k, v in skipped.items()))
    print(f"Active administrators in new database: {admins}")
    print(f"Foreign-key violations in new database: {len(fk_problems)}")
    if fk_problems or admins == 0:
        raise SystemExit("Verification failed. The live database was not changed; review the output above.")

    print()
    print("New database ready:", TARGET)
    print("To switch over, stop the server (Ctrl+C in the run.bat window), then run:")
    print(r"  Remove-Item backend\publicmarket.db, backend\publicmarket.db-wal, backend\publicmarket.db-shm -ErrorAction SilentlyContinue")
    print(r"  Rename-Item backend\publicmarket.new.db publicmarket.db")
    print("Then start the server again with .\\run.bat")


if __name__ == "__main__":
    migrate()
