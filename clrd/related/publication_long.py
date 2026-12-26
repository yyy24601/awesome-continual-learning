"""Bounded resumable formal publication recovery for existing public titles only."""
import argparse, datetime as dt, json, time, re
from collections import Counter, defaultdict
from urllib.error import HTTPError
from urllib.parse import urlparse
import publication_overlay as pub
import library as lib
import clrd, audit, metadata as md
STATE=lib.DATA/"publication_long_state.json"
DBLP="https://dblp.org/search/publ/api"
CR="https://api.crossref.org/works"

def save(path,obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    tmp.replace(path)

def eligible(r):
    v=md.normalize_venue(r.get("verified_venue") or r.get("venue_normalized"))
    return (not v or v=="arXiv") and not r.get("identity_review") and not r.get("core_identity_review") and not r.get("venue_review") and isinstance(r.get("year"),int)

def candidate(title,venue,year,url,doi,method,rows):
    if not isinstance(title,str) or not isinstance(venue,str) or not venue or not isinstance(url,str):return None
    if urlparse(url).scheme!="https":return None
    if re.search(r"arxiv|coRR|preprint|workshop|poster|companion|demo|doctoral|symposium on.*workshop",venue,re.I):return None
    v=md.normalize_venue(venue)
    if not v or v=="arXiv":return None
    try:year=int(year)
    except (ValueError,TypeError):return None
    e=dict(title=title,venue=v,year=year,url=url,method=method)
    if isinstance(doi,str) and doi:e["doi"]=doi.lower()
    if any(pub.canon(r["title"])==pub.canon(title) and pub.compatible(r,e) for r in rows):return e
    return None

def dblp(title,rows):
    params={"q":title,"format":"json","h":15}
    try:
        payload=json.loads(clrd.get(DBLP,params))
    except (json.JSONDecodeError, TimeoutError):
        payload=json.loads(clrd.get("https://dblp.uni-trier.de/search/publ/api",params))
    hits=payload["result"]["hits"].get("hit",[])
    if isinstance(hits,dict):hits=[hits]
    found=[]
    for h in hits:
        w=h["info"]
        if w.get("type") not in ("Conference and Workshop Papers","Journal Articles"):continue
        key=w.get("key","")
        if not key.startswith(("conf/","journals/")) or key.startswith("journals/corr/"):continue
        if re.search(r"workshop|companion|poster|demo",key,re.I):continue
        # DBLP main-track aliases are not inferred from vague volume strings.
        venue=w.get("venue")
        if isinstance(venue,str) and re.search(r"\b(?:CVPR|ICCV|ECCV|ICML|ICLR|NeurIPS)W\b",venue,re.I):continue
        e=candidate(w.get("title"),venue,w.get("year"),w.get("url"),w.get("doi"),"bibliographic_index_dblp_exact_title_year",rows)
        if e:found.append(e)
    return found

def crossref(title,rows):
    payload=json.loads(clrd.get(CR,{"query.bibliographic":title,"rows":8,"select":"title,container-title,published,DOI,URL,type"}))
    found=[]
    for w in payload["message"]["items"]:
        if w.get("type") not in ("journal-article","proceedings-article"):continue
        title=(w.get("title") or [None])[0]; venue=(w.get("container-title") or [None])[0]
        year=((w.get("published") or {}).get("date-parts") or [[None]])[0][0]
        e=candidate(title,venue,year,w.get("URL"),w.get("DOI"),"bibliographic_index_crossref_exact_title_year",rows)
        if e:found.append(e)
    return found

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--minutes",type=float,default=50)
    p.add_argument("--limit",type=int,default=1200)
    a=p.parse_args()
    deadline=time.monotonic()+a.minutes*60
    data=pub.load_evidence()
    state=json.loads(STATE.read_text()) if STATE.exists() else {"attempts":{},"batches":[]}
    rows=pub.all_rows()
    for r in rows:md.venue_fields(r)
    pub.apply(rows,data)
    groups=defaultdict(list)
    for r in rows:
        if eligible(r):groups[pub.canon(r["title"])].append(r)
    priority={"prototype-learning","few-shot-learning","metric-learning","meta-learning","representation-similarity","transferability-estimation","parameter-efficient-adaptation","expert-routing"}
    def order(item):
        k,rs=item
        hint=any(((r.get("verified_metadata") or {}).get("arXiv") or {}).get("journal_ref") for r in rs)
        focus=any(priority.intersection(r.get("topics",[])) for r in rs)
        # Exhaust fresh titles before retrying previous unmatched requests.
        return (k in state["attempts"],not hint,not focus,-max(r["year"] for r in rs),k)
    counts=Counter(); errors=Counter(); disabled=set(); providers=[("Crossref",crossref),("DBLP",dblp)]
    cooldown=state.setdefault("provider_cooldown_until",{})
    now=dt.datetime.now(dt.timezone.utc)
    for name,_ in providers:
        if cooldown.get(name,"")>now.isoformat():disabled.add(name)
    def checkpoint():
        save(pub.OUT,data);save(STATE,state)
    for k,rs in sorted(groups.items(),key=order):
        if time.monotonic()+35>=deadline or counts["titles_attempted"]>=a.limit or len(disabled)==len(providers):break
        prev=state["attempts"].get(k,{})
        if prev.get("state") in ("matched","ambiguous","no_match"):continue
        if prev.get("utc"):
            try:
                age=dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(prev["utc"])
                if age<dt.timedelta(days=7):continue
            except (TypeError,ValueError):pass
        counts["titles_attempted"]+=1
        title=rs[0]["title"]; found=[]; completed=0
        for name,query in providers:
            if name in disabled or time.monotonic()+35>=deadline:continue
            try:
                time.sleep(2)
                counts[name+"_requests"]+=1
                found=query(title,rs);completed+=1;errors[name]=0
                if found:break
            except Exception as ex:
                code=getattr(ex,"code",None)
                errors[name]+=1;counts[name+"_errors"]+=1
                if code==429:
                    # Honor Retry-After where numeric, otherwise conservatively wait 60s.
                    delay=60
                    try:delay=max(delay,int(ex.headers.get("Retry-After","60")))
                    except (ValueError,AttributeError):pass
                    if time.monotonic()+delay+35<deadline:time.sleep(delay)
                    else:disabled.add(name)
                if code in (401,403) or errors[name]>=3:
                    disabled.add(name)
                    cooldown[name]=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=6)).isoformat()
        variants={(e["venue"],e["year"]) for e in found}
        if len(variants)==1:
            # Do not pick among different DOIs with the same title.
            dois={e.get("doi") for e in found if e.get("doi")}
            if len(dois)<=1:
                pub.add(data,found[0]);status="matched"
            else:status="ambiguous"
        elif variants:status="ambiguous"
        elif completed==len(providers):status="no_match"
        else:status="retry"
        counts[status]+=1
        state["attempts"][k]={"state":status,"utc":audit.now(),"providers_completed":completed}
        if counts["titles_attempted"]%25==0:checkpoint()
    batch={"utc":audit.now(),"counts":dict(counts),"disabled_providers":sorted(disabled),"eligible_title_groups":len(groups)}
    state["batches"].append(batch)
    checkpoint()
    report=json.loads(pub.REPORT.read_text()) if pub.REPORT.exists() else {}
    # Apply to pristine rows to keep official versus index counts separate.
    fresh=pub.all_rows()
    for r in fresh:md.venue_fields(r)
    report.update(utc=audit.now(),evidence_titles=len(data["evidence"]),application=pub.apply(fresh,data),
        long_recovery=batch,note="Official proceedings evidence and exact-title/year DBLP or Crossref index evidence are distinct. Conflicts retained; no-match is not evidence of non-publication.")
    save(pub.REPORT,report)
    print(json.dumps(batch,indent=2))

if __name__=="__main__":main()
