-- =============================================================================
-- Minglanilla Public Market — Database Design in Third Normal Form (3NF)
-- Source analyzed: backend/db.py SCHEMA
-- =============================================================================
-- 1NF: atomic attributes, no repeating groups
-- 2NF: every non-key attribute fully depends on the whole primary key
-- 3NF: no non-key attribute depends transitively on another non-key attribute
--      (eliminate derived / duplicated / lookup-determined columns)
-- =============================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- LOOKUP / REFERENCE TABLES
-- ---------------------------------------------------------------------------

CREATE TABLE sections (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,          -- West Block | Central Block | East Block
    code        TEXT NOT NULL UNIQUE,          -- W | C | E
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE business_categories (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    is_active   INTEGER NOT NULL DEFAULT 1,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE violation_types (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    default_fine    REAL NOT NULL DEFAULT 0,
    severity        TEXT NOT NULL DEFAULT 'Minor'
                        CHECK(severity IN ('Minor','Moderate','Major')),
    auto_apply      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE utility_rates (
    id              TEXT PRIMARY KEY,
    utility_type    TEXT NOT NULL CHECK(utility_type IN ('Water','Electricity')),
    rate            REAL NOT NULL,
    unit            TEXT NOT NULL,
    effective_date  TEXT NOT NULL,
    set_by          TEXT REFERENCES users(id)
);

-- ---------------------------------------------------------------------------
-- PEOPLE / ACCOUNTS
-- ---------------------------------------------------------------------------

CREATE TABLE users (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    username    TEXT NOT NULL UNIQUE,
    email       TEXT,
    password    TEXT NOT NULL,
    role        TEXT NOT NULL CHECK(role IN ('supervisor','staff','collector','vendor')),
    contact     TEXT,
    address     TEXT,
    status      TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Staff hiring papers (1:1 with staff/supervisor users)
CREATE TABLE staff_account_documents (
    user_id         TEXT PRIMARY KEY REFERENCES users(id),
    valid_id_path   TEXT NOT NULL,
    papers_path     TEXT NOT NULL,
    submitted_by    TEXT REFERENCES users(id),
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Vendor is a role extension of users (no duplicated name/contact/email/address)
CREATE TABLE vendors (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL UNIQUE REFERENCES users(id),
    shop_type   TEXT,                              -- free-text trade description
    id_status   TEXT NOT NULL DEFAULT 'None'
                    CHECK(id_status IN ('None','Pending','Approved','Rejected')),
    status      TEXT NOT NULL DEFAULT 'Active'
                    CHECK(status IN ('Active','Inactive','Suspended','Pending')),
    updated_by  TEXT REFERENCES users(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED vs legacy: name, contact, email, address (live on users)
-- REMOVED: stall_id, lease_start, lease_end (derived from lease_contracts)
-- REMOVED: vendor_lifecycle table (merged into vendors.status)

-- Collector is a role extension of users
CREATE TABLE collectors (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL UNIQUE REFERENCES users(id),
    position    TEXT NOT NULL DEFAULT 'Market Collector',
    status      TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Inactive')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED vs legacy: name, contact (live on users)

-- ---------------------------------------------------------------------------
-- STALLS / INVENTORY
-- ---------------------------------------------------------------------------

CREATE TABLE stalls (
    id              TEXT PRIMARY KEY,
    number          TEXT NOT NULL UNIQUE,
    section_id      TEXT NOT NULL REFERENCES sections(id),
    category_id     TEXT NOT NULL REFERENCES business_categories(id),
    length          REAL NOT NULL DEFAULT 3,
    width           REAL NOT NULL DEFAULT 3,
    rate            REAL NOT NULL DEFAULT 100,     -- catalog monthly rate
    status          TEXT NOT NULL DEFAULT 'Available'
                        CHECK(status IN ('Available','Occupied','Reserved','Maintenance','For Application')),
    map_x           REAL DEFAULT 0,
    map_y           REAL DEFAULT 0,
    is_archived     INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED: vendor_id (occupancy = active lease_contracts row)
-- REMOVED: free-text category/section (now FKs)

CREATE TABLE stall_photos (
    id          TEXT PRIMARY KEY,
    stall_id    TEXT NOT NULL REFERENCES stalls(id),
    file_path   TEXT NOT NULL,
    caption     TEXT NOT NULL DEFAULT '',
    uploaded_by TEXT REFERENCES users(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE stall_status_history (
    id          TEXT PRIMARY KEY,
    stall_id    TEXT NOT NULL REFERENCES stalls(id),
    old_status  TEXT,
    new_status  TEXT NOT NULL,
    vendor_id   TEXT REFERENCES vendors(id),
    changed_by  TEXT REFERENCES users(id),
    note        TEXT DEFAULT '',
    changed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- ---------------------------------------------------------------------------
-- APPLICATIONS / LEASES
-- ---------------------------------------------------------------------------

CREATE TABLE stall_applications (
    id                    TEXT PRIMARY KEY,
    vendor_id             TEXT NOT NULL REFERENCES vendors(id),
    preferred_stall_id    TEXT REFERENCES stalls(id),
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
    is_archived           INTEGER NOT NULL DEFAULT 0,
    cancelled_at          TEXT
);

CREATE TABLE lease_contracts (
    id              TEXT PRIMARY KEY,
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    stall_id        TEXT NOT NULL REFERENCES stalls(id),
    start_date      TEXT NOT NULL,
    end_date        TEXT NOT NULL,
    monthly_rate    REAL NOT NULL DEFAULT 0,       -- contracted rate (may be <= stall.rate)
    rental_terms    TEXT NOT NULL DEFAULT 'Rent is payable monthly by the due date shown on each bill.',
    status          TEXT NOT NULL DEFAULT 'Active'
                        CHECK(status IN ('Active','Expired','Ended')),
    created_by      TEXT REFERENCES users(id),
    notes           TEXT DEFAULT '',
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED: renewal_* columns → lease_renewal_requests
CREATE UNIQUE INDEX idx_one_active_lease_per_stall
    ON lease_contracts(stall_id) WHERE status = 'Active';

CREATE TABLE lease_renewal_requests (
    id              TEXT PRIMARY KEY,
    lease_id        TEXT NOT NULL REFERENCES lease_contracts(id),
    start_date      TEXT NOT NULL,
    end_date        TEXT NOT NULL,
    monthly_rate    REAL NOT NULL,
    status          TEXT NOT NULL DEFAULT 'Requested'
                        CHECK(status IN ('Requested','Approved','Rejected','Cancelled')),
    requested_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    reviewed_by     TEXT REFERENCES users(id),
    reviewed_at     TEXT,
    note            TEXT DEFAULT ''
);

-- ---------------------------------------------------------------------------
-- BILLING / PAYMENTS
-- ---------------------------------------------------------------------------

CREATE TABLE bills (
    id          TEXT PRIMARY KEY,
    vendor_id   TEXT NOT NULL REFERENCES vendors(id),
    stall_id    TEXT REFERENCES stalls(id),
    lease_id    TEXT REFERENCES lease_contracts(id),
    bill_type   TEXT NOT NULL,                     -- Rent | Damage | Market Fee | ...
    period      TEXT NOT NULL,                     -- YYYY-MM
    due_date    TEXT NOT NULL,
    amount      REAL NOT NULL DEFAULT 0,           -- billed charge (frozen at issue time)
    status      TEXT NOT NULL DEFAULT 'Unpaid'
                    CHECK(status IN ('Unpaid','Partially Paid','Paid','Overdue')),
    note        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED: paid (derived = SUM confirmed payments for bill)

CREATE TABLE payments (
    id              TEXT PRIMARY KEY,
    bill_id         TEXT REFERENCES bills(id),     -- NULL when advance-only
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    collector_id    TEXT REFERENCES collectors(id),
    lease_id        TEXT REFERENCES lease_contracts(id),
    amount          REAL NOT NULL DEFAULT 0,
    method          TEXT NOT NULL DEFAULT 'Cash',
    ref             TEXT,
    paid_on         TEXT NOT NULL,                 -- date
    paid_at_time    TEXT,
    status          TEXT NOT NULL DEFAULT 'Confirmed'
                        CHECK(status IN ('Confirmed','Pending','Rejected')),
    proof_file      TEXT,
    cash_tendered   REAL NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED: stall_no, type, period (join via bill/lease)
-- REMOVED: receipt_id (receipts.payment_id is the owning side)

CREATE TABLE receipts (
    id              TEXT PRIMARY KEY,
    payment_id      TEXT NOT NULL UNIQUE REFERENCES payments(id),
    receipt_no      TEXT NOT NULL UNIQUE,
    issued_on       TEXT NOT NULL,
    issued_at_time  TEXT,
    voided          INTEGER NOT NULL DEFAULT 0,
    void_reason     TEXT DEFAULT '',
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED denormalized copies: vendor_name, stall_no, bill_type, period,
-- amount, method, ref, collector_id, collector_name (all joinable via payment_id)

CREATE TABLE vendor_advance_credits (
    id              TEXT PRIMARY KEY,
    payment_id      TEXT NOT NULL UNIQUE REFERENCES payments(id),
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    lease_id        TEXT NOT NULL REFERENCES lease_contracts(id),
    through_period  TEXT NOT NULL,
    amount          REAL NOT NULL DEFAULT 0,
    remaining       REAL NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE utility_bills (
    id              TEXT PRIMARY KEY,
    utility_type    TEXT NOT NULL CHECK(utility_type IN ('Water','Electricity')),
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    stall_id        TEXT REFERENCES stalls(id),
    period          TEXT NOT NULL,
    due_date        TEXT NOT NULL,
    prev_reading    REAL NOT NULL DEFAULT 0,
    curr_reading    REAL NOT NULL DEFAULT 0,
    rate            REAL NOT NULL DEFAULT 0,       -- rate frozen at bill time
    status          TEXT NOT NULL DEFAULT 'Unpaid'
                        CHECK(status IN ('Unpaid','Partially Paid','Paid')),
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED: usage (= curr_reading - prev_reading), amount (= usage * rate), paid (derived)

-- ---------------------------------------------------------------------------
-- COMPLIANCE / REPORTS / COMMS
-- ---------------------------------------------------------------------------

CREATE TABLE violations (
    id                  TEXT PRIMARY KEY,
    vendor_id           TEXT NOT NULL REFERENCES vendors(id),
    stall_id            TEXT REFERENCES stalls(id),
    violation_type_id   TEXT NOT NULL REFERENCES violation_types(id),
    description         TEXT,
    fine                REAL NOT NULL DEFAULT 0,  -- assessed fine (may differ from default)
    status              TEXT NOT NULL DEFAULT 'Open'
                            CHECK(status IN ('Open','Under Review','Resolved')),
    occurred_on         TEXT NOT NULL,
    recorded_by         TEXT REFERENCES users(id),
    resolve_note        TEXT DEFAULT '',
    created_at          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
-- REMOVED: type text, severity (determined by violation_types), fine_paid (derived)

CREATE TABLE vendor_id_submissions (
    id              TEXT PRIMARY KEY,
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    user_id         TEXT REFERENCES users(id),
    front_file      TEXT,
    back_file       TEXT,
    status          TEXT NOT NULL DEFAULT 'Pending'
                        CHECK(status IN ('Pending','Approved','Rejected')),
    reviewed_by     TEXT REFERENCES users(id),
    reviewed_at     TEXT,
    remarks         TEXT DEFAULT '',
    submitted_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE vendor_reports (
    id              TEXT PRIMARY KEY,
    vendor_id       TEXT NOT NULL REFERENCES vendors(id),
    stall_id        TEXT REFERENCES stalls(id),
    title           TEXT NOT NULL,
    category        TEXT NOT NULL,
    description     TEXT,
    photo           TEXT,
    status          TEXT NOT NULL DEFAULT 'Open'
                        CHECK(status IN ('Open','In Progress','Resolved')),
    staff_note      TEXT DEFAULT '',
    submitted_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE market_issue_reports (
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
    status              TEXT NOT NULL DEFAULT 'Open'
                            CHECK(status IN ('Open','In Progress','Resolved')),
    staff_note          TEXT DEFAULT '',
    submitted_at        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE market_issue_notices (
    id              TEXT PRIMARY KEY,
    report_id       TEXT NOT NULL REFERENCES market_issue_reports(id),
    target_user_id  TEXT NOT NULL REFERENCES users(id),
    description     TEXT NOT NULL,
    issued_by       TEXT REFERENCES users(id),
    created_at      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Daily totals are a report snapshot keyed by collector + date (not recomputed columns on payments)
CREATE TABLE daily_collection_reports (
    id              TEXT PRIMARY KEY,
    report_date     TEXT NOT NULL,
    collector_id    TEXT NOT NULL REFERENCES collectors(id),
    notes           TEXT DEFAULT '',
    submitted_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    status          TEXT NOT NULL DEFAULT 'Submitted',
    UNIQUE(report_date, collector_id)
);
-- REMOVED: collector_name, total_cash, total_online, total_amount, transaction_count
-- Those values are obtained by aggregating payments for that collector/date.

CREATE TABLE notifications (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id),
    type        TEXT NOT NULL DEFAULT 'default',
    message     TEXT NOT NULL,
    link        TEXT DEFAULT '#',
    is_read     INTEGER NOT NULL DEFAULT 0,
    is_archived INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Immutable audit trail: user_name kept only as a frozen snapshot at event time
-- (optional exception to strict 3NF for non-mutable forensic logs)
CREATE TABLE audit_logs (
    id          TEXT PRIMARY KEY,
    user_id     TEXT REFERENCES users(id),
    action      TEXT NOT NULL,
    entity      TEXT,
    entity_id   TEXT,
    detail      TEXT,
    timestamp   TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- ---------------------------------------------------------------------------
-- HELPER VIEWS (derived attributes — keep out of base tables)
-- ---------------------------------------------------------------------------

CREATE VIEW bill_balances AS
SELECT
    b.id AS bill_id,
    b.amount,
    COALESCE(SUM(CASE WHEN p.status = 'Confirmed' THEN p.amount ELSE 0 END), 0) AS paid,
    b.amount - COALESCE(SUM(CASE WHEN p.status = 'Confirmed' THEN p.amount ELSE 0 END), 0) AS balance
FROM bills b
LEFT JOIN payments p ON p.bill_id = b.id
GROUP BY b.id;

CREATE VIEW utility_bill_amounts AS
SELECT
    id AS utility_bill_id,
    (curr_reading - prev_reading) AS usage,
    (curr_reading - prev_reading) * rate AS amount
FROM utility_bills;

CREATE VIEW stall_occupancy AS
SELECT
    s.id AS stall_id,
    s.number,
    lc.id AS lease_id,
    lc.vendor_id,
    lc.start_date,
    lc.end_date
FROM stalls s
LEFT JOIN lease_contracts lc
    ON lc.stall_id = s.id AND lc.status = 'Active';
