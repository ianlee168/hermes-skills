# YYB-Go(微信登录服务)部署 + 阿维塔/捷停车签到(2026-08-31)

## 背景
用户下载的"分享版"微信小程序每日签到脚本(阿维塔 avatr_分享版、捷停车 jesting_分享版)都走 YYB-Go 微信登录换凭证。Unraid 24/7 + 已有青龙面板 → YYB-Go Docker + 青龙定时任务。**这是用户的固定工作流:以后还会带更多分享版文件夹来,按本文件流程走。**

## YYB-Go-Enhanced 部署(全部实测通过)
1. 建网络:`docker network create qinglong_default`(YYB-Go compose 用 external 网络 qinglong_default;本机青龙在默认 bridge,不在这个网里)
2. `git clone https://github.com/525815266/YYB-Go-Enhanced.git /mnt/user/appdata/yyb-go`
3. 写 .env(参考 .env.example):`YYB_AUTH_DRIVER=sqlite`、`YYB_ADMIN_USER/YYB_ADMIN_PASSWORD`(预建管理员)、`YYB_BIND_ADDRESS=0.0.0.0`、`YYB_PORT=8000`、`PANEL_TYPE=qinglong`、`QL_URL=http://qinglong:5700`
4. `cd /mnt/user/appdata/yyb-go && docker compose up -d --build`(Go 编译 3-8 分钟;Dockerfile 内置 GOPROXY=goproxy.cn 国内代理;单容器、端口 8000、数据卷 ./data/{db,avatars,qr})
5. ⚠️ 权限坑:容器 yyb 用户(uid 100:101)写不进 root 属主的 ./data → `chown -R 100:101 /mnt/user/appdata/yyb-go/data` 后 restart
6. 浏览器 http://192.168.50.1:8000 → 登录 → 手机微信扫码添加账号 → 记 OpenID(状态 alive;约 25-30 天需重扫,服务端自动保活续期)

### YYB-Go API(管理/脚本共用)
- 登录(Web 会话):`POST /login` JSON {username,password} → 存 cookie jar
- 账号列表:`GET /accounts`(带 cookie);删除账号:`DELETE /accounts?ref=<openid>`(**不是 ?id=**,400 报 "ref query param is required")
- 脚本取微信 code:`POST /wxapp/getCode` body `{"ref": openid, "app_id": "<小程序appid>"}` → `data.result.code`(响应含 account 信息,可顺带核对绑定的是哪个微信)
- 多账号:每微信一个 openid;脚本配置按 `host:port/openid` 形式(脚本自动补 http://,127./192.168. 前缀按 http 处理)

## 阿维塔签到(avatr_sign.py,青龙任务 2283,`28 0 * * *`)
1. `POST {yyb_server}/wxapp/getCode`(appid `wx897fdd60b4bfbade`)→ code
2. `POST appserver-view.avatr.com/api/auth/thirdLogin`(MINI_PROGRAM 身份头)→ loginToken
3. `POST m.avatr.com/api/v6/signIn/signInRiskVerify`(AVATR_APP 身份头)→ 签到
- yyb_server 填 `http://192.168.50.1:8000`(容器内经宿主 IP 可达)
- README 强调:thirdLogin 用小程序头、签到用 App 头,appid 错报 1222
- **多账号(2026-09-15 查证)**: avatr_sign.py 只读**单个** `openid`(config.json 是字符串,不遍历数组)。加账号三前提:① 一个微信号=一个阿维塔账号 → 需另一个微信;② 该微信必须先在手机阿维塔 App 登录并签到激活过,否则 110000(同上面的坑);③ YYB-Go 扫码添加拿新 openid。落地二选一:改造脚本遍历 openids 数组(推荐,OPENID→列表 + main 循环)或复制脚本+config 到 `scripts/avatr2/` 建第二个任务(零改动、任务数变多)

### 风控 110000 的根因与解法(已闭环 ✅)
- 现象:管线 ①② 全通,③ 签到 `code=110000 风控监测到账号异常`;App/MINI 两种身份头都试过均 110000 → 与身份头无关
- **根因:扫码绑定的微信,其账号从未在手机 App 激活/签到过 → 风控见它陌生直接拦**(当时扫了"知猪侠"微信,非主力)
- **解法:YYB-Go 改绑「主力微信」**(重新扫码拿新 openid 写 config.json)→ 立即 ✅(返回 10402"今天已签到过"=防重复正常)
- 教训:部署这类签到先确认哪个微信绑的是真正在用的账号,别拿随便一台微信扫码

## 捷停车(jesting.py,青龙任务 2284,`0 9 * * *`)— 分享版脚本通用坑

1. **config.json 冲突(类级坑)**: 多个脚本都读同目录 config.json 会互踩(阿维塔已占 scripts/ 根)。**分享版脚本一律放子目录** `scripts/jesting/`(mv 脚本+config 进子目录),任务命令 `task jesting/jesting.py`;脚本用 `__file__` 定位 config,子目录隔离最稳
2. 依赖: `pip3 install 'httpx[http2]' httpx-socks pyjwt python-dotenv -i https://pypi.tuna.tsinghua.edu.cn/simple`(pycryptodome 阿维塔已装);脚本启动自检 jwt 库是否真是 pyjwt
3. 直测: `docker exec -w /ql/data/scripts/jesting qinglong python3 jesting.py`

### 静默失败调试法(类级技巧)
token 换到了但账号 0 成功、中间零输出 → 脚本某步 return 了但没 print。**写独立调试脚本直打原始响应**(getCode → token 接口原样 JSON + `jwt.decode(token, options={"verify_signature": False})` 打印 sub),一眼定位。

### 分享版脚本的两个实测 bug(新版接口漂移)
1. **JWT sub 字段漂移**: 捷停车新 token 的 sub 只有 `id`(serviceId)、没有 `userId` → parse_jwt 拿不到 user_id → run() 静默 return(判"JWT解析失败"但无输出)。补丁: `self.user_id = sub_data.get("userId") or sub_data.get("id")`。签到/任务接口实测认 serviceId。
2. **None 崩溃**: 账号未绑手机号 → `format_phone(None)` 的 `len(phone)` 炸(`object of type 'NoneType' has no len()`)。补丁: `if phone and len(phone) == 11:`。
- 改前 `cp jesting.py jesting.py.bak-20260831`;补丁后 grep 确认生效;同步本地副本
- PushPlus 推送可选(config plusplus_token)

## 环境事实
- Unraid 宿主无 python3、无 nerdtools → 一切 Python 走容器;docker compose v2.40.3
- 青龙容器内部端口 5700,宿主映射 6700;跨容器按名解析需 `docker network connect qinglong_default qinglong`
- 青龙脚本目录宿主机路径 = `/mnt/user/appdata/qinglong/scripts`(bind `/mnt/user/appdata/qinglong` → `/ql/data`)
- 凭据:gbrain `credentials/yyb-go-avatr` + `credentials/qinglong`(用户铁律:密码存脑库不落 skill)

## 账号掉线识别+重扫(2026-10-03 实测闭环，阿维塔/捷停车同时挂就是这个)

症状: 阿维塔日志 `❌ 出错: 连不上 YYB-Go(http://…:8000)。HTTP Error 502: Bad Gateway`，捷停车 `## 完成 ✅` 但 `📊 成功: 0/1`(静默版)。
**那个 502 是 YYB 自己返回的、不是容器挂了** —— 容器 `/health` 200、`Up 3 weeks` 照旧。所以别先重启容器，先看账号。

判据三连(任一成立就先按重扫处理):
1. `POST /wxapp/getCode` body `{"ref":"<openid>","app_id":"wx897fdd60b4bfbade"}` → `{"code":502,"msg":"call failed: refresh account credentials: refresh failed: code=-109 msg=RC_PARAMS_INVALID"}`
2. 容器日志: `keepalive: account id=N refresh failed: code=-109 msg=RC_PARAMS_INVALID`
3. `GET /accounts`(需登录 cookie)里该账号 `status:"unknown"`、`rescan_recommended:true`
账号约 **25–30 天**需重扫(与容器 Up 时长差不多时就该怀疑)。

重扫流程(全程走 API，不必把密码贴聊天/让用户自己登录):
1. `POST /login {username,password}` 拿 cookie(凭据取自 gbrain `credentials/yyb-go-avatr`，条目格式 `- 管理员: user / pass`)
2. `POST /qr` body `{}` → `{"session_id":…,"image_url":"/qr/<sid>/image","status":"pending"}`（⚠️ 本版 `?as_base64=true` 不生效，直接取图端点）
3. `GET /qr/<sid>/image` → 二维码 JPEG，存盘后用 MEDIA: 发给用户，让他用**手机微信**扫(必须主力微信；非主力会踩 110000)
4. `GET /qr/<sid>/poll` → 扫完变 `{"status":"authorized","errcode":405}`
5. ⚠️ **最后必做 `POST /qr/<sid>/confirm`** —— 网页版自动做，走 API 不调这步就永远停在 authorized(实测白扫一张)；成功后该账号 `status:"alive"`、`rescan_recommended:false`
6. 重扫**同一个微信 → openid 不变** → `scripts/config.json`(avatr) 与 `scripts/jesting/config.json` **无需改**；换了微信才要同步新 openid
7. 验证: `docker exec -w /ql/data/scripts qinglong python3 avatr_sign.py` 与 `docker exec -w /ql/data/scripts/jesting qinglong python3 jesting.py` → 期望 `✅ 阿维塔签到成功` / `📊 成功: 1/1`
8. 误扫/用错微信的那张: `POST /qr/<sid>/cancel` 作废掉(否则事后被 confirm 会绑错号)

### 判「扫的是不是绑了阿维塔的那个微信」(2026-11-11 实测)

用户扫码后 `GET /accounts` 会多出一个账号条目,但 **alive ≠ 能用**: 小号扫进来照样 `alive`,`getCode` 也能返回 32 位 code。真正的判据在第三步 thirdLogin:

- 绑对了: `{"code":0,"result":{"loginToken":"<169 字符 JWT>","bindAccountFlag":1}}`
- 扫错号: `{"code":0,"result":{"loginToken":null,"bindAccountFlag":0,"firstLogin":false}}` ← 该微信没有阿维塔账号

扫错号**不会报错**,阿维塔脚本只写 `❌ 没拿到有效登录凭证`,极易误判成"码没扫上"。处置: 换回绑过阿维塔的那个微信重扫;若那个微信已不可用,让用户用当前微信先在阿维塔小程序/App 登录并手动签到一次(绑定建立后同一张已扫的码即可换出凭证,不必再扫)。小号留下的账号条目不用删(脚本只按 config.json 里的 openid 取 code),但排查时别被它误导。快速验证: `docker exec qinglong python3 /ql/data/scripts/yyb_watch.py --no-push`。

### 巡检自动化(2026-11-11)

青龙任务 **2368「YYB-Go登录态巡检」**: `task yyb_watch.py`,排期 `10 10,21 * * *`。三层判据(服务层 health / 凭据层 getCode 502 / 绑定层 thirdLogin token) + 连续异常天数,正常静默、异常推 TG。本节 1-8 步就是它报警后的手动作业流程;巡检脚本源码同仓 `qinglong/scripts/yyb_watch.py`。

**第四层:保活层(2026-12-12 加, 12-14 修正)**: keepalive 实测约每 **1h58m** 续一次(每次把 `expires_at` 推到 now+7200s),所以 `credential_expires_at - now` 正常在 **7200s → ~120s 锯齿轮动**。🚠 **千万别拿"剩余秒数小"当报警**: 2026-12-14 10:40 的误报就是这样来的(采样点正好落在续期前 2 分钟,剩 242s,而当时 health/alive/getCode/thirdLogin 全绿)。也不要拿 `credential_expires_in`(静态窗口值,永远 7200,永不触发)。**真判据只有两条**: (a) `expires_at - now <= 0` 已过期; (b) `expires_at` 超过 `YYB_STALL_HOURS`(默认 4h = 2 个续期周期)没推进 → keepalive 停滞。状态存 `.yyb_watch_state.json` 的 `cred` 键(`{openid:{expires_at,seen}}`,seen 只在 expires_at 变化时刷新)。前提: 必须有 `/ql/data/scripts/.yyb_admin.json`(`{"username":..,"password":..}`,gbrain `credentials/yyb-avatr`,chmod 600),否则跳过整个账号层。报警路验证方法(已实测): 先正常跑一次对齐 `expires_at`,再把 state 里 `seen` 往前拨 6h → 重跑 `--no-push` 应打 `PROBLEM: 账号 XX 凭据 6.0 小时没推进 expires_at → keepalive 停滞`。已过期支路无法不造 API 假数据来测(expires_at 取自 API 不取 state)。

**“怎么现在失效有点频繁”类问题的回答框架(2026-12-12 实测)**: 先拉 8 天任务日志时间线(avatr `签到成功/连签N天`、jesting `成功: x/1`),再对上游 release 日期。事实形态: 阿维塔 12-05~12-11 全成功(连签 25→31 天),只有 12-12 00:28 报 502 —— **不是寿命变短,是 12-11 腾讯改协议**;而 11-11 扫的码 → 12-11 正好 30 天自然到期,两件事撞在一起才显得频繁。真实节奏: 凭证寿命约 30 天(微信 OAuth 硬期限,躲不掉) + 腾讯不定期改校验(只能等上游修 + 升级)。能控的只有“发现晚”这一环 → 靠第四层巡检把发现提前到当天。

### 二维码状态码语义 +「扫错微信」的判据(2026-11-11 实测)

- `GET /qr/<sid>/poll` 的 `data.status` 只有三档:`pending`(未扫)→ `authorized`(已扫确认,**必须再 confirm**,否则账号永远不更新)→ `expired`(errcode 402,码超时作废)。**二维码 TTL 是分钟级**:用户没在两三分钟内扫就报废。用户回一句「失效了/再来」时不要再排查原因,直接 `POST /qr` 现取一张新的再发;连发几次都正常。
- **扫错微信不会报错,只会静默换不出凭证** —— 这是最容易误判成"账号又死了"的形态:`confirm` 成功、新账号 `status=alive`、`/wxapp/getCode` 也正常返回 code(32 位),但阿维塔 `thirdLogin` 回 `code=0` 而 `result.loginToken=null`、`bindAccountFlag=0`、`firstLogin=false` → 脚本报 `❌ 没拿到有效登录凭证`。含义是**这个微信根本没绑阿维塔账号**(与 110000 不同:110000 是绑了但没在 App 激活过;空 result 是压根没绑)。
- **一眼认出扫错了**: `confirm` 返回的 `data.openid` 与脚本 config.json 里的 `openid` **不相等** = 用户扫的是另一个微信号(openid 没变才是同一个微信重扫)。此时 `/accounts` 会多出一条新记录、旧的主力账号仍是 `unknown`,别把新账号的 alive 当成修好了。
- 处置:让用户改用**平时签到阿维塔的那个微信**重扫(把上一张 `POST /qr/<sid>/cancel`);那个微信已不用的话,备选是先在该微信号上打开阿维塔小程序/App 登录并手动签到一次完成绑定,再重扫。新增的误绑账号可留着(alive 无害),别拿它去跑签到。

### 隔离探针:不碰线上 config 验证某 openid 能不能签(2026-11-11 实测)

重扫后想确认"这个 openid 到底能不能签到"时,别改 `/ql/data/scripts/config.json` 再跑任务 —— 把脚本和一份改过 openid 的 config 复制到容器 `/tmp` 子目录直跑即可(脚本用 `__file__` 定位 config,天然隔离):

```
os.makedirs("/tmp/aprobe"); shutil.copy2("/ql/data/scripts/avatr_sign.py", "/tmp/aprobe/")
cfg=json.load(open("/ql/data/scripts/config.json")); cfg["openid"]=<新 openid>
json.dump(cfg, open("/tmp/aprobe/config.json","w"), ensure_ascii=False)
subprocess.run([sys.executable, "/tmp/aprobe/avatr_sign.py"], cwd="/tmp/aprobe")
```

- 探针本身在宿主机写好 → `scp` 到宿主 → `docker cp` 进容器 → `docker exec qinglong python3 /tmp/probe.py`(宿主机无 python3)。
- 要**原始响应**就把脚本当模块 import(`importlib.util.spec_from_file_location`),复用它的 `gen_sign()`/`HOST` 常量自己打一次 `thirdLogin`,打印字段**结构**(`{k: "<str len N>"}`),绝不把 loginToken 本体打出来。


## 2026-12-11 腾讯收紧应用宝 OAuth → appstore 渠道全废，改 pcmgr 渠道（实测闭环）

症状: 阿维塔 `getCode` 502(`RC_PARAMS_INVALID`) + 接着扫码只能走到 `confirm` 报 **409 `buffer not ready: OAuth callback did not set required cookies`**。

**教训（2026-12-12 复盘，别再重犯）**: 遇到 skill 里没有的错误串（本例 `OAuth callback did not set required cookies`），**第一步是先查上游 issue，再动本地**——`gh api "search/issues?q=repo:525815266/YYB-Go-Enhanced+<错误串>"` 一分钟就知道是不是全网都炸了。本次因为先猜"本地镜像旧了→升级试试"，白让用户多扫了两次码（先新版隔离环境、再自建探针）。正确顺序: ① 报警→重扫一次（必做）② confirm 报陌串→查上游 issue/release ③ 确认是上游问题时，优先换渠道而非等修。顺便记住: 8 月的旧镜像根本没有 `product` 参数（只有 appstore 一条渠道），所以"升级 + 换渠道"两步是一体的。

**判据必须自己跑探针，不要靠“换了新版还是报同样错”下结论**（本案两版都同样失败，差点误判成版本 bug）:
1. 独立脚本(本地 python + cookiejar)走微信官方 qrconnect: `https://open.weixin.qq.com/connect/qrconnect?appid=wxd44977328b36e647&redirect_uri=<pc_yyb/pcyyb_oauth>&scope=snsapi_login,snsapi_runtime_pcsdk&state=web&fast_login=1&self_redirect=true` → 页面里 `/connect/qrcode/<uuid>` 取图
2. `https://long.open.weixin.qq.com/connect/l/qrconnect?uuid=<uuid>&_=<ts>` → 扫完得 `wx_errcode=405` + `wx_code='<32位>'`
3. 用该 code 直接 GET `https://yybadaccess.3g.qq.com/pc_yyb/pcyyb_oauth?login_type=WX&code=<code>&state=web` → 实测 **403 `{"code":-107,"msg":"RC_NO_AUTH_ERR"}` 且 Set-Cookie 为空**（无 openid/accesstoken）→ YYB 必然报 409。伪 code 也是同一个 -107，说明腾讯把整条应用宝网页 OAuth 关了，与账号、版本、代理、网络都无关。
4. 上游已确认: GitHub `525815266/YYB-Go-Enhanced#197`（2026-12-11 17:06~17:35 改的限制，多人复现，当天无修法）。

**绕行 = 换扫码渠道（已生效）**: v0.3.x 支持 5 条渠道 `appstore / pcmgr / gameassist / qqbrowser / ldplayer`。
- `POST /qr` body `{"product":"pcmgr"}` → 腾讯电脑管家渠道(回调 `security.guanjia.qq.com/login`)，**同一个微信**扫 → `confirm` 返回 code=0、`status=alive`
- ⚠️ 新 openid **带渠道前缀**: `pcmgr:625095277`（不再是 32 位 ow… 串）
- 改两处配置即可，脚本本身不用动: `scripts/config.json` 的 `openid`、`scripts/jesting/config.json` 的 `servers:["192.168.50.1:8000/pcmgr:625095277"]`
- 验证: 单跑 `avatr_sign.py`(`✅ 阿维塔签到成功 … 连签 N 天`)、`jesting.py`(`📊 成功: 1/1`)、`yyb_watch.py --no-push`(`✅ YYB-Go 与微信绑定态正常`)

**升级到新版(2026-12-12 实操, 可回滚)**:
1. `docker tag <旧镜像> local/yyb-go:rollback-<date>`；`mv data data.pre-v<ver>-<date>` 备份
2. `git reset --hard origin/main`（compose.yaml 已改成拉 `ghcr.io/525815266/yyb-go-enhanced:latest`）
3. `.env` 把 `YYB_KEEPALIVE_INTERVAL=2m`、`YYB_KEEPALIVE_AHEAD=4m`（新版默认，对齐应用宝客户端）
4. `docker compose up -d` → `/health` 200 → 登录 → `GET /accounts`
5. ⚠️ **先在隔离容器(另开端口 + 独立 data 目录)验证新版，再切线上**；切换时**必须先删掉测试容器**，否则 `mv test-data data` 后两个容器挂到同一个 sqlite 上。

**上游巡检**: 青龙任务「YYB上游修复巡检」`*/30 * * * *`，脚本 `yyb_upstream_watch.py`（盯 release tag + issue #197 状态/维护者评论，出现修复迹象才推 TG，否则静默；`--force-push` 测通道、`--json` 供复用）。应用宝渠道修好后可以考虑切回官方 appstore 渠道。

**上游已修(#198/#197) → v0.3.21 升级实操(2026-12-12, 已验证 pcmgr 路子不受影响)**:

- 镜像自带 rollback 标记的写法: `docker tag ghcr.io/525815266/yyb-go-enhanced:latest local/yyb-go:rollback-v0320-<date>` + `cp -a data data.bak-v0320-<date>`(data 仅 1MB, 直接拷最省事)
- **compose.yaml 同时有 build 和 image 段** → 直接 `docker compose up -d` 会用本地**旧源码**重建; 正确顺序: `git fetch --depth=1 + git reset --hard origin/main`(VERSION 变 0.3.21)→ `docker pull ghcr.io/525815266/yyb-go-enhanced:0.3.21` → `.env` 加 `YYB_IMAGE=ghcr.io/525815266/yyb-go-enhanced:0.3.21`(**pin 版本号, 不跟 latest** 免得哪天被静默升级)→ `docker compose up -d --force-recreate yyb-go` → 用 `docker inspect yyb-go --format '{{.Image}}'` 与 `docker image inspect <tag> --format '{{.Id}} {{.Created}}'` 对表(新旧 digest 必不同)
- **升级完别急着让用户重扫**: 先查 `GET /accounts` → 老 pcmgr 账号仍是 `alive` 且 `credential_expires_in` ~2548800s(29.5 天); 再 `POST /wxapp/getCode` 拿 32 位 code 成功 → 说明**凭据层本来就没坏**, 重扫是“切回官方 appstore 渠道”的可选项, 不是修复必需
- 端到端验证顺序: `getCode` → `docker exec -w /ql/data/scripts qinglong python3 avatr_sign.py`(期望 `✅ 阿维塔签到成功 / ③ 今天已签到过`)→ `python3 jesting.py`(期望 `📊 成功: 1/1`; **看这两行别看 `## 完成 ✅`**)→ `yyb_watch.py --no-push`(期望 `thirdLogin: code=0 token_len=169 bind=1` + `✅ 正常`)
- 判断“要不要重扫”只看三处, 别凭上游说“修好了”就让用户白扫: ① `/accounts` status/`rescan_recommended` ② `getCode` 是否 502 ③ `thirdLogin` 的 `loginToken` 是否非空

**v0.3.21 的 appstore 修复已验证生效(2026-12-12)**: 用主力微信扫 v0.3.21 生成的 appstore 码 → `poll` 直接 `authorized/errcode 405`(不再 403/409)→ `confirm` 返回 `code=0`、新账号 `status:alive`、**openid 回到官方 32 位形式**(`owNAX6gO…`),不再带 `pcmgr:` 前缀。切回官方渠道只需改两份 config 的 openid + 单跑两个脚本: `sed -i "s/pcmgr:<uin>/<新openid>/g" config.json jesting/config.json`(先 `cp` 到 `.bak-<ts>`),改完 `getCode` 200 且阿维塔 `✅ 签到成功`、捷停车 `📊 成功: 1/1`、`yyb_watch --no-push` 报 `bind=1` 即闭环。老 pcmgr 账号可留着当备用(脚本只按 config 里的 openid 取码)。⚠️ appstore 账号创建时 `credential_expires_in` 只有 **7200s**(OAuth refresh token 窗口),靠 `YYB_KEEPALIVE_INTERVAL=2m` 维持,别拿这个数字当成“两天又掉了”。

**不要为这类到期挂监测**(2026-10-03 用户明确否决): 阿维塔 App 自己会提醒用户去签到, 用户从 app 知道后就来找 agent 重扫。agent 收到"阿维塔/捷停车挂了"的消息时, 直接按上面 1-8 步走(取二维码 MEDIA 发用户扫 → poll → **confirm** → 单跑验证), 全程不需用户登 YYB 后台或提供密码。

## v0.3.23 升级(2026-12-17, 从 v0.3.21 直跳, **无需重扫**)

**上游节奏**: 2026-12-11~12-17 一周发了 0.3.19→0.3.23 五个版本(腾讯连环在校验上加码)。评估新版只看两件事: release notes 是否涉及本渠道(我们用 `appstore`) + 最新 issue 有没有"刚更新还是坏"的反馈。

- **v0.3.22(12-14)是未完成的修**: 号称修应用宝扫码 403(#199), 但多人实测仍 403(#205) —— 腾讯真正校验是「必须有一条用该 guid 注册的 `wss://yybadaccessuse.3g.qq.com/pcyyb/subscribe` 常驻订阅连接在线, 回调期间不能断」。
- **v0.3.23(12-17)才是真修**: 应用宝/手游助手设备登记 + 周期心跳(默认 300s/15s, 可调 `YYB_APPSTORE_PING_INTERVAL`/`YYB_APPSTORE_PING_TIMEOUT`/`YYB_APPSTORE_QIMEI36`), 统一扫码会话/启动恢复/回调设备标识。启动日志多一行 `device subscription heartbeat: interval=5m0s pong_timeout=15s`。compose.yaml 与 0.3.21 无差异, 不必往 .env 加任何东西(新 env 走默认)。
- **升级步骤(可回滚, 与 0.3.21 同款)**:
  1. `docker tag ghcr.io/525815266/yyb-go-enhanced:0.3.21 local/yyb-go:rollback-v0321-<date>` + `cp -a data data.bak-v0321-<date>`
  2. `git reset --hard v0.3.23`(VERSION 变 0.3.23) → `docker pull ghcr.io/525815266/yyb-go-enhanced:0.3.23`
  3. `.env` 把 `YYB_IMAGE=` pin 到 `:0.3.23` → `docker compose up -d --force-recreate yyb-go`
  4. 对表: `docker inspect yyb-go --format '{{.Image}}'` == `docker image inspect <tag> --format '{{.Id}}'`(且与原 0.3.21 digest 不同) + `/health` 200
- **不需要重扫**: 0.3.21 时代创建的 appstore 账号(credentials 里没有 device_guid)升级后仍 `alive`, `getCode` 200 / 32 位 code 正常, 阿维塔/捷停车/巡检全绿。`GET /accounts` 里 `heartbeat.connected=false` 是老账号没绑 device_guid 的**正常表现**(订阅心跳只给新扫的账号起), 别为它让用户扫码。设备订阅只影响扫码/回调路径, `getCode`/keepalive 不走它 → 等真到期/掉线再重扫, 那时 0.3.23 的新链路才是修好的。
- **升级后验证顺序**: `/health` → 登录 `GET /accounts`(status=alive, rescan_recommended=false) → qinglong 容器内 `POST /wxapp/getCode`(code len 32) → `docker exec -w /ql/data/scripts qinglong python3 avatr_sign.py`(今日已签则报 `今天已签到过`) → `docker exec -w /ql/data/scripts/jesting qinglong python3 jesting.py`(看 `📊 成功: 1/1`) → `docker exec qinglong python3 /ql/data/scripts/yyb_watch.py --no-push`(三层全绿)。
