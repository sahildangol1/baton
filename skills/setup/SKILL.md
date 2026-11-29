---
name: setup
description: "Install, update or check the Baton orchestrator setup in ~/.claude: Opus plans and reviews, Sonnet/Haiku subagents execute with per-task effort, concise output, learning notes, a savings status line. Use when the user runs /baton:setup or asks to install, update or check Baton."
disable-model-invocation: true
---

# Baton setup

Installs into `~/.claude`: `implementer` (Sonnet) and `doc-writer` (Haiku) agents, the Concise output
style, the `senior-notes` skill, a marked block in `CLAUDE.md`, a status line showing subagent savings
and a compact nudge, a PreCompact hook that tells compaction what to keep, and a hook that tells Claude
when the session effort is raised so subagents never run below it.
Append-only: nothing the user has is overwritten, deleted or reordered without asking.

Script: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py"`. If `CLAUDE_PLUGIN_ROOT` is not set, the plugin
root is two directories above this SKILL.md. Never edit the user's files by hand; only through the script.

1. Run `... baton.py plan --json`. It writes nothing.
   Items have `status`: `create`, `identical` or `conflict` (with `choices`). `warnings` are lines in
   CLAUDE.md that may compete with Baton (routing, delegation, concise output).
2. Show a short table: will create / already there / conflicts / warnings. Then show any `notes` as
   plain information (no question).
3. For every conflict, ask with AskUserQuestion, one question per conflict, options = its `choices`
   with `keep` first and marked Recommended. Explain each option:
   - `keep`: leave the user's version, skip this item.
   - `install-as`: install Baton's file next to theirs under a `-baton` name.
   - `replace` / `replace-block`: overwrite (a `.baton-bak-<UTC>` backup is made first).
   - `wrap` (statusLine): keep the user's status line command and add Baton's savings line below it.
   For every warning, show the line and ask whether to leave it (default), or tell the user to edit it
   themselves; do not edit it. Never resolve a conflict without asking.
4. Run `... baton.py apply --resolve ID=CHOICE ...` (omit `--resolve` when there are no conflicts;
   unanswered conflicts are kept). Report what changed and the backup paths. Tell the user to restart
   Claude Code (or run `/config`) so the output style and status line apply.
