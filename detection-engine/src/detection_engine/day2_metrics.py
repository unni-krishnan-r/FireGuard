"""Paired, run-local Day 02 metrics. See docs/day2-protocol.md."""
from bisect import bisect_left
from collections import Counter

import numpy as np

from .advisory import Advisor
from .corpus import NOTICE
from .day2_timing import inputs
from .evaluation import classification, distribution
from .fusion import Severity
from .monitor import Monitor
from .research import CFG


def episodes(events, times, flags, duration):
    """Rising edges on delivered records; carry the last flag over silence."""
    starts = [t for i, t in enumerate(times) if flags[i] and (not i or not flags[i-1])]
    nuisance = [t for t in starts if not any(a <= t < b for a, b in events)]
    matches = []
    for i, (a, b) in enumerate(events):
        hits = [t for t in starts if a <= t < b]
        left, right = bisect_left(times, a), bisect_left(times, b)
        end = events[i+1][0] if i+1 < len(events) else duration
        active = bool(right and flags[right-1])
        recovery = next((times[j]-b for j in range(right, len(times))
                         if times[j] < end and not flags[j]), None) if active else None
        matches.append(dict(delay_s=hits[0]-a if hits else None,
                            duplicates=max(0, len(hits)-1),
                            preactive=bool(left and flags[left-1]),
                            overlap=any(flags[left:right]), active_at_stop=active,
                            recovery_s=recovery))
    return nuisance, matches


def summarize(runs, model, policies):
    arms = ("rule", "ml", *policies)
    predictions = {arm: [] for arm in arms}
    matches = {arm: {} for arm in arms}
    nuisance = {arm: [] for arm in arms}
    truth = []
    lifecycle, health, diagnostics = Counter(), Counter(), Counter()
    by_family, opens_outside = Counter(), Counter()
    coverage = scheduled = 0
    exposure = 0.
    for run in runs:
        scenario = run["scenario"]
        by_family[scenario] += 1
        events = run["events"]
        scheduled += len(run["rows"])
        exposure += run["duration"] - sum(b-a for a, b in events)
        monitor = Monitor(CFG)
        advisors = {name: Advisor(model, name) for name in policies}
        times, details = [], {}
        flags = {arm: [] for arm in arms}
        current = None
        silent = False
        for item in inputs(run):
            key = item.source, run["room"]
            if item.silent_room:
                if not silent:
                    lifecycle["outages"] += 1
                    lifecycle["active_outages"] += int(current is not None)
                silent = True
                snap = monitor.tick(*key, item.at)
                if monitor.rooms[key].incident != current:
                    raise AssertionError("incident changed during loss")
                if snap:
                    for advisor in advisors.values():
                        advisor.advise(key, snap)
                continue
            snap = monitor.observe(item.event, item.at)
            if not snap:
                raise ValueError("expected ordered observations")
            if silent and current is not None:
                if snap.incident_id != current:
                    raise AssertionError("lost incident on reconnection")
                lifecycle["retained"] += 1
            silent = False
            current = snap.incident_id
            if snap.transition:
                lifecycle[snap.transition.action] += 1
                if snap.transition.action == "open":
                    phase = "inside" if any(a <= item.at < b for a, b in events) else "outside"
                    lifecycle["opens_" + phase] += 1
                    if phase == "outside":
                        opens_outside[scenario] += 1
            health[snap.health] += 1
            diagnostics.update(r for r in snap.reasons if "RAIL" in r or "CONFLICT" in r)
            advice = {k: adv.advise(key, snap) for k, adv in advisors.items()}
            ref = advice["original"]
            if snap.fusion.critical and snap.severity != Severity.CRITICAL:
                raise AssertionError("lost critical evidence")
            if any(adv.failures for adv in advisors.values()) or any(
                    a.score != ref.score or a.ml_review != ref.ml_review or
                    (ref.rule_review and not a.hybrid_review) for a in advice.values()):
                raise AssertionError("model failure, unequal scores or rule veto")
            coverage += int(ref.score is not None)
            truth.append(int(any(a <= item.at < b for a, b in events)))
            times.append(item.at)
            values = dict(rule=ref.rule_review, ml=ref.ml_review,
                          **{k: a.hybrid_review for k, a in advice.items()})
            if any(v and (not flags[k] or not flags[k][-1]) for k, v in values.items()):
                details[item.at] = dict(at=item.at, run=run["run"], scenario=scenario,
                                        health=snap.health, severity=snap.severity,
                                        rule=ref.rule_review, score=ref.score,
                                        baseline_ready=snap.baseline_ready, reasons=snap.reasons,
                                        evidence=[e.rule for e in snap.fusion.evidence],
                                        channels=[s.name for s in snap.fusion.contributors])
            for name in arms:
                flags[name].append(values[name])
        lifecycle["active_end"] += int(current is not None)
        lifecycle["active_loss_at_end"] += int(silent and current is not None)
        for name in arms:
            predictions[name].extend(flags[name])
            starts, event_rows = episodes(events, times, flags[name], run["duration"])
            nuisance[name].extend(details[t] for t in starts)
            for i, row in enumerate(event_rows):
                matches[name][f"{run['run']}/{i}"] = dict(scenario=scenario, **row)
    if lifecycle["active_outages"] != lifecycle["retained"] + lifecycle["active_loss_at_end"]:
        raise AssertionError("outage accounting mismatch")
    hours = exposure / 3600
    metrics = {}
    for name in arms:
        records = classification(np.asarray(truth), np.asarray(predictions[name]))
        (tn, fp), (fn, tp) = records["matrix"]
        records.update(specificity=tn/max(tn+fp, 1), fpr=fp/max(tn+fp, 1), fnr=fn/max(fn+tp, 1))
        rows = list(matches[name].values())
        delays = [r["delay_s"] for r in rows if r["delay_s"] is not None]
        recovery = [r["recovery_s"] for r in rows if r["recovery_s"] is not None]
        active = sum(r["active_at_stop"] for r in rows)
        misses = {k: r for k, r in matches[name].items() if r["delay_s"] is None}
        lost = [k for k in misses if matches["original"][k]["delay_s"] is not None]
        gained = [k for k, r in matches[name].items() if k not in misses
                  and matches["original"][k]["delay_s"] is None]
        metrics[name] = dict(
            records=records, events=len(rows), detected=len(delays), missed=len(misses),
            lost_vs_original=lost, gained_vs_original=gained,
            duplicates=sum(r["duplicates"] for r in rows), delay_s=distribution(delays),
            missed_with_overlap=sum(r["overlap"] for r in misses.values()),
            nuisance=len(nuisance[name]), nuisance_per_negative_hour=len(nuisance[name])/hours,
            nuisance_by_family=Counter(n["scenario"] for n in nuisance[name]),
            missed_by_family=Counter(r["scenario"] for r in misses.values()),
            active_at_stop=active, recovery_s=distribution(recovery), censored=active-len(recovery),
            event_details=matches[name], nuisance_details=nuisance[name])
    return dict(notice=NOTICE, scheduled=scheduled, delivered=len(truth), positives=sum(truth),
                runs=by_family.total(), families=by_family, eligible=coverage,
                nonhazard_hours=hours, monitor=lifecycle, opens_outside_by_family=opens_outside,
                health=health, diagnostics=diagnostics,
                arms=metrics)


def choose(results):
    """Apply development and validation gates before comparing validation costs."""
    gates = {}
    for name in ("persistent", "corroborated"):
        checks = {}
        for split in ("development", "validation"):
            arms = results[split]["arms"]
            ref, candidate = arms["original"], arms[name]
            checks[split] = dict(
                preserved=not candidate["lost_vs_original"],
                nuisance=candidate["nuisance"] < ref["nuisance"],
                median=candidate["delay_s"]["p50"] <= ref["delay_s"]["p50"]+2.5,
                tail=candidate["delay_s"]["p95"] <= ref["delay_s"]["p95"]+5)
        gates[name] = checks

    def cost(name):
        arm = results["validation"]["arms"][name]
        return arm["nuisance"], arm["duplicates"], arm["delay_s"]["p50"], name

    passed = [k for k, v in gates.items() if all(all(check.values()) for check in v.values())]
    return min(passed, key=cost, default="original"), gates
