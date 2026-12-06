"""Passenger self-service rebooking (Assignment 2, UC 2.2.1-2.2.3).

confirm_rebooking() runs as ONE database transaction:
  re-check ownership and booking state -> take a seat on the new flight only if
  one is still free -> release the old seat -> move the booking -> store the
  request and its result -> record the event, notice and audit entry.
If any step fails the whole transaction rolls back and the original booking is
unchanged.
"""
import random
from dataclasses import dataclass

from ..db import audit, now_ts, transaction
from . import reservation
from .events import notify_user, record_event

DISRUPTED = ("delayed", "cancelled")
REFUND_DELAY_MIN = 180          # US DOT: a domestic delay of 3 hours or more is a significant change
CONTROLLABLE = ("MX", "CR", "LA")  # causes the airline controls: meal voucher offered
MEAL_VOUCHER_USD = 15


def _delay_minutes(booking):
    from datetime import datetime
    fmt = "%Y-%m-%dT%H:%M:%S"
    return int((datetime.strptime(booking["est_dep"], fmt) - datetime.strptime(booking["sched_dep"], fmt))
               .total_seconds() // 60)


def care_for(booking):
    """What the passenger is owed for this disruption, besides another flight."""
    mins = _delay_minutes(booking)
    cancelled = booking["flight_status"] == "cancelled"
    significant = cancelled or mins >= REFUND_DELAY_MIN
    return {"delay_minutes": mins, "refund": significant,
            "meal": significant and booking["delay_reason"] in CONTROLLABLE,
            "meal_usd": MEAL_VOUCHER_USD}


def refund_booking(conn, user_id, ref):
    """Cancel a significantly disrupted booking and refund it. Seat goes back to the flight."""
    with transaction(conn):
        booking = booking_for_user(conn, user_id, ref)
        if booking is None:
            raise RebookingError("not_found", "We could not find that booking under your account.")
        if booking["status"] != "confirmed":
            raise RebookingError("invalid", "This booking is already cancelled.")
        if booking["flight_status"] not in DISRUPTED or not care_for(booking)["refund"]:
            raise RebookingError("invalid", "A refund opens when your flight is cancelled or delayed 3 hours or more.")
        conn.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking["id"],))
        conn.execute("UPDATE flights SET seats_available = seats_available + 1 WHERE id = ? "
                     "AND seats_available < seats_total", (booking["flight_id"],))
        eid, _ = record_event(conn, "booking_refunded", booking["flight_id"],
                              {"ref": booking["ref"], "flight": booking["flight_no"], "seat": booking["seat"],
                               "delay_minutes": _delay_minutes(booking)}, "passenger-app")
        notify_user(conn, user_id, eid, "refund", f"Trip {booking['ref']} cancelled and refunded",
                    f"Your {booking['flight_no']} booking is cancelled. The full fare goes back to your original "
                    f"payment within 7 business days.")
        audit(conn, user_id, "booking.refunded", "bookings", booking["id"],
              f"{booking['ref']}: {booking['flight_no']} seat {booking['seat']} released; refund after "
              f"{_delay_minutes(booking)} min delay")
    return booking


class RebookingError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class RebookingResult:
    request_id: int
    booking_ref: str
    new_flight_id: int
    new_seat: str
    replayed: bool = False


def booking_for_user(conn, user_id, ref):
    """Return the booking only if it belongs to this user. Otherwise None.

    The caller shows the same 'not found' message in both cases, so the app
    never confirms that someone else's booking exists.
    """
    return conn.execute(
        "SELECT b.*, f.flight_no, f.origin, f.destination, f.status AS flight_status, f.est_dep, f.est_arr,"
        " f.sched_dep, f.sched_arr, f.gate, f.delay_reason, p.first_name, p.last_name"
        " FROM bookings b JOIN passengers p ON p.id = b.passenger_id JOIN flights f ON f.id = b.flight_id"
        " WHERE b.ref = ? AND p.user_id = ?",
        (ref.upper(), user_id),
    ).fetchone()


def options_for(conn, booking):
    original = conn.execute("SELECT * FROM flights WHERE id = ?", (booking["flight_id"],)).fetchone()
    return reservation.search_alternatives(conn, booking, original)


def _free_seat(conn, flight_id, salt):
    taken = {r["seat"] for r in conn.execute(
        "SELECT seat FROM bookings WHERE flight_id = ? AND status = 'confirmed'", (flight_id,))}
    rng = random.Random(salt)
    rows = list(range(8, 35))
    rng.shuffle(rows)
    for row in rows:
        for letter in rng.sample("ABCDEF", 6):
            seat = f"{row}{letter}"
            if seat not in taken:
                return seat
    raise RebookingError("seat_gone", "No seat could be allocated on that flight.")


def confirm_rebooking(conn, user_id, ref, to_flight_id, idem_key):
    if not idem_key or len(idem_key) > 64:
        raise RebookingError("invalid", "This request is missing its confirmation key. Reload and try again.")

    # Replay protection: the same confirmation key returns the first result.
    prior = conn.execute(
        "SELECT r.*, b.ref FROM rebooking_requests r JOIN bookings b ON b.id = r.booking_id"
        " WHERE r.idempotency_key = ?", (idem_key,)).fetchone()
    if prior:
        if prior["status"] == "confirmed":
            return RebookingResult(prior["id"], prior["ref"], prior["to_flight_id"], prior["new_seat"], True)
        raise RebookingError("rejected", prior["reason"] or "This request was already rejected.")

    reservation.ensure_online()

    with transaction(conn):
        booking = booking_for_user(conn, user_id, ref)
        if booking is None:
            raise RebookingError("not_found", "We could not find that booking under your account.")
        if booking["status"] != "confirmed":
            raise RebookingError("invalid", "This booking is no longer active.")
        if booking["flight_status"] not in DISRUPTED:
            raise RebookingError("invalid", "Self-service rebooking opens when your flight is delayed or cancelled.")
        target = conn.execute("SELECT * FROM flights WHERE id = ?", (to_flight_id,)).fetchone()
        if (target is None or target["id"] == booking["flight_id"]
                or target["origin"] != booking["origin"] or target["destination"] != booking["destination"]
                or target["status"] == "cancelled" or target["est_dep"] <= now_ts()):
            raise RebookingError("invalid", "That flight is not a valid replacement for this trip.")

        # Take the seat only if one is still free. Zero rows changed = someone else got it.
        took = conn.execute(
            "UPDATE flights SET seats_available = seats_available - 1, version = version + 1"
            " WHERE id = ? AND seats_available > 0", (target["id"],)).rowcount
        if took != 1:
            raise RebookingError("seat_gone", f"The last seat on {target['flight_no']} was just taken. "
                                              "Your booking has not changed. Please pick another flight.")
        conn.execute(
            "UPDATE flights SET seats_available = MIN(seats_total, seats_available + 1), version = version + 1"
            " WHERE id = ?", (booking["flight_id"],))

        new_seat = _free_seat(conn, target["id"], f"{booking['id']}-{target['id']}")
        conn.execute("UPDATE bookings SET flight_id = ?, seat = ? WHERE id = ?",
                     (target["id"], new_seat, booking["id"]))
        ts = now_ts()
        req_id = conn.execute(
            "INSERT INTO rebooking_requests (booking_id, from_flight_id, to_flight_id, old_seat, new_seat,"
            " idempotency_key, status, requested_by, created_at, completed_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'confirmed', ?, ?, ?)",
            (booking["id"], booking["flight_id"], target["id"], booking["seat"], new_seat, idem_key,
             user_id, ts, ts)).lastrowid
        eid, _ = record_event(conn, "rebooked", target["id"],
                              {"booking": booking["ref"], "from": booking["flight_no"],
                               "to": target["flight_no"], "seat": new_seat}, "passenger-app")
        notify_user(conn, user_id, eid, "rebooked",
                    f"You're on {target['flight_no']}",
                    f"Your booking {booking['ref']} moved from {booking['flight_no']} to {target['flight_no']}. "
                    f"Your new seat is {new_seat}. Seat {booking['seat']} on {booking['flight_no']} was released.")
        audit(conn, user_id, "booking.rebooked", "bookings", booking["id"],
              f"{booking['ref']}: {booking['flight_no']} {booking['seat']} -> {target['flight_no']} {new_seat}")

    return RebookingResult(req_id, booking["ref"], target["id"], new_seat)


def record_rejection(conn, user_id, ref, to_flight_id, idem_key, reason):
    """Keep a record of a failed attempt (A3: each transaction has a clear result)."""
    booking = booking_for_user(conn, user_id, ref)
    if booking is None or not idem_key:
        return
    try:
        with transaction(conn):
            conn.execute(
                "INSERT OR IGNORE INTO rebooking_requests (booking_id, from_flight_id, to_flight_id, old_seat,"
                " idempotency_key, status, reason, requested_by, created_at, completed_at)"
                " VALUES (?, ?, ?, ?, ?, 'rejected', ?, ?, ?, ?)",
                (booking["id"], booking["flight_id"], to_flight_id, booking["seat"], idem_key, reason,
                 user_id, now_ts(), now_ts()))
    except Exception:  # never let logging a failure hide the original error
        pass
