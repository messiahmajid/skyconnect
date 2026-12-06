import re

from flask import Blueprint, g, redirect, render_template, request, session, url_for

from ..db import query_all
from ..security import authenticate

bp = Blueprint("auth", __name__)
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$")


def home_for(user):
    return url_for("ops.board") if user["role"] == "ops" else url_for("passenger.trips")


@bp.route("/")
def index():
    if g.user:
        return redirect(home_for(g.user))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    errors, email = {}, ""
    if request.method == "GET" and g.user:
        return redirect(home_for(g.user))
    if request.method == "POST":
        email = (request.form.get("email") or "").strip()
        password = request.form.get("password") or ""
        if not email:
            errors["email"] = "Enter your email address."
        elif not EMAIL_RE.match(email) or len(email) > 254:
            errors["email"] = "Enter an email like name@example.com."
        if not password:
            errors["password"] = "Enter your password."
        elif len(password) > 128:
            errors["password"] = "That password is too long."
        if not errors:
            user, err = authenticate(email, password)
            if user:
                session.clear()
                session["uid"] = user["id"]
                session.permanent = True
                nxt = request.args.get("next", "")
                if nxt.startswith("/") and not nxt.startswith("//"):
                    return redirect(nxt)
                return redirect(home_for(user))
            errors["form"] = err
    board = query_all(
        "SELECT flight_no, destination, est_dep, gate, status FROM flights ORDER BY sched_dep LIMIT 7")
    return render_template("login.html", errors=errors, email=email, board=board), (400 if errors else 200)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
