#!/usr/bin/env python3
"""Baton installer + stats. Append-only: never overwrites or reorders what the user has.

Usage: baton.py <plan|apply|uninstall|stats> [--claude-dir DIR] [--json]
                [--resolve ID=CHOICE ...] [--session ID] [--days N]
Stdlib only.
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ASSETS = SKILL_DIR / "assets"

# API list prices as of 2026-11, $/MTok. Dollars are API-equivalent (what the same
# tokens would cost on the API), not what a subscription actually bills.
PRICES = {  # (input, output, cache read)
    "opus": (4.0, 20.0, 0.20),
    "sonnet": (2.0, 10.0, 0.10),
    "haiku": (0.10, 0.50, 0.01),
}
CACHE_WRITE_1H = 2.0   # x input price
CACHE_WRITE_5M = 1.25  # x input price

BLOCK_RE = re.compile(r"<!-- baton:start v\d+ -->.*?<!-- baton:end -->", re.S)
START_RE = re.compile(r"<!-- baton:start v\d+ -->")
END_MARK = "<!-- baton:end -->"
WARN_RE = re.compile(r"model routing|delegate|subagent|concise", re.I)

# id, asset path (relative to skill dir), target (relative to claude dir)
FILES = [
    ("agents/implementer.md", "assets/agents/implementer.md", "agents/implementer.md"),
    ("agents/doc-writer.md", "assets/agents/doc-writer.md", "agents/doc-writer.md"),
    ("output-styles/concise.md", "assets/output-styles/concise.md", "output-styles/concise.md"),
    ("skills/senior-notes/SKILL.md", "assets/skills/senior-notes/SKILL.md", "skills/senior-notes/SKILL.md"),
    ("baton/statusline.py", "scripts/statusline.py", "baton/statusline.py"),
    ("baton/precompact.py", "assets/hooks/precompact.py", "baton/precompact.py"),
    ("baton/effort.py", "assets/hooks/effort.py", "baton/effort.py"),
]
SCRIPT_IDS = ("baton/statusline.py", "baton/precompact.py", "baton/effort.py")  # plain scripts: no install-as, made executable
HOOK_ID = "hooks.PreCompact"
# settings id, event name, script under <claude-dir>/baton/
HOOKS = [
    (HOOK_ID, "PreCompact", "precompact.py"),
    ("hooks.UserPromptSubmit", "UserPromptSubmit", "effort.py"),
]
HOOK_IDS = tuple(h[0] for h in HOOKS)


# ---------------------------------------------------------------- helpers
def sha(b):
    return hashlib.sha256(b).hexdigest()


def read_bytes(p):
    try:
        return Path(p).read_bytes()
    except OSError:
        return None


def ts():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def default_dir():
    return Path(os.path.expanduser("~/.claude"))


def statusline_command(cd):
    if Path(cd).resolve() == default_dir().resolve():
        return "python3 ~/.claude/baton/statusline.py"
    return "python3 %s" % (Path(cd) / "baton" / "statusline.py")


def expected_statusline(cd):
    return {"type": "command", "command": statusline_command(cd), "padding": 0, "refreshInterval": 30}


def hook_command(cd, script):
    if Path(cd).resolve() == default_dir().resolve():
        return "python3 ~/.claude/baton/%s" % script
    return "python3 %s" % (Path(cd) / "baton" / script)


def expected_hook(cd, script):
    return {"hooks": [{"type": "command", "command": hook_command(cd, script)}]}


def hook_cmds(entry):
    hs = entry.get("hooks") if isinstance(entry, dict) else None
    return [h.get("command") for h in hs if isinstance(h, dict)] if isinstance(hs, list) else []


def manifest_path(cd):
    return Path(cd) / "baton" / "manifest.json"


def load_manifest(cd):
    try:
        return json.loads(manifest_path(cd).read_text())
    except (OSError, ValueError):
        return {"version": 1, "dirs": [], "files": {}, "claude_md": None, "settings": None, "extras": []}


def save_manifest(cd, m, ctx):
    m["updated_at"] = ts()
    m.setdefault("installed_at", m["updated_at"])
    mkdirs(cd, manifest_path(cd).parent, m)
    manifest_path(cd).write_text(json.dumps(m, indent=2) + "\n")


def mkdirs(cd, d, m):
    """Create directory d (and parents under cd), recording the ones baton created."""
    d = Path(d)
    todo = []
    while not d.exists():
        todo.append(d)
        d = d.parent
    for p in reversed(todo):
        p.mkdir()
        rel = str(p.relative_to(cd))
        if rel not in m["dirs"]:
            m["dirs"].append(rel)


def backup(path, ctx):
    """Copy path to <path>.baton-bak-<UTC ts> before any write to an existing file."""
    path = Path(path)
    dest = Path("%s.baton-bak-%s" % (path, ts()))
    n = 2
    while dest.exists():
        dest = Path("%s.baton-bak-%s-%d" % (path, ts(), n))
        n += 1
    shutil.copy2(path, dest)
    ctx["backups"].append(str(dest))
    return str(dest)


def alt_path(cd, rel, want):
    """Non-clashing install-as target for rel, reusing one that already holds `want`."""
    p = Path(rel)
    if p.name == "SKILL.md":
        cands = [p.parent.parent / (p.parent.name + sfx) / "SKILL.md" for sfx in ("-baton", "-baton-2", "-baton-3")]
    else:
        cands = [p.with_name(p.stem + sfx + p.suffix) for sfx in ("-baton", "-baton-2", "-baton-3")]
    for c in cands:
        cur = read_bytes(Path(cd) / c)
        if cur is None or cur == want:
            return str(c)
    return str(cands[-1])


def rename_in_frontmatter(data, suffix="-baton"):
    txt = data.decode("utf-8")
    return re.sub(r"^name:[ \t]*(.*?)[ \t]*$", lambda m: "name: %s%s" % (m.group(1), suffix), txt, count=1, flags=re.M).encode("utf-8")


def block_text():
    return (ASSETS / "claude-md-block.md").read_text().strip("\n")


# ---------------------------------------------------------------- plan
def plan(cd):
    cd = Path(cd)
    m = load_manifest(cd)
    items, warnings = [], []

    for iid, asset, rel in FILES:
        want = (SKILL_DIR / asset).read_bytes()
        cur = read_bytes(cd / rel)
        it = {"id": iid, "kind": "file", "target": str(cd / rel), "choices": [], "detail": ""}
        if cur is None:
            it["status"] = "create"
        elif cur == want:
            it["status"] = "identical"
        else:
            rec = m["files"].get(iid)
            altp = rec and rec.get("mode") == "install-as" and rec["path"]
            altb = altp and read_bytes(cd / altp)
            if altp and altb is not None and altb == (rename_in_frontmatter(want) if iid not in SCRIPT_IDS else want):
                it["status"] = "identical"
                it["detail"] = "your file kept; baton copy installed as %s" % altp
            else:
                it["status"] = "conflict"
                it["detail"] = "exists and differs"
                it["choices"] = ["keep", "replace"] if iid in SCRIPT_IDS else ["keep", "install-as", "replace"]
        items.append(it)

    # CLAUDE.md
    cmd = cd / "CLAUDE.md"
    it = {"id": "CLAUDE.md", "kind": "claude_md", "target": str(cmd), "choices": [], "detail": ""}
    txt = cmd.read_text() if cmd.exists() else None
    want = block_text()
    if txt is None or not START_RE.search(txt):
        it["status"] = "create"
        it["detail"] = "append block" + ("" if txt is not None else " (new file)")
    else:
        mm = BLOCK_RE.search(txt)
        if mm and mm.group(0).strip() == want:
            it["status"] = "identical"
        elif mm:
            it["status"] = "conflict"
            it["detail"] = "baton block present but differs (other version)"
            it["choices"] = ["keep", "replace-block"]
        else:
            it["status"] = "conflict"
            it["detail"] = "baton start marker without end marker; fix by hand"
            it["choices"] = ["keep"]
    items.append(it)
    if txt:
        inblock = False
        for n, line in enumerate(txt.splitlines(), 1):
            if START_RE.search(line):
                inblock = True
            if not inblock and WARN_RE.search(line):
                warnings.append({"id": "warning:%d" % n, "line": n, "text": line.strip()[:200],
                                 "detail": "may compete with baton's routing/output instructions"})
            if END_MARK in line:
                inblock = False

    # settings.json
    sp = cd / "settings.json"
    data, bad = {}, False
    if sp.exists():
        try:
            data = json.loads(sp.read_text())
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            bad = True
    for key, want_v, choices in (("outputStyle", "Concise", ["keep", "replace"]),
                                 ("statusLine", expected_statusline(cd), ["keep", "replace", "wrap"])):
        it = {"id": key, "kind": "settings", "target": str(sp), "choices": [], "detail": ""}
        if bad:
            it.update(status="conflict", choices=["keep"], detail="settings.json is not valid JSON; baton will not touch it")
        elif key not in data:
            it["status"] = "create"
        elif data[key] == want_v:
            it["status"] = "identical"
        else:
            it["status"] = "conflict"
            it["detail"] = "current: %s" % json.dumps(data[key])
            it["choices"] = list(choices)
            if key == "statusLine" and not (isinstance(data[key], dict) and isinstance(data[key].get("command"), str)):
                it["choices"] = ["keep", "replace"]
        items.append(it)

    for hid, event, script in HOOKS:
        it = {"id": hid, "kind": "settings", "target": str(sp), "choices": [], "detail": ""}
        hooks = data.get("hooks")
        lst = hooks.get(event) if isinstance(hooks, dict) else None
        if bad:
            it.update(status="conflict", choices=["keep"], detail="settings.json is not valid JSON; baton will not touch it")
        elif ("hooks" in data and not isinstance(hooks, dict)) or (isinstance(hooks, dict) and event in hooks and not isinstance(lst, list)):
            it.update(status="conflict", choices=["keep"], detail="hooks / hooks.%s has an unexpected shape; baton will not touch it" % event)
        elif any(hook_command(cd, script) in hook_cmds(e) for e in (lst or [])):
            it["status"] = "identical"
        else:
            it["status"] = "create"
            n = sum(len(hook_cmds(e)) for e in (lst or []))
            if n:
                it["detail"] = "appends alongside %d existing %s hook%s" % (n, event, "" if n == 1 else "s")
        items.append(it)
    return items, warnings


def env_notes():
    notes = []
    v = os.environ.get("CLAUDE_CODE_EFFORT_LEVEL")
    if v:
        notes.append("CLAUDE_CODE_EFFORT_LEVEL=%s is set: it forces one effort level for the main session and all subagents; "
                     "Baton's per-task effort will not apply (your choice is respected)" % v)
    v = os.environ.get("CLAUDE_CODE_SUBAGENT_EFFORT")
    if v:
        notes.append("CLAUDE_CODE_SUBAGENT_EFFORT=%s is set: it sets the default subagent effort where Baton passes none" % v)
    return notes


def print_plan(items, warnings, notes=()):
    w = max(len(i["id"]) for i in items)
    for i in items:
        extra = ("  [%s]" % "/".join(i["choices"])) if i["choices"] else ""
        print("%-*s  %-9s %s%s" % (w, i["id"], i["status"], i["detail"], extra))
    for x in warnings:
        print("warning  CLAUDE.md:%d  %s" % (x["line"], x["text"]))
    c = {s: sum(1 for i in items if i["status"] == s) for s in ("create", "identical", "conflict")}
    for n in notes:
        print("note: " + n)
    print("-> %d to create, %d identical, %d conflicts, %d warnings" % (c["create"], c["identical"], c["conflict"], len(warnings)))


# ---------------------------------------------------------------- apply
def apply(cd, resolves):
    cd = Path(cd)
    items, warnings = plan(cd)
    m = load_manifest(cd)
    ctx = {"backups": [], "changes": [], "unresolved": []}
    dirty = False

    for it in items:
        iid, st = it["id"], it["status"]
        choice = resolves.get(iid)
        if st == "conflict":
            if choice is None or choice == "keep" or choice not in it["choices"]:
                if choice not in (None, "keep"):
                    ctx["unresolved"].append({"id": iid, "reason": "invalid choice %r (valid: %s)" % (choice, ", ".join(it["choices"]))})
                elif choice is None:
                    ctx["unresolved"].append({"id": iid, "reason": "conflict kept (no choice given)", "choices": it["choices"]})
                continue
        elif st == "identical":
            continue

        if it["kind"] == "file":
            asset = next(a for i, a, r in FILES if i == iid)
            rel = next(r for i, a, r in FILES if i == iid)
            want = (SKILL_DIR / asset).read_bytes()
            mode, bak = "created", None
            if st == "conflict" and choice == "install-as":
                want = rename_in_frontmatter(want)
                rel = alt_path(cd, rel, want)
                mode = "install-as"
            elif st == "conflict" and choice == "replace":
                bak = backup(cd / rel, ctx)
                mode = "replaced"
            dest = cd / rel
            if dest.exists() and dest.read_bytes() == want:
                pass
            else:
                mkdirs(cd, dest.parent, m)
                dest.write_bytes(want)
                if iid in SCRIPT_IDS:
                    dest.chmod(0o755)
                dirty = True
                ctx["changes"].append("%s %s" % (mode, dest))
            m["files"][iid] = {"path": rel, "sha256": sha(want), "mode": mode, "backup": bak}

        elif it["kind"] == "claude_md":
            cmd = cd / "CLAUDE.md"
            want = block_text()
            rec = {"path": str(cmd), "created_file": False, "appended_text": None, "mode": None, "backup": None}
            if st == "create":
                if cmd.exists():
                    old = cmd.read_text()
                    rec["backup"] = backup(cmd, ctx)
                    sep = "" if old == "" else ("\n" if old.endswith("\n") else "\n\n")
                    appended = sep + want + "\n"
                    new = old + appended
                else:
                    rec["created_file"] = True
                    appended = want + "\n"
                    new = appended
                rec["appended_text"] = appended
                rec["mode"] = "appended"
            else:  # replace-block: only text between (and including) the markers
                old = cmd.read_text()
                rec["backup"] = backup(cmd, ctx)
                new = BLOCK_RE.sub(lambda _m: want, old, count=1)
                rec["mode"] = "replaced-block"
            mkdirs(cd, cmd.parent, m)
            cmd.write_text(new)
            rec["written_sha"] = sha(new.encode())
            m["claude_md"] = rec
            dirty = True
            ctx["changes"].append("%s CLAUDE.md block" % rec["mode"])

    # settings (single write for all keys)
    sp = cd / "settings.json"
    todo = [it for it in items if it["kind"] == "settings" and (it["status"] == "create" or
            (it["status"] == "conflict" and resolves.get(it["id"]) in it["choices"] and resolves[it["id"]] != "keep"))]
    if todo:
        existed = sp.exists()
        data = json.loads(sp.read_text()) if existed else {}
        srec = m.get("settings") or {"created_file": not existed, "backup": None, "keys": {}}
        if existed:
            b = backup(sp, ctx)
            if srec["backup"] is None:
                srec["backup"] = b
        for it in todo:
            key, choice = it["id"], resolves.get(it["id"])
            if key in HOOK_IDS:
                _, event, script = next(h for h in HOOKS if h[0] == key)
                made_hooks = "hooks" not in data
                hooks = data.setdefault("hooks", {})
                made_list = event not in hooks
                entry = expected_hook(cd, script)
                hooks.setdefault(event, []).append(entry)
                srec["keys"][key] = {"action": "appended", "written": entry,
                                     "created_hooks": made_hooks, "created_list": made_list}
                ctx["changes"].append("settings.%s appended" % key)
                continue
            want_v = "Concise" if key == "outputStyle" else expected_statusline(cd)
            rec = {"action": "added" if key not in data else "replaced", "original": data.get(key), "written": want_v}
            if key == "statusLine" and choice == "wrap":
                wf = cd / "baton" / "wrapped_statusline.txt"
                mkdirs(cd, wf.parent, m)
                wf.write_text(data[key]["command"])
                if "baton/wrapped_statusline.txt" not in m["extras"]:
                    m["extras"].append("baton/wrapped_statusline.txt")
                rec["action"] = "wrapped"
            data[key] = want_v
            srec["keys"][key] = rec
            ctx["changes"].append("settings.%s %s" % (key, rec["action"]))
        mkdirs(cd, sp.parent, m)
        out = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        sp.write_text(out)
        srec["written_sha"] = sha(out.encode())
        m["settings"] = srec
        dirty = True

    if dirty:
        save_manifest(cd, m, ctx)
    return ctx, warnings


# ---------------------------------------------------------------- uninstall
def uninstall(cd):
    cd = Path(cd)
    mp = manifest_path(cd)
    if not mp.exists():
        return ["no manifest at %s; nothing to uninstall" % mp]
    m = load_manifest(cd)
    log = []

    # files
    for iid, rec in m.get("files", {}).items():
        p = cd / rec["path"]
        cur = read_bytes(p)
        if cur is None:
            continue
        if sha(cur) != rec["sha256"]:
            log.append("skipped (modified since install): %s" % p)
            continue
        p.unlink()
        log.append("removed %s" % p)
        if rec.get("backup") and Path(rec["backup"]).exists():
            shutil.copy2(rec["backup"], p)
            log.append("restored original %s from %s" % (p, rec["backup"]))

    # CLAUDE.md
    rec = m.get("claude_md")
    if rec:
        cmd = Path(rec["path"])
        cur = read_bytes(cmd)
        if cur is not None:
            if sha(cur) == rec["written_sha"] and rec.get("created_file"):
                cmd.unlink()
                log.append("removed %s (baton created it)" % cmd)
            elif sha(cur) == rec["written_sha"] and rec.get("backup") and Path(rec["backup"]).exists():
                shutil.copy2(rec["backup"], cmd)
                log.append("restored %s from %s" % (cmd, rec["backup"]))
            else:
                txt = cur.decode("utf-8")
                at = rec.get("appended_text")
                if at and at in txt:
                    i = txt.rindex(at)
                    txt = txt[:i] + txt[i + len(at):]
                else:
                    txt = BLOCK_RE.sub("", txt, count=1)
                if rec.get("created_file") and not txt.strip():
                    cmd.unlink()
                else:
                    cmd.write_text(txt)
                log.append("removed baton block from %s" % cmd)

    # settings
    rec = m.get("settings")
    if rec:
        sp = cd / "settings.json"
        cur = read_bytes(sp)
        if cur is not None:
            if sha(cur) == rec["written_sha"] and rec.get("created_file"):
                sp.unlink()
                log.append("removed %s (baton created it)" % sp)
            elif sha(cur) == rec["written_sha"] and rec.get("backup") and Path(rec["backup"]).exists():
                shutil.copy2(rec["backup"], sp)
                log.append("restored %s from %s" % (sp, rec["backup"]))
            else:
                try:
                    data = json.loads(cur.decode("utf-8"))
                except ValueError:
                    data = None
                    log.append("skipped settings.json (not valid JSON now)")
                if data is not None:
                    for key, kr in rec["keys"].items():
                        if key in HOOK_IDS:
                            event = next(h[1] for h in HOOKS if h[0] == key)
                            hooks = data.get("hooks")
                            lst = hooks.get(event) if isinstance(hooks, dict) else None
                            if isinstance(lst, list) and kr["written"] in lst:
                                lst.remove(kr["written"])
                                if not lst and kr.get("created_list"):
                                    del hooks[event]
                                if not hooks and kr.get("created_hooks"):
                                    del data["hooks"]
                                log.append("settings.%s entry removed" % key)
                        elif key in data and data[key] == kr["written"]:
                            if kr["action"] == "added":
                                del data[key]
                            else:
                                data[key] = kr["original"]
                            log.append("settings.%s reverted" % key)
                    if rec.get("created_file") and not data:
                        sp.unlink()
                    else:
                        sp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    for rel in m.get("extras", []):
        p = cd / rel
        if p.exists():
            p.unlink()
            log.append("removed %s" % p)
    st = cd / "baton" / "statusline-state"
    if st.is_dir():
        shutil.rmtree(st)
        log.append("removed %s" % st)
    mp.unlink()
    for rel in reversed(m.get("dirs", [])):
        try:
            (cd / rel).rmdir()
            log.append("removed empty dir %s" % (cd / rel))
        except OSError:
            pass
    leftovers = sorted(glob.glob(str(cd / "**" / "*.baton-bak-*"), recursive=True))
    if leftovers:
        log.append("backups kept (delete when happy): " + ", ".join(leftovers))
    return log


# ---------------------------------------------------------------- stats
def family(model):
    s = (model or "").lower()
    for f in PRICES:
        if f in s:
            return f
    return None


def usage_cost(u, fam):
    pin, pout, pcr = PRICES[fam]
    cc = u.get("cache_creation") or {}
    total_cc = u.get("cache_creation_input_tokens") or 0
    c1h = cc.get("ephemeral_1h_input_tokens") or 0
    c5m = cc.get("ephemeral_5m_input_tokens")
    if c5m is None:
        c5m = max(total_cc - c1h, 0)
    return ((u.get("input_tokens") or 0) * pin + (u.get("output_tokens") or 0) * pout
            + (u.get("cache_read_input_tokens") or 0) * pcr
            + c1h * pin * CACHE_WRITE_1H + c5m * pin * CACHE_WRITE_5M) / 1e6


def subagent_files(cd, session=None, days=None):
    cd = str(cd)
    pat = os.path.join(cd, "projects", "*", session or "*", "subagents", "*.jsonl")
    return _recent(glob.glob(pat), days)


def main_files(cd, session=None, days=None):
    pat = os.path.join(str(cd), "projects", "*", (session or "*") + ".jsonl")
    return _recent(glob.glob(pat), days)


def _recent(files, days):
    if days:
        cutoff = datetime.datetime.now().timestamp() - days * 86400
        files = [f for f in files if os.path.getmtime(f) >= cutoff]
    return sorted(files)


def collect(cd, session=None, days=None):
    """Return (subagent rows {(agent, model, effort): stats}, sessions seen, by-model {family: stats}).

    By-model covers main-session transcripts and subagents; the subagent rows only subagents.
    A message id is counted once (the copy with the most output tokens wins).
    """
    seen = {}
    jobs = [(f, True) for f in subagent_files(cd, session, days)] + [(f, False) for f in main_files(cd, session, days)]
    for f, is_sub in jobs:
        meta = {}
        if is_sub:
            try:
                meta = json.loads(open(f[:-6] + ".meta.json").read())
            except (OSError, ValueError):
                pass
        agent = meta.get("agentType") or "?"
        effort = meta.get("effort") or "-"
        sess = Path(f).parent.parent.name if is_sub else Path(f).stem
        try:
            fh = open(f)
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                msg = o.get("message") or {}
                u = msg.get("usage")
                if o.get("type") != "assistant" or not u:
                    continue
                mid = msg.get("id") or o.get("uuid")
                prev = seen.get(mid)
                if prev and (prev["usage"].get("output_tokens") or 0) >= (u.get("output_tokens") or 0):
                    continue
                seen[mid] = {"usage": u, "model": msg.get("model"), "agent": agent, "effort": effort, "session": sess,
                             "file": f, "sub": is_sub}
    rows, sessions, models = {}, {}, {}
    for r in seen.values():
        u = r["usage"]
        fam = family(r["model"])
        if fam is None:
            if not (u.get("output_tokens") or u.get("input_tokens")):
                continue
            fam = "opus"  # unknown model: price at Opus so savings are never overstated
        cc = u.get("cache_creation_input_tokens") or 0
        m = models.setdefault(fam, {"model": fam, "calls": 0, "input": 0, "out": 0, "cost": 0.0})
        m["calls"] += 1
        m["input"] += (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + cc
        m["out"] += u.get("output_tokens") or 0
        m["cost"] += usage_cost(u, fam)
        if not r["sub"]:
            continue
        k = (r["agent"], r["model"] or "?", r["effort"])
        row = rows.setdefault(k, {"calls": 0, "out": 0, "actual": 0.0, "opus": 0.0})
        row["calls"] += 1
        row["out"] += u.get("output_tokens") or 0
        row["actual"] += usage_cost(u, fam)
        row["opus"] += usage_cost(u, "opus")
        sessions[r["session"]] = Path(r["file"]).parent.parent.parent.name
    return rows, sessions, models


def _result_text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(b.get("text", "") for b in c if isinstance(b, dict))
    return ""


def overhead(cd, sessions):
    """Estimate parent-session cost of briefing subagents and reading their results (Opus rates)."""
    pin, pout, _ = PRICES["opus"]
    total, n = 0.0, 0
    for sess, proj in sessions.items():
        p = Path(cd) / "projects" / proj / (sess + ".jsonl")
        if not p.exists():
            continue
        ids = set()
        with open(p) as fh:
            for line in fh:
                if "tool_use" not in line and "tool_result" not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if o.get("isSidechain"):
                    continue
                c = (o.get("message") or {}).get("content")
                if not isinstance(c, list):
                    continue
                for b in c:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task") and b.get("id") not in ids:
                        ids.add(b["id"])
                        n += 1
                        total += len(json.dumps(b.get("input", {}))) / 4 * pout / 1e6
                    elif b.get("type") == "tool_result" and b.get("tool_use_id") in ids:
                        total += len(_result_text(b.get("content"))) / 4 * pin / 1e6
    return total, n


def stats(cd, session=None, days=None):
    rows, sessions, models = collect(cd, session, days)
    actual = sum(r["actual"] for r in rows.values())
    opus = sum(r["opus"] for r in rows.values())
    ovh, spawns = overhead(cd, sessions)
    total = sum(m["cost"] for m in models.values())
    by_model = sorted(models.values(), key=lambda m: -m["cost"])
    for m in by_model:
        m["share_pct"] = m["cost"] / total * 100 if total else 0.0
    return {
        "by_model": by_model,
        "rows": [{"agent": k[0], "model": k[1], "effort": k[2], **v} for k, v in sorted(rows.items())],
        "actual": actual, "opus_equiv": opus, "pct_saved": (1 - actual / opus) * 100 if opus else 0.0,
        "overhead_est": ovh, "spawns": spawns, "net_saved_est": opus - actual - ovh,
    }


def _table(tbl, nleft, rule_after):
    w = [max(len(r[i]) for r in tbl) for i in range(len(tbl[0]))]
    for n, r in enumerate(tbl):
        print("  ".join(c.ljust(w[i]) if i < nleft else c.rjust(w[i]) for i, c in enumerate(r)))
        if n in rule_after:
            print("  ".join("-" * x for x in w))


def print_stats(s):
    print("By model (API-equivalent $)")
    bm = s["by_model"]
    if bm:
        tbl = [("model", "calls", "input tok", "out tok", "$", "share")]
        tbl += [(m["model"], "{:,}".format(m["calls"]), "{:,}".format(m["input"]), "{:,}".format(m["out"]),
                 "%.2f" % m["cost"], "%.0f%%" % m["share_pct"]) for m in bm]
        tbl.append(("TOTAL", "{:,}".format(sum(m["calls"] for m in bm)), "{:,}".format(sum(m["input"] for m in bm)),
                    "{:,}".format(sum(m["out"] for m in bm)), "%.2f" % sum(m["cost"] for m in bm), "100%"))
        _table(tbl, 1, (0, len(tbl) - 2))
    else:
        print("No usage found.")
    print("\nSubagents")
    if not s["rows"]:
        print("No subagent usage found.")
        return
    hdr = ("agent", "model", "effort", "calls", "out tok", "actual $", "on-Opus $")
    tbl = [hdr] + [(r["agent"], r["model"], r["effort"], str(r["calls"]), "{:,}".format(r["out"]),
                    "%.2f" % r["actual"], "%.2f" % r["opus"]) for r in s["rows"]]
    tbl.append(("TOTAL", "", "", str(sum(r["calls"] for r in s["rows"])), "{:,}".format(sum(r["out"] for r in s["rows"])),
                "%.2f" % s["actual"], "%.2f" % s["opus_equiv"]))
    _table(tbl, 3, (0, len(tbl) - 2))
    print("\nIf the subagents' work had run on Opus: $%.2f instead of $%.2f (saved ~$%.2f after ~$%.2f orchestration overhead, estimate)"
          % (s["opus_equiv"], s["actual"], s["net_saved_est"], s["overhead_est"]))


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description="Baton installer and stats")
    ap.add_argument("cmd", choices=["plan", "apply", "uninstall", "stats"])
    ap.add_argument("--claude-dir", default=str(default_dir()))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--resolve", action="append", default=[], metavar="ID=CHOICE")
    ap.add_argument("--session")
    ap.add_argument("--days", type=int)
    a = ap.parse_args(argv)
    cd = Path(os.path.expanduser(a.claude_dir))

    if a.cmd == "plan":
        items, warnings = plan(cd)
        notes = env_notes()
        if a.json:
            print(json.dumps({"items": items, "warnings": warnings, "notes": notes}, indent=2))
        else:
            print_plan(items, warnings, notes)
    elif a.cmd == "apply":
        res = {}
        for r in a.resolve:
            if "=" not in r:
                ap.error("--resolve needs ID=CHOICE, got %r" % r)
            k, v = r.rsplit("=", 1)
            res[k] = v
        ctx, warnings = apply(cd, res)
        if a.json:
            print(json.dumps({**ctx, "warnings": warnings}, indent=2))
        else:
            for c in ctx["changes"] or ["no changes"]:
                print(c)
            for b in ctx["backups"]:
                print("backup:", b)
            for u in ctx["unresolved"]:
                print("unresolved: %s (%s)" % (u["id"], u["reason"]))
            for x in warnings:
                print("warning CLAUDE.md:%d %s" % (x["line"], x["text"]))
    elif a.cmd == "uninstall":
        log = uninstall(cd)
        print(json.dumps(log, indent=2) if a.json else "\n".join(log or ["nothing to do"]))
    else:
        s = stats(cd, a.session, a.days)
        if a.json:
            print(json.dumps(s, indent=2))
        else:
            print_stats(s)


if __name__ == "__main__":
    main()
