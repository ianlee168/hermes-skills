# 用容器自己的登录会话代查登录墙页面(不用密码)

**用途**: 用户问“你能不能登录上去看看”/需要读 `rewards.bing.com` 这类登录墙页面,而浏览器自动化不可用(真实 Chrome 正开着、profile 被锁,Hermes 无法复制登录态)时。容器里那个会话本来就是登录态(它刚签到成功过),直接拿来读最稳 —— 不需要用户提供密码,也更准。

## 环境事实(实测)

- 会话库: 宿主 `…/app/sessions/sessions.db`(SQLite)。给 `sessions(email, platform, storage_state, fingerprint, updated_at)` 与 `account_metadata(email, resolved_region, updated_at)`;`storage_state` 是 **Playwright storage-state JSON**(内含 cookies,单账号可达 3MB)。
- 宿主**有** `sqlite3`、**没有** python;容器**有 node v24**(内置 `node:sqlite` 的 `DatabaseSync` 可用、全局 `fetch` 可用),**没有** curl/wget。
- 投放脚本: 写到宿主 `app/sessions/xxx.js` → 容器内即 `/usr/src/microsoft-rewards-script/sessions/xxx.js` → `docker exec microsoft-rewards-script node <容器内路径>`。

## 步骤

1. `node:sqlite` 只读打开 sessions.db(`new DatabaseSync(path,{readOnly:true})`)→ 取 `storage_state` → `JSON.parse` → 递归找 `cookies` 数组 → 按 `domain` 过滤 `bing.com|live.com|microsoft` → 拼 `name=value; …` Cookie 头。
2. `fetch(url, {headers:{cookie, 'user-agent': <与容器日志里同一个 UA>, 'accept-language':'zh-CN,zh;q=0.9'}, redirect:'follow'})`;HTML 去标签后按关键词 grep: `兑换|积分|余额|关闭|不可用|预览|抽奖|Sweepstakes`。
3. **只读“网页”,别指望 JSON API**: `rewards.bing.com/redeem*`(如 `/redeem`(会 302 到市场目录)、`/redeem/cn/win`、`/redeem/sku/<id>`)均为 200 且文本可读;而 `rewards.bing.com/api/getuserinfo…`、`prod.rewardsplatform.microsoft.com/dapi/me…` **一律 401**(要页面侧的防伪/授权头)→ 在 API 上试是浪费时间。
4. 安全纪律: cookie 只放在请求头里、**永不打印**;脚本只输出“命中的相关文本行”;用完把脚本删掉(向用户报一句)。

## 能拿到什么

- **目录与条目状态**: 余额、目录条目、当月与历史抽奖期次及日期范围、以及「预览/不可兑换」这类**原始提示文本**。
- **兑换订单历史 (`/redeem/orderhistory`)**: 页面由 Next.js / RSC 渲染,HTML 源码包含 `self.__next_f.push` 字符串。直接正则提取 `item` JSON 即可获取完整订单真值:
  - 商品名称 `title`、消耗积分 `price`
  - 下单时间 `date` (UTC ISO 8601)、订单编号 `orderId`
  - 履约状态 `status` (`Shipped` / `InProgress` / `Cancelled`)、通知邮箱 `email`
- **积分结构与奖励 (`/status/pointsbreakdown`)**: 可用积分、每月升级奖励 (420/420)、上月赚取积分与已领取/待领取奖励。

## 何时不该用它

- 需要“点按钮/提交表单”的真实操作 → 这是只读通道,做不到。
- 页面正文由前端异步渲染、HTML 里没有内容 → 那就换路子(请用户贴页面正文,或让他临时退出 Chrome 后用真实 profile)。
