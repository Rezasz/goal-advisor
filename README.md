# goal-advisor — source

Source for the **`/goal-advisor`** Claude Code skill (v3.0.0) and the SessionStart hook that
goes with it.

goal-advisor checks a project against its agreed goal and only gives judgements. It answers
"are we building what we agreed to build, and what is the smallest safe next step?" It keeps
the goal and its acceptance criteria in a `GOAL.md` registry. It checks each criterion against
evidence, finds code that has drifted from the goal, gives an alignment verdict, files
decisions and cleanup into `HANDOFF.md`, and can render a self-contained HTML report with trend
history.

It is **not a progress tracker**. Task status, timelines, commit counts and build metrics
belong to `HANDOFF.md` and the Athena page. goal-advisor reads them and never restates them.

---

## Where it lives

| Location | What it is |
|---|---|
| **this folder** | The source. Edit here. |
| `~/.claude/skills/goal-advisor/` | The installed copy that Claude Code actually loads (personal skill, available in every project). |
| `~/.claude/hooks/goal-advisor-session.sh` | The installed SessionStart hook, registered in `~/.claude/settings.json`. |
| `~/.claude/goal-advisor-offered.txt` | Hook state: one line per project root where the hook already offered to set up GOAL.md, so it offers only once. |
| `~/Documents/source/claude-config/skills/goal-advisor/` | An older backup inside the `claude-config` repo (a snapshot of all of `~/.claude`). Same version as of 2026-12-01; iCloud has evicted most of it. |

On 2026-12-01 this folder was created by copying the installed skill and hook, and checked
byte-identical with `diff -r`. Before then the installed copy was the only working one.

## Layout

```
skills/goal-advisor/
  SKILL.md                         the skill itself: the instructions Claude follows
  references/
    report-schema.md               JSON snapshot schema (schema 2) with a full worked example
    claude-code-setup.md           install notes, invocation table, opt-in CLAUDE.md block
  scripts/
    measure.py                     repo measurements → the snapshot's `metrics` block
    render_report.py               snapshot → chat Markdown or self-contained HTML report
hooks/
  goal-advisor-session.sh          SessionStart hook (goal loading + one-time GOAL.md offer)
```

The scripts need only Python 3.8+ (standard library) and git.

---

## What it does

### The core idea

Every project has an **agreed goal** (decided by the user) and **the code that exists**.
These drift apart: features nobody asked for, abstractions with one implementation,
leftovers from a pivot, criteria that were never actually checked. goal-advisor measures
that gap with evidence and names the smallest next step that closes it.

It only judges. It **never changes source code**, CLAUDE.md or dependencies unless the
user's task separately authorizes it. Its own writes are limited to `GOAL.md`,
`.goal-advisor/`, and checkbox lines in `HANDOFF.md`.

### It scales to the project

- **No `HANDOFF.md`** → treated as one-off work. It answers in chat (`quick`) and writes
  nothing: no GOAL.md, no `.goal-advisor/`, no supervision.
- **`HANDOFF.md` present** → a project the user comes back to. GOAL.md, snapshots and reports
  are allowed.
- It never adds an extra turn, commit or file read for its own sake. Snapshot and HANDOFF
  edits stay in the working tree and ship with the next commit the user asks for.

### Modes

| Invocation | What happens | Writes |
|---|---|---|
| `/goal-advisor` (= `quick`) | Current task and changed code vs. the current goal. Chat only. | nothing |
| `/goal-advisor full` | Whole milestone or project: architecture, runtime paths, dependencies, history since the last goal revision. | snapshot in `.goal-advisor/history/`, HANDOFF routing |
| `/goal-advisor sync` | Create or update `GOAL.md` from explicit user decisions. Run it first on a new project and after a pivot. | `GOAL.md` |
| `/goal-advisor report html` | `full`, then render the HTML report. | `.goal-advisor/reports/*.html` |
| `/goal-advisor supervise` | Short checkpoint reviews at the project's own checkpoints for this session. | GOAL.md, `.goal-advisor/`, HANDOFF routing |
| `/goal-advisor sync report html` | Combined modes run in order: sync → audit → render. | all of the above |
| `/goal-advisor full focus on pivot residue` | Free text narrows the focus. | as `full` |

Plain phrasing also triggers it: "are we on track?", "has this gotten too complicated?",
"how far from M1?", "is this over-engineered?".

### Audit pipeline (what the skill instructs Claude to do)

1. **Establish the current target.** Read GOAL.md fresh. Reconcile it with the latest
   explicit user decision, CLAUDE.md, plans under `docs/superpowers/plans/`, HANDOFF.md,
   README and git history, without a fixed precedence order between files. Separate
   the *project outcome*, the *active milestone* (= HANDOFF's `phase`), the *current task*,
   and *continuing obligations* (security, compatibility, data retention…) that survive
   pivots. Only a **confirmed** direction change moves the target. "Could we try X?" is
   only a proposal.
2. **Inspect proportionately.** State the boundary (diff, milestone, subsystem, whole
   project). Exclude generated, vendored and build output. Trace main user paths. Run
   `measure.py` to choose what to inspect (its numbers prove nothing on their own). List
   what was *not* reviewed.
3. **Label each responsibility:**

   | Label | Means |
   |---|---|
   | `CORE` | Implements a criterion or decision. |
   | `SUPPORT` | Concrete reason: enables CORE, verification, or an evidenced obligation. |
   | `DRIFT` | Evidenced mismatch with the goal, or unjustified implementation cost. |
   | `UNRESOLVED` | Not enough context; says what is missing. |

   DRIFT is tagged: *scope addition · implementation excess · duplication · dead code ·
   dependency burden · pivot residue*. Each finding records evidence, confidence, carry
   cost vs. removal cost, the smallest remedy, and the check that verifies it. Zero drift is
   a valid result. It never invents savings, LOC or effort numbers.
4. **Verify acceptance criteria.** Each criterion gets `VERIFIED` · `PARTIAL` · `MISSING`
   · `FAILING` · `UNVERIFIED`; blockers are recorded beside the status, not folded in.
   VERIFIED requires a real check for this revision. It also requires the repository to be
   green, not just the working tree: `git check-ignore` over source and test paths prints
   nothing. Results are counts ("3 of 5 verified"), never percentages or half credit.
5. **Direction verdict:** `aligned` · `mixed` · `diverging` · `undetermined`, with
   confidence and the concrete mismatch.
6. **Next steps**, ordered by blockers → correctness → costly drift → missing criteria →
   deferrable cleanup. Priorities: **P0** critical blocker · **P1** goal progress or worthwhile
   simplification · **P2** deferrable cleanup. At most three project-specific guardrails.
7. **Route, don't just report.** In `full` / `report` / `supervise`:
   - a decision only the user can make → `HANDOFF.md ## Needs you`:
     `- [ ] YYYY-MM-DD · <question> (<recommendation>)`
   - deferred P2 cleanup → `HANDOFF.md ## Follow-ups`:
     `- [ ] <component>: <remedy> (goal-advisor, YYYY-MM-DD)`

   When it runs as a subagent, it returns these lines to the orchestrating session instead
   of editing HANDOFF itself.

### GOAL.md — the goal registry

Created and maintained by `sync`. Its template is in `SKILL.md` §3:

- **Current direction**: revision (`G1`, `G2`…), stage, outcome, and decision source.
- **Goals** table: stable IDs `M0, M1…`. Each goal has a status: achieved · active · planned ·
  deferred · dropped. Goals change status but are never deleted.
- **Acceptance criteria**: stable IDs `A1, A2…`. Each has its owning goal, an observable
  requirement, how it is verified, and the project's own task IDs (e.g. `RW-3`).
- Non-goals, constraints and continuing obligations, open decisions.
- **Direction history**: one row per pivot, giving what was replaced, which obligations
  continue, and which components should be reviewed.

On a confirmed pivot it bumps the revision and moves retired IDs into the history instead of
reusing them. It lists orphaned components as *candidates for review*, never as dead code,
and leaves the code alone. It never recommends deleting stored data or historical migrations
because of a pivot.

### Files it writes in a target project

```
GOAL.md                                   goal registry (sync only)
.goal-advisor/history/<UTC stamp>-<mode>.json   one snapshot per full/report/supervise run, never overwritten
.goal-advisor/reports/<stamp>-<mode>.html       HTML report (only when asked)
.goal-advisor/latest.json                 small stable summary for local tools (e.g. the Athena page)
```

The skill asks once whether `.goal-advisor/` is committed or ignored (default: committed).

---

## The scripts

### `measure.py`: repository metrics

```bash
python3 skills/goal-advisor/scripts/measure.py /abs/path/to/repo --since <goal-revision-ref> \
  [--threshold 400] [--include GLOB ...] [--exclude GLOB ...]
```

It prints the `metrics` JSON block, which is pasted unchanged into a snapshot:

- **Lines per tracked source file** as a distribution (p50 / p90 / max, the count above
  `--threshold`, the five largest files). It never reports a bare total, because a total
  hides its own outliers.
- **Dependencies** from `package.json`, `requirements*.txt`, `pyproject.toml`, `go.mod`,
  `Cargo.toml`, `Package.swift`, `Gemfile` and `composer.json`: the total, plus what was added
  or removed since `--since`.
- **Commits since** the goal-revision ref.
- Only `git ls-files` files count. Vendored, generated, lock and build paths are excluded. It
  uses `git -C` and never `cd`s.

### `render_report.py`: chat and HTML reports

```bash
python3 skills/goal-advisor/scripts/render_report.py SNAPSHOT.json --format md   --history .goal-advisor/history [--latest]
python3 skills/goal-advisor/scripts/render_report.py SNAPSHOT.json --format html --history .goal-advisor/history [--out FILE]
```

- `md` prints the chat report. `html` writes one self-contained page (inline SVG, no external
  assets) to `.goal-advisor/reports/`.
- Using the earlier snapshots in `--history`, it computes a **since last audit** section
  (goal, criterion and finding transitions) and draws two trends: criteria verified vs.
  total, and drift findings over time.
- Every string passes through a **secret scrub** (private keys, `sk-`/`ghp_`/`xox*`/AWS
  keys, JWTs, `password=`-style pairs, long hex) before it is rendered.
- `--latest` also writes `.goal-advisor/latest.json`.

The snapshot format (schema 2) is fully specified, with a worked example, in
[`references/report-schema.md`](skills/goal-advisor/references/report-schema.md).

Quick check that the renderer works, using that example:

```bash
mkdir -p /tmp/ga/hist
awk '/^```json/{on=1;next} /^```/{on=0} on' skills/goal-advisor/references/report-schema.md > /tmp/ga/hist/example.json
python3 skills/goal-advisor/scripts/render_report.py /tmp/ga/hist/example.json --format md --history /tmp/ga/hist
```

---

## The SessionStart hook

`hooks/goal-advisor-session.sh` runs at the start of every Claude Code session. It is
deliberately quiet:

1. It reads the hook JSON from stdin (`cwd`, `source`) and **exits silently** on `resume`,
   because a resumed transcript already has the earlier injection.
2. It finds the project root (`git rev-parse --show-toplevel`, else `cwd`). With **no
   `HANDOFF.md`** it exits silently, matching the skill's "one-off work gets no supervision".
3. **HANDOFF.md but no GOAL.md**: on a fresh `startup` only, and only once per project (it
   tracks this in `~/.claude/goal-advisor-offered.txt`, or `$GOAL_ADVISOR_STATE` if set), it
   tells Claude to offer `/goal-advisor sync` in one line. It never creates GOAL.md itself.
4. **GOAL.md present**: it injects context that turns on checkpoint supervision. This includes
   the `## Current direction` section of GOAL.md (up to 40 lines), or the first 20 lines plus
   a migration hint for an older format. If GOAL.md is iCloud-evicted (`dataless`), it skips
   reading it so the 10-second hook timeout isn't spent on a download.

It needs `jq`. It is registered in `~/.claude/settings.json`:

```json
"SessionStart": [
  { "hooks": [ { "type": "command",
                 "command": "bash ~/.claude/hooks/goal-advisor-session.sh",
                 "timeout": 10 } ] }
]
```

---

## Install / update from this source

Claude Code loads the copy under `~/.claude`, so edits here have no effect until you install
them:

```bash
cd /path/to/goal-advisor        # this repo
cp -Rp skills/goal-advisor ~/.claude/skills/
cp -p hooks/goal-advisor-session.sh ~/.claude/hooks/
diff -r skills/goal-advisor ~/.claude/skills/goal-advisor && echo in sync
```

To skip the copy step entirely, replace the installed folder with a symlink to this source.
After that, edits here take effect in the next session:

```bash
mv ~/.claude/skills/goal-advisor ~/.claude/skills/goal-advisor.bak
ln -s "$PWD/skills/goal-advisor" ~/.claude/skills/goal-advisor   # run from this repo's root
```

For a single project instead of every project, copy `skills/goal-advisor/` into that
project's `.claude/skills/`. To make future sessions in a project supervise automatically
without the hook, use the opt-in CLAUDE.md block in
[`references/claude-code-setup.md`](skills/goal-advisor/references/claude-code-setup.md).

Start a new Claude Code session after any change so the skill and hook reload.

## Versioning

The version is in `SKILL.md` front matter (`metadata.version`) and in `VERSION` in both
scripts. They are currently all `3.0.0`. Bump them together.
