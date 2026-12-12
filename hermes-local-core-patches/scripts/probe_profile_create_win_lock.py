"""Probe the Windows profile-create lock fixes (see SKILL.md 「补丁 3」).

Usage:  python probe_profile_create_win_lock.py [HERMES_HOME]
        (# 50.110: C:\\Users\\<user>\\AppData\\Local\\hermes)

1. publish_staging must survive a handle briefly held on the staging tree (WinError 5 on rename)
   and must still fail fast, not hang, when the lock outlives its retry budget (~10 s).
2. reconcile_desktop_halves must not read a dot-prefixed staging/deleted shell as a profile home
   (it would hold that handle and break the create's publish rename) — while a real profile home
   is still picked up.

Exit 0 = both fixes present and behaving. Exit 1 = a fix is missing or regressed.
"""
from __future__ import annotations

import os
import shutil
import sys
import threading
import time
from pathlib import Path

HOME = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("HERMES_HOME", ""))
if not HOME.is_dir():
    sys.exit(f"HERMES_HOME not found: {HOME!r} (pass it as argv[1])")
AGENT = HOME / "hermes-agent"
sys.path.insert(0, str(AGENT))

from hermes_cli.profiles_initialization import clone_staging_dir, publish_staging  # noqa: E402
from hermes_cli.desktop_plugin_halves import (  # noqa: E402
    materialize_desktop_half, reconcile_desktop_halves_report,
)

ok = True


def report(label: str, passed: bool, detail: str = "") -> None:
    global ok
    ok = ok and passed
    print(f"{'PASS' if passed else 'FAIL'}  {label}{('  ' + detail) if detail else ''}")


# ---- 1. publish_staging retries a transient Windows handle -------------------------------
def publish_case(label: str, lock_seconds: float) -> tuple[bool, float]:
    target = HOME / "profiles" / f".zzprobe-{label}"
    shutil.rmtree(target, ignore_errors=True)
    staging = clone_staging_dir(target)
    (staging / "plugins").mkdir(parents=True, exist_ok=True)
    held = staging / "plugins" / "held.txt"
    held.write_text("x", encoding="utf-8")
    # CPython opens without FILE_SHARE_DELETE, so this blocks the parent-directory rename.
    handle = open(held, "rb")

    def release() -> None:
        time.sleep(lock_seconds)
        handle.close()

    worker = threading.Thread(target=release, daemon=True)
    worker.start()
    started = time.time()
    published = False
    try:
        publish_staging(staging, target, lambda: FileExistsError("already exists"))
        published = True
    except OSError:
        published = False
    elapsed = time.time() - started
    worker.join()
    shutil.rmtree(target, ignore_errors=True)
    shutil.rmtree(staging, ignore_errors=True)
    return published, elapsed

published, elapsed = publish_case("short", 1.5)
report("publish survives a 1.5 s lock", published, f"{elapsed:.2f}s")
published, elapsed = publish_case("long", 30)
report("publish still gives up on a 30 s lock", not published and elapsed < 20, f"{elapsed:.2f}s")


# ---- 2. reconcile skips dot-prefixed homes ----------------------------------------------
app_root = HOME / "desktop-plugins"
staging_home = HOME / "profiles" / ".zzprobe-dot.staging-99999"
fake = staging_home / "plugins" / "zzprobe-dot-plugin"
(fake / "desktop").mkdir(parents=True, exist_ok=True)
(fake / "desktop" / "plugin.js").write_text("export default {}\n", encoding="utf-8")
(fake / "desktop" / "manifest.json").write_text('{"id":"zzprobe-dot-plugin","version":"0.0.1"}\n', encoding="utf-8")
report("the fake half is readable on its own",
       materialize_desktop_half(fake, app_root / "_zzprobe", "zzprobe-dot-plugin") is not None)
report("dot staging home is ignored by the reconcile",
       not any("zzprobe-dot-plugin" in p for p in reconcile_desktop_halves_report(HOME, app_root).get("touched") or []))

real_home = HOME / "profiles" / "zzprobe-real"
real = real_home / "plugins" / "zzprobe-dot-plugin"
(real / "desktop").mkdir(parents=True, exist_ok=True)
(real / "desktop" / "plugin.js").write_text("export default {}\n", encoding="utf-8")
(real / "desktop" / "manifest.json").write_text('{"id":"zzprobe-dot-plugin","version":"0.0.1"}\n', encoding="utf-8")
report("a real profile home is still picked up",
       any("zzprobe-dot-plugin" in p for p in reconcile_desktop_halves_report(HOME, app_root).get("touched") or []))

for path in (app_root / "_zzprobe", app_root / "zzprobe-dot-plugin", staging_home, real_home):
    shutil.rmtree(path, ignore_errors=True)

print("\nALL PASS" if ok else "\nSOME CHECKS FAILED")
sys.exit(0 if ok else 1)
