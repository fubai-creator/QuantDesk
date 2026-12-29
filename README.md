# 量策 QuantDesk V3.9.6 · 高分/候选前瞻核对 · 抓板复盘与追高护栏 · 多用户前瞻隔离 · 流畅切页与选股加速 · 股票/基金分区 · 正式 release 签名
> **QuantDesk (量策)** is a local-first A-share & on-exchange fund research terminal: multi-factor screening, deep order-flow/cost analytics, a streaming AI strategy hub with persistent multi-conversation memory, broker-native conditional-order worklists, QMT gateway, strategy backtest lab, virtual shadow portfolios, daily review, and a Capacitor Android app. Built with FastAPI + SQLite + vanilla JS; tested with pytest + Playwright.
>
> **GitHub 仓库：[fubai-creator/QuantDesk](https://github.com/fubai-creator/QuantDesk)**　｜　**运行地址：[http://127.0.0.1:8765](http://127.0.0.1:8765)**　｜　Python 3.13 / FastAPI / SQLite WAL / 原生前端 / Capacitor Android / PyInstaller
> **V3.7 新增（2026-12-27晚，针对本轮 6 项反馈）：** ① **管理后台↔客户端无缝切换**：浏览器端打开同源 `/admin`（不再拼 API 地址导致跨 origin 丢会话），进入后台/返回客户端均免重连免重登；跨标签同步登录/退出/服务器变更。② **超级管理员 + 登录数量限制**：首个账号自动为超级管理员（`is_super=true`），**不可被删除/停用/降级**；普通管理员只能管理普通成员；新增 `max_users`（默认20）与 `max_sessions_per_user`（默认3，第 N+1 台设备登录返回409），管理端“系统设置”可调。③ **K线近一年 + 可缩放**：日K由160根扩到 **300个交易日（约1年以上）**（实测 2025-09-29→2026-12-25），默认近一年，支持 3月/6月/1年/全部、双指捏合/拖动平移/滚轮/按钮缩放、全屏放大、十字光标与高清重绘。④ **Android 返回键逐级返回**：点击弹窗→关闭、抽屉→收起、策略/账户子页→上一级；一级导航模块或登录页按返回才回桌面（原生 `OnBackPressedDispatcher` 已编译进 APK）。⑤ **抽屉排版**：× 移入头部独立列，≥44px 点击区，320–430px/1440px 均不压股价。⑥ **“设置”改“我的”**：个人中心含资料/角色徽章/服务器/设备数、账号与安全/退出、设置（服务器/策略/AI模型/刷新/管理后台）、关于；普通成员隐藏管理员项。
> **V3.6 新增（2026-12-27晚，账号体系/多用户/管理端）：** ① **SQLite 账号体系（schema v9）**：注册/登录/退出、PBKDF2-SHA256 密码（24万次迭代+随机盐）、30天会话（DB只存token哈希）、登录限流、改密/我的设备/管理员重置密码、本地管理员恢复脚本；首个账号自动为管理员并**认领 V3.5 旧 AI 对话与策略参数**。② **独立用户识别**：AI对话/消息与策略参数按用户隔离（跨用户404、不复制全局AI报告）；每台手机登录都是独立会话，可在账号/管理端逐设备撤销。③ **角色权限**：普通成员可用行情/选股/深研/AI/自己的参数与只读策略库/影子盘/复盘；实盘账户、条件单、审计、模型配置、刷新、回测/模拟写操作、管理端仅管理员（中间件403 + 前端锁定/隐藏）。④ **独立管理后台 `/admin`**：概览统计、用户管理（新增/编辑/重置密码/停用/删除/撤销会话）、在线会话/设备、自助注册开关、操作日志；APK内置 `/admin.html`。⑤ **公网地址/跨网连接**：免费隧道不保证永久固定地址；启动器优先保留 Cloudflare Quick Tunnel（无外网拦截页、跨网络更可靠；本机自检失败也不会丢弃已注册隧道），Cloudflare 不可用时才回退 LocalTunnel（固定子域名优先）/Serveo；重连期间保留原URL并显示新地址；永久固定需 ngrok静态域名/Cloudflare Named Tunnel/Tailscale Funnel/云主机（见[ACCOUNTS_AND_ADMIN.md](docs/ACCOUNTS_AND_ADMIN.md)）。⑥ V3.5 的手机安全区/底部7项导航/AI多对话与V3.0–V3.5策略/影子盘/复盘全部保留。

> **V3.9.6 新增（2026-12-29 晚，针对“抓板/选股弱、高分推荐不涨、软件要能获益、界面仍卡/加载慢”）：** ① **诚实复盘 + 可核对战绩**：新增决策页“系统候选·前瞻核对”面板，同时展示当前账号的试错候选结果、**高分池每日前60的统一前瞻**、以及修复前旧记录（单列为多用户混合口径，不计入你的统计）。截至 12-29 收盘，高分池 2 个入场日 120 只：12-28 均值 **−0.31%**、12-29 **+1.41%**（综合分 Top5 **−0.34%**、Top10 +0.42%），rank IC 约 +0.14/0.00；12-29 普涨中仅比 800 只等权多约 +0.15pp → **高分 ≠ 必涨，不是涨幅预测**。系统候选旧记录 8 笔：T+1 均值 +0.51%、胜率 75%、最差 −6.90%；2 日 3 笔均值 −1.24%、胜率 33.3%；样本远不足以下结论。② **修复多用户推荐串写（P0）**：此前谁先请求就把该用户 `selected/action_plan` 写进全局 `signals/factor_snapshots`，10万/1万账户名单互相覆盖；现在 `signals` 带 `_meta(user_id/settings/settings_hash)` 按用户幂等写入，`factor_snapshots.selected` 不再写用户名单；旧混合记录只在“旧版历史记录”展示。③ **执行护栏与诚实披露**：计划卡增加“执行护栏（比评分更重要）”：高于区间上沿/高开>5%–7% → 计划作废，开盘涨停不买；“目标价”改“技术止盈参考（非预测）”；首板/短线页同样明示高开不追；策略库“已验证候选”改为“池内检验候选/非实盘保证”，并披露 116 池幸存者偏差、10万假设 vs 1万账户成本（aggressive OOS 43.61%→约17.27%）、OOS 集中度与“没有足够证据支持自动买入”。④ **前瞻闭环恢复**：后台每个已完成交易日自动推进虚拟模拟盘→生成复盘→刷新前瞻核对缓存；修复“盘前运行导致当天收盘复盘拖到次日”的 due 判断（改用 `last_signal_date/last_equity_date`）；资金流/信息时点、成本说明、高分池研究一并修正。⑤ **流畅度**：去掉整页/面板 transform 动画、只重绘当前模块、深研因子/短线/全市场表按数据签名保留 DOM、离开再回保留子页与已加载行、空闲预热、AI 历史懒加载；全市场改为 **1.58MB JSON / 307KB gzip** 紧凑数组包（旧全量 **6.37MB / 888KB gzip**），首页不再下载完整 `/api/market`。本地实测首屏 **0.35–0.51s**；切页最大帧缺口 **16–50ms**（旧 **150–211ms**）；深研因子首次同步 **37–38ms**、首屏先绘 20 行空闲补齐、**长任务 0**、再进入同步 **12ms**；PWA Service Worker 作用域修复到 `/`，紧凑池存 IndexedDB 可离线恢复。⑥ 验证：功能回归 **12/12**、V3.9.6 发布回归 **16/16**、双页横滑/懒加载 **28/28**、旧 UI **34/34**、pytest **148 passed**、公网生产核验见发布记录。完整审计与边界见 [V396_STRATEGY_AND_PERF.md](docs/V396_STRATEGY_AND_PERF.md)；发布说明见 [V396_RELEASE.md](docs/V396_RELEASE.md)。

> **V3.9.5 新增（2026-12-29 下午，针对“选股页股票和基金分开、更像原生 App、正式签名、把上次横滑优化一起更新”）：** ① **股票/基金彻底分区**：选股页顶部“股票 / 场内基金”分段切换；股票含 全部A股 / 可交易池 / 精筛60 / 策略入选（不再混入基金）；基金含 全部基金 / 模型精选20，独立标题、表头（基金模型分/主动买盘/规模/基金因子）、排序口径与页脚；切换资产自动清空旧筛选并记住各自榜单。② **原生体验**：V3.9.4 待发布的**双页跟手横滑**并入本版（当前页与目标页同时跟手、240ms 共同收尾、边界白条/看股两次守卫保持）；新增**原生式下拉刷新**（同步最新行情快照）、**再点当前底部标签平滑回顶**；选股表移动端首屏 18 行、桌面 64 行、按批加载至 200 行。③ **正式 release 签名**：APK 由独立 release keystore 签名（`CN=QuantDesk`，证书 SHA-256 `acb56644…fa3b1b`），versionCode **45**；`build_apk.ps1` 改 `assembleRelease` 并强制 `apksigner` 校验、拒绝 debug 证书。④ **签名迁移**：旧 debug 签名（≤44）无法覆盖安装 release 包，需**卸载旧版一次、手动安装 3.9.5**；服务端账号/数据不受影响，本地偏好/登录需重建。后端对旧客户端返回迁移提示而非错误更新包，不会自动下载；装好 3.9.5 后恢复应用内更新。⑤ 验证：新功能 **12/12**、双页横滑 **28/28**、旧 UI **34/34**、pytest **140 项通过**、公网生产核验 **14/14**；APK **3.9.5/45（3.23MB，`eb02f1ac…5385`）**、EXE **82.96MB**。完整说明与迁移步骤见 [V395_RELEASE.md](docs/V395_RELEASE.md)。

> **V3.9.4 新增（2026-12-29 上午，针对“切页闪、要横滑切板块/边界白条、横滑看股别误切、底部导航太小、设置太单薄”反馈）：** ① **切页不闪**：主页面/子页去掉 opacity 与缩放动画，改为纯位移柔和落位；不再让标题淡入；启动不播放入场动画；切页全程 opacity=1。② **横滑切板块**：决策↔选股↔AI策略↔交易↔我的，左滑下一页、右滑上一页；首/末页边缘有小白条，继续外滑时亮起“已是第一页/最后一页”，绝不越界。③ **看股防误触**：股票横滑表格/行情条等横向滚动区先原生滚动；到边缘后第一次只显示“再左滑一次·切到「AI策略」”图形提示，**3 秒内第二次滑动才切页**；不打开抽屉、不误触按钮，纵向滚动不受影响。④ **底部导航放大**：70px 条、56px 项、24px 图标、约 11.8px 加粗文字（320px 仍为 23px/11px），更清晰的非激活色与金色激活胶囊。⑤ **体验与偏好**：界面动效（柔和/精简/关闭）、横滑切换板块、启动默认页、行情自动刷新、本地缓存清理、恢复默认；保存在本机，不影响账号安全。⑥ 实测：UI 回归 **34/34**、pytest **140 passed**、dev verify **31/31**、生产数据本地核验 **23/23**、公网外部核验 **23/23**；APK **3.9.4 / versionCode 44（4.16MB）**、EXE **82.95MB**；公网 `https://quantai.dpdns.org` 已恢复 3.9.4，更新接口 42/43→44 可用。详细说明见 [V394_GESTURES_AND_PREFERENCES.md](docs/V394_GESTURES_AND_PREFERENCES.md)。

> **V3.9.3 新增（2026-12-28 晚，针对“导航切换更平滑、去掉点击蓝光、AI策略不再特殊高亮/去掉小黄点、优化 UI”反馈）：** ① **导航动效**：主导航改为唯一滑动指示器（桌面纵向/手机横向滑行），切换主视图用 0.42s 方向感淡入+轻微位移；子标签内容 0.3s 淡入；`prefers-reduced-motion` 自动降级。② **去掉点击蓝光**：全局移除 tap-highlight，按钮使用金色/中性按压反馈，键盘 focus-visible 仍保留。③ **AI策略导航中性化**：非激活时与其它项同色同底，激活时才统一金色；右上角小黄点已删除。④ **策略库检索**：新增关键词+分组筛选（全部/已验证候选/短线研究/截图复刻）、结果计数、空状态与重置；检索时收起长介绍。⑤ **UI 优化**：面板/按钮/搜索框/卡片层次和过渡统一；手机顶栏更紧凑（搜索满宽、隐藏 `/` 键、模型胶囊收为“点+AI”）；宽表加滑动提示。⑥ **参考视频**：[《400亿token自制系统：完整策略池》](https://www.bilibili.com/video/BV1DzsP6bE1b/) 的“先检索、先看口径与风险”的思路已吸收，但**未导入其 758 条资料/关系图/代码**，也未采信其历史收益数字；说明见 [V393_UI_AND_RESEARCH_NOTES.md](docs/V393_UI_AND_RESEARCH_NOTES.md)。⑦ 实测：UI/动效 **44/44**、pytest **140 passed**、dev verify **31/31**、生产 **25/25**；APK **3.9.3 / versionCode 43（4.15MB）**，EXE **82.94MB**；生产已部署 3.9.3，更新接口 42→43 可用。

> **V3.9.2 新增（2026-12-28 晚，针对“每次都要手动传 APK / 我的模块不一致 / 安全待办”反馈）：** ① **应用内自动更新**：3.9.2 起 Android 客户端启动自动检查服务器更新，**后台下载新版 APK → SHA-256/大小校验 → 提示一次系统安装确认**；服务端新增 `/api/app/update`、`/api/app/download` 与 `updates/latest.json`，新增 `scripts\build_apk.ps1` / `publish_apk_update.ps1` 发布流程。**标准 Android 不允许静默覆盖安装**，首次安装未知应用需授权、系统会要求用户点一次“更新”；**3.9.1 及更早 APK 没有更新器代码，需最后手动装一次 3.9.2**，之后即可自助更新。详见 [docs/APP_UPDATES.md](docs/APP_UPDATES.md)。② **“我的”统一为主视图**：不再弹出模态框，与决策/选股/AI策略/交易共用顶栏、底部导航和面板语言；新增应用更新面板与两步验证入口。③ **安全重点落地**：**TOTP 两步验证（RFC 6238）+ 8 个一次性恢复码 + 登录两步挑战 + 防重放 + 管理员重置**，schema 13；两步验证登录/失败进入管理员审计。完整模型见 [docs/SECURITY.md](docs/SECURITY.md)。④ 实测：pytest **140 passed**、TOTP UI **13/13**、更新器 UI **11/11**、生产核验 **27/27**；APK **3.9.2 / versionCode 42**、EXE **82.93MB**；生产 `/api/health`=3.9.2/schema 13、更新接口已可用。


> **V3.9.1 新增（2026-12-28 晚，针对“去掉启动服务器弹窗 / 安全免口令”反馈）：** ① **App 自动连接，不再弹服务器/口令窗口**：APK/前端内置固定地址 `https://quantai.dpdns.org`；旧临时 `trycloudflare` 地址自动迁移；网络异常只在登录页内联提示；服务器连接降级为手动“高级设置”，访问口令折叠为私有部署选项。② **免反复输口令的安全方案**：HTTPS 固定域名 + 个人账号登录 + **30 天滑动会话（剩余不足 15 天自动续到 30 天；活跃设备免重登、闲置 30 天失效）** + 设备上限 5/逐台撤销 + 登录 **IP+账号 10 次/5 分钟** 与 **单 IP 40 次/5 分钟** 双限流 + 基础安全头（含 HSTS）；共享口令仅作私有部署可选层。③ 已验证：pytest **136 passed**、原生壳模拟 **19/19**、生产链路 **33/33**；APK **3.9.1 / versionCode 41**、EXE **82.76MB**，固定地址仍为 `https://quantai.dpdns.org`。完整安全模型/边界/路线图见 [docs/SECURITY.md](docs/SECURITY.md)。

> **V3.9 新增（2026-12-28 晚，针对本轮打开慢/旧数据/设备数/固定地址反馈）：** ① **打开秒开**：首屏先取轻量 `/api/market?lite=1`（不含约5MB universe）→ 后台补全；最近轻量快照存 IndexedDB，**再次打开先用缓存瞬间渲染**（本地/断网实测 0.13s），Service Worker 改 stale-while-revalidate，`/api/auth/status`+`/api/auth/me` 并行。② **打开即最新**：服务端自动刷新调度（交易日约每 90 秒、收盘后补刷一次；访问行情时过期也会后台触发；普通成员也可）；前端改为每 10 秒轮询轻量 `/api/market/meta`，仅变化时才重拉完整行情（不再每 20 秒下载 6.6MB）；后台刷新完成自动重绘。③ **设备级登录去重（schema 12）**：同浏览器/同 APK 安装生成稳定 `device_id`，再次登录**替换本设备旧会话**（不占新名额）；旧 UA 会话升级时替换；上限默认 3→生产已设 **5**。④ **固定公网地址**：新增 [docs/NAMED_TUNNEL_SETUP.md](docs/NAMED_TUNNEL_SETUP.md) 与 `scripts\setup_named_tunnel.ps1`；DigitalPlat 免费二级域名 `quantai.dpdns.org` 的 NS1/NS2 要填 **Cloudflare 分配的两个 nameserver**（先在 Cloudflare 添加域名拿 NS，不是 ns1.digitalplat.net）；Zone Active 后运行脚本并授权一次即可固定 `https://quantai.dpdns.org`。**已切换为固定地址：`https://quantai.dpdns.org`**（Cloudflare Named Tunnel，2026-12-28 18:52 完成；旧 Quick Tunnel 已停）；访问口令层仍临时关闭（账号登录仍强制，自助注册关闭）。

> **V3.8 新增（2026-12-28 午间，针对本轮刷新/导航/选股/规则交易/短线研究反馈）：** ① **刷新失败修复+提速**：修复 `NoneType.__format__`（盘中缺失字段 None 直接格式化导致整次刷新中断）→ 全链路 None 安全；快照/基金/K线/分钟/深研并行化与缓存降级、慢缓存后台预热、8 秒冷却 → 实测热刷新 **13.5s**（原 17.5–20.8s）、冷分钟 **17.6s**、重复点击 **0.47s**。② **五项导航**：决策 / 选股 / AI策略 / 交易 / 我的；选股含全市场选股·深研因子·**短线强势**；交易含**规则交易**·策略库·影子盘·复盘·条件单·实盘；返回键层级同步。③ **选股模型**：过热改为**只软扣分不硬拦**（0–3 分 + 风险标签 + 风险等级/半仓提示；`action_score=final_score−penalty` 排序）；新增独立高风险模型 **短线强势 Top20 / 涨停·首板观察**（含梅雁吉祥 2 板这类涨停观察；首板 13 日负样本 vs 116 池 2 年正样本**两组同时披露**）。④ **规则交易**：选股→规则策略→**同花顺 AI 口令（必含股票名称+买入+卖出+风控）**+精确规则+回测+券商设置清单+“我的规则计划”状态跟踪（schema 11 `rule_trade_plans`，每用户独立，普通成员可用）；同花顺/券商无官方自动交易 API，**不代下单**。⑤ **研究候选**：策略库 14 条，新增 `v38_flow_mom_strong`（120 日 +14.50%/回撤 -21.45%/221 笔/胜率 46.2%）、`v38_flow_mom_cool`（+3.88%/-15.20%/142 笔/37.3%）与**用户偏好追加的 `v38_aggressive_chase`「追高/打板强势·2日」（120 日 +44.45%/-11.12%/144 笔/胜率 52.1%，7–9 月 +1.35%、10–12 月 +43.61%）**，**均为研究候选·极高风险·小仓，不保证收益、不进入稳健自动计划**。

![量策 QuantDesk V3.8 · 手机短线强势：涨停·首板观察（双样本披露）](screenshots/v3/96-mobile-short-limitup-390.png)
![量策 QuantDesk V3.8 · 手机规则交易：同花顺口令含股票名+买入+卖出](screenshots/v3/98-mobile-rules-result-390.png)

> 当前行情：**2026-12-28 周一收盘后快照**（17:13 刷新；盘中快照 13:52；V3.9 自动刷新会在交易时段约每 90 秒及收盘后更新）。演示参数：**本金¥10,000 / 单票50% / 最多4只 / 单笔风险5% / 盈亏比2.5 / 最低分75**。收盘前后稳健候选/计划随行情变化，以页面实时为准。
> 示例数据库状态：真实券商账户0（QMT/真实人工账本未连接）；**2个虚拟影子模拟盘**（各¥100,000、仅虚拟资金）；`strategy_reports=14`（9 示例 + 2 验证 + 3 研究候选）、`fund_flow_daily=19800`（165 只/含 116 只×120 日研究资金流）、`sim_pending_orders=6`、`sim_signals=6`、`sim_equity=2`、`review_snapshots=2`；`conditional_rules=6`全部`draft`，`audit_logs=1`，`ai_conversations=1/ai_messages=5`，审计链`ok=true`；**V3.9.3 当前为 SQLite schema v13**（V3.9.2 新增 TOTP/挑战表；V3.9 `user_sessions.device_id`；V3.8 的 `rule_trade_plans`、V3.7 `users.super_admin`/上限设置、V3.6 accounts 全部保留）。本地示例库 `users=0`（首次打开由你初始化超级管理员）；公网库当前 5 个账号/会话/对话/参数（用户此前自行调整；`allow_registration=0`、`max_sessions_per_user=5`、访问口令层临时关闭）。

---

## V3.9.6 交付（2026-12-29 晚）：抓板/选股复盘 · 前瞻核对 · 多用户前瞻隔离 · 前瞻闭环 · 流畅切页与选股加速

> 针对本轮反馈：① 抓板能力弱；② 高分/推荐股不涨甚至下跌；③ 选股/策略不够强，希望软件真正获益；④ 界面仍卡、切换不流畅、选股页下的界面加载慢。完整复盘、性能审计与不可宣称边界见 [V396_STRATEGY_AND_PERF.md](docs/V396_STRATEGY_AND_PERF.md)，发布/迁移见 [V396_RELEASE.md](docs/V396_RELEASE.md)。

### 1. 复盘结论：没有稳健短线 alpha，先把真实结果摆出来

- 现有系统候选（修复前旧记录，**多用户混合口径**）：12-28 入场 3 只、12-29 入场 5 只，去重后 8 笔独立信号；T+1 开→收均值 **+0.51%**、胜率 **75.0%**、最差 **−6.90%**；2 日 3 笔均值 **−1.24%**、胜率 33.3%。样本只有 2 个入场日，**远不足以证明有效**。
- 高分池（每日最终快照前 60，去重后 120 只）：12-28 全体 **−0.31%**/胜率 51.7%，12-29 全体 **+1.41%**/胜率 68.3%，但综合分 Top5 **−0.34%**、Top10 +0.42%；rank IC 约 **+0.14 / 0.00**。12-29 同期 800 只等权约 +1.25%（沪深300 +0.27%），高分池仅多约 +0.15pp → **上涨主要来自市场普涨，高分不是涨幅保证**。
- 策略库：v2 两策略全期/样本外虽超池内等权，但基准是含幸存者偏差的 116 池（+104.63% vs 沪深300 +0.37%、中证500 +7.34%、800 只分层等权 +51.12%），OOS 去最好 5 天仅 +6.69%/+3.94%；v38 aggressive chase 的 OOS +43.61% 高度集中在 12 月（前 5 笔占已实现盈利约 66%、去最好 5 天 +7.83%），且报告按 10 万资金、1 万账户成本后约 +17.27%。**不称“已验证/主策略”**。
- 抓板宽样本：首板 T+1 开→收 2024 −0.20%、2025 +0.25%、2026 +0.68%，但主要靠 2026-11 单月 +3.02%（n=414）；2026-12 −0.13%；gap>7% 在训练/OOS 均稳定为负（−1.55%/−1.48%）。唯一一致可落地的是**高开>5%–7%/开盘涨停不追**；未新增自动买入短线策略，也未照搬“股神”收益宣传。

### 2. 已落地

- **系统候选 · 前瞻核对面板**：当前账号试错候选 + 高分池统一核对 + 旧混合记录单列；明示样本不足、高分≠必涨、2 日转负、最差与 rank IC；不再把“评分”伪装成上涨预测。
- **多用户前瞻隔离（P0）**：修复 V3.9.5 之前“谁先请求就把该用户推荐写成全局 `signals/factor_snapshots`”导致 10 万/1 万账户名单串写、前瞻混算的问题。`signals.plan_json._meta` 保存 user/settings/hash；`factor_snapshots.selected` 不再写用户名单；`/api/signals/review` 只统计当前账号；旧记录单列“旧版历史记录 · 多用户混合口径”。
- **前瞻闭环**：后台 `_sim_review_worker` 每完成交易日自动回放虚拟账户 → 复盘 → 刷新前瞻缓存；修复盘前运行导致的“每天慢一天” due bug；信号核对刷新独立；生产重启后主模拟盘开始产生真实前瞻成交。
- **执行护栏与诚实披露**：计划卡“执行护栏（比评分更重要）”、目标价改“技术止盈参考（非预测）”、首板/短线明示高开不追；策略库改“池内检验候选/非实盘保证”，披露 116 池偏差、10 万 vs 1 万成本、OOS 集中度与“没有足够证据支持自动买入”；成本说明分 10 万/1 万档；入场日改用信息时点 `market_fetched_at`。
- **流畅度**：去掉整页/面板动画；只重绘当前模块；深研/短线/全市场表缓存 DOM，离开再回保留子页与已加载行；手机深研首屏 20 行、短线首屏 8 卡、空闲补齐；`scrollTo` 仅滚动时执行；紧凑全市场包 1.58MB JSON/307KB gzip（旧 6.37MB/888KB gzip），前端启动/轮询不再拉完整 `/api/market`；紧凑池 + 轻量快照存 IndexedDB；AI 历史懒加载；PWA Service Worker 修复到根作用域 `/`（含 `Service-Worker-Allowed: /`，去除 admin 预缓存）。
- **本地实测**（dev 8792 headless；非真机）：首屏可见 **0.35–0.51s**；选股切换同步 27.6–38ms、无长任务；深研首次同步 **37.3–38.4ms**、首帧 20/60 行空闲补齐、**长任务 0**、最大帧缺口 **33.3–33.4ms**（旧 65–84ms 同步 / 65–84ms 长任务 / 72–172ms 缺口）；再进入同步 12ms；主导航切换最大帧缺口 16.8–33.4ms（旧 150–211ms）；桌面首屏 0.39–0.48s；SW scope `/`、`controller=true`、缓存 18 项无 admin；屏蔽全市场接口重载仍由 IndexedDB 恢复 18 行。

### 3. 验证

- pytest **148 passed**（含新增前瞻、成本/时点、高分池、多用户隔离、worker due 逻辑、compact universe/SW 契约）；
- V3.9.6 发布回归 **16/16**；V3.9.5 功能回归 **12/12**；双页横滑/懒加载 **28/28**；旧 UI/偏好 **34/34**；
- 性能对比见 `build/perf_v396/final_after.json` 与 `docs/V396_STRATEGY_AND_PERF.md`；公网/生产核验与构建哈希见 `docs/V396_RELEASE.md`。
- **V3.9.6 产物**：APK **3,400,147 字节（3.24MB）**，SHA-256 `f49c356b6029db3973593f4ccfe79ca47917048e10bc8164ba65b9e8ef2825bc`，versionCode 46 / release 签名；EXE **87,026,700 字节（83.00MB）**，SHA-256 `971b8ebd6a612d0f681301bbc6cec5e3bd79c4f7f95ef5a37e1f2490b986b797`。

![V3.9.6 前瞻核对：当前账号、旧混合口径与高分池分开呈现](screenshots/v3/133-mobile-v396-forward-review.png)
![V3.9.6 高分池前瞻核对：高分 ≠ 必涨](screenshots/v3/134-mobile-v396-high-score-review.png)
![V3.9.6 深研因子：首屏 20 行、空闲补齐 60 行](screenshots/v3/135-mobile-v396-deep-factors.png)
![V3.9.6 计划卡执行护栏与技术止盈参考](screenshots/v3/137-mobile-v396-plan-guard.png)
![V3.9.6 桌面选股页（紧凑全市场池 / 缓存 DOM）](screenshots/v3/138-desktop-v396-select.png)
![V3.9.6 桌面策略库：池内检验候选与非实盘保证](screenshots/v3/139-desktop-v396-strategy-pool.png)

> 截图 133/134 采集自开发示例库（当时旧混合记录评估 7 笔、均值 +1.34%；高分池两日 120 只、均值 +0.59%、12-29 +1.50%），与正文的生产库审计口径（旧记录 8 笔、均值 +0.51%；高分池两日 +0.55%、12-29 +1.41%）略有差异；正文及 `docs/V396_STRATEGY_AND_PERF.md` 以生产数据为准。
>
> **边界**：前瞻只有 2 个可评估入场日；v38 资金流策略仍无每日实时流覆盖/无 sim 账户；旧混合记录无法归属；未新增“抓板稳赚”策略；不保证盈利。4× CPU 最终版未重新回归；公网登录后首屏未直接实测，详见性能报告。

## V3.9.5 交付（2026-12-29 下午）：股票/基金分区 · 原生下拉刷新 · 双页跟手横滑 · 正式 release 签名

> 针对本轮反馈：① 选股页股票和基金分开；② 体验更像原生 App；③ 正式 release 签名能做就直接做；④ 上次横滑优化并入本次更新。完整规格、签名迁移与验证见 [V395_RELEASE.md](docs/V395_RELEASE.md)。

![V3.9.5 选股页股票视图：顶部“股票 / 场内基金”分段切换，全部A股](screenshots/v3/129-mobile-v395-stock-select.png)
![V3.9.5 选股页基金视图：全部基金 / 模型精选20，基金模型分与规模列](screenshots/v3/130-mobile-v395-fund-select.png)
![V3.9.5 原生式下拉刷新提示“松手同步最新行情”](screenshots/v3/131-mobile-v395-pull-refresh.png)
![V3.9.5 桌面选股页（股票视图）](screenshots/v3/132-desktop-v395-stock-select.png)

### 1. 选股页：股票 / 场内基金分区

- 顶部 `股票 / 场内基金` 分段切换并显示数量；股票含 `全部A股 / 可交易池 / 精筛60 / 策略入选`，基金含 `全部基金 / 模型精选20`；各自记住上次选择的榜单。
- 股票只从 `asset_class=stock` 取数，可交易池不再混入基金；基金只从 `asset_class=fund` 取数，独立标题“场内基金选基器”、表头（基金模型分 / 主动买盘 / 规模 / 基金因子热力）、排序选项（基金视图隐藏/禁用主力净流入排序）与页脚口径。
- 基金未进入模型精选20时按量化分展示，不伪造模型分；基金行规模取 `size_yi`；A股行逻辑不变。
- 选股表**移动端首屏 18 行 / 桌面 64 行**，距表格底部 140px 自动按 48 行/批追加至最多 200 行；切换视图/搜索/筛选/切榜单从轻量首屏重新开始；后台行情刷新保留已加载行数。

### 2. 原生 App 体验增强

- **双页跟手横滑**（上次优化并入）：页面顶部左右滑时当前页与目标页同时跟手、相邻无缝；前 42% 屏宽 1:1 跟手，之后阻尼到 90%；松手同一 240ms 曲线完成两页滑动并立即更新标题/导航，未达阈值 220ms 回弹；首末页白条、看股两次守卫、已滚动时兜底路径保持。
- **下拉刷新**：主页面顶部向下拉到 64px，顶部胶囊式指示器完成 旋转进度→loading→结果；松手同步服务器最新快照（`/api/market/meta` → 有更新才拉 `/api/market`），显示“行情已更新/行情已是最新/同步失败”；不误触按钮/输入框/横向表格/弹窗/抽屉，不影响纵向滚动。
- **点当前底部标签平滑回顶**：不重建页面。
- 保留 V3.9.4 的 70px 底栏、24px 图标、约 11.8px 加粗文字、柔和动效/精简/关闭、体验与偏好。

### 3. 正式 release 签名与迁移（重要）

- 独立 release keystore：PKCS12、RSA 4096、别名 `quantdesk-release`、有效期 10000 天；证书 `CN=QuantDesk, OU=Mobile, O=QuantDesk, L=Shanghai, ST=Shanghai, C=CN`，证书 SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`。keystore/密码仅保存本机（仓库忽略目录 + 用户目录备份），未入库、未上传。
- `build_apk.ps1` 已改 `assembleRelease` 并强制 `apksigner verify`、拒绝 `Android Debug` 签名；`build.gradle` 读取本地 `mobile/android/keystore.properties`（忽略）。
- **迁移**：debug 签名（≤44）不能覆盖安装 release 3.9.5；需**先卸载旧 QuantDesk，再安装 3.9.5 APK**，重新登录一次。服务端账号/策略/自选/交易/复盘数据不受影响；本地偏好、离线缓存与旧会话随卸载清除。旧客户端在“我的 → 应用更新”会看到“需手动安装/请卸载旧版…”，更新接口返回 `migration_required=true / update_available=false`，**不会下载安装包**；安装 3.9.5 后恢复常规应用内更新。
- 请离线备份 `quantdesk-release.p12` 与 `SIGNING-CREDENTIALS.txt`；丢失后已安装用户无法再应用内更新，只能再次卸载重装。

### 4. 验证 / 产物 / 部署

- **验证**：新功能回归 **12/12**（`build/v395_features_test.py`）、双页横滑 **28/28**（`build/v395_polish_test.py`）、旧 UI **34/34**、pytest **140 项通过**、公网生产核验 **14/14**（`build/v395_prod_verify.py`，真实 HTTPS/Cloudflare、公网登录、分区/下拉/回顶/横滑、旧版迁移 UI 不下载、APK 下载哈希、数据基线保持）。
- **产物**：APK **3.9.5 / versionCode 45 / 3,390,210 字节（3.23MB）**，SHA-256 `eb02f1ac7bb63ba50accd22ae687f2024034e14b2e1152c8ca64041aa8035385`，release 签名证书 `acb56644…fa3b1b`；EXE **86,986,436 字节（82.96MB）**，SHA-256 `fe763cee6750650d94bb069bd183b4e2f5838c5e4b6221c7f12a0bc8ce63b6e3`。
- **发布/部署**：`update_backend.ps1 -NoToken` 部署 3.9.5 到生产；公网与本机 `/api/health`=3.9.5/schema 13；APK + `latest.json` 已发布（`publishedAt=2026-12-29T13:47:05+08:00`），公网 APK 3,390,210 字节且哈希一致；更新接口 44→迁移提示、45→current。生产 users 5 / reports 14 / fund_flow 39353 保持不变，活跃会话 6→6，诊断会话已清理。
- **真机待验证**：本机无 Android 真机/模拟器；`卸载旧版 → 安装 release APK → 重启登录 → 后续应用内更新` 首次流程需用户在手机上完成。旧版不会自动迁移，这是 Android 签名校验的必然结果；请勿删除 keystore 备份。

## V3.9.4 交付（2026-12-29 上午）：柔和切页 · 横滑切板块 · 看股防误触 · 大导航 · 体验与偏好

> 针对本轮反馈：① 各个板块切换动画“闪的看起来不太舒服”，改一下；② 增加横滑屏幕切换主页面，并在边界启用侧边小白条表示不能再往该侧切换；③ 横滑看股的展板不要引起“左右滑看股 vs 切主页面”的误操作，加图形提示，第一次碰到不切主页面，再次左右滑才切换；④ 底部导航字和图标太小、优化得反而不好看；⑤ 设置有些单薄，补充必要功能。
> 完整交互规则、边界与测试记录见 [V394_GESTURES_AND_PREFERENCES.md](docs/V394_GESTURES_AND_PREFERENCES.md)。

![V3.9.4 放大后的底部导航：24px 图标、约 11.8px 加粗文字、金色激活胶囊](screenshots/v3/124-mobile-v394-decision.png)
![V3.9.4 横滑看股到边缘：第一次只提示“再左滑一次 · 切到「AI策略」”，第二次才切页](screenshots/v3/126-mobile-v394-swipe-guard.png)
![V3.9.4 首/末页边界：继续外滑时白条变亮并显示“已是第一页”，不切页](screenshots/v3/127-mobile-v394-edge-bar.png)
![V3.9.4 “体验与偏好”：界面动效/横滑切换/启动默认页/行情自动刷新/本地缓存](screenshots/v3/125-mobile-v394-prefs.png)

### 1. 柔和切页：去掉整页闪白

- **为什么之前会闪**：主页面从 `opacity:0 + scale(.994) + translateY(9px)` 起步，标题另有透明度淡入，子页也有 opacity 动画；在手机上低端 WebView 或快速连点时容易感觉整页闪一下。
- **V3.9.4**：主页面与子页**不再改变透明度、不再缩放**；点击切页仅 `translateY(5px)→0` 的 0.2s 轻轻落位；滑动切页仅从对应侧 13px 进入的 0.24s 轻移；标题/副标题不再淡入；启动/刷新不播放入场动画；AI 内容重建延后两帧。切换全程 `opacity=1`、结束后 `transform:none`。
- **可调**：我的 → 体验与偏好 → 界面动效：`柔和`（默认）/ `精简`（去切页动画、导航滑动 0.2s）/ `关闭`（无动画）；系统“减少动态效果”仍优先生效。

### 2. 横滑切板块 + 边界小白条 + 看股防误触

- **横滑切主页面**：决策 ↔ 选股 ↔ AI策略 ↔ 交易 ↔ 我的；左滑下一板块、右滑上一板块；仅移动端触摸，纵向滚动不受影响；按钮/输入框/K线画布/弹窗内不起手。
- **边界小白条**：第一页左侧、最后一页右侧常驻淡白竖条；向外继续滑时变亮变长，出现“已是第一页 / 已是最后一页”标签并只做橡胶回弹，**绝不越过边界**（中间页不显示）。
- **横滑看股防误触**：所有可横滑容器（选股全市场表、策略库/交易表、行情条、手机 AI 对话横滑列表等）先原生滚动；**到边缘后第一次继续外滑只显示“再左滑一次 · 切到「AI策略」”图形提示**，3 秒内第二次同向滑才切页；超时需重新两次；滑动后 420ms 内抑制合成 click，不误开个股抽屉。首/末页边界优先按小白条处理。

### 3. 底部导航放大 + 体验与偏好设置

- **导航**：条高 58→**70px**，项高 40→**56px**，图标 17–20→**24px**，文字 8–9.5→**约 11.8px 加粗**（320px 仍 23px/11px）；非激活色提亮，激活金色胶囊更明显。同时修复了移动端 `.side-nav` 继承桌面 `padding-top:12px` 导致图标被压到约 16px 的问题。
- **体验与偏好（我的 → 新增面板）**：① 界面动效；② 横滑切换板块；③ 启动默认页（上次停留/决策/选股/AI策略/交易/我的，下次打开生效）；④ 行情自动刷新（约 10 秒轻量轮询，可关）；⑤ 本地缓存清理（清 IDB 行情快照 + SW 离线缓存，保留登录与偏好）；右上角“恢复默认”。偏好存本机 `quantdesk_ui_prefs_v1`，不写账号数据库、不影响其他设备。
- **边界**：Android 系统手势导航可能先接管从屏幕最边缘起手的滑动，建议从内容区域横向滑动（或使用三键导航）；真机系统手势下的极边缘冲突尚未实测。

### 4. 验证 / 产物 / 部署

- **测试**：pytest **140 passed**（同时修复 T+1 用例跨日误报：固定测试时钟，不改账本逻辑）；dev `verify.py` **31/31**；新增 UI/动效/手势/偏好回归 **34/34**；生产数据本地核验 **23/23**（3.9.4/schema 13、版本化资源、43→44 更新、APK/EXE 与构建一致、原生壳真实登录、边界/看股防误触、偏好设置、桌面回归、诊断会话清理与数据基线保持）；**公网外部核验 23/23**（`build/v394_external_verify.py`，真实 HTTPS/Cloudflare 边缘、公网资源与更新接口、公网 APK 下载哈希、公网域名登录与手势/偏好/桌面回归）。
- **产物**：APK **3.9.4 / versionCode 44 / 4.16MB / SHA-256 `617e353cc7aa37898c343a77d1709dfeb90ac68b706b5947d2aed91566bec4c7`**（同 debug 签名，可覆盖 3.9.3）；EXE **82.95MB**（SHA-256 `58b91dd7bed5a607d4ae3fd0d87cd617d7823545558a62259fd53f18a8d94182`）；SW `quantdesk-shell-v3.9.4`；新增 `v13.css?v=3.9.4`。
- **部署**：`update_backend.ps1 -NoToken` 已把 3.9.4 EXE 部署到生产目录（本机 `/api/health`=3.9.4/schema 13）；APK 与 `latest.json` 已发布到 `data\quant\updates`（08:48:32）；公网 `https://quantai.dpdns.org` 已恢复，`/api/health`=3.9.4/schema 13，更新接口 42/43→available、44→current，公网 APK 下载 4,359,676 字节且 SHA-256 与清单/本地一致。
- **外部链路事件（已恢复）**：08:35 起本机 FlClash 代理所有节点显示“超时”，DNS 返回 fake-IP，Cloudflare 隧道重试失败，`https://quantai.dpdns.org` 短暂打不开；这是本机代理/网络波动，不是代码或后端故障。08:52 代理恢复后 cloudflared 自动重连（08:52:50 注册成功）；08:55 完成公网外部核验 **23/23**（真实登录、横滑/边界/看股防误触、偏好、桌面回归、数据基线保持与诊断会话清理）。若以后再遇代理节点超时，重新连接/更新 FlClash 节点即可；后端无需改动。
- **截图**：`124-mobile-v394-decision.png`、`125-mobile-v394-prefs.png`、`126-mobile-v394-swipe-guard.png`、`127-mobile-v394-edge-bar.png`、`128-desktop-v394-decision.png`。

## V3.9.3 交付（2026-12-28 晚）：导航平滑切换 · AI策略导航中性化 · 策略库检索 · UI 优化

> 针对本轮反馈：① 参考视频的策略池思路，看看有什么可借鉴；② 导航条之间切换要带平滑动画，不要点一下闪一下蓝光；③ AI策略导航不用特殊高亮、去掉右上角小黄点；④ 整体 UI 优化，切换加点平滑动画。
> 视频拆解、落地边界与动效参数见 [V393_UI_AND_RESEARCH_NOTES.md](docs/V393_UI_AND_RESEARCH_NOTES.md)。

![V3.9.3 手机决策页：AI策略与其它导航项同色同底，无小黄点；底部为滑动指示器](screenshots/v3/119-mobile-v393-decision.png)
![V3.9.3 策略库检索：输入 MACD 立即收起长介绍并显示 3 条匹配研究](screenshots/v3/120-mobile-v393-research-search.png)
![V3.9.3 策略库顶部研究检索栏：关键词 + 全部/已验证候选/短线研究/截图复刻分组](screenshots/v3/121-mobile-v393-research.png)
![V3.9.3 桌面策略库检索：先看口径与风险，再看回测数字](screenshots/v3/123-desktop-v393-research-search.png)

### 1. 导航与页面切换：平滑、无蓝光、AI策略不再特殊

- **一个滑动指示器**：删除各项硬切的 active 背景，改为 `.nav-glider` 按当前按钮真实位置滑行（桌面纵向、手机横向，0.44s `cubic-bezier(.22,1,.36,1)`）；窗口/横竖屏变化用 `ResizeObserver` 即时对齐。没有 JS 时旧样式仍可回退。
- **AI策略导航中性化**：`v7.css` 中的金色文字、`::after` 小黄点与专属 active 背景已删除；`v12.css` 再覆盖一层防旧缓存回退。现在非激活时与选股/交易同色，激活时才统一金色。点击底部“AI策略”时，AI 线程重建延后两帧，让转场先启动。
- **去掉蓝色点击闪**：全局 `-webkit-tap-highlight-color: transparent`；`:focus:not(:focus-visible)` 不显示焦点框，键盘 `:focus-visible` 仍保留金色轮廓；按钮/导航项改为轻微缩放按压反馈。
- **切换动画**：主模块 0.42s 方向感淡入+上移（桌面 14px/手机 9px 水平位移，前进/后退方向不同）；标题/副标题 0.32s 上移淡入；选股/交易子标签内容 0.3s 淡入上移；`prefers-reduced-motion` 全部关闭。动画不使用 fill-mode，结束后不残留 transform，固定定位抽屉/弹窗不受影响。

### 2. UI 优化（桌面 + 手机）

- **顶栏**：搜索框聚焦改为金色描边；移动端搜索满宽、隐藏无意义的 `/` 键、副标题单行省略；≤520px 模型胶囊收为“状态点 + AI”，减少截断；320/360/390/430px 实测无横向溢出。
- **视觉一致性**：面板改为更柔和的渐变与 14–16px 圆角；按钮/输入框/图标按钮/策略卡/我的卡片统一圆角与 hover/active 过渡；选股宽表增加“左右滑动表格，查看完整指标 →”提示。
- **不改业务语义**：仅动呈现层，未改接口、权限、回测计算或数据库迁移（仍 schema 13）。

### 3. 从视频里借鉴了什么（以及没做什么）

- 视频：作者把 **758 条策略资料**整理成可按名称/作者/分类/方法搜索的策略图谱，覆盖 16 个方向；508 条有回测指标、438 条有年化；作者强调资料**未统一清洗、非逐条重测、非实盘**，数字越亮眼越要核对原始条件/回撤区间/成本假设，并点名配对套利、期货跨合约、tick 盘口/日内等方向。
- **借鉴并落地**：① 在原生“策略库”新增**研究检索栏**（名称/来源/买卖条件/假设搜索 + 4 组筛选 + 计数 + 空状态 + 清空/重置/Esc），检索时收起长介绍，让结果直接出现在检索栏下方；② 把“先看逻辑、样本区间与成本口径，再看回测数字”固定在检索栏；保留训练/样本外、成本与数据限制警示；③ 顺手修复广泛样本基准显示 `—` 的问题（全期基准 +104.6%）。
- **没有做**：未导入视频的 758 条资料/源码/关系图，未做收益榜单或新的交易建议；关系图要等真实、可核验的方法关系与来源/许可数据到位后再考虑。视频里的历史收益数字未被采信或引用为业绩。

### 4. 验证 / 产物 / 部署

- **测试**：`pytest` **140 passed**（更新接口测试更新为 3.9.3/43）；dev `verify.py` **31/31**；新增 UI/动效浏览器测试 **44/44**（glider 中间态/逐项对齐、AI 中性、点击透明、view/pane 动画、320–430px 顶栏、策略检索/分组/空状态/详情图、reduced-motion、无 JS 错误）；生产核验 **25/25**。
- **产物**：APK **3.9.3 / versionCode 43 / 4.15MB / SHA-256 `7df10e0d723206fef7b5d61977836d64987bc5d961ca3f4bcc1a176128133b0e`**（同 debug 签名，可覆盖 3.9.2）；EXE **82.94MB**；SW `quantdesk-shell-v3.9.3`；`app.js?v=3.9.3`、`v12.css?v=3.9.3`、`v7.css?v=3.9.3`、`admin.js?v=3.9.3` 版本化，避免 Cloudflare 旧缓存。
- **部署（23:19–23:21）**：`update_backend.ps1 -NoToken` 保留命名隧道/固定域名/自启；生产 `/api/health`=**3.9.3/schema 13**，更新接口 3.9.2(42)→3.9.3(43) 可用、3.9.3 为当前；公网 APK 下载 4,346,815 字节、SHA-256 与本地一致；生产 EXE 与构建一致；当前 5 个账号/14 报告/29294 资金流保留，诊断会话清理，无临时账号。
- **真实自动更新**：3.9.2 手机下次启动应能自动发现/下载/提示安装 3.9.3；3.9.1 及更早仍需手动安装一次（现在可直接装 3.9.3）。首次系统安装确认/未知来源授权仍需真机验证，详见 [APP_UPDATES.md](docs/APP_UPDATES.md)。
- **截图**：`118-desktop-v393-decision.png`、`119-mobile-v393-decision.png`、`120-mobile-v393-research-search.png`、`121-mobile-v393-research.png`、`122-mobile-v393-profile.png`、`123-desktop-v393-research-search.png`。

## V3.9.2 交付（2026-12-28 晚）：应用内自动更新 · “我的”统一主视图 · 两步验证 TOTP

> 针对三项反馈：① 每个版本都得手动传本地 APK 再安装，希望有新版本直接推送到旧客户端（后台自动下载并覆盖安装）；② “我的”点进去和别的模块明显不一样，统一一下；③ 刚刚安全相关尚未实现的部分，先把重要的实现一下。
> 更新机制与发布步骤见 [docs/APP_UPDATES.md](docs/APP_UPDATES.md)，安全模型见 [docs/SECURITY.md](docs/SECURITY.md)。

![V3.9.2 “我的”已统一为与决策/选股/AI策略/交易一致的主视图](screenshots/v3/115-mobile-v392-profile-view.png)
![V3.9.2 新版本后台下载并校验后，自动弹出安装提示](screenshots/v3/116-mobile-v392-update-prompt.png)
![V3.9.2 两步验证（TOTP）：二维码、手动密钥与 6 位验证码确认](screenshots/v3/117-mobile-v392-totp-setup.png)

### 1. 应用内自动更新（Android）

- **用户侧体验**：3.9.2 APK 启动后自动请求 `GET /api/app/update?platform=android&version_code=42`；发现新版本立即在后台下载 APK（不阻塞终端使用），原生下载器边下边校验 **SHA-256 + 文件大小**；完成后自动弹“发现新版本 vX”提示，点击“立即安装”打开 Android 系统安装器；也可在 **我的 → 应用更新** 查看当前/最新版本、进度并手动安装。点“稍后”会保留已下载包，下次启动或更新面板仍可安装。
- **服务端**：新增公开更新接口 `/api/app/update`、`/api/app/download`；更新文件在 `<DATA_DIR>/updates/latest.json` + `QuantDesk-<version>.apk`；清单缺失/损坏时安全返回“无更新”，文件名与大小严格校验；下载响应带 `X-QuantDesk-SHA256` / `X-QuantDesk-Size` 与 `no-store`。更新接口不要求登录或共享口令（便于坏/旧客户端自修复），只暴露版本与公开 APK，不含用户数据。
- **Android 侧实现**：新增本地 Capacitor 插件 `AppUpdaterPlugin`（`getInfo` / `download` / `install`）、`REQUEST_INSTALL_PACKAGES` 权限、`FileProvider` 仅暴露 `files/updates/`；安装路径必须在私有更新目录内。下载失败/哈希不符会删除临时文件并拒绝安装；同版本已下载且哈希一致时直接复用。
- **必须说清的限制**：标准 Android 不允许普通 App 静默覆盖安装，因此**不能做到“完全无感自动安装”**；系统一定会要求用户点一次“更新/安装”，首次还需在系统设置里允许“安装未知应用”。只有 Device Owner / 企业 MDM / Root 设备才可能静默。系统同时会强制校验**同签名、versionCode 提升**，这是更新安全的关键一层。
- **最后手动一次**：3.9.1 及更早 APK 没有更新器代码，无法被推送；请**最后手动安装一次 3.9.2 APK**（同签名覆盖、保留数据）。从 3.9.3 起就可在 App 内自动发现、下载并提示安装，不再需要传 APK。
- **发布自动化**：新增 `scripts\build_apk.ps1`（同步前端 → Capacitor → Gradle → 复制 dist，支持 `-Publish -Notes`）与 `scripts\publish_apk_update.ps1`（复制 APK、计算 SHA-256/大小、写 `latest.json`）。以后发版只需 bump 版本号、`build_apk.ps1 -Publish -Notes "..."`，旧客户端即可自动更新。完整清单/回滚/校验步骤见 [docs/APP_UPDATES.md](docs/APP_UPDATES.md)。
- **验证**：本机编译 APK 成功（versionCode 42），已验证 `REQUEST_INSTALL_PACKAGES`、`AppUpdaterPlugin` 编入 DEX、`FileProvider`、同签名与内嵌资源一致；Playwright 模拟原生插件 **11/11**（自动发现 → 后台下载参数 → 登录后自动弹窗 → 稍后 → 我的更新面板 → 安装调用 → 无 JS 错误）；生产更新接口返回 3.9.2(42)，APK 下载字节/大小/SHA-256 与本地完全一致，41→42 available、42→42 已是最新。
- **未在本机实际点击系统安装器**（当前环境没有 Android 模拟器/真机）：原生插件已编译并静态核对，系统“未知应用授权 → 确认安装 → 覆盖重启”需要你在真机完成第一次验证；若有异常请反馈手机上的提示/日志。历史：V3.9.2–3.9.4 为 debug 签名；V3.9.5 起已切换为正式 release 签名（见顶部 V3.9.5 说明）。

### 2. “我的”统一为主视图

- 移除旧 `mobileSettingsDialog` 模态框；新增 `#view-profile` 主视图并接入原有底部导航 `data-view="profile"`。点击“我的”后与其它模块一样：**顶栏标题/副标题、搜索条、行情条、底部导航都保留，页面正常滚动，当前 Tab 高亮**。
- 内容改为统一 `.panel` 风格：账号概览（头像/角色/服务器/在线状态/登录设备）→ 账号（账号与安全、两步验证、退出登录）→ 设置（服务器连接高级、策略参数、AI模型、刷新、管理后台）→ **应用更新** → 更多（关于、使用提示）。账号与安全对话框保留，TOTP 的绑定/恢复码/关闭都在其中完成。
- Playwright 冒烟：`view-profile` 激活、`pageTitle=我的`、旧模态不存在、无 `dialog[open]`、底部导航可见、无 JS 错误；生产原生壳真实登录后同样通过。

### 3. 安全重点：TOTP 两步验证 + 恢复码 + 审计

- **为什么先做 TOTP**：这是安全清单里对“密码泄露/撞库”最直接、且用户可自助启用的一项；只需新设备/重新登录时输入动态码，日常打开仍由设备会话保持，不增加每次打开的成本。
- **开启/关闭**：在“我的 → 账号与安全 → 两步验证（TOTP）”先输入当前密码 → 生成 32 位 Base32 密钥与 `otpauth://` 二维码 → 用验证器扫码并输入 6 位码确认开启；一次性返回 **8 个 `XXXX-XXXX-XXXX` 恢复码**。关闭需当前密码 + 动态码/恢复码。
- **登录两步挑战**：密码通过后，若该账号已开启 TOTP，不直接发会话，而是返回 5 分钟有效的一次性挑战（DB 只存哈希）；客户端切到“两步验证”步骤，输入 TOTP 或恢复码后才创建设备会话。登录页会隐藏账号密码字段、清空密码输入、保留“返回账号登录”。
- **防重放/限流**：TOTP 每个时间步只成功一次（`last_used_counter` 原子更新），恢复码一次即失效；`/api/auth/login/2fa` 额外 **20 次/5 分钟/IP**，每个挑战最多 5 次错误；原有账号密码限流保留。
- **管理端**：超级管理员/有权管理员可对丢失验证器且恢复码不可用的成员“重置2FA”（`POST /api/admin/users/{id}/reset-totp`），会清 TOTP/恢复码/挑战并撤销全部会话；成员不可调用；普通管理员不可管理管理员账号。
- **安全审计**：`auth.totp_enable`、`auth.totp_disable`、`auth.login_2fa`、`auth.login_2fa_failed`、`user.reset_totp` 等进入管理员事件日志（管理后台可查看），敏感字段（验证码/密钥/恢复码/密码）不入日志。普通密码登录的全量审计、Passkeys、Keystore 加密存储、CSP、WAF 仍列在后续路线。
- **数据库**：schema **13** 新增 `user_totp`、`login_challenges` 表（自动迁移，旧数据保留）。**边界**：TOTP 密钥需可逆校验，当前以明文存于本机 SQLite（无 KMS/HSM）；数据库或备份泄露会削弱 TOTP，请保护本机与备份。TOTP 目前为可选开启，尚未强制所有管理员绑定。
- **验证**：`pytest` 新增 RFC 6238 向量、TOTP 注册/开启/登录/恢复码/防重放/关闭、管理员重置和限流/安全头/更新接口测试；dev 真浏览器 TOTP UI **13/13**；生产临时会员实测 **TOTP 注册→两步登录→挑战/验证码重放被拒→管理员重置→密码登录恢复→删除临时账号** 全部通过，原 5 个账号/14 报告/29294 资金流/5 在线会话保持不变。

### 4. 测试/版本/部署（2026-12-28 晚）

- **测试**：`pytest` **140 passed**；dev `scripts/verify.py` **31/31**；原生壳 TOTP UI **13/13**；更新器模拟 UI **11/11**；生产完整核验 **27/27**。
- **版本/产物**：`3.9.2` / schema **13** / APK **3.9.2 (versionCode 42，4.18MB，SHA-256 `1f9c2f61ef8ebf5ceae050604457322dbe1b33dcec6f803d17d568b49f35e39e`，与 3.9.0/3.9.1 同签名)** / EXE **82.93MB** / SW `quantdesk-shell-v3.9.2` / `app.js?v=3.9.2` / 新 `v11.css`。EXE 构建于 21:12:00，APK 构建于 21:11:12。
- **部署**：`scripts\update_backend.ps1 -NoToken` 保留命名隧道/固定域名/自启；生产 `/api/health`=**3.9.2/schema 13**，`/api/auth/status` allow_registration=false、max_sessions=5；公开更新接口 41→True、42→False；`/api/app/download?v=3.9.2` 返回 4.18MB 且 SHA-256 与本地 APK 一致。
- **缓存修复**：发现 `/assets/admin.js` 无版本号被 Cloudflare 缓存 4 小时，导致部署后管理端仍加载旧脚本；`admin.html` 与 SW 预缓存改为 `/assets/admin.js?v=3.9.2`，重建 EXE/APK 并重新部署；生产 `/admin` 已加载新版（含“重置2FA”按钮与新审计标签），重建后生产核验仍 **27/27**。
- **APK/更新发布**：已发布 `C:\Users\Public\QuantDesk\data\quant\updates\QuantDesk-3.9.2.apk` + `latest.json`（同时发布到 dev 更新目录）；3.9.1/更早客户端暂时看不到此更新（无更新器），必须手动装 3.9.2；3.9.2 起生效。
- **生产数据**：当前 **5 个账号**（你此前已自行调整账号数量；本版本未改动账号/密码）、14 条策略报告、29294 条资金流、5 个在线会话；测试用临时 TOTP 成员与诊断会话已删除/退出，未触碰你的真实账号与 Android 会话。
- **截图**：`115-mobile-v392-profile-view.png`、`116-mobile-v392-update-prompt.png`、`117-mobile-v392-totp-setup.png`。

### 5. 仍待你在真机确认 / 后续安全项

- **真机验证（最重要）**：先安装 3.9.2 APK（最后一次手动）→ 首次登录 → 打开“我的”确认页面一致 → 开启 TOTP 并用验证器登录一次 → 之后发布 3.9.3 观察是否自动发现/下载/弹出系统安装；首次“安装未知应用”授权需要你点一次。
- **后续安全**：Passkeys/FIDO2、Android Keystore 加密令牌 + 生物识别、CSP/XSS 收敛、Cloudflare WAF/边缘限流、普通密码登录全量审计与告警、正式 release 签名；管理员仍应使用强且唯一密码并开启 Cloudflare/GitHub 2FA。


## V3.9.1 交付（2026-12-28 晚）：内置固定域名自动连接 · 去掉启动服务器弹窗 · 会话滑动续期 · 登录加固

> 历史版本记录（V3.9.1）；当前最新版本为 V3.9.6。

> 针对最新反馈：① 地址已经固定，每次打开不应再弹出“服务器连接 / 访问口令”窗口，应该自动填好并直接连接；② 访问口令只是安全手段之一，目前暂时关闭，正式发布如何在不要求每次输入口令的前提下保证安全——有办法直接执行。
> 完整安全模型、诚实边界与后续路线见 [docs/SECURITY.md](docs/SECURITY.md)。

![V3.9.1 原生壳启动自动连接固定地址：登录页不再弹出服务器/口令窗口](screenshots/v3/113-mobile-v391-auto-login.png)
![V3.9.1 服务器连接降级为高级设置，访问口令默认折叠](screenshots/v3/114-mobile-v391-advanced-server.png)
![V3.9.1 原生壳模拟真实生产登录后的终端](screenshots/v3/112-mobile-v391-native-dashboard.png)

### 1. 打开即自动连接，不再弹服务器/口令窗口

- **APK 内置固定地址**：`terminal/app.js` 内置 `DEFAULT_REMOTE_BASE = "https://quantai.dpdns.org"`；原生壳（Capacitor）启动时自动使用固定地址，**不再因为 API_BASE 为空而弹出服务器弹窗**，也不再有任何自动 `openServerDialog` 调用。旧 APK 曾保存的 `*.trycloudflare.com` 临时地址会被自动忽略并迁移到固定地址；私有部署手动保存的局域网/自有域名仍保留。
- **失败改为内联提示**：网络不通、访问口令失效或接口异常只在登录页显示说明，再次点“登录”即可重连；**不会自动弹出服务器/口令窗口**。行情已渲染（含缓存）后若刷新失败，保留界面并显示顶部提示，不强制踢回登录页。
- **服务器连接降级为高级设置**：登录页底部与“我的”内仅保留手动入口“服务器连接（高级）”；弹窗明确标注“正常情况下无需打开”，访问口令折叠在“私有部署高级选项”里（默认收起）。固定部署无需填写任何地址/口令。
- 生产模拟原生壳实测（本地页面资源 + 真实固定域 API + Android UA）：启动只请求 `https://quantai.dpdns.org/api/auth/status`，`serverDialog` 打开次数 **0**；填账号密码后登录成功并渲染终端；全部 11 次 API 调用均指向固定域名，无 localhost API；页面无 JS 错误。

### 2. 不需要每次输入口令的安全方案（已落地）

> 共享访问口令只是“入口门禁”，不是用户身份系统。正式软件的正确做法是：**HTTPS + 个人账号 + 设备级长效会话（可续期/可撤销）+ 风险触发二次验证 + 限流**；共享口令只作为私有部署可选层。V3.9.1 已落地前半部分，详见 [docs/SECURITY.md](docs/SECURITY.md)。

- **HTTPS 固定入口**：Cloudflare Named Tunnel `quantdesk` → 本机 `http://127.0.0.1:8765`；外部 TLS 由 Cloudflare 终止，不开放家庭路由器入站端口。
- **账号层**：PBKDF2-HMAC-SHA256（240,000 次迭代、随机盐），常量时间校验；所有非公开 API 强制登录；管理端接口再次校验管理员角色；生产自助注册保持关闭（`allow_registration=0`）。
- **30 天滑动会话**：`SESSION_DAYS=30`、`SESSION_RENEW_BEFORE_DAYS=15`。已认证请求若发现会话剩余不足 15 天，自动把到期时间延长到“当前 + 30 天”并持久化；连续 30 天不活跃的会话自动过期。因此主力设备可长期免登录，只有新设备/退出/撤销/长期闲置才需重登。
- **设备级管理**：DB 只存会话令牌 SHA-256 哈希；`device_id` 去重、同设备重登不占新名额、上限生产 5 台、逐台撤销/退出/改密撤销其他设备；`last_seen_at` 仍按 120s 节流更新。
- **登录限流加固**：`POST /api/auth/login` 在既有「IP+用户名 10 次/5 分钟」之外新增「单 IP 40 次/5 分钟」全局预算（轮换用户名也会被拦）；触发返回 429 + `Retry-After: 300`，且不进入密码校验。
- **基础安全头**：新增 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`Permissions-Policy`；HTTPS 下增加 `Strict-Transport-Security: max-age=31536000`（生产已确认经 Cloudflare 透传）。
- **生产滑动续期实测**：用临时诊断设备登录（TTL 30 天），把该临时会话到期改到 10 天后 → 调 `/api/auth/me` 后到期自动回到约 30 天后并写入 DB；退出后删除临时行。原 7 用户与常用 Android 会话未触碰。
- **仍待补齐（不夸大）**：TOTP/Passkeys（新设备/敏感操作二次验证）、Android Keystore 加密存储、CSP/XSS 收敛、Cloudflare WAF/边缘限流、登录失败集中审计与异地提醒、release 签名 APK；管理员应使用强且唯一密码并开启 Cloudflare/GitHub 2FA。

### 3. 测试/版本/部署

- **pytest 136 passed**（新增/更新：滑动续期阈值与空闲过期、IP+账号限流、基础安全头；原 133 + 3）；dev `scripts/verify.py` **31/31 PASS**（3.9.1/schema 12）。
- **原生壳 Playwright 模拟 19/19 PASS**：默认固定域、无自动弹窗、旧 trycloudflare 迁移、离线内联提示、手动高级设置与折叠口令字段。
- **生产真实链路 33/33 PASS**：`/api/health`=3.9.1/schema 12；根页 `app.js?v=3.9.1`；安全头含 HSTS；无口令登录；生产 DB 滑动续期实测通过；模拟原生壳登录成功（从打开到登录完成约 8.9s，全量 universe 25.7s，受外部隧道链路影响）；无 JS 错误；所有测试会话均已撤销清除。
- **版本/产物**：`3.9.1` / schema `12` / APK `3.9.1(versionCode 41，4.11MB，同签名)` / EXE `82.76MB` / SW `quantdesk-shell-v3.9.1` / `app.js?v=3.9.1`。EXE 构建于 19:56:07，APK 19:52:15。
- **生产部署（19:56–19:58）**：`scripts\update_backend.ps1 -NoToken`，保留命名隧道/固定域名；后端与看门狗更新，公网 `/api/health` 200 = 3.9.1/schema 12。部署窗口内 Cloudflare 边缘 QUIC 于 19:57:52–19:58:09 短暂重连（外部 502/530），cloudflared 自动重连后恢复；随后生产核验全部通过。**开机自启/隧道脚本无需改动。**
- 手机端：安装 **3.9.1 APK**（同签名覆盖安装）后，App 自动使用内置固定地址；旧 trycloudflare 地址自动迁移；若原登录会话仍有效可直接进入，否则只需输入一次个人账号密码。以后改版仍用 `scripts\update_backend.ps1 -NoToken`。

## V3.9 交付（2026-12-28 晚）：打开秒开 · 自动刷新 · 设备级登录去重（schema 12）· 固定域名 Named Tunnel

> 历史版本记录（V3.9.0）；当前最新版本为 V3.9.6。

> 针对用户本轮 4 项反馈：① 每次打开要等“接入获取信息”；② 每次打开都是上次行情；③ 同一设备不同网页/不同 APK 版本被算成多台设备，登着登着就满了；④ 固定公网地址（自有域名 + Cloudflare Named Tunnel；已在 DigitalPlat 选到 `quantai.dpdns.org`）。临时隧道 16:56 重启后旧地址失效；**已于 18:52 切换到固定地址 `https://quantai.dpdns.org`（Cloudflare Named Tunnel，`quantdesk`）**。

### 1. 打开更快 + 每次最新
- **两段加载**：`GET /api/market?lite=1` 先返回 advanced/short_term/meta（不含 5MB universe，解码约 1.6MB），渲染终端；后台再取完整 `/api/market` 补全 universe/全市场选股，不阻塞首屏。
- **缓存优先秒开**：最近轻量快照（去 universe、去 AI 数据、按用户 id 隔离）存 IndexedDB；再次打开先用缓存渲染，同时拉最新并重绘；实测本地/阻断行情 API 时缓存重载 **0.13s** 仍显示数据。首次打开仍需下载轻量快照，速度取决于隧道链路。
- **SW**：stale-while-revalidate（页面/CSS/JS 用缓存秒开并后台更新；`app.js?v=3.9.0` 版本化；API 永不缓存）；`/api/auth/me` 与 `/api/auth/status` 并行少一次往返；**登录/注册成功后原地进入终端（不再整页 reload 重下外壳）**。
- **自动刷新**：`__main__.py` 调度线程 + `service.maybe_auto_refresh`：交易日 09:10–15:10 快照 >90s 后台刷新；15:10 后若早于当日 15:05 收盘补刷一次；周末/盘前保留最近收盘。访问 `/api/market` 或 `/api/market/meta` 且过期时非阻塞触发刷新（普通成员打开也生效，不再等管理员手点）。`QUANTDESK_AUTO_REFRESH=0` 可关闭；pytest 下自动禁用。
- **轻量轮询**：前端每 10 秒请求 `/api/market/meta`（数百字节，含 fetched_at/refreshing/market_status），仅变化时重拉完整行情；打开后 2.5 秒额外探测一次；刷新完成后自动重绘并提示“实时行情已更新”。手动“刷新全市场”按钮保留（管理员强制刷新）。

### 2. 同一设备只算一台：`device_id`（schema 12）
- 每浏览器/APK 安装生成稳定 `quantdesk_device_id`（localStorage；同源多标签页共用、APK 覆盖升级保留）；登录/注册随请求提交。
- `user_sessions.device_id`（schema 12 自动迁移）；同 `user_id+device_id` 再次登录先撤销本设备旧会话再计数；升级前旧会话首次以相同 User-Agent 登录时替换一条；不同设备仍各自计数并受上限约束。
- 登录上限生产由 3 调为 **5**（管理员后台可调 1–10）。旧 APK 仍可登录（不带 device_id、不去重），**更新到 3.9.0 APK 后生效**。
- 实测：同设备连续两次登录均 200、旧 token 立即 401、active 仅 1 个；不同设备超限仍 409；`/api/auth/sessions` 返回 device_id。

### 3. 固定公网地址（Named Tunnel）下一步
- 完整步骤见 [docs/NAMED_TUNNEL_SETUP.md](docs/NAMED_TUNNEL_SETUP.md)，脚本 `scripts\setup_named_tunnel.ps1`：执行 `cloudflared tunnel login` → 创建/复用 `quantdesk` → `tunnel route dns -f` → 写 `cloudflared-named.yml` → 停旧 Quick Tunnel、启命名隧道、验证 `https://<域名>/api/health`；`watch_backend.ps1` 已支持守护命名隧道（掉线自动拉起、地址固定）。
- **DigitalPlat 弹窗现在怎么填**：不要用默认 `ns1/ns2.digitalplat.net`。先到 Cloudflare（dash.cloudflare.com）添加域名 `quantai.dpdns.org`（Free 套餐），拿到 Cloudflare 分配的两个 nameserver（如 `xxx.ns.cloudflare.com`、`yyy.ns.cloudflare.com`），回填弹窗 NS1/NS2 → 注册（免费名额，如需账户验证按提示）→ 等 Cloudflare 显示 **Active**。之后在这台电脑登录 Cloudflare 账号，运行：
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_named_tunnel.ps1 -Hostname quantai.dpdns.org
  ```
  浏览器弹出授权页时选 `quantai.dpdns.org` → Authorize 一次即可。完成后手机“服务器连接”改为 `https://quantai.dpdns.org`（口令留空）；以后改版用 `scripts\update_backend.ps1 -NoToken`，域名永不再变。
- **已完成切换（2026-12-28 18:52，Cloudflare 账号已授权）**：域名 `quantai.dpdns.org` 的 NS 为 Cloudflare（`haley.ns.cloudflare.com`/`agustin.ns.cloudflare.com`，Cloudflare 显示 Active）；创建命名隧道 `quantdesk`（ID `bab5a6d5-156c-445a-9a0b-10dc009ba1af`），CNAME 已绑定 `quantai.dpdns.org`，`cloudflared-named.yml` 指向 `http://127.0.0.1:8765`；旧 Quick Tunnel 已停止，`remote_url.txt`=`https://quantai.dpdns.org`、`remote_provider.txt`=`cloudflare_named`。公网实测：`/api/health` 200=3.9.0/schema 12、`/api/auth/status` user_count=7、无登录 `/api/market` 401、根页面 200；**看门狗实测**：18:52:48 杀掉命名隧道，18:53:03 自动拉起、18:53:09 固定域名恢复。固定域名当前速度：`/api/health` 约2.0s、`?lite=1` 约4.4s、完整行情约7.4s（外部链路仍慢，缓存优先/轻量轮询已缓解重复打开）。访问口令层关闭、账号登录强制、自助注册关闭、`max_sessions_per_user=5`。

- **开机自启（已完成并实测）**：注册计划任务因无管理员权限被拒绝，已用**启动文件夹快捷方式**（`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\QuantDesk Named Tunnel.lnk`）→ 隐藏运行 `C:\Users\Public\QuantDesk\start_named_stack.ps1`，统一拉起 后端(8765) + 命名隧道(`quantdesk`) + 看门狗。实测 19:00:46 结束全部相关进程 → 运行启动脚本 → 19:00:57 固定域名恢复 200（约 10–17s）；日志 `startup.log`。重装/更新：`scripts\install_startup.ps1`；手动测试：`scripts\start_named_stack.ps1`。需 Windows 用户登录（可锁屏）；“无需登录/系统服务级”需管理员权限。

### 4. 测试/版本/部署
- pytest **133 passed**（新增 `tests/test_v39_features.py` 5 项：自动刷新阈值、schema 12/device_id 迁移、设备替换/旧UA/上限、lite+meta 接口、后台刷新线程）；dev `verify.py` **31/31 PASS**（3.9.0/schema 12/14 策略）。
- 版本 **3.9.0**、schema **12**、APK **3.9.0(versionCode 40，约4.2MB，同签名)**、EXE 约82.7MB、SW `quantdesk-shell-v3.9.0`；`dist\使用说明.txt` 已含 V3.9 更新说明。
- 生产：经 `update_backend.ps1 -NoToken` 替换（保留隧道），DB 自动迁移 schema 12；随后完成 Named Tunnel 切换（固定域名 `https://quantai.dpdns.org`）与登录自启配置（启动脚本冷启动实测恢复固定域名）；7 用户/14 报告/会话保留；`max_sessions_per_user=5`；公网 `/api/health` 200=3.9.0/schema 12；同设备重复登录旧 token 401；`?lite=1` universe_omitted=true、完整版 universe 7449；`/api/market/meta` 轻量可用。
- **公网速度说明（18:26 实测）**：免费 Quick Tunnel 当前单次小请求 2–5s、冷启动登录→首屏约7s、缓存重载2.7–6.9s（波动大）；本机/局域网 0.13–0.7s。已做缓存优先/轻量首屏/轻量轮询/自动刷新，慢的主要瓶颈是免费隧道链路；切换 Named Tunnel 后再评估，必要时上更优线路/VPS。
- 注意：公网当前走免费 Quick Tunnel，外部链路速度波动大（本机/缓存命中快；首次冷加载可能数秒到十几秒）。切换到 Named Tunnel 后使用固定域名；如仍慢，可进一步换更优线路/VPS（见部署文档）。

## V3.8 本轮交付（2026-12-28 午间）：刷新修复与提速 · 五项导航 · 短线强势/涨停观察 · 规则交易 · 过热软扣分 · 研究候选

> 针对用户本轮 5 项反馈：手机刷新 `NoneType.__format__` 失败且约 20s 太慢；底部 7 项太多；昨日第 1 顶点软件今日 -5.18%、第 3 盐田港 +2.68%、梅雁吉祥再涨停；条件单只限价格、未与规则策略一体化（同花顺 AI 口令缺股票名称/买入/卖出）；希望结合多源/历史数据探索更高胜率与收益的短线打法。完整盘中复盘与数据表见 [DAILY_REVIEW_2026-12-28.md](docs/DAILY_REVIEW_2026-12-28.md)，研究见 [STRATEGY_RESEARCH.md](docs/STRATEGY_RESEARCH.md) §9 与 [docs/V38_QUANT_RESEARCH.md](docs/V38_QUANT_RESEARCH.md)。

### 1. 刷新失败根因 + 提速
- **根因**：`quantdesk/service.py::_strategy_reasons` 对盘中缺失字段（大单平均成本、主力成本等为 `None`）仍用 `:.2f` 格式化，`TypeError: unsupported format string passed to NoneType.__format__` 中断整次刷新（复现 `build/v38_refresh_repro.txt`）。修复：新增 `_fmt_num` 安全格式化，覆盖涨跌幅/成交额/量比/换手/主力成本/大单成本与浮盈/分钟热力等；缺失转“—”，不再抛异常；修复后 60/60 深研、60/60 分钟热力、刷新成功。
- **提速**：A股快照 16 路 + 基金宇宙并行（基金磁盘缓存 10 分钟复用）；K线 24 路 + 30 分钟缓存；分钟 32 路并发 + 最多等 8s + 后台补全；深研拆阶段（报价→分钟→**仅缓存组装**→慢缓存**组装后**后台预热，避免 GIL 争用把组装拖到 28.8s）；指数/情绪/基金深研并行；8 秒冷却。**实测：热刷新 13.5s（原 17.5–20.8s）、重启后冷分钟 17.6s、8 秒内重复点击 0.47s**；部署时已预刷新生产快照。

### 2. 五项导航
- 底部/侧栏：**决策 / 选股 / AI策略 / 交易 / 我的**（AI 居中，移动端不换行、安全区不变）。
- 选股：全市场选股（默认）/ 深研因子 / **短线强势**；交易：**规则交易（默认）** / 策略库 / 影子盘 / 复盘 / 条件单·实盘；原指南仍可在规则交易页与使用说明查看。
- 个股抽屉新增“制定交易规则”按钮（顶部 + 移动底部粘性条）；返回键层级更新（弹窗→K线全屏→抽屉→搜索→子标签→子层→一级模块 exit）；管理后台不变。

### 3. 选股模型：过热只软扣分 + 短线强势/涨停观察
- **过热只软扣分，不硬拦截**：`advanced` 新增 `overheat_penalty`(0–3)、`action_score=final_score−penalty`、`risk_flags`、`risk_level`(normal/watch/high)、`position_multiplier`(1.0/0.5)、`entry_note`；`final_rank`/`action_plan`/`min_score` 按执行分。标签=[5日涨幅≥15%、RSI≥70、获利盘≥85%、现价高于主力成本≥10%、今日涨幅≥7%]，`penalty=min(3, 标签数+(5日≥20%?1:0))`；3+ 标签或极端读数 → high+建议半仓。`execution_ok` 不再因过热为 False。**不保证避跌**：顶点软件按新公式扣 2.0（85.6→83.6），盐田港扣 2.0（84.3→82.3）；研究显示过热≠会跌，真正负期望的是次日高开>7% 追进（-2.00% vs 对照 +0.27%）。
- **短线强势 Top20**：非涨停、非 ST/新股，成交额≥1.5亿、价格≥2元、流通市值≥20亿；综合当日+5日主力净流入率、涨幅、量比/换手、RSI/均线；输出 short_score/tags/risk_flags/metrics；明显过热/极端者剔除或降权。
- **涨停·首板观察**：今日涨停池 41 只（首板 37/2 板 3/3 板 1；天融信 3 板；梅雁吉祥 2 板）；展示连板标签、封板资金、炸板、换手、行业、风险标签；首板优先；**仅观察/复盘，不是自动买入推荐**。首板研究同时展示 13 日小票样本（首板 538 次、胜率 43.3%、均值 -0.69%、大面 18.8%、再涨停率 12.6%、按日聚类 -0.25% 不显著）与 116 池 2 年样本（823 次、+0.71%、54.3%；幸存者偏差+强势区间，方向相反）。

### 4. 规则交易：条件单与规则策略一体化
- 新增 `quantdesk/trade_rules.py` 与 `POST /api/trade/rule-plan`、`/api/trade/plans` CRUD（schema 11 `rule_trade_plans`，每用户独立；登录即可用，普通成员亦可用；不代下单、不登录同花顺/券商）。
- 生成内容：**同花顺口令**（`股票名（代码）：…时买入，…时卖出；风控：…`，解决同花顺 AI 编辑助手因缺股票名称/买入/卖出描述而生成失败；附简化版）、精确规则（含 `max_hold_days`/`max_entry_gap_pct`/`entry_filter`）、止损价/移动止盈、回测摘要（含资金流策略 7–9 月校准段/10–12 月验证段说明）、券商/同花顺设置清单、风险提示。
- 前端：选股/短线卡片/抽屉→交易→规则交易预选股票与策略→生成→复制口令→保存到“我的交易计划”→状态（待设置/已在券商或同花顺设置/已触发或已成交/已取消/已过期）/备注/删除。
- 边界：同花顺/券商无面向个人的官方自动交易 API；规则交易只生成规则与口令、到价风控价位与设置清单；价格条件单保留为“到价风控单”。QMT 真实账户流程不变。

### 5. 策略库 14 条 + 3 个研究候选（高风险，仅小仓；含追高/打板）
- 新增 `v38_flow_mom_strong`（研究候选 · 短线资金强势·2日）、`v38_flow_mom_cool`（研究候选 · 短线资金动量+过热过滤·2日）与 **`v38_aggressive_chase`（研究候选 · 追高/打板强势·2日，极高风险；2026-12-28 下午按用户偏好追加）**：`group=short_term`、`flow_required=True`、`max_hold_days=2`、`max_entry_gap_pct=5.0`、`stop_loss_pct=0.05`、`backtest_window=["2026-07-03","2026-12-25"]`；资金流仅 120 日、全部位于验证区间、无独立长期训练期，**不标 validated、不保证收益**。
- 引擎支持 `max_hold_days`（到期次日开盘卖）、`max_entry_gap_pct`（高开超限跳过）、`score`/`rank` 同日排序、`sell=None`；`indicators` 新增 `main_net_rate/main_net_5d/main_net_5d_rate/cost_dev_pct/limit_up_today`。
- **追高/打板候选 `v38_aggressive_chase`**（今日涨幅≥7%，含涨停/打板；当日+5日主力净流入；量比≥1.5；成交额≥3亿；按5日主力净流入率排序；T+1 开盘不涨停且高开≤9%可追；持有2日或收盘-5%止损；`max_entry_gap_pct=9.0`）：120日窗口 **+44.45%**/回撤 **-11.12%**/144笔/胜率52.1%，7–9月校准 +1.35%、10–12月验证 **+43.61%**（基准 -7.02%）。**仅120日样本、强势区间、阈值事后选择、多重比较；回测按T+1开盘成交（开盘涨停不可买，未模拟盘中打板排队/炸板）；极高风险，不保证收益。**
- 回测（116 池、含费用/印花税/滑点、T+1 开盘、涨停不可买、高开>5% 不追）：strong 全期 **+14.50%**/回撤 **-21.45%**/221 笔/胜率 46.2%/均笔 +0.52%，7–9 月 +2.00%、10–12 月 +12.60%；cool **+3.88%**/-15.20%/142 笔/37.3%/+0.16%，7–9 月 -4.62%、10–12 月 +9.90%；同窗口基准 -7.02%。**没有稳健正期望的短线策略**；B1 突破 OOS 为负、C2 首板显著跑输基准且与 13 日证据矛盾、连板无正期望 → 不写入自动买入；成本是短线最大侵蚀（A2 零成本 +11.70%→净 +3.88%）。
- 数据：`scripts/import_flow_cache.py` 将 `build/v38_flow_cache.json`（116 只×120 日新浪四档资金流，万元）幂等导入 `fund_flow_daily`；生产回测引擎复现研究数字。研究脚本/报告在 `build/`（`v38_quant_research.md` 610 行）。

### 6. 测试、构建与部署（2026-12-28 午间）
- **pytest 128 passed**（109 原有 + 19 新增 V3.8：schema 11/迁移、None 安全、软过热与刷新、short_term、规则计划/CRUD/权限/隔离、引擎 max_hold/gap/rank、策略详情回填、情绪缓存；下午热更新后更新了 14 策略/3 研究候选与数据健壮性断言，仍全绿）；前端冒烟 **61/61** + 移动端 390/360 E2E/返回键/K线回归（详见 `build/v38-*.txt`）。
- **截图**：`screenshots/v3/96–111`（手机：短线强势·涨停观察、资金强势 Top20、首板双样本、规则交易生成/简化口令/回测/清单/我的计划、抽屉制定规则、策略库/研究候选详情、我的；桌面 1440：决策、短线强势、首板双样本、策略库/详情、规则交易、影子盘/账户弹窗）。截图使用本地示例库（林知远/周明/陈研），未包含真实公网地址/口令。
- **版本**：EXE/前端 **3.8.0**、APK **3.8.0(versionCode39)**、SQLite **schema 11**、Service Worker `quantdesk-shell-v3.8.0`（含 v9/v10.css）。`dist/QuantDesk.exe`（约 82.7MB）、`dist/QuantDesk-Mobile-Android.apk`（约 4.2MB，debug 签名与旧版一致）。
- **生产部署（2026-12-28 12:46–12:47 实测）**：Public 库自动迁移 schema 10→11，保留 7 个账号/9 个会话/对话/设置（当前主用管理员为超级管理员）；导入 116 只研究资金流（`fund_flow_daily=26280`）、补 2 条策略报告（报告总数 13；下午热更新后 14）；保留原 cloudflared 隧道与公网地址（仅重启后端、未重启隧道），口令不变。公网 `/api/health`=3.8.0、schema 11、market_loaded、缓存 12:46:16 预刷新；根页面 200 且为 V3.8；无口令/未登录均 401；`/assets/v10.css` 200。因生产管理员口令仅用户掌握，生产未跑登录后的完整 `verify.py`；dev 8791 **verify 31/31 PASS**（`build/v38-verify-dev.txt`），生产核对日志 `build/v38-prod-verify.txt`。详见 [DAILY_REVIEW_2026-12-28.md](docs/DAILY_REVIEW_2026-12-28.md) §6.1。

### 7. 2026-12-28 下午热更新（用户偏好 · 取消访问口令 · 改版不换地址 · GitHub CLI）

- **允许追高/打板（可选）**：按用户“规则限制太严、可考虑追高/板”的偏好，新增 `v38_aggressive_chase`「研究候选 · 追高/打板强势·2日（极高风险）」并加入策略库（14 条：9 示例 + 2 验证 + 3 研究候选）。条件：今日涨幅≥7%（**含涨停/打板**）、当日及5日主力净流入、量比≥1.5、成交额≥3亿；T+1 开盘不涨停且高开≤9%可追；持有2日或收盘-5%止损。覆盖 2026-12-28 13:31 的涨停观察（44 涨停、首板39/2板4/3板1，梅雁吉祥2板）。回测见 §5。**不进入稳健自动计划，不保证收益；开盘一字板无法在开盘成交，实盘打板还需排队/炸板风险；仅小仓/模拟。** 稳健模型的涨停不追/高开>5%不追默认仍保留，追高/打板由你在规则交易中主动选择该策略。
- **临时取消访问口令**：生产已关闭共享访问口令层（账号登录/会话仍强制），并在 `data\quant\no_access_token.flag` 持久化；`start_remote.ps1` 也识别该标志。为防止公网陌生人注册，**自助注册已临时关闭**（管理员可在后台重新开启）。恢复口令：`scripts\update_backend.ps1 -UseToken`；继续免口令：`scripts\update_backend.ps1 -NoToken`。**注意：口令关闭后公网入口只靠账号密码，请勿公开转发地址；管理员密码已由用户提供用于核验，不写入仓库。**
- **改版保留公网地址**：新增 `scripts/update_backend.ps1`（只替换/重启 `QuantDesk.exe`、不触碰 cloudflared、保留原 URL，自动启停看门狗）与 `scripts/watch_backend.ps1`（后端掉线自动重启，不重启隧道）。已用该脚本部署下午版，原公网地址未变。**真正的“静态公网 IP/永久地址”**：免费 Cloudflare Quick Tunnel 在隧道进程退出/重启或电脑重启后仍会换地址；要永久固定需自有域名 + Cloudflare Named Tunnel / Tailscale Funnel / ngrok 静态域名，或租用带静态公网 IP 的云服务器（本机无法免费变出静态 IP）。
- **GitHub 侧边栏提醒**：`未找到 gh 命令` 是编辑器/客户端的 GitHub 集成提示，不影响 QuantDesk 服务与 git push。已安装 GitHub CLI（winget v2.108）并用本机已保存的 GitHub 凭据登录（`gh pr list` 正常；缺少 `read:org` 仅影响组织相关功能，需要时可 `gh auth refresh -h github.com -s read:org`）。如侧边栏仍显示旧提示，重启对应编辑器/客户端。
- **实测**：无口令下无痕浏览器打开→账号登录→5 导航正常、无 JS 错误；策略库/接口 14 条（含追高/打板候选）；看门狗：手动结束后端后约 14s 自动恢复、公网 URL 不变；管理员手机端原会话保留（核验用临时会话已撤销）。
- **数据/部署**：生产 13:31 刷新成功（客户端 12.15s、服务端 9.48s；44 涨停；稳健候选 达梦/雷赛/蔚蓝 等；计划 雷赛智能100股+蔚蓝锂芯600股）；报告写入 14 条（含 `v38_aggressive_chase`）；`amount_yi` 特征已加入生产 `compute_features`。策略库 14 条、`verify.py` 对应更新。

---

## V3.7 交付（2026-12-27晚）：我的 · K线一年可缩放 · 超级管理员与登录上限 · 返回键 · 管理后台无缝切换

> 这 6 项来自你的手机截图反馈：①管理后台↔客户端反复连接 ②超级管理员（不可删除）+ 账户登录数量限制 ③K线不能缩放、不清晰、只能看到2026年7月 ④手机返回键直接回桌面 ⑤×与股价重叠 ⑥“设置”改“我的”并加必要功能。完整账号/权限/上限见 [ACCOUNTS_AND_ADMIN.md](docs/ACCOUNTS_AND_ADMIN.md)，手机细节见 [MOBILE_APP.md](docs/MOBILE_APP.md)。

**V3.7 截图：** [我的·超级管理员](screenshots/v3/85-mobile-my-super-390.png) · [我的·普通成员](screenshots/v3/86-mobile-my-member-390.png) · [抽屉头部：×与股价分离](screenshots/v3/87-mobile-drawer-header-390.png) · [近一年K线](screenshots/v3/88-mobile-kline-year-390.png) · [全屏K线/十字光标](screenshots/v3/89-mobile-kline-fullscreen-390.png) · [管理后台概览](screenshots/v3/90-admin-v37-overview-1440.png) · [超级管理员与受保护操作](screenshots/v3/91-admin-v37-users-super-1440.png) · [账号/设备上限设置](screenshots/v3/92-admin-v37-settings-limits-1440.png) · [普通管理员受限视图](screenshots/v3/93-admin-v37-opsadmin-users-1440.png) · [普通管理员只读设置](screenshots/v3/94-admin-v37-opsadmin-settings-1440.png) · [第3台设备登录被拒（409）](screenshots/v3/95-mobile-login-limit-390.png)

### 1. 管理后台↔客户端反复连接（根因+修复）
- **根因**：浏览器端“进入管理后台”打开的是 `API_BASE + "/admin"`。当客户端页面由局域网/本机地址提供、而 API_BASE 指向公网或另一个 origin 时，`/admin` 在另一个 origin 打开，读不到当前 origin localStorage 里的服务器地址/访问口令/会话 → 后台要求重新连接/登录；返回客户端时若地址/会话又变，就再次要求连接。
- **修复**：浏览器端始终打开**同源** `/admin`（Capacitor 原生仍 `/admin.html`），同源页面共享 localStorage；管理端继续用其中保存的 API_BASE/口令/会话调用实际 API；后台“返回终端”同源返回 `/`（原生 `/index.html`）。主应用/管理端监听 `storage` 与 `focus/visibilitychange`：跨标签退出/切换账号/切换服务器自动回到正确登录或连接页。
- **实测**：页面 `http://127.0.0.1:8791`、API 设为 `http://localhost:8791`（不同 origin）→ 登录 → 打开管理后台直接进入概览（无连接页/登录页）→ 返回客户端仍保持登录；在另一标签退出后切回自动回登录页。

### 2. 超级管理员与登录/账号数量限制
- **超级管理员**：首个初始化账号自动成为超级管理员（接口 `is_super: true`，角色仍为 `admin`）；现有库迁移时最早创建的启用中管理员自动成为超级管理员，原用户/对话/参数不动。**任何人（包括自己）都不能删除、停用或降级超级管理员**（后端403 + 管理端禁用）；超级管理员可管理其他管理员和系统设置；忘记密码用 `scripts/reset_admin_password.py`，需要转移最高权限用 `scripts/set_super_admin.py --username <启用中的管理员>`。
- **普通管理员**：可进入后台、管理普通成员（创建/改显示名/重置密码/停用启用/删除/撤销会话）；不能创建/提升/修改/删除管理员、不能撤销管理员会话、不能改系统设置（API 403 + 管理端对应按钮禁用/只读并显示原因）。
- **登录数量限制**：`max_sessions_per_user` 默认 **3**（1–10，可在“管理后台→系统设置”由超级管理员调整）。同一账号已有 N 台设备在线时，第 N+1 台登录/注册自动登录返回 HTTP 409：“该账号最多同时在 N 台设备登录…请先在‘我的 → 登录设备’中退出其他设备，或联系管理员在管理后台撤销会话。” 旧设备会话保持有效；在“我的→账号与安全→我的登录设备”或管理后台撤销一台后即可重新登录。
- **账号数量限制**：`max_users` 默认 **20**（1–500，且不得低于当前账号数）。达到上限后自助注册和管理员新建账号都返回 409，需超级管理员调高；“系统设置”显示 `已使用 X / 20`。首个初始化账号不受限制。
- **接口**：`GET /api/admin/settings` → `{allow_registration,max_users,max_sessions_per_user,user_count,can_edit}`；`PATCH` 仅超级管理员、可只传要改字段；`/api/auth/status` 增加 `max_users/max_sessions_per_user/registration_full`；`/api/auth/me` 增加 `limits/active_sessions`；`/api/auth/sessions` 增加 `limit`；`/api/admin/overview` 增加 `viewer/stats.super_admins/limits`；`/api/admin/sessions` 带 `is_super`。
- **界面**：“我的”资料头、桌面头像/账号弹窗、管理端用户/会话都显示“超级管理员”徽章；普通管理员视角下管理员行的管理按钮与系统设置输入框禁用并附说明。

### 3. K线：为什么只到2026年7月 + 现在近一年可缩放
- **之前的原因**：不是连接器限制，而是后端 `fetch_kline/get_kline` 默认只保留 **160 根**日K（约8个月），前端又固定只画最近 **120 根**；所以最新到2026-12、最早只能看到2026年7月附近。
- **现在**：默认读取 **300 个交易日**（`KLINE_DAYS=300`），抓取起始日改为“当前日期往前480天”，保证任何月份都取满一年以上；旧160根缓存会自动重抓一次；`/api/stock/{symbol}` 返回最多300根，`history_source` 标明“近300个交易日，约1年以上”。实测 `600570`：**2025-09-29 → 2026-12-25，300根，452天**；`603383` 同样 300 根/452天。新上市股票不足300根时按实际返回。
- **前端体验**：默认展示近一年（约250根），标题旁显示实际日期范围与交易日数；范围快捷 `3月 / 6月 / 1年 / 全部`；`＋ / − / 重置`；移动端双指捏合缩放（以中点为锚）与单指横向拖动平移（竖向仍可滚动抽屉），桌面滚轮缩放/拖动；全屏放大按钮（移动端把图表放大到全屏浮层）；鼠标悬停与触屏点按/长按显示十字光标+OHLC/涨跌幅 tooltip，并限制在图表内不裁切；canvas 按 devicePixelRatio 重绘、字体加大、250根时按可用宽度自适应蜡烛宽度、全屏/旋转时重绘。
- **筹码模型**：仍是最近 **160 日**换手衰减（与展示窗口分开，不改变原有因子口径）。

### 4. 手机返回键：子页面→上一级，一级模块→桌面
- **原因**：APK 里没有拦截 Android 返回键，系统默认直接退出 Activity 回桌面。
- **原生**：`MainActivity` 用 `OnBackPressedDispatcher` 拦截返回，执行页面 `window.__handleAndroidBack()`；页面同步返回 `'handled'` 只关闭当前层，返回 `'exit'`（或函数缺失/异常）才调用 `moveTaskToBack(true)` 回桌面并保留App状态；`AndroidManifest` 显式关闭 predictive back 兼容旧设备。
- **客户端层级**：最上层打开的弹窗（账号/我的/策略/LLM/服务器/回填/条件单等）→ 关闭；个股抽屉 → 收起；搜索下拉 → 关闭；策略模拟的策略详情 → 回策略列表；策略模拟子标签（运行/复盘/指南）→ 回策略列表；交易账户详情 → 回账户列表；其他子层同理；都在一级导航模块（决策终端/全市场选股/深研因子/AI策略中枢/交易账户/策略模拟，“我的”弹窗关闭后）或登录页 → 才 `exit` 回桌面。**一级模块之间不互相回退**。
- **管理后台**：有弹窗先关闭；否则返回客户端（原生 `/index.html`，浏览器 `/`）。网页层返回逻辑已自动化验证；返回键与双指捏合依赖真机/模拟器，本机无 Android 设备可装，已编译进 APK，请真机确认。

### 5. 抽屉排版：× 不再压住股价
- 关闭按钮从 `position:fixed`（相对视口）改为抽屉头部正常流中的独立列（sticky 头部），与股价/名称不再重叠；点击区 ≥44×44、安全区顶部留白、焦点可见；窄屏名称/代码/板块与价格/涨跌合理换行，加载中与加载失败状态同样有正确位置的关闭按钮。
- 覆盖宽度：320 / 360 / 390 / 414 / 430px 与 1440px 桌面；审计关闭按钮与价格/名称的矩形不相交、无横向溢出、无 JS 错误。

### 6. “设置”→“我的”
- 底部第7项改为 **我的**（个人轮廓图标），位置不变、AI 仍居中；点击打开个人中心：资料头（头像首字、显示名、@用户名、**超级管理员/管理员/普通成员**徽章、当前服务器、已登录设备数/上限）；分组“账号”（账号与安全=改密/我的登录设备、退出登录）、“设置”（服务器连接/访问口令、策略参数、AI模型设置[管理员]、刷新全市场[管理员]、管理后台[管理员]）、“其他”（关于 3.7.0/schema 10）。普通成员自动隐藏管理员项；设置类功能全部保留在“我的”里；桌面顶部头像与“账号与安全”弹窗同步显示角色与登录限制。

### 7. 实测与版本
- 后端：**pytest 109 passed**（V3.6 83项 + V3.7 新增 `tests/test_v37_super_limits.py` 26项：schema10迁移/超管保护/权限优先级/设置校验/账号与设备上限/K线300/恢复脚本子进程等）；`python scripts/verify.py --url <url> --token <口令> --username <管理员> --password <密码>` 在8791全部 **24/24 PASS**（3.7.0/schema 10、超级管理员、设置与限制、300根K线/452天、原有策略/模拟/复盘/审计全部通过）。
- 前端：管理端 **221/221**（核心/权限/上限 155 + 跨源/跨标签/返回键/移动 66，`build/v37-admin-*-report.txt`）；客户端 **443/443**（UI/角色/个人中心/同源后台 `v37-ui-test.py` 134、返回键层级 `v37-back-test.py` 57、K线 `v37-kline-test.py` 72、抽屉排版 `v37-drawer-test.py` 132、限制闭环 `v37-limits-test.py` 26、注册/成员 `v37-register-test.py` 22）；负责人集成 E2E **76/76**（跨 origin `127.0.0.1→localhost:8791` 登录→同源 `/admin` 自动进入→返回免登录→跨标签退出/登录同步→后台返回键；我的/成员隐藏/返回键层级/K线300+250+范围+缩放+滚轮+拖动+双指+全屏；320/360/390/414/430/1440 抽屉×不重叠；设置保存、第3台设备409、普通管理员越权403）。
- 截图：`screenshots/v3/85–95`（我的超管/成员、抽屉头部、近一年K线、全屏K线、管理后台概览/超管用户/上限设置/普通管理员受限与只读、手机第3台设备登录被拒）；管理端截图已脱敏网络地址，演示账号为本地示例库（林知远/周明/陈研）。
- 版本：EXE/前端 **3.7.0**、APK **3.7.0(versionCode38)**、SQLite **schema v10**、Service Worker `quantdesk-shell-v3.7.0`。
- 升级迁移：旧库自动加 `super_admin` 并把最早管理员设为超级管理员；`settings.json` 与对话保留；既有用户无需重注册/改密；默认上限 20 用户 / 每账号 3 台设备，可在“系统设置”调整。
- **公网部署（2026-12-27 23:05）**：V3.7.0 EXE（schema 10）已覆盖部署到 `C:\Users\Public\QuantDesk` 并重启独立远程窗口（Cloudflare Quick Tunnel；当前地址/口令以远程窗口与 `remote_url.txt`/`access_token.txt` 为准，不写入仓库）。Public 库自动从 schema9 迁移到 schema10，原有账号/对话/消息保留；迁移时最早创建的启用中管理员自动获得超级管理员标记，随后已按实际使用通过 `scripts/set_super_admin.py` 将超级管理员指定为当前主用管理员账号（见交付说明，不写入仓库）；当前 7 个账号，默认上限 20 用户 / 每账号 3 台设备，自助注册开启（可在“系统设置”调整）。公网验证：外部抓取根页面 200、标题为 V3.7（无 LocalTunnel 拦截页/511）；无口令 401、带口令 200（3.7.0/schema10）；`/api/auth/status` 返回新 limits；未登录 `/api/market` 返回401 `login_required`；`/admin` 登录页可打开；CORS 预检允许 PATCH/DELETE 且放行 Capacitor/局域网来源；公网登录页正确显示 V3.7 登录门（未提交任何生产账号密码）。

---

## 0. V3.6 本轮交付：数据库账号注册/登录 · 多用户隔离 · 独立管理后台

> 完整说明（角色矩阵、数据归属、多端冲突模型、地址固定方案、管理员密码恢复）见 **[docs/ACCOUNTS_AND_ADMIN.md](docs/ACCOUNTS_AND_ADMIN.md)**。首次使用：打开页面 → “初始化管理员账号”（旧对话/参数自动归属该管理员）→ 管理后台创建成员账号或允许自助注册。

**V3.6 截图：** [登录页](screenshots/v3/72-desktop-login-1440.png) · [首次初始化管理员](screenshots/v3/73-desktop-setup-admin-1440.png) · [手机登录](screenshots/v3/74-mobile-login-390.png) · [管理后台概览](screenshots/v3/75-admin-console-overview-1440.png) · [用户管理](screenshots/v3/76-admin-console-users-1440.png) · [手机管理端](screenshots/v3/77-admin-console-mobile-390.png) · [账号与安全](screenshots/v3/78-account-security-1440.png) · [成员交易账户锁定](screenshots/v3/79-member-mobile-paper-locked-390.png) · [成员策略实验室只读](screenshots/v3/80-member-mobile-lab-readonly-390.png) · [登录会话与设备](screenshots/v3/81-admin-console-sessions-1440.png) · [系统设置/角色边界](screenshots/v3/82-admin-console-settings-1440.png) · [手机设置](screenshots/v3/83-member-mobile-settings-390.png) · [手机注册](screenshots/v3/84-mobile-register-390.png)

> 管理端截图为本地演示库（示例账号 admin/member）；公网/局域网地址已做脱敏占位，真实地址以远程窗口为准。管理员登录入口：右上角头像 → 管理后台，或 `/admin`。

### 0.1 数据库账号体系（schema v9）
- 新增表：`users`（用户名/显示名/角色/状态/密码哈希/最近登录）、`user_sessions`（设备会话，存token哈希/IP/UA/时间/撤销）、`user_settings`（每人策略参数）、`system_settings`（注册开关等）、`admin_events`（管理操作日志）；`ai_conversations` 新增 `user_id`，旧数据保留并在首次初始化管理员时认领。
- 密码与安全：PBKDF2-HMAC-SHA256 240,000次+随机盐；会话 token 256-bit 随机且只存 SHA-256；30天过期；停用/重置密码/改密立即撤销会话；登录失败限流（5分钟10次→429）；管理员不能停用/降级/删除自己或最后一个启用中的管理员；删除用户级联删除其对话/消息/设置/会话。
- 认证 API：`GET /api/auth/status`、`POST /api/auth/register|login|logout|change-password`、`GET /api/auth/me|sessions`、`DELETE /api/auth/sessions/{id}`。远程模式仍叠加服务器访问口令（`X-QuantDesk-Token`），用户会话走 `Authorization: Bearer`；两者分层，互不混淆。
- 首次初始化：无用户时页面进入“初始化管理员账号”，第一个账号为 `admin` 并继承旧对话与 `settings.json` 参数；密码由用户自己设置，不写死在代码/文档。忘记唯一管理员密码时本机执行：`python scripts/reset_admin_password.py --username admin`。

### 0.2 多手机/多用户：是否冲突、如何独立识别
- **不同账号**：AI 对话、策略参数、会话完全独立；互不可见（跨用户访问对话返回404，`/api/market` 与 `/api/ai/latest` 只带自己的最新报告/参数）。
- **同一账号多设备**：共享对话/参数，但每台设备是独立会话；退出登录只撤销当前设备；“账号与安全→我的登录设备”/管理端可单独撤销某台设备；改密会保留当前设备并踢掉其他设备。
- **同一账号同时编辑**：最后保存覆盖先保存；同一对话多端同时追问可能交错（不做并发合并）——建议每人用自己的账号、各自新建对话。
- **共享数据**：行情/因子/策略库/影子盘/每日复盘是系统级共享；写操作仅管理员；实盘账户/条件单/模型配置/管理端为管理员专属，普通成员 API 403 + 界面锁定。
- **设备识别**：每次登录记录 User-Agent 摘要、IP、创建/最近活跃/到期时间；管理端可查看在线会话并强制撤销。隧道模式下 IP 可能是本机/隧道出口，仅作辅助识别。

### 0.3 独立管理后台 `/admin`
- 入口：管理员登录主界面 → 右上角账号头像 → “进入管理后台”；直接访问 `/admin`（远程地址后加 `/admin`）；APK 内置 `/admin.html` 与主应用共享登录；手机设置里也有“管理后台”。
- 页面：概览（用户/启用/管理员/在线会话/对话消息/数据库/公网地址/模型）、用户管理（搜索/新增/编辑/重置密码/撤销会话/停用启用/删除）、登录会话与设备（撤销）、系统设置（自助注册开关）、操作日志（初始化管理员、创建/改角色/停用/重置密码/删除/撤销会话/改开关）。
- 普通成员可打开页面但不能进入控制台（显示无权限）；所有 `/api/admin/*` 由中间件强制 admin。
- 主应用账号体验：全屏登录/初始化/注册页（可切换服务器/访问口令）、右上角用户头像与“账号与安全”弹窗（改密、我的登录设备、管理后台入口、退出登录）；手机“设置与工具”新增账号与管理后台项（仅管理员可见）。

### 0.4 主要 API 变化（与 V3.5 的兼容边界）
- **保留**：`/api/market`、`/api/stock/*`、`/api/ai/*`、`/api/settings`、`/api/strategies*`、`/api/sim*`、`/api/review*`、`/api/network`、`/api/health` 等路径不变，但除公开端点外现在需要会话；`/api/settings` 改为当前用户参数；AI 会话接口按当前用户过滤。
- **新增**：账号/会话/管理端 API（见上）；`/api/admin/overview|users|sessions|settings|events`；管理员用户 CRUD、撤销会话/设备。
- **收紧**：`/api/accounts*`、`/api/orders*`、`/api/conditional*`、`/api/automation*`、`/api/audit`、`/api/db/stats`、`/api/refresh`、`/api/llm/config|test`、POST `/api/strategies/backtest`、POST `/api/review/run`、非GET `/api/sim/*`、`/api/admin/*` 仅管理员；普通成员403。
- 验证脚本更新：`python scripts/verify.py --url <url> --token <访问口令> --username <管理员> --password <密码>`（或环境变量 `QUANTDESK_VERIFY_USER/PASSWORD`）；首次未初始化管理员会提示先创建管理员。

### 0.5 公网地址为什么一直变 / 哪里看最新地址
- 免费临时隧道（Cloudflare Quick Tunnel / LocalTunnel / Serveo）**不保证永久固定地址**。重启电脑、关闭远程窗口、网络波动/隧道重连，都会导致地址变化；旧地址自然登不上。
- V3.6 启动器：优先保留 **Cloudflare Quick Tunnel**（没有 LocalTunnel 的“Tunnel website ahead”外网拦截页；即使本机因代理/DNS fake-IP 自检失败，只要隧道已注册就保留），Cloudflare 不可用时才回退 LocalTunnel（优先固定子域名，随机地址会明确提示）→ Serveo。重连期间保留旧 `remote_url.txt` 直到新地址确认；请只开一个远程窗口，重复启动会停掉旧实例，避免互相清理导致URL连续变化。
- **以远程窗口当前显示或 `C:\Users\Public\QuantDesk\data\quant\remote_url.txt` 为准**；地址/口令不写入仓库。若自动重连完成，窗口会打印 `[新公网地址 · localtunnel] ...`，手机端到“服务器连接”更新地址即可（口令一般不变）。
- 永久固定地址需要额外方案：ngrok 免费静态域名、Cloudflare Named Tunnel + 自有域名、Tailscale Funnel、或云主机部署（需你的账号/授权，V3.6未擅自开通）；具体步骤见 [docs/ACCOUNTS_AND_ADMIN.md](docs/ACCOUNTS_AND_ADMIN.md#8-公网地址为什么变--怎么稳定)。

### 0.6 实测与版本
- 后端自动化：**pytest 83 passed**（原 50 项 + V3.6 新增 `tests/test_v36_auth_admin.py` 33 项：密码/会话/多用户隔离/权限矩阵/管理端/删除级联等）；`scripts/verify.py` 对 V3.6 测试实例全部 PASS（管理员登录、schema9/用户、在线会话、管理概览、权限矩阵、AI隔离等）。
- 前端端到端：主应用 **284 项检查全通过**（登录/初始化/注册/退出、管理员完整旧流程、普通成员锁定/只读与无管理员接口调用、账号改密/我的设备、双层请求头、重名/过期会话、390px无溢出）；管理端 **112/112**（8791真实后端：用户/会话/设置/日志/权限/自保护）、移动端 44/44、响应式/连接 QA 34/34、远程口令流程 45/45；截图见下方 V3.6 截图组。
- 版本：EXE/前端 **3.6.0**，APK **3.6.0(versionCode37)**，schema **v9**；Service Worker缓存 `quantdesk-shell-v3.6.0`；保持 V3.5 AI多对话、底部7项导航/AI居中/安全区与 V3.0–V3.5 策略/影子盘/复盘。
- GitHub：[fubai-creator/QuantDesk](https://github.com/fubai-creator/QuantDesk)（Private，可转Public展示；当前无LICENSE需你确认后再加）。

---

## V3.5 已交付：手机安全区 / 底部七项导航 + 合并后的 AI策略中枢（多对话）

**截图：** [手机安全区+七项导航](screenshots/v3/60-mobile-terminal-safearea-390.png) · [手机AI多对话](screenshots/v3/62-mobile-ai-hub-390.png) · [新建对话空状态](screenshots/v3/63-mobile-ai-new-chat-390.png) · [保留并置顶](screenshots/v3/64-mobile-ai-pinned-390.png) · [手机设置与工具](screenshots/v3/65-mobile-settings-dialog-390.png) · [桌面AI三栏中枢](screenshots/v3/66-desktop-ai-hub-1440.png) · [桌面决策终端AI入口卡](screenshots/v3/67-desktop-terminal-ai-entry-1440.png) · [AI中枢全页长图](screenshots/v3/68-mobile-ai-hub-full-390.png) · [360px AI中枢](screenshots/v3/69-mobile-ai-hub-360.png) · [公网AI中枢加载](screenshots/v3/70-mobile-v35-public-ai-390.png) · [公网终端安全区](screenshots/v3/71-mobile-v35-public-terminal-390.png)

### 0.1 手机状态栏/安全区（修复与标题“决策终端”重叠）

- **根因**：APK targetSdk 35，Android 15+ 强制 edge-to-edge；Capacitor 7.6.11 的 `android.adjustMarginsForEdgeToEdge` 默认是 `"disable"`，WebView 顶到状态栏下方，页面标题因此被状态栏盖住。
- **修复**：`mobile/capacitor.config.json` 设 `"adjustMarginsForEdgeToEdge": "auto"`（Android 15+ 自动为 WebView 加 systemBars+displayCutout 边距；旧系统不重复加）；Android 主题设置深色 `windowBackground`/`statusBarColor`/`navigationBarColor` 与 `windowLightStatusBar=false`；页面 `<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">`；`terminal/v7.css` 定义 `--safe-top/--safe-bottom` 并应用到顶栏 padding、底部导航高度/padding、workspace 底部留白、toast 与设置弹窗。
- **实测（390px 注入安全区 44/34px）**：顶栏 `padding-top=52px`、标题顶边=52px；底部导航高92px（58+34）、`workspace` 底部留白102px；七项标签全部单行不截断；`docOverflow=0`。原生壳还额外模拟 `.native-shell`：导航保持显示。

### 0.2 底部七项核心导航（AI策略中枢居中）

- **根因**：`terminal/v4.css` 曾写 `.native-shell .sidebar{display:none}`（为早期全屏界面隐藏导航），APK 内导航整体消失，所以“全市场选股/因子/账户”等模块在手机上找不到。
- **修复**：`v7.css` 对原生壳恢复侧栏（桌面宽屏仍为左侧栏）；≤800px 固定底部，共7项：**决策终端 / 全市场选股 / 深研因子 / AI策略中枢 / 交易账户 / 策略模拟 / 设置**；AI策略中枢正好第4项（390px中心x=195），金色高亮+小圆点；第7项“设置”打开手机快捷设置弹窗（服务器连接/访问口令、策略参数、AI模型、刷新、关于）。
- **实测**：320/360/390/412/430/800px 均7项、标签无换行、无横向溢出；底部安全区不遮挡；桌面侧栏同步更名为“AI策略中枢/交易账户”。

### 0.3 决策终端去重 + AI策略中枢独立成核心模块

- 移除决策终端旧 `#aiPanel`（与AI策略中枢重复的右侧面板），终端页只保留一张**AI策略中枢入口卡**（桌面上方可见、手机位于三张市场卡之后、机会榜之前）；点击或底部导航进入独立 `view-ai`。
- 桌面 AI 中枢为**三栏**：左对话记录（248px，可滚动/置顶）、中当前对话+输入（自适应）、右“模型在看什么/模型”数据边界；≤1180px 数据边界下移为两列，≤800px 单列（手机对话卡片横滑，主对话全文展开，数据边界两列→≤520px一列）。
- 统一命名：导航/顶栏/消息标签/模型设置说明均改为“AI策略中枢”，不再出现“AI 策略官”；AI输入区含快捷问题、连续追问、重新生成今日策略；新报告另存为新对话，不覆盖当前聊天。

### 0.4 多对话：新建 / 切换 / 保留置顶 / 删除

- **数据库**：schema v8，`ai_conversations` 新增 `pinned INTEGER NOT NULL DEFAULT 0`（`init_db` 对旧库自动 `ALTER TABLE` 迁移，保留原会话/消息）。
- **后端 API**：`GET /api/ai/conversations`（pinned优先、updated_at降序，含 `message_count/preview/pinned`）；`POST /api/ai/conversations`（新建空对话或指定标题）；`PATCH /api/ai/conversations/{id}`（改名/pinned）；`DELETE /api/ai/conversations/{id}`（事务删除会话及全部消息，返回剩余列表）；显式不存在的id返回404，不再静默回退最新会话；兼容旧 `GET /api/ai/conversation`。
- **前端**：左/上方对话记录卡片显示标题、去Markdown后的预览、消息数、时间；每张卡有“☆ 保留/★ 已保留”和“删除”。新建后直接输入即可开始；首条问题自动把“新对话 · MM-DD HH:MM”改成问题摘要（≤32字）；置顶项排最前；删除需 `confirm` 确认，删当前对话自动切到下一会话（无则新建）；手机横滑列表在新建/切换/置顶后自动把当前卡片滚入可视区。
- **离线/实时测试**：`tests/test_v35_ai_conversations.py` 20项（迁移、创建、自动标题、pin排序、改名、删除级联、消息隔离、无网络fake流式等）；浏览器端到端实测创建→切回旧对话(5条)→保留(首个且★)→取消保留→删当前新对话(自动回旧对话)→再建→删非当前→最终仍1个对话/5条消息，API与UI状态一致。

### 0.5 实测与版本

- **API**：`/api/ai/conversations` GET/POST/PATCH/DELETE 全部200；PATCH/DELETE CORS预检200；不存在id的GET/PATCH均404；测试后数据库恢复1个对话/5条消息。
- **手机**：390px 全部视图（决策/全市场/深研/AI/交易账户/策略模拟及策略3标签）`docOverflow=0`、无JS错误；AI中枢数据边界单列、对话卡片横滑、置顶后当前卡片完整可见；320–800px 导航全部7项不换行。
- **桌面**：1440px AI三栏列宽 `248/822/268px`；决策终端AI入口卡在首屏可见（top=366）；桌面无JS错误。
- **测试与构建**：pytest **50 passed**（原30 + V3.5新20）；EXE/前端 **3.5.0**、APK **3.5.0(versionCode36)**；Service Worker缓存 `quantdesk-shell-v3.5.0`（含`v7.css`）；公开静态资源/接口已按GitHub脱敏规则处理（真实口令、公网URL、邮箱、本机路径不写入仓库）。
- **公网实测（V3.5 EXE部署后）**：`start-quantdesk-remote.cmd` 以 Cloudflare→LocalTunnel→Serveo 自动回退启动；无口令401、带口令200（3.5.0 / schema 8）；`scripts/verify.py --url <公网> --token <口令>` 全PASS；`/api/market` 完整6.58MB约4.5秒；CORS预检允许PATCH/DELETE；公网创建→置顶→删除临时对话成功，清理后仍为1个对话；APK等价跨域加载（390px）23.1s，版本栏`v3.5 · AI HUB`、7项导航、AI策略中枢1个对话/5条消息、docOverflow=0、无JS错误。真实地址与口令仅在远程窗口/`remote_url.txt`/`access_token.txt`，文档不硬编码。
- **V3.6 公网部署与跨网修复（2026-12-27 21:10）**：EXE/前端 3.6.0（schema 9）已部署；Public 库自动迁移并已由你初始化管理员/成员（当前2用户，原有对话/参数保留并归属）。**跨局域网连不上的根因**：Cloudflare隧道注册成功但本机自检失败时，旧启动器错误地杀掉它并回退 LocalTunnel；LocalTunnel 对来自外网的请求会插入 511“Tunnel website ahead”拦截页，外部网络/浏览器因此连不上。现改为：Cloudflare 注册成功即保留，只有 Cloudflare 不可用（如429限流）才回退 LocalTunnel（固定子域名优先）/Serveo。当前实例已切换到 Cloudflare Quick Tunnel（随机临时地址，以远程窗口/`remote_url.txt`为准）；外部抓取服务实测根页面200、无拦截页；无口令API 401、带服务器口令200（3.6.0/schema 9）；从 `http://localhost` 模拟 Capacitor 跨域请求 `/api/auth/status` 返回200。**请把手机App“服务器连接”的地址更新为远程窗口当前地址（访问口令不变）并重新登录。** 永久固定方案见上。
- **GitHub**：[fubai-creator/QuantDesk](https://github.com/fubai-creator/QuantDesk)。仓库只提交源码/测试/脚本/文档/移动端工程源文件与展示截图；`data/`（数据库/settings/llm_config）、`dist/`、`build/`、`.toolchains/`、`mobile/node_modules`、APK/EXE二进制、个人微信截图目录全部通过 `.gitignore` 排除，凭据不进入版本历史。

---

## V3.4 已交付：手机端菜单/榜单/搜索排序/AI展示兼容性

详细验证与截图见下方“V3.4手机端专项”与 [docs/MOBILE_APP.md](docs/MOBILE_APP.md#v34-手机端专项修复2026-12-27)。截图：[手机多因子卡片第1页](screenshots/v3/50-mobile-screener-page1-390.png)、[第2页](screenshots/v3/51-mobile-screener-page2-390.png)、[搜索盐田](screenshots/v3/52-mobile-screener-search-390.png)、[按动量因子降序](screenshots/v3/53-mobile-screener-sort-390.png)、[AI表格完整自适应](screenshots/v3/54-mobile-ai-table-fit-390.png)、[桌面搜索排序工具栏](screenshots/v3/55-desktop-screener-tools-1440.png)、[460px全页长截图](screenshots/v3/56-mobile-full-460.png)。

### 0.1 多因子机会榜：手机卡片化 + 每页10条

- **不再用横向宽表**：≤800px隐藏原947px宽表，渲染 `.screener-card` 卡片：头部排名+名称/代码/板块+最新价/涨跌幅；综合分+评级+信号chip；六因子（动量/趋势/量价/资金流/波动适配/估值弹性）彩色进度条与数值；主力净流入及净占比、成交额、换手率、量比、PE(TTM)、入选/执行状态；未执行标的显示原因。点击卡片打开个股详情（已实测盐田港）。
- **分页**：`实战候选`28只→手机第1页10只、第2页10只、第3页8只；页脚“共28只·第1/3页·每页10条”，上一页/下一页按钮，翻页后自动滚回榜单顶部；切换tab/搜索/排序会重置到第1页。桌面仍为25条起“加载更多”（实测25→28），不套用手机10条限制。

### 0.2 名称/代码搜索 + 因子升降序排序（桌面/手机共用）

- 工具栏：搜索框（名称/代码/ symbol 模糊匹配，带清空×）、排序下拉（默认、综合分、动量因子、趋势因子、量价因子、资金流因子、波动适配因子、估值弹性因子、涨跌幅、主力净流入、成交额、换手率、量比、PE、最新价）、升降序切换按钮（默认排序时禁用）。
- 实测：搜“盐田”→1只；搜“000088”→1只；清空→恢复10卡片；按动量因子降序首卡南凌科技动量98.6，再点升序首卡奥普光电81.2；桌面按资金流降序/升序榜首变化且25条列表正常。缺失因子值排在末尾；排序作用于当前tab全量再分页，不是仅排当前页。

### 0.3 手机端其他兼容修复

- **AI策略中枢完整展示**：手机端取消 `.ai-thread` 360px内部限高滚动，消息全部随页面展开；390px实测`clientHeight=scrollHeight=3894`、`msgOverlap=0`、`cursor`无截断；用户长截图中的“操作策略”等段落现在连续可读。桌面仍保留内部滚动。
- **AI表格**：手机端Markdown表格`table-layout:fixed;width:100%;min-width:0`，单元格自动换行；390px实测表格宽328<容器330、`scrollWidth=clientWidth=328`，三列对比完整无横裁。
- **顶部指数条**：手机端每卡宽`calc((100vw-16px)/3)`，360/390/412/460/520/800实测均为3个完整等宽卡、第三卡右缘=视口右缘，不再出现半张卡；可横滑看沪深300/科创50等剩余指数；≤520隐藏小走势线保证文字空间。
- **其他**：深研因子头部`tiny-muted`状态文字允许换行不再溢出；`-webkit-text-size-adjust:100%`；所有tab（决策/全市场/深研/AI/交易执行/策略模拟4标签）390px重新审计doc overflow=0、无越界元素、无JS错误；桌面1440截图与工具栏正常。
- **版本**：APK **3.4.0(versionCode35)**、EXE **3.4.0**、schema v7（后端逻辑未变，保持策略/影子盘/复盘数据）；新增`terminal/v6.css`并加入Service Worker缓存清单（`quantdesk-shell-v3.4.0`）。

---

## 0.5 V3.3 已交付：任意网络访问 + 实际偏差复盘与防守调整

详细操作、阈值、安全与测试见 **[docs/REMOTE_REVIEW.md](docs/REMOTE_REVIEW.md)**。截图：[每日复盘1440](screenshots/v3/38-daily-review-1440.png)、[信号vs实际开收盘/偏差](screenshots/v3/39-execution-drift-1440.png)、[访问口令保护](screenshots/v3/37-auth-required-1440.png)。

### 0.5.1 公网访问（不再局限同一局域网，电脑仍需开机）

- **用**：项目根目录双击 **`start-quantdesk-remote.cmd`** → 窗口显示 `公网地址 https://xxx.trycloudflare.com` + `访问口令` → 手机（4G/5G/其他Wi-Fi均可）打开APK → 服务器连接：地址填公网HTTPS，口令填窗口口令 → 测试并连接。电脑本机自动打开带口令的本机地址；以后同一手机会记住。
- **安全**：公网模式强制`Authorization: Bearer <口令>`保护所有API（含 `/api/health`、`/api/network`、AI、导出、复盘、防守）；无口令或错误口令返回401；口令随机32位hex存 `C:\Users\Public\QuantDesk\access_token.txt`；CORS只放行Capacitor壳来源；前端URL里的token读取后从地址栏移除；`serverReset`清空地址/口令。别把口令/地址发公开群。
- **实测**：cloudflared 2026.12.2，`--protocol http2`注册成功；外部抓取服务访问公网 `/api/health` 返回本后端401“需要访问口令”，证明公网路由+口令生效；本机无口令401/错口令401/正确口令200/CORS预检200/静态页200；本机因代理fake-IP无法直连trycloudflare TLS（脚本会提示“本机边缘自检失败但隧道已注册”），手机4G/5G实测为准（无真机环境）。默认QUIC在本机曾失败，脚本已固定HTTP/2。
- **最终端到端**：修复区域子域（`*.z1.trycloudflare.com`）解析后，脚本显示隧道已注册=True/本机边缘自检=True/无口令401=True；公网URL端到端：无token 401、带token 200→Playwright公网登录→页面5.6s加载→策略库/复盘正常、地址栏token已移除；加入`GZipMiddleware`后 `/api/market` 由6.58MB/约18.1s降为0.93MB/约3.5s（公网隧道实测）。
- **限制**：电脑关机/断网/休眠或关闭远程窗口 → 服务即断；Quick Tunnel地址每次重启可能变化且无SLA；要彻底关机需后续部署Oracle Cloud/Railway（路线A云主机）；账号/信用卡/SSH需你提供或授权。

### 0.5.2 实际开盘/收盘不匹配 → 复盘 → 调整（已直接实现）

- **信号 vs 实际**：每笔影子信号（含待验证）对照次日实际开盘/收盘，显示信号收盘价、次日开/收、开盘跳空%、次日收盘变动%、有利变动%、执行状态；标记**开盘跳空≥3%**（高开追买/低开卖出偏差）、**次日收盘反向≥2%**（买入次日收跌/卖出次日收涨）、涨跌停未成交、应回放未回放。第一天的6条H信号现在为“待下一交易日验证”；周一15:05后点“回放并生成今日复盘”，会按周一真实开盘成交后再算偏差。
- **策略健康度**：当前回撤/最大回撤 vs 回测最大回撤（≥回测MDD或≥-35%红警；≥75%黄警）、近20日滚动超额 vs 等权基准（≤-10pp红/≤-5pp黄）、连续亏损≥4、近期胜率低于回测25pp、市场状态（等权基准vs MA20/MA60、站上MA20/MA60比例、20日涨幅中位数）。当前2026-12-25数据：市场`risk_on强势/多头`（基准101,147>MA20 100,369>MA60 94,431；站上MA20 49.1%、MA60 56.9%），主盘H/对照盘G均`warming`，健康分98/100，暂无预警。
- **调整闭环**：系统给红/黄/蓝触发+操作建议+**研究层候选调整**（如“开盘涨幅>2%不追/市场开关”，仅记录假设、必须重跑训练/样本外，不自动改指标）；同时对影子盘提供一键**正常 / 新仓减半 / 暂停新开仓**防守模式（`POST /api/sim/accounts/{id}/defense`）：减半=新仓预算×0.5；暂停=跳过买入但保留已有持仓的止损/止盈和卖出；附原因/时间。复盘由`POST /api/review/run`先回放最新交易日再生成，存`review_snapshots`；运行模拟盘也会自动生成复盘。
- **设计原则**：短期盈亏不允许自动重调指标参数（避免过拟合）；先按实际成交重算偏差→风控节流→记录假设→更长样本（30笔/1–3个月、经历回撤震荡）→样本外重检后才升级规则。

---

## 0. V3.2 本轮交付：策略规则纠偏 + 回测 + 影子模拟盘

详细研究记录见 **[docs/STRATEGY_RESEARCH.md](docs/STRATEGY_RESEARCH.md)**；截图见 [策略库1440](screenshots/v3/30-strategy-lab-1440.png)、[净值/交易明细](screenshots/v3/31-strategy-detail-1440.png)、[影子模拟盘](screenshots/v3/32-shadow-sim-1440.png)、[手机策略库](screenshots/v3/34-mobile-strategy-lab-390.png)、[手机净值明细](screenshots/v3/35-mobile-strategy-detail-390.png)、[手机模拟盘](screenshots/v3/36-mobile-shadow-sim-390.png)。

### 0.1 理解纠正

- 你给的 `交易规则&策略图（举例）/` 10张图（9个不同策略；最后一张是flx的AI策略编辑助手生成过程）都是 **同花顺 → 个股 → AI策略编辑助手/问财策略** 的指标条件：VR上穿60、KDJ超买、站上5日均线、ROC超买且获利盘>85%、三天跌幅不到5%、获利盘95%、RSI即将金叉或KDJ J<10、MACD顶背离、WR<15、缩量上涨、主力资金连续2日流入等；显示的是**单只股票近两年回测**（龙蟠科技/宏工科技/格尔软件/奥普光电），不是全市场组合，也不是固定价格条件单。
- 因此新增独立 **策略模拟** 页（第6个导航）；原“交易执行”页的券商条件单填写清单仍保留，两者用途不同。

### 0.2 广泛样本检验结果（同一116只高流动性非ST A股，约2年）

- 回测口径：信号T日收盘→**T+1开盘成交**；最多5只、每只约20%前收权益；100股整数倍；佣金0.03%（最低¥5）、卖出印花税0.05%、滑点0.07%；开盘涨跌停不成交；无杠杆/做空/盘中择时；基准=同一116只等权每日再平衡。全期2025-03-03→2026-12-25；训练期至2025-12-31；样本外2026-01-05→2026-12-25。
- 基准：全期**+104.63%**、训练期+69.94%、样本外+17.37%。
- **9个同花顺示例**在广泛样本上全期均正（+19.56%~+73.98%），但**全部跑输基准**；样本外多数仅+2.04%~+13.77%，也低于样本外基准17.37%（仅两个资金流近端样本例外）。高胜率（多数70%~93%）没有转化为超额；含资金流的2个示例历史仅约120日、训练期0笔，不能当2年验证。→ 单票截图高分不能直接当作可复制盈利。
- **保留2个改进候选（训练期+样本外均超基准）**：
  - **G 双均线趋势（主策略）**：MA10上穿MA20、MA20>MA60、MA60向上；MA10下穿MA20卖出；叠加成本-8%止损。全期**+218.42%**/回撤-31.59%/夏普1.90/109笔；训练期+111.54%；样本外**+39.26%**（基准+17.37%）/回撤-29.52%/夏普1.16/胜率28.8%。
  - **H 放量突破+移动止盈（进攻）**：收盘创20日新高+量>前5日均量1.3倍+MA20>MA60且MA60向上；收盘破MA20卖出；叠加最高收盘回撤8%移动止盈+成本-8%止损。全期**+261.74%**/回撤-31.55%/夏普2.05/170笔；训练期+147.12%；样本外**+47.08%**/回撤-27.68%/夏普1.34/胜率38.9%。
- 两个候选胜率仅约29%~39%、回撤仍约-28%~-32%，靠少数大趋势覆盖多次止损；是“待前瞻验证候选”，不是稳赚/低风险承诺。另有KDJ/RSI/缩量回踩/三天小跌/MACD等十余组过滤改进因全期或样本外为负、回撤过大被淘汰，记录在[研究文档](docs/STRATEGY_RESEARCH.md#43-淘汰的改进尝试防只报喜)。

### 0.3 已开的影子模拟盘（虚拟资金，不是同花顺模拟赛）

| 账户 | 策略 | 初始 | 截至2026-12-27状态 |
|---|---|---:|---|
| 主模拟盘·突破趋势H·10万 `sim_ecfda9406c` | H | ¥100,000 | 空仓；按2026-12-25收盘生成**6条待买信号**（东信和平/英洛华/秦川机床/启明星辰/恒宝股份/飞亚达；周一开盘前5只按序成交，第6只仓位满则跳过） |
| 对照盘·双均线G·10万 `sim_8d9cff2acf` | G | ¥100,000 | 空仓；暂无信号，等待下一次金叉 |

- 运行方式：**策略模拟 → 模拟交易 → 运行/回放模拟盘**（交易日15:05后更新）；若几天没开，按交易日逐日回放补记；状态存`sim_*`表。仅虚拟资金，不发送券商委托，不连接同花顺。
- **同花顺模拟赛边界**：旧B站视频只展示同花顺行情/预警/模拟账户零成交，没有自动交易接口；同花顺官方模拟赛无公开个人自动下单API，服务协议禁止未授权第三方接入。QuantDesk不保存同花顺/券商密码、不自动点击下单；请复制本页“**同花顺策略口令**”到同花顺AI策略编辑助手/问财策略→核对回测→添加到我的→自行在同花顺模拟赛下委托，再把同花顺成交与影子盘人工对照。官方问财SkillHub有“模拟炒股”Skill（独立虚拟户、限价买卖，供Agent调用），但不等同你的模拟赛/榜单，且需你在同花顺侧授权；详见[研究文档第6节](docs/STRATEGY_RESEARCH.md#6-同花顺模拟赛能做到什么不能做到什么)。

### 0.4 云端/脱离电脑：已评估，尚未代你开通

- 现状：手机仍需电脑后端在线；不局限于局域网的**公网服务器地址已在App支持**（HTTPS域名默认443可直接填），但没有云主机就没有“电脑关闭仍可用”。
- Supabase Free只读查看：组织免费计划暂无项目；**未擅自创建项目/Token**。关键约束：Free项目低活动7天可能暂停；Edge Functions仅TS/Deno（CPU2s/墙钟150s），**不能原样跑现有Python FastAPI/pandas/SQLite**；SQLite不能直接放Serverless；静态HTML在Storage/Edge返回纯文本不适合SPA（APK已内置前端）。Firebase Spark的Cloud Functions需Blaze绑卡。详见 [docs/CLOUD_DEPLOYMENT.md](docs/CLOUD_DEPLOYMENT.md)。
- 两条路需你二选一：**A** 云主机跑完整Python（推荐Railway Hobby约$5/月或Fly.io；上公网前必须加登录/HTTPS鉴权）；**B** 只用Supabase Free做轻量云端版（把策略报告/影子盘/轻量规则用TS Edge Functions+pg_cron重写，完整深研/AI仍需电脑或路线A），需你新建项目并提供范围受限PAT/授权。本轮没有把无鉴权后端暴露公网，也没有用假数据假装云端已完成。

---

## 0.5 V3.1 已交付（保留）

### 0.1 券商条件单：不用QMT，也能让券商平台自动交易

入口：**交易执行 → 券商条件单工作台**（默认页）。详细说明见 [docs/CONDITIONAL_ORDERS.md](docs/CONDITIONAL_ORDERS.md)。

- 对当前2只A股入选计划，每只自动生成 **3条券商App可填写规则**：`低吸买入（区间）` + `止损卖出（保护）` + `目标止盈（全仓）`，合计 **6条**；当前数值：盐田港买入区间5.16–5.33/限价5.33/300股、止损≤5.09、止盈≥5.93；蔚蓝锂芯买入10.74–11.12/限价11.12/100股、止损≤10.32、止盈≥13.12。
- 每条规则含：触发条件（券商原生价格条件）、委托价/价格类型、数量、有效期、券商常见功能名（到价/区间买入、止盈止损、止盈卖出）、**逐项填写步骤**、风控备注/替代方案（不支持区间→单边≤；支持回落卖出→替代固定止盈但二选一；不支持条件单→到价提醒）。
- 卡片上可直接 **复制本条/本股/全部清单**、**导出CSV**（中文Excel友好）与TXT；生成新快照批次时保留已有已设置/已触发状态；`draft→armed→triggered`、`canceled/expired`、重置状态均写SQLite `conditional_rules` + 哈希链审计；状态仅本地记录，**不发送任何券商指令、不读取券商条件单、不保证成交**。
- 默认使用“固定目标全仓+止损全仓”而非默认分批/移动止损，避免独立条件单数量冲突/超卖废单；回落卖出/移动止盈作为可选替代方案在规则里明确提示。
- 截图：[条件单工作台1440](screenshots/v3/18-conditional-workbench-1440.png)、[规则卡片详图](screenshots/v3/20-conditional-rules-1440.png)、[手机条件单页](screenshots/v3/22-mobile-conditional-390.png)、[手机规则卡](screenshots/v3/23-mobile-conditional-rule-390.png)。

### 0.2 AI策略中枢文字重叠：根因与修复

- **复现**：1024px单列/窄屏与390px手机端，AI面板全宽时，`#aiPanelMarkdown`（`.ai-thread`）是固定高度滚动flex列，消息`.ai-msg`默认可收缩，于是多条消息被压扁、文字叠在一起；1280/1440宽屏双列时未触发，所以此前截图没暴露。用脚本对比检测到1024/390端大量重叠。
- **修复**（`terminal/v3.css`）：`.ai-thread`及`.ai-thread > .ai-msg`设 `flex:0 0 auto; min-height:max-content; overflow:visible`；内层`.ai-md`取消固定高度；面板/全屏滚动容器显式`height/min-height/max-height`；移动端360/400/440高度档同步。另修复Service Worker缓存策略：静态资源从cache-first改**network-first**，缓存版本升至`v3.1.0`，以后UI修复不会被旧缓存卡住。
- **验证**：1920/1440/1366/1280/1024/390全部实测`overlap=0`、横向溢出0；1024与390修复后截图见 [手机AI修复](screenshots/v3/21-mobile-ai-fixed-390.png)。

### 0.3 cmd无法打开：根因与修复

- 原文件为 **UTF-8无BOM + LF换行+中文echo**；`cmd.exe`按GBK逐行解析导致中文字节破坏命令、出现`'按'不是内部或外部命令`、`CMD_EXIT=1`（已实测复现）。
- 修复：`start-quantdesk.cmd`重写为 **纯ASCII + CRLF**；检查`python`/`py -3`；若服务已运行直接打开浏览器；否则先等2秒打开浏览器并启动服务，出错暂停显示原因。新增 `start-quantdesk-lan.cmd`（局域网模式，手机接入用）。
- 现在该cmd双击优先通过 ASCII路径 `%PUBLIC%\QuantDesk\QuantDesk.exe` 启动打包EXE（如dist存在），否则回退源码`python -m quantdesk`；`cmd /c start-quantdesk.cmd`实测输出`QuantDesk is already running. Opening browser...`退出码0。

### 0.4 手机APK + 桌面EXE

- **桌面EXE**：`dist/QuantDesk.exe`（约80MB单文件，PyInstaller onefile + 图标 + 种子数据；前端、Python依赖、缓存/设置/示例会话/条件单全打包）。双击自动启动本机服务并打开浏览器；`--lan`供手机接入；`--data-dir`可改数据位置；控制台和`data\\quant\\logs\\quantdesk.log`记录日志。
- **手机APK**：`dist/QuantDesk-Mobile-Android.apk`（Capacitor7.6.11 WebView壳，包名`cn.quantdesk.mobile`，应用名「量策 QuantDesk」，版本3.1.0(31)，minSdk23/targetSdk35，debug签名可直接安装）。首次启动弹出服务器连接向导，填入电脑局域网地址`http://电脑IP:8765`；之后完整使用决策终端/深研/AI流式追问/券商条件单/账户页。**手机是电脑端的配套客户端**：数据、AI、SQLite仍在电脑，手机同一Wi-Fi访问；不是离线独立后端。
- 手机接入：电脑运行 `QuantDesk.exe --lan` 或 `start-quantdesk-lan.cmd`，Windows防火墙仅放行专用网络TCP8765；手机App输入控制台显示的`http://<电脑局域网IP>:8765`，再登录自己的账号（V3.6起）。LAN模式无传输加密，**仅限可信Wi-Fi，勿直接把端口暴露公网**；外网请用带访问口令+账号登录的远程模式。详细步骤/安全/构建复现见 [docs/MOBILE_APP.md](docs/MOBILE_APP.md)。
- 实机验收边界：APK已实际构建并解析核对；无Android真机/模拟器可安装实测（`adb devices`为空），手机端用桌面Chrome 390×844模拟+模拟原生壳完成连接/布局/交互验证；真机WebView与具体Rom差异需你安装后确认。
- 截图：[手机AI修复](screenshots/v3/21-mobile-ai-fixed-390.png)、[手机条件单](screenshots/v3/22-mobile-conditional-390.png)。

---

## 1. V3.0 已交付能力（深研因子 / 全市场范围 / 流式AI / 真实QMT）

| 你的意见 | V3.0 的回应 |
|---|---|
| “别挤牙膏，多考虑因素…至少大单平均获利、平均成本、平均盈亏” | 新增独立 **大单盈利结构 & `smart_money_score`（10%权重）**：超大单、大单、主力各自的 **20日正净流入额加权平均成本、平均获利%、平均每股浮盈、估算合计浮盈（万元）、日均流入/流出与均额比、60日窗口**；非线性计入综合分，并在因子实验榜、个股详情、AI报告/追问中全面露出。详见 [因子库](docs/FACTOR_LIBRARY.md#33-大单平均成本--平均获利--平均盈亏10v3新增)。 |
| “数据获取、整合方法优化一下” | A股快照与基金全量并行；基金行情80只/批、8并发；K线并发20路且盘后复用磁盘缓存；研究缓存分层（磁盘K线→SQLite四档/公告/媒体/研报/分钟→内存快照）；每个上游独立TTL与降级；热刷新约17–18秒、冷重建约58秒、重启读缓存即时。 |
| “有的股搜不到…沪深交易所人民币品种（含A股、场内基金），排除B股/港股通/可转债” | 范围改为 **沪深A股 + 场内ETF/LOF/REITs/封闭基金**：**5,225只A股 + 2,221只场内基金 = 7,446只**；顶部搜索/全市场表/详情直查全覆盖。明确排除北交所、B股、港股通（含名称带“港股通”的主题基金）、可转债。**基金使用独立五因子+技术+盘口+成本热力模型，精选20只，不与A股混排、不进入A股止损计划。** |
| “AI策略中枢追问反馈不好” | 新增 `/api/ai/chat` **SSE真流式**：首token约 **1.1秒**，总响应约4秒；顶部/全屏AI改为**对话线程**，保留基础报告与每轮追问，不再覆盖；支持Markdown表格、流式光标、自动滚动、失败保留问题与错误气泡；`ai_conversations/ai_messages` **SQLite多轮记忆**，可在服务重启后继续追问。 |
| “账户不要模拟的，要真实的，对接数据库” | 账户中心删除模拟入口与默认模拟账户；首页/API不再产生paper交易（`/api/paper`返回410）。安装官方 `xtquant 250807.1.2`，新增真实QMT适配器/柜台同步/下单/撤单/对账；真实资产、持仓、委托、成交与连接错误写入SQLite新表；**QMT实盘下单未成交绝不记持仓/成交**。无QMT权限时只能登记真实人工确认账本（真实App成交回填），不模拟撮合。 |
| “企业级产品规范化开发、项目文件整理” | 新增 `pyproject.toml`、`requirements-dev.txt`、`scripts/verify.py`、`docs/{ARCHITECTURE,FACTOR_LIBRARY,BROKER_QMT,MOBILE_ROADMAP,CONDITIONAL_ORDERS,MOBILE_APP}.md`、`CHANGELOG.md`、`mobile/`工程；旧V1调研资料仅本地留存（不随仓库发布）；旧`paper.py`与旧截图清除；V3.1共25项测试通过；一键体检脚本。 |
| “逐步封装成可以挪到手机的软件” | 已做 **PWA基础**：`manifest.webmanifest`、API不缓存的 Service Worker、192/512图标、独立窗口/主题色；390×844实测终端/基金/大单榜/详情热力图/账户/QMT弹窗全部零横向溢出。手机打包路线见 [MOBILE_ROADMAP](docs/MOBILE_ROADMAP.md)。 |

---

## 2. 演示快照（示例参数；非模拟行情）

### 2.1 市场温度：冰点防守 21.6 = 基础14.3 + 微观54.9

- 沪深A股：上涨684 / 平盘51 / 下跌4,293（上涨占比13.6%），涨跌幅中位数−3.2%，涨停/接近涨停25 vs 跌停/接近跌停70，全A成交额12,172.1亿。
- 涨停池24、炸板15（炸板率38.5%）、最高4连板（广东鸿图）、昨日涨停今日均−1.43%、上涨占比33.9%，微观情绪54.9。
- 综合温度 **21.6 / 100 · 冰点防守**，风险乘数 **×0.40**。
- 当前保存参数：本金¥10,000、单票上限50%、最多4只、单笔风险5%、**盈亏比2.5**、**最低综合分75**。
- 有效额度：单笔风险 **¥200**、单票上限 **¥2,000**、总敞口上限 **¥2,800**、最多新增 **2只**。

### 2.2 A股试错候选（2只，都是A级）

综合分权重（V3）：`基础六因子×50% + 技术/价格行为×15% + 订单流×15% + 大单平均成本/获利×10% + 筹码×5% + 公告/研报情绪×5%`

| 项目 | 盐田港 000088 · 主板 | 蔚蓝锂芯 002245 · 主板 |
|---|---|---|
| **综合分 / 评级** | **84.4 · A** | **80.9 · A** |
| 基础 / 技术 / 订单流 / **大单盈利** / 筹码 / 情绪 | 88.8 / 94.3 / 59.5 / **94.3** / 74.8 / 74.8 | 82.1 / 89.5 / 57.9 / **97.9** / 81.5 / 76.9 |
| 最新价 / 当日涨跌 | ¥5.23 / +5.02% | ¥10.90 / +0.74% |
| 成交量能 | 量比2.06、换手3.69%、成交额5.98亿 | 量比2.65、换手11.81%、成交额20.62亿 |
| 当日主力 / 5日主力（腾讯） | +4,980.6万 / +4,379.6万；7日连续净流入 | +12,963.9万 / +30,562.0万；连续净流入3日 |
| 主动买盘（外/内盘） | 52.3%（609,081 / 556,579手） | 51.4%（977,409 / 923,389手） |
| 五档委比 / 委差 | −9.8%（卖档占优） | +41.4%（买档占优） |
| 当日超大单 / 大单（新浪四档） | +0.38亿 / +0.41亿 | +0.04亿 / +0.49亿 |
| 5日超大单 / 主力正天数 | +0.95亿 / 5/5日 | +3.19亿 / 4/5日 |
| **大单盈利因子** | **94.3** | **97.9** |
| **超大单平均成本 / 平均获利 / 每股浮盈 / 估算合计浮盈** | **¥4.762 / +9.83% / +¥0.468 / +¥2,911.9万** | **¥10.448 / +4.32% / +¥0.452 / +¥2,547.4万** |
| **大单平均成本 / 平均获利 / 每股浮盈 / 估算合计浮盈** | **¥4.879 / +7.20% / +¥0.351 / +¥1,247.6万** | **¥10.369 / +5.12% / +¥0.531 / +¥863.3万** |
| 主力平均成本估算 / 现价偏离 | ¥4.808 / +8.78% | ¥10.435 / +4.46% |
| 主力日均流入 / 流出 / 均额比 | +¥3,280.6万 / −¥1,564.7万 / 2.10 | +¥6,594.4万 / −¥3,215.1万 / 2.05 |
| 筹码平均成本 / 获利盘 / 90%宽度 | ¥4.57 / 99.6% / 14.2% | ¥11.145 / 68.2% / 66.4% |
| 分钟POC / 70%价值区 | ¥4.83 / ¥4.83–¥5.22 | ¥10.81 / ¥10.42–¥10.90 |
| 事件情绪 | 正面4 / 中性7 / 负面0 / 风险命中0；吞吐量破1700万标箱、调研、营收+14.71%、分红；西南证券「买入」 | 正面13 / 中性4 / 负面0 / 风险命中0；首次回购9万股、回购报告书；东吴「买入」、国金「买入」、国信「增持」 |
| **可执行区间** | **¥5.16–¥5.33**（高于5.33不追） | **¥10.74–¥11.12**（高于11.12不追） |
| **止损 / 距离 / 最大亏损** | **¥5.09 / −4.42% / 300股约亏¥72** | **¥10.32 / −7.18% / 100股约亏¥80** |
| **目标价 / 空间 / RR** | **¥5.93 / +11.26% / RR 2.5** | **¥13.12 / +17.99% / RR 2.5** |
| **计划股数 / 金额 / 仓位** | **300股 / 约¥1,599 / 15.99%** | **100股 / 约¥1,112 / 11.12%** |

- 合计计划约 **¥2,711（27.11%仓位）**；全部止损合计最大亏损约 **¥152（1.52%）**。
- **大单结构怎么读（AI追问也给了分层结论）**：
  - 论“大单筹码本身的浮盈厚度/安全垫”，**盐田港更厚**（超大单+9.83% vs +4.32%；大单+7.2% vs +5.12%；估算浮盈2,912万/1,248万 vs 2,547万/863万），资金持续性和均额比略高。
  - 论“现价买入的安全边际”，**蔚蓝锂芯更接近大单成本**（现价偏离主力成本+4.46% vs +8.78%，获利盘68.2% vs 99.6%，RSI56 vs 74.3）；盐田港是“浮盈厚但价已高”，只能等回踩5.16–5.33，不追高。
  - **这不是已实现盈亏**：估算把每个正净流入日视为当天按VWAP新增且仍未卖出的筹码，未计中途减仓/调仓；公开数据无法知道真实大单何时卖。
- **为什么高分没全买？** 总榜首 **顶点软件85.7**（大单盈利94.1）通过全部门槛但一手约¥3,054 > 当前有效单票上限¥2,000 → “合格·一手超预算”；**秦川机床85.4** 偏离MA20 27.7%、PE182被拦截；奥普光电83.5、恒生电子82.0、生物股份81.8、京北方81.4等也多数因一手超¥2,000只能观察。共 **26只合格/入池**（含2只入选、其余一手超预算/候补），34只观察/低于门槛；不是它们都差，而是账户只¥10,000且冰点只给×0.4。

### 2.3 场内基金独立观察池（不混排）

- 全量2,221只；通过基金池过滤 **384只**（成交额≥0.5亿、规模≥2亿、涨幅历史齐全、非货币现金类、非极端涨跌、非港股通主题）；精选深研 **20只**。
- 基金综合分 = 五因子(动量30/趋势25/量价20/盘口15/波动10)×50% + 技术×25% + 盘口主动买卖×13% + 成本热力×12%。不含PE/PB、个股四档、个股新闻/研报。
- 当前领先（2026-12-25收盘，仅示例，不是推荐）：纳指ETF国泰(513100) 基金分87.0、纳指科技ETF景顺(159509) 83.9、纳指ETF广发(159941) 83.3、标普500ETF南方(513650) 82.2、纳指ETF华泰柏瑞(513110) 81.7、纳斯达克ETF华安(159632) 81.5。**跨境/商品ETF占优是弱A股下的独立动量结果；需注意溢价、汇率、隔夜美股跳空与T+0/T+1差异。**
- 基金 **没有A股止损/目标/RR计划**，不进入`action_plan`，不被QMT自动规则选中；实盘走QMT真实限价单也需你自行核对基金交易规则。AI追问明确回答“87分是基金模型的分，不能直接当A股候选重仓”。

### 2.4 最新AI策略与会话（真实DeepSeek输出）

- 基础报告：**2026-12-26 18:16:51**，`DeepSeek-V4.1-Flash`，耗时 **7.74秒**，输入4,794 / 输出1,773 tokens，正文2,551字；包含两只有条件计划、目标5.93/13.12、RR2.5及大单平均成本/浮盈/均额比；并提醒大单浮盈兑现、高获利盘、新闻标题误分类等风险。
- **真实多轮追问（同一SQLite会话，已持久化）**：
  1. 问：“比较盐田港和蔚蓝锂芯的大单平均获利、平均成本与估算浮盈，谁更健康？两者新的目标价和RR是多少？” → 首token **1.07s**，总4.1s，904输出tokens/1,307字；给出对比表、分层结论（浮盈厚度盐田港好、价格安全边际蔚蓝好）、目标价5.93/13.12与RR2.5。
  2. 问：“纳指ETF国泰(513100)综合87分比A股还高，能不能直接当A股候选重仓？” → 首token **1.14s**，总4.3s，660输出tokens/956字；回答不能、分数不可跨池比较、ETF有独立成本/热力但无个股四档/PE/新闻、不是自动交易标的、不能重仓，并指出它可作独立观察池小仓分散参考；快照无溢价率/隔夜美股信息时明确“不知道”，不编造。
- 会话最终：`conv_08357feec559`，5条消息（1条基础报告 + 2轮用户/助手）；可在服务重启后继续追问。

![AI 策略官 · 真实追问对话（大单平均成本/获利对比）](screenshots/v3/08-ai-chat-1440.png)

---

## 3. 深研因子与数据获取/整合

完整公式、效用曲线、数据源TTL与降级矩阵见 **[docs/FACTOR_LIBRARY.md](docs/FACTOR_LIBRARY.md)**。核心如下：

### 3.1 A股综合分与新增大单盈利结构

- 权重：`基础六因子50% + 技术/价格行为15% + 订单流15% + 大单平均成本/获利10% + 筹码5% + 公告/研报情绪5%`。
- 20日窗口对齐新浪四档日净额与腾讯日K VWAP；对 `超大单/大单/主力`：
  - **平均成本** = Σ(正净流入额×当日VWAP)/Σ正净流入额；
  - **平均获利%** = 现价/平均成本−1；**平均每股浮盈** = 现价−平均成本；
  - **估算合计浮盈（万元）** = Σ正净流入额×(现价/当日VWAP−1)；
  - **日均流入/流出、均额比**；另有60日窗口平均成本/获利。
- `smart_money_score = 35%超大单获利效用 + 30%大单获利效用 + 20%主力获利效用 + 15%均额比`；获利采用倒U型：成本附近~+8–15%最健康；深度被套低分；>25–40%浮盈后逐步防范兑现压力。无多档历史→中性50并标注（当前60/60有数据）。
- **可解释边界**：不是真实账户持仓/已实现盈亏；不知道减仓时点；大单≠同一机构；腾讯主力与新浪四档口径不同；高浮盈既是实力也可能是供给。
- 其他：订单流（主动买卖/五档/多档历史/加速度/背离）、筹码（160日换手三角分布/POC/价值区）、公告/媒体/研报词典情绪、涨跌停微观情绪与温度×0.4。

### 3.2 数据获取与整合优化

| 层 | 做法 |
|---|---|
| 并行 | 全A腾讯快照 与 新浪基金列表+腾讯基金批量行情并行；K线并发20；深研冷缓存/分钟并发；基金精选复用A股K线池 |
| 批量化 | 腾讯行情80只/批；基金2,221只用约28请求/8并发，约3–4秒；全A5,225只用少量批次；新浪四档按60只深研池逐只但并发 |
| 缓存分层 | 磁盘K线（盘中90s，盘后6h）；SQLite四档4h/公告2h/媒体1h/研报12h/分钟盘后6h/涨停池6h；内存市场快照；研究历史表；服务重启读缓存 |
| 失败降级 | 四档缺失→腾讯当日/5日+主动买卖+五档；分钟缺失→热力不可用但其余继续；公告/媒体/研报各自保留旧缓存或空；涨停池失败→基础宽度；基金列表旧缓存12h |
| 口径隔离 | 腾讯主力/新浪四档/基金模型分别标注；基金不借A股估值/主力/新闻字段；缺失不补假数据 |
| 实测耗时 | 新DB冷重建约58秒；热刷新17.6–18.2秒；重启即读快照；AI报告约8秒，流式追问首token约1.1秒 |

### 3.3 可搜索范围和为何之前“搜不到”

- 旧版仅覆盖腾讯 `GP-A/GP-A-CYB/GP-A-KCB` 的5,225只沪深A股，**不含场内基金**；北交所360只（`bj`）被排除；B股、可转债也不在范围。
- 现支持：6位沪深A股（含ST/新股/科创/创业，可搜到但按规则不入选）以及场内基金 `5xxxxx`（沪ETF/LOF等）、`1xxxxx`（深ETF/LOF/REITs等）。输入名称/代码/带sh/sz前缀均可；详情直查任意在范围标的；深研池外个股/基金按需拉取技术/深研（首次约6秒）。
- 如搜的是 **北交所（920/8开头等）、B股、港股通、可转债、或未上市/已退市无行情** 的代码，会被明确提示不在当前范围；不再只是“没有结果”。场内基金若停牌/无有效行情也可能不在快照，详情提示原因。

---

## 4. 账户中心：真实券商QMT / 真实人工账本（不是模拟）

**完整接入手册、状态映射、失败排查、联调验收清单见 [docs/BROKER_QMT.md](docs/BROKER_QMT.md)。**

### 4.1 这轮落地的真实能力

- **xtquant 250807.1.2 已安装并可导入**；`broker_qmt.py` 真实官方SDK适配（连接/资产/持仓/委托/成交/限价下单/撤单）。
- **`broker_service.py`**：`POST /api/accounts/{id}/sync` 连官方QMT → 读取真实资产、持仓、委托、成交 → 写入SQLite `broker_account_snapshots/broker_positions/broker_orders/broker_trades/broker_connections` → 对账本地订单与`qfill_`成交镜像 → 写`broker.sync`审计。UI账户页显示“连接并同步”、真实总资产/可用资金/持仓（含券商会话可用数量）/委托/成交/最近同步/错误原因。
- **真实下单**：账户页或个股详情选择 `qmt_real` 账户提交 **LIMIT限价单** → 券商可用资金/可卖数量校验 → 本地`submitting` → `XtQuantTrader.order_stock` → 返回券商委托号 → `submitted`（已报）→ 自动同步券商回报；**未成交不写持仓/成交**；外部QMT终端下的委托同步显示为`broker_external`。
- **真实撤单**：QMT委托行“撤单”二次确认 → `cancel_order_stock` → 自动同步，最终状态以券商回报为准；`unknown`/失败不自动重试。
- **审计/数据**：所有QMT同步/下单/撤单/失败入SHA-256审计链；`accounts.meta_json`存QMT路径/完整账号仅本机，UI/API只回脱敏后4位。
- **失败路径已真实演练**：本机无QMT终端，登记临时账户指向空目录后发起同步 → 3.1秒返回“QMT终端连接失败（返回码-1）”，账户保持未连接、0持仓、0委托、0假成交、无虚构余额；随后测试账户已清除。
- **FakeQmtClient全流程单测**：资产/持仓同步→下单已报（不记成交）→券商异步回报成交→同步写真实持仓、成交、费用→外部委托同步→撤单→状态/审计链；全部通过。
- **真实人工确认账本 `manual_live`**：不模拟撮合、不自动发单；登记真实券商名称/资金账号，你在券商官方App真实成交后回填价格/股数/备注（支持部分成交），写SQLite并计算已实现盈亏；自动规则仅对这类账户生成“人工待办”。

### 4.2 必须如实告知的边界

1. **当前环境没有你的券商QMT终端与资金账号，未进行真实资金下单验收。** 不能宣称“真实实盘已跑通”；已做的是xtquant安装/实际连接失败路径、完整代码路径与Fake端到端单测。真实柜台上的连接、回报时延、撤单代码、费用回报需你本机按 [联调清单](docs/BROKER_QMT.md#7-联调验收清单有真实qmt环境后) 验证。
2. **QMT真实自动发单当前未启用**：账户页明确显示“当前QMT账户不自动动用真实资金；自动规则仅对真实人工待办账本生效；QMT自动规则需完成连接验证与单独授权后启用”。在未验证的真实柜台上直接让自动止损/目标循环发真单，是用真实资金承担软件缺陷风险；需单笔试跑、对账、幂等/熔断完成后再开。
3. **需要你先提供/确认**：券商名称、是否已获批QMT/miniQMT程序化权限、官方终端是否已登录、`userdata_mini`目录、资金账号、账户类型（STOCK/CREDIT）。把这些填入账户向导并“连接并同步”，才能从“适配器就绪/未连接”进入真实数据。
4. **不做**：读取券商密码/验证码、模拟点击/RPA/ADB外挂、绕过审批、通用直连未知券商、伪造真实回报。
5. **安全**：默认本机模式只绑`127.0.0.1`，V3.6起所有业务API都需要用户登录；远程访问需用 `start-quantdesk-remote.cmd`（服务器访问口令 + 用户账号/角色两层保护），且电脑需保持开机联网；SQLite含真实账号/路径，请勿外传。

---

## 5. 数据库与核心技术栈

### 5.1 SQLite（WAL，schema v10）· `data/quant/quantdesk.db`

| 域 | 表 |
|---|---|
| 真实账户与执行 | `accounts`（qmt_real/manual_live；paper仅单测）, `orders`, `fills`, `lots`, `brackets`, `audit_logs` |
| QMT真实券商镜像 | `broker_account_snapshots`, `broker_positions`, `broker_orders`, `broker_trades`, `broker_connections` |
| 券商条件单 | `conditional_rules`（6条当前规则，全部draft；group_id `cg_b4ced41277`；记录触发价/限价/数量/填写步骤/风控备注/本地状态/broker_ref） |
| V3.2 策略/模拟 | `strategy_reports`（11份回测报告：全期/训练/样本外指标+净值+交易明细）；`sim_accounts`（2个虚拟影子盘）、`sim_positions`、`sim_trades`、`sim_pending_orders`（6条待买）、`sim_equity`（2行起点）、`sim_signals`（6条） |
| V3.3 复盘 | `review_snapshots`（每个影子盘每个交易日一份复盘：实际开/收偏差、回撤/滚动超额/连亏/市场状态、触发与建议、防守模式） |
| 研究缓存 | `fund_flow_daily`（7,320行）, `minute_bars`（94,762行）, `news_items`（1,164）, `research_reports`（420）, `deep_fetch_log`, `market_sentiment`, `factor_snapshots`（240）, `signals`（8） |
| V3.6/V3.7 账号/会话/管理 | `users`（用户名/显示名/角色/状态/密码哈希/最近登录；V3.7新增 `super_admin` 受保护超级管理员标记）、`user_sessions`（设备会话，token哈希/IP/UA/到期/撤销）、`user_settings`（每用户策略参数）、`system_settings`（注册开关 + V3.7 `max_users`/`max_sessions_per_user`；缺省20/3）、`admin_events`（管理操作日志） |
| AI会话 | `ai_conversations`（1；V3.5 `pinned` + V3.6 `user_id` 归属；多对话CRUD）, `ai_messages`（5；基础报告+2轮真实追问） |

- 最终状态：真实券商账户`accounts=0`、`orders=0`、`fills=0`、`broker_*=0`、`conditional_rules=6`（全部`draft`）、`audit_logs=1`（仅`conditional.generated`；链校验通过）、`ai_conversations=1/ai_messages=5`、`strategy_reports=11`、`sim_accounts=2`、`sim_pending_orders=6`、`sim_signals=6`、`sim_equity=2`；**没有真实券商账户/假成交**；2个影子盘是纯虚拟资金研究模拟，不发送券商委托、不连接同花顺，也不写入真实交易审计链。券商条件单是本地填写清单，未向任何券商发送；要开始真实交易请按券商条件单工作台手动设置，或连接QMT/真实人工账本。
- 审计哈希链：`SHA256(prev_hash|ts|account_id|event|payload_json)`；同步/下单/撤单/失败/人工回填/账户创建均写链；不可删除历史审计行（否则链断）。
- AI会话：`ai_conversations`（含`pinned`、`user_id`）+ `ai_messages(...)`；`/api/ai/conversation`读取完整线程，`/api/ai/conversations`列表/新建/改名/置顶/删除；所有查询按当前登录用户过滤（跨用户不可见），`pinned`优先+`updated_at`降序。
- 账号与权限：V3.6 新增 `users/user_sessions/user_settings` 等表；PBKDF2-SHA256 密码哈希、会话 token 哈希存储、30天过期；首个账号初始化**超级管理员**并认领旧对话/参数；V3.7 超级管理员不可删除/停用/降级，普通管理员只能管理普通成员、不能改系统设置；默认每账号最多 3 台设备同时在线、最多 20 个账号（可调）。普通成员仅只读共享研究数据，实盘/条件单/模型配置/全局写操作/管理端仅管理员。详见 [docs/ACCOUNTS_AND_ADMIN.md](docs/ACCOUNTS_AND_ADMIN.md)。
- 架构与迁移说明：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

### 5.2 核心技术栈归纳

| 层 | 技术选型 | 关键点 |
|---|---|---|
| 运行时 | **Python 3.13**（Windows 64） | 单进程Uvicorn、多线程后台（行情15s、自动8s、AI SSE生成器） |
| Web/API | **FastAPI 0.168 + Uvicorn 0.58 + Pydantic 2.14 + SSE StreamingResponse** | REST + SSE；fail-closed风控；输入校验；本地绑定 |
| 量化计算 | **pandas 3.1.2 + NumPy 2.5.5** | 全A六因子、订单流分位、筹码三角分布、基金五因子、资金加权成本 |
| 行情/数据 | **requests 2.34 + curl_cffi 0.17 + AKShare 1.20.97** | 腾讯快照/五档/日K/分钟、新浪基金列表/四档、东财公告/研报/涨停池/媒体只读搜索 |
| 数据库 | **SQLite 3 WAL + 外键 + 索引 + 写锁 + SHA-256审计链** | 零运维本地文件；真实券商镜像与AI记忆；std lib `sqlite3/hashlib`，无ORM |
| 真实券商 | **xtquant 250807.1.2（QMT/miniQMT官方SDK）** | 真实资产/持仓/委托/成交同步，LIMIT下单/撤单，券商回报驱动成交；未连接不伪造 |
| 券商条件单 | **原生券商App条件单 + QuantDesk规则生成/SQLite/CSV** | 零QMT门槛；低吸区间/止损/目标止盈；本地状态跟踪与审计；不发送券商指令、不伪造成交 |
| LLM | **DeepSeek账号流式SSE（DSH本机令牌）+ OpenAI兼容流式** | `thinking:disabled`；首token约1秒；上下文结构化数据；令牌/Key不回浏览器 |
| 前端/移动 | **原生 HTML5/CSS3 + ES2022 + Canvas2D + PWA + Capacitor 7.6.11 Android WebView** | 无React/Vue/打包器/CDN；K线/雷达/筹码/热力图；AI线程+Markdown表格；Android APK内置同一套前端+首次服务器连接向导 |
| 桌面打包 | **PyInstaller 6.22 onefile + Windows ICO + 种子数据** | `dist/QuantDesk.exe`约80MB；内嵌前端/后端依赖/缓存，首次释放数据到exe旁`data\\quant`；支持`--lan`手机接入 |
| 测试/工程 | **pytest 9.2（83 passed）+ Playwright 1.66/Chrome + pyproject + scripts/verify.py + mobile工程** | 因子公式、基金模型、SSE会话、QMT映射、条件单、指标范围、回测次日开盘/费用/无偷价、影子盘T+1回放幂等、访问口令401/200与CORS、复盘跳空/涨跌停/收盘反向识别、防守暂停/减半仓位、live API契约、V3.5多对话CRUD/pin排序/删除级联/schema8迁移、V3.6账号/会话/多用户隔离/管理端权限；桌面1920/1440/1366/1280/1024与移动390验收 |

---

## 6. 界面与截图（V3.7版本）

| 截图 | 内容 |
|---|---|
| [01 决策终端 1920](screenshots/v3/01-overview-1920.png) | A股+基金双范围、新权重、真实参数下计划、最新AI报告（已生成） |
| [02 场内基金榜](screenshots/v3/02-funds-1440.png) | 20只基金独立模型：五因子/技术/盘口/成本热力；PE/主力四档为—，主动买盘/委比单独标注 |
| [03 大单成本/平均获利/盈亏榜](screenshots/v3/03-smartmoney-1440.png) | 超大单/大单/主力平均成本、平均获利、每股浮盈、估算合计浮盈、日均流入流出与均额比 |
| [04 订单流榜](screenshots/v3/04-orderflow-1440.png) | 主动买卖、五档、四档净额、连续净流入、加速度/背离 |
| [05 个股详情](screenshots/v3/05-stock-detail-1440.png) | 新综合分拆解、条件计划、K线、雷达 |
| [06 大单盈利结构详情](screenshots/v3/06-smartmoney-detail-1440.png) | 大单盈利结构14项指标 + 筹码成本分布 + 口径说明 |
| [07 热力图与盘口](screenshots/v3/07-microstructure-heatmap-1440.png) | 五档深度、筹码分布、真实分钟成交量热力、POC/价值区 |
| [08 AI真实追问](screenshots/v3/08-ai-chat-1440.png) | SSE多轮对话：大单对比Markdown表格、分层结论、目标/ RR |
| [09 AI追问二：基金隔离](screenshots/v3/09-ai-followup-1440.png) | “纳指ETF 87分能否当A股候选重仓？”回答不混排、不重仓、独立观察池 |
| [10 真实账户引导](screenshots/v3/10-accounts-onboarding-1440.png) | 无模拟入口；QMT实盘直连/真实人工账本；xtquant已装、终端未检测到如实展示 |
| [11 QMT连接向导](screenshots/v3/11-qmt-connect-dialog-1440.png) | 券商/资金账号/userdata_mini/账户类型；安全边界提示 |
| 移动端 | [终端](screenshots/v3/12-mobile-terminal-390.png) · [基金](screenshots/v3/13-mobile-funds-390.png) · [大单榜](screenshots/v3/14-mobile-smartmoney-390.png) · [热力图](screenshots/v3/15-mobile-heatmap-390.png) · [真实账户](screenshots/v3/16-mobile-accounts-390.png) · [QMT向导](screenshots/v3/17-mobile-qmt-dialog-390.png) |
| V3.1 条件单/移动端 | [条件单工作台1440](screenshots/v3/18-conditional-workbench-1440.png) · [规则卡片详图](screenshots/v3/20-conditional-rules-1440.png) · [1024单列AI修复](screenshots/v3/25-ai-fixed-1024.png) · [手机AI重叠修复](screenshots/v3/21-mobile-ai-fixed-390.png) · [手机条件单页](screenshots/v3/22-mobile-conditional-390.png) · [手机规则卡](screenshots/v3/23-mobile-conditional-rule-390.png) |
| V3.2 策略模拟/回测 | [策略库1440](screenshots/v3/30-strategy-lab-1440.png) · [策略详情/净值/交易明细](screenshots/v3/31-strategy-detail-1440.png) · [影子模拟盘](screenshots/v3/32-shadow-sim-1440.png) · [同花顺/边界指南](screenshots/v3/33-howto-guide-1440.png) · [手机策略库](screenshots/v3/34-mobile-strategy-lab-390.png) · [手机净值明细](screenshots/v3/35-mobile-strategy-detail-390.png) · [手机模拟盘](screenshots/v3/36-mobile-shadow-sim-390.png) |
| V3.3 远程/复盘 | [访问口令保护](screenshots/v3/37-auth-required-1440.png) · [每日复盘/偏差预警](screenshots/v3/38-daily-review-1440.png) · [信号vs实际开盘收盘偏差表](screenshots/v3/39-execution-drift-1440.png) · [手机每日复盘](screenshots/v3/40-mobile-daily-review-390.png) |
| V3.4 手机适配 | [手机多因子卡片第1页](screenshots/v3/50-mobile-screener-page1-390.png) · [第2页](screenshots/v3/51-mobile-screener-page2-390.png) · [名称搜索](screenshots/v3/52-mobile-screener-search-390.png) · [动量因子降序](screenshots/v3/53-mobile-screener-sort-390.png) · [AI表格完整显示](screenshots/v3/54-mobile-ai-table-fit-390.png) · [桌面搜索/排序工具栏](screenshots/v3/55-desktop-screener-tools-1440.png) · [460px全页长截图](screenshots/v3/56-mobile-full-460.png) · [公网APK等价加载顶部](screenshots/v3/57-mobile-v34-public-top-390.png) · [公网加载第2页](screenshots/v3/58-mobile-v34-public-page2-390.png) |
| V3.7 我的/K线/超管/上限 | [我的·超级管理员](screenshots/v3/85-mobile-my-super-390.png) · [我的·普通成员](screenshots/v3/86-mobile-my-member-390.png) · [抽屉头部无重叠](screenshots/v3/87-mobile-drawer-header-390.png) · [近一年K线](screenshots/v3/88-mobile-kline-year-390.png) · [全屏K线+光标](screenshots/v3/89-mobile-kline-fullscreen-390.png) · [后台概览](screenshots/v3/90-admin-v37-overview-1440.png) · [超管/受保护行](screenshots/v3/91-admin-v37-users-super-1440.png) · [上限设置](screenshots/v3/92-admin-v37-settings-limits-1440.png) · [普通管理员受限](screenshots/v3/93-admin-v37-opsadmin-users-1440.png) · [普通管理员只读设置](screenshots/v3/94-admin-v37-opsadmin-settings-1440.png) · [第3台设备409](screenshots/v3/95-mobile-login-limit-390.png) |
| V3.6 账号/管理端 | [登录页](screenshots/v3/72-desktop-login-1440.png) · [初始化管理员](screenshots/v3/73-desktop-setup-admin-1440.png) · [手机登录](screenshots/v3/74-mobile-login-390.png) · [管理后台概览](screenshots/v3/75-admin-console-overview-1440.png) · [用户管理](screenshots/v3/76-admin-console-users-1440.png) · [手机管理端](screenshots/v3/77-admin-console-mobile-390.png) · [账号与安全](screenshots/v3/78-account-security-1440.png) · [成员交易账户锁定](screenshots/v3/79-member-mobile-paper-locked-390.png) · [成员实验室只读](screenshots/v3/80-member-mobile-lab-readonly-390.png) · [会话与设备](screenshots/v3/81-admin-console-sessions-1440.png) · [系统设置](screenshots/v3/82-admin-console-settings-1440.png) · [手机设置](screenshots/v3/83-member-mobile-settings-390.png) · [手机注册](screenshots/v3/84-mobile-register-390.png) |
| V3.5 导航/AI中枢 | [手机安全区+七项导航](screenshots/v3/60-mobile-terminal-safearea-390.png) · [手机AI多对话](screenshots/v3/62-mobile-ai-hub-390.png) · [新建对话](screenshots/v3/63-mobile-ai-new-chat-390.png) · [保留置顶](screenshots/v3/64-mobile-ai-pinned-390.png) · [手机设置](screenshots/v3/65-mobile-settings-dialog-390.png) · [桌面三栏AI中枢](screenshots/v3/66-desktop-ai-hub-1440.png) · [桌面AI入口卡](screenshots/v3/67-desktop-terminal-ai-entry-1440.png) · [360px AI中枢](screenshots/v3/69-mobile-ai-hub-360.png) · [公网AI中枢](screenshots/v3/70-mobile-v35-public-ai-390.png) · [公网终端](screenshots/v3/71-mobile-v35-public-terminal-390.png) |

---

## 7. 启动、配置、API、测试

```powershell
# 1) 运行（或双击 start-quantdesk.cmd）
python -m quantdesk --host 127.0.0.1 --port 8765
# 2) 一键体检（版本/范围/深研/审计/真实账户）
python scripts/verify.py
# 3) 测试：83 passed
python -m pytest -q tests
```

- 依赖：`requirements.txt`（运行时，含 `xtquant`、`akshare`、`curl_cffi`）；`requirements-dev.txt`（pytest/playwright）。
- V3.7 公网/带口令实例体检：`python scripts/verify.py --url <公网地址> --token <访问口令> --username <管理员用户名> --password <管理员密码>`（或环境变量 `QUANTDESK_VERIFY_USER/QUANTDESK_VERIFY_PASSWORD`）；首次部署先打开页面初始化管理员，再创建成员账号。
- 本机源码模式重启读缓存约1–2秒交互；全新数据目录首次全量约58秒（首次运行会生成本地 `data/quant`，不随仓库提交）。
- 可配置环境变量：`QUANTDESK_DSH_CREDENTIALS`（DSH凭据位置）；`OPENAI_API_KEY`/`DEEPSEEK_API_KEY`（OpenAI兼容）；`QUANTDESK_QMT_PATH`/`QMT_USERDATA_PATH`（QMT终端自动探测提示）。LLM配置保存在`data/quant/llm_config.json`，不入库不回显。
- `GET /api/health`：版本3.7.0、A股/基金数、深研数、DB counts/审计、QMT运行态、真实券商连接状态。
- **主要新增/变更API**：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/market` | A股深研60 + `fund_advanced`20 + `universe`7,446 + 新权重/公式/AI |
| GET | `/api/stock/{symbol}` | 个股/场内基金通用详情；基金走独立分支，不生成A股计划 |
| POST | `/api/refresh` | 重抓并重算；盘后复用K线缓存；热刷新约17–18秒 |
| POST | `/api/ai/analyze` | 真实非流式生成新基础报告并新建SQLite会话 |
| POST | `/api/ai/chat` | **SSE流式多轮追问**（`data: {"type":"meta|delta|done|error",...}`） |
| GET | `/api/ai/conversation?conversation_id=` | 读取会话/消息/最新报告（显式无效id返回404） |
| GET/POST | `/api/ai/conversations` | 当前用户对话列表（pinned优先）/新建空对话或指定标题 |
| PATCH/DELETE | `/api/ai/conversations/{id}` | 改名/保留置顶(pinned)；删除本人对话及全部消息（跨用户404） |
| GET/POST | `/api/auth/status` · `/api/auth/register` · `/api/auth/login` | V3.6 初始化/注册/登录（首个账号为管理员；远程模式仍需服务器访问口令） |
| GET/POST | `/api/auth/me` · `/api/auth/logout` · `/api/auth/change-password` · `/api/auth/sessions` · `/api/auth/sessions/{id}` (DELETE) | 当前用户信息/退出/改密（保留当前设备）/我的登录设备与撤销 |
| GET/POST/PATCH/DELETE | `/api/admin/overview` · `/api/admin/users` · `/api/admin/users/{id}` · `/api/admin/users/{id}/revoke-sessions` · `/api/admin/sessions` · `/api/admin/sessions/{id}` · `/api/admin/settings` · `/api/admin/events` | V3.6 管理后台（仅管理员）：概览/用户CRUD/重置密码/停用/撤销会话/设备/注册开关/操作日志 |
| GET/POST | `/api/accounts` | 真实账户列表；注册`qmt_real`/`manual_live`（不接收paper） |
| POST | `/api/accounts/{id}/sync` | **QMT真实同步**：资产/持仓/委托/成交→SQLite；失败返回诊断且不写假数据 |
| POST | `/api/accounts/{id}/orders` | QMT真实限价委托；manual_live只生成真实待办 |
| POST | `/api/orders/{id}/cancel` | QMT真实撤单请求；人工待办作废 |
| POST | `/api/orders/{id}/confirm` | 仅真实人工账本回填实际成交（支持部分成交） |
| POST | `/api/accounts/{id}/automation` | 真实人工待办规则；QMT自动规则当前不启用 |
| GET | `/api/audit` · `/api/db/stats` | 审计链、行数、schema v10（仅管理员） |
| GET/POST | `/api/conditional` · `/api/conditional/generate` · `/api/conditional/legs/{id}/status` · `/api/conditional/export?format=txt|csv` | 券商条件单工作台（GET自动按最新计划生成/读取，POST重生成/本地状态/导出）；详见[docs/CONDITIONAL_ORDERS.md](docs/CONDITIONAL_ORDERS.md) |
| GET | `/api/network` | 电脑局域网地址/是否`--lan`，供手机连接向导显示 |
| GET/POST | `/api/strategies` · `/api/strategies/{id}` · `/api/strategies/backtest` | V3.2策略库、回测明细、重算（9示例+2改进候选、训练/样本外） |
| GET/POST | `/api/sim` · `/api/sim/accounts` · `/api/sim/accounts/{id}` · `/api/sim/accounts/{id}/run` | V3.2虚拟影子模拟盘：列账户/开户/明细/按交易日回放；不连接券商或同花顺 |
| POST | `/api/sim/accounts/{id}/defense` | V3.3防守模式：normal/half/paused；只影响后续新买入，卖出/止损不变 |
| GET/POST | `/api/review` · `/api/review/run` | V3.3每日复盘：最新快照/回放并生成；信号vs次日实际开收盘、回撤、滚动超额、连亏、市场状态、建议 |
| GET | `/api/paper` | **410已下线**（旧模拟入口） |

---

## 8. 限制、风险与下一步

1. **实盘未验收**：没有你的QMT终端/账号；真实同步/下单/撤单代码与失败路径/Fake全流程已验证，但真实柜台回报时延、费用、部成/撤单状态需按[联调清单](docs/BROKER_QMT.md#7-联调验收清单有真实qmt环境后)逐步验证。**QMT自动发单未启用**，当前自动规则仅真实人工待办。
2. **模型估算非事实**：大单平均成本/平均获利/估算浮盈、筹码、主力成本、热力图均为公开数据模型代理；未计大单中途卖出/调仓、无L2逐笔/席位；新闻为词典粗筛；研报覆盖不均；基金无折溢价/IOPV/跟踪误差/成分基本面；结果不保证收益。
3. **未做walk-forward/样本外回测与交易成本冲击建模**；权重为透明研究设定，当前仅2026-12-25单日快照的规则输出，不代表未来表现。
4. **公开源依赖**：腾讯/新浪/东财可能限流、延迟、接口变动；无交易日历节假日表，节假日可能当作休市或旧快照；媒体搜索本机证书异常用`verify=False`只读公开数据，不带凭据；上游失败按缓存/降级处理。
5. **真实账户数据敏感**：SQLite含QMT路径/完整资金账号/真实成交；V3.6起实盘账户/条件单/审计/模型配置/管理端仅管理员可访问，普通成员无法读取；默认只绑`127.0.0.1`，远程模式再加服务器访问口令+HTTPS隧道。仍建议只在可信设备使用；APK为debug签名自用壳，公开固定域名需HTTPS与正式签名。
6. **下一步优先级**：
   - ① 你在本机按BROKER_QMT清单验证真实QMT连接/同步/小仓限价/撤单/成交对账；
   - ② 验证通过后实现QMT自动执行器（单日亏损熔断、最大发单次数、人工暂停、幂等/回报对账）；
   - ③ 多年walk-forward因子验证、行业/风格暴露、基金折溢价与跟踪误差、组合层风险预算；
   - ④ 项目拆包/迁移脚本/任务队列/监控；PWA→Capacitor手机壳与推送告警（见[MOBILE_ROADMAP](docs/MOBILE_ROADMAP.md)）。

---

## 9. 免责声明

本项目仅用于量化研究、交易纪律演练与软件工程演示，不构成证券投资咨询、邀约或收益保证。所有评分、价格区间、止损、目标价、股数、大单/主力成本盈利估算、自动规则与AI文案均为机械规则/模型在当前数据上的条件式输出，可能错误、滞后或过时。任何真实交易决策与后果由用户本人独立判断并承担；QMT真实委托将通过你授权的券商账户实际执行，请务必核对证券、方向、价格、数量、资金/股份可用性、费用、权限与程序化报备要求，先小仓验证。数据来源：腾讯证券、新浪财经、东方财富公开接口（只读）；本项目与数据源、DeepSeek、OpenAI、xtquant/迅投及任何券商无关联或背书关系。
