#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YYB 上游修复巡检（阿维塔/捷停车 扫码链路被腾讯改掉后等上游修复）

背景: 2026-12-11 17:06~17:35 腾讯收紧 应用宝 pc_yyb OAuth，
      扫码后回调 /pc_yyb/pcyyb_oauth 恒返回 403 {"code":-107,"msg":"RC_NO_AUTH_ERR"}，
      拿不到 openid/accesstoken → YYB 报 409 "OAuth callback did not set required cookies"。
      本地无法修复，只能等上游放开或出新版。

本脚本只盯上游信号，不碰账号、不抓凭证：
  - GitHub release tag 变化
  - issue #197 关闭 / 维护者(525815266)新增评论 / 评论里出现“修复/恢复/fixed”字样

有信号时推 Telegram（复用青龙 config.sh 的 bot），无信号完全静默。

用法:
  python3 yyb_upstream_watch.py            # 巡检（有信号才推）
  python3 yyb_upstream_watch.py --json     # 单行 JSON 输出，供别的 cron/Hermes 复用
  python3 yyb_upstream_watch.py --no-push  # 只体检不推
  python3 yyb_upstream_watch.py --force-push  # 测通道用
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request

REPO = "525815266/YYB-Go-Enhanced"
ISSUE_NO = 197
MAINTAINER = "525815266"
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".yyb_upstream_state.json")
CONFIG_SH = "/ql/data/config/config.sh"
FIX_RE = re.compile(r"(已经|已)(修复|恢复|能用|可用)|修好了|恢复正常|可以扫了|能扫了|升级到|已出新版|works again|fixed in|resolved by", re.I)


def http_json(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "yyb-upstream-watch", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(s):
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=1)
    except Exception as e:
        print("⚠️ 状态写入失败: %s" % e)


def tg_send(text):
    tok = uid = ""
    try:
        with open(CONFIG_SH, "r", encoding="utf-8", errors="replace") as f:
            cfg = f.read()
        m = re.search(r"^export\s+TG_BOT_TOKEN=['\"]?([^'\"\n]+)", cfg, re.M)
        tok = m.group(1).strip() if m else ""
        m = re.search(r"^export\s+TG_USER_ID=['\"]?([^'\"\n]+)", cfg, re.M)
        uid = m.group(1).strip() if m else ""
    except Exception as e:
        print("⚠️ 读不到 config.sh: %s" % e)
        return False
    if not tok or not uid:
        print("⚠️ 没有 TG_BOT_TOKEN / TG_USER_ID，跳过推送")
        return False
    data = urllib.parse.urlencode(
        {"chat_id": uid, "text": text, "disable_web_page_preview": "true"}
    ).encode()
    url = "https://api.telegram.org/bot%s/sendMessage" % tok
    try:
        req = urllib.request.Request(url, data=data)
        with urllib.request.urlopen(req, timeout=25) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
        ok = bool(body.get("ok"))
        print("telegram: ok=%s" % ok)
        return ok
    except Exception as e:
        print("telegram 推送失败: %s" % e)
        return False


def collect():
    out = {"release": None, "issue_state": None, "comments": 0, "signals": [],
           "last_comment": None, "new_comments": []}
    try:
        rel = http_json("https://api.github.com/repos/%s/releases/latest" % REPO)
        out["release"] = rel.get("tag_name")
        out["release_published"] = rel.get("published_at")
    except Exception as e:
        out["error_release"] = str(e)
    try:
        iss = http_json("https://api.github.com/repos/%s/issues/%d" % (REPO, ISSUE_NO))
        out["issue_state"] = iss.get("state")
        out["comments"] = iss.get("comments", 0)
        out["issue_updated"] = iss.get("updated_at")
    except Exception as e:
        out["error_issue"] = str(e)
    try:
        cs = http_json(
            "https://api.github.com/repos/%s/issues/%d/comments?per_page=100&sort=created&direction=desc"
            % (REPO, ISSUE_NO)
        )
        out["comment_list"] = [
            {
                "login": c.get("user", {}).get("login"),
                "at": c.get("created_at"),
                "body": (c.get("body") or "").strip()[:300],
            }
            for c in cs
        ]
    except Exception as e:
        out["error_comments"] = str(e)
    return out


def main(argv):
    as_json = "--json" in argv
    no_push = "--no-push" in argv
    force = "--force-push" in argv

    now = collect()
    st = load_state()
    baseline = st.get("baseline", False)
    signals = []

    if now.get("release") and st.get("release") and now["release"] != st["release"]:
        signals.append("🆕 上游出新版: %s → %s" % (st["release"], now["release"]))
    if now.get("issue_state") == "closed" and st.get("issue_state") != "closed":
        signals.append("🔒 issue #%d 已被关闭（可能已修复）" % ISSUE_NO)

    known = set(st.get("seen_comments") or [])
    new_signals = []
    for c in now.get("comment_list") or []:
        key = "%s|%s" % (c.get("login"), c.get("at"))
        if key in known:
            continue
        if c.get("login") == MAINTAINER:
            new_signals.append("维护者(525815266)回复: %s" % c["body"][:200])
        elif FIX_RE.search(c.get("body") or ""):
            new_signals.append("%s 提到修复迹象: %s" % (c.get("login"), c["body"][:200]))
    if new_signals:
        signals.extend(new_signals)

    seen = known | {"%s|%s" % (c.get("login"), c.get("at")) for c in (now.get("comment_list") or [])}
    new_state = {
        "baseline": True,
        "release": now.get("release") or st.get("release"),
        "issue_state": now.get("issue_state") or st.get("issue_state"),
        "comments": now.get("comments"),
        "seen_comments": sorted(seen)[-200:],
        "checked_at": now.get("issue_updated"),
    }

    pushed = False
    if force:
        msg = "【YYB 上游巡检·通道测试】\n当前 release=%s, issue #%d 状态=%s, 评论数=%s\n（这条是测试消息）" % (
            now.get("release"), ISSUE_NO, now.get("issue_state"), now.get("comments"))
        pushed = False if no_push else tg_send(msg)
    elif signals and baseline and not no_push:
        msg = "【YYB 上游可能有修复迹象】\n" + "\n".join("- " + s for s in signals)
        msg += "\n\n现在的 release: %s\n接着做: ssh 到 NAS 切新版 → 先查 accounts/getCode 判断要不要重扫(能取码就别让用户扫) → 单跑阿维塔+捷停车验证" % now.get("release")
        pushed = tg_send(msg)
    elif signals and not baseline:
        print("首次建立基线，信号仅记录不推送")

    if not no_push:
        save_state(new_state)

    if as_json:
        print(json.dumps({
            "release": now.get("release"),
            "issue_state": now.get("issue_state"),
            "comments": now.get("comments"),
            "signals": signals,
            "pushed": pushed,
            "baseline": baseline,
        }, ensure_ascii=False))
    else:
        print("release=%s issue=%s comments=%s baseline=%s" % (
            now.get("release"), now.get("issue_state"), now.get("comments"), baseline))
        print("signals=%d pushed=%s" % (len(signals), pushed))
        for s in signals:
            print("  -", s)
        if not signals:
            print("✅ 上游暂无新进展（静默）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
