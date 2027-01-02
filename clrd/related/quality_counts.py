"""Conservative cross-catalog identity audit; does not change source catalogs."""
import json,re,unicodedata
from collections import defaultdict
from pathlib import Path
import library as lib
import clrd

def title_key(r):
    return unicodedata.normalize("NFKC",r.get("title","")).casefold()
def canon(r):
    return "".join(c for c in title_key(r) if c.isalnum())
def ids(r):
    out={}
    a=r.get("arxiv_id")
    d=r.get("doi")
    if isinstance(a,str) and a:out["arxiv"]=re.sub(r"v\d+$","",a.lower())
    if isinstance(d,str) and d:
        d=re.sub(r"^https?://(?:dx\.)?doi\.org/","",d.lower())
        if d.startswith("10.48550/arxiv."):out.setdefault("arxiv",re.sub(r"v\d+$","",d.split("arxiv.",1)[1]))
        else:out["doi"]=d
    return out

core=clrd.load(clrd.CAT)
related=lib.catalog_rows()
rows=core+related
members=[["CLRD"] for _ in core]+[r.get("libraries",[]) for r in related]
titles=defaultdict(list); identifiers=defaultdict(list)
for i,r in enumerate(rows):
    k=canon(r)
    if k:titles[k].append(i)
    for idkey,v in ids(r).items():identifiers[(idkey,v)].append(i)
conflict=set(i for i,r in enumerate(rows) if r.get("identity_review") or r.get("core_identity_review"))
for group in identifiers.values():
    if len({canon(rows[i]) for i in group})>1:conflict.update(group)
for group in titles.values():
    for field in ("arxiv","doi"):
        if len({ids(rows[i])[field] for i in group if field in ids(rows[i])})>1:conflict.update(group)
verified={i for i,r in enumerate(rows) if r.get("status")=="metadata_verified"}
eligible={i for i in verified-conflict if canon(rows[i])}
def summarize(scope):
    indices={i for i,m in enumerate(members) if scope=="ALL" or scope in m}
    clean=indices&eligible
    groups=defaultdict(list)
    for i in clean:groups[canon(rows[i])].append(i)
    return {"stored_records":len(indices),"provider_verified_records":len(indices&verified),"identity_conflict_records":len(indices&conflict),"verified_nonconflicting_records":len(clean),"verified_nonconflicting_title_groups":len(groups),"title_groups_with_arxiv_or_doi":sum(any(ids(rows[i]) for i in g) for g in groups.values())}
report={k:summarize(k) for k in ("CLRD","RRL","Mechanism","ALL")}
report["method"]="ALL counts physical core + related catalog rows once. Per-library memberships overlap. Groups require provider metadata verification, nonempty normalized title, no existing identity flag or incompatible identifiers across both catalogs. Exact-title groups are a conservative proxy, not certified distinct or relevant works. Different titles without shared IDs may still duplicate."
p=Path(__file__).resolve().parent/"data"/"quality_counts.json"
p.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
print(json.dumps(report,indent=2,ensure_ascii=False))
