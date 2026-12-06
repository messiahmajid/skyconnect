"""Event channel + notification service (Assignment 3, D2).

A recorded change becomes one row in `events`. The notification service fans it
out to affected passengers. A repeated event_uid is ignored, so a retried feed
message never sends a second notice.
"""
import json
import time
import uuid

from ..db import now_ts


def record_event(conn, type_, flight_id, payload, source, event_uid=None):
    """Insert an event. Returns (event_id, is_new)."""
    event_uid = event_uid or f"{type_.upper()}-{uuid.uuid4().hex[:12]}"
    existing = conn.execute("SELECT id FROM events WHERE event_uid = ?", (event_uid,)).fetchone()
    if existing:
        return existing["id"], False
    ts = now_ts()
    eid = conn.execute(
        "INSERT INTO events (event_uid, type, flight_id, payload, source, occurred_at, received_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (event_uid, type_, flight_id, json.dumps(payload), source, ts, ts),
    ).lastrowid
    return eid, True


def notify_flight_passengers(conn, event_id, flight_id, title, body, kind="delay"):
    """Fan a flight event out to every passenger with a confirmed booking.

    Returns (count, seconds) so the 90-second requirement can be measured.
    """
    t0 = time.perf_counter()
    rows = conn.execute(
        "SELECT DISTINCT p.user_id FROM bookings b JOIN passengers p ON p.id = b.passenger_id"
        " WHERE b.flight_id = ? AND b.status = 'confirmed' AND p.user_id IS NOT NULL",
        (flight_id,),
    ).fetchall()
    ts = now_ts()
    conn.executemany(
        "INSERT OR IGNORE INTO notifications (user_id, event_id, kind, title, body, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [(r["user_id"], event_id, kind, title, body, ts) for r in rows],
    )
    return len(rows), time.perf_counter() - t0


def notify_user(conn, user_id, event_id, kind, title, body):
    conn.execute(
        "INSERT OR IGNORE INTO notifications (user_id, event_id, kind, title, body, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, event_id, kind, title, body, now_ts()),
    )
