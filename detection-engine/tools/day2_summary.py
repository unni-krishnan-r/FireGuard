"""Summarize locked results without rerunning any detector."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from detection_engine.corpus import NOTICE, digest, save


def checked(path, expected):
    if digest(path) != expected:
        raise ValueError(f"hash mismatch for {path.name}")
    return json.loads(path.read_text(encoding="utf8"))


def paired(arms, selected, members):
    baseline, candidate = arms["original"], arms[selected]
    before, after = [Counter(row["run"] for row in arm["nuisance_details"])
                     for arm in (baseline, candidate)]
    changes = defaultdict(list)
    for member in members:
        run = member["run"]
        changes[member["scenario"]].append(after[run]-before[run])
    # Paired whole-run draws within families, retaining zero-start runs.
    rng = np.random.default_rng(2046)
    totals = np.zeros(10000, dtype=int)
    for values in changes.values():
        totals += rng.choice(values, (len(totals), len(values))).sum(axis=1)
    delays = {}
    for key, row in candidate["event_details"].items():
        ref = baseline["event_details"][key]["delay_s"]
        if ref is not None and row["delay_s"] is not None:
            delays[key] = row["delay_s"]-ref
    return dict(nuisance_change=sum(after.values())-sum(before.values()),
                nuisance_change_bootstrap95=np.percentile(totals, [2.5, 97.5]).tolist(),
                common_events=len(delays), later=sum(v > 0 for v in delays.values()),
                earlier=sum(v < 0 for v in delays.values()),
                median_change_s=float(np.median(list(delays.values()))),
                maximum_change_s=max(delays.values()), worst_event=max(delays, key=delays.get))


def chart(results, selected):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="356" viewBox="0 0 960 356">',
           '<title>Day 02 paired hybrid review trade-offs</title>',
           '<rect width="960" height="356" rx="12" fill="#112436"/>',
           '<g fill="#f1f5f9" font-family="Segoe UI, sans-serif" font-size="16">',
           '<text x="28" y="38" font-size="24">Hybrid review on the same scripted events</text>',
           '<text x="28" y="66" fill="#ffcf89">' + NOTICE + '</text>']
    panels = [(200, "Nuisance starts", lambda a: a["nuisance"]),
              (452, "Median delay (s)", lambda a: round(a["delay_s"]["p50"], 2)),
              (704, "Matched events", lambda a: a["detected"])]
    for x, label, value in panels:
        svg.append(f'<text x="{x}" y="105">{label}</text>')
        scale = max(value(results[s]["arms"][k]) for s in ("final", "shift")
                    for k in ("original", selected))
        for i, split in enumerate(("final", "shift")):
            for j, name in enumerate(("original", selected)):
                y = 140 + 86*i + j*32
                arm = results[split]["arms"][name]
                v = value(arm)
                color = ("#8dbaef", "#67dfc7")[j]
                if x == 200:
                    svg.append(f'<text x="28" y="{y}">{split.title()} / {name}</text>')
                text = f'{v}/{arm["events"]}' if x == 704 else str(v)
                svg.append(f'<rect x="{x}" y="{y-13}" width="{152*v/scale:.1f}" height="15" '
                           f'fill="{color}"/><text x="{x+162}" y="{y}">{text}</text>')
    svg.append('<text x="28" y="314">Bars start at zero. Delay uses matched starts only.</text>'
               '<text x="28" y="338">A review already active before onset does not earn a match.</text></g></svg>')
    return "\n".join(svg)


def export(root, out):
    hashes = json.loads((root/"paired.json").read_text())
    decision = checked(root/"selection.json", hashes["selection"])
    manifest = checked(root/"data/manifest.json", decision["identity"]["manifest"])
    selected = decision["selected"]
    results = {}
    for split, sha in (decision["results"] | hashes["results"]).items():
        data = checked(root/f"{split}.json", sha)
        group = manifest["groups"][split]
        if split in hashes["results"]:
            data["paired"] = paired(data["arms"], selected, group["members"])
            print(split, data["paired"])
        for arm in data["arms"].values():
            if sum(map(sum, arm["records"]["matrix"])) != group["delivered"]:
                raise ValueError("incomplete matrix")
            if arm["events"] != group["events"] or len(arm["event_details"]) != arm["events"]:
                raise ValueError("incomplete event accounting")
            arm["preactive_misses"] = sum(r["preactive"] and r["delay_s"] is None
                                          for r in arm.pop("event_details").values())
            arm["unready_starts"] = sum(not r["baseline_ready"] for r in arm.pop("nuisance_details"))
        results[split] = data
        group.pop("members")
    out.mkdir(parents=True, exist_ok=True)
    save(out/"day2-results.json", dict(notice=NOTICE, manifest=manifest, decision=decision,
                                       hashes=hashes, results=results))
    with (out/"day2-review.svg").open("x", encoding="utf8", newline="\n") as f:
        f.write(chart(results, selected))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=NOTICE)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    export(args.root, args.out)
