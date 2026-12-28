# 固定公网地址：Cloudflare Named Tunnel + 自有域名（V3.9 · 2026-12-28）

> 目标：把临时地址 `https://xxxx.trycloudflare.com`（重启隧道/电脑后会变）换成永久固定的
> `https://quantai.dpdns.org`（示例；以你实际注册的域名为准）。  
> **本机已于 2026-12-28 18:52 完成切换**：固定地址 **`https://quantai.dpdns.org`**（隧道 `quantdesk`，ID `bab5a6d5-156c-445a-9a0b-10dc009ba1af`；Cloudflare zone 已 Active；旧 Quick Tunnel 已停止；`remote_url.txt` 已更新；看门狗已验证可自动拉起命名隧道且地址不变）。以下步骤保留作为记录/重装参考。

## 0. 原理（为什么需要 Cloudflare 账号和改 NS）

Cloudflare Named Tunnel 必须绑定到 **Cloudflare 托管的一个 zone（域名）**，由 Cloudflare 自动签发 HTTPS 证书并把 `https://你的域名` 路由到本机 `http://127.0.0.1:8765`。  
DigitalPlat 的免费二级域名（如 `quantai.dpdns.org`）要在 DigitalPlat 弹窗里选 **“外部名称服务器”**，把 NS1/NS2 填成 **Cloudflare 分配给你的那两个 nameserver**（不是 `ns1.digitalplat.net`）。

## 1. 先在 Cloudflare 添加域名，拿到两个 NS（关键）

1. 打开 <https://dash.cloudflare.com>，登录/注册 Cloudflare 免费账号。
2. 右上/首页 **Add a domain / 添加域**（或 “Onboard a domain”），输入你注册的完整域名：`quantai.dpdns.org`。
3. 套餐选 **Free**，继续。Cloudflare 会扫描 DNS 并显示两个 **Cloudflare nameservers**，形如：
   - `xxxx.ns.cloudflare.com`
   - `yyyy.ns.cloudflare.com`  
   （每账号/每域名不同，务必以页面显示为准；**不要填 `ns1.digitalplat.net`**。）
4. 先不要关闭 Cloudflare 页面，让 zone 处于 “Pending nameserver update”。

## 2. 回到 DigitalPlat 弹窗（你截图那个界面）完成注册

1. “委派模式”保持 **外部名称服务器**。
2. 把 **NS1 / NS2** 删掉默认的 `ns1.digitalplat.net` / `ns2.digitalplat.net`，分别填 Cloudflare 给你的两个 nameserver。
3. “选择本次注册使用哪个域名名额”保持 **免费域名名额（可用 1 个）**；如提示 **验证账户**，按页面要求完成验证。
4. 点 **注册**。若注册页要求 NS 通过检查，确保填入的是 Cloudflare 那两个 NS。
5. 等待生效：通常几分钟到数小时。可在电脑上检查：
   ```powershell
   nslookup -type=NS quantai.dpdns.org
   ```
   返回的 NS 应是 Cloudflare 的两个 nameserver；同时 Cloudflare 域名概览应显示 **Active**。  
   （NS 未生效前，先不要执行第 3 步的 tunnel 绑定。）

## 3. 切换到 Named Tunnel（本机执行；授权一次）

前提：Cloudflare 显示 Active，且你已在这台电脑浏览器登录了该 Cloudflare 账号。

在项目根目录运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_named_tunnel.ps1 -Hostname quantai.dpdns.org
```

脚本会：
1. 检查本机后端在线；
2. 运行 `cloudflared tunnel login`，**浏览器会弹出 Cloudflare 授权页**：登录并选择 `quantai.dpdns.org` → 点 **Authorize**（只需这一次）；
3. 创建（或复用）命名隧道 `quantdesk`，并把凭据复制到纯英文路径 `C:\Users\Public\QuantDesk\cloudflared-named.json`；
4. 写入 `C:\Users\Public\QuantDesk\cloudflared-named.yml`（`quantai.dpdns.org → http://127.0.0.1:8765`）；
5. 执行 `cloudflared tunnel route dns -f quantdesk quantai.dpdns.org` 创建 CNAME；
6. 停掉旧的 Quick Tunnel/监控窗口（**保留后端**）；
7. 后台启动命名隧道并验证 `https://quantai.dpdns.org/api/health`；
8. 更新 `data\quant\remote_url.txt` / `remote_provider.txt`，重启看门狗（守护后端 + 命名隧道）。

> 如授权页没弹出：看终端里打印的链接，复制到浏览器；或先手动运行 `C:\Users\Public\QuantDesk\cloudflared.exe tunnel login`，选好 zone 后重跑脚本（可加 `-SkipLogin`）。

## 4. 切换后的手机/浏览器

- 固定地址：`https://quantai.dpdns.org`（或你选的 `quant.quantai.dpdns.org`；本脚本只绑定传入的 `-Hostname`）。
- 在 App “服务器连接 / 访问口令”里把地址改为该固定地址，**访问口令留空**（当前口令层已关闭，仍须账号登录）；保存并重新连接。
- 以后改版只需：
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\update_backend.ps1 -NoToken
  ```
  只重启后端，不碰命名隧道，**域名永不变**。
- 看门狗 `watch_backend.ps1` 会自动识别 `cloudflared-named.yml`：命名隧道掉线时用相同配置自动拉起（固定 URL 不变）；后端掉线也会自动重启。
- **不要**再运行 `start-quantdesk-remote.cmd`（它仍会启动随机 Quick Tunnel）。

## 5. 开机自启（可选，建议）

命名隧道/看门狗进程在电脑重启后不会自动恢复。可选其一：
- 把 `C:\Users\Public\QuantDesk\cloudflared.exe tunnel --config C:\Users\Public\QuantDesk\cloudflared-named.yml run quantdesk` 做成计划任务/启动快捷方式；
- 或电脑启动后运行一次 `scripts\setup_named_tunnel.ps1 -SkipLogin`（复用已有隧道与配置，不需要再登录/改 DNS；若后端未启动，先 `scripts\update_backend.ps1 -NoToken -SkipCopy`）。
- 更省事：`shell:startup` 放入一个快捷方式，登录后自动执行上述脚本。需要我配置计划任务/开机启动，完成第 3 步后告诉我。

## 6. 常见问题

- **Cloudflare 一直 Pending**：DigitalPlat 侧 NS 还没改对/未生效；用 `nslookup -type=NS quantai.dpdns.org` 核对是否为 Cloudflare 两个 NS。若 DigitalPlat 免费域名不允许外部 NS，改用 Cloudflare 提供的其他免费域名/自有域名（或 Tailscale Funnel）。
- **`cloudflared tunnel login` 提示没有 zone**：先确认 Cloudflare 账号里已添加该域名；授权时选对账号。
- **`route dns` 失败**：zone 尚未 Active 或域名填错；等 Active 后重跑脚本（`-SkipLogin`）。
- **手机仍连旧地址**：到 App “服务器连接”改为 `https://quantai.dpdns.org`；旧 Quick Tunnel 已停用。
- **需要保留口令层**：改版时用 `scripts\update_backend.ps1 -UseToken`；当前按你的要求已临时关闭口令（`no_access_token.flag`），恢复后记得告知使用者口令。
- 回退到 Quick Tunnel：删除 `cloudflared-named.yml` 后运行 `start-quantdesk-remote.cmd`（会得到新的随机地址）。

## 7. 当前相关文件

- `scripts\setup_named_tunnel.ps1`（本流程自动化）
- `scripts\update_backend.ps1`（只更新后端、保留当前隧道/URL）
- `scripts\watch_backend.ps1`（后端 + 命名隧道看门狗）
- `C:\Users\Public\QuantDesk\cloudflared-named.yml`（切换后生成）
- `C:\Users\Public\QuantDesk\data\quant\remote_url.txt`（切换后写入固定地址）
