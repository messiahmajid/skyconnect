import secrets

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..db import get_db, now_ts, query_all, query_one, transaction
from ..security import role_required
from ..services import rebooking
from ..services.rebooking import RebookingError
from ..services.reservation import ReservationUnavailable

bp = Blueprint("passenger", __name__, url_prefix="/trips")


def _get_booking_or_404(ref):
    if not ref or len(ref) != 6 or not ref.isalnum():
        abort(404)
    b = rebooking.booking_for_user(get_db(), g.user["id"], ref)
    if b is None:
        abort(404)  # same response whether it does not exist or is someone else's
    return b


@bp.route("/")
@role_required("passenger")
def trips():
    bookings = query_all(
        "SELECT b.*, f.flight_no, f.origin, f.destination, f.status AS flight_status, f.est_dep, f.est_arr,"
        " f.sched_dep, f.sched_arr, f.gate, f.delay_reason, p.first_name, p.last_name"
        " FROM bookings b JOIN passengers p ON p.id = b.passenger_id JOIN flights f ON f.id = b.flight_id"
        " WHERE p.user_id = ? AND b.status = 'confirmed' ORDER BY f.est_dep", (g.user["id"],))
    notes = query_all("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 6", (g.user["id"],))
    return render_template("passenger/trips.html", bookings=bookings, notes=notes)


@bp.route("/<ref>")
@role_required("passenger")
def trip(ref):
    b = _get_booking_or_404(ref)
    history = query_all(
        "SELECT r.*, ff.flight_no AS from_no, tf.flight_no AS to_no FROM rebooking_requests r"
        " JOIN flights ff ON ff.id = r.from_flight_id JOIN flights tf ON tf.id = r.to_flight_id"
        " WHERE r.booking_id = ? ORDER BY r.id DESC", (b["id"],))
    notes = query_all("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 8", (g.user["id"],))
    return render_template("passenger/trip.html", b=b, history=history, notes=notes)


@bp.route("/<ref>/options")
@role_required("passenger")
def options(ref):
    b = _get_booking_or_404(ref)
    if b["flight_status"] not in rebooking.DISRUPTED:
        flash("Self-service rebooking opens when your flight is delayed or cancelled.", "info")
        return redirect(url_for("passenger.trip", ref=b["ref"]))
    try:
        opts = rebooking.options_for(get_db(), b)
    except ReservationUnavailable:
        return render_template("passenger/options.html", b=b, opts=None, unavailable=True), 503
    return render_template("passenger/options.html", b=b, opts=opts, unavailable=False,
                           idem_key=secrets.token_urlsafe(18), now=now_ts())


@bp.route("/<ref>/rebook", methods=["POST"])
@role_required("passenger")
def rebook(ref):
    b = _get_booking_or_404(ref)
    raw = request.form.get("flight_id", "")
    idem = request.form.get("idem_key", "")
    if not raw.isdigit():
        flash("Choose one of the flights before confirming.", "error")
        return redirect(url_for("passenger.options", ref=b["ref"]))
    conn = get_db()
    try:
        result = rebooking.confirm_rebooking(conn, g.user["id"], b["ref"], int(raw), idem)
    except ReservationUnavailable:
        flash("We couldn't reach the reservation system, so nothing was changed. "
              "Your original booking is still valid. Try again in a moment.", "error")
        return redirect(url_for("passenger.trip", ref=b["ref"]))
    except RebookingError as e:
        rebooking.record_rejection(conn, g.user["id"], b["ref"], int(raw), idem, e.message)
        flash(e.message, "error")
        if e.code == "not_found":
            abort(404)
        return redirect(url_for("passenger.options", ref=b["ref"]))
    return redirect(url_for("passenger.confirmed", ref=result.booking_ref, rid=result.request_id))


@bp.route("/<ref>/confirmed/<int:rid>")
@role_required("passenger")
def confirmed(ref, rid):
    b = _get_booking_or_404(ref)
    req = query_one(
        "SELECT r.*, ff.flight_no AS from_no, ff.est_dep AS from_dep FROM rebooking_requests r"
        " JOIN flights ff ON ff.id = r.from_flight_id WHERE r.id = ? AND r.booking_id = ?", (rid, b["id"]))
    if req is None:
        abort(404)
    return render_template("passenger/confirmed.html", b=b, req=req)


@bp.route("/inbox")
@role_required("passenger")
def inbox():
    notes = query_all("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC", (g.user["id"],))
    conn = get_db()
    with transaction(conn):
        conn.execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL",
                     (now_ts(), g.user["id"]))
    return render_template("passenger/inbox.html", notes=notes)
