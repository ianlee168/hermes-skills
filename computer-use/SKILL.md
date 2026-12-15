---
name: computer-use
description: "Use when a GUI has no API: drive desktop via cua-driver."
version: 1.0.0
author: Hermes Agent (50.110)
license: MIT
platforms: [windows, macos, linux]
metadata:
  hermes:
    tags: [computer-use, cua-driver, gui, automation, screenshot, desktop]
    related_skills: [hermes-agent, windows-software-install, chrome-extension-audit]
---

# Computer Use(cua-driver 桌面操作)

Hermes 自带 `computer_use` 工具(插件源 `computer_use`,底层 cua-driver.exe),能在真机上截图、按
元素点、双击/右键/中键、拖拽、滚轮、输入文本、按键组合、聚焦窗口。这是**最后一道手段**:只用于
"没有 API、没有 CLI、只有 GUI"的目标。

## When to Use(何时用 / 何时别用)

用:
- 只有图形界面的本地程序(驱动面板、播放器设置、厂商工具、安装器向导)。
- 需要看一个界面**当前真实状态**并据此决策(哪个弹窗在挡着、哪项开关是开的)。

别用(先找更稳的路):
- 文件读写/改名/批量处理 → `read_file`/`write_file`/`patch`/`execute_code`。
- 网页 → 浏览器工具(`browser_exec`),别用坐标点浏览器。
- 有 CLI/配置文件/注册表/API 的设置 → 那条路更可复现、不抢焦点。
- 登录/密码/2FA/银行卡 → 一律走 `browser_vault`,绝不用 CUA 输入凭据。

## 工具怎么拿到

`computer_use` 是**按需加载**工具,不在常驻工具表里:

```
tool_search(queries=["computer_use screenshot click"])
tool_describe(names=["computer_use"])
tool_call(calls=[{name:"computer_use", arguments:{action:"capture", app:"notepad.exe", mode:"som"}}])
```

注意:驱动返回的 `next_call` / hint 里会提到 `get_window_state`、`run_steps` —— 那是 cua-driver
**自带的**工具名,Hermes 并没有把它们注册成独立工具。不要去找它们,把提示翻译成
`computer_use` 的等价动作(读状态→`capture`;多步一起做→带 `capture_after=true` 逐条发)。

## 标准流程(照这个顺序,别跳)

1. `action=list_windows` —— 拿到 `app_name` / `pid` / `window_id` / 标题。目标可能同名多开
   (如两个 Weixin、多个 chrome 标签页),靠标题或 pid 区分。`list_apps` 输出巨大(300+ 条),
   **只在确实要按 launch_path 启动程序时才用**。
2. `action=capture, app=<进程名>, mode='som'` —— 截图 + 编号元素表 + AX 树。**元素序号(element)
   优先于坐标**;`coordinate=` 只在没有元素可用时才用。
3. 用 `element=N` 点击/输入。缺省 `delivery_mode='background'`(不抢用户鼠标和焦点)。
4. **看返回**:`effect` / `verdict.decision` / `escalation`。`verify_fresh_state` 表示
   "输入发出去了但没被证实" → 必须重新 `capture` 看结果,**不要盲目重发**(重复点击会双触发)。
5. `escalation.target='foreground'` 或 `route=synthetic_events` 无效时,才升到
   `delivery_mode='foreground'`(SendInput,会短暂把窗口提到前台 = 打扰用户 = 单独审批)。
6. 每次有副作用(Win11 记事本保存、装驱动、点确认)都要 `capture_after=true` 复核,再声称完成。

## 硬坑(本案实测,Windows 11 · 2026-12-07)

**1. 坐标有两套,差 ~1.42 倍。** `mode='som'` 返回的截图是缩放的(实测 1386x1148),而
`elements[].bounds` 是**原生桌面坐标**(实测 ~1646x1626)。结果里会写明
`estimated scale ~1.42x`。所以:
- 用 `element=N` 最安全;非要 `coordinate=[x,y]` 时,必须按原生坐标系给值,
  别把截图里量到的像素直接填进去。

**2. 后台输入不是"不能",而是"看目标类型"(2026-12-07 双向实测)。**
- **经典 Win32 目标 → 后台真能干活。** Notepad++(Scintilla)后台 `type` 24 字符全部落地
  (AX 里 Pane label 与状态栏 `长度: 24` 都一致),整个过程 Hermes 一直在前台,
  用户光标和焦点未被抢。cua 官方 demo 里的 macOS TextEdit/Contacts 也属这一类。
- **现代 Win11 记事本(XAML/RichEditD2D)→ 后台白给。** `delivery_mode=background`
  返回 `ok=true` 但文档仍是 0 字符 —— PostMessage 被目标输入管线忽略,必须升 foreground。
- 判定永远看**目标自己汇报的状态**(字符数/行号/字段值),不看 `ok`。

**2b. 输入动作有粘性目标,先 capture 再动。** 直接 `type/app='X'` 会报
`input_target_mismatch`:"input actions always hit the sticky target from the last
capture/focus_app"。先 `capture(app='X')` 定住目标,再发输入;换应用必须重新 capture。

**2c. 好消息:很多点击走 UIA 而不是合成鼠标。** 实测点 Notepad++ 标签页返回
`route: accessibility`(`UIA SelectionItem.Select`)—— 不移动光标、不需要前台,比坐标点击稳。
优先用 `element=N` 让驱动自己选路由(accessibility > 合成事件 > 像素)。

**3. foreground 能落字,但长文本和中文会被压坏。** 实测发 23 字符
`"CUA probe line1 中文测试 OK"`,落地只有 10 字符 `"CUA   KKKK"` ——
ASCII 词被吞、中文变成无关键位的拉丁字母(键盘布局回退),emoji 直接没有。
结论:文本输入按**短串 + `action='wait'` + 复核**来做;要贴大段或非 ASCII 文本时,
走**剪贴板**路线(见下),不要硬 `type`。

**4. 快捷键在现代目标上可能直接失败。** 实测 `action='key', keys='ctrl+s'` 到 Win11 记事本返回
`ok=false / code=tool_invocation_failed`:"could not find a UIA AcceleratorKey …
PostMessage WM_KEYDOWN/UP is ignored by this target's input pipeline"。
此时不要重试同一个键,改**点菜单**:`capture` 找到 `MenuItem '文件'` → 点击 → 再 `capture`
拿子菜单项 → 点 `保存`。菜单项在浮层里,第一次点击后元素表会变,必须重截图。

**5. 同名窗口/浮层会让 element 序号失效。** 任何状态变化(开菜单、切 tab、弹对话框)后,
旧的 `element=N` 立刻作废 —— 永远用**最新一次 capture** 的序号。

## 大段/非 ASCII 文本的可靠输入

先试 `action='set_value'`(元素支持 AXValue 时一步到位,不开菜单、不抢焦点);
不行就走剪贴板 + 粘贴,但**粘贴前要确认目标窗口拿得到焦点**:

```bash
# 写剪贴板(本机 Windows,git-bash)
powershell -NoProfile -Command "Set-Clipboard -Value '要输入的多行文本'"
```

然后 `capture` 确认输入框 → `click` 聚焦 → `action='key', keys='ctrl+v', delivery_mode='foreground'`
→ `capture_after` 复核。若 `ctrl+v` 也报 `tool_invocation_failed`,退回逐段 `type` 短串。

## 礼貌与红线(用户定的规矩)

- **不抢焦点是默认**:background 优先;`foreground` / `bring_to_front` 会真的把窗口顶到前面,
  用户正在打字时等于抢他键盘 —— 只在必要时用,并在回复里说一声。
- **凭据不输入**:密码/2FA/卡号/CVC 绝不经 CUA(工具说明也禁);走 vault 或让用户自己填。
- **破坏性点击要停**:卸载确认、删库、格式化、"不再询问"这类复选框、`关闭` 未保存文档的弹窗 ——
  先截图给用户看清,再动。
- **别用 CUA 干脚本能干的事**:能用 CLI/配置改的,一律不用 GUI;能批量的,写脚本一次做完,
  不要让模型一步步点 50 次(慢、贵、易错)。
- **验收**:外部可见的效果(GUI 里改了设置)要重新截图确认,截图路径在结果的
  `screenshot_path`;用户要看画面时才用 `MEDIA:<path>` 交付,内部用的截图不必贴出来。

## 升级驱动(官方路径)

二进制在 `~/.cua-driver/packages/releases/<ver>-x86_64-pc-windows-msvc`, `packages/current` 软链+`~/AppData/Local/Programs/Cua/cua-driver/bin` 转发。别手拆压缩包:

```bash
cua-driver check-update --no-cache --json   # latest_version / update_available
cua-driver update --apply                   # 走官方 install.ps1,装完自动做自检
cua-driver stop                             # 必须:旧 daemon 还跑着旧二进制
cua-driver --version && cua-driver status   # 下一次 computer_use 调用会按需把新 daemon 拉起来
```

- 稳定通道只看 **0.73.x**(0.73.3→0.73.7),`check-update` 报的 latest 才是 channel 认可版;GitHub 上更晚的 0.76.x 是 prerelease(当天 macOS Open 面板/Linux KWin 修复),Windows 无收益,不强装。
- `update --apply` 副作用:会**顺带注册登录自启** Scheduled Task `cua-driver-serve`(RunLevel=Highest, `cua-driver autostart status` 查),并试图给 Claude Code/Codex 接 MCP(输出里的 `could not connect ... codex` 是 npm shim 不是 exe,可忽略)。
- 升完用 `computer_use action=list_windows` + `capture mode=vision` 各来一次当冒烟测试;`cua-driver status` 平时显示 not running 是正常的(Hermes 按调用起停)。

## 快速自检(装完/换机器后跑一遍)

1. `list_windows` 能列出窗口 → 驱动活着。
2. 对记事本 `capture mode='som'` 能看到元素 → 截图 + AX 树正常。
3. `type` 一行短 ASCII + `capture_after`,状态栏字符数变了 → 输入通道正常;
   没变 → 该目标必须 `foreground`。
4. 中文输入用一个短句测一次,落地不对就改用剪贴板路线。
