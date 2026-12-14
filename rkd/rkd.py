#!/usr/bin/env python3
"""RKD V0.1: unified catalog, provenance-aware fields, local SQLite/FTS.
No paid API, no full-text redistribution, no inferred research claims.
"""
import argparse, hashlib, json, re, sqlite3, sys, time
from pathlib import Path
from collections import Counter, defaultdict
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"clrd"/"related"))
import library as lib
import clrd, metadata as md, publication_overlay as pub

FIELDS=("abstract","research_problem","research_question","research_gap","motivation","key_insight","novelty","contributions","methodology","core_mechanism","assumptions","problem_setting","datasets","backbones","baselines","key_findings","limitations","future_work","conclusion")
NS={"a":"http://www.w3.org/2005/Atom"}

def norm_id(value,kind):
    if not isinstance(value,str):return None
    v=value.strip().lower()
    if kind=="arxiv_id":
        v=re.sub(r"^https?://arxiv.org/abs/","",v)
        v=re.sub(r"v[0-9]+$","",v)
        return v if re.fullmatch(r"(?:\d{4}\.\d{4,5}|[a-z.\-]+/\d{7})",v) else None
    v=re.sub(r"^https?://(?:dx\.)?doi.org/","",v)
    return v if v.startswith("10.") and not v.startswith("10.48550/arxiv.") else None

def catalog():
    core=clrd.load(clrd.CAT); related=lib.catalog_rows()
    # Keep rank overlay current for the snapshot being imported.
    for r in core+related:md.venue_fields(r)
    pub.apply(core+related,pub.load_evidence())
    import audit
    audit.rank_labels(core+related)
    groups=defaultdict(list)
    for label,rows in (("CLRD",core),("related",related)):
        for i,r in enumerate(rows):
            title=r.get("title") or ""
            if not title.strip():continue
            aid=norm_id(r.get("arxiv_id"),"arxiv_id");doi=norm_id(r.get("doi"),"doi")
            conflict=bool(r.get("identity_review") or r.get("core_identity_review"))
            # No merge of title-only, flagged, or conflicting identities.
            fallback=r.get("record_id") or hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            key=(lib.canon(title),aid or "",doi or "") if not conflict and (aid or doi) else ("row",label,lib.canon(title),fallback)
            groups[key].append((label,i,r,aid,doi,conflict))
    for key,items in groups.items():
        r=max((x[2] for x in items),key=lambda x:(bool(x.get("publication_evidence")),x.get("status")=="metadata_verified"))
        memberships=set();links=[]
        for label,i,row,aid,doi,conflict in items:
            if label=="CLRD":memberships.add("CLRD")
            memberships.update(row.get("libraries") or [])
            memberships.update(row.get("topics") or [])
            links.append(dict(catalog=label,row=i,record_id=row.get("record_id"),title=row.get("title"),arxiv_id=aid,doi=doi))
        ident=hashlib.sha256(json.dumps(key,ensure_ascii=False).encode()).hexdigest()[:24]
        yield dict(id=ident,title=r["title"],year=r.get("verified_year") or r.get("year"),venue=r.get("venue_normalized"),ccf=r.get("ccf_rank"),icore=r.get("icore_rank"),arxiv_id=norm_id(r.get("arxiv_id"),"arxiv_id"),doi=norm_id(r.get("doi"),"doi"),url=r.get("formal_paper_url") or (r.get("paper_urls") or [None])[0],identity_conflict=any(x[5] for x in items),memberships=sorted(memberships),links=links)

def connect(path):
    db=sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS papers(id TEXT PRIMARY KEY,title TEXT NOT NULL,metadata TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS knowledge(paper_id TEXT NOT NULL,field TEXT NOT NULL,value TEXT NOT NULL,source_url TEXT NOT NULL,locator TEXT NOT NULL,scope TEXT NOT NULL,status TEXT NOT NULL,claim_type TEXT NOT NULL,extractor TEXT NOT NULL,source_version TEXT NOT NULL,PRIMARY KEY(paper_id,field,source_url,locator,extractor,source_version));
    CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(paper_id UNINDEXED,title,field,value);
    """)
    return db

def rebuild_search(db):
    db.execute("DELETE FROM search_index")
    db.execute("INSERT INTO search_index SELECT id,title,'title','' FROM papers WHERE active=1")
    db.execute("INSERT INTO search_index SELECT k.paper_id,p.title,k.field,k.value FROM knowledge k JOIN papers p ON p.id=k.paper_id WHERE p.active=1")
    db.commit()

def build(path):
    db=connect(path)
    db.execute("UPDATE papers SET active=0")
    count=0
    for r in catalog():
        db.execute("INSERT INTO papers(id,title,metadata,active) VALUES(?,?,?,1) ON CONFLICT(id) DO UPDATE SET title=excluded.title,metadata=excluded.metadata,active=1",(r["id"],r["title"],json.dumps(r,ensure_ascii=False)))
        count+=1
    rebuild_search(db)
    print(json.dumps({"active_paper_records":count,"knowledge_fields":db.execute("SELECT count(*) FROM knowledge").fetchone()[0],"note":"Conservative identity grouping; not a certified unique-paper count."}))
    return db

def ingest(db,path):
    # Explicit local/private import only. A semantic extractor supplies evidence, not guesses.
    count=0
    for line in path.read_text(encoding="utf8").splitlines():
        if not line.strip():continue
        x=json.loads(line)
        keys=("paper_id","field","value","source_url","locator","scope","status","claim_type","extractor","source_version")
        if not all(isinstance(x.get(k),str) and x[k].strip() for k in keys):raise ValueError("Missing field or provenance")
        if x["field"] not in FIELDS or x["scope"] not in ("abstract","full_text") or x["status"] not in ("candidate","reviewed") or x["claim_type"] not in ("author_reported","extractor_inference"):raise ValueError("Invalid knowledge field")
        if x["field"]=="abstract" and x.get("rights_to_store") is not True:raise ValueError("Abstract storage requires permission")
        if x["scope"]=="abstract" and x["field"] in ("core_mechanism","assumptions","baselines","limitations","future_work") and x["status"]=="reviewed":raise ValueError("Deep fields need full-text verification")
        if not db.execute("SELECT 1 FROM papers WHERE id=? AND active=1",(x["paper_id"],)).fetchone():raise ValueError("Unknown paper ID")
        db.execute("INSERT OR REPLACE INTO knowledge VALUES(?,?,?,?,?,?,?,?,?,?)",tuple(x[k] for k in keys));count+=1
    rebuild_search(db);print(json.dumps({"imported_fields":count}))

def probe(db,limit):
    # Only count availability. No abstract text is persisted or printed.
    rows=[json.loads(x[0]) for x in db.execute("SELECT metadata FROM papers WHERE active=1")]
    rows=[r for r in rows if r["arxiv_id"] and not r["identity_conflict"]]
    rows.sort(key=lambda r:(not bool(set(r["memberships"]) & {"prototype-learning","few-shot-learning","metric-learning"}),not bool(r["ccf"] or r["icore"]),r["id"]))
    chosen={}
    for r in rows:
        chosen.setdefault(r["arxiv_id"],r)
        if len(chosen)>=limit:break
    counts=Counter(requested=len(chosen))
    for start in range(0,len(chosen),20):
        ids=list(chosen)[start:start+20]
        try:
            url="https://export.arxiv.org/api/query?"+urlencode({"id_list":",".join(ids),"max_results":len(ids)})
            with urlopen(Request(url,headers={"User-Agent":"RKD metadata pilot (github.com/yyy24601/awesome-continual-learning)"}),timeout=30) as resp:
                root=ET.fromstring(resp.read(4000000))
            for entry in root.findall("a:entry",NS):
                aid=norm_id(entry.findtext("a:id",default="",namespaces=NS),"arxiv_id")
                if aid not in chosen:continue
                if lib.canon(entry.findtext("a:title",default="",namespaces=NS))!=lib.canon(chosen[aid]["title"]):
                    counts["title_conflict"]+=1;continue
                counts["identity_matches"]+=1
                abstract=entry.findtext("a:summary",default="",namespaces=NS)
                if abstract.strip():counts["abstract_available"]+=1
        except Exception as ex:
            counts["provider_error_batches"]+=1
            print("Provider error:",type(ex).__name__,getattr(ex,"code",""))
        if start+20<len(chosen):time.sleep(4)
    print(json.dumps(dict(counts),sort_keys=True))

def main():
    p=argparse.ArgumentParser();p.add_argument("--db",type=Path,default=Path("rkd-local.sqlite"))
    sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("build")
    a=sub.add_parser("probe");a.add_argument("--limit",type=int,default=40)
    a=sub.add_parser("ingest");a.add_argument("input",type=Path)
    a=sub.add_parser("search");a.add_argument("query");a.add_argument("--limit",type=int,default=20)
    args=p.parse_args()
    if args.cmd=="build":build(args.db)
    elif args.cmd=="probe":probe(connect(args.db),max(1,min(100,args.limit)))
    elif args.cmd=="ingest":ingest(connect(args.db),args.input)
    else:
        db=connect(args.db)
        for x in db.execute("SELECT paper_id,title,field,value FROM search_index WHERE search_index MATCH ? ORDER BY bm25(search_index) LIMIT ?",(args.query,args.limit)):
            print(json.dumps(x,ensure_ascii=False))
if __name__=="__main__":main()
