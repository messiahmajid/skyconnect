-- SkyConnect Smart Flight Operations prototype schema (SQLite)
-- Follows Assignment 3, Section 5: relational operational store for
-- users, bookings, rebooking requests, crew assignments, rest checks, events and audit.
PRAGMA foreign_keys = ON;

CREATE TABLE users (
    id              INTEGER PRIMARY KEY,
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('passenger', 'ops')),
    display_name    TEXT NOT NULL,
    failed_logins   INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

CREATE TABLE passengers (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER UNIQUE REFERENCES users(id),
    first_name  TEXT NOT NULL,
    last_name   TEXT NOT NULL,
    language    TEXT NOT NULL DEFAULT 'en'
);

CREATE TABLE aircraft (
    id                 INTEGER PRIMARY KEY,
    tail               TEXT NOT NULL UNIQUE,
    type               TEXT NOT NULL,
    status             TEXT NOT NULL CHECK (status IN ('ready', 'maintenance', 'unknown')),
    status_note        TEXT,
    status_updated_at  TEXT NOT NULL
);

CREATE TABLE flights (
    id               INTEGER PRIMARY KEY,
    flight_no        TEXT NOT NULL,
    origin           TEXT NOT NULL,
    destination      TEXT NOT NULL,
    sched_dep        TEXT NOT NULL,
    sched_arr        TEXT NOT NULL,
    est_dep          TEXT NOT NULL,
    est_arr          TEXT NOT NULL,
    status           TEXT NOT NULL CHECK (status IN ('scheduled', 'delayed', 'cancelled')),
    delay_reason     TEXT,
    gate             TEXT,
    gate_updated_at  TEXT,
    aircraft_id      INTEGER REFERENCES aircraft(id),
    seats_total      INTEGER NOT NULL CHECK (seats_total > 0),
    seats_available  INTEGER NOT NULL CHECK (seats_available >= 0),
    version          INTEGER NOT NULL DEFAULT 1,
    CHECK (seats_available <= seats_total)
);
CREATE INDEX idx_flights_route ON flights(origin, destination, est_dep);

CREATE TABLE bookings (
    id            INTEGER PRIMARY KEY,
    ref           TEXT NOT NULL UNIQUE,
    passenger_id  INTEGER NOT NULL REFERENCES passengers(id),
    flight_id     INTEGER NOT NULL REFERENCES flights(id),
    seat          TEXT NOT NULL,
    cabin         TEXT NOT NULL DEFAULT 'Economy',
    status        TEXT NOT NULL CHECK (status IN ('confirmed', 'cancelled')),
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);
CREATE INDEX idx_bookings_flight ON bookings(flight_id);

CREATE TABLE rebooking_requests (
    id               INTEGER PRIMARY KEY,
    booking_id       INTEGER NOT NULL REFERENCES bookings(id),
    from_flight_id   INTEGER NOT NULL REFERENCES flights(id),
    to_flight_id     INTEGER NOT NULL REFERENCES flights(id),
    old_seat         TEXT NOT NULL,
    new_seat         TEXT,
    idempotency_key  TEXT NOT NULL UNIQUE,
    status           TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'rejected')),
    reason           TEXT,
    requested_by     INTEGER NOT NULL REFERENCES users(id),
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')),
    completed_at     TEXT
);

CREATE TABLE crew_members (
    id        INTEGER PRIMARY KEY,
    staff_no  TEXT NOT NULL UNIQUE,
    name      TEXT NOT NULL,
    position  TEXT NOT NULL CHECK (position IN ('CA', 'FO', 'FA')),
    base      TEXT NOT NULL DEFAULT 'MIA',
    available INTEGER NOT NULL DEFAULT 1
);

-- Duty history used by the rest check (FAA Part 117 simplified)
CREATE TABLE duty_periods (
    id         INTEGER PRIMARY KEY,
    crew_id    INTEGER NOT NULL REFERENCES crew_members(id),
    flight_id  INTEGER REFERENCES flights(id),
    start_at   TEXT NOT NULL,
    end_at     TEXT NOT NULL,
    CHECK (end_at > start_at)
);

CREATE TABLE crew_assignments (
    id           INTEGER PRIMARY KEY,
    flight_id    INTEGER NOT NULL REFERENCES flights(id),
    crew_id      INTEGER NOT NULL REFERENCES crew_members(id),
    position     TEXT NOT NULL CHECK (position IN ('CA', 'FO', 'FA')),
    slot         INTEGER NOT NULL DEFAULT 1,
    status       TEXT NOT NULL CHECK (status IN ('proposed', 'approved', 'replaced', 'rejected')),
    reason       TEXT,
    assigned_by  INTEGER REFERENCES users(id),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);
CREATE UNIQUE INDEX idx_one_crew_per_slot ON crew_assignments(flight_id, position, slot) WHERE status IN ('proposed', 'approved');

CREATE TABLE rest_checks (
    id             INTEGER PRIMARY KEY,
    flight_id      INTEGER NOT NULL REFERENCES flights(id),
    crew_id        INTEGER NOT NULL REFERENCES crew_members(id),
    result         TEXT NOT NULL CHECK (result IN ('passed', 'failed', 'incomplete')),
    rest_minutes   INTEGER,
    required_min   INTEGER NOT NULL,
    detail         TEXT NOT NULL,
    checked_by     INTEGER REFERENCES users(id),
    checked_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- Event channel (Assignment 3, D2). A repeated event_uid never triggers a second notice.
CREATE TABLE events (
    id           INTEGER PRIMARY KEY,
    event_uid    TEXT NOT NULL UNIQUE,
    type         TEXT NOT NULL,
    flight_id    INTEGER REFERENCES flights(id),
    payload      TEXT NOT NULL,
    source       TEXT NOT NULL,
    occurred_at  TEXT NOT NULL,
    received_at  TEXT NOT NULL
);

CREATE TABLE notifications (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    event_id    INTEGER REFERENCES events(id),
    kind        TEXT NOT NULL,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    read_at     TEXT,
    UNIQUE (user_id, event_id)
);

CREATE TABLE audit_log (
    id          INTEGER PRIMARY KEY,
    actor_id    INTEGER REFERENCES users(id),
    action      TEXT NOT NULL,
    entity      TEXT NOT NULL,
    entity_id   INTEGER,
    detail      TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))
);

-- Simulation switches for the demo (fault injection for the integration layer)
CREATE TABLE settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
