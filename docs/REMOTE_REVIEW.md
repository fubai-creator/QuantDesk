# 公网远程访问（零成本隧道）+ 每日复盘/偏差预警/防守模式（V3.3起，V3.6沿用）

## 一、公网远程访问（本机后端 + Cloudflare → LocalTunnel → Serveo 自动回退隧道）

### 1. 怎么用
1. 电脑保持开机、联网；项目目录双击 **`start-quantdesk-remote.cmd`**（内部调用 `scripts\start_remote.ps1`）。
2. 脚本会：复制最新 `dist\QuantDesk.exe` 到 `C:\Users\Public\QuantDesk\`，启动带**访问口令保护**的本机后端 → 优先启动 Cloudflare Quick Tunnel（`--protocol http2`），不可用（如429限流）时自动切换 LocalTunnel（支持大响应），最后再用 Serveo 兜底；从日志解析当前公网地址（`https://<随机>.trycloudflare.com` 或 `https://*.loca.lt`）→ 自动在本机浏览器打开 `http://127.0.0.1:8765/?token=<口令>`（本机首次免手动输入，口令自动存localStorage）。
3. 窗口显示三样东西：**公网地址**、**访问口令**、**本机打开地址**。手机（任意4G/5G/其他Wi-Fi）打开已安装的APK → 首次“服务器连接”：
   - 服务器地址：`https://<随机>.trycloudflare.com`（不要带 `/api` 或多余路径）；
   - 访问口令：窗口显示的随机口令；
   - 点“测试并连接/保存并重新连接”。成功后同一台手机以后自动带口令连接；更换隧道地址只需在服务器对话框改地址（口令可不变，若 `access_token.txt` 未删）。
4. 电脑端想手动打开浏览器时：用窗口里的 `http://127.0.0.1:8765/?token=<口令>`；若直接打开 `http://127.0.0.1:8765/` 会弹“服务器连接”要求口令，这是保护生效。
5. 停止：在远程窗口按 `Ctrl+C` 或关闭窗口 → 脚本 finally 停掉 cloudflared 与后端；公网立即不可访问（`remote_url.txt` 也会删除）。再次启动会生成新的公网地址（Quick Tunnel无固定域名保证）。

### 2. 安全设计（因为是公网）
- **访问口令**：`start_remote.ps1` 读取/生成 `C:\Users\Public\QuantDesk\access_token.txt`（32位随机hex，持久；设置环境变量 `QUANTDESK_ACCESS_TOKEN` 可覆盖）。公网模式启动时注入 `QUANTDESK_ACCESS_TOKEN`；FastAPI中间件要求所有 `/api/*`（除CORS预检OPTIONS）带 `Authorization: Bearer <口令>` 或 `X-QuantDesk-Token`，否则401；比较使用`hmac.compare_digest`。静态壳`/`与`/assets`可公开加载（不含数据），API数据、AI、交易设置、导出、复盘均被保护。
- **前端**：从URL `?token=` 或 localStorage 读口令，存入后从地址栏移除token；`api()`、AI SSE、条件单导出、服务器健康测试均带header；口令错误/缺失时弹出服务器连接提示；保存地址/口令到本机localStorage；`serverResetBtn`会清空两者。
- **CORS**：允许 `Authorization`、`X-QuantDesk-Token`；origin仍仅 Capacitor壳`http://localhost`/`https://localhost`/127.0.0.1，不允许任意网页跨站读API；但公网带口令仍可被知道口令的人访问，**不要把口令/地址发公开群**。
- **不保存同花顺/券商凭据**；不暴露QMT真实账户（本机未连接），仍只读/模拟研究；如需进一步加固可在下一轮加Cloudflare Access/Tailscale或账号登录。
- 日志：`C:\Users\Public\QuantDesk\data\quant\logs\remote-server.*.log`、`tunnel.*.log`；错误时脚本会pause显示。

### 3. 实测结果与限制（2026-12-27）
- cloudflared 2026.12.2 下载到 `.toolchains\cloudflared\cloudflared.exe`（53.4MB；脚本找不到时会从Cloudflare官方GitHub下载）。
- **默认QUIC模式在本机代理/TUN环境下曾一次性`failed to request quick Tunnel: EOF`；强制`--protocol http2`后稳定注册成功**（脚本已固定`--protocol http2`）。
- 测试隧道：cloudflared日志显示`Registered tunnel connection ... protocol=http2`；生成 `https://<随机>.trycloudflare.com`；通过外部抓取服务 `r.jina.ai` 访问该公网 `/api/health` 返回我们后端的**401“需要访问口令”**，证明公网路由与口令保护生效；本机 `127.0.0.1` 无口令401、带口令200，错误口令401，CORS预检200。
- **本机特殊网络**：本机DNS把 `*.trycloudflare.com` 解析到 `198.18.x.x`（本机代理/TUN的fake-IP），在电脑上直接访问该公网域名出现TLS握手失败；这是本机代理环境问题，不代表公网不可达（r.jina.ai外部验证已返回后端响应）。脚本会显示“本机边缘自检=失败但隧道已注册”，请用手机4G/5G实测公网地址。若你手机也走同一代理导致打不开，请关闭手机代理或改用后续固定域名/云主机。
- **最终实测（V3.3打包EXE）**：同一脚本后来分到区域子域名`*.z1.trycloudflare.com`格式，解析已兼容多级子域（并排除api.trycloudflare.com文档地址），修复后本机边缘自检=True、无口令401=True、隧道已注册=True。公网URL端到端实测：无token `/api/health` 401；带token `/api/health` 200（3.3.0/schema7）；Playwright从公网URL登录→自动去掉地址栏token→页面加载5.6s→策略库/复盘2卡正常，无JS错误。
- **公网传输优化**：/api/market原始JSON约6.58MB，经隧道无压缩耗时约18.1s；加入 `GZipMiddleware` 后压缩为约0.93MB、耗时约3.5s（同一测试时刻）；策略库44.6KB约1.6s、复盘9.9KB约1.3s。该优化对4G/5G很重要。脚本仅在未压缩/慢网络下可能多等几秒。
- **仍需电脑开机、联网、脚本窗口运行**；关机/断网/休眠/退出脚本 → 公网立即断开；Quick Tunnel无SLA、地址重启变化；Cloudflare临时隧道服务条款允许其调查滥用，个人自用请勿对外分享。要真正脱离电脑，需后续 Oracle Cloud/Railway 常驻部署（路线A云主机；见CLOUD_DEPLOYMENT.md）。
- 手机APK已内置同一前端并支持公网HTTPS地址+口令；无真机测试条件，仍建议先手机浏览器打开公网地址验证，再APK连接；如手机WebView拦截混合内容/证书，优先用HTTPS隧道（本方案即HTTPS）。

### 4. 启动器并发占用修复 + 自动备用隧道（2026-12-27晚）

- **修复 `Copy-Item 文件正由另一进程使用`**：原脚本先复制EXE、后停止旧实例；旧进程锁住 `C:\Users\Public\QuantDesk\QuantDesk.exe` 导致启动失败。现改为 **第一步停止所有本次管理的QuantDesk.exe / cloudflared.exe / 远程ssh隧道进程 → 等待退出 → 带重试复制EXE/cloudflared → 启动**；旧的脚本窗口/后台测试实例都不会再锁住文件。
- **自动备用隧道**：Cloudflare Quick Tunnel近期出现 `status 429` 限流/连接不稳；脚本默认`-Provider auto`：先试Cloudflare HTTP/2（约20秒内要求拿到地址并注册/边缘可达），失败则自动切 **Serveo SSH反向隧道**（`ssh -R 80:127.0.0.1:8765 serveo.net`，约5–10秒），打印新公网地址；`-Provider serveo`/`-Provider cloudflare`可强制。
- **Serveo注意**：手机APK内置界面通过HTTPS API直连，不受影响（已实测跨域：用本地页面把API_BASE设为Serveo公网地址，`/api/health` 401/200、CORS预检与GET带`Access-Control-Allow-Origin: http://localhost`，登录、策略库、复盘全部正常）；若用**手机/电脑浏览器直接打开Serveo公网URL**，会先看到Serveo Warning页，点“Continue to Site”即可进入。Cloudflare模式下浏览器无此提示。
- **公共入口自检**：脚本打印 `公共入口可达=True/False`、`无口令被拒(401)=True`、隧道方式；`remote_url.txt`由主循环每2秒自愈重写（防旧窗口退出时竞态删除），`remote_provider.txt`记录cloudflare/serveo。
- **手机端 `Failed to fetch` 的真实原因与提示**：排查时发现旧公网地址对应隧道已断开（旧后台实例/窗口退出，Cloudflare边缘连接超时返回530），所以手机访问旧地址失败。现前端会识别网络类错误并弹出服务器连接窗口，明确提示“免费隧道重启后地址会变化/电脑远程窗口已关闭，请抄当前最新公网地址”，不再只显示笼统的`Failed to fetch`；服务器说明中“无鉴权”旧文案也已更新为“公网已启用口令保护”。
- **进一步稳定性修复（同日）**：实测Serveo会截断较大的 `/api/market`（约6.58MB/压缩0.93MB的响应只传约150KB就断），不能作为APK首选；因此备用链路改为 **LocalTunnel优先、Serveo最后兜底**。LocalTunnel实测可完整下载 `/api/market`（约5–7秒），且支持请求子域名：脚本使用 `--subdomain quantdesk-<随机前缀>`（例如 `https://quantdesk-xxxxxxxx.loca.lt`），重启后若子域名未被占用则**公网地址保持稳定**。LocalTunnel对浏览器/部分请求会弹“tunnel reminder”或返回511；前端API请求已统一附加 `bypass-tunnel-reminder: true`，后端CORS允许该请求头（`Bypass-Tunnel-Reminder`）。用本地页面模拟APK跨域（origin `http://127.0.0.1:8765`、API_BASE为LocalTunnel URL）实测：CORS预检200带`Access-Control-Allow-Origin`，整页首次加载约12.5s、25行候选、0 JS错误、策略库与复盘正常。**结论：手机用APK走LocalTunnel API不需要浏览器继续页；若用浏览器直接开公网地址遇到提醒页，按页面提示继续/输入隧道密码即可；Serveo只在LocalTunnel不可用时兜底（浏览器会出现Warning页）。**
- **使用提醒**：优先以**当前窗口**显示的地址为准（Cloudflare/Serveo重启会变；LocalTunnel通常子域名稳定，但若该子域名被占用会换）；地址也会写入 `C:\Users\Public\QuantDesk\data\quant\remote_url.txt`、提供方写入 `remote_provider.txt`；口令一般保持 `access_token.txt` 不变。手机若已保存旧地址，打开服务器连接改成最新地址（口令不变）再保存即可；若启动时发现旧地址失效，现会弹服务器窗口并提示原因。
- **V3.4实测（2026-12-27 18:0x）**：桌面EXE升级3.4.0（含V3.4手机端前端）；远程脚本新增：①LocalTunnel失败时先以“随机子域名”再试一次（旧子域名仍被占用时可恢复），仍失败才切Serveo；②主循环每2秒从`localtunnel.out.log`读取最新`https://*.loca.lt`并同步`remote_url.txt`，避免文件与实际隧道不一致。当时公网实例为稳定子域名（真实地址与口令不在仓库内硬编码，以本机远程窗口/`remote_url.txt`/`access_token.txt`为准；重启后若子域名被旧连接占用可能短暂用随机地址）。公网无token401/带token200（3.4.0）、CORS预检200、`verify.py --url <公网> --token <口令>`全PASS；`/api/market`完整6.58MB约6.6秒；APK等价跨域加载成功（v3.4 · MOBILE READY、卡片10条/页1/3、第2页10条、无JS错误）；间隔30秒二次检查仍正常。
- **V3.5实测（2026-12-27 19:0x）**：EXE升级3.5.0（schema 8），远程启动器仍按 Cloudflare → LocalTunnel → Serveo 自动回退（本次Cloudflare地址边缘自检失败后切LocalTunnel）；本地后端3.5.0已就绪。`verify.py --url <公网> --token <口令>` 全PASS；无口令401/带口令200（3.5.0/schema 8）、CORS预检PATCH/DELETE 200、`/api/market`完整6.58MB约4.5秒；经公网创建→置顶→删除临时对话成功，清理后仍1个对话/5条消息；APK等价跨域加载（390px）23.1s首屏，底部7项导航、AI策略中枢1个对话/5条消息、docOverflow=0、无JS错误（截图70/71）。当前真实公网地址以远程窗口/`remote_url.txt`为准，口令以`access_token.txt`为准，不在仓库内硬编码。

### 5. 公网地址为什么会变 + V3.6 稳定性/账号说明（2026-12-27晚）

- **原因**：免费临时隧道没有永久固定地址。Cloudflare Quick Tunnel 每次重启随机；LocalTunnel 会优先申请固定子域名 `quantdesk-<前缀>`，但如果旧连接仍占用该名字/被限流，就会分配随机子域名；Serveo 同样随机。重启电脑、关闭远程窗口、网络波动/隧道重连，都可能导致旧地址 502；手机里保存的旧地址自然无法登录。
- **当前启动器改进**：① 启动/自动重连时优先申请固定 LocalTunnel 子域名，成功时窗口明确显示“固定地址：已获取固定子域名”，随机地址会显示“本次为随机地址”；② 重连期间不再先删除旧 `remote_url.txt`，新地址确认后覆盖并保持自愈同步；③ 启动器只应保留一个窗口——重复启动会主动停止旧实例（旧窗口的退出清理曾导致新实例被误杀、地址在短时间内连续变化）；④ 建议不要频繁重启远程窗口，若必须重启用最新窗口地址重新填写手机端。
- **永久固定地址**需要额外方案（需用户账号/授权，未擅自开通）：ngrok 免费静态域名、Cloudflare Named Tunnel + 自有域名、Tailscale Funnel、或部署到常在线云主机。详见 [ACCOUNTS_AND_ADMIN.md](ACCOUNTS_AND_ADMIN.md) 第8节。
- **V3.6账号影响**：所有非公开 `/api/*` 现在需要用户登录（`Authorization: Bearer`），管理类接口还需管理员角色；远程访问口令仍由启动器生成并显示在窗口，用于进入登录页。`scripts/verify.py` 需管理员账号：`python scripts/verify.py --url <公网> --token <口令> --username <管理员> --password <密码>`（或环境变量 `QUANTDESK_VERIFY_USER/PASSWORD`）；首次初始化管理员前会明确提示先创建管理员。
- **手机多端**：见 [ACCOUNTS_AND_ADMIN.md](ACCOUNTS_AND_ADMIN.md)；不同账号独立AI对话/参数；每台设备独立会话；管理员可在 `/admin` 查看并撤销会话。
- **V3.6跨网修复与实测（2026-12-27 21:10）**：先定位“同局域网可用、不同局域网连不上”的根因：旧逻辑在 Cloudflare 已注册但本机边缘自检失败时杀掉 Cloudflare 隧道并回退 LocalTunnel；而 LocalTunnel 会对未带专用头的外部请求返回 511 提醒页（外部抓取实测 `Tunnel website ahead`/511）。修复：Cloudflare 注册成功即保留（本机自检失败仅提示，不再回退），只有 Cloudflare 未注册/限流时才走 LocalTunnel（固定子域名优先）→ Serveo 兜底。当前实例已切为 **Cloudflare Quick Tunnel 随机临时地址**（真实地址/口令以远程窗口/`remote_url.txt`/`access_token.txt`为准，不写入仓库）；外部抓取实测根页面200、无拦截页；公网无口令401/带服务器口令200（3.6.0/schema 9）；从 `http://localhost` 模拟 Capacitor 跨域请求 `/api/auth/status` 返回200；`needs_setup=false`（用户已在局域网初始化管理员/成员共2人，原对话/参数保留）。LocalTunnel 作为备用仍可能弹提醒页/511；永久固定地址需 ngrok静态域名/Cloudflare Named Tunnel/Tailscale Funnel/云主机。
- **V3.7部署与实测（2026-12-27 23:05）**：EXE/前端 **3.7.0**、SQLite schema **10** 已覆盖部署到 `C:\Users\Public\QuantDesk`，独立远程窗口保持 Cloudflare Quick Tunnel。Public 库自动迁移：原 7 个账号、2 个对话/3 条消息与历史数据保留；迁移时最早创建的启用中管理员自动成为超级管理员；随后用 `scripts/set_super_admin.py` 将超级管理员指定为实际主用管理员（不写入仓库）；默认上限 20 用户/每账号 3 台设备（自助注册开启，可在管理后台调整）。公网实测：外部抓取根页面 **200** 且标题 `V3.7`、无 LocalTunnel 511 拦截；无口令 **401**、带服务器口令 **200（3.7.0/schema10）**；`/api/auth/status` 含 `max_users/max_sessions_per_user/registration_full`；仅带口令访问 `/api/market` 返回401 `login_required`；`/admin` 登录页可打开；CORS 预检（`http://localhost`/`capacitor://localhost`/`http://127.0.0.1:8791`）放行 GET/PATCH/DELETE 与双层请求头；公网登录页正确显示 V3.7 登录门（未提交任何生产账号密码）。**新地址已变更**（Cloudflare Quick Tunnel 重启换址），以远程窗口/`remote_url.txt`为准；手机端在“服务器连接”更新为新地址即可，口令不变。当前超级管理员为实际主用的管理员账号（已用下述脚本指定；如需再次更换，可在项目目录执行 `python scripts/set_super_admin.py --username <管理员> --data-dir C:\Users\Public\QuantDesk\data\quant`；无需停止服务，立即生效）。

## 二、每日复盘 / 偏差预警（`quantdesk/review.py`）

### 1. 为什么需要
回测/复盘假设“T日收盘出信号 → T+1开盘成交”，但实际可能出现：
- 次日**跳空高开**（追买变贵）或低开（卖出更差）；
- 次日**收盘反向**（买入后收跌/卖出后收涨）；
- 开盘**涨停买不到 / 跌停卖不出**（模拟已跳过并留回执）；
- 应回放却没有回放（待成交信号仍挂着，数据过期）；
- 实盘/影子盘**回撤/滚动跑输/连续亏损**偏离回测分布；
- 市场环境变化（等权基准跌破MA20/MA60、站上均线个股比例下降）。

### 2. 复盘流程
入口：**策略模拟 → 每日复盘 / 偏差预警**。按钮“**回放并生成今日复盘**”（`POST /api/review/run`）：先对活跃影子盘执行 `run_account`（按最新已完成交易日逐日回放；若几天没开补记），再为每个账户生成并持久化快照到SQLite `review_snapshots`；`GET /api/review`读取最新快照。每次“运行/回放模拟盘”也会自动生成一次复盘。

### 3. 复盘指标与阈值（事前固定）
| 维度 | 计算 | 触发 |
|---|---|---|
| 信号 vs 实际开盘 | `open_gap_pct=(次日开盘/信号收盘-1)*100` | 绝对跳空≥3%黄色提醒（高开追买/低开卖出偏差） |
| 信号次日收盘 | `next_close_move_pct=(次日收盘/信号收盘-1)*100`；买入有利=涨幅，卖出有利=避免跌幅 | 买入次日收跌≥2%或卖出次日收涨≥2% → 黄色提醒“次日收盘反向” |
| 涨跌停未成交 | 待成交单被跳过且原因含涨/跌停 | 提示（回测已假设不成交；对照模拟赛实际排队） |
| 应回放未回放 | 下一交易日行情已存在但仍pending | 红色预警：先回放再评估 |
| 回撤 | 当前回撤=净值/历史峰值-1；最大回撤同法；回测全期最大回撤来自strategy report | 最大回撤≥回测MDD或当前回撤≥max(35%,回测MDD) → 红色；达到回测MDD的75% → 黄色 |
| 滚动超额 | 近min(20,n-1)交易日策略收益−同窗口等权基准收益；至少10日才判断 | ≤-10pp红色；≤-5pp黄色 |
| 连续亏损 | 最近平仓交易连续亏损笔数 | ≥4笔黄色提醒（趋势策略胜率约30%~40%，连亏属正常区间，但需防情绪化加仓） |
| 近期胜率 | 最近≤10笔平仓胜率 vs 回测全期胜率 | 低于回测25pp以上且已平仓≥10笔 → 黄色 |
| 市场环境 | 116只等权指数 vs 自身MA20/MA60；站上MA20/MA60个股比例；20日涨幅中位数 | 基准<MA60 → 弱势防守提醒；<MA20但≥MA60 → 转弱/震荡提醒 |
| 防守模式 | 当前账户 `defense_mode` | 暂停/减半生效时提示；有待买信号会显示将被跳过 |
| 等待验证 | 信号尚未到下一交易日 | 提示（不误报偏差） |

### 4. 自动给出的结论与调整（不偷偷改指标）
- **状态**：`warming`观察期（净值点<10且尚无平仓，或仅提示）→ `normal`正常 → `watch`黄色提醒 → `alert`红色预警；健康分=100−红25−黄10−提示2（仅风控状态，不是收益预测）。
- **防守建议**：出现红色→建议`paused`（暂停新开仓）；出现黄色→建议`half`（新仓减半）；无触发→`normal`。界面提供三个按钮，需**你点击应用**到影子盘（`POST /api/sim/accounts/{id}/defense`）；系统不会自动按短期盈亏调指标参数。
  - `normal`：正常，新仓预算=前收权益×20%；
  - `half`：新仓预算减半（10%）；最多5只、卖出/止损规则不变；
  - `paused`：跳过所有新买入信号并在回执写明“防守模式”；已有持仓的止损/止盈/卖出照常执行。
  - 当前防守模式/原因/时间写入 `sim_accounts.params_json`，账户/复盘页面显示。
- **复盘建议**包括：严格按实际开盘/收盘重算盈亏，不用信号收盘价自欺；高开>2%不追买/限价、低开卖出偏差记录；市场弱势时减仓/暂停；连续亏损不加仓摊平；至少30笔平仓/1–3个月并经历回撤震荡后再做参数级调整；参数修改须记录假设→训练/样本外重检→前瞻小仓验证。
- **研究层候选调整（仅记录，不自动应用）**：例如跳空频繁≥2笔时建议回测“次日开盘涨幅>2%不买/跌停/低开卖出过滤”；弱势时建议回测“等权基准>MA20且市场宽度>40%才开新仓”的市场开关；需重新做训练/样本外验证后才升级为正式规则。

### 5. 当前运行状态（2026-12-27周日）
- 数据截至2026-12-25收盘；等权基准101,147>MA20 100,369>MA60 94,431，市场判定`risk_on强势/多头环境`；站上MA20个股49.1%，站上MA60 56.9%。
- 主盘H：净值点1（空仓）；6条待买信号处于“待下一交易日验证”；复盘状态`warming`，健康分98；建议正常执行。G对照盘：无信号，健康分100。
- 下一交易日（周一）15:05后点“回放并生成今日复盘”：系统将先按周一实际开盘价模拟成交，再把**周五信号收盘价 vs 周一实际开盘/收盘**填入偏差表；若高开≥3%或收盘反向≥2%、或涨停未成交，会自动进入黄色提醒并建议新仓减半；若跳空/反向持续或回撤/滚动跑输触发，则建议暂停新开仓。你可在复盘页一键应用。
- 回测/模拟/复盘均不构成收益承诺；G/H为待前瞻验证候选。

### 6. 测试
`tests/test_v33_review_auth.py`：
1. 令牌中间件：无口令401、错口令401、正确口令200、静态页可加载、`/api/network`受保护、CORS预检200。
2. 复盘/防守：合成“周五收盘10.0→周一开盘11.0涨停”场景验证被跳过、开盘跳空+10%、涨跌停标记、触发open_gap/limit_skip、建议half、复盘持久化；`paused`模式跳过新买并留明确回执；`half`模式新仓约900股（正常约1900股）；非法模式报错。
全量测试现为 **83项**（V3.5多对话20项 + V3.6账号/权限/多用户/管理端33项 + 原30项）。
