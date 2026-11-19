"""
db.py — Database connection, schema creation, and seed data loader.
publicmarket.db is stored alongside this file (backend/publicmarket.db).
"""
import sqlite3
import os
from datetime import datetime
from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(os.path.dirname(__file__), "publicmarket.db")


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

CREATE TABLE IF NOT EXISTS stalls (
    id          TEXT PRIMARY KEY,
    number      TEXT NOT NULL UNIQUE,
    section     TEXT NOT NULL,
    length      REAL NOT NULL DEFAULT 3,
    width       REAL NOT NULL DEFAULT 3,
    rate        REAL NOT NULL DEFAULT 100,
    status      TEXT NOT NULL DEFAULT 'Available'
                    CHECK(status IN ('Available','Occupied','Reserved')),
    vendor_id   TEXT REFERENCES vendors(id) ON DELETE SET NULL,
    map_x       REAL DEFAULT 0,
    map_y       REAL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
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

CREATE TABLE IF NOT EXISTS lease_contracts (
    id                  TEXT PRIMARY KEY,
    vendor_id           TEXT NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    stall_id            TEXT NOT NULL REFERENCES stalls(id),
    start_date          TEXT NOT NULL,
    end_date            TEXT NOT NULL,
    monthly_rate        REAL NOT NULL DEFAULT 0,
    status              TEXT NOT NULL DEFAULT 'Active'
                            CHECK(status IN ('Active','Expired','Ended')),
    renewal_requested   INTEGER NOT NULL DEFAULT 0,  -- 0=false, 1=true
    created_by          TEXT REFERENCES users(id),
    notes               TEXT DEFAULT '',
    created_at          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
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
CREATE INDEX IF NOT EXISTS idx_utility_vendor      ON utility_bills(vendor_id);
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


# ──────────────────────────────────────────────────────────────
# SCHEMA INIT
# ──────────────────────────────────────────────────────────────
def init_db():
    conn = get_db()
    conn.executescript(SCHEMA)
    conn.commit()
    _seed_if_empty(conn)
    conn.close()


# ──────────────────────────────────────────────────────────────
# SEED DATA  (mirrors js/app.js SEED_* constants)
# ──────────────────────────────────────────────────────────────
def _seed_if_empty(conn):
    """Only insert seed data when the users table is empty."""
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return

    ts = now_str()

    # ---- users ----
    users = [
        ("U-001", "Perez Visor",   "perezvisor",   "perez@market.gov.ph",  "supervisor", "0912-001-0001", "Minglanilla, Cebu"),
        ("U-002", "Jet Collector", "jetcollector",  "jet@market.gov.ph",    "collector",  "0912-001-0002", "Minglanilla, Cebu"),
        ("U-003", "Gimang Vendor", "gimangvendor",  "genemark@mail.com",    "vendor",     "0912-111-2222", "Cebu City"),
        ("U-004", "Ana Staff",     "anastaff",      "ana@market.gov.ph",    "staff",      "0912-001-0004", "Minglanilla, Cebu"),
        ("U-005", "Nikka Vendor2", "nikkavendor",   "nikka@mail.com",       "vendor",     "0934-333-4444", "Talisay City"),
    ]
    raw_passwords = {
        "U-001": "perez123",
        "U-002": "jet123",
        "U-003": "gimang123",
        "U-004": "ana123",
        "U-005": "nikka123",
    }
    for uid, name, uname, email, role, contact, addr in users:
        pw_hash = generate_password_hash(raw_passwords[uid])
        conn.execute(
            "INSERT OR IGNORE INTO users(id,name,username,email,password,role,contact,address,status,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,'Active',?)",
            (uid, name, uname, email, pw_hash, role, contact, addr, "2026-01-01 00:00:00"),
        )

    # ---- stalls ----
    stalls = [
        ("STL-001","A-01","Wet Section",       3,3,150,"Occupied", "VND-001",12,15),
        ("STL-002","A-02","Wet Section",       3,3,150,"Occupied", "VND-002",22,15),
        ("STL-003","A-03","Wet Section",       3,3,150,"Occupied", "VND-003",32,15),
        ("STL-004","B-01","Dry Section",       3,3,120,"Available",None,     12,35),
        ("STL-005","B-02","Dry Section",       3,3,120,"Occupied", "VND-004",22,35),
        ("STL-006","B-03","Dry Section",       3,3,120,"Available",None,     32,35),
        ("STL-007","C-01","Cooked Food",       4,3,200,"Occupied", "VND-005",12,55),
        ("STL-008","C-02","Cooked Food",       4,3,200,"Occupied", "VND-006",22,55),
        ("STL-009","D-01","Vegetable Section", 3,3,100,"Occupied", "VND-001",42,15),
        ("STL-010","D-02","Vegetable Section", 3,3,100,"Available",None,     52,15),
        ("STL-011","E-01","Dry Section",       3,3,120,"Reserved", None,     42,35),
        ("STL-012","E-02","Cooked Food",       4,3,200,"Available",None,     52,55),
    ]
    for s in stalls:
        conn.execute(
            "INSERT OR IGNORE INTO stalls(id,number,section,length,width,rate,status,vendor_id,map_x,map_y,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (*s, ts, ts),
        )

    # ---- vendors ----
    vendors = [
        ("VND-001","Genemark Reyes",    "0912-111-2222","genemark@mail.com","Cebu City",   "Fish & Seafood",     "STL-001","Active","U-003","Approved","2026-01-01","2026-12-31"),
        ("VND-002","Uyus Bebe Cruz",    "0923-222-3333","uyus@mail.com",    "Minglanilla", "Vegetables",         "STL-002","Active",None,   "Approved","2026-02-01","2026-12-31"),
        ("VND-003","Nikka Deleon",      "0934-333-4444","nikka@mail.com",   "Talisay City","Dry Goods",          "STL-003","Active","U-005","Approved","2026-01-15","2026-12-31"),
        ("VND-004","Perez Enterprises", "0945-444-5555","perez@mail.com",   "Naga, Cebu",  "General Merchandise","STL-005","Active",None,   "Approved","2026-03-01","2026-12-31"),
        ("VND-005","Haystt Kapoya",     "0956-555-6666","haystt@mail.com",  "Carcar City", "Cooked Food",        "STL-007","Active",None,   "Approved","2026-01-01","2026-12-31"),
        ("VND-006","Don Rikko Foods",   "0967-666-7777","donrikko@mail.com","Minglanilla", "Cooked Food",        "STL-008","Inactive",None, "Approved","2026-01-01","2026-06-30"),
        ("VND-007","Maria Santos",      "0978-777-8888","maria@mail.com",   "Minglanilla", "Poultry",            None,    "Active",None,   "Pending", None,       None),
    ]
    for v in vendors:
        conn.execute(
            "INSERT OR IGNORE INTO vendors(id,name,contact,email,address,shop_type,stall_id,status,user_id,id_status,lease_start,lease_end,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (*v, ts, ts),
        )

    # ---- collectors ----
    collectors = [
        ("CT-001","Roberto Garcia","Market Collector","0912-345-6789","Active","U-002"),
        ("CT-002","Ana Reyes",     "Market Collector","0923-456-7890","Active",None),
    ]
    for c in collectors:
        conn.execute(
            "INSERT OR IGNORE INTO collectors(id,name,position,contact,status,user_id,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (*c, ts, ts),
        )

    # ---- lease_contracts ----
    leases = [
        ("LS-001","VND-001","STL-001","2026-01-01","2026-12-31",150,"Active", 0,"U-001",""),
        ("LS-002","VND-002","STL-002","2026-02-01","2026-12-31",150,"Active", 0,"U-001",""),
        ("LS-003","VND-003","STL-003","2026-01-15","2026-12-31",150,"Active", 0,"U-001",""),
        ("LS-004","VND-004","STL-005","2026-03-01","2026-12-31",120,"Active", 0,"U-001",""),
        ("LS-005","VND-005","STL-007","2026-01-01","2026-12-31",200,"Active", 0,"U-001",""),
        ("LS-006","VND-006","STL-008","2026-01-01","2026-06-30",200,"Ended",  0,"U-001","Lease expired, not renewed."),
    ]
    for l in leases:
        conn.execute(
            "INSERT OR IGNORE INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,monthly_rate,status,renewal_requested,created_by,notes,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (*l, ts, ts),
        )

    # ---- bills ----
    bills = [
        ("BL-001","VND-001","STL-001","Rent",       "2026-10","2026-10-15",150,150,"Paid",          "2026-10-01"),
        ("BL-002","VND-002","STL-002","Rent",       "2026-10","2026-10-15",150,  0,"Overdue",       "2026-10-01"),
        ("BL-003","VND-003","STL-003","Rent",       "2026-10","2026-10-15",150,100,"Partially Paid","2026-10-01"),
        ("BL-004","VND-004","STL-005","Rent",       "2026-10","2026-10-15",120,120,"Paid",          "2026-10-01"),
        ("BL-005","VND-005","STL-007","Rent",       "2026-10","2026-10-15",200,  0,"Unpaid",        "2026-10-01"),
        ("BL-006","VND-001","STL-001","Rent",       "2026-09","2026-09-15",150,150,"Paid",          "2026-09-01"),
        ("BL-007","VND-002","STL-002","Rent",       "2026-09","2026-09-15",150,150,"Paid",          "2026-09-01"),
        ("BL-008","VND-001","STL-001","Market Fee", "2026-10","2026-10-31", 50, 50,"Paid",          "2026-10-01"),
        ("BL-009","VND-003","STL-003","Market Fee", "2026-10","2026-10-31", 50,  0,"Unpaid",        "2026-10-01"),
    ]
    for b in bills:
        conn.execute(
            "INSERT OR IGNORE INTO bills(id,vendor_id,stall_id,type,period,due_date,amount,paid,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (*b, ts),
        )

    # ---- payments ----
    payments = [
        ("PAY-001","BL-001","VND-001","CT-001",150,"Cash",         "REC-001","2026-10-05","7:05 AM","A-01","Rent",      "Confirmed",None,None),
        ("PAY-002","BL-003","VND-003","CT-001",100,"Cash",         "REC-002","2026-10-05","7:12 AM","A-03","Rent",      "Confirmed",None,None),
        ("PAY-003","BL-004","VND-004","CT-002",120,"Cash",         "REC-003","2026-10-05","7:20 AM","B-02","Rent",      "Confirmed",None,None),
        ("PAY-004","BL-006","VND-001","CT-001",150,"Cash",         "REC-004","2026-09-10","8:00 AM","A-01","Rent",      "Confirmed",None,None),
        ("PAY-005","BL-007","VND-002","CT-002",150,"GCash",        "GC-12345","2026-09-11","9:30 AM","A-02","Rent",     "Confirmed",None,None),
        ("PAY-006","BL-008","VND-001","CT-001", 50,"Cash",         "REC-006","2026-10-06","8:30 AM","A-01","Market Fee","Confirmed",None,None),
        ("PAY-007","BL-005","VND-005","CT-001",  0,"GCash",        "GC-99001","2026-10-20","10:00 AM","C-01","Rent",   "Pending",  None,None),
    ]
    for p in payments:
        conn.execute(
            "INSERT OR IGNORE INTO payments(id,bill_id,vendor_id,collector_id,amount,method,ref,date,time,stall_no,type,status,proof_file,receipt_id,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (*p, ts),
        )

    # ---- receipts ----
    receipts = [
        ("RCP-001","PAY-001","OR-2026-0001","VND-001","Genemark Reyes", "A-01","BL-001","Rent",       "2026-10",150,"Cash", "REC-001",  "CT-001","Roberto Garcia","2026-10-05","7:05 AM",0,""),
        ("RCP-002","PAY-002","OR-2026-0002","VND-003","Nikka Deleon",   "A-03","BL-003","Rent",       "2026-10",100,"Cash", "REC-002",  "CT-001","Roberto Garcia","2026-10-05","7:12 AM",0,""),
        ("RCP-003","PAY-003","OR-2026-0003","VND-004","Perez Enterprises","B-02","BL-004","Rent",     "2026-10",120,"Cash", "REC-003",  "CT-002","Ana Reyes",     "2026-10-05","7:20 AM",0,""),
        ("RCP-004","PAY-004","OR-2026-0004","VND-001","Genemark Reyes", "A-01","BL-006","Rent",       "2026-09",150,"Cash", "REC-004",  "CT-001","Roberto Garcia","2026-09-10","8:00 AM",0,""),
        ("RCP-005","PAY-005","OR-2026-0005","VND-002","Uyus Bebe Cruz", "A-02","BL-007","Rent",       "2026-09",150,"GCash","GC-12345", "CT-002","Ana Reyes",     "2026-09-11","9:30 AM",0,""),
        ("RCP-006","PAY-006","OR-2026-0006","VND-001","Genemark Reyes", "A-01","BL-008","Market Fee", "2026-10", 50,"Cash", "REC-006",  "CT-001","Roberto Garcia","2026-10-06","8:30 AM",0,""),
    ]
    for r in receipts:
        conn.execute(
            "INSERT OR IGNORE INTO receipts(id,payment_id,receipt_no,vendor_id,vendor_name,stall_no,bill_id,bill_type,period,amount,method,ref,collector_id,collector_name,date,time,voided,void_reason,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (*r, ts),
        )
    # Back-link receipt_id on payments
    for r in receipts:
        conn.execute("UPDATE payments SET receipt_id=? WHERE id=?", (r[0], r[1]))

    # ---- utility_bills ----
    utilities = [
        ("UTL-001","Water",       "VND-001","STL-001","2026-10","2026-10-20",120,132,12,25,300,300,"Paid"),
        ("UTL-002","Electricity", "VND-001","STL-001","2026-10","2026-10-20",840,885,45,12,540,  0,"Unpaid"),
        ("UTL-003","Water",       "VND-002","STL-002","2026-10","2026-10-20", 80, 88, 8,25,200,  0,"Unpaid"),
        ("UTL-004","Electricity", "VND-003","STL-003","2026-10","2026-10-20",300,360,60,12,720,300,"Partially Paid"),
        ("UTL-005","Water",       "VND-004","STL-005","2026-10","2026-10-20", 50, 60,10,25,250,250,"Paid"),
        ("UTL-006","Electricity", "VND-005","STL-007","2026-10","2026-10-20",500,580,80,12,960,  0,"Unpaid"),
    ]
    for u in utilities:
        conn.execute(
            "INSERT OR IGNORE INTO utility_bills(id,type,vendor_id,stall_id,period,due_date,prev_reading,curr_reading,usage,rate,amount,paid,status,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (*u, ts, ts),
        )

    # ---- violations ----
    violations = [
        ("VIO-001","VND-002","STL-002","Unsanitary Stall",       "Stall found with accumulated garbage during inspection.","Minor",    500,   0,"Open",        "2026-10-05","Supervisor Perez",""),
        ("VIO-002","VND-003","STL-003","Unauthorized Extension", "Vendor extended goods beyond assigned stall boundary.",  "Moderate",1000,1000,"Resolved",    "2026-09-20","Supervisor Perez","Vendor removed extension and paid fine."),
        ("VIO-003","VND-005","STL-007","Late Payment",           "Monthly rental not paid within the grace period.",       "Minor",    200,   0,"Open",        "2026-10-10","Auto-System",     ""),
        ("VIO-004","VND-001","STL-001","Noise Violation",        "Vendor using amplified speakers during restricted hours.","Moderate", 750,  0,"Under Review","2026-10-12","Supervisor Perez",""),
        ("VIO-005","VND-004","STL-005","Expired Permits",        "Business permit expired as of Oct 1, 2026.",             "Major",   2000,   0,"Open",        "2026-10-15","Supervisor Perez",""),
    ]
    for v in violations:
        conn.execute(
            "INSERT OR IGNORE INTO violations(id,vendor_id,stall_id,type,description,severity,fine,fine_paid,status,date,recorded_by,resolve_note,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (*v, ts, ts),
        )

    # ---- vendor_id_submissions ----
    vid_subs = [
        ("VID-001","VND-001","U-003","id_front_sample.jpg","id_back_sample.jpg","Approved","U-001","2026-01-05","Valid government ID verified.",  "2026-01-03"),
        ("VID-002","VND-003","U-005","id_front_nikka.jpg", None,                "Approved","U-001","2026-01-18","Valid postal ID.",               "2026-01-16"),
        ("VID-003","VND-007",None,   "id_front_maria.jpg", "id_back_maria.jpg", "Pending", None,  None,         "",                              "2026-10-20"),
    ]
    for v in vid_subs:
        conn.execute(
            "INSERT OR IGNORE INTO vendor_id_submissions(id,vendor_id,user_id,front_file,back_file,status,reviewed_by,reviewed_at,remarks,submitted_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            v,
        )

    # ---- vendor_reports ----
    vreports = [
        ("VRP-001","VND-001","STL-001","Roof leak in stall",    "Repair",     "There is a leak from the roof above my stall during rain.",None,"Open",       "","2026-10-15","2026-10-15"),
        ("VRP-002","VND-003","STL-003","Garbage not collected", "Cleanliness","Garbage bins near B section have not been emptied for 2 days.",None,"In Progress","Scheduled for pickup Oct 20.","2026-10-18","2026-10-19"),
    ]
    for r in vreports:
        conn.execute(
            "INSERT OR IGNORE INTO vendor_reports(id,vendor_id,stall_id,title,category,description,photo,status,staff_note,submitted_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            r,
        )

    # ---- notifications ----
    notifs = [
        ("NTF-001","U-003","bill_posted",     "Your October rent bill of ₱150 is now due on Oct 15.",             "vendor-dashboard.html",0,"2026-10-01 08:00:00"),
        ("NTF-002","U-003","payment_received","Payment of ₱150 received for October Rent. Receipt OR-2026-0001.","vendor-dashboard.html",1,"2026-10-05 07:05:00"),
        ("NTF-003","U-001","id_pending",      "New vendor ID verification pending: Maria Santos (VND-007).",     "verify-ids.html",       0,"2026-10-20 09:00:00"),
        ("NTF-004","U-002","online_payment",  "New GCash payment pending confirmation from Haystt Kapoya.",     "collector-dashboard.html",0,"2026-10-20 10:00:00"),
    ]
    for n in notifs:
        conn.execute(
            "INSERT OR IGNORE INTO notifications(id,user_id,type,message,link,is_read,created_at) VALUES(?,?,?,?,?,?,?)",
            n,
        )

    # ---- audit_logs ----
    audit = [
        ("AUD-001","U-001","Perez Visor",    "create_lease",     "Lease",    "LS-001","Created lease for VND-001 / STL-001",          "2026-01-01 08:00:00"),
        ("AUD-002","U-001","Perez Visor",    "approve_vendor_id","VendorID", "VID-001","Approved ID for VND-001 Genemark Reyes",       "2026-01-05 09:00:00"),
        ("AUD-003","U-002","Jet Collector",  "record_payment",   "Payment",  "PAY-001","Cash ₱150 for BL-001 (VND-001 A-01)",         "2026-10-05 07:05:00"),
        ("AUD-004","U-002","Jet Collector",  "record_payment",   "Payment",  "PAY-002","Cash ₱100 for BL-003 (VND-003 A-03)",         "2026-10-05 07:12:00"),
        ("AUD-005","U-001","Perez Visor",    "log_violation",    "Violation","VIO-004","Noise violation logged for VND-001",           "2026-10-12 10:00:00"),
    ]
    for a in audit:
        conn.execute(
            "INSERT OR IGNORE INTO audit_logs(id,user_id,user_name,action,entity,entity_id,detail,timestamp) VALUES(?,?,?,?,?,?,?,?)",
            a,
        )

    # ---- utility_rates ----
    conn.execute("INSERT OR IGNORE INTO utility_rates(id,type,rate,unit,effective_date,set_by) VALUES('UR-001','Water',      25,'m³', '2026-01-01','U-001')")
    conn.execute("INSERT OR IGNORE INTO utility_rates(id,type,rate,unit,effective_date,set_by) VALUES('UR-002','Electricity',12,'kWh','2026-01-01','U-001')")

    # ---- violation_types ----
    vtypes = [
        ("VT-001","Unsanitary Stall",          500, "Minor",    0),
        ("VT-002","Unauthorized Extension",   1000, "Moderate", 0),
        ("VT-003","Late Payment",              200, "Minor",    1),
        ("VT-004","Noise Violation",           750, "Moderate", 0),
        ("VT-005","Expired Permits",          2000, "Major",    0),
        ("VT-006","Subletting Stall",         3000, "Major",    0),
        ("VT-007","Obstruction of Passageway", 500, "Minor",    0),
        ("VT-008","Selling Prohibited Items", 5000, "Major",    0),
    ]
    for vt in vtypes:
        conn.execute(
            "INSERT OR IGNORE INTO violation_types(id,name,default_fine,severity,auto_apply) VALUES(?,?,?,?,?)",
            vt,
        )

    conn.commit()
