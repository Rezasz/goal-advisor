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
- Public GitHub repo: https://github.com/Rezasz/goal-advisor (branch `main`). It was
  scanned with gitleaks (history and working directory: no leaks) and contains no home-directory
  paths.
- Last commit: see `git log -1`. The first public commit is `ff29fe0`.

## What's working
- `render_report.py` renders the schema example to Markdown and HTML (exit 0, Python 3.13.0).
- `measure.py` runs against this repo.

## What's next
1. Decide whether `~/.claude/skills/goal-advisor` should become a symlink to this source
   (see README).
2. Work through the Follow-ups below. They are changes to the skill itself; after each one,
   reinstall and run `diff`.

## Needs you
- [ ] 2026-12-01 · Symlink the installed skill to this source so edits apply directly? (yes — avoids two drifting copies)

## Follow-ups
- [ ] SKILL.md §9: `--latest` is passed on the Markdown render, so `latest.json`'s `report_html` is always null even when an HTML report is made later (review, 2026-12-01)
- [ ] render_report.py `write_latest`: `snapshot` and `report_html` are stored relative to the current directory instead of the project root (review, 2026-12-01)
- [ ] render_report.py scrub: the 40+ hex rule redacts full git SHAs, e.g. "Dependencies since [redacted]" (review, 2026-12-01)
- [ ] references/claude-code-setup.md: install notes describe a `.skill` zip that nothing builds (review, 2026-12-01)
- [ ] SKILL.md §10 says supervision runs "when the user asks"; the hook turns it on for every project with HANDOFF.md + GOAL.md. Align the wording (review, 2026-12-01)
- [ ] hooks/goal-advisor-session.sh: the iCloud check uses macOS-only `stat -f`. Guard it if the hook is ever used on Linux (review, 2026-12-01)
- [ ] Python 3.8 compatibility claimed but only run on 3.13.0 (review, 2026-12-01)
