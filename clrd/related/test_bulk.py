import unittest,datetime as dt
from unittest.mock import patch
import bulk

class BulkTests(unittest.TestCase):
    def test_split_keeps_full_window(self):
        t=bulk.make_task("few-shot-learning","arxiv",dt.date(2020,1,1),dt.date(2020,12,31))
        state={"tasks":{bulk.tid(t):t}}
        self.assertTrue(bulk.split(state,t))
        children=sorted((x for x in state["tasks"].values() if x is not t),key=lambda x:x["start"])
        self.assertEqual(children[0]["start"],t["start"])
        self.assertEqual(children[-1]["end"],t["end"])
        self.assertEqual(bulk.day(children[0]["end"])+dt.timedelta(days=1),bulk.day(children[1]["start"]))
        self.assertEqual(t["state"],"split")
    def test_arxiv_version_doi(self):
        self.assertEqual(bulk.normalized_record({"doi":"10.48550/arxiv.2401.01234"})["arxiv_id"],"2401.01234")
        self.assertNotIn("doi",bulk.normalized_record({"doi":"10.48550/arxiv.2401.01234"}))
    def test_crossref_filters_fuzzy_noise(self):
        t=bulk.make_task("few-shot-learning","crossref",dt.date(2020,1,1),dt.date(2020,12,31),term="few-shot learning")
        rec={"DOI":"10.1/example","title":["A Few-shot Learning Method"],"published":{"date-parts":[[2020]]},"URL":"https://doi.org/10.1/example"}
        bad={**rec,"DOI":"10.1/noise","title":["Unrelated Paper"]}
        with patch.object(bulk.ix,"fetch",return_value={"message":{"items":[rec,bad],"total-results":2}}):
            rows,n,total,cursor,complete=bulk.crossref_page(t)
        self.assertEqual(n,2);self.assertEqual(len(rows),1);self.assertTrue(complete)
    def test_plan_covers_topics(self):
        state={"tasks":{}}
        bulk.plan(state,dt.date(2026,12,13),["arxiv","crossref"])
        self.assertEqual({t["topic"] for t in state["tasks"].values()},set(bulk.lib.BY_TOPIC))
        self.assertEqual({t["provider"] for t in state["tasks"].values()},{"arxiv","crossref"})
        n=len(state["tasks"]);bulk.plan(state,dt.date(2026,12,13),["arxiv","crossref"])
        self.assertEqual(n,len(state["tasks"]))
if __name__=="__main__":unittest.main()
