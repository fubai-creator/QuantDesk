# 手机App与桌面EXE交付说明（V3.9.1）

## V3.9.1 固定地址内置、启动不再弹窗、会话滑动续期（2026-12-28 晚）

**APK：`dist/QuantDesk-Mobile-Android.apk`，版本 3.9.1（versionCode 41），约 4.11MB，同签名可覆盖安装；EXE/前端 3.9.1，SQLite schema v12。**

1. **打开自动连接固定地址**：APK 内置 `https://quantai.dpdns.org`；启动时自动连接，**不再弹出“服务器连接 / 访问口令”窗口**，也不要求填写地址或口令。旧版 APK 保存的 `*.trycloudflare.com` 临时地址会自动迁移到固定地址；非原生浏览器保持同源。
2. **失败只在登录页提示**：网络断开/服务器临时不可达时，登录页显示“无法连接服务器……再次点击登录重试”，不会自动弹出服务器设置；再次点“登录”即可。已显示缓存数据后刷新失败只显示顶部提示，不强制退出。
3. **免反复输口令**：账号登录一次后，设备会话 30 天滑动有效（剩余不足 15 天时自动续到 30 天）；活跃设备无需反复登录；连续 30 天未使用才过期。生产会话上限 5 台，同设备重新登录不占新名额；可在“我的 → 账号与安全 → 登录设备”逐台撤销。
4. **服务器连接改为高级设置**：只在用户主动点击登录页“服务器连接（高级）/ 顶栏图标 / 我的菜单”时打开；访问口令折叠在“私有部署高级选项”里，默认收起。公网固定部署仍强制账号登录与权限校验；共享访问口令对私有部署可选。
5. **覆盖升级**：3.9.1 与 3.9.0 使用同一签名。直接安装覆盖即可；升级保留应用数据、设备 ID 与现有登录会话。若旧会话已失效，则只需重新输入一次个人账号密码。旧 3.9.0 APK 仍可使用，但仍按旧逻辑（旧地址存储需手动处理），建议升级。
6. **验证**：pytest **136 passed**；原生壳 Playwright 模拟 **19/19**；生产真实链路 **33/33**（含生产 DB 滑动续期实测、模拟原生壳真实登录、无弹窗、无 JS 错误、所有测试会话已清理）；APK 3.9.1(41) 内嵌资源与磁盘一致、签名与旧版一致。
7. **部署**：生产后端已更新为 3.9.1/schema 12，固定域名/命名隧道/开机自启保持不变。首屏速度仍受 Cloudflare 免费外部链路影响（本次生产模拟从打开到登录完成约 8.9s、全量 universe 约 25.7s；重复打开有缓存优先）。
8. **真机待验证**：覆盖安装后保留会话/设备 ID、旧地址迁移、无弹窗、返回键、K 线手势；如遇异常请反馈。安全模型与路线图见 `docs/SECURITY.md`。

> 以下为 V3.9.0 及更早版本的历史说明。

## V3.9 打开秒开/自动刷新、设备级登录去重、固定域名（2026-12-28 晚）

**APK：`dist/QuantDesk-Mobile-Android.apk`，版本 3.9.0（versionCode 40），约 4.2MB，同签名可覆盖安装；EXE/前端 3.9.0，SQLite schema v12（自动迁移，新增 `user_sessions.device_id`）。**

1. **打开更快、每次自动最新**：首屏 `/api/market?lite=1`（不含 5MB universe）先渲染，后台再补全；最近轻量快照（按用户隔离、去 AI）存 IndexedDB，**再次打开缓存优先秒开**（实测 0.13s 渲染）；SW 改 stale-while-revalidate；服务端自动刷新（交易日约每90秒/收盘后补刷一次，打开行情过期也会后台触发）；前端每 10 秒只轮询轻量 `/api/market/meta`，仅变化时才拉完整行情；自动刷新完成后页面自动重绘。首次打开仍需下载轻量快照，免费隧道慢时可能数秒。
2. **同一设备只算一台**：每浏览器/APK 安装生成稳定 `device_id`（localStorage，APK 覆盖升级保留）；登录时同设备旧会话被替换，不再占新名额；上限生产设为 5。**旧版 APK 仍可连接，但建议更新到 3.9.0 才带去重**。同一账号不同浏览器/不同手机仍各算一台（符合设备上限语义）。
3. **固定地址（已完成）**：Cloudflare Named Tunnel 已切换，固定地址 **`https://quantai.dpdns.org`**（2026-12-28 18:52；旧 Quick Tunnel 已停）；手机“服务器连接”把地址改为它、口令留空即可。操作记录见 `docs/NAMED_TUNNEL_SETUP.md`。
4. **登录/口令**：访问口令层临时关闭（口令留空），账号登录仍强制；自助注册关闭；管理员密码由用户保管。
5. **测试**：pytest 133 passed；dev verify 31/31；本地/阻断网络下缓存重载仍渲染；生产同设备重复登录旧 token 401；APK 3.9.0(40) 签名与旧版一致。
6. **开机自启（已配置）**：当前用户登录后自动运行隐藏脚本 `C:\Users\Public\QuantDesk\start_named_stack.ps1`（启动文件夹快捷方式），拉起后端+命名隧道+看门狗；实测停掉全部后 10–17 秒恢复 `https://quantai.dpdns.org`；日志 `startup.log`；需登录 Windows（可锁屏）。

> V3.8 及更早说明保留如下，作为历史记录。

## V3.8 五项导航、短线强势/涨停观察、规则交易与刷新修复（2026-12-28午间）

**APK：`dist/QuantDesk-Mobile-Android.apk`，版本3.8.0（versionCode39），约4.2MB，直接覆盖安装旧版；EXE/前端3.8.0，SQLite schema v11（自动迁移，新增 `rule_trade_plans`；保留全部账号/会话/对话/设置）。** 盘中复盘见 [DAILY_REVIEW_2026-12-28.md](DAILY_REVIEW_2026-12-28.md)，研究见 [STRATEGY_RESEARCH.md](STRATEGY_RESEARCH.md) §9。

1. **刷新失败修复 + 提速**：修复 `NoneType.__format__`（盘中缺失字段 `None` 直接 `:.2f` 导致整次刷新失败）；快照/基金并行、K线/分钟缓存与并发、深研“仅缓存组装→慢缓存后台预热”、8 秒冷却。实测热刷新 **13.5s**（原 17.5–20.8s）、冷分钟 **17.6s**、8 秒内重复点击 **0.47s**。刷新仍需管理员权限；普通成员可查看已更新的快照。
2. **底部五项导航**：**决策 / 选股 / AI策略 / 交易 / 我的**（AI 居中、不换行、安全区不变）；桌面侧栏同步。选股子标签：全市场选股（默认）/ 深研因子 / 短线强势；交易子标签：规则交易（默认）/ 策略库 / 影子盘 / 复盘 / 条件单·实盘。
3. **短线强势 / 涨停·首板观察**（选股→短线强势）：资金强势 Top20（short_score、主力净流入率当日/5日、5日涨幅、量比/换手、RSI、风险标签）；涨停池 41 条（首板优先，连板标签、封板资金、炸板、换手、行业）；首板研究**同时展示** 13 日小票样本（-0.69%/43.3%）与 116 池 2 年样本（+0.71%/54.3%），明确“观察/复盘，不是自动买入推荐”。梅雁吉祥(600868) 为 2 板观察标的。
4. **规则交易**（交易→规则交易）：选股/短线卡片/个股抽屉“制定交易规则”→预选股票与策略→生成**同花顺 AI 口令**（必含股票名称+代码、买入条件、卖出条件；附简化版）、精确规则、止损价/移动止盈/最长持有/高开不追、回测摘要（资金流策略标注 7–9 月校准段/10–12 月验证段）、券商/同花顺设置清单、风险提示→保存“我的交易计划”→状态（待设置→已在券商或同花顺设置→已触发或已成交/已取消/已过期）/备注/删除。每用户独立，普通成员可用；**不代下单、不登录同花顺/券商**（无官方个人自动交易 API）。
5. **选股模型**：过热只软扣分（0–3 分 + 风险标签 + risk_level/position_multiplier 建议半仓），`action_score` 排序；不再硬拦截。研究依据：过热≠会跌；真正负期望的是追高开>7%（-2.00% vs +0.27%）；新策略统一“高开>5%不追”。
6. **策略库 14 条**：新增 2 个“研究候选·高风险”资金流策略（`v38_flow_mom_strong`、`v38_flow_mom_cool`）与 2026-12-28 下午按用户偏好追加的 **`v38_aggressive_chase`「追高/打板强势·2日（极高风险）」**（今日涨幅≥7%含涨停、强资金、高开≤9%可追；120日 +44.45%/-11.12%/144笔/胜率52.1%，7–9月+1.35%、10–12月+43.61%；仅研究候选、小仓、不标 validated）；策略详情显示研究窗口与校准/验证段，不再误称“样本外”。
9. **热更新（12-28下午）**：生产临时关闭访问口令（账号登录仍强制；自助注册临时关闭），原公网地址保持不变；APK 无需重装。以后改版用 `scripts\update_backend.ps1 -NoToken`（或 `-UseToken` 恢复口令），只重启后端、不重启隧道；`scripts\watch_backend.ps1` 负责后端掉线自愈。免费 Quick Tunnel 在隧道/电脑重启后仍会换地址；永久固定需域名+Named Tunnel/Tailscale/VPS。
7. **返回键**：弹窗→K线全屏→抽屉→搜索→选股/交易子标签→交易子层（计划展开/策略详情/影子盘详情）→一级模块 exit；规则交易生成结果/展开计划优先收起。一级模块之间不互相回退。
8. **测试/构建**：pytest 128 passed；前端冒烟 61/61；移动端 390/360 E2E（5 导航、短线强势、规则计划、返回键、无横向溢出）；APK 3.8.0(39) 签名与旧版一致（`c5eeb8a7…`），assets 含 `v10.css`/新 `app.js`/`admin.*`。真机（实体 Android 返回键/双指缩放）仍无设备实测，网页层已自动化验证。

> V3.7 及更早说明保留如下，作为历史记录。

## V3.7 我的中心、K线近一年缩放、超级管理员/登录限制、系统返回键（2026-12-27晚）

**APK：`dist/QuantDesk-Mobile-Android.apk`，版本3.7.0（versionCode38），约4MB，直接覆盖安装旧版；EXE/前端3.7.0，SQLite schema v10（自动迁移）。** 账号/超级管理员/登录上限/管理端说明见 [ACCOUNTS_AND_ADMIN.md](ACCOUNTS_AND_ADMIN.md)。

1. **底部第7项“设置”改为“我的”**：个人中心头部显示头像/显示名/@用户名/角色徽章（**超级管理员 / 管理员 / 普通成员**）、当前服务器与已登录设备数；分组：账号（账号与安全=改密/登录设备、退出登录）、设置（服务器连接/访问口令、策略参数、AI模型设置[管理员]、刷新全市场[管理员]、管理后台[管理员]）、其他（关于/版本）。桌面右上角头像与“账号与安全”同步显示角色与登录限制。
2. **K线可缩放、更清晰、数据覆盖一年以上**：后端日K由160根扩到 **300个交易日**（约1年以上；抓取窗口改为当前日期往前480天，任何月份都够一年；例：2025-09-29→2026-12-25，452天）。图表默认展示近一年（约250根），提供 3月/6月/1年/全部 快捷范围、＋/－缩放、重置、全屏放大；支持双指 pinch、单指横向拖动平移、桌面滚轮缩放、十字光标/tooltip（触屏点按/长按）。高DPI重绘、更大字体、随窗口/全屏尺寸变化重绘；标题显示实际日期范围与交易日数。筹码/主力成本模型仍使用160日窗口（与展示区分）。
3. **个股抽屉排版**：关闭按钮不再 `position:fixed` 压住右上角股价，改为头部正常流独立列（≥44px点击区、安全区留白、顶部信息分层）；320/360/390/414/430px 与 1440px 桌面均不重叠、不横向溢出；加载中/失败状态同样有正确关闭按钮。
4. **Android 返回键逐级返回**：原生 `MainActivity` 拦截系统返回（`OnBackPressedDispatcher`），调用页面 `window.__handleAndroidBack()`——返回 `'handled'` 时仅关闭当前层，`'exit'` 时才 `moveTaskToBack(true)` 回桌面（保留App状态）。客户端优先级：关闭最上层弹窗 → 个股抽屉 → 搜索下拉 → 策略模拟子页/策略详情 → 交易账户子视图 → 其他子层；处于一级导航模块（决策终端/全市场选股/深研因子/AI策略中枢/交易账户/策略模拟/我的关闭后）或登录页才回桌面，**一级模块之间不互相回退**。管理后台：弹窗先关闭，否则返回客户端。
5. **管理后台↔客户端无缝切换**：浏览器端“进入管理后台”改为打开**同源** `/admin`（Capacitor 原生仍 `/admin.html`），管理端与客户端共用同源 localStorage 的服务器地址/口令/会话；从客户端进后台、后台“返回终端”均无需重复连接或登录；两个标签页同步登录/退出与服务器变更。
6. **超级管理员与登录上限**：首个初始化账号为超级管理员（`is_super=true`），不可被删除/停用/降级（后端403+管理端禁用）；普通管理员只能管理普通成员，不能改系统设置或操作管理员；系统设置新增“账号总数上限（默认20）”与“每账号同时登录设备上限（默认3）”；第 N+1 台设备登录返回409并提示在“我的→登录设备”或管理后台撤销；账号数达上限时注册/新建被拒。超级管理员可本地通过 `scripts/set_super_admin.py` 转移。
7. **管理员忘记密码**：本地执行 `python scripts/reset_admin_password.py --username admin` 重置（会撤销该管理员旧会话）。

> V3.6及更早说明保留如下，作为历史记录。

## V3.6 账号注册/登录、独立用户识别与管理后台（2026-12-27晚）

**APK：`dist/QuantDesk-Mobile-Android.apk`，版本3.6.0（versionCode37），约4MB，直接覆盖安装3.5.0及更早版本；EXE/前端3.6.0，SQLite schema v9。** 详细账号/权限/管理端/地址说明见 [ACCOUNTS_AND_ADMIN.md](ACCOUNTS_AND_ADMIN.md)。

1. **首次初始化管理员**：更新后首次打开会先进入登录/初始化页（不再直接进终端）。数据库没有用户时显示“初始化管理员账号”；创建的账号为管理员，旧版已有 AI 对话/策略参数会自动归属到该管理员。原数据不会丢；之后管理员可在管理端创建成员账号，或开启/关闭自助注册。
2. **注册/登录/退出**：登录页支持注册新成员（需管理员开启自助注册）、用户名+密码登录、切换服务器/访问口令；登录后右上角头像进入“账号与安全”：修改密码、查看/撤销自己的登录设备、进入管理后台（管理员）、退出登录。密码 PBKDF2-SHA256（24万次迭代+随机盐）；会话30天、数据库只存token哈希；登录限流。
3. **多手机/多用户不冲突**：不同账号各自独立 AI 对话、独立策略参数、独立会话；同一账号多设备共享对话/参数但各有独立会话，可在“我的登录设备”或管理端单独撤销。实盘账户、条件单、模型配置、全局刷新/回测/模拟写操作仅管理员；普通成员打开“交易账户”看到权限说明，策略实验室为只读。
4. **管理后台**：桌面访问 `/admin`（管理员在右上角头像或手机“设置与工具→管理后台”进入；APK内置 `/admin.html`，与主应用共享登录）。包含概览统计、用户管理（新增/编辑/重置密码/停用/删除/撤销会话）、登录会话/设备、注册开关、操作日志。普通成员无法访问。
5. **双层鉴权**：远程访问口令（`X-QuantDesk-Token`）+ 用户会话（`Authorization: Bearer`）。手机App连接服务器仍需填写公网/LAN地址+访问口令，然后登录自己的账号；换服务器/口令不需要重装App。
6. **远程地址提醒**：免费隧道（Cloudflare Quick Tunnel / LocalTunnel / Serveo）不保证永久固定地址；当前启动器优先保留 **Cloudflare Quick Tunnel**（无外网拦截页，跨网络更可靠），Cloudflare 不可用时才回退 LocalTunnel（固定子域名优先）/Serveo。**请以远程窗口当前显示或 `remote_url.txt` 为准**；重启、断网或关闭远程窗口后旧地址可能失效。若“同一局域网可用、不同局域网连不上”，请确认手机填的是远程窗口当前的 `*.trycloudflare.com` 地址（旧 LocalTunnel 地址可能被外网拦截/已失效）。需要永久固定地址请用 ngrok 静态域名 / Cloudflare Named Tunnel / Tailscale Funnel / 云主机（见 [ACCOUNTS_AND_ADMIN.md](ACCOUNTS_AND_ADMIN.md) 第8节）。
7. **管理员忘记密码**：本地执行 `python scripts/reset_admin_password.py --username admin` 重置（会撤销该管理员旧会话）。

> V3.5及更早说明保留如下，作为历史记录。

## V3.5 手机导航、安全区与AI策略中枢多对话（2026-12-27晚）

**APK：`dist/QuantDesk-Mobile-Android.apk`，版本3.5.0（versionCode36），约4MB，直接覆盖安装旧版（3.4.0及更早）；EXE/前端3.5.0，SQLite schema v8。** 重装后首次需重新填公网地址+口令。

1. **状态栏安全区**：修复Android 15+ edge-to-edge下状态栏与“决策终端”标题重叠。`viewport-fit=cover` + CSS `env(safe-area-inset-*)` 处理浏览器/PWA安全区；`mobile/capacitor.config.json` 增加 `"adjustMarginsForEdgeToEdge": "auto"`；Android主题设置深色 `windowBackground/statusBarColor/navigationBarColor` 与浅色状态栏图标关闭；底部导航/手势条、toast、设置弹窗均避让安全区。
2. **底部7项核心导航（AI策略中枢居中）**：决策终端 / 全市场选股 / 深研因子 / **AI策略中枢** / 交易账户 / 策略模拟 / 设置。修复旧版 `v4.css` 的 `.native-shell .sidebar{display:none}` 导致APK内整条导航消失、模块找不到的根因；第7项“设置”打开手机快捷设置（服务器连接/口令、策略参数、AI模型、刷新、关于）。320–800px标签均不换行。
3. **AI策略中枢合并为独立核心模块**：删除决策终端旧的重复AI面板（`#aiPanel`），仅保留AI入口卡（位于三张市场卡之后、机会榜之前）与独立AI中枢；桌面三栏（对话记录/当前对话/数据边界），≤1180px数据边界下移，手机对话卡片横滑、正文全文展开、数据边界单列；顶栏/导航/消息标签统一命名“AI策略中枢”。
4. **多对话 + 保留/删除**：`ai_conversations` 新增 `pinned`；新增 `GET/POST /api/ai/conversations`、`PATCH/DELETE /api/ai/conversations/{id}`。每个对话独立保存多轮追问，卡片显示标题/纯文本预览/消息数/时间；“☆ 保留/★ 已保留”置顶，“删除”需确认并永久删除该对话及全部消息；删除当前对话自动切到下一会话；新报告另存新对话不覆盖旧聊天；首条问题自动生成标题（≤32字）。旧 `GET /api/ai/conversation` 保持兼容。
5. **实测**：API CRUD、pin排序、删除当前/非当前、消息隔离；手机390px创建→切回旧对话→保留→取消保留→删当前→删非当前，最终恢复1个对话/5条；手机全部视图 docOverflow=0、无JS错误；320/360/390/412/430/800导航7项不换行；桌面1440三栏 248/822/268px；pytest **50 passed**。
6. **远程访问不变**：仍需电脑开机运行 `start-quantdesk-remote.cmd`；最新地址以远程窗口/`C:\Users\Public\QuantDesk\data\quant\remote_url.txt`为准，口令在 `access_token.txt`（真实地址/口令不写入仓库文档）。详见 [REMOTE_REVIEW.md](REMOTE_REVIEW.md)。

## V3.4 手机端专项修复（历史，2026-12-27晚）

**（历史版本）APK：`dist/QuantDesk-Mobile-Android.apk`，版本3.4.0（versionCode35），约4MB。** 当前交付版本见上方 V3.5（3.5.0 / versionCode36）；若旧版已安装请直接覆盖安装新版。数据/服务器地址存WebView本地，重装后首次需重新填公网地址+口令。

1. **多因子机会榜手机布局**：原947px宽表在手机上只露出前几列、表头与数据错位；现在≤800px改为全宽卡片（名称/代码/价格/涨跌幅/综合分+评级/六因子条形/主力净流入/成交额/换手/量比/PE/执行状态），完整无横裁、不再左右滑动找列。点击卡片可打开个股详情。
2. **手机每页10条+下一页**：`实战候选`28只→10/10/8三页，页脚显示“共28只·第x/3页·每页10条”，上一页/下一页按钮；桌面仍25条起+加载更多（不限制过少）。
3. **搜索与排序（手机+桌面）**：搜索名称/股票代码（如“盐田”“000088”）；排序可选综合分、动量/趋势/量价/资金流/波动适配/估值弹性、涨跌幅、主力净流入、成交额、换手率、量比、PE、最新价，支持降序/升序；全量排序后分页；缺失值排末尾；清空恢复。
4. **AI策略中枢完整显示**：手机取消内部360px限高滚动，全文随页面展开；AI对比表改为100%自适应换行，三列完整可见。桌面保留内部滚动。
5. **顶部指数条对齐**：手机上每屏恰好3个完整等宽卡（不再半截第三卡）；左右可滑看剩余指数。
6. **其他**：深研因子头部状态文字不再溢出；防止WebView字体放大导致错位；390px全部视图审计无横向溢出；实测见`README` V3.4与`screenshots/v3/50~56`。
7. **远程访问不变**：仍需电脑开机运行`start-quantdesk-remote.cmd`；最新地址以远程窗口/`C:\Users\Public\QuantDesk\data\quant\remote_url.txt`为准，口令在`access_token.txt`。当前过程见[REMOTE_REVIEW.md](REMOTE_REVIEW.md)。

> **V3.3补充（2026-12-27）**：按你选择路线A，新增 **`start-quantdesk-remote.cmd` 公网远程模式**（本机后端+Cloudflare Tunnel+访问口令）：手机任意4G/5G/其他Wi-Fi可填公网`https://xxx.trycloudflare.com`+口令连接，**不再局限同一Wi-Fi**；电脑仍需开机联网/窗口保持运行，彻底关电脑仍需后续Oracle/Railway常驻。另新增策略每日复盘/偏差预警/防守模式。APK/EXE已按V3.3重建（schema v7，APK 3.3.0/33）。详见 [REMOTE_REVIEW.md](REMOTE_REVIEW.md)。以下V3.1/V3.2说明保留作历史。

## 1. 交付物

| 文件 | 说明 |
|---|---|
| `dist/QuantDesk.exe` | **桌面端单文件EXE**（PyInstaller onefile，Windows x64）。双击启动本地服务并自动打开浏览器；含终端界面、依赖与首次运行种子数据（缓存/设置/示例会话/条件单）。 |
| `dist/QuantDesk-Mobile-Android.apk` | **Android手机App V3.7.0(38)**（Capacitor 7.6.11 WebView壳，debug签名可直接安装）。内含同一套前端（登录/注册/账号与安全/“我的”个人中心/管理后台入口/底部7项导航/安全区/AI策略中枢多对话/手机卡片分页/搜索/因子排序/近一年可缩放K线/系统返回键逐级返回），首次打开填写服务器地址+访问口令连接后登录自己的账号；支持公网Cloudflare/LocalTunnel/Serveo。 |
| `mobile/` | 手机App完整源码（Capacitor工程、www同步脚本、android原生工程、品牌图标）。 |
| `start-quantdesk.cmd` | 已修复的源码启动脚本（ASCII+CRLF，双击可用；服务已运行时直接打开浏览器）。 |
| `start-quantdesk-lan.cmd` | 源码模式局域网启动（手机接入用）。 |

## 2. 电脑桌面EXE怎么用

1. 双击 `dist/QuantDesk.exe`。第一次会解压到临时目录并复制种子数据到 **EXE所在目录的 `data\quant\`**（即 `dist\data\quant\`；若不可写，可用 `--data-dir` 指定或放到有写权限目录）。首次冷启动/读取种子缓存约几秒；若删除了data会重新冷启动约1分钟。
2. 自动打开 `http://127.0.0.1:8765`。控制台会显示本机地址、数据目录、手机接入说明；按 Ctrl+C 关闭服务。
3. 可移动性：`QuantDesk.exe` 可复制到其他Windows电脑（无需安装Python）；首次运行会释放种子数据。如果其他电脑没有本机DSH登录，AI模型需在“模型设置”改成OpenAI兼容API或登录DSH；DeepSeek账号令牌不会被打包。
4. `QuantDesk.exe --lan`：以 `0.0.0.0:8765` 启动，供同一Wi-Fi手机连接；控制台显示 `http://<电脑局域网IP>:8765`。Windows防火墙首次需允许Python/QuantDesk专用网络访问；V3.6 已启用用户登录，但局域网模式本身无传输加密，仍不要直接把端口映射到公网（外网请用带访问口令的远程模式）。
5. 若本机已有QuantDesk在运行（同端口健康检查通过），EXE会直接打开浏览器而不重复启动。
6. EXE日志写入 `data\quant\logs\quantdesk.log`（同时输出控制台）。

**验证记录**：见交付时实测（EXE启动→health→页面→条件单→退出）。若需重新构建：`powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1`（需 `pip install pyinstaller`；`build/seed_data` 可重新从 `data/quant` 生成）。构建脚本不把 `llm_config.json` 打进种子；真实券商账户数据也不应进入发布种子。

## 3. 手机APK怎么安装与连接

### 3.1 安装

- 把 `dist/QuantDesk-Mobile-Android.apk` 发到Android手机（微信/数据线/云盘），允许“安装未知来源应用”后安装；包名 `cn.quantdesk.mobile`，应用名「量策 QuantDesk」，版本 **3.3.1（versionCode34）**，minSdk23 / targetSdk35。debug签名仅供自用/内测分发，不适合上架应用商店；上架需release签名与隐私/合规材料。**已装旧版请覆盖安装3.3.1**（新增LocalTunnel `bypass-tunnel-reminder`兼容头，解决公网LocalTunnel下HTTP511；并改进`Failed to fetch`提示）。
- 手机App是**电脑端配套客户端**：行情、因子、AI、SQLite、条件单规则都由你电脑上的QuantDesk计算/保存；手机通过同一Wi-Fi访问电脑服务。它不是把Python后端塞进手机的独立离线App。

### 3.2 电脑端开启局域网

优先用EXE：
```powershell
dist\QuantDesk.exe --lan
```
或源码：双击 `start-quantdesk-lan.cmd` / `python -m quantdesk --lan --port 8765`。控制台会显示手机接入地址，例如 `http://192.168.1.100:8765`。首次Windows防火墙提示请仅勾选“专用网络”；若手机连不上，检查电脑IP、同Wi-Fi隔离（访客网络常隔离设备）、防火墙入站规则TCP8765。

### 3.3 手机首次连接

1. 打开「量策 QuantDesk」App。首次启动会弹出 **“服务器连接 / 手机接入”**（本地资源尚未连接后端）。
2. 输入电脑上显示的地址（如 `http://192.168.1.100:8765`），点“测试并连接 / 保存并重新连接”。App会请求 `/api/health` 验证后保存到本机WebView localStorage并重载。
3. 连接成功后即可用全部功能：决策终端、深研因子、AI流式追问、**券商条件单工作台**、真实人工账本/QMT进阶页。
4. 更换电脑/IP：点顶部服务器图标↺→输入新地址→保存重载；“恢复本机直连”仅用于电脑浏览器/PWA场景。APK内该按钮会清空地址并回到首次连接弹窗。
5. 安全：服务无登录鉴权，仅可信家庭/办公局域网使用；不要连公共Wi-Fi、不要把8765映射到公网。App以 `http://localhost` 本地壳加载打包UI，通过CORS只允许 `localhost/127.0.0.1/capacitor`来源访问后端；用户输入的服务器地址需要 `http://IP:8765` 格式。明文HTTP仅用于局域网自用；远程访问请自行用HTTPS反代+VPN/鉴权（需改App服务器地址为https并配置证书）。

## 4. 构建方法（可复现）

1. `mobile/` 已含Capacitor7.6.11依赖与Android工程；修改前端后同步：
   `cd mobile && npm run sync:www && npx cap sync android`（`sync:www` 将 `terminal/` 复制为 `mobile/www/index.html` 与 `mobile/www/assets/*`）。
2. Android构建需要 JDK21、Android SDK（platforms;android-35、build-tools;35.0.0与34.0.0、platform-tools）、Gradle8.11.1。Gradle仓库已配置阿里云镜像（google/public/gradle-plugin）；distributionUrl指向腾讯镜像。
3. **重要：Android Gradle Plugin拒绝含中文的工程路径**。源码位于中文桌面路径时，必须先映射ASCII盘符再构建：
   ```powershell
   subst Q: "C:\Users\<用户>\Desktop\<项目>"
   $env:JAVA_HOME='Q:\.toolchains\jdk21\jdk-21.0.13.1+2'
   $env:ANDROID_HOME='Q:\.toolchains\android-sdk'
   cd Q:\mobile\android
   Q:\.toolchains\gradle\gradle-8.11.1\bin\gradle.bat assembleDebug --no-daemon
   subst Q: /D
   ```
   产物在 `mobile/android/app/build/outputs/apk/debug/app-debug.apk`，复制到 `dist/QuantDesk-Mobile-Android.apk`。
4. 本项目已在 `.toolchains/` 下载JDK/SDK/Gradle（约1GB，已 gitignore）；日常运行APK不需要这些工具链，只需电脑端运行QuantDesk。

## 5. 已做验证与未做

- 已做（V3.7）：APK实际构建成功（3.7.0/versionCode38，签名与3.6一致可覆盖安装）、`aapt/apkanalyzer`核对包名/版本/权限/资源与内置 `v9.css`/`admin.*`/`app.js`；pytest **109 passed**；`verify.py` **24/24**；管理端 **221/221**、客户端 **443/443**、集成 E2E **76/76**（跨 origin 无缝切换、返回键层级、K线300/250/3月/6月/1年/全部、按钮/滚轮/拖动/双指捏合/全屏、320–430/1440 抽屉×不重叠、设置上限与第3台设备409、普通管理员越权403）；截图 `screenshots/v3/85–95`。APK 内已含原生返回拦截（`MainActivity` + `OnBackPressedDispatcher`，`enableOnBackInvokedCallback=false`）。
- 已做（V3.0–V3.6 保留）：`aapt/apkanalyzer`核对包名/版本/权限/资源；手机尺寸390×844布局、条件单工作台、AI线程修复、服务器首次连接弹窗、`?server=`/localStorage连接逻辑、CORS允许壳来源/拒绝外域、桌面EXE启动与健康检查。详见交付日志。
- 未做：没有Android真机/模拟器可安装实测（本环境`adb devices`为空）；WebView内Capacitor原生桥实际注入、**系统返回键/双指捏合**需真机验证（网页层已通过 `window.__handleAndroidBack()` 与模拟触摸/滚轮自动化测试，原生返回拦截已编译进APK）、不同厂商WebView版本/字体表现、release签名/应用商店上架、iOS构建需macOS+Xcode，需你在真机按上文验证。
- 手机端不直接运行QMT终端/不保存券商密码；条件单仍需你在券商官方App设置。手机App可查看并复制清单/导出CSV；CSV下载行为取决于WebView支持（桌面/手机浏览器更稳，APK内也可用复制文本）。
