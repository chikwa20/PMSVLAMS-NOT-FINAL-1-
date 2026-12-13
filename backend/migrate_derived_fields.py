"""One-time in-place migration that removes stored derived values (3NF).

Removes from base tables:
  - receipts.receipt_no  -> computed as OR-YYYY-NNNN in receipt_details / bill_balances
  - bills.status         -> computed in bill_balances (Paid / Partially Paid / Overdue / Unpaid)
  - bills.payment_status -> renamed to bills.checkout_status (active Maya attempt only);
                            'paid' is computed in bill_balances

Safety:
  - Takes an online backup first (publicmarket.before-derived-fields.db).
  - Refuses to run if any stored receipt number or paid state differs from the computed value.
  - Runs the table rebuild in one transaction and rolls back on any failed check.

Usage (from the project root):  py -3 -m backend.migrate_derived_fields
"""
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "publicmarket.db"
BACKUP_PATH = ROOT / "publicmarket.before-derived-fields.db"

RECEIPT_NO_CALC = (
    "('OR-' || substr(r.date,1,4) || '-' || printf('%04d', CAST(substr(r.id, instr(r.id,'-')+1) AS INTEGER)))"
)


def _rebuild_sql(template_sql, table):
    """Rewrite the CREATE TABLE statement so it targets <table>_new."""
    pattern = rf"^\s*CREATE\s+TABLE\s+(IF\s+NOT\s+EXISTS\s+)?\"?{table}\"?\s*\("
    new_sql, count = re.subn(pattern, f"CREATE TABLE {table}_new (", template_sql, count=1, flags=re.I)
    if count != 1:
        raise RuntimeError(f"Could not rewrite CREATE TABLE for {table}")
    return new_sql


def main():
    sys.path.insert(0, str(ROOT.parent))
    from backend.db_sqlite_backup import SCHEMA  # the current 3NF schema is the target

    if not DB_PATH.exists():
        raise SystemExit(f"Database not found: {DB_PATH}")

    # 1. Online backup (safe while the server is running).
    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(BACKUP_PATH)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    print(f"Backup written to {BACKUP_PATH.name}")

    # 2. Target schema definitions, built in memory from the current SCHEMA.
    template = sqlite3.connect(":memory:")
    template.executescript(SCHEMA)
    tmpl_rows = template.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY rowid"
    ).fetchall()
    template_tables = {r[1]: r[3] for r in tmpl_rows if r[0] == "table"}
    template_views = [(r[1], r[3]) for r in tmpl_rows if r[0] == "view"]
    template_objects = [(r[1], r[3]) for r in tmpl_rows
                        if r[0] in ("index", "trigger") and r[2] in ("bills", "receipts")]

    conn = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        # 3. Pre-checks: every stored value we are removing must equal its computed value.
        bad_receipts = conn.execute(
            f"SELECT r.id, r.receipt_no, {RECEIPT_NO_CALC} AS calc FROM receipts r WHERE r.receipt_no <> {RECEIPT_NO_CALC}"
        ).fetchall()
        if bad_receipts:
            raise SystemExit(f"Stored receipt numbers differ from computed ones: {[dict(r) for r in bad_receipts]}")

        old_bill_cols = {r["name"] for r in conn.execute("PRAGMA table_info(bills)")}
        if "status" not in old_bill_cols:
            raise SystemExit("bills already migrated (no status column); nothing to do.")

        snapshot = {
            r["id"]: (r["status"], r["payment_status"], r["paid_full"])
            for r in conn.execute(
                "SELECT b.id,b.status,b.payment_status,(bb.paid >= b.amount) AS paid_full "
                "FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id"
            ).fetchall()
        }
        paid_mismatch = [bid for bid, (st, ps, full) in snapshot.items()
                         if (st == "Paid") != bool(full) or (ps == "paid") != bool(full)]
        if paid_mismatch:
            raise SystemExit(f"Stored paid state disagrees with payments for bills: {paid_mismatch}. Fix before migrating.")
        stale_status = sum(1 for bid, (st, _ps, _f) in snapshot.items() if st == "Overdue")
        print(f"Pre-checks passed: {len(snapshot)} bills, receipt numbers verified.")

        # 4. Single transaction for the rebuild.
        conn.execute("BEGIN IMMEDIATE")
        for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall():
            conn.execute(f'DROP VIEW IF EXISTS "{name}"')
        for (typ, name) in conn.execute(
            "SELECT type,name FROM sqlite_master WHERE type IN ('index','trigger') AND tbl_name IN ('bills','receipts') AND sql IS NOT NULL"
        ).fetchall():
            conn.execute(f'DROP {typ.upper()} IF EXISTS "{name}"')

        conn.execute(_rebuild_sql(template_tables["bills"], "bills"))
        conn.execute(_rebuild_sql(template_tables["receipts"], "receipts"))

        def copy_table(table):
            new_cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table}_new)")]
            old_cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            select_exprs, insert_cols = [], []
            for col in new_cols:
                if table == "bills" and col == "checkout_status":
                    expr = "CASE WHEN payment_status='paid' THEN 'unpaid' ELSE payment_status END"
                elif col in old_cols:
                    expr = col
                else:
                    raise SystemExit(f"Column {table}.{col} is missing from the existing table")
                insert_cols.append(col)
                select_exprs.append(expr)
            conn.execute(
                f"INSERT INTO {table}_new ({','.join(insert_cols)}) SELECT {','.join(select_exprs)} FROM {table}"
            )

        copy_table("bills")
        copy_table("receipts")
        old_counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("bills", "receipts")}

        conn.execute("DROP TABLE bills")
        conn.execute("DROP TABLE receipts")
        conn.execute("ALTER TABLE bills_new RENAME TO bills")
        conn.execute("ALTER TABLE receipts_new RENAME TO receipts")

        for _name, sql in template_objects:
            conn.execute(sql)
        for _name, sql in template_views:
            conn.execute(sql)

        # 5. Post-checks inside the transaction.
        new_counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("bills", "receipts")}
        if new_counts != old_counts:
            raise SystemExit(f"Row counts changed: {old_counts} -> {new_counts}")
        fk_problems = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_problems:
            raise SystemExit(f"Foreign key violations after migration: {[tuple(r) for r in fk_problems]}")
        after = {
            r["id"]: (r["status"], r["payment_status"]) for r in conn.execute(
                "SELECT b.id,bb.status,bb.payment_status FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id"
            ).fetchall()
        }
        for bid, (_st_before, _ps_before, full) in snapshot.items():
            st_after, ps_after = after.get(bid, (None, None))
            if (st_after == "Paid") != bool(full) or (ps_after == "paid") != bool(full):
                raise SystemExit(f"Paid state changed for bill {bid} during migration")
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")

    print(f"Migrated bills ({new_counts['bills']} rows) and receipts ({new_counts['receipts']} rows).")
    print(f"Bills stored as Overdue before migration: {stale_status} (now computed from due dates).")
    print("PRAGMA foreign_key_check: 0 violations.")
    conn.close()


if __name__ == "__main__":
    main()
