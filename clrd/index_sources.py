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
        p=fetch("https://api.crossref.org/works",{"query.bibliographic":term,"filter":f"from-pub-date:{start},until-pub-date:{end}",
          "rows":100,"cursor":cursor,"select":"DOI,title,author,container-title,published,type,URL"})["message"]
        batch=p.get("items",[])
        for w in batch:
            title=clean((w.get("title") or [""])[0])
            # Keep broad discovery candidates; Crossref fuzzy matches are not relevance decisions.
            if not title or not w.get("DOI"): continue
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
            p=fetch("https://dblp.org/search/publ/api",{"q":term+" year:"+str(year),"format":"json","h":100,"f":100*page})
            hits=p["result"]["hits"]; batch=hits.get("hit",[])
            if isinstance(batch,dict): batch=[batch]
            for h in batch:
                w=h["info"]; title=clean(w.get("title"))
                if not title: continue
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
        p=fetch("https://api2.openreview.net/notes/search",{"term":term,"content":"title","limit":100,"offset":page*100})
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
