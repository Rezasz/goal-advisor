#!/usr/bin/env python3
"""Render a goal-advisor snapshot (JSON, schema 2) as the chat report (Markdown) or a
self-contained HTML report.

  python3 render_report.py SNAPSHOT.json --format md  --history .goal-advisor/history [--latest]
  python3 render_report.py SNAPSHOT.json --format html --history .goal-advisor/history [--out FILE]

--history DIR   earlier *.json snapshots in DIR give the "since last audit" section and trends.
--latest        also write .goal-advisor/latest.json, a small stable summary for local tools.
Stdlib only, Python 3.8+. Every string is passed through a secret scrub before rendering.
"""
import argparse
import glob
import html
import json
import os
import re
import sys
from datetime import datetime

VERSION = "3.0.0"

CRITERIA_STATUSES = ["VERIFIED", "PARTIAL", "MISSING", "FAILING", "UNVERIFIED"]
GOAL_STATUSES = ["achieved", "active", "planned", "deferred", "dropped"]
PRIORITIES = ["P0", "P1", "P2"]
LABELS = ["CORE", "SUPPORT", "DRIFT", "UNRESOLVED"]
e = html.escape

# ------------------------------------------------------------------ secret scrub
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\b(?:sk|pk|rk)[-_](?:live|test|proj)?[-_]?[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)([A-Za-z0-9_.\-]*(?:api[_-]?key|secret|token|password|passwd|private[_-]?key|credential)s?)(\s*[:=]+\s*[\"']?)([^\s\"',;]{4,})"),
    re.compile(r"\b[A-Fa-f0-9]{40,}\b"),
]


def scrub_text(s):
    s = SECRET_PATTERNS[0].sub("[redacted private key]", s)
    for p in SECRET_PATTERNS[1:6] + SECRET_PATTERNS[7:]:
        s = p.sub("[redacted]", s)
    s = SECRET_PATTERNS[6].sub(lambda m: m.group(1) + m.group(2) + "[redacted]", s)
    return s


def scrub(obj):
    if isinstance(obj, str):
        return scrub_text(obj)
    if isinstance(obj, list):
        return [scrub(x) for x in obj]
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items()}
    return obj


# ------------------------------------------------------------------ loading
def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_ts(v):
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


def load_history(history_dir, current, current_path):
    if not history_dir or not os.path.isdir(history_dir):
        return []
    cur_ts = parse_ts(current.get("generated_at"))
    out = []
    for p in glob.glob(os.path.join(history_dir, "*.json")):
        if os.path.abspath(p) == os.path.abspath(current_path):
            continue
        try:
            s = load_json(p)
        except (OSError, ValueError):
            print("warning: skipping unreadable snapshot %s" % p, file=sys.stderr)
            continue
        ts = parse_ts(s.get("generated_at"))
        if ts is None or (cur_ts is not None and ts >= cur_ts):
            continue
        out.append((ts, scrub(s)))
    out.sort(key=lambda t: t[0])
    return [s for _, s in out]


def validate(snap):
    for k in ("generated_at", "project", "mode", "goal", "alignment", "recommendation"):
        if k not in snap:
            print("warning: snapshot missing key %r" % k, file=sys.stderr)
    for g in snap.get("goals", []):
        if g.get("status") not in GOAL_STATUSES:
            print("warning: goal %s has non-standard status %r" % (g.get("id"), g.get("status")), file=sys.stderr)
    for c in snap.get("criteria", []):
        if c.get("status") not in CRITERIA_STATUSES:
            print("warning: criterion %s has non-standard status %r" % (c.get("id"), c.get("status")), file=sys.stderr)
    for f in snap.get("findings", []):
        if f.get("label") not in LABELS:
            print("warning: finding %s has non-standard label %r" % (f.get("component"), f.get("label")), file=sys.stderr)
    if "wbs" in snap:
        print("warning: 'wbs' is not part of schema 2 and is ignored; task status lives in HANDOFF.md", file=sys.stderr)


# ------------------------------------------------------------------ metrics and deltas
def count_by(items, key, order):
    d = {k: 0 for k in order}
    for it in items:
        d[it.get(key)] = d.get(it.get(key), 0) + 1
    return d


def goal_rows(snap):
    by_id = {c.get("id"): c for c in snap.get("criteria", [])}
    rows = []
    for g in sorted(snap.get("goals", []), key=lambda x: str(x.get("id", ""))):
        cs = [by_id[i] for i in (g.get("criteria") or []) if i in by_id]
        if not g.get("criteria"):
            cs = [c for c in snap.get("criteria", []) if c.get("goal") == g.get("id")]
        rows.append((g, sum(1 for c in cs if c.get("status") == "VERIFIED"), len(cs)))
    return rows


def summary(snap):
    crit = snap.get("criteria", [])
    fnd = snap.get("findings", [])
    return {
        "criteria": count_by(crit, "status", CRITERIA_STATUSES), "criteria_total": len(crit),
        "labels": count_by(fnd, "label", LABELS), "priorities": count_by(fnd, "priority", PRIORITIES),
        "goals": count_by(snap.get("goals", []), "status", GOAL_STATUSES), "goals_total": len(snap.get("goals", [])),
    }


def transition(old, new):
    if old is None:
        return "added as %s" % new
    if new is None:
        return "removed (was %s)" % old
    return "%s → %s" % (old, new)


def deltas(cur, prev):
    if not prev:
        return None
    d = {"previous_at": prev.get("generated_at"), "goals": [], "criteria": [], "new": [], "resolved": []}
    for key, name in (("goals", "goals"), ("criteria", "criteria")):
        po = {x.get("id"): x for x in prev.get(key, [])}
        for x in cur.get(key, []):
            o = po.get(x.get("id"))
            if o is None:
                d[name].append((x.get("id"), None, x.get("status")))
            elif o.get("status") != x.get("status"):
                d[name].append((x.get("id"), o.get("status"), x.get("status")))
        ids = {x.get("id") for x in cur.get(key, [])}
        d[name] += [(i, po[i].get("status"), None) for i in po if i not in ids]
    k = lambda f: (f.get("component", ""), f.get("label", ""))
    pf = {k(f): f for f in prev.get("findings", []) if f.get("label") in ("DRIFT", "UNRESOLVED")}
    cf = {k(f): f for f in cur.get("findings", []) if f.get("label") in ("DRIFT", "UNRESOLVED")}
    d["new"] = [cf[x] for x in cf if x not in pf]
    d["resolved"] = [pf[x] for x in pf if x not in cf]
    sc, sp = summary(cur), summary(prev)
    d["counts"] = {
        "verified": (sp["criteria"]["VERIFIED"], sc["criteria"]["VERIFIED"]),
        "total": (sp["criteria_total"], sc["criteria_total"]),
        "achieved": (sp["goals"]["achieved"], sc["goals"]["achieved"]),
        "drift": (sp["labels"]["DRIFT"], sc["labels"]["DRIFT"]),
        "p0": (sp["priorities"]["P0"], sc["priorities"]["P0"]),
    }
    d["changed"] = bool(d["goals"] or d["criteria"] or d["new"] or d["resolved"])
    return d


def trend_rows(history, cur):
    rows = []
    for s in list(history) + [cur]:
        sm = summary(s)
        rows.append({"label": str(s.get("generated_at", ""))[:10], "verified": sm["criteria"]["VERIFIED"],
                     "total": sm["criteria_total"], "drift": sm["labels"]["DRIFT"], "p0": sm["priorities"]["P0"]})
    return rows


def sorted_findings(fs):
    return sorted(fs, key=lambda x: (PRIORITIES.index(x["priority"]) if x.get("priority") in PRIORITIES else 9, x.get("component", "")))


# ------------------------------------------------------------------ markdown
def md_cell(v):
    return str("" if v is None else v).replace("|", "\\|").replace("\n", " ")


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(md_cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def render_md(snap, prev, history):
    sm = summary(snap)
    goal, al = snap.get("goal", {}), snap.get("alignment", {})
    L = ["# Goal Advisor Report: %s" % snap.get("project", ""), "",
         "Generated %s · mode `%s` · scope: %s" % (snap.get("generated_at", ""), snap.get("mode", ""), snap.get("review_scope", "n/a")), "",
         "## Recommendation", snap.get("recommendation", ""),
         "Alignment: **%s**. Confidence: %s%s." % (al.get("verdict", "undetermined"), al.get("confidence", "unknown"), (" — " + al["reason"]) if al.get("reason") else ""), "",
         "## Current target", "- Outcome: %s" % goal.get("outcome", "")]
    if goal.get("milestone"):
        L.append("- Milestone: %s" % goal["milestone"])
    L.append("- Source / revision: %s / %s" % (goal.get("source", ""), goal.get("revision", "")))
    for p in goal.get("pivots") or []:
        L.append("- Pivot %s (%s): %s%s" % (p.get("revision", ""), p.get("date", "unknown"), p.get("decision", ""), (" — continuing obligations: " + p["obligations"]) if p.get("obligations") else ""))
    if goal.get("record_status"):
        L.append("- Goal record: %s" % goal["record_status"])
    L.append("")
    rows = goal_rows(snap)
    if rows:
        g = sm["goals"]
        L += ["## Goals", "%d of %d goals achieved; %d active; %d planned; %d deferred; %d dropped." % (g["achieved"], sm["goals_total"], g["active"], g["planned"], g["deferred"], g["dropped"]), "",
              md_table(["ID", "Goal", "Status", "Criteria verified", "Note"], [(gl.get("id", ""), gl.get("title", ""), gl.get("status", ""), ("%d / %d" % (v, n)) if n else "—", gl.get("note", "")) for gl, v, n in rows]), ""]
    if snap.get("actual_direction"):
        L += ["## Actual direction", snap["actual_direction"], ""]
    crit = sorted(snap.get("criteria", []), key=lambda x: str(x.get("id", "")))
    if crit:
        c = sm["criteria"]
        L += ["## Acceptance coverage and readiness", "%d of %d criteria verified; %d partial; %d missing; %d failing; %d unverified." % (c["VERIFIED"], sm["criteria_total"], c["PARTIAL"], c["MISSING"], c["FAILING"], c["UNVERIFIED"])]
        if snap.get("readiness"):
            L.append(snap["readiness"])
        L += ["", md_table(["Goal", "Criterion", "Status", "Evidence / remaining work", "Blocker", "Tasks"],
                           [(x.get("goal", ""), "%s: %s" % (x.get("id", ""), x.get("requirement", "")), x.get("status", ""), x.get("evidence", ""), x.get("blocker", ""), ", ".join(x.get("tasks") or [])) for x in crit]), ""]
    d = deltas(snap, prev)
    if d:
        c = d["counts"]
        L += ["## Since the previous audit (%s)" % str(d["previous_at"])[:16],
              "- Criteria verified: %d → %d (of %d → %d) · goals achieved: %d → %d · drift findings: %d → %d · P0: %d → %d" % (c["verified"] + c["total"] + c["achieved"] + c["drift"] + c["p0"])]
        L += ["- %s: %s" % (i, transition(o, n)) for i, o, n in d["goals"] + d["criteria"]]
        L += ["- Resolved: %s (%s)" % (f.get("component", ""), f.get("label", "")) for f in d["resolved"]]
        L += ["- New: %s (%s%s)" % (f.get("component", ""), f.get("label", ""), (", " + f["tag"]) if f.get("tag") else "") for f in d["new"]]
        if not d["changed"]:
            L.append("- No status changes.")
        L.append("")
    elif not history and snap.get("mode") != "quick":
        L += ["## Since the previous audit", "First snapshot — baseline.", ""]
    L.append("## Complexity findings")
    fs = snap.get("findings", [])
    if fs:
        L += [md_table(["Priority / label", "Component", "Evidence and current purpose", "Carry / removal cost and risk", "Remedy / verification"],
                       [("%s / %s%s" % (f.get("priority", ""), f.get("label", ""), (": " + f["tag"]) if f.get("tag") else ""), f.get("component", ""), "%s (confidence: %s)" % (f.get("evidence", ""), f.get("confidence", "")), f.get("cost", ""), "%s — check: %s" % (f.get("remedy", ""), f.get("verification", ""))) for f in sorted_findings(fs)])]
    else:
        L.append("No confirmed drift in the reviewed scope.")
    L.append("")
    m = snap.get("metrics") or {}
    if m.get("loc"):
        lo = m["loc"]
        L += ["## Measurements", "Lines per source file (%d files, bound %d): p50 %s · p90 %s · max %s · %d over the bound." % (lo.get("files", 0), lo.get("threshold", 0), lo.get("p50"), lo.get("p90"), lo.get("max"), lo.get("over_threshold", 0))]
        if lo.get("largest"):
            L.append("Largest: " + ", ".join("%s (%s)" % (x.get("path"), x.get("lines")) for x in lo["largest"]))
        dp = m.get("dependencies") or {}
        if dp:
            L.append("Dependencies since %s: %d total, added %s, removed %s." % (dp.get("since", "goal revision"), dp.get("total", 0), ", ".join(dp.get("added") or []) or "none", ", ".join(dp.get("removed") or []) or "none"))
        if m.get("commits_since") is not None:
            L.append("Commits since the goal revision: %s." % m["commits_since"])
        L.append("")
    steps = snap.get("next_steps", [])
    if steps:
        L.append("## Next steps")
        L += ["%d. [%s] %s%s — check: %s" % (i, s.get("priority", ""), s.get("action", ""), (" (after %s)" % s["depends_on"]) if s.get("depends_on") else "", s.get("check", "")) for i, s in enumerate(steps, 1)]
        L.append("")
    if snap.get("guardrails"):
        L += ["## Guardrails"] + ["- %s" % g for g in snap["guardrails"]] + [""]
    h = snap.get("handoff") or {}
    if h.get("needs_you") or h.get("follow_ups"):
        L.append("## Routed to HANDOFF.md")
        if h.get("needs_you"):
            L += ["Needs you:"] + [x if x.startswith("- ") else "- " + x for x in h["needs_you"]]
        if h.get("follow_ups"):
            L += ["Follow-ups:"] + [x if x.startswith("- ") else "- " + x for x in h["follow_ups"]]
        L.append("")
    cov = snap.get("coverage") or {}
    if cov:
        L += ["## Coverage and limitations"] + ["- %s: %s" % (k.replace("_", " ").capitalize(), cov[k]) for k in ("reviewed", "unreviewed", "unrun_checks", "assumptions") if cov.get(k)] + [""]
    L.append("goal-advisor v%s" % VERSION)
    return "\n".join(L).rstrip() + "\n"


# ------------------------------------------------------------------ html
CSS = """
:root{--bg:#fff;--fg:#1a1a1a;--muted:#5b6470;--line:#e3e6ea;--card:#f7f8fa;--accent:#2563eb;--ok:#15803d;--okbg:#dcfce7;--warn:#b45309;--warnbg:#fef3c7;--bad:#b91c1c;--badbg:#fee2e2;--gray:#4b5563;--graybg:#e5e7eb;--info:#1d4ed8;--infobg:#dbeafe}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0f1115;--fg:#e6e8eb;--muted:#9aa3ad;--line:#262b33;--card:#171a20;--accent:#60a5fa;--ok:#4ade80;--okbg:#14321f;--warn:#fbbf24;--warnbg:#3b2a08;--bad:#f87171;--badbg:#3f1515;--gray:#cbd5e1;--graybg:#2a303a;--info:#93c5fd;--infobg:#172554}}
:root[data-theme="dark"]{--bg:#0f1115;--fg:#e6e8eb;--muted:#9aa3ad;--line:#262b33;--card:#171a20;--accent:#60a5fa;--ok:#4ade80;--okbg:#14321f;--warn:#fbbf24;--warnbg:#3b2a08;--bad:#f87171;--badbg:#3f1515;--gray:#cbd5e1;--graybg:#2a303a;--info:#93c5fd;--infobg:#172554}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;padding:24px 16px 32px}
main{max-width:1100px;margin:0 auto}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:28px 0 10px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.meta{color:var(--muted);font-size:13px}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:12px 0}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}.ok{background:var(--okbg);color:var(--ok)}.warn{background:var(--warnbg);color:var(--warn)}.bad{background:var(--badbg);color:var(--bad)}.gray{background:var(--graybg);color:var(--gray)}.info{background:var(--infobg);color:var(--info)}
.bar{height:12px;background:var(--graybg);border-radius:6px;overflow:hidden;display:flex;margin:8px 0}.bar span{display:block;height:100%}.legend{font-size:12px;color:var(--muted)}.legend b{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px;vertical-align:middle}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px}table{border-collapse:collapse;width:100%;font-size:13.5px}th,td{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}th{background:var(--card);font-weight:600}tr:last-child td{border-bottom:none}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}.kpi{font-size:24px;font-weight:700}.kpi small{font-size:13px;font-weight:400;color:var(--muted)}
svg{max-width:100%;height:auto}.ev{color:var(--muted);font-size:12.5px}.up{color:var(--ok)}.down{color:var(--bad)}.delta{color:var(--muted)}code{background:var(--card);padding:1px 5px;border-radius:4px;font-size:13px}ol li,ul li{margin:4px 0}
"""
BADGE = {"VERIFIED": "ok", "PARTIAL": "warn", "MISSING": "bad", "FAILING": "bad", "UNVERIFIED": "gray", "achieved": "ok", "active": "info", "planned": "gray", "deferred": "warn", "dropped": "gray",
         "aligned": "ok", "mixed": "warn", "diverging": "bad", "undetermined": "gray", "P0": "bad", "P1": "warn", "P2": "gray", "CORE": "ok", "SUPPORT": "info", "DRIFT": "bad", "UNRESOLVED": "gray"}
CRIT_COLORS = {"VERIFIED": "var(--ok)", "PARTIAL": "var(--warn)", "MISSING": "var(--bad)", "FAILING": "#7f1d1d", "UNVERIFIED": "var(--gray)"}


def badge(s):
    return '<span class="badge %s">%s</span>' % (BADGE.get(s, "gray"), e(str(s)))


def stacked_bar(counts, order, colors, total):
    if not total:
        return ""
    parts = "".join('<span style="width:%.2f%%;background:%s" title="%s: %d"></span>' % (100.0 * counts[k] / total, colors[k], e(k), counts[k]) for k in order if counts.get(k))
    legend = "".join('<b style="background:%s"></b>%s %d' % (colors[k], e(k), counts.get(k, 0)) for k in order)
    return '<div class="bar">%s</div><div class="legend">%s</div>' % (parts, legend)


def svg_lines(rows, series, title, width=560, height=170):
    pts = [r for r in rows if any(r.get(k) is not None for k, _, _ in series)]
    if len(pts) < 2:
        return '<div class="meta">%s — trend appears after two or more snapshots.</div>' % e(title)
    pl, pr, pt, pb = 36, 12, 24, 28
    vmax = max([r.get(k) for r in pts for k, _, _ in series if r.get(k) is not None] + [1])
    n = len(pts)
    x = lambda i: pl + (width - pl - pr) * i / (n - 1)
    y = lambda v: pt + (height - pt - pb) * (1 - v / float(vmax))
    out = ['<svg viewBox="0 0 %d %d" role="img" aria-label="%s">' % (width, height, e(title)), '<text x="%d" y="14" font-size="13" font-weight="600" fill="var(--fg)">%s</text>' % (pl, e(title))]
    for g in range(5):
        v = vmax * g / 4.0
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--line)"/><text x="%d" y="%.1f" font-size="10" fill="var(--muted)" text-anchor="end">%g</text>' % (pl, y(v), width - pr, y(v), pl - 6, y(v) + 3, round(v, 1)))
    for i, r in enumerate(pts):
        if i in (0, n - 1) or n <= 6:
            out.append('<text x="%.1f" y="%d" font-size="10" fill="var(--muted)" text-anchor="middle">%s</text>' % (x(i), height - 8, e(r["label"])))
    for k, label, color in series:
        path = []
        for i, r in enumerate(pts):
            v = r.get(k)
            if v is None:
                continue
            path.append("%s%.1f,%.1f" % ("M" if not path else "L", x(i), y(v)))
            out.append('<circle cx="%.1f" cy="%.1f" r="2.5" fill="%s"><title>%s %s: %s</title></circle>' % (x(i), y(v), color, e(label), e(r["label"]), v))
        out.append('<path d="%s" fill="none" stroke="%s" stroke-width="2"/>' % (" ".join(path), color))
    lx = pl
    for k, label, color in series:
        out.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/><text x="%d" y="%d" font-size="11" fill="var(--muted)">%s</text>' % (lx, pt - 14, color, lx + 14, pt - 5, e(label)))
        lx += 16 + 7 * len(label)
    return "".join(out) + "</svg>"


def html_table(headers, rows):
    return '<div class="tablewrap"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % ("".join("<th>%s</th>" % e(h) for h in headers), "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in r) for r in rows))


def arrow(a, b, invert=False):
    if a == b:
        return '<span class="delta">%s → %s</span>' % (a, b)
    return '<span class="%s">%s → %s</span>' % ("up" if (b > a) != invert else "down", a, b)


def render_html(snap, prev, history):
    sm = summary(snap)
    goal, al = snap.get("goal", {}), snap.get("alignment", {})
    title = "Goal Advisor Report: %s" % snap.get("project", "")
    H = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>%s</title><style>%s</style></head><body><main>' % (e(title), CSS),
         '<h1>%s</h1><div class="meta">Generated %s · mode <code>%s</code> · scope: %s</div>' % (e(title), e(snap.get("generated_at", "")), e(snap.get("mode", "")), e(snap.get("review_scope", "n/a"))),
         '<div class="card"><h2 style="margin-top:0;border:none">Recommendation</h2><p>%s</p><p>Alignment: %s &nbsp; Confidence: %s%s</p></div>' % (e(snap.get("recommendation", "")), badge(al.get("verdict", "undetermined")), e(al.get("confidence", "unknown")), (" — " + e(al["reason"])) if al.get("reason") else "")]
    c, g = sm["criteria"], sm["goals"]
    kp = []
    if sm["goals_total"]:
        kp.append('<div class="card"><div class="kpi">%d <small>of %d goals achieved</small></div><div class="legend">%d active · %d planned · %d deferred · %d dropped</div></div>' % (g["achieved"], sm["goals_total"], g["active"], g["planned"], g["deferred"], g["dropped"]))
    kp.append('<div class="card"><div class="kpi">%d <small>of %d criteria verified</small></div>%s</div>' % (c["VERIFIED"], sm["criteria_total"], stacked_bar(c, CRITERIA_STATUSES, CRIT_COLORS, sm["criteria_total"])))
    kp.append('<div class="card"><div class="kpi">%d <small>drift findings</small> &nbsp; %d <small>P0 blockers</small></div><div class="legend">%d support · %d unresolved</div></div>' % (sm["labels"]["DRIFT"], sm["priorities"]["P0"], sm["labels"]["SUPPORT"], sm["labels"]["UNRESOLVED"]))
    H.append('<div class="grid">%s</div>' % "".join(kp))
    H.append('<h2>Current target</h2><div class="card"><p><b>Outcome:</b> %s</p>%s<p class="meta">Source: %s · Revision: %s%s</p>' % (e(goal.get("outcome", "")), ("<p><b>Milestone:</b> %s</p>" % e(goal["milestone"])) if goal.get("milestone") else "", e(goal.get("source", "")), e(goal.get("revision", "")), (" · Goal record: " + e(goal["record_status"])) if goal.get("record_status") else ""))
    for p in goal.get("pivots") or []:
        H.append("<p><b>Pivot %s</b> (%s): %s%s</p>" % (e(p.get("revision", "")), e(p.get("date", "unknown")), e(p.get("decision", "")), ('<br><span class="ev">Continuing obligations: %s</span>' % e(p["obligations"])) if p.get("obligations") else ""))
    H.append("</div>")
    rows = goal_rows(snap)
    if rows:
        H.append("<h2>Goals</h2>" + html_table(["ID", "Goal", "Status", "Criteria verified", "Note"], [("<b>%s</b>" % e(gl.get("id", "")), e(gl.get("title", "")), badge(gl.get("status", "")), ('%d / %d <div class="bar" style="max-width:160px"><span style="width:%.1f%%;background:var(--ok)"></span></div>' % (v, n, 100.0 * v / n)) if n else "—", e(gl.get("note", ""))) for gl, v, n in rows]))
    if snap.get("actual_direction"):
        H.append('<h2>Actual direction</h2><div class="card"><p>%s</p></div>' % e(snap["actual_direction"]))
    d = deltas(snap, prev)
    tr = trend_rows(history, snap)
    if d:
        cc = d["counts"]
        H.append('<h2>Since the previous audit (%s)</h2><div class="card"><p>Criteria verified %s (of %s) · goals achieved %s · drift %s · P0 %s</p>' % (e(str(d["previous_at"])[:16]), arrow(*cc["verified"]), arrow(*cc["total"]), arrow(*cc["achieved"]), arrow(*cc["drift"], invert=True), arrow(*cc["p0"], invert=True)))
        items = ["<li><b>%s</b>: %s</li>" % (e(i), e(transition(o, n))) for i, o, n in d["goals"] + d["criteria"]]
        items += ["<li>Resolved: <code>%s</code> %s</li>" % (e(f.get("component", "")), badge(f.get("label", ""))) for f in d["resolved"]]
        items += ["<li>New: <code>%s</code> %s %s</li>" % (e(f.get("component", "")), badge(f.get("label", "")), e(f.get("tag", ""))) for f in d["new"]]
        H.append("<ul>%s</ul></div>" % ("".join(items) or "<li>No status changes.</li>"))
    elif not history:
        H.append('<h2>Since the previous audit</h2><div class="card"><p class="meta">First snapshot — baseline.</p></div>')
    if len(tr) >= 2:
        H.append('<h2>Trends</h2><div class="grid"><div class="card">%s</div><div class="card">%s</div></div>' % (
            svg_lines(tr, [("verified", "Verified criteria", "var(--ok)"), ("total", "Total criteria", "var(--muted)")], "Acceptance coverage"),
            svg_lines(tr, [("drift", "Drift findings", "var(--bad)"), ("p0", "P0 blockers", "var(--warn)")], "Drift and blockers")))
    crit = sorted(snap.get("criteria", []), key=lambda x: str(x.get("id", "")))
    if crit:
        H.append("<h2>Acceptance coverage and readiness</h2>%s%s" % (("<p>%s</p>" % e(snap["readiness"])) if snap.get("readiness") else "", html_table(["Goal", "Criterion", "Status", "Evidence / remaining work", "Blocker", "Tasks"], [(e(x.get("goal", "")), "<b>%s</b> %s" % (e(x.get("id", "")), e(x.get("requirement", ""))), badge(x.get("status", "")), e(x.get("evidence", "")), e(x.get("blocker", "")), e(", ".join(x.get("tasks") or []))) for x in crit])))
    H.append("<h2>Complexity findings</h2>")
    fs = snap.get("findings", [])
    if fs:
        H.append(html_table(["Priority / label", "Component", "Evidence and current purpose", "Carry / removal cost and risk", "Remedy / verification"], [(badge(f.get("priority", "")) + " " + badge(f.get("label", "")) + ((' <span class="ev">%s</span>' % e(f["tag"])) if f.get("tag") else ""), "<code>%s</code>" % e(f.get("component", "")), '%s<br><span class="ev">confidence: %s</span>' % (e(f.get("evidence", "")), e(f.get("confidence", ""))), e(f.get("cost", "")), '%s<br><span class="ev">check: %s</span>' % (e(f.get("remedy", "")), e(f.get("verification", "")))) for f in sorted_findings(fs)]))
    else:
        H.append('<div class="card"><p>No confirmed drift in the reviewed scope.</p></div>')
    m = snap.get("metrics") or {}
    if m.get("loc"):
        lo = m["loc"]
        H.append('<h2>Measurements</h2><div class="card"><p>Lines per source file (%d files, bound %d): p50 <b>%s</b> · p90 <b>%s</b> · max <b>%s</b> · <b>%d</b> over the bound.</p>' % (lo.get("files", 0), lo.get("threshold", 0), lo.get("p50"), lo.get("p90"), lo.get("max"), lo.get("over_threshold", 0)))
        if lo.get("largest"):
            H.append(html_table(["Largest files", "Lines"], [("<code>%s</code>" % e(x.get("path", "")), e(str(x.get("lines", "")))) for x in lo["largest"]]))
        dp = m.get("dependencies") or {}
        if dp:
            H.append("<p>Dependencies since %s: %d total · added: %s · removed: %s</p>" % (e(dp.get("since", "goal revision")), dp.get("total", 0), e(", ".join(dp.get("added") or []) or "none"), e(", ".join(dp.get("removed") or []) or "none")))
        if m.get("commits_since") is not None:
            H.append("<p>Commits since the goal revision: %s</p>" % e(str(m["commits_since"])))
        H.append("</div>")
    steps = snap.get("next_steps", [])
    if steps:
        H.append('<h2>Next steps</h2><div class="card"><ol>%s</ol></div>' % "".join('<li>%s %s%s<br><span class="ev">check: %s</span></li>' % (badge(s.get("priority", "")), e(s.get("action", "")), (' <span class="ev">(after %s)</span>' % e(s["depends_on"])) if s.get("depends_on") else "", e(s.get("check", ""))) for s in steps))
    if snap.get("guardrails"):
        H.append('<h2>Guardrails</h2><div class="card"><ul>%s</ul></div>' % "".join("<li>%s</li>" % e(x) for x in snap["guardrails"]))
    h = snap.get("handoff") or {}
    if h.get("needs_you") or h.get("follow_ups"):
        H.append('<h2>Routed to HANDOFF.md</h2><div class="card">')
        for key, label in (("needs_you", "Needs you"), ("follow_ups", "Follow-ups")):
            if h.get(key):
                H.append("<p><b>%s</b></p><ul>%s</ul>" % (label, "".join("<li>%s</li>" % e(re.sub(r"^- ", "", x)) for x in h[key])))
        H.append("</div>")
    cov = snap.get("coverage") or {}
    if cov:
        H.append('<h2>Coverage and limitations</h2><div class="card"><ul>%s</ul></div>' % "".join("<li><b>%s:</b> %s</li>" % (e(k.replace("_", " ").capitalize()), e(cov[k])) for k in ("reviewed", "unreviewed", "unrun_checks", "assumptions") if cov.get(k)))
    H.append('<p class="meta" style="margin-top:32px">goal-advisor v%s · snapshot %s · %d prior snapshot(s)</p></main></body></html>' % (VERSION, e(snap.get("generated_at", "")), len(history)))
    return "\n".join(H)


# ------------------------------------------------------------------ latest.json
def write_latest(snap, snapshot_path, report_path, history_dir):
    sm = summary(snap)
    out = {
        "goal_advisor_version": VERSION,
        "project": snap.get("project"), "generated_at": snap.get("generated_at"), "mode": snap.get("mode"),
        "alignment": snap.get("alignment"), "recommendation": snap.get("recommendation"),
        "goal": {k: snap.get("goal", {}).get(k) for k in ("revision", "milestone", "outcome")},
        "goals": [{"id": g.get("id"), "title": g.get("title"), "status": g.get("status"), "verified": v, "total": n} for g, v, n in goal_rows(snap)],
        "criteria": sm["criteria"], "criteria_total": sm["criteria_total"],
        "drift": sm["labels"]["DRIFT"], "p0": sm["priorities"]["P0"],
        "next_step": (snap.get("next_steps") or [{}])[0].get("action"),
        "snapshot": os.path.relpath(snapshot_path), "report_html": os.path.relpath(report_path) if report_path else None,
    }
    base = os.path.dirname(os.path.abspath(history_dir)) if history_dir else ".goal-advisor"
    path = os.path.join(base, "latest.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    return path


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("snapshot")
    ap.add_argument("--format", choices=["md", "html"], default="md")
    ap.add_argument("--history")
    ap.add_argument("--out")
    ap.add_argument("--latest", action="store_true")
    a = ap.parse_args(argv)
    snap = scrub(load_json(a.snapshot))
    validate(snap)
    history = load_history(a.history, snap, a.snapshot)
    prev = history[-1] if history else None
    report_path = None
    if a.format == "md":
        text = render_md(snap, prev, history)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
            print(a.out)
        else:
            sys.stdout.write(text)
    else:
        text = render_html(snap, prev, history)
        report_path = a.out or os.path.join(os.path.dirname(os.path.abspath(a.history)) if a.history else ".goal-advisor", "reports", "%s-%s.html" % (str(snap.get("generated_at", "snapshot")).replace(":", "").replace("-", "")[:13], snap.get("mode", "audit")))
        os.makedirs(os.path.dirname(report_path) or ".", exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(text)
        print(report_path)
    if a.latest:
        print(write_latest(snap, a.snapshot, report_path, a.history))
    return 0


if __name__ == "__main__":
    sys.exit(main())
