#!/usr/bin/env python3
"""Baton PreCompact hook: print instructions for the compaction summary. Never blocks.

Claude Code sends JSON on stdin (trigger manual|auto, custom_instructions); exit 0 stdout is used
as extra summary instructions. Stdlib only.
"""
import sys

INSTRUCTIONS = (
    "When summarizing, preserve: decisions made and why; the current task, its plan and which steps "
    "are done; open questions, blockers and next steps; exact file paths, commands, IDs, numbers and "
    "names that later steps depend on; the user's stated preferences and corrections. Drop: tool "
    "output already acted on, superseded drafts, exploration that led nowhere."
)

if __name__ == "__main__":
    try:
        sys.stdin.read()
    except Exception:
        pass
    print(INSTRUCTIONS)
    sys.exit(0)
