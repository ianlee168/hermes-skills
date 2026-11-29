#!/usr/bin/env python3
"""Apply the two local core patches to a Hermes checkout (idempotent)."""
import sys, pathlib

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path.home() / ".hermes" / "hermes-agent")
adapter = root / "plugins/platforms/weixin/adapter.py"
scan = root / "cron/prompt_scan.py"

def edit(path, pairs):
    t = path.read_text(encoding="utf-8")
    for name, old, new in pairs:
        if new in t:
            print(f"  [skip] {name}: already patched")
            continue
        if t.count(old) != 1:
            print(f"  [FAIL] {name}: anchor count={t.count(old)}")
            return False
        t = t.replace(old, new)
        print(f"  [ok]   {name}")
    path.write_text(t, encoding="utf-8")
    return True

ok = edit(adapter, [
    ("import resolve_channel_prompt",
     "    cache_audio_from_bytes_async, cache_document_from_bytes_async, cache_image_from_bytes_async,\n)",
     "    cache_audio_from_bytes_async, cache_document_from_bytes_async, cache_image_from_bytes_async,\n    resolve_channel_prompt,\n)"),
    ("MessageEvent channel_prompt",
     "            message_id=message_id or None, media_urls=media_paths, media_types=media_types, timestamp=datetime.now())",
     "            message_id=message_id or None, media_urls=media_paths, media_types=media_types, timestamp=datetime.now(),\n            channel_prompt=resolve_channel_prompt(self.config.extra, effective_chat_id, None))"),
    ("session-expiry 600 -> 5",
     '                        logger.error("[%s] Session expired; pausing for 10 minutes", self.name)\n                        await asyncio.sleep(600)',
     '                        logger.error("[%s] Session expired; pausing for 5 seconds", self.name)\n                        await asyncio.sleep(5)'),
])

ok = edit(scan, [
    ("_strip_doc_code_blocks helper",
     "def _first_pattern_error(text: str, *pattern_sets) -> str:",
     "# Markdown code is documentation, not a directive: cron prompts routinely paste runbook/skill\n"
     "# excerpts whose fenced blocks *describe* commands. Strip fenced blocks and inline code before\n"
     "# the strict scan so the tripwire fires on prose only. Local patch, not upstream.\n"
     '_FENCED_CODE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)\n'
     '_INLINE_CODE_RE = re.compile(r"`[^`\\n]*`")\n'
     "\n"
     "\n"
     "def _strip_doc_code_blocks(prompt: str) -> str:\n"
     '    """Drop markdown fenced/inline code so pasted docs don\'t trip the strict prompt scan."""\n'
     '    return _INLINE_CODE_RE.sub(" ", _FENCED_CODE_RE.sub(" ", prompt))\n'
     "\n"
     "\n"
     "def _first_pattern_error(text: str, *pattern_sets) -> str:"),
    ("strict scan strips code blocks",
     "    return _first_pattern_error(prompt, _CRON_THREAT_PATTERNS, _CRON_EXFIL_COMMAND_PATTERNS)",
     "    return _first_pattern_error(_strip_doc_code_blocks(prompt), _CRON_THREAT_PATTERNS, _CRON_EXFIL_COMMAND_PATTERNS)"),
])

print("RESULT:", "patched" if ok else "INCOMPLETE")
sys.exit(0 if ok else 1)
