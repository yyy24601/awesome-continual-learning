"""Human-readable GitHub catalog; only public bibliographic metadata."""
import json,re,html,shutil
from collections import Counter
from pathlib import Path
from urllib.parse import quote
import library as lib
import clrd,audit,metadata as md
import publication_overlay as pub
ROOT=lib.HERE.parent/"browse"
PAGE=200
def safe(s):
    return html.escape(str(s or "—")).replace("|","&#124;").replace("\n"," ").replace("\r"," ").replace("[","&#91;").replace("]","&#93;").replace("*","&#42;").replace("~","&#126;").replace("\x60","&#96;")
def venue(r):
    v=r.get("venue_normalized")
    if not v or v.lower().startswith("arxiv"):
        return "arXiv (formal venue unconfirmed)" if r.get("arxiv_id") or v else "Unknown"
    return str(v)+(" (unresolved)" if r.get("venue_review") else "")
def score(r):
    rank={"A*":0,"A":1,"B":2,"C":3}
    return min(rank.get(r.get("ccf_rank"),4),rank.get(r.get("icore_rank"),4))
def year(r):
    return r.get("verified_year") if isinstance(r.get("verified_year"),int) else r.get("year") if isinstance(r.get("year"),int) else None
def url(r):
    if r.get("formal_paper_url"):return r["formal_paper_url"]
    d=r.get("doi")
    a=r.get("arxiv_id")
    if isinstance(d,str) and d.startswith("10."):return "https://doi.org/"+quote(d,safe="/:.-")
    if isinstance(a,str) and a:return "https://arxiv.org/abs/"+quote(a,safe="/.")
    for u in r.get("paper_urls",[]):
        if isinstance(u,str) and re.match(r"^https?://",u) and not re.search(r"[\s()<>]",u):return u
    return None
def row(r):
    u=url(r);t=safe(r.get("title"))
    if u:t="["+t+"]("+u+")"
    y=year(r) or (str(r["year_hint"])+" (hint)" if r.get("year_hint") else "Unknown")
    v=venue(r)
    state="Conflict" if r.get("identity_review") or r.get("core_identity_review") else "Metadata verified" if r.get("status")=="metadata_verified" else "Candidate"
    return "| "+ " | ".join([t,safe(y),safe(v),safe(r.get("ccf_rank")),safe(r.get("icore_rank")),state,safe(r.get("venue_evidence"))])+" |"
def render(name,slug,rows):
    folder=ROOT/slug;folder.mkdir(parents=True,exist_ok=True)
    rows=sorted(rows,key=lambda r:(score(r),-(year(r) or 0),r.get("status")!="metadata_verified",lib.canon(r.get("title",""))))
    totals={"records":len(rows),"ranked":sum(score(r)<4 for r in rows),"official_publication_matches":sum(bool(r.get("publication_evidence")) for r in rows),"unknown_year":sum(year(r) is None for r in rows),"formal_venue_unconfirmed":sum(venue(r).startswith(("Unknown","arXiv")) or r.get("venue_review",False) for r in rows)}
    pages=[]
    for n in range(0,len(rows),PAGE):
        p=n//PAGE+1;fn=f"page-{p:03}.md";pages.append((fn,n+1,min(n+PAGE,len(rows))))
        lines=[f"# {name} — page {p}","","[Topic index](README.md) · [All libraries](../README.md)","","| Paper | Year | Venue | CCF | ICORE | Status | Venue evidence |","|---|---:|---|---|---|---|---|"]
        lines.extend(row(r) for r in rows[n:n+PAGE])
        (folder/fn).write_text("\n".join(lines)+"\n",encoding="utf-8")
    lines=[f"# {name}","","[All libraries](../README.md)","",f"Records: **{len(rows):,}** · provisional rank matches: **{totals['ranked']:,}**","","Sorted by best available CCF/ICORE label, then year (descending). Rank transcriptions are provisional. Unknown formal venue is not evidence of non-publication. Metadata verification is not relevance or full-text verification.",""]
    lines.extend(f"- [{lo:,}–{hi:,}](./{fn})" for fn,lo,hi in pages)
    (folder/"README.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return totals
def main():
    core=clrd.load(clrd.CAT);related=lib.catalog_rows()
    # Derive rank labels for display only; leave source records unchanged.
    for r in core+related:md.venue_fields(r)
    pub.apply(core+related,pub.load_evidence())
    audit.rank_labels(core+related)
    if ROOT.exists():shutil.rmtree(ROOT)
    ROOT.mkdir()
    groups=[("CLRD — Continual Learning","clrd",core)]
    groups.extend((t["id"].replace("-"," ").title(),t["id"],[r for r in related if t["id"] in r.get("topics",[])]) for t in lib.TOPICS)
    stats={slug:render(name,slug,rows) for name,slug,rows in groups}
    lines=["# CLRD · RRL · Mechanism Library — paper browser","","Browse paper titles, years, venue labels, provisional CCF/ICORE ranks and source links. All rankings are descriptive and not exclusion filters. Topic membership is provisional; repeated membership does not imply distinct papers.","","[Identity audit](../related/data/quality_counts.json) · [CLRD coverage](../COVERAGE.md) · [Related coverage](../related/COVERAGE.md) · [Publication evidence](../related/data/publication_status.json)","","## CLRD","","| Topic | Records | Ranked | Formal venue unconfirmed* |","|---|---:|---:|---:|"]
    def line(name,slug):
        s=stats[slug]
        return f"| [{name}]({slug}/README.md) | {s['records']:,} | {s['ranked']:,} | {s['formal_venue_unconfirmed']:,} |"
    lines.append(line("Continual Learning","clrd"))
    for lab in ("RRL","Mechanism"):
        lines.extend(["","## "+lab,"","| Topic | Records | Ranked | Formal venue unconfirmed* |","|---|---:|---:|---:|"])
        for t in lib.TOPICS:
            if t["library"]==lab:lines.append(line(t["id"].replace("-"," ").title(),t["id"]))
    lines.extend(["","*Includes unknown, arXiv-only and disputed labels. Other venue labels may still be unverified. Year uses confirmed publication year when available, otherwise the original record year; the venue-evidence column distinguishes official proceedings from provisional labels. See source metadata for evidence. CCF and ICORE ranks are 2026 third-party transcription matches, not independently verified official ranks.",""])
    (ROOT/"README.md").write_text("\n".join(lines),encoding="utf-8")
    (ROOT/"stats.json").write_text(json.dumps(stats,indent=2)+"\n")
    print(json.dumps({"core":len(core),"related":len(related),"topics":len(groups),"pages":len(list(ROOT.glob("*/page-*.md"))),"stats":stats},indent=2))
if __name__=="__main__":main()
