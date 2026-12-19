"""Compact SVG produced from aggregates. No GUI or chart dependencies."""
from pathlib import Path
import json
import sys
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from lab import verify

verify()
out=Path(sys.argv[1])
def read(name):
    return json.loads((out/(name+".json")).read_text(encoding="utf8"))


s=read("sweep")
r=read("restart")
p=read("properties")
a=read("adversarial")["probes"]
q=read("comparison")
d=read("recovery")
n=p["counts"]
assert p["scheduled"]-n["lost"]+n["extra_sends"]==n["received"]
assert n["ordered_oracle_fresh"]+n["nonadvancing"]==n["received"]
assert n["lease_critical_evaluated"]==n["critical_current_new"]
assert s["original"]["legacy"]["missed_heads"]==r["missed_heads"]==list(range(10,66))
assert s["transport"]["total_cases"]==sum(s["transport"]["counts"][k] for k in ("observable","unobservable"))
assert all(row["unique"]==39 and row["remaining"]==0 for row in d["cuts"].values())
assert a["active"]["open"]==a["active"]["close"]==3
assert read("controls")["failed"]==0
ink="#142e47"
slate="#445c73"
green="#007969"
red="#b23b20"
amber="#956000"
blue="#245395"
pale="#e8eff4"
parts=[]


def rect(x,y,w,h,color):
    parts.append(f'<rect x="{x}" y="{y}" width="{w:.3f}" height="{h}" fill="{color}"/>')


def text(x,y,body,size=17,color=ink,bold=False,anchor="start"):
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{700 if bold else 400}" '
                 f'text-anchor="{anchor}" fill="{color}">{escape(str(body))}</text>')


def begin(title,subtitle):
    parts.clear()
    parts.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1060 680" width="1060" height="680" '
                 'role="img" font-family="Segoe UI,Arial,sans-serif">'
                 f'<title>{escape(title)}</title><desc>{escape(subtitle)}</desc>')
    rect(0,0,1060,680,"white")
    text(36,40,"FIREGUARD     /     RESTART STUDY     /     SYNTHETIC ONLY",15,green,True)
    text(36,88,title,32,ink,True)
    text(36,121,subtitle,18,slate)


def write(name):
    image="\n".join(parts+["</svg>"])
    ET.fromstring(image)
    with (out/name).open("x",encoding="utf8") as f:
        f.write(image+"\n")


begin("The first post-boot packet changes the result",
      "130 prior sequence positions, each followed by a 10-sample critical burst at a 2 s cadence.")
for x,c,name in [(40,green,"First delivered reading"),(344,amber,"Later within burst"),(609,red,"Entire burst missed")]:
    rect(x,156,21,14,c)
    text(x+30,169,name,16)
rows=[]
for mode,label in [("legacy","Current"),("ordered","Ordered epoch"),("lease","Confirmed lease")]:
    x=s["original"][mode]
    rows.append((label,"No loss",x["immediate"],x["misses"]))
    x=s["first_packet_lost"][mode]
    rows.append((label,"First lost",x["first_delivered"],x["missed"]))
for i,(mode,loss,instant,miss) in enumerate(rows):
    y=208+i*61
    text(38,y+22,mode,17,ink,True)
    text(204,y+22,loss,16,slate)
    offset=306
    for number,color in ((instant,green),(130-instant-miss,amber),(miss,red)):
        width=number*4.52
        if number:
            rect(offset,y,width,33,color)
            if width>32:
                text(offset+width/2,y+23,number,16,"white",True,"middle")
        offset+=width
    text(1022,y+22,f"{miss} missed",16,red if miss else green,True,"end")
rect(38,581,984,1,pale)
text(38,615,"Without packet 1, the current restart check never sees the reset marker. Only one position responds immediately.",16)
text(38,645,"Candidate results assume a fresh, trusted generation or a completed grant. Transmission loss still delays receipt.",16,slate)
write("burst.svg")

begin("Ordering and freshness are different guarantees",
      "Two separate experiments quantify prior-boot arrivals and the cost of waiting for a grant.")
text(38,177,"Prior-boot arrivals accepted",21,ink,True)
text(38,207,"140,546 total arrivals across 480 traces",16,slate)
for i,(name,count) in enumerate([("Current",n["legacy_accepted_retired"]),
    ("Ordered",n["retired_before_new_epoch_observed"]),("Ideal lease",0)]):
    y=250+i*62
    text(38,y+18,name)
    rect(155,y,260,26,pale)
    rect(155,y,count*260/811,26,red if not i else amber)
    text(468,y+18,count,17,ink,True,"end")
text(38,464,"The ordered gate accepted 144 previous-boot",16)
text(38,490,"readings before it saw a newer epoch, including",16)
text(38,516,"19 critical readings. The ideal lease receives an",16)
text(38,542,"immediate trusted notification at each reset.",16)
rect(503,150,1,406,pale)
text(539,177,"Unbuffered lease handshakes",21,ink,True)
text(539,207,"10,000 synthetic bursts per loss setting",16,slate)
text(539,243,"Loss per leg",15,slate,True)
text(1006,243,"Bursts missed",15,slate,True,"end")
for i,v in enumerate(q["response"]):
    y=260+i*53
    text(539,y+19,f'{v["leg_loss"]:.0%}')
    rect(640,y,250,24,pale)
    rect(640,y,250*v["missed"]/10000,24,blue)
    text(1006,y+19,f'{v["missed"]:,}',17,ink,True,"end")
text(539,544,"Each sample allows one two-leg attempt.",16)
rect(38,581,984,1,pale)
text(38,615,"The left protocol comparison assumes immediate grants. The right model assumes independent losses and no buffering.",16)
text(38,645,"These are controlled stress cases. They do not predict radio loss or field detection rates.",16,slate)
write("tradeoffs.svg")
print("Cross-file checks and two XML parses passed")
