"""Shared cross-domain discovery, exact metadata audit and unified local search.
The core CLRD catalog is read-only here. Topic membership is a retrieval hint,
not a validated relevance or novelty judgment. No LLM calls or paid services.
"""
import argparse, datetime as dt, hashlib, json, re, sys, time, xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import clrd, audit, metadata as md, index_sources as ix
DATA=HERE/"data"
CAT=DATA/"catalog.jsonl"
STATUS=DATA/"status.json"
TOPICS=json.loads((HERE/"topics.json").read_text())
BY_TOPIC={x["id"]:x for x in TOPICS}
SEEDS=["rrl_seed.jsonl","mechanism_seed.jsonl","anchor_seed.jsonl"]
def load(path):
    return clrd.load(path)
def catalog_rows():
    index=DATA/"catalog_index.json"
    if index.exists():
        manifest=json.loads(index.read_text())
        rows=[r for s in manifest["shards"] for r in load(DATA/"catalog_shards"/(s+".jsonl"))]
        if len(rows)!=manifest["records"]:raise ValueError("incomplete sharded catalog")
        return rows
    return load(CAT)
def save_json(path,obj):
    clrd.save(path,json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
def canon(s):
    return audit.canon(s)
def ident(r):
    return tuple((k,r[k].lower()) for k in ("arxiv_id","doi") if r.get(k))
def merge(rows):
    out=[]; titles=defaultdict(list); ids=defaultdict(list)
    for raw in rows:
        r=dict(raw)
        r["topics"]=sorted(set(r.get("topics",[])) & BY_TOPIC.keys())
        r.setdefault("sources",[])
        r.setdefault("paper_urls",[])
        r.setdefault("status","candidate")
        for k,v in ident(r): r[k]=v
        key=canon(r["title"])
        if not key: continue
        compatible=[p for p in titles[key] if all(not (p.get(k) and r.get(k) and p[k]!=r[k]) for k in ("arxiv_id","doi"))]
        exact=[p for p in compatible if ident(p)==ident(r)]
        p=exact[0] if len(exact)==1 else compatible[0] if len(compatible)==1 else None
        if p is None:
            p=r
            p.setdefault("record_id",hashlib.sha256((key+"|"+str(ident(r))).encode()).hexdigest()[:24])
            titles[key].append(p);out.append(p)
        else:
            for k in ("topics","paper_urls","sources"):
                p[k]=p.get(k,[])+[v for v in r.get(k,[]) if v not in p.get(k,[])]
            for k,v in r.items():
                if k not in p or p[k] is None: p[k]=v
            if r.get("status")=="metadata_verified": p["status"]="metadata_verified"
            for k in ("audit","verified_metadata"):
                p[k]={**r.get(k,{}),**p.get(k,{})}
            if r.get("identity_review"):p["identity_review"]=True
        for x in ident(p):
            if p not in ids[x]: ids[x].append(p)
    for group in ids.values():
        if len({canon(x["title"]) for x in group})>1:
            for x in group:x["identity_review"]=True
    for group in titles.values():
        if len(group)>1:
            for x in group:x["identity_review"]=True
    for r in out:
        r["topics"]=sorted(set(r["topics"]))
        r["libraries"]=sorted({BY_TOPIC[x]["library"] for x in r["topics"]})
        r["topic_evidence"]="curated-source or title-query; relevance not reviewed"
    return out
def core_links(rows,core):
    index=defaultdict(list)
    for p in core:
        for k in ident(p):index[k].append(p)
    for r in rows:
        found={}
        conflict=False
        for k in ident(r):
            for p in index[k]:
                if canon(p["title"])==canon(r["title"]) and all(not(p.get(j) and r.get(j) and p[j].lower()!=r[j].lower()) for j in ("arxiv_id","doi")):
                    found[canon(p["title"])]=dict(title=p["title"],arxiv_id=p.get("arxiv_id"),doi=p.get("doi"))
                else:conflict=True
        r["core_links"]=list(found.values())
        r["core_identity_review"]=conflict
def discover(topic,start,end,pages=1):
    terms=topic["queries"]
    # Title-only search reduces broad false positives; the historical sweep
    # and curated lists compensate partly for title vocabulary limitations.
    query="("+" OR ".join('ti:"'+s+'"' for s in terms)+")"
    query+=" AND submittedDate:["+start.strftime("%Y%m%d")+"0000 TO "+end.strftime("%Y%m%d")+"2359]"
    raw=clrd.get("https://export.arxiv.org/api/query",{"search_query":query,"start":0,"max_results":min(100,pages*40),"sortBy":"submittedDate","sortOrder":"descending"})
    root=ET.fromstring(raw);ns=audit.NS
    rows=[]
    for e in root.findall("a:entry",ns):
        url=e.findtext("a:id","",ns);a=clrd.ids([url]).get("arxiv_id")
        title=" ".join(e.findtext("a:title","",ns).split())
        if not a or not title:continue
        r={"title":title,"arxiv_id":a,"topics":[topic["id"]],"sources":[{"provider":"arXiv-title-search","id":a,"topic":topic["id"]}],"paper_urls":["https://arxiv.org/abs/"+a]}
        rec={"id":a,"title":title,"url":"https://arxiv.org/abs/"+a,"authors":[x.findtext("a:name","",ns) for x in e.findall("a:author",ns)],"year":int(e.findtext("a:published","",ns)[:4]),"publication_date":e.findtext("a:published","",ns)[:10],"journal_ref":e.findtext("x:journal_ref",None,ns),"doi":e.findtext("x:doi",None,ns)}
        audit.apply_arxiv(r,rec);rows.append(r)
    total=root.findtext("{http://a9.com/-/spec/opensearch/1.1/}totalResults")
    return rows,{"returned":len(rows),"reported_total":int(total) if total and total.isdigit() else None,"complete":bool(total and total.isdigit() and int(total)<=len(rows))}
def verify(rows,arxiv_limit,crossref_limit):
    errors={};checked=Counter()
    pending=[r for r in rows if r.get("arxiv_id") and audit.due(r,"arXiv")]
    pending.sort(key=lambda r:(not any(x.get("provider")=="curated-anchor" for x in r["sources"]),bool(r.get("audit",{}).get("arXiv")),r["title"]))
    ids=list(dict.fromkeys(r["arxiv_id"] for r in pending))[:arxiv_limit]
    for i in range(0,len(ids),50):
        chunk=ids[i:i+50]
        try:
            result=audit.arxiv_lookup(chunk)
            if not result:raise ValueError("empty response")
            for r in pending:
                if r["arxiv_id"] in chunk:audit.apply_arxiv(r,result.get(r["arxiv_id"]));checked["arXiv"]+=1
            time.sleep(3.2)
        except Exception as e:errors["arXiv"]={"type":type(e).__name__,"http_status":getattr(e,"code",None)};break
    pending=[r for r in rows if audit.due(r,"Crossref")]
    pending.sort(key=lambda r:(not any(x.get("provider")=="curated-anchor" for x in r["sources"]),bool(r.get("audit",{}).get("Crossref")),not bool(r.get("doi")),r["title"]))
    for r in pending[:crossref_limit]:
        try:audit.apply_crossref(r,audit.crossref_lookup(r));checked["Crossref"]+=1;time.sleep(.35)
        except Exception as e:
            if getattr(e,"code",None)==404 and r.get("doi"):audit.stamp(r,"Crossref","not_found");checked["Crossref"]+=1;continue
            errors["Crossref"]={"type":type(e).__name__,"http_status":getattr(e,"code",None)};break
    return dict(checked),errors
def report(rows,raw_count,checked,errors,discovery):
    topics={t["id"]:{"library":t["library"],"priority":t["priority"],"records":0,"exact_verified":0} for t in TOPICS}
    for r in rows:
        for t in r["topics"]:
            topics[t]["records"]+=1
            topics[t]["exact_verified"]+=int(r.get("status")=="metadata_verified")
    s={"version":"1.0","updated_utc":audit.now(),"raw_seed_records":raw_count,"records":len(rows),"rrl_records":sum("RRL" in r["libraries"] for r in rows),"mechanism_records":sum("Mechanism" in r["libraries"] for r in rows),"overlap":sum(len(r["libraries"])>1 for r in rows),"exact_verified":sum(r.get("status")=="metadata_verified" for r in rows),"identity_review":sum(bool(r.get("identity_review")) for r in rows),"core_linked":sum(bool(r.get("core_links")) for r in rows),"core_identity_review":sum(bool(r.get("core_identity_review")) for r in rows),"checked_this_run":checked,"errors":errors,"discovery":discovery,"topics":topics,"warning":"Candidate topic tags and exact metadata are not full-text or novelty verification. Counts overlap across topics and libraries."}
    save_json(STATUS,s)
    lines=["# RRL & Mechanism Library — coverage","","Generated UTC: "+s["updated_utc"],"","| Metric | Count |","|---|---:|"]
    for k in ("raw_seed_records","records","rrl_records","mechanism_records","overlap","exact_verified","identity_review","core_linked","core_identity_review"):lines.append("| "+k+" | "+str(s[k])+" |")
    lines+=["","| Topic | Library | Priority | Candidates | Exact metadata |","|---|---|---:|---:|---:|"]
    for k,v in topics.items():lines.append(f"| {k} | {v['library']} | {v['priority']} | {v['records']} | {v['exact_verified']} |")
    lines+=["","Topic membership is provisional. See status.json for live errors and query coverage. Unresolved identities are retained.",""]
    clrd.save(HERE/"COVERAGE.md","\n".join(lines))
    return s
def refresh(args):
    if (DATA/"catalog_index.json").exists():raise SystemExit("Use bulk.py for V2 maintenance")
    seeds=[r for p in SEEDS for r in load(DATA/p)]
    rows=merge(load(CAT)+seeds)
    state_path=DATA/"discovery_state.json"
    state=json.loads(state_path.read_text()) if state_path.exists() else {"cursor":0,"windows":{}}
    log=[]
    if args.discover:
        # One high-priority and one other topic per day, round-robin.
        groups=[[t for t in TOPICS if t["priority"]==0],[t for t in TOPICS if t["priority"]!=0]]
        today=dt.datetime.now(dt.timezone.utc).date();cursor=state["cursor"]
        for group in groups:
            t=group[cursor%len(group)]
            # Recent window always searched; a rotating older quarter is also attempted.
            windows=[("recent",today-dt.timedelta(days=60),today)]
            q=state["windows"].get(t["id"],{}).get("next_quarter",0)
            year=today.year-q//4;quarter=4-q%4
            if year>=1990:
                month=(quarter-1)*3+1;start=dt.date(year,month,1)
                end=(dt.date(year+1,1,1) if month==10 else dt.date(year,month+3,1))-dt.timedelta(days=1)
                if start<=today:windows.append(("historical",start,min(today,end)))
            advanced=False
            for kind,start,end in windows:
                try:
                    added,meta=discover(t,start,end);rows=merge(rows+added)
                    log.append(dict(topic=t["id"],kind=kind,start=str(start),end=str(end),**meta))
                    if kind=="historical":advanced=True  # attempted, not a claim of completeness
                    try:
                        cr,complete=ix.crossref_search(t["queries"][0],str(start),str(end),1)
                        for item in cr: item["topics"]=[t["id"]]
                        rows=merge(rows+cr)
                        log.append(dict(topic=t["id"],kind=kind,provider="Crossref",start=str(start),end=str(end),returned=len(cr),complete=complete))
                    except Exception as e:log.append(dict(topic=t["id"],kind=kind,provider="Crossref",error=type(e).__name__,http_status=getattr(e,"code",None),complete=False))
                except Exception as e:log.append({"topic":t["id"],"kind":kind,"start":str(start),"end":str(end),"error":type(e).__name__,"http_status":getattr(e,"code",None),"complete":False})
                time.sleep(3.2)
            if advanced or len(windows)==1:
                state["windows"][t["id"]]={"next_quarter":q+1 if year>=1990 else 0}
        state["cursor"]+=1
        save_json(state_path,state)
        history=load(DATA/"discovery_history.jsonl")
        history.append({"utc":audit.now(),"queries":log})
        clrd.save(DATA/"discovery_history.jsonl","".join(json.dumps(x,ensure_ascii=False)+"\n" for x in history))
    checked,errors=verify(rows,args.arxiv_limit,args.crossref_limit)
    for r in rows:md.venue_fields(r)
    core_links(rows,load(clrd.CAT))
    clrd.save(CAT,"".join(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n" for r in sorted(rows,key=lambda r:canon(r["title"]))))
    s=report(rows,len(seeds),checked,errors,log)
    print(json.dumps({k:v for k,v in s.items() if k!="topics"},indent=2))
def search(args):
    words=re.findall(r"\w+",args.query.casefold())
    rows=catalog_rows();core=load(clrd.CAT)
    results=[]
    for library,items in (("CLRD",core),("Related",rows)):
        for r in items:
            tags=r.get("topics",[]) or r.get("tags",[])
            if args.topic and args.topic not in tags:continue
            if args.library!="all" and args.library not in ([library] if library=="CLRD" else r.get("libraries",[])):continue
            if args.verified and r.get("status")!="metadata_verified":continue
            title=r.get("title","").casefold();hay=title+" "+" ".join(tags).replace("-"," ").casefold()
            if not all(w in hay for w in words):continue
            score=sum(3*(w in title)+(w in hay) for w in words)
            results.append((score,library,r))
    results.sort(key=lambda x:(-x[0],x[2].get("status")!="metadata_verified",x[2].get("title","")))
    seen=set();n=0
    for _,library,r in results:
        key=(canon(r["title"]),r.get("arxiv_id"),r.get("doi"))
        if key in seen:continue
        seen.add(key)
        print(json.dumps({"title":r["title"],"library":library,"topics":r.get("topics",[]),"status":r.get("status"),"identity_review":r.get("identity_review",False),"paper_urls":r.get("paper_urls",[]),"core_links":r.get("core_links",[])},ensure_ascii=False))
        n+=1
        if n>=args.limit:break
def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="cmd",required=True)
    r=sub.add_parser("refresh");r.add_argument("--discover",action="store_true");r.add_argument("--arxiv-limit",type=int,default=150);r.add_argument("--crossref-limit",type=int,default=25)
    s=sub.add_parser("search");s.add_argument("query");s.add_argument("--topic",choices=sorted(BY_TOPIC));s.add_argument("--library",choices=["all","CLRD","RRL","Mechanism"],default="all");s.add_argument("--verified",action="store_true");s.add_argument("--limit",type=int,default=30)
    a=p.parse_args()
    if a.cmd=="refresh":
        if not 0<=a.arxiv_limit<=2000 or not 0<=a.crossref_limit<=200:p.error("bounded limits")
        refresh(a)
    else:search(a)
if __name__=="__main__":main()
