#!/usr/bin/env python3
"""Scan a git repo's ENTIRE history (all refs) for credential-shaped strings.

Usage: scan_history.py <repo-dir> [out.json]

Prints one line per unique value with masked form (first 6 chars + length),
plus the files/commits it appeared in; writes full JSON (values included,
0630 perms recommended) to out.json for building replacement lists.
"""
import hashlib
import json
import os
import re
import subprocess
import sys

STRONG = [
    ("gh", re.compile(r"(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("google", re.compile(r"(?<![A-Za-z0-9_])AIza[0-9A-Za-z_\-]{35}")),
    ("openai", re.compile(r"(?<![A-Za-z0-9_])sk-(?:proj-|ant-)?[A-Za-z0-9_\-]{25,}")),
    ("resend", re.compile(r"(?<![A-Za-z0-9_])re_[A-Za-z0-9_]{20,}")),
    ("cf", re.compile(r"(?<![A-Za-z0-9_])(?:cfut_|ca_)[A-Za-z0-9_\-]{25,}")),
    ("aws", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("slack", re.compile(r"xox[abp]-[A-Za-z0-9\-]{10,}")),
    ("telegram", re.compile(r"(?<![0-9])\d{8,10}:AA[A-Za-z0-9_\-]{30,}")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("pem", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("hex80", re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64,}(?![0-9a-fA-F])")),
]
LABEL = re.compile(r"(?i)(global api key|client[ _-]?secret|x-auth-key|api[ _-]?key|access[ _-]?key|password|secret)\s*[:=]\s*[\"']?([A-Za-z0-9_\-\.\+\/]{20,})")
SKIP_HINT = re.compile(r"[xX]{4,}|example|placeholder|your[_-]|YOUR_|<[^>]+>|\$\{|os\.getenv|process\.env")


def scan_line(line):
    out = []
    for kind, rx in STRONG:
        for m in rx.finditer(line):
            out.append((m.start(), m.group(0), kind))
    for m in LABEL.finditer(line):
        v = m.group(2)
        if not SKIP_HINT.search(v) and len(set(v)) >= 8:
            out.append((m.start(2), v, "label:" + m.group(1).lower()))
    return out


def main():
    repo = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join("/tmp", "hist_scan.json")
    log = subprocess.run(
        ["git", "-C", repo, "log", "--all", "-p", "--pretty=format:@@C %h %ad %s", "--date=short"],
        capture_output=True, text=True, errors="replace").stdout
    commit = fpath = None
    found = {}
    for ln in log.splitlines():
        if ln.startswith("@@C "):
            commit = ln[4:].split(" ", 1)[0]
            continue
        if ln.startswith("+++ b/"):
            fpath = ln[6:]
            continue
        if ln.startswith("+") and commit and fpath:
            for _, val, kind in scan_line(ln[1:]):
                h = hashlib.sha256(val.encode()).hexdigest()[:12]
                e = found.setdefault(h, {"kind": kind, "masked": val[:6] + "…%dc" % len(val),
                                         "commits": set(), "files": set(), "count": 0, "value": val})
                e["commits"].add(commit)
                e["files"].add(fpath)
                e["count"] += 1

    print("unique credential-shaped values in history: %d" % len(found))
    for h, e in sorted(found.items(), key=lambda kv: -kv[1]["count"]):
        print("  %-16s %-22s x%-3d commits=%d files=%s" % (
            e["kind"], e["masked"], e["count"], len(e["commits"]), sorted(e["files"])[:2]))
    with open(out, "w") as fh:
        json.dump({h: {"kind": x["kind"], "masked": x["masked"], "value": x["value"],
                       "files": sorted(x["files"]), "commits": sorted(x["commits"])}
                   for h, x in found.items()}, fh, ensure_ascii=False, indent=1)
    os.chmod(out, 0o600)
    print("written %s" % out)


if __name__ == "__main__":
    main()
