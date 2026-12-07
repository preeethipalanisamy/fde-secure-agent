import unittest
from helpers import ROOT
from fde_agent.core.text import tokenize, identifiers, stem
from fde_agent.core.ingest import ingest_directory
from fde_agent.retrieval.bm25 import BM25
from fde_agent.retrieval.retriever import rrf


class TextTests(unittest.TestCase):
    def test_identifiers_are_kept_whole_and_split(self):
        toks = tokenize("Error ERR-4012 on vpn-gw-02")
        self.assertIn("err-4012", toks); self.assertIn("4012", toks); self.assertIn("vpn-gw-02", toks)

    def test_stemming_meets_in_the_middle(self):
        self.assertEqual(stem("isolate"), stem("isolated"))
        self.assertEqual(stem("passwords"), stem("password"))

    def test_identifier_detection(self):
        self.assertEqual(identifiers("what is ERR-4012?"), {"err-4012"})


class RetrievalTests(unittest.TestCase):
    def test_bm25_prefers_exact_identifier(self):
        bm = BM25(["error err-4012 certificate expired", "error err-4015 mfa timeout", "mailbox quota is 50 gb"])
        self.assertEqual(bm.score("ERR-4012")[0][0], 0)

    def test_rrf_rewards_agreement(self):
        fused = rrf([[1, 2, 3], [3, 1, 4]])
        self.assertEqual(fused[0][0], 1)

    def test_rrf_weights_shift_the_winner(self):
        fused = rrf([[1, 2], [2, 1]], weights=[0.1, 1.0])
        self.assertEqual(fused[0][0], 2)


class IngestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chunks, cls.report = ingest_directory(ROOT / "data" / "docs")

    def test_orphan_file_is_quarantined_not_indexed(self):
        self.assertIn("orphan_meeting_notes.txt", self.report.orphan_files)
        self.assertFalse(any("orphan" in c.doc_id.lower() for c in self.chunks))

    def test_missing_file_is_reported(self):
        self.assertEqual([m["doc_id"] for m in self.report.missing_files], ["KB-099"])

    def test_html_is_cleaned(self):
        text = " ".join(c.text for c in self.chunks if c.doc_id == "KB-020")
        self.assertNotIn("<", text); self.assertNotIn("trackPageView", text); self.assertNotIn("OldWiki", text)
        self.assertIn("files01.meridian.example", text)

    def test_versions_are_flagged(self):
        pairs = [tuple(sorted(d["docs"])) for d in self.report.near_duplicates]
        self.assertIn(("KB-001", "KB-001-OLD"), pairs)


if __name__ == "__main__":
    unittest.main()
