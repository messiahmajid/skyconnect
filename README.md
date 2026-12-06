# SkyConnect — Smart Flight Operations (prototype)

ECE412 final project · Team MidnightHour · Miami hub pilot · **synthetic data only**

SkyConnect is a working prototype of two workflows from our Assignment 2 use cases:

1. **Passenger disruption:** operations records a delay → every passenger on the flight is notified → the passenger sees other flights with seats → they rebook → the database is updated in one transaction → a confirmation shows what changed.
2. **Crew rest check:** a crew assignment breaks the rest rule → the board flags it → an assignment of another short-rest pilot is blocked and recorded → a valid replacement is saved with a reason.

![Passenger trip with a delay notice](docs/screenshots/passenger-trip.png)

## Requirements

- Python 3.10 or newer ([python.org/downloads](https://www.python.org/downloads/))
- A terminal: Terminal on macOS, PowerShell on Windows
- Git, only if you get the code from GitHub

## 1. Get the code

**Option A: from GitHub**

```bash
git clone https://github.com/messiahmajid/skyconnect.git
cd skyconnect
```

**Option B: from the zip file**

Unzip `skyconnect-prototype.zip`, then open a terminal in the `skyconnect` folder:

```bash
cd path/to/skyconnect
```

All the commands below run inside this `skyconnect` folder.

## 2. Install

Make a virtual environment, so the packages stay inside the project. Then install them.

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If Windows refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.

When the environment is active, the prompt starts with `(.venv)`. In a new terminal window, run the `activate` line again before you start the app.

## 3. Run

```bash
python run.py --reset
```

Open **http://127.0.0.1:5000** in a browser. Press `Ctrl+C` in the terminal to stop the app.

`--reset` builds the database with fresh synthetic data (`instance/skyconnect.db`) and then starts the app. Flight times are set relative to the time the data is created, so use `--reset` before each demo. To keep the current data, start with `python run.py`. Operations users can also reset from **Systems → Reset data**.

If port 5000 is in use (on macOS, AirPlay Receiver uses it), choose another port:

```bash
PORT=5050 python run.py          # macOS / Linux
$env:PORT=5050; python run.py    # Windows PowerShell
```

## 4. Sign in

| Role | Name | Email | Password | Trip |
|---|---|---|---|---|
| Operations / crew scheduler | Operations control | ops@skyconnect.test | Operations#2026 | Miami hub |
| Passenger | Ana Reyes | ana.reyes@example.com | Passenger#2026 | SC 1204 to Atlanta (main delay and rebooking demo) |
| Passenger | Jon Bell | jon.bell@example.com | Passenger#2026 | SC 1402 to Dallas/Fort Worth (no-other-flight and refund demo) |
| Passenger | Priya Shah | priya.shah@example.com | Passenger#2026 | SC 1610 to Boston (gate not yet assigned) |
| Passenger | Marcus Hill | marcus.hill@example.com | Passenger#2026 | SC 1311 to San Juan, Business cabin |
| Passenger | Sofia Alvarez | sofia.alvarez@example.com | Passenger#2026 | SC 1820 to Bogotá (international) |

On the sign-in page, click an account to fill in the form.

## 5. Demo script (about 6 minutes)

1. Sign in as **operations**. The departures board shows problems in colour: a rest conflict on SC 1311, an open crew position on SC 1712, an aircraft on maintenance hold and a flight with no gate. **Needs attention** lists only those flights.
2. Click **SC 1204** → *Record a delay*: 95 minutes, late inbound aircraft. The drawer shows how many passengers were notified and how fast.
3. Click **Crew** (SC 1311 opens). Open *more candidates*, select **Alma Reyes**, type a reason, and click *Assign* → **blocked** (only 1h 30m rest, needs 10h). Select **Chris Doyle** → assigned.
4. **Activity log** shows each change as a plain sentence. Open a row to see the stored action code and record. **System events** shows the delay, conflict and assignment events.
5. Sign out and sign in as **Ana**. The trip shows the delay → *Choose another flight* → pick **SC 1206** → *Confirm change* → confirmation page.
6. No other flight: as operations, delay **SC 1402** by 360 minutes (late inbound aircraft). The drawer reports that the crew rest re-check found new conflicts on SC 1402 and SC 1212. Sign in as **Jon** → *Choose another flight*. There is no other flight to Dallas/Fort Worth with seats, so the page offers: keep the flight, fly tomorrow through an agent, a meal voucher and a full refund.
7. Security: as Ana, open `/ops/` → *Staff only* (403). As Jon, open Ana's booking URL → not found (404).
8. Failures: as operations, open **Systems** and switch the reservation system off. A delayed passenger then sees that the search could not be completed, and the booking stays the same. Switch the crew feed off → the board shows a saved view and crew approval is blocked.

## 6. Tests

```bash
python -m pytest -v
```

The 10 tests cover sign-in, invalid sign-in and lockout, the full rebooking workflow, invalid input, transaction rollback, authorization, outages, the 90-second notification target, the crew conflict workflow, and two passengers racing for the last seat. Each test uses its own new database.

## Project layout

The code follows the layered design from Assignment 3.

```
skyconnect/
├── run.py                    start the app (--reset rebuilds the data)
├── requirements.txt          Python packages
├── app/
│   ├── __init__.py           app factory, error pages, security headers
│   ├── security.py           sign-in, lockout, role checks, CSRF
│   ├── db.py                 data access, transactions, audit helper
│   ├── schema.sql            relational schema (14 tables)
│   ├── seed.py               synthetic seed data
│   ├── filters.py            date, time and text formatting
│   ├── routes/               presentation layer: auth, passenger, ops
│   ├── services/
│   │   ├── rebooking.py      rebooking rules, one-transaction confirm
│   │   ├── crew.py           FAA Part 117 rest check (simplified)
│   │   ├── events.py         event channel and passenger notices
│   │   └── reservation.py    adapter for the (simulated) reservation system
│   ├── templates/            HTML pages
│   └── static/               CSS, JavaScript, fonts, photos
├── tests/
│   └── test_skyconnect.py    pytest suite (10 tests)
└── docs/
    ├── TRACEABILITY.md       requirement → feature → component → test
    └── screenshots/
```

| Departures (operations) | Crew rest check |
|---|---|
| ![Departures board](docs/screenshots/ops-departures.png) | ![Crew rest check](docs/screenshots/crew-rest-check.png) |
| **Choose another flight (passenger)** | **Activity log** |
| ![Rebooking options](docs/screenshots/rebooking-options.png) | ![Activity log](docs/screenshots/activity-log.png) |

## Data and credits

All passengers, crew, bookings and flights are synthetic. No real personal data is used.

Font: Public Sans (SIL Open Font License), bundled in `app/static/fonts`.

Photos, all from Wikimedia Commons:
- Wing above clouds: Daniel Case, CC BY-SA 4.0.
- Atlanta airport at night: Harrison Keely, CC BY 4.0.
- Dallas skyline at dusk: Carol M. Highsmith, public domain (Library of Congress).
- Old San Juan from San Juan Bay: U.S. Army Corps of Engineers Jacksonville District, CC BY 2.0.
- New York City skyline with the Statue of Liberty at dusk: SebastianBlumeArt, CC BY-SA 4.0.
- Boston skyline at dusk from Jeffries Point: 4300streetcar, CC BY 4.0.
- Downtown Bogotá skyline: Tijs Zwinkels, CC BY-SA 2.0.
