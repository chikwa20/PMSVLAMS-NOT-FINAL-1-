"""
auth.py — Authentication blueprint.
Handles: login, logout, register, session check, profile update, password change.
"""
from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash
#.db_sqlite_backup
from .db import (
    auditlog, dict_row, dict_rows, email_in_use, get_db, next_id, now_str,
    notify_role, notify_user, notify_welcome, today_str,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _safe_user(row):
    """Return user dict without the password field."""
    if row is None:
        return None
    d = dict(row) if not isinstance(row, dict) else row
    d.pop("password", None)
    return d


def _dashboard_for(role):
    return "/portal" if role in {"supervisor", "staff", "collector", "vendor"} else "/html/login.html"


# ── LOGIN ────────────────────────────────────────────────────
@auth_bp.route("/login", methods=["POST"])
def login():
    data     = request.get_json(force=True)
    identifier = (data.get("email") or data.get("username") or "").strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return jsonify({"ok": False, "error": "Email and password are required."}), 400

    conn = get_db()
    row  = conn.execute(
        "SELECT * FROM users WHERE lower(email)=lower(?) OR username=?", (identifier, identifier)
    ).fetchone()

    if not row:
        conn.close()
        return jsonify({"ok": False, "error": "Invalid email or password."}), 401

    user = dict(row)
    if not check_password_hash(user["password"], password):
        conn.close()
        return jsonify({"ok": False, "error": "Invalid email or password."}), 401

    if int(user.get("is_archived") or 0):
        conn.close()
        return jsonify({"ok": False, "error": "Your account is archived. Contact the administrator."}), 403
    if user["status"] != "Active":
        conn.close()
        detail = "suspended" if user["status"] == "Suspended" else "inactive"
        return jsonify({"ok": False, "error": f"Your account is {detail}. Contact the administrator."}), 403

    # Write Flask server-side session
    session["user_id"]   = user["id"]
    session["user_name"] = user["name"]
    session["user_role"] = user["role"]

    auditlog(conn, user["id"], user["name"], "login", "User", user["id"], "User logged in.")
    conn.commit()
    conn.close()

    return jsonify({
        "ok":       True,
        "user":     _safe_user(user),
        "redirect": _dashboard_for(user["role"]),
    })


# ── LOGOUT ───────────────────────────────────────────────────
@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"ok": True})


# ── SESSION CHECK ────────────────────────────────────────────
@auth_bp.route("/me", methods=["GET"])
def me():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"ok": False, "error": "Not authenticated."}), 401

    conn = get_db()
    row  = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    conn.close()
    if not row:
        session.clear()
        return jsonify({"ok": False, "error": "Session expired."}), 401

    return jsonify({"ok": True, "user": _safe_user(row)})


# ── REGISTER (vendor self-registration) ─────────────────────
@auth_bp.route("/register", methods=["POST"])
def register():
    data      = request.get_json(force=True)
    name      = (data.get("name") or "").strip()
    username  = (data.get("username") or "").strip().replace(" ", "")
    contact   = (data.get("contact") or "").strip()
    email     = (data.get("email") or "").strip() or None
    address   = (data.get("address") or "").strip()
    password  = data.get("password") or ""
    confirm   = data.get("confirm") or ""

    if not name:
        return jsonify({"ok": False, "error": "Full Name is required."}), 400
    if not contact:
        return jsonify({"ok": False, "error": "Contact number is required."}), 400
    if not contact.isdigit() or not 7 <= len(contact) <= 15:
        return jsonify({"ok": False, "error": "Contact number must contain 7 to 15 digits only."}), 400
    if not username or not 3 <= len(username) <= 40:
        return jsonify({"ok": False, "error": "Username must be 3 to 40 characters."}), 400
    if len(password) < 8:
        return jsonify({"ok": False, "error": "Password must be at least 8 characters."}), 400
    if password != confirm:
        return jsonify({"ok": False, "error": "Passwords do not match."}), 400

    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")

    if conn.execute("SELECT id FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone():
        conn.close()
        return jsonify({"ok": False, "error": "That username is already taken."}), 409
    if email_in_use(conn, email):
        conn.rollback()
        conn.close()
        return jsonify({"ok": False, "error": "That email address is already in use."}), 409

    uid = next_id(conn, "users", "U")
    pw_hash = generate_password_hash(password)
    ts = now_str()

    conn.execute(
        "INSERT INTO users(id,name,username,email,password,role,contact,address,status,created_at) "
        "VALUES(?,?,?,?,?,'vendor',?,?,'Active',?)",
        (uid, name, username, email, pw_hash, contact, address, ts),
    )

    # Create vendor profile placeholder (3NF: personal info lives on users)
    vid = next_id(conn, "vendors", "VND")
    conn.execute(
        "INSERT INTO vendors(id,user_id,status,id_status,created_at,updated_at) "
        "VALUES(?,?,'Pending','None',?,?)",
        (vid, uid, ts, ts),
    )

    notify_welcome(conn, uid)
    notify_role(conn, "supervisor", "user_registered",
                f"New vendor/applicant account registered: {name}.", "/portal")
    notify_role(conn, "staff", "user_registered",
                f"New vendor/applicant account registered: {name}.", "/portal")
    auditlog(conn, uid, name, "register", "User", uid, "New vendor self-registered.")
    conn.commit()
    conn.close()

    return jsonify({"ok": True, "message": "Account created. Sign in to submit a stall application."})


# ── PROFILE UPDATE ───────────────────────────────────────────
@auth_bp.route("/profile", methods=["PUT"])
def update_profile():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"ok": False, "error": "Not authenticated."}), 401

    data    = request.get_json(force=True)
    name    = (data.get("name") or "").strip()
    username = (data.get("username") or "").strip().replace(" ", "")
    email   = (data.get("email") or "").strip() or None
    contact = (data.get("contact") or "").strip()
    if not contact.isdigit() or not 7 <= len(contact) <= 15:
        return jsonify({"ok": False, "error": "Contact number must contain 7 to 15 digits only."}), 400
    address = (data.get("address") or "").strip()
    shop_type = (data.get("shopType") or "").strip()

    if not name:
        return jsonify({"ok": False, "error": "Name is required."}), 400
    if not 3 <= len(username) <= 40:
        return jsonify({"ok": False, "error": "Username must be 3 to 40 characters."}), 400

    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    if conn.execute("SELECT 1 FROM users WHERE username=? COLLATE NOCASE AND id<>?", (username, uid)).fetchone():
        conn.close()
        return jsonify({"ok": False, "error": "That username is already in use."}), 409
    if email_in_use(conn, email, exclude_user_id=uid):
        conn.rollback()
        conn.close()
        return jsonify({"ok": False, "error": "That email address is already in use."}), 409
    if shop_type:
        category = conn.execute("SELECT name FROM business_categories WHERE is_active=1 AND (id=? OR LOWER(name)=LOWER(?))", (shop_type, shop_type)).fetchone()
        if not category:
            current = conn.execute("SELECT shop_type FROM vendors WHERE user_id=?", (uid,)).fetchone()
            if not current or current["shop_type"] != shop_type:
                conn.close()
                return jsonify({"ok": False, "error": "Choose a valid business type."}), 400
        else:
            shop_type = category["name"]
    conn.execute(
        "UPDATE users SET name=?,username=?,email=?,contact=?,address=?,updated_at=? WHERE id=?",
        (name, username, email, contact, address, now_str(), uid),
    ) if _col_exists(conn, "users", "updated_at") else \
    conn.execute(
        "UPDATE users SET name=?,username=?,email=?,contact=?,address=? WHERE id=?",
        (name, username, email, contact, address, uid),
    )
    # Keep vendor trade description updated if this user is a vendor
    conn.execute(
        "UPDATE vendors SET shop_type=?,updated_at=? WHERE user_id=?",
        (shop_type, now_str(), uid),
    )
    auditlog(conn, uid, name, "update_profile", "User", uid, "Profile updated.")
    conn.commit()

    # Refresh session name
    session["user_name"] = name
    row = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    conn.close()
    return jsonify({"ok": True, "user": _safe_user(row)})


def _col_exists(conn, table, col):
    info = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == col for r in info)


# ── CHANGE PASSWORD ──────────────────────────────────────────
@auth_bp.route("/change-password", methods=["POST"])
def change_password():
    uid = session.get("user_id")
    if not uid:
        return jsonify({"ok": False, "error": "Not authenticated."}), 401

    data        = request.get_json(force=True)
    current_pw  = data.get("current") or ""
    new_pw      = data.get("new") or ""
    confirm_pw  = data.get("confirm") or ""

    if len(new_pw) < 8:
        return jsonify({"ok": False, "error": "New password must be at least 8 characters."}), 400
    if new_pw != confirm_pw:
        return jsonify({"ok": False, "error": "Passwords do not match."}), 400

    conn = get_db()
    row  = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"ok": False, "error": "User not found."}), 404

    if not check_password_hash(dict(row)["password"], current_pw):
        conn.close()
        return jsonify({"ok": False, "error": "Current password is incorrect."}), 403

    conn.execute("UPDATE users SET password=? WHERE id=?",
                 (generate_password_hash(new_pw), uid))
    auditlog(conn, uid, session.get("user_name", ""), "change_password", "User", uid, "Password changed.")
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "message": "Password changed successfully."})
