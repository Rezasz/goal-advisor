#!/bin/bash
# goal-advisor SessionStart hook. In projects with HANDOFF.md it loads the goal and turns on
# checkpoint supervision; where GOAL.md is missing it offers goal setup once. Silent elsewhere,
# matching the skill's own rule that one-off work gets no supervision.
set -u
input="$(cat)"
cwd="$(printf '%s' "$input" | jq -r '.cwd // empty' 2>/dev/null)"
[ -n "$cwd" ] || cwd="$PWD"
kind="$(printf '%s' "$input" | jq -r '.source // "startup"' 2>/dev/null)"
[ "$kind" = resume ] && exit 0   # a resumed transcript already carries the earlier injection
root="$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null || printf '%s' "$cwd")"
[ -f "$root/HANDOFF.md" ] || exit 0

emit() { jq -n --arg c "$1" '{hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: $c}}'; }

goal="$root/GOAL.md"
if [ ! -f "$goal" ]; then
  [ "$kind" = startup ] || exit 0
  state="${GOAL_ADVISOR_STATE:-$HOME/.claude/goal-advisor-offered.txt}"
  grep -qxF "$root" "$state" 2>/dev/null && exit 0
  printf '%s\n' "$root" >> "$state"
  emit "goal-advisor: this project has HANDOFF.md but no GOAL.md. In your first reply, offer once, in one line, to run /goal-advisor sync to set its goal from my decisions. Don't create GOAL.md unasked."
  exit 0
fi

# Reading an iCloud-evicted file would trigger a download inside the hook's timeout.
if stat -f '%Sf' "$goal" 2>/dev/null | grep -q dataless; then
  core="(GOAL.md is in iCloud only and was not opened; read it when a checkpoint needs it.)"
elif grep -q '^## Current direction' "$goal"; then
  core="$(awk '/^## Current direction/{on=1} /^## Acceptance criteria/{exit} on' "$goal" | head -n 40)"
else
  core="$(head -n 20 "$goal")
(This GOAL.md predates the registry format; offer /goal-advisor sync to migrate it.)"
fi

emit "Goal supervision is on for this project (goal-advisor). GOAL.md is the goal registry; HANDOFF.md holds task status, which goal-advisor never restates. The active goal is HANDOFF's phase: name it and the current task early in the session.
Run /goal-advisor quick only at existing checkpoints: a task status change, a decision you ask me for, a confirmed pivot, a completion claim, or before an abstraction or dependency whose justification is uncertain. At a milestone boundary run /goal-advisor full, so its snapshot history shows the trend. Never add a turn, commit or read for it.
Route decisions to HANDOFF's ## Needs you and deferred cleanup to ## Follow-ups. Before claiming completion, verify the active goal's criteria and say what is unverified.
GOAL.md core (read the full file when a checkpoint needs its criteria):
$core"
