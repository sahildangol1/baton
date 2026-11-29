#!/usr/bin/env python3
"""Baton UserPromptSubmit hook: tell Claude the user's session effort when it is high or above.

Claude Code sends JSON on stdin (common fields incl. effort); exit 0 stdout is added to Claude's
context. Never blocks, never prints errors. Stdlib only.
"""
import json
import sys

LEVELS = ("high", "xhigh", "max")


def level_of(data):
    e = data.get("effort") if isinstance(data, dict) else None
    if isinstance(e, dict):
        e = next((e[k] for k in ("level", "value", "name") if isinstance(e.get(k), str)), None)
    return e.strip().lower() if isinstance(e, str) else None


if __name__ == "__main__":
    try:
        lv = level_of(json.loads(sys.stdin.read() or "null"))
        if lv in LEVELS:
            print("Baton: the user's session effort is %s. Do not run subagents below %s unless the user says otherwise." % (lv, lv))
    except Exception:
        pass
    sys.exit(0)
