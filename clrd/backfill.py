"""Select bounded historical discovery windows; never equate attempted with complete."""
import calendar, datetime as dt, json, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
STATE=ROOT/"data/backfill_state.json"
today=dt.datetime.now(dt.timezone.utc).date()
# Recent omissions first; then 2010 onward; finally historical foundations.
years=list(range(today.year,2009,-1))+list(range(2009,1979,-1))
def windows():
    for y in years:
        # The year-only APIs need a single annual query, not twelve repeated ones.
        yield (f"annual-{y}",f"{y}-01-01",min(today,dt.date(y,12,31)).isoformat(),"dblp,semantic")
        months=range(today.month if y==today.year else 12,0,-1)
        for m in months:
            begin=dt.date(y,m,1); end=min(today,dt.date(y,m,calendar.monthrange(y,m)[1]))
            yield (f"monthly-{y}-{m:02}",begin.isoformat(),end.isoformat(),"arxiv,openalex,crossref,openreview")
def main():
    state=json.loads(STATE.read_text()) if STATE.exists() else {"attempts":{}}
    attempts=state["attempts"]
    candidates=list(windows())
    # Prefer unattempted windows; later revisit the least-attempted incomplete windows.
    pool=[w for w in candidates if not attempts.get(w[0],{}).get("complete")]
    if not pool:
        print("All configured windows have completed their bounded query plan; audit coverage separately."); return
    name,start,end,sources=min(pool,key=lambda w:attempts.get(w[0],{}).get("count",0))
    old=attempts.get(name,{})
    count=old.get("count",0)
    offset=(count*4)%16
    cmd=[sys.executable,str(ROOT/"clrd.py"),"refresh","--start",start,"--end",end,"--sources",sources,
         "--pages",str(min(5,2+count//2)),"--term-count","8","--term-offset",str(offset),"--crossref","0","--budget-seconds","720"]
    subprocess.run(cmd,check=True)
    report=json.loads((ROOT/"data/status.json").read_text())
    completed=all(s.get("complete") for s in report["sources"].values()) and bool(report["sources"])
    offsets=sorted(set(old.get("completed_offsets",[])+([offset] if completed else [])))
    attempts[name]={"start":start,"end":end,"sources":sources,"count":count+1,"last_attempt_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
                    "completed_offsets":offsets,"complete":len(offsets)==4,
                    "note":"Date-window query coverage, not proof of complete literature retrieval. Capped or failed queries stay incomplete."}
    STATE.write_text(json.dumps(state,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":main()
