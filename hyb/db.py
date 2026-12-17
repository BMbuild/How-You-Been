"""SQLite storage. One file, no ORM: easy to read and easy to reset before a demo."""
import json
import sqlite3

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS partners (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    coordinator_name TEXT NOT NULL,
    coordinator_phone TEXT,
    everyorg_slug TEXT
);

-- Older adults are enrolled by a coordinator. They never need an app or a smartphone.
CREATE TABLE IF NOT EXISTS seniors (
    id INTEGER PRIMARY KEY,
    partner_id INTEGER NOT NULL REFERENCES partners(id),
    first_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    borough TEXT NOT NULL,
    languages TEXT NOT NULL,      -- JSON list
    interests TEXT NOT NULL,      -- JSON list
    availability TEXT NOT NULL,   -- JSON list of slots, e.g. "weekday_morning"
    phone_type TEXT NOT NULL DEFAULT 'landline',  -- landline | mobile
    notes TEXT,
    consent INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS volunteers (
    id INTEGER PRIMARY KEY,
    partner_id INTEGER REFERENCES partners(id),
    first_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT,
    borough TEXT NOT NULL,
    languages TEXT NOT NULL,
    interests TEXT NOT NULL,
    availability TEXT NOT NULL,
    is_adult INTEGER NOT NULL DEFAULT 0,
    vetted INTEGER NOT NULL DEFAULT 0,   -- set by the partner org after its own screening
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY,
    senior_id INTEGER NOT NULL REFERENCES seniors(id),
    volunteer_id INTEGER NOT NULL REFERENCES volunteers(id),
    status TEXT NOT NULL DEFAULT 'active',   -- active | ended
    score REAL,
    reasons TEXT,                            -- JSON list
    approved_by TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    ended_at TEXT,
    end_reason TEXT
);

CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY,
    match_id INTEGER NOT NULL REFERENCES matches(id),
    provider TEXT NOT NULL,          -- mock | twilio
    provider_ref TEXT,
    status TEXT NOT NULL,            -- started | completed | failed
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS checkins (
    id INTEGER PRIMARY KEY,
    call_id INTEGER NOT NULL REFERENCES calls(id),
    role TEXT NOT NULL,              -- senior | volunteer
    rating TEXT NOT NULL,            -- good | okay | concern
    comment TEXT,
    crisis INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    match_id INTEGER REFERENCES matches(id),
    kind TEXT NOT NULL,              -- crisis | concern
    message TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

JSON_FIELDS = ("languages", "interests", "availability", "reasons")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    get_db().executescript(SCHEMA)


def row(r):
    """sqlite Row -> dict, with JSON list columns decoded."""
    if r is None:
        return None
    d = dict(r)
    for f in JSON_FIELDS:
        if f in d and isinstance(d[f], str):
            try:
                d[f] = json.loads(d[f])
            except ValueError:
                pass
    return d


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = [row(r) for r in cur.fetchall()]
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def mask_phone(phone):
    """Only the last two digits are ever shown in the UI."""
    digits = "".join(c for c in (phone or "") if c.isdigit())
    return "•••-•••-••" + digits[-2:] if len(digits) >= 2 else "hidden"
