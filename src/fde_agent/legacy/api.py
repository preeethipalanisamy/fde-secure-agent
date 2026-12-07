"""A simulated LEGACY ticketing system API.

This stands in for the customer's old system that you cannot change. Its quirks are on purpose:
  * responses look like {"RC": 0, "DATA": ...} with numeric return codes
  * upper-case cryptic field names, 'N/A' instead of null
  * only exact-match filters + a title substring filter
  * pages of 10 rows
  * a rate limit (token bucket) that answers RC=429 instead of raising
The clean, typed model lives in repository.py. Never let the legacy shapes leak past that file.
"""
from __future__ import annotations
import sqlite3
import time
from pathlib import Path
from typing import Callable

PAGE_SIZE = 10
EXACT_FILTERS = {"CAT_CD", "STAT_CD", "ASSGN", "REQ_BY", "DEPT_CD", "PRI", "SENS_FLG"}


class LegacyTicketSystem:
    def __init__(self, db_path: str | Path, calls_per_minute: int = 120,
                 clock: Callable[[], float] = time.monotonic):
        self._con = sqlite3.connect(str(db_path), check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self.calls_per_minute = calls_per_minute
        self._clock = clock
        self._window_start = clock()
        self._calls_in_window = 0
        self.total_calls = 0

    # ---- rate limit -------------------------------------------------
    def _throttled(self) -> bool:
        now = self._clock()
        if now - self._window_start >= 60:
            self._window_start, self._calls_in_window = now, 0
        self._calls_in_window += 1
        self.total_calls += 1
        return self._calls_in_window > self.calls_per_minute

    # ---- read endpoints ---------------------------------------------
    def fetch_by_id(self, tkt_id: int) -> dict:
        if self._throttled():
            return {"RC": 429, "MSG": "THROTTLED"}
        row = self._con.execute("SELECT * FROM TICKETS WHERE TKT_ID = ?", (int(tkt_id),)).fetchone()
        if row is None:
            return {"RC": 404, "MSG": "NO SUCH TKT"}
        return {"RC": 0, "DATA": dict(row)}

    def query(self, filters: dict | None = None, ttl_like: str | None = None, page: int = 0) -> dict:
        if self._throttled():
            return {"RC": 429, "MSG": "THROTTLED"}
        filters = filters or {}
        bad = set(filters) - EXACT_FILTERS
        if bad:
            return {"RC": 400, "MSG": f"BAD FILTER {sorted(bad)}"}
        where, params = [], []
        for k, v in filters.items():
            where.append(f"{k} = ?")
            params.append(v)
        if ttl_like:
            where.append("TKT_TTL LIKE ?")
            params.append(f"%{ttl_like}%")
        sql = "SELECT * FROM TICKETS" + (" WHERE " + " AND ".join(where) if where else "")
        sql += " ORDER BY TKT_ID LIMIT ? OFFSET ?"
        rows = self._con.execute(sql, (*params, PAGE_SIZE + 1, page * PAGE_SIZE)).fetchall()
        more = len(rows) > PAGE_SIZE
        return {"RC": 0, "DATA": [dict(r) for r in rows[:PAGE_SIZE]], "MORE": "Y" if more else "N"}

    # ---- write endpoint ---------------------------------------------
    def post_note(self, tkt_id: int, text: str, who: str, idemp_key: str) -> dict:
        if self._throttled():
            return {"RC": 429, "MSG": "THROTTLED"}
        if self._con.execute("SELECT 1 FROM TICKETS WHERE TKT_ID = ?", (int(tkt_id),)).fetchone() is None:
            return {"RC": 404, "MSG": "NO SUCH TKT"}
        try:
            self._con.execute("INSERT INTO NOTES (TKT_ID, NOTE_TXT, NOTE_BY, IDEMP_KEY) VALUES (?,?,?,?)",
                              (int(tkt_id), text, who, idemp_key))
            self._con.commit()
            return {"RC": 0, "MSG": "NOTE ADDED"}
        except sqlite3.IntegrityError:
            return {"RC": 0, "MSG": "DUPLICATE IGNORED"}

    def notes_for(self, tkt_id: int) -> list[dict]:
        rows = self._con.execute("SELECT * FROM NOTES WHERE TKT_ID = ?", (int(tkt_id),)).fetchall()
        return [dict(r) for r in rows]
