"""Synthetic seed data. No real passenger or employee information is used.

Times are anchored to the hour the database is created, so the demo
always shows flights "later today" whenever it is run.
"""
import json
import random
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from .services.crew import duty_window, REQUIRED_REST_MIN

FMT = "%Y-%m-%dT%H:%M:%S"

DEMO_PASSWORD_PASSENGER = "Passenger#2026"

# Extra passenger accounts, each showing a different trip situation.
DEMO_EXTRA = [
    ("Priya", "Shah", "priya.shah@example.com", "SC 1610", "17D", "Economy"),     # Boston, gate not yet assigned
    ("Marcus", "Hill", "marcus.hill@example.com", "SC 1311", "2A", "Business"),   # San Juan, Business cabin
    ("Sofia", "Alvarez", "sofia.alvarez@example.com", "SC 1820", "11F", "Economy"),  # Bogota, international
]
DEMO_PASSWORD_OPS = "Operations#2026"

AIRCRAFT = [
    ("N412SC", "A320-200", "ready", None),
    ("N418SC", "A320-200", "ready", None),
    ("N421SC", "A321neo", "ready", None),
    ("N433SC", "737-800", "maintenance", "Hydraulic pump B inspection open. Est. release 2h."),
    ("N437SC", "737-800", "ready", None),
    ("N440SC", "A321neo", "ready", None),
    ("N452SC", "E175", "ready", None),
    ("N455SC", "E175", "ready", None),
    ("N461SC", "A320-200", "ready", None),
    ("N466SC", "737 MAX 8", "ready", None),
    ("N470SC", "A321neo", "unknown", "No status message received from aircraft messaging."),
    ("N474SC", "737-800", "ready", None),
]

# flight_no, origin, dest, dep offset (min from anchor), block minutes, tail, gate, seats_total, seats_available
FLIGHTS = [
    ("SC 1402", "MIA", "DFW", 70, 205, "N412SC", "D17", 150, 4),
    ("SC 1204", "MIA", "ATL", 130, 115, "N418SC", "D24", 150, 0),
    ("SC 1508", "MIA", "JFK", 165, 185, "N433SC", "D9", 160, 12),
    ("SC 1311", "MIA", "SJU", 180, 160, "N452SC", "E6", 76, 8),
    ("SC 1712", "MIA", "ORD", 215, 200, "N437SC", "D31", 160, 19),
    ("SC 2004", "MIA", "PAP", 250, 110, "N455SC", "E11", 76, 14),
    ("SC 1206", "MIA", "ATL", 270, 115, "N421SC", "D22", 190, 6),
    ("SC 1610", "MIA", "BOS", 300, 200, "N461SC", None, 150, 27),
    ("SC 1208", "MIA", "ATL", 375, 115, "N440SC", "D26", 190, 0),
    ("SC 1820", "MIA", "BOG", 410, 225, "N466SC", "F4", 172, 33),
    ("SC 1922", "MIA", "LAX", 450, 345, "N470SC", "D40", 190, 41),
    ("SC 1210", "MIA", "ATL", 520, 115, "N474SC", "D24", 150, 23),
    ("SC 1212", "MIA", "ATL", 1230, 115, "N418SC", "D24", 150, 58),
]

CREW = {
    "CA": ["Elena Marsh", "David Cho", "Priya Natarajan", "Tomás Ibarra", "Grace Holm",
           "Henrik Vos", "Aisha Bello", "Martin Keane", "Lea Moreau", "Victor Hale", "Ingrid Solberg",
           "Kofi Mensah", "Laura Bianchi", "Samir Haddad", "Ellen Park"],
    "FO": ["Rafael Okafor", "Mei Lin", "Jonah Pratt", "Sofia Brandt", "Kwame Asante",
           "Clara Ruiz", "Ivan Petrov", "Nora Quinn", "Dev Malhotra", "Tariq Aziz", "Julia Novak",
           "Ben Okoro", "Alma Reyes", "Chris Doyle", "Lena Fischer"],
    "FA": ["Lucia Ferreira", "Ben Adler", "Nadia Haddad", "Owen Price", "Hana Sato",
           "Marco Vidal", "Zoe Laurent", "Isaac Ruiz", "Amara Diallo", "Felix Novak",
           "Ruth Kim", "Sam Ortega", "Ines Duarte", "Theo Grant", "Yara Mendes",
           "Paul Svensson", "Lina Haddad", "Omar Farouk", "Kate Byrne", "Jules Martin",
           "Rosa Lima", "Eli Cohen", "Maya Brooks", "Noel Silva", "Ada Nwosu", "Luca Bruno",
           "Iris Wong", "Hugo Lefèvre", "Mira Shah", "Dan Kowalski", "Elsa Berg"],
}

FIRST = ["Maria", "James", "Camila", "Daniel", "Sophie", "Luis", "Emma", "Kenji", "Olivia",
         "Mateo", "Chloe", "Ravi", "Isabel", "Noah", "Fatima", "Lucas", "Ava", "Diego",
         "Hannah", "Pierre", "Valentina", "Samuel", "Leila", "Gabriel", "Nina", "Andre"]
LAST = ["Alvarez", "Brown", "Castillo", "Dubois", "Evans", "Fontaine", "Garcia", "Hughes",
        "Ito", "Jean-Baptiste", "Khan", "Lopez", "Morales", "Nguyen", "Ortiz", "Park",
        "Quintero", "Rossi", "Silva", "Torres", "Ueda", "Vargas", "Walsh", "Young"]


def _ts(dt):
    return dt.strftime(FMT)


def _ref(rng):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(rng.choice(alphabet) for _ in range(6))


def _seat(rng, used):
    while True:
        s = f"{rng.randint(8, 34)}{rng.choice('ABCDEF')}"
        if s not in used:
            used.add(s)
            return s


def seed(conn, anchor=None):
    rng = random.Random(412)
    anchor = anchor or datetime.now().replace(minute=0, second=0, microsecond=0)
    stamp = _ts(anchor - timedelta(minutes=4))

    # ---- users -------------------------------------------------------------
    ops_hash = generate_password_hash(DEMO_PASSWORD_OPS)
    pax_hash = generate_password_hash(DEMO_PASSWORD_PASSENGER)
    cur = conn.execute(
        "INSERT INTO users (email, password_hash, role, display_name) VALUES (?, ?, 'ops', ?)",
        ("ops@skyconnect.test", ops_hash, "R. Alvarado — Ops Control MIA"),
    )

    def add_passenger(first, last, email=None, pw_hash="!"):
        email = email or f"{first}.{last}.{rng.randint(100, 999)}@example.com".lower().replace("'", "")
        uid = conn.execute(
            "INSERT INTO users (email, password_hash, role, display_name) VALUES (?, ?, 'passenger', ?)",
            (email, pw_hash, f"{first} {last}"),
        ).lastrowid
        return conn.execute(
            "INSERT INTO passengers (user_id, first_name, last_name) VALUES (?, ?, ?)",
            (uid, first, last),
        ).lastrowid

    ana = add_passenger("Ana", "Reyes", "ana.reyes@example.com", pax_hash)
    jon = add_passenger("Jon", "Bell", "jon.bell@example.com", pax_hash)

    # ---- aircraft & flights ------------------------------------------------
    tail_id = {}
    for tail, typ, status, note in AIRCRAFT:
        tail_id[tail] = conn.execute(
            "INSERT INTO aircraft (tail, type, status, status_note, status_updated_at) VALUES (?, ?, ?, ?, ?)",
            (tail, typ, status, note, stamp),
        ).lastrowid

    flight_id = {}
    for no, o, d, off, block, tail, gate, total, avail in FLIGHTS:
        dep = anchor + timedelta(minutes=off)
        arr = dep + timedelta(minutes=block)
        flight_id[no] = conn.execute(
            "INSERT INTO flights (flight_no, origin, destination, sched_dep, sched_arr, est_dep, est_arr,"
            " status, gate, gate_updated_at, aircraft_id, seats_total, seats_available)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?, ?)",
            (no, o, d, _ts(dep), _ts(arr), _ts(dep), _ts(arr), gate, stamp if gate else None,
             tail_id[tail], total, avail),
        ).lastrowid

    # ---- bookings ----------------------------------------------------------
    seats_used = {no: set() for no, *_ in FLIGHTS}

    def book(pid, no, seat=None):
        seat = seat or _seat(rng, seats_used[no])
        seats_used[no].add(seat)
        conn.execute(
            "INSERT INTO bookings (ref, passenger_id, flight_id, seat, status) VALUES (?, ?, ?, ?, 'confirmed')",
            (_ref(rng), pid, flight_id[no], seat),
        )

    book(ana, "SC 1204", "14C")
    book(jon, "SC 1402", "22A")
    counts = {"SC 1204": 37, "SC 1402": 18, "SC 1311": 12, "SC 1508": 15, "SC 1712": 10,
              "SC 2004": 14, "SC 1206": 9, "SC 1610": 8, "SC 1820": 7, "SC 1922": 6, "SC 1210": 5}
    for no, n in counts.items():
        for _ in range(n):
            pid = add_passenger(rng.choice(FIRST), rng.choice(LAST))
            book(pid, no)

    # ---- more demo passengers (own random source, so the data above does not change)
    rng2 = random.Random(2026)
    taken_refs = {r[0] for r in conn.execute("SELECT ref FROM bookings")}
    for first, last, email, no, seat, cabin in DEMO_EXTRA:
        pid = add_passenger(first, last, email, pax_hash)
        ref = _ref(rng2)
        while ref in taken_refs:
            ref = _ref(rng2)
        taken_refs.add(ref)
        if seat in seats_used[no]:
            seat = _seat(rng2, seats_used[no])
        seats_used[no].add(seat)
        conn.execute("INSERT INTO bookings (ref, passenger_id, flight_id, seat, cabin, status)"
                     " VALUES (?, ?, ?, ?, ?, 'confirmed')", (ref, pid, flight_id[no], seat, cabin))

    # ---- crew, duty history, generated draft roster ------------------------
    crew_ids = {"CA": [], "FO": [], "FA": []}
    for pos, names in CREW.items():
        for i, name in enumerate(names):
            cid = conn.execute(
                "INSERT INTO crew_members (staff_no, name, position) VALUES (?, ?, ?)",
                (f"{pos}{381 + i * 7 + len(pos)}", name, pos),
            ).lastrowid
            crew_ids[pos].append(cid)
            # Previous duty: most crew finished yesterday evening (plenty of rest).
            end = anchor - timedelta(hours=rng.randint(13, 20))
            conn.execute(
                "INSERT INTO duty_periods (crew_id, start_at, end_at) VALUES (?, ?, ?)",
                (cid, _ts(end - timedelta(hours=7)), _ts(end)),
            )

    # Rafael Okafor (FO) flew a late inbound and was released only 4h before anchor.
    okafor = crew_ids["FO"][0]
    conn.execute("DELETE FROM duty_periods WHERE crew_id = ?", (okafor,))
    conn.execute(
        "INSERT INTO duty_periods (crew_id, start_at, end_at) VALUES (?, ?, ?)",
        (okafor, _ts(anchor - timedelta(hours=11)), _ts(anchor - timedelta(hours=4))),
    )
    # Mei Lin (FO) is also short on rest: released 3h ago.
    meilin = crew_ids["FO"][1]
    conn.execute("DELETE FROM duty_periods WHERE crew_id = ?", (meilin,))
    conn.execute(
        "INSERT INTO duty_periods (crew_id, start_at, end_at) VALUES (?, ?, ?)",
        (meilin, _ts(anchor - timedelta(hours=9)), _ts(anchor - timedelta(hours=3))),
    )
    # One cabin crew member reported sick.
    conn.execute("UPDATE crew_members SET available = 0 WHERE id = ?", (crew_ids["FA"][5],))

    # Simple generated roster: walk flights in time order, give each slot the next
    # crew member whose last duty ended long enough ago and who is free.
    busy_until = {}
    for cid in crew_ids["CA"] + crew_ids["FO"] + crew_ids["FA"]:
        row = conn.execute("SELECT MAX(end_at) AS e FROM duty_periods WHERE crew_id = ?", (cid,)).fetchone()
        busy_until[cid] = datetime.strptime(row["e"], FMT)
    sick = {crew_ids["FA"][5]}
    slots = [("CA", 1), ("FO", 1), ("FA", 1), ("FA", 2)]
    rows = conn.execute("SELECT * FROM flights ORDER BY sched_dep").fetchall()
    for f in rows:
        start, end = duty_window(f["sched_dep"], f["sched_arr"])
        for pos, slot in slots:
            if f["flight_no"] == "SC 1311" and pos == "FO":
                cid, status = okafor, "proposed"  # draft placed a short-rest FO here
            elif f["flight_no"] == "SC 1712" and pos == "FA" and slot == 2:
                continue  # open position (crew gap)
            else:
                cid = None
                for cand in crew_ids[pos]:
                    if cand in sick or cand in (okafor, meilin):
                        continue
                    rest = (start - busy_until[cand]).total_seconds() / 60
                    if rest >= REQUIRED_REST_MIN[pos]:
                        cid = cand
                        break
                if cid is None:
                    continue
                status = "approved"
            busy_until[cid] = end
            conn.execute(
                "INSERT INTO crew_assignments (flight_id, crew_id, position, slot, status, reason)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (f["id"], cid, pos, slot, status, "Generated draft roster"),
            )

    # ---- settings & a first event so the log is not empty -------------------
    for k, v in (("reservation_online", "1"), ("ops_feed_online", "1"), ("feed_snapshot_at", stamp)):
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (k, v))
    conn.execute(
        "INSERT INTO events (event_uid, type, flight_id, payload, source, occurred_at, received_at)"
        " VALUES (?, 'aircraft_status', ?, ?, 'maintenance-feed', ?, ?)",
        ("MX-N433SC-0001", flight_id["SC 1508"],
         json.dumps({"tail": "N433SC", "status": "maintenance", "note": "Hydraulic pump B inspection open"}),
         stamp, stamp),
    )
    conn.execute(
        "INSERT INTO audit_log (actor_id, action, entity, entity_id, detail, created_at)"
        " VALUES (NULL, 'roster.generated', 'crew_assignments', NULL, ?, ?)",
        ("Draft roster generated for today's MIA departures", stamp),
    )
