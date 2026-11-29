#!/usr/bin/env python3
"""Baton status line: Claude Code JSON on stdin -> two lines (plus subagent savings).

Python port of a bash/jq status line. Stdlib only. Never crashes: falls back to a minimal line.
If baton/wrapped_statusline.txt exists, that command runs first and baton adds one savings line.
"""
import glob
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent          # <claude-dir>/baton
CLAUDE_DIR = HERE.parent

# Keep in sync with baton.py (API list prices as of 2026-11, $/MTok: input, output, cache read).
PRICES = {"opus": (4.0, 20.0, 0.20), "sonnet": (2.0, 10.0, 0.10), "haiku": (0.10, 0.50, 0.01)}

# Compact nudge thresholds.
NUDGE_CTX = 60        # % context used before nudging
NUDGE_SOON_S = 300    # cache "about to go cold" window, seconds
NUDGE_URGENT_CTX = 85 # % where auto-compact is close


def num(v, d=0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def bar(p):
    p = int(max(0, min(100, num(p))))
    color = 32 if p < 50 else 33 if p < 80 else 31
    cells = "".join("█" if i < (p + 5) // 10 else "░" for i in range(10))
    return "\033[%dm%s\033[0m %d%%" % (color, cells, p)


def left(epoch, now):
    s = int(epoch - now)
    if s <= 0:
        return "now"
    if s >= 86400:
        return "%dd%dh" % (s // 86400, s % 86400 // 3600)
    return "%dh%dm" % (s // 3600, s % 3600 // 60)


def cost(u, fam):
    pin, pout, pcr = PRICES[fam]
    cc = u.get("cache_creation") or {}
    tot = u.get("cache_creation_input_tokens") or 0
    c1h = cc.get("ephemeral_1h_input_tokens") or 0
    c5m = cc.get("ephemeral_5m_input_tokens")
    if c5m is None:
        c5m = max(tot - c1h, 0)
    return ((u.get("input_tokens") or 0) * pin + (u.get("output_tokens") or 0) * pout
            + (u.get("cache_read_input_tokens") or 0) * pcr + c1h * pin * 2.0 + c5m * pin * 1.25) / 1e6


def savings_segment(sid):
    """'subagents $A vs $B Opus (-N%)' for this session, or '' when it has no subagents."""
    if not sid or sid == "none":
        return ""
    seen = {}
    for f in glob.glob(str(CLAUDE_DIR / "projects" / "*" / sid / "subagents" / "*.jsonl")):
        with open(f) as fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                m = o.get("message") or {}
                u = m.get("usage")
                if o.get("type") != "assistant" or not u:
                    continue
                k = m.get("id") or o.get("uuid")
                if k in seen and (seen[k][0].get("output_tokens") or 0) >= (u.get("output_tokens") or 0):
                    continue
                seen[k] = (u, m.get("model") or "")
    a = b = 0.0
    for u, model in seen.values():
        fam = next((f for f in PRICES if f in model.lower()), None)
        if fam is None:
            if not (u.get("output_tokens") or u.get("input_tokens")):
                continue
            fam = "opus"
        a += cost(u, fam)
        b += cost(u, "opus")
    if not seen or b <= 0:
        return ""
    return "subagents \033[32m$%.2f\033[0m vs $%.2f Opus (-%d%%)" % (a, b, round((1 - a / b) * 100))


def nudge(j, now):
    """One-line /compact hint from context use and cache state, or '' when nothing applies."""
    ctx = _get(j, ("context_window", "used_percentage"))
    if ctx is None:
        return ""
    ctx = int(num(ctx))
    pc = j.get("prompt_cache") or {}
    exp = num(pc.get("expires_at"))
    if ctx >= NUDGE_URGENT_CTX:
        return "\033[31m⚠ /compact soon (auto-compact is close, ctx %d%%)\033[0m" % ctx
    if ctx < NUDGE_CTX:
        return ""
    if not pc.get("warm") or exp <= now:
        return "\033[33m⚠ cache cold: /compact before your next message (ctx %d%%)\033[0m" % ctx
    if exp - now <= NUDGE_SOON_S:
        return "\033[33m⚠ /compact before cache expires in %dm (ctx %d%%)\033[0m" % (max(1, int((exp - now + 59) // 60)), ctx)
    return ""


def git(d, *args):
    try:
        return subprocess.run(["git", "-C", d, *args], capture_output=True, text=True, timeout=1).stdout
    except Exception:
        return ""


def render(j, seg, nud=""):
    now = time.time()
    g = lambda *ks: _get(j, ks)
    model = str(g("model", "display_name") or "?").replace(" ", "")
    effort = g("effort", "level") or "-"
    ctx = num(g("context_window", "used_percentage"))
    ctx_size = num(g("context_window", "context_window_size"))
    five = num(g("rate_limits", "five_hour", "used_percentage"), -1)
    five_r = num(g("rate_limits", "five_hour", "resets_at"))
    week = num(g("rate_limits", "seven_day", "used_percentage"), -1)
    week_r = num(g("rate_limits", "seven_day", "resets_at"))
    cst = num(g("cost", "total_cost_usd"))
    d = g("workspace", "current_dir") or j.get("cwd") or "."
    pc = j.get("prompt_cache") or {}
    warm = bool(pc.get("warm"))
    exp = num(pc.get("expires_at"))
    hit = int(num(pc.get("hit_ratio")) * 100)
    added = int(num(g("cost", "total_lines_added")))
    removed = int(num(g("cost", "total_lines_removed")))
    sid = str(j.get("session_id") or "none")

    # this chat's share of the limits: % used since this session first drew the status line
    chat5 = chatw = 0
    try:
        state = HERE / "statusline-state"
        state.mkdir(parents=True, exist_ok=True)
        cutoff = now - 8 * 86400
        for f in state.iterdir():
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink()
        base = state / "".join(c for c in sid if c.isalnum() or c in "-_")
        if base.is_file():
            b5, b5r, bw, bwr = [num(x) for x in base.read_text().split()[:4]]
        else:
            b5, b5r, bw, bwr = five, five_r, week, week_r
            base.write_text("%s %s %s %s\n" % (five, five_r, week, week_r))
        if five_r != b5r:
            b5 = 0
        if week_r != bwr:
            bw = 0
        chat5, chatw = int(five) - int(b5), int(week) - int(bw)
    except Exception:
        pass

    out = "%s·%s  ctx %s/%dk" % (model, effort, bar(ctx), int(ctx_size) // 1000)
    if five >= 0:
        out += "  5h-limit %s resets %s" % (bar(five), left(five_r, now))
    if week >= 0:
        out += "  weekly %s resets %s" % (bar(week), left(week_r, now))

    branch = git(d, "branch", "--show-current").strip()
    dirty = "*" if git(d, "status", "--porcelain").strip() else ""
    home = os.path.expanduser("~")
    shown = "~" + d[len(home):] if d == home or d.startswith(home + "/") else d
    l2 = "📁 %s%s" % (shown, " ⎇ %s%s" % (branch, dirty) if branch else "")
    if warm:
        l2 += "  cache \033[32mwarm %d%% hit, cold in %s\033[0m" % (hit, left(exp, now))
    else:
        l2 += "  cache \033[33mcold (next turn re-caches)\033[0m"
    l2 += "  ✎ \033[32m+%d\033[0m/\033[31m-%d\033[0m" % (added, removed)
    if five >= 0:
        l2 += "  this chat: +%d%% 5h, +%d%% weekly" % (chat5, chatw)
    l2 += "  ≈$%.2f API-equiv" % cst
    if seg:
        l2 += "  " + seg
    if nud:
        l2 += "  " + nud
    return out + "\n" + l2


def _get(j, ks):
    for k in ks:
        if not isinstance(j, dict):
            return None
        j = j.get(k)
    return j


def main():
    raw = sys.stdin.read()
    try:
        j = json.loads(raw)
        if not isinstance(j, dict):
            j = {}
    except ValueError:
        j = {}
    try:
        seg = savings_segment(str(j.get("session_id") or ""))
    except Exception:
        seg = ""
    try:
        nud = nudge(j, time.time())
    except Exception:
        nud = ""
    wrapped = HERE / "wrapped_statusline.txt"
    if wrapped.is_file():
        try:
            r = subprocess.run(wrapped.read_text().strip(), shell=True, input=raw, capture_output=True,
                               text=True, timeout=2)
            print(r.stdout.rstrip("\n"))
        except Exception:
            pass
        extra = "  ".join(x for x in (seg, nud) if x)
        if extra:
            print(extra)
        return
    print(render(j, seg, nud))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("baton")
