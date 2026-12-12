---
name: unraid-server-ops
description: Use when installing a Docker app on Unraid or a container/NAS job breaks.
---

# Unraid Server Ops — User Scripts & Docker debugging

Home Unraid server: **192.168.50.1**, SSH as `root` (key-based auth from the Windows host). Reachable: `ping 192.168.50.1`; connect: `ssh root@192.168.50.1`.

## Where things live

| Thing | Path |
|-------|------|
| User Scripts plugin scripts | `/boot/config/plugins/user.scripts/scripts/<name>/script` |
| Schedule config | `/tmp/user.scripts/schedule.json` |
| Running/finished markers | `/tmp/user.scripts/running/`, `/tmp/user.scripts/finished/` |
| Plugin runtime copy | `/tmp/user.scripts/tmpScripts/<name>/script` |
| Immich app dir | `/mnt/user/appdata/immich` (`.env`, `docker-compose.yml`) |
| Immich photos storage | `/mnt/user/imch_photos` (upload/, library/, thumbs/, encoded-video/…) |
| Immich port | 2283 (not 2238 — user sometimes misremembers) |
| Agent2API（自建容器，2026-11-11 部署） | 端口 3065（面板 `/` + OpenAI 兼容网关 `/v1`），镜像 `aimodcc/agent2api:latest`，数据 `/mnt/user/appdata/agent2api` → `/data`，健康检查 `curl http://127.0.0.1:3065/health`；已入 autostart，模板 `my-agent2api.xml` |

| AnGe-Panel（自建容器，2026-12-12 v2.37→v2.52） | 端口 **3005**（`/` = 面板，Sun-Panel 增强分支的个人导航站），镜像 `ghcr.io/liandu2024/ange-panel:latest`，数据 `/mnt/user/appdata/ange-panel` → `/data`（容器内 `conf`/`database`/`uploads`/`runtime` 全是指向 `/data` 的软链，实际 26M），无常驻 env，`--restart unless-stopped`，模板 `my-AnGe-Panel.xml`（2026-12-12 补建；此前是裸 `docker run`，Docker 页里是 orphan） |

### Immich storage layout & \"recent photos missing\" pitfall (v3.x)

- **The Storage Template is OFF by default on new instances (Immich ≥1.92; the feature still exists in v3.x).** With it off, originals keep their UUID names under `upload/<owner-user-UUID>/<2hex>/<2hex>/<asset-UUID>.<ext>` and are NEVER date-organized; with it on, Immich moves them to `library/<user>/<yyyy>/<mm>/<dd>/<original name>`.
- **A date-organized `library/` tree whose newest folder is years old is usually ORPHAN data, not "where the older photos live"** — it is the output of a template run on a previous install/migration, and everything uploaded since sits in `upload/`. Never answer "those are your older photos" from the folder tree; check the DB (below). Extra roots inside the same UPLOAD_LOCATION (`photos_backup/`-style) are leftover copies of an older install root, same treatment.
- **Windows Explorer directory timestamp trap**: Windows Explorer shows the modification date of the top-level user UUID folders in `\\Ians\immich\upload\` (reflecting when the user was created, e.g. May). Linux filesystems do NOT update the parent directory's mtime when files are written deep into nested subdirectories (`.../12/b1/...`). A user seeing \"modified in May\" will wrongly assume backups/sync stopped.
- **Verify actual latest uploads**:
  - In Postgres (table names in v3.x are singular `asset` and `user`):
    `docker exec immich_postgres psql -U postgres -d immich -c "SELECT u.email, a.\"originalFileName\", a.\"fileCreatedAt\", a.\"originalPath\" FROM asset a JOIN \"user\" u ON a.\"ownerId\" = u.id ORDER BY a.\"fileCreatedAt\" DESC LIMIT 10;"`
  - On the host filesystem:
    `find /mnt/user/imch_photos/upload/<user-uuid>/ -type f -printf '%TY-%Tm-%Td %TH:%TM:%TS %p\n' | sort -rn | head -10`
- **Ground truth is the app's INDEX, never the folder tree**: count assets per `originalPath` prefix in Postgres — **0 rows for a prefix = that whole tree is unreferenced (orphan)**, however complete it looks. Prove duplication with `sha256sum` between a tree file and the DB-pointed copy, and offer any cleanup as `mv`-to-backup + explicit consent, never `rm`.
- **`thumbs/` vs `upload/` & Desktop cloud backup trap**: `thumbs/<user-uuid>/...` contains ONLY generated web previews (`*_thumbnail.webp`, `*_preview.jpeg`, ~2.9GB), never original photos. Pointing desktop backup tools (Google Photos / Google Drive) to `thumbs/` results in zero uploads or uploads thousands of low-res web previews. Full-resolution originals and camera RAWs (.NEF) sit in `upload/<user-uuid>/...`.
- **Google Drive for Desktop UNC limitation & Photos Deprecation**: Google Drive for Desktop (`GoogleDriveFS.exe`) only monitors local physical drive letters (C:, D:, etc. in `root_preference_sqlite.db`). Network UNC paths (`\\server\share\...`) selected in the GUI silently fail to register into `roots` — nothing uploads, with zero error. Furthermore, Google officially deprecated local folder backup to Google Photos in Drive for Desktop in mid-2026 (`Photos deprecation warnings`).
- **rclone Google Photos API 429 quota trap & Custom Client ID setup**: Configuring an rclone remote for `google photos` with default client ID passes OAuth, but uploads fail with `429 Quota exceeded for quota metric 'Size of uploads per day' of photoslibrary.googleapis.com for project 202264815644` (rclone's public client ID is exhausted globally). Syncing to Google Photos via rclone strictly requires a custom Google Cloud OAuth Client ID/Secret (Desktop app type) with Photos Library API enabled. Google Drive (`type = drive`), in contrast, has no daily upload size cap on default client ID and works out of the box.
- **Google OAuth Publishing Status for automations: NEVER revert to Testing mode**: In the Google Cloud Console (Google Auth Platform), "受众 (Audience)" configures publishing status. In **Testing mode (测试版)**, Google OAuth **refresh tokens expire in 7 days**, causing headless NAS automations to fail weekly. In **Production mode (正式版)**, refresh tokens remain valid **indefinitely** for personal unverified apps (up to 100 users), and manual "Test Users" entries are unnecessary. Always keep the app in Production mode for unattended daemons.
- **`gphotos:upload` is write-only**: Listing `gphotos:upload` fails with `directory not found`, and `gphotos:media/all` times out on large libraries. Automated watcher/sync scripts (e.g. `inotifywait` on `/mnt/user/imch_photos/upload/`) must maintain a local ledger (append-log or state file) of uploaded file paths/hashes to avoid attempting redundant multi-gigabyte re-uploads.
- ⚠️ **psql-over-ssh quoting**: SQL string literals can't be single-quoted inside `ssh host '...'`, and a bare `$$` inside the double-quoted `-c "..."` gets eaten by bash as the PID — write dollar-quoting as `\$\$...\$\$` (the ssh-level single quotes keep the backslash, bash then hands `$$` to Postgres). Using `"..."` instead fails with `column "%/library/%" does not exist`.
- Full recipe (per-prefix counts, newest-asset query, duplicate proof, external-library check, template-enable advice, orphan-cleanup protocol): `references/immich-storage-layout.md`.

Known scripts: `immich update`, `Docker_Proxy`, `Gemini_HA_Control`, `delete.ds_store`, `delete_dangling_images`, `viewDockerLogSize`.

## Adding an SMB share for any Unraid path

To expose a path (e.g. `/mnt/user/imch_photos`) as a Windows-accessible `\\Ians\<name>` share:

```bash
# Append to smb-extra.conf (persists on /boot flash)
ssh root@192.168.50.1 'cat >> /boot/config/smb-extra.conf << "EOF"
[sharename]
	path = /mnt/user/<path>
	comment = Description
	browseable = yes
	public = yes
	writeable = no
	case sensitive = auto
	preserve case = yes
	short preserve case = yes
	vfs objects = catia fruit streams_xattr
	fruit:encoding = native
	force user = nobody
EOF
'
# Hot-reload without restarting SMB (existing connections unaffected):
ssh root@192.168.50.1 "smbcontrol smbd reload-config"
# Verify from Windows:
ls "//Ians/sharename/"
```

- `smb-extra.conf` is the hook for user-defined shares; Unraid's auto-generated shares live in `smb-shares.conf` (don't edit that).
- `writeable = no` + `force user = nobody` = read-only guest access; change to `writeable = yes` for write access.
- Existing shares (NAS, flash) are in `smb-shares.conf`; `smb-names.conf` has `netbios name = Ians`.
- **Don't confuse `smb-extra.conf` with `smb-shares.conf`** — the latter is auto-generated by Unraid's share management and will be overwritten.
- Active shares as of 2026-10: `[NAS]` → `/mnt/user/NAS` (public r/w), `[immich]` → `/mnt/user/imch_photos` (public r/o), `[flash]` → `/boot` (public r/o).

## 拷到 NAS 很慢 —— 先数文件，别先怀疑网线

用户报「刚从电脑拷了目录到 NAS，速度好慢」，**第一动作是数文件量级，不是查链路**（实测：目标 58G 但含 151,261 个文件、其中 145,115 个 <1MB，而两端链路 2.5G 满速正常）。

排查顺序：

1. **链路排除**：Windows `Get-NetAdapter | Select Name,Status,LinkSpeed`；Unraid `ethtool eth0 | grep -E "Speed|Duplex"`。⚠️ **`br0`/`br-*` 报 10000Mb/s 是网桥虚拟值，真实物理口只看 `eth0`**。
2. **数文件 + 体积分布**（决定性）：
   ```bash
   find "<目标目录>" -type f | wc -l
   find "<目标目录>" -type f -printf '%s\n' | awk '{if($1<1048576)s++;else b++} END{print "<1MB:",s," >=1MB:",b}'
   ```
   **判定：文件数上万且绝大多数 <1MB → 瓶颈是 SMB 的 per-file 往返（创建/查属性/写/关闭 + RTT），不是带宽。**
3. **旁证**：`smbstatus -S`（`Signing` 列出现 `AES-128-GMAC` = 每个包都在算签名，碎文件更吃亏）；`iostat -xz 1 2` 看目标盘 `%util` 是否真被打满。

处置（按代价从低到高）：

- **先打包再传**（海量小文件首选）：Windows 端用 7-Zip「仅存储/不压缩」打成单个 zip 或 tar → 几十 G 几分钟传完 → NAS 上解压。
- **多线程拷贝**：`robocopy "D:\src" "\\192.168.50.1\NAS\dst" /E /MT:16` —— 资源管理器是单线程串行的，网卡吃不满是常态，别据此判「网络故障」。
- **判断值不值得继续优化**：拿一个大文件（>1GB）单独测；**只有大文件也慢才去查链路/磁盘**，碎文件慢是协议开销。

## Finding where a Docker container stores data

```bash
# One-liner to list all mounts (host → container):
docker inspect <container> --format '{{json .Mounts}}' | python3 -c "import sys,json; [print(f'{m[\"Source\"]} -> {m[\"Destination\"]}') for m in json.loads(sys.stdin.read())]"
# python3 is absent on Unraid — use jq or grep instead:
docker inspect <container> --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{println}}{{end}}'
```

Always check mounts FIRST before assuming where config/data lives — the path the user thinks a container uses may be wrong (split-brain section below).

## 装一个新应用(上游只给镜像/compose)→ Unraid 原生容器

顺序:摸底 → 建目录+改属主 → 后台拉镜像 → `docker run` + 写模板 + 挂自启 → 用应用自己的体检命令验收。
完整脚手架(模板 XML 骨架、验收阶梯、媒体库路径映射实例)见 `references/new-docker-app-install.md`。

- **先摸底四件事**:`netstat -tlnp | grep :<port>`、`ls -la /dev/dri/` + `getent group video render`(核显转码要知道 `renderD*` 的组号)、`docker ps -a`、`grep shareUseCache /boot/config/shares/*.cfg` + `df -h /mnt/cache`。**大数据目录只能放 `shareUseCache="no"` 的阵列共享**;放进 cache=yes 的共享会重演"cache 被写满 → QEMU 自动 pause"。
- **`/data` 一律 bind 到 `/mnt/user/appdata/<app>`,不要用 docker named volume** —— 卷在 `docker.img` 里,既不在 appdata 备份范围,盘满时又是最先炸的那个。建完 `chown -R 1000:1000`,本机镜像普遍以 UID 1000 运行(宿主上显示成 `ianlee168:1000` 属正常)。
- **大镜像拉取用后台 + 轮询,别在前台等**:`nohup docker pull <img:tag> > /tmp/<app>-pull.log 2>&1 &`。非 tty 的 pull 日志**每层下载完才打一行**,几分钟没有新行是正常的大层下载 —— 判活用 `du -sm /var/lib/docker/tmp`(持续增长=在动)+ `pgrep -f "docker pull"`(还在=没死)。等之前先算总量:registry manifest 的 `"size"` 求和(压缩后),再按实测速率估时间。
- **`docker run` 起容器的同时写模板**,容器才在 Docker 页里可管理:模板路径 `/boot/config/plugins/dockerMan/templates-user/my-<Name>.xml`(`<Container version="2">` + `<Config Type="Port|Path|Device|Variable">`)。只 `docker run` 不写模板 = Docker 页里是 orphan。
- **自启文件 `/var/lib/docker/unraid-autostart` 是文本文件(一行一个容器名),不是目录** —— `grep -q "^Name$" /var/lib/docker/unraid-autostart || echo Name >> /var/lib/docker/unraid-autostart`。
- **验收必须跑应用自己的体检命令**(`doctor` / `status` / 自家的 scan),不能只看 `docker ps` 的 healthy —— 健康检查只证明端口活着,不证明挂载与路径映射是对的。
- **Windows 侧验共享用 NetBIOS 名 `//Ians/<share>`**(凭据已存);`//192.168.50.1/<share>` 报 Permission denied 是客户端拒绝 guest 认证,**不代表服务端配错** —— 两个都失败才去查 smb 配置。

## Debugging workflow (in order)

1. **Read the ACTUAL script on disk**, not what the user pasted — they can differ. Check for CRLF/hidden chars: `cat -A '<script>'` (LF-only fine; CRLF breaks bash).
2. **Test each component step-by-step over SSH** (curl the API, grep/sed on copies, `docker compose config`). Isolate the failing command.
3. **Sandbox-test the real script — but STUB the binary first.** Copy script + `.env` + compose to `/tmp/<name>-sb/` and rewrite its `cd` line (`sed -i 's|/mnt/user/appdata/<app>|/tmp/<name>-sb|'`). ⚠️ **Rewriting `cd` does NOT isolate the run**: a compose project's name comes from the compose file's `name:` field (or the dir name), so `docker compose up -d` from the sandbox still recreates the REAL containers. Put a fake binary first on PATH and run both branches:
   ```bash
   mkdir -p /tmp/<name>-sb/bin && printf '#!/bin/sh\necho "[STUB docker] $*"\nexit 0\n' > /tmp/<name>-sb/bin/docker && chmod +x /tmp/<name>-sb/bin/docker
   PATH=/tmp/<name>-sb/bin:$PATH bash script.sh    # scenario A: .env says OLD version; B: .env says latest
   ```
   The stub also proves the script's control flow (`pull` then `up -d`, which branch, exit status) before it ever touches production.
   **Prove the failure branches too** — a stub that only ever succeeds cannot show whether the retry loop actually retries or whether a give-up path really skips the destructive step. Make the stub fail N times from a counter file and run it twice:
   ```sh
   # inside the stub, for any command that can fail:
   N=$(cat /tmp/<name>-sb/bin/count 2>/dev/null || echo 0); N=$((N+1)); echo "$N" > /tmp/<name>-sb/bin/count
   [ "$N" -le "${STUB_FAIL_TIMES:-0}" ] && { echo "toomanyrequests ..." >&2; exit 1; }
   ```
   ```bash
   STUB_FAIL_TIMES=1  PATH=/tmp/<name>-sb/bin:$PATH bash script.sh   # must warn, retry, then complete (exit 0)
   STUB_FAIL_TIMES=99 PATH=/tmp/<name>-sb/bin:$PATH bash script.sh   # must give up non-zero and NEVER reach `up -d`
   ```
4. **Forensics — reconstruct what already ran**: `ls -la --time-style=full-iso` + `md5sum` on `.env`, compose, `*.bak` files. Backup created but `.env` mtime unchanged = the chain died between those steps.
5. **Validate compose from the project dir**: `docker compose -f <file> config` resolves `.env` relative to the compose file's dir, NOT the cwd. Testing with the file in /tmp yields false "variable is not set" errors.

## Pitfalls that silently break update scripts

- **GitHub API `/releases/latest` tag parsing is these scripts' #1 failure mode — it has now broken TWICE, with two DIFFERENT response shapes.** (a) *compact single-line* JSON: `grep '"tag_name"' | cut -d'"' -f4` matches the whole line, so `cut -f4` grabs the wrong field (the API `url`) — LATEST becomes `https://api.github.com/...`, then `sed -i "s/.../$LATEST/"` dies with `unknown option to 's'` and the `&&` chain aborts mid-flight. (b) **pretty-printed JSON — what the API returns now** (verified live 2026-10-02: 415 lines, `  "tag_name": "v3.2.4",` **with a space after the colon**): the (a)-fix pattern `grep -o '"tag_name":"[^"]*"'` (no space) matches NOTHING → LATEST empty → the `[ -z "$LATEST" ]` guard aborts *before* anything happens, and the user just sees "Could not determine latest version from GitHub API". **Shape-independent fix** (verified against the live API *and* synthetic single-line JSON): `sed -nE 's/.*"tag_name"[[:space:]]*:[[:space:]]*"([^"]+)".*/\1/p' | head -1`, plus a second, API-free source — `curl -sIL https://github.com/<owner>/<repo>/releases/latest | grep -i '^location:' | tail -1 | sed -E 's#.*/tag/##'` (the redirect target IS the tag; no rate limit, no JSON) — plus dumping the raw response to `/tmp/<app>-gh-response.json` before aborting so the next diagnosis isn't blind. **Never trust a previous "we already fixed that grep" note without re-running it against the live response.**
- **Long `&&` chains abort silently.** No output, no error — the user just sees "didn't work". Diagnose with `set -x` or echo-after-each-step.
## Immich → Google Photos 自动同步守护 (2026-10-16 部署)

- **原理**：用 `/boot/custom/scripts/immich-gphotos-sync.sh` 守护进程，后台用 `inotifywait -m -r -e close_write,moved_to` 实时监听 `/mnt/user/imch_photos/upload`。
- **范围策略 (2026+ only)**：只同步 2026 年及以后的照片（2025 及以前的历史旧图已在 Google Photos 存过，直接打入账本忽略防重复）。
- **双优先级队列**：新增照片进 `QUEUE_RT` 实时高优上传（秒级响应）；2026 存量进 `QUEUE_BF` 后台闲时慢推（最新优先，不阻塞新照片）。
- **去重账本**：`/boot/custom/scripts/immich-gphotos-uploaded.list` 记录已上传/已忽略文件绝对路径，杜绝重复上传。
- **开机自启 + 看护**：`/boot/config/go` 启动 + root crontab 每 5 分钟保活检测（PID 单例）。
- **Google Photos API 坑**：公共 client_id 会报 429 `Size of uploads per day`；必须用自建项目的专属桌面 Client ID/Secret。上传目标用 `gphotos:upload`。
- **Google Auth Platform (2026 UI) 规则**：
  - 左侧边栏「目标对象 (Audience)」看状态与测试用户；「客户端 (Clients)」创建凭证。
  - 创建客户端时**不要勾选**「Use this client for an AI-powered agent」（那是 Workspace MCP 专属限制）。
  - 发布状态**必须保持「正式版 (Production)」**：测试版 7 天强制过期 Token，正式版 Token 永久有效且无需手动添加测试用户。
- **⚠️ 存量回填队列必须按时间倒序（newest first）**：
  若直接 `find "$WATCH_DIR" -type f`，Linux 按目录字母序遍历，会先扫到老用户目录（如 2008 年的 6000 张旧图），导致用户今天刚传的新照片排在队尾（第 12,000 位）。又因 Google 相册按 EXIF 拍摄日期归档，旧图全落在十几年前的瀑布流底下，用户刷新主页看不到任何新图，误判为“没上传”。
  **修复规则**：从 Immich DB（`fileCreatedAt >= 2026` 倒序）抽取 2026 清单压入回填队列；老旧照片全数入账本忽略。
- 日志位置：`/var/log/immich-gphotos-sync.log`。
- **`docker compose pull` can die on a transient registry 429 and leave a half-applied upgrade.** 2026-10-08 (Immich v3.2.4→v3.3.0): `error pulling image configuration: download failed after attempts=1: toomanyrequests: retry-after: 207.µs, allowed: 44000/minute` on the digest-pinned `docker.io/valkey/valkey:9@sha256:…` (the GHCR immich images were fine). Only BLOB downloads 429 — the manifest fetch returns 200, so don't chase the network. Root cause: registry traffic exits through the passwall proxy, so Docker Hub meters a SHARED node IP (`curl -D- .../manifests/<digest>` prints `docker-ratelimit-source: <proxy-ip>`), not the house WAN. It is bursty — the same `docker pull` succeeded on the first manual retry. **Fixed in the script: `docker compose pull` now retries 5×20s before aborting** (v3.1). ⚠️ Digest-pinned docker.io images show `RepoTags=[]` in `docker inspect`, so `docker images | grep <name>` prints NOTHING even though they exist — look them up via `ID=$(docker inspect -f '{{.Image}}' <container>)`, then `docker inspect -f '{{json .RepoDigests}}' $ID`, and **compare with the compose pin** to know whether a real download is even needed. Full case + recovery recipe: `references/immich-update-script.md` (Bug 3).
- **A killed/aborted run leaves a HALF-APPLIED upgrade**: the file edits (.env version + compose) happen *before* the pull, so a run interrupted by closing the plugin window ("closing this window will abort the execution of this script") leaves `.env`/compose claiming the NEW version while the containers still run the OLD one and no new image exists locally. Re-running is safe and self-healing: versions now match → the "Already on" branch does `pull` + `up -d` and finishes the migration. Diagnose with three cross-checks — file mtime of `.env`/`docker-compose.yml`, `docker images | grep <app>`, `docker ps` — and never report "update done" from the file version alone.

## Deploying a fix safely

1. Back up: `cp '<script>' '<script>.bak-YYYYMMDD'`
2. scp the fixed script up → copy over → `chmod +x`
3. Verify on disk: `head -15 '<script>'`
4. Have the user run it once in the plugin UI; console output "Already on vX.Y.Z" = success path reached.
5. **After a failed mid-run, finish the job yourself over SSH — don't wait for the user to press Run again.** A failed `pull` leaves the app half-upgraded (files new, containers old), and the user's standing instruction is to fix it, not to ask. For a multi-GB pull never use a foreground SSH call (it can time out mid-download):
   ```bash
   nohup bash -c 'cd /mnt/user/appdata/<app> && docker compose pull && docker compose up -d' > /tmp/<app>-upgrade.log 2>&1 &
   # poll every ~1-2 min: grep -aiE "error|toomanyrequests|Pulled$" /tmp/<app>-upgrade.log ; pgrep -af "compose (pull|up)"
   ```
   Then verify by EVIDENCE, not by the files: `docker compose ps` shows the new tag healthy **and** the app's own version endpoint answers (e.g. Immich `curl -s http://127.0.0.1:2283/api/server/version`).

## Cache layout & backups (inventory as of 2026-08-05)

`/mnt/cache` (nvme, 954G total / ~365G free): `appdata` (docker configs, ~389M — **仅缓存视图**,见下), `domains` (VM vdisks, ~357G), `system` (docker.img ~130G + libvirt.img 1G), `frigate` (surveillance ~906M).

🔴 **`/mnt/cache/...` 只是缓存视图,不是完整数据(2026-09-01 教训:差点误删 481 个有效备份文件)**:mover 持续在缓存↔阵列间搬移文件,`/mnt/cache/appdata` 内容随时在变(实测 04:06 只有 25 文件/66M,半小时后 775 文件/103M)。容器实际读的是合并视图 `/mnt/user/appdata`(147G/40+ 容器)。**判断"陈旧/可删"必须对照 `/mnt/user/...` 而非 `/mnt/cache/...`**;rclone size/lsl 数字异常(如同步日志 Listed 111 却只报 25 对象)时,先 `ssh root@192.168.50.1 "du -sh /mnt/cache/<d> /mnt/user/<d>; find /mnt/user/<d> -type f | wc -l"` 取双视图真相再下结论。完整链条: `references/appdata-backup-source-cache-vs-user.md`。

- **VM snapshot convention**: `<VM>.snapshot-YYYYMMDD-HHMMSS/` dirs under `domains/` hold full sparse `vdisk1.img` copies (e.g. `Hermes.snapshot-20260508-151352`, `immort.snapshot-20260508-150924`). `du -sh` = real usage; `ls -la` = provisioned (sparse) size.
- **docker.img (130G) is NOT the docker backup** — the valuable data is `appdata/` (389M). Back up appdata, not docker.img.
- Never `du` the whole `/mnt/cache` in one shot — it's 587G used; scope per-directory.

## Hardware inventory & slot verification (no case-opening needed)

Run from `ssh root@192.168.50.1`:

```bash
dmidecode -t baseboard | grep -E 'Manufacturer|Product Name'   # motherboard
dmidecode -t slot | grep -E 'Designation|Type|Current Usage|Bus Address'  # PHYSICAL slots incl. EMPTY ones
lspci -tv                                                       # OS-enumerated PCIe tree
lspci -vv -s <bdf> | grep -E 'LnkCap|LnkSta'                    # real link speed/width of a device
lsblk -o NAME,SIZE,MODEL,MOUNTPOINT                             # full disk inventory
cat /proc/mdstat; mdcmd status | grep -E 'mdNumDisks'           # array members / parity check
df -T /mnt/cache; btrfs filesystem show /mnt/cache              # cache FS type + pool layout
```

Pitfalls (all hit live on 50.1):
- **`dmidecode -t slot` → `Current Usage: Available` is NOT trustworthy** — every slot, even the one holding the live NVMe, reads "Available". Its `Data Bus Width` field is also unreliable (reported x2 on a slot running x4). Always cross-check with `lspci -tv` and `/sys/block` symlinks.
- **M.2 socket types**: `Socket 3` = standard NVMe/SATA SSD slot (Key M). `Socket 1-SD` = Key A/E — WiFi/CNVi card slot, x1; physical keying mismatch means a 2280 NVMe SSD will NOT fit (a 2230 one will, via the bundled carrier board). ⚠️ **这条表在本机(WTR PRO 5825U)上漏报了一个 M.2 Socket 3** —— 硬件实有 2 个 2280 M-key x4 槽，DMI 只列了 1 个。判"有几个 SSD 槽"要以官方规格/拆机记录为准，DMI 表只能当参考。
- Count NVMe endpoints with `lspci | grep -i non-volatile` — a populated second slot would enumerate a controller; no extra = no second drive.
- **Parity is not guaranteed**: `mdNumDisks=3` with no parity device → array disks are bare (a dead disk loses everything). Check before assuming any redundancy.
- `_snap_recover/` (197G on 50.1) = btrfs snapshot-recovery residue from 2026-05-09; stale duplicate data, safe to delete with user consent. ⚠️ 它是 **btrfs 只读子卷**(`btrfs subvolume list /mnt/cache` 可见 ID 263),直接 `rm -rf` 满屏 `Read-only file system` 失败;先 `btrfs property set -ts /mnt/cache/_snap_recover ro false` 再删(2026-08-27 实测,用户批准后清掉 197G)。

## 许可证设备计数：cache/池盘**算**名额（2026-11-25 实测，反直觉）

本机 `regTy="Basic"`（老 Basic key，上限 **6 个存储设备**）。`/var/local/emhttp/var.ini` 的 **`deviceCount`** 就是 Unraid 自己的计数，实测 `deviceCount="5"`，构成为：

| 设备 | 用途 | 算不算 |
|---|---|---|
| sdc / sdd / sde | 阵列 data 盘 ×3 | ✅ |
| **nvme0n1 (GLOWAY 1TB)** | **cache 池单盘** | ✅ **算！** |
| sdb (USB 8T, Movie01/TV03 NTFS) | Unassigned Device，**阵列启动时已连接** | ✅ 算 |
| sda (Cruzer Blade) | USB 引导 flash | ❌ 不算 |

⚠️ **别再信"cache/pool 不计入许可"的旧说法** —— 第三方博客仍这么写，但 Unraid 官方论坛（itimpi 的回答）与实测 `deviceCount` 都证明：**所有 assigned 设备（阵列盘 + 池盘）+ 阵列启动时已连接的 UD 盘全部计数**；只有在阵列启动**之后**才接上的 UD 盘不计。超限时阵列直接起不来。

**实务推论（每次给用户提"再加一块盘"前必须算这笔账）：**
- 当前 5/6，**只剩 1 个名额**。加第二块 NVMe 做 cache raid1 → 正好 6/6 封顶，此后想加 parity 得先拔盘或升级 license。
- **释放名额的免费办法**：把阵列启动时不需要的 UD 盘拔掉再启动阵列（本机 = sdb 那块 USB 8T，上有 Movie01 3.3T + TV03 1.9T，qbittorrent 挂它在做种；阵列尚有 11.6T 空闲可容纳）。
- 查当前占用：`grep deviceCount /var/local/emhttp/var.ini`。

## Cache disk replacement (user wants SSD-failure protection)

**WTR PRO 5825U 的真实 SSD 槽位（2026-11-25 外部资料核实，推翻早前 dmidecode 误判）：**

| 槽 | 规格 | 说明 |
|---|---|---|
| M.2 M-key ×2 | 2280, PCIe 3.0 **x4** | 正经 NVMe 槽，**其中只有一个被 GLOWAY 1TB 占用，另一个空着** |
| M.2 A+E-key ×1 | 2230, PCIe **x1** | WiFi/蓝牙槽；出厂附送转接支架可装 2230 SSD，实测读 ~887 / 写 ~754 MB/s |
| SATA ×4 | SATA III | 用了 3 个（sdc/sdd/sde），**剩 1 个空闲** |
| PCIe x8 (J3604) | 全长槽 | 空 |

⚠️ **`dmidecode -t slot` 在这块板子上漏报**：只列 J3704 一个 Socket 3 + 两个 Socket 1-SD(x1)，据此下"只有一个 NVMe 槽"的结论是错的。AOOSTAR 官方规格与两份独立拆机记录（jasmin.sakura.ne.jp/blog/0279、c-amie.co.uk「Adding a third NVMe SSD to the WTR Pro 5825U」）都确认是 **2× M.2 2280 M-key x4 + 1× A+E**。判槽位数以官方规格/拆机为准，别只信 DMI 表。

所以用户想给 cache 加冗余时，**首选直接插第二个 2280 x4 槽**，不需要 PCIe 转接卡也不需要动 SATA 口。When the user wants to "buy a new SSD" for protection:
1. **Swap workflow** (simplest, what the user usually means): mover cache→array (Unraid UI `mover`), shut down, swap disk, format new cache, mover back; old disk becomes offline cold spare. ~1-2h.
2. **raid1 (推荐)**: 直接插第二个 M.2 2280 x4 槽 → add disk to cache pool as btrfs raid1 / zfs mirror。容量按小盘算（1TB+1TB = 可用 ~954G，不扩容）；买盘要同容量。转换用 `btrfs balance`，可在线做，不停 VM。
3. **A+E 槽当第三块**（x1 速度，仅适合当启动盘/校验副本，不适合组 raid1 的第二盘）。
4. Run `smartctl -a /dev/nvme0n1` on the old disk BEFORE trusting it as a cold spare.
5. Cloud fallback: R2 via WSL `gbrain_r2:` (below).

## VM shows "running" but is unreachable on the LAN — hung-guest diagnosis (2026-08-07)

Symptom: SSH to a VM IP times out; `ping` from the Windows host returns **"Reply from <own-IP>: Destination host unreachable"** = the local machine itself answers for an unresolved L2 target = NO ARP response = the guest's network stack is dead (a live firewall still answers ARP; a dead stack answers nothing). Work the ladder on the Unraid host (`ssh root@192.168.50.1`):

1. **Identify the VM**: `virsh list --all` (note: VM names can contain spaces — quote names in loops), then `virsh domiflist <vm>` → MAC.
2. **Find its current IP**: NO guest agent installed → `virsh domifaddr` returns EMPTY — don't trust it. Cross-ref the MAC against the host table: `arp -a | grep -i 52:54:00` or `ip neigh show`. A bridge entry proves the IP the VM is attached to — NOT that the guest is alive.
3. **Guest alive at L2?** `ip neigh show | grep <ip>` — state **FAILED** = kernel probed, no answer = dead/hung. `arp -n`'s stale `C` entry is misleading; trust `ip neigh` state.
4. **Dead vs alive-but-no-service**: `timeout 3 bash -c "</dev/tcp/<ip>/22"` → **timeout = dead**; **"Connection refused" = alive, just no SSH** (run the same probe on a known-live VM as baseline).
5. **Hung vs frozen vCPU**: `virsh domstats <vm> --cpu-total` twice, ~3s apart. CPU time ADVANCING while the network is dead = kernel hung (soft lockup / D-state storm, classic disk-full symptom) — not a frozen vCPU.
6. **Fix**: graceful `virsh reboot <vm>` (ACPI) usually FAILS on a hung guest — don't wait long. Go to `virsh destroy <vm> && virsh start <vm>` (power-cycle; per the user's delete-consent rule, get OK first — user pre-approved this fallback in-session). Verify after boot: ping → `ssh ianlee168@<ip>` → `systemctl --user is-active hermes-gateway`.
7. **Post-mortem**: reboot wipes kernel logs; without persistent journal/sudo the hang cause may stay unknown. Highest-yield single probe is `df -h` inside the guest (disk full #1 cause) — this case was 50%, ruled out.

Full command transcript + output interpretation: `references/vm-hung-diagnosis.md`.

## VM 被 QEMU 自动暂停 — 磁盘写满 IO error(2026-08-27,50.206 HA)

症状:VM 完全打不开,ping 不通;`virsh list --all` 显示 **paused**(不是 running)。用户会以为"谁暂停了"——没人暂停,是 **QEMU 保护机制**:磁盘写失败(`No space left on device`)时自动暂停 VM 防数据损坏。

排查链:
1. `virsh list --all` → paused;`virsh dominfo <vm> | grep State`
2. **铁证在 QEMU 日志**:`grep -i "IO error" "/var/log/libvirt/qemu/<VM>.log"` → `IO error device='sata0-0-2' ... reason='No space left on device'`。**日志时间是 UTC**(18:04 UTC = 本地 02:04,别误读)
3. `virsh dumpxml <vm> | grep "source file"` 找到报错磁盘 → 本例 `/mnt/cache/domains/HAOS/haos_ova-18.2.qcow2`(cache 上的 qcow2 动态增长,写不动)
4. **找写爆 cache 的元凶**:`df -h /mnt/cache` → `find /mnt/cache -xdev -mtime -2 -type f -size +200M` → 大文件+时间戳对上(qBittorrent 下载的 4K 电影,8/26 21:11)
5. **share 缓存策略**:`cat /boot/config/shares/<name>.cfg` → `shareUseCache="yes"` = 新文件优先落 cache。qBittorrent `/downloads` = `/mnt/user/NAS`(cache-backed)→ 109G 电影全落 cache → 写爆。**同源连带**:frigate 数据库 `disk I/O error` 也是它(别误判成数据库损坏)

恢复:
1. 释放空间:VM 内 `journalctl --vacuum-size=20M`,或宿主侧跑 mover
2. `virsh resume <vm>` → resume 后 guest 可能卡住(网络通但服务没起)→ **`virsh reboot <vm>` 完整重启比 resume 干净**(2026-08-27 实测:resume 后 HA core 起不来,reboot 后正常)
3. 验证:`curl -s -o /dev/null -w "%{http_code}" http://<vm-ip>:<port>/`

HA OS(Home Assistant OS)内部要点:
- **根分区 df 显示 100% 是正常现象**(`/` = erofs 只读镜像 253.8M,Available 0 是只读特性,不是满;别被骗去"清根分区")。可写层在 `/dev/sda7`(/mnt/overlay,几乎空);journal 在 `/dev/sda8`(`/var/log/journal` 单独挂载 = 数据盘)
- **HA 端口是 8123,不是 812**(用户常记错少写 3)
- `virsh console <vm>` 交互登录:ssh -t + pty 后台驱动,HA OS 控制台 **root 无密码**直接登录;上一个会话还挂着时报 `error: Active console session exists for this domain` → 用 **`virsh console --force <vm>`** 强制接管;`ha core info` / `docker ps` 看核心状态;控制台输出挤在一起(无换行),命令用分号分隔、分小步发,输出可能被截断
- HA 系统盘 qcow2 在 cache → cache 满时 HA 先遭殃(HAOS + Hermes 两个 VM 同时被暂停是连锁)

**HAOS VM 磁盘构成**(2026-08-27,用户问"50.206 磁盘为啥用这么多"):
- 三个磁盘文件叠加:`vdisk2.img`(100G raw,**HAOS 外部数据盘**,ext4 LABEL=`hassos-data-dis` PARTLABEL=`hassos-data-external`,实际占 60G,当前未挂载)+ `vdisk2.S<ts>qcow2`(5/11 虚拟机快照,53G 冗余)+ `haos_ova-*.qcow2`(系统盘 27G,真实数据 17.4G)
- 用户看到的"243G"= 虚拟磁盘分配总和(100+53+27+其他),**真实数据只有 ~17G**;`ls -lah` 是逻辑(稀疏)大小,`du -sh` 才是真实占用
- 判断盘上有没有数据:**`blkid /dev/sdb1`** 有 LABEL/TYPE = 有文件系统(别信未挂载状态或 `file -s` 空输出);`qemu-img info <img>` 看虚拟 vs 实际
- **HAOS 的 `/mnt` 是只读(erofs)**,检查外部盘先 `mkdir -p /mnt/data/mnt-test && mount -o ro /dev/sdb1 /mnt/data/mnt-test`(挂到 /mnt/data 下),看完 `umount` 再删目录
- 释放候选:旧快照 `vdisk2.S*.qcow2` 可删(确认无需回滚后,需用户批准);外部数据盘先看内容再决定留不留

mover 行为(2026-08-27 实测):
- 手动触发:`/usr/local/sbin/mover start`(幂等,可重复跑)
- **被占用文件 skip**(4 个 4K 电影 skip:被 emby/qbittorrent 打开);深夜自动 mover 再试
- **domains/ 下 VM 磁盘默认 skip 不移**;appdata 运行中容器的 `.db-wal/.db-shm` 也 skip

预防(用户已确认方向):qBittorrent 已有 `/download02` 挂载(直写阵列盘 Movie01/TV03),**下载大文件选 download02,别落 NAS share(cache-backed)**;`_snap_recover/`(197G,5/9 旧残留)清掉可释放 cache 1/5。

## VM 磁盘移除(detach-disk)实战流程(2026-08-27,HA 旧数据盘 113G)

场景:确认某块 VM 磁盘没用后移除(释放 cache/分配空间)。红线合规:**先 mv 到备份区,确认稳定后再清,不直接 rm**。

```bash
# 1. 优雅关机(等 shut off;VM 名含空格要引号)
virsh shutdown "Home Assistant"
# 2. 确认设备名:virsh dumpxml <vm> | grep -B3 -A8 "vdisk2" → target dev='hdd'
# 3. 从配置移除磁盘(--config = 持久配置;VM 已关机时 detach 默认改配置)
virsh detach-disk "Home Assistant" hdd --config
# 4. ⚠️ 必须验证 detach 真生效:配置里引用计数应为 0
virsh dumpxml "Home Assistant" | grep -c "vdisk2"   # 期望 0
# 5. 文件 mv 到阵列盘备份区(跨盘复制,113G 要 20-40 分钟)
mkdir -p /mnt/disk1/trash-<vm>-<date> && mv "/mnt/user/domains/Home Assistant/vdisk2.img" "/mnt/user/domains/Home Assistant/vdisk2.S*.qcow2" /mnt/disk1/trash-<vm>-<date>/
# 6. 启动 VM
virsh start "Home Assistant"
```

**坑(全部实测)**:
- **`virsh start 7`(数字 ID)失败 `failed to get domain '7'`** — detach-disk 修改配置后域 ID 失效,一律用**域名** `virsh start "Home Assistant"`;`virsh list --all` 里 `Id` 列是 `-`(未运行)时 ID 不可用
- **detach 后必须 dumpxml 验证**:第一次 detach 因命令超时中断,`virsh start` 报 `Cannot access storage file ... No such file` 才暴露配置里还挂着文件;grep -c 归零才算成功
- **大文件 mv 跨盘会拖爆 SSH 超时,但 mv 进程不被杀**(孤儿继续跑):`pgrep -x mv` 确认还活着,用 `while pgrep -x mv; do sleep 20; done` 等待,别重复发起 mv
- 快照链一体:qcow2 顶层(`vdisk2.S<ts>qcow2`)+ raw 底层(`vdisk2.img`)是一块盘的 active layer + backing,删一块必须整盘处理,不能只删一个文件
- detach 后 `virsh start` 若报缺文件,先补 detach 再 start,别手动 edit XML(易错)

## VM↔IP 映射 & 用户报错 IP 先核对(2026-08-27 实测)

```text
MAC 前缀(52:54:00:)  ↔ VM                ↔ IP
cc:8b:ec              Home Assistant      → 192.168.50.206(曾用 50.146,旧 IP)
25:00:a5              Hermes             → 192.168.50.161 ⚠️ 不是 206!
f4:25:61              iStoreOS           → 192.168.50.5
```
查法:`virsh dumpxml "<vm>" | grep -oE "52:54:00:[0-9a-f:]{6}"` ↔ `ip neigh show | grep -i <mac>`(VM 用桥接 br0 时 `virsh domifaddr` 为空,别信)。

- **用户报"某 IP 磁盘/服务有问题"先核对 VM↔IP 再动手**(2026-08-27:用户把 50.161 的磁盘问题报成 50.206;206/161 差一位极易记混,用户自己也承认误导)。**判断线索:HAOS 无 LVM、无 /home** —— 看到"LVM 卷 + / 与 /home 同卷"是标准 Linux 发行版(Ubuntu 等)布局,绝不是 HAOS(其根是 erofs 只读,数据盘在 /mnt/data);`lsblk`/`df` 输出一眼可辨。
- **让用户跑诊断命令前先确认连对机器**:输出含 `community.applications`、`/var/local` 567M、`/boot` = Unraid(50.1)根分区,不是目标 VM;让用户先 `hostname` 验证再跑 du。本机(50.110)→ 50.161 **可直连**:用户名 `ianlee168`(50.110 的 agent 公钥已在对面 `authorized_keys` 里,注释 `hermes-agent@50.110`),无需用户代跑。⚠️ **用错用户名(写 `ianlee`)会得到 `Permission denied (publickey,password)` —— 与“公钥没授权”的报错一模一样**。看到这条报错**不要**下“没授权/要用户代跑”的结论:先确认用户名、再读对面 `authorized_keys` 核注释(本机 skill 里早就写着正确用户名,先查再试,别瞎猜)。
- **Hermes VM 磁盘**:`vdisk1.img`(150G 底层)+ 活动快照层 `vdisk1.S<ts>qcow2`(实测 182G,VM 运行中所有写入都进它)—— **快照层只增不减**,长期撑爆 cache;VM 磁盘快照层建议定期合并/清理(用户确认后)。

## Hermes VM(50.161)磁盘瘦身 & qcow2 快照链合并(2026-08-27 实测)

**访问凭据先查 gbrain**(`environment/hermes-vm`):用户名 **`ianlee168`(不是 ianlee!)**、50.110 公钥认证已配好 → `ssh ianlee168@192.168.50.161` 直接进。hostname=hermes,Ubuntu LVM `/dev/mapper/ubuntu--vg-ubuntu--lv 243G`。**先查 gbrain 再试 SSH,别瞎猜用户名浪费时间**。

远程查活(非交互 ssh)三个坑:
- **非交互 ssh 的 PATH 极简**:用户级安装的工具必须写全路径(`~/.bun/bin/bun run src/cli.ts`,不是 `bun`),否则 `command not found`,而用户交互登录里明明是好的。
- **别用 `find -maxdepth` 判“文件不在”**:`~/.hermes/profiles/<profile>/secrets/<file>` 是 5 层,`-maxdepth 4` 会漏。先 `for p in ~/.hermes/profiles/*/; do ...; done` 按 profile 逐个数。
- **服务/插件的 secret 不一定在默认 profile**:`ps -eo args=` 看目标进程,再找它那个 profile 下的 `secrets/`(实测 webui-hermes profile 里有 key、默认 profile 没有属正常)。

VM 内部磁盘满排查(用户目录大头):
```bash
sudo du -x -h --max-depth=2 / 2>/dev/null | sort -rh | head -15   # 典型:168G / 里 148G 在 /home/<user>
sudo du -x -h --max-depth=2 /home/<user> 2>/dev/null | sort -rh | head -15
```
Hermes 备份机制:每天自动生成 `~/hermes_backups/`(backup_*.zip + hindsight_backup_*.zip,2.4G/个);Hermes 清理旧备份时丢进 `~/.hermes/_trash_hermes_backups_<yyyymm>/`(**垃圾桶实测 60G 不自动清**)。保留策略:留最近 2-3 个,其余删:
```bash
rm -rf ~/.hermes/_trash_hermes_backups_202608
cd ~/hermes_backups && ls -t | tail -n +4 | xargs rm -f
```
旧 venv:删前 `ps aux | grep -i open-webui` 确认在用的那个(bak-* / 旧 env 可删)。删除红线:用户批准 + 给清单(这些都是可再生副本,丢失风险极低)。

**qcow2 快照链 & 镜像收缩(核心:VM 内部删文件 ≠ 镜像文件变小!)**:
- Hermes 磁盘 = 三层链:`vdisk1.img`(150G raw 底层)+ `vdisk1.S<ts1>qcow2`(小中转 98M)+ `vdisk1.S<ts2>qcow2`(活动层,VM 运行所有写入都进它,**只增不减**,实测 182G)
- `qemu-img info --backing-chain <活动层>` 看全链;区分虚拟大小(250G,扩容过)/ 链实际占用(225G)/ 内部真实数据(65G)
- **合并+收缩 = convert 整链成单文件**(新镜像 ≈ LVM 层已分配大小,**≠ 文件系统真实数据**,见下):
  ```bash
  virsh shutdown "Hermes"   # 优雅关机可能卡住(服务 hang,网络停了还不退出)→ ssh 进去 sudo -n shutdown;还不行 virsh destroy(ext4 journal 保护,风险低,2026-08-27 实测)
  cd /mnt/cache/domains/Hermes
  qemu-img convert -p -f qcow2 -O qcow2 vdisk1.S20260511173333qcow2 vdisk1-merged.qcow2   # 15-30 分钟,后台跑 + notify
  virsh detach-disk "Hermes" hdc --config && virsh attach-disk "Hermes" /mnt/cache/domains/Hermes/vdisk1-merged.qcow2 hdc --config --driver qemu --subdriver qcow2 --targetbus virtio
  # attach 后检查 boot order 是否保留:virsh dumpxml "Hermes" | grep -A8 "vdisk1-merged"
  virsh start "Hermes"   # 用域名!数字 ID 在 detach 后失效
  ```
- 旧链文件(225G)验证 VM 正常后:mv 到阵列盘备份区(红线先备份)→ 用户确认后清
- 坑:**qemu-img 打不开镜像 = VM 还在跑**(qemu 进程锁镜像),先关机;convert 目标文件也放 cache,cache 需有 ≥ 目标大小剩余空间;convert 是流式写入,峰值 = 目标大小
- **convert 结果 ≠ 内部真实数据(2026-08-27 实测:内部 65G 数据,convert 出 178G)**。原因:guest 是 **linear LVM**(非 thin),文件系统删除只释放文件系统层,LVM 卷不把块还给镜像 → discard 不传播 → qcow2 认为全部分配。**guest 里 `fstrim -av` 对 linear LVM 无效**(trim 停在 LVM 层,镜像文件不缩小)。想缩到真实数据大小需改 thin LVM 或文件系统层零化,为省空间不值当冒险——接受 convert 结果即可(本例 225G→178G 已省 47G);验证 `du -sh <img>`(真实占用),`ls -lah` 是逻辑大小。
- **🔴 detach+attach 丢 boot order 的连环坑(2026-08-27 最深的一坑)**:`virsh attach-disk` 不带 boot order → VM 启动时**优先从 cdrom(ubuntu ISO)启动 live 环境**,根本不是磁盘系统!症状签名(三者齐备 = boot 错盘):① **host key 每次重启都变**(live 环境每次全新);② **guest 里 sshd 的 auth.log 不再更新**(时间停在强制断电前);③ **key 认证全失败、提示要密码**(live 环境没有你的 authorized_keys)。修复:`virsh dumpxml <vm> > /tmp/vm.xml` → sed 在磁盘的 `<target dev='hdc' bus='virtio'/>` 行后插 `<boot order='1'/>`(⚠️ bash 双引号里 `\x27` 不转义会匹配失败,直接写 `'hdc'` 字面量)→ `virsh define /tmp/vm.xml` → `virsh start <vm>`(用域名,detach 后数字 ID 失效)。cdrom 保留 `boot order='2'` 无妨。改完验证:`virsh dumpxml <vm> | grep -c "boot order"` 应为 2,且磁盘段含 `order='1'`。正确 boot 到磁盘系统后 host key 恢复稳定、key 登录恢复。
- **qemu-nbd 离线改 guest 文件(免密码救援,2026-08-27 实测)**:VM 关机后 `qemu-nbd -c /dev/nbd0 <img>` → `vgchange -ay <vg>` → `mount /dev/<vg>/<lv> /mnt/<fix>` → 改文件(如追加公钥到 `.ssh/authorized_keys`,权限 600、home 750、owner uid 匹配)→ `umount` + `vgchange -an` + `qemu-nbd -d` → `virsh start`。用于 guest 登录凭据失效/忘记密码时恢复 SSH。改完若 host key 变了(known_hosts 旧记录)→ `ssh-keygen -R <ip>` + `-o StrictHostKeyChecking=accept-new` 重连。Unraid 无 python3,改 XML 用 sed 别用 python。

## HAOS VM: "虚拟化的操作系统映像不正确" unsupported warning (2026-08-13, 50.206)

Symptom: daily Supervisor banner "Unsupported system — Incorrect image for virtualization" (reason `virtualization_image`). Root cause on this box: the HA VM boots a **bare-metal image** (`haos_generic-x86-64-13.0` in `/mnt/cache/domains/HAOS/`) inside KVM; HAOS's virtualization line is `haos_ova-*` (qcow2=KVM, vmdk=VMware, vhdx=Hyper-V, vdi=VirtualBox). **TRAP: Unraid names the COW overlay `...S<ts>qcow2` over a `.img` base — the format suffix says nothing about image family; the generic kernel is baked in, so no format conversion fixes it.** Diagnosis: `virsh dumpxml '<vm>' | grep 'source file'` → check family; `curl -s https://api.github.com/repos/home-assistant/operating-system/releases/latest | grep '"name"'` → current KVM asset (`haos_ova-18.2.qcow2.xz` as of 2026-08). Impact is cosmetic (banner + "unsupported" = no official support; add-ons/automations keep working); official fix = reinstall with ova image + restore from backup, no in-place path. Full chain + HA docs raw-markdown fetch trick: `references/haos-vm-image-mismatch.md`.

## HA 仪表盘清理(2026-08-13)

- UI 模式仪表盘存在 `.storage/lovelace_dashboards`(id 形如 `dashboard_yfwl01`),**设置→仪表盘 行菜单可直接删**,删完侧边栏立即消失,无需动 YAML、无需重启。
- ⚠️ 行菜单只有「设为默认/编辑」**不代表 YAML 模式**——本会话据此推断"需改配置"是错的,用户在 UI 直接删成功了。判 YAML 的唯一可靠法:查配置(备份包内 configuration.yaml/dashboards.yaml)里有没有该 dashboards 定义。
- 用 computer_use 驱动 Chrome 里的 HA 页面(读侧边栏、点菜单)见技能 `ax-tree-ui-driving`。

## HA 配置文件/仪表盘:文件层改法(2026-09-13 实测)

改 HA 的仪表盘/卡片模板/场景/静态资源,**不需要停 VM、不需要挂盘、不需要装 SSH 插件** ——HAOS 里的 Samba 插件把 `/config` 匿名共享(guest 可写),**445 开着就是入口**:

```bash
ls //192.168.50.206/config                       # 免凭据直接列目录
mkdir -p //192.168.50.206/config/.hermes-backup-<date>   # 先建备份目录
cp //192.168.50.206/config/dashboards/x.yaml <备份目录>/ # 再 cp 原件(红线:先摆好 undo 路径,只增不删)
cp 新文件 //192.168.50.206/config/dashboards/x.yaml      # 直接写回
```

- 同一台机 22222(SSH 插件)/1337(Code Server)/8099(File Editor) **都是关的**;Supervisor API 经 core 代理(`/api/hassio/...`)要专用 token,拿用户长期令牌去调会 401 —— 别绕远路。
- **YAML 模式仪表盘改完立即生效,不用重启 HA**(每次请求重新读盘);`scenes.yaml`/`scripts.yaml` 用 `POST /api/services/scene/reload` 热加载。
- 验证:`ws {"type":"lovelace/config","url_path":"<path>"}` → `success: true`(失败时 error.message 带行号与原因)。
- 坑①:仪表盘里的 `!include` **以该文件所在目录为基准** → 引用上级文件要写 `../button_card_templates.yaml`。
- 坑②:button-card 的 `button_card_templates:` 写在 `configuration.yaml` 顶层**前端读不到**,必须放进仪表盘 yaml。
- 坑③:中文场景名会被 HA 转成拼音式 entity_id(`离家` → `scene.chi_jia`)→ 先建、reload、**回读真实 id** 再引用。
- REST/WS 用法、令牌位置(`gbrain credentials/home-assistant`)、实体映射 → 见技能 `home-assistant-api`。

### 用户会问「我能拖图标改位置吗」→ **HA 界面里拖不了,别答"能"**

两个原因叠加:YAML 模式仪表盘在 UI 里**没有可视化编辑器**(只有 storage 模式有);即使改用 storage 模式,官方
`picture-elements` 编辑器**也只有数字输入框,不支持拖拽**。要"自己拖"只能给本机工具。

现成件 `~/ha-caiping-editor/`:`server.py`(只监听 127.0.0.1:8765)、`index.html`(户型图+图钉+数字微调)、
`启动拖拽编辑器.bat`、`plan.png`。拖图钉 → 「保存到 HA」→ 刷新 HA 页面即生效;双击 bat 重启(它是会话内后台进程,
Hermes 重启就没了)。实现要点与解析坑见 `references/ha-dashboard-file-ops.md`。

用户不接受自拖时,退到:agent 改 left/top,或让用户自己用记事本开
`//192.168.50.206/config/dashboards/<x>.yaml`(SMB 免密)。

### 改完布局怎么验证(无 HA 登录态也能验收全)

1. **WS 拉 `lovelace/config`**:`success=true` + 模板数/元素数对得上 = HA 真的解析了新盘上文件(比"文件写成功"强)。
2. **抽配置里全部实体与 `/api/states` 对集合**(过滤掉 `[[[ return variables.x ]]]` 这类 JS 串)——
   半成品仪表盘最常见的病就是占位实体,一次能抓出 22/22 全不存在。
3. 静态资源用 `curl -o 落盘` 再 `cmp` 字节对比 —— **`-o /dev/null` 会报 size=0,误导**。
4. 落点预览不指望 HA 界面:PIL 把图钉画在底图 png 上生成预览给用户看;
   中文字体 `ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 40)`。
5. 坐标要从底图真实几何算:`svg viewBox="0 0 W H"` → `left% = x/W*100`、`top% = y/H*100`,
   房间矩形直接从 `<rect>` 读;别沿用别人凭感觉摆的百分比(实测一套坐标把客厅和卧室摆反了)。

## Web lookups via the server when local web tools are blocked

If web_search/web_extract are unavailable and the local browser hits captchas (Baidu/Google) or GBK decode errors (Bing/JD/smzdm), the Unraid box's domestic broadband is a usable vantage point:

```bash
ssh root@192.168.50.1 "curl -s -A 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0' 'https://www.sogou.com/web?query=<urlencoded>' -o /tmp/sg.html"
```

- sogou returns real results on the first hit, then rate-limits (~533-byte response on the 2nd); cn.bing.com works but splits CJK query terms without cookies → garbage results.
- GBK-encoded pages (e.g. ZOL product search): `iconv -f gbk -t utf-8 <file>`.

## Cloud backup path (as of 2026-08-05)

- The **server's own rclone.conf is EMPTY** (`/root/.config/rclone/rclone.conf`, 0 bytes) — no remotes on the Unraid box.
- Working cloud channel is **WSL on the Windows host (50.110)**: remote `gbrain_r2:` → Cloudflare R2, bucket `huawei-car-raw`, endpoint `https://8bc8658cbb45f90275fd62d411b35723.r2.cloudflarestorage.com`. Run `wsl -e bash -lc "rclone listremotes"` from the Windows host.
- **Google Drive remote `hermes_backup` (referenced by the user's gbrain-backup script) no longer exists** in WSL rclone config — that script now fails its remote check; a fresh GD remote **`gdrive` is configured ON the server** (headless OAuth completed 2026-08-06, token pasted, `rclone lsd gdrive:` verified; 5TB account, 4.6TiB free — see `references/rclone-gdrive-headless-oauth.md`).
- **Google Drive is the user's preferred cloud target for cache backups — account has 5TB free space (confirmed 2026-08-05), so 287G of important data fits at $0 incremental cost** vs R2's $1-4/mo. The server reaches Google DIRECTLY over its domestic broadband (accounts.google.com 302 in ~0.6s, drive.google.com reachable) — no proxy needed for the upload itself.
- R2 pricing: $0.015/GB-month storage, 10GB free tier, free egress (71.4G of cache backups ≈ $1.1/mo).
- Upload route options: copy the WSL rclone section onto the server, or rsync server → Windows host → R2 via WSL.

### Upload bandwidth reality check (2026-08-06) — cloud backup of BIG data is NOT viable here

Measured from the server's domestic broadband (download fine, upstream throttled):

| Target | Upload | 287G ETA |
|---|---|---|
| Google Drive (raw token + curl) | 104 KB/s | ~32 days |
| Cloudflare R2 (`gbrain_r2`) | 153 KB/s | ~22 days |
| `speed.cloudflare.com/__up` (100M POST) | 259 KB/s | ~13 days |
| Download control (`dl.google.com`) | 5 MB/s | — |

**Rule for this line:** upstream to ANY overseas target is ~1-2 Mbps → only payloads ≤ ~3G are practical to push to the cloud (appdata 389M + libvirt 1G + frigate 906M ≈ 2.3G ≈ 3h at 2Mbps). VM disks (287G) go the LOCAL route — either `Cache disk replacement` (new SSD) or the rclone-SFTP pull to the Windows host's F: drive (section below). Diagnose BEFORE committing to a multi-day upload:
- Bypass rclone to separate client-id throttling from network QoS: `grep -oP 'access_token.:.\K[^\"]+' /root/.config/rclone/rclone.conf | head -1`, then `curl -X POST -H "Authorization: Bearer $TOKEN" --data-binary @5MB.bin 'https://www.googleapis.com/upload/drive/v3/files?uploadType=media'` and read `%{speed_upload}` — HTTP 200 + ~100 KB/s = network QoS, NOT a config bug (do not blame the shared internal client_id).
- Upstream probe: `curl -X POST --data-binary @100MB.bin 'https://speed.cloudflare.com/__up' -w '%{speed_upload}'`.
- Control: `curl -L 'https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb' -o /dev/null -w '%{speed_download}'`.

## Local LAN backup — rclone SFTP pull to the Windows host (2026-08-06, THE working route for big data)

The user's chosen target is the Windows host's **F: drive (3.7T, ~1.2T free)**. Pull over SSH with Windows rclone — no server-side changes, no SMB. Server needs nothing; local rclone v1.74 is already at `C:\Users\<user>\AppData\Local\Microsoft\WinGet\Packages\Rclone.Rclone_...\rclone-*\rclone.exe` (in PATH).

```bash
rclone config create unraid sftp host 192.168.50.1 user root key_file "C:/Users/<user>/.ssh/id_rsa"
rclone lsd unraid:/mnt/cache/                 # verify
rclone copy unraid:/mnt/cache/appdata "F:/unraid-backup/appdata" --stats 15s -v
rclone copy unraid:/mnt/cache/domains "F:/unraid-backup/domains" --stats 30s -v   # big one
```

- **Speed ~64-71 MiB/s** (gigabit LAN incl. SSH overhead) → 287G ≈ 75 min. qBittorrent `ipc-socket` errors (`SSH_FX_FAILURE`) are normal — runtime socket, not a real file; ignore.
- **Windows rclone rejects MSYS paths in config values**: `key_file /c/Users/<user>/.ssh/id_rsa` → "failed to read private key file ... The system cannot find the path specified". Use native `C:/Users/<user>/.ssh/id_rsa`. Also: Windows rclone reads `%APPDATA%\rclone\rclone.conf`, NOT WSL's `~/.config/rclone` — `rclone listremotes` on the Windows side shows NOTHING even though WSL has `gbrain_r2`.
- **Sparse-file caveat**: SFTP backend has no sparse handling — a vdisk tree that `du`s 357G but is logically 664G transfers as 664G. F: drive must fit LOGICAL size; ETA ≈ 2.5-3h, not 1.2h.
- **Consistency**: copying a RUNNING VM's vdisk = hot copy (restore may need fsck). Clean backup = stop VM → re-run `rclone copy` (incremental, only the delta, minutes) → start VM. NEVER stop `openwrt` if it is the soft-router — the whole LAN dies.

Why NOT SMB copy (all three dead ends hit on 50.1):
- User shares (`appdata`/`domains`/`system`) have `shareExport="-"` in `/boot/config/shares/<name>.cfg` — SMB/NFS export DISABLED; only disk shares (Movie01/TV03/NAS/flash) are exported. Enabling needs cfg edit + `rc.samba restart` (briefly drops Movie01/TV03 clients).
- Windows 10/11 blocks guest SMB by default: `AllowInsecureGuestAuth` under `HKLM\SYSTEM\CurrentControlSet\Services\LanmanWorkstation\Parameters` is unset; setting it needs admin — `powershell Start-Process powershell -Verb RunAs -ArgumentList ...` pops a UAC prompt the user must click.
- `net view \\\\192.168.50.1` from git-bash errors 1702 (GBK-garbled output, no session established). ⚠️ **1702 只说明 `net view`(走 RPC)不通,不等于 SMB 不能用** —— 直接访问 UNC 路径往往正常(HA VM 的 Samba 插件就是匿名可读写的活例)。上面三条都只针对 **Unraid 自己的 user shares**(`shareExport="-"`)。

## Backup freshness, failure recovery & the cron shutdown-window pattern (2026-08-06)

- **F: backup is a point-in-time snapshot — staleness IS data loss.** If the SSD dies on day N, an untouched backup loses N days of changes. User's decision (SSD prices surging): DON'T buy the SSD now; keep the F: backup FRESH instead. Required upkeep: periodic incremental re-sync (re-running `rclone copy` = delta only; for a RUNNING VM the active vdisk re-copies every run and the job never "finishes" until the VM stops — expected) plus a monthly shutdown-window consistency pass.
- **SSD death does NOT require an immediate SSD purchase.** Array disks had ~12T free (disk1 3.8T / disk2 4.5T / disk3 3.8T). Recovery path when the cache SSD dies: restore domains+appdata from F: onto the array (shares move off cache; Unraid keeps running, just slower) → buy the new SSD whenever the price is right → mover back. Present this as the "wait out the price surge" plan to a cost-sensitive user.
- **Automated shutdown-window backup = Hermes cronjob** (one-shot, e.g. 03:00 local): `virsh shutdown Hermes` + `virsh shutdown "Home Assistant"` (90s grace, `virsh destroy` fallback; NEVER touch `iStoreOS` — soft-router, whole LAN dies), re-run the incremental `rclone copy`, verify `rclone check --size-only`, `virsh start` both, report. Self-contained prompt template: `references/automated-vm-backup-cron.md`.
- **PITFALL — rclone log timestamps are UTC; local clock is UTC+8.** Misreading `--stats`/`-v` timestamps as local time shifts "now" 8h into the past → a cronjob scheduled for "03:00" was actually set for an hour that had ALREADY PASSED. One-shot cronjobs set in the past stay `state=scheduled` with `last_run_at=null` and NEVER fire — silently. Before scheduling: `date '+%Y-%m-%d %H:%M:%S %Z (%z)'` on the Windows host AND the server; after create/update, verify the cronjob response's `next_run_at` is a FUTURE local time.
- **Hermes cronjob `deliver` defaulted to `local`** this session (no live channel) — results saved but not delivered; update with `deliver='origin'` after create if the report must come back to the chat.

### Final backup scope decision (2026-08-06) — ask BEFORE assuming scope

- The user's actual concern is ONLY **openwrt (soft-router vdisk) + docker appdata**. Everything else was progressively dropped: Hermes (daily changes too large → backup cost > value; hot-copy md5 failures on its qcow2 layers are the norm), Home Assistant, HAOS, and both snapshot dirs. After copying, all four were DELETED from F: (570G, explicit user consent; server originals untouched) — F: now holds only `domains/openwrt` (11G) + `appdata` (390M).
- **Lesson: ask which VMs/data the user actually cares about BEFORE planning the back-up.** The 287G "important data" plan was 25× the real requirement (11.4G).
- **Daily incremental sync cron `aeee6a87fd76` (02:00 local, recurring):** `rclone copy unraid:/mnt/user/domains/openwrt F:/unraid-backup/domains/openwrt --stats 30s -v` + `rclone copy unraid:/mnt/user/appdata F:/unraid-backup/appdata --stats 30s -v --ignore-errors --exclude "**/*_fifo" --exclude "/netdata/cache/**"`. **源必须写 `/mnt/user/...`(合并视图),不是 `/mnt/cache/...`**;两个 `--exclude` 是必需的 —— netdata 常驻 FIFO 会让 rclone 永久挂起(详见 `references/rclone-backup-verify-and-cleanup.md`)。**排期 02:00 不 04:00**: 本机每日 04:00 关机,排在关机点等于永远赶不上。openwrt 是软路由,永不停机;热拷贝没问题(配置为主,增量极小)。
- ✅ **appdata 备份源 = `/mnt/user/appdata`(已定案并落地在 cron 里)**:`/mnt/cache/appdata` 只是缓存视图(7 容器/103M),真实合并视图 = 147G/40+ 容器(frigate 97G 录像 + immich 45G 照片占大头)。首次全量后每日增量很小(实测一次增量 ~235 MiB)。**任何"文件陈旧/可删"判断一律以 `/mnt/user/...` 清单为准,缓存视图不算数**。事故链全文: `references/appdata-backup-source-cache-vs-user.md`。
- **SSD purchase deferred indefinitely** (prices surging): F: backup + daily sync is the safety net; SSD-death recovery = restore F: → array (12T free) → buy SSD whenever the price is right → mover back. GLOWAY smartctl PASSED at 3% life supports waiting.
- **openwrt config export DONE (2026-08-06)**: `F:/unraid-backup/istore-config-full.tar.gz` (30M — all 49 UCI config files + plugin data: passwall/openclash subscriptions, ddns, dropbear, samba4, lucky, ddnsto…). LuCI Web download was a DEAD END; the working route is **vdisk extraction** (qemu-img convert → read-only loop mount → overlay `upper/` tar) — see `references/openwrt-config-extraction.md`. F: final contents: `domains/openwrt` (11G) + `appdata` (390M) + `istore-config-full.tar.gz` (30M).

## openwrt (iStoreOS) config extraction — vdisk route (2026-08-06, WORKS)

Goal: grab the soft-router's config WITHOUT touching the running VM (soft-router must never be stopped; its SSH is closed; LuCI API download is auth-blocked). Full recipe + LuCI dead-end notes: `references/openwrt-config-extraction.md`.

```bash
# on the Unraid host
virsh dumpxml iStoreOS | grep 'source file'      # which disk(s) the VM uses
qemu-img convert -O raw /mnt/cache/domains/openwrt/istore_fixed.qcow2 /tmp/istore-current.raw
fdisk -l /tmp/istore-current.raw                  # find root partition (offset = start_sector * 512)
mount -o loop,ro,noload,offset=<start*512> /tmp/istore-current.raw /mnt/istore-ro
ls /mnt/istore-ro/                                # openwrt overlay root: upper/ + work/
ls /mnt/istore-ro/upper/etc/config/               # ALL UCI configs live here
tar -czf /tmp/istore-config-full.tar.gz -C /mnt/istore-ro/upper/etc .
umount /mnt/istore-ro; rm -f /tmp/istore-current.raw
# pull to F: with local rclone: rclone copy unraid:/tmp/istore-config-full.tar.gz "F:/unraid-backup/"
```

Key facts:
- `mount -o ro` FAILS on ext4 with a dirty journal → add `noload` (mount then shows `type ext4 (ro,...,norecovery)`).
- openwrt root = overlayfs: read-only squashfs (another partition) + writable `upper/` on ext4. Configs are in `upper/etc/config/`; `upper/etc` ≈ 65M, tar.gz ≈ 30M (includes plugin data). The overlay structure (`upper/`/`work/` + `.rootfs-uuid`) is what you see mounted — the configs are NOT at `/etc/` of the mount.
- qcow2 overlay chain (base + delta, e.g. `istore_fixed.20260511_Stable_Baseqcow2` + `istore_fixed.qcow2`) is handled transparently by `qemu-img convert`.
- iStoreOS network facts: VM name `iStoreOS`, MAC 52:54:00:f4:25:61 → 192.168.50.5 (find via `virsh dumpxml` MAC + `ip neigh`). **SSH IS available: dropbear 端口 64891, root，密钥免密（本机 `~/.ssh/id_ed25519` 公钥已写入 authorized_keys，2026-08-12）+ 密码 <见 gbrain>**；端口 22 是关的。LuCI on 80/443（WebUI 另走 Lucky 反代 :16601/ianlee168/）。
  ⚠️ **50.5 的访问凭证（SSH 端口/密钥/密码）、HA 备份密码、小米账号等都在 gbrain `concepts/net-topology` 页面（2026-08-12 用户批准存脑）—— 问用户要密码之前先查脑库！**（2026-08-14 用户亲训："昨天不是告诉你50.5的密码了吗？怎么又问"）

## 50.5 cloudflared 崩溃循环 + token 失效(2026-11-24 实测)

症状:`logread` 里 `cloudflared` 每 5 秒重刷一段 help 文本(`--grace-period value` 之类),`logread | grep -c cloudflared` 上百行,`ps` 却抓不到进程 = procd 在按 `respawn` 秒级重启一个秒死的实例。

两层错,必须分开判:
1. **命令行错了 → 打 help 秒退**。`cloudflared tunnel --no-autoupdate --token-file /root/cf_token run` 中 `--token-file` 不是 `tunnel` 的全局 flag,它会 `Incorrect Usage. flag provided but not defined: -token-file` 然后打完整 help。正确两种:`cloudflared tunnel --no-autoupdate run --token-file /root/cf_token`(flag 放在 `run` 后),或 `TUNNEL_TOKEN=$(cat /root/cf_token) ... run`。
2. **token 本身无效 → `ERR Register tunnel error from server side error="Unauthorized: Tunnel not found"`**。这条只能靠 Cloudflare 面板重新生成 connector token,agent 无法自愈;别以为是配置/网络问题反复改脚本。

处置:`/etc/init.d/cloudflared disable && stop` 先止住 5 秒级刷日志(保留二进制与 token 文件不动);同时把 init 脚本里的调试 `echo ===C0===` 之类全部清掉(它们会跟着每次 respawn 灌爆 logread)。改前 `cp /etc/init.d/cloudflared /root/cloudflared.init.bak-$(date +%Y%m%d-%H%M%S)`。

**判活**:`logread | grep "===C0===" | tail -1` 的时间戳不再前进 + `ps w | grep "[c]loudflared"` 为空 = 循环停了(别用 `logread | grep -c`,它统计的是历史累计)。

**先查清"这条隧道到底在给谁干活"再决定修不修**:① token base64 解出 `{"a":账号,"t":隧道ID,"s":密钥}`;② 拿**本机** `~/.cloudflared/cert.pem` 跑 `cloudflared tunnel list`,看该 ID 是否在这个账号的清单里 —— 不在 = token 天生无效(建在别的账号或已删),面板上重新生成也救不回这条;③ 对 DNS 查它打算暴露的域名:解析到**用户家宽 WAN IP** = 一直是 Lucky/DDNS 在干活,隧道零流量 = **可以整条拆掉**。2026-11-24 实测案例:隧道 ID 不在账号内(账号只有 Hermes01/bbs-nodebb/ianlee168),`cpa`/`bbs` 域名均指向家宽 IP,确诊后用户同意 → `mv` 整套到 `/root/trash-cloudflared-<时间戳>/`(留回滚面,二进制随时可重下)。

## passwall 国内延迟排查（2026-08-14 实测，全链路结论：系统正常）

症状：用户报"国内 ping 高、以前 2 位数"。完整诊断阶梯见 `references/passwall-domestic-latency.md`。要点：

- **50.5 SSH**: `ssh -p 64891 -o BatchMode=yes -i ~/.ssh/id_ed25519 root@192.168.50.5`（勿忘 -p 64891）。
- **实时配置**: `/etc/config/passwall`（uci show passwall | grep -E "tcp_proxy_mode|tcp_node|dns..."），运行态 sing-box 配置在 `/tmp/etc/passwall/acl/default/TCP_UDP_SOCKS.json`（route.rules 决定分流，看有没有 geoip:cn/ip_is_private direct 规则、final 兜底）。
- **nft 分流事实**（非猜测）：`nft list table inet passwall` → psw_chn（动态，2d TTL，按域名解析结果逐 IP 投喂）/ psw_chn_static（静态 chnroute CIDR，约 1335 段）/ PSW_NAT（TCP）/ PSW_MANGLE（UDP）链。关键规则都带 `meta mark != 0x50535731` 条件。
- **决定性验证 = 路由器上 tcpdump**：`tcpdump -i any -nn host <目标IP>`，从 .110 发连接，看 SYN 是 `pppoe-wan Out`（直连）还是进 127.0.0.1:1041（被代理）。
- **⚠️ /dev/tcp 计时是陷阱**：git-bash 里 `time bash -c "echo > /dev/tcp/IP/443"` 测的是**进程启动开销**（40-60ms 虚高），不是网络 RTT。用 `curl -w "%{time_connect}"` 或 tcpdump 才是真的。同理 ICMP ping 不走 passwall 重定向（只重定向 TCP/UDP），ping 正常 ≠ TCP 正常，反之亦然。
- 8/12 passwall 升级（26.7.1→26.8.12-r1，sing-box 1.13.18）"不动 /etc/config/passwall"，数据文件（chnroute/geosite/geoip）在升级时刷新。
- 本机 .110 实测：国内 TCP 直连 13-22ms、出口 IP=路由器 WAN（北京联通）、DNS 8ms —— 全正常；**若用户仍报高，先问"哪个设备/哪个目标/多少 ms"再继续**（可能是升级瞬间抖动或特定 IP 不在 chnroute）。

## go2rtc / Xiaomi camera stream — 401 expiry → restart + watchdog (2026-08-12)

> **先查 GitHub 共享仓库再动手**(2026-08-27 用户亲训:"你看看GitHub上面的skill")——多 bot 共管仓库 `github.com/ianlee168/hermes-skills` 的 `smart-home/go2rtc-camera/` 有 50.1 维护的官方修复流程,查完再决定要不要走下面的复杂流程;发现新坑后记得同步回该 skill(见 skill-github-mirror)。

Symptom: Frigate UI (`:5000`) loads but the camera shows no picture. **go2rtc container may be UP** — don't be fooled; its API port (yaml says 1985, container runtime log shows `[api] listen addr=:1986`) is not reachable from other hosts, so an HTTP 000 probe from outside is NORMAL, not a dead container.

Diagnosis on the Unraid host (`ssh root@192.168.50.1`):
- `docker logs --since 2m go2rtc | grep -c "401 Unauthorized"` — repeating 401s every ~10s = **Xiaomi P2P credential expired** (the `V1:...` token in the MOUNTED `/mnt/user/appdata/go2rtc/go2rtc.yaml`; the `/mnt/user0/` copy is a stale duplicate — see the split-brain section below). Total count `docker logs go2rtc | grep -c "401 Unauthorized"` (31,161 ≈ 3.6 days in the 2026-08-12 case).
- Fix: `docker restart go2rtc` — on startup it re-authenticates with the Xiaomi cloud (account credentials in go2rtc.yaml) and mints fresh P2P keys (`client_private`/`sign` appear in the dial log).
- Verify stream is actually delivering: `curl -s http://127.0.0.1:5000/api/stats` → camera entry `camera_fps` > 0 (python3 is absent on Unraid — read raw JSON, don't pipe to python3).

Watchdog (installed 2026-08-12): `/boot/custom/scripts/go2rtc-watchdog.sh` runs every minute via root crontab; restarts go2rtc if 401s appeared in the last 2 min; 5-min cooldown prevents double restarts; log at `/boot/custom/scripts/go2rtc-watchdog.log`. This is the standing fix for the recurring "没画面" complaint.

### 反复发作与新失败形态 (2026-08-27 实测)

- **401 不是 40 天周期**——实测间隔 4~7 天(8/12、8/20、8/27),watchdog 日志 `/boot/custom/scripts/go2rtc-watchdog.log` 记录每次触发;用户若问"多久一次",先查日志再答。
- **新形态:重启 go2rtc 也没用**。日志反复 `cs2: pop buffer is full` + `probe: miss: read media: ... i/o timeout`(TCP 能连上摄像头 192.168.50.66,但 P2P 媒体读不到)= **摄像头端 P2P 会话卡死**,不是凭据 401。排查顺序:
  1. `docker logs --since 6m go2rtc | grep -iE "xiaomi|401|i/o timeout|buffer"` 区分 401(凭据)vs i/o timeout(摄像头端会话)
  2. 先让用户**重启摄像头**(拔电 10 秒 / 米家 App),重置 P2P 会话
  3. 不行就**换凭据**(最终修法,2026-08-27 实测)。⚠️ **配置里直接放明文密码(`"<xiaomi 手机号>": "<密码>"`)不够**——小米风控触发时照样 401。真正可靠的是 **WebUI 登录流程**:浏览器开 `http://192.168.50.1:1986` → add → Xiaomi → 填手机号+密码 → login → **弹短信验证码框(captcha + send 按钮),让用户在手机上收验证码,报给助手填入**(这一步 agent 只能点 send,验证码在用户手机;小米风控正是 401 深层原因)→ 登录成功后 **go2rtc 自动生成全新 V1 令牌并写回 go2rtc.yaml**。
- ⚠️ **PITFALL:WebUI 保存/登录会重写 go2rtc.yaml 并清空 `streams:` 节**(实测:登录后配置文件只剩 14 行,cw300 定义丢失 → 流全断,快照冻结)。**WebUI 操作前必须 `cp go2rtc.yaml go2rtc.yaml.bak-$(date +%Y%m%d-%H%M%S)`**,操作后核对 streams 节,丢了就从备份补回:
  ```yaml
  streams:
    cw300:
      - "xiaomi://<xiaomi 手机号>:cn@192.168.50.66?did=1079924977&model=mxiang.camera.moc001&retries=60&timeout=30s"
  ```
  然后 `docker restart go2rtc`。注意 URL 里的 `&` 在 sed append 文本里无需转义,在替换串里要写成 `\&`。
- **验证要过硬(2026-08-27 教训,用户原话"修好的p啊")**:快照字节数相同 ≠ 恢复(冻结帧可能返回完全相同字节,51KB 两次一致是假象)。**唯一硬证据 = `curl -s http://127.0.0.1:1986/api/streams`**,producer 显示 `remote_addr: 192.168.50.66:<port>` + `bytes`/`packets` 持续增长 + 最近 2 分钟 401 计数为 0,才宣布恢复。
- **go2rtc 没有令牌生成子命令**:`go2rtc xiaomi --help` / `--help` 无该子命令,只会启动主程序并报 `listen ... address already in use`(端口被现有实例占用是正常输出,别误判)。
- 摄像头事实:小米 CW300,IP 192.168.50.66,did=1079924977,账号密码存 gbrain。
- ⚠️ **术语禁令**:描述摄像头接入一律说「go2rtc 流 / 视频流 / P2P」,禁止使用那个 R 开头的流协议缩写词(用户明令,任何上下文都不得出现)。

## Frigate 崩溃循环 — 容器层 SQLite 数据库损坏 (2026-08-27)

症状:frigate `Restarting (1)` 循环,WebUI 请求 HTTP 000;崩溃前日志 `peewee.DatabaseError: database disk image is malformed`。崩溃循环中 `docker exec` 全部失败(报 "Container ... is restarting")。

**关键事实(实测):frigate 的数据库在容器层 `/config/frigate.db`,不在宿主机。** 该容器只挂载了 `config.yaml` 单文件(`/mnt/user/appdata/frigate/config.yaml -> /config/config.yaml`)+ `storage -> /data`;宿主机 `/mnt/user/appdata/frigate/` 下的 `*.db` 是旧配置遗留(5 月日期),**改它们对容器无效**。动手前先 `docker inspect frigate --format "{{range .Mounts}}{{.Source}} -> {{.Destination}}{{println}}{{end}}"` 确认挂载,别被宿主机同名文件误导。

恢复流程(标准做法;`docker cp` 对 stopped 容器可用):
1. `docker stop frigate`(止住崩溃循环)
2. `docker cp frigate:/config/frigate.db /mnt/user/appdata/frigate/frigate.db.corrupt-<date>`(留证,可回滚)
3. 注入干净库:`docker cp <clean.db> frigate:/config/frigate.db`(干净库可用容器内 backup.db,或新生成空 sqlite;注意容器内备份库也在容器层,宿主机 8KB 的 backup.db 是旧遗留)
4. `docker start frigate` → 等 `health: healthy` → 验证 WebUI 和摄像头流恢复

代价:事件/检测记录清空(录像片段在 /data 不受影响)。数据库损坏不影响流本身——崩溃循环才是 WebUI 挂掉的原因。

- ⚠️ **WAL/SHM 陷阱(2026-08-27 实测)**:只替换 `frigate.db` 不够——容器层残留的旧 `frigate.db-wal`(实测 32MB、崩溃时刻的)与干净主库冲突,SQLite 报 `peewee.OperationalError: disk I/O error` 继续崩溃循环(注意是 disk I/O error 不是 malformed,别误判成磁盘满/可写层坏;`docker exec` 里 touch 文件成功 ≠ 数据库文件能写)。**必须三个文件一起清**:`frigate.db` + `frigate.db-wal` + `frigate.db-shm`,用 `docker cp` 空文件覆盖 wal/shm 即可(空 wal 文件 = 无 WAL,SQLite 正常打开;容器重启自动重建)。崩溃前残留的 wal 是"旧数据未合入新主库"冲突的根源。
- **崩溃循环里抓真实错误**:`docker logs --since Nm` 可能返回空(容器重启时间戳错乱),用 `docker start frigate` 后立刻 `docker logs --since 90s frigate | grep -B5 -A3 "Error|Traceback"` 抓到的是最新一次启动的报错;`docker logs frigate | tail` 可能停在几小时前的旧输出,别被误导。

## Docker 容器权限坑: SQLite CANTOPEN "out of memory (14)" (2026-08-31 实测)

症状: 容器崩溃循环 `Restarting (1)`,日志 `init app: unable to open database file: out of memory (14)` — **14 = SQLITE_CANTOPEN,是权限不是内存!** 容器以非 root 用户跑(Dockerfile `adduser -S`),bind mount 目录是宿主机 root 建的 → 写不进去。

修复:
```bash
docker run --rm --entrypoint sh <image> -c 'id <user>'   # 拿容器用户 uid:gid (例 yyb → 100:101)
chown -R 100:101 /mnt/user/appdata/<app>/data            # 宿主机上改属主
# 再 docker restart;健康后验证 docker logs 无 CANTOPEN
```

教训: 容器起不来先 `docker logs` 看真实报错;SQLite 报 14 优先怀疑挂载目录属主,别往内存/磁盘方向查。

## Docker 镜像盘写满排查 (docker.img 70%+ warning)

症状: Unraid 告警 `Warning [IANS] - Docker image disk utilization of 71%`，`/mnt/user/system/docker/docker.img` 接近写满。

### 诊断梯子（严禁直接跑 `docker system df` — 在 btrfs 上计算各层差异易直接超时）

```bash
# 1. 快速确认 docker 盘总体与已分配空间
df -h /var/lib/docker; btrfs filesystem usage /var/lib/docker
# 2. 定位大头是在 volumes 还是 containers 还是 image
du -sh /var/lib/docker/* 2>/dev/null
# 3. 抓占用异常的容器可写层（按体积倒序）
docker ps -a --format '{{.Size}}\t{{.Names}}\t{{.Status}}' | sort -hr | head -20
# 4. 统计悬空卷数量与总体积
docker volume ls -q -f 'dangling=true' | wc -l
docker volume ls -q -f 'dangling=true' | grep -E '^[0-9a-f]{64}$' | awk '{print "/var/lib/docker/volumes/" $1}' | xargs -r du -s 2>/dev/null | awk '{sum+=$1} END {print sum/1024/1024 " GB"}'
```

### 陷阱 1：Dockerfile VOLUME 隐式创建的大量匿名卷泄漏
- **机制**：镜像（如 NodeBB `ghcr.io/nodebb/nodebb`）在 Dockerfile 中写了 `VOLUME ["/usr/src/app/node_modules", "/usr/src/app/build"]`。如果 `docker-compose.yml` 未把这些目录显式挂载到具名卷或 host 路径，Docker 每次启动/重建/更新容器都会在 `/var/lib/docker/volumes/` 下新建 64 位哈希匿名卷（每个 node_modules 约 550MB）。
- **`docker compose down`（不带 `-v`）不会删除匿名卷**，长期维护会累积数百个孤儿卷（实测 490 个卷吞掉 66 GB）。
- **⚠️ 批量清理陷阱**：**千万不要无脑 `docker volume prune -f`**！它会顺带删掉未挂载的**具名卷**（如暂存的 `hermes_shared_volume` 等）。
- **精准安全清理**：严格只删 64 位十六进制 hash 的悬空匿名卷：
  ```bash
  docker volume ls -q -f 'dangling=true' | grep -E '^[0-9a-f]{64}$' | xargs -r docker volume rm
  ```
- **根治方案**：在对应服务的 compose 文件中显式定义具名卷映射，避免反复生成新匿名卷。
- **维护脚本加固**：把清理匿名卷逻辑加入 User Scripts 的 `delete_dangling_images`，定期运行自动防堆积：
  ```bash
  docker volume ls -q -f 'dangling=true' | grep -E '^[0-9a-f]{64}$' | xargs -r docker volume rm 2>/dev/null
  ```

### 陷阱 2：容器可写层（Writable Layer）暴涨 — 存储路径挂载错位
- **机制**：容器内应用写文件到非挂载目录。典型案例：Frigate 0.14+ 录像和 clips 默认存储路径是 `/media/frigate`（recordings/、clips/）。若 compose 错误挂载为 `- /host/storage:/data`，录像会全量静默写入容器 rootfs，吃爆 `docker.img`（实测 3 天写满 25.4 GB）。
- **定位**：`docker exec <c> du -xh --max-depth=2 / | sort -rh | head -10` 检查容器内真实写盘大头。
- **重建前数据保全铁律**：**严禁直接 `docker compose down` 或重建！**
  1. 容器内未挂载的业务数据（录像/切片）：海量碎片文件（数万个 mp4 分片）直接用 `docker cp` 会因 socket tar 流或坏块报错 `unexpected EOF`。**Btrfs 宿主直接读取避坑**：
     ```bash
     CID=$(docker inspect -f '{{.Id}}' <container>)
     MID=$(cat /var/lib/docker/image/btrfs/layerdb/mounts/$CID/mount-id)
     rsync -a --ignore-errors /var/lib/docker/btrfs/subvolumes/$MID/media/frigate/ /mnt/user/appdata/<app>/storage/
     ```
     直读 BTRFS 子卷避开 tar 流，每秒数百 MB 且带 `--ignore-errors` 可跳过历史 I/O 坏块。
  2. 容器内 SQLite 数据库（如 `/config/frigate.db`，实测部分容器挂载了单文件 config.yaml 但并未挂载整个 config 目录）：`docker cp <c>:/config/frigate.db* /mnt/user/appdata/<app>/backup/`（必须把 `.db` + `.db-wal` + `.db-shm` 一并备份）。
  3. **保库重建四步法（防止开机新库覆盖旧数据）**：
     ```bash
     docker compose rm -f -s <app>       # 1. 停并删旧容器（释放 25G 可写层）
     docker compose create <app>         # 2. 仅创建新容器（不启动）
     docker cp <backup>/frigate.db* <app>:/config/   # 3. 注入备份数据库到新容器层
     docker compose start <app>          # 4. 启动新容器，无缝继承历史事件
     ```
  4. ⚠️ **Compose v2 跨项目 depends_on 报错**：若 compose 文件里残留 `depends_on: [其他独立容器]`（如 go2rtc），`docker compose config` 会报 `service depends on undefined service: invalid compose project` 阻断。独立维护的容器必须从 `depends_on` 中删去。

## Unraid config-path split-brain — /mnt/user0 vs /mnt/user vs subdir copies (2026-08-12)

**Symptom:** you edit a config (or read one) and the container ignores it — the running app uses a completely different effective config.

- **Ground truth for what a container reads: `docker inspect <name> | grep -A8 '"Mounts"'`** — read the Source path from there, NOT from memory or topology notes.
- **`/mnt/user0/appdata/<app>/...` can be a STALE copy on this box**: `/mnt/user0/appdata/go2rtc/go2rtc.yaml` held an EXPIRED Xiaomi token while the mounted `/mnt/user/appdata/go2rtc/go2rtc.yaml` had the current one. Same trap: `frigate/config/config.yaml` (stale, port 8555) vs the REAL flat `/mnt/user/appdata/frigate/config.yaml` (port 8556). Unraid's merged (`/mnt/user`) vs cache-only (`/mnt/user0`) views + leftover subdir copies create two-version traps.
- **Effective-config check:** Frigate — `curl -s http://127.0.0.1:5000/api/config` (merged incl. defaults). go2rtc — runtime listen ports in `docker logs` (`[api] listen addr=:1986` ≠ what the yaml claims) or `docker exec go2rtc wget -qO- http://127.0.0.1:1986/api/streams`.
- **Rule:** when a container "ignores" your config edit, verify the mount source + effective config FIRST — don't keep editing the file you think it reads.

## Frigate detection: enable + object list (2026-08-12)

The "cat/person pops up a thumbnail" feature = Frigate detection events + snapshots, shown in the web UI at :5000.

- **`detect.enabled` must be EXPLICIT `enabled: true`** — omitting it left detection off (effective config `detect.enabled: false`, stats `detection_enabled: false`) despite `roles: [detect]`.
- **`objects.track` defaults to `[person]` only** — cats/dogs/birds never trigger events unless listed. Add `objects: track: [person, cat, dog, bird]`.
- Edit the FLAT `/mnt/user/appdata/frigate/config.yaml` (backup `cp ... .bak-YYYYMMDD`, scp the new file, `docker restart frigate`).
- Verify after restart: `curl -s http://127.0.0.1:5000/api/stats` → `detection_enabled: true` + `detection_fps > 0` (CPU detector ~16ms inference is fine); `/api/config` → `"track":["person","cat","dog","bird"]`.
- python3 is NOT installed on Unraid — read raw JSON (grep), don't pipe to python3.
- The "1 main + N small" grid layout only appears with multiple cameras; single camera = one live view, event thumbnails live in the review area.

## Unraid /boot FAT32 pitfalls (cron scripts on the flash)

- **/boot is vfat — NO exec bit.** `chmod +x` silently does nothing; executing a script directly fails `Permission denied` (exit 126). ALWAYS invoke `bash /boot/.../script.sh` — including in crontab lines.
- **Root crontab lives in RAM** (`/var/spool/cron/crontabs/root`) — lost on reboot. Persist by appending the re-add line to `/boot/config/go` (Unraid's startup script):
  `(crontab -l 2>/dev/null | grep -v <name>; echo "* * * * * bash /boot/custom/scripts/<name>.sh >/dev/null 2>&1") | crontab -`
- go2rtc container-internal API: `docker exec go2rtc wget -qO- http://127.0.0.1:1986/api/streams`.

## 宿主机定时提醒(日期闸门 + 标记文件,复用青龙 TG bot)

用户常要"到某天提醒我做 X"(凭证续期、订阅取消、抓 key)。放 50.1 上比 Windows 弹窗可靠(7×24 在线),且能直接用已有的青龙 bot 发 telegram。

- 脚本 `/root/remind_<topic>.sh` 三段式:① `[ -f /root/.<topic>_sent ] && exit 0`;② 日期闸门 `[ "$(date +%Y%m%d)" -lt <YYYYMMDD> ] && exit 0`;③ **发送成功才写标记**(响应体含 `"ok":true`;失败不写 → 次日自动重试直到发出去)
- cron 用**每天跑**而不是指定日期:`0 9 * * * /root/remind_<topic>.sh >> /root/<topic>.log 2>&1` —— 写成"9/20 那天"的 cron,一旦当天机器没开/漏跑就永远不补
- 安装:`(crontab -l | grep -v <topic>; echo '0 9 * * * …') | crontab -`,再 `crontab -l | grep <topic>` 验证。**别手写 `/etc/cron.d/root`** —— 那个文件是 Unraid `update_cron` 汇总各插件 `*.cron` 生成的,手加的行游离在机制外、与 `crontab -l` 两套账难核对;要跨重启保留就写 `/boot/config/go`(root crontab 在 RAM)
- 发送走青龙容器(它有 telegram 直连):`TG_TOKEN=$(grep -oP '(?<=TG_BOT_TOKEN=")[^"]+' /mnt/user/appdata/qinglong/config/config.sh | head -1)` → `docker exec qinglong curl -s "https://api.telegram.org/bot$TG_TOKEN/sendMessage" --data-urlencode "chat_id=<id>" --data-urlencode "text=$MSG"`(含中文/emoji/换行必须 `--data-urlencode`,不能用 `-d`)
- **用户问"还差几天/到点了吗"先跑 `date` 再答**:会话会跨多日,提醒可能早就发过了(而用户没留意到)。判据是标记文件 `cat /root/.<topic>_sent`(内含发出时间)+ `tail /root/<topic>.log`,别按记忆里的日期推算

## Unraid 仪表板时钟 24 小时制(2026-08-28 实测)

WebUI 顶部时钟格式由 `/boot/config/plugins/dynamix/dynamix.cfg` 的 `[display] date=` 控制。
默认 `date="%c"`(跟随 locale,zh_CN 下可能显示 12 小时制)。改显式 24 小时制**无需停阵列**,改完浏览器刷新即生效:

```bash
cp /boot/config/plugins/dynamix/dynamix.cfg /boot/config/plugins/dynamix/dynamix.cfg.bak-$(date +%Y%m%d)
sed -i 's/date="%c"/date="Y-m-d H:i"/' /boot/config/plugins/dynamix/dynamix.cfg
```

`[notify]` 段的 `time="H:i"` 本来就是 24 小时制,不用动。若用户报某处仍 12 小时制,多半是插件面板自己的显示,单独查。

## Unraid WebGUI 导航栏架构与插件置顶/快捷访问（2026-10 实测）

- **WebGUI 页面分类与挂载机制 (`.page` 体系)**：
  - 页面由 `/usr/local/emhttp/plugins/*/*.page` 定义。
  - **顶栏主标签（一级导航）**：由 `Menu="Tasks:XX"` 控制，数值决定从左到右排序（`Tasks:1`=Main/Dashboard, `Tasks:2`=Favorites/Shares, `Tasks:4`=Settings, `Tasks:50`=Plugins, `Tasks:60`=Docker, `Tasks:70`=VMs, `Tasks:80`=Apps, `Tasks:90`=Tools）。
  - **顶栏右侧小按钮**：由 `Menu="Buttons:XX"` 控制（Terminal, Logs, Info 等）。
  - **二级设置项**：如 User Scripts 页面由 `Menu="Utilities"` 挂在 Settings 下的 User Utilities 区域，专属直达 URL 为 `/Settings/Userscripts`。
- **`/Plugins` 页面列表排序陷阱**：
  - `/Plugins.page` 内部硬编码 jQuery `tablesorter({sortList:[[4,0],[1,0]]})`，强制按【更新状态 + 插件名称/描述 (A-Z) 升序】排序。
  - `user.scripts` 等以 U 开头的插件，天然被排在几乎最底部；Unraid 原生不提供在表格内手动拖动重排的设置。
- **高频插件（如 User Scripts）置顶/秒级直达最佳实践**：
  1. **原生收藏夹（Favorites，推荐）**：进入 `Settings`，鼠标悬停在 `User Scripts` 图标上点击红心 ❤️（Add to favorites），顶栏即时出现 `Favorites` 一级主标签（`Menu="Tasks:2"`，对应写入 `/boot/config/favorites.cfg`），任何页面 1 击直达，彻底绕过 `/Plugins`。
  2. **提为一级大标签**：在 `/boot/config/go` 启动时软链或新建一个带 `Menu="Tasks:55"` 的 `.page` 文件，即可与 Docker/Plugins 并列显示在顶栏。
  3. **表格内强行置顶**：需借助 Tampermonkey 油猴脚本在前端将 `tr#userscripts` 节点 `prepend` 至 `#plugin_list`，或在 `/boot/config/go` 中向 `Plugins.page` 注入相同 JS。

## 单核长期高占用归因(「cpu4/cpu14 为啥一直高」)—— cputune 钉核链路(2026-09-08 实测)

症状:仪表板上某几个逻辑核长期高(cpu14 100%、cpu4 66%),其余核空闲。**先别在宿主机找进程——占用在 qemu 的 vCPU 线程里,元凶在 guest 内。**

```bash
# 1) 逐核 busy%(paste 后第二份字段是 $5/$6,写成 $4 会得到负数/天文数字)
awk '/^cpu[0-9]/{t=$2+$3+$4+$5+$6+$7+$8+$9;i=$5+$6;print $1,t,i}' /proc/stat > /tmp/c1; sleep 5
awk '/^cpu[0-9]/{t=$2+$3+$4+$5+$6+$7+$8+$9;i=$5+$6;print $1,t,i}' /proc/stat > /tmp/c2
paste /tmp/c1 /tmp/c2 | awk '{t=$5-$2;id=$6-$3;if(t<=0)t=1;printf "%s %5.1f%%\n",$1,(t-id)*100/t}'
# 2) 钉核映射
for v in iStoreOS "Home Assistant" Hermes; do echo "--- $v"; virsh dumpxml "$v" | grep -E "vcpupin"; done
# 3) 进 guest 找真凶:ssh ianlee168@192.168.50.161 → top / ps -eLo pid,tid,pcpu,comm --sort=-pcpu
```

坑:
- **`ps`/`top` 的 %CPU 是生命周期均值**,不是瞬时值;必须用 /proc/stat 或 /proc/<pid>/stat 两次采样求差(CLK_TCK=100)。
- **comm 含空格会字段错位**:解析 /proc/<pid>/stat 前先 `sub(/^[^(]*\(/,"")` + `sub(/^[^)]*\) /,"")` 再 split,否则 "CPU 0/KVM" 会把列整体右移、算出天文数字。
- 实测钉核(2026-09-08):**Hermes vcpu0→cpu4、vcpu1→cpu6、vcpu2→cpu12、vcpu3→cpu14**;iStoreOS→cpu2;HA→cpu1/cpu9。故 cpu4/cpu14 高 = 50.161 的 guest 在烧。
- 本次元凶:gbrain 升级后全量重嵌入——systemd-run 临时单元 `gbrain-embed-backfill.service`(`bun run src/cli.ts embed --all`,日志 /tmp/gbrain-embed-backfill.log)→ ollama `nomic-embed-text` 纯 CPU 嵌入(`OLLAMA_KEEP_ALIVE=-1`,runner 常驻但常驻不烧 CPU)。实测单请求 20s~2min、`GBRAIN_EMBED_CONCURRENCY=1`、约 1.26 分钟/页,936 页 ≈ 20 小时。
- 重建的是什么:gbrain 的 **chunk 文本 + 768 维向量索引**(pglite 的 content_chunks)。触发源是分块器版本 `SAFE_FENCE_CHUNKER_VERSION`(src/core/search/safe-chunks.ts,现为 4)在 v0.48.3.0 新建/提升 —— CHANGELOG 明写「Existing search chunks must be rebuilt with the corrected indexer before chunk-based remote retrieval resumes」;v0.48.5.0 的 CJK 分块重叠修复只对新切的块生效,所以重切块同时吃到该修复。重建期间 chunk 检索处于降级态,跑完恢复;本地 ollama 嵌入不花钱。
- 单独报错行 `the input length exceeds the context length` = 该块超过 **ollama 运行时上下文 2048**(不是模型上限 8192!看 `ollama ps` 的 CONTEXT 列),gbrain 默认 2000 token 分块会踩线 → 用 `GBRAIN_MAX_CHUNK_TOKENS=1200` 规避。
- **重嵌中途自杀的真凶 = 两个默认值(2026-09-08 实测)**:① `GBRAIN_AI_EMBED_TIMEOUT_MS` 默认 **60_000ms**(src/core/ai/gateway.ts),长邮件页一批 chunk 算不完 → 客户端 60s 掐断(ollama 日志 `400 | 1m0s | aborting embedding request due to client closing`)→ 重试 5 次 → 900s 零成功 → `stall watchdog` 杀掉整个 drain(日志写 "partial progress banked");② 上面的 2048 上下文。
  修法(纯 env,不改代码、不重启 ollama):`GBRAIN_AI_EMBED_TIMEOUT_MS=300000 GBRAIN_MAX_CHUNK_TOKENS=1200 GBRAIN_EMBED_CONCURRENCY=2 bun run src/cli.ts embed --all --catch-up`。改后实测 0 超时/0 上下文错/0 watchdog,单请求 1–3 分钟全 200。
- **常驻单元(2026-09-11 现状)**:50.161 跑的是 systemd 用户单元 `~/.config/systemd/user/gbrain-embed-backfill.service` → `bun run src/cli.ts embed --stale`(已带 `GBRAIN_EMBED_CONCURRENCY=1`、`GBRAIN_AI_EMBED_TIMEOUT_MS=600000`、`GBRAIN_EMBED_MAX_BATCH_TOKENS=1600`,`Restart=on-failure`/`RestartSec=30`)。它会因为超长 chunk 报 `input length exceeds the context length` 而非零退出 → **每 ~30 分钟自杀重启一次**(有进度但反复重扫)。顺带定位法:50.1 上 cpu4/cpu14 恒满 = Hermes VM 的 vcpu0/vcpu3(`virsh dumpxml Hermes | grep vcpupin`),不是主机进程。
- **给它加 `GBRAIN_MAX_CHUNK_TOKENS=1200` 是安全的(2026-09-11 实测)**:`resolveMaxChunkTokens()` 只决定**分块上限**(env → 模型 recipe `max_input_tokens`×0.6 → 默认 2000),而 `chunker_version` 是发布级常量(`SAFE_FENCE_CHUNKER_VERSION=4`),**不由 maxTokens 推导 → 不会触发全库重分块**;且 embed 命令自带 `healOversizedPageChunks()`(src/core/embed-oversize-heal.ts)—会把已有超长 chunk **切开再嵌**(日志 `split N oversized chunk(s) to fit embedding input limit`)。
- 验证姿势:`tail -60 ~/.hermes/logs/gbrain-embed-backfill.log | grep -aE "split|exceeds"` + `systemctl --user show gbrain-embed-backfill -p NRestarts`(不再增长 = 重启循环停了)。回滚:恢复单元 `.bak` + `daemon-reload` + `restart`。
- 停止/续跑:`pkill -f "cli[.]ts embed"`(**必须写成 `cli[.]ts`**——直接写 `cli.ts embed` 会匹配到自己的 ssh 命令行,把 ssh 连同旧任务一起杀掉,2026-09-08 踩过),之后用上面的 env 续跑(断点安全:runStale 只补 stale chunk)。查单请求耗时:`journalctl -u ollama-serve --no-pager | grep -oE '\| 200 \|[^|]+\|' | tail`。

## Unraid 插件盘点:版本核对法与三个必查项(2026-09-11 50.1 实测)

**版本核对不能靠 UI 或记忆**:逐个抓本机 `.plg` 的 `<!ENTITY version>` 与它的 `pluginURL` 指到的上游 `.plg` 比。`pluginURL` 里的 `&github;/&name;` 要按同名 ENTITY 展开;`dynamix.unraid.net` 走 `https://stable.dl.unraid.net/unraid-api/dynamix.unraid.net.plg`。

**"版本最新" ≠ "未过时"**:还要查上游仓库是否 `archived`(`curl -s https://api.github.com/repos/<owner>/<repo>` 看 `archived`/`pushed_at`)。本机三个过时项都是"版本号 == 上游最新,但上游已归档/换人":dcflachs/compose_plugin(已归档 → mstrhakr 继任,插件名不变)、scolcipitato/folder.view(已归档 → 后继 folder.view3,插件名变了,要重搭分组)、ich777/unraid-lxc-plugin(已归档,无后继)。

**"硬件驱动插件还需要吗"判定法(hwmon)**:`lsmod | grep -iE "it87|nct66"` + `dmesg | grep -i <mod>` + `/sys/class/hwmon/*/name` + 插件自己的 `dynamix.system.temp/drivers.conf`。本机 SuperIO = ITE **IT8613E**。判"驱动是否来自插件":比 md5 —— 插件 txz 里的 `it87.ko.xz` 与 `/lib/modules/<uname>/kernel/drivers/hwmon/it87.ko.xz` **完全一致**(df336de3…)才算在生效;而 `nct6687-driver` 是纯占位 —— **判"这颗芯片到底在不在这个板上"必须实跑 `modprobe nct6687`**(决定性且安全:失败加载不会动已绑定的同类驱动,实测 it87/传感器读数不变):报 `No such device` = 板子上没这颗芯片,该驱动插件永远无用(一块主板只有一颗主 SuperIO,本机是 ITE IT8613E)。⚠️ **别拿 `dmesg | grep <mod>` 当"从未加载"的证据** —— dmesg 只覆盖本次开机,插件是几个月前装的,"0 条"证明不了历史;`lsmod` 为空也只能说明"现在没加载"。`/boot/config/go` 里的 `modprobe it87 force_id=0x8620` 是老芯片强制绑定参数,**别删**。

**"这个插件在用吗"三查**:① `/boot/config/plugins/<name>/` 有没有 .cfg(只有 txz = 从没配置过,如 appdata.backup);② 功能痕迹(sensors.conf/drivers.conf、folder.view 的 docker.json、compose 的 projects/ 与容器 label、`/mnt/disks` 挂载);③ 卸载记录 `/boot/config/plugins-removed/*.plg`。

- **UD 挂的是 NTFS 时,`unassigned.devices-plus` 是多余的**:plus 只提供 exFAT/hfs+/apfs/parted + SMB/NFS/ISO 挂载;`samba_mount.cfg`/`iso_mount.cfg` 空 + 无 exFAT/apfs 设备 = 零使用。
- 已卸载插件的残留目录(`NerdTools/`、`buddybackup/`、`intel-gpu-top/` 的 0 字节 txz)只占 KB~百 KB 级,**flash 真大头是 `/boot/previous`(上一版 Unraid 整包,~1.1G,留着可回滚)**,别指望清插件目录腾空间。
- **别把备份的 .plg 留在 `/boot/config/plugins/`**:rc.local 的安装循环是 `for PLUGIN in $CONFIG/plugins/*.plg`(glob 不匹配 `.plg.bak-*`,但别赌) —— 挪到阵列 trash 区。

**卸载插件后怎么验证干净 / 用户问"要不要重启":**

```bash
ls -d /boot/config/plugins/<name> /usr/local/emhttp/plugins/<name>    # 配置目录、webUI 目录都应没了
ls /boot/config/plugins/*.plg | grep <name>                           # .plg 应已不在
ls /boot/config/plugins-removed/ | grep <name>                        # 应归档到这里(= 卸载成功证据)
ls /var/log/plugins/ | grep <name>                                    # "已安装"注册应已注销
grep -ri <mod> /etc/modprobe.d/ /boot/config/modprobe.d/ /boot/config/go   # 无黑名单/引用残留
```

**要不要重启 = 看 `lsmod | grep <mod>`**:为空(模块从未进过内核)→ **不用重启**,卸载只发生在文件层;残留的 `/lib/modules/<uname>/updates/<mod>.ko*` 在 RAM(`df -hT /lib/modules` 报 `rootfs`)里,下次任何重启自然消失,期间没人加载它。**别为仪式感重启** —— 这台机器一重启就断 3 台 VM + 全部容器、重挂阵列、风扇控制要重新起。

**要对比"原厂镜像带不带这个文件"** → 见 `references/plugin-inventory-and-removal.md`(含本机插件判决表、只读挂 bzmodules/bzfirmware 的姿势、三个会导致假阴性的坑)。

**给用户讲硬件/数值参数时的口径**:先给结论(必须留 / 可删 / 不用动),再用实测对照表说话(本期把风扇各档位跑了一遍,给"档位 → 实测 rpm"),不要只讲公式或内部偏移量 —— 用户会回"没看懂"。用户习惯用我的编号列表回话("4.删了吧 5.没看懂"),所以清单要编号、且每条自足可单独执行。

## dynamix.system.autofan 三个坑(2026-09-11 实测,50.1)

1. **它没有开机自启**。`.plg` 只在安装/点保存时用 `/tmp/start_service`(经 `at`)启动一次,`go` 里没有任何钩子 → **重启后守护进程消失,风扇曲线形同虚设**(配置还在,所以"看起来配好了")。判活:`pgrep -af "scripts/autofan -c"`(注意别被自己的 ssh 命令行匹配到)。控制命令:`bash /usr/local/emhttp/plugins/dynamix.system.autofan/scripts/rc.autofan start|stop|speed|restart`(只启 `service="1"` 的那些;多路风扇用 `dynamix.system.autofan<N>.cfg`,glob 是 `$plugin*.cfg` 所以 `.cfg.bak-*` 不会被 source)。
   修法 = 自建 `/boot/custom/scripts/autofan-boot.sh` 同时挂 go 与 cron:
   ```bash
   RC=/usr/local/emhttp/plugins/dynamix.system.autofan/scripts/rc.autofan
   running() { pgrep -f "$RC_DIR/autofan -c" >/dev/null 2>&1; }   # 用脚本全路径,避免匹配到自身/ssh
   running && exit 0
   for L in /var/run/autofan_*.pid; do P=$(head -1 "$L" 2>/dev/null); { [ -n "$P" ] && kill -0 "$P" 2>/dev/null; } || rm -f "$L"; done
   for i in $(seq 1 60); do [ -x "$RC" ] && break; sleep 5; done   # 开机早期 /usr/local/emhttp/plugins 可能没铺开
   bash "$RC" start; sleep 3; running || { rm -f /var/run/autofan_*.pid; bash "$RC" start; }
   ```
   go 里 `bash /boot/custom/scripts/autofan-boot.sh >/dev/null 2>&1 &`(带 `&`,别阻塞启动)+ 惯用 cron 重装行 `(crontab -l | grep -v autofan-boot; echo "*/5 * * * * bash /boot/custom/scripts/autofan-boot.sh >/dev/null 2>&1") | crontab -`(/boot 是 vfat,一律 `bash 脚本` 调用)。
2. **残留 lockfile → "起了又秒死"**。autofan 脚本里 `if [[ -f $lockfile ]]` 且 pid 已死 且未带 `-q` → 走 `else rm $lockfile` 分支 → 随后 `while [[ -f $lockfile ]]` 判定为假 → 后台循环**立即退出**(但 pid 已写进锁文件、syslog 也打了 "started")。症状:看护脚本报启动失败、`pgrep` 找不到进程、pwmN 却被动过(那是上一次的残留值)。**必须在启动前清掉指向已死 pid 的 `/var/run/autofan_*.pid` 并重试一次**;开机时 /var/run 干净,所以只有"中途死了再拉"才踩。
3. **`-f` 必须填与 `-c` 同通道的 tach**。实测 pwm3↔fan3(130→255 时 fan3 976→1506rpm,fan2 不动);填错虽仍能控速,但日志/rpm 报的是别的风扇,rpm_min 归零点也会打错通道。判定法:临时 `echo 1 > pwmN_enable; echo 255 > pwmN`,看哪个 `fan*_input` 变,完后 `echo <原值> > pwmN_enable` 还原(主板常默认 `pwmN_enable=2` = 芯片自动控速,此模式下写 pwmN 无效,autofan 需要时自己切成 1)。
4. 旁证:`sdspin /dev/nvme0` 返回非 0 → autofan 把 NVMe 当"读不到"**跳过** → 磁盘风扇曲线只由 HDD 驱动(实测 max 取自 sdb 45C,缓存盘 46C 不参与)。另外 `-l 30` 配内部 `PWM_OFF=PWM_LOW-PWM_OFF_OFFSET=0` 意味着"最热硬盘 ≤ TEMP_LOW 时风扇全停",但 **⚠️ 别以为 `PWM_OFF` 算出 0 风扇就会停 —— 实测那颗 4pin 机箱风扇有硬底速**(pwm3 给 0/40/75 都是 ~506rpm,给 120 → 717rpm,给 255 → 1506rpm)。所以曲线低段只是"平"在底速,通风不会断,不需要为了防停转去改 `-l`。
   **干净的 pwm↔rpm 测量法**:先 `kill $(head -1 /var/run/autofan_*.pid)` 停掉守护进程再逐个 `echo <值> > pwmN`(每次等 15-20s 让风扇稳态),否则 autofan 每 `-m` 分钟会把你手写的值覆写回去 ——长测会悄悄变成"在测 autofan 自己的档位"(踩过:45 秒长测读到的 84 就是它刚写的,不是 0)。测完用看护脚本重启即可(它会自动清残留锁)。

## ca.update.applications:自动更新静默失效的根因(2026-09-11 实测)

`AutoUpdateSettings.json` 的 `cron.pluginCronFrequency` 是空字符串时,`include/exec.php` 的 `makeCron()` 走 default 分支,把字符串 `"Invalid frequency setting of "` 当 cron 表达式写进 `plugin_update.cron`,经 `/usr/local/sbin/update_cron` 合并进 `/etc/cron.d/root` → **那一行是无效的,自动更新永远不跑,而且没有任何报错**。合法值只有 `disabled|Daily|Weekly|Monthly|Custom`(`disabled` 时会删掉 cron 文件)。

```bash
grep -A1 "plugin autoupdates" /etc/cron.d/root          # 看到 Invalid 就是它
grep -n -A20 "function makeCron" /usr/local/emhttp/plugins/ca.update.applications/include/exec.php
# 改 AutoUpdateSettings.json 的 pluginCronFrequency(Monthly 还要 DayOfMonth/Hour/Minute),重写 plugin_update.cron,再:
/usr/local/sbin/update_cron        # 重新汇总各插件 *.cron 到 /etc/cron.d/root
```

⚠️ 别和 Unraid 自带的 `plugincheck`(dynamix.plugin.manager,`/etc/cron.d/root` 里每日 00:10)**搞混** —— 那个只负责"检查并提示有新版本",没坏;坏的是这个插件的"自动安装"。配置里还会残留早已卸载的插件项(本机 NerdTools.plg / dynamix.file.manager.plg),一并清掉。

## compose.manager 已被弃用 → Compose Manager Plus(2026-09-11 迁移实测)

`dcflachs/compose_plugin` **仓库已归档**(最后版本 2025.11.01),继任者 `mstrhakr/compose_plugin`,**插件名仍是 `compose.manager`** → 直接覆盖升级:

```bash
# 1) 先校验新版包能下且 MD5 对得上(pluginURL 里 packageURL 指向 GitHub release)
curl -sL <mstrhakr 的 plg> | grep -E "ENTITY (packageURL|packageMD5|version)"
# 2) 覆盖安装(下载到 /tmp/plugins;旧插件归档到 /boot/config/plugins-stale;失败丢 /boot/config/plugins-error)
/usr/local/sbin/plugin install https://raw.githubusercontent.com/mstrhakr/compose_plugin/main/compose.manager.plg
# 3) 验证
docker compose ls --all                      # 各栈仍在册
docker ps                                    # 容器没有被重启
ls /var/log/packages/ | grep compose         # 旧的 compose.manager-package-* 应已消失
```

- **安全前提(升级前必查)**:新版安装脚本只 `mkdir -p projects` + 清 `compose.manager-package-*` 遗留包条目,**不碰 `projects/*/docker-compose.yml`**;仍要 `cp compose.manager.plg compose.manager.plg.bak-<date>` 并确认 projects 内容。自带 compose CLI 在 `/usr/lib/docker/cli-plugins/docker-compose`(`docker compose version` 可验)。
- 迁移后它的自动更新会跟着新 pluginURL 走(若在 ca.update.applications 的列表里)。

## Unraid WebUI 弹报错 → 先 grep 文案定位是哪个插件发的(别按界面位置猜)

用户说的「在 Docker 页面提示 X」里的 X **未必是原生 Docker 页发的** —— 所有 WebUI 文案都在各插件自己的 JS/PHP 里。第一步永远是反向定位:

```bash
ssh root@192.168.50.1 'grep -rl "<报错原文里的几个词>" /usr/local/emhttp /usr/local/unraid-api 2>/dev/null'
```

命中插件的 JS 后,看 `swal({...})` 旁边的 `action:` 名 → 进该插件的 `include/Exec.php` 找 `case '<action>':` → 得到它真正读写的那个文件。**别一看到「container / docker」字样就往 docker.img、`unraid-update-status.json`、容器重建方向查** —— 那会把一个几 KB 的缓存文件问题放大成运维事故。

### compose.manager「Container metadata unavailable / Syntax error. Existing metadata has been retained…」

- 来源 = **compose.manager 插件**(Docker 区里的 Compose 栈管理页)的 `loadPersistentContainerCache()`;缓存文件 `/boot/config/plugins/compose.manager/containers.cache.json`(`Defines.php` 的 `COMPOSE_CONTAINER_CACHE_FILE`)。它只是 UI 元数据(图标 / 状态 / `hasUpdate` 证据),**丢了不影响任何容器运行**。
- 根因签名:无文件锁的旧版在并发写(多标签、页面重载时的自动检查)下把两份 JSON 交错写进同一文件 → 出现 `}"database": {` 这种「两个项目边界挤在一行」,`json_decode` 报 `Syntax error`。新版加了 `flock` + `begin()/merge()` 每项目 32 位 generation token,正是根治此症;报这个错时先看 `/var/log/plugins/compose.manager.plg` 的 `version` 是否已升级,别急着改代码。
- 修法(等价界面上的「清除更新缓存」,无损):先按时间戳备份,再写合法空 v1 缓存,让页面下次加载从 `docker inspect` 重灌:
  ```bash
  cd /boot/config/plugins/compose.manager
  cp -p containers.cache.json containers.cache.json.corrupt-$(date +%Y%m%d-%H%M)
  php -r 'file_put_contents("containers.cache.json", json_encode(["version"=>1,"projects"=>(object)[],"owners"=>(object)[]], JSON_PRETTY_PRINT|JSON_UNESCAPED_SLASHES)."\n");'
  ```
- 验收用**插件自己的读函数**,比「文件能解码」强得多:
  ```bash
  cd /usr/local/emhttp/plugins/compose.manager/include
  php -r 'require "Defines.php"; foreach (["ContainerInfo.php","ContainerMetadataCache.php"] as $f) if (is_file($f)) require $f; echo "READ OK projects=", count(ContainerMetadataCache::read()), "\n";'
  ```
- **别把这种拼接损坏当成 U 盘坏了**:判据 = `dmesg | grep -iE "fsck.fat|sda1"`(开机 fsck 无报错)+ `df -h /boot`(有空间)+ 在目录里 `touch` 写测试成功 → FAT 正常,只是那一个文件被并发写坏。别顺手去 chkdsk / 换 U 盘。
- **往 /boot 写 JSON 的姿势**:Unraid 无 python3;`ssh 'printf "{\n ...}" > f'` 里的 `\n` 常常原样落盘,写出非法 JSON —— 反而让「文件坏了」的诊断自我实现。一律用 `php -r 'file_put_contents(..., json_encode(...))'` 写,写完立刻 `php -r 'json_decode(file_get_contents(...)); echo json_last_error_msg();'` 验(它会明确报 `Syntax error`)。
- 修完只需让用户**刷新 Compose 页面**(不用重启插件、不用重启容器):页面加载时会重新灌满元数据。告知用户时明确说「栈/容器完全没动过」,这是他最关心的点。

## WTR PRO BIOS 刷写与改写实战铁律（2026-10 实测）

- **外设连接**：**压根用不到插鼠标，只插一个 USB 键盘即可**。UEFI Shell 全自动跑脚本，BIOS 界面纯靠方向键 + Enter + Esc + F4，千万别让用户多事翻找/插拔鼠标。
- **菜单裁剪坑**：天钡（AOOSTAR）工控 AMI BIOS 在 UI 呈现层**直接隐藏了 `Zen Common Options`**（只留了 `NBIO Common Options` 供改 IOMMU 和核显显存）。在 BIOS 里找不到 `Zen Common Options` 或 `Power Supply Idle Control` 属正常现象；必须依靠 Unraid 内核启动参数 `processor.max_cstate=1` 强制在驱动层切除 C2/C3 深睡，效果与 BIOS 禁用完全等价。
- **核心保留配置**：刷完/改完 BIOS 只需核对两项：
  1. `Advanced` → `AMD CBS` → `NBIO Common Options` → `IOMMU` 设为 **`Enabled`**（保证软路由网卡直通）。
  2. `Advanced` → `AC Failure Resume` 设为 **`Always On`**（保证停电来电自启）。

## 意外重启/死机取证 —— 先判「硬件复位 vs 软件重启」，再谈回滚版本

用户报「升级到某版本后自己重启了，以前三五个月都不重启」时，**先定性**：

- **唯一能活过崩溃的证据**是 CPU 复位原因寄存器：`dmesg | grep "Previous system reset reason"`。
  `0x08000800 … data fabric sync flood` = **硬件级复位**（AMD 互连不可纠正错误，OS 无过错、无日志）；`0x00080800 … software wrote 0x6 to reset control register 0xCF9` = 正常重启。历史若是清一色 `0x00080800`、只有最新一次是 `0x08000800`，就**不是 OS 回归**。
- **崩溃前日志默认已丢**（Unraid syslog 在 RAM）→ 第一动作永远是把 `syslog_flash="1"` 写进 `/boot/config/rsyslog.cfg` 并重启 rsyslog，验证落进 `/boot/logs/syslog`；上次崩溃的现场就靠它。旧 diagnostics 包里的 `logs/syslog-previous.txt` 可回查历史复位原因。
- **崩溃时刻**用容器日志反推（json-file 在 docker.img，跨重启保留）：最后一条 frigate 心跳 + 下一分钟缺失 = 复位窗口；新 boot 的 syslog 出现 `emhttpd: unclean shutdown detected` 即确认非正常关机。
- **`0x08000800` 不要先回滚 OS 版本**：回滚治不了 fabric 错误（官方 7.3.3 known issues 也无重启项，论坛上「升级后狂重启」的案例回滚后照样崩，真凶是节能设置）。按 C-state → NVMe APST/ASPM → 混插内存 / BIOS `Power Supply Idle Control`+`Global C-state` → memtest 的顺序缓解，缓解无效才做版本 A/B（`/boot/previous` 是上一版整包）。
- **内核侧无损缓解**（改 `/boot/syslinux/syslinux.cfg` 默认 label 的 `append` 行，先备份）：`processor.max_cstate=1 nvme_core.default_ps_max_latency_us=0 pcie_aspm=off`。⚠️ 老配置里 `acpi_enforce_resources=lax` 可能单独占一行，sed 替换 append 行后要删掉那条悬空行。**必须重启生效**。
- **重启 50.1 = 全屋断网 2–3 分钟**（iStoreOS 软路由 VM 在它上面）—— 先告知/约时间，别默不作声重启。
- 开机复位取证钩子：`scripts/boot-reset-reason.sh` 放 `/boot/custom/scripts/`，在 `/boot/config/go` 里 `bash ... &`，每次开机追加到 `/boot/logs/reset-history.log`。

全流程（寄存器判读表、syslog 镜像命令行配方、缓解参数表、BIOS/memtest/AGESA 顺序、论坛结论）：`references/unexpected-reboot-forensics.md`。

### 日报说「宿主重启过」——先读 "何时重启"，再定性

巡检脚本靠 uptime 回退发现重启，**最多滞后一整个检查周期**，所以消息里的「时间」是**检查时刻**，
不是重启时刻（实例：宿主 11-12 11:26 重启，11-13 08:05 的日报才发现）。

- 巡检脚本必须把**事件自己的时刻**（远端 `who -b` 的引导时间）和复位原因原句抄进正文 ——
  只报「重启过」不报「何时重启」，用户和你都会读成「刚刚发生」。
- `0x00080800 … software wrote 0x6 to 0xCF9` = **计划内/软件发起的 reboot**，处置只有两步：
  查明谁在何时为何重启（`/boot/logs/syslog-previous` 里的 `webgui: Successful login` +
  `plugin-manager: … unRAIDServer` 安装行 + `shutting down for system reboot`），再确认服务全回归
  （`virsh list --all` / 容器数 / 关键端口 / `/proc/mdstat`，别只看 `docker ps`）。
- ⚠️ 复跑这类自带发送逻辑的巡检脚本 = **真的会给用户发一条消息**；状态文件指到 `/tmp`，并事后如实告知测试数据的性质。

完整的 5 分钟取证链（三条 grep、OS 更新型重启的五步证据形状、优雅关机判据、回归清单）：
见 `references/unexpected-reboot-forensics.md` §7。

## Agent2API(Unraid Docker)部署 + loopback OAuth 坑(2026-11-11 实测)

- **部署形态**: 镜像 `aimodcc/agent2api:latest`(3.4.2, 122MB), 单容器; **3065 同时是管理面板(`/`)与 OpenAI 兼容网关(`/v1`)**; 全部状态(SQLite/配置/日志)在 `/data` → bind `/mnt/user/appdata/agent2api`; 验收 `curl http://127.0.0.1:3065/health` → `{"status":"ok"}`; 空闲约 47MB 内存。容器以 **root** 跑(`id` 验过),不存在 uid 属主坑。
- **Google 系 provider(Antigravity 等)的网页登录在 Docker 形态下必挂**: plugin 启动登录时日志写 `Antigravity OAuth 回调已监听 127.0.0.1:<随机端口>/oauth-callback`,而这个监听在**容器内的回环**上;用户在 PC 浏览器完成 Google 同意后被跳回 `http://127.0.0.1:<port>/oauth-callback?...`,浏览器把 127.0.0.1 解释成**自己的电脑** → 页面打不开、登录任务空等到超时。用户看到的就是一条“打不开的回调链接”。
- **解法(已跑通,不用改部署也不用桌面版)**: 把浏览器最终那条完整 URL 交给**容器内**的 curl 走一遍。现成助手 `D:\hermes-test\bin\a2a-callback.sh '<URL>'`(base64 → scp 到 NAS → `docker exec agent2api curl "$URL"`),成功后容器日志出现 `[Plugin] [Antigravity] ✅ 网页登录换取凭证成功（email …, project …）` + `[Login] antigravity 登录完成，账号已加入列表`;回调页统一回 `Login successful`。
- **判据/坑**: ① 端口每次不同(实测 34551、37561),必须从 `docker logs` 的“回调已监听 127.0.0.1:<port>”那行取; ② OAuth code 一次性且约 10 分钟内有效——用户贴过来就立即重放,别排队; ③ 监听只在发起登录后存活一段时间,超时后要重新在面板发起登录; ④ 这类 URL 含一次性授权码,属凭证,别往公开渠道贴。
- **不走 loopback 的 provider 在 Docker 下直接可用**: 如 WorkBuddy 国内版(轮询型网页登录)实测一次成功,无需任何手工步骤。
- 日志里刷 `[Update] Clash 出口不可用…(未找到 Clash Verge 配置)，仅用直连` 是它找本机 Clash 配置失败后的直连回退,实测约 12 行/分、日志 28K,无害;json 日志已按 50m×1 轮转。

### AnGe-Panel 升级（Docker 形态：保 `/data` 即无损）

官方口径（release note 每版都重述）：Docker 用户**拉最新镜像、保留 `/data`** 即无损升级；只有 Linux/OpenWrt 装法才有一键原地热升级。

```bash
# 1) 先判有没有新版（两步都要）
curl -s https://api.github.com/repos/liandu2024/AnGe-Panel/releases/latest | grep '"tag_name"'
TOKEN=$(curl -s "https://ghcr.io/token?scope=repository:liandu2024/ange-panel:pull" | sed -nE 's/.*"token":"([^"]+)".*/\1/p')
curl -s -H "Authorization: Bearer $TOKEN" -H 'Accept: application/vnd.oci.image.index.v1+json' -D- \
  https://ghcr.io/v2/liandu2024/ange-panel/manifests/latest -o /dev/null | grep -i docker-content-digest
docker image inspect ghcr.io/liandu2024/ange-panel:latest --format '{{index .RepoDigests 0}}'   # 与上面不等 = 有新镜像
# 2) 后台拉（几秒~1 分钟；日志每层 pull complete 才打一行）
nohup docker pull ghcr.io/liandu2024/ange-panel:latest > /tmp/ange-pull.log 2>&1 &
# 3) 停 → 备份 → 旧容器改名留回滚 → 用同参数重建
docker stop ange-panel
tar -czf /mnt/user/appdata/ange-panel-backups/ange-panel-data-<旧版本>-$(date +%Y%m%d-%H%M).tar.gz -C /mnt/user/appdata ange-panel
docker rename ange-panel ange-panel-prev-$(date +%Y%m%d)
docker run -d --name ange-panel --restart unless-stopped -p 3005:3005 -v /mnt/user/appdata/ange-panel:/data ghcr.io/liandu2024/ange-panel:latest
```

验收（四条都要，别只看 `docker ps`）：
- `docker logs ange-panel | head` 的 ASCII banner 打 **`Version: 2.52`** —— 版本号就在启动日志里，比翻 UI 快；
- `curl -o /dev/null -w '%{http_code}' http://127.0.0.1:3005/` = 200，且首页里 `/assets/index-<hash>.js` 的 hash 变了 = 前端真的换了；
- `curl -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:3005/api/login` 返回 `{"code":-1,"msg":"[ Username为必填字段 …"}` = 后端路由与参数校验活着（她的 API 前缀只有 `/api/login`、`/api/logout` 是明写的，别去猜 `/api/version`，全 404）；
- `docker restart ange-panel` 一次，banner 仍是新版本 + `/data/database/database.db*` 的 mtime 前进 = 软链与持久化都正常。

坑：
- **「系统设置 / 关于 → 检查新版本」在 Docker 形态下只会“检查”，不会升级**：前端文案就是 `dockerUpdateHint: 当前环境不支持在线自动更新，请前往发布页或使用容器镜像升级`（英文版 `In-place auto-update is only supported on native Linux / OpenWrt deployments.`）。一键热升级只存在于 Linux 原生二进制 / OpenWrt 装法（换掉自己的可执行文件再重启）；Docker 里二进制在只读镜像层、版本由镜像 tag 决定，升级必须换镜像。用户问“为什么我没有一键升级”先答这条。
- **Docker 侧的一键方案 = User Scripts 脚本 `ange-panel update`**（本地源 `D:\hermes-test\bin\ange-panel-update.sh`，部署到 `/boot/config/plugins/user.scripts/scripts/ange-panel update/script`）：先比 `docker-content-digest`（一致就 `已是最新镜像` 直接 exit 0）→ `docker pull` 三连重试 → tar 备份到 `/mnt/user/appdata/ange-panel-backups` → 旧容器改名 `prev-<ts>` 留回滚面 → `docker run` 重建（同参：`-p 3005:3005 -v /mnt/user/appdata/ange-panel:/data --restart unless-stopped`）→ 60s 内 HTTP 200 验收 → 失败则删新容器、旧容器改名回来、启动并再验一次；`--force` 跳过 digest 比对强制重建（演练用）。三条路径都已实测（no-op / 正常 2.52→2.53 / 用 `PATH` 里 `docker run` 返回 1 的桩注入故障 → 回滚后 HTTP 200、数据未动）。
- **不要只看 GitHub releases 判有没有新版**：实测 2026-12-12 一天内连发 v2.52/v2.53，本地标签仍写着旧版也照样能拉到新的;唯一可信的是“远端 manifest digest vs 本地镜像 `RepoDigests`”，且 GHCR 要先取 token（头 `docker-content-digest` 才是权威，body 哈希不可直接比）。
- **GHCR 匿名 `curl .../manifests/latest` 返回 401 是正常的**，要先取 token；否则会误判「镜像仓库不通」。
- 镜像**不写** `org.opencontainers.image.version` 标签，`docker image inspect` 里该字段为空 —— 别据此判「拉错镜像」，用 `.Created` + `.RepoDigests` 为准。
- 数据目录只挂 `/data` 一个 bind，容器内其它路径都是软链，重建容器不需要额外挂载；`dataDir=/app` 那行日志是软链后的视角，不是数据落在容器层。
- 旧容器与旧镜像（dangling）先留着当回滚面，清理要单独问；`/var/lib/docker/unraid-autostart` 只加新名字 `ange-panel`（旧名带 -prev 别加，否则开机抢 3005 端口）。

## References

- `references/cpu-heat-diagnosis.md` — CPU/风扇高温全记录:hwmon 映射与 80°C 归因、qemu 热点判归属、pwm2/fan2 实测表、自建 CPU 风扇曲线接管;**夜间/持续高温归因手法**(对齐 `/var/log/cpu-fan-curve.log` 与作业时间轴、先量基线、查对方机器的关机习惯、**短作业的长热尾巴 + 候选作业清单:1 分钟粒度找上升沿,别只看正在修的那个作业**)。
- `references/immich-update-script.md` — Immich updater: both GitHub-API tag-parse failure shapes + the shape-independent extraction, registry-429 pull retry (Bug 3) + digest-pinned-image lookup, the stub-docker sandbox deploy ritual **with counter-based failure injection**, half-applied-run recovery (files new / containers old), and the pre-migration `pg_dumpall` safety net.
- `references/immich-storage-layout.md` — Immich 存储布局判读:Storage Template 默认关闭 → `upload/` UUID 平铺 vs `library/<年>/…`;用 DB `originalPath` 前缀计数定"哪份是活的"(0 行 = 孤儿树)、sha256 证明重复、psql-over-ssh 的美元引用坑、开模板 + 跑迁移任务让 SMB 按年月可浏览、孤儿树 mv 式清理协议。
- `references/cache-and-cloud-backup.md` — dated cache/VM/docker inventory + R2 sizing math (2026-08-05).
- `references/wtr-pro-hardware.md` — WTR PRO motherboard/slot/disk inventory, no-parity finding, important-data tiers, SMART health sweep (2026-08-05).
- `references/rclone-gdrive-headless-oauth.md` — headless Google Drive OAuth on the server (5TB account), full interactive transcript + session state (2026-08-06).
- `references/automated-vm-backup-cron.md` — self-contained Hermes cronjob prompt + pre-flight checklist for the shutdown-window consistency backup (2026-08-06).
- `references/openwrt-config-extraction.md` — iStoreOS vdisk config extraction recipe + LuCI 2 (js) API auth dead-end transcript (2026-08-06).
- `references/vm-hung-diagnosis.md` — "VM running but unreachable" diagnostic ladder: ip neigh FAILED vs arp -n stale, port-timeout-vs-refused baseline, domstats CPU-advance test, destroy+start fix (2026-08-07).
- `references/haos-vm-image-mismatch.md` — HAOS VM "virtualized OS image is incorrect" warning: image-family cheat-sheet (generic vs ova), Unraid qcow2-overlay trap, release-asset check, official reinstall fix, HA docs raw-markdown fetch trick (2026-08-13).
- `references/passwall-domestic-latency.md` — "国内 ping 高"排查全记录：SSH 64891 访问、sing-box 运行态、nft 分流集合（psw_chn/psw_chn_static）、tcpdump 直连vs代理判读、/dev/tcp 计时陷阱 (2026-08-14)。
- `references/appdata-backup-source-cache-vs-user.md` — 备份源陷阱: `/mnt/cache` 缓存视图 vs `/mnt/user` 合并视图;2026-09-01 误判"陈旧文件"差点误删 481 个有效备份的完整链条、真实 appdata 构成(147G/40+容器)、隔离区三步清理法、待决策事项。
- `references/user-scripts-inventory.md` — user scripts 盘点/清理手册: 目录与 schedule.json 结构、2026-09-09 六个脚本逐个判定、mv 式可回滚清理法、悬挂条目/悬空镜像/明文凭据三坑。
- `references/rclone-backup-verify-and-cleanup.md` — rclone 备份三件事: 会让 rclone **永久挂起**的源类型(FIFO 命名管道等)与排除参数、逐文件校验"是否真同步"的方法、`.partial`/`.tmp-dl` 残留的删除前置校验 + 清单留证 + 释放量核对流程。
- `references/ha-dashboard-file-ops.md` — HA 仪表盘/卡片运维: 匿名 SMB 入口与备份纪律、YAML 模式三个坑 + include 缓存、**storage 模式走 `lovelace/config/save`**、**破损卡片三查(底图 `/local/`→`/config/www/` 映射 / 实体存在性 / 落点叠图)**、验收清单(WS 解析/字节对比/PIL 预览)+ 「用户想自己拖位置」的本地拖拽编辑器实现与 yaml 解析坑。
- `references/new-docker-app-install.md` — 从上游镜像装新应用的落地脚手架:摸底命令、后台拉取与存活判据、Unraid 模板 XML 骨架(端口/路径/设备/变量 + ExtraParams)、自启文件、应用自带 doctor/scan 验收阶梯、媒体库"数据库前缀 ↔ 容器挂载"两表映射实例、SMB 投片目录。
- `references/plugin-inventory-and-removal.md` — Unraid 插件户:本机判决表(必须留 / 可删 / 已迁移 + 复核依据)、卸载后验证清单与"要不要重启"判据、判硬件驱动插件有没有用(modprobe + hwmon + md5)、只读挂 bzmodules/bzfirmware 对比原厂的姿势与三个假阴性(未压缩 cpio、链式 cpio 早停、find maxdepth 截断)。
- `references/unexpected-reboot-forensics.md` — 意外重启取证:AMD `S5_RESET_STATUS` 判 `0x08000800`(data fabric sync flood=硬件级复位) vs `0x00080800`(软复位)、syslog 镜像命令行配方、`processor.max_cstate=1`/NVMe APST/ASPM 三个缓解参数、混插内存与 BIOS/memtest/AGESA 处置顺序、为什么不要先回滚版本;**§7 = 日报说「宿主重启过」时的 5 分钟定性(事件时刻 vs 检查时刻、`/boot/logs/syslog-previous` 取证链、OS 更新型重启的五步证据形状、优雅关机判据、回归清单)**。
