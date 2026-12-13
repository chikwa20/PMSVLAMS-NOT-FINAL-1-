"""Role-scoped endpoints for the capstone's approved market workflows."""
import base64
import csv
import calendar
import io
import os
import re
import secrets
import sqlite3
import zipfile
import hmac
import html as _html
import json
import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import quote
from datetime import date, datetime
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, send_from_directory, session
from werkzeug.utils import secure_filename

from .. import maya_adapter
#.db_sqlite_backup
from ..db import (
    PLAN_BLOCKS, auditlog, dict_row, dict_rows, email_in_use, get_db, next_id,
    now_str, notify_role, notify_user, notify_welcome, today_str,
)

PLAN_SLOTS = [(x, y) for _name, xs, ys, _prefix in PLAN_BLOCKS for y in ys for x in xs]

core_bp = Blueprint("core", __name__, url_prefix="/api")

ADMIN = "supervisor"
LEASING = "staff"
CASHIER = "collector"
VENDOR = "vendor"
MONTHLY_LATE_FEE_AMOUNT = 50.0
ALL_STAFF = (ADMIN, LEASING, CASHIER)
ROLE_LABELS = {
    ADMIN: "Administrator",
    LEASING: "Leasing Officer",
    CASHIER: "Cashier / Collection Officer",
    VENDOR: "Vendor / Applicant",
}
logger = logging.getLogger(__name__)


def _json_error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


def _current_user(conn=None):
    user_id = session.get("user_id")
    if not user_id:
        return None
    owns_conn = conn is None
    conn = conn or get_db()
    row = conn.execute(
        "SELECT id,name,username,email,role,contact,address,status,COALESCE(is_archived,0) AS is_archived FROM users WHERE id=?",
        (user_id,),
    ).fetchone()
    if owns_conn:
        conn.close()
    if not row or row["status"] != "Active" or int(row["is_archived"] or 0):
        session.clear()
        return None
    user = dict(row)
    user["roleLabel"] = ROLE_LABELS.get(user["role"], user["role"])
    return user


def _roles(*allowed):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            user = _current_user()
            if not user:
                return _json_error("Sign in to continue.", 401)
            if user["role"] not in allowed:
                return _json_error("Your account does not have access to this action.", 403)
            request.market_user = user
            return fn(*args, **kwargs)
        return wrapped
    return decorate


def _data():
    return request.get_json(silent=True) or {}
STANDARD_RENTAL_TERMS = "\n".join((
    "Each vendor may submit one application or hold one stall assignment at a time. The application is for the stall selected on the map.",
    "An application with no activity for seven days is automatically cancelled. The stall hold is released when no other open application needs it.",
    "The lease dates and monthly rate are set when the application is approved. The minimum lease term is one calendar month. Request renewals in writing and wait for approval.",
    "Rent bills are generated automatically on lease start-date anniversaries. The first bill is created on the lease start date and is due on the next monthly anniversary. Each started rental period costs the full monthly rate, including a short final period.",
    "Rent must be paid by the due date shown on each bill. A monthly late fee of PHP 50 is added for each full month that a rent bill remains unpaid after its due date.",
    "Accepted payment options are Maya Checkout and Cash only. Pay rent and approved damage bills through the system's Maya Checkout or request cash collection from a Collector. A Maya payment is confirmed automatically only when Maya reports PAYMENT_SUCCESS in PHP for the exact checkout amount; the system then issues a receipt. Cash payments require Collector confirmation and a receipt; screenshots or redirect pages alone do not confirm payment. Once a payment is completed, there is no refund, especially for advance rent payments requested by the vendor.",
    "Use the stall only for the approved business. Do not transfer or sublet it without written approval.",
    "Keep the stall and its immediate area clean, follow sanitation, fire-safety, operating-hour, and public-market rules, and promptly report damage or hazards.",
    "Allow authorized market personnel to inspect the stall. At lease end, return it in orderly condition and settle unpaid rent and approved charges.",
    "Admins and Leasing Officers may issue separate documented damage or other approved non-rent charges."
))


def _current_rental_terms(conn):
    row = conn.execute(
        "SELECT setting_value FROM system_settings WHERE setting_key='rental_terms'"
    ).fetchone()
    terms = row["setting_value"] if row and row["setting_value"].strip() else STANDARD_RENTAL_TERMS
    outdated_payment_rule = "Bills may be paid in full or in part by cash or online transfer. Online payments need proof; a collector must confirm payment before it is recorded and a receipt is issued."
    previous_payment_rule_2 = "Pay scheduled rent bills through the system's Maya Checkout, request cash collection, or submit an off-system bank/e-wallet transfer reference with proof for Collector review. A Maya payment is confirmed automatically only when Maya reports PAYMENT_SUCCESS in PHP for the exact checkout amount; the system then issues a receipt. Cash and off-system transfers require Collector confirmation and a receipt; screenshots or redirect pages alone do not confirm payment."
    previous_payment_rule = "Pay scheduled rent bills through the system's Maya Checkout, request cash collection, or submit an off-system bank/e-wallet transfer reference with proof for Collector review. A bill is paid only after the system verifies the Maya payment or an authorized Collector confirms the cash or transfer and issues a receipt; screenshots or redirect pages alone do not confirm payment."
    current_payment_rule = "Accepted payment options are Maya Checkout and Cash only. Pay rent and approved damage bills through the system's Maya Checkout or request cash collection from a Collector. A Maya payment is confirmed automatically only when Maya reports PAYMENT_SUCCESS in PHP for the exact checkout amount; the system then issues a receipt. Cash payments require Collector confirmation and a receipt; screenshots or redirect pages alone do not confirm payment. Once a payment is completed, there is no refund, especially for advance rent payments requested by the vendor."
    return terms.replace(outdated_payment_rule, current_payment_rule).replace(previous_payment_rule, current_payment_rule).replace(previous_payment_rule_2, current_payment_rule)


@core_bp.get("/rental-terms")
@_roles(ADMIN, LEASING, VENDOR)
def get_rental_terms():
    conn = get_db()
    row = conn.execute(
        "SELECT s.setting_value,s.updated_at,u.name AS updated_by_name "
        "FROM system_settings s LEFT JOIN users u ON u.id=s.updated_by "
        "WHERE s.setting_key='rental_terms'"
    ).fetchone()
    terms = _current_rental_terms(conn)
    conn.close()
    return jsonify({"ok": True, "data": {
        "terms": terms,
        "updated_at": row["updated_at"] if row else None,
        "updated_by_name": row["updated_by_name"] if row else None,
    }})


@core_bp.put("/rental-terms")
@_roles(ADMIN, LEASING)
def update_rental_terms():
    user, data = request.market_user, _data()
    terms = str(data.get("terms") or "").replace("\r\n", "\n").strip()
    if len(terms) < 100 or len(terms) > 12000:
        return _json_error("Rental terms must be between 100 and 12,000 characters.")
    required_fee_clause = "A monthly late fee of PHP 50 is added for each full month that a rent bill remains unpaid after its due date."
    if required_fee_clause.lower() not in terms.lower():
        return _json_error("Keep the automatic PHP 50 monthly late-fee rule in the terms so the written rule matches billing.")
    conn = get_db()
    timestamp = now_str()
    conn.execute(
        "INSERT INTO system_settings(setting_key,setting_value,updated_by,updated_at) VALUES('rental_terms',?,?,?) "
        "ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value,updated_by=excluded.updated_by,updated_at=excluded.updated_at",
        (terms, user["id"], timestamp),
    )
    auditlog(conn, user["id"], user["name"], "update_rental_terms", "System setting", "rental_terms",
             "Updated standard vendor and lease terms; applies to leases approved after this change")
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "data": {"terms": terms, "updated_at": timestamp}})


_STALL_SELECT = (
    "SELECT s.*,sec.name AS section,cat.name AS category,"
    "occ.vendor_id,occ.vendor_name "
    "FROM stalls s "
    "JOIN sections sec ON sec.id=s.section_id "
    "JOIN business_categories cat ON cat.id=s.category_id "
    "LEFT JOIN stall_occupancy occ ON occ.stall_id=s.id"
)

_VENDOR_SELECT = (
    "SELECT v.*,u.name,u.contact,u.email,u.address,"
    "lc.stall_id,lc.start_date AS lease_start,lc.end_date AS lease_end,"
    "st.number AS stall_number "
    "FROM vendors v "
    "JOIN users u ON u.id=v.user_id "
    "LEFT JOIN lease_contracts lc ON lc.vendor_id=v.id AND lc.status='Active' "
    "LEFT JOIN stalls st ON st.id=lc.stall_id"
)

_BILL_SELECT = (
    "SELECT b.*,bb.status,bb.payment_status,bb.paid,bb.balance,bb.receipt_no,bb.paid_at,"
    "bb.payment_method,bb.collected_by_user_id,"
    "u.name AS vendor_name,v.user_id,"
    "s.number AS stall_number,sec.name AS section "
    "FROM bills b "
    "JOIN bill_balances bb ON bb.bill_id=b.id "
    "JOIN vendors v ON v.id=b.vendor_id "
    "JOIN users u ON u.id=v.user_id "
    "LEFT JOIN stalls s ON s.id=b.stall_id "
    "LEFT JOIN sections sec ON sec.id=s.section_id"
)

_PAYMENT_SELECT = (
    "SELECT p.*,"
    "COALESCE(bs.number,ls.number,'') AS stall_no,"
    "COALESCE(b.type,CASE WHEN p.bill_id IS NULL AND p.lease_id IS NOT NULL THEN 'Advance Rent' ELSE 'Payment' END) AS type,"
    "COALESCE(NULLIF(p.advance_period,''),b.period) AS period,"
    "COALESCE(NULLIF(p.advance_period,''),b.period) AS display_period,"
    "u.name AS vendor_name,"
    "CASE WHEN r.id IS NULL THEN NULL ELSE ('OR-' || substr(r.date,1,4) || '-' || printf('%04d', CAST(substr(r.id, instr(r.id,'-')+1) AS INTEGER))) END AS receipt_no "
    "FROM payments p "
    "JOIN vendors v ON v.id=p.vendor_id "
    "JOIN users u ON u.id=v.user_id "
    "LEFT JOIN bills b ON b.id=p.bill_id "
    "LEFT JOIN stalls bs ON bs.id=b.stall_id "
    "LEFT JOIN lease_contracts lc ON lc.id=p.lease_id "
    "LEFT JOIN stalls ls ON ls.id=lc.stall_id "
    "LEFT JOIN receipts r ON r.payment_id=p.id"
)

_LEASE_SELECT = (
    "SELECT l.*,u.name AS vendor_name,s.number AS stall_number,sec.name AS section,"
    "approver.name AS approved_by_name,"
    "CASE WHEN rr.id IS NOT NULL THEN 1 ELSE 0 END AS renewal_requested,"
    "rr.start_date AS renewal_start_date,rr.end_date AS renewal_end_date,rr.monthly_rate AS renewal_monthly_rate "
    "FROM lease_contracts l "
    "JOIN vendors v ON v.id=l.vendor_id "
    "JOIN users u ON u.id=v.user_id "
    "JOIN stalls s ON s.id=l.stall_id "
    "JOIN sections sec ON sec.id=s.section_id "
    "LEFT JOIN users approver ON approver.id=l.created_by "
    "LEFT JOIN lease_renewal_requests rr ON rr.lease_id=l.id AND rr.status='Requested'"
)


def _vendor_for_user(conn, user):
    return conn.execute(_VENDOR_SELECT + " WHERE v.user_id=?", (user["id"],)).fetchone()


def _record_stall_change(conn, stall_id, old_status, new_status, vendor_id, user_id, note=""):
    if old_status == new_status:
        return
    conn.execute(
        "INSERT INTO stall_status_history(id,stall_id,old_status,new_status,vendor_id,changed_by,note,changed_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (next_id(conn, "stall_status_history", "STH"), stall_id, old_status,
         new_status, vendor_id, user_id, note, now_str()),
    )


def _audit(conn, user, action, entity, entity_id, detail):
    auditlog(conn, user["id"], user["name"], action, entity, entity_id, detail)


def _notify_vendor(conn, vendor_id, kind, message, link="/portal"):
    row = conn.execute("SELECT user_id FROM vendors WHERE id=?", (vendor_id,)).fetchone()
    if row and row["user_id"]:
        notify_user(conn, row["user_id"], kind, message, link)


def _as_stall(row):
    value = dict(row)
    return {
        "id": value["id"], "number": value["number"], "section": value["section"], "category": value.get("category", "General"),
        "length": value["length"], "width": value["width"], "rate": value["rate"],
        "status": value["status"], "vendorId": value.get("vendor_id"),
        "vendorName": value.get("vendor_name"),
        "mapX": value.get("map_x"), "mapY": value.get("map_y"),
    }


def _as_vendor(row):
    value = dict(row)
    return {
        "id": value["id"], "name": value["name"], "contact": value.get("contact"),
        "email": value.get("email"), "address": value.get("address"),
        "shopType": value.get("shop_type"), "stallId": value.get("stall_id"),
        "status": value.get("lifecycle_status") or value["status"], "userId": value.get("user_id"),
        "idStatus": value.get("id_status"), "leaseStart": value.get("lease_start"),
        "leaseEnd": value.get("lease_end"),
    }


def _as_application(row):
    value = dict(row)
    status = "Cancelled" if value.get("cancelled_at") else value["status"]
    return {
        "id": value["id"], "vendorId": value["vendor_id"],
        "vendorName": value.get("vendor_name"), "reviewerName": value.get("reviewer_name"), "preferredStallId": value.get("preferred_stall_id"),
        "preferredStall": value.get("preferred_stall"), "businessName": value["business_name"],
        "shopType": value["shop_type"], "requirements": value.get("requirements") or "",
        "hasDocument": bool(value.get("document_path")), "status": status, "isArchived": bool(value.get("is_archived")),
        "hasValidId": bool(value.get("valid_id_path")),
        "requestedLeaseStart": value.get("requested_lease_start"), "requestedLeaseEnd": value.get("requested_lease_end"),
        "contact": value.get("vendor_contact"), "email": value.get("vendor_email"), "address": value.get("vendor_address"),
        "reviewNote": value.get("review_note") or "", "submittedAt": value["submitted_at"],
    }


def _application_query(conn, where="", params=()):
    return conn.execute(
        "SELECT a.*,u.name AS vendor_name,u.contact AS vendor_contact,u.email AS vendor_email,u.address AS vendor_address,s.number AS preferred_stall,reviewer.name AS reviewer_name "
        "FROM stall_applications a JOIN vendors v ON v.id=a.vendor_id JOIN users u ON u.id=v.user_id "
        "LEFT JOIN stalls s ON s.id=a.preferred_stall_id LEFT JOIN users reviewer ON reviewer.id=a.reviewed_by " + where + " ORDER BY a.submitted_at DESC",
        params,
    ).fetchall()


def _active_lease(conn, stall_id):
    return conn.execute("SELECT * FROM lease_contracts WHERE stall_id=? AND status='Active'", (stall_id,)).fetchone()


def _advance_payment_limit(conn, vendor_id, lease, through_period, exclude_payment_id=None):
    """Return remaining prepaid-rent capacity for unbilled future lease months."""
    if not lease or through_period > lease["end_date"][:7]:
        return 0.0
    today_period = today_str()[:7]
    today_year, today_month = (int(part) for part in today_period.split("-"))
    next_period = f"{today_year + (today_month // 12):04d}-{(today_month % 12) + 1:02d}"
    start_period = max(lease["start_date"][:7], next_period)
    if through_period < start_period:
        return 0.0
    installment_periods = [
        period_start.strftime("%Y-%m")
        for period_start, _due in _lease_rent_installments(lease["start_date"], lease["end_date"])
    ]
    periods = [period for period in installment_periods if start_period <= period <= through_period]
    if not periods:
        return 0.0
    billed = {row["period"] for row in conn.execute(
        "SELECT period FROM bills WHERE vendor_id=? AND stall_id=? AND type IN ('Rent','Market Fee')",
        (vendor_id, lease["stall_id"]),
    ).fetchall()}
    unbilled_months = sum(1 for period in periods if period not in billed)
    capacity = round(unbilled_months * float(lease["monthly_rate"]), 2)
    first_period = periods[0]
    credits = conn.execute(
        "SELECT COALESCE(SUM(remaining),0) FROM advance_credit_balances WHERE lease_id=? AND remaining>0 AND through_period>=?",
        (lease["id"], first_period),
    ).fetchone()[0]
    sql = "SELECT COALESCE(SUM(amount),0) FROM payments WHERE vendor_id=? AND lease_id=? AND bill_id IS NULL AND status='Pending' AND advance_period>=?"
    params = [vendor_id, lease["id"], first_period]
    if exclude_payment_id:
        sql += " AND id<>?"; params.append(exclude_payment_id)
    pending = conn.execute(sql, params).fetchone()[0]
    return round(max(0.0, capacity - float(credits or 0) - float(pending or 0)), 2)


def _apply_advance_credits_to_open_bills(conn, vendor_id, lease_id, stall_id):
    """Apply available advance rent credits to open rent bills oldest-first,
    and issue paid rent bills for future lease months fully covered by advance credit."""
    credits = [dict(row) for row in conn.execute(
        "SELECT credit_id AS id,through_period,remaining FROM advance_credit_balances "
        "WHERE vendor_id=? AND lease_id=? AND remaining>0 ORDER BY created_at ASC, credit_id ASC",
        (vendor_id, lease_id),
    ).fetchall()]
    if not credits:
        return 0.0
    applied_total = 0.0
    timestamp = now_str()

    open_bills = conn.execute(
        "SELECT b.id,b.amount,bb.paid,b.due_date FROM bills b "
        "JOIN bill_balances bb ON bb.bill_id=b.id "
        "WHERE b.vendor_id=? AND b.stall_id=? AND b.type IN ('Rent','Market Fee') "
        "AND bb.paid<b.amount ORDER BY b.period ASC, b.due_date ASC, b.id ASC",
        (vendor_id, stall_id),
    ).fetchall()
    for bill in open_bills:
        remaining_due = round(float(bill["amount"]) - float(bill["paid"]), 2)
        if remaining_due <= 0:
            continue
        applied = 0.0
        for credit in credits:
            if remaining_due <= 0:
                break
            avail = round(float(credit["remaining"]), 2)
            if avail <= 0:
                continue
            take = round(min(avail, remaining_due), 2)
            credit["remaining"] = round(avail - take, 2)
            alloc_id = next_id(conn, "bill_advance_allocations", "BAA")
            conn.execute(
                "INSERT INTO bill_advance_allocations(id,bill_id,credit_id,amount,created_at) VALUES(?,?,?,?,?)",
                (alloc_id, bill["id"], credit["id"], take, timestamp),
            )
            applied = round(applied + take, 2)
            remaining_due = round(remaining_due - take, 2)
        if applied > 0:
            applied_total = round(applied_total + applied, 2)

    lease = conn.execute(
        "SELECT l.*, s.number AS stall_number FROM lease_contracts l "
        "JOIN stalls s ON s.id=l.stall_id WHERE l.id=? AND l.vendor_id=? AND l.status='Active'",
        (lease_id, vendor_id),
    ).fetchone()
    if lease and float(lease["monthly_rate"] or 0) > 0:
        monthly_rate = round(float(lease["monthly_rate"]), 2)
        code = re.sub(r"[^A-Za-z0-9]", "", lease["stall_number"] or "STALL")[:8].upper()
        for period_start, period_end in _lease_rent_installments(lease["start_date"], lease["end_date"]):
            period_str = period_start.strftime("%Y-%m")
            existing = conn.execute(
                "SELECT 1 FROM bills WHERE lease_id=? AND rent_start=? AND type='Rent' LIMIT 1",
                (lease_id, period_start.isoformat()),
            ).fetchone()
            if existing:
                continue
            legacy = conn.execute(
                "SELECT 1 FROM bills WHERE vendor_id=? AND stall_id=? AND period=? AND type IN ('Rent','Market Fee') LIMIT 1",
                (vendor_id, stall_id, period_str),
            ).fetchone()
            if legacy:
                continue
            eligible_credits = [
                c for c in credits
                if round(float(c["remaining"]), 2) > 0
                and (not c["through_period"] or period_str <= c["through_period"])
            ]
            eligible_total = round(sum(float(c["remaining"]) for c in eligible_credits), 2)
            if eligible_total < monthly_rate:
                break
            bill_id = next_id(conn, "bills", "BL")
            reference_no = f"MPM-{code}-{period_str.replace('-', '')}-{secrets.token_hex(4).upper()}"
            conn.execute(
                "INSERT INTO bills(id,vendor_id,stall_id,type,period,due_date,amount,note,lease_id,rent_start,rent_end,reference_no,created_at,updated_at) "
                "VALUES(?,?,?,'Rent',?,?,?,'Advance monthly rent',?,?,?,?,?,?)",
                (bill_id, vendor_id, stall_id, period_str, period_end.isoformat(), monthly_rate,
                 lease_id, period_start.isoformat(), period_end.isoformat(), reference_no, timestamp, timestamp),
            )
            remaining_due = monthly_rate
            for credit in eligible_credits:
                if remaining_due <= 0:
                    break
                avail = round(float(credit["remaining"]), 2)
                if avail <= 0:
                    continue
                take = round(min(avail, remaining_due), 2)
                credit["remaining"] = round(avail - take, 2)
                alloc_id = next_id(conn, "bill_advance_allocations", "BAA")
                conn.execute(
                    "INSERT INTO bill_advance_allocations(id,bill_id,credit_id,amount,created_at) VALUES(?,?,?,?,?)",
                    (alloc_id, bill_id, credit["id"], take, timestamp),
                )
                remaining_due = round(remaining_due - take, 2)
            applied_total = round(applied_total + monthly_rate, 2)
    return applied_total


def _expire_due_leases(conn):
    """Apply contractual end dates as ordinary expirations when market data is read."""
    due = conn.execute("SELECT * FROM lease_contracts WHERE status='Active' AND end_date<?", (today_str(),)).fetchall()
    if not due:
        return
    for lease in due:
        stall = conn.execute("SELECT status FROM stalls WHERE id=?", (lease["stall_id"],)).fetchone()
        conn.execute("UPDATE lease_contracts SET status='Expired',updated_at=? WHERE id=? AND status='Active'", (now_str(), lease["id"]))
        if stall and stall["status"] == "Occupied" and not _active_lease(conn, lease["stall_id"]):
            conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (now_str(), lease["stall_id"]))
            _record_stall_change(conn, lease["stall_id"], stall["status"], "Available", lease["vendor_id"], None, "Lease expired at its agreement end date")
        _notify_vendor(conn, lease["vendor_id"], "lease_expired", "Your lease expired on its agreement end date. Contact the leasing office to renew.")
    conn.commit()


def _add_months(value):
    year = value.year + (value.month // 12)
    month = value.month % 12 + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def _month_anniversary(start_date, month_offset):
    month_index = start_date.year * 12 + start_date.month - 1 + month_offset
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    return date(year, month, min(start_date.day, calendar.monthrange(year, month)[1]))


def _lease_rent_installments(start_value, end_value):
    start_date = date.fromisoformat(start_value) if isinstance(start_value, str) else start_value
    end_date = date.fromisoformat(end_value) if isinstance(end_value, str) else end_value
    installments = []
    offset = 0
    while _month_anniversary(start_date, offset) < end_date:
        period_start = _month_anniversary(start_date, offset)
        next_anniversary = _month_anniversary(start_date, offset + 1)
        installments.append((period_start, min(next_anniversary, end_date)))
        offset += 1
    return installments


def run_scheduled_automations():
    """Issue anniversary rent bills and cancel applications idle for seven days."""
    conn = get_db()
    try:
        _expire_due_leases(conn)
        conn.execute("BEGIN IMMEDIATE")
        current_day = date.fromisoformat(today_str())
        timestamp = now_str()

        stale_applications = conn.execute(
            "SELECT a.id,a.vendor_id,a.preferred_stall_id,v.user_id,u.name "
            "FROM stall_applications a JOIN vendors v ON v.id=a.vendor_id JOIN users u ON u.id=v.user_id "
            "WHERE a.status IN ('Pending','In Review','Returned') AND a.cancelled_at IS NULL "
            "AND datetime(COALESCE(a.last_activity_at,a.reviewed_at,a.submitted_at)) <= datetime('now','localtime','-7 days')"
        ).fetchall()
        for application in stale_applications:
            conn.execute("UPDATE stall_applications SET cancelled_at=?,last_activity_at=? WHERE id=? AND cancelled_at IS NULL",
                         (timestamp, timestamp, application["id"]))
            other_hold = conn.execute(
                "SELECT 1 FROM stall_applications WHERE preferred_stall_id=? AND id<>? "
                "AND status IN ('Pending','In Review','Returned') AND cancelled_at IS NULL LIMIT 1",
                (application["preferred_stall_id"], application["id"]),
            ).fetchone()
            if application["preferred_stall_id"] and not other_hold:
                stall = conn.execute("SELECT status FROM stalls WHERE id=?", (application["preferred_stall_id"],)).fetchone()
                if stall and stall["status"] == "For Application":
                    conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (timestamp, application["preferred_stall_id"]))
                    _record_stall_change(conn, application["preferred_stall_id"], "For Application", "Available", None, None, "Application automatically cancelled after seven days without activity")
            notify_user(conn, application["user_id"], "application_auto_cancelled",
                        "Your stall application was cancelled after seven days without activity. You may submit a new application if you still need a stall.", "/portal")
            auditlog(conn, None, "System", "auto_cancel_application", "Application", application["id"], "Cancelled after seven days without activity")

        leases = conn.execute(
            "SELECT l.*,v.user_id,s.number AS stall_number FROM lease_contracts l "
            "JOIN vendors v ON v.id=l.vendor_id JOIN stalls s ON s.id=l.stall_id "
            "WHERE l.status='Active' AND l.start_date<=? AND l.end_date>=? ORDER BY l.start_date",
            (current_day.isoformat(), current_day.isoformat()),
        ).fetchall()
        for lease in leases:
            lease_start = date.fromisoformat(lease["start_date"])
            lease_end = date.fromisoformat(lease["end_date"])
            for period_start, period_end in _lease_rent_installments(lease_start, lease_end):
                if period_start > current_day:
                    break
                existing = conn.execute("SELECT id FROM bills WHERE lease_id=? AND rent_start=? AND type='Rent'", (lease["id"], period_start.isoformat())).fetchone()
                if existing:
                    continue
                legacy = conn.execute("SELECT id FROM bills WHERE vendor_id=? AND stall_id=? AND period=? AND type IN ('Rent','Market Fee') LIMIT 1",
                                      (lease["vendor_id"], lease["stall_id"], period_start.strftime("%Y-%m"))).fetchone()
                if legacy:
                    continue
                bill_id = next_id(conn, "bills", "BL")
                amount = round(float(lease["monthly_rate"]), 2)
                due_date = period_end.isoformat()
                conn.execute(
                    "INSERT INTO bills(id,vendor_id,stall_id,type,period,due_date,amount,note,lease_id,rent_start,rent_end,created_at,updated_at) "
                    "VALUES(?,?,?,'Rent',?,?,?,'Automatically scheduled monthly rent',?,?,?,?,?)",
                    (bill_id, lease["vendor_id"], lease["stall_id"], period_start.strftime("%Y-%m"), due_date, amount,
                     lease["id"], period_start.isoformat(), period_end.isoformat(), timestamp, timestamp),
                )
                credits = conn.execute(
                    "SELECT credit_id AS id,remaining FROM advance_credit_balances WHERE vendor_id=? AND lease_id=? AND remaining>0 ORDER BY created_at,credit_id",
                    (lease["vendor_id"], lease["id"]),
                ).fetchall()
                applied = 0.0
                for credit in credits:
                    if applied >= amount:
                        break
                    credit_amount = min(float(credit["remaining"]), round(amount - applied, 2))
                    applied = round(applied + credit_amount, 2)
                    alloc_id = next_id(conn, "bill_advance_allocations", "BAA")
                    conn.execute(
                        "INSERT INTO bill_advance_allocations(id,bill_id,credit_id,amount,created_at) VALUES(?,?,?,?,?)",
                        (alloc_id, bill_id, credit["id"], credit_amount, timestamp),
                    )
                notify_user(conn, lease["user_id"], "bill_posted",
                            f"Your rent bill for Stall {lease['stall_number']} ({period_start.isoformat()} to {period_end.isoformat()}) is ready: ₱{amount:,.2f}, due {due_date}.", "/portal")
                auditlog(conn, None, "System", "create_recurring_rent_bill", "Bill", bill_id,
                         f"Created scheduled rent bill for lease {lease['id']} and period {period_start.isoformat()} to {period_end.isoformat()}")
            _apply_advance_credits_to_open_bills(conn, lease["vendor_id"], lease["id"], lease["stall_id"])


        # Late fees continue to accrue after a lease ends if a rent bill is
        # still unpaid, but only if that lease's stored terms include the fee.
        fee_leases = conn.execute(
            "SELECT l.*,v.user_id FROM lease_contracts l JOIN vendors v ON v.id=l.vendor_id "
            "WHERE lower(l.rental_terms) LIKE '%monthly late fee of php 50%'"
        ).fetchall()
        for lease in fee_leases:
            unpaid_rent_bills = conn.execute(
                "SELECT b.id,b.vendor_id,b.stall_id,b.due_date FROM bills b "
                "JOIN bill_balances bb ON bb.bill_id=b.id "
                "WHERE b.lease_id=? AND b.type='Rent' AND bb.paid<b.amount ORDER BY b.due_date,b.id",
                (lease["id"],),
            ).fetchall()
            for rent_bill in unpaid_rent_bills:
                due_date = date.fromisoformat(rent_bill["due_date"])
                offset = 1
                while True:
                    fee_date = _month_anniversary(due_date, offset)
                    if fee_date > current_day:
                        break
                    exists = conn.execute(
                        "SELECT id FROM bills WHERE source_bill_id=? AND fee_date=? AND type='Late Fee'",
                        (rent_bill["id"], fee_date.isoformat()),
                    ).fetchone()
                    if not exists:
                        fee_id = next_id(conn, "bills", "BL")
                        conn.execute(
                            "INSERT INTO bills(id,vendor_id,stall_id,type,period,due_date,amount,note,lease_id,source_bill_id,fee_date,created_at,updated_at) "
                            "VALUES(?,?,?,'Late Fee',?,?,?,'PHP 50 monthly late fee for unpaid rent',?,?,?,?,?)",
                            (fee_id, rent_bill["vendor_id"], rent_bill["stall_id"], fee_date.strftime("%Y-%m"),
                             fee_date.isoformat(), MONTHLY_LATE_FEE_AMOUNT, lease["id"], rent_bill["id"],
                             fee_date.isoformat(), timestamp, timestamp),
                        )
                        notify_user(conn, lease["user_id"], "bill_late_fee_posted",
                                    f"A PHP 50 late fee was added because rent bill {rent_bill['id']} remains unpaid for a full month.", "/portal")
                        auditlog(conn, None, "System", "create_monthly_late_fee", "Bill", fee_id,
                                 f"Added PHP 50 late fee for unpaid rent bill {rent_bill['id']} on {fee_date.isoformat()}")
                    offset += 1

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _legacy_plan_point(map_x, map_y):
    """Translate original seed-grid coordinates to dots on the supplied site plan."""
    x, y = float(map_x or 0), float(map_y or 0)
    if not (0 < x <= 100 and 0 < y <= 100):
        return None
    col = max(0, min(4, round((x - 12) / 10)))
    row = max(0, min(2, round((y - 15) / 20)))
    if col < 2:
        row_y = PLAN_BLOCKS[0][2][row]
    elif col == 2:
        row_y = PLAN_BLOCKS[1][2][row]
    else:
        row_y = PLAN_BLOCKS[2][2][row]
    return (69, 325, 641, 943, 1212)[col], row_y


def _occupied_plan_slots(conn):
    used, unplaced = set(), []
    rows = conn.execute("SELECT id,map_x,map_y FROM stalls ORDER BY id").fetchall()
    for row in rows:
        map_x, map_y = float(row["map_x"] or 0), float(row["map_y"] or 0)
        point = _legacy_plan_point(map_x, map_y)
        if not point and 0 < map_x < 1252 and 0 < map_y < 594:
            point = (round(map_x), round(map_y))
        if point and point not in used:
            used.add(point)
        else:
            unplaced.append(row["id"])
    free = [slot for slot in PLAN_SLOTS if slot not in used]
    for stall_id in unplaced:
        if not free:
            break
        used.add(free.pop(0))
    return used


def _next_plan_slot(conn):
    used = _occupied_plan_slots(conn)
    return next((slot for slot in PLAN_SLOTS if slot not in used), None)


@core_bp.get("/session")
def session_info():
    user = _current_user()
    if not user:
        return _json_error("Not authenticated.", 401)
    return jsonify({"ok": True, "user": user})


@core_bp.get("/profile")
@_roles(*ALL_STAFF, VENDOR)
def own_profile():
    user = request.market_user
    conn = get_db()
    profile = dict(user)
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        if vendor:
            profile.update({"shopType": vendor["shop_type"], "vendorStatus": vendor["status"], "idStatus": vendor["id_status"], "stallId": vendor["stall_id"]})
    conn.close()
    return jsonify({"ok": True, "data": profile})


@core_bp.get("/public/stalls")
def public_stalls():
    conn = get_db()
    _expire_due_leases(conn)
    rows = conn.execute(
        "SELECT s.id,s.number,sec.name AS section,cat.name AS category,s.length,s.width,s.rate,s.status,s.map_x,s.map_y "
        "FROM stalls s JOIN sections sec ON sec.id=s.section_id JOIN business_categories cat ON cat.id=s.category_id "
        "WHERE s.is_archived=0 AND s.status IN ('Available','Occupied','Reserved','Maintenance','For Application') ORDER BY sec.name,s.number"
    ).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [_as_stall(row) for row in rows]})


@core_bp.get("/public/stalls/<stall_id>/photos")
def public_stall_photos(stall_id):
    conn = get_db()
    rows = conn.execute("SELECT id,caption,created_at FROM stall_photos WHERE stall_id=? AND is_archived=0 ORDER BY created_at DESC", (stall_id,)).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [{**dict(row), "url": "/api/public/stall-photos/" + row["id"]} for row in rows]})


@core_bp.get("/public/stall-photos/<photo_id>")
def public_stall_photo(photo_id):
    conn = get_db()
    row = conn.execute("SELECT file_path FROM stall_photos WHERE id=? AND is_archived=0", (photo_id,)).fetchone()
    conn.close()
    if not row:
        return _json_error("Stall photo not found.", 404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], row["file_path"], as_attachment=False)


@core_bp.delete("/stalls/<stall_id>/photos/<photo_id>")
@_roles(ADMIN, LEASING)
def archive_stall_photo(stall_id, photo_id):
    conn = get_db()
    photo = conn.execute(
        "SELECT id FROM stall_photos WHERE id=? AND stall_id=? AND is_archived=0",
        (photo_id, stall_id),
    ).fetchone()
    if not photo:
        conn.close()
        return _json_error("Stall photo not found.", 404)
    conn.execute(
        "UPDATE stall_photos SET is_archived=1 WHERE id=? AND stall_id=?",
        (photo_id, stall_id),
    )
    _audit(conn, request.market_user, "archive_stall_photo", "Stall", stall_id, "Removed uploaded stall photo")
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "data": {"id": photo_id, "is_archived": True}})


@core_bp.post("/stalls/<stall_id>/photos")
@_roles(ADMIN, LEASING)
def upload_stall_photo(stall_id):
    photo = request.files.get("photo")
    caption = (request.form.get("caption") or "").strip()
    if not photo or not photo.filename:
        return _json_error("Choose a stall photo to upload.")
    extension = os.path.splitext(secure_filename(photo.filename))[1].lower()
    if extension not in {".png", ".jpg", ".jpeg", ".webp"} or not (photo.mimetype or "").startswith("image/"):
        return _json_error("Stall photos must be PNG, JPG, or WebP images.")
    conn = get_db()
    if not conn.execute("SELECT 1 FROM stalls WHERE id=?", (stall_id,)).fetchone():
        conn.close(); return _json_error("Stall not found.", 404)
    photo_id = next_id(conn, "stall_photos", "SPH")
    filename = secrets.token_hex(12) + extension
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    photo.save(os.path.join(upload_dir, filename))
    conn.execute("INSERT INTO stall_photos(id,stall_id,file_path,caption,uploaded_by,created_at) VALUES(?,?,?,?,?,?)",
                 (photo_id, stall_id, filename, caption[:200], request.market_user["id"], now_str()))
    _audit(conn, request.market_user, "upload_stall_photo", "Stall", stall_id, "Uploaded stall appearance photo")
    conn.commit(); conn.close()
    return jsonify({"ok": True, "data": {"id": photo_id, "url": "/api/public/stall-photos/" + photo_id}}), 201


@core_bp.get("/public/business-categories")
def public_business_categories():
    conn = get_db()
    rows = conn.execute("SELECT id,name FROM business_categories WHERE is_active=1 ORDER BY sort_order,name").fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


@core_bp.get("/dashboard")
@_roles(*ALL_STAFF, VENDOR)
def dashboard():
    user = request.market_user
    conn = get_db()
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        if not vendor:
            conn.close()
            return jsonify({"ok": True, "data": {"vendor": None}})
        vendor_id = vendor["id"]
        application_count = conn.execute("SELECT COUNT(*) FROM stall_applications WHERE vendor_id=? AND status IN ('Pending','In Review','Returned') AND cancelled_at IS NULL", (vendor_id,)).fetchone()[0]
        lease = conn.execute(
            "SELECT l.*,s.number AS stall_number,sec.name AS section FROM lease_contracts l "
            "JOIN stalls s ON s.id=l.stall_id JOIN sections sec ON sec.id=s.section_id "
            "WHERE l.vendor_id=? AND l.status='Active' ORDER BY l.created_at DESC LIMIT 1", (vendor_id,)
        ).fetchone()
        bills = conn.execute(
            "SELECT b.id,b.type,b.period,b.due_date,b.amount,bb.paid,bb.status FROM bills b "
            "JOIN bill_balances bb ON bb.bill_id=b.id WHERE b.vendor_id=? AND bb.status<>'Paid' ORDER BY b.due_date", (vendor_id,)
        ).fetchall()
        payments = conn.execute(
            _PAYMENT_SELECT + " WHERE p.vendor_id=? ORDER BY p.date DESC,p.created_at DESC LIMIT 8", (vendor_id,)
        ).fetchall()
        app_rows = _application_query(conn, "WHERE a.vendor_id=?", (vendor_id,))
        stall = conn.execute(_STALL_SELECT + " WHERE s.id=?", (vendor["stall_id"],)).fetchone() if vendor["stall_id"] else None
        lease_data = dict_row(lease)
        if lease_data and lease_data["end_date"] < today_str(): lease_data["status"] = "Expired"
        data = {
            "vendor": _as_vendor(vendor), "stall": _as_stall(stall) if stall else None,
            "lease": lease_data, "applications": [_as_application(r) for r in app_rows],
            "pendingApplications": application_count,
            "outstanding": round(sum(max(0, r["amount"] - r["paid"]) for r in bills), 2),
            "bills": [dict(r) for r in bills], "payments": [dict(r) for r in payments],
        }
        conn.close()
        return jsonify({"ok": True, "data": data})

    counts = {
        "totalStalls": conn.execute("SELECT COUNT(*) FROM stalls").fetchone()[0],
        "availableStalls": conn.execute("SELECT COUNT(*) FROM stalls WHERE status='Available'").fetchone()[0],
        "occupiedStalls": conn.execute("SELECT COUNT(*) FROM stalls WHERE status='Occupied'").fetchone()[0],
        "vendors": conn.execute("SELECT COUNT(*) FROM vendors WHERE status='Active'").fetchone()[0],
        "pendingApplications": conn.execute("SELECT COUNT(*) FROM stall_applications WHERE status IN ('Pending','In Review')").fetchone()[0],
        "expiringLeases": conn.execute("SELECT COUNT(*) FROM lease_contracts WHERE status='Active' AND end_date BETWEEN ? AND date(?,'+30 day')", (today_str(), today_str())).fetchone()[0],
        "expiredLeases": conn.execute("SELECT COUNT(*) FROM lease_contracts WHERE status='Active' AND end_date<?", (today_str(),)).fetchone()[0],
        "overdueBalance": conn.execute("SELECT COALESCE(SUM(bb.balance),0) FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id WHERE bb.status='Overdue'").fetchone()[0],
        "collectionsToday": conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Confirmed' AND date=?", (today_str(),)).fetchone()[0],
    }
    if user["role"] == CASHIER:
        counts["pendingPayments"] = conn.execute("SELECT COUNT(*) FROM payments WHERE status='Pending'").fetchone()[0]
    conn.close()
    return jsonify({"ok": True, "data": counts})


@core_bp.get("/stalls")
@_roles(*ALL_STAFF, VENDOR)
def list_stalls():
    user = request.market_user
    conn = get_db()
    _expire_due_leases(conn)
    query = _STALL_SELECT
    archived = request.args.get("archived") == "1" and user["role"] == ADMIN
    query += " WHERE s.is_archived=1" if archived else " WHERE s.is_archived=0"
    params = ()
    section = (request.args.get("section") or "").strip()
    status = (request.args.get("status") or "").strip()
    if section:
        query += " AND sec.name=?"
        params += (section,)
    if status:
        query += " AND s.status=?"
        params += (status,)
    rows = conn.execute(query + " ORDER BY sec.name,s.number", params).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [_as_stall(row) for row in rows]})


@core_bp.delete("/stalls/<stall_id>")
@_roles(ADMIN, LEASING)
def archive_stall(stall_id):
    user = request.market_user
    conn = get_db()
    _expire_due_leases(conn)
    stall = conn.execute(_STALL_SELECT + " WHERE s.id=? AND s.is_archived=0", (stall_id,)).fetchone()
    if not stall:
        conn.close(); return _json_error("Stall not found.", 404)
    if stall["status"] in {"Occupied", "Reserved", "For Application"} or _active_lease(conn, stall_id):
        conn.close(); return _json_error("A stall with an active lease or application cannot be removed.", 409)
    conn.execute("UPDATE stalls SET is_archived=1,updated_at=? WHERE id=?", (now_str(), stall_id))
    _record_stall_change(conn, stall_id, stall["status"], "Archived", stall["vendor_id"], user["id"], "Stall removed from active inventory")
    _audit(conn, user, "archive_stall", "Stall", stall_id, "Archived stall " + stall["number"])
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.put("/stalls/<stall_id>/archive")
@_roles(ADMIN)
def restore_stall(stall_id):
    user = request.market_user
    conn = get_db()
    stall = conn.execute("SELECT * FROM stalls WHERE id=? AND is_archived=1", (stall_id,)).fetchone()
    if not stall:
        conn.close(); return _json_error("Archived stall not found.", 404)
    conn.execute("UPDATE stalls SET is_archived=0,status='Available',updated_at=? WHERE id=?", (now_str(), stall_id))
    _record_stall_change(conn, stall_id, "Archived", "Available", None, user["id"], "Stall restored to inventory")
    _audit(conn, user, "restore_stall", "Stall", stall_id, "Restored stall " + stall["number"])
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.get("/business-categories")
@_roles(*ALL_STAFF, VENDOR)
def business_categories():
    conn = get_db()
    if request.market_user["role"] == ADMIN and request.args.get("all") == "1":
        rows = conn.execute("SELECT id,name,is_active,sort_order FROM business_categories ORDER BY sort_order,name").fetchall()
    else:
        rows = conn.execute("SELECT id,name FROM business_categories WHERE is_active=1 ORDER BY sort_order,name").fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


@core_bp.post("/business-categories")
@_roles(ADMIN)
def create_business_category():
    name = (_data().get("name") or "").strip()
    if not name or len(name) > 80:
        return _json_error("Enter a business type between 1 and 80 characters.")
    conn = get_db()
    if conn.execute("SELECT 1 FROM business_categories WHERE LOWER(name)=LOWER(?)", (name,)).fetchone():
        conn.close(); return _json_error("That business type already exists.", 409)
    category_id = next_id(conn, "business_categories", "CAT")
    conn.execute("INSERT INTO business_categories(id,name,is_active,sort_order) VALUES(?,?,1,COALESCE((SELECT MAX(sort_order)+1 FROM business_categories),0))", (category_id, name))
    _audit(conn, request.market_user, "create_business_category", "Business category", category_id, name)
    conn.commit(); conn.close()
    return jsonify({"ok": True, "data": {"id": category_id, "name": name, "is_active": 1}}), 201


@core_bp.put("/business-categories/<category_id>")
@_roles(ADMIN)
def update_business_category(category_id):
    data = _data()
    name = (data.get("name") or "").strip()
    active = data.get("isActive")
    if not name or len(name) > 80 or active not in (True, False, 0, 1):
        return _json_error("Enter a business type and choose Active or Archived.")
    conn = get_db()
    row = conn.execute("SELECT id FROM business_categories WHERE id=?", (category_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("Business type not found.", 404)
    if conn.execute("SELECT 1 FROM business_categories WHERE LOWER(name)=LOWER(?) AND id<>?", (name, category_id)).fetchone():
        conn.close(); return _json_error("That business type already exists.", 409)
    conn.execute("UPDATE business_categories SET name=?,is_active=? WHERE id=?", (name, int(bool(active)), category_id))
    _audit(conn, request.market_user, "update_business_category", "Business category", category_id, name + (" (active)" if active else " (archived)"))
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.post("/stalls")
@_roles(ADMIN, LEASING)
def create_stall():
    user, data = request.market_user, _data()
    section = (data.get("section") or "").strip()
    category = (data.get("category") or "General").strip()
    if section not in {"West Block", "Central Block", "East Block"}:
        return _json_error("Choose a supported market section.")
    conn = get_db()
    sec_row = conn.execute("SELECT id,code FROM sections WHERE name=?", (section,)).fetchone()
    if not sec_row:
        conn.close(); return _json_error("Choose a supported market section.")
    cat_row = conn.execute(
        "SELECT id FROM business_categories WHERE is_active=1 AND LOWER(name)=LOWER(?)",
        (category,),
    ).fetchone()
    if not cat_row:
        conn.close(); return _json_error("Choose an active stall category.")
    try:
        length, width = float(data.get("length", 3)), float(data.get("width", 3))
        rate = float(data.get("rate", 0))
        if min(length, width, rate) <= 0:
            raise ValueError
    except (TypeError, ValueError):
        conn.close()
        return _json_error("Dimensions and rental rate must be positive numbers.")
    prefix = sec_row["code"]
    suffix = 1
    while conn.execute("SELECT 1 FROM stalls WHERE number=?", (f"{prefix}-ADD-{suffix:03d}",)).fetchone():
        suffix += 1
    number = f"{prefix}-ADD-{suffix:03d}"
    if data.get("mapX") not in (None, "") or data.get("mapY") not in (None, ""):
        try:
            map_x, map_y = float(data.get("mapX")), float(data.get("mapY"))
            if not (0 < map_x < 1252 and 0 < map_y < 594):
                raise ValueError
        except (TypeError, ValueError):
            conn.close(); return _json_error("Map position must be inside the supplied market site plan.")
        if (round(map_x), round(map_y)) in _occupied_plan_slots(conn):
            conn.close(); return _json_error("Another stall already uses that map position.", 409)
    else:
        section_index = {"West Block":0,"Central Block":1,"East Block":2}[section]
        _name, block_x, block_y, _prefix = PLAN_BLOCKS[section_index]
        occupied = _occupied_plan_slots(conn)
        point = next(((x,y) for y in block_y for x in block_x if (x,y) not in occupied), None)
        if not point:
            conn.close(); return _json_error("The site plan has no unassigned stall dot positions.", 409)
        map_x, map_y = point
    stall_id = next_id(conn, "stalls", "STL")
    try:
        conn.execute(
            "INSERT INTO stalls(id,number,section_id,category_id,length,width,rate,status,map_x,map_y,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,'Available',?,?,?,?)",
            (stall_id, number, sec_row["id"], cat_row["id"], length, width, rate,
             map_x, map_y, now_str(), now_str()),
        )
    except Exception as exc:
        conn.rollback(); conn.close()
        return _json_error("Could not add this stall. Check that the stall number is unique.", 409)
    _record_stall_change(conn, stall_id, None, "Available", None, user["id"], "Stall created")
    _audit(conn, user, "create_stall", "Stall", stall_id, "Added stall " + number)
    conn.commit()
    stall = conn.execute(_STALL_SELECT + " WHERE s.id=?", (stall_id,)).fetchone()
    conn.close()
    return jsonify({"ok": True, "data": _as_stall(stall)}), 201


@core_bp.put("/stalls/<stall_id>")
@_roles(ADMIN, LEASING)
def update_stall(stall_id):
    user, data = request.market_user, _data()
    conn = get_db()
    _expire_due_leases(conn)
    row = conn.execute(_STALL_SELECT + " WHERE s.id=?", (stall_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("Stall not found.", 404)
    old = dict(row)
    requested_status = (data.get("status", old["status"]) or "").strip()
    if requested_status not in {"Available", "Occupied", "Reserved", "Maintenance"}:
        conn.close(); return _json_error("Choose a supported stall status.")
    active_lease = _active_lease(conn, stall_id)
    if active_lease and active_lease["end_date"] >= today_str():
        conn.close(); return _json_error("This stall is leased through its agreement end date and cannot be edited yet.", 409)
    if old["status"] == "Occupied" and requested_status != "Occupied":
        conn.close(); return _json_error("End the active lease before changing an occupied stall.", 409)
    if requested_status == "Occupied" and old["status"] != "Occupied":
        conn.close(); return _json_error("Assign occupied status by approving a vendor application.", 409)
    if requested_status == "Available" and _active_lease(conn, stall_id):
        conn.close(); return _json_error("An active lease is assigned to this stall.", 409)
    number = (data.get("number", old["number"]) or "").strip()
    if number != old["number"]:
        conn.close(); return _json_error("Stall numbers are permanent and cannot be changed.", 409)
    section = (data.get("section", old["section"]) or "").strip()
    category = (data.get("category", old["category"]) or "").strip()
    sec_row = conn.execute("SELECT id FROM sections WHERE name=?", (section,)).fetchone()
    cat_row = conn.execute(
        "SELECT id FROM business_categories WHERE is_active=1 AND LOWER(name)=LOWER(?)",
        (category,),
    ).fetchone()
    if not cat_row:
        conn.close(); return _json_error("Choose an active stall category.")
    try:
        length = float(data.get("length", old["length"]))
        width = float(data.get("width", old["width"]))
        rate = float(data.get("rate", old["rate"]))
        if not sec_row or min(length, width, rate) <= 0:
            raise ValueError
    except (TypeError, ValueError):
        conn.close(); return _json_error("Enter a stall number, section, positive dimensions, and rental rate.")
    try:
        conn.execute(
            "UPDATE stalls SET section_id=?,category_id=?,length=?,width=?,rate=?,status=?,map_x=?,map_y=?,updated_at=? WHERE id=?",
            (sec_row["id"], cat_row["id"], length, width, rate, requested_status, data.get("mapX", old["map_x"]), data.get("mapY", old["map_y"]), now_str(), stall_id),
        )
    except Exception:
        conn.rollback(); conn.close(); return _json_error("The stall number is already in use.", 409)
    _record_stall_change(conn, stall_id, old["status"], requested_status, old["vendor_id"], user["id"], "Stall status updated")
    _audit(conn, user, "update_stall", "Stall", stall_id, "Updated stall details")
    conn.commit()
    result = conn.execute(_STALL_SELECT + " WHERE s.id=?", (stall_id,)).fetchone()
    conn.close()
    return jsonify({"ok": True, "data": _as_stall(result)})


@core_bp.get("/stalls/<stall_id>/history")
@_roles(ADMIN, LEASING)
def stall_history(stall_id):
    conn = get_db()
    rows = conn.execute(
        "SELECT h.*,u.name AS changed_by_name,vu.name AS vendor_name FROM stall_status_history h "
        "LEFT JOIN users u ON u.id=h.changed_by LEFT JOIN vendors v ON v.id=h.vendor_id LEFT JOIN users vu ON vu.id=v.user_id "
        "WHERE h.stall_id=? ORDER BY h.changed_at DESC", (stall_id,)
    ).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


@core_bp.get("/vendors")
@_roles(ADMIN, LEASING)
def list_vendors():
    conn = get_db()
    rows = conn.execute(_VENDOR_SELECT + " ORDER BY u.name").fetchall()
    result = []
    for row in rows:
        vendor = _as_vendor(row); vendor["stallNumber"] = row["stall_number"]
        result.append(vendor)
    conn.close()
    return jsonify({"ok": True, "data": result})


def _vendor_search_summary(row):
    return {
        "id": row["id"],
        "userId": row["user_id"],
        "name": row["name"],
        "username": row["username"],
        "contact": row["contact"],
        "email": row["email"],
        "address": row["address"],
        "accountStatus": row["account_status"],
        "accountArchived": bool(row["account_archived"]),
        "accountCreatedAt": row["account_created_at"],
        "vendorStatus": row["vendor_status"],
        "idStatus": row["id_status"],
        "shopType": row["shop_type"],
        "vendorCreatedAt": row["vendor_created_at"],
        "vendorUpdatedAt": row["vendor_updated_at"],
        "stallNumber": row["stall_number"],
        "section": row["section"],
    }


_VENDOR_SEARCH_SELECT = (
    "SELECT v.id,v.user_id,u.name,u.username,u.email,u.contact,u.address,"
    "u.status AS account_status,u.is_archived AS account_archived,u.created_at AS account_created_at,"
    "v.status AS vendor_status,v.id_status,v.shop_type,v.created_at AS vendor_created_at,"
    "v.updated_at AS vendor_updated_at,s.number AS stall_number,sec.name AS section "
    "FROM vendors v JOIN users u ON u.id=v.user_id "
    "LEFT JOIN lease_contracts lc ON lc.id=("
    "SELECT l.id FROM lease_contracts l WHERE l.vendor_id=v.id AND l.status='Active' "
    "ORDER BY l.start_date DESC,l.created_at DESC LIMIT 1) "
    "LEFT JOIN stalls s ON s.id=lc.stall_id "
    "LEFT JOIN sections sec ON sec.id=s.section_id "
)


@core_bp.get("/vendor-search")
@_roles(ADMIN, LEASING, CASHIER)
def search_vendors():
    query = (request.args.get("q") or "").strip()
    if query and len(query) < 2:
        return _json_error("Enter at least 2 characters to search for a vendor.")
    if len(query) > 100:
        return _json_error("Search text must be 100 characters or fewer.")
    where = ""
    parameters = ()
    if query:
        pattern = "%" + query.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where = (
            "WHERE lower(COALESCE(u.name,'')) LIKE ? ESCAPE '\\' "
            "OR lower(COALESCE(u.username,'')) LIKE ? ESCAPE '\\' "
            "OR lower(COALESCE(u.email,'')) LIKE ? ESCAPE '\\' "
            "OR lower(COALESCE(u.contact,'')) LIKE ? ESCAPE '\\' "
            "OR lower(v.id) LIKE ? ESCAPE '\\' "
            "OR lower(COALESCE(v.shop_type,'')) LIKE ? ESCAPE '\\' "
            "OR lower(COALESCE(s.number,'')) LIKE ? ESCAPE '\\' "
            "OR EXISTS (SELECT 1 FROM stall_applications a WHERE a.vendor_id=v.id "
            "AND lower(a.business_name) LIKE ? ESCAPE '\\') "
        )
        parameters = (pattern,) * 8
    conn = get_db()
    rows = conn.execute(
        _VENDOR_SEARCH_SELECT
        + where
        + "ORDER BY lower(u.name),v.id",
        parameters,
    ).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [_vendor_search_summary(row) for row in rows]})


@core_bp.get("/vendor-search/<vendor_id>")
@_roles(ADMIN, LEASING, CASHIER)
def vendor_search_details(vendor_id):
    conn = get_db()
    profile_row = conn.execute(
        _VENDOR_SEARCH_SELECT + "WHERE v.id=?",
        (vendor_id,),
    ).fetchone()
    if not profile_row:
        conn.close()
        return _json_error("Vendor not found.", 404)

    profile = _vendor_search_summary(profile_row)
    applications = [
        _as_application(row)
        for row in _application_query(conn, "WHERE a.vendor_id=?", (vendor_id,))
    ]
    leases = [
        dict(row)
        for row in conn.execute(
            "SELECT l.id,l.stall_id,s.number AS stall_number,sec.name AS section,"
            "l.start_date,l.end_date,l.monthly_rate,l.rental_terms,l.status,"
            "l.original_end_date,l.ended_at,ended.name AS ended_by_name,l.end_reason,"
            "creator.name AS created_by_name,l.notes,l.created_at,l.updated_at "
            "FROM lease_contracts l JOIN stalls s ON s.id=l.stall_id "
            "JOIN sections sec ON sec.id=s.section_id "
            "LEFT JOIN users ended ON ended.id=l.ended_by "
            "LEFT JOIN users creator ON creator.id=l.created_by "
            "WHERE l.vendor_id=? ORDER BY l.start_date DESC,l.created_at DESC",
            (vendor_id,),
        ).fetchall()
    ]
    renewals = [
        dict(row)
        for row in conn.execute(
            "SELECT r.id,r.lease_id,s.number AS stall_number,r.start_date,r.end_date,"
            "r.monthly_rate,r.status,r.requested_at,r.reviewed_at,reviewer.name AS reviewer_name,r.note "
            "FROM lease_renewal_requests r JOIN lease_contracts l ON l.id=r.lease_id "
            "LEFT JOIN stalls s ON s.id=l.stall_id "
            "LEFT JOIN users reviewer ON reviewer.id=r.reviewed_by "
            "WHERE l.vendor_id=? ORDER BY r.requested_at DESC",
            (vendor_id,),
        ).fetchall()
    ]
    bills = [
        dict(row)
        for row in conn.execute(
            _BILL_SELECT + " WHERE b.vendor_id=? ORDER BY b.created_at DESC,b.id",
            (vendor_id,),
        ).fetchall()
    ]
    payments = [
        dict(row)
        for row in conn.execute(
            "SELECT p.id,p.bill_id,p.lease_id,p.amount,p.method,p.ref,p.date,p.time,p.status,"
            "p.advance_period,p.cash_tendered,p.created_at,"
            "COALESCE(bs.number,ls.number,'') AS stall_number,"
            "COALESCE(b.type,CASE WHEN p.bill_id IS NULL AND p.lease_id IS NOT NULL "
            "THEN 'Advance Rent' ELSE 'Payment' END) AS bill_type,"
            "COALESCE(NULLIF(p.advance_period,''),b.period,'') AS period,"
            "cu.name AS collector_name,rd.receipt_no,rd.voided AS receipt_voided "
            "FROM payments p LEFT JOIN bills b ON b.id=p.bill_id "
            "LEFT JOIN stalls bs ON bs.id=b.stall_id "
            "LEFT JOIN lease_contracts l ON l.id=p.lease_id "
            "LEFT JOIN stalls ls ON ls.id=l.stall_id "
            "LEFT JOIN collectors c ON c.id=p.collector_id "
            "LEFT JOIN users cu ON cu.id=c.user_id "
            "LEFT JOIN receipt_details rd ON rd.payment_id=p.id "
            "WHERE p.vendor_id=? ORDER BY p.created_at DESC,p.id",
            (vendor_id,),
        ).fetchall()
    ]
    credits = [
        dict(row)
        for row in conn.execute(
            "SELECT b.credit_id,b.payment_id,b.lease_id,s.number AS stall_number,"
            "b.through_period,b.amount,b.used,b.remaining,b.created_at "
            "FROM advance_credit_balances b "
            "JOIN lease_contracts l ON l.id=b.lease_id "
            "LEFT JOIN stalls s ON s.id=l.stall_id "
            "WHERE b.vendor_id=? ORDER BY b.created_at DESC",
            (vendor_id,),
        ).fetchall()
    ]
    assignments = [
        dict(row)
        for row in conn.execute(
            "SELECT h.id,h.stall_id,s.number AS stall_number,h.old_status,h.new_status,"
            "h.note,h.changed_at,u.name AS changed_by_name "
            "FROM stall_status_history h JOIN stalls s ON s.id=h.stall_id "
            "LEFT JOIN users u ON u.id=h.changed_by "
            "WHERE h.vendor_id=? ORDER BY h.changed_at DESC",
            (vendor_id,),
        ).fetchall()
    ]
    reports = [
        dict(row)
        for row in conn.execute(
            "SELECT r.id,r.stall_id,s.number AS stall_number,r.target_role,r.title,r.category,"
            "r.description,r.status,r.staff_note,r.submitted_at,r.updated_at "
            "FROM vendor_reports r LEFT JOIN stalls s ON s.id=r.stall_id "
            "WHERE r.vendor_id=? ORDER BY r.submitted_at DESC",
            (vendor_id,),
        ).fetchall()
    ]
    id_submissions = [
        dict(row)
        for row in conn.execute(
            "SELECT d.id,d.status,d.remarks,d.submitted_at,d.reviewed_at,"
            "reviewer.name AS reviewer_name,d.front_file IS NOT NULL AS has_front,"
            "d.back_file IS NOT NULL AS has_back "
            "FROM vendor_id_submissions d LEFT JOIN users reviewer ON reviewer.id=d.reviewed_by "
            "WHERE d.vendor_id=? ORDER BY d.submitted_at DESC",
            (vendor_id,),
        ).fetchall()
    ]
    violations = [
        dict(row)
        for row in conn.execute(
            "SELECT v.id,vt.name AS violation_type,v.stall_id,s.number AS stall_number,"
            "v.description,v.fine,v.status,v.date,v.resolve_note,recorder.name AS recorded_by_name "
            "FROM violations v JOIN violation_types vt ON vt.id=v.violation_type_id "
            "LEFT JOIN stalls s ON s.id=v.stall_id "
            "LEFT JOIN users recorder ON recorder.id=v.recorded_by "
            "WHERE v.vendor_id=? ORDER BY v.date DESC,v.created_at DESC",
            (vendor_id,),
        ).fetchall()
    ]
    notices = [
        dict(row)
        for row in conn.execute(
            "SELECT n.id,n.report_id,n.description,n.created_at,issuer.name AS issued_by_name,"
            "r.title AS report_title,r.category AS report_category,s.number AS stall_number "
            "FROM market_issue_notices n "
            "LEFT JOIN users issuer ON issuer.id=n.issued_by "
            "LEFT JOIN market_issue_reports r ON r.id=n.report_id "
            "LEFT JOIN stalls s ON s.id=r.stall_id "
            "WHERE n.target_user_id=? ORDER BY n.created_at DESC",
            (profile["userId"],),
        ).fetchall()
    ]
    notifications = [
        dict(row)
        for row in conn.execute(
            "SELECT id,type,message,is_read,is_archived,created_at "
            "FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 100",
            (profile["userId"],),
        ).fetchall()
    ]
    activity = [
        dict(row)
        for row in conn.execute(
            "SELECT action,entity,entity_id,detail,timestamp FROM audit_logs "
            "WHERE user_id=? ORDER BY timestamp DESC LIMIT 100",
            (profile["userId"],),
        ).fetchall()
    ]
    conn.close()
    return jsonify(
        {
            "ok": True,
            "data": {
                "profile": profile,
                "applications": applications,
                "leases": leases,
                "renewals": renewals,
                "bills": bills,
                "payments": payments,
                "advanceCredits": credits,
                "assignments": assignments,
                "reports": reports,
                "idSubmissions": id_submissions,
                "violations": violations,
                "notices": notices,
                "notifications": notifications,
                "activity": activity,
            },
        }
    )


@core_bp.put("/vendors/<vendor_id>")
@_roles(ADMIN, LEASING)
def update_vendor(vendor_id):
    user, data = request.market_user, _data()
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute(_VENDOR_SELECT + " WHERE v.id=?", (vendor_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("Vendor not found.", 404)
    shop_type = (data.get("shopType", row["shop_type"]) or "").strip()
    contact = (data.get("contact", row["contact"]) or "").strip()
    email = (data.get("email", row["email"]) or "").strip() or None
    address = (data.get("address", row["address"]) or "").strip()
    status = (data.get("status") or "").strip()
    old_status = row["status"]
    if status and status not in {"Active", "Inactive", "Suspended", "Pending"}:
        conn.close(); return _json_error("Choose Active, Inactive, Suspended, or Pending.")
    if status and status != old_status and user["role"] != ADMIN:
        conn.close(); return _json_error("Only an administrator can change vendor status.", 403)
    if row["user_id"] and email_in_use(conn, email, exclude_user_id=row["user_id"]):
        conn.rollback()
        conn.close()
        return _json_error("That email address is already in use.", 409)
    if status in {"Inactive", "Suspended"} and row["user_id"]:
        conn.execute("UPDATE users SET status=? WHERE id=?", (status, row["user_id"]))
    elif status in {"Active", "Pending"} and row["user_id"] and old_status in {"Inactive", "Suspended"}:
        conn.execute("UPDATE users SET status='Active' WHERE id=?", (row["user_id"],))
    new_status = status or row["status"]
    conn.execute(
        "UPDATE vendors SET shop_type=?,status=?,updated_by=?,updated_at=? WHERE id=?",
        (shop_type, new_status, user["id"], now_str(), vendor_id),
    )
    if row["user_id"]:
        conn.execute("UPDATE users SET contact=?,email=?,address=? WHERE id=?", (contact, email, address, row["user_id"]))
    _audit(conn, user, "update_vendor", "Vendor", vendor_id, "Updated vendor profile")
    conn.commit()
    result = conn.execute(_VENDOR_SELECT + " WHERE v.id=?", (vendor_id,)).fetchone()
    conn.close()
    vendor = _as_vendor(result); vendor["stallNumber"] = result["stall_number"]
    return jsonify({"ok": True, "data": vendor})


@core_bp.get("/vendors/<vendor_id>/history")
@_roles(ADMIN, LEASING)
def vendor_history(vendor_id):
    conn = get_db()
    if not conn.execute("SELECT 1 FROM vendors WHERE id=?", (vendor_id,)).fetchone():
        conn.close(); return _json_error("Vendor not found.", 404)
    leases = [dict(row) for row in conn.execute(
        "SELECT l.id,l.stall_id,s.number AS stall_number,sec.name AS section,l.start_date,l.end_date,l.monthly_rate,l.rental_terms,l.status,l.notes "
        "FROM lease_contracts l JOIN stalls s ON s.id=l.stall_id JOIN sections sec ON sec.id=s.section_id WHERE l.vendor_id=? ORDER BY l.start_date DESC", (vendor_id,)
    ).fetchall()]
    assignments = [dict(row) for row in conn.execute(
        "SELECT h.*,s.number AS stall_number,u.name AS changed_by_name FROM stall_status_history h "
        "JOIN stalls s ON s.id=h.stall_id LEFT JOIN users u ON u.id=h.changed_by WHERE h.vendor_id=? ORDER BY h.changed_at DESC", (vendor_id,)
    ).fetchall()]
    conn.close()
    return jsonify({"ok": True, "data": {"leases": leases, "assignments": assignments}})


@core_bp.get("/vendor-report-targets")
@_roles(ADMIN, LEASING, CASHIER, VENDOR)
def vendor_report_targets():
    conn=get_db(); user=request.market_user
    people=[dict(r) for r in conn.execute("SELECT id,name,role FROM users WHERE status='Active' AND role IN ('staff','collector') ORDER BY name").fetchall()]
    vendors=[dict(r) for r in conn.execute(
        "SELECT v.id,v.user_id,u.name,lc.stall_id,s.number AS stall_number,"
        "EXISTS(SELECT 1 FROM lease_contracts l WHERE l.vendor_id=v.id AND l.status='Active' AND l.end_date>=?) AS has_active_lease "
        "FROM vendors v JOIN users u ON u.id=v.user_id "
        "LEFT JOIN lease_contracts lc ON lc.vendor_id=v.id AND lc.status='Active' "
        "LEFT JOIN stalls s ON s.id=lc.stall_id WHERE v.status='Active' ORDER BY u.name",
        (today_str(),),
    ).fetchall()]
    stalls=[dict(r) for r in conn.execute(
        "SELECT s.id,s.number,sec.name AS section,"
        "(SELECT lc.vendor_id FROM lease_contracts lc "
        " WHERE lc.stall_id=s.id AND lc.status='Active' AND lc.end_date>=? "
        " ORDER BY lc.end_date DESC LIMIT 1) AS vendor_id "
        "FROM stalls s JOIN sections sec ON sec.id=s.section_id "
        "WHERE s.is_archived=0 AND s.status!='Inactive' ORDER BY sec.name,s.number",
        (today_str(),),
    ).fetchall()]
    own_vendor=_vendor_for_user(conn,user) if user['role']==VENDOR else None
    own_lease=conn.execute("SELECT stall_id FROM lease_contracts WHERE vendor_id=? AND status='Active' AND end_date>=? ORDER BY end_date DESC LIMIT 1",(own_vendor['id'],today_str())).fetchone() if own_vendor else None
    own_stall=own_lease['stall_id'] if own_lease else None
    conn.close()
    return jsonify({'ok':True,'data':{'people':people,'vendors':vendors,'stalls':stalls,'ownStallId':own_stall}})


@core_bp.get("/vendor-reports")
@_roles(ADMIN, LEASING, CASHIER, VENDOR)
def list_vendor_reports():
    conn=get_db(); user=request.market_user
    legacy_query=("SELECT r.*,vu.name AS vendor_name,vu.name AS reporter_name,v.user_id AS reporter_user_id,'Vendor' AS reporter_role,NULL AS target_user_id,NULL AS target_vendor_id,NULL AS target_name,"
                  "s.number AS stall_number,0 AS is_anonymous FROM vendor_reports r JOIN vendors v ON v.id=r.vendor_id JOIN users vu ON vu.id=v.user_id LEFT JOIN stalls s ON s.id=r.stall_id")
    legacy_params=()
    if user['role']==VENDOR:
        vendor=_vendor_for_user(conn,user); legacy_query+=" WHERE r.vendor_id=?"; legacy_params=(vendor['id'] if vendor else '',)
    legacy=[dict(r) for r in conn.execute(legacy_query+" ORDER BY r.submitted_at DESC",legacy_params).fetchall()]
    query=("SELECT r.*,CASE WHEN r.is_anonymous=1 THEN 'Anonymous' ELSE reporter.name END AS reporter_name,reporter.role AS reporter_role,"
           "target.name AS target_name,tvu.name AS target_vendor_name,s.number AS stall_number,"
           "COALESCE(tvu.name,target.name) AS vendor_name FROM market_issue_reports r "
           "JOIN users reporter ON reporter.id=r.reporter_user_id LEFT JOIN users target ON target.id=r.target_user_id "
           "LEFT JOIN vendors tv ON tv.id=r.target_vendor_id LEFT JOIN users tvu ON tvu.id=tv.user_id LEFT JOIN stalls s ON s.id=r.stall_id")
    params=()
    if user['role'] in {VENDOR,CASHIER,LEASING}:
        query+=" WHERE r.reporter_user_id=?"; params=(user['id'],)
    current=[dict(r) for r in conn.execute(query+" ORDER BY r.submitted_at DESC",params).fetchall()]
    conn.close()
    return jsonify({"ok":True,"data":sorted(legacy+current,key=lambda r:r.get('submitted_at') or '',reverse=True)})


@core_bp.post("/vendor-reports")
@_roles(VENDOR, CASHIER, LEASING)
def submit_vendor_report():
    user, data = request.market_user, request.form
    conn=get_db(); vendor=_vendor_for_user(conn,user) if user['role']==VENDOR else None
    target=(data.get('targetRole') or 'Stall').strip(); category=(data.get('category') or 'Other').strip()
    target_user_id=(data.get('targetUserId') or '').strip() or None
    target_vendor_id=(data.get('targetVendorId') or '').strip() or None
    stall_id=(data.get('stallId') or '').strip() or None
    description=(data.get('description') or '').strip(); anonymous=1 if data.get('anonymous') in {'1','true','on'} else 0
    if user['role']==VENDOR and not vendor:
        conn.close(); return _json_error('Vendor profile not found.',404)
    allowed_categories = {'Stall': {'Repair','Cleanliness','Safety','Other'}, 'Collector': {'Conduct','Other'}, 'Leasing Officer': {'Conduct','Other'}, 'Vendor': {'Repair','Cleanliness','Safety','Conduct','Other'}, 'Other': {'Other'}}
    if target not in allowed_categories or category not in allowed_categories.get(target, set()) or len(description)<10:
        conn.close(); return _json_error('Choose who or what the report concerns and enter details (at least 10 characters).')
    if target in {'Collector','Leasing Officer'}:
        expected_role=CASHIER if target=='Collector' else LEASING
        person=conn.execute('SELECT id,name FROM users WHERE id=? AND role=? AND status=\'Active\'',(target_user_id,expected_role)).fetchone()
        if not person: conn.close(); return _json_error('Choose an active person for this report.')
        if target_user_id == user['id']: conn.close(); return _json_error('You cannot report yourself.')
    elif target=='Vendor':
        person=conn.execute("SELECT v.id,u.name,v.user_id FROM vendors v JOIN users u ON u.id=v.user_id WHERE v.id=?",(target_vendor_id,)).fetchone()
        if not person: conn.close(); return _json_error('Choose the vendor this report concerns.')
        if person['user_id'] == user['id']: conn.close(); return _json_error('You cannot report yourself.')
        if stall_id and not conn.execute("SELECT 1 FROM lease_contracts WHERE stall_id=? AND vendor_id=? AND status='Active'",(stall_id,target_vendor_id)).fetchone():
            conn.close(); return _json_error('Choose a stall assigned to the selected vendor.')
    elif target=='Stall':
        if vendor and not stall_id:
            stall_id=vendor['stall_id']
        if not stall_id or not conn.execute("SELECT 1 FROM stalls WHERE id=? AND is_archived=0",(stall_id,)).fetchone():
            conn.close(); return _json_error('Choose the stall the issue concerns.')
        if vendor and not conn.execute("SELECT 1 FROM lease_contracts WHERE vendor_id=? AND stall_id=? AND status='Active' AND end_date>=?",(vendor['id'],stall_id,today_str())).fetchone():
            conn.close(); return _json_error('An active stall lease is required to report a stall issue.',409)
    else:
        stall_id=None
    target_name=(person['name'] if target in {'Collector','Leasing Officer','Vendor'} else None)
    title=f"{target} · {target_name or category}"
    photo = request.files.get("photo"); photo_path = None
    if photo and photo.filename:
        extension = os.path.splitext(secure_filename(photo.filename))[1].lower()
        if extension not in {".png", ".jpg", ".jpeg", ".webp"} or not (photo.mimetype or "").startswith("image/"):
            conn.close(); return _json_error("Issue photos must be PNG, JPG, or WEBP images.")
        photo_path = secrets.token_hex(12) + extension
        os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True); photo.save(os.path.join(current_app.config["UPLOAD_FOLDER"], photo_path))
    report_id=next_id(conn,'market_issue_reports','IR')
    conn.execute("INSERT INTO market_issue_reports(id,reporter_user_id,reporter_vendor_id,is_anonymous,target_role,target_user_id,target_vendor_id,stall_id,title,category,description,photo,submitted_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (report_id,user['id'],vendor['id'] if vendor else None,anonymous,target,target_user_id,target_vendor_id,stall_id,title,category,description,photo_path,now_str(),now_str()))
    reporter='A user' if anonymous else user['name']
    notify_role(conn,ADMIN,'vendor_report',f"{reporter} submitted a {target.lower()} report.","/portal")
    notify_role(conn,LEASING,'vendor_report',f"{reporter} submitted a {target.lower()} report.","/portal")
    _audit(conn,user,'submit_vendor_report','VendorReport',report_id,title); conn.commit(); conn.close()
    return jsonify({"ok":True,"data":{"id":report_id}}),201


@core_bp.get("/vendor-reports/<report_id>/photo")
@_roles(ADMIN, LEASING, CASHIER, VENDOR)
def vendor_report_photo(report_id):
    conn=get_db(); user=request.market_user
    row=conn.execute("SELECT reporter_user_id AS owner_id,photo FROM market_issue_reports WHERE id=?",(report_id,)).fetchone()
    if not row:
        legacy=conn.execute("SELECT vendor_id,photo FROM vendor_reports WHERE id=?",(report_id,)).fetchone()
        if legacy:
            owner=conn.execute("SELECT user_id FROM vendors WHERE id=?",(legacy['vendor_id'],)).fetchone()
            row={"owner_id":owner['user_id'] if owner else None,"photo":legacy['photo']}
    if not row or not row["photo"]:
        conn.close(); return _json_error("Report photo not found.",404)
    if user['role'] in {VENDOR,CASHIER} and row['owner_id']!=user['id']:
        conn.close(); return _json_error("Report photo not found.",404)
    path=row["photo"]; conn.close()
    return send_from_directory(current_app.config["UPLOAD_FOLDER"],path)


@core_bp.put("/vendor-reports/<report_id>")
@_roles(ADMIN, LEASING)
def update_vendor_report(report_id):
    data, user = _data(), request.market_user
    status=(data.get("status") or "").strip(); note=(data.get("staffNote") or "").strip()[:1000]
    if status not in {"Open","In Progress","Resolved"}: return _json_error("Choose a supported report status.")
    conn=get_db(); row=conn.execute("SELECT id,reporter_user_id FROM market_issue_reports WHERE id=?",(report_id,)).fetchone()
    table='market_issue_reports'
    if not row:
        row=conn.execute("SELECT r.id,v.user_id AS reporter_user_id FROM vendor_reports r JOIN vendors v ON v.id=r.vendor_id WHERE r.id=?",(report_id,)).fetchone(); table='vendor_reports'
    if not row: conn.close(); return _json_error("Report not found.",404)
    conn.execute(f"UPDATE {table} SET status=?,staff_note=?,updated_at=? WHERE id=?",(status,note,now_str(),report_id))
    if row['reporter_user_id']:
        notify_user(conn,row['reporter_user_id'],'report_update',f"Your market issue report was updated to {status}."+(" Staff note: "+note if note else ''),"/portal")
    _audit(conn,user,"update_vendor_report","VendorReport",report_id,status); conn.commit(); conn.close()
    return jsonify({"ok":True})


@core_bp.post("/vendor-reports/<report_id>/notice")
@_roles(ADMIN)
def issue_vendor_notice(report_id):
    user,data=request.market_user,_data(); description=(data.get('description') or '').strip(); target_kind=(data.get('targetKind') or '').strip(); target_id=(data.get('targetId') or '').strip(); conn=get_db()
    report=conn.execute("SELECT id FROM market_issue_reports WHERE id=?",(report_id,)).fetchone()
    legacy=None
    if not report:
        legacy=conn.execute("SELECT vendor_id FROM vendor_reports WHERE id=?",(report_id,)).fetchone()
        if legacy: target_kind,target_id='vendor',target_id or legacy['vendor_id']
    if not report and not legacy: conn.close(); return _json_error('Report not found.',404)
    if len(description)<10: conn.close(); return _json_error('Enter notice details (at least 10 characters).')
    if target_kind=='vendor':
        target=conn.execute("SELECT id,user_id FROM vendors WHERE id=?",(target_id,)).fetchone()
        lease=conn.execute("SELECT stall_id FROM lease_contracts WHERE vendor_id=? AND status='Active' AND end_date>=? ORDER BY end_date DESC LIMIT 1",(target_id,today_str())).fetchone()
        if not target or not lease: conn.close(); return _json_error('A vendor notice requires a vendor with an active assigned stall.',409)
        vt=conn.execute("SELECT id FROM violation_types WHERE LOWER(name)='market notice' LIMIT 1").fetchone()
        if not vt:
            vt_id=next_id(conn,'violation_types','VT')
            conn.execute("INSERT INTO violation_types(id,name,default_fine,severity,auto_apply) VALUES(?, 'Market notice', 0, 'Minor', 0)",(vt_id,))
        else:
            vt_id=vt['id']
        notice_id=next_id(conn,'violations','VIO')
        conn.execute("INSERT INTO violations(id,vendor_id,stall_id,violation_type_id,description,fine,status,date,recorded_by,created_at,updated_at) VALUES(?,?,?,?,?,0,'Open',?,?,?,?)",(notice_id,target_id,lease['stall_id'],vt_id,description,today_str(),user['id'],now_str(),now_str()))
        target_user_id=target['user_id']; entity='Violation'
    elif target_kind=='staff':
        target=conn.execute("SELECT id,role FROM users WHERE id=? AND role IN ('staff','collector') AND status='Active'",(target_id,)).fetchone()
        if not target: conn.close(); return _json_error('Choose an active leasing officer or collector.',409)
        notice_id=next_id(conn,'market_issue_notices','MIN')
        conn.execute("INSERT INTO market_issue_notices(id,report_id,target_user_id,description,issued_by,created_at) VALUES(?,?,?,?,?,?)",(notice_id,report['id'] if report else legacy['id'],target_id,description,user['id'],now_str()))
        target_user_id=target_id; entity='Market notice'
    else:
        conn.close(); return _json_error('Choose a vendor, leasing officer, or collector to receive the notice.')
    if target_user_id: notify_user(conn,target_user_id,'market_notice','The market office issued a formal notice. Review your notifications.','/portal')
    _audit(conn,user,'issue_market_notice',entity,notice_id,description);conn.commit();conn.close()
    return jsonify({'ok':True,'data':{'id':notice_id}}),201


@core_bp.get("/applications")
@_roles(ADMIN, LEASING, VENDOR)
def list_applications():
    conn = get_db()
    user = request.market_user
    where, params = "", ()
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        where, params = "WHERE a.vendor_id=?", (vendor["id"] if vendor else "",)
    else:
        archived = request.args.get("archived") == "1"
        where, params = "WHERE a.is_archived=?", (int(archived),)
    rows = _application_query(conn, where, params)
    conn.close()
    return jsonify({"ok": True, "data": [_as_application(row) for row in rows]})


@core_bp.post("/applications/<application_id>/archive")
@_roles(ADMIN, LEASING)
def archive_application(application_id):
    data = _data(); archived = 0 if data.get("restore") else 1
    conn = get_db()
    row = conn.execute("SELECT status,cancelled_at FROM stall_applications WHERE id=?", (application_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("Application not found.", 404)
    if not archived and not (row["cancelled_at"] or row["status"] in {"Approved", "Rejected"}):
        conn.close(); return _json_error("Only closed applications can be restored.", 409)
    conn.execute("UPDATE stall_applications SET is_archived=? WHERE id=?", (archived, application_id))
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.post("/applications/<application_id>/cancel")
@_roles(VENDOR)
def cancel_application(application_id):
    user = request.market_user; conn = get_db(); vendor = _vendor_for_user(conn, user)
    row = conn.execute("SELECT * FROM stall_applications WHERE id=?", (application_id,)).fetchone()
    if not vendor or not row or row["vendor_id"] != vendor["id"]:
        conn.close(); return _json_error("Application not found.", 404)
    if row["status"] not in {"Pending", "In Review", "Returned"} or row["cancelled_at"]:
        conn.close(); return _json_error("This application can no longer be cancelled.", 409)
    conn.execute("UPDATE stall_applications SET cancelled_at=?,is_archived=0 WHERE id=?", (now_str(), application_id))
    stall_id = row["preferred_stall_id"]
    held = conn.execute("SELECT 1 FROM stall_applications WHERE preferred_stall_id=? AND id<>? AND status IN ('Pending','In Review','Returned') AND cancelled_at IS NULL", (stall_id, application_id)).fetchone()
    if stall_id and not held:
        stall = conn.execute("SELECT status FROM stalls WHERE id=?", (stall_id,)).fetchone()
        if stall and stall["status"] == "For Application":
            conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (now_str(), stall_id))
            _record_stall_change(conn, stall_id, "For Application", "Available", None, user["id"], "Vendor cancelled application")
    _audit(conn, user, "cancel_application", "Application", application_id, "Cancelled by applicant")
    conn.commit(); conn.close(); return jsonify({"ok": True})


@core_bp.post("/applications")
@_roles(VENDOR)
def submit_application():
    user = request.market_user
    conn = get_db()
    _expire_due_leases(conn)
    conn.execute("BEGIN IMMEDIATE")
    vendor = _vendor_for_user(conn, user)
    if not vendor:
        conn.close(); return _json_error("Your vendor profile is not ready. Contact the market administrator.", 409)
    business_name = (request.form.get("businessName") or vendor["name"] or "").strip()
    shop_type = (request.form.get("shopType") or "").strip()
    contact = (request.form.get("contact") or "").strip()
    email = (request.form.get("email") or "").strip() or None
    address = (request.form.get("address") or "").strip()
    requirements = (request.form.get("requirements") or "").strip()
    requested_start = (request.form.get("requestedLeaseStart") or "").strip()
    requested_end = (request.form.get("requestedLeaseEnd") or "").strip()
    stall_ids = list(dict.fromkeys(value.strip() for value in request.form.getlist("stallIds") if value.strip()))
    if not stall_ids:
        single_stall = (request.form.get("preferredStallId") or "").strip()
        stall_ids = [single_stall] if single_stall else []
    preferred_stall_id = stall_ids[0] if stall_ids else ""
    if not business_name or not shop_type or len(stall_ids) != 1 or not contact or not address:
        conn.close(); return _json_error("Choose exactly one available stall and complete the required business information.")
    if email_in_use(conn, email, exclude_user_id=user["id"]):
        conn.rollback()
        conn.close()
        return _json_error("That email address is already in use.", 409)
    active_lease = conn.execute("SELECT 1 FROM lease_contracts WHERE vendor_id=? AND status='Active' AND end_date>=? LIMIT 1", (vendor["id"], today_str())).fetchone()
    if vendor["stall_id"] or active_lease:
        conn.close(); return _json_error("Each vendor may have only one assigned stall. End the current assignment before applying again.", 409)
    try:
        start_value, end_value = date.fromisoformat(requested_start), date.fromisoformat(requested_end)
        if start_value < date.today() or end_value < _add_months(start_value):
            raise ValueError
    except ValueError:
        conn.close(); return _json_error("Choose a valid proposed lease start date and a later end date.")
    category = conn.execute("SELECT name FROM business_categories WHERE id=? AND is_active=1", (shop_type,)).fetchone()
    if not category:
        conn.close(); return _json_error("Choose a valid business type.")
    shop_type = category["name"]
    placeholders = ",".join("?" for _ in stall_ids)
    available = conn.execute("SELECT id,status FROM stalls WHERE id IN ("+placeholders+")", stall_ids).fetchall()
    if len(available) != len(stall_ids) or any(stall["status"] != "Available" for stall in available):
        conn.close(); return _json_error("One or more selected stalls are no longer available. Refresh the map and choose available stalls.", 409)
    active_count = conn.execute(
        "SELECT COUNT(*) FROM stall_applications WHERE vendor_id=? AND status IN ('Pending','In Review','Returned') AND cancelled_at IS NULL", (vendor["id"],)
    ).fetchone()[0]
    if active_count:
        conn.close(); return _json_error("You already have an application in progress. Complete or cancel it before applying for another stall.", 409)
    valid_id = request.files.get("validId")
    if not valid_id or not valid_id.filename:
        conn.close(); return _json_error("A clear photo of a valid government ID is required.")
    id_extension = os.path.splitext(secure_filename(valid_id.filename))[1].lower()
    if id_extension not in {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif"} or not (valid_id.mimetype or "").startswith("image/"):
        conn.close(); return _json_error("Government ID must be a valid image file.")
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    valid_id_path = secrets.token_hex(12) + id_extension
    valid_id.save(os.path.join(upload_dir, valid_id_path))
    document = request.files.get("document")
    document_path = None
    if document and document.filename:
        extension = os.path.splitext(secure_filename(document.filename))[1].lower()
        if extension not in {".pdf", ".png", ".jpg", ".jpeg"}:
            conn.close(); return _json_error("Upload a PDF, PNG, or JPG document.")
        stored_name = secrets.token_hex(12) + extension
        document.save(os.path.join(upload_dir, stored_name))
        document_path = stored_name
    conn.execute("UPDATE vendors SET shop_type=?,id_status='Pending',updated_at=? WHERE id=?", (shop_type, now_str(), vendor["id"]))
    conn.execute("UPDATE users SET contact=?,email=?,address=? WHERE id=?", (contact, email or None, address, user["id"]))
    app_ids=[]
    for stall_id in stall_ids:
        app_id = next_id(conn, "stall_applications", "APP")
        conn.execute(
            "INSERT INTO stall_applications(id,vendor_id,preferred_stall_id,business_name,shop_type,requirements,document_path,valid_id_path,requested_lease_start,requested_lease_end,status,submitted_at,last_activity_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,'Pending',?,?)",
            (app_id, vendor["id"], stall_id, business_name, shop_type, requirements, document_path, valid_id_path, requested_start, requested_end, now_str(), now_str()),
        )
        conn.execute("UPDATE stalls SET status='For Application',updated_at=? WHERE id=?", (now_str(), stall_id))
        _record_stall_change(conn, stall_id, "Available", "For Application", None, user["id"], "Application submitted; stall temporarily held")
        _audit(conn, user, "submit_application", "Application", app_id, "Submitted application for stall " + stall_id)
        app_ids.append(app_id)
    notify_role(conn, ADMIN, "application_submitted", f"{business_name} submitted {len(app_ids)} stall application(s).", "/portal")
    notify_role(conn, LEASING, "application_submitted", f"{business_name} submitted {len(app_ids)} stall application(s).", "/portal")
    conn.commit()
    result = [_as_application(row) for row in _application_query(conn, "WHERE a.id IN (" + ",".join("?" for _ in app_ids) + ")", app_ids)]
    conn.close()
    return jsonify({"ok": True, "data": {"applications": result}}), 201


@core_bp.put("/applications/<application_id>")
@_roles(VENDOR)
def update_returned_application(application_id):
    user = request.market_user
    conn = get_db()
    _expire_due_leases(conn)
    conn.execute("BEGIN IMMEDIATE")
    vendor = _vendor_for_user(conn, user)
    application = conn.execute("SELECT * FROM stall_applications WHERE id=?", (application_id,)).fetchone()
    if not vendor or not application or application["vendor_id"] != vendor["id"]:
        conn.close(); return _json_error("Application not found.", 404)
    if application["status"] != "Returned" or application["cancelled_at"]:
        conn.close(); return _json_error("Only applications returned for completion can be edited.", 409)
    other_application = conn.execute("SELECT 1 FROM stall_applications WHERE vendor_id=? AND id<>? AND status IN ('Pending','In Review','Returned') AND cancelled_at IS NULL LIMIT 1", (vendor["id"], application_id)).fetchone()
    active_lease = conn.execute("SELECT 1 FROM lease_contracts WHERE vendor_id=? AND status='Active' AND end_date>=? LIMIT 1", (vendor["id"], today_str())).fetchone()
    if other_application or vendor["stall_id"] or active_lease:
        conn.close(); return _json_error("Each vendor may have only one stall application or assignment at a time.", 409)
    business_name = (request.form.get("businessName") or "").strip()
    shop_type = (request.form.get("shopType") or "").strip()
    contact = (request.form.get("contact") or "").strip()
    email = (request.form.get("email") or "").strip() or None
    address = (request.form.get("address") or "").strip()
    requirements = (request.form.get("requirements") or "").strip()
    preferred_stall_id = (request.form.get("preferredStallId") or "").strip()
    requested_start = (request.form.get("requestedLeaseStart") or application["requested_lease_start"] or "").strip()
    requested_end = (request.form.get("requestedLeaseEnd") or application["requested_lease_end"] or "").strip()
    if not business_name or not shop_type or not preferred_stall_id or not contact or not address:
        conn.close(); return _json_error("Select an available stall on the map and complete the required business information.")
    if email_in_use(conn, email, exclude_user_id=user["id"]):
        conn.rollback()
        conn.close()
        return _json_error("That email address is already in use.", 409)
    try:
        start_value, end_value = date.fromisoformat(requested_start), date.fromisoformat(requested_end)
        if start_value < date.today() or end_value < _add_months(start_value):
            raise ValueError
    except ValueError:
        conn.close(); return _json_error("Choose a valid proposed lease start date and a later end date.")
    category = conn.execute("SELECT name FROM business_categories WHERE id=? AND is_active=1", (shop_type,)).fetchone()
    if not category:
        conn.close(); return _json_error("Choose a valid business type.")
    shop_type = category["name"]
    stall = conn.execute("SELECT status FROM stalls WHERE id=?", (preferred_stall_id,)).fetchone()
    old_stall_id = application["preferred_stall_id"]
    if not stall or (stall["status"] != "Available" and not (stall["status"] == "For Application" and preferred_stall_id == old_stall_id)):
        conn.close(); return _json_error("That stall is no longer available. Choose an available stall dot.", 409)
    document_path = application["document_path"]
    valid_id_path = application["valid_id_path"]
    valid_id = request.files.get("validId")
    if valid_id and valid_id.filename:
        extension = os.path.splitext(secure_filename(valid_id.filename))[1].lower()
        if extension not in {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif"} or not (valid_id.mimetype or "").startswith("image/"):
            conn.close(); return _json_error("Government ID must be a valid image file.")
        valid_id_path = secrets.token_hex(12) + extension
        upload_dir = current_app.config["UPLOAD_FOLDER"]
        os.makedirs(upload_dir, exist_ok=True)
        valid_id.save(os.path.join(upload_dir, valid_id_path))
    document = request.files.get("document")
    if document and document.filename:
        extension = os.path.splitext(secure_filename(document.filename))[1].lower()
        if extension not in {".pdf", ".png", ".jpg", ".jpeg"}:
            conn.close(); return _json_error("Upload a PDF, PNG, or JPG document.")
        document_path = secrets.token_hex(12) + extension
        upload_dir = current_app.config["UPLOAD_FOLDER"]
        os.makedirs(upload_dir, exist_ok=True)
        document.save(os.path.join(upload_dir, document_path))
    conn.execute(
        "UPDATE stall_applications SET preferred_stall_id=?,business_name=?,shop_type=?,requirements=?,document_path=?,valid_id_path=?,requested_lease_start=?,requested_lease_end=?,"
        "status='Pending',review_note='',submitted_at=?,last_activity_at=?,reviewed_by=NULL,reviewed_at=NULL WHERE id=?",
        (preferred_stall_id, business_name, shop_type, requirements, document_path, valid_id_path, requested_start, requested_end, now_str(), now_str(), application_id),
    )
    if old_stall_id != preferred_stall_id:
        old_stall = conn.execute("SELECT status FROM stalls WHERE id=?", (old_stall_id,)).fetchone() if old_stall_id else None
        if old_stall and old_stall["status"] == "For Application":
            conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (now_str(), old_stall_id))
            _record_stall_change(conn, old_stall_id, "For Application", "Available", None, user["id"], "Application moved to another stall")
        conn.execute("UPDATE stalls SET status='For Application',updated_at=? WHERE id=?", (now_str(), preferred_stall_id))
        _record_stall_change(conn, preferred_stall_id, "Available", "For Application", None, user["id"], "Application resubmitted; stall temporarily held")
    conn.execute("UPDATE vendors SET shop_type=?,id_status='Pending',updated_at=? WHERE id=?", (shop_type, now_str(), vendor["id"]))
    conn.execute("UPDATE users SET contact=?,email=?,address=? WHERE id=?", (contact, email or None, address, user["id"]))
    _audit(conn, user, "resubmit_application", "Application", application_id, "Updated requested information and resubmitted")
    notify_role(conn, ADMIN, "application_resubmitted", f"{business_name} resubmitted a stall application.", "/portal")
    notify_role(conn, LEASING, "application_resubmitted", f"{business_name} resubmitted a stall application.", "/portal")
    conn.commit()
    result = _application_query(conn, "WHERE a.id=?", (application_id,))[0]
    conn.close()
    return jsonify({"ok": True, "data": _as_application(result)})


@core_bp.post("/applications/<application_id>/review")
@_roles(ADMIN, LEASING)
def review_application(application_id):
    user, data = request.market_user, _data()
    status = (data.get("status") or "").strip()
    if status not in {"In Review", "Returned", "Rejected", "Approved"}:
        return _json_error("Choose a supported review decision.")
    conn = get_db()
    _expire_due_leases(conn)
    conn.execute("BEGIN IMMEDIATE")
    application = conn.execute("SELECT * FROM stall_applications WHERE id=?", (application_id,)).fetchone()
    if not application:
        conn.close(); return _json_error("Application not found.", 404)
    if application["cancelled_at"]:
        conn.close(); return _json_error("This application was cancelled by the vendor.", 409)
    if application["status"] in {"Approved", "Rejected"}:
        conn.close(); return _json_error("This application has already been closed.", 409)
    note = (data.get("reviewNote") or "").strip()
    if status == "Approved":
        vendor = conn.execute(_VENDOR_SELECT + " WHERE v.id=?", (application["vendor_id"],)).fetchone()
        other_application = conn.execute("SELECT 1 FROM stall_applications WHERE vendor_id=? AND id<>? AND status IN ('Pending','In Review','Returned') AND cancelled_at IS NULL LIMIT 1", (application["vendor_id"], application_id)).fetchone()
        active_vendor_lease = conn.execute("SELECT 1 FROM lease_contracts WHERE vendor_id=? AND status='Active' AND end_date>=? LIMIT 1", (application["vendor_id"], today_str())).fetchone()
        if not vendor or vendor["stall_id"] or active_vendor_lease or other_application:
            conn.close(); return _json_error("This vendor already has a stall assignment or another application in progress. Resolve it before approving another stall.", 409)
        stall_id = (data.get("stallId") or application["preferred_stall_id"] or "").strip()
        start_date = (data.get("startDate") or today_str()).strip()
        end_date = (data.get("endDate") or "").strip()
        rental_terms = _current_rental_terms(conn)
        stall = conn.execute("SELECT * FROM stalls WHERE id=?", (stall_id,)).fetchone()
        applicant_hold = bool(stall and stall["status"] == "For Application" and stall_id == application["preferred_stall_id"])
        if not stall or (stall["status"] != "Available" and not applicant_hold) or _active_lease(conn, stall_id):
            conn.close(); return _json_error("The selected stall is no longer available.", 409)
        try:
            monthly_rate = float(stall["rate"])
            if date.fromisoformat(end_date) < _add_months(date.fromisoformat(start_date)) or monthly_rate <= 0:
                raise ValueError
        except (TypeError, ValueError):
            conn.close(); return _json_error("Approval needs a valid lease period and positive monthly rate.")
        lease_id = next_id(conn, "lease_contracts", "LS")
        conn.execute(
            "INSERT INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,monthly_rate,rental_terms,status,created_by,notes,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,'Active',?,'',?,?)",
            (lease_id, vendor["id"], stall_id, start_date, end_date, monthly_rate, rental_terms, user["id"], now_str(), now_str()),
        )
        previous = stall["status"]
        held_stall_id = application["preferred_stall_id"]
        if held_stall_id and held_stall_id != stall_id:
            old_stall = conn.execute("SELECT status FROM stalls WHERE id=?", (held_stall_id,)).fetchone()
            if old_stall and old_stall["status"] == "For Application":
                conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (now_str(), held_stall_id))
                _record_stall_change(conn, held_stall_id, "For Application", "Available", None, user["id"], "Application approved for another stall")
        conn.execute("UPDATE stalls SET status='Occupied',updated_at=? WHERE id=?", (now_str(), stall_id))
        _record_stall_change(conn, stall_id, previous, "Occupied", vendor["id"], user["id"], "Application approved; lease " + lease_id)
        conn.execute("UPDATE vendors SET status='Active',id_status='Approved',updated_by=?,updated_at=? WHERE id=?", (user["id"], now_str(), vendor["id"]))
        notify_user(conn, vendor["user_id"], "application_approved", f"Your stall application was approved. Lease {lease_id} is active.", "/portal")
    elif status == "Returned":
        note = note or "Please provide the missing application information."
    elif status == "Rejected":
        conn.execute("UPDATE vendors SET id_status='Rejected',updated_at=? WHERE id=?", (now_str(), application["vendor_id"]))
        held_stall_id = application["preferred_stall_id"]
        held_stall = conn.execute("SELECT status FROM stalls WHERE id=?", (held_stall_id,)).fetchone() if held_stall_id else None
        if held_stall and held_stall["status"] == "For Application":
            conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (now_str(), held_stall_id))
            _record_stall_change(conn, held_stall_id, "For Application", "Available", None, user["id"], "Application rejected; stall released")
    conn.execute(
        "UPDATE stall_applications SET status=?,review_note=?,reviewed_by=?,reviewed_at=?,last_activity_at=? WHERE id=?",
        (status, note, user["id"], now_str(), now_str(), application_id),
    )
    _audit(conn, user, "review_application", "Application", application_id, status + (": " + note if note else ""))
    if status != "Approved":
        vendor = conn.execute("SELECT user_id FROM vendors WHERE id=?", (application["vendor_id"],)).fetchone()
        notify_user(conn, vendor["user_id"], "application_update", "Your stall application is now " + status + (". " + note if note else "."), "/portal")
    conn.commit()
    result = _application_query(conn, "WHERE a.id=?", (application_id,))[0]
    conn.close()
    return jsonify({"ok": True, "data": _as_application(result)})


@core_bp.get("/applications/<application_id>/document")
@_roles(ADMIN, LEASING, VENDOR)
def application_document(application_id):
    user = request.market_user
    conn = get_db()
    row = conn.execute("SELECT vendor_id,document_path FROM stall_applications WHERE id=?", (application_id,)).fetchone()
    if not row or not row["document_path"]:
        conn.close(); return _json_error("Document not found.", 404)
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        if not vendor or vendor["id"] != row["vendor_id"]:
            conn.close(); return _json_error("You cannot access this document.", 403)
    path = row["document_path"]
    conn.close()
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], path, as_attachment=True)


@core_bp.get("/applications/<application_id>/valid-id")
@_roles(ADMIN, LEASING, VENDOR)
def application_valid_id(application_id):
    user = request.market_user
    conn = get_db()
    row = conn.execute("SELECT vendor_id,valid_id_path FROM stall_applications WHERE id=?", (application_id,)).fetchone()
    if not row or not row["valid_id_path"]:
        conn.close(); return _json_error("Government ID image not found.", 404)
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        if not vendor or vendor["id"] != row["vendor_id"]:
            conn.close(); return _json_error("You cannot access this ID image.", 403)
    path = row["valid_id_path"]
    conn.close()
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], path, as_attachment=False)


@core_bp.get("/leases")
@_roles(*ALL_STAFF, VENDOR)
def list_leases():
    user = request.market_user
    run_scheduled_automations()
    conn = get_db()
    _expire_due_leases(conn)
    query = _LEASE_SELECT
    params = ()
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        query += " WHERE l.vendor_id=?"; params = (vendor["id"],) if vendor else ("",)
    rows = conn.execute(query + " ORDER BY l.created_at DESC", params).fetchall()
    result=[]
    for row in rows:
        item=dict(row)
        if item["status"] == "Active" and item["end_date"] < today_str(): item["status"] = "Expired"
        installments = _lease_rent_installments(item["start_date"], item["end_date"])
        bills = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(b.amount),0) AS amount, COALESCE(SUM(bb.paid),0) AS paid "
            "FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id WHERE b.lease_id=? AND b.type='Rent'",
            (item["id"],),
        ).fetchone()
        remaining_installments = max(0, len(installments) - int(bills["cnt"] or 0))
        item["contract_rent_total"] = round(float(bills["amount"] or 0) + remaining_installments * float(item["monthly_rate"]), 2)
        adv = conn.execute("SELECT COALESCE(SUM(remaining),0) AS credit FROM advance_credit_balances WHERE lease_id=? AND remaining>0", (item["id"],)).fetchone()
        bills_paid = round(float(bills["paid"] or 0), 2)
        item["advance_credit"] = round(float(adv["credit"] or 0), 2)
        item["rent_paid"] = round(bills_paid + item["advance_credit"], 2)
        # Include future scheduled installments in the lease balance, even before
        # their bills are posted on each anniversary, and deduct confirmed advance credits.
        item["rent_balance"] = round(max(0, item["contract_rent_total"] - item["rent_paid"]), 2)
        item["issued_rent_balance"] = round(max(0, float(bills["amount"] or 0) - bills_paid), 2)
        next_due = conn.execute(
            "SELECT b.due_date FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id "
            "WHERE b.lease_id=? AND b.type='Rent' AND b.amount>bb.paid ORDER BY b.due_date LIMIT 1",
            (item["id"],),
        ).fetchone()
        item["next_rent_due"] = next_due["due_date"] if next_due else None
        result.append(item)
    conn.close()
    return jsonify({"ok": True, "data": result})


@core_bp.post("/leases/<lease_id>/renew")
@_roles(VENDOR)
def request_renewal(lease_id):
    user, data = request.market_user, _data()
    conn = get_db()
    vendor = _vendor_for_user(conn, user)
    lease = conn.execute("SELECT * FROM lease_contracts WHERE id=?", (lease_id,)).fetchone()
    if not lease or not vendor or lease["vendor_id"] != vendor["id"]:
        conn.close(); return _json_error("Lease not found.", 404)
    if lease["status"] not in {"Active", "Expired"}:
        conn.close(); return _json_error("Only current or expired leases can be renewed.", 409)
    if conn.execute("SELECT 1 FROM lease_renewal_requests WHERE lease_id=? AND status='Requested' LIMIT 1", (lease_id,)).fetchone():
        conn.close(); return _json_error("A renewal request is already awaiting review.", 409)
    try:
        start_date = date.fromisoformat((data.get("startDate") or "").strip())
        end_date = date.fromisoformat((data.get("endDate") or "").strip())
        raw_rate = data.get("monthlyRate")
        rate = round(float(lease["monthly_rate"] if raw_rate in (None, "") else raw_rate), 2)
        if start_date <= date.fromisoformat(lease["end_date"]) or end_date < _add_months(start_date) or rate <= 0:
            raise ValueError
    except (TypeError, ValueError):
        conn.close(); return _json_error("Choose a renewal start after the current lease ends, a later end date, and a positive proposed monthly rent.")
    req_id = next_id(conn, "lease_renewal_requests", "LRR")
    conn.execute(
        "INSERT INTO lease_renewal_requests(id,lease_id,start_date,end_date,monthly_rate,status,requested_at) "
        "VALUES(?,?,?,?,?,'Requested',?)",
        (req_id, lease_id, start_date.isoformat(), end_date.isoformat(), rate, now_str()),
    )
    _audit(conn, user, "request_lease_renewal", "Lease", lease_id, "Vendor requested renewal")
    notify_role(conn, LEASING, "renewal_requested", f"{vendor['name']} requested a lease renewal.", "/portal")
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.post("/leases/<lease_id>/renewal")
@_roles(ADMIN, LEASING)
def review_renewal(lease_id):
    user, data = request.market_user, _data()
    decision = (data.get("decision") or "").strip()
    note = (data.get("note") or "").strip()
    if decision not in {"Approved", "Rejected"}:
        return _json_error("Choose Approve or Reject.")
    conn = get_db()
    lease = conn.execute("SELECT l.*,v.user_id FROM lease_contracts l JOIN vendors v ON v.id=l.vendor_id WHERE l.id=?", (lease_id,)).fetchone()
    renewal = conn.execute(
        "SELECT * FROM lease_renewal_requests WHERE lease_id=? AND status='Requested' ORDER BY requested_at DESC LIMIT 1",
        (lease_id,),
    ).fetchone()
    if not lease or not renewal:
        conn.close(); return _json_error("No pending renewal request was found.", 404)
    timestamp = now_str()
    if decision == "Approved":
        start_date = (data.get("startDate") or renewal["start_date"] or "").strip()
        end_date = (data.get("endDate") or renewal["end_date"] or "").strip()
        try:
            date.fromisoformat(start_date)
            date.fromisoformat(end_date)
            rate = float(data.get("monthlyRate") or renewal["monthly_rate"] or lease["monthly_rate"])
            if date.fromisoformat(start_date) <= date.fromisoformat(lease["end_date"]) or date.fromisoformat(end_date) < _add_months(date.fromisoformat(start_date)) or rate <= 0:
                raise ValueError
        except (TypeError, ValueError):
            conn.close(); return _json_error("Enter a renewal start after the current lease ends, a later end date, and positive rental rate.")
        stall = conn.execute(_STALL_SELECT + " WHERE s.id=?", (lease["stall_id"],)).fetchone()
        competing_lease = conn.execute("SELECT 1 FROM lease_contracts WHERE stall_id=? AND status='Active' AND id<>?", (lease["stall_id"], lease_id)).fetchone()
        if not stall or (stall["status"] not in {"Available", "Occupied"} or (stall["status"] == "Occupied" and stall["vendor_id"] != lease["vendor_id"])) or competing_lease:
            conn.close(); return _json_error("The former stall is no longer available for this renewal.", 409)
        conn.execute(
            "UPDATE lease_contracts SET end_date=?,monthly_rate=?,status='Active',notes=?,updated_at=? WHERE id=?",
            (end_date, rate, note or lease["notes"], timestamp, lease_id),
        )
        conn.execute(
            "UPDATE lease_renewal_requests SET status='Approved',reviewed_by=?,reviewed_at=?,note=? WHERE id=?",
            (user["id"], timestamp, note, renewal["id"]),
        )
        conn.execute("UPDATE stalls SET status='Occupied',updated_at=? WHERE id=?", (timestamp, lease["stall_id"]))
        if stall["status"] != "Occupied":
            _record_stall_change(conn, lease["stall_id"], stall["status"], "Occupied", lease["vendor_id"], user["id"], "Lease renewal approved")
        conn.execute("UPDATE vendors SET status='Active',updated_by=?,updated_at=? WHERE id=?", (user["id"], timestamp, lease["vendor_id"]))
        message = f"Your lease renewal was approved through {end_date}."
    else:
        conn.execute(
            "UPDATE lease_renewal_requests SET status='Rejected',reviewed_by=?,reviewed_at=?,note=? WHERE id=?",
            (user["id"], timestamp, note, renewal["id"]),
        )
        conn.execute("UPDATE lease_contracts SET notes=?,updated_at=? WHERE id=?", (note or lease["notes"], timestamp, lease_id))
        message = "Your lease renewal request was not approved." + (" " + note if note else "")
    _audit(conn, user, "review_lease_renewal", "Lease", lease_id, decision + (": " + note if note else ""))
    notify_user(conn, lease["user_id"], "lease_renewal_review", message, "/portal")
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.post("/leases/<lease_id>/end")
@_roles(ADMIN)
def end_lease(lease_id):
    user, data = request.market_user, _data()
    reason = (data.get("reason") or "").strip()
    if len(reason) < 10:
        return _json_error("Enter a force-ending reason of at least 10 characters.")
    if len(reason) > 1000:
        return _json_error("Keep the force-ending reason to 1,000 characters or fewer.")
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    lease = conn.execute("SELECT * FROM lease_contracts WHERE id=?", (lease_id,)).fetchone()
    if not lease or lease["status"] != "Active":
        conn.rollback(); conn.close(); return _json_error("Active lease not found.", 404)
    ended_date = today_str()
    timestamp = now_str()
    stall = conn.execute(_STALL_SELECT + " WHERE s.id=?", (lease["stall_id"],)).fetchone()
    conn.execute(
        "UPDATE lease_contracts SET status='Ended',original_end_date=COALESCE(original_end_date,end_date),end_date=?,"
        "ended_at=?,ended_by=?,end_reason=?,updated_at=? WHERE id=? AND status='Active'",
        (ended_date, timestamp, user["id"], reason, timestamp, lease_id),
    )
    conn.execute(
        "UPDATE lease_renewal_requests SET status='Cancelled',reviewed_by=?,reviewed_at=?,note='Lease force ended' "
        "WHERE lease_id=? AND status='Requested'",
        (user["id"], timestamp, lease_id),
    )
    # Pending advance-rent requests belong to this agreement and cannot remain
    # payable after it ends. Confirmed payments and credits stay in the ledger.
    pending_advances = conn.execute(
        "UPDATE payments SET status='Rejected' WHERE lease_id=? AND bill_id IS NULL AND status='Pending'",
        (lease_id,),
    ).rowcount
    if stall and stall["vendor_id"] == lease["vendor_id"]:
        conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (timestamp, lease["stall_id"]))
        _record_stall_change(conn, lease["stall_id"], stall["status"], "Available", lease["vendor_id"], user["id"], "Force ended: " + reason)
    _audit(conn, user, "force_end_lease", "Lease", lease_id, "Force ended; reason: " + reason)
    _notify_vendor(
        conn, lease["vendor_id"], "lease_ended",
        f"Your lease was force ended effective {ended_date}. No new rent bills will be generated. Bills for rent periods that had already started remain in your account. {pending_advances} pending advance-rent request(s) were withdrawn. Confirmed payments remain in your account history. Reason: {reason}",
    )
    conn.commit(); conn.close()
    return jsonify({"ok": True, "data": {"effective_end_date": ended_date, "original_end_date": lease["end_date"]}})


@core_bp.get("/bills")
@_roles(*ALL_STAFF, VENDOR)
def list_bills():
    user = request.market_user
    run_scheduled_automations()
    conn = get_db()
    _assign_bill_references(conn)
    query = _BILL_SELECT
    params = ()
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        query += " WHERE b.vendor_id=?"; params = (vendor["id"],) if vendor else ("",)
    rows = conn.execute(query + " ORDER BY b.due_date DESC", params).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


def _assign_bill_references(conn):
    """Give old and newly scheduled bills stable opaque checkout references."""
    rows = conn.execute("SELECT b.id,s.number,b.period FROM bills b LEFT JOIN stalls s ON s.id=b.stall_id WHERE b.reference_no IS NULL").fetchall()
    for row in rows:
        code = re.sub(r"[^A-Za-z0-9]", "", row["number"] or "STALL")[:8].upper()
        period = re.sub(r"[^0-9]", "", row["period"] or "")[:6]
        reference = f"MPM-{code}-{period}-{secrets.token_hex(4).upper()}"
        conn.execute("UPDATE bills SET reference_no=? WHERE id=? AND reference_no IS NULL", (reference, row["id"]))
    conn.commit()


def _bill_by_reference(conn, reference):
    return conn.execute(_BILL_SELECT + " WHERE b.reference_no=?", (reference,)).fetchone()


def _record_checkout_success(conn, bill, method="Maya Checkout", collector_user_id=None):
    """Commit one full bill payment and its receipt exactly once."""
    joined = dict(bill)
    conn.execute("BEGIN IMMEDIATE")
    fresh = conn.execute(_BILL_SELECT + " WHERE b.id=?", (joined["id"],)).fetchone()
    if fresh["payment_status"] == "paid" or fresh["status"] == "Paid":
        conn.commit()
        return fresh["receipt_no"]
    bill = {**joined, **dict(fresh)}

    vendor_name = bill.get("vendor_name")
    user_id = bill.get("user_id")
    if (vendor_name is None or user_id is None) and bill.get("vendor_id"):
        v = conn.execute(
            "SELECT u.name,v.user_id FROM vendors v JOIN users u ON u.id=v.user_id WHERE v.id=?",
            (bill["vendor_id"],),
        ).fetchone()
        if v:
            vendor_name = vendor_name or v["name"]
            user_id = user_id or v["user_id"]

    timestamp = now_str()
    balance = round(float(bill["amount"]) - float(bill["paid"] or 0), 2)
    paid_now = round(min(balance, float(bill["checkout_amount"] if bill.get("checkout_amount") is not None else balance)), 2)
    if paid_now <= 0:
        paid_now = balance
    new_paid = round(float(bill["paid"] or 0) + paid_now, 2)
    fully_paid = new_paid >= round(float(bill["amount"]), 2)
    pay_id = next_id(conn, "payments", "PAY")
    receipt_id = next_id(conn, "receipts", "RCP")
    receipt_no = f"OR-{today_str()[:4]}-{int(receipt_id.split('-')[-1]):04d}"
    collector = conn.execute("SELECT id FROM collectors WHERE user_id=? AND status='Active'", (collector_user_id,)).fetchone() if collector_user_id else None
    conn.execute(
        "INSERT INTO payments(id,bill_id,vendor_id,collector_id,lease_id,amount,method,ref,date,time,status,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,'Confirmed',?)",
        (pay_id, bill["id"], bill["vendor_id"], collector["id"] if collector else None, bill.get("lease_id"),
         paid_now, method, bill["reference_no"], today_str(), datetime.now().strftime("%I:%M %p"), timestamp),
    )
    conn.execute(
        "INSERT INTO receipts(id,payment_id,date,time,created_at) VALUES(?,?,?,?,?)",
        (receipt_id, pay_id, today_str(), datetime.now().strftime("%I:%M %p"), timestamp),
    )
    # Paid/partially-paid state is derived from the confirmed payment above; only the checkout attempt is cleared here.
    updated = conn.execute(
        "UPDATE bills SET checkout_status='unpaid',checkout_id=CASE WHEN ? = 1 THEN checkout_id ELSE NULL END,"
        "checkout_amount=CASE WHEN ? = 1 THEN checkout_amount ELSE NULL END,updated_at=? "
        "WHERE id=?",
        (1 if fully_paid else 0, 1 if fully_paid else 0, timestamp, bill["id"]),
    )
    if not updated.rowcount:
        conn.rollback()
        raise RuntimeError("This bill has already been paid.")
    if user_id:
        notify_user(conn, user_id, "payment_received", f"Payment of ₱{paid_now:,.2f} for your {bill['type']} bill ({bill['period']}) was confirmed. Receipt {receipt_no} is ready in Payment history.", "/portal")
    notify_role(conn, CASHIER, "payment_received", f"{vendor_name or 'A vendor'} paid ₱{paid_now:,.2f} ({method}) for {bill['type']} ({bill['period']}). Receipt {receipt_no}.", "/portal")
    conn.commit()
    return receipt_no



def _maya_success_payload(payload, reference):
    """Select a successful Maya transaction from an object or lookup list."""
    if isinstance(payload, dict):
        return payload
    if not isinstance(payload, list):
        return {}
    successful = [item for item in payload if isinstance(item, dict) and
                  (item.get("paymentStatus") or item.get("status")) == "PAYMENT_SUCCESS"]
    matching = [item for item in successful if item.get("requestReferenceNumber") == reference]
    if matching:
        return matching[0] if len(matching) == 1 else {}
    return successful[0] if len(successful) == 1 else {}


def _maya_amount_and_currency(payload):
    if not isinstance(payload, dict):
        return None, ""
    total = payload.get("totalAmount")
    details = payload.get("paymentDetails")
    total = total if isinstance(total, dict) else {}
    details = details if isinstance(details, dict) else {}

    legacy_currency = None

    def _unwrap(val):
        nonlocal legacy_currency
        if isinstance(val, dict):
            legacy_currency = legacy_currency or val.get("currency")
            for k in ("value", "amount", "total"):
                if val.get(k) is not None:
                    return val.get(k)
            return None
        return val

    amount = _unwrap(total)
    if amount is None:
        amount = _unwrap(payload.get("amount"))
    if amount is None:
        amount = _unwrap(details.get("amount"))

    currency = (
        total.get("currency")
        or payload.get("currency")
        or details.get("currency")
        or legacy_currency
    )
    return amount, str(currency or "").strip().upper()



def _maya_decimal_amount(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value).strip().replace(",", "")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return amount if amount.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _maya_shape_for_log(payload):
    def shape(item):
        return ({str(key): type(value).__name__ for key, value in item.items()}
                if isinstance(item, dict) else type(item).__name__)
    if isinstance(payload, list):
        return {"root": "list", "items": [shape(item) for item in payload[:10]]}
    return {"root": type(payload).__name__, "keys": shape(payload)}


def _verify_bill_payment(reference):
    conn=get_db(); bill=_bill_by_reference(conn,reference)
    if not bill: conn.close(); return None,"Bill not found.",404
    if bill["payment_status"]=="paid" or bill["status"]=="Paid": conn.close(); return {"payment_status":"paid","receipt_no":bill["receipt_no"]},None,200
    checkout_id=bill["checkout_id"]
    if not checkout_id: conn.close(); return {"payment_status":bill["payment_status"]},None,200
    try: result=maya_adapter.get_checkout_status(checkout_id)
    except maya_adapter.MayaError as exc: conn.close(); return None,str(exc),502
    payload = _maya_success_payload(result, reference)
    amount_value, amount_currency = _maya_amount_and_currency(payload)
    status = payload.get("paymentStatus") or payload.get("status")
    returned_ref = payload.get("requestReferenceNumber")
    if returned_ref and returned_ref!=reference: conn.close(); return None,"Maya returned a different bill reference.",409
    if status=="PAYMENT_SUCCESS":
        current_balance=round(float(bill["amount"])-float(bill["paid"] or 0),2)
        expected=round(float(bill["checkout_amount"] if bill["checkout_amount"] is not None else current_balance),2)
        actual_amount = _maya_decimal_amount(amount_value)
        expected_amount = _maya_decimal_amount(bill["checkout_amount"] if bill["checkout_amount"] is not None else current_balance)
        matches_amount = actual_amount is not None and expected_amount is not None and actual_amount == expected_amount
        if amount_currency!="PHP":
            conn.close(); return None,f"Maya confirmed the checkout in {amount_currency or 'an unspecified currency'}; PHP is required. The bill was not marked paid.",409
        if not matches_amount:
            if actual_amount is None:
                logger.warning("Maya success amount unreadable for bill verification; response shape=%s", _maya_shape_for_log(result))
            try: returned_amount_label=f"₱{float(amount_value):,.2f}"
            except (TypeError,ValueError): returned_amount_label="an unreadable amount"
            conn.close(); return None,f"Maya confirmed {returned_amount_label}, but this checkout was locked at ₱{expected:,.2f}. The bill was not marked paid.",409
        if expected>current_balance:
            conn.close(); return None,f"The bill balance is now ₱{current_balance:,.2f}, but its Maya checkout was locked at ₱{expected:,.2f}. The bill was not marked paid; reconcile the bill and create a new checkout.",409
        try: receipt=_record_checkout_success(conn,bill,"Maya Checkout")
        except Exception as exc: conn.close(); return None,str(exc),409
        updated_bill=conn.execute("SELECT payment_status FROM bill_balances WHERE bill_id=?",(bill["id"],)).fetchone()
        final_status="paid" if updated_bill and updated_bill["payment_status"]=="paid" else "partially_paid"
        conn.close(); return {"payment_status":final_status,"receipt_no":receipt},None,200
    if status in {"PAYMENT_FAILED","PAYMENT_EXPIRED","PAYMENT_CANCELLED","CHECKOUT_FAILED","CHECKOUT_EXPIRED","CHECKOUT_CANCELLED"}:
        conn.execute("UPDATE bills SET checkout_status='failed',updated_at=? WHERE id=?",(now_str(),bill["id"]))
    else:
        conn.execute("UPDATE bills SET checkout_status='pending',updated_at=? WHERE id=?",(now_str(),bill["id"]))
    conn.commit(); conn.close()
    return {"payment_status":"failed" if status in {"PAYMENT_FAILED","PAYMENT_EXPIRED","PAYMENT_CANCELLED","CHECKOUT_FAILED","CHECKOUT_EXPIRED","CHECKOUT_CANCELLED"} else "pending"},None,200


def _has_future_lease_balance(conn, vendor_id):
    current_month = today_str()[:7]
    leases = conn.execute(
        "SELECT * FROM lease_contracts WHERE vendor_id=? AND status='Active' AND substr(end_date,1,7)>?",
        (vendor_id, current_month),
    ).fetchall()
    for lease in leases:
        if _advance_payment_limit(conn, vendor_id, lease, lease["end_date"][:7]) > 0:
            return True
    return False


@core_bp.post("/bills/<reference>/checkout")
@_roles(VENDOR)
def create_bill_checkout(reference):
    user=request.market_user; conn=get_db(); vendor=_vendor_for_user(conn,user); bill=_bill_by_reference(conn,reference)
    if not bill or not vendor or bill["vendor_id"]!=vendor["id"]: conn.close(); return _json_error("Bill not found.",404)
    if bill["payment_status"]=="paid" or bill["status"]=="Paid": conn.close(); return _json_error("This bill is already paid.",409)
    if bill["payment_status"]=="pending" and bill["checkout_id"]:
        conn.close(); result,error,status=_verify_bill_payment(reference)
        if error:return _json_error(error,status)
        if result.get("payment_status")=="paid":return _json_error("This bill is already paid.",409)
        if result.get("payment_status")=="awaiting_collector":return _json_error("A Maya Checkout is already active for this bill. Verify its status before starting another checkout.",409)
        conn=get_db(); bill=_bill_by_reference(conn,reference)
    manual_pending=conn.execute("SELECT 1 FROM payments WHERE bill_id=? AND status='Pending' LIMIT 1",(bill["id"],)).fetchone()
    if manual_pending: conn.close(); return _json_error("A cash or transfer request is already awaiting Collector review for this bill.",409)
    base=request.host_url.rstrip("/")
    return_url=f"{base}/pay/{quote(reference,safe='')}/return"
    balance=round(float(bill["amount"])-float(bill["paid"] or 0),2)
    data=_data()
    if "payAmount" in data and data.get("payAmount") not in (None, ""):
        try:
            checkout_amount=round(float(data.get("payAmount")),2)
        except (TypeError,ValueError):
            conn.close(); return _json_error("Enter a valid payment amount.")
        if checkout_amount<=0:
            conn.close(); return _json_error("Enter a payment amount greater than ₱0.00.")
        if checkout_amount>balance:
            has_future=_has_future_lease_balance(conn,vendor["id"])
            conn.close()
            if has_future:
                return _json_error(f"Amount exceeds the remaining balance of ₱{balance:,.2f}. If you want to pay in advance, please pay through Request advance payment.")
            return _json_error(f"You only have a remaining balance of ₱{balance:,.2f} and no other balance is to be paid.")
    else:
        checkout_amount=balance
    try: checkout=maya_adapter.create_checkout(reference,checkout_amount,return_url)
    except maya_adapter.MayaError as exc: conn.close(); return _json_error(str(exc),503)
    checkout_id=checkout.get("checkoutId") or checkout.get("id")
    redirect_url=checkout.get("redirectUrl")
    if not checkout_id or not redirect_url: conn.close(); return _json_error("Maya returned an incomplete checkout response.",502)
    conn.execute("UPDATE bills SET checkout_id=?,checkout_amount=?,checkout_status='pending',updated_at=? WHERE id=?",(checkout_id,checkout_amount,now_str(),bill["id"]))
    conn.commit(); conn.close()
    return jsonify({"ok":True,"data":{"reference_no":reference,"checkout_id":checkout_id,"redirect_url":redirect_url}})


@core_bp.post("/bills/<reference>/verify")
@_roles(VENDOR,CASHIER)
def verify_bill_payment(reference):
    result,error,status=_verify_bill_payment(reference)
    if error:return _json_error(error,status)
    return jsonify({"ok":True,"data":result})


@core_bp.post("/collector/bills/<reference>/confirm-maya")
@_roles(CASHIER)
def collector_confirm_maya_bill(reference):
    result,error,status=_verify_bill_payment(reference)
    if error:return _json_error(error,status)
    if result.get("payment_status")!="paid":return _json_error("Maya has not confirmed a successful payment yet. The bill remains pending.",409)
    return jsonify({"ok":True,"data":result})


@core_bp.post("/collector/bills/<reference>/reject-maya")
@_roles(CASHIER)
def collector_reject_maya_bill(reference):
    user = request.market_user
    data = _data()
    note = (data.get("note") or "Payment was not received.").strip()
    conn = get_db()
    bill = _bill_by_reference(conn, reference)
    if not bill:
        conn.close(); return _json_error("Bill not found.", 404)
    if bill["payment_status"] == "paid" or bill["status"] == "Paid":
        conn.close(); return _json_error("This bill is already paid.", 409)
    if bill["payment_status"] != "pending" or not bill["checkout_id"]:
        conn.close(); return _json_error("No pending Maya checkout found for this bill.", 409)
    conn.execute(
        "UPDATE bills SET checkout_status='failed',checkout_id=NULL,checkout_amount=NULL,updated_at=? WHERE id=? AND checkout_status='pending'",
        (now_str(), bill["id"]),
    )
    _audit(conn, user, "reject_maya_bill", "Bill", bill["id"], f"Rejected pending Maya checkout for {reference}: {note}")
    if bill["user_id"]:
        notify_user(conn, bill["user_id"], "payment_rejected", f"Your pending Maya checkout for {bill['type']} ({bill['period']}) was marked as not received: {note}", "/portal")
    conn.commit(); conn.close()
    return jsonify({"ok": True, "data": {"reference_no": reference, "payment_status": "failed"}})


@core_bp.post("/webhooks/maya")
def maya_webhook():
    secret=os.getenv("MAYA_WEBHOOK_SECRET","")
    if secret and not hmac.compare_digest(request.headers.get("Authorization","").removeprefix("Bearer "),secret):
        return _json_error("Webhook authorization failed.",401)
    if not secret:
        sandbox="sandbox" in os.getenv("MAYA_BASE_URL","https://pg-sandbox.paymaya.com").lower()
        allowed={"13.229.160.234","3.1.199.75"} if sandbox else {"18.138.50.235","3.1.207.200"}
        if request.remote_addr not in allowed:
            return _json_error("Webhook source is not allowed.",403)
    payload=request.get_json(silent=True) or {}; reference=payload.get("requestReferenceNumber")
    if not reference:return jsonify({"ok":True})
    result,error,status=_verify_bill_payment(str(reference))
    if error:return _json_error(error,status)
    return jsonify({"ok":True})


def public_payment_page(reference, returned=False):
    if returned:
        result,error,status=_verify_bill_payment(reference)
        message=error or ("Payment confirmed. Official receipt " + str(result.get("receipt_no")) if result and result.get("payment_status") in {"paid","partially_paid"} else "Payment is still being confirmed. You can retry from Payment history or ask the Collector to re-check Maya status.")
    else: message=""
    conn=get_db(); _assign_bill_references(conn); bill=_bill_by_reference(conn,reference)
    has_future=_has_future_lease_balance(conn,bill["vendor_id"]) if bill else False
    conn.close()
    if not bill:return "<h1>Bill not found</h1>",404
    paid=bill["payment_status"]=="paid" or bill["status"]=="Paid"
    balance=round(float(bill["amount"])-float(bill["paid"] or 0),2)
    overpay_msg=(f"Amount exceeds the remaining balance of ₱{balance:,.2f}. If you want to pay in advance, please pay through Request advance payment." if has_future else f"You only have a remaining balance of ₱{balance:,.2f} and no other balance is to be paid.")
    pay_button="" if paid else f'<label class="amount-field" for="payAmount">Amount to pay (PHP)<input id="payAmount" type="number" min="0.01" step="0.01" value="{balance:.2f}" /></label>'
    html=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Market bill</title>
    <style>body{{font:16px system-ui;background:#f7f6f9;color:#17152c;margin:0;padding:24px}}main{{max-width:560px;margin:7vh auto;background:white;border:1px solid #dedbe7;border-radius:20px;padding:24px}}h1{{font-size:24px}}dl{{display:grid;grid-template-columns:1fr auto;gap:14px}}dt{{color:#5d5871}}dd{{margin:0;font-weight:650;text-align:right}}.amount-field{{display:flex;flex-direction:column;gap:8px;margin:18px 0 0;font-size:13px;font-weight:650;color:#5d5871}}.amount-field input{{min-height:44px;padding:8px 12px;border:1px solid #dedbe7;border-radius:10px;font:inherit;font-size:15px;color:#17152c}}button,.back-link{{min-height:44px;display:inline-flex;align-items:center;justify-content:center;border:0;border-radius:24px;background:#6252a7;color:white;font:inherit;font-size:14px;font-weight:700;padding:0 20px;cursor:pointer;text-decoration:none}}.pay-page-actions{{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-top:16px}}.pay-page-actions--single{{justify-content:flex-end}}.back-link{{background:#eeedf2;color:#17152c}}button:focus-visible,.back-link:focus-visible{{outline:3px solid #a397d5;outline-offset:3px}}.notice{{margin:16px 0}}#error{{color:#b42318;font-size:14px;margin-top:12px}}@media(max-width:480px){{body{{padding:12px}}main{{padding:18px;margin:4vh auto}}.pay-page-actions:not(.pay-page-actions--single){{justify-content:flex-start}}}}</style><main><h1>Minglanilla Public Market</h1><p>{_html.escape('Stall rent bill' if bill['type']=='Rent' else bill['type'])}</p><dl><dt>Vendor</dt><dd>{_html.escape(bill['vendor_name'])}</dd><dt>Stall</dt><dd>{_html.escape(bill['stall_number'] or '—')}</dd><dt>Period</dt><dd>{_html.escape(bill['period'])}</dd><dt>Amount due</dt><dd>₱{balance:,.2f}</dd><dt>Status</dt><dd>{'Paid' if paid else _html.escape(bill['payment_status'])}</dd></dl>
    {f'<p class="notice">{_html.escape(message)}</p>' if message else ''}{f'<p>Official receipt: {_html.escape(bill["receipt_no"] or "—")}</p>' if paid else pay_button}<div class="pay-page-actions{' pay-page-actions--single' if paid else ''}">{'' if paid else '<button id="pay" type="button">Pay with Maya</button>'}<a class="back-link" href="/portal?view=billing">Back to my bills</a></div>{'' if paid else '<p id="error" role="alert"></p>'}<script>const maxBalance={balance:.2f};const overpayMsg={json.dumps(overpay_msg)};document.getElementById('pay')?.addEventListener('click',async()=>{{const err=document.getElementById('error');const input=document.getElementById('payAmount');const val=Number(input?.value);err.textContent='';if(!Number.isFinite(val)||val<=0){{err.textContent='Enter a payment amount greater than ₱0.00.';return;}}if(Math.round(val*100)>Math.round(maxBalance*100)){{err.textContent=overpayMsg;return;}}const b=document.getElementById('pay');b.disabled=true;b.textContent='Connecting…';try{{const r=await fetch('/api/bills/{quote(reference,safe="")}/checkout',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{payAmount:Number(val.toFixed(2))}})}});const d=await r.json();if(!r.ok)throw Error(d.error||'Checkout could not start');location.href=d.data.redirect_url}}catch(e){{err.textContent=e.message;b.disabled=false;b.textContent='Pay with Maya'}}}});</script></main></html>'''
    response=current_app.response_class(html,mimetype="text/html")
    response.headers["Cache-Control"]="no-store"
    return response


@core_bp.get("/collector/bills")
@_roles(CASHIER)
def collector_bills():
    run_scheduled_automations(); conn=get_db(); _assign_bill_references(conn)
    query=_BILL_SELECT + " WHERE 1=1"
    params=[]
    search=(request.args.get("q") or "").strip()
    if search:
        query+=" AND (s.number LIKE ? OR u.name LIKE ? OR sec.name LIKE ?)"; params += [f"%{search}%"]*3
    status=request.args.get("status")
    if status in {"unpaid","pending","paid","failed"}: query+=" AND bb.payment_status=?"; params.append(status)
    rows=[dict(r) for r in conn.execute(query+" ORDER BY b.period DESC,s.number",params).fetchall()]; conn.close()
    return jsonify({"ok":True,"data":rows})


@core_bp.post("/collector/bills/open")
@_roles(CASHIER)
def collector_open_bill():
    data=_data(); stall_id=str(data.get("stallId") or "").strip(); period=str(data.get("period") or "").strip()
    try:
        year,month=map(int,period.split("-")); date(year,month,1)
        if period!=f"{year:04d}-{month:02d}":raise ValueError
    except (ValueError,TypeError):return _json_error("Enter a valid billing month.")
    conn=get_db(); conn.execute("BEGIN IMMEDIATE")
    # Check overlap with actual calendar bounds rather than trusting a client rate.
    month_end=date(year,month,calendar.monthrange(year,month)[1]).isoformat()
    lease=conn.execute("SELECT l.*,v.user_id,s.number FROM lease_contracts l JOIN vendors v ON v.id=l.vendor_id JOIN stalls s ON s.id=l.stall_id WHERE l.stall_id=? AND l.status='Active' AND l.start_date<=? AND l.end_date>=?",(stall_id,month_end,f"{period}-01")).fetchone()
    if not lease:conn.rollback();conn.close();return _json_error("No active lease covers that billing month.",409)
    bill=conn.execute("SELECT id FROM bills WHERE lease_id=? AND type='Rent' AND period=?",(lease["id"],period)).fetchone()
    if not bill:
        another=conn.execute("SELECT id FROM bills WHERE stall_id=? AND type='Rent' AND period=? AND (lease_id=? OR (lease_id IS NULL AND vendor_id=?)) LIMIT 1",(stall_id,period,lease["id"],lease["vendor_id"])).fetchone()
        if another:conn.rollback();conn.close();return _json_error("A rent bill already exists for this stall and billing month.",409)
        start=max(date.fromisoformat(lease["start_date"]),date(year,month,1))
        end=min(_month_anniversary(start,1),date.fromisoformat(lease["end_date"]))
        bill_id=next_id(conn,"bills","BL"); reference=f"MPM-{re.sub(r'[^A-Za-z0-9]','',lease['number'])[:8].upper()}-{year:04d}{month:02d}-{secrets.token_hex(4).upper()}"
        conn.execute("INSERT INTO bills(id,vendor_id,stall_id,type,period,due_date,amount,note,lease_id,rent_start,rent_end,reference_no,created_at,updated_at) VALUES(?,?,?,'Rent',?,?,?,'Automatically issued stall rent',?,?,?,?,?,?)",(bill_id,lease["vendor_id"],stall_id,period,end.isoformat(),round(float(lease["monthly_rate"]),2),lease["id"],start.isoformat(),end.isoformat(),reference,now_str(),now_str()))
        notify_user(conn,lease["user_id"],"bill_posted",f"Your rent bill for Stall {lease['number']} ({start.isoformat()} to {end.isoformat()}) is ready: ₱{float(lease['monthly_rate']):,.2f}, due {end.isoformat()}.","/portal")
    conn.commit(); row=conn.execute("SELECT reference_no FROM bills WHERE lease_id=? AND type='Rent' AND period=?",(lease["id"],period)).fetchone(); conn.close()
    return jsonify({"ok":True,"data":{"reference_no":row["reference_no"]}})


@core_bp.post("/collector/bills/<reference>/cash")
@_roles(CASHIER)
def collector_cash_bill(reference):
    conn=get_db(); bill=_bill_by_reference(conn,reference)
    if not bill:conn.close();return _json_error("Bill not found.",404)
    if bill["payment_status"]=="paid" or bill["status"]=="Paid":conn.close();return _json_error("This bill is already paid.",409)
    if bill["checkout_id"]:
        conn.close(); result,error,status=_verify_bill_payment(reference)
        if error:return _json_error(error,status)
        if result.get("payment_status") in {"paid","pending"}:return _json_error("This bill has an active or successful Maya Checkout. Do not record cash while its online payment is unresolved.",409)
        conn=get_db();bill=_bill_by_reference(conn,reference)
    try:receipt=_record_checkout_success(conn,bill,"Cash",request.market_user["id"])
    except Exception as exc:conn.close();return _json_error(str(exc),409)
    conn.close();return jsonify({"ok":True,"data":{"payment_status":"paid","receipt_no":receipt}})


@core_bp.get("/collector/summary")
@_roles(CASHIER)
def collector_summary():
    day=request.args.get("date") or today_str()
    try:date.fromisoformat(day)
    except ValueError:return _json_error("Choose a valid date.")
    conn=get_db(); uid=request.market_user["id"]
    cash=conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Confirmed' AND method='Cash' AND date=? AND collector_id=(SELECT id FROM collectors WHERE user_id=? AND status='Active')",(day,uid)).fetchone()[0]
    online=conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Confirmed' AND lower(method)<>'cash' AND date=?",(day,)).fetchone()[0]
    unpaid=conn.execute("SELECT COUNT(*) FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id WHERE b.type='Rent' AND bb.payment_status IN ('unpaid','pending','failed')").fetchone()[0]
    conn.close();return jsonify({"ok":True,"data":{"date":day,"cash_on_hand":cash,"online_collections":online,"unpaid_stalls":unpaid}})


@core_bp.get("/collector/bills/<reference>/qr.svg")
@_roles(CASHIER)
def collector_bill_qr(reference):
    try:
        import qrcode
        from qrcode.image.svg import SvgPathImage
        import io as _io
        # Build the QR from this request's host so it follows the collector's
        # current LAN address instead of a stale APP_BASE_URL value.
        base=request.host_url.rstrip("/")
        qr=qrcode.QRCode(box_size=6,border=2);qr.add_data(f"{base}/pay/{quote(reference,safe='')}");qr.make(fit=True)
        image=qr.make_image(image_factory=SvgPathImage); out=_io.BytesIO(); image.save(out)
        return current_app.response_class(out.getvalue(),mimetype="image/svg+xml")
    except ImportError:return _json_error("QR generation is unavailable. Install the project requirements.",503)


@core_bp.post("/bills")
@_roles(ADMIN, LEASING)
def create_bill():
    user, data = request.market_user, _data()
    vendor_id = (data.get("vendorId") or "").strip()
    bill_type = (data.get("type") or "Rent").strip()
    period = (data.get("period") or "").strip()
    due_date = (data.get("dueDate") or "").strip()
    stall_id = (data.get("stallId") or "").strip()
    note = (data.get("note") or "").strip()[:1000]
    try:
        amount = round(float(data.get("amount")), 2)
        date.fromisoformat(due_date)
        if amount <= 0 or len(period) != 7:
            raise ValueError
    except (TypeError, ValueError):
        return _json_error("Enter a positive amount, YYYY-MM billing period, and valid due date.")
    damage_types={"Damage - Stall structure","Damage - Electrical","Damage - Plumbing","Damage - Equipment","Other"}
    if bill_type == "Rent":
        return _json_error("Rent bills are scheduled automatically from the lease start date. Only damage charges can be issued manually.", 409)
    if bill_type not in damage_types:
        return _json_error("Choose a listed damage charge.")
    conn = get_db()
    vendor = conn.execute("SELECT user_id FROM vendors WHERE id=? AND status='Active'", (vendor_id,)).fetchone()
    active_leases = conn.execute("SELECT l.id AS lease_id,l.stall_id,l.monthly_rate,l.start_date,l.end_date,s.number FROM lease_contracts l JOIN stalls s ON s.id=l.stall_id WHERE l.vendor_id=? AND l.status='Active' AND l.end_date>=? ORDER BY s.number", (vendor_id, today_str())).fetchall() if vendor else []
    if stall_id:
        active_leases = [lease for lease in active_leases if lease["stall_id"] == stall_id]
    elif len(active_leases) == 1:
        stall_id = active_leases[0]["stall_id"]
    elif len(active_leases) > 1:
        conn.close(); return _json_error("Select which active leased stall this bill is for.")
    if not vendor or not active_leases:
        conn.close(); return _json_error("A rental bill can be issued only to a vendor with an approved, current stall lease.", 409)
    lease_rate=round(float(active_leases[0]["monthly_rate"]),2)
    lease = active_leases[0]
    if bill_type in damage_types and len(note)<10:
        conn.close(); return _json_error("Damage charges require a note describing the damage and charge.")
    conn.execute("BEGIN IMMEDIATE")
    duplicate = conn.execute("SELECT id FROM bills WHERE vendor_id=? AND stall_id=? AND type=? AND period=?", (vendor_id, stall_id, bill_type, period)).fetchone()
    if duplicate:
        conn.close(); return _json_error("A bill for this type and period already exists.", 409)
    bill_id = next_id(conn, "bills", "BL")
    code = re.sub(r"[^A-Za-z0-9]", "", lease["number"] or "STALL")[:8].upper()
    period_digits = re.sub(r"[^0-9]", "", period or "")[:6]
    reference_no = f"MPM-{code}-{period_digits}-{secrets.token_hex(4).upper()}"
    conn.execute("INSERT INTO bills(id,vendor_id,stall_id,lease_id,type,period,due_date,amount,note,reference_no,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                 (bill_id, vendor_id, stall_id, lease["lease_id"], bill_type, period, due_date, amount, note, reference_no, now_str(), now_str()))
    advance_applied = 0.0
    _audit(conn, user, "create_bill", "Bill", bill_id, f"Created {bill_type} bill for {period}"+(f"; applied {advance_applied:.2f} advance credit" if advance_applied else ""))
    notification_message = f"A {bill_type.lower()} bill of \u20B1{amount:,.2f} is due {due_date}."
    if note:
        notification_message += f" Details from the issuer: {note}"
    notify_user(conn, vendor["user_id"], "bill_posted", notification_message, "/portal")
    conn.commit(); result = dict(conn.execute(_BILL_SELECT + " WHERE b.id=?", (bill_id,)).fetchone()); conn.close()
    return jsonify({"ok": True, "data": result}), 201


@core_bp.post("/advance-payment-requests")
@_roles(VENDOR)
def request_advance_payment():
    user = request.market_user
    lease_id = (request.form.get("leaseId") or "").strip()
    period = (request.form.get("throughPeriod") or "").strip()
    method = (request.form.get("method") or "").strip()
    ref = (request.form.get("reference") or "").strip()
    try:
        year, month = (int(part) for part in period.split("-"))
        if period != f"{year:04d}-{month:02d}": raise ValueError
        requested_end = date(year, month, calendar.monthrange(year, month)[1])
        amount = round(float(request.form.get("amount") or 0), 2)
        if amount <= 0 or method not in {"Cash", "Maya", "Maya Checkout"}:
            raise ValueError
    except (TypeError, ValueError):
        return _json_error("Choose a valid future lease month, positive amount, and Cash or Maya Checkout.")
    conn = get_db()
    vendor = _vendor_for_user(conn, user)
    lease = conn.execute(
        "SELECT l.*,s.number AS stall_number FROM lease_contracts l JOIN stalls s ON s.id=l.stall_id WHERE l.id=? AND l.vendor_id=? AND l.status='Active'",
        (lease_id, vendor["id"] if vendor else ""),
    ).fetchone()
    if not vendor or not lease or lease["end_date"] < today_str():
        conn.close(); return _json_error("An active lease is required to request advance rent.", 409)
    current_period = today_str()[:7]
    lease_last_period = lease["end_date"][:7]
    if period <= current_period or period > lease_last_period or requested_end < date.fromisoformat(lease["start_date"]):
        conn.close(); return _json_error("Choose a future billing month within your current lease term.", 409)
    proof = request.files.get("proof")
    proof_path = None
    proof_extension = None
    if proof and proof.filename:
        proof_extension = os.path.splitext(secure_filename(proof.filename))[1].lower()
        if proof_extension not in {".pdf", ".png", ".jpg", ".jpeg", ".webp"}:
            conn.close(); return _json_error("Payment proof must be a PDF or image file.")
    conn.execute("BEGIN IMMEDIATE")
    pending_request = conn.execute("SELECT 1 FROM payments WHERE vendor_id=? AND lease_id=? AND bill_id IS NULL AND status='Pending' LIMIT 1", (vendor["id"], lease["id"])).fetchone()
    if pending_request:
        conn.close(); return _json_error("An advance payment request for this lease is already awaiting Collector confirmation.", 409)
    limit = _advance_payment_limit(conn, vendor["id"], lease, period)
    if amount > limit:
        conn.close(); return _json_error(f"Advance amount exceeds the remaining eligible rent through {period} (maximum ₱{limit:,.2f}).", 409)
    if proof and proof.filename:
        proof_path = secrets.token_hex(12) + proof_extension
        os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
        proof.save(os.path.join(current_app.config["UPLOAD_FOLDER"], proof_path))
    payment_id = next_id(conn, "payments", "PAY")
    if method in {"Maya", "Maya Checkout"}:
        ref = f"MPM-ADV-{payment_id}"
        method = "Maya Checkout"
    conn.execute(
        "INSERT INTO payments(id,bill_id,vendor_id,lease_id,amount,method,ref,date,time,status,proof_file,cash_tendered,advance_period,created_at) "
        "VALUES(?,NULL,?,?,?,?,?,?,?,'Pending',?,?,?,?)",
        (payment_id, vendor["id"], lease["id"], amount, method, ref or None, today_str(), datetime.now().strftime("%I:%M %p"), proof_path, amount if method == "Cash" else 0, period, now_str()),
    )
    message = f"{vendor['name']} submitted a {method.lower()} advance rent payment request of ₱{amount:,.2f} through {period} for Stall {lease['stall_number']}."
    notify_role(conn, CASHIER, "payment_confirmation_needed", message, "/portal")
    _audit(conn, user, "request_advance_payment", "Payment", payment_id, f"{method} advance rent through {period}; amount ₱{amount:.2f}")
    conn.commit(); result = dict(conn.execute(_PAYMENT_SELECT + " WHERE p.id=?", (payment_id,)).fetchone()); conn.close()
    return jsonify({"ok": True, "data": result}), 201


@core_bp.post("/advance-payment-requests/<payment_id>/checkout")
@_roles(VENDOR)
def create_advance_checkout(payment_id):
    user=request.market_user;conn=get_db();vendor=_vendor_for_user(conn,user)
    payment=conn.execute("SELECT * FROM payments WHERE id=? AND vendor_id=? AND bill_id IS NULL AND lease_id IS NOT NULL AND method='Maya Checkout'",(payment_id,vendor["id"] if vendor else "")).fetchone()
    if not payment or payment["status"]!="Pending":conn.close();return _json_error("Pending Maya advance request not found.",404)
    if payment["checkout_id"]:conn.close();return _json_error("A Maya checkout was already created for this advance request.",409)
    base=request.host_url.rstrip("/")
    return_url=f"{base}/portal?view=billing"
    try:checkout=maya_adapter.create_checkout(payment["ref"],float(payment["amount"]),return_url)
    except maya_adapter.MayaError as exc:
        conn.execute("UPDATE payments SET status='Rejected' WHERE id=? AND status='Pending'",(payment_id,));conn.commit();conn.close();return _json_error(str(exc),503)
    checkout_id=checkout.get("checkoutId") or checkout.get("id");redirect_url=checkout.get("redirectUrl")
    if not checkout_id or not redirect_url:conn.execute("UPDATE payments SET status='Rejected' WHERE id=? AND status='Pending'",(payment_id,));conn.commit();conn.close();return _json_error("Maya did not return a checkout link. Try again.",502)
    conn.execute("UPDATE payments SET checkout_id=? WHERE id=? AND status='Pending'",(checkout_id,payment_id));conn.commit();conn.close()
    return jsonify({"ok":True,"data":{"checkout_id":checkout_id,"redirect_url":redirect_url}})


@core_bp.post("/advance-payment-requests/<payment_id>/verify")
@_roles(VENDOR,CASHIER)
def verify_advance_checkout(payment_id):
    user=request.market_user;conn=get_db()
    payment=conn.execute(
        "SELECT p.*,v.user_id AS vendor_user_id,u.name AS vendor_name,l.status AS lease_status,l.end_date AS lease_end "
        "FROM payments p JOIN vendors v ON v.id=p.vendor_id JOIN users u ON u.id=v.user_id "
        "LEFT JOIN lease_contracts l ON l.id=p.lease_id "
        "WHERE p.id=? AND p.bill_id IS NULL AND p.lease_id IS NOT NULL AND p.method='Maya Checkout'",
        (payment_id,),
    ).fetchone()
    if not payment:conn.close();return _json_error("Maya advance request not found.",404)
    if user["role"]==VENDOR and payment["vendor_user_id"]!=user["id"]:conn.close();return _json_error("Payment request not found.",404)
    if payment["status"]=="Confirmed":
        receipt=conn.execute("SELECT receipt_no FROM receipt_details WHERE payment_id=?",(payment_id,)).fetchone();conn.close();return jsonify({"ok":True,"data":{"payment_status":"paid","receipt_no":receipt["receipt_no"] if receipt else None}})
    if payment["status"]!="Pending" or not payment["checkout_id"]:conn.close();return jsonify({"ok":True,"data":{"payment_status":"pending"}})
    conn.close()
    try:result=maya_adapter.get_checkout_status(payment["checkout_id"])
    except maya_adapter.MayaError as exc:return _json_error(str(exc),502)
    payload = _maya_success_payload(result, payment["ref"])
    amount_value, currency = _maya_amount_and_currency(payload)
    status = payload.get("paymentStatus") or payload.get("status")
    response_ref = payload.get("requestReferenceNumber")
    if response_ref and response_ref!=payment["ref"]:return _json_error("Maya returned a different advance payment reference.",409)
    failed={"PAYMENT_FAILED","PAYMENT_EXPIRED","PAYMENT_CANCELLED","CHECKOUT_FAILED","CHECKOUT_EXPIRED","CHECKOUT_CANCELLED"}
    if status in failed:
        conn=get_db();conn.execute("UPDATE payments SET status='Rejected' WHERE id=? AND status='Pending'",(payment_id,));conn.commit();conn.close();return jsonify({"ok":True,"data":{"payment_status":"failed"}})
    if status!="PAYMENT_SUCCESS":return jsonify({"ok":True,"data":{"payment_status":"pending"}})
    actual_amount = _maya_decimal_amount(amount_value)
    expected_amount = _maya_decimal_amount(payment["amount"])
    matches = actual_amount is not None and expected_amount is not None and actual_amount == expected_amount
    if actual_amount is None:
        logger.warning("Maya advance success amount unreadable; response shape=%s", _maya_shape_for_log(result))
    if currency!="PHP" or not matches:return _json_error("Maya confirmed a different amount or currency. Advance credit was not added.",409)
    conn=get_db();conn.execute("BEGIN IMMEDIATE")
    current=conn.execute("SELECT * FROM payments WHERE id=? AND status='Pending'",(payment_id,)).fetchone()
    if not current:
        conn.close();return jsonify({"ok":True,"data":{"payment_status":"paid"}})
    lease=conn.execute("SELECT * FROM lease_contracts WHERE id=? AND vendor_id=? AND status='Active'",(current["lease_id"],current["vendor_id"])).fetchone()
    if not lease or lease["end_date"]<today_str():conn.rollback();conn.close();return _json_error("The lease ended before this advance payment could be confirmed.",409)
    limit=_advance_payment_limit(conn,current["vendor_id"],lease,current["advance_period"],exclude_payment_id=payment_id)
    if current["amount"]>limit:conn.rollback();conn.close();return _json_error("The advance amount exceeds the eligible unbilled rent.",409)
    credit_id=next_id(conn,"vendor_advance_credits","VAC")
    conn.execute("INSERT INTO vendor_advance_credits(id,payment_id,vendor_id,lease_id,through_period,amount,created_at) VALUES(?,?,?,?,?,?,?)",(credit_id,payment_id,current["vendor_id"],lease["id"],current["advance_period"],current["amount"],now_str()))
    _apply_advance_credits_to_open_bills(conn,current["vendor_id"],lease["id"],lease["stall_id"])
    receipt_id=next_id(conn,"receipts","RCP");confirmed_date=today_str();receipt_no=f"OR-{confirmed_date[:4]}-{int(receipt_id.split('-')[-1]):04d}"
    conn.execute("INSERT INTO receipts(id,payment_id,date,time,created_at) VALUES(?,?,?,?,?)",(receipt_id,payment_id,confirmed_date,datetime.now().strftime("%I:%M %p"),now_str()))
    conn.execute("UPDATE payments SET status='Confirmed',date=?,time=? WHERE id=?",(confirmed_date,datetime.now().strftime("%I:%M %p"),payment_id))
    auditlog(conn,None,"Maya","confirm_advance_payment","Payment",payment_id,f"Maya confirmed advance rent through {current['advance_period']}; receipt {receipt_no}")
    notify_user(conn,payment["vendor_user_id"],"payment_confirmed",f"Maya confirmed your advance rent payment of ₱{current['amount']:,.2f}. Receipt {receipt_no} is ready in Payment history.","/portal")
    notify_role(conn,CASHIER,"payment_received",f"{payment['vendor_name']} paid ₱{current['amount']:,.2f} via Maya Checkout for Advance Rent ({current['advance_period']}). Receipt {receipt_no}.","/portal")
    conn.commit();conn.close();return jsonify({"ok":True,"data":{"payment_status":"paid","receipt_no":receipt_no}})


@core_bp.get("/advance-payment-limit")
@_roles(VENDOR)
def advance_payment_limit():
    user = request.market_user
    lease_id = (request.args.get("leaseId") or "").strip()
    period = (request.args.get("throughPeriod") or "").strip()
    try:
        year, month = (int(part) for part in period.split("-"))
        if period != f"{year:04d}-{month:02d}": raise ValueError
        date(year, month, 1)
    except (TypeError, ValueError):
        return _json_error("Choose a valid future lease month.")
    conn = get_db(); vendor = _vendor_for_user(conn, user)
    lease = conn.execute("SELECT * FROM lease_contracts WHERE id=? AND vendor_id=? AND status='Active'", (lease_id, vendor["id"] if vendor else "")).fetchone()
    if not vendor or not lease or period <= today_str()[:7] or period > lease["end_date"][:7]:
        conn.close(); return _json_error("Choose a future month inside an active lease.", 409)
    limit = _advance_payment_limit(conn, vendor["id"], lease, period)
    conn.close()
    return jsonify({"ok": True, "data": {"limit": limit}})


@core_bp.get("/advance-payment-credits")
@_roles(VENDOR)
def advance_payment_credits():
    user = request.market_user; conn = get_db(); vendor = _vendor_for_user(conn, user)
    if not vendor:
        conn.close(); return jsonify({"ok": True, "data": {"balance": 0, "credits": []}})
    rows = conn.execute(
        "SELECT c.credit_id AS id,c.through_period,c.amount,c.remaining,c.created_at,s.number AS stall_number "
        "FROM advance_credit_balances c JOIN lease_contracts l ON l.id=c.lease_id JOIN stalls s ON s.id=l.stall_id "
        "WHERE c.vendor_id=? ORDER BY c.created_at DESC",
        (vendor["id"],),
    ).fetchall()
    credits = [dict(row) for row in rows]
    conn.close()
    return jsonify({"ok": True, "data": {"balance": round(sum(float(row["remaining"]) for row in credits), 2), "credits": credits}})


@core_bp.get("/payments")
@_roles(*ALL_STAFF, VENDOR)
def list_payments():
    user = request.market_user
    conn = get_db()
    query = _PAYMENT_SELECT
    params = ()
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        query += " WHERE p.vendor_id=?"; params = (vendor["id"],) if vendor else ("",)
    rows = conn.execute(query + " ORDER BY p.date DESC,p.created_at DESC", params).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


@core_bp.post("/payments")
@_roles(CASHIER, VENDOR)
def record_payment():
    user = request.market_user
    if user["role"] == VENDOR:
        conn = get_db()
        vendor = _vendor_for_user(conn, user)
        bill_id = (request.form.get("billId") or "").strip()
        method = (request.form.get("method") or "").strip()
        ref = (request.form.get("reference") or "").strip()
        try:
            amount = round(float(request.form.get("amount") or 0), 2)
            if amount <= 0 or method != "Cash":
                raise ValueError
        except (TypeError, ValueError):
            conn.close(); return _json_error("Enter a positive amount and choose Cash (or use Pay with Maya in the bill ledger).")
        if not vendor:
            conn.close(); return _json_error("Vendor profile not found.", 404)
        bill = conn.execute(_BILL_SELECT + " WHERE b.id=? AND b.vendor_id=?", (bill_id, vendor["id"])).fetchone()
        if not bill:
            conn.close(); return _json_error("That bill was not found in your account.", 404)
        if conn.execute("SELECT 1 FROM payments WHERE bill_id=? AND status='Pending' LIMIT 1",(bill_id,)).fetchone():
            conn.close(); return _json_error("A payment request for this bill is already awaiting collector confirmation.",409)
        reserved = conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE bill_id=? AND status='Pending'", (bill_id,)).fetchone()[0]
        available_balance = round(bill["amount"] - bill["paid"] - reserved, 2)
        if available_balance <= 0:
            conn.close(); return _json_error(f"The maximum amount available to submit is ₱{max(available_balance,0):,.2f}.", 409)
        cash_tendered = amount
        amount = min(amount, available_balance)
        proof = request.files.get("proof")
        proof_path = None
        if proof and proof.filename:
            extension = os.path.splitext(secure_filename(proof.filename))[1].lower()
            if extension not in {".pdf", ".png", ".jpg", ".jpeg", ".webp"}:
                conn.close(); return _json_error("Payment proof must be a PDF or image file.")
            proof_path = secrets.token_hex(12) + extension
            upload_dir = current_app.config["UPLOAD_FOLDER"]
            os.makedirs(upload_dir, exist_ok=True)
            proof.save(os.path.join(upload_dir, proof_path))
        payment_id = next_id(conn, "payments", "PAY")
        conn.execute(
            "INSERT INTO payments(id,bill_id,vendor_id,lease_id,amount,method,ref,date,time,status,proof_file,cash_tendered,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,'Pending',?,?,?)",
            (payment_id, bill_id, vendor["id"], bill["lease_id"], amount, "Cash", ref or None, today_str(),
             datetime.now().strftime("%I:%M %p"), proof_path, cash_tendered, now_str()),
        )
        _audit(conn, user, "submit_payment", "Payment", payment_id, f"Submitted cash payment request for {bill_id}")
        cash_note = f" Tendered {cash_tendered:.2f}; possible change {max(0, cash_tendered-amount):.2f}."
        notify_role(conn, CASHIER, "payment_confirmation_needed", f"{vendor['name']} submitted a cash payment for bill {bill_id}.{cash_note}", "/portal")
        conn.commit()
        payment = dict(conn.execute(_PAYMENT_SELECT + " WHERE p.id=?", (payment_id,)).fetchone())
        conn.close()
        return jsonify({"ok": True, "data": payment}), 201

    data = _data()
    bill_id = (data.get("billId") or "").strip()
    method = (data.get("method") or "Cash").strip()
    ref = (data.get("reference") or "").strip()
    try:
        amount = round(float(data.get("amount")), 2)
        date_value = (data.get("date") or today_str()).strip()
        date.fromisoformat(date_value)
        if amount <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return _json_error("Enter a positive payment amount and a valid date.")
    if method not in {"Cash", "Maya", "Maya Checkout"}:
        return _json_error("Choose Cash or Maya Checkout.")
    if method == "Maya":
        method = "Maya Checkout"
    conn = get_db()
    bill = conn.execute(_BILL_SELECT + " WHERE b.id=?", (bill_id,)).fetchone()
    if not bill:
        conn.close(); return _json_error("Bill not found.", 404)
    if method=="Cash" and bill["type"]=="Rent" and bill["checkout_id"]:
        conn.close(); result,error,status=_verify_bill_payment(bill["reference_no"])
        if error:return _json_error(error,status)
        if result.get("payment_status") in {"pending","paid"}:return _json_error("This bill has an active or successful Maya Checkout. Do not record cash while its online payment is unresolved.",409)
        conn=get_db(); bill=conn.execute(_BILL_SELECT + " WHERE b.id=?",(bill_id,)).fetchone()
        if not bill:conn.close();return _json_error("Bill not found.",404)
    balance = round(bill["amount"] - bill["paid"], 2)
    if amount > balance:
        conn.close(); return _json_error(f"Payment exceeds the remaining balance of ₱{balance:,.2f}.", 409)
    collector = conn.execute("SELECT id FROM collectors WHERE user_id=? AND status='Active'", (user["id"],)).fetchone()
    collector_id = collector["id"] if collector else None
    payment_id = next_id(conn, "payments", "PAY")
    new_paid = round(bill["paid"] + amount, 2)
    new_status = "Paid" if new_paid >= bill["amount"] else "Partially Paid"
    timestamp = now_str()
    conn.execute(
        "INSERT INTO payments(id,bill_id,vendor_id,collector_id,lease_id,amount,method,ref,date,time,status,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,'Confirmed',?)",
        (payment_id, bill_id, bill["vendor_id"], collector_id, bill["lease_id"], amount, method, ref or None,
         date_value, datetime.now().strftime("%I:%M %p"), timestamp),
    )
    receipt_id = next_id(conn, "receipts", "RCP")
    year = date_value[:4]
    receipt_no = f"OR-{year}-{int(receipt_id.split('-')[-1]):04d}"
    conn.execute(
        "INSERT INTO receipts(id,payment_id,date,time,created_at) VALUES(?,?,?,?,?)",
        (receipt_id, payment_id, date_value, datetime.now().strftime("%I:%M %p"), timestamp),
    )
    conn.execute("UPDATE bills SET updated_at=? WHERE id=?", (timestamp, bill_id))
    _audit(conn, user, "record_payment", "Payment", payment_id, f"{method} payment ₱{amount:.2f} against {bill_id}")
    notify_user(conn, bill["user_id"], "payment_received", f"Payment of ₱{amount:,.2f} recorded for {bill['type']} ({bill['period']}). Receipt {receipt_no}.", "/portal")
    notify_role(conn, CASHIER, "payment_received", f"{method} payment of ₱{amount:,.2f} recorded for {bill['vendor_name']} ({bill['type']}, {bill['period']}). Receipt {receipt_no}.", "/portal")
    conn.commit()
    payment = dict(conn.execute(_PAYMENT_SELECT + " WHERE p.id=?", (payment_id,)).fetchone())
    conn.close()
    return jsonify({"ok": True, "data": payment}), 201


@core_bp.post("/payments/<payment_id>/confirm")
@_roles(CASHIER)
def confirm_vendor_payment(payment_id):
    user = request.market_user
    precheck = get_db()
    maya_cash = precheck.execute(
        "SELECT p.method,b.reference_no,b.checkout_id FROM payments p JOIN bills b ON b.id=p.bill_id WHERE p.id=? AND p.status='Pending'",
        (payment_id,),
    ).fetchone()
    precheck.close()
    if maya_cash and maya_cash["method"] == "Cash" and maya_cash["checkout_id"]:
        result,error,status=_verify_bill_payment(maya_cash["reference_no"])
        if error:return _json_error(error,status)
        if result.get("payment_status") in {"pending","paid"}:
            return _json_error("This bill has an active or successful Maya Checkout. Do not confirm cash while its online payment is unresolved.",409)
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    payment = conn.execute(
        "SELECT p.*,b.amount AS bill_amount,bb.paid AS bill_paid,b.period AS bill_period,b.type AS bill_type,"
        "u.name AS vendor_name,v.user_id,COALESCE(s.number,ps.number) AS stall_number "
        "FROM payments p LEFT JOIN bills b ON b.id=p.bill_id LEFT JOIN bill_balances bb ON bb.bill_id=b.id "
        "JOIN vendors v ON v.id=p.vendor_id JOIN users u ON u.id=v.user_id "
        "LEFT JOIN stalls s ON s.id=b.stall_id LEFT JOIN lease_contracts pl ON pl.id=p.lease_id LEFT JOIN stalls ps ON ps.id=pl.stall_id WHERE p.id=?",
        (payment_id,),
    ).fetchone()
    if not payment or payment["status"] != "Pending":
        conn.close(); return _json_error("Pending payment request not found.", 404)
    if not payment["bill_id"] and payment["lease_id"]:
        lease = conn.execute("SELECT * FROM lease_contracts WHERE id=? AND vendor_id=? AND status='Active'", (payment["lease_id"], payment["vendor_id"])).fetchone()
        if not lease or lease["end_date"] < today_str():
            conn.close(); return _json_error("The lease ended before this advance payment could be confirmed.", 409)
        limit = _advance_payment_limit(conn, payment["vendor_id"], lease, payment["advance_period"], exclude_payment_id=payment_id)
        if payment["amount"] > limit:
            conn.close(); return _json_error(f"This advance request now exceeds the eligible unbilled lease rent (maximum ₱{limit:,.2f}). Review the vendor's bills before confirming.", 409)
        credit_id = next_id(conn, "vendor_advance_credits", "VAC")
        conn.execute(
            "INSERT INTO vendor_advance_credits(id,payment_id,vendor_id,lease_id,through_period,amount,created_at) VALUES(?,?,?,?,?,?,?)",
            (credit_id, payment_id, payment["vendor_id"], lease["id"], payment["advance_period"], payment["amount"], now_str()),
        )
        _apply_advance_credits_to_open_bills(conn, payment["vendor_id"], lease["id"], lease["stall_id"])
        collector = conn.execute("SELECT id FROM collectors WHERE user_id=? AND status='Active'", (user["id"],)).fetchone()
        confirmed_date, confirmed_time = today_str(), datetime.now().strftime("%I:%M %p")
        receipt_id = next_id(conn, "receipts", "RCP")
        receipt_no = f"OR-{confirmed_date[:4]}-{int(receipt_id.split('-')[-1]):04d}"
        conn.execute(
            "INSERT INTO receipts(id,payment_id,date,time,created_at) VALUES(?,?,?,?,?)",
            (receipt_id, payment_id, confirmed_date, confirmed_time, now_str()),
        )
        conn.execute("UPDATE payments SET status='Confirmed',collector_id=?,date=?,time=? WHERE id=?", (collector["id"] if collector else None, confirmed_date, confirmed_time, payment_id))
        _audit(conn,user,"confirm_advance_payment","Payment",payment_id,f"Confirmed ₱{payment['amount']:.2f} advance rent through {payment['advance_period']}")
        notify_user(conn,payment["user_id"],"payment_confirmed",f"Your advance rent payment of ₱{payment['amount']:,.2f} was confirmed. Receipt {receipt_no} is ready in Payment history.","/portal")
        conn.commit(); result=dict(conn.execute(_PAYMENT_SELECT + " WHERE p.id=?",(payment_id,)).fetchone()); conn.close()
        return jsonify({"ok":True,"data":result})
    if payment["method"] == "Cash" and payment["amount"] > round(payment["bill_amount"] - payment["bill_paid"], 2):
        conn.close(); return _json_error("Cash cannot exceed the selected bill's remaining balance.", 409)
    collector = conn.execute("SELECT id FROM collectors WHERE user_id=? AND status='Active'", (user["id"],)).fetchone()
    confirmed_date = today_str()
    confirmed_time = datetime.now().strftime("%I:%M %p")
    timestamp = now_str()
    conn.execute(
        "UPDATE payments SET status='Confirmed',collector_id=?,date=?,time=? WHERE id=?",
        (collector["id"] if collector else None, confirmed_date, confirmed_time, payment_id),
    )
    new_paid = round(float(payment["bill_paid"] or 0) + float(payment["amount"]), 2)
    conn.execute("UPDATE bills SET updated_at=? WHERE id=?", (timestamp, payment["bill_id"]))
    receipt_id = next_id(conn, "receipts", "RCP")
    receipt_no = f"OR-{confirmed_date[:4]}-{int(receipt_id.split('-')[-1]):04d}"
    conn.execute(
        "INSERT INTO receipts(id,payment_id,date,time,created_at) VALUES(?,?,?,?,?)",
        (receipt_id, payment_id, confirmed_date, confirmed_time, timestamp),
    )
    _audit(conn, user, "confirm_payment", "Payment", payment_id, f"Confirmed payment; issued receipt {receipt_no}")
    notify_user(conn, payment["user_id"], "payment_confirmed", f"Your {payment['method'].lower()} payment was confirmed. Receipt {receipt_no} is ready in Payment history.", "/portal")
    conn.commit()
    result = dict(conn.execute(_PAYMENT_SELECT + " WHERE p.id=?", (payment_id,)).fetchone())
    conn.close()
    return jsonify({"ok": True, "data": result})


@core_bp.post("/payments/<payment_id>/reject")
@_roles(CASHIER)
def reject_vendor_payment(payment_id):
    user, data = request.market_user, _data()
    note = (data.get("note") or "Payment could not be verified.").strip()
    conn = get_db()
    payment = conn.execute("SELECT p.status,p.vendor_id,v.user_id FROM payments p JOIN vendors v ON v.id=p.vendor_id WHERE p.id=?", (payment_id,)).fetchone()
    if not payment or payment["status"] != "Pending":
        conn.close(); return _json_error("Pending payment request not found.", 404)
    conn.execute("UPDATE payments SET status='Rejected' WHERE id=?", (payment_id,))
    _audit(conn, user, "reject_payment", "Payment", payment_id, note)
    notify_user(conn, payment["user_id"], "payment_rejected", "Your payment request was not confirmed: " + note, "/portal")
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.get("/payments/<payment_id>/proof")
@_roles(ADMIN, CASHIER, VENDOR)
def payment_proof(payment_id):
    user = request.market_user
    conn = get_db()
    row = conn.execute("SELECT vendor_id,proof_file FROM payments WHERE id=?", (payment_id,)).fetchone()
    if not row or not row["proof_file"]:
        conn.close(); return _json_error("Payment proof not found.", 404)
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        if not vendor or vendor["id"] != row["vendor_id"]:
            conn.close(); return _json_error("You cannot access this payment proof.", 403)
    path = row["proof_file"]
    conn.close()
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], path, as_attachment=False)


@core_bp.get("/reports")
@_roles(*ALL_STAFF)
def reports():
    user, conn = request.market_user, get_db()
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    where = "WHERE p.status='Confirmed'"
    params = []
    if user["role"] == CASHIER:
        collector = conn.execute("SELECT id FROM collectors WHERE user_id=? AND status='Active'", (user["id"],)).fetchone()
        where += " AND (p.collector_id=? OR (p.collector_id IS NULL AND lower(p.method)<>'cash'))"
        params.append(collector["id"] if collector else "")
    if start:
        where += " AND p.date>=?"; params.append(start)
    if end:
        where += " AND p.date<=?"; params.append(end)
    totals = conn.execute(
        "SELECT COUNT(*) AS count,COALESCE(SUM(p.amount),0) AS total," 
        "COALESCE(SUM(CASE WHEN p.method='Cash' THEN p.amount ELSE 0 END),0) AS cash," 
        "COALESCE(SUM(CASE WHEN p.method<>'Cash' THEN p.amount ELSE 0 END),0) AS non_cash "
        "FROM payments p " + where, params,
    ).fetchone()
    by_day = conn.execute(
        "SELECT p.date,COUNT(*) AS transactions,SUM(p.amount) AS total FROM payments p " + where + " GROUP BY p.date ORDER BY p.date DESC",
        params,
    ).fetchall()
    balance = conn.execute("SELECT COALESCE(SUM(bb.balance),0) FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id WHERE bb.status IN ('Unpaid','Partially Paid','Overdue')").fetchone()[0]
    def collection_group(group_expr, alias):
        return [dict(row) for row in conn.execute(
            "SELECT " + group_expr + " AS " + alias + ",COUNT(*) AS transactions,COALESCE(SUM(p.amount),0) AS total "
            "FROM payments p " + where + " GROUP BY " + group_expr + " ORDER BY " + alias + " DESC", params
        ).fetchall()]
    result = {"period": {"from": start, "to": end}, "transactions": totals["count"], "total": totals["total"], "cash": totals["cash"], "nonCash": totals["non_cash"], "outstandingBalance": balance,
              "byDay": [dict(row) for row in by_day],
              "byWeek": collection_group("strftime('%Y-W%W',p.date)", "week"),
              "byMonth": collection_group("strftime('%Y-%m',p.date)", "month"),
              "byYear": collection_group("strftime('%Y',p.date)", "year"),
              "allTimeTotal": conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Confirmed'" + (" AND (collector_id=? OR (collector_id IS NULL AND lower(method)<>'cash'))" if user["role"] == CASHIER else ""), ([params[0]] if user["role"] == CASHIER else [])).fetchone()[0]}
    if user["role"] in (ADMIN, LEASING):
        result["occupancy"] = conn.execute("SELECT status,COUNT(*) AS count FROM stalls GROUP BY status ORDER BY status").fetchall()
        result["occupancy"] = [dict(row) for row in result["occupancy"]]
        result["vendorCount"] = conn.execute("SELECT COUNT(*) FROM vendors WHERE status='Active'").fetchone()[0]
        result["applications"] = [dict(row) for row in conn.execute("SELECT status,COUNT(*) AS count FROM stall_applications GROUP BY status ORDER BY status").fetchall()]
        lease_status = "CASE WHEN status='Active' AND end_date<? THEN 'Expired' ELSE status END"
        result["leases"] = [dict(row) for row in conn.execute("SELECT " + lease_status + " AS status,COUNT(*) AS count FROM lease_contracts GROUP BY " + lease_status, (today_str(), today_str())).fetchall()]
        result["vendors"] = [dict(row) for row in conn.execute("SELECT status,COUNT(*) AS count FROM vendors GROUP BY status ORDER BY status").fetchall()]
        result["overdueBills"] = conn.execute("SELECT COUNT(*) AS count,COALESCE(SUM(bb.balance),0) AS balance FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id WHERE b.due_date<? AND bb.paid<b.amount", (today_str(),)).fetchone()
        result["overdueBills"] = dict(result["overdueBills"])
    conn.close()
    return jsonify({"ok": True, "data": result})


@core_bp.get("/reports/export.csv")
@_roles(*ALL_STAFF)
def export_reports():
    user, conn = request.market_user, get_db()
    kind = (request.args.get("kind") or "collections").strip()
    start = (request.args.get("from") or "").strip()
    end = (request.args.get("to") or "").strip()
    exports = {
        "collections": (
            "SELECT p.date,p.id AS payment_id,rd.receipt_no,u.name AS vendor,"
            "COALESCE(bs.number,ls.number,'') AS stall_no,"
            "COALESCE(b.type,CASE WHEN p.bill_id IS NULL AND p.lease_id IS NOT NULL THEN 'Advance Rent' ELSE 'Payment' END) AS type,"
            "p.amount,p.method,p.ref,p.status,p.collector_id "
            "FROM payments p JOIN vendors v ON v.id=p.vendor_id JOIN users u ON u.id=v.user_id "
            "LEFT JOIN bills b ON b.id=p.bill_id LEFT JOIN stalls bs ON bs.id=b.stall_id "
            "LEFT JOIN lease_contracts lc ON lc.id=p.lease_id LEFT JOIN stalls ls ON ls.id=lc.stall_id "
            "LEFT JOIN receipt_details rd ON rd.payment_id=p.id WHERE p.status='Confirmed'",
            ["Date", "Payment ID", "Receipt", "Vendor", "Stall", "Type", "Amount", "Method", "Reference", "Status", "Collector ID"],
        ),
        "occupancy": (
            "SELECT s.number,sec.name AS section,s.length,s.width,s.rate,s.status,occ.vendor_name "
            "FROM stalls s JOIN sections sec ON sec.id=s.section_id LEFT JOIN stall_occupancy occ ON occ.stall_id=s.id "
            "ORDER BY sec.name,s.number",
            ["Stall", "Section", "Length", "Width", "Monthly Rate", "Status", "Vendor"],
        ),
        "vendors": (
            "SELECT v.id,u.name,v.shop_type,u.contact,u.email,v.status,st.number AS stall_number,lc.start_date,lc.end_date "
            "FROM vendors v JOIN users u ON u.id=v.user_id "
            "LEFT JOIN lease_contracts lc ON lc.vendor_id=v.id AND lc.status='Active' "
            "LEFT JOIN stalls st ON st.id=lc.stall_id ORDER BY u.name",
            ["Vendor ID", "Name", "Business Type", "Contact", "Email", "Status", "Stall", "Lease Start", "Lease End"],
        ),
        "applications": (
            "SELECT a.id,u.name AS vendor,a.business_name,a.shop_type,s.number AS preferred_stall,a.status,a.submitted_at,a.reviewed_at,a.review_note "
            "FROM stall_applications a JOIN vendors v ON v.id=a.vendor_id JOIN users u ON u.id=v.user_id "
            "LEFT JOIN stalls s ON s.id=a.preferred_stall_id ORDER BY a.submitted_at DESC",
            ["Application", "Vendor", "Business", "Business Type", "Preferred Stall", "Status", "Submitted", "Reviewed", "Review Note"],
        ),
        "leases": (
            "SELECT l.id,u.name AS vendor,s.number AS stall,l.start_date,l.end_date,l.monthly_rate,"
            "CASE WHEN l.status='Active' AND l.end_date<date('now','localtime') THEN 'Expired' ELSE l.status END AS status,l.rental_terms "
            "FROM lease_contracts l JOIN vendors v ON v.id=l.vendor_id JOIN users u ON u.id=v.user_id "
            "JOIN stalls s ON s.id=l.stall_id ORDER BY l.end_date DESC",
            ["Lease", "Vendor", "Stall", "Start", "End", "Monthly Rate", "Status", "Rental Terms"],
        ),
        "overdue": (
            "SELECT b.id,u.name AS vendor,s.number AS stall,b.type,b.period,b.due_date,b.amount,bb.paid,bb.balance "
            "FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id "
            "JOIN vendors v ON v.id=b.vendor_id JOIN users u ON u.id=v.user_id "
            "LEFT JOIN stalls s ON s.id=b.stall_id "
            "WHERE b.due_date<date('now','localtime') AND bb.paid<b.amount ORDER BY b.due_date",
            ["Bill", "Vendor", "Stall", "Type", "Period", "Due Date", "Amount", "Paid", "Balance"],
        ),
    }
    if kind not in exports:
        conn.close(); return _json_error("Choose a supported report type.")
    if kind != "collections" and user["role"] not in (ADMIN, LEASING):
        conn.close(); return _json_error("This report is available to administrators and leasing officers only.", 403)
    query, headers = exports[kind]
    params = []
    if kind == "collections":
        if user["role"] == CASHIER:
            collector = conn.execute("SELECT id FROM collectors WHERE user_id=? AND status='Active'", (user["id"],)).fetchone()
            query += " AND (p.collector_id=? OR (p.collector_id IS NULL AND lower(p.method)<>'cash'))"; params.append(collector["id"] if collector else "")
        if start: query += " AND p.date>=?"; params.append(start)
        if end: query += " AND p.date<=?"; params.append(end)
        query += " ORDER BY p.date,p.id"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerows([tuple(row) for row in rows])
    return current_app.response_class(stream.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=market-" + kind + ".csv"})


@core_bp.get("/maintenance/backup")
@_roles(ADMIN)
def download_database_backup():
    """Download a consistent native SQLite snapshot and the stored upload files."""
    import tempfile
    source = get_db()
    snapshot_file = tempfile.NamedTemporaryFile(prefix="market-backup-", suffix=".sqlite3", delete=False)
    snapshot_path = snapshot_file.name
    snapshot_file.close()
    destination = sqlite3.connect(snapshot_path)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    payload = io.BytesIO()
    try:
        with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot_path, "market-backup.sqlite3")
            upload_dir = current_app.config["UPLOAD_FOLDER"]
            if os.path.isdir(upload_dir):
                with os.scandir(upload_dir) as entries:
                    for entry in entries:
                        if entry.is_file(follow_symlinks=False):
                            archive.write(entry.path, "uploads/" + os.path.basename(entry.name))
    finally:
        try:
            os.remove(snapshot_path)
        except OSError:
            pass
    return current_app.response_class(payload.getvalue(), mimetype="application/zip", headers={"Content-Disposition": "attachment; filename=market-backup.zip"})


@core_bp.get("/users")
@_roles(ADMIN, LEASING)
def list_users():
    conn = get_db()
    query = ("SELECT u.id,u.name,u.username,u.email,u.role,u.contact,u.address,u.status,"
             "COALESCE(u.is_archived,0) AS is_archived,u.created_at,"
             "d.user_id AS has_documents,(SELECT c.position FROM collectors c WHERE c.user_id=u.id ORDER BY c.created_at DESC LIMIT 1) AS collector_position,"
             "(SELECT c.id FROM collectors c WHERE c.user_id=u.id ORDER BY c.created_at DESC LIMIT 1) AS collector_id "
             "FROM users u LEFT JOIN staff_account_documents d ON d.user_id=u.id")
    params = ()
    if request.market_user["role"] == LEASING:
        query += " WHERE u.role='collector'"
    rows = conn.execute(query + " ORDER BY u.name", params).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [{**dict(row), "is_archived": bool(row["is_archived"]), "roleLabel": ROLE_LABELS.get(row["role"], row["role"])} for row in rows]})


@core_bp.post("/users")
@_roles(ADMIN, LEASING)
def create_user():
    from werkzeug.security import generate_password_hash
    user, data = request.market_user, request.form
    name = (data.get("name") or "").strip()
    username = (data.get("username") or "").strip().replace(" ", "")
    role = (data.get("role") or "").strip()
    password = data.get("password") or ""
    confirm_password = data.get("confirmPassword") or ""
    contact = (data.get("contact") or "").strip()
    email = (data.get("email") or "").strip() or None
    address = (data.get("address") or "").strip()
    valid_id = request.files.get("validId")
    papers = request.files.get("papers")
    allowed_roles = {CASHIER} if user["role"] == LEASING else {LEASING, CASHIER}
    if not name or not 3 <= len(username) <= 40 or role not in allowed_roles or len(password) < 8 or password != confirm_password or not contact.isdigit() or not 7 <= len(contact) <= 15 or not email or not address:
        return _json_error("Enter full name, username, staff role, password, contact, email, and address.")
    if not valid_id or not valid_id.filename or not (valid_id.mimetype or "").startswith("image/"):
        return _json_error("A valid ID photo from camera or file is required.")
    if not papers or not papers.filename:
        return _json_error("Upload the required employment or appointment papers.")
    id_ext = os.path.splitext(secure_filename(valid_id.filename))[1].lower()
    papers_ext = os.path.splitext(secure_filename(papers.filename))[1].lower()
    papers_signature = papers.stream.read(5)
    papers.stream.seek(0)
    if id_ext not in {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif"} or papers_ext != ".pdf" or papers_signature != b"%PDF-":
        return _json_error("ID must be an image; appointment or employment papers must be a PDF.")
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    if email_in_use(conn, email):
        conn.rollback(); conn.close()
        return _json_error("That email address is already in use.", 409)
    if conn.execute("SELECT 1 FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone():
        conn.close(); return _json_error("That username is already in use.", 409)
    user_id = next_id(conn, "users", "U")
    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    id_path, papers_path = secrets.token_hex(12) + id_ext, secrets.token_hex(12) + papers_ext
    valid_id.save(os.path.join(upload_dir, id_path)); papers.save(os.path.join(upload_dir, papers_path))
    conn.execute("INSERT INTO users(id,name,username,email,password,role,contact,address,status,created_at) VALUES(?,?,?,?,?,?,?,?, 'Active',?)",
                 (user_id, name, username, email, generate_password_hash(password), role, contact, address, now_str()))
    conn.execute("INSERT INTO staff_account_documents(user_id,valid_id_path,papers_path,submitted_by,created_at) VALUES(?,?,?,?,?)",
                 (user_id, id_path, papers_path, user["id"], now_str()))
    if role == CASHIER:
        collector_id = next_id(conn, "collectors", "CT")
        conn.execute(
            "INSERT INTO collectors(id,user_id,position,status,created_at,updated_at) VALUES(?,?,'Market Cashier','Active',?,?)",
            (collector_id, user_id, now_str(), now_str()),
        )
    notify_welcome(conn, user_id)
    _audit(conn, user, "create_user", "User", user_id, "Created " + ROLE_LABELS[role] + " account")
    conn.commit(); conn.close()
    return jsonify({"ok": True, "data": {"id": user_id, "name": name, "username": username, "role": role, "roleLabel": ROLE_LABELS[role]}}), 201


@core_bp.get("/users/<user_id>/documents/<document_type>")
@_roles(ADMIN)
def staff_account_document(user_id, document_type):
    if document_type not in {"valid-id", "papers"}:
        return _json_error("Document not found.", 404)
    conn = get_db()
    row = conn.execute("SELECT valid_id_path,papers_path FROM staff_account_documents WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    path = row["valid_id_path"] if row and document_type == "valid-id" else row["papers_path"] if row else None
    if not path:
        return _json_error("Document not found.", 404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], path, as_attachment=False)


ACCOUNT_STATUSES = {"Active", "Suspended", "Inactive"}


def _sync_linked_account_status(conn, user_id, status, changed_by):
    """Keep vendor/collector profile status aligned with the login account."""
    vendor = conn.execute("SELECT id FROM vendors WHERE user_id=?", (user_id,)).fetchone()
    if vendor:
        conn.execute(
            "UPDATE vendors SET status=?,updated_by=?,updated_at=? WHERE id=?",
            (status, changed_by, now_str(), vendor["id"]),
        )
    conn.execute(
        "UPDATE collectors SET status=?,updated_at=? WHERE user_id=?",
        (status, now_str(), user_id),
    )


@core_bp.put("/users/<user_id>/status")
@_roles(ADMIN)
def update_user_status(user_id):
    user, data = request.market_user, _data()
    status = (data.get("status") or "").strip()
    if status not in ACCOUNT_STATUSES:
        return _json_error("Choose Active, Suspended, or Inactive.")
    if user_id == user["id"] and status != "Active":
        return _json_error("You cannot change the status of your own administrator account.", 409)
    conn = get_db()
    row = conn.execute(
        "SELECT id,name,role,status,COALESCE(is_archived,0) AS is_archived FROM users WHERE id=?",
        (user_id,),
    ).fetchone()
    if not row:
        conn.close(); return _json_error("User not found.", 404)
    if row["role"] == ADMIN:
        conn.close(); return _json_error("Administrator account status is managed separately.", 409)
    if row["status"] == status:
        conn.close(); return jsonify({"ok": True, "data": {"id": user_id, "status": status}})
    conn.execute("UPDATE users SET status=? WHERE id=?", (status, user_id))
    _sync_linked_account_status(conn, user_id, status, user["id"])
    _audit(conn, user, "update_user_status", "User", user_id, "Set account status to " + status)
    conn.commit(); conn.close()
    return jsonify({"ok": True, "data": {"id": user_id, "status": status}})


@core_bp.post("/users/status")
@_roles(ADMIN)
def bulk_update_user_status():
    user, data = request.market_user, _data()
    status = (data.get("status") or "").strip()
    ids = data.get("ids")
    if status not in ACCOUNT_STATUSES or not isinstance(ids, list) or not ids or len(ids) > 500:
        return _json_error("Select accounts and choose Active, Suspended, or Inactive.")
    ids = list(dict.fromkeys(str(value) for value in ids if value))
    if user["id"] in ids and status != "Active":
        return _json_error("You cannot change the status of your own administrator account.", 409)
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    placeholders = ",".join("?" for _ in ids)
    found = conn.execute("SELECT id,name,role FROM users WHERE id IN (" + placeholders + ")", ids).fetchall()
    if len(found) != len(ids):
        conn.rollback(); conn.close(); return _json_error("One or more selected accounts no longer exist.", 404)
    if any(row["role"] == ADMIN for row in found):
        conn.rollback(); conn.close(); return _json_error("Administrator account status is managed separately.", 409)
    conn.execute("UPDATE users SET status=? WHERE id IN (" + placeholders + ")", [status, *ids])
    for row in found:
        _sync_linked_account_status(conn, row["id"], status, user["id"])
        _audit(conn, user, "bulk_update_user_status", "User", row["id"], "Set account status to " + status)
    conn.commit(); conn.close()
    return jsonify({"ok": True, "updated": len(ids)})


@core_bp.post("/users/archive")
@_roles(ADMIN)
def bulk_archive_users():
    user, data = request.market_user, _data()
    ids = data.get("ids")
    archived = data.get("archived")
    if archived is None and "is_archived" in data:
        archived = data.get("is_archived")
    if isinstance(archived, str):
        archived = archived.strip().lower() in {"1", "true", "yes"}
    else:
        archived = bool(archived)
    if not isinstance(ids, list) or not ids or len(ids) > 500:
        return _json_error("Select accounts to archive or restore.")
    ids = list(dict.fromkeys(str(value) for value in ids if value))
    if user["id"] in ids and archived:
        return _json_error("You cannot archive your own administrator account.", 409)
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    placeholders = ",".join("?" for _ in ids)
    found = conn.execute(
        "SELECT id,name,role,COALESCE(is_archived,0) AS is_archived FROM users WHERE id IN (" + placeholders + ")",
        ids,
    ).fetchall()
    if len(found) != len(ids):
        conn.rollback(); conn.close(); return _json_error("One or more selected accounts no longer exist.", 404)
    if any(row["role"] == ADMIN for row in found):
        conn.rollback(); conn.close(); return _json_error("Administrator accounts cannot be archived from People and accounts.", 409)
    conn.execute(
        "UPDATE users SET is_archived=? WHERE id IN (" + placeholders + ")",
        [1 if archived else 0, *ids],
    )
    for row in found:
        _audit(
            conn,
            user,
            "bulk_account_archive" if archived else "bulk_account_restore",
            "User",
            row["id"],
            "Archived account" if archived else "Restored account from archive",
        )
    conn.commit(); conn.close()
    return jsonify({"ok": True, "updated": len(ids), "archived": archived})


@core_bp.put("/users/<user_id>/archive")
@_roles(ADMIN)
def archive_user(user_id):
    user, data = request.market_user, _data()
    archived = data.get("archived")
    if archived is None and "is_archived" in data:
        archived = data.get("is_archived")
    if isinstance(archived, str):
        archived = archived.strip().lower() in {"1", "true", "yes"}
    else:
        archived = bool(archived)
    if user_id == user["id"] and archived:
        return _json_error("You cannot archive your own administrator account.", 409)
    conn = get_db()
    row = conn.execute(
        "SELECT id,name,role,COALESCE(is_archived,0) AS is_archived FROM users WHERE id=?",
        (user_id,),
    ).fetchone()
    if not row:
        conn.close(); return _json_error("User not found.", 404)
    if row["role"] == ADMIN:
        conn.close(); return _json_error("Administrator accounts cannot be archived from People and accounts.", 409)
    if bool(row["is_archived"]) == archived:
        conn.close(); return jsonify({"ok": True, "data": {"id": user_id, "is_archived": archived}})
    conn.execute("UPDATE users SET is_archived=? WHERE id=?", (1 if archived else 0, user_id))
    _audit(
        conn,
        user,
        "archive_user" if archived else "restore_user",
        "User",
        user_id,
        "Archived account" if archived else "Restored account from archive",
    )
    conn.commit(); conn.close()
    return jsonify({"ok": True, "data": {"id": user_id, "is_archived": archived}})


@core_bp.post("/users/<user_id>/password-reset")
@_roles(ADMIN)
def reset_user_password(user_id):
    from werkzeug.security import generate_password_hash
    data = _data()
    password, confirmation = data.get("password") or "", data.get("confirmPassword") or ""
    if len(password) < 8 or password != confirmation:
        return _json_error("Enter matching passwords with at least 8 characters.")
    conn = get_db()
    row = conn.execute("SELECT id,name FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("Account not found.", 404)
    conn.execute("UPDATE users SET password=? WHERE id=?", (generate_password_hash(password), user_id))
    _audit(conn, request.market_user, "reset_user_password", "User", user_id, "Administrator set a new account password")
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.get("/audit")
@_roles(ADMIN)
def audit_trail():
    conn = get_db()
    rows = conn.execute(
        "SELECT a.*,COALESCE(u.name,'System') AS user_name FROM audit_logs a "
        "LEFT JOIN users u ON u.id=a.user_id ORDER BY a.timestamp DESC LIMIT 500"
    ).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


@core_bp.get("/notifications")
@_roles(*ALL_STAFF, VENDOR)
def notifications():
    user = request.market_user
    conn = get_db()
    rows = conn.execute("SELECT * FROM notifications WHERE user_id=? AND is_archived=0 ORDER BY created_at DESC LIMIT 100", (user["id"],)).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


@core_bp.post("/notifications")
@_roles(ADMIN)
def create_notification():
    user, data = request.market_user, _data()
    recipient = (data.get("recipient") or "").strip()
    message = (data.get("message") or "").strip()[:1000]
    page = (data.get("page") or "dashboard").strip()
    pages = {"dashboard", "applications", "users", "vendor-reports", "stalls", "leases", "billing", "payments", "reports", "notifications"}
    if len(message) < 3 or page not in pages:
        return _json_error("Enter a message and choose a valid destination.")
    conn = get_db()
    if recipient == "all":
        rows = conn.execute("SELECT id FROM users WHERE status='Active'").fetchall()
    elif recipient.startswith("role:") and recipient[5:] in {ADMIN, LEASING, CASHIER, VENDOR}:
        rows = conn.execute("SELECT id FROM users WHERE role=? AND status='Active'", (recipient[5:],)).fetchall()
    elif recipient.startswith("user:"):
        rows = conn.execute("SELECT id FROM users WHERE id=? AND status='Active'", (recipient[5:],)).fetchall()
    else:
        conn.close(); return _json_error("Choose active recipients.")
    if not rows:
        conn.close(); return _json_error("No active recipients matched that choice.")
    for row in rows:
        notify_user(conn, row["id"], "admin_notice_" + page, message, "/portal")
    _audit(conn, user, "send_notification", "Notification", None, f"Sent to {len(rows)} account(s)")
    conn.commit(); conn.close()
    return jsonify({"ok": True, "data": {"sent": len(rows)}}), 201


@core_bp.post("/notifications/<notification_id>/read")
@_roles(*ALL_STAFF, VENDOR)
def mark_notification_read(notification_id):
    user = request.market_user
    conn = get_db()
    conn.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (notification_id, user["id"]))
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.post("/notifications/read-all")
@_roles(*ALL_STAFF, VENDOR)
def mark_all_notifications_read():
    user = request.market_user
    conn = get_db()
    conn.execute("UPDATE notifications SET is_read=1 WHERE user_id=? AND is_archived=0", (user["id"],))
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.post("/notifications/<notification_id>/archive")
@_roles(*ALL_STAFF, VENDOR)
def archive_notification(notification_id):
    user = request.market_user
    conn = get_db()
    conn.execute("UPDATE notifications SET is_archived=1,is_read=1 WHERE id=? AND user_id=?", (notification_id, user["id"]))
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.get("/notifications/archived")
@_roles(*ALL_STAFF, VENDOR)
def archived_notifications():
    user = request.market_user
    conn = get_db()
    rows = conn.execute("SELECT * FROM notifications WHERE user_id=? AND is_archived=1 ORDER BY created_at DESC LIMIT 200", (user["id"],)).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


@core_bp.get("/payment-receipt/<payment_id>")
@_roles(*ALL_STAFF, VENDOR)
def payment_receipt(payment_id):
    user = request.market_user
    conn = get_db()
    row = conn.execute("SELECT * FROM receipt_details WHERE payment_id=?", (payment_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("Receipt not found.", 404)
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        if not vendor or row["vendor_id"] != vendor["id"]:
            conn.close(); return _json_error("You cannot access this receipt.", 403)
    conn.close()
    return jsonify({"ok": True, "data": dict(row)})
