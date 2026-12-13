"""Flask entry point for the market system. Run with:py -3 -m backend.app """
import os
import secrets
import sys
import threading

from flask import Flask, jsonify, redirect, send_from_directory, session

from .auth import auth_bp
from .api.core import core_bp, run_scheduled_automations
# db_sqlite_backup
from .db import (
    DB_PATH,
    deployment_reset_preview,
    get_db,
    init_db,
    reset_deployment_data,
)
from .api import core as core_api

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML_DIR = os.path.join(ROOT_DIR, "html")
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")


def _load_local_env():
    """Read simple KEY=value entries without overriding machine environment."""
    path = os.path.join(ROOT_DIR, ".env")
    try:
        with open(path, encoding="utf-8") as env_file:
            for line in env_file:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                value = value.strip()
                while len(value) >= 2 and value[0] in "\"'" and value[-1] in "\"'":
                    value = value[1:-1].strip()
                os.environ.setdefault(key.strip().lstrip("\ufeff"), value.strip())
    except OSError:
        pass


_load_local_env()

app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=os.environ.get("PMSVS_SECRET_KEY") or secrets.token_hex(32),
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
    UPLOAD_FOLDER=UPLOAD_DIR,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
app.register_blueprint(auth_bp)
app.register_blueprint(core_bp)


@app.get("/")
def home():
    return redirect("/html/index.html")


@app.get("/portal")
def portal():
    return send_from_directory(HTML_DIR, "portal.html")


@app.get("/collector")
def collector_page():
    return redirect("/portal?view=collector")


@app.get("/pay/<reference>")
def public_bill(reference):
    return core_api.public_payment_page(reference)


@app.get("/pay/<reference>/return")
def public_bill_return(reference):
    return core_api.public_payment_page(reference, returned=True)


@app.get("/html/<path:page>")
def html_page(page):
    allowed = {"index.html", "login.html", "register.html", "portal.html"}
    if page not in allowed:
        return redirect("/portal" if "user_id" in session else "/html/login.html")
    return send_from_directory(HTML_DIR, page)


@app.get("/css/<path:asset>")
def css_asset(asset):
    return send_from_directory(os.path.join(ROOT_DIR, "css"), asset)


@app.get("/js/<path:asset>")
def js_asset(asset):
    return send_from_directory(os.path.join(ROOT_DIR, "js"), asset)


@app.get("/image/<path:asset>")
def image_asset(asset):
    return send_from_directory(os.path.join(ROOT_DIR, "image"), asset)


@app.errorhandler(413)
def payload_too_large(_error):
    return jsonify({"ok": False, "error": "Uploaded files must be smaller than 12 MB."}), 413


@app.errorhandler(404)
def not_found(_error):
    return jsonify({"ok": False, "error": "Page or record not found."}), 404


def resetD():
    if not os.path.isfile(DB_PATH):
        raise SystemExit(f"Database not found: {DB_PATH}. Start the app once before resetting.")

    conn = get_db()
    try:
        preview = deployment_reset_preview(conn, UPLOAD_DIR)
        print(f"Database: {DB_PATH}")
        print(
            "Administrator retained: "
            f"{preview['admin']['name']} ({preview['admin']['username']})"
        )
        print(f"Stall records retained and set to Available: {preview['stall_count']}")
        print("Records to clear:")
        for table, count in preview["record_counts"].items():
            print(f"  {table}: {count}")
        print(f"Uploaded files to remove: {preview['upload_count']}")
        print("Reference catalogs will be retained.")
        print("This operation is irreversible.")
        if input("Type RESETD to continue: ") != "RESETD":
            print("Reset cancelled; no data was changed.")
            return

        result = reset_deployment_data(conn, UPLOAD_DIR)
        print(
            f"Reset complete. Preserved {result['stalls_preserved']} stalls; "
            f"removed {result['uploads_removed']} uploaded files."
        )
        print("The administrator now has one unread welcome notification.")
    finally:
        conn.close()


def main():
    if len(sys.argv) > 1:
        if sys.argv[1:] != ["resetD"]:
            raise SystemExit("Usage: py -3 -m backend.app [resetD]")
        resetD()
        return

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    init_db()
    stop_automations = threading.Event()

    def automation_worker():
        while not stop_automations.wait(60):
            try:
                run_scheduled_automations()
            except Exception:
                app.logger.exception("Scheduled rent and application maintenance did not complete")

    run_scheduled_automations()
    worker = threading.Thread(target=automation_worker, name="market-scheduled-automations", daemon=True)
    worker.start()
    try:
        app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
    finally:
        stop_automations.set()
        worker.join(timeout=2)


init_db()

@app.route("/api/debug-db")
def debug_db():
    from backend.db import DATABASE_URL, get_db
    host = DATABASE_URL.split("@")[-1].split("/")[0] if "@" in DATABASE_URL else "NONE"
    conn = get_db()
    users = [dict(r) for r in conn.execute("SELECT id, username, role FROM users")]
    conn.close()
    return {"host": host, "user_count": len(users), "users": users}

if __name__ == "__main__":
    main()
