"""SkyConnect prototype — Part 6 test suite.

Run:  python -m pytest -v
Each test names the requirement it covers (FR-xx / NFR-xx, see docs/TRACEABILITY.md)
and its level: functional, non-functional or acceptance.
"""
import re
import sqlite3
import threading
import time

import pytest

from app import create_app
from app.db import get_db
from app.services import rebooking
from app.services.rebooking import RebookingError

ANA = ("ana.reyes@example.com", "Passenger#2026")
JON = ("jon.bell@example.com", "Passenger#2026")
OPS = ("ops@skyconnect.test", "Operations#2026")


# ---------------------------------------------------------------- fixtures
@pytest.fixture()
def app(tmp_path):
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf(client, path):
    html = client.get(path).get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, f"no csrf token on {path}"
    return m.group(1)


def login(client, who):
    token = csrf(client, "/login")
    return client.post("/login", data={"email": who[0], "password": who[1], "csrf_token": token})


def db(app):
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    return conn


def flight_id(app, no):
    return db(app).execute("SELECT id FROM flights WHERE flight_no = ?", (no,)).fetchone()["id"]


def ana_booking(app):
    return db(app).execute(
        "SELECT b.* FROM bookings b JOIN passengers p ON p.id = b.passenger_id JOIN users u ON u.id = p.user_id"
        " WHERE u.email = ?", (ANA[0],)).fetchone()


def record_delay(client, app, flight_no="SC 1204", minutes="185", reason="WX"):
    fid = flight_id(app, flight_no)
    token = csrf(client, f"/ops/?f={fid}")
    return client.post(f"/ops/flights/{fid}/delay",
                       data={"minutes": minutes, "reason": reason, "csrf_token": token}, follow_redirects=True)


# ---------------------------------------------------------------- T01
def test_T01_successful_login_routes_each_role(client):
    """T01 · FR-01 · functional: valid credentials sign in and land on the right home page."""
    r = login(client, ANA)
    assert r.status_code == 302 and r.headers["Location"].endswith("/trips/")
    assert "MIA" in client.get("/trips/").get_data(as_text=True)
    client.post("/logout", data={"csrf_token": csrf(client, "/trips/")})
    r = login(client, OPS)
    assert r.status_code == 302 and r.headers["Location"].endswith("/ops/")
    assert "Departures" in client.get("/ops/").get_data(as_text=True)


# ---------------------------------------------------------------- T02
def test_T02_invalid_login_is_rejected_and_locks_after_five(client, app):
    """T02 · FR-01, NFR-01 · functional: wrong password and unknown email get the same message; 5 failures pause the account."""
    r1 = client.post("/login", data={"email": ANA[0], "password": "wrong", "csrf_token": csrf(client, "/login")})
    r2 = client.post("/login", data={"email": "nobody@example.com", "password": "x", "csrf_token": csrf(client, "/login")})
    msg = "That email and password don&#39;t match our records."
    assert r1.status_code == 400 and msg in r1.get_data(as_text=True)
    assert r2.status_code == 400 and msg in r2.get_data(as_text=True)
    for _ in range(4):
        client.post("/login", data={"email": ANA[0], "password": "wrong", "csrf_token": csrf(client, "/login")})
    r = client.post("/login", data={"email": ANA[0], "password": ANA[1], "csrf_token": csrf(client, "/login")})
    assert "paused" in r.get_data(as_text=True), "correct password must still be refused while locked"
    assert client.get("/trips/").status_code == 302  # still signed out


# ---------------------------------------------------------------- T03
def test_T03_main_workflow_delay_notify_rebook_confirm(client, app):
    """T03 · FR-03, FR-04, FR-05, FR-06 · acceptance: delay -> notified -> options -> rebook -> DB updated -> confirmation; with no seats left, a 3h+ delay offers a refund."""
    login(client, OPS)
    r = record_delay(client, app)
    assert "passengers notified" in r.get_data(as_text=True)

    client.post("/logout", data={"csrf_token": csrf(client, "/ops/")})
    login(client, ANA)
    trips = client.get("/trips/").get_data(as_text=True)
    assert "Delayed" in trips and "Choose another flight" in trips
    assert "SC 1204 to ATL is delayed" in client.get("/trips/inbox").get_data(as_text=True)

    b = ana_booking(app)
    page = client.get(f"/trips/{b['ref']}/options").get_data(as_text=True)
    assert "SC 1206" in page and "SC 1208" in page  # 1208 is shown but full
    idem = re.search(r'name="idem_key" value="([^"]+)"', page).group(1)
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    to = flight_id(app, "SC 1206")
    r = client.post(f"/trips/{b['ref']}/rebook", data={"flight_id": to, "idem_key": idem, "csrf_token": token})
    assert r.status_code == 302 and "/confirmed/" in r.headers["Location"]
    conf = client.get(r.headers["Location"]).get_data(as_text=True)
    assert "on <span class=\"nowrap\">SC 1206.</span>" in conf

    after = ana_booking(app)
    assert after["flight_id"] == to and after["seat"] != "14C"

    # No other flight with seats: a 3h+ delay offers a full refund (and a meal voucher for a cause SkyConnect controls).
    client.post("/logout", data={"csrf_token": csrf(client, "/trips/")})
    login(client, OPS)
    record_delay(client, app, flight_no="SC 1402", minutes="200", reason="LA")
    client.post("/logout", data={"csrf_token": csrf(client, "/ops/")})
    login(client, JON)
    conn = db(app)
    jb = conn.execute("SELECT b.ref, b.flight_id FROM bookings b JOIN passengers p ON p.id = b.passenger_id"
                      " JOIN users u ON u.id = p.user_id WHERE u.email = ?", (JON[0],)).fetchone()
    seats = conn.execute("SELECT seats_available FROM flights WHERE id = ?", (jb["flight_id"],)).fetchone()[0]
    page = client.get(f"/trips/{jb['ref']}/options").get_data(as_text=True)
    assert "There are no other flights to Dallas/Fort Worth with seats today" in page
    assert "meal voucher" in page and "get a full refund" in page
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    r = client.post(f"/trips/{jb['ref']}/refund", data={"csrf_token": token}, follow_redirects=True)
    assert "is cancelled" in r.get_data(as_text=True)
    assert conn.execute("SELECT status FROM bookings WHERE ref = ?", (jb["ref"],)).fetchone()[0] == "cancelled"
    assert conn.execute("SELECT seats_available FROM flights WHERE id = ?", (jb["flight_id"],)).fetchone()[0] == seats + 1


# ---------------------------------------------------------------- T04
def test_T04_invalid_input_is_rejected_with_clear_messages(client, app):
    """T04 · FR-01, FR-03, FR-07 · functional: bad email, bad delay values and short reasons are refused; nothing changes."""
    r = client.post("/login", data={"email": "not-an-email", "password": "x", "csrf_token": csrf(client, "/login")})
    assert "Enter an email like name@example.com." in r.get_data(as_text=True)

    login(client, OPS)
    fid = flight_id(app, "SC 1204")
    for minutes, reason, expect in [("abc", "WX", "whole number"), ("0", "WX", "between 5 and 720"),
                                    ("9999", "WX", "between 5 and 720"), ("60", "", "Choose a delay reason"),
                                    ("60", "XX", "Choose a delay reason")]:
        r = record_delay(client, app, minutes=minutes, reason=reason)
        assert expect in r.get_data(as_text=True), (minutes, reason)
    row = db(app).execute("SELECT status, est_dep, sched_dep FROM flights WHERE id = ?", (fid,)).fetchone()
    assert row["status"] == "scheduled" and row["est_dep"] == row["sched_dep"]

    f1311 = flight_id(app, "SC 1311")
    token = csrf(client, f"/ops/crew/{f1311}")
    r = client.post(f"/ops/crew/{f1311}/assign", follow_redirects=True,
                    data={"position": "FO", "slot": "1", "crew_id": "1", "reason": "x", "csrf_token": token})
    assert "Give a reason for the change" in r.get_data(as_text=True)


# ---------------------------------------------------------------- T05
def test_T05_rebooking_is_one_transaction_and_rolls_back_on_failure(client, app):
    """T05 · FR-06, NFR-05 · functional: seats, booking, request, event and audit change together, or not at all."""
    login(client, OPS)
    record_delay(client, app)
    conn = db(app)
    f1204, f1206, f1208 = (flight_id(app, n) for n in ("SC 1204", "SC 1206", "SC 1208"))
    seats = lambda fid: conn.execute("SELECT seats_available FROM flights WHERE id=?", (fid,)).fetchone()[0]  # noqa
    s1204, s1206, s1208 = seats(f1204), seats(f1206), seats(f1208)
    counts = lambda: tuple(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa
                           for t in ("rebooking_requests", "events", "audit_log"))
    b = ana_booking(app)
    uid = conn.execute("SELECT id FROM users WHERE email=?", (ANA[0],)).fetchone()[0]

    with app.app_context():
        # Failure: SC 1208 is full. Nothing may change.
        before = counts()
        with pytest.raises(RebookingError) as e:
            rebooking.confirm_rebooking(get_db(), uid, b["ref"], f1208, "key-full")
        assert e.value.code == "seat_gone"
        assert seats(f1208) == s1208 == 0 and seats(f1204) == s1204
        assert ana_booking(app)["flight_id"] == f1204 and counts() == before

        # Success: all parts change together.
        res = rebooking.confirm_rebooking(get_db(), uid, b["ref"], f1206, "key-ok")
    assert seats(f1206) == s1206 - 1 and seats(f1204) == s1204 + 1
    assert ana_booking(app)["seat"] == res.new_seat
    req = conn.execute("SELECT * FROM rebooking_requests WHERE idempotency_key='key-ok'").fetchone()
    assert req["status"] == "confirmed" and req["old_seat"] == "14C"
    assert conn.execute("SELECT COUNT(*) FROM events WHERE type='rebooked'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='booking.rebooked'").fetchone()[0] == 1

    # Replay with the same key returns the first result and does not take a second seat.
    with app.app_context():
        again = rebooking.confirm_rebooking(get_db(), uid, b["ref"], f1206, "key-ok")
    assert again.replayed and seats(f1206) == s1206 - 1


# ---------------------------------------------------------------- T06
def test_T06_authorization_restrictions(client, app):
    """T06 · FR-01, NFR-01 · functional/security: roles and ownership are enforced on every request."""
    assert client.get("/ops/").status_code == 302          # signed out -> sign in
    assert client.get("/trips/").status_code == 302

    login(client, JON)
    assert client.get("/ops/").status_code == 403          # passenger -> staff area
    assert client.get("/ops/crew").status_code == 403
    ana_ref = ana_booking(app)["ref"]
    assert client.get(f"/trips/{ana_ref}").status_code == 404           # someone else's booking
    assert client.get(f"/trips/{ana_ref}/options").status_code == 404
    r = client.post(f"/trips/{ana_ref}/rebook", data={"flight_id": "7", "idem_key": "k",
                                                      "csrf_token": csrf(client, "/trips/")})
    assert r.status_code == 404 and ana_booking(app)["seat"] == "14C"
    denied = db(app).execute("SELECT COUNT(*) FROM audit_log WHERE action='authz.denied'").fetchone()[0]
    assert denied == 2

    client.post("/logout", data={"csrf_token": csrf(client, "/trips/")})
    login(client, OPS)
    assert client.get("/trips/").status_code == 403         # staff cannot use passenger pages

    # CSRF: a form post without the token is refused.
    assert client.post(f"/ops/flights/{flight_id(app, 'SC 1204')}/delay",
                       data={"minutes": "60", "reason": "WX"}).status_code == 400


# ---------------------------------------------------------------- T07
def test_T07_failure_conditions_are_handled_safely(client, app):
    """T07 · NFR-03, FR-08 · functional: outages give honest messages, keep bookings, block crew approval."""
    login(client, OPS)
    record_delay(client, app)
    token = csrf(client, "/ops/systems")
    client.post("/ops/systems", data={"action": "reservation_online", "csrf_token": token})
    client.post("/ops/systems", data={"action": "ops_feed_online", "csrf_token": token})

    board = client.get("/ops/").get_data(as_text=True)
    assert "Saved view" in board and "Showing information saved at" in board
    f1311 = flight_id(app, "SC 1311")
    r = client.post(f"/ops/crew/{f1311}/approve", data={"csrf_token": csrf(client, f'/ops/crew/{f1311}')},
                    follow_redirects=True)
    assert "Approval blocked" in r.get_data(as_text=True)

    client.post("/logout", data={"csrf_token": csrf(client, "/ops/")})
    login(client, ANA)
    ref = ana_booking(app)["ref"]
    r = client.get(f"/trips/{ref}/options")
    body = r.get_data(as_text=True)
    assert r.status_code == 503 and "couldn" in body and "does not mean flights are full" in body
    assert ana_booking(app)["seat"] == "14C"


# ---------------------------------------------------------------- T08
def test_T08_delay_notice_reaches_passengers_within_90_seconds(client, app):
    """T08 · NFR-02 · non-functional: every affected passenger has the notice well inside 90 s; pages answer < 1 s."""
    login(client, OPS)
    fid = flight_id(app, "SC 1204")
    t0 = time.perf_counter()
    record_delay(client, app)
    elapsed = time.perf_counter() - t0
    conn = db(app)
    affected = conn.execute("SELECT COUNT(*) FROM bookings WHERE flight_id=? AND status='confirmed'", (fid,)).fetchone()[0]
    notified = conn.execute("SELECT COUNT(*) FROM notifications n JOIN events e ON e.id=n.event_id"
                            " WHERE e.type='flight_delayed' AND e.flight_id=?", (fid,)).fetchone()[0]
    assert notified == affected == 38
    assert elapsed < 90
    print(f"\n[T08] {notified} passengers notified; request round trip {elapsed * 1000:.1f} ms (limit 90 000 ms)")

    times = []
    for path in ["/ops/", f"/ops/?f={fid}", f"/ops/crew/{fid}", "/ops/log"]:
        for _ in range(5):
            s = time.perf_counter()
            assert client.get(path).status_code == 200
            times.append(time.perf_counter() - s)
    times.sort()
    p95 = times[int(len(times) * .95) - 1]
    print(f"[T08] page response p95 {p95 * 1000:.1f} ms over {len(times)} requests (limit 1000 ms)")
    assert p95 < 1.0


# ---------------------------------------------------------------- extra acceptance / integrity
def test_T09_crew_rest_conflict_blocked_then_reassigned(client, app):
    """T09 · FR-07, FR-08, FR-09 · acceptance: short-rest FO is blocked, scheduler alerted, valid replacement saved with reason; a later delay re-checks crew rest."""
    login(client, OPS)
    f1311 = flight_id(app, "SC 1311")
    page = client.get(f"/ops/crew/{f1311}").get_data(as_text=True)
    assert "Rest conflict" in page and "Rafael Okafor" in page
    conn = db(app)
    meilin = conn.execute("SELECT id FROM crew_members WHERE name='Mei Lin'").fetchone()[0]
    token = csrf(client, f"/ops/crew/{f1311}")
    r = client.post(f"/ops/crew/{f1311}/assign", follow_redirects=True,
                    data={"position": "FO", "slot": "1", "crew_id": meilin, "reason": "Try Mei Lin", "csrf_token": token})
    assert "Assignment blocked" in r.get_data(as_text=True)
    assert conn.execute("SELECT COUNT(*) FROM events WHERE type='rest_conflict'").fetchone()[0] == 1

    good = conn.execute("SELECT id FROM crew_members WHERE name='Chris Doyle'").fetchone()[0]
    r = client.post(f"/ops/crew/{f1311}/assign", follow_redirects=True,
                    data={"position": "FO", "slot": "1", "crew_id": good,
                          "reason": "Replace short-rest FO after late inbound", "csrf_token": token})
    assert "Rest check passed" in r.get_data(as_text=True)
    row = conn.execute("SELECT status FROM crew_assignments a JOIN crew_members c ON c.id=a.crew_id"
                       " WHERE c.name='Rafael Okafor' AND a.flight_id=?", (f1311,)).fetchone()
    assert row["status"] == "replaced"
    audit = conn.execute("SELECT detail FROM audit_log WHERE action='crew.assigned'").fetchone()[0]
    assert "Rafael Okafor → Chris Doyle" in audit and "late inbound" in audit

    # A long delay moves the crew's duty window: rest is re-checked on later flights automatically.
    r = record_delay(client, app, flight_no="SC 1402", minutes="360", reason="LA").get_data(as_text=True)
    assert "New rest conflict on SC 1402 and SC 1212" in r
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action='crew.recheck_conflict'").fetchone()[0] >= 1


def test_T10_last_seat_cannot_be_sold_twice(app):
    """T10 · NFR-05 · non-functional: two passengers confirm the last seat at the same moment; exactly one wins."""
    conn = db(app)
    conn.execute("UPDATE flights SET status='delayed' WHERE flight_no='SC 1204'")
    f1206 = flight_id(app, "SC 1206")
    conn.execute("UPDATE flights SET seats_available=1 WHERE id=?", (f1206,))
    conn.commit()
    pax = conn.execute(
        "SELECT b.ref, p.user_id FROM bookings b JOIN passengers p ON p.id=b.passenger_id"
        " WHERE b.flight_id=(SELECT id FROM flights WHERE flight_no='SC 1204') LIMIT 2").fetchall()
    results, barrier = [], threading.Barrier(2)

    def attempt(ref, uid, key):
        with app.app_context():
            barrier.wait()
            try:
                rebooking.confirm_rebooking(get_db(), uid, ref, f1206, key)
                results.append("ok")
            except RebookingError as e:
                results.append(e.code)

    threads = [threading.Thread(target=attempt, args=(p["ref"], p["user_id"], f"race-{i}")) for i, p in enumerate(pax)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ok", "seat_gone"]
    assert conn.execute("SELECT seats_available FROM flights WHERE id=?", (f1206,)).fetchone()[0] == 0
