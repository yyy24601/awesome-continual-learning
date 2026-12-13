#!/usr/bin/env python3
"""CLRD starter: standard-library only, bibliographic metadata, no LLM calls."""
import argparse, datetime as dt, hashlib, json, os, re, sqlite3, time, unicodedata
import urllib.parse as u
import urllib.request as req
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT=Path(__file__).resolve().parent
DATA=ROOT/"data"
SEED=DATA/"legacy_seed.jsonl"
UPSTREAM_SEED=DATA/"upstream_seed.jsonl"
CAT=DATA/"catalog.jsonl"
UPSTREAM=["xialeiliu/Awesome-Incremental-Learning","lywang3081/Awesome-Continual-Learning",
"ContinualAI/continual-learning-papers","feifeiobama/Awesome-Continual-Learning",
"LAMDA-CL/CIL_Survey","sun-hailong/Awesome-Incremental-Learning-with-Pre-trained-Models",
"YuyangSunshine/Awesome-Continual-learning-of-Vision-Language-Models",
"xjwangsjtu/Continual-Learning-Papers","ECNU-ICALK/Foundation-LMs-based-Continual-Learning"]
TERMS=["continual learning","class incremental learning","task incremental learning","domain incremental learning","lifelong learning","catastrophic forgetting"]
TAGS={"prototype":r"prototyp|centroid|class mean|nearest class","modular":r"modular|module|routing|expert|expansion",
"replay":r"replay|rehearsal|exemplar","regularization":r"regulariz|distill|consolidation",
"parameter-efficient":r"adapter|lora|low.rank|prompt|parameter.efficient",
"representation":r"representation|feature drift|semantic drift|distribution align",
"foundation-model":r"foundation model|pre.train|vision.language|clip\b|vit\b|large language",
"compression":r"prun|compress|spars|quantiz","transfer":r"transfer|task similarity",
"uncertainty":r"uncertainty|confidence|calibrat","task-il":r"task.incremental|task.il",
"class-il":r"class.incremental|class.il","domain-il":r"domain.incremental|domain.il","survey":r"survey|systematic review"}
def norm(s):
    return "".join(c for c in unicodedata.normalize("NFKC",s).casefold() if c.isalnum())
def load(p):
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []
def save(p,text):
    tmp=p.with_suffix(p.suffix+".tmp")
    tmp.write_text(text,encoding="utf-8")
    tmp.replace(p)
def get(endpoint,params=None):
    q=endpoint+("?" + u.urlencode(params) if params else "")
    r=req.Request(q,headers={"User-Agent":"CLRD/0.1 (github.com/yyy24601/awesome-continual-learning)"})
    with req.urlopen(r,timeout=30) as f: return f.read(12000000).decode("utf-8")
def ids(links):
    out={}
    for link in links:
        a=re.search(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v\d+)?",link,re.I)
        d=re.search(r"doi\.org/(10\.\d{4,9}/[^\s?#]+)",link,re.I)
        if a: out.setdefault("arxiv_id",a.group(1).lower())
        if d: out.setdefault("doi",u.unquote(d.group(1)).rstrip(".,").lower())
    return out
def parse_md(raw,repo):
    rows=[]; section=""; digest=hashlib.sha256(raw.encode()).hexdigest()
    for i,line in enumerate(raw.splitlines(),1):
        if re.match(r"^#{1,6} ",line): section=line.lstrip("# ").strip()
        if not re.match(r"^\s*[-*]\s+",line): continue
        s=re.sub(r"<[^>]+>","",re.sub(r"^\s*[-*]\s+","",line)).strip()
        links=re.findall(r"\[([^\[\]]+)\]\((https?://[^)\s]+)\)",s)
        papers=[v for k,v in links if k.lower() in {"paper","pdf","arxiv","arxiv paper","doi","link"} and "github.com" not in v]
        codes=[v for k,v in links if k.lower() in {"code","github","repo"} and "github.com" in v]
        prefix=re.match(r"^(?:\*\*)?[\[(](?:\d{4}\s+)?(?:CVPR|ICCV|ECCV|ICML|ICLR|NeurIPS|NIPS|AAAI|IJCAI|ACM|IEEE|TPAMI|TNNLS|arxiv|ACL|EMNLP|WACV|AISTATS|CoRL|UAI|JMLR|CVPRW|ICMLW|ICCVW)\b[^)\]]*[)\]](?:\*\*)?",s,re.I)
        # ContinualAI uses [Title](URL) by Authors. *Venue*, YEAR.
        if repo in {"ContinualAI/continual-learning-papers","xjwangsjtu/Continual-Learning-Papers"}:
            m=re.match(r"^\[([^\]]+)\]\((https?://[^)]+)\)\s+by\s+(.+?)\.\s+(.*)",s)
            if not m and repo=="xjwangsjtu/Continual-Learning-Papers":
                simple=re.match(r"^\[([^\]]+)\]\((https?://[^)]+)\)\s+by\s*(.*)",s)
                if simple:
                    title,link,tail=simple.groups()
                    years=re.findall(r"\b(19\d\d|20[0-2]\d)\b",tail)
                    rows.append(dict(title=title,year=int(years[-1]) if years else None,paper_urls=[link],
                      **ids([link]),status="unverified",sources=[dict(repo=repo,path="README.md",line=i,sha256=digest,section=section)]))
                    continue
            if m:
                title,link,authors,tail=m.groups()
                links=re.findall(r"https?://\S+",link)
                years=re.findall(r"\b(19\d\d|20[0-2]\d)\b",tail)
                venue=re.search(r"\*([^*]+)\*",tail)
                rows.append(dict(title=title,year=int(years[-1]) if years else None,
                  venue=venue.group(1) if venue else None,authors_text=authors,paper_urls=links,
                  **ids(links),status="unverified",sources=[dict(repo=repo,path="README.md",line=i,sha256=digest,section=section)]))
                continue
        if not papers and not prefix: continue
        title=re.split(r"\[+\s*(?:paper|pdf|arxiv|arxiv paper|doi|link|code)\s*\]",s,maxsplit=1,flags=re.I)[0]
        if prefix: title=title[prefix.end():]
        year_match=re.search(r"\b(20[0-2]\d|19\d\d)\b", (prefix.group(0) if prefix else "")+" "+section+" "+(re.search(r"\(\*\*[^*]+\*\*\)",title) or [""])[0])
        title=re.sub(r"\s*\(\*\*[^*]+\*\*\)\s*$","",title)
        title=re.sub(r"\s*\(\s*(?:arxiv|CVPR|ICCV|ECCV|ICML|ICLR|NeurIPS|AAAI|IJCAI)\s*\d{0,4}\s*\)\s*$","",title,flags=re.I).strip(" *[].\t")
        if len(title)<12 or len(title)>300 or "http" in title or len(title.split())<3: continue
        rows.append(dict(title=title,year=int(year_match.group()) if year_match else None,paper_urls=papers,code_urls=codes,
          **ids(papers),status="unverified",sources=[dict(repo=repo,path="README.md",line=i,sha256=digest,section=section)]))
    return rows
def year_ok(a,b):
    return not a or not b or abs(int(a)-int(b))<=1
def compatible(a,b):
    return not any(a.get(k) and b.get(k) and a[k]!=b[k] for k in ("doi","arxiv_id"))
def add(rows,batch):
    for x in batch:
        if not x.get("title") or not norm(x["title"]): continue
        strong=[r for r in rows if any(x.get(k) and r.get(k)==x[k] for k in ("doi","arxiv_id","openalex_id"))]
        same=strong or [r for r in rows if norm(r["title"])==norm(x["title"]) and year_ok(r.get("year"),x.get("year"))]
        found=[r for r in same if compatible(r,x)]
        if len(found)!=1:
            if same: x["identity_review"]=True
            # Repeated conflicting source records must not grow without bound.
            if not any(r==x or (norm(r["title"])==norm(x["title"]) and r.get("doi")==x.get("doi") and r.get("arxiv_id")==x.get("arxiv_id") and r.get("sources")==x.get("sources")) for r in same): rows.append(dict(x))
            continue
        r=found[0]
        for k,v in x.items():
            if k in ("sources","paper_urls","code_urls"):
                vals=r.setdefault(k,[])
                for z in v:
                    if z not in vals: vals.append(z)
            elif k=="status":
                if v=="metadata_verified": r[k]=v
            elif not r.get(k) and v is not None: r[k]=v
        if len(same)>1: r["identity_review"]=True
    return rows
def openalex(term,start,end,key,pages):
    cursor="*"; out=[]
    for _ in range(pages):
        p=json.loads(get("https://api.openalex.org/works",{"search":term,"filter":f"from_publication_date:{start},to_publication_date:{end}",
          "per_page":100,"cursor":cursor,"api_key":key,"select":"id,doi,display_name,publication_year,publication_date,authorships,primary_location,type,is_retracted"}))
        batch=p.get("results",[])
        for w in batch:
            loc=w.get("primary_location") or {}; src=loc.get("source") or {}
            links=[v for v in (w.get("doi"),loc.get("landing_page_url")) if v]
            out.append(dict(title=w["display_name"],year=w.get("publication_year"),publication_date=w.get("publication_date"),
              venue=src.get("display_name"),authors=[a["author"]["display_name"] for a in w.get("authorships",[]) if a.get("author",{}).get("display_name")],
              openalex_id=w["id"],paper_urls=links,**ids(links),publication_type=w.get("type"),is_retracted=w.get("is_retracted"),
              status="metadata_verified",sources=[{"provider":"OpenAlex","id":w["id"]}]))
        cursor=p.get("meta",{}).get("next_cursor")
        if not cursor or not batch: return out,True
    return out,False
def arxiv(start,end,pages):
    ns={"a":"http://www.w3.org/2005/Atom"}; out=[]
    q="("+" OR ".join('all:"'+s+'"' for s in TERMS)+") AND submittedDate:["+start.replace("-","")+"0000 TO "+end.replace("-","")+"2359]"
    for i in range(pages):
        root=ET.fromstring(get("https://export.arxiv.org/api/query",{"search_query":q,"start":i*100,"max_results":100,"sortBy":"submittedDate","sortOrder":"ascending"}))
        batch=root.findall("a:entry",ns)
        for w in batch:
            link=w.findtext("a:id","",ns); date=w.findtext("a:published","",ns); title=" ".join(w.findtext("a:title","",ns).split())
            if not ids([link]).get("arxiv_id"): continue
            out.append(dict(title=title,year=int(date[:4]),publication_date=date[:10],venue="arXiv",
              authors=[a.findtext("a:name","",ns) for a in w.findall("a:author",ns)],paper_urls=[link],**ids([link]),
              publication_type="preprint",status="metadata_verified",sources=[{"provider":"arXiv","id":link}]))
        if len(batch)<100: return out,True
        time.sleep(3.1)
    return out,False
def crossref(row):
    p=json.loads(get("https://api.crossref.org/works",{"query.bibliographic":row["title"],"rows":3}))
    hits=[]
    for w in p.get("message",{}).get("items",[]):
        t=(w.get("title") or [""])[0]; parts=(w.get("published") or {}).get("date-parts",[]); y=parts[0][0] if parts and parts[0] else None
        if norm(t)==norm(row["title"]) and year_ok(y,row.get("year")) and w.get("DOI"): hits.append((w,y))
    if len(hits)!=1: return False
    w,y=hits[0]; doi=w["DOI"].lower()
    if row.get("doi") and row["doi"]!=doi: return False
    row.update(doi=doi,authors=[" ".join(filter(None,[a.get("given"),a.get("family")])) for a in w.get("author",[])],
      verified_venue=(w.get("container-title") or [None])[0],verified_year=y,publication_type=w.get("type"),status="metadata_verified")
    link="https://doi.org/"+doi
    if link not in row.setdefault("paper_urls",[]): row["paper_urls"].append(link)
    row.setdefault("sources",[]).append({"provider":"Crossref","id":doi})
    return True
def derive(rows):
    for r in rows:
        r["tags"]=[k for k,v in TAGS.items() if re.search(v,r["title"],re.I)]
        r.setdefault("analysis_status","not_reviewed")
        for k in ("research_problem","fundamental_assumptions","core_innovation","mechanism","limitations","datasets","metrics","backbone","learning_setting"): r.setdefault(k,None)
    return sorted(rows,key=lambda r:(-(r.get("year") or 0),norm(r["title"]),r.get("doi") or "",r.get("arxiv_id") or ""))
def refresh(args):
    rows=add([],load(CAT) or (load(SEED)+load(UPSTREAM_SEED)))
    now=dt.datetime.now(dt.timezone.utc).date(); end=args.end or now.isoformat(); start=args.start or (now-dt.timedelta(days=35)).isoformat()
    report={"window":[start,end],"sources":{}}
    def ingest(label,fn):
        try:
            batch,complete=fn(); add(rows,batch); report["sources"][label]={"parsed":len(batch),"complete":complete}
        except Exception as e: report["sources"][label]={"complete":False,"error_type":type(e).__name__}
    if not args.offline:
        for repo in UPSTREAM: ingest(repo,lambda repo=repo:(parse_md(get("https://raw.githubusercontent.com/"+repo+"/HEAD/README.md"),repo),True))
        key=os.environ.get("OPENALEX_API_KEY")
        if key:
            for term in TERMS: ingest("OpenAlex:"+term,lambda term=term:openalex(term,start,end,key,args.pages))
        else: report["sources"]["OpenAlex"]={"complete":False,"skipped":"no API key"}
        ingest("arXiv",lambda:arxiv(start,end,args.pages))
        checked=matched=0
        for r in rows:
            if checked>=args.crossref: break
            if r.get("doi") or r.get("crossref_checked"): continue
            try:
                ok=crossref(r); r["crossref_checked"]=True; checked+=1; matched+=int(ok); time.sleep(.25)
            except Exception as e:
                report["sources"]["Crossref"]={"complete":False,"error_type":type(e).__name__}; break
        report["sources"].setdefault("Crossref",{"complete":False,"checked":checked,"matched":matched,"note":"bounded enrichment"})
    rows=derive(add([],rows))
    report.update(records=len(rows),metadata_verified=sum(r.get("status")=="metadata_verified" for r in rows),identity_review=sum(bool(r.get("identity_review")) for r in rows))
    save(CAT,"".join(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n" for r in rows))
    save(DATA/"status.json",json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report,ensure_ascii=False,indent=2))
def search(args):
    db=sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE papers USING fts5(title,tags,venue,body UNINDEXED)")
    rows=load(CAT) or derive(add([],load(SEED)+load(UPSTREAM_SEED)))
    db.executemany("INSERT INTO papers VALUES (?,?,?,?)",[(r["title"]," ".join(r.get("tags",[])),r.get("venue") or "",json.dumps(r,ensure_ascii=False)) for r in rows])
    words=re.findall(r"\w+",args.query)
    if not words: raise SystemExit("Enter searchable words")
    q=" OR ".join('"'+w+'"' for w in words)
    found=db.execute("SELECT body FROM papers WHERE papers MATCH ? ORDER BY bm25(papers) LIMIT ?",(q,args.limit))
    print(json.dumps([json.loads(x[0]) for x in found],ensure_ascii=False,indent=2))
def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd",required=True)
    r=sub.add_parser("refresh"); r.add_argument("--offline",action="store_true"); r.add_argument("--start"); r.add_argument("--end"); r.add_argument("--pages",type=int,default=3); r.add_argument("--crossref",type=int,default=50)
    s=sub.add_parser("search"); s.add_argument("query"); s.add_argument("--limit",type=int,default=30)
    a=p.parse_args()
    if a.cmd=="refresh":
        if not 1<=a.pages<=10 or not 0<=a.crossref<=150: p.error("bounded limits required")
        refresh(a)
    else: search(a)
if __name__=="__main__": main()
