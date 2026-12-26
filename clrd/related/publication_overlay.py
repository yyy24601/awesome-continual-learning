"""Publication evidence overlay; public proceedings, no new candidate papers.
Keep discovery source, arXiv year and publication year separately.
"""
import argparse,json,re,time
from urllib.parse import urlencode
from collections import defaultdict,Counter
from html.parser import HTMLParser
from urllib.parse import urljoin
from pathlib import Path
import library as lib
import clrd,audit,metadata as md
DATA=lib.DATA
OUT=DATA/"publication_evidence.json"
REPORT=DATA/"publication_status.json"
ANCHORS=[
 ("Prototypical Networks for Few-shot Learning","1703.05175","NeurIPS",2017,"https://proceedings.neurips.cc/paper_files/paper/2017/hash/cb8da6767461f2812ae4290eac7cbc42-Abstract.html"),
 ("Matching Networks for One Shot Learning","1606.04080","NeurIPS",2016,"https://proceedings.neurips.cc/paper/2016/hash/90e1357833654983612fb05e3ec9148c-Abstract.html"),
 ("Model-Agnostic Meta-Learning for Fast Adaptation of Deep Networks","1703.03400","ICML",2017,"https://proceedings.mlr.press/v70/finn17a.html"),
 ("Learning to Compare: Relation Network for Few-Shot Learning","1711.06025","CVPR",2018,"https://openaccess.thecvf.com/content_cvpr_2018/papers/Sung_Learning_to_Compare_CVPR_2018_paper.pdf"),
 ("Similarity of Neural Network Representations Revisited","1905.00414","ICML",2019,"https://proceedings.mlr.press/v97/kornblith19a.html")
]
def canon(t):return lib.canon(t or "")
def load_evidence():
    return json.loads(OUT.read_text()) if OUT.exists() else {"evidence":{},"sources":{}}
def add(data,e):
    k=canon(e["title"]);lst=data["evidence"].setdefault(k,[])
    if e not in lst:lst.append(e)
class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.href=None;self.anchor=[];self.title=False;self.titleparts=[];self.last_title=None;self.results=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="p" and "title" in a.get("class","").split():
            self.title=True;self.titleparts=[]
        if tag=="a":
            self.href=a.get("href");self.anchor=[]
    def handle_data(self,data):
        if self.href is not None:self.anchor.append(data)
        if self.title:self.titleparts.append(data)
    def handle_endtag(self,tag):
        if tag=="p" and self.title:
            self.last_title=" ".join("".join(self.titleparts).split());self.title=False
        if tag=="a" and self.href is not None:
            self.results.append((self.href," ".join("".join(self.anchor).split()),self.last_title));self.href=None
def parse(raw,url,venue,year):
    if isinstance(raw,bytes):raw=raw.decode("utf8",errors="replace")
    p=Links();p.feed(raw);found=[]
    for href,label,ptitle in p.results:
        if venue in ("NeurIPS","ICLR") and re.search(r"/hash/[^/]+-Abstract(?:-Conference|-Datasets_and_Benchmarks|-Datasets-and-Benchmarks)?\.html(?:$|\?)",href,re.I):title=label
        elif venue in ("CVPR","ICCV","WACV") and re.search(r"_paper\.html(?:$|\?)",href,re.I):title=label
        elif venue=="ECCV":
            m=re.search(r"/?papers/eccv_(20\d{2})/[^?]+/html/[^?]+_paper\.php(?:$|\?)",href,re.I)
            if not m:continue
            year=int(m.group(1));title=label
        elif venue=="ICML" and label.lower() in ("abs","abstract") and ptitle:title=ptitle
        else:continue
        if not title or len(title)<6 or label.lower() in ("pdf","bibtex"):continue
        found.append(dict(title=title,venue=venue,year=year,url=urljoin(url,href),method="official_proceedings_exact_title_year"))
    return found
def all_rows():return clrd.load(clrd.CAT)+lib.catalog_rows()
def compatible(r,e):
    # An explicitly verified paper-page anchor with the same exact title and arXiv ID can
    # attach publication evidence even when a separate legacy alias creates an identity flag.
    # The identity flag itself is deliberately retained.
    if e.get("arxiv_id") and r.get("arxiv_id"):
        return canon(r["title"])==canon(e["title"]) and r["arxiv_id"].lower()==e["arxiv_id"].lower()
    if r.get("identity_review") or r.get("core_identity_review"):return False
    if r.get("doi") and e.get("doi") and r["doi"].lower()!=e["doi"].lower():return False
    y=r.get("year")
    return isinstance(y,int) and abs(y-e["year"])<=2
def apply(rows,data):
    changes=Counter()
    for r in rows:
        k=canon(r["title"]);matches=[e for e in data["evidence"].get(k,[]) if compatible(r,e)]
        venues={(e["venue"],e["year"]) for e in matches}
        if len(venues)!=1:
            if len(venues)>1:changes["ambiguous"]+=1
            continue
        e=matches[0];old=md.normalize_venue(r.get("verified_venue"))
        if old and old!="arXiv" and old!=e["venue"]:
            changes["existing_venue_conflict"]+=1;continue
        if r.get("venue_review"):
            changes["existing_venue_conflict"]+=1;continue
        if r.get("identity_review") or r.get("core_identity_review"):
            changes["anchor_with_identity_flag_retained"]+=1
        r["verified_venue"]=e["venue"];r["verified_year"]=e["year"]
        r["publication_evidence"]=e
        r["formal_paper_url"]=e["url"]
        md.venue_fields(r)
        r["venue_evidence"]=e["method"]
        changes["index_matches" if e.get("method","").startswith("bibliographic_index_") else "official_matches"]+=1
    return dict(changes)
def main():
    p=argparse.ArgumentParser();p.add_argument("--limit",type=int,default=35);a=p.parse_args()
    data=load_evidence();rows=all_rows();bytitle=defaultdict(list)
    for r in rows:bytitle[canon(r["title"])].append(r)
    for title,aid,venue,year,url in ANCHORS:
        add(data,dict(title=title,arxiv_id=aid,venue=venue,year=year,url=url,method="official_paper_page"))
    sources=[]
    # Direct publisher volumes avoid the OpenReview API's repeated HTTP 403.
    for y in (2026,2025,2024):
        sources.append(("ICLR",y,f"https://proceedings.iclr.cc/paper_files/paper/{y}"))
    sources.append(("NeurIPS",2025,"https://proceedings.neurips.cc/paper_files/paper/2025/vol38-main-conference"))
    sources.append(("ICML",2026,"https://proceedings.mlr.press/v306/"))
    sources.append(("ICML",2016,"https://proceedings.mlr.press/v48/"))
    # Retry legacy CVF with the actual historical CGI endpoint.
    for v,y in [("CVPR",2018),("CVPR",2019),("CVPR",2020),("ICCV",2019)]:
        sources.append((v,y,f"https://openaccess.thecvf.com/{v}{y}.py"))
        sources.append((v,y,f"https://openaccess.thecvf.com/{v}{y}.py?day=all"))
    # One official ECVA index contains multiple editions; derive year from the paper URL.
    sources.append(("ECCV",2024,"https://www.ecva.net/papers.php"))
    # Earlier CVF indexes use the old URL structure (without the day query).
    for v,y in [("CVPR",2018),("CVPR",2019),("CVPR",2020),("ICCV",2019)]:
        sources.append((v,y,f"https://openaccess.thecvf.com/{v}{y}"))
    for y in range(2025,2014,-1):
        sources.append(("NeurIPS",y,f"https://proceedings.neurips.cc/paper_files/paper/{y}"))
        if y>=2018:sources.append(("CVPR",y,f"https://openaccess.thecvf.com/CVPR{y}?day=all"))
        if y%2==1 and y>=2019:sources.append(("ICCV",y,f"https://openaccess.thecvf.com/ICCV{y}?day=all"))
    for y,v in [(2025,267),(2024,235),(2023,202),(2022,162),(2021,139),(2020,119),(2019,97),(2018,80),(2017,70)]:
        sources.append(("ICML",y,f"https://proceedings.mlr.press/v{v}/"))
    checked=0
    for venue,year,url in sources:
        if checked>=a.limit:break
        if data["sources"].get(url,{}).get("state")=="parsed":continue
        checked+=1
        try:
            raw=clrd.get(url)
            found=parse(raw,url,venue,year)
            if not found:raise ValueError("no proceedings titles parsed")
            hits=[e for e in found if canon(e["title"]) in bytitle and any(compatible(r,e) for r in bytitle[canon(e["title"])])]
            for e in hits:add(data,e)
            data["sources"][url]={"state":"parsed","titles":len(found),"matched_catalog_titles":len(hits),"venue":venue,"year":year,"utc":audit.now()}
        except Exception as e:data["sources"][url]={"state":"error","error":type(e).__name__,"http_status":getattr(e,"code",None),"utc":audit.now()}
        lib.save_json(OUT,data)
        time.sleep(1)
    # Accepted ICLR submissions, official OpenReview venue identifiers only.
    for year in range(2026,2016,-1):
        if checked>=a.limit:break
        venueid=f"ICLR.cc/{year}/Conference"
        base="https://api2.openreview.net/notes" if year>=2024 else "https://api.openreview.net/notes"
        source=base+"?content.venueid="+venueid
        s=data["sources"].get(source,{})
        if s.get("state")=="parsed" or (s.get("http_status")==403):continue
        offset=s.get("offset",0);count=s.get("titles",0);hits=s.get("matched_catalog_titles",0)
        while checked<a.limit:
            checked+=1
            try:
                payload=json.loads(clrd.get(base,{"content.venueid":venueid,"limit":200,"offset":offset}))
                notes=payload.get("notes",[])
                if not notes and offset==0:raise ValueError("empty accepted venue response")
                for note in notes:
                    def field(k):
                        v=note.get("content",{}).get(k)
                        return v.get("value") if isinstance(v,dict) else v
                    if field("venueid")!=venueid:continue
                    title=field("title");fid=note.get("forum") or note.get("id")
                    if not title or not fid:continue
                    count+=1
                    e=dict(title=title,venue="ICLR",year=year,url="https://openreview.net/forum?id="+fid,method="official_openreview_accepted_venue")
                    if canon(title) in bytitle and any(compatible(r,e) for r in bytitle[canon(title)]):add(data,e);hits+=1
                offset+=len(notes)
                total=payload.get("count")
                done=len(notes)<200 or (isinstance(total,int) and offset>=total)
                data["sources"][source]={"state":"parsed" if done else "partial","offset":offset,"titles":count,"matched_catalog_titles":hits,"venue":"ICLR","year":year,"utc":audit.now()}
                lib.save_json(OUT,data)
                if done:break
            except Exception as e:
                data["sources"][source]={"state":"error","offset":offset,"titles":count,"matched_catalog_titles":hits,"venue":"ICLR","year":year,"error":type(e).__name__,"http_status":getattr(e,"code",None),"utc":audit.now()};break
            time.sleep(3)
    # Collect author-supplied journal_ref hints without presenting them as publisher-confirmed.
    hints=Counter()
    for r in rows:
        ar=(r.get("verified_metadata") or {}).get("arXiv") or {}
        if ar.get("journal_ref"):hints[md.normalize_venue(ar["journal_ref"]) or "(unparsed)"]+=1
    changes=apply(rows,data)
    report={"utc":audit.now(),"source_attempts_this_run":checked,"sources":data["sources"],"evidence_titles":len(data["evidence"]),"application":changes,"arxiv_journal_ref_hints":sum(hints.values()),"note":"Official proceedings match uses exact normalized title and compatible year; anchor entries also carry arXiv IDs. Author-reported journal references remain hints; no claim all venues are confirmed. Source catalogs remain unchanged; evidence overlay is applied in the browser."}
    lib.save_json(OUT,data);lib.save_json(REPORT,report)
    print(json.dumps({k:v for k,v in report.items() if k!="sources"},indent=2))
if __name__=="__main__":main()
