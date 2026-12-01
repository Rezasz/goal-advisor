# Claude Code setup, supervision and invocation

Use this reference only when installing the skill, enabling future-session supervision, or explaining how to invoke it.

## Installation

The `.skill` file is a zip. For personal use across projects:

```bash
unzip -o goal-advisor.skill -d ~/.claude/skills/
```

For one project, unzip into `.claude/skills/` so `SKILL.md` sits at `.claude/skills/goal-advisor/SKILL.md`, and commit it for the team. Restart Claude Code or start a new session. The scripts need Python 3.8+ and git, nothing else.

Keep the audit in the main session: `context: fork` would hide the conversation from the skill. `allowed-tools` grants permissions; it is not a sandbox. The skill's no-edit rules express intent; enforce them with permissions or hooks if needed.

## How it fits the project's own tracking

| Lives in | Owned by |
|---|---|
| Goals, acceptance criteria, direction history | GOAL.md (goal-advisor, `sync`) |
| Tasks, status, started/finished, phase, next, tests | HANDOFF.md (the session; the Athena page reads it) |
| Decisions for the user, deferred cleanup | HANDOFF.md `## Needs you`, `## Follow-ups` (goal-advisor routes into them) |
| Drift findings, criterion verification, audit history | `.goal-advisor/history/*.json`, `.goal-advisor/reports/*.html`, `.goal-advisor/latest.json` |

GOAL.md's active goal equals HANDOFF's `phase`; criteria map to the plan's task IDs. goal-advisor never restates task status and never writes a second task table. Commit `.goal-advisor/` to keep audit history with the code, or add it to `.gitignore`; the skill asks once.

## Invocation

| Invocation | Purpose |
|---|---|
| `/goal-advisor` | Quick audit of the current task against the current goal, in chat. Nothing written. |
| `/goal-advisor full` | Whole milestone or project: architecture, history, drift, every goal's criteria. Writes a snapshot. |
| `/goal-advisor sync` | Create or update GOAL.md from explicit decisions (run first on a new project; also after a pivot). |
| `/goal-advisor report html` | `full`, then the self-contained HTML report in `.goal-advisor/reports/`. |
| `/goal-advisor sync report html` | After a pivot: update the goal, audit, render. |
| `/goal-advisor supervise` | Short checkpoints at the project's own checkpoints for this session. |
| `/goal-advisor full focus on pivot residue` | Review the components a confirmed pivot implicates. |

Plain phrasing works too: "are we on track?", "has this gotten too complicated?", "how far from M1?".

An instruction such as "We're replacing the public marketplace with an internal matching tool; update the goal and supervise this milestone" authorizes `sync` and `supervise` without further confirmation. For an ambiguous pivot, the skill clarifies the specific decision rather than asking for the whole goal again.

## Project instruction for future sessions

Only for projects with a HANDOFF.md, and only when the user asks: merge this block into the project's CLAUDE.md, preserving its existing content. It opts the project into goal maintenance and checkpoint review at the checkpoints the project already has; it authorizes no implementation changes.

```markdown
## Goal supervision

Goal supervision is enabled for this project.
@GOAL.md is the agreed goal registry and decision history; HANDOFF.md holds task status.
The latest explicit project decision governs the target; constraints and obligations that still apply are preserved.
At session start, read GOAL.md and name the active goal (= HANDOFF phase) and the current task.
Run /goal-advisor quick only at the project's existing checkpoints: a task status change, a decision I'm asked for, a confirmed pivot, a milestone boundary, a completion claim, or before an abstraction or dependency whose justification is uncertain. Never add a turn, a commit or a read for it.
An explicitly approved pivot authorizes updating GOAL.md and its direction history without asking again. Tentative ideas stay proposals.
Decisions only I can take go under HANDOFF `## Needs you`; deferred cleanup under `## Follow-ups`, in the project's checkbox format.
Apply complexity fixes only when the implementation task authorizes them.
Before claiming completion, verify the active goal's criteria and disclose blockers and anything unverified.
```

Create or reconcile GOAL.md (`/goal-advisor sync`) before adding the import. The block does not make supervision a background service; it runs when the session reaches those checkpoints.

## Official references

- Claude Code skills: https://code.claude.com/docs/en/skills
- Claude Code memory and @ imports: https://code.claude.com/docs/en/memory
