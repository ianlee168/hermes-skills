#!/usr/bin/env python3
"""Redact credential-shaped strings inside a skill tree, keeping originals in a vault.

Usage:
  SKILLS_ROOT=/home/<user>/.hermes/skills python3 redact_skills.py report
  SKILLS_ROOT=/home/<user>/.hermes/skills python3 redact_skills.py apply

Originals are copied (whole file) plus recorded per-value into
  $SKILLS_ROOT/../.gbrain/secrets/redact-skills-<ts>/   (0700 dir, 0600 values file)
so nothing is lost — restore a file by copying it back out of the vault.

Why a vault: the caller (agent) never needs the value in chat, but the operator
needs a rollback path if a redaction breaks a runnable snippet.
"""
import json
import os
import re
import shutil
import sys
import time

ROOT = os.environ.get("SKILLS_ROOT", os.path.expanduser("~/.hermes/skills"))
VAULT = os.environ.get("VAULT_ROOT", "") or os.path.join(
    os.path.dirname(ROOT.rstrip("/")), ".gbrain", "secrets",
    "redact-skills-%s" % time.strftime("%Y%m%d-%H%M%S"))
APPLY = len(sys.argv) > 1 and sys.argv[1] == "apply"

STRONG = [
    ("GH_PAT", re.compile(r"(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("GOOGLE_KEY", re.compile(r"(?<![A-Za-z0-9_])AIza[0-9A-Za-z_\-]{35}")),
    ("ANTHROPIC", re.compile(r"(?<![A-Za-z0-9_])sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("OPENAI", re.compile(r"(?<![A-Za-z0-9_])sk-(?:proj-)?[A-Za-z0-9_\-]{30,}")),
    ("RESEND", re.compile(r"(?<![A-Za-z0-9_])re_[A-Za-z0-9_]{20,}")),
    ("CF_TOKEN", re.compile(r"(?<![A-Za-z0-9_])(?:cfut_|ca_)[A-Za-z0-9_\-]{25,}")),
    ("AWS_AKIA", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("SLACK", re.compile(r"xox[abp]-[A-Za-z0-9\-]{10,}")),
    ("TG_BOT", re.compile(r"\d{8,10}:AA[A-Za-z0-9_\-]{30,}")),
    ("JWT", re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
]
LABEL = re.compile(r"(?i)(client[ _-]?secret|x-auth-key|api[ _-]?key|apikey|access[ _-]?token|password|密码|secret)\s*[:=]\s*[\"']?([A-Za-z0-9_\-\.\+\/]{20,})")
# never touch code, vendored deps, or archived exports
SKIP_DIR = ("/test/", "/node_modules/", "/.git/", "/export/", "/venv/", "/site-packages/",
            "/.cache/", "/chroma/", "/dist/")
SKIP_HINT = re.compile(r"[xX]{4,}|example|placeholder|your[_-]|YOUR_|<[^>]+>|\$\{|os\.getenv|process\.env")

hits = []
for dirpath, _dirnames, filenames in os.walk(ROOT):
    if any(s in dirpath + "/" for s in SKIP_DIR):
        continue
    for fn in filenames:
        if not fn.endswith((".md", ".txt", ".json", ".yaml", ".yml", ".sh", ".py", ".env")):
            continue
        p = os.path.join(dirpath, fn)
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        new, changed = txt, []
        for label, rx in STRONG:
            for m in list(rx.finditer(new)):
                v = m.group(0)
                if SKIP_HINT.search(v):
                    continue
                new = new.replace(v, "<%s_REDACTED>" % label)
                changed.append((label, v))
        for m in list(LABEL.finditer(new)):
            v = m.group(2)
            if SKIP_HINT.search(v) or len(set(v)) < 8:
                continue
            new = new.replace(v, "<%s_REDACTED>" % m.group(1).upper().replace(" ", "_"))
            changed.append(("LABEL:" + m.group(1), v))
        if changed:
            hits.append((p, changed, new))

print("files with hits: %d" % len(hits))
for p, changed, _ in hits:
    print("  %s  (%s)" % (p, ", ".join("%s:%dc" % (k, len(v)) for k, v in changed)))

if APPLY and hits:
    os.makedirs(VAULT, mode=0o700, exist_ok=True)
    vals = {}
    for p, changed, new in hits:
        rel = os.path.relpath(p, ROOT)
        dst = os.path.join(VAULT, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(p, dst)
        open(p, "w", encoding="utf-8").write(new)
        vals[rel] = [{"kind": k, "value": v} for k, v in changed]
    vf = os.path.join(VAULT, "_VALUES.json")
    with open(vf, "w") as fh:
        json.dump(vals, fh, indent=1, ensure_ascii=False)
    os.chmod(vf, 0o600)
    print("APPLIED. vault: %s" % VAULT)
