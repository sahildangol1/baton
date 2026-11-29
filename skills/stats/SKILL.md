---
name: stats
description: "Show Baton stats: what subagents cost versus the same tokens on Opus. Use when the user runs /baton:stats or asks for Baton savings or subagent usage."
---

# Baton stats

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py" stats` (optionally `--session ID` or `--days N`;
if `CLAUDE_PLUGIN_ROOT` is not set, the plugin root is two directories above this SKILL.md) and show the
table. Net saved is an estimate; the all-Opus figure prices the same tokens and is not an A/B run.
