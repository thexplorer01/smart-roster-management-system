"""SQLite schema and session-local roster storage."""
import sqlite3
from datetime import date

POLICIES = ("Every day", "Public holidays off", "Sundays and public holidays off")
ABSENCE_TYPES = ("Unavailable", "Planned leave", "Approved comp-off")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE pods (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
                   lead INTEGER REFERENCES employees(id));
CREATE TABLE employees (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
                        pod INTEGER NOT NULL REFERENCES pods(id));
CREATE TABLE brands (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
                     pod INTEGER NOT NULL REFERENCES pods(id));
CREATE TABLE processes (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE rules (
    id INTEGER PRIMARY KEY,
    brand INTEGER NOT NULL REFERENCES brands(id),
    process INTEGER NOT NULL REFERENCES processes(id),
    policy TEXT NOT NULL CHECK(policy IN ('Every day','Public holidays off',
        'Sundays and public holidays off')),
    minimum INTEGER NOT NULL CHECK(minimum BETWEEN 1 AND 100),
    block INTEGER NOT NULL CHECK(block BETWEEN 1 AND 4),
    queue TEXT NOT NULL DEFAULT '',
    UNIQUE(brand, process)
);
CREATE TABLE allocations (
    id INTEGER PRIMARY KEY,
    employee INTEGER NOT NULL REFERENCES employees(id),
    rule INTEGER NOT NULL REFERENCES rules(id),
    role TEXT NOT NULL CHECK(role IN ('Core', 'Backup')),
    UNIQUE(employee, rule)
);
CREATE TABLE weekly_offs (
    id INTEGER PRIMARY KEY,
    employee INTEGER NOT NULL REFERENCES employees(id),
    weekday INTEGER NOT NULL CHECK(weekday BETWEEN 0 AND 6),
    kind TEXT NOT NULL CHECK(kind IN ('Fixed', 'Preferred')),
    UNIQUE(employee, weekday)
);
CREATE TABLE holidays (id INTEGER PRIMARY KEY, day TEXT UNIQUE NOT NULL, name TEXT NOT NULL);
CREATE TABLE absences (
    id INTEGER PRIMARY KEY,
    employee INTEGER NOT NULL REFERENCES employees(id),
    day TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('Unavailable','Planned leave','Approved comp-off')),
    UNIQUE(employee, day)
);
CREATE TABLE overrides (
    id INTEGER PRIMARY KEY,
    rule INTEGER NOT NULL REFERENCES rules(id),
    day TEXT NOT NULL,
    minimum INTEGER NOT NULL CHECK(minimum BETWEEN 0 AND 100),
    UNIQUE(rule, day)
);
CREATE TABLE rosters (month TEXT PRIMARY KEY, finalized INTEGER NOT NULL DEFAULT 0);
CREATE TABLE assignments (
    month TEXT NOT NULL REFERENCES rosters(month),
    day TEXT NOT NULL CHECK(substr(day, 1, 7) = month),
    rule INTEGER NOT NULL REFERENCES rules(id),
    employee INTEGER NOT NULL REFERENCES employees(id),
    PRIMARY KEY(month, day, rule, employee)
);
"""

COLUMNS = {
    "pods": ("name", "lead"),
    "employees": ("name", "pod"),
    "brands": ("name", "pod"),
    "processes": ("name",),
    "rules": ("brand", "process", "policy", "minimum", "block", "queue"),
    "allocations": ("employee", "rule", "role"),
    "weekly_offs": ("employee", "weekday", "kind"),
    "holidays": ("day", "name"),
    "absences": ("employee", "day", "kind"),
    "overrides": ("rule", "day", "minimum"),
}


def connect():
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def rows(db, table):
    if table not in COLUMNS:
        raise ValueError("Unknown configuration table.")
    return [dict(row) for row in db.execute(f"SELECT * FROM {table} ORDER BY id")]


def save_config(db, table, record_id, values=None):
    """Write one configuration record and reopen final rosters for review."""
    columns = COLUMNS[table]
    with db:
        if values is None:
            db.execute(f"DELETE FROM {table} WHERE id = ?", (record_id,))
        else:
            if "name" in columns and not values["name"].strip():
                raise ValueError("Enter a name.")
            if "day" in columns and date.fromisoformat(values["day"]).isoformat() != values["day"]:
                raise ValueError("Use a date in YYYY-MM-DD format.")
            if table == "pods" and values["lead"] is not None:
                employee = db.execute(
                    "SELECT pod FROM employees WHERE id = ?", (values["lead"],)
                ).fetchone()
                if not employee or employee["pod"] != record_id:
                    raise ValueError("Choose a lead who belongs to this pod.")
            if table == "employees" and record_id is not None:
                lead = db.execute("SELECT id FROM pods WHERE lead = ?", (record_id,)).fetchone()
                if lead and lead["id"] != values["pod"]:
                    raise ValueError("Choose another pod lead before moving this employee.")
            params = tuple(values[column] for column in columns)
            if record_id is None:
                names = ", ".join(columns)
                placeholders = ", ".join("?" for _ in columns)
                db.execute(f"INSERT INTO {table} ({names}) VALUES ({placeholders})", params)
            else:
                setters = ", ".join(f"{column} = ?" for column in columns)
                db.execute(f"UPDATE {table} SET {setters} WHERE id = ?", (*params, record_id))
        db.execute("UPDATE rosters SET finalized = 0")


def assignments(db, month):
    return {
        (row["day"], row["rule"], row["employee"])
        for row in db.execute("SELECT * FROM assignments WHERE month = ?", (month,))
    }


def save_assignments(db, month, before, after):
    """Persist only the roster rows that changed."""
    with db:
        db.execute(
            "INSERT INTO rosters(month) VALUES (?) ON CONFLICT(month) DO UPDATE SET finalized=0",
            (month,),
        )
        db.executemany("DELETE FROM assignments WHERE month=? AND day=? AND rule=? AND employee=?",
                       ((month, *row) for row in before - after))
        db.executemany("INSERT INTO assignments VALUES (?, ?, ?, ?)",
                       ((month, *row) for row in after - before))
