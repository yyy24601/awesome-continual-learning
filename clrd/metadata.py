"""Public bibliography metadata helpers. No rank filter; uncertain identities remain candidates."""
import re, datetime as dt, json
from collections import Counter

VENUES=[
 ("CVPR",r"\bcvpr\b|computer vision and pattern recognition"),
 ("ICCV",r"\biccv\b|international conference on computer vision"),
 ("ECCV",r"\beccv\b|european conference on computer vision"),
 ("NeurIPS",r"\b(?:neurips|nips|neruips|nueraips|nuraips)\b|neural information processing systems"),
 ("ICML",r"\bicml\b|international conference on machine learning\b"),
 ("ICLR",r"\biclr\b|international conference on learning representations"),
 ("AAAI",r"\baaai\b|aaai conference on artificial intelligence"),
 ("IJCAI",r"\bijcai\b|international joint conference on artificial intelligence"),
 ("ACM MM",r"^(?:mm|acmmm|acm mm)$|acm multimedia"),
 ("NAACL",r"\bnaacl\b|north american chapter of the association for computational linguistics"),
 ("EMNLP",r"\bemnlp\b|empirical methods in natural language processing"),
 ("ACL",r"\bacl\b|association for computational linguistics"),
 ("TPAMI",r"\b(?:pami|tpami)\b|pattern analysis and machine intelligence"),
 ("TNNLS",r"\b(?:tnnls|tnn)\b|transactions on neural networks"),
 ("CSUR",r"\bcsur\b|computing surveys"),
 ("JMLR",r"\bjmlr\b|journal of machine learning research"),
 ("TMLR",r"\btmlr\b|transactions on machine learning research"),
 ("CoLLAs",r"\bcollas\b|conference on lifelong learning agents"),
 ("KDD",r"\bkdd\b|knowledge discovery and data mining"),
 ("WACV",r"\bwacv\b|winter conference on applications of computer vision"),
 ("AISTATS",r"\baistats\b|artificial intelligence and statistics"),
 ("ECML PKDD",r"\becml(?:\s+pkdd)?\b"),
 ("BMVC",r"\bbmvc\b|british machine vision conference"),
 ("PAKDD",r"\bpakdd\b|pacific.asia conference on knowledge discovery"),
 ("ICRA",r"\bicra\b|international conference on robotics and automation"),
 ("IROS",r"\biros\b|intelligent robots and systems"),
 ("SIGIR",r"\bsigir\b|research and development in information retrieval"),
 ("ICASSP",r"\bicassp\b|acoustics, speech and signal processing"),
 ("ICPR",r"\bicpr\b|international conference on pattern recognition"),
 ("IJCNN",r"\bijcnn\b|international joint conference on neural networks"),
 ("INTERSPEECH",r"\binterspeech\b"),
 ("arXiv",r"^arxiv\b|^preprint$"),
]
SHORT=r"CVPR|ICCV|ECCV|ICML|ICLR|NeurIPS|NIPS|AAAI|IJCAI|ACL|EMNLP|WACV|AISTATS|TPAMI|TNNLS|CoLLAs|arXiv|ICPR|IJCNN|BMVC|KDD|SIGIR|PAKDD|NAACL|TMLR|ICRA|IROS"
def normalize_venue(v):
    if not v: return None
    v=str(v).strip()
    # arXiv comments and project notes are not publication venues.
    if re.search(r"^\d+\s*(?:pages?|figures?|tables?)\b|^(?:accepted|submitted|under review|to appear|extended version|preliminary version|\[|//)",v,re.I): return None
    v=re.sub(r"^(\w+?)((?:19|20)\d{2})$",r"\1 \2",v)
    v=re.sub(r"\b(?:19|20)\d{2}\b","",v).strip(" ,.-")
    v=re.sub(r"^("+SHORT+r")\s+\d{2}$",r"\1",v,flags=re.I)
    w=re.match(r"^(CVPR|ICCV|ECCV|ICML|ICLR|NeurIPS)W$",v,re.I)
    if w: return normalize_venue(w.group(1))+" Workshop"
    is_workshop=bool(re.search(r"workshop",v,re.I))
    for name,pattern in VENUES:
        if re.search(pattern,v,re.I):
            return name+(" Workshop" if is_workshop else "")
    return v or None
def clean_title(t):
    # Remove known parser artifacts, not meaningful title substrings.
    t=re.sub(r"^(?:\*\*\[)?(?:19|20)\d{2}\s+[^]\n]{1,60}\]\*\*\s*","",t)
    t=re.sub(r"^\((?:"+SHORT+r")\)\s*","",t,flags=re.I)
    return t.strip(" *\t")
def prepare(row):
    r=dict(row)
    r["title"]=clean_title(r["title"])
    if r.get("year") and r["year"]>dt.date.today().year+1:
        r["year_raw"]=r["year"]; r["year"]=None; r["year_review"]=True
    d=r.get("doi") or ""
    if d.lower().startswith("10.48550/arxiv."):
        r["version_dois"]=list(dict.fromkeys(r.get("version_dois",[])+[d]))
        r.setdefault("arxiv_id",d[len("10.48550/arxiv."):])
        r.pop("doi",None)
    return r
def venue_fields(r):
    hints=r.get("venue_hints",[])
    values=[normalize_venue(x.get("label")) for x in hints]
    if r.get("venue"): values.append(normalize_venue(r["venue"]))
    values=list(dict.fromkeys(v for v in values if v))
    formal=[v for v in values if v!="arXiv"]
    candidates=formal or values
    r["venue_candidates"]=candidates
    verified=normalize_venue(r.get("verified_venue"))
    if verified and verified!="arXiv":
        r["venue_normalized"]=verified; r["venue_evidence"]="metadata_api"
    elif len(candidates)==1:
        r["venue_normalized"]=candidates[0]; r["venue_evidence"]="curated_label"
    else:
        r["venue_normalized"]=None; r["venue_evidence"]=None
    if not candidates:
        for url in r.get("paper_urls",[]):
            m=re.search(r"openaccess\.thecvf\.com/+content/(?:\w+/)?(CVPR|ICCV|ECCV|WACV)\d{4}",url,re.I)
            if m:
                r["venue_normalized"]=m.group(1).upper(); r["venue_evidence"]="publisher_url_hint"; break
            if re.search(r"proceedings\.neurips\.cc|papers\.nips\.cc",url,re.I):
                r["venue_normalized"]="NeurIPS"; r["venue_evidence"]="publisher_url_hint"; break
            if "icml.cc/virtual/" in url:
                r["venue_normalized"]="ICML"; r["venue_evidence"]="venue_url_hint"; break
    r["venue_review"]=bool(r.get("verified_venue_conflicts")) or (len(candidates)>1 and not bool(verified and verified!="arXiv"))
    r.setdefault("ccf_rank",None); r.setdefault("icore_rank",None)
    r.setdefault("relevance_status","candidate")
    return r
def coverage(rows):
    v=Counter(r.get("venue_normalized") or "(unresolved)" for r in rows)
    y=Counter(str(r.get("year") or "unknown") for r in rows)
    sources=Counter()
    for r in rows:
        for s in {x.get("repo") or x.get("provider") for x in r.get("sources",[])}-{None}:
            sources[s]+=1
    return {"records":len(rows),"metadata_verified":sum(r.get("status")=="metadata_verified" for r in rows),
        "identity_review":sum(bool(r.get("identity_review")) for r in rows),
        "venue_review":sum(bool(r.get("venue_review")) for r in rows),"venue_unresolved":v.get("(unresolved)",0),
        "year_unknown":y.get("unknown",0),"arxiv_id":sum(bool(r.get("arxiv_id")) for r in rows),
        "doi":sum(bool(r.get("doi")) for r in rows),"paper_url":sum(bool(r.get("paper_urls")) for r in rows),
        "venue_counts":dict(v.most_common()),"year_counts":dict(sorted(y.items())),"source_counts":dict(sources.most_common()),
        "warning":"Provisional candidates; no rank, venue, citation or open-access exclusion. Source coverage is not proof of exhaustiveness."}
def markdown(report):
    lines=["# CLRD catalog coverage","",
        "Automatically generated bibliography statistics. Counts are candidate records, not confirmed unique, peer-reviewed papers.","",
        "| Metric | Count |","|---|---:|"]
    for k in ("records","metadata_verified","identity_review","venue_review","venue_unresolved","year_unknown","arxiv_id","doi","paper_url"):
        lines.append(f"| {k.replace('_',' ')} | {report[k]:,} |")
    for heading,key in (("Venue labels (provisional)","venue_counts"),("Publication years (provisional)","year_counts"),("Sources (overlapping)","source_counts")):
        lines.extend(["","## "+heading,"","| Name | Count |","|---|---:|"])
        for name,count in report[key].items():
            lines.append("| "+str(name).replace("|","/")+" | "+str(count)+" |")
    lines.extend(["","No venue is an exclusion criterion. Rank matches, where available, are provisional descriptive metadata; consult the original official directory.",""])
    return "\n".join(lines)
