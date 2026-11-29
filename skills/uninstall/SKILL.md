---
name: uninstall
description: "Remove the Baton setup from ~/.claude. Use only when the user runs /baton:uninstall or explicitly asks to uninstall Baton."
disable-model-invocation: true
---

# Baton uninstall

Confirm with the user first, then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/baton.py" uninstall`
(if `CLAUDE_PLUGIN_ROOT` is not set, the plugin root is two directories above this SKILL.md).
It removes only what `~/.claude/baton/manifest.json` lists and restores a replaced or wrapped status
line. Backups are kept. Report what was removed.

Uninstalling Baton's files does not remove the plugin itself; to remove that too, the user runs
`/plugin uninstall baton@orchestra`.
