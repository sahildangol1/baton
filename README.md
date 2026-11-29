# Baton

Opus plans and reviews; Sonnet and Haiku subagents do the work.

Execution does not need the most expensive model. Baton routes planned edits to a Sonnet subagent and writing-only work to a Haiku subagent, so the tokens spent on execution cost less. Opus keeps the decisions and the review.

## Install

```
/plugin marketplace add sahildangol1/baton
/plugin install baton@orchestra
/baton:setup
```

Restart Claude Code (or run `/config`) so the output style and status line apply.

## Commands

| Command | What it does |
| --- | --- |
| `/baton:setup` | Install, update or check the setup. Shows a plan first and asks about every conflict. |
| `/baton:stats` | Shows what subagents cost versus the same tokens on Opus. Flags: `--session ID`, `--days N`. This is an estimate, not an A/B run. |
| `/baton:uninstall` | Removes what Baton installed into `~/.claude`. |

## What it installs into `~/.claude`

| Item | Purpose |
| --- | --- |
| `agents/implementer.md` | `implementer` subagent (Sonnet). Carries out a plan written by the main session. |
| `agents/doc-writer.md` | `doc-writer` subagent (Haiku). Writing-only work: drafts, summaries, docs. |
| `output-styles/concise.md` | Concise output style. Result first, no preamble or closing summary. |
| `skills/senior-notes/SKILL.md` | `senior-notes` skill. Adds a short note at the end of a finished task when something new came up. |
| `CLAUDE.md` | A marked Baton block with the routing, effort, learning-note and compaction rules. |
| `baton/statusline.py` | Status line. Shows the session model, effort, context use, limits, cache state, and subagent savings. |
| `baton/precompact.py` | PreCompact hook. Tells compaction what to keep in the summary. |
| `baton/effort.py` | UserPromptSubmit hook. Tells Claude when the session effort is high or above, so subagents do not run below it. |

Scripts, the manifest and backups live under `~/.claude/baton/`.

## Safety

- Append-only. Baton does not overwrite, delete or reorder your files without asking.
- The plan step (`plan`) writes nothing.
- Each conflict is asked about. Options:
  - `keep`: leave your version and skip the item.
  - `install-as`: install Baton's file next to yours under a `-baton` name.
  - `replace`, `replace-block`: overwrite. A `.baton-bak-<UTC>` backup is made first.
  - `wrap` (status line only): keep your status line command and add Baton's savings line below it.
- `CLAUDE.md` lines that may compete with Baton (routing, delegation, subagents, concise output) are flagged, never edited. Edit them yourself if you want.
- Uninstall removes only the files listed in `~/.claude/baton/manifest.json` and restores the status line. Backups are kept.
- `/plugin uninstall baton@orchestra` removes the plugin itself. It does not remove the installed files. Run `/baton:uninstall` first.

## Requirements

- Claude Code with plugin support.
- `python3` on `PATH`. The macOS system Python 3.9 works.
- macOS or Linux.

## Updating

```
/plugin marketplace update orchestra
```

Then run `/baton:setup`.

## License

MIT
