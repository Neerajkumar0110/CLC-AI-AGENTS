"""SQLite storage for chatbot leads, call bookings and the embedding cache.

During integration with Career Lab's systems, `Store.save_lead` is the one
place to point leads at their CRM or lead service.
"""

import json
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site TEXT NOT NULL,
    session_id TEXT NOT NULL,
    name TEXT, email TEXT, phone TEXT, company TEXT,
    requirement TEXT, budget TEXT, timeline TEXT, purchase_intent TEXT, notes TEXT,
    score INTEGER NOT NULL, category TEXT NOT NULL, score_reasons TEXT NOT NULL,
    consent INTEGER NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    UNIQUE (site, session_id)
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site TEXT NOT NULL,
    session_id TEXT NOT NULL,
    slot_start TEXT NOT NULL,
    name TEXT NOT NULL, email TEXT, phone TEXT, topic TEXT,
    summary TEXT, preferred_channel TEXT, transcript TEXT,
    notified INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'booked',
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS bookings_slot ON bookings (site, slot_start) WHERE status = 'booked';
CREATE TABLE IF NOT EXISTS embeddings (
    model TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    vector TEXT NOT NULL,
    PRIMARY KEY (model, text_hash)
);
"""


BOOKING_COLUMNS = {"summary": "TEXT", "preferred_channel": "TEXT", "transcript": "TEXT",
                   "notified": "INTEGER NOT NULL DEFAULT 0"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SlotTakenError(Exception):
    """The requested call slot was booked by someone else."""


class Store:
    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        # Several chatbot servers may share one file and start together: retry briefly.
        for attempt in range(10):
            try:
                with self._lock:
                    if str(path) != ":memory:":
                        self._conn.execute("PRAGMA journal_mode=WAL")
                    self._conn.executescript(SCHEMA)
                    self._add_missing_columns()
                    self._conn.commit()
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc) or attempt == 9:
                    raise
                time.sleep(0.3 * (attempt + 1))

    def _add_missing_columns(self) -> None:
        # Databases made before bookings carried the "talk to the team" details.
        have = {r["name"] for r in self._conn.execute("PRAGMA table_info(bookings)")}
        for column, kind in BOOKING_COLUMNS.items():
            if column not in have:
                self._conn.execute(f"ALTER TABLE bookings ADD COLUMN {column} {kind}")

    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    # ----- leads --------------------------------------------------------------
    def save_lead(self, site: str, session_id: str, lead: dict, score: dict) -> tuple[dict, bool]:
        """Insert or update this session's lead. Returns (lead, created)."""
        fields = ("name", "email", "phone", "company", "requirement", "budget",
                  "timeline", "purchase_intent", "notes")
        values = {f: lead.get(f) for f in fields}
        stamp = now_iso()
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM leads WHERE site = ? AND session_id = ?", (site, session_id)
            ).fetchone()
            if existing:
                # Keep earlier details the visitor gave unless they gave new ones.
                merged = {f: values[f] or existing[f] for f in fields}
                self._conn.execute(
                    f"UPDATE leads SET {', '.join(f'{f} = ?' for f in fields)}, score = ?, category = ?, "
                    "score_reasons = ?, updated_at = ? WHERE id = ?",
                    (*merged.values(), score["score"], score["category"],
                     json.dumps(score["reasons"]), stamp, existing["id"]),
                )
                lead_id, created = existing["id"], False
            else:
                cur = self._conn.execute(
                    f"INSERT INTO leads (site, session_id, {', '.join(fields)}, score, category, "
                    "score_reasons, consent, created_at, updated_at) VALUES "
                    f"(?, ?, {', '.join('?' for _ in fields)}, ?, ?, ?, 1, ?, ?)",
                    (site, session_id, *values.values(), score["score"], score["category"],
                     json.dumps(score["reasons"]), stamp, stamp),
                )
                lead_id, created = cur.lastrowid, True
            self._conn.commit()
            row = dict(self._conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone())
        row["score_reasons"] = json.loads(row["score_reasons"])
        return row, created

    def get_lead(self, site: str, session_id: str) -> dict | None:
        rows = self._rows("SELECT * FROM leads WHERE site = ? AND session_id = ?", (site, session_id))
        return rows[0] if rows else None

    def list_leads(self, site: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM leads", ()
        if site:
            sql, args = sql + " WHERE site = ?", (site,)
        rows = self._rows(sql + " ORDER BY updated_at DESC", args)
        for r in rows:
            r["score_reasons"] = json.loads(r["score_reasons"])
        return rows

    # ----- bookings -----------------------------------------------------------
    def booked_slots(self, site: str) -> set[str]:
        return {r["slot_start"] for r in self._rows(
            "SELECT slot_start FROM bookings WHERE site = ? AND status = 'booked'", (site,))}

    def session_booking(self, site: str, session_id: str) -> dict | None:
        rows = self._rows(
            "SELECT * FROM bookings WHERE site = ? AND session_id = ? AND status = 'booked'",
            (site, session_id),
        )
        return rows[0] if rows else None

    def add_booking(self, site: str, session_id: str, data: dict) -> dict:
        with self._lock:
            try:
                cur = self._conn.execute(
                    "INSERT INTO bookings (site, session_id, slot_start, name, email, phone, topic, "
                    "summary, preferred_channel, transcript, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (site, session_id, data["slot_start"], data["name"], data.get("email"),
                     data.get("phone"), data.get("topic"), data.get("summary"),
                     data.get("preferred_channel"), data.get("transcript"), now_iso()),
                )
            except sqlite3.IntegrityError as exc:
                raise SlotTakenError(data["slot_start"]) from exc
            self._conn.commit()
            return dict(self._conn.execute("SELECT * FROM bookings WHERE id = ?", (cur.lastrowid,)).fetchone())

    def mark_booking_notified(self, booking_id: int) -> None:
        with self._lock:
            self._conn.execute("UPDATE bookings SET notified = 1 WHERE id = ?", (booking_id,))
            self._conn.commit()

    def list_bookings(self, site: str | None = None) -> list[dict]:
        if site:
            return self._rows("SELECT * FROM bookings WHERE site = ? ORDER BY slot_start", (site,))
        return self._rows("SELECT * FROM bookings ORDER BY slot_start")

    # ----- embedding cache ----------------------------------------------------
    def get_vectors(self, model: str, hashes: list[str]) -> dict[str, list[float]]:
        if not hashes:
            return {}
        found: dict[str, list[float]] = {}
        for i in range(0, len(hashes), 500):
            part = hashes[i:i + 500]
            rows = self._rows(
                f"SELECT text_hash, vector FROM embeddings WHERE model = ? AND text_hash IN "
                f"({', '.join('?' for _ in part)})",
                (model, *part),
            )
            found.update({r["text_hash"]: json.loads(r["vector"]) for r in rows})
        return found

    def put_vectors(self, model: str, vectors: dict[str, list[float]]) -> None:
        with self._lock:
            self._conn.executemany(
                "INSERT OR REPLACE INTO embeddings (model, text_hash, vector) VALUES (?, ?, ?)",
                [(model, h, json.dumps([round(x, 6) for x in v])) for h, v in vectors.items()],
            )
            self._conn.commit()
