---
name: gemini-quota-panel
description: Use when the Gemini quota panel/chip shows wrong or 404.
version: 1.0.0
author: ianlee168
license: MIT
metadata:
  hermes:
    tags: [gemini, quota, plugin, cloud-monitoring, bigquery]
    related_skills: [hermes-cron-troubleshooting, llm-cost-scheduling]
---

# gemini-quota 侧栏面板：架构、数据源与坑

## When to Use

- 侧栏「Gemini 额度」chip 或 `/gemini-quota` 页显示 $0 / 0 次调用 / 「后端聚合接口暂未挂载」。
- 切 profile 后数字跳变、基准显示「未校准」。
- 要把 Google 官方实时用量（按模型请求数 / token / 429）接进面板或别处。


Windows 50.110 上的桌面插件（`plugins/gemini-quota` 后端 + `desktop-plugins/gemini-quota/plugin.js` 前端），
展示 Gemini 用量。出现「数字为 0」「接口 404」「数字随会话跳变」时按本页排查。

## 三路口径（不要混着说）

| 口径 | 来源 | 特性 |
|---|---|---|
| Google 官方实时用量 | Cloud Monitoring v3 `generativelanguage.googleapis.com/*` | 分钟级，含**非 Hermes** 调用（TTS/Live/别的客户端），有 429 计数 |
| Google 官方账单 | Cloud Billing → BigQuery 导出 `gcp_billing_export_v1_*` | 滞后 4–24h，**没花钱就不写新行** |
| 本机标价估算 | 各 profile 的 `state.db` × `models_dev_cache.json` 单价 | 不含赠金/预览抵扣，只作对照 |

## 关键指标（实测可用，174 个 descriptor 里挑这 4 个）

```
generativelanguage.googleapis.com/quota/generate_requests_per_model/usage
  filter: metric.labels.limit_name = "GenerateRequestsPerMinutePerProjectPerModel"
  labels: model → 按模型请求数

generativelanguage.googleapis.com/quota/generate_content_paid_tier_input_token_count/usage
  filter: metric.labels.limit_name = "GenerateContentPaidTierInputTokensPerModelPerMinute"
  labels: model → Paid Tier 输入 token（free_tier 指标在付费账号上恒为 0）

generativelanguage.googleapis.com/generate_content_usage_output_token_count
  labels: model / output_modality / thinking_enabled → 输出 token

serviceruntime.googleapis.com/api/request_count
  resource.labels.service = "generativelanguage.googleapis.com"
  metric.labels.response_code → 200/404/429 分布
```

查询要点：`aggregation.alignmentPeriod=3600s` + `perSeriesAligner=ALIGN_SUM`；不设 aggregation 时
`pageSize` 限的是**点数**不是序列数，会漏掉大部分序列。用 `interval.endTime` 与本地零点比较来拆「今日/本月」。

## 踩过的坑

1. **HERMES_HOME 是 profile 级的，用量是全机级的。**
   面板跑在 `profiles/overmind` 下时 `get_hermes_home()` 返回 profile 目录 → 只读到本 profile 的
   state.db、只读本 profile 的 plugin-data（没有 baseline/official）。
   必须用 `_data_home()`：`home.parent.name == "profiles"` 时回退到 `home.parent.parent`。
   症状：切 profile 面板数字跳变、基准显示「未校准」。
2. **插件必须在每个 profile 的 `plugins.enabled` 里启用。**
   只在根 config.yaml 里启用时，别的 profile 请求 `/api/plugins/gemini-quota/` 返回
   `404 {"detail":"Plugin not found"}`，前端显示「后端聚合接口暂未挂载」。
   修：往 `profiles/<name>/config.yaml` 的 `plugins.enabled` 加 `- gemini-quota`。
3. **改完 plugin_api.py 要重载网关插件**，否则路由还是旧的：
   ```python
   from gateway.control_socket import reload_gateway_plugins
   reload_gateway_plugins(Path(r"C:\Users\<user>\AppData\Local\hermes"))                        # 根 profile
   reload_gateway_plugins(root, profile_home=root/"profiles"/"overmind")                        # 其他 profile
   ```
   前端 `plugin.js` 改动只需重开页面（desktop 插件热加载）。
   `hermes gateway restart` 在网关进程内会被拦（SIGTERM 传播），只能从外部 shell 跑。
4. **BigQuery 账单毛/净写反。** `cost` 是抵扣前毛费用，`credits.amount` 是负数，
   `cost + SUM(credits.amount)` 才是净费用。202611 实测：毛 $0.3269、净 $0.0001。
5. **导出 `MAX(export_time)` 停滞 ≠ 管道坏了。** 无计费就不写新行，所以「13 天空白」
   通常等于「13 天没花钱」。文案只说事实，不要断言「对账不可用」。
6. **`session_model_usage` 是按会话累计的。** 用 `last_seen >= 今日/校准时刻` 过滤会把
   旧会话的整段历史重复计入。正确做法：校准时存 `direct_total_at_calibration`，之后算差值。
   表里没有 `call_count` 列，是 `api_call_count`。
7. **`_spent_since` 只算 direct**（`billing_provider=='gemini'` 或 base_url 含
   `generativelanguage.googleapis.com`）；relay 行 token 真实但计费归属在中转，不并入余额。

## 429 的两种完全不同的含义（先分清再动手）

| 报错文案 | 含义 | 处置 |
|---|---|---|
| `rate-limited to prevent exceeding its monthly spending cap` / `RESOURCE_EXHAUSTED` | **项目月度支出上限触顶**，整项目所有模型（含 hydrogen/neon）一律 429 | 去 AI Studio →「支出」提高该项目的 spending cap；等是不会自愈的 |
| 普通 RPM/TPM 超限 | 短时频率 | 退避重试即可 |

排查手法：直接拿 `.env` 里的 `GEMINI_API_KEY` 打一次 `:generateContent`（不打印 key），
逐个模型测，若全部 429 且带 spending cap 字样，就是项目级封顶，与模型能力、与面板代码都无关。
**这类 429 会让委派给 Gemini 的子代理（delegation.model）全部失败**，表现是子代理 66s 后
`status=failed ... Gemini HTTP 429`，容易被误认为 delegation 配置写错——配置对也要先确认账号没被封顶。

## 同步与保鲜

- 手动：面板右上「同步 Google」→ `POST /api/plugins/gemini-quota/sync`（90s 超时，线程锁防并发）。
- 脚本：`plugins/gemini-quota/scripts/fetch_official.py [--print] [--quiet]`，写
  `<root>/plugin-data/gemini-quota/official.json`（账单 + monitoring 两段）。
- 自动：overmind profile 的 `gemini-quota-snapshot-refresh`（no_agent，`30 15-23,0 * * *`，
  静默）+ default profile 的 `gemini-official-reconcile`（账单变化才推送）。

## 验证手法（不要只看 UI）

```bash
python "C:/Users/<user>/AppData/Local/hermes/plugins/gemini-quota/scripts/fetch_official.py" --print
```
再直接 import 后端跑 `get_summary()` / `post_sync()` 对比数字。UI 侧用 `computer_use` 截图核对
卡片是否与脚本输出一致；点「同步 Google」后检查 `official.json` 的 mtime 是否前进。

## 别做的事

- 别把「本机标价估算」说成「Google 实际扣费」。免费层/赠金会吃掉真实花费，两者经常差一个数量级。
- 预算告警口径：`creditTypesTreatment: INCLUDE_ALL_CREDITS` = 抵扣赠金后的净花费（赠金耗尽才响），
  这才对应「开始真花我的钱」。`EXCLUDE_ALL_CREDITS` 看的是毛花费。
- 预算通知字段是 `notificationsRule.monitoringNotificationChannels`（不是 `allUpdatesRule`），
  PATCH 要 `?updateMask=notificationsRule` 且带完整体。
