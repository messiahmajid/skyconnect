"""Crew scheduling rules (Assignment 2, UC 3.2.1-3.2.3; Assignment 1 FAA Part 117).

Simplified rest rule for the prototype:
  * Pilots (CA, FO): at least 10 consecutive hours of rest before a flight duty
    period (14 CFR 117.25(e)).
  * Cabin crew (FA): at least 9 hours (14 CFR 121.467 minimum scheduled rest).
  * A duty period runs from report time (60 min before departure) to release
    (30 min after arrival). Duties may not overlap.
An incomplete check is never treated as a pass.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta

FMT = "%Y-%m-%dT%H:%M:%S"
REQUIRED_REST_MIN = {"CA": 600, "FO": 600, "FA": 540}
REPORT_BEFORE = timedelta(minutes=60)
RELEASE_AFTER = timedelta(minutes=30)
POSITION_NAMES = {"CA": "Captain", "FO": "First officer", "FA": "Flight attendant"}
REQUIRED_SLOTS = [("CA", 1), ("FO", 1), ("FA", 1), ("FA", 2)]


def _dt(value):
    return value if isinstance(value, datetime) else datetime.strptime(value, FMT)


def duty_window(dep, arr):
    return _dt(dep) - REPORT_BEFORE, _dt(arr) + RELEASE_AFTER


@dataclass
class RestResult:
    result: str            # passed | failed | incomplete
    rest_minutes: int | None
    required_min: int
    detail: str

    @property
    def ok(self):
        return self.result == "passed"


def fmt_minutes(m):
    if m is None:
        return "—"
    sign = "-" if m < 0 else ""
    m = abs(int(m))
    return f"{sign}{m // 60}h {m % 60:02d}m"


def check_rest(conn, crew_id, flight_id, records_online=True):
    """Return a RestResult for putting crew_id on flight_id."""
    crew = conn.execute("SELECT * FROM crew_members WHERE id = ?", (crew_id,)).fetchone()
    flight = conn.execute("SELECT * FROM flights WHERE id = ?", (flight_id,)).fetchone()
    if crew is None or flight is None:
        return RestResult("incomplete", None, 0, "Crew or flight record not found.")
    required = REQUIRED_REST_MIN[crew["position"]]
    if not records_online:
        return RestResult("incomplete", None, required,
                          "Duty and rest records are unavailable. Rest compliance is not confirmed.")
    if not crew["available"]:
        return RestResult("failed", None, required, f"{crew['name']} is reported unavailable.")

    start, end = duty_window(flight["est_dep"], flight["est_arr"])

    # Duty history plus other flights this crew member is already on.
    duties = [(_dt(r["start_at"]), _dt(r["end_at"]), "previous duty")
              for r in conn.execute("SELECT start_at, end_at FROM duty_periods WHERE crew_id = ?", (crew_id,))]
    for r in conn.execute(
        "SELECT f.flight_no, f.est_dep, f.est_arr FROM crew_assignments a JOIN flights f ON f.id = a.flight_id"
        " WHERE a.crew_id = ? AND a.status IN ('proposed','approved') AND a.flight_id != ?",
        (crew_id, flight_id),
    ):
        s, e = duty_window(r["est_dep"], r["est_arr"])
        duties.append((s, e, r["flight_no"]))

    for s, e, label in duties:
        if s < end and start < e:
            return RestResult("failed", 0, required, f"Duty overlaps {label} ({s:%H:%M}–{e:%H:%M}).")

    before = [d for d in duties if d[1] <= start]
    after = [d for d in duties if d[0] >= end]
    rest_before = min(((start - d[1]).total_seconds() / 60 for d in before), default=None)
    rest_after = min(((d[0] - end).total_seconds() / 60 for d in after), default=None)

    if rest_before is not None and rest_before < required:
        return RestResult("failed", int(rest_before), required,
                          f"Rest before report is {fmt_minutes(rest_before)}; "
                          f"{POSITION_NAMES[crew['position']].lower()} needs {fmt_minutes(required)}.")
    if rest_after is not None and rest_after < required:
        return RestResult("failed", int(rest_after), required,
                          f"Only {fmt_minutes(rest_after)} rest before the next duty; needs {fmt_minutes(required)}.")
    shown = rest_before if rest_before is not None else None
    return RestResult("passed", int(shown) if shown is not None else None, required,
                      f"Rest {fmt_minutes(shown)} meets the {fmt_minutes(required)} minimum."
                      if shown is not None else "No earlier duty on record in the look-back window.")


def record_check(conn, flight_id, crew_id, res: RestResult, user_id):
    conn.execute(
        "INSERT INTO rest_checks (flight_id, crew_id, result, rest_minutes, required_min, detail, checked_by, checked_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (flight_id, crew_id, res.result, res.rest_minutes, res.required_min, res.detail, user_id,
         datetime.now().strftime(FMT)),
    )


def flight_crew(conn, flight_id, records_online=True):
    """Slots for a flight with the person in each and their current rest result."""
    out = []
    for pos, slot in REQUIRED_SLOTS:
        a = conn.execute(
            "SELECT a.*, c.name, c.staff_no FROM crew_assignments a JOIN crew_members c ON c.id = a.crew_id"
            " WHERE a.flight_id = ? AND a.position = ? AND a.slot = ? AND a.status IN ('proposed','approved')",
            (flight_id, pos, slot),
        ).fetchone()
        res = check_rest(conn, a["crew_id"], flight_id, records_online) if a else None
        out.append({"position": pos, "slot": slot, "label": POSITION_NAMES[pos],
                    "assignment": a, "rest": res})
    return out


def crew_status(slots):
    """One-word crew status for the board."""
    if any(s["assignment"] is None for s in slots):
        return "gap"
    if any(s["rest"] and s["rest"].result == "failed" for s in slots):
        return "conflict"
    if any(s["rest"] and s["rest"].result == "incomplete" for s in slots):
        return "unconfirmed"
    if any(s["assignment"]["status"] == "proposed" for s in slots):
        return "draft"
    return "ok"
