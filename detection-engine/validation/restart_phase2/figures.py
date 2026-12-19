"""Cross-check aggregates, then generate accessible SVGs in a new output folder."""
from pathlib import Path
import json
import sys
from xml.etree import ElementTree as ET

root=Path(sys.argv[1])


def data(name):
    return json.loads((root/(name+".json")).read_bytes())


def chart(filename,title,subtitle,sections,footer):
    svg=ET.Element("svg",xmlns="http://www.w3.org/2000/svg",width="1040",height="638",
                   viewBox="0 0 1040 638",role="img")
    ET.SubElement(svg,"title").text=title
    ET.SubElement(svg,"desc").text=subtitle+" "+footer
    def rect(x,y,w,h,fill):
        ET.SubElement(svg,"rect",x=str(x),y=str(y),width=str(w),height=str(h),fill=fill)
    def text(x,y,string,size=17,color="#18354b",weight="400",anchor="start"):
        props={"font-family":"Segoe UI,Arial,sans-serif","font-size":str(size),
               "font-weight":weight,"text-anchor":anchor}
        ET.SubElement(svg,"text",x=str(x),y=str(y),fill=color,**props).text=string
    rect(0,0,1040,638,"#f5f8fb")
    text(40,43,"FIREGUARD    /    FG3    /    OFFLINE VALIDATION",15,"#006f62","700")
    text(40,90,title,32,weight="700")
    text(40,124,subtitle,17)
    for j,(heading,values,limit) in enumerate(sections):
        top=153+205*j
        rect(35,top,970,191,"white")
        text(56,top+35,heading,20,weight="700")
        for i,(name,number) in enumerate(values):
            y=top+57+42*i
            color=("#ab4734","#326795","#007669")[i]
            text(57,y+18,name)
            rect(328,y,540,24,"#e6edf3")
            rect(328,y,round(540*number/limit,2),24,color)
            text(978,y+19,f"{number:,}",19,color,"700","end")
    text(41,602,footer,16)
    raw=ET.tostring(svg,encoding="utf-8")
    ET.fromstring(raw)
    with (root/(filename+".svg")).open("xb") as f:
        f.write(raw)


old=data("reproduced/sweep")
new=data("final/scenarios")
replay=data("proof_replay/replay")["counts"]
baseline=data("reproduced/properties")["counts"]
transport=data("final/transport")
assert replay["critical_arrivals"]==replay["journal_occurrences"]==21721
assert replay["old_advancing_retired"]==baseline["retired_before_new_epoch_observed"]
assert not transport["verified_retired"] and data("independent")["matched_counts"]==11
old0=old["original"]
old1=old["first_packet_lost"]
chart("bursts","Whole critical bursts missed","Each arm tests the same 130 restart positions. Lower is better.",[
    ("All ten critical samples delivered",[
        ("Original firmware path",old0["legacy"]["misses"]),
        ("Ordered prototype",old0["ordered"]["misses"]),
        ("FG3 with timely proof",new["original"]["misses"])],130),
    ("First critical packet lost, nine delivered",[
        ("Original firmware path",old1["legacy"]["missed"]),
        ("Ordered prototype",old1["ordered"]["missed"]),
        ("FG3 with timely proof",new["first_loss"]["misses"])],130)],
    "Without any proof, FG3 journaled ten critical arrivals in a separate burst and confirmed none.")
chart("freshness","Which earlier-boot readings reached detection?",
    "480 original schedules, 140,546 arrivals. FG3 assumes a compliant latest-only responder.",[
    ("All earlier-boot readings admitted",[
        ("Existing tracker",baseline["legacy_accepted_retired"]),
        ("Ordered prototype",baseline["retired_before_new_epoch_observed"]),
        ("FG3 at proof time",replay["verified_retired"])],850),
    ("Current advancing critical observations evaluated under each policy",[
        ("Existing tracker",baseline["critical_current_new"]-baseline["legacy_current_critical_ignored"]),
        ("Ordered prototype",baseline["critical_current_new"]),
        ("FG3 at proof time",replay["critical_verified"])],15500)],
    "222 advancing critical readings had already been superseded at the node. FG3 preserved their evidence.")
print("Cross-file checks and both XML parses passed")
