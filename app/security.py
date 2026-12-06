"""Authentication, role-based authorization, CSRF and security headers."""
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash

from .db import TS_FMT, audit, get_db, now_ts, query_one, transaction

MAX_FAILED = 5
LOCK_MINUTES = 5
GENERIC_LOGIN_ERROR = "That email and password don't match our records."


def load_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        g.user = query_one("SELECT id, email, role, display_name FROM users WHERE id = ?", (uid,))
        if g.user is None:
            session.clear()


def authenticate(email, password):
    """Return (user_row, error_message). Same message for unknown email and wrong password."""
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if user is None or user["password_hash"] == "!":
        return None, GENERIC_LOGIN_ERROR
    if user["locked_until"] and user["locked_until"] > now_ts():
        return None, "Too many attempts. This account is paused for a few minutes."
    if not check_password_hash(user["password_hash"], password):
        with transaction(conn):
            fails = user["failed_logins"] + 1
            locked = None
            if fails >= MAX_FAILED:
                locked = (datetime.now() + timedelta(minutes=LOCK_MINUTES)).strftime(TS_FMT)
                fails = 0
            conn.execute("UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?",
                         (fails, locked, user["id"]))
            audit(conn, user["id"], "auth.failed", "users", user["id"],
                  "Wrong password" + ("; account paused" if locked else ""))
        return None, GENERIC_LOGIN_ERROR
    with transaction(conn):
        conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = ?", (user["id"],))
        audit(conn, user["id"], "auth.login", "users", user["id"], f"Signed in as {user['role']}")
    return user, None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(role):
    def deco(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("auth.login", next=request.path))
            if g.user["role"] != role:
                conn = get_db()
                with transaction(conn):
                    audit(conn, g.user["id"], "authz.denied", "route", None, request.path)
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return deco


# ---- CSRF ------------------------------------------------------------------
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, description="Your session form expired. Reload the page and try again.")


def security_headers(resp):
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "font-src 'self'; frame-ancestors 'none'; form-action 'self'")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    return resp
