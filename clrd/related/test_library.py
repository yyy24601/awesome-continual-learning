import unittest
import library as lib

class RelatedTests(unittest.TestCase):
    def row(self,title="Example Paper",arxiv_id="2401.00001",topic="metric-learning"):
        return {"title":title,"arxiv_id":arxiv_id,"topics":[topic],"sources":[{"provider":"test"}],"paper_urls":[]}
    def test_merge_cross_topic_and_idempotence(self):
        a=self.row();b=self.row(topic="few-shot-learning")
        m=lib.merge([a,b])
        self.assertEqual(len(m),1)
        self.assertEqual(set(m[0]["libraries"]),{"RRL","Mechanism"})
        self.assertEqual(len(lib.merge(m+[a,b])),1)
    def test_conflicting_identity_retained(self):
        a=self.row();b=self.row(title="Different Paper")
        m=lib.merge([a,b])
        self.assertEqual(len(m),2)
        self.assertTrue(all(r["identity_review"] for r in m))
    def test_same_title_conflicting_ids_retained(self):
        a=self.row();b=self.row(arxiv_id="2401.00002")
        m=lib.merge([a,b])
        self.assertEqual(len(m),2)
        self.assertEqual(len(lib.merge(m+[a,b])),2)
    def test_core_link_requires_exact_title_and_id(self):
        a=self.row()
        lib.core_links([a],[self.row(title="Different Paper")])
        self.assertFalse(a["core_links"])
        self.assertTrue(a["core_identity_review"])
        lib.core_links([a],[self.row()])
        self.assertEqual(len(a["core_links"]),1)
    def test_topics_seed_coverage(self):
        self.assertEqual(len(lib.TOPICS),25)
        rows=[r for p in lib.SEEDS for r in lib.load(lib.DATA/p)]
        self.assertGreater(len(rows),2500)
        self.assertTrue(all(r["topics"] and r["sources"] and r["paper_urls"] for r in rows))
        self.assertTrue(all(set(r["topics"])<=lib.BY_TOPIC.keys() for r in rows))
if __name__=="__main__":unittest.main()
