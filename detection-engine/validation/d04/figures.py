"""Draw publication-friendly SVG from local aggregate results, with consistency checks."""
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

root=Path(sys.argv[1])
def read(name):
    return json.loads((root/(name+".json")).read_text(encoding="utf8"))

sim,perf,restart,paired=map(read,["simulation","performance","restart","paired"])
assert paired["input_hash_match"]
c=sim["counts"]
assert c["rows"]+c["ignored"]==c["delivered"]
assert c["opens"]-c["closes"]==c["active_end"]
for arm,metric in sim["rows_any"].items():
    assert sum(metric[k] for k in ("tp","tn","fp","fn"))==c["rows"]
    assert sum(paired["delay_bands"][arm].values())==c["events"]
    assert paired["delay_bands"][arm]["miss"]+c[arm+"_matched"]==c["events"]
for name in ("bound","loss"):
    p=perf["profiles"][name]
    assert sum(p["receipts"].values())==p["counters"]["envelopes"]==p["projection"]["events"]

ink="#102942"
muted="#435c71"
blue="#2457a4"
teal="#007d70"
orange="#aa4218"
parts=[]
def bar(x,y,w,h,fill):
    parts.append(f'<rect x="{x}" y="{y}" width="{w:.2f}" height="{h}" fill="{fill}"/>')
def label(x,y,value,size=16,color=ink,weight=400,anchor="start"):
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                 f'fill="{color}" text-anchor="{anchor}">{escape(str(value))}</text>')
def begin(title,subtitle,height):
    parts.clear()
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 {height}" '
                 f'width="1080" height="{height}" role="img" font-family="Segoe UI,Arial,sans-serif">'
                 f'<title>{escape(title)}</title><desc>{escape(subtitle)}</desc>')
    bar(0,0,1080,height,"#ffffff")
    label(38,38,"FIREGUARD    /    D04    /    SYNTHETIC VALIDATION",14,teal,700)
    label(38,83,title,30,ink,700)
    label(38,117,subtitle,17,muted)
def save(name):
    svg="\n".join(parts+["</svg>"])
    ET.fromstring(svg)
    with (root/(name+".svg")).open("x",encoding="utf8") as f:
        f.write(svg+"\n")

begin("Where additional review helps and where it adds noise",
      "Each row covers 240 room streams. Repeated fire has 480 intervals. A new review must start inside the interval.",900)
for x,color,title in [(40,blue,"Rule review"),(230,teal,"Hybrid review")]:
    bar(x,143,24,10,color)
    label(x+34,154,title,16,ink,600)
for x,title in [(40,"Hazard intervals matched"),(575,"Negative streams with a flag")]:
    label(x,200,title,21,ink,700)
    label(x,224,"Higher means more detections" if x==40 else "Higher means more review burden",15,muted)
names=["rapid","gradual","gap","late","reverse","noisy","hot_shift","repeated","weak","gas","single","invalid","missing","blackout"]
other=["normal","optical_rail","drift","steam","cooking","transient","gas_rail"]
titles={"hot_shift":"Hot baseline","gap":"20 s loss","late":"Late packets","single":"Heat only",
    "invalid":"Invalid RH","missing":"Gas remains","blackout":"Full outage","reverse":"Optical reversed",
    "gas":"Gas only","optical_rail":"Optical rail","gas_rail":"Gas rail"}
for col,items in enumerate((names,other)):
    for i,name in enumerate(items):
        row=sim["by_family"][name]
        x=575 if col else 40
        y=248+i*40
        label(x,y+16,titles.get(name,name.title()),16)
        for index,(arm,color) in enumerate((("rule",blue),("hybrid",teal))):
            ratio=row.get(arm+("_negative_alert" if col else "_matched"),0)/(row["streams"] if col else row["events"])
            yy=y+index*13
            bar(x+147,yy,223,9,"#e6edf4")
            bar(x+147,yy,223*ratio,9,color)
            label(x+431,yy+9,f"{ratio:.1%}",13,color,600,"end")
bar(570,550,470,197,"#eff5f8")
for i,(desc,val) in enumerate([("Net additional matched intervals",c["hybrid_matched"]-c["rule_matched"]),
    ("Extra negative streams flagged",c["hybrid_negative_alert"]-c["rule_negative_alert"])]):
    label(592,584+i*85,desc,17,muted)
    label(592,625+i*85,f"+{val}",32,ink,700)
label(40,847,"Gas rail is a fault challenge. A critical override here is intentional. WATCH alone does not count as rule review.",16,muted)
label(40,874,"The scenarios are deliberately balanced by family and do not estimate real-world incidence or alarm accuracy.",16,muted)
save("outcomes")

begin("Restart ambiguity can hide an entire short excursion",
      "The synthetic node resets to sequence 1 after silence. The first ten new samples report 66 °C, two seconds apart.",775)
label(40,161,"First accepted critical reading after reset",21,ink,700)
for x,txt,color in [(40,"Delayed",blue),(284,"Missed all 10 readings",orange),(673,"Immediate",teal)]:
    label(x,199,txt,17,color,600)
misses=set(restart["missed_heads"])
for i in range(1,131):
    color=orange if i in misses else (blue if i<min(misses) else teal)
    bar(40+7.65*(i-1),215,7.25,42,color)
for i in (1,10,30,50,65,80,100,130):
    label(43+7.65*(i-1),281,i,15,muted,400,"middle")
label(535,311,"Last accepted sequence before reset",16,muted,400,"middle")
label(40,350,"Heads 10–65 missed the whole burst. The sweep is a boundary test, not a probability estimate.",17,orange,600)
bar(40,382,1000,1,"#cbd7e2")
label(40,429,"Review delay across 3,600 scripted intervals",21,ink,700)
bands=["0-4","4-10","10-20",">20","miss"]
colors=[teal,blue,"#665196","#a56d08",orange]
for i,name in enumerate(["0–4 s",">4–10 s",">10–20 s",">20 s","Missed"]):
    x=40+185*i
    bar(x,461,20,12,colors[i])
    label(x+30,473,name,16,muted)
for i,arm in enumerate(("rule","hybrid","ml")):
    label(40,527+i*59,{"rule":"Rules","hybrid":"Hybrid","ml":"ML alone"}[arm],17,ink,600)
    x=152
    for band,color in zip(bands,colors):
        value=paired["delay_bands"][arm].get(band,0)
        w=882*value/c["events"]
        bar(x,504+i*59,w,34,color)
        if w>42:
            label(x+w/2,527+i*59,value,15,"white",600,"middle")
        x+=w
label(40,711,"Each bar includes complete outages and missed starts. Narrow segments may omit labels. Counts are in paired.json.",16,muted)
label(40,742,"The reboot sweep and the multi-room review comparison are separate experiments.",16,muted)
save("timing")
print("Two SVG figures and aggregate checks passed")
