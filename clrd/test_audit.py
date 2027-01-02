import unittest
import audit, metadata as md

class AuditTests(unittest.TestCase):
    def test_exact_match(self):
        r={"title":"A Continual Learning Method","arxiv_id":"2501.01234","sources":[]}
        audit.apply_arxiv(r,{"id":"2501.01234","title":"A Continual Learning Method","authors":["A Author"],"year":2025})
        self.assertEqual(r["audit"]["arXiv"]["state"],"matched")
        self.assertEqual(r["status"],"metadata_verified")
    def test_conflict(self):
        r={"title":"A Continual Learning Method","arxiv_id":"2501.01234"}
        audit.apply_arxiv(r,{"id":"2501.01234","title":"A Different Work"})
        self.assertTrue(r["identity_review"])
        self.assertEqual(r["audit"]["arXiv"]["state"],"title_conflict")
        self.assertNotIn("status",r)
    def test_crossref_ambiguous(self):
        r={"title":"A Continual Learning Method","year":2025}
        audit.apply_crossref(r,[{"title":r["title"],"id":"10.1234/a","year":2025},{"title":r["title"],"id":"10.1234/b","year":2025}])
        self.assertEqual(r["audit"]["Crossref"]["state"],"ambiguous")
        self.assertNotIn("doi",r)
    def test_ranks(self):
        a=[{"venue_normalized":"CVPR"},{"venue_normalized":"CVPR Workshop"},{"venue_normalized":"CVPR","venue_review":True}]
        audit.rank_labels(a)
        self.assertEqual(a[0]["ccf_rank"],"A")
        self.assertEqual(a[0]["icore_rank"],"A*")
        self.assertIsNone(a[1]["ccf_rank"])
        self.assertIsNone(a[2]["icore_rank"])
    def test_comment_not_venue(self):
        self.assertIsNone(md.normalize_venue("13 pages, 9 figures"))
if __name__=="__main__": unittest.main()
