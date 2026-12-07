"""Role-scoped endpoints for the capstone's approved market workflows."""
import csv
import calendar
import io
import os
import secrets
import sqlite3
import zipfile
from datetime import date, datetime
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, send_from_directory, session
from werkzeug.utils import secure_filename

from ..db import (
    auditlog, dict_row, dict_rows, get_db, next_id, now_str, notify_role,
    notify_user, notify_welcome, today_str,
)

core_bp = Blueprint("core", __name__, url_prefix="/api")

ADMIN = "supervisor"
LEASING = "staff"
CASHIER = "collector"
VENDOR = "vendor"
ALL_STAFF = (ADMIN, LEASING, CASHIER)
ROLE_LABELS = {
    ADMIN: "Administrator",
    LEASING: "Leasing Officer",
    CASHIER: "Cashier / Collection Officer",
    VENDOR: "Vendor / Applicant",
}
STANDARD_RENTAL_TERMS = (
    "PUBLIC MARKET STALL RENTAL TERMS: The vendor may use the assigned stall only for the approved business and must pay the monthly rent by the due date stated on each bill. "
    "The vendor must keep the stall and its immediate area clean, follow market sanitation, fire safety, operating-hour, and public-market rules, and promptly report damage or hazards. "
    "The vendor may not transfer or sublet the stall without written approval and must allow authorized market personnel to inspect it. "
    "The lease begins and ends on the dates recorded in this agreement. Renewal requires a written request and approval before a new term begins. "
    "The minimum lease term is one calendar month. At lease end or approved termination, the vendor must return the stall in orderly condition and settle outstanding bills."
)

def _add_months(value):
    year = value.year + (value.month // 12)
    month = value.month % 12 + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))
PLAN_BLOCKS = (
    ((69, 116, 173, 220, 278, 325, 389, 436), (169, 225, 281)),
    ((546, 593, 641, 688, 737), (138, 194, 251, 297)),
    ((840, 887, 943, 990, 1060, 1108, 1165, 1212), (144, 202, 258)),
)
PLAN_SLOTS = tuple((x, y) for xs, ys in PLAN_BLOCKS for y in ys for x in xs)


def _json_error(message, status=400):
    return jsonify({"ok": False, "error": message}), status


def _current_user(conn=None):
    user_id = session.get("user_id")
    if not user_id:
        return None
    owns_conn = conn is None
    conn = conn or get_db()
    row = conn.execute("SELECT id,name,username,email,role,contact,address,status FROM users WHERE id=?", (user_id,)).fetchone()
    if owns_conn:
        conn.close()
    if not row or row["status"] != "Active":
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


def _vendor_for_user(conn, user):
    return conn.execute("SELECT * FROM vendors WHERE user_id=?", (user["id"],)).fetchone()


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
        "SELECT a.*,v.name AS vendor_name,v.contact AS vendor_contact,v.email AS vendor_email,v.address AS vendor_address,s.number AS preferred_stall,reviewer.name AS reviewer_name "
        "FROM stall_applications a JOIN vendors v ON v.id=a.vendor_id "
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
    def parts(period):
        year, month = (int(part) for part in period.split("-"))
        return year, month
    y, m = parts(start_period)
    end_y, end_m = parts(through_period)
    periods = []
    while (y, m) <= (end_y, end_m):
        periods.append(f"{y:04d}-{m:02d}")
        y, m = (y + (m // 12), (m % 12) + 1)
    billed = {row["period"] for row in conn.execute(
        "SELECT period FROM bills WHERE vendor_id=? AND stall_id=? AND type IN ('Rent','Market Fee')",
        (vendor_id, lease["stall_id"]),
    ).fetchall()}
    unbilled_months = sum(1 for period in periods if period not in billed)
    capacity = round(unbilled_months * float(lease["monthly_rate"]), 2)
    first_period = periods[0] if periods else through_period
    credits = conn.execute(
        "SELECT COALESCE(SUM(remaining),0) FROM vendor_advance_credits WHERE lease_id=? AND remaining>0 AND through_period>=?",
        (lease["id"], first_period),
    ).fetchone()[0]
    sql = "SELECT COALESCE(SUM(amount),0) FROM payments WHERE vendor_id=? AND lease_id=? AND type='Advance Rent' AND status='Pending' AND period>=?"
    params = [vendor_id, lease["id"], first_period]
    if exclude_payment_id:
        sql += " AND id<>?"; params.append(exclude_payment_id)
    pending = conn.execute(sql, params).fetchone()[0]
    return round(max(0.0, capacity - float(credits or 0) - float(pending or 0)), 2)


def _expire_due_leases(conn):
    """Apply contractual end dates as ordinary expirations when market data is read."""
    due = conn.execute("SELECT * FROM lease_contracts WHERE status='Active' AND end_date<?", (today_str(),)).fetchall()
    if not due:
        return
    for lease in due:
        stall = conn.execute("SELECT status,vendor_id FROM stalls WHERE id=?", (lease["stall_id"],)).fetchone()
        conn.execute("UPDATE lease_contracts SET status='Expired',updated_at=? WHERE id=? AND status='Active'", (now_str(), lease["id"]))
        if stall and stall["vendor_id"] == lease["vendor_id"]:
            conn.execute("UPDATE stalls SET status='Available',vendor_id=NULL,updated_at=? WHERE id=?", (now_str(), lease["stall_id"]))
            _record_stall_change(conn, lease["stall_id"], stall["status"], "Available", lease["vendor_id"], None, "Lease expired at its agreement end date")
            next_lease = conn.execute("SELECT stall_id,start_date,end_date FROM lease_contracts WHERE vendor_id=? AND status='Active' ORDER BY created_at DESC LIMIT 1", (lease["vendor_id"],)).fetchone()
            if next_lease:
                conn.execute("UPDATE vendors SET stall_id=?,lease_start=?,lease_end=?,updated_at=? WHERE id=?", (next_lease["stall_id"], next_lease["start_date"], next_lease["end_date"], now_str(), lease["vendor_id"]))
            else:
                conn.execute("UPDATE vendors SET stall_id=NULL,lease_start=NULL,lease_end=NULL,updated_at=? WHERE id=?", (now_str(), lease["vendor_id"]))
        _notify_vendor(conn, lease["vendor_id"], "lease_expired", "Your lease expired on its agreement end date. Contact the leasing office to renew.")
    conn.commit()


def _legacy_plan_point(map_x, map_y):
    """Translate original seed-grid coordinates to dots on the supplied site plan."""
    x, y = float(map_x or 0), float(map_y or 0)
    if not (0 < x <= 100 and 0 < y <= 100):
        return None
    col = max(0, min(4, round((x - 12) / 10)))
    row = max(0, min(2, round((y - 15) / 20)))
    if col < 2:
        row_y = PLAN_BLOCKS[0][1][row]
    elif col == 2:
        row_y = PLAN_BLOCKS[1][1][row]
    else:
        row_y = PLAN_BLOCKS[2][1][row]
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
            profile.update({"shopType": vendor["shop_type"], "vendorStatus": vendor["status"], "idStatus": vendor["id_status"]})
    conn.close()
    return jsonify({"ok": True, "data": profile})


@core_bp.get("/public/stalls")
def public_stalls():
    conn = get_db()
    _expire_due_leases(conn)
    rows = conn.execute(
        "SELECT id,number,section,length,width,rate,status,map_x,map_y FROM stalls "
        "WHERE is_archived=0 AND status IN ('Available','Occupied','Reserved','Maintenance','For Application') ORDER BY section,number"
    ).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [_as_stall(row) for row in rows]})


@core_bp.get("/public/stalls/<stall_id>/photos")
def public_stall_photos(stall_id):
    conn = get_db()
    rows = conn.execute("SELECT id,caption,created_at FROM stall_photos WHERE stall_id=? ORDER BY created_at DESC", (stall_id,)).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [{**dict(row), "url": "/api/public/stall-photos/" + row["id"]} for row in rows]})


@core_bp.get("/public/stall-photos/<photo_id>")
def public_stall_photo(photo_id):
    conn = get_db()
    row = conn.execute("SELECT file_path FROM stall_photos WHERE id=?", (photo_id,)).fetchone()
    conn.close()
    if not row:
        return _json_error("Stall photo not found.", 404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], row["file_path"], as_attachment=False)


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
            "SELECT l.*,s.number AS stall_number,s.section FROM lease_contracts l JOIN stalls s ON s.id=l.stall_id "
            "WHERE l.vendor_id=? AND l.status='Active' ORDER BY l.created_at DESC LIMIT 1", (vendor_id,)
        ).fetchone()
        bills = conn.execute(
            "SELECT id,type,period,due_date,amount,paid,status FROM bills WHERE vendor_id=? AND status<>'Paid' ORDER BY due_date", (vendor_id,)
        ).fetchall()
        payments = conn.execute(
            "SELECT p.*,r.receipt_no FROM payments p LEFT JOIN receipts r ON r.payment_id=p.id "
            "WHERE p.vendor_id=? ORDER BY p.date DESC,p.created_at DESC LIMIT 8", (vendor_id,)
        ).fetchall()
        app_rows = _application_query(conn, "WHERE a.vendor_id=?", (vendor_id,))
        stall = conn.execute("SELECT * FROM stalls WHERE id=?", (vendor["stall_id"],)).fetchone() if vendor["stall_id"] else None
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
        "vendors": conn.execute("SELECT COUNT(*) FROM vendors v JOIN vendor_lifecycle x ON x.vendor_id=v.id WHERE x.status='Active'").fetchone()[0],
        "pendingApplications": conn.execute("SELECT COUNT(*) FROM stall_applications WHERE status IN ('Pending','In Review')").fetchone()[0],
        "expiringLeases": conn.execute("SELECT COUNT(*) FROM lease_contracts WHERE status='Active' AND end_date BETWEEN ? AND date(?,'+30 day')", (today_str(), today_str())).fetchone()[0],
        "expiredLeases": conn.execute("SELECT COUNT(*) FROM lease_contracts WHERE status='Active' AND end_date<?", (today_str(),)).fetchone()[0],
        "overdueBalance": conn.execute("SELECT COALESCE(SUM(amount-paid),0) FROM bills WHERE status='Overdue'").fetchone()[0],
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
    query = "SELECT s.*,v.name AS vendor_name FROM stalls s LEFT JOIN vendors v ON v.id=s.vendor_id"
    archived = request.args.get("archived") == "1" and user["role"] == ADMIN
    query += " WHERE s.is_archived=1" if archived else " WHERE s.is_archived=0"
    params = ()
    section = (request.args.get("section") or "").strip()
    status = (request.args.get("status") or "").strip()
    if section:
        query += " AND section=?" if " WHERE " in query else " WHERE section=?"
        params += (section,)
    if status:
        query += " AND status=?" if " WHERE " in query else " WHERE status=?"
        params += (status,)
    rows = conn.execute(query + " ORDER BY section,number", params).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [_as_stall(row) for row in rows]})


@core_bp.delete("/stalls/<stall_id>")
@_roles(ADMIN, LEASING)
def archive_stall(stall_id):
    user = request.market_user
    conn = get_db()
    _expire_due_leases(conn)
    stall = conn.execute("SELECT * FROM stalls WHERE id=? AND is_archived=0", (stall_id,)).fetchone()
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
    conn.execute("UPDATE stalls SET is_archived=0,status='Available',vendor_id=NULL,updated_at=? WHERE id=?", (now_str(), stall_id))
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
    if category != "General" and not conn.execute("SELECT 1 FROM business_categories WHERE is_active=1 AND name=?", (category,)).fetchone():
        conn.close(); return _json_error("Choose an active stall category.")
    try:
        length, width = float(data.get("length", 3)), float(data.get("width", 3))
        rate = float(data.get("rate", 0))
        if min(length, width, rate) <= 0:
            raise ValueError
    except (TypeError, ValueError):
        conn.close()
        return _json_error("Dimensions and rental rate must be positive numbers.")
    prefix = {"West Block": "W", "Central Block": "C", "East Block": "E"}[section]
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
        block_x, block_y = PLAN_BLOCKS[section_index]
        occupied = _occupied_plan_slots(conn)
        point = next(((x,y) for y in block_y for x in block_x if (x,y) not in occupied), None)
        if not point:
            conn.close(); return _json_error("The site plan has no unassigned stall dot positions.", 409)
        map_x, map_y = point
    stall_id = next_id(conn, "stalls", "STL")
    try:
        conn.execute(
            "INSERT INTO stalls(id,number,section,category,length,width,rate,status,map_x,map_y,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,'Available',?,?,?,?)",
            (stall_id, number, section, category, length, width, rate,
             map_x, map_y, now_str(), now_str()),
        )
    except Exception as exc:
        conn.rollback(); conn.close()
        return _json_error("Could not add this stall. Check that the stall number is unique.", 409)
    _record_stall_change(conn, stall_id, None, "Available", None, user["id"], "Stall created")
    _audit(conn, user, "create_stall", "Stall", stall_id, "Added stall " + number)
    conn.commit()
    stall = conn.execute("SELECT * FROM stalls WHERE id=?", (stall_id,)).fetchone()
    conn.close()
    return jsonify({"ok": True, "data": _as_stall(stall)}), 201


@core_bp.put("/stalls/<stall_id>")
@_roles(ADMIN, LEASING)
def update_stall(stall_id):
    user, data = request.market_user, _data()
    conn = get_db()
    _expire_due_leases(conn)
    row = conn.execute("SELECT * FROM stalls WHERE id=?", (stall_id,)).fetchone()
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
    allowed_sections = {"West Block", "Central Block", "East Block"}
    if category != "General" and not conn.execute("SELECT 1 FROM business_categories WHERE is_active=1 AND name=?", (category,)).fetchone():
        conn.close(); return _json_error("Choose an active stall category.")
    try:
        length = float(data.get("length", old["length"]))
        width = float(data.get("width", old["width"]))
        rate = float(data.get("rate", old["rate"]))
        if not section or (section != old["section"] and section not in allowed_sections) or min(length, width, rate) <= 0:
            raise ValueError
    except (TypeError, ValueError):
        conn.close(); return _json_error("Enter a stall number, section, positive dimensions, and rental rate.")
    try:
        conn.execute(
            "UPDATE stalls SET section=?,category=?,length=?,width=?,rate=?,status=?,map_x=?,map_y=?,updated_at=? WHERE id=?",
            (section, category, length, width, rate, requested_status, data.get("mapX", old["map_x"]), data.get("mapY", old["map_y"]), now_str(), stall_id),
        )
    except Exception:
        conn.rollback(); conn.close(); return _json_error("The stall number is already in use.", 409)
    _record_stall_change(conn, stall_id, old["status"], requested_status, old["vendor_id"], user["id"], "Stall status updated")
    _audit(conn, user, "update_stall", "Stall", stall_id, "Updated stall details")
    conn.commit()
    result = conn.execute("SELECT * FROM stalls WHERE id=?", (stall_id,)).fetchone()
    conn.close()
    return jsonify({"ok": True, "data": _as_stall(result)})


@core_bp.get("/stalls/<stall_id>/history")
@_roles(ADMIN, LEASING)
def stall_history(stall_id):
    conn = get_db()
    rows = conn.execute(
        "SELECT h.*,u.name AS changed_by_name,v.name AS vendor_name FROM stall_status_history h "
        "LEFT JOIN users u ON u.id=h.changed_by LEFT JOIN vendors v ON v.id=h.vendor_id "
        "WHERE h.stall_id=? ORDER BY h.changed_at DESC", (stall_id,)
    ).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


@core_bp.get("/vendors")
@_roles(ADMIN, LEASING)
def list_vendors():
    conn = get_db()
    rows = conn.execute(
        "SELECT v.*,s.number AS stall_number,COALESCE(x.status,v.status) AS lifecycle_status FROM vendors v LEFT JOIN stalls s ON s.id=v.stall_id LEFT JOIN vendor_lifecycle x ON x.vendor_id=v.id ORDER BY v.name"
    ).fetchall()
    result = []
    for row in rows:
        vendor = _as_vendor(row); vendor["stallNumber"] = row["stall_number"]
        result.append(vendor)
    conn.close()
    return jsonify({"ok": True, "data": result})


@core_bp.put("/vendors/<vendor_id>")
@_roles(ADMIN, LEASING)
def update_vendor(vendor_id):
    user, data = request.market_user, _data()
    conn = get_db()
    row = conn.execute("SELECT * FROM vendors WHERE id=?", (vendor_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("Vendor not found.", 404)
    shop_type = (data.get("shopType", row["shop_type"]) or "").strip()
    contact = (data.get("contact", row["contact"]) or "").strip()
    email = (data.get("email", row["email"]) or "").strip()
    address = (data.get("address", row["address"]) or "").strip()
    status = (data.get("status") or "").strip()
    current_lifecycle = conn.execute("SELECT status FROM vendor_lifecycle WHERE vendor_id=?", (vendor_id,)).fetchone()
    old_status = current_lifecycle["status"] if current_lifecycle else row["status"]
    if status and status not in {"Active", "Inactive", "Suspended", "Pending"}:
        conn.close(); return _json_error("Choose Active, Inactive, Suspended, or Pending.")
    if status and status != old_status and user["role"] != ADMIN:
        conn.close(); return _json_error("Only an administrator can change vendor status.", 403)
    if status in {"Inactive", "Suspended"} and row["user_id"]:
        conn.execute("UPDATE users SET status='Inactive' WHERE id=?", (row["user_id"],))
    elif status in {"Active", "Pending"} and row["user_id"] and old_status in {"Inactive", "Suspended"}:
        conn.execute("UPDATE users SET status='Active' WHERE id=?", (row["user_id"],))
    legacy_status = "Active" if status in {"Active", "Pending"} else "Inactive" if status else row["status"]
    conn.execute("UPDATE vendors SET shop_type=?,contact=?,email=?,address=?,status=?,updated_at=? WHERE id=?",
                 (shop_type, contact, email, address, legacy_status, now_str(), vendor_id))
    if status:
        conn.execute("INSERT INTO vendor_lifecycle(vendor_id,status,updated_by,updated_at) VALUES(?,?,?,?) ON CONFLICT(vendor_id) DO UPDATE SET status=excluded.status,updated_by=excluded.updated_by,updated_at=excluded.updated_at",
                     (vendor_id, status, user["id"], now_str()))
    if row["user_id"]:
        conn.execute("UPDATE users SET contact=?,email=? WHERE id=?", (contact,email,row["user_id"]))
    _audit(conn,user,"update_vendor","Vendor",vendor_id,"Updated vendor profile")
    conn.commit()
    result=conn.execute("SELECT v.*,s.number AS stall_number,COALESCE(x.status,v.status) AS lifecycle_status FROM vendors v LEFT JOIN stalls s ON s.id=v.stall_id LEFT JOIN vendor_lifecycle x ON x.vendor_id=v.id WHERE v.id=?",(vendor_id,)).fetchone()
    conn.close()
    vendor=_as_vendor(result); vendor["stallNumber"]=result["stall_number"]
    return jsonify({"ok":True,"data":vendor})


@core_bp.get("/vendors/<vendor_id>/history")
@_roles(ADMIN, LEASING)
def vendor_history(vendor_id):
    conn = get_db()
    if not conn.execute("SELECT 1 FROM vendors WHERE id=?", (vendor_id,)).fetchone():
        conn.close(); return _json_error("Vendor not found.", 404)
    leases = [dict(row) for row in conn.execute(
        "SELECT l.id,l.stall_id,s.number AS stall_number,s.section,l.start_date,l.end_date,l.monthly_rate,l.rental_terms,l.status,l.notes "
        "FROM lease_contracts l JOIN stalls s ON s.id=l.stall_id WHERE l.vendor_id=? ORDER BY l.start_date DESC", (vendor_id,)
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
    vendors=[dict(r) for r in conn.execute("SELECT v.id,v.user_id,v.name,v.stall_id,s.number AS stall_number,EXISTS(SELECT 1 FROM lease_contracts l WHERE l.vendor_id=v.id AND l.status='Active' AND l.end_date>=?) AS has_active_lease FROM vendors v LEFT JOIN stalls s ON s.id=v.stall_id WHERE v.status='Active' ORDER BY v.name",(today_str(),)).fetchall()]
    stalls=[dict(r) for r in conn.execute("SELECT id,number,section,vendor_id FROM stalls WHERE is_archived=0 ORDER BY section,number").fetchall()]
    own_vendor=_vendor_for_user(conn,user) if user['role']==VENDOR else None
    own_lease=conn.execute("SELECT stall_id FROM lease_contracts WHERE vendor_id=? AND status='Active' AND end_date>=? ORDER BY end_date DESC LIMIT 1",(own_vendor['id'],today_str())).fetchone() if own_vendor else None
    own_stall=own_lease['stall_id'] if own_lease else None
    conn.close()
    return jsonify({'ok':True,'data':{'people':people,'vendors':vendors,'stalls':stalls,'ownStallId':own_stall}})


@core_bp.get("/vendor-reports")
@_roles(ADMIN, LEASING, CASHIER, VENDOR)
def list_vendor_reports():
    conn=get_db(); user=request.market_user
    legacy_query=("SELECT r.*,v.name AS vendor_name,v.name AS reporter_name,v.user_id AS reporter_user_id,'Vendor' AS reporter_role,NULL AS target_user_id,NULL AS target_vendor_id,NULL AS target_name,"
                  "s.number AS stall_number,0 AS is_anonymous FROM vendor_reports r JOIN vendors v ON v.id=r.vendor_id LEFT JOIN stalls s ON s.id=r.stall_id")
    legacy_params=()
    if user['role']==VENDOR:
        vendor=_vendor_for_user(conn,user); legacy_query+=" WHERE r.vendor_id=?"; legacy_params=(vendor['id'] if vendor else '',)
    legacy=[dict(r) for r in conn.execute(legacy_query+" ORDER BY r.submitted_at DESC",legacy_params).fetchall()]
    query=("SELECT r.*,CASE WHEN r.is_anonymous=1 THEN 'Anonymous' ELSE reporter.name END AS reporter_name,reporter.role AS reporter_role,"
           "target.name AS target_name,tv.name AS target_vendor_name,s.number AS stall_number,"
           "COALESCE(tv.name,target.name) AS vendor_name FROM market_issue_reports r "
           "JOIN users reporter ON reporter.id=r.reporter_user_id LEFT JOIN users target ON target.id=r.target_user_id "
           "LEFT JOIN vendors tv ON tv.id=r.target_vendor_id LEFT JOIN stalls s ON s.id=r.stall_id")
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
        person=conn.execute("SELECT id,name,user_id FROM vendors WHERE id=?",(target_vendor_id,)).fetchone()
        if not person: conn.close(); return _json_error('Choose the vendor this report concerns.')
        if person['user_id'] == user['id']: conn.close(); return _json_error('You cannot report yourself.')
        if stall_id and not conn.execute("SELECT 1 FROM stalls WHERE id=? AND vendor_id=?",(stall_id,target_vendor_id)).fetchone():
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
        notice_id=next_id(conn,'violations','VIO')
        conn.execute("INSERT INTO violations(id,vendor_id,stall_id,type,description,severity,fine,status,date,recorded_by,created_at,updated_at) VALUES(?,?,?,'Market notice',?,'Minor',0,'Open',?,?,?,?)",(notice_id,target_id,lease['stall_id'],description,today_str(),user['name'],now_str(),now_str()))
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
    conn.execute("BEGIN IMMEDIATE")
    vendor = _vendor_for_user(conn, user)
    if not vendor:
        conn.close(); return _json_error("Your vendor profile is not ready. Contact the market administrator.", 409)
    business_name = (request.form.get("businessName") or vendor["name"] or "").strip()
    shop_type = (request.form.get("shopType") or "").strip()
    contact = (request.form.get("contact") or "").strip()
    email = (request.form.get("email") or "").strip()
    address = (request.form.get("address") or "").strip()
    requirements = (request.form.get("requirements") or "").strip()
    requested_start = (request.form.get("requestedLeaseStart") or "").strip()
    requested_end = (request.form.get("requestedLeaseEnd") or "").strip()
    stall_ids = list(dict.fromkeys(value.strip() for value in request.form.getlist("stallIds") if value.strip()))
    if not stall_ids:
        single_stall = (request.form.get("preferredStallId") or "").strip()
        stall_ids = [single_stall] if single_stall else []
    preferred_stall_id = stall_ids[0] if stall_ids else ""
    if not business_name or not shop_type or not stall_ids or len(stall_ids) > 3 or not contact or not address or len(requirements) < 10:
        conn.close(); return _json_error("Select an available stall on the map and complete the required business information.")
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
    if active_count + len(stall_ids) > 3:
        conn.close(); return _json_error(f"You can have applications for up to 3 stalls at a time. You currently have {active_count} in progress.", 409)
    placeholders = ",".join("?" for _ in stall_ids)
    duplicate = conn.execute(
        "SELECT id FROM stall_applications WHERE vendor_id=? AND preferred_stall_id IN ("+placeholders+") AND status IN ('Pending','In Review','Returned') AND cancelled_at IS NULL LIMIT 1",
        [vendor["id"], *stall_ids],
    ).fetchone()
    if duplicate:
        conn.close(); return _json_error("You already have an application in progress for one of those stalls.", 409)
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
    conn.execute("UPDATE vendors SET shop_type=?,contact=?,email=?,address=?,id_status='Pending',updated_at=? WHERE id=?", (shop_type, contact, email or None, address, now_str(), vendor["id"]))
    conn.execute("UPDATE users SET contact=?,email=?,address=? WHERE id=?", (contact, email or None, address, user["id"]))
    app_ids=[]
    for stall_id in stall_ids:
        app_id = next_id(conn, "stall_applications", "APP")
        conn.execute(
            "INSERT INTO stall_applications(id,vendor_id,preferred_stall_id,business_name,shop_type,requirements,document_path,valid_id_path,requested_lease_start,requested_lease_end,status,submitted_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,'Pending',?)",
            (app_id, vendor["id"], stall_id, business_name, shop_type, requirements, document_path, valid_id_path, requested_start, requested_end, now_str()),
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
    conn.execute("BEGIN IMMEDIATE")
    vendor = _vendor_for_user(conn, user)
    application = conn.execute("SELECT * FROM stall_applications WHERE id=?", (application_id,)).fetchone()
    if not vendor or not application or application["vendor_id"] != vendor["id"]:
        conn.close(); return _json_error("Application not found.", 404)
    if application["status"] != "Returned" or application["cancelled_at"]:
        conn.close(); return _json_error("Only applications returned for completion can be edited.", 409)
    business_name = (request.form.get("businessName") or "").strip()
    shop_type = (request.form.get("shopType") or "").strip()
    contact = (request.form.get("contact") or "").strip()
    email = (request.form.get("email") or "").strip()
    address = (request.form.get("address") or "").strip()
    requirements = (request.form.get("requirements") or "").strip()
    preferred_stall_id = (request.form.get("preferredStallId") or "").strip()
    requested_start = (request.form.get("requestedLeaseStart") or application["requested_lease_start"] or "").strip()
    requested_end = (request.form.get("requestedLeaseEnd") or application["requested_lease_end"] or "").strip()
    if not business_name or not shop_type or not preferred_stall_id or not contact or not address or len(requirements) < 10:
        conn.close(); return _json_error("Select an available stall on the map and complete the required business information.")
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
        "status='Pending',review_note='',submitted_at=?,reviewed_by=NULL,reviewed_at=NULL WHERE id=?",
        (preferred_stall_id, business_name, shop_type, requirements, document_path, valid_id_path, requested_start, requested_end, now_str(), application_id),
    )
    if old_stall_id != preferred_stall_id:
        old_stall = conn.execute("SELECT status FROM stalls WHERE id=?", (old_stall_id,)).fetchone() if old_stall_id else None
        if old_stall and old_stall["status"] == "For Application":
            conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (now_str(), old_stall_id))
            _record_stall_change(conn, old_stall_id, "For Application", "Available", None, user["id"], "Application moved to another stall")
        conn.execute("UPDATE stalls SET status='For Application',updated_at=? WHERE id=?", (now_str(), preferred_stall_id))
        _record_stall_change(conn, preferred_stall_id, "Available", "For Application", None, user["id"], "Application resubmitted; stall temporarily held")
    conn.execute("UPDATE vendors SET shop_type=?,contact=?,email=?,address=?,id_status='Pending',updated_at=? WHERE id=?", (shop_type, contact, email or None, address, now_str(), vendor["id"]))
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
        stall_id = (data.get("stallId") or application["preferred_stall_id"] or "").strip()
        start_date = (data.get("startDate") or today_str()).strip()
        end_date = (data.get("endDate") or "").strip()
        rental_terms = STANDARD_RENTAL_TERMS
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
        vendor = conn.execute("SELECT * FROM vendors WHERE id=?", (application["vendor_id"],)).fetchone()
        conn.execute(
            "INSERT INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,monthly_rate,rental_terms,status,renewal_requested,created_by,notes,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,'Active',0,?,'',?,?)",
            (lease_id, vendor["id"], stall_id, start_date, end_date, monthly_rate, rental_terms, user["id"], now_str(), now_str()),
        )
        previous = stall["status"]
        held_stall_id = application["preferred_stall_id"]
        if held_stall_id and held_stall_id != stall_id:
            old_stall = conn.execute("SELECT status FROM stalls WHERE id=?", (held_stall_id,)).fetchone()
            if old_stall and old_stall["status"] == "For Application":
                conn.execute("UPDATE stalls SET status='Available',updated_at=? WHERE id=?", (now_str(), held_stall_id))
                _record_stall_change(conn, held_stall_id, "For Application", "Available", None, user["id"], "Application approved for another stall")
        conn.execute("UPDATE stalls SET status='Occupied',vendor_id=?,updated_at=? WHERE id=?", (vendor["id"], now_str(), stall_id))
        _record_stall_change(conn, stall_id, previous, "Occupied", vendor["id"], user["id"], "Application approved; lease " + lease_id)
        conn.execute("UPDATE vendors SET stall_id=?,lease_start=?,lease_end=?,status='Active',id_status='Approved',updated_at=? WHERE id=?", (stall_id, start_date, end_date, now_str(), vendor["id"]))
        conn.execute("INSERT INTO vendor_lifecycle(vendor_id,status,updated_by,updated_at) VALUES(?,'Active',?,?) ON CONFLICT(vendor_id) DO UPDATE SET status='Active',updated_by=excluded.updated_by,updated_at=excluded.updated_at", (vendor["id"], user["id"], now_str()))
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
        "UPDATE stall_applications SET status=?,review_note=?,reviewed_by=?,reviewed_at=? WHERE id=?",
        (status, note, user["id"], now_str(), application_id),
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
    conn = get_db()
    _expire_due_leases(conn)
    query = (
        "SELECT l.*,v.name AS vendor_name,s.number AS stall_number,s.section,approver.name AS approved_by_name "
        "FROM lease_contracts l JOIN vendors v ON v.id=l.vendor_id JOIN stalls s ON s.id=l.stall_id "
        "LEFT JOIN users approver ON approver.id=l.created_by"
    )
    params = ()
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        query += " WHERE l.vendor_id=?"; params = (vendor["id"],) if vendor else ("",)
    rows = conn.execute(query + " ORDER BY l.created_at DESC", params).fetchall()
    result=[]
    for row in rows:
        item=dict(row)
        if item["status"] == "Active" and item["end_date"] < today_str(): item["status"] = "Expired"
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
    if lease["renewal_requested"]:
        conn.close(); return _json_error("A renewal request is already awaiting review.", 409)
    try:
        start_date = date.fromisoformat((data.get("startDate") or "").strip())
        end_date = date.fromisoformat((data.get("endDate") or "").strip())
        rate = round(float(data.get("monthlyRate")), 2)
        if start_date <= date.fromisoformat(lease["end_date"]) or end_date < _add_months(start_date) or rate <= 0:
            raise ValueError
    except (TypeError, ValueError):
        conn.close(); return _json_error("Choose a renewal start after the current lease ends, a later end date, and a positive proposed monthly rent.")
    conn.execute("UPDATE lease_contracts SET renewal_requested=1,renewal_start_date=?,renewal_end_date=?,renewal_monthly_rate=?,updated_at=? WHERE id=?",
                 (start_date.isoformat(), end_date.isoformat(), rate, now_str(), lease_id))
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
    if not lease or not lease["renewal_requested"]:
        conn.close(); return _json_error("No pending renewal request was found.", 404)
    if decision == "Approved":
        start_date = (data.get("startDate") or lease["renewal_start_date"] or "").strip()
        end_date = (data.get("endDate") or lease["renewal_end_date"] or "").strip()
        try:
            date.fromisoformat(start_date)
            date.fromisoformat(end_date)
            rate = float(data.get("monthlyRate") or lease["renewal_monthly_rate"] or lease["monthly_rate"])
            if date.fromisoformat(start_date) <= date.fromisoformat(lease["end_date"]) or date.fromisoformat(end_date) < _add_months(date.fromisoformat(start_date)) or rate <= 0:
                raise ValueError
        except (TypeError, ValueError):
            conn.close(); return _json_error("Enter a renewal start after the current lease ends, a later end date, and positive rental rate.")
        stall = conn.execute("SELECT status,vendor_id FROM stalls WHERE id=?", (lease["stall_id"],)).fetchone()
        competing_lease = conn.execute("SELECT 1 FROM lease_contracts WHERE stall_id=? AND status='Active' AND id<>?", (lease["stall_id"], lease_id)).fetchone()
        if not stall or (stall["status"] not in {"Available", "Occupied"} or (stall["status"] == "Occupied" and stall["vendor_id"] != lease["vendor_id"])) or competing_lease:
            conn.close(); return _json_error("The former stall is no longer available for this renewal.", 409)
        conn.execute("UPDATE lease_contracts SET start_date=?,end_date=?,monthly_rate=?,status='Active',renewal_requested=0,renewal_start_date=NULL,renewal_end_date=NULL,renewal_monthly_rate=NULL,notes=?,updated_at=? WHERE id=?",
                     (start_date, end_date, rate, note or lease["notes"], now_str(), lease_id))
        conn.execute("UPDATE stalls SET status='Occupied',vendor_id=?,updated_at=? WHERE id=?", (lease["vendor_id"], now_str(), lease["stall_id"]))
        if stall["status"] != "Occupied":
            _record_stall_change(conn, lease["stall_id"], stall["status"], "Occupied", lease["vendor_id"], user["id"], "Lease renewal approved")
        conn.execute("UPDATE vendors SET stall_id=?,lease_start=?,lease_end=?,status='Active',updated_at=? WHERE id=?", (lease["stall_id"], start_date, end_date, now_str(), lease["vendor_id"]))
        message = f"Your lease renewal was approved through {end_date}."
    else:
        conn.execute("UPDATE lease_contracts SET renewal_requested=0,renewal_start_date=NULL,renewal_end_date=NULL,renewal_monthly_rate=NULL,notes=?,updated_at=? WHERE id=?",
                     (note or lease["notes"], now_str(), lease_id))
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
    conn = get_db()
    lease = conn.execute("SELECT * FROM lease_contracts WHERE id=?", (lease_id,)).fetchone()
    if not lease or lease["status"] != "Active":
        conn.close(); return _json_error("Active lease not found.", 404)
    stall = conn.execute("SELECT status FROM stalls WHERE id=?", (lease["stall_id"],)).fetchone()
    conn.execute("UPDATE lease_contracts SET status='Ended',updated_at=? WHERE id=?", (now_str(), lease_id))
    conn.execute("UPDATE stalls SET status='Available',vendor_id=NULL,updated_at=? WHERE id=?", (now_str(), lease["stall_id"]))
    other_lease = conn.execute(
        "SELECT stall_id,start_date,end_date FROM lease_contracts WHERE vendor_id=? AND status='Active' AND id<>? ORDER BY created_at DESC LIMIT 1",
        (lease["vendor_id"], lease_id),
    ).fetchone()
    if other_lease:
        conn.execute("UPDATE vendors SET stall_id=?,lease_start=?,lease_end=?,updated_at=? WHERE id=?",
                     (other_lease["stall_id"], other_lease["start_date"], other_lease["end_date"], now_str(), lease["vendor_id"]))
    else:
        conn.execute("UPDATE vendors SET stall_id=NULL,lease_start=NULL,lease_end=NULL,updated_at=? WHERE id=?",
                     (now_str(), lease["vendor_id"]))
    _record_stall_change(conn, lease["stall_id"], stall["status"], "Available", lease["vendor_id"], user["id"], "Force ended: " + reason)
    _audit(conn, user, "force_end_lease", "Lease", lease_id, "Force ended; reason: " + reason)
    _notify_vendor(conn, lease["vendor_id"], "lease_ended", "Your lease was force ended. Reason: " + reason)
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.get("/bills")
@_roles(*ALL_STAFF, VENDOR)
def list_bills():
    user = request.market_user
    conn = get_db()
    # Keep the bill status current even when the vendor has not opened the portal.
    conn.execute("UPDATE bills SET status='Overdue',updated_at=? WHERE status IN ('Unpaid','Partially Paid') AND due_date<? AND paid<amount", (now_str(), today_str()))
    conn.commit()
    query = "SELECT b.*,v.name AS vendor_name,s.number AS stall_number FROM bills b JOIN vendors v ON v.id=b.vendor_id LEFT JOIN stalls s ON s.id=b.stall_id"
    params = ()
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        query += " WHERE b.vendor_id=?"; params = (vendor["id"],) if vendor else ("",)
    rows = conn.execute(query + " ORDER BY b.due_date DESC", params).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [dict(row) for row in rows]})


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
    if bill_type not in {"Rent",*damage_types}:
        return _json_error("Choose Rent or a listed damage charge.")
    conn = get_db()
    vendor = conn.execute("SELECT v.user_id FROM vendors v JOIN vendor_lifecycle x ON x.vendor_id=v.id WHERE v.id=? AND v.status='Active' AND x.status='Active'", (vendor_id,)).fetchone()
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
    if bill_type == "Rent":
        try:
            year, month = (int(part) for part in period.split('-'))
            period_start = date(year, month, 1)
            period_end = date(year, month, calendar.monthrange(year, month)[1])
            lease_start, lease_end = date.fromisoformat(lease['start_date']), date.fromisoformat(lease['end_date'])
            bill_due = date.fromisoformat(due_date)
        except (TypeError, ValueError):
            conn.close(); return _json_error("Choose a valid billing month and due date.")
        if period_start > lease_end or period_end < lease_start or not (lease_start <= bill_due <= lease_end) or not (period_start <= bill_due <= period_end):
            conn.close(); return _json_error("Rent can only be billed for a month covered by the active lease, with its due date inside both that month and the lease term.",409)
        if amount > lease_rate:
            conn.close(); return _json_error(f"Rent cannot exceed the selected stall's monthly rate of ₱{lease_rate:,.2f}.",409)
    if bill_type in damage_types and len(note)<10:
        conn.close(); return _json_error("Damage charges require a note describing the damage and charge.")
    conn.execute("BEGIN IMMEDIATE")
    if bill_type == "Rent":
        pending_advances = conn.execute("SELECT date,period FROM payments WHERE vendor_id=? AND lease_id=? AND type='Advance Rent' AND status='Pending'",
                                        (vendor_id, lease["lease_id"])).fetchall()
        lease_start_period = lease["start_date"][:7]
        period_reserved = False
        for pending_advance in pending_advances:
            advance_start = _add_months(date.fromisoformat(pending_advance["date"]).replace(day=1)).strftime("%Y-%m")
            if max(lease_start_period, advance_start) <= period <= pending_advance["period"]:
                period_reserved = True; break
        if period_reserved:
            conn.close(); return _json_error("A vendor advance payment request currently covers this month. Wait for Collector confirmation or denial before issuing this rent bill.", 409)
    if bill_type == "Rent":
        duplicate = conn.execute("SELECT id FROM bills WHERE vendor_id=? AND stall_id=? AND period=? AND type IN ('Rent','Market Fee')", (vendor_id, stall_id, period)).fetchone()
    else:
        duplicate = conn.execute("SELECT id FROM bills WHERE vendor_id=? AND stall_id=? AND type=? AND period=?", (vendor_id, stall_id, bill_type, period)).fetchone()
    if duplicate:
        conn.close(); return _json_error("A bill for this type and period already exists.", 409)
    bill_id = next_id(conn, "bills", "BL")
    conn.execute("INSERT INTO bills(id,vendor_id,stall_id,type,period,due_date,amount,paid,status,note,created_at,updated_at) VALUES(?,?,?,?,?,?,?,0,'Unpaid',?,?,?)",
                 (bill_id, vendor_id, stall_id, bill_type, period, due_date, amount, note, now_str(), now_str()))
    advance_applied = 0.0
    if bill_type == "Rent":
        credits = conn.execute("SELECT id,remaining FROM vendor_advance_credits WHERE vendor_id=? AND lease_id=? AND through_period>=? AND remaining>0 ORDER BY created_at,id",
                               (vendor_id, lease["lease_id"], period)).fetchall()
        for credit in credits:
            if advance_applied >= amount: break
            applied = min(float(credit["remaining"]), round(amount-advance_applied, 2))
            advance_applied = round(advance_applied+applied, 2)
            conn.execute("UPDATE vendor_advance_credits SET remaining=? WHERE id=?", (round(float(credit["remaining"])-applied, 2), credit["id"]))
        if advance_applied:
            bill_status = "Paid" if advance_applied >= amount else "Partially Paid"
            conn.execute("UPDATE bills SET paid=?,status=?,updated_at=? WHERE id=?", (advance_applied,bill_status,now_str(),bill_id))
    _audit(conn, user, "create_bill", "Bill", bill_id, f"Created {bill_type} bill for {period}"+(f"; applied {advance_applied:.2f} advance credit" if advance_applied else ""))
    notify_user(conn, vendor["user_id"], "bill_posted", f"A {bill_type.lower()} bill of ₱{amount:,.2f} is due {due_date}.", "/portal")
    conn.commit(); result = dict(conn.execute("SELECT * FROM bills WHERE id=?", (bill_id,)).fetchone()); conn.close()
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
        if amount <= 0 or method not in {"Cash", "Online"}:
            raise ValueError
    except (TypeError, ValueError):
        return _json_error("Choose a valid future lease month, positive amount, and Cash or Online payment method.")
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
    if method == "Online":
        proof = request.files.get("proof")
        if not ref or not proof or not proof.filename:
            conn.close(); return _json_error("Online advance payments need a transaction reference and proof file.")
    else:
        proof = request.files.get("proof")
    proof_path = None
    proof_extension = None
    if proof and proof.filename:
        proof_extension = os.path.splitext(secure_filename(proof.filename))[1].lower()
        if proof_extension not in {".pdf", ".png", ".jpg", ".jpeg", ".webp"}:
            conn.close(); return _json_error("Payment proof must be a PDF or image file.")
    conn.execute("BEGIN IMMEDIATE")
    pending_request = conn.execute("SELECT 1 FROM payments WHERE vendor_id=? AND lease_id=? AND type='Advance Rent' AND status='Pending' LIMIT 1", (vendor["id"], lease["id"])).fetchone()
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
    conn.execute(
        "INSERT INTO payments(id,bill_id,vendor_id,lease_id,amount,method,ref,date,time,stall_no,type,period,status,proof_file,cash_tendered,created_at) "
        "VALUES(?,NULL,?,?,?,?,?,?,?,?,?,?,'Pending',?,?,?)",
        (payment_id, vendor["id"], lease["id"], amount, method, ref or None, today_str(), datetime.now().strftime("%I:%M %p"), lease["stall_number"], "Advance Rent", period, proof_path, amount if method == "Cash" else 0, now_str()),
    )
    message = f"{vendor['name']} submitted a {method.lower()} advance rent payment request of ₱{amount:,.2f} through {period} for Stall {lease['stall_number']}."
    notify_role(conn, CASHIER, "payment_confirmation_needed", message, "/portal")
    _audit(conn, user, "request_advance_payment", "Payment", payment_id, f"{method} advance rent through {period}; amount ₱{amount:.2f}")
    conn.commit(); result = dict(conn.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()); conn.close()
    return jsonify({"ok": True, "data": result}), 201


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
    rows = conn.execute("SELECT c.id,c.through_period,c.amount,c.remaining,c.created_at,s.number AS stall_number FROM vendor_advance_credits c JOIN lease_contracts l ON l.id=c.lease_id JOIN stalls s ON s.id=l.stall_id WHERE c.vendor_id=? ORDER BY c.created_at DESC", (vendor["id"],)).fetchall()
    credits = [dict(row) for row in rows]
    conn.close()
    return jsonify({"ok": True, "data": {"balance": round(sum(float(row["remaining"]) for row in credits), 2), "credits": credits}})


@core_bp.get("/payments")
@_roles(*ALL_STAFF, VENDOR)
def list_payments():
    user = request.market_user
    conn = get_db()
    query = "SELECT p.*,COALESCE(NULLIF(p.period,''),b.period) AS display_period,v.name AS vendor_name,r.receipt_no FROM payments p JOIN vendors v ON v.id=p.vendor_id LEFT JOIN bills b ON b.id=p.bill_id LEFT JOIN receipts r ON r.payment_id=p.id"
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
            if amount <= 0 or method not in {"Cash", "Online"}:
                raise ValueError
        except (TypeError, ValueError):
            conn.close(); return _json_error("Enter a positive amount and choose Cash or Online.")
        if not vendor:
            conn.close(); return _json_error("Vendor profile not found.", 404)
        bill = conn.execute("SELECT b.*,s.number AS stall_no FROM bills b LEFT JOIN stalls s ON s.id=b.stall_id WHERE b.id=? AND b.vendor_id=?", (bill_id, vendor["id"])).fetchone()
        if not bill:
            conn.close(); return _json_error("That bill was not found in your account.", 404)
        if conn.execute("SELECT 1 FROM payments WHERE bill_id=? AND status='Pending' LIMIT 1",(bill_id,)).fetchone():
            conn.close(); return _json_error("A payment request for this bill is already awaiting collector confirmation.",409)
        reserved = conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE bill_id=? AND status='Pending'", (bill_id,)).fetchone()[0]
        available_balance = round(bill["amount"] - bill["paid"] - reserved, 2)
        if method == "Online":
            total_balance=conn.execute("SELECT COALESCE(SUM(amount-paid),0) FROM bills WHERE vendor_id=? AND amount>paid",(vendor['id'],)).fetchone()[0]
            total_reserved=conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE vendor_id=? AND status='Pending'",(vendor['id'],)).fetchone()[0]
            available_balance=round(total_balance-total_reserved,2)
        if available_balance <= 0 or (method == "Online" and amount > available_balance):
            conn.close(); return _json_error(f"The maximum amount available to submit is ₱{max(available_balance,0):,.2f}.", 409)
        cash_tendered = amount if method == "Cash" else 0
        if method == "Cash": amount = min(amount, available_balance)
        proof = request.files.get("proof")
        proof_path = None
        if method == "Online":
            if not ref:
                conn.close(); return _json_error("Enter the online transaction reference.")
            if not proof or not proof.filename:
                conn.close(); return _json_error("Upload a screenshot or PDF receipt for the online transfer.")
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
            "INSERT INTO payments(id,bill_id,vendor_id,amount,method,ref,date,time,stall_no,type,status,proof_file,cash_tendered,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,'Pending',?,?,?)",
            (payment_id, bill_id, vendor["id"], amount, method, ref or None, today_str(),
             datetime.now().strftime("%I:%M %p"), bill["stall_no"], bill["type"], proof_path, cash_tendered, now_str()),
        )
        _audit(conn, user, "submit_payment", "Payment", payment_id, f"Submitted {method.lower()} payment request for {bill_id}")
        cash_note = f" Tendered {cash_tendered:.2f}; possible change {max(0, cash_tendered-amount):.2f}." if method == "Cash" else ""
        notify_role(conn, CASHIER, "payment_confirmation_needed", f"{vendor['name']} submitted a {method.lower()} payment for bill {bill_id}.{cash_note}", "/portal")
        conn.commit()
        payment = dict(conn.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone())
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
    if method not in {"Cash", "GCash", "Maya", "Bank Transfer"}:
        return _json_error("Choose a supported payment method.")
    conn = get_db()
    bill = conn.execute("SELECT b.*,v.name AS vendor_name,v.user_id,s.number AS stall_no FROM bills b JOIN vendors v ON v.id=b.vendor_id LEFT JOIN stalls s ON s.id=b.stall_id WHERE b.id=?", (bill_id,)).fetchone()
    if not bill:
        conn.close(); return _json_error("Bill not found.", 404)
    balance = round(bill["amount"] - bill["paid"], 2)
    if amount > balance:
        conn.close(); return _json_error(f"Payment exceeds the remaining balance of ₱{balance:,.2f}.", 409)
    collector = conn.execute("SELECT id,name FROM collectors WHERE user_id=? AND status='Active'", (user["id"],)).fetchone()
    collector_id = collector["id"] if collector else None
    payment_id = next_id(conn, "payments", "PAY")
    new_paid = round(bill["paid"] + amount, 2)
    new_status = "Paid" if new_paid >= bill["amount"] else "Partially Paid"
    conn.execute("UPDATE bills SET paid=?,status=?,updated_at=? WHERE id=?", (new_paid, new_status, now_str(), bill_id))
    conn.execute(
        "INSERT INTO payments(id,bill_id,vendor_id,collector_id,amount,method,ref,date,time,stall_no,type,status,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,'Confirmed',?)",
        (payment_id, bill_id, bill["vendor_id"], collector_id, amount, method, ref or None,
         date_value, datetime.now().strftime("%I:%M %p"), bill["stall_no"], bill["type"], now_str()),
    )
    receipt_id = next_id(conn, "receipts", "RCP")
    year = date_value[:4]
    receipt_no = f"OR-{year}-{int(receipt_id.split('-')[-1]):04d}"
    conn.execute(
        "INSERT INTO receipts(id,payment_id,receipt_no,vendor_id,vendor_name,stall_no,bill_id,bill_type,period,amount,method,ref,collector_id,collector_name,date,time,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (receipt_id, payment_id, receipt_no, bill["vendor_id"], bill["vendor_name"], bill["stall_no"],
         bill_id, bill["type"], bill["period"], amount, method, ref or None, collector_id,
         collector["name"] if collector else user["name"], date_value, datetime.now().strftime("%I:%M %p"), now_str()),
    )
    _audit(conn, user, "record_payment", "Payment", payment_id, f"{method} payment ₱{amount:.2f} against {bill_id}")
    notify_user(conn, bill["user_id"], "payment_received", f"Payment of ₱{amount:,.2f} recorded for {bill['type']} ({bill['period']}). Receipt {receipt_no}.", "/portal")
    conn.commit()
    payment = dict(conn.execute("SELECT p.*,r.receipt_no FROM payments p JOIN receipts r ON r.payment_id=p.id WHERE p.id=?", (payment_id,)).fetchone())
    conn.close()
    return jsonify({"ok": True, "data": payment}), 201


@core_bp.post("/payments/<payment_id>/confirm")
@_roles(CASHIER)
def confirm_vendor_payment(payment_id):
    user = request.market_user
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    payment = conn.execute(
        "SELECT p.*,b.amount AS bill_amount,b.paid AS bill_paid,b.period AS bill_period,b.type AS bill_type,v.name AS vendor_name,v.user_id,COALESCE(s.number,ps.number) AS stall_number "
        "FROM payments p LEFT JOIN bills b ON b.id=p.bill_id JOIN vendors v ON v.id=p.vendor_id "
        "LEFT JOIN stalls s ON s.id=b.stall_id LEFT JOIN lease_contracts pl ON pl.id=p.lease_id LEFT JOIN stalls ps ON ps.id=pl.stall_id WHERE p.id=?", (payment_id,),
    ).fetchone()
    if not payment or payment["status"] != "Pending":
        conn.close(); return _json_error("Pending payment request not found.", 404)
    if payment["type"] == "Advance Rent" and not payment["bill_id"]:
        lease = conn.execute("SELECT * FROM lease_contracts WHERE id=? AND vendor_id=? AND status='Active'", (payment["lease_id"], payment["vendor_id"])).fetchone()
        if not lease or lease["end_date"] < today_str():
            conn.close(); return _json_error("The lease ended before this advance payment could be confirmed.", 409)
        limit = _advance_payment_limit(conn, payment["vendor_id"], lease, payment["period"], exclude_payment_id=payment_id)
        if payment["amount"] > limit:
            conn.close(); return _json_error(f"This advance request now exceeds the eligible unbilled lease rent (maximum ₱{limit:,.2f}). Review the vendor's bills before confirming.", 409)
        credit_id = next_id(conn, "vendor_advance_credits", "VAC")
        conn.execute("INSERT INTO vendor_advance_credits(id,payment_id,vendor_id,lease_id,through_period,amount,remaining,created_at) VALUES(?,?,?,?,?,?,?,?)",
                     (credit_id, payment_id, payment["vendor_id"], lease["id"], payment["period"], payment["amount"], payment["amount"], now_str()))
        collector = conn.execute("SELECT id FROM collectors WHERE user_id=? AND status='Active'", (user["id"],)).fetchone()
        confirmed_date, confirmed_time = today_str(), datetime.now().strftime("%I:%M %p")
        receipt_id = next_id(conn, "receipts", "RCP")
        receipt_no = f"OR-{confirmed_date[:4]}-{int(receipt_id.split('-')[-1]):04d}"
        conn.execute("INSERT INTO receipts(id,payment_id,receipt_no,vendor_id,vendor_name,stall_no,bill_id,bill_type,period,amount,method,ref,collector_id,collector_name,date,time,created_at) VALUES(?,?,?,?,?,?,NULL,'Advance Rent',?,?,?,?,?,?,?,?,?)",
                     (receipt_id,payment_id,receipt_no,payment["vendor_id"],payment["vendor_name"],payment["stall_number"],payment["period"],payment["amount"],payment["method"],payment["ref"],collector["id"] if collector else None,user["name"],confirmed_date,confirmed_time,now_str()))
        conn.execute("UPDATE payments SET status='Confirmed',collector_id=?,date=?,time=?,receipt_id=? WHERE id=?", (collector["id"] if collector else None, confirmed_date, confirmed_time, receipt_id, payment_id))
        _audit(conn,user,"confirm_advance_payment","Payment",payment_id,f"Confirmed ₱{payment['amount']:.2f} advance rent through {payment['period']}")
        notify_user(conn,payment["user_id"],"payment_confirmed",f"Your advance rent payment of ₱{payment['amount']:,.2f} was confirmed. Receipt {receipt_no} is ready in Payment history.","/portal")
        conn.commit(); result=dict(conn.execute("SELECT p.*,r.receipt_no FROM payments p JOIN receipts r ON r.payment_id=p.id WHERE p.id=?",(payment_id,)).fetchone()); conn.close()
        return jsonify({"ok":True,"data":result})
    payment_period = payment["period"] or payment["bill_period"]
    if payment["method"] == "Cash" and payment["amount"] > round(payment["bill_amount"] - payment["bill_paid"], 2):
        conn.close(); return _json_error("Cash cannot exceed the selected bill's remaining balance.", 409)
    if payment["method"] == "Online":
        issued_balance=conn.execute("SELECT COALESCE(SUM(amount-paid),0) FROM bills WHERE vendor_id=? AND amount>paid",(payment["vendor_id"],)).fetchone()[0]
        other_pending=conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE vendor_id=? AND status='Pending' AND id<>?",(payment["vendor_id"],payment_id)).fetchone()[0]
        if payment["amount"]>round(issued_balance-other_pending,2):
            conn.close(); return _json_error("Online amount exceeds issued outstanding bills.",409)
    collector = conn.execute("SELECT id FROM collectors WHERE user_id=? AND status='Active'", (user["id"],)).fetchone()
    confirmed_date = today_str()
    confirmed_time = datetime.now().strftime("%I:%M %p")
    amount_left=payment["amount"]
    target_bills=conn.execute("SELECT id,amount,paid FROM bills WHERE vendor_id=? AND amount>paid ORDER BY CASE WHEN id=? THEN 0 ELSE 1 END,due_date,id",(payment["vendor_id"],payment["bill_id"])).fetchall()
    for target_bill in target_bills:
        if amount_left<=0: break
        applied=min(amount_left,round(target_bill["amount"]-target_bill["paid"],2))
        paid_total=round(target_bill["paid"]+applied,2)
        conn.execute("UPDATE bills SET paid=?,status=?,updated_at=? WHERE id=?",(paid_total,"Paid" if paid_total>=target_bill["amount"] else "Partially Paid",now_str(),target_bill["id"]))
        amount_left=round(amount_left-applied,2)
    receipt_id = next_id(conn, "receipts", "RCP")
    receipt_no = f"OR-{confirmed_date[:4]}-{int(receipt_id.split('-')[-1]):04d}"
    conn.execute(
        "INSERT INTO receipts(id,payment_id,receipt_no,vendor_id,vendor_name,stall_no,bill_id,bill_type,period,amount,method,ref,collector_id,collector_name,date,time,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (receipt_id, payment_id, receipt_no, payment["vendor_id"], payment["vendor_name"], payment["stall_number"],
         payment["bill_id"], payment["bill_type"], payment_period, payment["amount"], payment["method"],
         payment["ref"], collector["id"] if collector else None, user["name"], confirmed_date, confirmed_time, now_str()),
    )
    conn.execute("UPDATE payments SET status='Confirmed',collector_id=?,date=?,time=?,receipt_id=? WHERE id=?",
                 (collector["id"] if collector else None, confirmed_date, confirmed_time, receipt_id, payment_id))
    _audit(conn, user, "confirm_payment", "Payment", payment_id, f"Confirmed payment; issued receipt {receipt_no}")
    notify_user(conn, payment["user_id"], "payment_confirmed", f"Your {payment['method'].lower()} payment was confirmed. Receipt {receipt_no} is ready in Payment history.", "/portal")
    conn.commit()
    result = dict(conn.execute("SELECT p.*,r.receipt_no FROM payments p JOIN receipts r ON r.payment_id=p.id WHERE p.id=?", (payment_id,)).fetchone())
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
        where += " AND p.collector_id=?"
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
    balance = conn.execute("SELECT COALESCE(SUM(amount-paid),0) FROM bills WHERE status IN ('Unpaid','Partially Paid','Overdue')").fetchone()[0]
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
              "allTimeTotal": conn.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Confirmed'" + (" AND collector_id=?" if user["role"] == CASHIER else ""), ([params[0]] if user["role"] == CASHIER else [])).fetchone()[0]}
    if user["role"] in (ADMIN, LEASING):
        result["occupancy"] = conn.execute("SELECT status,COUNT(*) AS count FROM stalls GROUP BY status ORDER BY status").fetchall()
        result["occupancy"] = [dict(row) for row in result["occupancy"]]
        result["vendorCount"] = conn.execute("SELECT COUNT(*) FROM vendor_lifecycle WHERE status='Active'").fetchone()[0]
        result["applications"] = [dict(row) for row in conn.execute("SELECT status,COUNT(*) AS count FROM stall_applications GROUP BY status ORDER BY status").fetchall()]
        lease_status = "CASE WHEN status='Active' AND end_date<? THEN 'Expired' ELSE status END"
        result["leases"] = [dict(row) for row in conn.execute("SELECT " + lease_status + " AS status,COUNT(*) AS count FROM lease_contracts GROUP BY " + lease_status, (today_str(), today_str())).fetchall()]
        result["vendors"] = [dict(row) for row in conn.execute("SELECT status,COUNT(*) AS count FROM vendor_lifecycle GROUP BY status ORDER BY status").fetchall()]
        result["overdueBills"] = conn.execute("SELECT COUNT(*) AS count,COALESCE(SUM(amount-paid),0) AS balance FROM bills WHERE due_date<? AND paid<amount", (today_str(),)).fetchone()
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
        "collections": ("SELECT p.date,p.id AS payment_id,r.receipt_no,v.name AS vendor,p.stall_no,p.type,p.amount,p.method,p.ref,p.status,p.collector_id FROM payments p JOIN vendors v ON v.id=p.vendor_id LEFT JOIN receipts r ON r.payment_id=p.id WHERE p.status='Confirmed'", ["Date", "Payment ID", "Receipt", "Vendor", "Stall", "Type", "Amount", "Method", "Reference", "Status", "Collector ID"]),
        "occupancy": ("SELECT s.number,s.section,s.length,s.width,s.rate,s.status,v.name AS vendor_name FROM stalls s LEFT JOIN vendors v ON v.id=s.vendor_id ORDER BY s.section,s.number", ["Stall", "Section", "Length", "Width", "Monthly Rate", "Status", "Vendor"]),
        "vendors": ("SELECT v.id,v.name,v.shop_type,v.contact,v.email,x.status,s.number AS stall_number,v.lease_start,v.lease_end FROM vendors v JOIN vendor_lifecycle x ON x.vendor_id=v.id LEFT JOIN stalls s ON s.id=v.stall_id ORDER BY v.name", ["Vendor ID", "Name", "Business Type", "Contact", "Email", "Status", "Stall", "Lease Start", "Lease End"]),
        "applications": ("SELECT a.id,v.name AS vendor,a.business_name,a.shop_type,s.number AS preferred_stall,a.status,a.submitted_at,a.reviewed_at,a.review_note FROM stall_applications a JOIN vendors v ON v.id=a.vendor_id LEFT JOIN stalls s ON s.id=a.preferred_stall_id ORDER BY a.submitted_at DESC", ["Application", "Vendor", "Business", "Business Type", "Preferred Stall", "Status", "Submitted", "Reviewed", "Review Note"]),
        "leases": ("SELECT l.id,v.name AS vendor,s.number AS stall,l.start_date,l.end_date,l.monthly_rate,CASE WHEN l.status='Active' AND l.end_date<date('now','localtime') THEN 'Expired' ELSE l.status END AS status,l.rental_terms FROM lease_contracts l JOIN vendors v ON v.id=l.vendor_id JOIN stalls s ON s.id=l.stall_id ORDER BY l.end_date DESC", ["Lease", "Vendor", "Stall", "Start", "End", "Monthly Rate", "Status", "Rental Terms"]),
        "overdue": ("SELECT b.id,v.name AS vendor,s.number AS stall,b.type,b.period,b.due_date,b.amount,b.paid,(b.amount-b.paid) AS balance FROM bills b JOIN vendors v ON v.id=b.vendor_id LEFT JOIN stalls s ON s.id=b.stall_id WHERE b.due_date<date('now','localtime') AND b.paid<b.amount ORDER BY b.due_date", ["Bill", "Vendor", "Stall", "Type", "Period", "Due Date", "Amount", "Paid", "Balance"]),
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
            query += " AND p.collector_id=?"; params.append(collector["id"] if collector else "")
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
    query = ("SELECT u.id,u.name,u.username,u.email,u.role,u.contact,u.address,u.status,u.created_at,"
             "d.user_id AS has_documents,(SELECT c.position FROM collectors c WHERE c.user_id=u.id ORDER BY c.created_at DESC LIMIT 1) AS collector_position,"
             "(SELECT c.id FROM collectors c WHERE c.user_id=u.id ORDER BY c.created_at DESC LIMIT 1) AS collector_id "
             "FROM users u LEFT JOIN staff_account_documents d ON d.user_id=u.id")
    params = ()
    if request.market_user["role"] == LEASING:
        query += " WHERE u.role='collector'" 
    rows = conn.execute(query + " ORDER BY u.name", params).fetchall()
    conn.close()
    return jsonify({"ok": True, "data": [{**dict(row), "roleLabel": ROLE_LABELS.get(row["role"], row["role"])} for row in rows]})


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
    email = (data.get("email") or "").strip()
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
    if id_ext not in {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif"} or papers_ext not in {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif"}:
        return _json_error("ID must be an image; papers must be a PDF or image.")
    conn = get_db()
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
        conn.execute("INSERT INTO collectors(id,name,position,contact,status,user_id,created_at,updated_at) VALUES(?,?,'Market Cashier',?,'Active',?,?,?)",
                     (collector_id, name, contact, user_id, now_str(), now_str()))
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
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], path, as_attachment=(document_type == "papers"))


@core_bp.put("/users/<user_id>/status")
@_roles(ADMIN)
def update_user_status(user_id):
    user, data = request.market_user, _data()
    status = (data.get("status") or "").strip()
    category = conn.execute("SELECT name FROM business_categories WHERE is_active=1 AND LOWER(name)=LOWER(?)", (shop_type,)).fetchone() if shop_type else None
    if shop_type and not category and shop_type != row["shop_type"]:
        conn.close(); return _json_error("Choose an active business type.")
    if category:
        shop_type = category["name"]
    if status not in {"Active", "Inactive"}:
        return _json_error("Choose Active or Inactive.")
    if user_id == user["id"] and status != "Active":
        return _json_error("You cannot deactivate your own administrator account.", 409)
    conn = get_db()
    row = conn.execute("SELECT id,name FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("User not found.", 404)
    conn.execute("UPDATE users SET status=? WHERE id=?", (status, user_id))
    _audit(conn, user, "update_user_status", "User", user_id, "Set account status to " + status)
    conn.commit(); conn.close()
    return jsonify({"ok": True})


@core_bp.post("/users/archive")
@_roles(ADMIN)
def bulk_update_user_status():
    user, data = request.market_user, _data()
    status = (data.get("status") or "").strip()
    ids = data.get("ids")
    if status not in {"Active", "Inactive"} or not isinstance(ids, list) or not ids or len(ids) > 500:
        return _json_error("Select accounts and choose Archive or Restore.")
    ids = list(dict.fromkeys(str(value) for value in ids if value))
    if user["id"] in ids and status != "Active":
        return _json_error("You cannot archive your own administrator account.", 409)
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    placeholders = ",".join("?" for _ in ids)
    found = conn.execute("SELECT id,name FROM users WHERE id IN (" + placeholders + ")", ids).fetchall()
    if len(found) != len(ids):
        conn.rollback(); conn.close(); return _json_error("One or more selected accounts no longer exist.", 404)
    conn.execute("UPDATE users SET status=? WHERE id IN (" + placeholders + ")", [status, *ids])
    for row in found:
        _audit(conn, user, "bulk_account_archive" if status == "Inactive" else "bulk_account_restore", "User", row["id"], status)
    conn.commit(); conn.close()
    return jsonify({"ok": True, "updated": len(ids)})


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
    rows = conn.execute("SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT 500").fetchall()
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
    row = conn.execute("SELECT r.* FROM receipts r JOIN payments p ON p.id=r.payment_id WHERE p.id=?", (payment_id,)).fetchone()
    if not row:
        conn.close(); return _json_error("Receipt not found.", 404)
    if user["role"] == VENDOR:
        vendor = _vendor_for_user(conn, user)
        if not vendor or row["vendor_id"] != vendor["id"]:
            conn.close(); return _json_error("You cannot access this receipt.", 403)
    conn.close()
    return jsonify({"ok": True, "data": dict(row)})
