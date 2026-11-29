# Baton

Plan on Opus, implement on Sonnet, and see which model eats how much.

In long Claude Code sessions most of the cost is the main conversation re-reading its context every turn, so the main model is the biggest cost lever. Baton sets `opusplan` (Opus while you plan, Sonnet once you approve and it implements) with Opus as the advisor Sonnet can consult when stuck, and adds a status line that shows per-model spend and your limits.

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
| `/baton:stats` | Spend per model (API-equivalent $), plus a subagent table. Flags: `--session ID`, `--days N`. |
| `/baton:uninstall` | Removes what Baton installed into `~/.claude`. |

## What it installs into `~/.claude`

| Item | Purpose |
| --- | --- |
| `settings.json` `model: opusplan` | Opus in plan mode, Sonnet when implementing. |
| `settings.json` `advisorModel: opus` | Sonnet can consult Opus before changing approach, when stuck and before declaring done. |
| `output-styles/concise.md` | Concise output style. Result first, no preamble or closing summary. |
| `skills/senior-notes/SKILL.md` | `senior-notes` skill. Adds a short note at the end of a finished task when something new came up. |
| `CLAUDE.md` | A marked Baton block: plan in plan mode, implement after approval, learning notes, compaction. |
| `baton/statusline.py` | Status line: model, effort, context, 5h and weekly limits, cache expiry time, this chat's spend per model and its share of your limits, compact nudge. Refreshes every 30 s. |
| `baton/precompact.py` | PreCompact hook. Tells compaction what to keep in the summary. |

Scripts, the manifest and backups live under `~/.claude/baton/`.

## Workflow

1. Start a task in plan mode (Shift+Tab). Opus reads the code and writes a plan.
2. Approve the plan. Claude Code switches to Sonnet and implements it in the same conversation.
3. While implementing, Sonnet consults the Opus advisor at key moments.

The switch from plan to implementation re-caches the conversation once for Sonnet (each model has its own prompt cache). It pays off when implementation runs more than a handful of turns.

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
