"""
db.py — Database connection, schema creation, and seed data loader.
publicmarket.db is stored alongside this file (backend/publicmarket.db).
"""
import sqlite3
import os
from datetime import datetime
from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(os.path.dirname(__file__), "publicmarket.db")
RESET_ADMIN_USERNAME = "perezvisor"
WELCOME_NOTIFICATION_MESSAGE = (
    "Welcome to the Minglanilla Public Market management portal."
)
RESET_DELETE_TABLES = (
    "receipts",
    "payments",
    "bills",
    "utility_bills",
    "violations",
    "vendor_id_submissions",
    "vendor_reports",
    "market_issue_notices",
    "market_issue_reports",
    "daily_collection_reports",
    "notifications",
    "audit_logs",
    "staff_account_documents",
    "stall_applications",
    "lease_contracts",
    "stall_status_history",
    "collectors",
    "vendor_lifecycle",
    "stall_photos",
    "vendors",
)

PLAN_BLOCKS = (
    ("West Block", (69, 116, 173, 220, 278, 325, 389, 436), (169, 225, 281), "W"),
    ("Central Block", (546, 593, 641, 688, 737), (138, 194, 251, 297), "C"),
    ("East Block", (840, 887, 943, 990, 1060, 1108, 1165, 1212), (144, 202, 258), "E"),
)


def get_db():
    """Return a new SQLite connection with row_factory set to dict-like Row."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def dict_row(row):
    """Convert sqlite3.Row to plain dict (None-safe)."""
    if row is None:
        return None
    return dict(row)


def dict_rows(rows):
    return [dict(r) for r in rows]


# ──────────────────────────────────────────────────────────────
# SCHEMA
# ──────────────────────────────────────────────────────────────
SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    username    TEXT NOT NULL UNIQUE,
    email       TEXT,
    password    TEXT NOT NULL,          -- bcrypt hash
    role        TEXT NOT NULL CHECK(role IN ('supervisor','staff','collector','vendor')),
    contact     TEXT,
    address     TEXT,
    status      TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_nocase
    ON users(username COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS stalls (
    id          TEXT PRIMARY KEY,
    number      TEXT NOT NULL UNIQUE,
    section     TEXT NOT NULL,
    category    TEXT NOT NULL DEFAULT 'General',
    length      REAL NOT NULL DEFAULT 3,
    width       REAL NOT NULL DEFAULT 3,
    rate        REAL NOT NULL DEFAULT 100,
    status      TEXT NOT NULL DEFAULT 'Available'
                    CHECK(status IN ('Available','Occupied','Reserved','Maintenance','For Application')),
    vendor_id   TEXT REFERENCES vendors(id) ON DELETE SET NULL,
    map_x       REAL DEFAULT 0,
    map_y       REAL DEFAULT 0,
    is_archived INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS stall_photos (
    id          TEXT PRIMARY KEY,
    stall_id    TEXT NOT NULL REFERENCES stalls(id),
    file_path   TEXT NOT NULL,
    caption     TEXT NOT NULL DEFAULT '',
    uploaded_by TEXT REFERENCES users(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendors (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    contact     TEXT,
    email       TEXT,
    address     TEXT,
    shop_type   TEXT,
    stall_id    TEXT REFERENCES stalls(id) ON DELETE SET NULL,
    status      TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive')),
    user_id     TEXT REFERENCES users(id) ON DELETE SET NULL,
    id_status   TEXT NOT NULL DEFAULT 'None'
                    CHECK(id_status IN ('None','Pending','Approved','Rejected')),
    lease_start TEXT,
    lease_end   TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendor_lifecycle (
    vendor_id   TEXT PRIMARY KEY REFERENCES vendors(id),
    status      TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive','Suspended','Pending')),
    updated_by  TEXT REFERENCES users(id),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS collectors (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    position    TEXT NOT NULL DEFAULT 'Market Collector',
    contact     TEXT,
    status      TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive')),
    user_id     TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS staff_account_documents (
    user_id             TEXT PRIMARY KEY REFERENCES users(id),
    valid_id_path       TEXT NOT NULL,
    papers_path         TEXT NOT NULL,
    submitted_by        TEXT REFERENCES users(id),
    created_at          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS lease_contracts (
    id                  TEXT PRIMARY KEY,
    vendor_id           TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id            TEXT NOT NULL REFERENCES stalls(id),
    start_date          TEXT NOT NULL,
    end_date            TEXT NOT NULL,
    monthly_rate        REAL NOT NULL DEFAULT 0,
    rental_terms        TEXT NOT NULL DEFAULT 'Rent is payable monthly by the due date shown on each bill.',
    status              TEXT NOT NULL DEFAULT 'Active'
                            CHECK(status IN ('Active','Expired','Ended')),
    renewal_requested   INTEGER NOT NULL DEFAULT 0,  -- 0=false, 1=true
    renewal_start_date  TEXT,
    renewal_end_date    TEXT,
    renewal_monthly_rate REAL,
    created_by          TEXT REFERENCES users(id),
    notes               TEXT DEFAULT '',
    created_at          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS stall_applications (
    id                  TEXT PRIMARY KEY,
    vendor_id           TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    preferred_stall_id  TEXT REFERENCES stalls(id) ON DELETE SET NULL,
    business_name       TEXT NOT NULL,
    shop_type           TEXT NOT NULL,
    requirements        TEXT DEFAULT '',
    document_path       TEXT,
    valid_id_path       TEXT,
    requested_lease_start TEXT,
    requested_lease_end TEXT,
    status              TEXT NOT NULL DEFAULT 'Pending'
                            CHECK(status IN ('Pending','In Review','Returned','Approved','Rejected')),
    review_note         TEXT DEFAULT '',
    submitted_at        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    reviewed_by         TEXT REFERENCES users(id),
    reviewed_at         TEXT,
    is_archived         INTEGER NOT NULL DEFAULT 0,
    cancelled_at        TEXT
);

CREATE TABLE IF NOT EXISTS business_categories (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    is_active   INTEGER NOT NULL DEFAULT 1,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS stall_status_history (
    id          TEXT PRIMARY KEY,
    stall_id    TEXT NOT NULL REFERENCES stalls(id) ON DELETE CASCADE,
    old_status  TEXT,
    new_status  TEXT NOT NULL,
    vendor_id   TEXT REFERENCES vendors(id) ON DELETE SET NULL,
    changed_by  TEXT REFERENCES users(id),
    note        TEXT DEFAULT '',
    changed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS bills (
    id          TEXT PRIMARY KEY,
    vendor_id   TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id    TEXT REFERENCES stalls(id),
    type        TEXT NOT NULL,          -- 'Rent', 'Market Fee', etc.
    period      TEXT NOT NULL,          -- 'YYYY-MM'
    due_date    TEXT NOT NULL,
    amount      REAL NOT NULL DEFAULT 0,
    paid        REAL NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'Unpaid'
                    CHECK(status IN ('Unpaid','Partially Paid','Paid','Overdue')),
    note        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS payments (
    id              TEXT PRIMARY KEY,
    bill_id         TEXT REFERENCES bills(id),
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    collector_id    TEXT REFERENCES collectors(id),
    amount          REAL NOT NULL DEFAULT 0,
    method          TEXT NOT NULL DEFAULT 'Cash',
    ref             TEXT,
    date            TEXT NOT NULL,
    time            TEXT,
    stall_no        TEXT,
    type            TEXT,               -- bill type label for display
    status          TEXT NOT NULL DEFAULT 'Confirmed'
                        CHECK(status IN ('Confirmed','Pending','Rejected')),
    proof_file      TEXT,               -- base64 or file path
    cash_tendered   REAL NOT NULL DEFAULT 0,
    lease_id        TEXT REFERENCES lease_contracts(id),
    period          TEXT,
    receipt_id      TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS receipts (
    id              TEXT PRIMARY KEY,
    payment_id      TEXT NOT NULL REFERENCES payments(id),
    receipt_no      TEXT NOT NULL UNIQUE,
    vendor_id       TEXT REFERENCES vendors(id),
    vendor_name     TEXT,
    stall_no        TEXT,
    bill_id         TEXT,
    bill_type       TEXT,
    period          TEXT,
    amount          REAL NOT NULL DEFAULT 0,
    method          TEXT,
    ref             TEXT,
    collector_id    TEXT,
    collector_name  TEXT,
    date            TEXT NOT NULL,
    time            TEXT,
    voided          INTEGER NOT NULL DEFAULT 0,
    void_reason     TEXT DEFAULT '',
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendor_advance_credits (
    id              TEXT PRIMARY KEY,
    payment_id      TEXT NOT NULL UNIQUE REFERENCES payments(id),
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    lease_id        TEXT NOT NULL REFERENCES lease_contracts(id),
    through_period  TEXT NOT NULL,
    amount          REAL NOT NULL DEFAULT 0,
    remaining       REAL NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS utility_bills (
    id              TEXT PRIMARY KEY,
    type            TEXT NOT NULL CHECK(type IN ('Water','Electricity')),
    vendor_id       TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id        TEXT REFERENCES stalls(id),
    period          TEXT NOT NULL,
    due_date        TEXT NOT NULL,
    prev_reading    REAL NOT NULL DEFAULT 0,
    curr_reading    REAL NOT NULL DEFAULT 0,
    usage           REAL NOT NULL DEFAULT 0,
    rate            REAL NOT NULL DEFAULT 0,
    amount          REAL NOT NULL DEFAULT 0,
    paid            REAL NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'Unpaid'
                        CHECK(status IN ('Unpaid','Partially Paid','Paid')),
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS violations (
    id              TEXT PRIMARY KEY,
    vendor_id       TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id        TEXT REFERENCES stalls(id),
    type            TEXT NOT NULL,
    description     TEXT,
    severity        TEXT NOT NULL DEFAULT 'Minor'
                        CHECK(severity IN ('Minor','Moderate','Major')),
    fine            REAL NOT NULL DEFAULT 0,
    fine_paid       REAL NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'Open'
                        CHECK(status IN ('Open','Under Review','Resolved')),
    date            TEXT NOT NULL,
    recorded_by     TEXT,
    resolve_note    TEXT DEFAULT '',
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendor_id_submissions (
    id              TEXT PRIMARY KEY,
    vendor_id       TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    user_id         TEXT REFERENCES users(id),
    front_file      TEXT,               -- base64 data URL
    back_file       TEXT,
    status          TEXT NOT NULL DEFAULT 'Pending'
                        CHECK(status IN ('Pending','Approved','Rejected')),
    reviewed_by     TEXT REFERENCES users(id),
    reviewed_at     TEXT,
    remarks         TEXT DEFAULT '',
    submitted_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendor_reports (
    id              TEXT PRIMARY KEY,
    vendor_id       TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id        TEXT REFERENCES stalls(id),
    title           TEXT NOT NULL,
    category        TEXT NOT NULL,      -- 'Repair','Cleanliness','Safety','Other'
    description     TEXT,
    photo           TEXT,               -- base64 data URL
    status          TEXT NOT NULL DEFAULT 'Open'
                        CHECK(status IN ('Open','In Progress','Resolved')),
    staff_note      TEXT DEFAULT '',
    submitted_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS market_issue_reports (
    id                  TEXT PRIMARY KEY,
    reporter_user_id    TEXT NOT NULL REFERENCES users(id),
    reporter_vendor_id  TEXT REFERENCES vendors(id),
    is_anonymous        INTEGER NOT NULL DEFAULT 0,
    target_role         TEXT NOT NULL,
    target_user_id      TEXT REFERENCES users(id),
    target_vendor_id    TEXT REFERENCES vendors(id),
    stall_id            TEXT REFERENCES stalls(id),
    title               TEXT NOT NULL,
    category            TEXT NOT NULL,
    description         TEXT NOT NULL,
    photo               TEXT,
    status              TEXT NOT NULL DEFAULT 'Open' CHECK(status IN ('Open','In Progress','Resolved')),
    staff_note          TEXT DEFAULT '',
    submitted_at        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS market_issue_notices (
    id              TEXT PRIMARY KEY,
    report_id       TEXT NOT NULL,
    target_user_id  TEXT NOT NULL REFERENCES users(id),
    description     TEXT NOT NULL,
    issued_by       TEXT REFERENCES users(id),
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS daily_collection_reports (
    id                  TEXT PRIMARY KEY,
    date                TEXT NOT NULL,
    collector_id        TEXT REFERENCES collectors(id),
    collector_name      TEXT,
    total_cash          REAL NOT NULL DEFAULT 0,
    total_online        REAL NOT NULL DEFAULT 0,
    total_amount        REAL NOT NULL DEFAULT 0,
    transaction_count   INTEGER NOT NULL DEFAULT 0,
    notes               TEXT DEFAULT '',
    submitted_at        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    status              TEXT NOT NULL DEFAULT 'Submitted'
);

CREATE TABLE IF NOT EXISTS notifications (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type        TEXT NOT NULL DEFAULT 'default',
    message     TEXT NOT NULL,
    link        TEXT DEFAULT '#',
    is_read     INTEGER NOT NULL DEFAULT 0,
    is_archived INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id          TEXT PRIMARY KEY,
    user_id     TEXT,
    user_name   TEXT,
    action      TEXT NOT NULL,
    entity      TEXT,
    entity_id   TEXT,
    detail      TEXT,
    timestamp   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS utility_rates (
    id              TEXT PRIMARY KEY,
    type            TEXT NOT NULL CHECK(type IN ('Water','Electricity')),
    rate            REAL NOT NULL,
    unit            TEXT NOT NULL,
    effective_date  TEXT NOT NULL,
    set_by          TEXT REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS violation_types (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    default_fine    REAL NOT NULL DEFAULT 0,
    severity        TEXT NOT NULL DEFAULT 'Minor',
    auto_apply      INTEGER NOT NULL DEFAULT 0
);

-- Indexes for common lookups
CREATE INDEX IF NOT EXISTS idx_bills_vendor        ON bills(vendor_id);
CREATE INDEX IF NOT EXISTS idx_bills_status        ON bills(status);
CREATE INDEX IF NOT EXISTS idx_payments_vendor     ON payments(vendor_id);
CREATE INDEX IF NOT EXISTS idx_payments_status     ON payments(status);
CREATE INDEX IF NOT EXISTS idx_receipts_vendor     ON receipts(vendor_id);
CREATE INDEX IF NOT EXISTS idx_violations_vendor   ON violations(vendor_id);
CREATE INDEX IF NOT EXISTS idx_notifs_user         ON notifications(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_entity        ON audit_logs(entity, entity_id);
CREATE INDEX IF NOT EXISTS idx_leases_vendor       ON lease_contracts(vendor_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_lease_per_stall
    ON lease_contracts(stall_id) WHERE status='Active';
CREATE INDEX IF NOT EXISTS idx_applications_vendor ON stall_applications(vendor_id);
CREATE INDEX IF NOT EXISTS idx_applications_status ON stall_applications(status);
CREATE INDEX IF NOT EXISTS idx_stall_history       ON stall_status_history(stall_id, changed_at);
CREATE INDEX IF NOT EXISTS idx_utility_vendor      ON utility_bills(vendor_id);

-- Market records are retained. Use status/archive fields for lifecycle changes.
CREATE TRIGGER IF NOT EXISTS prevent_delete_users BEFORE DELETE ON users BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_stalls BEFORE DELETE ON stalls BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_stall_photos BEFORE DELETE ON stall_photos BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_vendors BEFORE DELETE ON vendors BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_collectors BEFORE DELETE ON collectors BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_staff_account_documents BEFORE DELETE ON staff_account_documents BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_lease_contracts BEFORE DELETE ON lease_contracts BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_stall_applications BEFORE DELETE ON stall_applications BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_stall_status_history BEFORE DELETE ON stall_status_history BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_bills BEFORE DELETE ON bills BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_payments BEFORE DELETE ON payments BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_receipts BEFORE DELETE ON receipts BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_utility_bills BEFORE DELETE ON utility_bills BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_violations BEFORE DELETE ON violations BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_vendor_id_submissions BEFORE DELETE ON vendor_id_submissions BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_vendor_reports BEFORE DELETE ON vendor_reports BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_daily_collection_reports BEFORE DELETE ON daily_collection_reports BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_notifications BEFORE DELETE ON notifications BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_audit_logs BEFORE DELETE ON audit_logs BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_utility_rates BEFORE DELETE ON utility_rates BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_violation_types BEFORE DELETE ON violation_types BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_business_categories BEFORE DELETE ON business_categories BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
"""

# ──────────────────────────────────────────────────────────────
# ID GENERATOR
# ──────────────────────────────────────────────────────────────
def next_id(conn, table, prefix, id_col="id"):
    """Generate next prefixed ID like 'VND-007' based on existing rows."""
    cur = conn.execute(f"SELECT {id_col} FROM {table} ORDER BY {id_col}")
    rows = cur.fetchall()
    nums = []
    for r in rows:
        try:
            parts = r[0].split("-")
            nums.append(int(parts[-1]))
        except (ValueError, IndexError, TypeError):
            pass
    nxt = (max(nums) + 1) if nums else 1
    return f"{prefix}-{nxt:03d}"


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def auditlog(conn, user_id, user_name, action, entity=None, entity_id=None, detail=""):
    """Persist an auditable record for an important business action."""
    conn.execute(
        "INSERT INTO audit_logs(id,user_id,user_name,action,entity,entity_id,detail,timestamp) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (next_id(conn, "audit_logs", "AUD"), user_id, user_name, action,
         entity, entity_id, detail, now_str()),
    )


def notify_user(conn, user_id, kind, message, link="#"):
    if not user_id:
        return
    conn.execute(
        "INSERT INTO notifications(id,user_id,type,message,link,is_read,created_at) "
        "VALUES(?,?,?,?,?,0,?)",
        (next_id(conn, "notifications", "NTF"), user_id, kind, message, link, now_str()),
    )


def notify_welcome(conn, user_id):
    notify_user(
        conn,
        user_id,
        "welcome",
        WELCOME_NOTIFICATION_MESSAGE,
        "/portal",
    )


def notify_role(conn, role, kind, message, link="#"):
    for row in conn.execute("SELECT id FROM users WHERE role=? AND status='Active'", (role,)):
        notify_user(conn, row["id"], kind, message, link)


# ──────────────────────────────────────────────────────────────
# SCHEMA INIT
# ──────────────────────────────────────────────────────────────
def init_db():
    conn = get_db()
    conn.executescript(SCHEMA)
    notification_columns = {row["name"] for row in conn.execute("PRAGMA table_info(notifications)")}
    if "is_archived" not in notification_columns:
        conn.execute("ALTER TABLE notifications ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0")
    bill_columns = {row["name"] for row in conn.execute("PRAGMA table_info(bills)")}
    if "note" not in bill_columns:
        conn.execute("ALTER TABLE bills ADD COLUMN note TEXT NOT NULL DEFAULT ''")
    report_columns = {row["name"] for row in conn.execute("PRAGMA table_info(vendor_reports)")}
    if "target_role" not in report_columns:
        conn.execute("ALTER TABLE vendor_reports ADD COLUMN target_role TEXT NOT NULL DEFAULT 'Stall'")
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(stall_applications)")}
    if "valid_id_path" not in columns:
        conn.execute("ALTER TABLE stall_applications ADD COLUMN valid_id_path TEXT")
    if "requested_lease_start" not in columns:
        conn.execute("ALTER TABLE stall_applications ADD COLUMN requested_lease_start TEXT")
    if "requested_lease_end" not in columns:
        conn.execute("ALTER TABLE stall_applications ADD COLUMN requested_lease_end TEXT")
    if "is_archived" not in columns:
        conn.execute("ALTER TABLE stall_applications ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0")
    if "cancelled_at" not in columns:
        conn.execute("ALTER TABLE stall_applications ADD COLUMN cancelled_at TEXT")
    payment_columns = {row["name"] for row in conn.execute("PRAGMA table_info(payments)")}
    if "cash_tendered" not in payment_columns:
        conn.execute("ALTER TABLE payments ADD COLUMN cash_tendered REAL NOT NULL DEFAULT 0")
    if "lease_id" not in payment_columns:
        conn.execute("ALTER TABLE payments ADD COLUMN lease_id TEXT REFERENCES lease_contracts(id)")
    if "period" not in payment_columns:
        conn.execute("ALTER TABLE payments ADD COLUMN period TEXT")
    stall_columns = {row["name"] for row in conn.execute("PRAGMA table_info(stalls)")}
    if "category" not in stall_columns:
        conn.execute("ALTER TABLE stalls ADD COLUMN category TEXT NOT NULL DEFAULT 'General'")
    if "is_archived" not in stall_columns:
        conn.execute("ALTER TABLE stalls ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0")
    lease_columns = {row["name"] for row in conn.execute("PRAGMA table_info(lease_contracts)")}
    if "rental_terms" not in lease_columns:
        conn.execute("ALTER TABLE lease_contracts ADD COLUMN rental_terms TEXT NOT NULL DEFAULT 'Rent is payable monthly by the due date shown on each bill.'")
    for column, definition in (("renewal_start_date", "TEXT"), ("renewal_end_date", "TEXT"), ("renewal_monthly_rate", "REAL")):
        if column not in lease_columns:
            conn.execute(f"ALTER TABLE lease_contracts ADD COLUMN {column} {definition}")
    conn.commit()
    _seed_if_empty(conn)
    _ensure_market_plan_data(conn)
    conn.execute("INSERT OR IGNORE INTO vendor_lifecycle(vendor_id,status) SELECT id,status FROM vendors")
    conn.commit()
    conn.close()


def deployment_reset_preview(conn, upload_dir):
    admin = conn.execute(
        "SELECT id,name,username FROM users WHERE username=? AND role='supervisor'",
        (RESET_ADMIN_USERNAME,),
    ).fetchone()
    if not admin:
        raise RuntimeError(
            f"Cannot reset data: the administrator account '{RESET_ADMIN_USERNAME}' was not found."
        )

    record_counts = {
        table: conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        for table in RESET_DELETE_TABLES
    }
    record_counts["users"] = conn.execute(
        "SELECT COUNT(*) FROM users WHERE id<>?", (admin["id"],)
    ).fetchone()[0]
    rate_attributions = conn.execute(
        "SELECT COUNT(*) FROM utility_rates WHERE set_by IS NOT NULL AND set_by<>?",
        (admin["id"],),
    ).fetchone()[0]
    upload_count = 0
    if os.path.isdir(upload_dir):
        with os.scandir(upload_dir) as entries:
            upload_count = sum(entry.is_file(follow_symlinks=False) for entry in entries)

    return {
        "admin": dict(admin),
        "record_counts": record_counts,
        "stall_count": conn.execute("SELECT COUNT(*) FROM stalls").fetchone()[0],
        "upload_count": upload_count,
        "rate_attributions": rate_attributions,
    }


def reset_deployment_data(conn, upload_dir):
    """Clear test activity while preserving stall details and the admin account."""
    preview = deployment_reset_preview(conn, upload_dir)
    admin_id = preview["admin"]["id"]
    upload_paths = []
    if os.path.isdir(upload_dir):
        with os.scandir(upload_dir) as entries:
            upload_paths = [
                entry.path for entry in entries if entry.is_file(follow_symlinks=False)
            ]

    conn.execute("BEGIN IMMEDIATE")
    try:
        protected_triggers = conn.execute(
            "SELECT name,sql FROM sqlite_master "
            "WHERE type='trigger' AND name LIKE 'prevent_delete_%' "
            "AND tbl_name IN (" + ",".join("?" for _ in RESET_DELETE_TABLES + ("users",)) + ")",
            RESET_DELETE_TABLES + ("users",),
        ).fetchall()
        for trigger in protected_triggers:
            trigger_name = trigger["name"].replace('"', '""')
            conn.execute(f'DROP TRIGGER "{trigger_name}"')

        for table in RESET_DELETE_TABLES:
            conn.execute(f'DELETE FROM "{table}"')

        conn.execute("UPDATE utility_rates SET set_by=NULL WHERE set_by<>?", (admin_id,))
        conn.execute(
            "UPDATE stalls SET status='Available',vendor_id=NULL,updated_at=?",
            (now_str(),),
        )
        conn.execute("DELETE FROM users WHERE id<>?", (admin_id,))
        conn.execute(
            "UPDATE users SET status='Active' WHERE id=?",
            (admin_id,),
        )
        notify_welcome(conn, admin_id)

        if conn.execute(
            "SELECT 1 FROM users WHERE id<>? LIMIT 1", (admin_id,)
        ).fetchone():
            raise RuntimeError("Deployment reset did not remove all non-admin accounts.")
        if conn.execute("SELECT 1 FROM vendors LIMIT 1").fetchone():
            raise RuntimeError("Deployment reset did not clear vendor profiles.")
        if conn.execute(
            "SELECT 1 FROM stalls WHERE status<>'Available' OR vendor_id IS NOT NULL LIMIT 1"
        ).fetchone():
            raise RuntimeError("Deployment reset did not clear stall assignments.")
        if conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id=?", (admin_id,)
        ).fetchone()[0] != 1:
            raise RuntimeError("Deployment reset did not create exactly one welcome notification.")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Deployment reset would leave invalid foreign-key references.")

        for trigger in protected_triggers:
            conn.execute(trigger["sql"])
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    removed_uploads = 0
    for path in upload_paths:
        os.remove(path)
        removed_uploads += 1

    return {
        "admin": preview["admin"],
        "stalls_preserved": preview["stall_count"],
        "records_cleared": preview["record_counts"],
        "uploads_removed": removed_uploads,
    }


def _legacy_plan_position(map_x, map_y):
    try:
        x, y = float(map_x or 0), float(map_y or 0)
    except (TypeError, ValueError):
        return None
    if not (0 < x <= 100 and 0 < y <= 100):
        return None
    col = max(0, min(4, round((x - 12) / 10)))
    row = max(0, min(2, round((y - 15) / 20)))
    block = PLAN_BLOCKS[0] if col < 2 else PLAN_BLOCKS[1] if col == 2 else PLAN_BLOCKS[2]
    return (69, 325, 641, 943, 1212)[col], block[2][row]


def _ensure_market_plan_data(conn):
    """Keep every drawn stall dot backed by a durable SQLite stall record."""
    categories = (
        "Fish and seafood", "Meat and poultry", "Vegetables", "Fruits", "Rice and grains",
        "Dry goods", "Cooked food", "Baked goods", "Household goods", "Other",
    )
    if not conn.execute("SELECT 1 FROM business_categories LIMIT 1").fetchone():
        for order, name in enumerate(categories, 1):
            conn.execute("INSERT INTO business_categories(id,name,sort_order) VALUES(?,?,?)",
                         (f"CAT-{order:03d}", name, order))

    slots = [(block_index, x, y) for block_index, block in enumerate(PLAN_BLOCKS)
             for y in block[2] for x in block[1]]
    used = set()
    for row in conn.execute("SELECT map_x,map_y FROM stalls"):
        x, y = float(row["map_x"] or 0), float(row["map_y"] or 0)
        point = _legacy_plan_position(x, y)
        if not point and 0 < x < 1252 and 0 < y < 594:
            point = (round(x), round(y))
        if point:
            used.add(point)
    occupied = set(used)
    free = [(block_index, x, y) for block_index, x, y in slots if (x, y) not in used]
    existing_count = conn.execute("SELECT COUNT(*) FROM stalls").fetchone()[0]
    target_count = max(68, existing_count)
    for block_index, x, y in free[:max(0, target_count - existing_count)]:
        block_name, _xs, _ys, prefix = PLAN_BLOCKS[block_index]
        block = PLAN_BLOCKS[block_index]
        slot_number = block[1].index(x) + 1 + len(block[1]) * block[2].index(y)
        stall_id = next_id(conn, "stalls", "STL")
        base_number = f"{prefix}-{slot_number:02d}"
        number = base_number
        suffix = 1
        while conn.execute("SELECT 1 FROM stalls WHERE number=?", (number,)).fetchone():
            number = f"{base_number}-P{suffix}"
            suffix += 1
        conn.execute(
            "INSERT INTO stalls(id,number,section,length,width,rate,status,map_x,map_y,created_at,updated_at) "
            "VALUES(?,?,?,?,?,100,'Available',?,?,?,?)",
            (stall_id, number, block_name, 3, 3, x, y, now_str(), now_str()),
        )
        conn.execute(
            "INSERT INTO stall_status_history(id,stall_id,old_status,new_status,note,changed_at) VALUES(?,?,NULL,'Available','Stall added to supplied market plan',?)",
            (next_id(conn, "stall_status_history", "STH"), stall_id, now_str()),
        )
    conn.commit()


# ──────────────────────────────────────────────────────────────
# DEMO ACCOUNTS
# ──────────────────────────────────────────────────────────────
def _seed_if_empty(conn):
    """Create the documented demo logins on a new database only."""
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return
    ts = now_str()
    demo_users = [
        ("U-001", "Perez Visor", "perezvisor", "perez@market.gov.ph", "supervisor", "0912-001-0001", "Minglanilla, Cebu", "perez123"),
        ("U-002", "Jet Collector", "jetcollector", "jet@market.gov.ph", "collector", "0912-001-0002", "Minglanilla, Cebu", "jet123"),
        ("U-003", "Gimang Vendor", "gimangvendor", "genemark@mail.com", "vendor", "0912-111-2222", "Cebu City", "gimang123"),
        ("U-004", "Ana Staff", "anastaff", "ana@market.gov.ph", "staff", "0912-001-0004", "Minglanilla, Cebu", "ana123"),
        ("U-005", "Nikka Vendor2", "nikkavendor", "nikka@mail.com", "vendor", "0934-333-4444", "Talisay City", "nikka123"),
    ]
    for user_id, name, username, email, role, contact, address, password in demo_users:
        conn.execute(
            "INSERT INTO users(id,name,username,email,password,role,contact,address,status,created_at) VALUES(?,?,?,?,?,?,?,?,'Active',?)",
            (user_id, name, username, email, generate_password_hash(password), role, contact, address, ts),
        )
    for vendor_id, user_id, name, contact, email, address in (
        ("VND-001", "U-003", "Gimang Vendor", "0912-111-2222", "genemark@mail.com", "Cebu City"),
        ("VND-002", "U-005", "Nikka Vendor2", "0934-333-4444", "nikka@mail.com", "Talisay City"),
    ):
        conn.execute(
            "INSERT INTO vendors(id,name,contact,email,address,status,user_id,id_status,created_at,updated_at) VALUES(?,?,?,?,?,'Active',?,'None',?,?)",
            (vendor_id, name, contact, email, address, user_id, ts, ts),
        )
    conn.commit()
