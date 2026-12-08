"""SQLite storage. The data structures in dsa/ are loaded from these tables."""
import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).parent / "database" / "barangay.db"
RESIDENT_FIELDS = ("resident_no", "last_name", "first_name", "birthdate",
                   "sex", "purok", "contact", "registered_on")

SCHEMA = """
CREATE TABLE IF NOT EXISTS residents (
    id INTEGER PRIMARY KEY,
    resident_no INTEGER NOT NULL UNIQUE,
    last_name TEXT NOT NULL,
    first_name TEXT NOT NULL,
    birthdate TEXT NOT NULL,
    sex TEXT NOT NULL,
    purok INTEGER NOT NULL,
    contact TEXT NOT NULL DEFAULT '',
    registered_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    resident_id INTEGER NOT NULL,
    resident_name TEXT NOT NULL,
    document TEXT NOT NULL,
    purpose TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'waiting',
    created_at TEXT NOT NULL,
    served_at TEXT
);
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS logins (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL,
    success INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
"""


def connect():
    DB_PATH.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def init_db(sample=True):
    db = connect()
    db.executescript(SCHEMA)
    empty = db.execute("SELECT COUNT(*) FROM residents").fetchone()[0] == 0
    if empty and sample:
        seed(db)
    # Older databases do not record who did an action yet.
    columns = [c[1] for c in db.execute("PRAGMA table_info(actions)")]
    if "username" not in columns:
        db.execute("ALTER TABLE actions ADD COLUMN username TEXT "
                   "NOT NULL DEFAULT ''")
    columns = [c[1] for c in db.execute("PRAGMA table_info(users)")]
    for column, definition in [
            ("status", "TEXT NOT NULL DEFAULT 'active'"),
            ("code_hash", "TEXT"),
            ("code_sent", "REAL NOT NULL DEFAULT 0"),
            ("code_tries", "INTEGER NOT NULL DEFAULT 0")]:
        if column not in columns:
            db.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
    if not db.execute("SELECT 1 FROM users").fetchone():
        for username, name, password, role in [
                ("admin", "Administrator", "admin123", "admin"),
                ("staff", "Front Desk Staff", "staff123", "staff")]:
            db.execute(
                "INSERT INTO users (username, full_name, password_hash, role)"
                " VALUES (?,?,?,?)",
                (username, name, generate_password_hash(password), role))
    db.commit()
    db.close()


def seed(db):
    """Fictional sample residents. The insert order is mixed on purpose so
    that the binary search tree comes out reasonably balanced."""
    people = [
        ("Mendoza", "Carlo", "1990-04-12", "Male", 3),
        ("Dela Cruz", "Juan", "1958-01-23", "Male", 1),
        ("Reyes", "Maria", "1985-09-30", "Female", 2),
        ("Bautista", "Ana", "2001-06-15", "Female", 4),
        ("Garcia", "Pedro", "1976-11-02", "Male", 5),
        ("Ocampo", "Liza", "1995-03-08", "Female", 1),
        ("Santos", "Jose", "1949-12-19", "Male", 2),
        ("Aquino", "Grace", "1988-07-27", "Female", 3),
        ("Castillo", "Mark", "2003-02-14", "Male", 6),
        ("Flores", "Rosa", "1962-05-05", "Female", 4),
        ("Lopez", "Daniel", "1999-10-10", "Male", 5),
        ("Navarro", "Ella", "1993-08-21", "Female", 6),
        ("Pascual", "Ramon", "1981-04-03", "Male", 2),
        ("Torres", "Joy", "1997-01-17", "Female", 1),
        ("Villanueva", "Noel", "1970-06-29", "Male", 3),
    ]
    for i, (last, first, born, sex, purok) in enumerate(people):
        registered = date(2026, 1, 5) + timedelta(days=(i * 47) % 300)
        insert_resident(db, {
            "resident_no": 1001 + (i * 7) % 15, "last_name": last,
            "first_name": first, "birthdate": born, "sex": sex,
            "purok": purok, "contact": "", "registered_on": str(registered),
        })
    for rid, document, priority in [(1, "Barangay Clearance", 0),
                                    (7, "Certificate of Residency", 1),
                                    (4, "Certificate of Indigency", 0),
                                    (6, "Business Permit Clearance", 0)]:
        r = get_resident(db, rid)
        db.execute(
            "INSERT INTO requests (resident_id, resident_name, document,"
            " priority, created_at) VALUES (?,?,?,?,?)",
            (rid, f"{r['first_name']} {r['last_name']}", document,
             priority, now()))


def all_residents(db):
    rows = db.execute("SELECT * FROM residents ORDER BY id")
    return [dict(row) for row in rows]


def get_resident(db, resident_id):
    row = db.execute("SELECT * FROM residents WHERE id=?",
                     (resident_id,)).fetchone()
    return dict(row) if row else None


def insert_resident(db, record):
    columns = [c for c in ("id",) + RESIDENT_FIELDS if c in record]
    marks = ",".join("?" * len(columns))
    cursor = db.execute(
        f"INSERT INTO residents ({','.join(columns)}) VALUES ({marks})",
        [record[c] for c in columns])
    return cursor.lastrowid


def update_resident(db, resident_id, record):
    columns = [c for c in RESIDENT_FIELDS if c in record]
    db.execute(
        f"UPDATE residents SET {','.join(c + '=?' for c in columns)}"
        " WHERE id=?", [record[c] for c in columns] + [resident_id])


def log_action(db, kind, label, data, username):
    db.execute(
        "INSERT INTO actions (kind, label, data, created_at, username)"
        " VALUES (?,?,?,?,?)",
        (kind, label, json.dumps(data), now(), username))
