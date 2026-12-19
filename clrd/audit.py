"""Bounded, resumable metadata audit. Does not discard any candidate."""
import argparse, datetime as dt, json, re, time, urllib.parse as u, xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
import clrd, metadata as md
ROOT=Path(__file__).resolve().parent
DATA=ROOT/"data"
NS={"a":"http://www.w3.org/2005/Atom","x":"http://arxiv.org/schemas/atom"}
def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def canon(t): return clrd.norm(md.clean_title(t or ""))
def stamp(row,provider,state,detail=None):
    row.setdefault("audit",{})[provider]={"state":state,"checked_utc":now()}
    if detail: row["audit"][provider]["detail"]=detail
def due(row,provider,retry_days=30):
    a=row.get("audit",{}).get(provider,{})
    if not a: return True
    if a.get("state")=="matched": return False
    try: return (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(a["checked_utc"])).days>=retry_days
    except (KeyError,ValueError): return True
def matched(row,provider,record):
    row.setdefault("verified_metadata",{})[provider]=record
    row["status"]="metadata_verified"
    stamp(row,provider,"matched")
    src={"provider":provider,"id":record["id"]}
    if src not in row.setdefault("sources",[]): row["sources"].append(src)
    if not row.get("authors") and record.get("authors"): row["authors"]=record["authors"]
    if not row.get("year") and record.get("year"): row["year"]=record["year"]
    if provider=="Crossref":
        row["doi"]=record["id"]
        row["verified_venue"]=record.get("venue")
        row["verified_year"]=record.get("year")
        row["publication_type"]=record.get("type")
    if record.get("url") and record["url"] not in row.setdefault("paper_urls",[]): row["paper_urls"].append(record["url"])
def arxiv_lookup(ids):
    root=ET.fromstring(clrd.get("https://export.arxiv.org/api/query",{"id_list":",".join(ids),"max_results":len(ids)}))
    result={}
    for e in root.findall("a:entry",NS):
        link=e.findtext("a:id","",NS)
        ident=clrd.ids([link]).get("arxiv_id")
        if not ident: continue
        d=e.findtext("a:published","",NS)
        result[ident]={"id":ident,"url":"https://arxiv.org/abs/"+ident,"title":" ".join(e.findtext("a:title","",NS).split()),
            "authors":[x.findtext("a:name","",NS) for x in e.findall("a:author",NS)],
            "year":int(d[:4]) if d[:4].isdigit() else None,
            "publication_date":d[:10],"journal_ref":e.findtext("x:journal_ref",None,NS),"doi":e.findtext("x:doi",None,NS)}
    return result
def crossref_record(w):
    p=(w.get("published") or {}).get("date-parts",[[None]])[0]
    return {"id":w["DOI"].lower(),"title":(w.get("title") or [""])[0],"year":p[0],
        "venue":(w.get("container-title") or [None])[0],"type":w.get("type"),
        "authors":[" ".join(filter(None,[a.get("given"),a.get("family")])) for a in w.get("author",[])],
        "url":w.get("URL") or "https://doi.org/"+w["DOI"]}
def crossref_lookup(row):
    if row.get("doi"):
        p=json.loads(clrd.get("https://api.crossref.org/works/"+u.quote(row["doi"],safe="/")))
        return [crossref_record(p["message"])]
    p=json.loads(clrd.get("https://api.crossref.org/works",{"query.bibliographic":row["title"],"rows":5}))
    return [crossref_record(w) for w in p["message"].get("items",[]) if w.get("DOI")]
def apply_arxiv(row,rec):
    if not rec: stamp(row,"arXiv","not_found"); return
    if canon(row["title"])!=canon(rec["title"]):
        row["identity_review"]=True
        stamp(row,"arXiv","title_conflict",rec["title"])
        return
    matched(row,"arXiv",rec)
    if rec.get("doi"):
        d=rec["doi"].lower()
        if row.get("doi") and row["doi"]!=d: row["identity_review"]=True
        elif not d.startswith("10.48550/arxiv."): row["doi"]=d
def apply_crossref(row,recs):
    same=[x for x in recs if canon(x["title"])==canon(row["title"]) and
          (row.get("doi")==x["id"] or clrd.year_ok(row.get("year"),x.get("year")))]
    if len(same)!=1:
        if row.get("doi") and recs: row["identity_review"]=True
        stamp(row,"Crossref","title_conflict" if row.get("doi") and recs else ("ambiguous" if len(same)>1 else "no_exact_match"))
        return
    matched(row,"Crossref",same[0])
def rank_labels(rows):
    refs=json.loads((DATA/"rank_reference_2026.json").read_text())
    indexes={}
    for ref in refs:
        index={}
        for e in ref["entries"]:
            for k in {canon(e.get("abbreviation")),canon(e.get("name"))}-{""}:
                index.setdefault(k,[]).append(e)
        indexes[ref["scheme"]]=index
    for row in rows:
        v=row.get("venue_normalized")
        row["rank_matches"]={}
        for ref in refs:
            scheme=ref["scheme"]; field="ccf_rank" if scheme=="CCF" else "icore_rank"
            row[field]=None
            if not v or row.get("venue_review") or "workshop" in v.lower() or v=="arXiv": continue
            index=indexes[scheme]
            matches=index.get(canon(v),[])
            if not matches:
                aliases={"CSUR":"ACM Computing Surveys","ACM MM":"ACM Multimedia","ECML PKDD":"European Conference on Machine Learning and Principles and Practice of Knowledge Discovery in Databases"}
                if v in aliases: matches=index.get(canon(aliases[v]),[])
            ranks={e["rank"] for e in matches}
            if len(ranks)==1:
                row[field]=next(iter(ranks))
                row["rank_matches"][scheme]={"edition":ref["edition"],"evidence":"third_party_transcription_match",
                    "source":ref["source"],"matched_entries":matches}
    return rows
def main():
    p=argparse.ArgumentParser();p.add_argument("--arxiv-limit",type=int,default=350);p.add_argument("--crossref-limit",type=int,default=80);p.add_argument("--offline",action="store_true");a=p.parse_args()
    if not 0<=a.arxiv_limit<=2000 or not 0<=a.crossref_limit<=200: p.error("bounded audit limits")
    rows=clrd.load(clrd.CAT); errors={}; checked=Counter()
    if not a.offline:
        pending=[r for r in rows if r.get("arxiv_id") and due(r,"arXiv")]
        pending.sort(key=lambda r:(bool(r.get("audit",{}).get("arXiv")),not bool(r.get("identity_review")),r["title"]))
        ids=list(dict.fromkeys(r["arxiv_id"] for r in pending))[:a.arxiv_limit]
        for pos in range(0,len(ids),50):
            chunk=ids[pos:pos+50]
            try:
                result=arxiv_lookup(chunk)
                # A malformed/empty response must not mark every ID missing.
                if not result: raise ValueError("empty response")
                for r in pending:
                    if r["arxiv_id"] in chunk: apply_arxiv(r,result.get(r["arxiv_id"]));checked["arXiv"]+=1
                time.sleep(3.2)
            except Exception as e:
                errors["arXiv"]={"type":type(e).__name__,"http_status":getattr(e,"code",None)};break
        pending=[r for r in rows if due(r,"Crossref")]
        pending.sort(key=lambda r:(bool(r.get("audit",{}).get("Crossref")),not bool(r.get("doi")),r.get("status")=="metadata_verified",r["title"]))
        for r in pending[:a.crossref_limit]:
            try: apply_crossref(r,crossref_lookup(r));checked["Crossref"]+=1;time.sleep(.35)
            except Exception as e:
                if getattr(e,"code",None)==404 and r.get("doi"): stamp(r,"Crossref","not_found");checked["Crossref"]+=1;continue
                errors["Crossref"]={"type":type(e).__name__,"http_status":getattr(e,"code",None)};break
    # Preserve audit evidence and explicit identity conflicts; do not guess publication status.
    for r in rows: md.venue_fields(r)
    rank_labels(rows)
    counts=md.coverage(rows)
    audit={"run_utc":now(),"checked_this_run":dict(checked),"errors":errors,"records":len(rows),
        "with_explicit_audit":sum(bool(r.get("audit")) for r in rows),
        "explicit_exact_matches":sum(any(x.get("state")=="matched" for x in r.get("audit",{}).values()) for r in rows),
        "arxiv_pending":sum(bool(r.get("arxiv_id")) and not r.get("audit",{}).get("arXiv") for r in rows),
        "crossref_pending":sum(not r.get("audit",{}).get("Crossref") for r in rows),
        "ccf_rank_matches":sum(bool(r.get("ccf_rank")) for r in rows),"icore_rank_matches":sum(bool(r.get("icore_rank")) for r in rows),
        "states":{provider:dict(Counter(r.get("audit",{}).get(provider,{}).get("state","unattempted") for r in rows)) for provider in ("arXiv","Crossref")},
        "rank_note":"Provisional match against attributed 2026 transcription; not independently validated official ranking.",
        "warning":"Exact bibliographic matches are not full-text verification. Unresolved or conflicting records retained."}
    status=json.loads((DATA/"status.json").read_text()) if (DATA/"status.json").exists() else {}
    status.update(counts);status["audit"]=audit;status["version"]="3.0"
    clrd.save(clrd.CAT,"".join(json.dumps(r,ensure_ascii=False,sort_keys=True)+"\n" for r in rows))
    clrd.save(DATA/"status.json",json.dumps(status,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    clrd.save(DATA/"audit_status.json",json.dumps(audit,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    table=md.markdown(status)+"\n## Metadata audit (V3)\n\n| Metric | Count |\n|---|---:|\n"
    for k in ("with_explicit_audit","explicit_exact_matches","arxiv_pending","crossref_pending","ccf_rank_matches","icore_rank_matches"):table+="| "+k.replace("_"," ")+" | "+str(audit[k])+" |\n"
    table+="\nRank matches are provisional, derived from the attributed 2026 transcriptions. No ranking-based exclusions.\n"
    clrd.save(ROOT/"COVERAGE.md",table)
    print(json.dumps(audit,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
