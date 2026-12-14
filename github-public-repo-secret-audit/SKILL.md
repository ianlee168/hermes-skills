---
name: github-public-repo-secret-audit
description: Use when 公开 GitHub 仓库查出/怀疑有 key、token。全历史扫描→改密或删历史→轮换。
version: 1.0.0
author: Hermes Agent
tags: [GitHub, Security, Secrets, Git-History]
related_skills: [github-repo-management, skill-github-mirror, github-auth]
---

# 公开仓密钥审计与清除

用户要求「公开库都查一遍，有 key/api 的改加密或脱敏」时的完整流程。2026-12 在 ianlee168 名下 12 个公开库实测：只有 1 个真中招，其余是模板/代码假阳性。

## 关键判断（先看这条，省一半工作）

**公开仓里看到 `ghp_…`/`sk-…` 不等于中招。** 先分类再动手：

| 命中形态 | 结论 | 处置 |
|---|---|---|
| fork 来的模板 README 里的 UUID / 默认密码（旁边写着「务必自定义」） | 上游公开示例 | 忽略 |
| JD/羊毛脚本的 `invokeKey`、`.token`、`.appkey`（同一串出现在上千个公开 fork） | 脚本作者共享常量 | 忽略 |
| `package-lock.json` 的 `integrity`、`========` 分隔线、regex 片段、`os.getenv(...)` | 假阳性 | 忽略 |
| 自家 README/skill/reference 里的真 token，能 `curl` 通 | **真中招** | 见下 |

打码后逐个 `curl` 探活，是决定「只需脱敏」还是「必须轮换」的唯一依据：

- GitHub：`curl -o /dev/null -w '%{http_code}' -H "Authorization: token $V" https://api.github.com/user` → 401 已死，200 还活着
- Cloudflare Global Key：`curl https://api.cloudflare.com/client/v4/user -H "X-Auth-Email: $EM" -H "X-Auth-Key: $V"` → `success:true` 还活着
- Gemini：`https://generativelanguage.googleapis.com/v1beta/models?key=$V` → 200 活，400 无效

## 步骤

```bash
# 0. 列出名下公开库（只处理本人有提交的；fork 后没动过的跳过）
gh repo list <user> --visibility public --limit 200 --json name,isFork,pushedAt

# 1. 全克隆 + gitleaks 全历史
git clone -q https://github.com/<user>/$r.git /tmp/pubscan/$r
gitleaks detect --source /tmp/pubscan/$r --log-opts="--all" -f json -r /tmp/pubscan/$r.json --no-banner

# 2. gitleaks 会漏 → 补自家正则（scripts/scan_history.py，含 re_ AIza cfut_ 纯 64+ hex）
python3 scripts/scan_history.py /tmp/pubscan/$r /tmp/pubscan/h-$r.json

# 3. 确认上下文：git show <commit>:<file> 只打印把值换成 [V:长度 前4位] 的行，值绝不进聊天

# 4. 真中招 → filter-repo 重写 + force push
#    replacements.txt 每条 literal:原值==>[REDACTED-XXX]
cd /tmp/pubscan && git clone -q --mirror https://github.com/<user>/$r.git $r.git
tar czf $r-backup-$(date +%s).tar.gz $r.git        # 回滚点，先备份再动手
python3 git-filter-repo --force --replace-text replacements.txt
TOK=$(gh auth token)
git push --force --mirror "https://x-access-token:$TOK@github.com/<user>/$r.git"

# 5. 用 force push 覆盖；别指望 gh repo delete（要用户明确同意，且常被安全策略拦）

# 6. 验证：全新 clone 再扫 HEAD + 全历史，这是唯一可信证据
git clone -q https://github.com/<user>/$r.git /tmp/pubscan/verify
cd /tmp/pubscan/verify && gitleaks detect --log-opts="--all" ... \
  && python3 scripts/scan_history.py . /tmp/v2.json

# 7. 还活着的必须轮换（脱敏只停泄露，不能止损）
```

## 坑

- **gitleaks 漏形态**：`re_…`、`AIza…`、`cfut_…`、纯 hex（有人用 `xxd -r -p` 存 token 躲避扫描，80 位 hex = 40 字符 token）。必须再跑自家正则。
- **`--replace-text` 用 literal 就够**：把确认的真值一条条写成 `literal:原值==>[REDACTED-X]`，别用宽泛 regex，否则会把 skill 正文里的说明性字样一起换掉。
- **force push 后旧对象仍可取**：知道 SHA 就能 `git fetch` 回来。只有轮换能让泄露的 key 变废纸；别以为清完历史就完事。
- **Cloudflare Global API Key 只能登录面板 roll**（`dash.cloudflare.com/profile/api-tokens` → Global API Key → Change），没有 API；API Token（`cfut_…`）可删可建。GitHub classic PAT 同理只能 UI 删/重签。
- **本地源会二次泄密**：仓库清干净了，本地 skill/reference 里那份明文还在，下次 mirror 又推上去。必须对本地技能树脱敏（`scripts/redact_skills.py`），并排除 `venv/ site-packages/ node_modules/ .git/ test/ export/`，否则一次 report 刷出 176 个文件全是依赖包噪音。
- **裸 hex 的 key（37 位 Cloudflare global key、80 位 hex PAT）不带前缀，STRONG 正则抓不到** → 用已知值逐个 `grep -rlF` 复核本地树，别只看 report 的「0 命中」。
- **脚本产物别塞进 `ssh '<<PY'`**：引号/`$` 会被 bash 二次解释（`SyntaxError: unexpected character after line continuation character`）。一律本地 `write_file` 再 `scp` 过去跑。

## 收尾清单

1. 公开仓全新 clone 的扫描结果给用户（0 真命中才算完）
2. 活着的凭据逐条：轮换方式 + 谁在用（滚之前先 `grep -rl` 全机确认没被引用，否则滚完会打断服务）
3. 本地树脱敏 + vault 路径告知（`~/.gbrain/secrets/redact-*`，原文可回滚）
4. 说清泄露时间窗（公开了多少天，决定要不要当「已泄露」处理）
