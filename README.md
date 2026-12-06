# SkyConnect: Smart Flight Operations (prototype)

ECE412 final project · Team MidnightHour · Miami hub pilot · **synthetic data only**

SkyConnect is a working prototype of two workflows from our Assignment 2 use cases:

1. **Passenger disruption:** Operations records a delay, and every passenger on the flight gets a notice. The passenger picks another flight with seats. The app moves the booking in one database transaction and shows what changed.
2. **Crew rest check:** The board flags a crew member who does not have enough rest. The app blocks a replacement who also lacks rest and records the attempt. The scheduler then assigns a rested crew member and enters a reason.

**Built with:** Python 3, Flask 3, SQLite, Jinja templates, plain JavaScript and CSS, and pytest.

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

`--reset` builds the database with fresh synthetic data (`instance/skyconnect.db`) and then starts the app. Flight times are set relative to the time the data is created, so use `--reset` before each demo. To keep the current data, start with `python run.py`. Operations users can also use **Reset data** on the **Systems** page.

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

## 5. Quick demo

1. Sign in as **operations**, open **SC 1204** and record a 95-minute delay.
2. Sign in as **Ana**, choose another flight and confirm **SC 1206**.
3. As **operations**, open **Crew** for SC 1311. Try Alma Reyes (blocked: not enough rest), then assign Chris Doyle.
4. Open **Activity log** to see each change and who made it.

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
    ├── TRACEABILITY.md       links each requirement to its feature, code and test
    └── screenshots/
```

| Departures (operations) | Crew rest check |
|---|---|
| ![Departures board](docs/screenshots/ops-departures.png) | ![Crew rest check](docs/screenshots/crew-rest-check.png) |
| **Choose another flight (passenger)** | **Activity log** |
| ![Rebooking options](docs/screenshots/rebooking-options.png) | ![Activity log](docs/screenshots/activity-log.png) |

## Known limitations

- The reservation system is simulated inside the app. There is no link to a real airline system.
- All data is synthetic, and the app runs on your own computer only (http://127.0.0.1).
- Not implemented: multilingual passenger screens and the separate reporting database from Assignment 3.
- Partially implemented: accessibility. The screens meet WCAG 2.1 AA contrast and keyboard use, but no screen-reader audit was done.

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
