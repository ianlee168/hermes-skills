---
name: microsoft-rewards-signin
description: Use when Rewards 签到容器(Unraid)登录/签到/兑换市场出问题。
tags: [docker, unraid, microsoft, rewards, bing, signin, telegram]
---

# Microsoft Rewards 自动签到容器 (Unraid)

## 用户环境

- 容器: `microsoft-rewards-script`(Unraid 50.1,docker compose 部署,**不在 CA 模板里**,UI 只能启停,别点 remove)
- 代码: `chiihero/Microsoft-Rewards-Script`(国内本地化;上游 TheNetsky/Microsoft-Rewards-Script)
- 路径: `/mnt/user/appdata/microsoft-rewards/app/`(compose.yaml + docker-compose.override.yml;compose 项目工作目录在此,`docker compose up -d` 要 cd 进去跑)
- 凭据: gbrain `credentials/microsoft-ianlee168`;TG 推送复用青龙 bot(读 `/mnt/user/appdata/qinglong/config/config.sh` 的 TG_BOT_TOKEN/TG_USER_ID)
- 调度: 容器内 cron 每天 07:00(CRON_SCHEDULE);启动时 RUN_ON_START 立即跑一次

## 部署/重建

```bash
ssh root@192.168.50.1
cd /mnt/user/appdata/microsoft-rewards
mkdir -p app/config app/sessions
cd app && docker compose build && docker compose up -d
```

- 账号在 `.env`:`ACCOUNT_1_EMAIL` / `ACCOUNT_1_PASSWORD`(可多账号 ACCOUNT_N_*;国内加 `ACCOUNT_1_LANG_CODE=zh-CN` `ACCOUNT_1_GEO_LOCALE=CN`)
- **改 .env 后必须 `docker compose up -d --force-recreate`** — env_file 只在容器创建时读,`docker start`/`restart` 不重读配置!(实测密码改了 restart 不生效)
- 验证生效:`docker exec microsoft-rewards-script sh -c 'echo "$ACCOUNT_1_PASSWORD"'` 看值/长度

## 稳妥版配置(只签到+连击+领积分,关搜索防封号)

写在 `docker-compose.override.yml` 的 environment 段(别改 compose.yaml 本体,升级会覆盖):

```yaml
services:
  microsoft-rewards-script:
    environment:
      CONFIG_ENSURE_STREAK_PROTECTION: 'true'
      CONFIG_WORKER_DAILY_CHECKIN: 'true'
      CONFIG_WORKER_CLAIM_BONUS_POINTS: 'true'
      # 其余 worker/activity 全关:DAILY_SET MORE_PROMOTIONS PUNCH_CARDS
      #   APP_PROMOTIONS DESKTOP_SEARCH MOBILE_SEARCH BONUS_SEARCHES
      #   READ_TO_EARN ACTIVATE_SEARCH_PERK VISUAL_SEARCH URL_REWARD SEARCH_ON_BING
      # Telegram 日报:CONFIG_TELEGRAM_ENABLED/BOTTOKEN/CHATID(注意无 WEBHOOK 前缀)
```

- 覆盖变量名 = config.json 点路径大写化(ConfigEnvOverrides.js 定义);验证看 entrypoint 日志 `Applied N override(s)`
- 搜索类任务(doDesktopSearch/doMobileSearch)是封号风险主要来源,默认别开

### 得分结构:为什么一天只有个位数(用户会问"是不是有点少")

- 稳妥版只剩 签到 + 领奖励积分 + 连击保护 ⇒ **实测 5-15 分/天**。不是上游脚本坏了,是配置只留了基础分。
- 日得分查容器日志 `RUN-END` / `ACCOUNT-END` 行:`获得积分=N | 原余额=A | 现余额=B`。
- 分数主力是**搜索类 worker**(桌面搜索 / 移动搜索 / 阅读赚分),稳妥版把它们全关了,所以只有个位数。
- 开启(用户批准后):把 `CONFIG_WORKER_DESKTOP_SEARCH` / `CONFIG_WORKER_MOBILE_SEARCH` /
  `CONFIG_WORKER_READ_TO_EARN` 置 `'true'` → **先 cp 备份 override** → `docker compose up -d`(重建容器;
  重启即 RUN_ON_START 跑一轮,当场就能看到搜索流程被触发)。
- **先只开这三项**,促销 / 打卡卡 / 视觉搜索 / 额外搜索继续关;跑几天看日志里的 `疑似受限` / `bot标记` /
  `serpbotscore` 再决定要不要加。CN 区账号搜索分可能明显低于美区,以实测为准。
- 回退:取 `docker-compose.override.yml.bak-*` 覆盖后 `docker compose up -d`。

## 查“兑换按钮为什么是灰的”/“我的市场在哪”——不用密码，复用容器会话 (2026-10-07 实测)

容器把登录态存在 `sessions/sessions.db`(表 `sessions(email,platform,storage_state,fingerprint,updated_at)`)。宿主机有 `sqlite3`、容器有 **node v24(自带 `node:sqlite` + 全局 fetch)** → 写个 node 脚本在**容器内**跑:读 `storage_state` 里的 cookies → 带 cookie fetch `https://rewards.bing.com/redeem/<市场>` → HTML 去标签后看关键行。

- 脚本进去的办法: scp 到宿主机 `…/microsoft-rewards/app/sessions/`(该目录挂到容器 `/usr/src/microsoft-rewards-script/sessions/`) → `docker exec microsoft-rewards-script node /usr/src/microsoft-rewards-script/sessions/x.js`
- 网页 HTML 可用;但 `rewards.bing.com/api/...` 与 `prod.rewardsplatform.microsoft.com/dapi/...` 直接 fetch 会 **401**(要防伪令牌) → 别在这上面浪费时间
- 探针用完删掉(删除红线,先问用户)

### Rewards 市场锁在“初始国家/地区”,当前 IP/VPN/地区设置都不参与判定

页面原文: **“你正在预览在你的初始国家/地区以外的目录。你可以查看物品，但无法兑换。”**

- **实测(2026-10-07)**: 用户把账号地区由土耳其→中国后,中国区与土耳其区目录**都**带这句预览提示;从**中国 IP**(NAS 容器出口=北京联通)看中国区目录也照样提示 ⇒ 判定与**当前 IP 无关**,只看账号的**初始**国家/地区。扫 14 个市场,只有 **韩国区**没这句 → 他的市场一直是韩国(极可能是当初用韩国 VPN 注册/加入 Rewards 时定下的)。
- 判定“我的市场是哪个”的可靠办法 = 逐市场 fetch `/redeem/<mkt>`(us/gb/ca/au/jp/hk/sg/kr/in/tw/de/fr/br/my…),看**哪一页没有该预览提示**。
- 给用户的结论必须写清: 非本国市场的一切(包括各类抽奖)永远只能“预览”, **改地区/关VPN/清cookie/换窗口/无痕都没用**; 想迁移只能找 Rewards 客服(不保证成功)。
- ⚠️ 别用 VPN/改地区“装成”其他国家去兑换: 微软可能清空积分甚至封号,且按“初始”判定装了也无效。
- 顺手把**本国市场能兑什么**列给用户(实测韩国区: 컬처랜드 상품권 4,595 分 / Overwatch 金币 4,800 / Sea of Thieves 1,500 / Roblox 卡 13,200 / **Total Prize Drop 抽奖入场 0 分免费**)。注意各自市场的硬门槛: 韩国区实物/礼品券通常要韩国手机号/地址验证,游戏内代码类最容易拿。
- 附: 容器赚分用的 `ACCOUNT_1_GEO_LOCALE`(本例 CN)与账号真实市场(韩国)不一致不影响余额,只影响每天能领到的活动/连续任务;要改成与市场一致需重建容器并观察 1-2 天。

## 实测(2026-12-08): 换对密码 ≠ 签到恢复, 两个故障要分开修

- 症状: 日志每天 `此密码不是你的 Microsoft 帐户的正确密码`(30 天 74 次), 但余额仍每天 +60 → 说明 DESKTOP 搜索走的是**旧 cookie**, 密码错不挡搜索, 只挡需要重新认证的那一路。
- 修法: 让用户把密码存本机 txt → `scp` 到 50.1 → 用 `awk` 替换 `.env` 的 `ACCOUNT_1_PASSWORD=` 行(不要 sed -i) → 先比 sha256 前三段: **新密码长度/哈希 vs 文件内 vs 容器内**(实测旧值 11 位、新值 14 位, 一眼就能看出 .env 早过期) → `docker compose up -d --force-recreate`。
- 换完密码后 `正确密码` 报错立刻归零, MOBILE `状态: LOGGED_IN / 登录成功`。**但 fido 拦截照旧**: `验证循环 1/5~5/5` 全在 `login.microsoft.com/consumers/fido/get`, 随后 `无法解析移动OAuth代码 - 本次运行将跳过应用活动` → 签到仍不跑。
- 结论: **密码错误和 passkey 是两件事, 修一个不等于修好**。日报里要把两者分开判(脚本已按 `正确密码` / `fido|passkey` 分两档)。
- 想自己读账号的安全设置? 行不通: 用容器 cookie fetch `account.live.com/proofs/manage` 和 `login.microsoft.com/consumers/fido/get` 都只拿到 25-30KB 的 JS 空壳(正文 “登录到您的帐户”), 没有通行密钥列表。而 `browser_exec` 明令**禁止代填密码**, 所以删通行密钥这一步**只能用户自己在浏览器做**(入口 `https://account.live.com/proofs/manage`, 找「使用密钥」)。别在服务端探测上再花时间。
- 换完密码后想当场验证 DESKTOP 登录: 如果当天搜索已 60/60, 重建容器那轮会 `SEARCH-MANAGER ... skip (complete)` → **根本不走 DESKTOP 登录**, 看不到结果; 真正的验证要等次日 07:00 那一轮(或看次日日报)。

## 实测(2026-12-10): 用本机 Chrome 探针可一次判定「账号已通行密钥化」

- 探针做法(不需要密码): `browser_exec(local=true)` 打开 `https://account.live.com/proofs/manage` → 若 URL 立刻变成
  `login.microsoft.com/<tid>/bridge/fido?...` 且标题是 **「使用通行密钥登录 / 你的设备将要求你提供面部、指纹或 PIN」**,
  说明账号已是 **passkey 优先(或无密码账户)**,连用户自己 profile 的 cookie 都换不到可用的登录态。
  这比在容器侧 fetch 有效得多(容器 fetch 只拿到 JS 空壳),也说明后续删通行密钥那一步**必须他本人在场完成一次面部/指纹/PIN 认证**(我拿不到,也不代填密码)。
- 同日日志判据(12/10 07:29 那轮): MOBILE `DETECT-STATE` 全程 `bridge/fido` → `无法验证Bing会话` → LOGIN-APP `consumers/fido/get | code=missing`
  → `跳过应用活动`;DESKTOP 则卡 `login.live.com/oauth20_authorize.srf` 但**搜索仍靠旧 cookie 拿到 60 分**。
  所以「余额每天 +60 但签到 ❌」= 搜索 cookie 尚活 + 密码流被通行密钥挡死,两件事要分开说。
- 与 `正确密码` 报错(12-08 那类)是独立故障: 先 grep `正确密码` 计数(0 = 密码这路已通),再看 fido 计数。

## 已闭环修复(2026-12-12): 真阻点是「2FA 开且无可自动化第二因素」, 通行器是挡在 fido 页但那把钥匙

**完整可用路径(全程助手可做, 只需用户一次生物认证)**:

1. 探针先摸清现状: 本机 Chrome(`browser_exec(local=true)`) 开 `https://account.live.com/proofs/manage`。若直接跳
   `login.microsoft.com/<tid>/bridge/fido`(「使用通行密钥登录…正在验证」), **让用户用 Windows Hello 点一下**即可过关
   并落到安全页; 不必让用户自己翻菜单。过关后**页面本身不再跳 fido**, 后续全部可在同一会话里操作。
2. 读真实状态(页面上就是答案):
   - 「输入密码 上次更改时间 …」→ 密码存在
   - 「无密码帐户 开/关」→ 本例是**关**(说明不是无密码化)
   - 「双重验证 开」→ **这才是没被注意到的真阻点**: 容器不做交互批准, 也没有 TOTP 密钥时永远过不去第二次验证
   - 「使用密钥 → 密钥名称 Google Password Manager」→ 那个 passkey 会把登录页推到 fido
3. **先加 TOTP, 再删 passkey**（顺序很重要, 否则中途只有弱保护）:
   - 「添加另一种登录帐户的方式」→「使用应用」→ 「设置其他 Authenticator 应用」
   - 点「我无法扫描条形码」→ 页面上直接给出 **`密钥: xxxx xxxx xxxx xxxx`**(16 位 base32) + 隐藏字段 `ProofId`
   - 用密钥自己算 6 位码(hmac-sha1/30s/base32)填 `#iTOTPField`, 点 `#otherAuthenticatorSetupAction`
   - 成功判据: 方式列表出现 **「输入验证器应用中的验证码」**; 用户手机什么都不用扫
4. 删 passkey: `使用密钥` 展开后行内题「删除」→ 弹窗「删除密钥?」的**主按钮是 `#iBtn_action`**(页面还有两个同名
   `BUTTON#Remove` 是行内链接, **误点会删到密码那一行**) → 成功会出现「已删除密钥」。
5. 配进容器: `.env` 里加 `ACCOUNT_1_TOTP_SECRET=<16位base32>`(无空格), 先 `cp -n .env .env.bak-<ts>`, 再
   `cd /mnt/user/appdata/microsoft-rewards/app && docker compose up -d --force-recreate`; 
   `docker inspect … | grep TOTP` 复核真的进了环境。
6. **验证行(实测 2 分钟内出结果)**: `MOBILE [LOGIN] 需要TOTP双因素认证` → `LOGIN-TOTP 已填写TOTP输入` →
   `TOTP身份验证成功完成` → `LOGIN-APP 移动访问令牌已接收` → `DAILY-CHECK-IN 每日签到完成 | pointsGained=5`。
   （登录后仍会印一行 `PASSKEY_ERROR` 与「无法跳过Passkey提示」——那是微软的**注册建议**弹窗, 不影响, 随之登录照样完成。）

**安全取舍的读法(用户会问「删通行密钥是不是更容易被黑」)**: 通行密钥只是众多登录方式之一; 账号保护等级由
「密码强度 + 双重验证」决定。本例删完仍保留密码 + 邮件码 + 短信码 + Authenticator 批准 + TOTP, 双重验证仍开 —— 
**安全没降反升**(TOTP 比短信/邮件码抗拦), 而**关掉双重验证才是真降一层**。 反过来: 只要那把 passkey 还挂着,
微软登录页就一直把容器推到 `bridge/fido`, 而脚本 `DETECT-STATE` 不识别该 URL(日志「未知状态，等待中」), 签到永远跑不了。

**手动算 TOTP(容器里没 python, 但助手本机有)**: `base64.b32decode(secret)` + `hmac.new(key, struct.pack('>Q',
 int(time.time()//30)), sha1)` → 动态截断取 6 位。容器侧已内置 `dist/browser/auth/methods/Totp2FALogin.js`(otpauth),
环境变量名就是 `ACCOUNT_<N>_TOTP_SECRET`(映射见 `dist/util/Load.js`, 无 ConfigEnvOverrides 项)。

## 实测(2026-12-13): 用户自己把通行密钥加回来 → 签到重新断；三件事要一起收尾

- 用户会在被微软弹窗劝「保存通行密钥」时**顺手加回去**(本次存进 Google Password Manager)，容器隔天又断。判据最快：`browser_exec(local=true)` 开
  `https://account.live.com/proofs/manage`，若跳到 `login.microsoft.com/<tid>/bridge/fido` = 密钥又在了。
- 删密钥前**必须先给用户独立的第二因素**，否则他只会陷在「密码过、验证码过不去」里，然后又被微软劝着加回密钥：
  把 `.env` 的 `ACCOUNT_1_TOTP_SECRET` 导出成本机 txt + 用 `uv run --with segno` 生成 `otpauth://totp/Microsoft:<邮箱>?secret=…&issuer=Microsoft` 二维码 PNG，让他扫进 Authenticator。
- **验证密钥是否真的装对**(不碰密码、不登出)：按密钥算当前/下两个 30s 窗口的 6 位码，让他报 App 上看到的那一个，比对一致即可。
- 删密钥的点击要点：`使用密钥` 是折叠区，先 `A.pullout-link` 点开 → 从 `Google Password Manager` 文本节点向上找最近含「删除」按钮的 `pullout` 祖先再点(**页面另有一个** `BUTTON#Remove` 属于「输入密码」行，点错删的是密码) → 弹窗「删除密钥?」主按钮 `#iBtn_action`。删完回读：`hasGoogle=false`、无「使用密钥」段、`输入验证器应用中的验证码` 仍在。
- **验证进度别只重启容器**：`docker restart` 不重读 env_file。本次现场抓到 `.env`(15 位) 与容器实际环境(14 位) 不一致 —— 容器一直在用旧密码，日志刷 `此密码不是你的 Microsoft 帐户的正确密码`。必须 `docker compose up -d --force-recreate`。
- **比密码要用字节比对，不能比 sha256 前缀**：`grep … .env | tr -d '\r' | sha256sum` 里带着换行符，和 `docker exec … printf %s "$VAR" | sha256sum` 必然不同 → 会误判「密码不一致」。正解：两边各写一个文件，`wc -c` + `cmp -l`(前 15 字节相同即一致)。
- 修好后的黄金四行(实测 3 分钟内全出)：`密码输入成功` → `OAuth请求解析完成 → oauth20_desktop.srf` → `移动访问令牌已接收` → `每日签到完成`(当天已签过则 `pointsGained=0`，正常)。
- 附带结论：之前刷的 `code=missing → 跳过应用活动` 不是独立故障，是通行密钥/半登录态连带的；密钥删掉、密码对齐后它自己就消失了。

## 登录失败排查(最常踩)

- **Windows PIN ≠ 账号密码**: PIN 绑设备(TPM),容器里永远无法用 PIN 登录;要真实微软网页密码,让用户浏览器 account.microsoft.com 验证/重置
- 密码错误报 `ERROR_ALERT` + "此密码不是你的 Microsoft 帐户的正确密码";用户易把 `!`/`?` 结尾记混,别瞎猜,让用户重置最稳
- **连续错密码 → 账号临时锁**: "使用不正确的帐户或密码尝试登录的次数过多" = 微软节流,等 15min+;期间**停容器**(cron 07:00 会再撞锁),也别用浏览器反复试
- 登录页显示"批准使用移动应用登录"在首位 = 账号无密码化(passwordless),优先 Authenticator——容器不支持交互批准,需先关无密码或走密码流
- 残留会话干扰重试: 删容器内 `/usr/src/microsoft-rewards-script/sessions/sessions.db` 强制全新登录(先 docker stop)
- 成功标志: 日志 `状态转换: ... → LOGGED_IN` + `登录成功` + `[DAILY-CHECK-IN] 每日签到完成`
- 锁定期内**任何**登录尝试都会延长锁定,明确告诉用户"等 N 分钟别动"

## 故障模式: FIDO/passkey 拦截 → “应用活动被跳过” → 签到消失

**症状**: 日报连着几天 `❌ 未见签到记录`,但余额仍在小幅上涨(+60~200/天),看着像“半好”。

**判据(看原始日志,别只信日报措辞)**: `docker logs --since 72h microsoft-rewards-script 2>&1 | grep -aE "验证Bing会话|fido|LOGIN-APP|每日签到"`
- 正常: `[LOGIN-BING] 在Bing页面: true (cn.bing.com/)` → 随后有 `[MOBILE] [DAILY-CHECK-IN] 每日签到完成`
- 故障: 验证循环 1/5~5/5 每轮 URL 都是 **`login.microsoft.com/consumers/fido/get`**、`在Bing页面: false` → 随后
  `[WARN] [LOGIN-BING] 无法验证Bing会话，继续执行` + **`[WARN] [LOGIN-APP] 无法解析移动OAuth代码 - 本次运行将跳过应用活动`**
  → 签到属于“应用活动” → **整条被跳过**(日志里连“开始每日签到”都没有 ⇒ 日报的 ❌ 是**准的**,不是误报)。
- 余额仍涨的原因: DESKTOP 平台的搜索类活动照跑(日志 `[QUERY-QUEUE] 聚类已激活 | 主题=...`)+ 领积分 → **只有签到这一路断**。

**根因**: 该账号注册了 **passkey**(人脸/指纹/PIN/安全密钥)或开了“无密码登录”——登录方式列表出现“使用人脸、指纹、PIN 或安全密钥”。容器无法完成交互式 FIDO/批准验证。

**处置(让用户选)**: ① 在 account.microsoft.com → 安全性 → 高级安全选项里**删除 passkey / 关闭无密码账户**(回到密码流,签到即恢复;代价=用户自己也不能用 passkey 登录); ② 保留 passkey ⇒ 自动签到基本无解(只能等上游支持或放弃)。

⚠️ 同期的独立问题: DESKTOP 密码登录可能报 `此密码不是你的 Microsoft 帐户的正确密码`(密码被改 / 账号已被强制无密码化)。改 `.env` 后必须 `docker compose up -d --force-recreate`;连续错密码会被锁 → 确认密码前别反复试,必要时**先停容器**(cron 07:00 会再撞)。
### 实测正向修复路径(2026-10-07,一次成功)

1. **入口别找错**: 通行密钥列表在 **`https://account.live.com/proofs/manage`**(高级安全选项) —— 用户去过的 `/proofs/manage/**additional**` 是“**添加**登录方式”页,永远看不到列表。页面上它叫 **「使用密钥」**(不是 passkey),会写明保存位置(本例 `Google Password Manager`);旁边另有「无密码帐户」「双重验证」开关。
2. **同一天很可能两件都发生了**: 本例密码行显示`上次更改时间 2026/10/6`,与签到断掉同天 —— 所以**删通行密钥 + 更新容器密码两件都要做**,只做一件仍不完整。
3. 删掉通行密钥后,登录会短暂被推到 `account.live.com/interrupt/passkey/enroll`(微软继续建议注册通行密钥)—— 脚本有 `PASSKEY_ERROR` 处理,**实测 1 秒后自己落到 cn.bing.com**,不必因此再建通行密钥。
4. **更新容器密码的“不进聊天”流程(实测可用)**: 让用户把新密码存到本机一个 txt → 助手读文件、同时取回 `.env`、只替换 `ACCOUNT_1_PASSWORD=` 行(保留其它行) → `scp` 到 `…/app/.env.new` → NAS 上 `cp -n .env .env.bak-<ts>` 备份后 `cat .env.new > .env` → **sha256 对比“NAS 文件内密码串”与本地值**(只打哈希前缀,永不打明文) → `cd /mnt/user/appdata/microsoft-rewards/app && docker compose up -d --force-recreate` → `docker exec … sh -c 'printf %s "$ACCOUNT_1_PASSWORD" | sha256sum'` 再比一次。
5. **验证看这三行**: `[LOGIN-BING] 在Bing页面: true (cn.bing.com/)` → `[LOGIN-APP] 移动访问令牌已接收` → `[DAILY-CHECK-IN] 每日签到完成`(签到在 RUN-START 后约 2 分钟,不用等整轮跑完)。

**用户问“怎么改那个 .env”时的实测环境结论(50.1)**: appdata 共享是 `shareExport="-"`(未导出 SMB)⇒ `\\192.168.50.1\appdata\…` 必然 Permission denied;已导出的只有 Movie01/TV03/flash/**NAS**。GUI 侧装了 `compose.manager`(但本栈未注册)与 `dynamix.*`,但**没有** Dynamix File Manager、也**没有** Web Terminal ⇒ 最省事的是“本机 txt + 助手代写”(见上),其次才是装 Dynamix File Manager / 临时开 appdata 的 SMB 导出 / 利用已导出的 NAS 共享中转。

⚠️ 日报脚本的判定式(别丢): 最近 24h 内 grep `每日签到完成.*pointsGained=[1-9]` → 不匹配就报 ❌。所以“签了但 0 分”也会显示 ❌;遇到 ❌ 必须回原始日志区分“真没跑”还是“跑了 0 分”。另: 容器重建会立即跑一轮(RUN_ON_START),所以改完配置**不用等明早 07:00**就能验证。

**日报只是提示,判定回原始日志**: 容器一趟完整运行要 **200~280 分钟**(07:1x 起跑、到 10:40~11:00 才 RUN-END),而日报 cron 是 **08:00** —— 那时当天那轮还没跑完,日报看到的是“上一个完整周期的日志 + 当前未完成轮”。所以日报里的余额往往落后于当天最终值、❌/✅ 也不能当“今天最后结论”。要定论就把 `RUN-START / LOGIN-BING / DAILY-CHECK-IN / RUN-END` 按时间线拉出来看。

**修完怎么当场验证(不用等次日 07:00)**: 改完安全设置 → `cd /mnt/user/appdata/microsoft-rewards/app && docker compose up -d --force-recreate`(或 `docker restart microsoft-rewards-script`)—— 容器启动即 **RUN_ON_START** 跑一轮;等 5~10 分钟看日志里 `[LOGIN-BING] 在Bing页面: true` 与 `[DAILY-CHECK-IN] 每日签到完成` 是否回来。

**用户会把 passkey 和密码管理器混为一谈**(会直接问“passkey 是 Google Password Manager 这个吗”): passkey 是**凭证**,Google 密码管理工具 / Windows Hello / iCloud 钥匙串只是**存放处**;微软安全页的“通行密钥”列表会标出来源,删哪一条都行。想确认本地那把: `chrome://settings/passkeys` —— 但真实 profile 被运行中的 Chrome 锁住,**先请用户完全退出浏览器(别自己关)**,或直接让用户自己看一眼更快。

## 兑换 / 抽奖:「立即兑换」是灰的 = 市场锁定(先按这个判,别再让用户改地区)

- **症状**: 兑换页某条目灰按钮,并附一句 **「你正在预览在你的初始国家/地区以外的目录。你可以查看物品,但无法兑换。」**(英文 *previewing a catalog outside your initial country/region*)。
- **机制**: Rewards **目录市场锁在账号的「初始国家/地区」**上;事后在 account.microsoft.com 把「国家/地区」改成中国大陆**不会**迁移 Rewards 市场 ⇒ 改完仍是“预览”。想让市场跟着变只能找 Microsoft Rewards 客服(不保证) —— 别让用户反复折腾地区(改地区本身有清积分/封号风险)。
- ⚠️ **官方规则页里列出的参与地区 ≠ 该条目在你的目录里可兑换**: 同一份《国际月度抽奖》规则服务 ~21 个市场(含中国大陆),条目页/规则页上印着“中国”也不代表你能兑。唯一判据是页面上有没有**「预览 / 不可兑换」**字样。
- 抽奖**按月分池**(当月报名只进当月池,不跨月结转);门槛固定 **100 分 = 1 次 / 250 = 5 次 / 500 = 25 次**。**旧月份的条目会显示“已结束/关闭”,按钮同样是灰的** —— 别把“上个月那条”误判成市场问题。
- **先自证再下结论**: 按顺序排除 ①未登录 ②余额不足 ③条目根本不在目录里 —— 这三样都正常才轮到“市场锁定”。用**容器自己的登录会话**代查(不用问用户密码) → `references/rewards-session-probe.md`。

## 客户支援:请客服把 Rewards 市场迁到实际居住地(用户会问“客服在哪、帮我写封信”)

- **入口**: 官方所有 Rewards 帮助页底部的「联系我们」都指向 **`https://rewards.bing.com/support`**(即短链 `go.microsoft.com/fwlink/?linkid=2238907` 解析结果,**必须登录**);备选 `https://support.microsoft.com/zh-cn/contactus` → 选 Microsoft Rewards。
- **说话红线(这个类别最重要的一条)**: 信里**只谈“我的 Rewards 市场与实际居住地不一致,请协助更正”**;**绝不提 VPN、也不提任何自动签到/脚本/自动化**。官方《最佳做法》页把下列行为列为违规并明确后果(**积分作废、账号可能被暂停**): 用改变真实 IP 的服务、用 bot/宏/模拟器或其它自动化方式赚分、同一天在多个市场赚分、在赚分地以外的国家/地区兑换。客服追问“初始地区为什么不是中国”时,用“账号早期网络出口不在中国、我长期在中国大陆使用”这类陈述即可 —— 说不说、说多少由**用户自己**决定。
- **现实预期**: 市场绑“初始国家/地区”,客服**大概率拒绝**(会建议在原市场兑换)。所以交付时**必须同时给 Plan B**: 列出**本国市场现在能兑什么**(含 0 分抽奖入场之类) + 把“赚分 geo 与市场保持一致”当作合规动作提出来。
- 表单结构、灰按钮自查顺序、中英文信件模板 → `references/rewards-support-contact.md`
- **按钮灰掉而「换另一个浏览器就能提交」** ⇒ 是浏览器扩展问题（不是网络/账号/地区），按 skill `chrome-extension-audit` 定位并加白名单

## 日志判读

- `docker logs --since 24h microsoft-rewards-script | grep -aE 'DAILY-CHECK-IN|RUN-END|LOGIN'`
  (**`--since` 只认 s/m/h**,`--since 6d` 静默无效;要几天就换算 `--since 168h`。中文日志建议带 `grep -a`)
- 会话可能跨天:判读日志/排期前先跑 `date` 确认真实当前日期,别拿会话开始日当"今天"
- 签到成功:`每日签到完成 | type=103 | pointsGained=N`;当天重复跑 `pointsGained=0` 属正常(已签过)
- 余额: RUN-END 行 `现余额=N` 最可靠(DEBUG 行 currentBalance 也可)
- 领积分(claim bonus points)是签到外的另一笔(+63 常见),都会计入 RUN-END 现余额

## 查“积分突变/去哪了”与订单明细 (地面真值排查)

- **第一步 (定时间线)**: 查容器历史日志的每日结转余额定位突变日期:
  `docker logs microsoft-rewards-script 2>&1 | grep -aE 'RUN-END.*现余额' | tail -n 40`
  可立刻看清余额哪一天骤降(如 10,914 → 3,836),排除“脚本没记上”或“无痕扣除”。
- **第二步 (查订单历史)**: 复用容器会话探测 `https://rewards.bing.com/redeem/orderhistory`(详见 `references/rewards-session-probe.md`)。
  该页面返回 Next.js / RSC payload(`self.__next_f.push`),内含完整 JSON:
  - `title`: 兑换商品(如 `Bilibili 30-Day VIP Gift Card`)
  - `price`: 扣除积分(如 `7500`)
  - `date`: 下单时间(UTC ISO 字符串,换算北京时间 +8h)
  - `orderId`: 订单编号
  - `status`: 状态(`Shipped` 已发货 / `InProgress` 处理中 / `Cancelled`)
  - `email`: 接收卡密/凭据的邮箱
- **第三步 (查回升原因)**: 探测 `https://rewards.bing.com/status/pointsbreakdown` 查看每月升级奖励/等级权益(如月初一次性 +1,200 分)。

## 每日日报 + 异常告警

- Unraid `/root/check_msr_signin.sh` + cron `0 8 * * *`(crontab -e,别用 /etc/cron.d/ 不生效) —— **2026-12-08 已实测部署到 50.1 并试跑成功(TG 返回 ok:true)**;换机/重装 NAS 后要重新部署(旧状态: 脚本、crontab、日志三样全无)
- 现役脚本判定式: 余额取 `RUN-END.*现余额=`;签到状态分四档(✅成功 / ✅0分 / ❌密码被拒 / ❌passkey拦截 / ❌无记录);推 TG 前**接住响应体断言 `"ok":true`**,失败写 `[TG-FAIL]` + 响应体前 300 字符
- 逻辑: 从容器日志取最近 `现余额` → 与 `/root/msr_balance.state` 上次值算日变化 → 拼 🎁 日报推 TG → 更新 state
- 日报含: 签到状态 + 当前余额 + 📈/📉 较昨日;成功不告警,异常(无登录/签到记录)单独推 ⚠️
- **兜底看门狗(2026-12-08 部署)**: 50.161(24/7) `/home/ianlee168/.hermes/scripts/msr_watchdog.sh` + cron `0 10 * * *`; ssh 到 50.1 grep 当天 `[TG-SENT]`, 缺失或 ssh 失败就推 TG。token 存 `~/.msr_watchdog_tg`(600, 从 50.1 青龙 config.sh 拷一份, 所以 NAS 全挂也能报)。`--test` 参数强制发一条验证通道(实测 ok:true)。
- **补推**: 50.1 cron `30 8,9,10 * * * /root/msr_report_retry.sh` —— 当天还没 `[TG-SENT]` 才重跑主脚本, 防 429/网络抖动静默。
- 日志落 `/root/msr_signin_check.log`
- **"用户说没收到日报"先查三件事,别假设它已部署**:①`ls -la /root/check_msr_signin.sh`(台式机上的副本
  ≠ 已部署到 50.1);②`crontab -l | grep msr`;③`cat /root/msr_signin_check.log` 有无近期记录。
  实测曾三样全无 —— 脚本只在 Windows 上留了个副本,日报从未跑过,而 skill 里写着"已部署"。
- **发送成功必须看响应体,`[TG-SENT]` 会假阳性**:`curl` 不带 `-f`/`--fail` 时,HTTP 4xx 或 API
  `ok:false` 也返回 exit 0,旧写法 `curl … && echo [TG-SENT]` 会把失败记成成功。判定式:把响应体接住,
  `grep -q` 断言含 `"ok":true` 才算成功,否则把响应体前 300 字符写进日志(记成 `[TG-FAIL] …`)。
- 文本含中文 / emoji / 换行时用 `curl --data-urlencode "text=$MSG"`(`-d` 不做编码);MSG 用双引号
  跨行字面量写即可保留真换行,不要写成字面的反斜杠-n。

## Pitfalls

- **改 .env 必须 force-recreate**(见上)—— 最常见的"改了没生效"
- **telegram 429 限流**: 短时间连发测试消息会 `Too Many Requests: retry after N`;别连环重试,等 N 秒再发。生产每天 1-2 条不会触发
- 容器内无 python3;读配置用 docker cp 到青龙容器(qinglong 有 python3)或宿主机无 python 时绕道
- 密码含 `!`/`?`/`!!` 等特殊字符在 .env 里直接写即可,compose 能正确读(别加引号转义)
- 手动 `docker stop` 后 restart policy unless-stopped 不会自动拉起——锁定期手动停的,解除了要手动 start
