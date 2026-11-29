#!/usr/bin/env python3
"""Baton status line: Claude Code JSON on stdin -> two lines (plus an optional nudge line).

Layout (segments with nothing to show are omitted; "│" and labels are dim gray):
  1: Opus·high  ctx ██░░░░░░░░ 23% of 200k  │  5h ████░░░░░░ 41% ↻ 2h10m  │  week █░░░░░░░░░ 12% ↻ 3d4h
  2: ~/code/baton ⎇ main*  │  cache warm till 15:42 · 97% hit  │  this chat $3.10 (opus $2.60 · sonnet $0.50) ≈ 6.2% of 5h · 1.1% of week
  3: compact nudge, only when one applies

"this chat $X (model $.. · ..)" is this session's API-equivalent spend per model family (main transcript +
subagents, whole chat). "≈ N% of 5h" attributes the account-wide usage percentage proportionally: this session's
API-equivalent cost (main chat + its subagents) over the cost of every transcript under
<claude-dir>/projects inside the same window. Transcripts are scanned incrementally (see scan_usage).
The cache segment is decided from prompt_cache.expires_at vs now; baton.py sets statusLine.refreshInterval
so the line re-renders on a timer instead of only on events.

Python 3.9, stdlib only. Never crashes: falls back to a minimal line. If baton/wrapped_statusline.txt
exists, that command runs first and baton adds one extra line (per-model spend + nudge).
Env BATON_CLAUDE_DIR overrides the claude dir (default: parent of this script's dir); for tests.
"""
import calendar
import glob
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent          # <claude-dir>/baton
CLAUDE_DIR = Path(os.environ.get("BATON_CLAUDE_DIR") or HERE.parent)
STATE_DIR = HERE / "statusline-state"
USAGE_CACHE = STATE_DIR / "usage-cache.json"
WINDOWS = {"five": 5 * 3600, "week": 7 * 86400}  # window name -> length in seconds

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
    if exp <= now:
        return "\033[33m⚠ cache cold: /compact before your next message (ctx %d%%)\033[0m" % ctx
    if exp - now <= NUDGE_SOON_S:
        return "\033[33m⚠ /compact before cache expires in %dm (ctx %d%%)\033[0m" % (max(1, int((exp - now + 59) // 60)), ctx)
    return ""


def git(d, *args):
    try:
        return subprocess.run(["git", "-C", d, *args], capture_output=True, text=True, timeout=1).stdout
    except Exception:
        return ""


_TS = re.compile(r"(\d+)-(\d+)-(\d+)T(\d+):(\d+):(\d+)(\.\d+)?")


def parse_ts(s):
    """ISO-8601 UTC ('2026-11-29T10:12:03.123Z') -> epoch seconds, or None."""
    m = _TS.match(s) if isinstance(s, str) else None
    if not m:
        return None
    y, mo, d, h, mi, se = (int(x) for x in m.groups()[:6])
    return calendar.timegm((y, mo, d, h, mi, se, 0, 0, 0)) + (float(m.group(7)) if m.group(7) else 0.0)


def _fresh(start):
    return {"start": start, "sum": 0.0, "off": 0, "id": None, "c": 0.0}


def _scan_file(path, size, mtime, ent, wins, chat=False):
    """Bring one file's partial sums up to date; returns the (possibly new) entry.

    ent = {"size", "mtime", "w": {name: {"start", "sum", "off", "id", "c"}}, "m": {...}}; "off" is the byte offset
    of the first unread line, "id"/"c" the last message id seen and the cost it contributed (for duplicate ids).
    "m" (only for this chat's files) is the non-windowed per-model bucket: {"off", "id", "c", "fam", "s": {family: $}}.
    """
    shrunk = ent is not None and size < ent.get("size", 0)
    old = {} if ent is None or shrunk else ent.get("w") or {}
    w = {}
    for name, start in wins.items():
        if mtime < start:                       # nothing in this file can fall inside the window
            continue
        st = old.get(name)
        w[name] = dict(st) if st and st.get("start") == start else _fresh(start)
    new = {"size": size, "mtime": mtime, "w": w}
    ms = None
    if chat:
        om = None if ent is None or shrunk else ent.get("m")
        ms = {"off": 0, "id": None, "c": 0.0, "fam": None, "s": {}}
        if isinstance(om, dict):
            ms.update(om)
            ms["s"] = dict(ms["s"])
        new["m"] = ms
    todo = {n: st for n, st in w.items() if st["off"] < size}
    offs = [st["off"] for st in todo.values()]
    if ms is not None and ms["off"] < size:
        offs.append(ms["off"])
    if not offs:
        return new
    pos = min(offs)
    with open(path, "rb") as fh:
        fh.seek(pos)
        for line in fh:
            if not line.endswith(b"\n"):
                break                           # incomplete trailing line: leave it for the next run
            lstart, pos = pos, pos + len(line)
            if b'"usage"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            m = o.get("message") if isinstance(o, dict) else None
            u = m.get("usage") if isinstance(m, dict) else None
            if o.get("type") != "assistant" or not isinstance(u, dict):
                continue
            model = (m.get("model") or "").lower()
            fam = next((f for f in PRICES if f in model), "opus")
            c_full = cost(u, fam)
            ts = parse_ts(o.get("timestamp"))
            mid = m.get("id") or o.get("uuid")
            for st in todo.values():
                if st["off"] > lstart:
                    continue
                c = c_full if ts is not None and ts >= st["start"] else 0.0
                st["sum"] += c - st["c"] if mid is not None and mid == st["id"] else c
                st["id"], st["c"] = mid, c
            if ms is not None and ms["off"] <= lstart:
                if mid is not None and mid == ms["id"] and ms["fam"] in ms["s"]:
                    ms["s"][ms["fam"]] -= ms["c"]
                ms["s"][fam] = ms["s"].get(fam, 0.0) + c_full
                ms["id"], ms["c"], ms["fam"] = mid, c_full, fam
    for st in todo.values():
        st["off"] = max(st["off"], pos)
    if ms is not None:
        ms["off"] = max(ms["off"], pos)
    return new


def scan_usage(wins, sid):
    """({window: (all_cost, this_chat_cost)}, {family: this_chat_cost}) in API-equivalent $.

    Window sums cover messages at/after each window start; the per-model sums cover this chat's whole main
    transcript plus its subagents. Incremental: per transcript file the cache keeps, per window (and for this
    chat's files the per-model bucket), the running sums and the byte offset of the first unread complete line.
    A file that shrank or a window whose start moved is rescanned from 0 (for that window); files not modified
    since the earliest window start are skipped (unless they belong to this chat); entries of vanished files are
    dropped. With no windows only this chat's files are touched and other cache entries are kept as they are.
    """
    proj = str(CLAUDE_DIR / "projects") + os.sep
    files = glob.glob(proj + "*" + os.sep + "*.jsonl") + glob.glob(proj + "*" + os.sep + "*" + os.sep + "subagents" + os.sep + "*.jsonl")
    earliest = min(wins.values()) if wins else None
    try:
        cache = json.loads(USAGE_CACHE.read_text())
        old = cache["files"] if isinstance(cache, dict) and isinstance(cache.get("files"), dict) else {}
    except (OSError, ValueError, KeyError):
        old = {}

    def is_chat(key):
        parts = key.split(os.sep)
        return (len(parts) == 2 and parts[1] == sid + ".jsonl") or \
            (len(parts) == 4 and parts[1] == sid and parts[2] == "subagents")

    fresh, dirty = ({} if wins else dict(old)), False
    for f in files:
        key = f[len(proj):]
        chat = is_chat(key)
        try:
            stt = os.stat(f)
        except OSError:
            continue
        if not chat and (earliest is None or stt.st_mtime < earliest):
            continue
        ent = old.get(key)
        try:
            new = _scan_file(f, stt.st_size, stt.st_mtime, ent, wins, chat)
        except OSError:
            continue
        fresh[key] = new
        dirty = dirty or new != ent
    dirty = dirty or fresh.keys() != old.keys()
    if dirty:
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            tmp = USAGE_CACHE.with_name("usage-cache.json.%d.tmp" % os.getpid())
            tmp.write_text(json.dumps({"v": 1, "files": fresh}))
            os.replace(str(tmp), str(USAGE_CACHE))
        except OSError:
            pass
    out = {}
    for name in wins:
        tot = chat = 0.0
        for key, ent in fresh.items():
            st = (ent.get("w") or {}).get(name)
            if not st:
                continue
            c = max(st["sum"], 0.0)
            tot += c
            if is_chat(key):
                chat += c
        out[name] = (tot, chat)
    models = {}
    for key, ent in fresh.items():
        if is_chat(key) and isinstance(ent.get("m"), dict):
            for fam, c in ent["m"]["s"].items():
                models[fam] = models.get(fam, 0.0) + c
    return out, {f: c for f, c in models.items() if round(c, 2) > 0}


def tidy_state(now):
    """Delete state files (other than the usage cache) untouched for 8 days."""
    cutoff = now - 8 * 86400
    for f in STATE_DIR.iterdir():
        if f.is_file() and f.name != USAGE_CACHE.name and f.stat().st_mtime < cutoff:
            f.unlink()


def pct1(p):
    return "%.1f" % p if p < 10 else "%d" % round(p)


def models_text(models):
    """'opus $2.60 · sonnet $0.41' sorted by cost desc ($0.00 families already dropped)."""
    return " · ".join("%s $%.2f" % (f, c) for f, c in sorted(models.items(), key=lambda kv: -kv[1]))


def model_breakdown(sid):
    """{family: $} for this chat (main transcript + subagents), {} when unavailable."""
    if not sid or sid == "none":
        return {}
    try:
        return scan_usage({}, sid)[1]
    except Exception:
        return {}


def chat_segment(sid, five, five_r, week, week_r, cst, has_cost, now):
    """'this chat $3.02 (opus $2.60 · sonnet $0.41) ≈ 20% of 5h · 0.6% of week' (parts without data are dropped)."""
    parts = []
    models = {}
    wins = {}
    if five >= 0 and five_r > 0:
        wins["five"] = int(five_r - WINDOWS["five"])
    if week >= 0 and week_r > 0:
        wins["week"] = int(week_r - WINDOWS["week"])
    if sid and sid != "none":
        try:
            try:
                tidy_state(now)
            except OSError:
                pass
            res, models = scan_usage(wins, sid)
            for name, label, used in (("five", "5h", five), ("week", "week", week)):
                if name in res:
                    tot, chat = res[name]
                    parts.append("%s%% of %s" % (pct1(used * chat / tot if tot > 0 else 0.0), label))
        except Exception:
            parts, models = [], {}
    total = sum(models.values()) if models else (cst if has_cost else None)
    head = ""
    if total is not None:
        head = "\033[32m$%.2f\033[0m" % total
        if models:
            head += " (%s)" % models_text(models)
    segs = [x for x in (head, "≈ " + " · ".join(parts) if parts else "") if x]
    return "this chat " + " ".join(segs) if segs else ""


def fmt_size(n):
    n = int(n)
    return "%gM" % (n / 1e6) if n >= 1000000 and n % 100000 == 0 else "%dk" % (n // 1000)


def render(j, nud=""):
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
    has_cost = g("cost", "total_cost_usd") is not None
    d = g("workspace", "current_dir") or j.get("cwd") or "."
    pc = j.get("prompt_cache") or {}
    exp = num(pc.get("expires_at"))
    hit_raw = pc.get("hit_ratio")
    sid = str(j.get("session_id") or "none")

    sep = "  " + dim("│") + "  "

    first = "%s·%s  %s %s" % (model, effort, dim("ctx"), bar(ctx))
    if ctx_size > 0:
        first += " %s %s" % (dim("of"), fmt_size(ctx_size))
    l1 = [first]
    if five >= 0:
        l1.append("%s %s %s %s" % (dim("5h"), bar(five), dim("↻"), left(five_r, now)))
    if week >= 0:
        l1.append("%s %s %s %s" % (dim("week"), bar(week), dim("↻"), left(week_r, now)))

    branch = git(d, "branch", "--show-current").strip()
    dirty = "*" if git(d, "status", "--porcelain").strip() else ""
    home = os.path.expanduser("~")
    shown = "~" + d[len(home):] if d == home or d.startswith(home + "/") else d
    l2 = [shown + (" %s %s%s" % (dim("⎇"), branch, dirty) if branch else "")]
    if exp > now:
        c = "cache \033[32mwarm till %s\033[0m" % time.strftime("%H:%M", time.localtime(exp))
        if hit_raw is not None:
            c += " %s %d%% hit" % (dim("·"), int(num(hit_raw) * 100))
        l2.append(c)
    else:
        l2.append("cache \033[33mcold\033[0m")
    try:
        chat = chat_segment(sid, five, five_r, week, week_r, cst, has_cost, now)
    except Exception:
        chat = ""
    if chat:
        l2.append(chat)
    lines = [sep.join(l1), sep.join(l2)]
    if nud:
        lines.append(nud)
    return "\n".join(lines)


def dim(s):
    return "\033[2m%s\033[0m" % s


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
        md = models_text(model_breakdown(str(j.get("session_id") or "")))
        extra = "  ".join(x for x in ("this chat: " + md if md else "", nud) if x)
        if extra:
            print(extra)
        return
    print(render(j, nud))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("baton")
