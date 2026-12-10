# 联系 Microsoft Rewards 客服（市场迁移）

**用途**: 用户想申请把 Rewards 市场/地区从“初始地区”迁到实际居住地，或问“客服在哪”“帮我写封信”。

## 入口

| 入口 | 地址 | 说明 |
|---|---|---|
| Rewards 支持表单 | `https://rewards.bing.com/support` | 官方 Help 页底部「联系我们」的目标（短链 `go.microsoft.com/fwlink/?linkid=2238907` 解析结果）；**必须登录**；提交后支持团队会用邮件联系 |
| 通用联系我们 | `https://support.microsoft.com/zh-cn/contactus` | 备选，类目选 Microsoft Rewards；最终可能回到同一张表单 |

## 表单结构（实测读到的控件，用来推断“为什么发送键是灰的”）

| 控件 | 属性 | 要求 |
|---|---|---|
| 2 × text input | `required` `maxLength=200`（无 name） | 必填 |
| 2 × email input | `required` `maxLength=254` | 必填，**两个必须完全一致** |
| `<select name="category" required>` | 类别 | 必选 |
| `<select name="subCategory" required>` | 子类别 | 必选（通常要先选类别才解锁） |
| `<textarea name="offerDetails">` | 详情 | 有**最小字数**校验 |
| `<textarea name="additionalDetails" maxLength=2000>` | 附加说明 | 可选 |

页面自带校验文案（可用来反推卡点）：`请选择一个子类别`、`此字段为必填`、`此字段必须至少为`、`此字段必须的格式无效`、`此字段无效`、`请选择有效选项`。

## 发送键是灰的 → 按这个顺序自查

1. **子类别没真选上**：页面里唯一具名的具体校验就是「请选择一个子类别」；这个下拉常要先选好「类别」才解锁，且空白态看起来像已选 → 回去把两个下拉**各重点一次**。
2. **两个邮箱不一致**（确认邮箱必须一模一样）。
3. **详情写太短**（有最小长度）→ 把“账号地区已是中国”“中国区目录显示预览、无法兑换”写两三行。
4. **换一个浏览器试一发**：同一台机器、同一个网络下换 Edge —— **另一个浏览器能提交，就证明问题在 Chrome 侧的扩展/设置，网络、VPN、账号、地区全部排除**，别再回头折腾它们。顺着这条线用 skill `chrome-extension-audit` 把「声明了任意网站权限」的启用扩展一个个关掉（**翻译类最优先**：重写 DOM，是这类 React 表单按钮永久变灰的头号原因；广告拦截次之，页面上能看到“被扩展拦掉”的痕迹）；定位到后**给它加白名单**（翻译类只关「自动翻译此站点」），不要卸载——用户可能故意留着这些扩展。
5. **手动逐个再填一遍**，别用自动填充（SPA 有时收不到 change 事件）。
6. 换 Edge / 手机浏览器再试。
7. 都不行 → 走 `support.microsoft.com/zh-cn/contactus` 的人工/聊天入口。

（想先看到表单到底要什么，可以复用容器会话直接读该页 HTML 取控件与校验文案 → `references/rewards-session-probe.md`；**提交仍必须用户自己点**。）

## 提交前准备

- 两张截图：① 目录页上「你正在预览在你的初始国家/地区以外的目录。你可以查看物品，但无法兑换。」的原文；② 账号信息页「国家/地区 = 中国」。
- 账号邮箱（让用户自己填，助手不要代填凭据）。
- 期望结果：把 Rewards 市场/地区更正为实际居住地。

## 信件模板（粘贴用；`<账号邮箱>` 由用户自己填）

**中文**

> 主题：请求将我的 Microsoft Rewards 市场/地区更正为中国大陆
>
> 您好，我的 Microsoft 账号：<账号邮箱>。
>
> 我长期居住在中国大陆（<城市>），使用中国<运营商>家庭网络访问 Bing 与 Microsoft Rewards；账号的「国家/地区」设置已确认为中国。
>
> 问题：我账号的 Microsoft Rewards 市场被标记为 <初始市场>，因此中国区兑换页面显示：「你正在预览在你的初始国家/地区以外的目录。你可以查看物品，但无法兑换。」——中国区目录中的任何奖励均无法兑换。
>
> 请求：请协助将我的 Microsoft Rewards 市场/地区更正为 <实际居住地>，以便我在实际居住地正常兑换积分。
>
> 补充：我仅在该地使用此账号，不会同时在多个市场赚取积分；如需身份/居住地信息核实，我可以配合。

**English**

> Subject: Request to correct my Microsoft Rewards market to <country/region>
>
> Hello, my Microsoft account is <account email>.
>
> I live in <country/region> and access Bing / Microsoft Rewards through my local home network. The Country/Region of my account is set to <country/region>.
>
> Problem: my Rewards market appears to be set to <initial market>, so the catalog for my country shows: "You're previewing catalog items outside your initial country/region. You can view items but not redeem them."
>
> Request: please help correct my Microsoft Rewards market/region to <country/region>.
>
> Additional: I use this account only in <country/region> and do not earn in multiple markets simultaneously. I can provide verification if needed.

## 红线（写进信里会掉分/被封）

- **不提 VPN / 改真实 IP 的服务**；**不提任何自动签到、脚本、宏、模拟器**。
- 不说“我在旅行/我同时在两地”——官方明确：同一时间在多市场赚分、或在赚分地之外兑换都属于违规，处置是**积分作废、账号可能被暂停**。
- 现实预期：市场绑“初始国家/地区”，客服**大概率拒绝**；因此交付时同时给 Plan B（本国市场能兑什么 + 让赚分 geo 与市场一致）。
