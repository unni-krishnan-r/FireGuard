"""Accessible, self-contained SVG comparisons from local result summaries."""
from html import escape
from pathlib import Path
import json
import sys

folder=Path(sys.argv[1])
def read(key):
    return json.loads((folder/(key+".json")).read_bytes())

teal="#04796e"
navy="#213654"
red="#b33733"
ochre="#995203"

def plot(name,heading,sub,rows,foot):
    def text(x,y,s,size=17,colour=navy,weight=400,align="start"):
        return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                f'fill="{colour}" text-anchor="{align}">{escape(str(s))}</text>')
    h=172+len(rows)*52
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="t d" viewBox="0 0 960 {h}">',
         f'<title id="t">{escape(heading)}</title><desc id="d">{escape(sub+" "+foot)}</desc>',
         '<rect width="100%" height="100%" fill="#f6f8fb"/>',
         '<g font-family="Segoe UI,Arial,sans-serif">',
         text(32,44,heading,26,navy,700),text(32,78,sub,17)]
    maximum=max(x[1] for x in rows)
    for i,(label,v,colour) in enumerate(rows):
        y=104+52*i
        width=500*v/maximum
        svg.extend([text(32,y+20,label),f'<rect x="300" y="{y}" width="500" height="26" fill="#e1e7ef" rx="3"/>',
                    f'<rect x="300" y="{y}" width="{width:.4f}" height="26" fill="{colour}" rx="2"/>',
                    text(922,y+21,f"{v:,}",19,colour,700,"end")])
    svg.extend([text(32,h-27,foot,16),'</g></svg>'])
    with (folder/(name+".svg")).open("x",encoding="utf8") as out:
        out.write("\n".join(svg))

c=read("classify")["counts"]
plot("evidence","Why 250 critical bodies still require review",
     "First unresolved delivery across 480 histories. Each distinct body contributes once.",
     [(label,sum(v for k,v in c.items() if k.startswith(prefix+"_")),colour)
      for prefix,label,colour in [("current","Same boot, newer sample",navy),
             ("retired","Earlier generation",red),("tail","Beyond trace horizon",ochre)]],
     f'{c["passed"]} had a later verified cursor. {c["no_later_head"]} had none. No automatic dispositions.')
c=read("security")["packets"]
plot("radio","Two different instants of freshness",
     "30,000 seeded delay trials. Outcomes are disjoint. Delays are stress inputs, not field estimates.",
     [("No current answer",c["no_longer_latest"],navy),("Expired or replaced",c["expired_or_replaced"],ochre),
      ("Current on receipt*",c["valid_at_response"]-c["old_at_receipt_hidden_change"],teal),
      ("Hidden restart",c["hidden_restart"],red),("Hidden next sample",c["hidden_sample"],red)],
     "*Uses the simulation clock. Red rows passed the proof check before the receiver learned of a change.")
p=read("duration")["hours"]
plot("queue","Full telemetry exceeds the modeled write budget",
     "Outstanding event rows at each checkpoint. One daily six-hour outage and optimistic delivery.",
     [(h+" h   /   "+label,p[h]["projections"][key]["regular"]+p[h]["projections"][key]["priority"],colour)
      for h in ("24","72","168") for key,label,colour in (("1","every sample",red),("30","every 30th",teal))],
     "Common linear scale. Small values are labeled at right. FG3 export remains disabled.")
c=read("reliability")["poll_interval_ms"]
plot("poll","Polling cadence limits delivery throughput",
     "Completed receipts per simulated second over 30 seconds. Worker ceiling of three per second.",
     [(n+" ms owner interval",c[n]["per_second"],teal if int(n)<1000 else ochre)
      for n in ("2000","1000","250","50","10")],
     "Real background worker and SQLite outbox with a virtual clock, immediate mock ACK and a waiting queue.")
