---
name: stats
description: "Show Baton stats: spend per model (Opus, Sonnet, Haiku) and subagent usage. Use when the user runs /baton:stats or asks which model is costing how much."
---

# Baton stats

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py" stats` (optionally `--session ID` or `--days N`;
if `CLAUDE_PLUGIN_ROOT` is not set, the plugin root is two directories above this SKILL.md) and show the
table. Costs are API-equivalent list prices, not your subscription bill.
