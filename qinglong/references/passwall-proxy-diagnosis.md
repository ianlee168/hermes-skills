# 判断容器流量是否真走代理 + PassWall 域名强制直连

触发场景: 青龙/内网容器访问国内服务(京东签到等)被风控,怀疑代理出口漂移或被劫持。Unraid 默认网关是软路由(50.5),容器所有出网流量都过 PassWall。**先诊断再下结论,别急着让用户重抓 cookie。**

## 判断「流量是否真走代理」

DNS 解析出国内 IP 不代表连接直连(透明代理可劫持)。用 IP 回显服务对比出口:

- 国内服务回显 `curl -s https://myip.ipip.net` → 显示真实出口(如"当前 IP:123.114.x.x 来自于:中国 北京 联通")= 直连
- 国外服务回显 `curl -s https://api.ip.sb/ip`(或 ipinfo.io/ip)→ 显示代理节点 IP(如韩国 Oracle)
- **两个结果不同 = 分流正常**(国内直连/国外代理);两个都海外 = 走了代理
- 延迟佐证: 国内 API ~0.03-0.05s、google ~0.5s+ = 分流正常
- 别用 ip.cn 等查 IP 的站(被墙 302);myip.ipip.net / api.ip.sb 可用

结论意义: 分流正常但 cookie 仍被作废 → 根因是调试代理期间短暂全局/换节点留下的**风控标记**(IP 漂移历史),不是当前流量问题;等 24-48h 让标记消退,别反复重抓(越抓越可疑,会升级到面部识别验证)。

## PassWall 域名强制直连(保险:调试代理开全局/换节点时不误伤国内域名)

日常规则模式(chnroute + Direct 规则含 geosite:cn)本来就国内直连;强直连是额外保险。SSH: 50.5 dropbear 端口 64891 root。

```bash
cp /etc/config/passwall /etc/config/passwall.bak-$(date +%Y%m%d_%H%M%S)   # 先备份
uci show passwall | grep -E '=shunt_rules|domain_list|ip_list'             # 找规则名(如 passwall.Direct / passwall.Proxy)
# 逐条追加,别整块重写多行值(嵌套 ssh/引号/awk 必炸);add_list 最稳:
while IFS= read -r line; do
  case "$line" in ''|\#*) continue;; esac
  uci add_list passwall.Direct.domain_list="$line"
done < /tmp/domains.txt
uci commit passwall
/etc/init.d/passwall restart     # 必须重启,sing-box 重新生成 acl 才生效
pgrep -af "sing-box|chinadns"    # 验证核心进程起来了
```

- 条目格式: `domain:jd.com`(后缀匹配通吃子域)、`geosite:jd`(规则库分类)
- 京东全家桶清单: jd.com jd.hk 360buyimg.com 360buy.com jdpay.com jcloud.com jdcloud.com jdglobal.com joybuy.com jingxi.com jdjinxikeji.com 3.cn jd.com.cn + geosite:jd
- 重启只重建代理规则,内网连接瞬断即恢复,不影响其他容器

## 关键: 两套完全不同的「直连」机制,别搞混

PassWall 里叫「直连」的地方有两个,写入的存储和生效链路都不同:

| 入口 | 落盘位置 | 生效方式 |
|---|---|---|
| 分流规则 `Direct.domain_list` (uci) | `/etc/config/passwall` | 只在 shunt 模式/分流模式下编译进 sing-box |
| 规则列表「直连域名」/ 强制直连 | **`/etc/passwall/rules/direct_host`**(纯文本一行一个) | chinadns-ng 的 `group directlist` → 解析结果 IP 进 nft 集合 `psw_white` → nft `ip daddr @psw_white return`(不重定向,直连 WAN) |

- `/usr/share/passwall/rules/*.host` 是**软件包自带默认**(升级会覆盖);用户条目在 `/etc/passwall/rules/`。两者合并成 `/tmp/etc/passwall_tmp/user_rules/{direct,proxy}_host` 才是实际生效的清单 —— 只改 `/usr/share` 那份等于没改。
- `proxy_host`(强制代理)`group proxylist` 在 chinadns_ng.conf 里排在 `directlist` **前面** → 同一域名两处都有时**代理赢**。排查“加了直连却没用”先 grep `^域名$` 两个文件。
- 改完必须 `/etc/init.d/passwall restart`(nohup 起,防 SSH 断),重启后再 grep `/tmp/etc/passwall_tmp/user_rules/direct_host` 确认合并进去了。

## 权威验证: 看内核集合归属,不看出口 IP

用 `ipinfo.io`/`api.ip.sb` 测出来是节点 IP 只能说明**那些测试域名**走了代理,推不出目标域名走哪。正确做法是查解析结果的 IP 落在哪个 nft 集合:

```bash
# 在 50.5 上,对目标域名逐条判定
for d in login.live.com github.com www.baidu.com; do
  ips=$(nslookup $d 127.0.0.1 2>/dev/null | sed -n 's/^Address: \([0-9.]*\)$/\1/p' | head -3)
  tag="默认(代理)"
  for ip in $ips; do
    if nft get element inet passwall psw_black { $ip } >/dev/null 2>&1; then tag="代理"; break
    elif nft get element inet passwall psw_white { $ip } >/dev/null 2>&1; then tag="直连"; fi
  done
  printf "%-24s %-28s %s\n" "$d" "$(echo $ips|cut -c1-26)" "$tag"
done
```

- `psw_white`=强制直连(return,不重定向), `psw_black`=强制代理, `psw_chn`=chnlist 国内 IP(直连), `psw_gfw`=gfwlist, 其余没标签 = 默认按 `tcp_proxy_mode='proxy'` 走节点。
- 一定要带一个对照域名(如 github.com 必须显示“代理”)——否则判断逻辑本身可能就是坏的。
- 微软登录链路要一起覆盖: `microsoft.com` 不含 `microsoftonline.com`/`msftauth.net`/`msauth.net`/`aadcdn.*`/`msn.com`。漏了 aadcdn，登录页静态资源仍从代理节点(韩国)出去。

## 别被 Open-Box 面板骗了

同一台 50.5 上还装 Open-Box(`https://192.168.50.5:2026`),它有 `Microsoft → 直连` 这类分流组(存 `openbox.sqlite` 的 `openbox/selections`)。但该机透明代理归 **PassWall**,Open-Box 的 mihomo 内核没跑(仅面板在跑)→ 在 Open-Box 里改分流**零效果**。先 `ps w | grep '[o]penbox'` 确认内核是否活着,再判断谁的修改该生效。
