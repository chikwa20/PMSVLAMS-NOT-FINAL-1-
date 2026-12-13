"""
db.pay — Neon PostgreSQL connection, schema, and seed-data loader.
Set DATABASE_URL to the Neon connection string before calling get_db().
"""
import os
import re
from datetime import datetime, timedelta, timezone

from werkzeug.security import generate_password_hash

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

MANILA_TIMEZONE = timezone(timedelta(hours=8))
DB_PATH = os.path.join(os.path.dirname(__file__), "publicmarket.db")

def _replace_placeholders(sql):
    """Translate SQLite question-mark placeholders outside SQL literals/comments."""
    output = []
    quote = None
    line_comment = False
    block_comment = False
    index = 0

    while index < len(sql):
        char = sql[index]
        next_char = sql[index + 1] if index + 1 < len(sql) else ""

        if line_comment:
            output.append(char)
            if char == "\n":
                line_comment = False
        elif block_comment:
            output.append(char)
            if char == "*" and next_char == "/":
                output.append(next_char)
                index += 1
                block_comment = False
        elif quote:
            output.append(char)
            if char == quote:
                if next_char == quote:
                    output.append(next_char)
                    index += 1
                else:
                    quote = None
            elif char == "\\" and quote == "'":
                if next_char:
                    output.append(next_char)
                    index += 1
        elif char in ("'", '"', "`"):
            quote = char
            output.append(char)
        elif char == "-" and next_char == "-":
            output.extend((char, next_char))
            index += 1
            line_comment = True
        elif char == "/" and next_char == "*":
            output.extend((char, next_char))
            index += 1
            block_comment = True
        elif char == "?":
            output.append("%s")
        else:
            output.append(char)
        index += 1

    return "".join(output)


def _translate_sql(sql):
    """Translate remaining SQLite-style call-site SQL to PostgreSQL."""
    statement = sql.strip()
    table_info = re.fullmatch(r"PRAGMA\s+table_info\(([A-Za-z_][A-Za-z0-9_]*)\)", statement, re.I)
    if table_info:
        return (
            "SELECT column_name AS name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = %s",
            (table_info.group(1).lower(),),
        )
    if re.match(r"^PRAGMA\s+foreign_key_check\b", statement, re.I):
        return (
            "SELECT conrelid::regclass::text AS table, NULL::text AS rowid, "
            "confrelid::regclass::text AS parent, 0 AS fkid "
            "FROM pg_constraint WHERE contype = 'f' AND NOT convalidated",
            None,
        )
    if re.match(r"^PRAGMA\b", statement, re.I):
        raise ValueError(f"Unsupported SQLite PRAGMA for PostgreSQL: {statement}")

    statement = _replace_placeholders(statement)
    statement = re.sub(r"\bBEGIN\s+IMMEDIATE\b", "BEGIN", statement, flags=re.I)
    statement = re.sub(
        r"\b([A-Za-z_][A-Za-z0-9_.]*)\s*=\s*(%s)\s+COLLATE\s+NOCASE\b",
        r"LOWER(\1) = LOWER(\2)",
        statement,
        flags=re.I,
    )
    statement = re.sub(
        r"datetime\(\s*'now'\s*,\s*'localtime'\s*\)",
        "to_char(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Manila', 'YYYY-MM-DD HH24:MI:SS')",
        statement,
        flags=re.I,
    )
    statement = re.sub(
        r"date\(\s*'now'\s*,\s*'localtime'\s*\)",
        "to_char(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Manila', 'YYYY-MM-DD')",
        statement,
        flags=re.I,
    )
    statement = re.sub(
    r"date\(\s*(%s|[A-Za-z_][A-Za-z0-9_.]*)\s*,\s*'\+(\d+)\s+days?'\s*\)",
    r"to_char(to_date(\1, 'YYYY-MM-DD') + INTERVAL '\2 days', 'YYYY-MM-DD')",
    statement,
    flags=re.I,
    )
    statement = re.sub(
        r"datetime\(\s*'now'\s*,\s*'localtime'\s*,\s*'-(\d+)\s+days?'\s*\)",
        r"(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Manila' - INTERVAL '\1 days')",
        statement,
        flags=re.I,
    )
    statement = re.sub(
        r"datetime\((COALESCE\([^()]*\))\)",
        r"(\1)::timestamp",
        statement,
        flags=re.I,
    )
    statement = re.sub(
        r"strftime\(\s*'%Y-W%W'\s*,\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\)",
        r"to_char(to_date(\1, 'YYYY-MM-DD'), 'YYYY-\"W\"IW')",
        statement,
        flags=re.I,
    )
    statement = re.sub(
        r"strftime\(\s*'%Y-%m'\s*,\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\)",
        r"to_char(to_date(\1, 'YYYY-MM-DD'), 'YYYY-MM')",
        statement,
        flags=re.I,
    )
    statement = re.sub(
        r"strftime\(\s*'%Y'\s*,\s*([A-Za-z_][A-Za-z0-9_.]*)\s*\)",
        r"to_char(to_date(\1, 'YYYY-MM-DD'), 'YYYY')",
        statement,
        flags=re.I,
    )
    statement = re.sub(
        r"printf\('%04d',\s*CAST\(substr\(([\w.]+),\s*instr\(\1,\s*'-'\)\s*\+\s*1\)\s+AS\s+INTEGER\)\)",
        r"lpad(split_part(\1, '-', 2), 4, '0')",
        statement,
        flags=re.I,
    )
    statement = re.sub(r"\bCOLLATE\s+NOCASE\b", "", statement, flags=re.I)
    if re.match(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", statement, re.I):
        statement = re.sub(
            r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b",
            "INSERT INTO",
            statement,
            flags=re.I,
        )
        if "ON CONFLICT" not in statement.upper():
            statement = statement.rstrip(";") + " ON CONFLICT DO NOTHING"
    return statement, None


class PgCursorWrapper:
    def __init__(self, cursor):
        self._cursor = cursor

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def __iter__(self):
        return iter(self._cursor.fetchall())

    @property
    def rowcount(self):
        return self._cursor.rowcount

    @property
    def lastrowid(self):
        return None


class PgConnectionWrapper:
    """Expose the query and transaction methods used by this module."""

    def __init__(self, dsn):
        import psycopg2
        from psycopg2.extras import DictCursor

        self._connection = psycopg2.connect(
            dsn,
            options="-c timezone=Asia/Manila",
        )
        self._dict_cursor = DictCursor
        self.IntegrityError = psycopg2.IntegrityError
        self.OperationalError = psycopg2.OperationalError

    def execute(self, sql, params=None):
        translated_sql, translated_params = _translate_sql(sql)

        cursor = self._connection.cursor(
            cursor_factory=self._dict_cursor
        )
        if translated_sql is not None:
            bound_params = translated_params if translated_params is not None else params
            if bound_params is None:
                cursor.execute(translated_sql)
            else:
                cursor.execute(translated_sql, tuple(bound_params))
        return PgCursorWrapper(cursor)

    def executescript(self, script):
        cursor = self._connection.cursor()
        try:
            cursor.execute(script)
        finally:
            cursor.close()

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()


RESET_ADMIN_USERNAME = "perezvisor"
WELCOME_NOTIFICATION_MESSAGE = (
    "Welcome to the Minglanilla Public Market management portal."
)
RESET_DELETE_TABLES = (
    "bill_advance_allocations",
    "vendor_advance_credits",
    "receipts",
    "payments",
    "bills",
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
    "lease_renewal_requests",
    "lease_contracts",
    "stall_status_history",
    "collectors",
    "stall_photos",
    "vendors",
)

PLAN_BLOCKS = (
    ("West Block", (69, 116, 173, 220, 278, 325, 389, 436), (169, 225, 281), "W"),
    ("Central Block", (546, 593, 641, 688, 737), (138, 194, 251, 297), "C"),
    ("East Block", (840, 887, 943, 990, 1060, 1108, 1165, 1212), (144, 202, 258), "E"),
)

DEFAULT_SECTIONS = (
    ("SEC-001", "West Block", "W", 1),
    ("SEC-002", "Central Block", "C", 2),
    ("SEC-003", "East Block", "E", 3),
)

DEFAULT_CATEGORIES = (
    ("CAT-000", "General", 1, 0),
    ("CAT-001", "Fish and seafood", 1, 1),
    ("CAT-002", "Meat and poultry", 1, 2),
    ("CAT-003", "Vegetables", 1, 3),
    ("CAT-004", "Fruits", 1, 4),
    ("CAT-005", "Rice and grains", 1, 5),
    ("CAT-006", "Dry goods", 1, 6),
    ("CAT-007", "Cooked food", 1, 7),
    ("CAT-008", "Baked goods", 1, 8),
    ("CAT-009", "Household goods", 1, 9),
    ("CAT-010", "Other", 1, 10),
)

DEFAULT_VIOLATION_TYPES = (
    ("VT-001", "Market notice", 0.0, "Minor", 0),
)


def get_db():
    """Return a Neon PostgreSQL connection."""
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL must be set to connect to Neon PostgreSQL.")
    return PgConnectionWrapper(DATABASE_URL)


def dict_row(row):
    """Convert SQLite or PostgreSQL row data to a plain dict (None-safe)."""
    if row is None:
        return None
    return dict(row)


def dict_rows(rows):
    return [dict(r) for r in rows]


def email_in_use(conn, email, exclude_user_id=None):
    normalized_email = (email or "").strip()
    if not normalized_email:
        return False
    query = "SELECT 1 FROM users WHERE lower(trim(email))=lower(?)"
    params = [normalized_email]
    if exclude_user_id is not None:
        query += " AND id<>?"
        params.append(exclude_user_id)
    return conn.execute(query + " LIMIT 1", params).fetchone() is not None


# ──────────────────────────────────────────────────────────────
# 3NF SCHEMA
# ──────────────────────────────────────────────────────────────
_SQLITE_SCHEMA_TEMPLATE = """
PRAGMA foreign_keys = ON;

-- ── LOOKUP / REFERENCE TABLES ────────────────────────────────
CREATE TABLE IF NOT EXISTS sections (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    code        TEXT NOT NULL UNIQUE,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS business_categories (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    is_active   INTEGER NOT NULL DEFAULT 1,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS violation_types (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    default_fine    REAL NOT NULL DEFAULT 0,
    severity        TEXT NOT NULL DEFAULT 'Minor'
                        CHECK(severity IN ('Minor','Moderate','Major')),
    auto_apply      INTEGER NOT NULL DEFAULT 0
);

-- ── PEOPLE / ACCOUNTS ────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    username    TEXT NOT NULL UNIQUE,
    email       TEXT,
    password    TEXT NOT NULL,
    role        TEXT NOT NULL CHECK(role IN ('supervisor','staff','collector','vendor')),
    contact     TEXT,
    address     TEXT,
    status      TEXT NOT NULL DEFAULT 'Active'
                    CHECK(status IN ('Active','Suspended','Inactive')),
    is_archived INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_nocase
    ON users(username COLLATE NOCASE);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique
    ON users(lower(trim(email)))
    WHERE email IS NOT NULL AND trim(email) <> '';

CREATE TABLE IF NOT EXISTS system_settings (
    setting_key   TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL,
    updated_by    TEXT REFERENCES users(id),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS staff_account_documents (
    user_id         TEXT PRIMARY KEY REFERENCES users(id),
    valid_id_path   TEXT NOT NULL,
    papers_path     TEXT NOT NULL,
    submitted_by    TEXT REFERENCES users(id),
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendors (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL UNIQUE REFERENCES users(id),
    shop_type   TEXT,
    id_status   TEXT NOT NULL DEFAULT 'None'
                    CHECK(id_status IN ('None','Pending','Approved','Rejected')),
    status      TEXT NOT NULL DEFAULT 'Active'
                    CHECK(status IN ('Active','Inactive','Suspended','Pending')),
    updated_by  TEXT REFERENCES users(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS collectors (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL UNIQUE REFERENCES users(id),
    position    TEXT NOT NULL DEFAULT 'Market Collector',
    status      TEXT NOT NULL DEFAULT 'Active'
                    CHECK(status IN ('Active','Suspended','Inactive')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- ── STALLS / INVENTORY ───────────────────────────────────────
CREATE TABLE IF NOT EXISTS stalls (
    id          TEXT PRIMARY KEY,
    number      TEXT NOT NULL UNIQUE,
    section_id  TEXT NOT NULL REFERENCES sections(id),
    category_id TEXT NOT NULL REFERENCES business_categories(id),
    length      REAL NOT NULL DEFAULT 3,
    width       REAL NOT NULL DEFAULT 3,
    rate        REAL NOT NULL DEFAULT 100,
    status      TEXT NOT NULL DEFAULT 'Available'
                    CHECK(status IN ('Available','Occupied','Reserved','Maintenance','For Application')),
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
    is_archived INTEGER NOT NULL DEFAULT 0 CHECK(is_archived IN (0,1)),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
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

-- ── APPLICATIONS / LEASES ────────────────────────────────────
CREATE TABLE IF NOT EXISTS stall_applications (
    id                    TEXT PRIMARY KEY,
    vendor_id             TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    preferred_stall_id    TEXT REFERENCES stalls(id) ON DELETE SET NULL,
    business_name         TEXT NOT NULL,
    shop_type             TEXT NOT NULL,
    requirements          TEXT DEFAULT '',
    document_path         TEXT,
    valid_id_path         TEXT,
    requested_lease_start TEXT,
    requested_lease_end   TEXT,
    status                TEXT NOT NULL DEFAULT 'Pending'
                              CHECK(status IN ('Pending','In Review','Returned','Approved','Rejected')),
    review_note           TEXT DEFAULT '',
    submitted_at          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    reviewed_by           TEXT REFERENCES users(id),
    reviewed_at           TEXT,
    last_activity_at      TEXT,
    is_archived           INTEGER NOT NULL DEFAULT 0,
    cancelled_at          TEXT
);

CREATE TABLE IF NOT EXISTS lease_contracts (
    id                TEXT PRIMARY KEY,
    vendor_id         TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id          TEXT NOT NULL REFERENCES stalls(id),
    start_date        TEXT NOT NULL,
    end_date          TEXT NOT NULL,
    monthly_rate      REAL NOT NULL DEFAULT 0,
    rental_terms      TEXT NOT NULL DEFAULT 'Rent is payable monthly by the due date shown on each bill.',
    status            TEXT NOT NULL DEFAULT 'Active'
                          CHECK(status IN ('Active','Expired','Ended')),
    original_end_date TEXT,
    ended_at          TEXT,
    ended_by          TEXT REFERENCES users(id),
    end_reason        TEXT NOT NULL DEFAULT '',
    created_by        TEXT REFERENCES users(id),
    notes             TEXT DEFAULT '',
    created_at        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS lease_renewal_requests (
    id           TEXT PRIMARY KEY,
    lease_id     TEXT NOT NULL REFERENCES lease_contracts(id),
    start_date   TEXT NOT NULL,
    end_date     TEXT NOT NULL,
    monthly_rate REAL NOT NULL,
    status       TEXT NOT NULL DEFAULT 'Requested'
                     CHECK(status IN ('Requested','Approved','Rejected','Cancelled')),
    requested_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    reviewed_by  TEXT REFERENCES users(id),
    reviewed_at  TEXT,
    note         TEXT DEFAULT ''
);

-- ── BILLING / PAYMENTS / RECEIPTS ────────────────────────────
CREATE TABLE IF NOT EXISTS bills (
    id              TEXT PRIMARY KEY,
    vendor_id       TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id        TEXT REFERENCES stalls(id),
    lease_id        TEXT REFERENCES lease_contracts(id),
    type            TEXT NOT NULL,
    period          TEXT NOT NULL,
    due_date        TEXT NOT NULL,
    amount          REAL NOT NULL DEFAULT 0,
    note            TEXT NOT NULL DEFAULT '',
    rent_start      TEXT,
    rent_end        TEXT,
    source_bill_id  TEXT REFERENCES bills(id),
    fee_date        TEXT,
    reference_no    TEXT,
    checkout_id     TEXT,
    checkout_amount REAL,
    -- Active Maya checkout attempt only. Paid/Overdue/Partially Paid are derived in bill_balances.
    checkout_status TEXT NOT NULL DEFAULT 'unpaid'
                        CHECK(checkout_status IN ('unpaid','pending','failed')),
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS payments (
    id              TEXT PRIMARY KEY,
    bill_id         TEXT REFERENCES bills(id),
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    collector_id    TEXT REFERENCES collectors(id),
    lease_id        TEXT REFERENCES lease_contracts(id),
    amount          REAL NOT NULL DEFAULT 0,
    method          TEXT NOT NULL DEFAULT 'Cash'
                        CHECK(method IN ('Cash','Maya Checkout')),
    ref             TEXT,
    date            TEXT NOT NULL,
    time            TEXT,
    status          TEXT NOT NULL DEFAULT 'Confirmed'
                        CHECK(status IN ('Confirmed','Pending','Rejected')),
    proof_file      TEXT,
    cash_tendered   REAL NOT NULL DEFAULT 0,
    checkout_id     TEXT,
    advance_period  TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS receipts (
    id          TEXT PRIMARY KEY,
    payment_id  TEXT NOT NULL UNIQUE REFERENCES payments(id),
    date        TEXT NOT NULL,
    time        TEXT,
    voided      INTEGER NOT NULL DEFAULT 0,
    void_reason TEXT DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendor_advance_credits (
    id             TEXT PRIMARY KEY,
    payment_id     TEXT NOT NULL UNIQUE REFERENCES payments(id),
    vendor_id      TEXT NOT NULL REFERENCES vendors(id),
    lease_id       TEXT NOT NULL REFERENCES lease_contracts(id),
    through_period TEXT NOT NULL,
    amount         REAL NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS bill_advance_allocations (
    id         TEXT PRIMARY KEY,
    bill_id    TEXT NOT NULL REFERENCES bills(id),
    credit_id  TEXT NOT NULL REFERENCES vendor_advance_credits(id),
    amount     REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- ── COMPLIANCE / REPORTS / COMMS ─────────────────────────────
CREATE TABLE IF NOT EXISTS violations (
    id                TEXT PRIMARY KEY,
    vendor_id         TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id          TEXT REFERENCES stalls(id),
    violation_type_id TEXT NOT NULL REFERENCES violation_types(id),
    description       TEXT,
    fine              REAL NOT NULL DEFAULT 0,
    status            TEXT NOT NULL DEFAULT 'Open'
                          CHECK(status IN ('Open','Under Review','Resolved')),
    date              TEXT NOT NULL,
    recorded_by       TEXT REFERENCES users(id),
    resolve_note      TEXT DEFAULT '',
    created_at        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendor_id_submissions (
    id           TEXT PRIMARY KEY,
    vendor_id    TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    user_id      TEXT REFERENCES users(id),
    front_file   TEXT,
    back_file    TEXT,
    status       TEXT NOT NULL DEFAULT 'Pending'
                     CHECK(status IN ('Pending','Approved','Rejected')),
    reviewed_by  TEXT REFERENCES users(id),
    reviewed_at  TEXT,
    remarks      TEXT DEFAULT '',
    submitted_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS vendor_reports (
    id           TEXT PRIMARY KEY,
    vendor_id    TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id     TEXT REFERENCES stalls(id),
    target_role  TEXT NOT NULL DEFAULT 'Stall',
    title        TEXT NOT NULL,
    category     TEXT NOT NULL,
    description  TEXT,
    photo        TEXT,
    status       TEXT NOT NULL DEFAULT 'Open'
                     CHECK(status IN ('Open','In Progress','Resolved')),
    staff_note   TEXT DEFAULT '',
    submitted_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS market_issue_reports (
    id                 TEXT PRIMARY KEY,
    reporter_user_id   TEXT NOT NULL REFERENCES users(id),
    reporter_vendor_id TEXT REFERENCES vendors(id),
    is_anonymous       INTEGER NOT NULL DEFAULT 0,
    target_role        TEXT NOT NULL,
    target_user_id     TEXT REFERENCES users(id),
    target_vendor_id   TEXT REFERENCES vendors(id),
    stall_id           TEXT REFERENCES stalls(id),
    title              TEXT NOT NULL,
    category           TEXT NOT NULL,
    description        TEXT NOT NULL,
    photo              TEXT,
    status             TEXT NOT NULL DEFAULT 'Open'
                           CHECK(status IN ('Open','In Progress','Resolved')),
    staff_note         TEXT DEFAULT '',
    submitted_at       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at         TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS market_issue_notices (
    id             TEXT PRIMARY KEY,
    report_id      TEXT NOT NULL REFERENCES market_issue_reports(id),
    target_user_id TEXT NOT NULL REFERENCES users(id),
    description    TEXT NOT NULL,
    issued_by      TEXT REFERENCES users(id),
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS daily_collection_reports (
    id           TEXT PRIMARY KEY,
    date         TEXT NOT NULL,
    collector_id TEXT NOT NULL REFERENCES collectors(id),
    notes        TEXT DEFAULT '',
    submitted_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    status       TEXT NOT NULL DEFAULT 'Submitted',
    UNIQUE(date, collector_id)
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
    id        TEXT PRIMARY KEY,
    user_id   TEXT REFERENCES users(id),
    action    TEXT NOT NULL,
    entity    TEXT,
    entity_id TEXT,
    detail    TEXT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- ── 3NF DERIVED VIEWS ────────────────────────────────────────
CREATE VIEW IF NOT EXISTS stall_occupancy AS
SELECT
    s.id AS stall_id,
    s.number,
    sec.name AS section,
    cat.name AS category,
    lc.id AS lease_id,
    lc.vendor_id,
    u.name AS vendor_name,
    lc.start_date,
    lc.end_date
FROM stalls s
JOIN sections sec ON sec.id = s.section_id
JOIN business_categories cat ON cat.id = s.category_id
LEFT JOIN lease_contracts lc
    ON lc.stall_id = s.id AND lc.status = 'Active'
LEFT JOIN vendors v ON v.id = lc.vendor_id
LEFT JOIN users u ON u.id = v.user_id;

-- Every bill state (status, payment_status, paid, balance, receipt_no) is derived here
-- from payments, advance allocations, and receipts. Base tables store none of them.
CREATE VIEW IF NOT EXISTS bill_balances AS
WITH bill_totals AS (
    SELECT
        b.id AS bill_id,
        b.amount,
        b.due_date,
        b.checkout_status,
        ROUND(
            COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.bill_id = b.id AND p.status = 'Confirmed'), 0)
            + COALESCE((SELECT SUM(a.amount) FROM bill_advance_allocations a WHERE a.bill_id = b.id), 0),
            2
        ) AS paid
    FROM bills b
)
SELECT
    t.bill_id,
    t.amount,
    t.paid,
    ROUND(MAX(0, t.amount - t.paid), 2) AS balance,
    CASE
        WHEN t.paid >= t.amount THEN 'Paid'
        WHEN t.amount - t.paid > 0 AND t.due_date < date('now', 'localtime') THEN 'Overdue'
        WHEN t.paid > 0 THEN 'Partially Paid'
        ELSE 'Unpaid'
    END AS status,
    CASE WHEN t.paid >= t.amount THEN 'paid' ELSE t.checkout_status END AS payment_status,
    (
        SELECT ('OR-' || substr(r.date, 1, 4) || '-' || printf('%04d', CAST(substr(r.id, instr(r.id, '-') + 1) AS INTEGER)))
        FROM receipts r
        JOIN payments p ON p.id = r.payment_id
        WHERE p.bill_id = t.bill_id AND p.status = 'Confirmed'
        ORDER BY r.created_at DESC LIMIT 1
    ) AS receipt_no,
    COALESCE(
        (SELECT p.created_at FROM payments p WHERE p.bill_id = t.bill_id AND p.status = 'Confirmed' ORDER BY p.created_at DESC LIMIT 1),
        (SELECT a.created_at FROM bill_advance_allocations a WHERE a.bill_id = t.bill_id ORDER BY a.created_at DESC LIMIT 1)
    ) AS paid_at,
    COALESCE(
        (SELECT lower(p.method) FROM payments p WHERE p.bill_id = t.bill_id AND p.status = 'Confirmed' ORDER BY p.created_at DESC LIMIT 1),
        CASE WHEN EXISTS(SELECT 1 FROM bill_advance_allocations a WHERE a.bill_id = t.bill_id) THEN 'advance' ELSE NULL END
    ) AS payment_method,
    (
        SELECT c.user_id
        FROM payments p
        JOIN collectors c ON c.id = p.collector_id
        WHERE p.bill_id = t.bill_id AND p.status = 'Confirmed'
        ORDER BY p.created_at DESC LIMIT 1
    ) AS collected_by_user_id
FROM bill_totals t;

CREATE VIEW IF NOT EXISTS advance_credit_balances AS
SELECT
    c.id AS credit_id,
    c.payment_id,
    c.vendor_id,
    c.lease_id,
    c.through_period,
    c.amount,
    ROUND(COALESCE((SELECT SUM(a.amount) FROM bill_advance_allocations a WHERE a.credit_id = c.id), 0), 2) AS used,
    ROUND(MAX(0, c.amount - COALESCE((SELECT SUM(a.amount) FROM bill_advance_allocations a WHERE a.credit_id = c.id), 0)), 2) AS remaining,
    c.created_at
FROM vendor_advance_credits c;

CREATE VIEW IF NOT EXISTS receipt_details AS
SELECT
    r.id,
    r.payment_id,
    ('OR-' || substr(r.date, 1, 4) || '-' || printf('%04d', CAST(substr(r.id, instr(r.id, '-') + 1) AS INTEGER))) AS receipt_no,
    p.vendor_id,
    u.name AS vendor_name,
    COALESCE(bs.number, ls.number, '') AS stall_no,
    p.bill_id,
    COALESCE(b.type, CASE WHEN p.bill_id IS NULL AND p.lease_id IS NOT NULL THEN 'Advance Rent' ELSE 'Payment' END) AS bill_type,
    COALESCE(NULLIF(p.advance_period, ''), b.period, '') AS period,
    p.amount,
    p.method,
    p.ref,
    p.collector_id,
    COALESCE(cu.name, CASE WHEN p.method = 'Maya Checkout' THEN 'Maya Checkout' ELSE 'Collector' END) AS collector_name,
    r.date,
    r.time,
    r.voided,
    r.void_reason,
    r.created_at
FROM receipts r
JOIN payments p ON p.id = r.payment_id
JOIN vendors v ON v.id = p.vendor_id
JOIN users u ON u.id = v.user_id
LEFT JOIN bills b ON b.id = p.bill_id
LEFT JOIN stalls bs ON bs.id = b.stall_id
LEFT JOIN lease_contracts lc ON lc.id = p.lease_id
LEFT JOIN stalls ls ON ls.id = lc.stall_id
LEFT JOIN collectors c ON c.id = p.collector_id
LEFT JOIN users cu ON cu.id = c.user_id;

-- ── INDEXES ──────────────────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_bills_vendor        ON bills(vendor_id);
CREATE INDEX IF NOT EXISTS idx_payments_vendor     ON payments(vendor_id);
CREATE INDEX IF NOT EXISTS idx_payments_status     ON payments(status);
CREATE INDEX IF NOT EXISTS idx_payments_bill       ON payments(bill_id);
CREATE INDEX IF NOT EXISTS idx_alloc_bill          ON bill_advance_allocations(bill_id);
CREATE INDEX IF NOT EXISTS idx_alloc_credit        ON bill_advance_allocations(credit_id);
CREATE INDEX IF NOT EXISTS idx_violations_vendor   ON violations(vendor_id);
CREATE INDEX IF NOT EXISTS idx_notifs_user         ON notifications(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_entity        ON audit_logs(entity, entity_id);
CREATE INDEX IF NOT EXISTS idx_leases_vendor       ON lease_contracts(vendor_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_lease_per_stall
    ON lease_contracts(stall_id) WHERE status='Active';
CREATE INDEX IF NOT EXISTS idx_renewals_lease      ON lease_renewal_requests(lease_id);
CREATE INDEX IF NOT EXISTS idx_applications_vendor ON stall_applications(vendor_id);
CREATE INDEX IF NOT EXISTS idx_applications_status ON stall_applications(status);
CREATE INDEX IF NOT EXISTS idx_stall_history       ON stall_status_history(stall_id, changed_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_auto_rent_lease_start
    ON bills(lease_id, rent_start) WHERE type='Rent' AND lease_id IS NOT NULL AND rent_start IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_bills_reference_no
    ON bills(reference_no) WHERE reference_no IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_daily_late_fee_source_date
    ON bills(source_bill_id, fee_date) WHERE type='Late Fee' AND source_bill_id IS NOT NULL AND fee_date IS NOT NULL;

-- ── TRIGGERS ─────────────────────────────────────────────────
CREATE TRIGGER IF NOT EXISTS prevent_duplicate_rent_bill_per_stall_period
BEFORE INSERT ON bills WHEN NEW.type='Rent' AND EXISTS(
    SELECT 1 FROM bills
    WHERE stall_id=NEW.stall_id AND period=NEW.period AND type='Rent'
      AND ((NEW.lease_id IS NULL AND lease_id IS NULL) OR (NEW.lease_id IS NOT NULL AND lease_id=NEW.lease_id))
)
BEGIN
    SELECT RAISE(ABORT,'A rent bill already exists for this lease and billing period.');
END;

-- Market records are retained. Use status/archive fields for lifecycle changes.
CREATE TRIGGER IF NOT EXISTS prevent_delete_users BEFORE DELETE ON users BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_stalls BEFORE DELETE ON stalls BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_stall_photos BEFORE DELETE ON stall_photos BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_vendors BEFORE DELETE ON vendors BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_collectors BEFORE DELETE ON collectors BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_staff_account_documents BEFORE DELETE ON staff_account_documents BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_lease_contracts BEFORE DELETE ON lease_contracts BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_lease_renewal_requests BEFORE DELETE ON lease_renewal_requests BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_stall_applications BEFORE DELETE ON stall_applications BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_stall_status_history BEFORE DELETE ON stall_status_history BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_bills BEFORE DELETE ON bills BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_payments BEFORE DELETE ON payments BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_receipts BEFORE DELETE ON receipts BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_vendor_advance_credits BEFORE DELETE ON vendor_advance_credits BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_bill_advance_allocations BEFORE DELETE ON bill_advance_allocations BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_violations BEFORE DELETE ON violations BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_vendor_id_submissions BEFORE DELETE ON vendor_id_submissions BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_vendor_reports BEFORE DELETE ON vendor_reports BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_daily_collection_reports BEFORE DELETE ON daily_collection_reports BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_notifications BEFORE DELETE ON notifications BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_audit_logs BEFORE DELETE ON audit_logs BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_violation_types BEFORE DELETE ON violation_types BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_business_categories BEFORE DELETE ON business_categories BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
CREATE TRIGGER IF NOT EXISTS prevent_delete_sections BEFORE DELETE ON sections BEGIN SELECT RAISE(ABORT,'Records are archived, never deleted.'); END;
"""

PROTECTED_DELETE_TABLES = (
    "users",
    "stalls",
    "stall_photos",
    "vendors",
    "collectors",
    "staff_account_documents",
    "lease_contracts",
    "lease_renewal_requests",
    "stall_applications",
    "stall_status_history",
    "bills",
    "payments",
    "receipts",
    "vendor_advance_credits",
    "bill_advance_allocations",
    "violations",
    "vendor_id_submissions",
    "vendor_reports",
    "daily_collection_reports",
    "notifications",
    "audit_logs",
    "violation_types",
    "business_categories",
    "sections",
)


def _build_postgres_schema(sqlite_schema):
    """Convert the shared schema's SQLite-only constructs to PostgreSQL DDL."""
    schema = sqlite_schema.split("-- ── TRIGGERS", 1)[0]
    schema = re.sub(r"PRAGMA\s+foreign_keys\s*=\s*ON\s*;", "", schema, flags=re.I)
    schema = re.sub(
        r"datetime\(\s*'now'\s*,\s*'localtime'\s*\)",
        "to_char(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Manila', "
        "'YYYY-MM-DD HH24:MI:SS')",
        schema,
        flags=re.I,
    )
    schema = re.sub(
        r"date\(\s*'now'\s*,\s*'localtime'\s*\)",
        "to_char(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Manila', 'YYYY-MM-DD')",
        schema,
        flags=re.I,
    )
    schema = re.sub(r"\bREAL\b", "NUMERIC", schema, flags=re.I)
    schema = schema.replace(
        "ON users(username COLLATE NOCASE)",
        "ON users(LOWER(username))",
    )
    schema = re.sub(r"\bCOLLATE\s+NOCASE\b", "", schema, flags=re.I)
    schema = schema.replace(
        "CREATE VIEW IF NOT EXISTS",
        "CREATE OR REPLACE VIEW",
    )
    schema = schema.replace("MAX(0,", "GREATEST(0,")
    sqlite_receipt_number = (
        "('OR-' || substr(r.date, 1, 4) || '-' || "
        "printf('%04d', CAST(substr(r.id, instr(r.id, '-') + 1) AS INTEGER)))"
    )
    postgres_receipt_number = (
        "('OR-' || substr(r.date, 1, 4) || '-' || "
        "lpad(split_part(r.id, '-', 2), 4, '0'))"
    )
    schema = schema.replace(sqlite_receipt_number, postgres_receipt_number)
    schema = re.sub(
        r"CREATE TABLE IF NOT EXISTS sections\s*\(",
        "DROP VIEW IF EXISTS receipt_details, bill_balances, "
        "advance_credit_balances, stall_occupancy;\n"
        "CREATE TABLE IF NOT EXISTS sections (",
        schema,
        count=1,
        flags=re.I,
    )
    return schema


def _build_postgres_trigger_schema():
    statements = [
        """
CREATE OR REPLACE FUNCTION prevent_archived_record_delete()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Records are archived, never deleted.';
END;
$$;
""",
        """
CREATE OR REPLACE FUNCTION prevent_duplicate_rent_bill()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.type = 'Rent' AND EXISTS (
        SELECT 1
        FROM bills
        WHERE stall_id = NEW.stall_id
          AND period = NEW.period
          AND type = 'Rent'
          AND (
              (NEW.lease_id IS NULL AND lease_id IS NULL)
              OR (NEW.lease_id IS NOT NULL AND lease_id = NEW.lease_id)
          )
    ) THEN
        RAISE EXCEPTION
            'A rent bill already exists for this lease and billing period.'
            USING ERRCODE = '23505';
    END IF;
    RETURN NEW;
END;
$$;
""",
        """
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_rent_lease_period
    ON bills(lease_id, period)
    WHERE type = 'Rent' AND lease_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_rent_stall_period
    ON bills(stall_id, period)
    WHERE type = 'Rent' AND lease_id IS NULL;
DROP TRIGGER IF EXISTS prevent_duplicate_rent_bill_per_stall_period ON bills;
CREATE TRIGGER prevent_duplicate_rent_bill_per_stall_period
    BEFORE INSERT ON bills
    FOR EACH ROW EXECUTE FUNCTION prevent_duplicate_rent_bill();
""",
    ]

    for table in PROTECTED_DELETE_TABLES:
        trigger = f"prevent_delete_{table}"
        statements.append(
            f'DROP TRIGGER IF EXISTS "{trigger}" ON "{table}";\n'
            f'CREATE TRIGGER "{trigger}" BEFORE DELETE ON "{table}" '
            "FOR EACH ROW EXECUTE FUNCTION prevent_archived_record_delete();"
        )
    return "\n".join(statements)


POSTGRES_SCHEMA = _build_postgres_schema(_SQLITE_SCHEMA_TEMPLATE)
POSTGRES_TRIGGER_SCHEMA = _build_postgres_trigger_schema()
SCHEMA = POSTGRES_SCHEMA + "\n" + POSTGRES_TRIGGER_SCHEMA


# ──────────────────────────────────────────────────────────────
# ID GENERATOR & HELPERS
# ──────────────────────────────────────────────────────────────
def next_id(conn, table, prefix, id_col="id"):
    """Generate next prefixed ID like 'VND-007' based on existing rows."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table) or not re.fullmatch(
        r"[A-Za-z_][A-Za-z0-9_]*", id_col
    ):
        raise ValueError("Database table and ID column names must be identifiers.")
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtext(?))",
        (f"{table}:{id_col}",),
    )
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
    return datetime.now(MANILA_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")


def today_str():
    return datetime.now(MANILA_TIMEZONE).strftime("%Y-%m-%d")


def auditlog(conn, user_id, user_name, action, entity=None, entity_id=None, detail=""):
    """Persist an auditable record for an important business action (3NF: user_id FK only)."""
    conn.execute(
        "INSERT INTO audit_logs(id,user_id,action,entity,entity_id,detail,timestamp) "
        "VALUES(?,?,?,?,?,?,?)",
        (next_id(conn, "audit_logs", "AUD"), user_id, action,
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


def seed_reference_data(conn):
    """Ensure 3NF lookup catalogs (sections, business_categories, violation_types) exist."""
    for sec_id, name, code, sort_order in DEFAULT_SECTIONS:
        conn.execute(
            "INSERT OR IGNORE INTO sections(id,name,code,sort_order) VALUES(?,?,?,?)",
            (sec_id, name, code, sort_order),
        )
    for cat_id, name, is_active, sort_order in DEFAULT_CATEGORIES:
        conn.execute(
            "INSERT OR IGNORE INTO business_categories(id,name,is_active,sort_order) VALUES(?,?,?,?)",
            (cat_id, name, is_active, sort_order),
        )
    for vt_id, name, default_fine, severity, auto_apply in DEFAULT_VIOLATION_TYPES:
        conn.execute(
            "INSERT OR IGNORE INTO violation_types(id,name,default_fine,severity,auto_apply) VALUES(?,?,?,?,?)",
            (vt_id, name, default_fine, severity, auto_apply),
        )


# ──────────────────────────────────────────────────────────────
# SCHEMA INIT
# ──────────────────────────────────────────────────────────────
def _ensure_users_status_model(conn):
    """Ensure account status and archive columns are present on users and collectors."""
    user_columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
    if "is_archived" not in user_columns:
        conn.execute("ALTER TABLE users ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0")


def _ensure_stall_photo_archive_model(conn):
    photo_columns = {row["name"] for row in conn.execute("PRAGMA table_info(stall_photos)")}
    if "is_archived" not in photo_columns:
        conn.execute(
            "ALTER TABLE stall_photos ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0 "
            "CHECK(is_archived IN (0,1))"
        )


def init_db():
    conn = get_db()
    try:
        conn.executescript(SCHEMA)
        seed_reference_data(conn)
        _ensure_users_status_model(conn)
        _ensure_stall_photo_archive_model(conn)
        conn.commit()
        _seed_if_empty(conn)
        _ensure_market_plan_data(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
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
    upload_count = 0
    if os.path.isdir(upload_dir):
        with os.scandir(upload_dir) as entries:
            upload_count = sum(entry.is_file(follow_symlinks=False) for entry in entries)

    return {
        "admin": dict(admin),
        "record_counts": record_counts,
        "stall_count": conn.execute("SELECT COUNT(*) FROM stalls").fetchone()[0],
        "upload_count": upload_count,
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

    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in PROTECTED_DELETE_TABLES:
            conn.execute(
                f'ALTER TABLE "{table}" DISABLE TRIGGER "prevent_delete_{table}"'
            )

        for table in RESET_DELETE_TABLES:
            conn.execute(f'DELETE FROM "{table}"')

        conn.execute(
            "UPDATE stalls SET status='Available',updated_at=?",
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
            "SELECT 1 FROM stalls WHERE status<>'Available' LIMIT 1"
        ).fetchone():
            raise RuntimeError("Deployment reset did not clear stall assignments.")
        if conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id=?", (admin_id,)
        ).fetchone()[0] != 1:
            raise RuntimeError("Deployment reset did not create exactly one welcome notification.")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Deployment reset would leave invalid foreign-key references.")

        for table in PROTECTED_DELETE_TABLES:
            conn.execute(
                f'ALTER TABLE "{table}" ENABLE TRIGGER "prevent_delete_{table}"'
            )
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
    """Keep every drawn stall dot backed by a durable stall record."""
    seed_reference_data(conn)
    section_ids = {
        row["name"]: row["id"]
        for row in conn.execute("SELECT id,name FROM sections").fetchall()
    }
    general_cat = conn.execute(
        "SELECT id FROM business_categories WHERE LOWER(name)='general' LIMIT 1"
    ).fetchone()
    default_cat_id = general_cat["id"] if general_cat else "CAT-000"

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
            "INSERT INTO stalls(id,number,section_id,category_id,length,width,rate,status,map_x,map_y,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,100,'Available',?,?,?,?)",
            (stall_id, number, section_ids[block_name], default_cat_id, 3, 3, x, y, now_str(), now_str()),
        )
        conn.execute(
            "INSERT INTO stall_status_history(id,stall_id,old_status,new_status,note,changed_at) "
            "VALUES(?,?,NULL,'Available','Stall added to supplied market plan',?)",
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
            "INSERT INTO users(id,name,username,email,password,role,contact,address,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,'Active',?)",
            (user_id, name, username, email, generate_password_hash(password), role, contact, address, ts),
        )
    conn.execute(
        "INSERT INTO collectors(id,user_id,position,status,created_at,updated_at) "
        "VALUES('CT-001','U-002','Market Collector','Active',?,?)",
        (ts, ts),
    )
    for vendor_id, user_id in (("VND-001", "U-003"), ("VND-002", "U-005")):
        conn.execute(
            "INSERT INTO vendors(id,user_id,status,id_status,created_at,updated_at) "
            "VALUES(?,?,'Active','None',?,?)",
            (vendor_id, user_id, ts, ts),
        )
    conn.commit()
