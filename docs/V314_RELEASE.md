# QuantDesk V3.14.0 — 切页位置记忆 · 上下文筹码风控 · 清晰评级 · 简洁移动版

> 版本：**V3.14.0 / Android versionCode 51 / SQLite schema 14（无新迁移）**。
> 发布时间：2027-01-01（北京时间）。Android 继续使用同一 release 证书（`CN=QuantDesk`，SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`）。
> 上一版：[V313_RELEASE.md](V313_RELEASE.md)；原生 App 评估：[NATIVE_APP_ASSESSMENT.md](NATIVE_APP_ASSESSMENT.md)。

## 1. 本轮解决的五件事

1. **切页不再回到顶部**：主模块切换、选股/因子/全市场子标签切换、左右滑切页都记住并恢复离开前的位置；再次点击当前已激活的主导航仍按原生习惯平滑回顶。
2. **S/A/B/C 评级更清楚**：统一徽标尺寸、字重与对比度，S 金色、A 青绿、B 蓝色、C 灰蓝；表格、选股卡片、计划卡共用同一个组件，并说明“研究质量评级，不是上涨概率/不是买入评级”。
3. **风险模型不再一刀切**：获利盘高、主力浮盈厚要结合价格位置与筹码结构判断；低位刚突破 + 筹码锁定不按高位派发处理，连续大涨后高位 + 筹码发散 + 底部筹码少才提高警示。
4. **不再严格禁止追高和集中持仓**：删掉 RSI、MA20 偏离、主力成本溢价的硬拦截；改为短线急涨（0–2 分）+ 筹码结构（0–2 分）软扣分（合计上限 3 分）；单票上限 5%–100%、总仓上限 10%–100%、最多持仓 1–10 只都由用户设置；高开 >7% 只保留“默认谨慎/放弃，不是强制禁令”。
5. **页面更简洁但不丢数据**：移动端市场卡片收进“市场脉搏”折叠条、选股改用紧凑卡片、因子方法与短线历史默认折叠、个股抽屉突出筹码风险；全市场计数修复，旧 NEW / V3.8 装饰徽标移除。

## 2. 具体改动

### 2.1 切页位置记忆

- `terminal/app.js` 新增 `S.pageScroll`、`pageScrollKey()`、`savePageScroll()`、`restorePageScroll()`：
  - 主视图离开前保存 `window.scrollY`，进入后按 key 恢复；带 requestAnimationFrame 重试与懒加载后的二次校正。
  - `setSelectTab()` / `setTradeTab()` 为每个子标签独立保存与恢复位置，互不覆盖。
  - 左右滑手势复用 `switchView()`，因此滑走再滑回同样恢复原位置。
  - 点击当前已激活的主导航会平滑回到顶部（只影响主动点当前页，不影响跨页返回）。
- 实测（390px）：主页面滚到 700 → 切到 AI → 切回仍为 700；子标签 550 → 切换 → 返回仍为 550；左滑/右滑往返仍为 700。

### 2.2 研究质量评级

- 新增 `terminal/v14.css`，在 `index.html` 末尾加载；`sw.js` 缓存清单包含 `v14.css?v=3.14.0`。
- `.mini-grade` / `.plan-grade`：9.5px 800 字重、18×17、圆角、内阴影与高对比文字；S 金色、A 青绿、B 蓝、C 灰蓝，并设置纯色 fallback（渐变不支持时仍可读）。
- `app.js` 新增 `gradeBadgeHtml()`；表格、选股卡片、计划卡、短线条目统一使用。徽标 tooltip 写明：**研究质量评级（非上涨概率/非买入评级）**。
- 等级基于执行分 `action_score`：S ≥85、A ≥80、B ≥70、其余 C；分数与风险扣分口径未变。

### 2.3 上下文筹码风险模型（`RISK_MODEL_VERSION = v314-chip-context`）

- `quantdesk/deep.py` 扩充 `compute_chip_and_cost()`：
  - `bottom_chip_pct`：筹码分布 q05–q95 价格带下 1/3 的筹码权重（底部筹码占比，0–100%）。
  - `price_position_pct`：现价处于近 160 日高低区间的位置（可略超 0–100，用于识别极值）。
  - `bottom_chip_rule`、`price_position_rule` 说明口径。
- `quantdesk/service.py` 新增 `_chip_structure_metrics()` 与 `_chip_overhang_risk()`：
  - **旧缓存兼容**：V3.13 缓存没有新增字段时，从已保存的 `deep.chip.distribution` 反推底部筹码与价格位置并回填；不需要等下一次行情刷新。
  - 位置分 `pos` = MA20 偏离、20 日涨幅、5 日涨幅、160 日位置加权（35% / 25% / 20% / 20%）。
  - 发散 `disp`：90% 筹码宽度（`concentration90_width_pct`）；底部风险：底部筹码低于 35% 时递增。
  - 脆弱度 `fragility = 0.55*pos + 0.25*disp + 0.20*bottom_risk`。
  - 风险分 `score = 100 * clip(0.28*profit_p + 0.20*cost_p + 0.32*fragility*max(profit_p,0.5) + 0.20*fragility)`；`profit_p` 在获利盘 80%→100% 递增、`cost_p` 在主力成本溢价 10%→40% 递增。
  - `high ≥65`、`moderate ≥40`；高位 + 发散 + 底部少才会进入 high；低位（`pos<0.35` 或 `pos<0.50` 且刚突破）+ 获利盘 ≥85% + 筹码锁定（宽度 ≤32% 或底部筹码 ≥25%）进入 `low_locked_high_profit` 上下文，标签为“低位高获利·筹码锁定”，不按高位派发处理。
  - 输出 `score/level/label/flag/context/reasons/note/metrics`；`flag` 最多一条，用于合并到风险标签。
  - **权重是透明启发式，未单独做收益回测**；筹码分布由日换手 + 日内三角分布估算，不是真实账户持仓；风险分只做纪律提示，不是涨跌预测。
- 风险标签与扣分：
  - 动量风险合成一条：5 日 ≥15% / RSI ≥70 / 当日 ≥7%；更高阈值（5 日 ≥20%、RSI ≥80%、当日 ≥9.5%）进入 2 分档。
  - 动量最多 2 分，筹码 high=2 / moderate=1，风险扣分合计上限 3 分；`action_score = max(0, final_score - risk_penalty)`。
  - high 风险（筹码 high，或 RSI ≥80 / 5 日 ≥20% / 当日 ≥9.5%，或扣分 ≥3）给出 0.5 仓位乘数（半仓提示）；其余 watch/normal 为 1.0。
  - 删除 `_block_reasons()` 中 RSI >82、MA20 偏离 >22%、主力成本溢价 >26% 的硬拦截；保留技术确认不足（<60）、RSI<45、MA20 斜率弱、PE 为负/过高、主力当日或 5 日净流出、主动买盘不足、顶背离、订单流不足、重大风险公告等质量/资金/合规硬过滤。
  - 高开 >7% 文案改为“默认谨慎/放弃，不是强制禁令”；不阻止用户自行追高，要求自行重算仓位与止损；系统仍不自动下单。
  - 策略元数据新增 `chip_risk_formula`、`risk_model_version`；更新 `action_score_formula`、`overheat_penalty_formula`、`entry_discipline` 与 `SCORING_NOTE`；`overheat_policy` 仍为 `soft_penalty_only`。
- 旧缓存即时生效：`build_market_payload()` 当 `cache.version != __version__` 时，对 advanced 副本重算风险、`action_score`、`execution_ok`、`signal_grade` 并按新执行分重排；`action_plan` 同步重算。生产升级后即使缓存仍是 V3.13，接口也会返回 V3.14 模型结果；下一次行情刷新将写入新缓存。
- 个股详情：`/api/stock/{symbol}` 返回 `chip_risk`，compact 字段包含底部筹码与 160 日位置；抽屉新增风险横幅、底部筹码占比与 160 日价格位置指标盒，解释低位锁仓与高位派发的不同含义。
- 仓位参数开放：
  - `DEFAULT_SETTINGS` 新增 `max_exposure_pct = 70.0`；`clean_settings()` 校验总仓 10%–100%、单票 5%–100%、最多持仓 1–10 只。
  - `_size_plan()` 与 `build_market_payload()` 使用用户总仓上限（原硬编码 `MAX_RISK_MARKET_EXPOSURE_PCT=70`），并继续受市场温度乘数与单笔风险预算的自然约束；因此“可设 100%”不等于无条件满仓。
  - 设置弹窗新增“总仓上限（%，10–100可调）”，文案说明集中/满仓属于个人风险选择，系统只按设置计算，不代替用户一律禁止。
  - 自动交易（QMT/规则交易）仍保持原有独立的风控与默认关闭门控，不因本项开放而放宽。

### 2.4 页面信息架构精简

- 决策页：三张市场大卡包进 `<details id="marketDetails">`；移动端默认折叠并显示一条“市场脉搏”（温度 / 涨跌家数 / 计划），桌面仍展开；`renderMarketCards()` 同步写入摘要。
- 选股页：移动端改为 18 张一批的紧凑卡片（名称/代码/板块、价格涨跌、执行分与评级、主力净流入、成交额、换手、状态与风险标签），隐藏 12 列横滚表；桌面保持完整表格。
- 因子页：研究维度、权重与方法说明放入 `<details id="deepDetails">` / `#deepMethodDetails`，移动端默认折叠，桌面自动展开且隐藏 summary。
- 短线强势页：删除旧大风险横幅与长说明，改为一行风险摘要 + 折叠说明；KPI 按 3 列压缩；顺序调整为 hero → KPI → 子标签 → 主内容 → C2 高标 → 首板历史折叠。涨停·首板页顶部 warning 收紧，动量池说明折叠。
- 全市场 tab：`universe` 未加载时用 `meta.stock_count + fund_count` 计算，不再显示 0；场内基金改名“基金精选”。
- 清理：移除旧 `NEW` pill、`V3.8` 版本 chip、装饰性 eyebrow；非终端页面在 ≤800px 隐藏 ticker strip；移动端隐藏大标题/副标题。
- 个股抽屉：新增 `.chip-risk-banner`（高/中/低颜色）与底部筹码、160 日位置、筹码结构风险指标；风险条写“短线急涨 + 筹码结构（软扣分）”。

### 2.5 交易日历与稳定性

- `market.py` 的 `market_status()`、`is_trading_time()` 与 `service._market_stale()` 统一使用 `is_trading_day()`；2027-01-01 元旦显示“休市”。
- 修复后台仍按“工作日+时段”轮询的缺口：`_bg_worker`、`_automation_worker`、行情 TTL 与自动刷新调度均不再在节假日运行；盘后短线性情日期、市场情绪日期改用最近交易日（假日用 `last_date`），`_auto_sim_target_date()` 也按交易日历回溯到 2026-12-31，而不是把 2027-01-01 当成新交易日。
- 2027-01-01 开发服/打包 EXE 实测 `health` 的 `market_status.label = 休市`；页面顶部状态同步为“休市”。生产部署后检查日志，节假日不再出现 15–20 秒一次的自动刷新循环。

### 2.6 原生 App 评估

- 当前 APK 是 **Capacitor 7.6.11 Hybrid**（WebView 加载打包的 `www`），不是纯原生 UI，也不是网页快捷方式；真正原生代码只有返回键桥接 `MainActivity.java` 与更新器 `AppUpdaterPlugin.java`。
- 详细利弊、工作量与建议见 [NATIVE_APP_ASSESSMENT.md](NATIVE_APP_ASSESSMENT.md)。结论：**现在不建议全量重写**；先保持 Hybrid 并优化已验证的痛点，策略稳定后再考虑“原生核心 + WebView 研究/管理页”的渐进路线（约 4–8 周起步）。

## 3. 验证

| 项目 | 结果 |
|---|---|
| pytest 全套 | **206 collected / 206 passed**，exit 0；日志 `D:\Temp\v314-full-pytest-final2.log` |
| 新增/相关测试 | `tests/test_v314_risk_ui.py`（5 项：节假日、deep 新字段、旧分布回推、旧 V3.13 缓存即时重算/重排、集中度用户可配）；`test_v38_backend.py` 新增上下文筹码风险与软扣分测试；更新过期硬拦截与版本断言 |
| 语法/静态检查 | `node --check terminal/app.js`、相关 `py_compile`、`git diff --check` 均通过 |
| 移动端 390px UI 冒烟 | **19/19 PASS**：标题/休市、市场脉搏折叠、无溢出、无 JS 错误、选股卡片、ticker 隐藏、主页面位置恢复、左右滑往返位置恢复、子标签位置恢复、因子 details 折叠、短线数据前置与历史折叠、首板面板、评级可读、S 金色样式、低位高获利正向标签、筹码风险抽屉、抽屉无溢出 |
| 桌面 1440px UI 冒烟 | **7/7 PASS**：市场卡片展开/mobile brief 隐藏、无溢出、设置弹窗暴露单票/总仓双上限、总仓 70→80→70 端到端保存并重开核验、选股完整表格、因子 details 默认展开、无 JS 错误 |
| 窄屏 320/360px | **7/7 PASS**：终端与选股无横向溢出、设置弹窗总仓字段可见/可操作、无 JS 错误 |
| 打包 APK 内嵌资源 | `index.html` 含 V3.14.0；`app.js` 含 `APP_VERSION = "3.14.0"`；`v14.css` 含 `.mini-grade.g-S`；`sw.js` 为 V3.14；APK 内 `v14.css` 与仓库一致（14,482 字节） |
| 打包 EXE 隔离启动（8792） | 最终 EXE 用旧 V3.13 缓存启动：**3.14.0 / schema 14 / 休市**；60/60 advanced 重算为 `v314-chip-context`、`chip_risk` 齐全、总仓默认 70；等待 38 秒后 **0 次** `Market snapshot updated`，前瞻目标为 2026-12-31，高标状态保持 2026-12-31/k=16 |

## 4. 产物

| 项目 | 值 |
|---|---|
| 版本 | **3.14.0 / Android versionCode 51 / schema 14（无迁移）** |
| 签名 | 同 release keystore，`CN=QuantDesk`，证书 SHA-256 `acb56644…fa3b1b`；`apksigner` 校验通过 |
| APK | `dist/QuantDesk-Mobile-Android.apk`；**3,441,946 字节（3.28 MB）**；SHA-256 `f852979e839b8ba41ecd0ab0f59d47cf6a8c343b14fa35a4933523a9dded3724` |
| EXE | `dist/QuantDesk.exe`；**87,261,397 字节（83.22 MB）**；SHA-256 `baa726e538d020d79b5de0a74a764b7c4c2bba9c507f9320ba7bc178a6608e56` |
| 更新清单 | 生产 `updates/latest.json`：**3.14.0 / versionCode 51 / 3,441,946 字节 / 同 APK SHA-256**；`QuantDesk-3.14.0.apk` 已发布；公网检查 vc=44 → `migration_required=true`/`update_available=false`，vc=50 → `update_available=true`（latest 3.14.0/51），vc=51 → 当前版本 |
| 前端缓存 | `app.js?v=3.14.0` / `v14.css?v=3.14.0` / SW `quantdesk-shell-v3.14.0` / `admin.js?v=3.14.0` |
| 升级前 DB 备份 | `build/release_v314/quantdesk_pre_v314_backup.db`；**124,420,096 字节**；SHA-256 `d2a87b05bf23f5744de6f5a691bb4a6e5cde01882c8f00028ef839318d574674`；`integrity_check=ok` |
| 备份附带状态 | `build/release_v314/pre_v314_high_board_state.json`、`pre_v314_market_cache.json`、`pre_v314_settings.json` |
| 使用说明 | `dist/使用说明.txt` 已更新 V3.14.0 更新项与升级路径 |

**升级**：已安装的 release 版 3.9.5/3.9.6/3.10.0/3.11.0/3.12.0/3.13.0（45/46/47/48/49/50）可直接应用内更新到 3.14.0；旧 debug 签名（≤44）仍只能卸载后手动安装一次；schema 14 无迁移。

## 5. 生产部署与公网核验

- 发布前备份：`build/release_v314/quantdesk_pre_v314_backup.db`（124,420,096 字节，SHA-256 `d2a87b05…4674`，`integrity_check=ok`），并保存 `pre_v314_high_board_state.json`、`pre_v314_market_cache.json`、`pre_v314_settings.json`。
- 隧道全程保留：cloudflared **PID 31924** 未重启，`https://quantai.dpdns.org` 不变；看门狗只守护后端。
- **首次部署发现并修复一个节假日轮询缺口**（14:04–14:08）：页面状态已正确显示“休市”，但后台 `is_trading_time()` 仍只按星期/时段判断，导致 `_bg_worker` 等每 15–20 秒触发刷新，并短暂把 2027-01-01 写入高标历史（k 从 16 变为 45）。已将 `is_trading_time()`、短线性情/情绪日期、前瞻目标日一并改为交易日历判断；**重建 EXE 并于 14:10 重新部署**。污染期间的状态另存 `build/release_v314/post_deploy_buggy_refresh/` 供审计；用发布前备份恢复 `high_board_state.json` 与 `market_cache.json`，`plans=0`、`paper_trades=0`、无交易数据丢失。
- 修复后稳定核验（14:11 起）：生产日志 **0 次** `Market snapshot updated`；自动前瞻日志 `Auto forward record target=2026-12-31 ... errors=[]`；高标状态 `signal_date=2026-12-31`、`history_last=2026-12-31`、热度 k=16/60、n_lu=22、plans=0、paper_trades=0。
- 最终 EXE 隔离启动（8792，使用旧 V3.13 缓存与测试账号）：**3.14.0/schema 14/休市**；60/60 advanced 均为 `v314-chip-context` 且带 `chip_risk`；`low_locked_high_profit` 上下文正常出现；等待 38 秒无自动刷新、前瞻目标 2026-12-31。证明“旧缓存即时重算”与假日修复在打包产物内均生效。
- 公网 `/api/health`：**3.14.0 / schema 14 / market_loaded=true / 休市**；行情 `fetched_at=2027-01-01T14:00:37+08:00`、`next_session=2027-01-04`；QMT `terminal_detected=false`、`real_broker_connected=false`；DB `audit_chain.ok=true`。
- 公网根页：标题 **V3.14.0**、`app.js?v=3.14.0`、`v14.css?v=3.14.0`；`sw.js` 为 `quantdesk-shell-v3.14.0`。
- 公网 APK：`/api/app/download?v=3.14.0` 下载 **3,441,946 字节**，SHA-256 `f852979e…d3724`，与本地构建一致；`latest.json` 版本 3.14.0 / 51。
- 升级路径：vc=44 → `migration_required=true`/`update_available=false`；vc=50 → `update_available=true` 指向 3.14.0/51；vc=51 → 当前版本无更新。
- 开放接口：公网 `GET /api/bridge/v1/research/high-board` 返回 **403 `bridge_disabled`**；启动日志 `external_api=False trading_env=False global_kill_switch=True process_trading=False`；`api_keys/bridge_settings/bridge_accounts/bridge_idempotency/api_audit` 均为 0。
- 升级后 DB 计数（只读）：`users=5`、`user_sessions=10`、`accounts=1`、`strategy_reports=14`、`factor_snapshots=11,039`、`signals=2,270`、`fund_flow_daily=52,129`、`orders=0`、`fills=0`；schema 14 无迁移。
- 生产当前缓存仍为 **V3.13.0**（2027-01-01 14:00:37 快照）：首次认证请求会由 `build_market_payload` 按 V3.14 模型即时重算并返回 `chip_risk`；假日不自动刷新，下一次行情刷新才会写入 V3.14 缓存。

## 6. 边界与风险

- 本版**没有新增 alpha 或收益承诺**。上下文筹码风险是透明的启发式纪律评分，权重未单独回测；筹码分布是估算值，不是真实账户持仓成本；风险分、评级与标签都不是涨跌预测。
- “不严格禁止追高/集中”不等于鼓励满仓：系统仍按单笔风险预算、ATR 止损、单票/总仓上限与市场温度取较小值计算股数；满仓、追高会放大回撤，需自行承担风险。所有策略仍只做观察/paper，**不自动下单**。
- 假日修复只影响状态显示与自动刷新判断；A 股 T+1、涨跌停、停牌与整手限制的实际约束不变。
- QMT 真机/开放接口按用户要求继续暂缓；外部 API 与交易默认关闭，风险声明与五层门控不变；本轮未做真机下单。
- 前端评级与风险标签在浏览器/WebView 内渲染；不同系统字体可能有细微差异，但文字、颜色与 tooltip 共同承载语义。

## 7. 截图

- [移动端决策页（390px）](../screenshots/v3/140-mobile-v314-terminal.png)
- [移动端选股卡片（390px）](../screenshots/v3/141-mobile-v314-select.png)
- [移动端短线强势（390px）](../screenshots/v3/142-mobile-v314-short.png)
- [移动端筹码风险横幅（390px）](../screenshots/v3/143-mobile-v314-chip-risk.png)
- [移动端策略参数（320px）](../screenshots/v3/144-mobile-v314-settings-320.png)
- [桌面端终端（1440px）](../screenshots/v3/145-desktop-v314-terminal.png)
