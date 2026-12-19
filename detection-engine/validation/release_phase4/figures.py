"""Regenerate comparison charts from bundled summaries, always to new files."""
import json
from html import escape
from pathlib import Path
import sys

BASE=Path(__file__).resolve().parent/"results"


def load(name):
    return json.loads((BASE/name).read_text(encoding="utf8"))


def chart(name,title,caption,rows,limit,legends,fmt,marker=None):
    height=160+len(rows)*74
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 {height}" role="img">',
         f'<title>{escape(title)}</title><desc>{escape(caption)}</desc>',
         '<rect width="100%" height="100%" fill="#f6f7fa"/>',
         '<g font-family="Segoe UI, Arial, sans-serif" fill="#162e46">']
    def label(x,y,text,size=15,bold=False):
        weight=650 if bold else 400
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}">{escape(text)}</text>')
    label(30,40,title,25,True)
    label(30,68,caption,16)
    colors=["#476b94","#08796a"]
    for j,key in enumerate(legends):
        x=240+290*j
        out.append(f'<rect x="{x}" y="87" width="18" height="14" fill="{colors[j]}"/>')
        label(x+26,100,key,15,True)
    for i,(category,*vals) in enumerate(rows):
        y=122+i*74
        label(30,y+27,category,16,True)
        for j,v in enumerate(vals):
            width=500*v/limit
            out.append(f'<rect x="240" y="{y+24*j}" width="500" height="19" fill="#e2e9ef"/>')
            out.append(f'<rect x="240" y="{y+24*j}" width="{width:.3f}" height="19" fill="{colors[j]}"/>')
            label(751,y+15+24*j,fmt(v))
    if marker:
        x=240+500*marker/limit
        out.append(f'<path d="M{x} 112 V{height-53}" stroke="#a63620" stroke-width="2" stroke-dasharray="4 3"/>')
        label(x-67,height-22,"18,000 local cap",15,True)
    out.append('</g></svg>')
    with (dest/name).open("x",encoding="utf8",newline="\n") as f:
        f.write("\n".join(out)+"\n")


if __name__=="__main__":
    dest=Path(sys.argv[1])
    dest.mkdir(parents=True,exist_ok=True)
    perf=load("sensors_classification.json")
    chart("rules.svg","Synthetic rule performance","553,920 scored records per arm. A lower false-positive or false-negative rate is better.",
          [(label,*(perf[k]["rows_any"]["rule"][m]*100 for k in ("legacy","verified")))
           for label,m in [("Recall","recall"),("Precision","precision"),("False positives","fpr"),("False negatives","fnr")]],
          100,("Legacy","FG3"),lambda v:f"{v:.2f}%")
    demand=load("recheck/delivery.json")
    rows=[]
    for n in (1,2,30):
        group=[p for p in demand["profiles"] if p["telemetry_every"]==n]
        rows.append(("All readings" if n==1 else f"Protected, N = {n}",
                     max(p["conservative_15s"] for p in group),max(p["demand_one_marker"] for p in group)))
    chart("demand.svg","Peak three-hour demand","Ten loss patterns per policy. One marker included. No retries. The cap applies to the entire day.",
          rows,21000,("Fixed 15 s reporting","Adaptive reporting"),lambda v:f"{v:,}",demand["target"])
    runs=load("incident.json")["timing"].values()
    def total(k):
        return sum(run["counts"][k] for run in runs)
    chart("timing.svg","Unseen restart before receipt","Percent of timely hidden races at each witness. q7 follows a historical close at q6.",
          [(f"q{q}   (n = {total(f'q{q}_hidden_timely'):,})",
            100*total(outcome)/total(f"q{q}_hidden_timely") if outcome else 0,
            100*total("new_after_retirement")/total("q7_hidden_timely") if q==7 else 0)
           for q,outcome in [(5,None),(6,"guarded_historical_close"),(7,"new_after_retirement")]],
          100,("Closed by receipt","Later critical gets new ID"),lambda v:f"{v:.0f}%")
