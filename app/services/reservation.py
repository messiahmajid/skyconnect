"""Integration layer stub for the airline reservation system (Assignment 3, D3).

In the real design the reservation system is the final source for seats and
tickets. In the prototype the same SQLite file stands in for it, but every call
goes through this adapter so failures can be simulated and handled the way the
Assignment 2 error flows describe.
"""
from ..db import get_setting, now_ts


class ReservationUnavailable(Exception):
    """The reservation system did not respond. Nothing has changed."""


def ensure_online():
    if get_setting("reservation_online", "1") != "1":
        raise ReservationUnavailable("Reservation system did not respond")


def search_alternatives(conn, booking, original):
    """Flights on the same route that leave after now, excluding the original.

    Returns all matches including full flights (UI shows them as FULL) so the
    passenger can see why an option is not offered.
    """
    ensure_online()
    return conn.execute(
        "SELECT f.*, a.type AS aircraft_type FROM flights f LEFT JOIN aircraft a ON a.id = f.aircraft_id"
        " WHERE f.origin = ? AND f.destination = ? AND f.id != ? AND f.status != 'cancelled'"
         " AND f.est_dep > ?"
        " ORDER BY f.est_dep",
        (original["origin"], original["destination"], original["id"], now_ts()),
    ).fetchall()
