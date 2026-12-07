import tempfile, unittest, pathlib
from helpers import ROOT
from fde_agent.legacy.seed import build
from fde_agent.legacy.api import LegacyTicketSystem
from fde_agent.legacy.repository import TicketRepository, parse_legacy_date, LegacyUnavailable


class LegacyTests(unittest.TestCase):
    def setUp(self):
        self.db = build(pathlib.Path(tempfile.mkdtemp()) / "t.db")

    def test_both_date_formats_normalise(self):
        self.assertEqual(parse_legacy_date("20260915"), "2026-09-15T00:00")
        self.assertEqual(parse_legacy_date("03/11/26 09:15"), "2026-11-03T09:15")
        self.assertIsNone(parse_legacy_date("N/A"))

    def test_codes_are_translated(self):
        t = TicketRepository(LegacyTicketSystem(self.db)).get("TCK-1001")
        self.assertEqual((t.priority, t.status, t.department, t.category), ("P3", "closed", "IT-Support", "vpn"))

    def test_na_becomes_none(self):
        self.assertIsNone(TicketRepository(LegacyTicketSystem(self.db)).get(1002).resolution)

    def test_unknown_ticket_is_none(self):
        self.assertIsNone(TicketRepository(LegacyTicketSystem(self.db)).get("TCK-99999"))

    def test_pagination_returns_everything(self):
        self.assertEqual(len(TicketRepository(LegacyTicketSystem(self.db)).search(limit=500)), 60)

    def test_throttling_is_retried_with_backoff(self):
        now = [0.0]
        sleeps = []
        sysm = LegacyTicketSystem(self.db, calls_per_minute=2, clock=lambda: now[0])
        repo = TicketRepository(sysm, sleep=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + 31)), cache=False)
        for i in range(1001, 1006):
            self.assertIsNotNone(repo.get(i))
        self.assertTrue(sleeps)
        self.assertEqual(sleeps[:2], [0.5, 1.0])      # exponential backoff within a single call

    def test_permanent_throttling_raises(self):
        sysm = LegacyTicketSystem(self.db, calls_per_minute=0)
        with self.assertRaises(LegacyUnavailable):
            TicketRepository(sysm, sleep=lambda s: None).get(1001)

    def test_notes_are_idempotent(self):
        repo = TicketRepository(LegacyTicketSystem(self.db))
        repo.add_note("TCK-1002", "hello", "bob"); repo.add_note("TCK-1002", "hello", "bob")
        self.assertEqual(len(repo.system.notes_for(1002)), 1)

    def test_cache_saves_legacy_calls(self):
        sysm = LegacyTicketSystem(self.db); repo = TicketRepository(sysm)
        repo.get(1001); repo.get(1001); repo.get(1001)
        self.assertEqual(sysm.total_calls, 1)


if __name__ == "__main__":
    unittest.main()
