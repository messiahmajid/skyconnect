"""SkyConnect Smart Flight Operations — prototype application factory.

Layers (Assignment 3, D1):
  routes/    presentation: HTTP handlers + templates
  services/  rules: rebooking, crew rest checks, events/notifications,
             and the integration adapter for the reservation system
  db.py      data access (SQLite, parameterised SQL, explicit transactions)
"""
import os
import secrets

from flask import Flask, g, render_template

from . import db, security
from .filters import register_filters


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    key_file = os.path.join(app.instance_path, "secret_key")
    if not os.path.exists(key_file):
        with open(key_file, "w") as fh:
            fh.write(secrets.token_hex(32))
    with open(key_file) as fh:
        secret = fh.read().strip()

    app.config.update(
        SECRET_KEY=os.environ.get("SKYCONNECT_SECRET", secret),
        DATABASE=os.path.join(app.instance_path, "skyconnect.db"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    if not db.is_initialised(app.config["DATABASE"]):
        db.init_db(app.config["DATABASE"])

    app.teardown_appcontext(db.close_db)
    app.before_request(security.load_user)
    app.before_request(security.check_csrf)
    app.after_request(security.security_headers)
    app.jinja_env.globals["csrf_token"] = security.csrf_token
    register_filters(app)

    @app.context_processor
    def inject_counts():
        unread = 0
        if getattr(g, "user", None) is not None and g.user["role"] == "passenger":
            row = db.query_one("SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND read_at IS NULL",
                               (g.user["id"],))
            unread = row["n"]
        crew_alerts = 0
        if getattr(g, "user", None) is not None and g.user["role"] == "ops":
            # Scheduler alert: flights still departing whose crew has a rest conflict or an open position.
            from .services import crew as crewsvc
            conn = db.get_db()
            online = db.get_setting("ops_feed_online", "1") == "1"
            for f in conn.execute("SELECT id FROM flights WHERE est_dep > ?", (db.now_ts(),)):
                if crewsvc.crew_status(crewsvc.flight_crew(conn, f["id"], online)) in ("conflict", "gap"):
                    crew_alerts += 1
        return {"unread_count": unread, "crew_alerts": crew_alerts}

    from .routes import auth, ops, passenger
    app.register_blueprint(auth.bp)
    app.register_blueprint(passenger.bp)
    app.register_blueprint(ops.bp)

    def error_page(code, title, line, hint):
        def handler(err):
            desc = getattr(err, "description", None)
            if code == 400 and desc:
                hint_ = desc
            else:
                hint_ = hint
            return render_template("error.html", code=code, title=title, line=line, hint=hint_), code
        return handler

    app.register_error_handler(400, error_page(400, "Check-in refused", "Bad request",
                                               "Something in that request was not valid."))
    app.register_error_handler(403, error_page(403, "Staff only", "Authorised personnel beyond this point",
                                               "Your account does not have access to this area. "
                                               "The attempt has been recorded."))
    app.register_error_handler(404, error_page(404, "Gate not found", "This page is not on today's board",
                                               "Check the address, or go back to your trip."))
    app.register_error_handler(500, error_page(500, "Systems delay", "We hit a problem on our side",
                                               "Nothing was changed. Please try again in a moment."))
    return app
