"""Deterministic offline smoke tests; API tests use mocked responses."""
import json, unittest
from unittest.mock import patch
import clrd, metadata, index_sources as ix

class CatalogTests(unittest.TestCase):
    def test_seed_and_catalog(self):
        seed=clrd.load(clrd.SEED)
        self.assertEqual(len(seed),606)
        self.assertEqual(len({r["sources"][0]["row"] for r in seed}),606)
        rows=clrd.load(clrd.CAT)
        self.assertGreaterEqual(len(rows),2000)
        lineage={s.get("row") for r in rows for s in r["sources"] if s.get("repo")=="yyy24601/awesome-continual-learning"}
        self.assertEqual(set(range(1,607)),lineage-{None})
        self.assertEqual(len(rows),metadata.coverage(rows)["records"])
    def test_original_parser(self):
        a=clrd.parse_md("- Example Prototype Continual Learning (**ICML 2025**) [[paper](https://arxiv.org/abs/2501.01234v2)]","example/test")
        self.assertEqual(len(a),1)
        self.assertEqual(a[0]["arxiv_id"],"2501.01234")
        self.assertEqual(a[0]["title"],"Example Prototype Continual Learning")
        self.assertEqual(a[0]["venue"],"ICML")
    def test_tables_and_bullets(self):
        a=ix.curated_extra("| [A New Continual Learning Method](https://arxiv.org/abs/2501.01234) | ABC | CVPR 2025 | - |\n- A Different Continual Learning Method (2024) [[paper]](https://arxiv.org/abs/2401.12345)","example/test")
        self.assertEqual(len(a),2)
        self.assertEqual(a[0]["venue"],"CVPR")
        self.assertEqual(a[1]["year"],2024)
    def test_identity(self):
        a={"title":"A test paper","year":2025,"arxiv_id":"2501.01234","sources":[{"provider":"test","id":"a"}]}
        b=dict(a,title="A different paper")
        r=clrd.add([], [a,a,b,b])
        self.assertEqual(len(r),2)
        self.assertTrue(all(x.get("identity_review") for x in r))
        c=dict(a,title="A test paper",arxiv_id="2501.99999")
        self.assertEqual(len(clrd.add(r,[c])),3)
    def test_venue(self):
        for raw,name in [("CVPR2025","CVPR"),("NeruIPS","NeurIPS"),("TPAMI 24","TPAMI"),("CVPRW","CVPR Workshop"),("ACM Computing Surveys","CSUR"),("arXiv 2025","arXiv")]:
            self.assertEqual(metadata.normalize_venue(raw),name)
    def test_arxiv_doi(self):
        r=metadata.prepare({"title":"Test paper","doi":"10.48550/arxiv.2501.01234"})
        self.assertEqual(r["arxiv_id"],"2501.01234")
        self.assertNotIn("doi",r)
    def test_crossref(self):
        payload={"message":{"items":[{"title":["Continual learning using modules"],"DOI":"10.1234/example","published":{"date-parts":[[2025]]},"container-title":["Example Journal"],"type":"journal-article"}]}}
        with patch.object(ix,"fetch",return_value=payload):
            rows,complete=ix.crossref_search("continual learning","2025-01-01","2025-12-31",1)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["verified_venue"],"Example Journal")
        self.assertTrue(complete)
    def test_dblp(self):
        payload={"result":{"hits":{"@total":"1","hit":[{"info":{"title":"A Continual Learning Example","year":"2025","key":"conf/example/a","venue":"Example","authors":{"author":{"text":"Example Author"}},"ee":"https://doi.org/10.1234/test","doi":"10.1234/test"}}]}}}
        with patch.object(ix,"fetch",return_value=payload):
            rows,complete=ix.dblp_search("continual learning","2025-01-01","2025-12-31",1)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["authors"],["Example Author"])
        self.assertTrue(complete)
    def test_semantic(self):
        payload={"data":[{"title":"Continual Learning Example","paperId":"example","year":2025,"externalIds":{"ArXiv":"2501.01234"},"authors":[]}]}
        with patch.object(ix,"fetch",return_value=payload):
            rows,complete=ix.semantic_search("continual learning","2025-01-01","2025-12-31",1)
        self.assertEqual(rows[0]["arxiv_id"],"2501.01234")
        self.assertTrue(complete)
    def test_openreview(self):
        payload={"notes":[{"id":"example","forum":"example","cdate":1735689600000,"content":{"title":{"value":"Continual Learning Example"}}}]}
        with patch.object(ix,"fetch",return_value=payload):
            rows,complete=ix.openreview_search("continual learning","2025-01-01","2025-12-31",1)
        self.assertEqual(rows[0]["publication_type"],"openreview_record")
        self.assertTrue(complete)

if __name__=="__main__":
    unittest.main()
