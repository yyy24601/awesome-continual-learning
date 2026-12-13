"""V2: bounded, resumable, multi-source bibliography discovery.
All persisted fields are bibliographic facts; no abstracts/full text copied.
Coverage means query-window coverage, never recall against all literature.
"""
import argparse, datetime as dt, hashlib, json, os, re, time, xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
import library as lib
import clrd, audit, metadata as md, index_sources as ix

DATA=lib.DATA
RAW=DATA/"pages"
STATE=DATA/"bulk_state.json"
STATUS=DATA/"bulk_status.json"
NS=audit.NS
PAGE_SIZE=200
def day(s):return dt.date.fromisoformat(s)
def key(*args):return hashlib.sha256("|".join(map(str,args)).encode()).hexdigest()[:24]
def read_json(p,default):return json.loads(p.read_text()) if p.exists() else default
def save(p,value):lib.save_json(p,value)
def phrase(s):return " ".join(re.findall(r"\w+",s.casefold()))
def make_task(topic,provider,start,end,mode="history",term=None):
    return {"topic":topic,"provider":provider,"start":str(start),"end":str(end),"mode":mode,"term":term,"offset":0,"pages":0,"returned":0,"state":"pending","attempts":0}
def tid(t):return key(t["topic"],t["provider"],t["start"],t["end"],t["mode"],t.get("term"))
def arxiv_page(t):
    terms=[t["term"]] if t.get("term") else lib.BY_TOPIC[t["topic"]]["queries"]
    q="("+" OR ".join('ti:"'+s+'" OR abs:"'+s+'"' for s in terms)+")"
    q+=" AND submittedDate:["+t["start"].replace("-","")+"0000 TO "+t["end"].replace("-","")+"2359]"
    raw=clrd.get("https://export.arxiv.org/api/query",{"search_query":q,"start":t["offset"],"max_results":PAGE_SIZE,"sortBy":"submittedDate","sortOrder":"ascending"})
    root=ET.fromstring(raw)
    total=root.findtext("{http://a9.com/-/spec/opensearch/1.1/}totalResults")
    if total is None or not total.isdigit():raise ValueError("missing result count")
    total=int(total);rows=[]; entries=root.findall("a:entry",NS)
    for e in entries:
        a=clrd.ids([e.findtext("a:id","",NS)]).get("arxiv_id")
        title=" ".join(e.findtext("a:title","",NS).split())
        date=e.findtext("a:published","",NS)
        if not a or not title or not date[:4].isdigit():continue
        summary=e.findtext("a:summary","",NS)
        field="title" if any(phrase(s) in phrase(title) for s in terms) else "abstract/query"
        r={"title":title,"arxiv_id":a,"topics":[t["topic"]],"paper_urls":["https://arxiv.org/abs/"+a],"sources":[{"provider":"arXiv","id":a}],"topic_match_field":field}
        audit.apply_arxiv(r,{"id":a,"title":title,"url":r["paper_urls"][0],"authors":[x.findtext("a:name","",NS) for x in e.findall("a:author",NS)],"year":int(date[:4]),"publication_date":date[:10],"journal_ref":e.findtext("x:journal_ref",None,NS),"doi":e.findtext("x:doi",None,NS)})
        rows.append(r)
    if t["offset"]<total and not rows:raise ValueError("unexpected empty arXiv page")
    return rows,len(entries),total,None,t["offset"]+len(entries)>=total
def crossref_page(t):
    # Crossref is fuzzy. Only retain exact normalized phrase evidence in title or abstract.
    term=t["term"];cursor=t.get("cursor","*")
    p=ix.fetch("https://api.crossref.org/works",{"query.bibliographic":term,"filter":"from-pub-date:"+t["start"]+",until-pub-date:"+t["end"],"rows":PAGE_SIZE,"cursor":cursor,"select":"DOI,title,author,container-title,published,type,URL,abstract"})["message"]
    batch=p.get("items",[]);rows=[]
    for w in batch:
        title=ix.clean((w.get("title") or [""])[0]);doi=w.get("DOI")
        if not title or not doi:continue
        titlematch=phrase(term) in phrase(title)
        abstractmatch=phrase(term) in phrase(ix.clean(w.get("abstract") or ""))
        if not titlematch and not abstractmatch:continue
        rec=audit.crossref_record(w)
        r={"title":title,"doi":doi.lower(),"topics":[t["topic"]],"paper_urls":[rec["url"]],"sources":[{"provider":"Crossref","id":doi.lower()}],"topic_match_field":"title" if titlematch else "abstract"}
        audit.matched(r,"Crossref",rec);rows.append(r)
    return rows,len(batch),p.get("total-results"),p.get("next-cursor"),len(batch)<PAGE_SIZE or not p.get("next-cursor")
def openalex_page(t):
    token=os.environ.get("OPENALEX_API_KEY","")
    p=ix.fetch("https://api.openalex.org/works",{"search":'"'+t["term"]+'"',"filter":"from_publication_date:"+t["start"]+",to_publication_date:"+t["end"],"sort":"publication_date:desc","per_page":200,"cursor":t.get("cursor","*"),"select":"id,doi,display_name,publication_year,publication_date,authorships,primary_location,type,ids,abstract_inverted_index,referenced_works",**({"api_key":token} if token else {})})
    rows=[]
    for w in p.get("results",[]):
        title=w.get("display_name"); oid=w.get("id")
        if not title or not oid:continue
        words=w.get("abstract_inverted_index") or {}
        abstract=" ".join(word for _,word in sorted((pos,word) for word,positions in words.items() for pos in positions))
        if phrase(t["term"]) not in phrase(title) and phrase(t["term"]) not in phrase(abstract):continue
        loc=w.get("primary_location") or {};src=loc.get("source") or {}
        urls=[v for v in [w.get("doi"),loc.get("landing_page_url"),oid] if v]
        r={"title":title,"topics":[t["topic"]],"openalex_id":oid,"year":w.get("publication_year"),"publication_date":w.get("publication_date"),"verified_venue":src.get("display_name"),"venue":src.get("display_name"),"publication_type":w.get("type"),"authors":[a["author"]["display_name"] for a in w.get("authorships",[]) if a.get("author",{}).get("display_name")],"paper_urls":urls,"sources":[{"provider":"OpenAlex","id":oid}],"status":"metadata_verified","referenced_work_ids":w.get("referenced_works") or [],"topic_match_field":"title" if phrase(t["term"]) in phrase(title) else "abstract"}
        r.update(clrd.ids(urls));rows.append(r)
    batch=p.get("results",[]);meta=p.get("meta",{})
    return rows,len(batch),meta.get("count"),meta.get("next_cursor"),not batch or not meta.get("next_cursor")
def enqueue(state,t):
    state["tasks"].setdefault(tid(t),t)
def split(state,t):
    a,b=day(t["start"]),day(t["end"])
    if a==b:return False
    m=a+(b-a)//2
    for lo,hi in [(a,m),(m+dt.timedelta(days=1),b)]:
        enqueue(state,make_task(t["topic"],t["provider"],lo,hi,t["mode"],t.get("term")))
    t["state"]="split";return True
def plan(state,today,providers):
    # Newest full calendar years first; historical coverage remains explicit.
    for topic in lib.TOPICS:
        for provider in providers:
            terms=[None] if provider=="arxiv" else topic["queries"]
            for term in terms:
                for y in range(today.year,1989,-1):
                    enqueue(state,make_task(topic["id"],provider,dt.date(y,1,1),min(today,dt.date(y,12,31)),term=term))
                # Fixed weekly buckets with overlapping trailing windows for late indexing.
                monday=today-dt.timedelta(days=today.weekday())
                for shift in (0,7):
                    start=monday-dt.timedelta(days=shift+28);end=min(today,monday-dt.timedelta(days=shift)+dt.timedelta(days=6))
                    enqueue(state,make_task(topic["id"],provider,start,end,"recent",term))
def normalized_record(r):
    r=dict(r)
    doi=r.get("doi") or ""
    if doi.startswith("10.48550/arxiv."):
        r.setdefault("arxiv_id",doi.split("arxiv.",1)[1]);r.pop("doi")
    return r
def materialize(state,verify_limit=0,crossref_limit=0):
    seeds=[r for f in lib.SEEDS for r in lib.load(DATA/f)]
    old=lib.catalog_rows()
    seeds+=lib.load(DATA/"source_recovery.jsonl")
    pages=[r for f in sorted(RAW.glob("*.jsonl")) for r in lib.load(f)]
    rows=lib.merge([normalized_record(r) for r in old+seeds+pages])
    checked,errors=lib.verify(rows,verify_limit,crossref_limit)
    for r in rows:md.venue_fields(r)
    lib.core_links(rows,lib.load(clrd.CAT))
    # Partition the materialized catalog into deterministic shards before GitHub file limits.
    dest=DATA/"catalog_shards";dest.mkdir(exist_ok=True)
    groups={}
    for r in rows:
        bucket=hashlib.sha256(lib.canon(r["title"]).encode()).hexdigest()[:2]
        groups.setdefault(bucket,[]).append(r)
    for bucket,items in groups.items():
        clrd.save(dest/(bucket+".jsonl"),"".join(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n" for r in sorted(items,key=lambda r:lib.canon(r["title"]))))
    for f in dest.glob("*.jsonl"):
        if f.stem not in groups:f.unlink()
    save(DATA/"catalog_index.json",{"format":"jsonl-shards-v2","records":len(rows),"shards":sorted(groups),"legacy_catalog":"v1 snapshot; not current"})
    s=lib.report(rows,len(seeds),checked,errors,[])
    s["version"]="2.0";s["bulk_raw_rows"]=len(pages)
    s["catalog_format"]="catalog_shards/*.jsonl"
    save(lib.STATUS,s)
    with (lib.HERE/"COVERAGE.md").open("a") as f:f.write("\nV2 catalog: `data/catalog_shards/`, indexed by `data/catalog_index.json`. See `data/bulk_status.json` for query-window coverage. Legacy catalog is a V1 snapshot.\n")
    return s
def sync_progress(state):
    save(STATE,state)
def run(args):
    RAW.mkdir(exist_ok=True)
    state=read_json(STATE,{"version":2,"tasks":{},"runs":0})
    today=dt.datetime.now(dt.timezone.utc).date()
    providers=args.providers.split(",");plan(state,today,providers)
    # Fairness: choose least-served topic/provider pair, then recent/newest unfinished window.
    # No paper-count ceiling. Limits are per run, with a persistent task/page cursor.
    counts=Counter()
    for t in state["tasks"].values():counts[(t["topic"],t["provider"])]+=t.get("pages",0)
    done=0;events=[];blocked=set();deadline=time.monotonic()+args.seconds
    attempted=set()
    while done<args.pages and time.monotonic()<deadline:
        choices=[(k,t) for k,t in state["tasks"].items() if t["provider"] in providers and (args.library=="all" or lib.BY_TOPIC[t["topic"]]["library"]==args.library) and t["provider"] not in blocked and (t["provider"]!="openalex" or os.getenv("OPENALEX_API_KEY") or not t.get("cursor")) and t["state"] in ("pending","partial","error") and k not in attempted and (not t.get("retry_after") or t["retry_after"]<=str(today))]
        if not choices:break
        k,t=min(choices,key=lambda pair:(counts[(pair[1]["topic"],pair[1]["provider"])],pair[1]["state"]=="error",pair[1]["mode"]!=("history" if args.history_first else "recent"),-day(pair[1]["end"]).toordinal(),pair[1]["pages"],lib.BY_TOPIC[pair[1]["topic"]]["priority"],pair[0]))
        t["attempts"]+=1;done+=1
        try:
            # Existing page from interrupted state write is replayable by deterministic page name.
            rows,scanned,total,cursor,complete={"arxiv":arxiv_page,"crossref":crossref_page,"openalex":openalex_page}[t["provider"]](t)
            filename=k+"-"+str(t["pages"]).zfill(5)+".jsonl"
            clrd.save(RAW/filename,"".join(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n" for r in rows))
            t["pages"]+=1;t["offset"]+=scanned;t["returned"]+=len(rows);t["reported_total"]=total;t["state"]="complete" if complete else "partial";t["last_error"]=None
            if cursor:t["cursor"]=cursor
            counts[(t["topic"],t["provider"])]+=1
            # Cursor lifetimes and arXiv deep-offset limits: subdivide incomplete windows.
            if not complete and (t["provider"]=="arxiv" and t["offset"]>=10000 or t["provider"] in ("crossref","openalex") and t["pages"]>=5):
                if not split(state,t):t["state"]="capped"
            if t["provider"]=="openalex" and not os.getenv("OPENALEX_API_KEY") and not complete:
                t["state"]="partial";t["needs_free_key"]=True
            events.append({"task":k,"topic":t["topic"],"provider":t["provider"],"returned":len(rows),"scanned":scanned,"state":t["state"],"reported_total":total})
        except Exception as e:
            code=getattr(e,"code",None);t["last_error"]={"type":type(e).__name__,"http_status":code};t["state"]="error"
            t["retry_after"]=str(today+dt.timedelta(days=1))
            attempted.add(k)
            if code in (401,403,429):blocked.add(t["provider"])
            # Expired Crossref cursor: split the interval rather than skipping the remainder.
            if code==400 and t.get("cursor"):split(state,t)
            events.append({"task":k,"topic":t["topic"],"provider":t["provider"],"error":t["last_error"]})
        sync_progress(state)
        time.sleep(3.2 if t["provider"]=="arxiv" else 1.1)
    state["runs"]+=1;sync_progress(state)
    coverage={}
    for t in state["tasks"].values():
        label=t["topic"]+"|"+t["provider"]
        v=coverage.setdefault(label,{"planned":0,"complete":0,"partial":0,"error":0,"pending":0,"split":0,"capped":0,"pages":0,"returned":0})
        v["planned"]+=1;v[t["state"]]+=1;v["pages"]+=t["pages"];v["returned"]+=t["returned"]
    s=materialize(state,args.verify,args.crossref_verify)
    summary={"version":"2.0","run_utc":audit.now(),"requests_attempted":done,"events":events,"query_coverage":coverage,"records":s["records"],"rrl_records":s["rrl_records"],"mechanism_records":s["mechanism_records"],"metadata_verified":s["exact_verified"],"note":"Completion is per provider/query/date-window. Partial, split, capped and failed tasks are not counted as complete. This is not an estimate of total literature recall."}
    save(STATUS,summary)
    print(json.dumps({k:v for k,v in summary.items() if k not in ("events","query_coverage")},indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--library",choices=["all","RRL","Mechanism"],default="all");p.add_argument("--history-first",action="store_true");p.add_argument("--pages",type=int,default=40);p.add_argument("--seconds",type=int,default=600);p.add_argument("--providers",default="arxiv,crossref,openalex");p.add_argument("--verify",type=int,default=0);p.add_argument("--crossref-verify",type=int,default=0);a=p.parse_args()
    if not 0<=a.pages<=200 or not 0<=a.seconds<=1800 or not 0<=a.verify<=2000 or not 0<=a.crossref_verify<=200:p.error("bounded run budget")
    run(a)
