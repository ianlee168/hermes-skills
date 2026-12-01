---
name: go2rtc-camera
description: go2rtc 流媒体服务器管理 — Xiaomi/米家摄像头 P2P 集成、DID 管理、token 刷新、断流看门狗。涵盖 docker-compose 卷挂载、go2rtc API、静默失速诊断与自动恢复。
triggers:
  - "go2rtc 添加摄像头"
  - "xiaomi camera p2p"
  - "go2rtc i/o timeout"
  - "go2rtc 401 unauthorized"
  - "go2rtc read-only"
  - "摄像头 ip 变了"
  - "摄像头 did 变了"
  - "no frames"
  - "no frames have been received"
  - "摄像头没画面"
  - "摄像头又没画面"
  - "没画面"
  - "画面冻结"
  - "画面卡住"
  - "快照不动"
  - "5000 断了"
  - "5000 没画面"
  - "frigate 打不开"
---

# go2rtc Camera Streaming

## 快速诊断

> ⚠️ **动手前先读完全文**。三种断流各有不同修法,先分类再动手:
> ① 日志 401 刷屏 → 凭证过期(2026-08-27 起 restart 已不够,走 WebUI 验证码登录)
> ② producer 在、`bytes_recv` 冻结不动、日志无 401 → **静默失速**,`docker restart go2rtc` 即恢复(见下节)
> ③ `/api/streams` 返回 `{}` → streams 节被 WebUI 清空,从备份恢复

| 症状 | 第一步 |
|------|--------|
| Frigate 没画面 / `No frames received` | 查 `/api/streams`:`{}` → streams 节被清空,从备份恢复;有 producer 但 bytes 不动 → 分辨 401 / 静默失速 / 旧版 CS2 缓冲溢出(见下) |
| `pop buffer is full` / `xiaomi/miss` | 静默失速前兆,见「静默失速」节 |
| `i/o timeout` | 确认 DID 是否变了(摄像头 IP 改了 = DID 变了) |
| `401 Unauthorized` | **2026-08-27 起 restart 不再够**(风控升级)→ 走 WebUI 验证码登录流程(见下) |
| `read-only file system` | docker-compose.yml 挂载是 `:ro`,改成 `:rw` |
| Load Devices 无响应 | 检查 NAS 网络能不能访问 `api.io.mi.com` |

---

## ⚠️ 版本坑:1.9.14 的 CS2 缓冲溢出会周期性拆流(2026-12-01 定案,现固定 1.10.0)

**症状**:画面时好时坏;`docker logs go2rtc | grep -c "pop buffer is full"` 一小时 **3000~4800 条**(平均<2 秒一条),每 ~110-150 秒升级成一次完整断流 + 重新 dial;日志里 `cs2: pop buffer is full` 与 `retry=0 to url=xiaomi://...` 成对出现。最终某次重拨**握手成功却再也不出数据** → 静默失速,黑屏数小时也没人发现。

**根因**:go2rtc ≤1.9.14 的 xiaomi/cs2 媒体通道 pop buffer **硬编码 100 包**,消费端稍慢(相机 Wi-Fi 抖动、Frigate 5fps 探测)就溢出,溢出被当**致命错误**,整条相机连接被拆掉重来;1.9.14 另有 "CS2 handshake stalling when the first probe write fails"(首探针写失败后握手卡死)缺陷,就是长时间黑屏的直接死因。

**修复**:升级到 **v1.10.0**(2026-11-29 发布),Xiaomi 相关条目:CS2 pop buffer 错误带队列深度(#2385/#2280/#2307/#2377)、关闭 CS2 会话释放相机流槽(#2728)、**修 CS2 首探针写失败导致的握手卡死(#2686/#2393)**、CS2 保活 ping(#2755)。
```bash
cd /mnt/user/appdata/go2rtc && cp go2rtc.yaml go2rtc.yaml.bak-$(date +%Y%m%d-%H%M%S) && cp docker-compose.yml docker-compose.yml.bak-$(date +%Y%m%d-%H%M%S)
sed -i 's|image: alexxit/go2rtc:latest|image: alexxit/go2rtc:1.10.0|' docker-compose.yml && docker compose pull && docker compose up -d
```
**验收(升级后实测)**:`pop buffer` 计数 **0**、断流重拨几乎消失(只剩开机握手 1 次)、`bytes_recv` 稳定增长、Frigate 录像无缺口、`camera_fps` 反而更高(5.1 → 7.1)。
**回滚**:把 image 改回 `alexxit/go2rtc:1.9.14` + `docker compose up -d`。

> ⚠️ `image: ...:latest` 只是标签,**不会自己跟随上游更新**;容器不重建就永远停在旧版本。升级必须显式钉版本号。

---

## ⚠️ 静默失速(P2P 假死)— 2026-12-01 实战,第二常见

**症状**:Frigate 页面没画面。`/api/streams` 里 producer **齐全**(有 `remote_addr`、`user_agent: CS2 (...)`、`medias` 有 H265),但 `bytes_recv` / `packets` **十几秒一个字节都不涨**;go2rtc 日志里 **一条 401 都没有**,只有周期性 `new consumer stream=cw300`(Frigate watchdog 每 20 秒重连一次);Frigate 日志刷 `Error opening input: Invalid data found when processing input`。

**Frigate stats 的判据**(比日志直观):
- 正常:`camera_fps ≈ 5`,`process_fps ≈ 5`
- 静默失速:`camera_fps: 0.0` 但 `process_fps: 5.1`(**这个反差就是铁证**)

**根因**:小米 P2P 会话静默死掉(套接字还在、对端不推流),go2rtc 不会自己重连,要重启进程重新握手。

**修复**:`docker restart go2rtc`,约 10 秒后 producer 重新 dial,`bytes_recv` 开始增长、Frigate `camera_fps` 回到 5.1。

### 硬验证(别信快照)
```bash
# 10 秒内 bytes 是否增长(Unraid 上**没有 python3**,别用 python 解析!)
ssh root@<NAS_IP> 'get(){ curl -s -m 5 http://127.0.0.1:1986/api/streams | tr "," "\n" | grep -E "\"bytes_recv\"|\"packets\"" | tr "\n" " "; }; echo "t0: $(get)"; sleep 10; echo "t10: $(get)"'
# 两次输出一样 = 静默失速;t10 明显变大 = 通
```
本地再交叉验证:抓两张 `http://<NAS_IP>:5000/api/<cam>/latest.jpg?h=720` 比 `md5sum`,**不同 = 活画面**(黑屏/灰屏 jpg 会压到几 KB,正常画面约 90-100KB)。

---

## 看门狗 v2(401 + 静默失速双检,2026-12-01 升级)

路径 `/boot/custom/scripts/go2rtc-watchdog.sh`,root crontab 每分钟跑,日志 `/boot/custom/scripts/go2rtc-watchdog.log`。

- **检查 1**:近 2 分钟日志出现 `401 Unauthorized` → 重启
- **检查 2**(新增):`/api/streams` 的 `bytes_recv` 连续 `STALL_SECS=180` 秒不变 → 判定静默失速 → 重启
  - 状态文件 `/var/log/go2rtc-watchdog.bytes`(`<epoch> <bytes>`);bytes 变化即刷新时间戳,冻结则保留老时间戳累积计时
  - API 无 producer / bytes=0 时**不动作**(交给 Frigate 自己的 watchdog 重试,避免和摄像头离线互刷重启)
- **5 分钟冷却** `/var/log/go2rtc-watchdog.cooldown`,两种触发共用
- 测试钩子:`DRYRUN=1`(只写日志不动容器)、`FORCE_BYTES=<n>`(伪造 API 读数模拟冻结)、`STALL_SECS=<n>`
- ⚠️ Unraid `/boot` 是 FAT32 无执行位 → crontab 必须 `bash /boot/custom/scripts/go2rtc-watchdog.sh`(chmod +x 无效);crontab 持久化在 `/boot/config/go`
- 改脚本流程:`cp` 备份带时间戳 → 覆盖 → **实测三条路径再收工**(健康流不重启 / 模拟冻结会重启 / 冷却期内不重复重启)

---

## ⚠️ 401 凭证过期 = 失联头号原因(2026-08 实战)

**症状**:Frigate 页面没画面,go2rtc 日志每 ~10 秒一条 `401 Unauthorized`,持续数天(实测累计 31,161 次)。
**根因**:小米 P2P 凭证有有效期,过期后 go2rtc 无法向米家云重认证。
**修复**:`docker restart go2rtc` 重启即重新认证,生成全新 P2P 凭证,401 归零(但 2026-08-27 起风控升级后可能不够,见下)。

### ⚠️ 2026-08-27 风控升级:restart 不再够,必须 WebUI 验证码登录

**症状**:`docker restart go2rtc` 后 401 依旧;`i/o timeout` 媒体流读不到;`/api/streams` 里 producer 在但 consumers null、快照字节不变。

**根因**:小米风控升级——令牌过期后 go2rtc 直连登录被拒(401),需**短信验证码**重新认证。

**修复(唯一有效路径)**:
1. 浏览器开 `http://<NAS_IP>:1986` → **add** → 拉到最底 **Xiaomi**
2. 账号框选已有账号 → 密码框填密码 → **login** → 小米要求验证码(captcha + send)
3. 点 **send** → 手机收短信 → 验证码填入 → 确认(**这一步需要用户配合,agent 拿不到短信**)
4. 登录成功 → go2rtc **自动生成全新 V1 令牌并写回 go2rtc.yaml**(xiaomi 节 userId 行更新)
5. `docker restart go2rtc` → 验证 `/api/streams` 的 `bytes` 增长

**🔴 致命坑(2026-08-27 实测)**:WebUI 登录保存配置时**会重写 go2rtc.yaml,可能把 `streams:` 节整个清空**!
- 症状:登录成功但画面还是没恢复;`/api/streams` 返回 `{}`;yaml 只剩 ~14 行(streams 节空了)
- **改配置前必须先 `cp go2rtc.yaml go2rtc.yaml.bak-$(date +%Y%m%d-%H%M%S)`**(每次都要)
- 修复:从备份把 `streams:` 节加回(append 到 `streams:` 后),再 restart

## 架构

```
go2rtc 容器 (NAS Docker, host 网络)
  ├─ :1986 api      ← 诊断入口(/api/streams)
  ├─ :8556 rtsp     ← 给 Frigate 拉流:rtsp://<NAS_IP>:8556/<stream_name>
  └─ xiaomi://?did=XXXXX → 米家云 API → P2P 链路 → 摄像头
```

- go2rtc 通过 Xiaomi Cloud 获取设备流地址,建立 P2P 直连
- DID(设备 ID)由米家云分配,摄像头 IP 变化 ≠ DID 变化,但 IP 改了且云端未更新时会导致 P2P 失败
- token 存于 `go2rtc.yaml` 的 `xiaomi:` 节,格式为 `userId: V1:encryptedToken`(公开文档一律打码)

---

## 典型工作流

### 1. 添加新摄像头(Xiaomi/米家)

```bash
# 确认卷是读写
ssh root@<NAS_IP> "grep 'go2rtc' /mnt/user/appdata/go2rtc/docker-compose.yml"
# WebUI: http://<NAS_IP>:1986 → Add → Xiaomi → 登录 → Load Devices → 选择设备
```

### 2. 摄像头 IP 变了(DID 也变了)——完整恢复流程

**典型症状**:之前好好的摄像头突然 `i/o timeout`,但米家 App 能正常看画面。

**原因**:路由器 DHCP 给摄像头分配了新 IP,米家云端 DID 随之更新,但 go2rtc yaml 里还是旧的 DID。

**排查步骤**:
```bash
# 1. 确认摄像头在米家 App 里正常工作(排除硬件/网络层),并 ping 通
# 2. 确认 docker-compose 挂载是 rw(否则 WebUI 保存失败)
ssh root@<NAS_IP> "grep ':ro' /mnt/user/appdata/go2rtc/docker-compose.yml"  # 应无输出
# 3. WebUI 重新登录(清除旧 token)→ Load Devices 看新 DID
# 4. 查 API 验证
ssh root@<NAS_IP> "curl -s http://127.0.0.1:1986/api/streams"
```

**关键修复点**:WebUI 点 Add 后配置**不会自动写入** `go2rtc.yaml`,必须手动写(见下节)。

### 3. 手写 stream 配置

```bash
cp /mnt/user/appdata/go2rtc/go2rtc.yaml /mnt/user/appdata/go2rtc/go2rtc.yaml.bak-$(date +%Y%m%d-%H%M%S)
# 在 streams: 节下追加(保持已有 xiaomi: token 节不动)
#   streams:
#     <name>:
#       - "xiaomi://<userId>:***@<cam_ip>?did=<DID>&model=<model>&retries=60&timeout=30s"
docker restart go2rtc   # 等 10-15 秒再查 bytes 是否增长
```

### 4. token 刷新(401 Unauthorized,风控未升级时可用)

```bash
ssh root@<NAS_IP> "cp /mnt/user/appdata/go2rtc/go2rtc.yaml /mnt/user/appdata/go2rtc/go2rtc.yaml.bak"
ssh root@<NAS_IP> "sed -i '/^xiaomi:/,/^[^ ]/d' /mnt/user/appdata/go2rtc/go2rtc.yaml && docker restart go2rtc"
```

### 5. 只读文件系统修复

```bash
ssh root@<NAS_IP> "sed -i 's/:ro/:rw/' /mnt/user/appdata/go2rtc/docker-compose.yml && cd /mnt/user/appdata/go2rtc && docker compose up -d"
```
验证:`docker inspect go2rtc --format '{{json .Mounts}}'` 中 `RW: true`

---

## go2rtc API 常用端点

| 端点 | 用途 |
|------|------|
| `GET /api/streams` | 列出所有流(含 producer bytes/packets) |
| `GET /api/streams?src=NAME` | 单流详情 |
| `DELETE /api/streams?src=NAME` | 删除流(需确认) |
| `GET /api/xiaomi` | 已存 Xiaomi 账号 |
| `GET /api` | 服务器信息(版本、配置路径) |

⚠️ API 端口以 yaml 的 `api.listen` 为准(实测改成了 `:1986`,不是默认 1984);`curl` 打到 RTSP 端口会得到 `WRN error="unsupported method: GET"`。

## 判断标准(API 输出)

- `producers` 为空 / `bytes: 0` → P2P 未建立,超时中
- `bytes` 持续增长 → **P2P 已通**
- producer 有 `remote_addr` + `user_agent` 但 bytes 冻结 → **静默失速**,重启 go2rtc
- 有 `consumers`(RTSP consumer)→ RTSP 输出可用

## P2P 失败排查

```
i/o timeout 原因:
  1. DID 变了(旧 DID 指向的设备不存在了)
  2. 摄像头在局域网但走云端 P2P,双方 NAT 类型不兼容
  3. webrtc candidates 未正确配置(NAS 实际 IP 要写对)
```

---

## 环境坑

- **Unraid 上没有 `python3`**:别写 `python3 -c "import json..."` 解析 API,用 `tr ',' '\n' | grep` 或 `grep -o '"bytes_recv":[0-9]*'`。
- **Frigate 容器里没有 PATH 内的 `ffprobe/ffmpeg`**:想直接探测流,用 go2rtc 的 `/api/streams` 或 `curl` latest.jpg,别 `docker exec frigate ffprobe`。
- **`format_name: "xiaomi/miss"` 是正常值**(信令走 miss 服务,`user_agent` 是 `CS2 (...)`),不是错误。
- **别被 latest.jpg 骗**:静态场景下快照看着不动,但 jpg 字节数会随编码微变;最稳的是 `/api/streams` 的 bytes 增速。
