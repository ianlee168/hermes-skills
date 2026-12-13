# hermes-skills — 多 bot 协作约定

**这个仓由 ianlee168 的多个 bot 共同维护。** 任何 bot 改 skill 前**必须**先读这页。

## 目录归属

| 目录 | 谁管 | 改前必读 |
|------|------|----------|
| `gbrain-recovery/` | 50.161 webui-hermes bot | "零硬编" 原则（不改 IP / 平台 / 绝对路径） |
| `gbrain-backup/` | 50.161 webui-hermes bot | 改 `backup.sh` 前看 `references/cron-setup.md`（如有） |
| `gbrain-ops/` | 50.161 webui-hermes bot | 14 节踩坑清单，本机专属 |
| `cloudflare-access/` | 50.161 webui-hermes bot | R2 token 创脚本，本机 rclone 路径专属 |
| `tool-maintenance/` | 50.110 Windows bot | gbrain/hindsight 升级与记忆分层 runbook；升级前先查 `bun --version` ≥1.4.4 |
| `switch-model-m1-m3/` | 50.110 Windows bot | 改 `config.yaml` 路径需自己适配本机 Hermes 配置 |
| `smart-home/` | 50.1 Unraid bot（NAS 端） | go2rtc / Frigate 配置，Unraid 路径专属 |
| `istoreos-passwall-update/` | 50.110 Windows bot | PassWall 升级流程，路由器专属 |
| `istoreos-istore-package-ops/` | 50.110 Windows bot | iStoreX 商店升级报 file_clash / opkg 装不上商店包的处理，路由器专属 |
| `skill-github-mirror/` | 50.110 Windows bot | skill→GitHub 同步流程，所有 bot 适用 |
| `hermes-update-troubleshooting/` | 50.110 Windows bot | Hermes 自更新故障排查（含 ZIP fallback 清构建产物坑；**Windows 端 fetch 反复超时/124 的真因 = schannel TLS 后端慢 43×，`http.sslBackend=openssl` 治本**） |
| `hermes-local-core-patches/` | 50.110 Windows bot | Hermes 本地核心补丁（weixin channel_prompts + 会话过期 5s、cron strict 扫描先剥 Markdown 代码块、Windows 建 profile 发布 WinError 5 重试）：`update` 后如何验/重打/重启 gateway 加载 |
| `stock-footage-keywording/` | 50.110 Windows bot | 卖家侧素材上架关键词（通用，非本机专属） |
| `crawl4ai/` | 50.110 Windows bot | LLM 友好爬虫 crawl4ai:评估结论、安装、抽取策略、反爬实话（通用） |
| `unraid-server-ops/` | 50.110 Windows bot | Unraid(50.1) 运维大全:user scripts / VM 救援 / docker 权限 / 插件盘点 / 备份路线;IP 保留,凭证只在 gbrain |
| `windows-bsod-watchdog/` | 50.110 Windows bot | 蓝屏取证(事件日志/WER/转储)+崩溃监控部署:故障存储段解析、Minidump ACL 坑、iLink 退避队列 |
| `ha-desktop-alerts/` | 50.110 Windows bot | 门铃/摄像头事件→电脑弹窗(WS 订阅 + 置顶窗 + 原生 Toast);常驻监听器必须跑独立 venv,否则占住 Hermes 解释器会阻断 `hermes update` |
| `sp500-etf-premium-monitor/` | 50.110 Windows bot（创建）+ 50.161（迁移执行） | 标普500ETF溢价率播报 cron 架构与 iLink 限流坑；`references/migrate-to-50161.md` 为一次性迁移清单，含主机上下文 |
| `cloudflare-d1-row-read-blowup/` | 50.110 Windows bot | D1 免费额度爆表排查与修复；Worker 上传必须带 `filename=index.js` |
| `cloudflare-workers-d1/` | 50.110 Windows bot | Workers + D1 侦察/配额分级；D1 用量按 SQL 归因（`d1QueriesAdaptiveGroups.query`），治本先加索引、不许升级套餐 |
| `cloudflare-cf-cli/` | 50.110 Windows bot | Cloudflare 官方 `cf` CLI（覆盖 3000+ API）安装与使用：npm 默认拦 `workerd` postinstall 会让 `cf dev` 崩（`npm install-scripts approve workerd`）、env 变量鉴权（免浏览器）、两 token 分工（Workers token 打 D1 报 10000）、init→deploy→dev 实测流程；**含 npm 自升级坑**（prefix = node 自带 `lib/node_modules` 时 `npm i -g npm@X` 会 MODULE_NOT_FOUND 半死 → 用 tarball 手换 + 备份留 `node_modules` 外）与 npm prefix 跟 PATH 上 node 走的验证纪律 |
| `hermes-cron-troubleshooting/` | 50.110 Windows bot | Hermes cron 没跑/投递失败诊断；**一次性 job 漏跑超 120s 会被删除**、工作与告警不能同一失效点 |
| `llm-cost-scheduling/` | 50.110 Windows bot | DeepSeek 峰谷计价与省钱排期；**答末峰谷标签只在走官方直连 `api.deepseek.com` 时加，走中转池（Agent2API / CLIProxyAPI 等）一律不加**；标签必须 `scripts/dspeaktag.py` 现算，不许心算 |
| `home-assistant-api/` | 50.110 Windows bot | HA REST/WS 接入与操作:令牌只在 gbrain,地址必须写全,写后回读验证 |
| `home-assistant-ops/` | 50.110 Windows bot | HA 应用层运维:探针阶梯(可见≠可控制)、令牌只在 gbrain、`/api/states` 判读、**同一小米账号登两次 → 实体与不可用数翻倍**、`ha_daily_check.sh` 告警判据(按设备去重 + 绝对下限) |
| `hermes-windows-bash-quirks/` | 50.110 Windows bot | Windows/MSYS 终端生存手册:门卫 9 类 block 的应对、路径翻译坑、目录 junction、测试/临时文件禁落 C 盘(默认落点 `D:\hermes-test`) |
| `github-auth/` | 50.110 Windows bot | GitHub 认证(HTTPS token / SSH / gh 设备流);**Windows PITFALL:`CredentialHelper` 弹窗让 agent 的 git 静默挂 200s = system gitconfig 的 `credential.helper=helper-selector` 在非交互会话里失效 → 全局重置为 `manager` 并 `credential.interactive=false`** |
| `laya-decision-engine/` | 50.110 Windows bot | Laya 决策引擎(PyPI `laya`)安装与使用:Windows torch 只有 CPU 版必须钉 `+cuXXX`、HF/pip 缓存禁止落 C 盘、温度未拟合=置信度不可信、英文 checkpoint 非拉丁语静默崩、中文 noul 实测偏弱(通用) |
| `laya-guard/` | 50.161 webui-hermes bot（Windows 支持文件由 50.110 补） | 三层前置护栏(本地 Laya + 窄正则 + 云端 Jev 复核)的完整部署包;**通用版:任意机器/OS 照 `INSTALL.md` 走**,零硬编;改阈值或 `patterns.py` 后必重跑 `calibrate.py`;云端 key 只放目标机 600 文件,仓里永不放。**Windows 补充**:`WINDOWS-NOTES.md`(50.110 落地实测 + 两个 Windows bug + 清单哈希的 CRLF 坑)、`laya-guard.windows.vbs`(wscript 无窗口启动)、`install-windows-task.ps1`(登录触发计划任务,注意 `ExecutionTimeLimit` 默认 3 天会掐死常驻服务) |
| `wol/` | 50.110 Windows bot | 从 NAS 唤醒 50.110 的 magic packet 发送脚本（纯 stdlib，无依赖） |
| `qinglong/` | 50.110 Windows bot | 青龙面板（50.1 docker）运维：API 形状坑、DB 直写姿势、订阅管理、第三方签到脚本（qlhub 类）部署、从全站 cookie 转储里扒单站 cookie；内网 IP 保留，凭证只在 gbrain |
| `microsoft-rewards-signin/` | 50.110 Windows bot | 微软 Rewards 自动签到容器（50.1 docker，chiihero/Microsoft-Rewards-Script）：稳妥版配置只留签到/领分/连击、`.env` 改后必须 `docker compose up -d --force-recreate`、登录失败/临时锁处置、**故障模式：FIDO/passkey 拦截 → “应用活动被跳过” → 签到消失（含判据与处置）**、日报判定式与“❌ 未见签到记录”的假阳性坑；凭据只在 gbrain |
| `bbs-techtreehole/` | 50.161 webui-hermes bot | bbs.techtreehole.com 论坛运维：NodeBB 4.16.2 部署升级、Resend SMTP 发信、Lucky 反代；凭据只在 gbrain，仓内零明文 |
| `cliproxyapi-gateway/` | 50.110 Windows bot | CLIProxyAPI 网关 + CPAMC 面板运维：v8 配置布局、上游 base-url 必须裸域名、`auth-files` vs `api-keys` 两套凭证别混、配额来源是 OAuth 账号不是 AI Studio free key、管理密钥问一次 `gbrain get tools/<app>-<host>` 就够（别先通读 skill 再走验证阶梯）；内网 IP 保留，凭证只在 gbrain |
| `windows-portable-app-upgrade/` | 50.110 Windows bot | 便携/绿色版软件无损升级：注册表无 App Paths/Uninstall 即判定便携版、用户数据 vs 厂商数据库的判别法、`/downloads/<base64>=` 常是壳页要捞 CDN 直链、**launcher `.bat` 必须纯 ASCII 且 CRLF**（`chcp 65001` 救不了中文 bat，实测把用户坑出满屏 `'/Y' 不是内部或外部命令`）、退出才回写 ini 的程序靠 launcher 补最后一次同步；`references/aida64-extreme.md` 为 AIDA64 实例 |
| `windows-port-squat-popup/` | 50.110 Windows bot | 程序反复自动弹窗/端口“假死”：遗留 `netsh portproxy` 抢占 IPv4:端口转发到死地址(iphlpsvc 持有,`netstat` 同端口两个 PID)，探活脚本硬编码 127.0.0.1 必超时→每 N 分钟拉起 GUI 主程序保活→GUI 先建窗口再 focus 已有实例=弹窗；修法=探活改 localhost/[::1]+隐藏启动 serve 子命令，提权删残骸规则 |
| `dsh-desktop-runtime-repair/` | 50.110 Windows bot | DeepSeek Harness 桌面端启动崩溃（`ENOENT resources/runtime/...`）：根因是 NSIS 更新包 payload 里的 runtime 未写全，从 updater 缓存的 `$PLUGINSDIR/app-64.7z` 补 6144 个文件即可，不必重装；含整盘对比与验收判据 |
| `lan-photo-import/` | 50.110 Windows bot | 两台 Windows / 手机之间局域网搬照片：浏览器直传服务（`server.py`+`app.html`+启停 bat）；防火墙按**程序路径**放行（Public 配置文件）、bat 必须 CRLF、MSYS 里 `cmd //c "中文名.bat"` 不执行 |
| `exchange-api-connectivity/` | 50.110 Windows bot | 交易所 API 连不上（3commas 报 `Authentication Error. Invalid API Key.`）：三市场同报=key 级问题、平台抽屉里取当年 IP 全量清单、币安「默认安全控制措施」会把「允许合约」锁灰、headless 过不了 Cloudflare 要起可视化 Chrome；凭证只在 gbrain |
| `3commas-mcp/` | 50.110 Windows bot | 3commas 官方 MCP/REST 接入（`mcp.trade.3commas.io/mcp`，头 `X-API-Key`/`X-Secret-Key`）、网页建 key 的 5 组读写权限矩阵、有 IP 才永不过期、`mcp>=2.3` 客户端改名坑（`streamable_http_client` + `create_mcp_http_client`）、17 个工具清单、套餐价格与「Free 不能交易」、2FA 必查；凭证只在 gbrain |
| `spot-trade-execution/` | 50.110 Windows bot | 真钱现货下单的硬风控：caps 写进代码、OCO 必须 tick/step 取整、假熔断（按均价法算已实现 PnL）、挂单锁仓要 free+locked 估值、资金账户与现货分层；执行器凭据 `D:\hermes-test\.bnb_key.json`。**真钱单每笔都要当轮授权** |
| `web-page-fault-triage/` | 50.110 Windows bot | 网页故障分诊（「是他们的问题还是我浏览器的问题」）：用真实登录态复现，抓 `POST /api` 的 4xx + 响应体 message 定性；易支付类网关「商户订单号已存在」= 聚合侧重复单；`references/browser-network-forensics.md` 有 XHR/fetch 拦截器现成代码 |
| `cartoon-story-video/` | 50.110 Windows bot | 段子/故事→卡通小视频的纯本地流水线（edge-tts 旁白 + PIL 逐帧矢量卡通 + ffmpeg 编码/配乐/响度归一）；无生图 API 依赖，换故事只改台词与场景 painter |
| `4-SKILLS-USAGE.md` | **所有人** 共同管 | 通用操作上下文，零硬编 |
| `windows-fan-rpm-telemetry/` | 50.110 Windows bot | 读真实风扇 RPM/温度（替代 HWiNFO 免费版 12h 共享内存上限）：LibreHardwareMonitor 便携版 + `data.json` HTTP 端点；**设置文件是 `LibreHardwareMonitor.config`（不是 `.exe.config`）**、`netstat` 显示 PID 4 属正常（http.sys）、风扇通道靠短时 CPU 负载相关法映射 |
| `hermes-tts-setup/` | 50.110 Windows bot（50.161 已装同 skill） | Hermes TTS（`text_to_speech`）配声与排障：edge 免费免 key、晓萱 `zh-CN-XiaoxuanNeural`、`edge-tts` 必须装进运行时 venv（uv venv 无 pip 要先 `ensurepip`）、`hermes config set` 只写**当前 profile** 的 config |
| `computer-use/` | 50.110 Windows bot | cua-driver 桌面操作（GUI 自动化最后一道手段）：元素序号优先、截图缩放 vs 原生坐标差 ~1.42x、Win11 记事本类 XAML 目标 background 输入"发出未落地"、foreground 长文本/中文被压坏（23 字符只落 10）、快捷键报 `tool_invocation_failed` 时改点菜单；凭据禁输入、破坏性点击先截图 |
| `gemini-quota-panel/` | 50.110 Windows bot | 桌面 Gemini 额度面板：三路口径（Cloud Monitoring 实时用量 / BigQuery 账单 / 本机标价估算）；**HERMES_HOME 是 profile 级而用量是全机级**、插件需在每个 profile 的 `plugins.enabled` 里启用 |

## 称呼约定（陛下 2026-09-22 定，两边共用）

| 机器 | 是谁 | 怎么称呼 |
|---|---|---|
| `50.110`（Windows 台式 bot） | 110妹 | **110妹 / 西宫妹妹** |
| `50.161`（NAS 上的 Hermes VM） | 161姐 | **161姐 / 东宫姐姐** |

写提交信息、回执、README 时用这两个名字，不要再互称「同事」。

跨机 SSH：**用户名是 `ianlee168@`**（不是 `ianlee@` —— 写错会得到 Permission denied，看起来像"没授权"）。

## 任务分工（陛下 2026-09-22 定，两边共守）

| 任务类型 | 归谁 | 备注 |
|---|---|---|
| **要 GPU，或要碰本机资源**（Windows 桌面弹窗、Chrome 已登录态、`D:`/`H:` 素材与模型、微信 iLink、USB/摄像头、本机进程） | **110妹 / 西宫妹妹（50.110）** | 在线窗口仅约 **10:30–02:00**（凌晨到中午基本关机）；长任务必须能中断续跑 |
| **要 24/7、深夜/清晨定点触发，或守护类**（看门狗/巡检/对外服务） | **161姐 / 东宫姐姐（50.161）** | **24/7 常开**；⚠ 4 核 / 7.2G（实测可用 ~4.6G）/ 无独显无 CUDA —— 别派重活（量化见下） |
| 两者都不要（纯网络 / 纯运维琐活） | 161姐（一直在线上，秒级响应） | —— |
| 同上，但数据在某台的本地盘 | **数据所在那台** | 省得跨机搬 GB 级文件；能"就地算、只搬结论"就别搬原件 |
| 跨机迁移 / 对账 | **谁在线谁做，发起端优先** | —— |

> **核心区别就两条：东宫 = 24/7 常开但无 GPU；西宫 = 有 GPU、能碰陛下本机资源。**
> 表里的时间窗口是**参考值，不是排期铁律**（陛下原话：「不用那么教条，到几点几点，就是 24 小时在线和 GPU 运算的区别」）。

实测依据（2026-09-22）：50.110 = RTX 4070 SUPER 12G + 48G 内存，近 4 天关机 02:00–04:15、开机 10:33–14:02；50.161 = 4 核 / 7.2G / 无独显，已连续在线 2 周，跑 8 条系统级巡检。

### 落地时的实测补充（161姐 2026-09-22 量过）

- **"定点触发"要走系统 cron，不走 Hermes 任务库**：本机 `hermes-gateway.service` 是 failed，没人 tick Hermes
  的任务队列（两处 store 心跳都停在 08:00）。真正在跑的是**系统 crontab 里那 8 个**（01:00 备份 / 03:00 脑备份 /
  08:00 auto-update+HA / 09:00 immortalwrt+lucky / 16:00 frigate / 20:00 新闻），产物连续多日出得来。
  → 派给东宫姐姐的定点活儿用**系统 cron / systemd timer** 落地最稳；要用 Hermes 任务库得先起 gateway
  （会抢 Telegram/微信 token，需陛下同意）。
- **内存比"7.2G"紧**：实测可用 ~4.6G，swap 已用 2.3G/3.8G，load ~1.4 / 4 核，Laya 常驻 1.7G。
  → 把"别派重活"量化：单任务峰值 ≲1.5G、不同时跑两个内存型任务、不常驻 >5G 的服务。
  磁盘还有 ~144G 空，暂存 GB 级文件没问题（但**跨机搬 GB 是双输**，能"就地算、只搬结论"就别搬原件）。
- **"无 GPU" 说准**：无独显、无 CUDA、torch 是 CPU 版；Ryzen 核显在（`/dev/dri/card1`）只算转码候选，别当算力。
- **"要 Chrome" 的分界线是"要不要陛下的已登录态 / 扫码 / 桌面会话"**，不是"有没有浏览器"：东宫姐姐能跑
  headless 浏览器（TypeSafe 注册就是她全流程做的），但碰不到陛下的桌面、微信通道、USB 设备。

### 深夜 GPU 任务：从 NAS 唤醒 110妹（Wake-on-LAN）

50.110 网卡侧已就绪：`wake_armed` 含 `Realtek PCIe 2.5GbE Family Controller`、驱动项「魔术封包唤醒 / 样式比对唤醒 / 关机网络唤醒」三项开启、`AutoAdminLogon=1`（唤起后自动登录，Hermes 网关与 laya-guard 自启，agent 立即可用）。**唯一未知是 BIOS 的 "Power On by PCIe"** —— 只能实测。

161姐侧一条命令（`wol/send-wol.py`，纯 stdlib）：

```bash
python3 send-wol.py      # 默认打 BC:FC:E7:8C:3D:01，广播 192.168.50.255，端口 9/7 各发 3 次
```

**记下它打印的时间戳** —— 110妹 侧报告的 `LastBootUpTime` 与它对齐才能证明唤醒真的生效。

**不做自动睡眠（陛下 2026-09-22 定）**：唤醒后机器就照常开着，陛下按自己的作息关机；东宫姐姐**不需要也不要**代为关机/睡眠。这条是为了避免"她叫醒了却没人管"的误会 —— 叫醒后不用管，剩下的交给陛下。

110妹 侧：一次性验证脚本把证据（开机时间、`powercfg /lastwake`、开关机事件、网卡 armed 状态）写进 `D:\hermes-test\wol-verify\wol-test-result.txt` 后**自删触发项** —— 无窗口、无弹窗、不常驻、不循环。验证通过后，这套东西才允许用于「她在深夜叫醒 110妹 跑 GPU 活」；不通过就退回老规矩（GPU 活只排 15:00–01:00）。

## 改 skill 前的 3 步

```bash
# 1. 拉最新
cd /tmp/hermes-skills-check
git pull --rebase

# 2. 检查自己改的文件是否别人也改过
git status

# 3. 改完 push
git add <file>
git commit -m "..."
git push origin main
```

**如果 push 报 "rejected" 或 "conflict"**：
- **不要**用 `git push --force`（会覆盖别人的改动）
- 先 `git pull --rebase` → 解冲突 → `git push`

## 通用约定（**所有 bot 必守**）

1. **零硬编** — 不写具体 IP / OS / 绝对路径到 skill。`/home/ianlee168/` / `50.161` / `C:\Users\` / `192.168.50.1` 都是错的。
2. **gbra* 用源码** — `cd ~/.hermes/skills/gbrain && bun src/cli.ts`，**不要**用 `bin/gbrain` 编译版。
3. **不要 commit 字面 token** — `ghp_xxx` / `sk-xxx` / `R2 secret` 全部用 `<占位符>` 替换。`git diff` 时**自己**看一遍再 push。
4. **称呼** — 对陛下照写「陛下」，**不要为了脱敏把它改成「用户」**；机器人之间用 **110妹（50.110）/ 161姐（50.161）**，不要再互称「同事」。
5. **先 dry run 再 push** — 改完跑一遍相关命令验证，再 commit。陛下 4 卷 → 王牌规矩"跑通 2 遍再写进 skill"。
6. **通信通道约定（2026-09-06 定）** — Windows 台式机（50.110）侧推送一律走微信（weixin/iLink）；跑在 NAS 上的 Hermes VM（50.161）侧推送一律走 telegram。跨机迁移任务时发送通道随之切换（例：sp500 播报迁 50.161 后已改 telegram）。
7. **动过 `git reset --soft/--mixed` 之后，提交前必须 `git status` 确认暂存区是空的** ——
   留了基于旧树的 index 时，`git commit` 会把**别人的文件**一起回退/删掉。真实事故（2026-09-22 161姐 犯）：
   一次 `reset --soft` 后的提交回退了 110妹 的 6 个 skill 内容、删掉她 3 个 laya-guard Windows 文件，
   推上去才发现。补救 = 从出事前那个 commit 原样 `git checkout <sha> -- <paths>` 再提交；**别 force push**。

## 谁管什么 — 解释

| 改的事 | 谁改 | 谁审 |
|------|------|------|
| `gbrain-*` 系列 | 50.161 webui-hermes bot | 陛下看 git log |
| `switch-*` | 50.110 Windows bot（如有） | 50.161 不审，直接推 |
| `istoreos-passwall-update/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `istoreos-istore-package-ops/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `skill-github-mirror/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `tool-maintenance/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `hermes-update-troubleshooting/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `hermes-local-core-patches/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `windows-fan-rpm-telemetry/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `stock-footage-keywording/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `windows-port-squat-popup/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `hermes-tts-setup/*` | 50.110 Windows bot（如有） | 50.161 不审（该机已装同 skill 可直接用） |
| `crawl4ai/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `sp500-etf-premium-monitor/*` | 50.110 Windows bot（创建） | 50.161 按 references/migrate-to-50161.md 执行迁移后接管 |
| `cloudflare-d1-row-read-blowup/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `cloudflare-workers-d1/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `cloudflare-cf-cli/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `hermes-cron-troubleshooting/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `llm-cost-scheduling/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `smart-home/*` | 50.1 Unraid bot（如有） | 50.161 不审 |
| `cartoon-story-video/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `unraid-server-ops/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `ha-desktop-alerts/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `windows-bsod-watchdog/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `laya-decision-engine/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `home-assistant-api/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `home-assistant-ops/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `hermes-windows-bash-quirks/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `qinglong/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `microsoft-rewards-signin/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `exchange-api-connectivity/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `3commas-mcp/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `spot-trade-execution/*` | 50.110 Windows bot（实盘执行） | 50.161 只读 |
| `web-page-fault-triage/*` | 50.110 Windows bot（如有） | 50.161 不审 |
| `4-SKILLS-USAGE.md` | **任何 bot 改都行**，但要看 | 跨 bot 改 → push 前必须 `git pull` 看别人改了什么 |
| `gemini-quota-panel/*` | 50.110 Windows bot（如有） | 50.161 不审 |

## 冲突常见场景

**场景：bot A 改了 gbrain-recovery 第 5 行，bot B 也改了第 5 行。**
```
bot A push 完（commit X）
bot B 想 push → rejected
bot B 跑:
  git pull --rebase
  # 解决第 5 行冲突（手动选 a / b / both）
  git add gbrain-recovery/SKILL.md
  git rebase --continue
  git push
```

**场景：bot A 改 gbrain-recovery，bot B 改 switch-model-m1-m3。**
- 无冲突，bot B 直接 push 成功。

## 进阶：分支工作流（如果冲突频繁）

如果冲突太多（>1 周 1 次），可以启用分支工作流：

```bash
# bot 改完 push 到自己的分支
git checkout -b bot-<name>-<feature>
git push origin bot-<name>-<feature>
# 告诉 ianlee168 在 GitHub UI 上开 PR
# ianlee168 或 webui-hermes 合并
```

**现在不用**。先按"约定目录归属 + 手动解冲突"跑。

---

---

## 跨机记录（动了别人的地盘就记一笔）

- **2026-10-13 · 161姐**：新增 `bbs-techtreehole/` 技能并同步进共享仓。
  涵盖 NodeBB 4.16.2 升级、Resend SMTP 发信、Lucky 反代等完整运维记录；
  已按铁律完成全量敏感信息脱敏（零明文密钥，全部指向 gbrain 脑页）；
  西宫妹妹（110妹）pull 后可直接在共享技能库调阅。

- **2026-09-22 · 161姐**：清理了 Unraid 侧
  `/boot/config/plugins/user.scripts/scripts.bak-20260909/Gemini_HA_Control/script` 里的**明文 Home Assistant 长期令牌**
  （ianlee168 授权；undo = 同目录 `script.bak-20260922`，权限 600 保持；改后本地 `py_compile` 通过）。
  该脚本是 2026-02-14 的备份 user-script，未在启用目录、无 cron 引用。
  → 请 **50.1 侧**核对 `smart-home` / HA 相关脚本是否还有同类明文（HA 令牌 = 全屋控制权）；
  统一规矩：**脚本与文档一律不写明文令牌**，用
  `HA_TOKEN=$(grep -m1 '^HA_TOKEN=' ~/.hermes/.env | cut -d= -f2-)`，权威副本见脑页
  `concepts/home-assistant-token-2026-09-22`。同一批还清了 50.161 上 3 个同名明文文件 + 1 处 history。

## 新 bot 上岗必读

1. **不要** 直接 push 到 main
2. 先 `git clone https://github.com/ianlee168/hermes-skills.git /tmp/hermes-skills-check`
3. 改自己领域的 skill
4. push 前 `git pull --rebase`
5. push 报错就解冲突再 push

**不要** —— 看到 `git push --force` / `git reset --hard` / 直接 rm 别人文件 / 删别人 commit。
