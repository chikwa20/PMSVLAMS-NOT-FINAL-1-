# UI implementation requirements

Before any website UI change, read the **UI layout guidelines** section in `README.md` and treat it as a project requirement. Apply it across all relevant components, not only the reported example; inspect shared and page-specific styles, verify spacing and alignment at desktop and mobile widths, and update shared styles where appropriate.

# Database design and 3NF requirements

Every schema change in `backend/db.py` (and `docs/schema_3nf.sql`) must strictly satisfy **Third Normal Form (3NF)**:

- **1NF:** Keep every column atomic; no comma-separated lists or repeating column groups.
- **2NF:** Every non-key attribute must depend on the entire primary key.
- **3NF:** Eliminate transitive dependencies, duplicated attributes, and stored derived values from base tables:
  - Do not duplicate user/profile attributes (`name`, `contact`, `email`, `address`) into `vendors`, `collectors`, `audit_logs`, `daily_collection_reports`, or `receipts`; reference `users(id)` via foreign key and join on read.
  - Do not store derived occupancy (`vendor_id`, `stall_id`, `lease_start`, `lease_end`) on `stalls` or `vendors`; derive active occupancy from `lease_contracts` (via `stall_occupancy`).
  - Do not store derived totals or snapshots (`paid`, `remaining`, `total_cash`, `total_online`, `transaction_count`, `receipt_no`, `paid_at`, `payment_method`) on base tables; compute them in SQL views (`bill_balances`, `advance_credit_balances`, `receipt_details`) or queries.
  - Use lookup tables with foreign keys (`sections`, `business_categories`, `violation_types`) instead of unlinked free-text category/type columns.
  - Keep `PRAGMA foreign_keys = ON`, add appropriate `CHECK` constraints (e.g. `payments.method IN ('Cash', 'Maya Checkout')`), and verify `PRAGMA foreign_key_check` returns zero violations after any schema change.
