"""Anti-corruption layer: turns the legacy system's ugly shapes into a clean typed model.

Responsibilities (the classic FDE integration work):
  1. normalise codes   (PRI 1 -> "P1", STAT_CD "IP" -> "in_progress", dept "PLT" -> "Platform")
  2. normalise dates   (both YYYYMMDD and DD/MM/YY HH:MM -> ISO 8601)
  3. normalise nulls   ("N/A" -> None)
  4. handle throttling (retry with exponential backoff)
  5. page through results
  6. make writes idempotent (so a retry never posts the same note twice)
"""
from __future__ import annotations
import hashlib
import time
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Callable, Optional

from .api import LegacyTicketSystem

DEPT = {"ITS": "IT-Support", "PLT": "Platform", "SEC": "Security", "CMP": "Compliance"}
DEPT_REV = {v: k for k, v in DEPT.items()}
STATUS = {"O": "open", "IP": "in_progress", "WC": "waiting_customer", "C": "closed"}
STATUS_REV = {v: k for k, v in STATUS.items()}
CATEGORY = {"VP": "vpn", "EM": "email", "PW": "password", "HW": "hardware", "SW": "software",
            "NW": "network", "AC": "access", "SC": "security", "HR": "hr", "DB": "database",
            "PR": "printer", "MF": "mfa"}
SENSITIVITY = {"N": "normal", "H": "hr", "S": "security"}


class LegacyUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Ticket:
    id: str
    title: str
    description: str
    category: str
    priority: str
    status: str
    assignee: str
    requester: str
    department: str
    created: Optional[str]
    closed: Optional[str]
    resolution: Optional[str]
    sensitivity: str

    def to_dict(self) -> dict:
        return asdict(self)


def parse_legacy_date(value: str | None) -> Optional[str]:
    """'20260915' or '03/11/26 09:15' -> ISO string. 'N/A'/None -> None."""
    if value is None or str(value).strip() in ("", "N/A"):
        return None
    v = str(value).strip()
    for fmt in ("%Y%m%d", "%d/%m/%y %H:%M"):
        try:
            return datetime.strptime(v, fmt).isoformat(timespec="minutes")
        except ValueError:
            continue
    return None


def _none(v):
    return None if v in (None, "", "N/A") else v


def normalise(raw: dict) -> Ticket:
    return Ticket(
        id=f"TCK-{int(raw['TKT_ID'])}",
        title=raw["TKT_TTL"] or "",
        description=_none(raw["TKT_DESC"]) or "",
        category=CATEGORY.get(raw["CAT_CD"], raw["CAT_CD"]),
        priority=f"P{int(raw['PRI'])}",
        status=STATUS.get(raw["STAT_CD"], raw["STAT_CD"]),
        assignee=raw["ASSGN"],
        requester=raw["REQ_BY"],
        department=DEPT.get(raw["DEPT_CD"], raw["DEPT_CD"]),
        created=parse_legacy_date(raw["DT_CRTD"]),
        closed=parse_legacy_date(raw["DT_CLSD"]),
        resolution=_none(raw["RESOL_TXT"]),
        sensitivity=SENSITIVITY.get(raw["SENS_FLG"], "normal"),
    )


def parse_ticket_id(value: str | int) -> Optional[int]:
    s = str(value).upper().replace("TCK-", "").strip()
    return int(s) if s.isdigit() else None


class TicketRepository:
    def __init__(self, system: LegacyTicketSystem, max_retries: int = 4,
                 sleep: Callable[[float], None] = time.sleep, cache: bool = True):
        self.system = system
        self.max_retries = max_retries
        self._sleep = sleep
        self._cache: dict[int, Ticket] = {} if cache else None  # type: ignore
        self.retries_used = 0

    def _call(self, fn, *args, **kwargs) -> dict:
        delay = 0.5
        for attempt in range(self.max_retries + 1):
            resp = fn(*args, **kwargs)
            if resp.get("RC") != 429:
                return resp
            self.retries_used += 1
            if attempt == self.max_retries:
                raise LegacyUnavailable("legacy ticket system is throttling requests")
            self._sleep(delay)
            delay *= 2
        raise LegacyUnavailable("unreachable")

    def get(self, ticket_id: str | int) -> Optional[Ticket]:
        n = parse_ticket_id(ticket_id)
        if n is None:
            return None
        if self._cache is not None and n in self._cache:
            return self._cache[n]
        resp = self._call(self.system.fetch_by_id, n)
        if resp["RC"] == 404:
            return None
        if resp["RC"] != 0:
            raise LegacyUnavailable(resp.get("MSG", "legacy error"))
        t = normalise(resp["DATA"])
        if self._cache is not None:
            self._cache[n] = t
        return t

    def search(self, *, assignee=None, requester=None, status=None, department=None,
               category=None, priority=None, title_contains=None, limit: int = 50) -> list[Ticket]:
        filters: dict = {}
        if assignee: filters["ASSGN"] = assignee
        if requester: filters["REQ_BY"] = requester
        if status: filters["STAT_CD"] = STATUS_REV.get(status, status)
        if department: filters["DEPT_CD"] = DEPT_REV.get(department, department)
        if category:
            rev = {v: k for k, v in CATEGORY.items()}
            filters["CAT_CD"] = rev.get(category, category)
        if priority: filters["PRI"] = int(str(priority).upper().replace("P", ""))
        out: list[Ticket] = []
        page = 0
        while len(out) < limit:
            resp = self._call(self.system.query, filters, title_contains, page)
            if resp["RC"] != 0:
                raise LegacyUnavailable(resp.get("MSG", "legacy error"))
            out.extend(normalise(r) for r in resp["DATA"])
            if resp.get("MORE") != "Y":
                break
            page += 1
        return out[:limit]

    def add_note(self, ticket_id: str, text: str, who: str) -> str:
        n = parse_ticket_id(ticket_id)
        key = hashlib.sha256(f"{n}|{who}|{text}".encode()).hexdigest()[:24]
        resp = self._call(self.system.post_note, n, text, who, key)
        if resp["RC"] != 0:
            raise LegacyUnavailable(resp.get("MSG", "legacy error"))
        return resp["MSG"]
