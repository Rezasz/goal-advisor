# Snapshot schema (schema 2)

A snapshot is the structured result of one `full`, `report` or `supervise` audit. The renderer turns it into the chat report and the HTML report, computes what changed since the previous snapshot, and draws the trends. Write only what the audit established; omit unknown optional fields rather than guessing. `metrics` is pasted from `scripts/measure.py`, never typed.

Path: `.goal-advisor/history/<UTC YYYY-MM-DDTHHMM>-<mode>.json`. Never overwrite an earlier snapshot. Not in schema 2: `wbs`, task status, durations, estimates — those live in HANDOFF.md and the plan.

```json
{
  "schema": 2,
  "generated_at": "2026-10-13T03:40:00+04:00",
  "project": "antileak-api",
  "mode": "full",
  "review_scope": "whole project (app/, tests/; infra/ excluded)",
  "goal": {
    "revision": "G2",
    "source": "GOAL.md G2; user decision 2026-10-01",
    "outcome": "Brokers get a daily lead-leak report by email with zero manual steps",
    "milestone": "M1 · Daily report for one brokerage, production",
    "record_status": "current",
    "pivots": [
      {"revision": "G2", "date": "2026-10-01", "decision": "Dropped the self-serve dashboard; email report only",
       "obligations": "Keep existing lead data and the import schema; notify dashboard users"}
    ]
  },
  "recommendation": "Finish A3 (email delivery) before any cleanup; retire the dashboard router only after users are notified.",
  "alignment": {"verdict": "mixed", "confidence": "medium", "reason": "Pipeline on target; the last 9 commits touch dashboard files that G2 dropped"},
  "actual_direction": "A working ingestion pipeline plus a half-built dashboard. Recent effort is on the dropped dashboard.",
  "readiness": "Not deliverable: A3 missing. No P0 correctness failures found.",
  "goals": [
    {"id": "M0", "title": "Prototype: detect leaks on a sample export", "status": "achieved", "criteria": ["A0"], "note": "achieved 2026-09-15, G1"},
    {"id": "M1", "title": "Daily report for one brokerage, production", "status": "active", "criteria": ["A1", "A2", "A3"], "note": ""},
    {"id": "M2", "title": "Multi-brokerage rollout", "status": "planned", "criteria": ["A4"], "note": "criteria beyond A4 not yet agreed"},
    {"id": "M3", "title": "Self-serve dashboard", "status": "dropped", "criteria": [], "note": "dropped in G2"}
  ],
  "criteria": [
    {"id": "A0", "goal": "M0", "requirement": "Leak rules match the hand-labelled sample", "status": "VERIFIED", "evidence": "tests/test_sample.py; last verified 2026-09-15", "blocker": "", "tasks": ["AL-1"]},
    {"id": "A1", "goal": "M1", "requirement": "Ingest the CRM export nightly without manual steps", "status": "VERIFIED", "evidence": "tests/test_ingest.py passes; cron entry present; check-ignore clean", "blocker": "", "tasks": ["AL-2", "AL-3"]},
    {"id": "A2", "goal": "M1", "requirement": "Detect leaked leads using the agreed rule set", "status": "PARTIAL", "evidence": "Rules 1–3 tested; rule 4 unimplemented", "blocker": "", "tasks": ["AL-4"]},
    {"id": "A3", "goal": "M1", "requirement": "Send the daily report by email to the broker admin", "status": "MISSING", "evidence": "No mailer module", "blocker": "SMTP credentials not provided", "tasks": ["AL-5"]},
    {"id": "A4", "goal": "M2", "requirement": "Tenant isolation between brokerages", "status": "MISSING", "evidence": "Single-tenant schema", "blocker": "", "tasks": []}
  ],
  "findings": [
    {"priority": "P1", "label": "DRIFT", "tag": "pivot residue", "component": "app/dashboard/",
     "evidence": "12 files; only consumer is the dropped route; obligation to notify users still open (G2)", "confidence": "high",
     "cost": "Carry: build time and churn. Removal: low regression risk after notification.",
     "remedy": "After notification, delete app/dashboard/ and its router registration", "verification": "pytest; app boots without the route"},
    {"priority": "P2", "label": "DRIFT", "tag": "implementation excess", "component": "app/rules/engine.py",
     "evidence": "Plugin registry + abstract base for 4 rules never loaded dynamically", "confidence": "medium",
     "cost": "Carry: indirection on every rule change. Removal: moderate; tests cover behavior.",
     "remedy": "Replace the registry with a list of rule functions", "verification": "tests/test_rules.py"},
    {"priority": "P2", "label": "SUPPORT", "tag": "", "component": "app/ingest/retry.py",
     "evidence": "Retry on CRM export timeout; incident 2026-09-20 in CHANGELOG", "confidence": "high", "cost": "Low", "remedy": "Keep", "verification": "n/a"}
  ],
  "next_steps": [
    {"priority": "P0", "action": "Obtain SMTP credentials from the user", "check": "A3 unblocked", "depends_on": ""},
    {"priority": "P1", "action": "Implement rule 4 as a function in app/rules/ (AL-4)", "check": "test_rules.py covers rule 4 and passes", "depends_on": ""},
    {"priority": "P1", "action": "Implement the mailer and schedule it after detection (AL-5)", "check": "A3 VERIFIED by a send to a test inbox", "depends_on": "SMTP credentials"},
    {"priority": "P2", "action": "Delete app/dashboard/ after users are notified", "check": "app boots; pytest green", "depends_on": "notification sent"}
  ],
  "guardrails": [
    "No dashboard or UI work while G2 is active",
    "A rule is a function; no new rule infrastructure without a second concrete need"
  ],
  "handoff": {
    "needs_you": ["- [ ] 2026-10-13 · SMTP credentials for the daily report (use the brokerage's Google Workspace SMTP)"],
    "follow_ups": ["- [ ] app/rules/engine.py: replace the plugin registry with a list of rule functions (goal-advisor, 2026-10-13)",
                   "- [ ] app/dashboard/: delete after dashboard users are notified (goal-advisor, 2026-10-13)"]
  },
  "metrics": {
    "source_root": "/Users/me/Projects/antileak-api",
    "loc": {"files": 38, "threshold": 400, "p50": 61, "p90": 210, "max": 812, "over_threshold": 2,
            "largest": [{"path": "app/rules/engine.py", "lines": 812}, {"path": "app/ingest/parser.py", "lines": 455}]},
    "dependencies": {"manifests": ["pyproject.toml"], "total": 14, "since": "g2", "added": ["jinja2"], "removed": []},
    "commits_since": 9
  },
  "coverage": {
    "reviewed": "app/, tests/, GOAL.md, HANDOFF.md, git log since G2",
    "unreviewed": "infra/ terraform; external CRM consumer behavior",
    "unrun_checks": "Integration test needs live CRM credentials",
    "assumptions": "CRM export format unchanged since fixture capture"
  }
}
```

## Field rules

- `generated_at`: ISO 8601 with offset, from `date`. Orders the history.
- `goals[]`: every goal in GOAL.md's Goals table, in ID order — achieved, active, planned, deferred and dropped alike. `status`: achieved | active | planned | deferred | dropped. `criteria` lists the IDs that define the goal; the renderer shows verified / total from them.
- `criteria[]`: all criteria across all goals, in ID order. `goal` is the owning goal. `status`: VERIFIED | PARTIAL | MISSING | FAILING | UNVERIFIED. `tasks` holds the project's own task IDs (plan prefix + number, as in HANDOFF's Tasks table); never invent one, and never copy an ID from an example in a CLAUDE.md. Blockers stay in `blocker`, not in the status.
- `findings[]`: `label` CORE | SUPPORT | DRIFT | UNRESOLVED; `tag` only for DRIFT (scope addition | implementation excess | duplication | dead code | dependency burden | pivot residue). `component` is a stable path or name — the since-last-audit section matches on `component` + `label`, so keep it the same across snapshots. Evidence never quotes credentials or `.env` values; the renderer also scrubs key-shaped strings.
- `priority`: P0 | P1 | P2. `alignment.verdict`: aligned | mixed | diverging | undetermined. `goal.record_status`: current | updated under authorization | proposed update | unresolved conflict.
- `handoff`: the exact lines written to (or returned to the orchestrator for) HANDOFF.md `## Needs you` and `## Follow-ups`, in the project's checkbox format with the date from `date`.
- `metrics`: paste the output of `scripts/measure.py <repo> --since <goal-revision-ref>` unchanged. It is a distribution beside its bound, never a bare total; omit `metrics` entirely if the script could not run.
- Omit any optional section that has nothing to say; the renderer skips absent sections.
