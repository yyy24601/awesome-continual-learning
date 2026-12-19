"""Recover scholarly identifiers even when upstream Markdown title layout is unknown."""
import json,re,time,hashlib,urllib.parse,datetime as dt,argparse
from pathlib import Path
import library as lib
import clrd,audit,index_sources as ix
DATA=lib.DATA
OUT=DATA/"source_recovery.jsonl"
STATE=DATA/"source_recovery_state.json"
def run(limit=600,rrl_only=False):
    specs=[r for name in ("rrl_sources.json","mechanism_sources.json","extra_sources.json") for r in json.loads((DATA/name).read_text())]
    state=json.loads(STATE.read_text()) if STATE.exists() else {"sources":{},"ids":{}}
    known={(r.get("arxiv_id"),t) for r in lib.catalog_rows() if r.get("audit",{}).get("arXiv",{}).get("state")=="matched" and not r.get("identity_review") for t in r.get("topics",[])}
    rows=lib.load(OUT)
    today=dt.datetime.now(dt.timezone.utc).date()
    state.pop("last_error",None)
    # Persist exact source snapshots collected separately; no dependency on live Markdown layout.
    for file in sorted(DATA.glob("rrl_extra_queue_*.jsonl")):
        for item in lib.load(file):
            ar=item["arxiv_id"];topic=item["topic"];k=ar+"|"+topic
            entry=state["ids"].setdefault(k,{"arxiv_id":ar,"topic":topic,"sources":[],"state":"pending"})
            if item["source"] not in entry["sources"]:entry["sources"].append(item["source"])
    for spec in specs:
        repo=spec["repo"];topic=spec["topic"]
        if rrl_only and lib.BY_TOPIC[topic]["library"]!="RRL":continue
        try:
            raw=clrd.get("https://raw.githubusercontent.com/"+repo+"/HEAD/README.md")
            blob=hashlib.sha1(("blob "+str(len(raw.encode()))+"\0").encode()+raw.encode()).hexdigest()
            if state["sources"].get(repo,{}).get("blob")==blob:continue
            found=0;section=""
            for i,line in enumerate(raw.splitlines(),1):
                if re.match(r"^#{1,6} ",line):section=line.lstrip("# ").strip()
                # Extract all explicit arXiv links; never guess a title from a neighbouring line.
                for ar in set(re.findall(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})",line,re.I)):
                    ar=ar.lower();k=ar+"|"+topic;found+=1
                    entry=state["ids"].setdefault(k,{"arxiv_id":ar,"topic":topic,"sources":[],"state":"pending"})
                    s={"repo":repo,"path":"README.md","blob":blob,"line":i,"section":section}
                    if s not in entry["sources"]:entry["sources"].append(s)
            state["sources"][repo]={"blob":blob,"arxiv_link_occurrences":found}
        except Exception as e:state["sources"][repo]={"error":type(e).__name__}
    pending=[v for v in state["ids"].values() if v["state"]!="resolved" and (v["arxiv_id"],v["topic"]) not in known and (not rrl_only or lib.BY_TOPIC[v["topic"]]["library"]=="RRL") and v.get("retry_after","")<=str(today)]
    pending.sort(key=lambda v:(v.get("attempts",0),v["topic"],v["arxiv_id"]))
    ids=list(dict.fromkeys(v["arxiv_id"] for v in pending))[:limit]
    for i in range(0,len(ids),50):
        chunk=ids[i:i+50]
        try:
            result=audit.arxiv_lookup(chunk)
            if not result:raise ValueError("empty response")
            for v in pending:
                a=v["arxiv_id"]
                if a not in chunk:continue
                v["attempts"]=v.get("attempts",0)+1
                if a not in result:
                    v["state"]="not_found";v["retry_after"]=str(today+dt.timedelta(days=30));continue
                rec=result[a]
                r={"title":rec["title"],"arxiv_id":a,"topics":[v["topic"]],"sources":v["sources"].copy(),"paper_urls":[rec["url"]]}
                audit.apply_arxiv(r,rec);rows.append(r);v["state"]="resolved"
            time.sleep(3.2)
        except Exception as e:state["last_error"]={"type":type(e).__name__,"http_status":getattr(e,"code",None)};break
    clrd.save(OUT,"".join(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n" for r in lib.merge(rows)))
    lib.save_json(STATE,state)
    print(json.dumps({"sources":len(state["sources"]),"identified_topic_ids":len(state["ids"]),"resolved_topic_ids":sum(v["state"]=="resolved" for v in state["ids"].values()),"recovered_records":len(lib.merge(rows)),"error":state.get("last_error")},indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--limit",type=int,default=600);p.add_argument("--rrl-only",action="store_true");a=p.parse_args()
    if not 0<=a.limit<=2000:p.error("bounded ID recovery limit")
    run(a.limit,a.rrl_only)
