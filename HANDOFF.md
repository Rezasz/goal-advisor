---
status: active
phase: Source repo for the goal-advisor skill
updated: 2026-12-01 04:37 +0400
---

# HANDOFF — goal-advisor source

## Current state
- This folder is now the source for the `/goal-advisor` skill (v3.0.0) and its SessionStart
  hook. It was copied on 2026-12-01 from the installed `~/.claude/skills/goal-advisor/` and
  `~/.claude/hooks/goal-advisor-session.sh`, and checked byte-identical with `diff -r`.
- The installed copy is still a separate folder, not a symlink. Edits here need the install
  step in README.md ("Install / update from this source").
- A local git repo with no remote has been initialized here.

## What's working
- `render_report.py` renders the schema example to Markdown and HTML (exit 0, Python 3.13.0).
- `measure.py` runs against this repo.

## What's next
1. Decide whether `~/.claude/skills/goal-advisor` should become a symlink to this source
   (see README).
2. Optionally add a GitHub remote.

## Needs you
- [ ] 2026-12-01 · Symlink the installed skill to this source so edits apply directly? (yes — avoids two drifting copies)

## Follow-ups
