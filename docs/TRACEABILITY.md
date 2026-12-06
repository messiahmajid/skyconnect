# SkyConnect prototype — facts for the portfolio (Parts 2–4)

## Tech stack
- **Language/framework:** Python 3.10+ with Flask 3 (server-rendered Jinja templates).
- **Database:** SQLite through Python's built-in `sqlite3` (file `instance/skyconnect.db`, created and seeded on first run).
- **Front end:** hand-written CSS design system and about 100 lines of vanilla JavaScript (clock, timeline placement, confirm bar). No UI framework.
- **Font:** Public Sans, bundled locally (OFL), so the app runs offline. Photos from Wikimedia Commons (credits in brand.md and the README).
- **Tests:** pytest (10 tests).
- **AI tool used to build it:** Claude (via Claude Code).

## How to run
```
cd skyconnect
python -m pip install -r requirements.txt
python run.py            # open http://127.0.0.1:5000
python run.py --reset    # rebuild demo data (flights re-timed from the current hour)
python -m pytest -v      # run the test suite
```
Flight times are anchored to the hour the data is created, so "Reset demo data" (Systems page) or `--reset` right before the demo keeps every flight in the future.

## Demo accounts (synthetic)
| Role | Email | Password | Lands on |
|---|---|---|---|
| Passenger (Ana Reyes, booked on SC 1204 MIA→ATL, seat 14C) | ana.reyes@example.com | Passenger#2026 | My trips |
| Passenger (Jon Bell, SC 1402 MIA→DFW) — used to prove one passenger cannot see another's booking | jon.bell@example.com | Passenger#2026 | My trips |
| Operations controller / crew scheduler (R. Alvarado, Ops Control MIA) | ops@skyconnect.test | Operations#2026 | Departures board |

## Roles and screens
- **Passenger:** My trips (photo banner, trip card with times, gate, seat and confirmation code, delay alert), Trip details (day-of-travel times, flight and aircraft, traveler and bags, manage trip), Choose another flight (selectable flight options with seats and arrival difference; when none have seats, the other options: keep the flight, fly tomorrow through an agent, meal voucher, full refund), Confirmation (what changed), Updates (notices).
- **Operations / crew scheduler:** Departures table (aircraft, crew and gate per flight; normal states gray, problems flagged; All flights / Needs attention tabs), Flight drawer (aircraft status + update time, crew with rest result, gate, record a delay), Crew scheduling (positions + candidate timeline with rest windows; candidates with a conflict folded under the ones who pass; Crew menu badge counts flights with a crew problem), Activity log (plain-sentence audit trail with expandable rows and category filters; System events tab for the event channel), Systems (simulate outages, reset data).

## Workflows implemented end to end
1. **Passenger disruption (main workflow):** ops records a delay on SC 1204 → event stored → all 38 app passengers on the flight get a notice (measured in milliseconds; target 90 s) → Ana sees the delay alert → opens other flights (seats shown, full flight marked Full) → confirms SC 1206 → one DB transaction takes a seat on SC 1206, releases 14C on SC 1204, moves the booking, stores the request, event, notice and audit → confirmation showing what changed.
2. **Crew rest conflict:** board flags REST CONFLICT on SC 1311 (draft first officer Rafael Okafor has 6 h rest; pilots need 10 h) → scheduler opens crew scheduling → tries Mei Lin (5 h rest) → blocked, `rest_conflict` event and audit entry → assigns Chris Doyle (15 h rest) with a reason → old draft marked replaced, audit shows "Rafael Okafor → Chris Doyle · reason".

## Database tables (13)
users, passengers, aircraft, flights, bookings, rebooking_requests, crew_members, duty_periods, crew_assignments, rest_checks, events, notifications, audit_log, settings (demo switches).
Key rules: `seats_available >= 0` and `<= seats_total`; `rebooking_requests.idempotency_key UNIQUE`; `events.event_uid UNIQUE`; `notifications UNIQUE(user_id, event_id)` (no duplicate notice); partial unique index so one crew slot holds one active person; all foreign keys on.

## Security and error handling (where it is in code)
- Passwords hashed (werkzeug scrypt); generic sign-in error; 5 failures → 5-minute pause (`security.py`).
- Role checks on every route (`role_required`), ownership check returns 404 for another passenger's booking, every denial written to `audit_log`.
- CSRF token on every form; strict Content-Security-Policy, X-Frame-Options DENY, nosniff; HttpOnly + SameSite session cookie.
- Parameterised SQL only; explicit `BEGIN IMMEDIATE` transactions; idempotency key stops a double rebooking.
- Outage handling via the integration adapter (`services/reservation.py`) and Systems switches; styled 400/403/404/500 pages.

## Implementation traceability matrix (Part 4)
| Req ID | Requirement | Feature implemented | Architecture component | Test / evidence | Status |
|---|---|---|---|---|---|
| FR-01 | Sign-in and role-based access | Sign-in, lockout, role redirect, role decorators | Presentation: `routes/auth.py`; `security.py` | T01, T02, T06; screenshot 01, 12 | Implemented |
| FR-02 | Ops board: aircraft, crew, gate in one view (A2-1) | Departures board, Needs attention tab, flight drawer with update times | Presentation `routes/ops.py`; rules `services/crew.py` | Screenshots 02, 03, 18, 20 | Implemented |
| FR-03 | Delay recorded → passengers notified (A1) | Record delay form, event, notification fan-out | Event channel `services/events.py` | T03, T08; screenshots 03, 04, 10 | Implemented |
| FR-04 | Retrieve disrupted booking, owner check (UC 2.2.1) | My trips; trip details (day-of-travel times, flight, traveler, manage trip); 404 for others' bookings | `services/rebooking.booking_for_user` | T03, T06; screenshot 21 | Implemented |
| FR-05 | View rebooking options with seats (UC 2.2.2) | Timetable with seats left, FULL rows, arrival difference; when no flight has seats: keep flight, fly tomorrow via agent, meal voucher (3 h+, controllable cause), full refund (3 h+ or cancelled, US DOT rule) | Integration adapter `services/reservation.py` | T03; screenshots 05, 23, 24, 25 | Implemented |
| FR-06 | Confirm rebooking in one transaction (UC 2.2.3) | Seat re-check, atomic move, idempotent confirm, confirmation page | `services/rebooking.confirm_rebooking`; `db.transaction` | T03, T05, T10; screenshot 06 | Implemented |
| FR-07 | Crew assignment with Part 117 rest check (A2-3) | Rest rule (pilots 10 h, cabin 9 h, no overlap), candidate timeline | `services/crew.check_rest` | T04, T09; screenshot 07 | Implemented (simplified rule set) |
| FR-08 | Conflict blocked, scheduler alerted, reassign with reason | Block + `rest_conflict` event + message + Crew menu alert count; a recorded delay re-checks crew rest on every later flight and reports new conflicts; replacement needs a reason | `routes/ops.assign`, `approve`; `__init__` context | T07, T09; screenshots 26, 07, 08, 09, 22 | Implemented |
| FR-09 | Event / audit log of changes (A3 D2, D5) | Activity log (plain sentences, expandable raw record) + System events tab | `events`, `audit_log` tables; `routes/ops.log` | T05, T09; screenshots 13, 19 | Implemented |
| NFR-01 | Passenger cannot open another booking; staff pages need staff role | 404 ownership rule, 403 role rule, CSRF, CSP | `security.py` | T02, T06; screenshot 12 | Implemented |
| NFR-02 | Delay notice within 90 s | Notification inserted in the same transaction as the delay; time measured and shown to ops | `services/events.notify_flight_passengers` | T08 (38 notices, 68.0 ms) | Implemented |
| NFR-03 | Saved view shows last-update time when a source fails | Saved-view banner, "not checked" rest results, approval blocked, honest outage message to passengers | Systems switches; integration adapter | T07; screenshots 11, 14 | Implemented (simulated outage) |
| NFR-04 | Accessibility toward WCAG 2.1 AA | Public Sans with tabular figures, AA contrast pairs, keyboard focus ring, skip link, labelled inputs, reduced-motion support | `app.css`, templates | Manual checks in test_results.md | Partially implemented (no screen-reader audit; English only) |
| NFR-05 | No double booking of the last seat | Conditional seat update inside `BEGIN IMMEDIATE` | `services/rebooking`, `db.transaction` | T05, T10 | Implemented |
| A1 | Spanish / Portuguese / Haitian Creole passenger text | None in the prototype; all text is English | — | — | Not implemented (planned backlog) |

## Where we changed the Assignment 3 design (Original → Problem → Change → Reason)
1. **Public cloud PaaS + managed database (D4) → local Flask app + SQLite file.** Problem: the final brief allows local running and we had about two days, no cloud budget. Change: one local process, one SQLite file. Reason: the layers (routes / services / integration adapter / data access) stay the same, so moving to the cloud later means swapping the deployment, not the design.
2. **Separate reservation system as source of truth for seats (D3) → simulated by an adapter over the same database.** Problem: no real reservation system to connect to. Change: every seat search and change goes through `services/reservation.py`, which can be switched "offline". Reason: keeps the integration boundary visible and lets us test the A2 error flows (search failed, booking unchanged).
3. **Event queue for delay notices (D2) → events table + synchronous fan-out in the same transaction.** Problem: a message broker is too heavy for a local prototype. Change: the event row and all notices are written in one transaction; `event_uid` and `UNIQUE(user_id, event_id)` stop duplicate notices. Reason: same behaviour the design asked for (one event → many consumers, no repeat notices) and it easily meets the 90-second target.
4. **Separate reporting database (D5) → not built.** Problem: reporting is a Should-have and not part of the demo workflows. Change: the Log screen reads events and audit records directly. Reason: scope; listed in the backlog.
5. **Crew approval step (UC 3.2.3) → approval and manual override share one rule.** Problem: two separate code paths for "approve" and "replace" risked different checks. Change: both re-run the same `check_rest` against current records inside a transaction, and a replacement needs a written reason. Reason: matches the A3 manual-override rule (old and new crew, who, when, why are recorded).

## Synthetic data
13 MIA departures, 12 aircraft (one in maintenance, one with unknown status), 143 bookings: 2 demo passengers plus 141 generated names, 61 crew members with duty history. No real people or employee data.
