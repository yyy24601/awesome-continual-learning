"""Additional public bibliographic adapters; no venue or rank exclusion."""
import json, os, re, time
from urllib.parse import urlencode
from urllib.request import Request,urlopen

def fetch(endpoint,params,headers=None):
    h={"User-Agent":"CLRD/0.2 (bibliography; https://github.com/yyy24601/awesome-continual-learning)"}
    h.update(headers or {})
    with urlopen(Request(endpoint+"?"+urlencode(params),headers=h),timeout=25) as r:
        return json.loads(r.read(16000000))
def clean(t):
    return re.sub(r"<[^>]+>","",t or "").strip()
def source(provider,id):
    return [{"provider":provider,"id":id}]
def crossref_search(term,start,end,pages):
    cursor="*"; out=[]
    for _ in range(pages):
        p=fetch("https://api.crossref.org/works",{"query.title":term,"filter":f"from-pub-date:{start},until-pub-date:{end}",
          "rows":100,"cursor":cursor,"select":"DOI,title,author,container-title,published,type,URL"})["message"]
        batch=p.get("items",[])
        for w in batch:
            title=clean((w.get("title") or [""])[0])
            # Keep broad discovery candidates; Crossref fuzzy matches are not relevance decisions.
            if not title or not w.get("DOI"): continue
            # Crossref relevance search is fuzzy; title token checks prevent unrelated floods.
            words=re.findall(r"\w+",term.lower()); title_words=set(re.findall(r"\w+",title.lower()))
            if not all(any(t.startswith(q) or q.startswith(t) for t in title_words if len(t)>2) for q in words if len(q)>2): continue
            date=(w.get("published") or {}).get("date-parts",[[None]])[0]
            venue=(w.get("container-title") or [None])[0]
            doi=w["DOI"].lower()
            out.append(dict(title=title,year=date[0],doi=doi,venue=venue,verified_venue=venue,publication_type=w.get("type"),
              authors=[" ".join(filter(None,[a.get("given"),a.get("family")])) for a in w.get("author",[])],
              paper_urls=[w.get("URL") or "https://doi.org/"+doi],status="metadata_verified",sources=source("Crossref",doi)))
        if len(batch)<100 or not p.get("next-cursor"): return out,True
        cursor=p["next-cursor"]; time.sleep(.5)
    return out,False
def dblp_search(term,start,end,pages):
    out=[]; complete=True
    for year in range(int(start[:4]),int(end[:4])+1):
        for page in range(pages):
            params={"q":term+" year:"+str(year),"format":"json","h":100,"f":100*page}
            try:
                p=fetch("https://dblp.org/search/publ/api",params)
            except json.JSONDecodeError:
                # DBLP documents the Trier mirror; retry once, never loop on non-JSON.
                p=fetch("https://dblp.uni-trier.de/search/publ/api",params)
            hits=p["result"]["hits"]; batch=hits.get("hit",[])
            if isinstance(batch,dict): batch=[batch]
            for h in batch:
                w=h["info"]; title=clean(w.get("title"))
                if not title or int(w.get("year",year))!=year: continue
                authors=w.get("authors",{}).get("author",[])
                if isinstance(authors,(str,dict)): authors=[authors]
                venue=w.get("venue"); doi=w.get("doi")
                x=dict(title=title,year=int(w.get("year",year)),venue=venue,verified_venue=venue,
                    publication_type=w.get("type"),dblp_id=w.get("key"),authors=[a.get("text","") if isinstance(a,dict) else a for a in authors],
                    paper_urls=[v for v in [w.get("url"),*(w.get("ee") if isinstance(w.get("ee"),list) else [w.get("ee")])] if isinstance(v,str) and v],
                    status="metadata_verified",sources=source("DBLP",w.get("key") or w.get("url")))
                if isinstance(doi,str): x["doi"]=doi.lower()
                out.append(x)
            if len(batch)<100 or 100*(page+1)>=int(hits.get("@total",len(batch))): break
            if page==pages-1: complete=False
            time.sleep(1)
    return out,complete
def semantic_search(term,start,end,pages):
    out=[]; token=None
    key=os.getenv("SEMANTIC_SCHOLAR_API_KEY")
    headers={"x-api-key":key} if key else {}
    for _ in range(pages):
        params={"query":'"'+term+'"',"year":start[:4]+"-"+end[:4],
            "fields":"title,year,venue,publicationVenue,publicationTypes,externalIds,authors,url,publicationDate"}
        if token: params["token"]=token
        p=fetch("https://api.semanticscholar.org/graph/v1/paper/search/bulk",params,headers)
        for w in p.get("data",[]):
            title=clean(w.get("title"))
            if not title: continue
            ids=w.get("externalIds") or {}; venue=(w.get("publicationVenue") or {}).get("name") or w.get("venue")
            x=dict(title=title,year=w.get("year"),publication_date=w.get("publicationDate"),venue=venue,verified_venue=venue,
                publication_type=w.get("publicationTypes"),semantic_scholar_id=w["paperId"],
                authors=[a.get("name") for a in w.get("authors",[]) if a.get("name")],paper_urls=[w["url"]] if w.get("url") else [],
                status="metadata_verified",sources=source("SemanticScholar",w["paperId"]))
            if ids.get("DOI"): x["doi"]=ids["DOI"].lower()
            if ids.get("ArXiv"): x["arxiv_id"]=ids["ArXiv"]
            out.append(x)
        token=p.get("token")
        if not token: return out,True
        time.sleep(1.2)
    return out,False
def openreview_search(term,start,end,pages):
    # OpenReview search is not a comprehensive venue census; only public top-level submissions.
    import datetime as dt
    out=[]
    for page in range(pages):
        p=fetch("https://api2.openreview.net/notes/search",{"term":term,"content":"title","source":"forum","sort":"cdate:desc","limit":100,"offset":page*100})
        batch=p.get("notes",[])
        for w in batch:
            c=w.get("content") or {}
            def value(k):
                v=c.get(k); return v.get("value") if isinstance(v,dict) else v
            if not value("title") or w.get("replyto") or not w.get("forum") or w.get("id")!=w.get("forum"): continue
            ts=w.get("pdate") or w.get("cdate") or w.get("tcdate")
            if not ts: continue
            date=dt.datetime.fromtimestamp(ts/1000,dt.timezone.utc).date().isoformat()
            if not start<=date<=end: continue
            out.append(dict(title=value("title"),year=int(date[:4]),publication_date=date,venue=value("venue"),
              publication_type="openreview_record",authors=value("authors") or [],openreview_id=w["id"],
              paper_urls=["https://openreview.net/forum?id="+w["id"]],status="metadata_verified",sources=source("OpenReview",w["id"])))
        if len(batch)<100: return out,True
        time.sleep(1)
    return out,False

def curated_extra(raw,repo):
    """Extract bibliographic titles and links from supported bullet/table layouts.
    A short method alias is kept only with a scholarly identifier for later verification."""
    import hashlib
    from urllib.parse import urlparse
    b=raw.encode("utf-8"); blob=hashlib.sha1(("blob "+str(len(b))+"\0").encode()+b).hexdigest()
    section=""; out=[]
    domains=("arxiv.org","doi.org","openreview.net","thecvf.com","mlr.press","neurips.cc","nips.cc","acm.org","ieee.org","springer.com","sciencedirect.com","elsevier.com","nature.com","aaai.org","ijcai.org","aclanthology.org","aclweb.org","jmlr.org","icml.cc","iclr.cc","bmva.org","mdpi.com","biorxiv.org","wiley.com","tandfonline.com","frontiersin.org","usenix.org","pnas.org","science.org","semanticscholar.org","hal.science")
    def scholar(u):
        h=urlparse(u).hostname or ""
        return any(h==d or h.endswith("."+d) for d in domains)
    def strip(t):
        return re.sub(r"<[^>]+>","",t).strip(" *\x60🔥📄•\t")
    for i,line in enumerate(raw.splitlines(),1):
        if re.match(r"^#{1,6} ",line):
            section=line.lstrip("# ").strip(); continue
        if not re.match(r"^\s*(?:[-*]\s+|\|)",line): continue
        s=strip(re.sub(r"^\s*[-*]\s+","",line))
        links=re.findall(r"\]\((https?://[^\s)]+)\)",s)
        papers=list(dict.fromkeys(x for x in links if scholar(x)))
        if not papers: continue
        codes=list(dict.fromkeys(x for x in links if x.startswith("https://github.com/")))
        label=""; year=None; title=""
        if line.lstrip().startswith("|"):
            cells=[strip(c) for c in s.split("|")[1:]]
            if not cells: continue
            if re.fullmatch(r"\d{4}",cells[0]) and len(cells)>=3:
                year=int(cells[0]); title=cells[1]; label=cells[2]
            else:
                m=re.match(r"\[([^\]]+)\]\(https?://[^)]+\)",cells[0])
                if not m: continue
                title=m.group(1)
                label=next((x for x in cells[1:] if re.search(r"\b(?:19|20)\d{2}\b",x) and len(x)<100),"")
        else:
            if re.match(r"^(?:\d{4}\.\d+|\[\d{1,2}/\d{4}\]|we (?:have|are)|check out|community highlight|our new|new papers)",s,re.I): continue
            m=re.match(r"^\[([^\]]+)\]\s*\((https?://[^)]+)\)(.*)",s)
            if m and scholar(m.group(2)):
                title=m.group(1); tail=m.group(3)
                ys=re.findall(r"\b(?:19|20)\d{2}\b",tail)
                if ys: year=int(ys[-1])
                v=re.search(r"\*([^*]+)\*",tail)
                if v: label=v.group(1)
            else:
                b=re.search(r"\*\*([^*]+)\*\*\s*\[[JC]\]",s)
                if b:
                    title=b.group(1); tail=s[b.end():]
                    y=re.search(r"\b(?:19|20)\d{2}\b",tail)
                    if y: year=int(y.group())
                else:
                    pre=re.match(r"^(?:\*\*)?\[(?:\*\*)?([^*\]]{1,60}(?:19|20)\d{2}|[A-Za-z .&-]+['’]\d{2})(?:\*\*)?\](?:\*\*)?",s)
                    if pre: label=pre.group(1); s=s[pre.end():].strip()
                    title=re.split(r"\[+\s*(?:paper|pdf|arxiv|arxiv paper|doi|link|code|project|github|website)\s*\]",s,maxsplit=1,flags=re.I)[0]
                    if title==s and "](" in title: title=title[:title.rfind("[",0,title.find("]("))]
                    suffix=re.search(r"\s*\(\*\*([^*]+)\*\*\)\s*$|\s*\(([^()]{0,60}(?:19|20)\d{2})\)\s*$",title)
                    if suffix:
                        label=label or suffix.group(1) or suffix.group(2); title=title[:suffix.start()]
        title=strip(title).rstrip(". ")
        if not title or len(title)>300 or re.search(r"https?:|^(?:paper|pdf|code|github|bibtex|repository|project page|download|here|updated version|link|we|please|check out|new papers|community highlight|feel free)\b",title,re.I): continue
        ar=re.search(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})"," ".join(papers),re.I)
        doi=re.search(r"doi\.org/(10\.\d{4,9}/[^\s?#]+)"," ".join(papers),re.I)
        kind="alias" if len(title)<12 or len(title.split())<3 else "title"
        if kind=="alias" and not (ar or doi): continue
        if not year:
            y=re.search(r"\b(?:19|20)\d{2}\b",label)
            sy=re.search(r"['’](\d{2})\b",label)
            if y: year=int(y.group())
            elif sy: year=(1900 if int(sy.group(1))>=80 else 2000)+int(sy.group(1))
            elif re.fullmatch(r"(?:19|20)\d{2}",section): year=int(section)
        venue=re.sub(r"\b(?:19|20)\d{2}\b|['’]\d{2}\b","",label).strip(" ,.")
        x=dict(title=title,year=year,venue=venue or None,venue_label=label or None,title_kind=kind,paper_urls=papers,code_urls=codes,
          status="unverified",sources=[dict(repo=repo,path="README.md",blob=blob,line=i,section=section)])
        if ar: x["arxiv_id"]=ar.group(1).lower()
        if doi: x["doi"]=doi.group(1).rstrip(".,").lower()
        out.append(x)
    return out
