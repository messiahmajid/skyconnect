"""Operations controller / crew scheduler views (Assignment 2, Requirements 1 and 3)."""
import json
import re
from datetime import datetime, timedelta

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from ..db import audit, close_db, get_db, get_setting, init_db, now_ts, query_all, query_one, set_setting, transaction
from ..security import role_required
from ..services import crew as crewsvc
from ..services.events import notify_flight_passengers, record_event

bp = Blueprint("ops", __name__, url_prefix="/ops")

TFMT = "%Y-%m-%dT%H:%M:%S"


def feed_online():
    return get_setting("ops_feed_online", "1") == "1"


def _flight_or_404(fid):
    f = query_one(
        "SELECT f.*, a.tail, a.type AS aircraft_type, a.status AS aircraft_status, a.status_note,"
        " a.status_updated_at FROM flights f LEFT JOIN aircraft a ON a.id = f.aircraft_id WHERE f.id = ?",
        (fid,))
    if f is None:
        abort(404)
    return f


def _t12(d):
    return f"{d.hour % 12 or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"


@bp.route("/")
@role_required("ops")
def board():
    conn = get_db()
    online = feed_online()
    flights = conn.execute(
        "SELECT f.*, a.tail, a.type AS aircraft_type, a.status AS aircraft_status, a.status_note,"
        " a.status_updated_at,"
        " (SELECT COUNT(*) FROM bookings b WHERE b.flight_id = f.id AND b.status='confirmed') AS pax"
        " FROM flights f LEFT JOIN aircraft a ON a.id = f.aircraft_id ORDER BY f.sched_dep").fetchall()
    rows = []
    for f in flights:
        slots = crewsvc.flight_crew(conn, f["id"], records_online=online)
        crew = crewsvc.crew_status(slots)
        issues = []
        if f["status"] in ("delayed", "cancelled"):
            issues.append("delay")
        if crew in ("gap", "conflict"):
            issues.append("crew")
        if f["aircraft_status"] != "ready":
            issues.append("aircraft")
        if not f["gate"]:
            issues.append("gate")
        rows.append({"f": f, "slots": slots, "crew": crew, "issues": issues})
    view = request.args.get("view", "all")
    shown = [r for r in rows if r["issues"]] if view == "attention" else rows
    sel = None
    fid = request.args.get("f", type=int)
    if fid:
        match = [r for r in rows if r["f"]["id"] == fid]
        if not match:
            abort(404)
        sel = match[0]
    counts = {
        "delayed": sum(1 for r in rows if r["f"]["status"] == "delayed"),
        "crew": sum(1 for r in rows if r["crew"] in ("gap", "conflict")),
        "aircraft": sum(1 for r in rows if r["f"]["aircraft_status"] != "ready"),
        "gate": sum(1 for r in rows if not r["f"]["gate"]),
    }
    counts["attention"] = sum(1 for r in rows if r["issues"])
    return render_template("ops/board.html", rows=shown, total=len(rows), view=view, sel=sel, counts=counts, online=online,
                           snapshot=get_setting("feed_snapshot_at"), now=now_ts())


def _crew_failures(conn, online):
    """Failed rest checks on every future flight: {flight_id: (flight_no, {crew names})}."""
    out = {}
    for fl in conn.execute("SELECT id, flight_no FROM flights WHERE est_dep > ? AND status != 'cancelled'",
                           (now_ts(),)).fetchall():
        names = {s["assignment"]["name"] for s in crewsvc.flight_crew(conn, fl["id"], online)
                 if s["rest"] and s["rest"].result == "failed"}
        out[fl["id"]] = (fl["flight_no"], names)
    return out


@bp.route("/flights/<int:fid>/delay", methods=["POST"])
@role_required("ops")
def record_delay(fid):
    f = _flight_or_404(fid)
    raw_min = (request.form.get("minutes") or "").strip()
    reason = request.form.get("reason", "")
    errors = []
    if not raw_min.isdigit():
        errors.append("Delay must be a whole number of minutes.")
    elif not 5 <= int(raw_min) <= 720:
        errors.append("Delay must be between 5 and 720 minutes.")
    if reason not in current_app.jinja_env.globals["REASONS"]:
        errors.append("Choose a delay reason.")
    if f["status"] == "cancelled":
        errors.append(f"{f['flight_no']} is cancelled; a delay cannot be recorded.")
    if errors:
        for e in errors:
            flash(e, "error")
        return redirect(url_for("ops.board", f=fid) + "#delay")

    minutes = int(raw_min)
    est_dep = datetime.strptime(f["sched_dep"], TFMT) + timedelta(minutes=minutes)
    est_arr = datetime.strptime(f["sched_arr"], TFMT) + timedelta(minutes=minutes)
    conn = get_db()
    online = feed_online()
    with transaction(conn):
        before = _crew_failures(conn, online)
        conn.execute(
            "UPDATE flights SET est_dep = ?, est_arr = ?, status = 'delayed', delay_reason = ?,"
            " version = version + 1 WHERE id = ?",
            (est_dep.strftime(TFMT), est_arr.strftime(TFMT), reason, fid))
        eid, _ = record_event(conn, "flight_delayed", fid,
                              {"flight": f["flight_no"], "minutes": minutes, "reason": reason,
                               "new_departure": est_dep.strftime(TFMT)}, "ops-controller")
        reason_txt = current_app.jinja_env.globals["REASONS"][reason].lower()
        n, secs = notify_flight_passengers(
            conn, eid, fid,
            f"{f['flight_no']} to {f['destination']} is delayed",
            f"It now departs at {_t12(est_dep)} instead of {_t12(datetime.strptime(f['sched_dep'], TFMT))} because of "
            f"{reason_txt}. Your seat is held. Open your trip to see your options.")
        audit(conn, g.user["id"], "flight.delay_recorded", "flights", fid,
              f"{f['flight_no']} +{minutes} min ({reason}); {n} passengers notified in {secs * 1000:.1f} ms")
        # The delay moves this crew's duty window, so rest is re-checked on every future flight.
        new_conflicts = []
        if online:
            for ofid, (no, names) in _crew_failures(conn, online).items():
                added = sorted(names - before.get(ofid, (no, set()))[1])
                if added:
                    new_conflicts.append((no, added))
                    record_event(conn, "rest_conflict", ofid,
                                 {"flight": no, "crew": ", ".join(added), "cause": f"{f['flight_no']} delayed {minutes} min",
                                  "result": "failed"}, "delay-recheck")
                    audit(conn, None, "crew.recheck_conflict", "flights", ofid,
                          f"{no}: {', '.join(added)} · after {f['flight_no']} delayed {minutes} min")
    flash(f"Delay recorded for {f['flight_no']}. {n} passengers notified in {secs * 1000:.1f} ms "
          f"(target: within 90 s).", "ok")
    if not online:
        flash("Crew rest was not re-checked because the crew feed is offline.", "info")
    elif new_conflicts:
        nos = [no for no, _ in new_conflicts]
        people = sorted({n for _, nm in new_conflicts for n in nm})
        flash(f"Crew rest re-checked. New rest conflict on {' and '.join(nos) if len(nos) < 3 else ', '.join(nos)}: "
              f"{len(people)} crew {'member' if len(people) == 1 else 'members'} no longer get enough rest.", "warn")
    else:
        flash("Crew rest re-checked. No new conflicts.", "ok")
    return redirect(url_for("ops.board", f=fid))


@bp.route("/crew")
@role_required("ops")
def crew_index():
    """Open the first flight that needs the scheduler (conflict or gap), else the next departure."""
    conn = get_db()
    online = feed_online()
    flights = conn.execute("SELECT id FROM flights WHERE est_dep > ? ORDER BY est_dep", (now_ts(),)).fetchall()
    for f in flights:
        if crewsvc.crew_status(crewsvc.flight_crew(conn, f["id"], online)) in ("conflict", "gap"):
            return redirect(url_for("ops.crew", fid=f["id"]))
    if not flights:
        abort(404)
    return redirect(url_for("ops.crew", fid=flights[0]["id"]))


@bp.route("/crew/<int:fid>")
@role_required("ops")
def crew(fid):
    f = _flight_or_404(fid)
    conn = get_db()
    online = feed_online()
    slots = crewsvc.flight_crew(conn, fid, records_online=online)
    pick = request.args.get("slot", "")
    chosen = next((s for s in slots if f"{s['position']}-{s['slot']}" == pick), None)
    if chosen is None:
        chosen = next((s for s in slots if s["assignment"] is None or (s["rest"] and not s["rest"].ok)), slots[0])

    # Timeline window: 14 hours before report to 10 hours after release.
    start, end = crewsvc.duty_window(f["est_dep"], f["est_arr"])
    w0 = (start - timedelta(hours=14)).replace(minute=0)
    w1 = (end + timedelta(hours=10)).replace(minute=0) + timedelta(hours=1)
    span = (w1 - w0).total_seconds()

    def pct(t):
        t = t if isinstance(t, datetime) else datetime.strptime(t, TFMT)
        return max(0.0, min(100.0, (t - w0).total_seconds() / span * 100))

    cands = []
    assigned_here = {s["assignment"]["crew_id"] for s in slots if s["assignment"]}
    for c in conn.execute("SELECT * FROM crew_members WHERE position = ? ORDER BY name", (chosen["position"],)):
        res = crewsvc.check_rest(conn, c["id"], fid, records_online=online)
        blocks = []
        for d in conn.execute("SELECT start_at, end_at FROM duty_periods WHERE crew_id = ?", (c["id"],)):
            blocks.append({"l": pct(d["start_at"]), "r": pct(d["end_at"]), "label": "Duty", "kind": "duty",
                           "rest_end": pct(datetime.strptime(d["end_at"], TFMT)
                                           + timedelta(minutes=crewsvc.REQUIRED_REST_MIN[c["position"]]))})
        for a in conn.execute(
            "SELECT f.flight_no, f.est_dep, f.est_arr, f.id FROM crew_assignments a JOIN flights f ON f.id = a.flight_id"
            " WHERE a.crew_id = ? AND a.status IN ('proposed','approved')", (c["id"],)):
            s0, s1 = crewsvc.duty_window(a["est_dep"], a["est_arr"])
            blocks.append({"l": pct(s0), "r": pct(s1), "label": a["flight_no"],
                           "kind": "this" if a["id"] == fid else "duty",
                           "rest_end": pct(s1 + timedelta(minutes=crewsvc.REQUIRED_REST_MIN[c["position"]]))})
        # Drop blocks that fall completely outside the visible window (they would render as stubs).
        blocks = [b for b in blocks if b["r"] - b["l"] > 0.05 or b["rest_end"] - b["r"] > 0.05]
        cands.append({"c": c, "res": res, "blocks": blocks, "here": c["id"] in assigned_here})
    cands.sort(key=lambda x: (x["here"], {"passed": 0, "incomplete": 1, "failed": 2}[x["res"].result],
                              x["c"]["name"]))

    hours = []
    t = w0
    while t <= w1:
        hours.append({"p": pct(t), "label": t.strftime("%H"), "day": t.strftime("%a") if t.hour == 0 else ""})
        t += timedelta(hours=2)
    history = query_all(
        "SELECT r.*, c.name FROM rest_checks r JOIN crew_members c ON c.id = r.crew_id WHERE r.flight_id = ?"
        " ORDER BY r.id DESC LIMIT 8", (fid,))
    # Keep the person just tried (blocked) or just assigned at the top of the list, so the result is visible.
    tried = request.args.get("tried", type=int)
    done = request.args.get("done", type=int)
    pinned = [c for c in cands if c["c"]["id"] in (tried, done)]
    cands = [c for c in cands if c not in pinned]
    return render_template("ops/crew.html", f=f, slots=slots, chosen=chosen, cands=cands, hours=hours,
                           pinned=pinned, tried=tried, done=done,
                           window={"l": pct(start), "r": pct(end), "now": pct(datetime.now())},
                           online=online, history=history, status=crewsvc.crew_status(slots))


@bp.route("/crew/<int:fid>/assign", methods=["POST"])
@role_required("ops")
def assign(fid):
    f = _flight_or_404(fid)
    pos = request.form.get("position", "")
    slot = request.form.get("slot", "")
    crew_id = request.form.get("crew_id", "")
    reason = (request.form.get("reason") or "").strip()
    back = url_for("ops.crew", fid=fid, slot=f"{pos}-{slot}")
    if pos not in crewsvc.REQUIRED_REST_MIN or (pos, int(slot) if slot.isdigit() else -1) not in crewsvc.REQUIRED_SLOTS:
        flash("Choose a valid crew position.", "error")
        return redirect(url_for("ops.crew", fid=fid))
    if not crew_id.isdigit():
        flash("Choose a crew member to assign.", "error")
        return redirect(back)
    if len(reason) < 5 or len(reason) > 200:
        flash("Give a reason for the change (5–200 characters). It is kept in the audit log.", "error")
        return redirect(back)
    conn = get_db()
    member = conn.execute("SELECT * FROM crew_members WHERE id = ?", (int(crew_id),)).fetchone()
    if member is None or member["position"] != pos:
        flash("That crew member cannot fill this position.", "error")
        return redirect(back)

    with transaction(conn):
        res = crewsvc.check_rest(conn, member["id"], fid, records_online=feed_online())
        crewsvc.record_check(conn, fid, member["id"], res, g.user["id"])
        if not res.ok:
            eid, _ = record_event(conn, "rest_conflict", fid,
                                  {"flight": f["flight_no"], "crew": member["name"], "position": pos,
                                   "result": res.result, "detail": res.detail}, "crew-scheduling")
            audit(conn, g.user["id"], "crew.assign_blocked", "crew_assignments", None,
                  f"{f['flight_no']} {pos}{slot}: {member['name']} blocked — {res.detail}")
            blocked = (res.result, res.detail)
        else:
            blocked = None
            old = conn.execute(
                "SELECT a.*, c.name FROM crew_assignments a JOIN crew_members c ON c.id = a.crew_id"
                " WHERE a.flight_id = ? AND a.position = ? AND a.slot = ? AND a.status IN ('proposed','approved')",
                (fid, pos, int(slot))).fetchone()
            if old:
                conn.execute("UPDATE crew_assignments SET status = 'replaced' WHERE id = ?", (old["id"],))
            conn.execute(
                "INSERT INTO crew_assignments (flight_id, crew_id, position, slot, status, reason, assigned_by, created_at)"
                " VALUES (?, ?, ?, ?, 'approved', ?, ?, ?)",
                (fid, member["id"], pos, int(slot), reason, g.user["id"], now_ts()))
            record_event(conn, "crew_assigned", fid,
                         {"flight": f["flight_no"], "position": pos, "slot": int(slot), "crew": member["name"],
                          "replaced": old["name"] if old else None, "reason": reason}, "crew-scheduling")
            audit(conn, g.user["id"], "crew.assigned", "crew_assignments", fid,
                  f"{f['flight_no']} {pos}{slot}: {(old['name'] + ' → ') if old else ''}{member['name']}"
                  f" · rest {crewsvc.fmt_minutes(res.rest_minutes)} · reason: {reason}")
    if blocked:
        flash(f"Assignment blocked. {member['name']}: {blocked[1]} The scheduler alert has been recorded.",
              "error")
        return redirect(url_for("ops.crew", fid=fid, slot=f"{pos}-{slot}", tried=member["id"]))
    flash(f"{member['name']} assigned to {f['flight_no']} as {crewsvc.POSITION_NAMES[pos].lower()}. "
          f"Rest check passed and the change was recorded.", "ok")
    return redirect(url_for("ops.crew", fid=fid, slot=f"{pos}-{slot}", done=member["id"]))


@bp.route("/crew/<int:fid>/approve", methods=["POST"])
@role_required("ops")
def approve(fid):
    f = _flight_or_404(fid)
    conn = get_db()
    with transaction(conn):
        slots = crewsvc.flight_crew(conn, fid, records_online=feed_online())
        problems = []
        for s in slots:
            if s["assignment"] is None:
                problems.append(f"{s['label']} {s['slot']} is empty")
            elif not s["rest"].ok:
                problems.append(f"{s['assignment']['name']}: {s['rest'].detail}")
            if s["assignment"]:
                crewsvc.record_check(conn, fid, s["assignment"]["crew_id"], s["rest"], g.user["id"])
        if problems:
            audit(conn, g.user["id"], "crew.approve_blocked", "flights", fid, "; ".join(problems))
        else:
            conn.execute("UPDATE crew_assignments SET status = 'approved' WHERE flight_id = ? AND status = 'proposed'",
                         (fid,))
            audit(conn, g.user["id"], "crew.approved", "flights", fid, f"{f['flight_no']} crew approved")
    if problems:
        flash("Approval blocked: " + "; ".join(problems) + ".", "error")
    else:
        flash(f"Crew for {f['flight_no']} approved. All rest checks passed.", "ok")
    return redirect(url_for("ops.crew", fid=fid))


@bp.route("/log")
@role_required("ops")
def log():
    tab = request.args.get("tab", "activity")
    cat = request.args.get("cat", "all")
    events = query_all("SELECT e.*, f.flight_no FROM events e LEFT JOIN flights f ON f.id = e.flight_id"
                       " ORDER BY e.id DESC LIMIT 60")
    audits = query_all("SELECT a.*, u.display_name, u.role FROM audit_log a LEFT JOIN users u ON u.id = a.actor_id"
                       " ORDER BY a.id DESC LIMIT 120")
    activity = [_describe_audit(a) for a in audits]
    counts = {"all": len(activity)}
    for a in activity:
        counts[a["cat"]] = counts.get(a["cat"], 0) + 1
    if cat != "all":
        activity = [a for a in activity if a["cat"] == cat]
    parsed = [_describe_event(dict(e) | {"data": json.loads(e["payload"])}) for e in events]
    return render_template("ops/log.html", tab=tab, cat=cat, activity=activity, counts=counts, events=parsed)


_CATS = {"auth": "security", "authz": "security", "booking": "bookings", "flight": "flights",
         "crew": "crew", "roster": "crew", "system": "system"}
_POS = {"CA": "captain", "FO": "first officer", "FA": "flight attendant"}


def _describe_audit(a):
    action, detail = a["action"], a["detail"]
    head, _, rest = detail.partition(" · ")
    title, sub, tone = detail, "", ""
    if action == "auth.login":
        title, sub, tone = "Signed in", "", "quiet"
    elif action == "auth.failed":
        title, sub, tone = "Sign-in failed", detail, "bad"
    elif action == "authz.denied":
        title, sub, tone = "Blocked from a staff-only page", f"Requested {detail}. Returned 403 and recorded.", "bad"
    elif action == "booking.refunded":
        m = re.match(r"(\w+): (SC \d+) seat (\w+) released; refund after (\d+) min delay", detail)
        if m:
            title = f"Refunded booking {m[1]} on {m[2]}"
            sub = f"Passenger cancelled after a {m[4]} min delay · Seat {m[3]} released"
    elif action == "booking.rebooked":
        m = re.match(r"(\w+): (SC \d+) (\w+) -> (SC \d+) (\w+)", detail)
        if m:
            title = f"Moved booking {m[1]} from {m[2]} to {m[4]}"
            sub = f"Seat {m[3]} released, seat {m[5]} confirmed"
    elif action == "flight.delay_recorded":
        m = re.match(r"(SC \d+) \+(\d+) min \((\w+)\); (\d+) passengers notified in ([\d.]+ ms)", detail)
        if m:
            reason = current_app.jinja_env.globals["REASONS"].get(m[3], m[3]).lower()
            title = f"Delayed {m[1]} by {m[2]} min ({reason})"
            sub = f"{m[4]} passengers notified in {m[5]}"
            tone = "late"
    elif action == "crew.assigned":
        m = re.match(r"(SC \d+) (CA|FO|FA)\d: (.*)", head)
        if m:
            title = f"Crew change on {m[1]}: new {_POS[m[2]]}"
            parts = [p.strip() for p in rest.split(" · ")]
            rest_txt = next((p for p in parts if p.startswith("rest ")), "")
            reason = next((p[len("reason: "):] for p in parts if p.startswith("reason: ")), "")
            sub = " · ".join(x for x in [m[3], ("Rest " + rest_txt[5:].replace(" 00m", "").replace("h ", "h ")) if rest_txt else "", reason] if x)
    elif action == "crew.assign_blocked":
        m = re.match(r"(SC \d+) (CA|FO|FA)\d: (.*?) blocked — (.*)", detail)
        title, tone = "Rest check blocked an assignment", "bad"
        if m:
            title = f"Rest check blocked {m[3]} on {m[1]}"
            sub = m[4][0].upper() + m[4][1:]
    elif action == "crew.recheck_conflict":
        m = re.match(r"(SC \d+): (.*?) · after (.*)", detail)
        title, tone = "New rest conflict after a delay", "bad"
        if m:
            title = f"New rest conflict on {m[1]}: {m[2]}"
            sub = f"Found by the automatic re-check after {m[3]}"
    elif action == "crew.approve_blocked":
        title, sub, tone = "Crew approval blocked", detail, "bad"
    elif action == "system.toggle":
        names = {"reservation_online": "Reservation system", "ops_feed_online": "Crew and aircraft feed"}
        key, _, state = detail.partition(" -> ")
        off = "OFFLINE" in state
        title = f"{names.get(key, key)} {'switched off (simulated outage)' if off else 'reconnected'}"
        tone = "late" if off else ""
    elif action == "crew.approved":
        title = "Crew approved for " + detail.replace(" crew approved", "")
    name = (a["display_name"] or "System").split(" — ")[0]
    return {"time": a["created_at"], "who": name, "role": a["role"] or "system",
            "initials": "".join(w[0] for w in name.replace(".", "").split()[:2]).upper(),
            "title": title, "sub": sub, "tone": tone, "cat": _CATS.get(action.split(".")[0], "system"),
            "code": action, "entity": f"{a['entity']} #{a['entity_id']}" if a["entity_id"] else a["entity"],
            "raw": detail}


def _describe_event(e):
    d, t = e["data"], e["type"]
    if t == "flight_delayed":
        title = f"{e['flight_no']} delayed {d.get('minutes')} min"
        tone = "late"
    elif t == "rebooked":
        title = f"Booking {d.get('booking')} moved from {d.get('from')} to {d.get('to')}"
        tone = ""
    elif t == "rest_conflict":
        title = f"Rest conflict on {e['flight_no']}: {d.get('crew')}"
        if d.get("cause"):
            title += f" (after {d['cause']})"
        tone = "bad"
    elif t == "crew_assigned":
        title = f"Crew assigned on {e['flight_no']}: {d.get('crew')}"
        tone = ""
    elif t == "booking_refunded":
        title = f"Booking {d.get('ref')} on {e['flight_no']} cancelled and refunded"
        tone = ""
    else:
        title = f"{e['flight_no'] or ''} {d.get('note', t.replace('_', ' '))}".strip()
        tone = ""
    return e | {"title": title, "tone": tone}


@bp.route("/systems", methods=["GET", "POST"])
@role_required("ops")
def systems():
    conn = get_db()
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "reset":
            close_db()
            init_db(current_app.config["DATABASE"])
            flash("Demo data reset. Flights are re-timed from the current hour.", "ok")
            return redirect(url_for("ops.systems"))
        if action not in ("reservation_online", "ops_feed_online"):
            abort(400)
        new = "0" if get_setting(action, "1") == "1" else "1"
        with transaction(conn):
            set_setting(conn, action, new)
            if action == "ops_feed_online" and new == "0":
                set_setting(conn, "feed_snapshot_at", now_ts())
            audit(conn, g.user["id"], "system.toggle", "settings", None,
                  f"{action} -> {'online' if new == '1' else 'OFFLINE (simulated)'}")
        flash(("Simulated outage started: " if new == "0" else "Connection restored: ")
              + {"reservation_online": "reservation system", "ops_feed_online": "crew and aircraft feed"}[action]
              + ".", "info")
        return redirect(url_for("ops.systems"))
    return render_template("ops/systems.html",
                           res_online=get_setting("reservation_online", "1") == "1",
                           feed_online=feed_online(), snapshot=get_setting("feed_snapshot_at"))
