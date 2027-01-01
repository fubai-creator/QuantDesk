# Changelog

## V3.14.0 — 2027-01-01 · 切页位置记忆 · 上下文筹码风控 · 清晰评级 · 简洁移动版

- **切页位置记忆**：`terminal/app.js` 新增 `S.pageScroll` 与保存/恢复逻辑；主模块切换、选股/因子/全市场子标签、左右横滑切页都保留离开前滚动位置；只有再次点击当前导航才回顶。390px 实测主页面 700→切页→700、子标签 550→切回→550、左右滑往返 700。
- **评级更清楚**：新增 `terminal/v14.css` 与 `gradeBadgeHtml()`；S 金 / A 青绿 / B 蓝 / C 灰蓝，统一 9.5px 加粗高对比徽标，表格/选股卡片/计划卡共用；tooltip 标明“研究质量评级（非上涨概率/非买入评级）”。`v14.css` 已加入 index 与 Service Worker 缓存。
- **上下文筹码风险模型**：`deep.py` 新增 `bottom_chip_pct`（q05–q95 下 1/3 筹码权重）与 `price_position_pct`（近 160 日位置）；`service._chip_overhang_risk()` 用获利盘、主力成本溢价、价格位置、90% 筹码宽度与底部筹码构建 0–100 风险分（high≥65、moderate≥40）；低位刚突破+筹码锁定标记 “低位高获利·筹码锁定”、不按高位派发，连续大涨后的高位+筹码发散+底部筹码少才升高警示。旧 V3.13 缓存可从 `deep.chip.distribution` 回推并在 payload 中即时重算/重排，无需等刷新。
- **软扣分与去掉硬拦截**：短线急涨 0–2 分 + 筹码结构 0–2 分、合计上限 3 分；删除 RSI>82、MA20 偏离>22%、主力成本溢价>26% 的硬拦截，保留 PE/亏损/主力净流出/订单流不足/重大风险公告等硬过滤；高开>7% 改为“默认谨慎/放弃，不是强制禁令”；high 风险半仓提示，仍不自动下单。
- **仓位上限由用户设置**：`DEFAULT_SETTINGS` 新增 `max_exposure_pct=70`；单票 5%–100%、总仓 10%–100%、最多持仓 1–10 可由设置弹窗配置并保存；`_size_plan`/payload 使用用户总仓上限，仍受单笔风险预算、ATR 止损与市场温度取小值约束。策略元数据新增 `chip_risk_formula`、`risk_model_version=v314-chip-context`。
- **页面精简**：移动端决策页“市场脉搏”折叠三张市场卡；选股改 18 张/批紧凑卡片、隐藏 12 列横滚表；因子权重/方法默认折叠；短线强势风险说明与首板历史折叠、KPI 3 列；个股抽屉新增 `.chip-risk-banner` 与底部筹码/160 日位置指标盒；全市场 tab 计数用 `meta.stock_count+fund_count` 兜底；移除旧 NEW、V3.8 chip 与装饰 eyebrow。
- **节假日与后台轮询修复**：`market.is_trading_time()`、`market_status()`、`service._market_stale()` 统一使用 `is_trading_day()`；`short_today`、情绪日期改用最近交易日，`_auto_sim_target_date()` 按日历回溯；后台行情/自动化 worker 在休市日不再每 15–20 秒刷新，避免把 2027-01-01 当成新交易日写入高标历史。
- **原生评估**：新增 `docs/NATIVE_APP_ASSESSMENT.md`；现 APK 为 Capacitor 7.6.11 Hybrid（WebView + 原生返回键/更新器），非纯原生。建议现在不全量重写，先 Hybrid 优化，中期再评估“原生核心 + WebView 研究/管理页”（4–8 周起步）。
- **验证/版本**：pytest **206 collected / 206 passed**；`node --check`/`py_compile`/`git diff --check` 通过；390px UI 19/19、桌面 7/7（含总仓 70→80→70 保存/重开）、320/360px 7/7；打包 EXE 隔离启动用旧 V3.13 缓存验证 60/60 重算为 `v314-chip-context` 且公网/本地健康。版本 3.14.0 / Android versionCode 51 / schema 14（无迁移）；APK 3,441,946 字节（SHA-256 `f852979e…d3724`）、EXE 87,261,397 字节（SHA-256 `baa726e538d020d79b5de0a74a764b7c4c2bba9c507f9320ba7bc178a6608e56`）；升级前 DB 备份 124,420,096 字节（SHA-256 `d2a87b05…4674`，integrity ok）。详见 `docs/V314_RELEASE.md`。

## V3.13.0 — 2026-12-31 晚 · 抓板Top20快照观察 · 短线组合研究结论 · 只读研究端点

- **抓板Top20快照观察**：新增 `limitup_watch.py` + `limitup_watch_model.py`（纯 Python `snapshot_logit_S0`，12 个 T 日收盘字段），刷新时写入 `limitup_watch`、旧缓存 payload 回退；输出 Top20（模型分/涨幅/换手/5日/标签）、候选数与 `auto_order=false`。短线强势页新增“抓板 Top20 观察（模型）”面板，显示研究/代理命中率、未校准警示与可执行负结果，点击行可看详情，不进入计划/不自动下单。当前生产 2026-12-31 快照 1,265 只候选、Top20；OOS Top20 命中 9.664%（base 1.567%），生产代理 9.391%（base 1.624%）；快照可执行组合 OOS 为负（logit S0 -21.43%/-45.19%），只做观察。
- **短线组合研究**：全特征抓板 ML Top5 OOS +124.94%/MDD -34.76%，但验证期 +1.16%、walk-forward +25.02%、1 万训练 -48.74%，只做 10 万高风险 paper；C2 仍是风险调整后最佳主 paper 候选；C2+R1j 不替换 C2；3C2+2ML（OOS +173.32%/MDD -22.19%/Sharpe 2.81）仅作 10 万进攻型 paper 候选，1 万只保留 C2。详见 `docs/V313_SHORT_TERM_RESEARCH.md`。
- **开放接口**：新增只读 `GET /api/bridge/v1/research/high-board`（read scope，`auto_order=false`）；外部 API/交易仍默认关闭，公网无 Key 返回 403；QMT 真机验收按用户要求暂缓。
- **验证/版本**：新增 `tests/test_v313_limitup_watch.py` 与服务/OpenAPI 断言；pytest **201 passed**；390px UI 冒烟 7/7；打包 EXE 与公网核验通过。版本 3.13.0 / Android versionCode 50 / schema 14（无迁移）；APK 3,434,955 字节（SHA-256 `ef810c77…28c756`）、EXE 87,246,458 字节（SHA-256 `277c9b76…4a9524`）；详见 `docs/V313_RELEASE.md`。

## V3.12.0 — 2026-12-31 晚 · C2 前瞻 paper 账本 · 信号回放校验 · 口径修正

- **C2 前瞻 paper 账本**：`high_board.py` 持久化每期 C2 计划，后续收盘用真实 K 线核对 T+1 开盘可买性（开盘涨停/停牌 blocked）、T+2 收盘/跌停次开退出，逐笔计算毛/10万净（0.302%）/1万净（0.752%，整手可买才计），`paper` 字段提供 total/closed/pending/entered/blocked、净均值/胜率/最差/最近15笔；短线强势页 C2 卡片显示“前瞻 paper（逐笔事件，非复利组合）”。不自动下单；当前生产 0 计划、closed_n=0。
- **离线回放校验**：`build/research_v311/verify_high_board.py` 对 2025-01-01..2026-12-31 共 485 个交易日回放生产模块，k_step 与研究报告 0 不一致；75 个信号日共 161 个 W1/W2 信号与 C2 定义完全一致（0漏/0多）。验证的是信号逻辑复刻，不是未来收益。
- **口径修正**：C2 计划文案去掉误套的“高开>7%硬不追”；C2 研究定义不设 gap 过滤，仅排除开盘涨停/一字/停牌。其他策略/页面的一般追高护栏不变。
- **验证**：`tests/test_v311_high_board.py` 新增 paper 入场/退出/成本与开盘涨停 blocked 测试；pytest **197 passed**（V3.12）；版本 3.12.0 / Android versionCode 49 / schema 14（无迁移）。详见 `docs/V312_RELEASE.md`。

## V3.11.0 — 2026-12-31 晚 · 高标极热 C2 paper 候选 · 真实 QMT 中间人链路与验收

- **C2 成为 paper 主候选**：`W1_k54`（非ST、连板≥3、热度 `k_step≥54/60`）+ `W2`（卡位新龙头）并集，W1优先去重，T+1开盘买→最早T+2收盘卖，5仓×20%、成交额排序。10万训练 +14.71%、OOS +82.71%（回撤 -11.11%、Sharpe 3.17、去最好5日 +43.54%）；1万训练 +8.00%、OOS +49.37%（回撤 -4.62%）；OOS H1/H2 10万 +44.14%/+25.96%，OOS 12个月全部为正。
- **严格边界**：k54 阈值族 BH q=0.529、C2 并集族 q=0.146，未通过严格多重检验；2024 训练 -4.88%/-3.13%，W2 单独训练为负且贡献约 56% OOS 毛利；1万 OOS 仅成交 57/120 个事件；C2 只做 paper/影子盘，先 ≥50 笔/≥30 信号日再考虑小额人工实盘，不自动上线。
- **高标数据管道/UI**：新增 `quantdesk/high_board.py`、`high_board_seed.py`（由研究 800 名单、640日 n_lu、2026-12-31 快照生成）；收盘刷新时更新冻结800样本的 n_lu、k_step、W1/W2 计划并持久化；盘中不覆盖、数据源失败保留上次状态；短线强势页新增 C2 paper 卡片（热度 k/60、计划、证据/缺口，auto_order=false）。新增 `tests/test_v311_high_board.py`。
- **真实 QMT 适配与验收**：`broker_qmt.py` 阶段跟踪/真实 import 检查/只读探针/order_stock 返回码仅 >0 接受；`broker_service.py` 每账户 RLock、connect/subscribe失败 failed、order_stock 传输异常 unknown 不自动重试、跨日成交 upsert 保留历史、finite 价格校验；`open_bridge.py` 新增 `POST /api/bridge/accounts/{id}/probe`、`POST /api/admin/bridge/accounts/{id}/probe`、`qmt_runtime` 摘要；错误分类统一 qmt_unavailable/qmt_order_status_unknown。
- **QMT 真实验收脚本**：新增 `scripts/qmt_real_acceptance.py`（probe 只读 / read 临时库同步 / order 强制确认短语+金额上限，先 probe 失败即停，不打开生产库、不自动重试、账号脱敏）与 `docs/QMT_REAL_ACCEPTANCE.md`。本机实测真实 xtquant connect 返回 -1、orders_sent=0、失败闭锁；**真机下单/撤单/部成/废单/费用未验收**，需用户自行开户/验资/报备后在 QMT 终端机器完成 probe→read→小仓 order。开放接口与外部交易默认关闭不变。
- **版本**：3.11.0 / Android versionCode 48 / schema 14（无新迁移）；pytest **195 passed**；详见 `docs/V311_PROFIT_RESEARCH.md`、`docs/QMT_REAL_ACCEPTANCE.md`、`docs/V311_RELEASE.md`。

## V3.10.0 — 2026-12-31 晚 · 多源因子与资金流时效研究 · 大师/游资蒸馏 · 高分池可执行前瞻 · QMT 开放接口（默认关闭）

- **研究先说实话**：没有找到扣费后、跨样本/样本外/多 regime 的稳健可交易 alpha；没有降低标准，也没有把 4 天 live、幸存者偏差样本或少样本回测包装成“盈利能力”。完整证据、无效结论与数据缺口见 `docs/V310_RESEARCH.md`。
- **高分池前瞻（4 个完整入场日/240 事件）**：T+1 开→收 +1.20%、胜率 60.8%、最差 −11.20%；相对同日 800 等权仅 +0.30pp（日级 t=0.44）。T+1 开→收不可当日卖；最早可实现 T+1 开→T+2 收（n=180）毛 +1.90%、10 万净 +1.60%、1 万净 +1.30%；仅 4 天且被 12-31 普涨日主导。12-31 当前池 34/60 不可执行，原始 Top5 有 3 只不可执行；高分池本质是高动量/高换手/偏高 beta 趋势篮子（名单日换手 72%–77%，T+1 平均低开 −0.53%、仅 27.1% 高开）。
- **前瞻统计完整性（P0）**：修复 12-31 旧缓存仅 1/60 覆盖却把奇安信-U 单只 +18.68% 当整日的问题。`HIGH_SCORE_VERSION="1.2"`；覆盖 <80% 标 `partial` 并剔除、600 秒后强制重试；worker 检查版本/as_of/partial/pending_data/pending 信号；K 线 8 线程并发；修复后 12-31 为 60/60。新增 `trading_calendar.py`，12-31 盘后快照正确映射 2027-01-04（元旦休市），不再落 2027-01-01。
- **高分池面板升级**：新增毛/净 T+2（10 万 0.30%、1 万 0.60%）、可执行子集与 action_score Top5、原始综合分 Top5 对照、execution_ok 占比/覆盖率、Rank IC（原始/可执行）；partial 日单列；脚注明示 T+1 不可当日卖、样本不足与 12-31 普涨。
- **多源因子/策略检验**：800 只宽样、1028 个证券日线约 80 万行；35 价量×6 标签 + 31 资金流×3 滞后×3 标签 + 7 分析师×2 = 503 个检验。资金流 lag0/1/2、研报、价量新因子均无稳健可交易 alpha；宽样 2024-08 至 2026-12 买入持有均值 +101.31%（沪深300 +16.57%），幸存者偏差严重。唯一跨训练/OOS/年度稳定的是执行护栏：开盘涨停/一字不追（−2.275%/−2.195%）、高开 >7% 不追（−1.599%/−2.150%），5%–7% 方向不稳只作保守观察；T+2 收盘退出优于 T+2 开盘，固定止损/止盈/移动止损/延长持有/regime 收益增强均无稳健证据。
- **大师门派 17 个月实证**：5 派 43 因子、780 只有效股票、月度调仓/T+1 开盘/扣费；12-1 动量 RankIC −0.0301（t=−0.40），趋势模板 10 万净 +50.23% vs 等权 +50.31%、回撤 −45.76%，60 日低波 +28.83% vs +49.69% 但回撤 −8.77%，分析师 EY RankIC +0.0478（t=0.86，覆盖仅 59–121 只）；无稳健正 alpha，全部 `auto_live_allowed=false`，只保留 paper 候选。
- **游资视频拆解与量化检验**：`BV1VDUhzJEEw`（上山打老股，2026-12-18，34m30s），ASR 541 段/120 帧 OCR/79 证据帧。所谓“亿级”是含融资总资产（12-16 总资产 1.03195 亿、净资产 8539.47 万）；保留打码、口述与画面不符、负成本会计显示、浮盈 vs 已实现、费用/融资利息未展示、单一赢家/节选报单/无第三方审计等红旗；提炼 12 个可检验假设。量化：105 规则 × 15 收益标签 × 7 区间 = 3,135 个检验，正向候选 **0**；`tb_all` OOS 10 万 +81.08% 但训练 −21.65%；`tb_hot` 训练 +3.93%/OOS +32.74% 但 OOS 前 5 日贡献 76.1%、日度 t<2、BH 不显著；唯一 OOS BH 显著（q=0.039）的是负向 G2（首板且流通市值≥300 亿：训练 −0.666%、OOS −0.903%）。只保留 G1 高开>7%、G2 大市值首板不接力、G3 样本最高连板≥4 等排除/风险护栏（G2/G3 需真实全市场历史复核）及 OOS-only 观察名单；不是可复制规则，全部不自动实盘。
- **资金流时效**：新浪多档 r0–r3 盘后数小时才出、通常滞后 T-1；腾讯实时主力/东财/新浪三口径差异大（示例 600570 12-31 分别 15,140.1 万/15,421.5 万/22,386.7 万）；`fund_flow_daily` 截至 12-30 仅 223 只、无 12-31。`deep.get_flow_history` 修复 close/change_pct/净占比解析；新增 `flow_date/flow_info_date/flow_lag_sessions/flow_is_stale`，深研明示滞后交易日与“不可当当日超大单”，以腾讯当日主力/实时盘口为主；不把免费历史流包装成实时 L2。
- **研究门派模块/API**：新增 `quantdesk/research_playbooks.py`（由 `build/research_v310/build_playbooks.py` 生成）、`GET /api/research/playbooks`，`/api/strategies` 带上 `research_playbooks`；策略库展示 5 派、paper 候选、本地实证、forward findings、游资规则/假设/证据，全部非投资建议/不可自动实盘。
- **QMT 开放接口与风险护栏（默认关闭）**：新增 `quantdesk/open_bridge.py`、schema 13→14（`api_keys`、`bridge_settings`、`bridge_accounts`、`bridge_idempotency`、`api_audit`）、`docs/OPEN_API_QMT.md`、`docs/RISK_DISCLAIMER.md`（`2026-12-31-v1`）。外部 `/api/bridge/v1/*` 只认 API Key（read/trade scope、可选 IP 白名单/CIDR、限流、脱敏、审计）；管理接口需会话、`/api/admin/bridge/*` 需 admin。`QUANTDESK_OPEN_BRIDGE=0`、`QUANTDESK_BRIDGE_TRADING=0` 默认关闭；交易需五层门控（环境变量总开关+交易环境门+管理员全局开关+用户风险确认/个人开关+管理员绑定 `qmt_real`+有效 trade scope），默认限额单笔 ¥10,000、每日 10 笔/¥50,000、单票 25%；幂等键、dry-run。交易页新增“开放接口”tab，覆盖风险确认、个人开关、Key 管理、绑定账户、用量/限额、审计、QMT 本机环境只读摘要与 curl 示例。**无真实 QMT 联调**，全部 FakeQmtClient/临时库；软件仅作执行中介、不保证成交/收益、不承担交易/合规责任。
- **版本与升级**：3.10.0 / Android versionCode 47 / SQLite schema 14（启动自动迁移，旧数据/WAL 保留）；3.9.5/3.9.6（45/46）方可直接应用内更新，旧 debug（≤44）仍需卸载重装一次。APK/EXE 字节、SHA-256、测试与公网核验见 `docs/V310_RELEASE.md`。
- **研究限制**：仅 4 个完整入场日；无 Level-2/逐笔/竞价/盘口；无 PIT 财务、历史估值/行业、ST/退市/IPO/停复牌日历；资金流仅 117 个完整日且 430 只；无真实 QMT 终端/账户联调；不保证盈利，不构成投资建议。

## V3.9.6 — 2026-12-29 晚 · 策略复盘与前瞻核对 · 多用户前瞻隔离 · 前瞻闭环 · 流畅切页与选股加速

- **诚实复盘结论**：没有找到可对外宣称的稳健短线/抓板样本外 alpha；高分是研究质量/资金关注度排名，不是次日涨幅预测。唯一跨样本一致的是执行端护栏：次日高开 >5%–7%（尤其 >7%）追进负期望，开盘涨停不追。详见 `docs/V396_STRATEGY_AND_PERF.md` 与 `build/research_v396/audit_report.md`。
- **系统候选 · 前瞻核对面板**：决策页新增面板，展示当前账号试错候选（T+1 开→收 / 2日 / 最差 / 计划区间内子样本）、高分池每日前60统一核对（全体、综合分 Top5、最终排名 Top5、rank IC）、旧版多用户混合记录（单列、不计入当前账号主统计）。界面明示“样本不足、不是收益证据、高分≠必涨”。
- **修复多用户推荐串写（P0）**：V3.9.5 之前 `_maybe_persist_research` 把当前用户 settings 下的 `selected/action_plan` 写成全局 `factor_snapshots/signals`（无 user_id），10万与1万本金账户名单会互相覆盖；`/api/signals/review` 也会混算。现改为：`factor_snapshots` 仅写与 settings 无关的分数/排名，`selected` 写 0；`signals` 在 `plan_json._meta` 保存 `user_id/settings/settings_hash`，id 由 `snapshot|user|settings_hash|symbol` 决定，重复请求幂等且账户间不覆盖；V3.9.6 起 `/api/signals/review` 只统计当前登录账号自己的记录，旧混合行进入 `legacy` 区块单独展示。
- **时点与成本口径**：前瞻入场日改用 `market_fetched_at`（信息时点）而非落库 `created_at`（解决盘前 09:25 信息 09:35 落库被误判次日的问题）；成本说明分档：10万账户往返约 0.25%–0.30%、1万账户单仓2–3千元约0.5%–0.7%（毛口径未扣费）；主统计为 T+1 开盘可买/高开≤5%/非涨停开盘，另列“开盘落在计划区间内”子样本。
- **执行护栏与诚实披露**：计划卡新增“执行护栏（比评分更重要）”（高于区间上沿/高开>5%–7% 作废、开盘涨停不买）；“目标价”改“技术止盈参考（非预测）”；首板/短线页同样明示高开不追；按证据保留 aggressive chase 的 gap>9% 上限（不收紧到5%）。策略库“已验证候选”改“池内检验候选/池内检验·非实盘保证”，披露 116 池幸存者偏差、10万假设 vs 1万成本（aggressive OOS 43.61%→约17.27%）、短线 OOS 集中度（前5笔占已实现盈利约66%、去最好5天 OOS +7.83%）以及“没有足够证据支持自动买入”。
- **前瞻闭环自动运行**：新增 `_sim_review_worker`，每个已完成交易日自动回放活跃虚拟账户 → 生成/更新复盘 → 刷新前瞻核对缓存；不触碰真实券商、不启用实盘 AutoTrader；`QUANTDESK_AUTO_SIM=0`/`QUANTDESK_AUTO_REFRESH=0` 可关闭。修复 due 判断：改用 `last_signal_date/last_equity_date` 而非 `last_run_at`，避免 15:05 前运行把当天收盘回放拖到次日；信号核对刷新与 sim 到期解耦；新增 `/api/signals/review` 与管理员 `/api/signals/review/refresh`。
- **流畅度**：去掉整页/面板 transform 动画；`renderAll()` 只重绘当前可见模块；深研因子/短线强势/全市场表按数据签名缓存 DOM；离开再回保留 `selectTab`/`tradeTab` 与已加载行；空闲预热隐藏重页；AI 历史改为进入 AI 页才加载且重复进入不重拉；非关键启动请求后置。新增紧凑全市场包 `/api/market/universe`（数组编码 7,450 行：1.58MB JSON/307KB gzip，旧全量 6.37MB/888KB gzip）；前端启动/轮询改用 lite + 紧凑池，不再拉完整 `/api/market`。本地实测首屏 0.35–0.51s，切页最大帧缺口 16–50ms（旧 150–211ms）；深研首次同步 37–38ms、首屏 20 行空闲补齐、长任务 0、再进入 12ms；PWA SW scope 修复到 `/`，紧凑池 IndexedDB 缓存可在全市场接口失败时恢复选股表。
- **验证/产物**：`tests/test_v396_signal_review.py`、`tests/test_v396_forward_isolation.py` 等；**pytest 148 passed**；V3.9.6 发布回归 16/16、V3.9.5 功能回归 12/12、双页横滑/懒加载 28/28、旧 UI 34/34；APK **3,400,147 字节（3.24MB）** SHA-256 `f49c356b6029db3973593f4ccfe79ca47917048e10bc8164ba65b9e8ef2825bc`（3.9.6/46 release 签名）；EXE **87,026,700 字节（83.00MB）** SHA-256 `971b8ebd6a612d0f681301bbc6cec5e3bd79c4f7f95ef5a37e1f2490b986b797`；公网生产核验见 `docs/V396_RELEASE.md`。
- **边界**：前瞻只有 2 个可评估入场日，不能据此证明或否定策略；旧混合记录无法准确归属；v38 资金流研究策略仍无每日实时流覆盖/无 sim 账户；未新增任何“抓板稳赚”策略；不保证收益。

## V3.9.5 — 2026-12-29 下午 · 股票/基金分区 · 下拉刷新 · 双页跟手横滑 · 正式 release 签名

- **选股页股票/基金分区**：顶部 `股票 / 场内基金` 分段切换（显示数量）；股票：`全部A股 / 可交易池 / 精筛60 / 策略入选`（仅 `asset_class=stock`，可交易池不再混入基金）；基金：`全部基金 / 模型精选20`（仅 `asset_class=fund`）。独立标题/副标题/表头/排序/页脚；基金视图表头为“基金 / 基金模型分 / 主动买盘 / 规模(亿) / 基金因子热力”，隐藏主力净流入排序；基金未入精选20按量化分显示、不伪造模型分。切换资产清空筛选并分别记住上次榜单。
- **双页跟手横滑（并入上次待发布优化）**：页面顶部拖拽时当前页与目标页相邻跟手（42% 屏宽 1:1、之后阻尼至 90%），松手共享 240ms 收尾并立即更新导航/标题；未达阈值 220ms 回弹；首末页白条、看股两次守卫、向下滚动后兜底路径保持。选股表移动端首屏 18 行/桌面 64 行，距底 140px 按 48 行/批追加至 200 行；切换/搜索/筛选重置，后台刷新保留已加载行数。
- **原生式下拉刷新**：主页面顶部下拉 ≥64px 出现胶囊指示器并同步最新服务器行情快照（`/api/market/meta`，有新快照才拉 `/api/market`），结果提示“行情已更新/行情已是最新/同步失败”；不误触控件、横向滚动表格、弹窗/抽屉。
- **点当前底部标签平滑回顶**：再次点击已激活 Tab 不重建页面，平滑滚回顶部。
- **正式 release 签名**：新增独立 PKCS12/RSA4096 keystore（别名 `quantdesk-release`，证书 `CN=QuantDesk...`，SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`）；`build.gradle` 配置 `signingConfigs.release`；`build_apk.ps1` 改 `assembleRelease` 并用 `apksigner` 强制校验/拒绝 debug 证书；keystore、`keystore.properties` 与凭据均不入库（`.gitignore` 覆盖），keystore 与凭据另备于用户目录。
- **签名切换迁移**：debug（≤44）不能覆盖安装 release 3.9.5，需卸载旧版后手动安装 3.9.5，服务端账号/业务数据保留、本地偏好/登录/离线缓存清除；`/api/app/update` 对 version_code<45 返回 `update_available=false`、`migration_required=true`、`reason=signature_migration_required` 与说明；前端“我的→应用更新”显示“需手动安装”且不下载；release 45→后续 release 版本恢复正常更新。`publish_apk_update.ps1` 提示同步更新。
- **版本/产物**：3.9.5 / Android versionCode 45 / schema 13 无迁移；APK **3,390,210 字节（3.23MB）**，SHA-256 `eb02f1ac7bb63ba50accd22ae687f2024034e14b2e1152c8ca64041aa8035385`；EXE **86,986,436 字节（82.96MB）**，SHA-256 `fe763cee6750650d94bb069bd183b4e2f5838c5e4b6221c7f12a0bc8ce63b6e3`。APK 内嵌资源与磁盘一致、classes.dex 含 AppUpdaterPlugin、`aapt2` 45/3.9.5、`apksigner` release 证书校验通过。
- **测试/验证**：新增 `build/v395_features_test.py` **12/12**；`build/v395_polish_test.py` **28/28**；旧 UI 回归 **34/34**；pytest **140 项通过**（更新契约覆盖 debug 44 迁移、release 45→46 正常更新）；公网生产核验 **14/14**（`build/v395_prod_verify.py`）：公网 3.9.5、43/44 迁移提示、APK 下载哈希、旧版迁移 UI 不下载、股票/基金分区、下拉刷新、回顶、双页跟手横滑、基线保持与会话清理。
- **部署**：`update_backend.ps1 -NoToken` 部署 3.9.5；公网/本机 `/api/health`=3.9.5/schema 13；APK + `latest.json` 发布（`publishedAt=2026-12-29T13:47:05+08:00`）；生产 users 5 / reports 14 / fund_flow 39353 保持，活跃会话 6→6，诊断会话清理。
- **边界**：本机无真机，`卸载旧 debug → 安装 release APK → 登录 → 后续应用内更新` 需用户手机实测；未做触感反馈与 Tab 滚动位置记忆；keystore 丢失将导致无法继续应用内更新，必须离线备份。详见 `docs/V395_RELEASE.md`。

## V3.9.4 — 2026-12-29 上午 · 柔和切页 · 横滑切板块与边界白条 · 看股防误触 · 大导航 · 体验与偏好

- **切页不再闪白**：去掉主页面与子页面 opacity/缩放动画及标题/副标题淡入；点击切页改为纯 `translateY(5px)→0` 0.2s 轻落位（`viewSettle`），滑动切页仅从对应侧 13px 进入 0.24s（`viewSwipeIn`）；启动/刷新不播放入场动画（`data-nav-source="boot"`）；全程 `opacity=1`，结束后 `transform:none`。保留导航 glider 0.44s 滑动、AI 内容重建延后两帧。
- **横滑切换主页面**：移动端触摸横滑 `决策↔选股↔AI策略↔交易↔我的`，左滑下一板块、右滑上一板块；方向角度锁、44px 或“24px+快甩”阈值、轻拖最多 26px 跟随、420ms click 抑制（避免滑表格后误开个股抽屉）。按钮/输入/画布/弹窗/抽屉内不起手；纵向滚动不受影响。
- **边界小白条**：第一页左侧、最后一页右侧常驻淡白竖条；向外继续滑时变长变亮并显示“已是第一页/已是最后一页”，只做 9px 内橡胶回弹、绝不切换；中间页不显示；登录页/关闭横滑时隐藏。
- **横滑看股防误触**：通用识别 `overflow-x:auto/scroll` 的横向滚动容器（选股全市场表、策略库/交易表、行情条、AI 横滑对话列表等）。未到边缘时完全交给原生滚动；到边缘第一次继续外滑（≥26px）只显示底部图形提示“再左滑一次 · 切到「AI策略」”并开启 3 秒窗口；3 秒内第二次同向滑动才切页；超时/点击他处需重新两次；首/末页优先按小白条处理。
- **底部导航放大**：手机导航条 58→70px、项高 40→56px、图标约 17–20→24px（320px 为 23px、430px 为 26px）、文字约 8–9.5→约 11.8px 加粗（320px 仍 11px）；非激活色提亮、激活金色胶囊与图标投影更明显；修复 `.side-nav` 继承桌面 `padding-top:12px` 导致图标被压缩的问题；`--mobile-nav-h` 同步 70px。
- **体验与偏好（我的新增面板）**：界面动效（柔和/精简/关闭）、横滑切换板块、启动默认页（上次停留/决策/选股/AI策略/交易/我的，下次打开生效）、行情自动刷新（约 10 秒轻量轮询可关，开启立即检查）、本地缓存清理（IndexedDB 行情快照 + Service Worker 离线缓存；保留登录与偏好）、“恢复默认”。存 `localStorage["quantdesk_ui_prefs_v1"]`，按设备保存，不影响账号安全/其他设备；只清缓存不会退出登录。
- **测试/修复**：新增 `build/v394_ui_smoke.py` **34/34**（触屏模拟下验证切页/边界/看股防误触/偏好/导航尺寸/320–430px/无闪 opacity=1/reduced-motion/桌面回归）；pytest **140 passed**；dev `verify.py` **31/31**。修复 `scripts/build_apk.ps1` 在未映射 `Q:` 时 `Join-Path` 抛 `DriveNotFoundException` 的问题（改用字面路径检查并自动 `subst`，保留 UTF-8 BOM）——本次在重启后的机器上首次遇到并修复。修复 T+1 测试跨日误报（固定测试时钟 `now_cn=2026-12-28`，不改账本逻辑）。
- **版本/产物**：`3.9.4` / schema `13`（无迁移）/ APK **3.9.4 (versionCode 44，4.16MB / 4,359,676 字节，SHA-256 `617e353cc7aa37898c343a77d1709dfeb90ac68b706b5947d2aed91566bec4c7`，同 debug 签名 `c5eeb8a7…2078b`)** / EXE **82.95MB（86,978,406 字节，SHA-256 `58b91dd7bed5a607d4ae3fd0d87cd617d7823545558a62259fd53f18a8d94182`）** / SW `quantdesk-shell-v3.9.4` / 新增 `v13.css?v=3.9.4`；`index.html`、`app.js?v=3.9.4`、`v13.css`、`v12.css`、`sw.js`、`admin.js` 已核对与 APK 内嵌一致；`classes4.dex` 仍包含 `AppUpdaterPlugin`。
- **部署**：`update_backend.ps1 -NoToken` 已把 3.9.4 部署到 `C:\Users\Public\QuantDesk`（本地 `/api/health`=3.9.4/schema 13）；APK + `latest.json` 已发布到生产更新目录（08:48:32）；公网 `https://quantai.dpdns.org` 已恢复，公网 `/api/health`=3.9.4/schema 13，更新接口 3.9.2(42)/3.9.3(43)→available、3.9.4(44)→current，公网 APK 下载与清单/本地一致。
- **生产数据本地核验 23/23**（`build/v394_local_verify.py`）：安全头/HSTS、版本化 root/app/v13/admin/sw、feed、APK/EXE 与构建一致、原生壳真实登录、放大导航、切页 opacity=1、偏好面板/动效切换、首末页边界、看股首次提示/第二次切页、桌面回归；账号 5 / 报告 14 / 资金流 29340 基线保留、活跃会话 9→9、诊断会话清理。
- **公网外部核验 23/23**（`build/v394_external_verify.py`，08:55）：真实 HTTPS/Cloudflare 边缘（cf-ray、HSTS）；公网 root/app.js/v13/admin/sw；更新 42/43→44；公网 APK 下载 4,359,676 字节、SHA-256 与清单/本地一致且 `no-store`；公网真实登录、原生壳无弹窗、放大导航、切页 opacity=1 与无标题淡入、偏好 5 项、首末页边界白条、横滑到选股、看股第一次提示不切/第二次切到 AI策略、桌面回归；账号 5 / 报告 14 / 资金流 29340 保留、活跃会话 9→9、诊断会话清理。
- **外部链路事件（已恢复）**：08:35 起本机 FlClash 所有节点显示“超时”，系统 DNS 返回 fake-IP（198.18.0.x），Cloudflare 隧道重试但暂时无法连出；08:52 代理恢复后隧道自动重连（08:52:50 注册成功），公网恢复。并非代码或后端故障；若以后再遇节点超时，重新连接/更新 FlClash 节点即可。
- **截图**：`124-mobile-v394-decision.png`、`125-mobile-v394-prefs.png`、`126-mobile-v394-swipe-guard.png`、`127-mobile-v394-edge-bar.png`、`128-desktop-v394-decision.png`。

## V3.9.3 — 2026-12-28 晚 · 导航平滑切换 · AI策略导航中性化 · 策略库检索 · UI 优化

- **导航平滑切换（无蓝光）**：新增唯一的 `.nav-glider` 滑动指示器（桌面纵向、手机横向；0.44s `cubic-bezier(.22,1,.36,1)`，`ResizeObserver` 自适应），取代逐项硬切的 active 下划线/底色；主导航项补充 `aria-current="page"`。全局移除 `-webkit-tap-highlight-color` 点击蓝光，`focus:not(:focus-visible)` 隐藏轮廓，键盘 `focus-visible` 仍为金色；按压只做轻微图标缩放，无闪烁。
- **AI策略导航与其它项一致**：删除 `v7.css` 中 `[data-view="ai"]` 的金色文字、右上角 `::after` 小黄点与专属 active 背景，并在 `v12.css` 中保留同规则覆盖，兼容旧 CSS 被 Cloudflare 缓存的情况。现在非激活与其它项同色，激活统一金色。
- **转场动效**：主视图 0.42s `viewSwitchIn` 方向感淡入（桌面 14px / 手机 9px 水平位移 + 9px 上移 + 0.994 缩放）；标题/副标题 0.32s WAAPI 上移淡入；选股/交易子页 0.3s `paneIn`；AI 线程重建延后两帧避免卡住转场；`prefers-reduced-motion` 全部关闭；动画不保留 transform。
- **UI 优化**：面板/圆角/按钮/输入框/卡片层次与过渡统一；搜索框 focus 改金色描边；手机端搜索满宽并隐藏 `/` 键、副标题单行省略、≤520px 模型胶囊收为“状态点+AI”；320–430px 无横向溢出；选股宽表增加“左右滑动表格，查看完整指标”提示。
- **策略库检索（参考公开视频的策略池工作流）**：策略库顶部新增 `#labResearchToolbar`：关键词检索策略名称/来源/买卖条件/假设/说明 + 分组筛选（全部 14 / 已验证候选 2 / 短线研究 3 / 截图复刻 9）、结果计数、空状态、× 清空、Esc 清空与“清空检索与筛选”；检索时自动收起长介绍；筛选后自动选中最接近的策略并加载详情/净值图；保留全部研究口径与风险警示。修复“同花顺回测 vs 本页广泛样本”全期基准因字符串传给 `num()` 显示 `—` 的问题（现为 +104.6%）。
- **视频参考与边界**：参考 [《400亿token自制系统：完整策略池，今天终于开源了！》](https://www.bilibili.com/video/BV1DzsP6bE1b/)（杨子说量化，2:09）的“可搜索的策略库、先看逻辑/口径/风险再看收益”思路；**未导入其 758 条资料/关系图/源码**，未采信其中历史回测数字，也未提供新投资建议。详细拆解见 [docs/V393_UI_AND_RESEARCH_NOTES.md](docs/V393_UI_AND_RESEARCH_NOTES.md)。
- **测试/验证**：`pytest` **140 passed**（更新接口用例改为 3.9.3/43）；dev `verify.py` **31/31**；dev UI/动效 Playwright **44/44**；生产核验 **25/25**（3.9.3/schema 13、版本化资源、42→43 更新、APK/EXE 与本地一致、原生壳登录、glider 中间态/中性 AI、策略检索、320–430px 顶栏、清理诊断会话与基线保持）。
- **版本/产物**：`3.9.3` / schema `13`（无迁移）/ APK **3.9.3 (versionCode 43，4.15MB，SHA-256 `7df10e0d723206fef7b5d61977836d64987bc5d961ca3f4bcc1a176128133b0e`，同 debug 签名)** / EXE **82.94MB** / SW `quantdesk-shell-v3.9.3` / `app.js?v=3.9.3`、`v7.css?v=3.9.3`、`v12.css?v=3.9.3`、`admin.js?v=3.9.3` 版本化。
- **生产部署（23:19–23:21）**：`update_backend.ps1 -NoToken` 保留命名隧道/固定域名/自启；`/api/health`=3.9.3/schema 13；APK 与 `latest.json` 已发布到 `data\quant\updates`，更新接口 42→available、43→current；公网 APK 4,346,815 字节、SHA-256 与本地一致；生产 EXE 与 dist 哈希一致；当前 5 个账号/14 报告/29294 资金流基线保留，诊断会话清理。
- **真机边界**：本机仍无 Android 模拟器/真机，未实际点击系统安装器；3.9.2 客户端升级 3.9.3 的首次“安装未知应用/系统确认”仍需真机验证。旧 3.9.1 及更早需手动安装一次（现在可直接装 3.9.3）。
- **截图**：`118-desktop-v393-decision.png`、`119-mobile-v393-decision.png`、`120-mobile-v393-research-search.png`、`121-mobile-v393-research.png`、`122-mobile-v393-profile.png`、`123-desktop-v393-research-search.png`。

## V3.9.2 — 2026-12-28 晚 · 应用内自动更新 · “我的”统一主视图 · 两步验证 TOTP（schema 13）

- **应用内自动更新（Android，3.9.2+）**：客户端启动/每 6 小时/回到前台自动查询 `GET /api/app/update?platform=android&version_code=<当前>`；有新版本则后台调用原生 `AppUpdater` 插件下载 APK，边下边校验 **SHA-256 + 大小**，完成后自动弹出“发现新版本”提示；点击“立即安装”由 Android 系统安装器确认覆盖。可在“我的 → 应用更新”查看当前/最新版本、进度并手动安装；“稍后”保留已下载包。服务端新增公开 `/api/app/update`、`/api/app/download` 与 `<DATA_DIR>/updates/latest.json`，APK 下载字节/大小/SHA-256 已校验。新增 `AppUpdaterPlugin.java`（`getInfo`/`download`/`install`）、`REQUEST_INSTALL_PACKAGES`、FileProvider（仅暴露 `files/updates/`）；拒绝目录外路径，下载失败/哈希不符删除临时文件。
- **标准 Android 限制/一次性升级**：普通 App 不能静默覆盖安装，系统必要求用户确认一次“更新/安装”，首次还需允许“安装未知应用”。**3.9.1 及更早 APK 无更新器，必须最后手动装一次 3.9.2**；此后 3.9.3+ 可通过 App 内自动更新。APK 仍为 debug 签名（与旧版一致，系统强制同签名/versionCode 提升）；release 签名仍是后续事项。
- **发布自动化**：新增 `scripts\build_apk.ps1`（同步前端 → Capacitor → Gradle → 复制 dist；支持 `-Publish -Notes` 直接发布更新清单）与 `scripts\publish_apk_update.ps1`（复制版本化 APK、计算 SHA-256/大小、写 `latest.json`）；更新流程见新增的 [docs/APP_UPDATES.md](docs/APP_UPDATES.md)。修复 Gradle 警告在 PowerShell 5.1 被当作终止错误的问题。
- **“我的”统一为主视图**：移除 `mobileSettingsDialog` 模态框；新增 `#view-profile` 并通过原底部导航 `data-view="profile"` 切换，与决策/选股/AI策略/交易共用顶栏/搜索/行情条/底部导航/滚动与面板风格；内容为账号概览、账号（账号与安全、两步验证、退出登录）、设置（服务器连接高级、策略参数、AI模型、刷新、管理后台）、应用更新、更多；新增 `v11.css`。账号与安全对话框保留用于 TOTP 绑定/恢复码/关闭。
- **TOTP 两步验证（schema 13）**：新增 `user_totp`、`login_challenges` 表；RFC 6238 SHA-1/6 位/30 秒、±1 窗口；开启需当前密码 + 验证器 6 位码，返回二维码/手动密钥与 **8 个一次性恢复码**；新设备登录：密码通过后返回 5 分钟挑战，输入 TOTP 或恢复码后才创建会话；`last_used_counter` 防重放、恢复码用后即删；关闭需密码 + 动态码/恢复码。`/api/auth/login/2fa` 加 20 次/5 分钟/IP 限流、每挑战最多 5 次错误。管理员可在管理后台“重置2FA”（`POST /api/admin/users/{id}/reset-totp`），清除 TOTP/恢复码/挑战并撤销会话。审计事件：`auth.totp_enable/disable`、`auth.login_2fa`、`auth.login_2fa_failed`、`user.reset_totp` 等写入管理员事件日志，不记录验证码/密钥/恢复码。
- **安全边界（不夸大）**：TOTP 密钥需可逆校验，当前明文存于本机 SQLite（无 KMS/HSM）；TOTP 为可选开启，未强制管理员绑定；普通密码登录全量审计、Passkeys/FIDO2、Android Keystore、CSP、Cloudflare WAF、release 签名仍在路线图。更新接口不要求登录/共享口令（便于坏客户端自修复），只暴露版本与公开 APK。
- **测试/验证**：`pytest` **140 passed**（新增更新清单/下载、RFC 6238 向量、TOTP 开启/登录/恢复码/防重放/关闭、管理员重置等）；dev `verify.py` **31/31**；dev TOTP 真浏览器 UI **13/13**；更新器（模拟原生插件）UI **11/11**；生产核验 **27/27**（3.9.2/schema13、更新接口 41→42、公开 APK 字节/哈希一致、生产临时会员 TOTP 全流程+管理重置+清理、部署前端原生壳登录、“我的”主视图、无 JS 错误/无服务器弹窗）。本机无 Android 模拟器/真机，系统安装确认与“未知应用授权→覆盖重启”需真机首次验证。
- **版本/产物**：`3.9.2` / schema `13` / APK `3.9.2(versionCode 42，4.18MB，SHA-256 1f9c2f61…e39e，同签名)` / EXE `82.93MB` / SW `quantdesk-shell-v3.9.2` / `app.js?v=3.9.2` / `v11.css`；EXE 构建 21:12:00、APK 21:11:12。
- **生产部署（21:12–21:13）**：`update_backend.ps1 -NoToken` 保留命名隧道/固定域名/自启；公网 `/api/health`=3.9.2/schema 13、`/api/auth/status` allow_registration=false、max_sessions_per_user=5；更新清单/APK 已发布到 `data\quant\updates`。生产当前 5 个账号（用户此前自行调整）、14 报告、29294 资金流、5 在线会话保留；诊断临时账号/会话已清理。历史 V3.9.1 的 7 账号记录为当时状态。
- **缓存修复（admin.js）**：旧 `/assets/admin.js` 无版本号，被 Cloudflare 边缘缓存 4 小时，导致部署后管理端仍加载旧脚本（无“重置2FA”/新审计标签）。已将 `admin.html` 引用与 SW 预缓存改为 `/assets/admin.js?v=3.9.2`，重建 EXE/APK 并重新发布；生产 `/admin` 已引用新地址、`/assets/admin.js?v=3.9.2` 返回 172,476B 新版（cf-cache=MISS），旧无版本 URL 不再被页面使用。重建后生产核验 **27/27** 再次全部通过。

## V3.9.1 — 2026-12-28 晚 · 内置固定域名自动连接 · 去启动弹窗 · 会话滑动续期 · 登录加固

- **内置固定地址自动连接（APK/前端）**：`terminal/app.js` 增加 `DEFAULT_REMOTE_BASE=https://quantai.dpdns.org`；原生壳启动自动使用它，不再因 `API_BASE` 为空弹服务器框。旧 APK 保存的 `*.trycloudflare.com` 地址自动迁移；私有部署手动保存的局域网/自有域名仍保留；非原生浏览器继续同源。
- **启动/异常不再自动弹出服务器与口令窗口**：删除 `bootAuth`、`revalidateSession`、交易所等失败路径中的自动 `openServerDialog` 调用；网络失败/访问口令失效只在登录页内联提示，再次点“登录”重试；已渲染行情/缓存后刷新失败仅顶部提示。`serverDialog` 保留为手动“服务器连接（高级）”；访问口令字段折叠到“私有部署高级选项”（默认收起），默认部署无需填写任何地址或口令。
- **滑动会话（免反复输口令）**：`auth.get_session_user` 在有效会话剩余不足 `SESSION_RENEW_BEFORE_DAYS=15` 天时自动延长到 `now+30` 天并写回；已过期/已撤销/被停用会话不会续期；活跃设备可长期免登录，连续 30 天不活跃自动过期。`last_seen_at` 仍按 120s 节流。
- **登录暴力破解加固**：`POST /api/auth/login` 新增每 IP 全局 40 次/5 分钟预算（轮换用户名也受限），保留每 IP+用户名 10 次/5 分钟；触发返回 429 + `Retry-After: 300`，被限流请求不进入密码校验。
- **基础安全响应头**：新增 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`Permissions-Policy`；HTTPS/`X-Forwarded-Proto=https` 下增加 `Strict-Transport-Security: max-age=31536000`（生产已确认经 Cloudflare 透传）。
- **安全模型文档**：新增 [docs/SECURITY.md](docs/SECURITY.md)：当前落地控制、为何共享口令不再作为主层、正式发布仍待补齐（TOTP/Passkeys、Android Keystore、CSP、边缘限流、审计、release 签名）。
- **测试/验证**：`pytest` **136 passed**（+3：滑动续期/限流/安全头）；原生壳 Playwright 模拟 **19/19**；生产真实链路 **33/33**（无口令登录、生产 DB 滑动续期、模拟原生壳真实登录、无 JS 错误、测试会话清理）；dev `verify.py` **31/31**。
- **版本/产物**：`3.9.1` / schema `12` / APK `3.9.1(versionCode 41，4.11MB，同签名)` / EXE `82.76MB` / SW `quantdesk-shell-v3.9.1` / `app.js?v=3.9.1`；EXE 构建 19:56:07、APK 19:52:15。
- **生产部署（19:56–19:58）**：`update_backend.ps1 -NoToken` 保留命名隧道/固定域名与自启配置；公网 `/api/health`=3.9.1/schema 12，7 用户/14 报告/29294 资金流保留，`allow_registration=0`、`max_sessions_per_user=5`。Cloudflare 边缘在 19:57:52–19:58:09 短暂重连导致 502/530，cloudflared 自动恢复后全部核验通过。
- **手机端**：安装 3.9.1 APK 后自动使用内置固定地址，旧地址自动迁移；会话有效则直接进入，否则只需登录一次个人账号；无需再填写访问口令。

## V3.9.0 — 2026-12-28 晚 · 打开秒开/自动刷新 · 设备级登录去重（schema 12）· 固定域名 Named Tunnel

- **打开不再干等（缓存优先 + 两段加载）**：首次进入先请求轻量 `/api/market?lite=1`（只含 advanced/short_term/meta，不含约5MB的 universe；实测解码约1.6MB），立即渲染；后台再补全 `/api/market`。最近一次轻量快照（去掉 universe 与 AI 数据、按用户 id 隔离）存 IndexedDB，再次打开**先用缓存瞬间渲染**再后台拉最新；实测本地/阻断网络下缓存重载 **0.13s** 仍正常显示数据。Service Worker 改为 stale-while-revalidate（HTML/CSS/JS 秒开并后台更新；`app.js?v=3.9.0` 缓存键随版本更新；API 永不缓存）；`/api/auth/me` 与 `/api/auth/status` 并行，减少一次隧道往返；登录/注册成功后原地进入终端（不再整页 reload 重下外壳）。
- **打开即最新（自动刷新）**：`__main__.py` 启动后台调度线程 + `service.maybe_auto_refresh`：交易日 09:10–15:10 快照超过 90 秒自动刷新；15:10 后若快照早于当日 15:05 收盘补刷一次；周末/开盘前保留最近收盘。访问 `/api/market` 或 `/api/market/meta` 且快照过期时也会非阻塞触发后台刷新（普通成员打开也会更新，不再依赖管理员手点）。`QUANTDESK_AUTO_REFRESH=0` 可禁用；pytest 自动禁用。
- **轮询减负**：前端从“每 20 秒下载整份 6.6MB JSON”改为每 **10 秒**轮询轻量 `GET /api/market/meta`（约数百字节，含 fetched_at/refreshing/market_status）；仅当 `fetched_at` 或市场状态变化才重拉完整行情；打开后 2.5 秒额外探测一次。后台刷新完成后，已打开页面自动重绘（toast“实时行情已更新”），无需手动刷新/重进。
- **同一设备只算一次登录（schema 12）**：前端为每个浏览器/APK 安装生成稳定 `quantdesk_device_id`（localStorage，升级 APK 保留），登录/注册随 body 提交；`user_sessions` 新增 `device_id`（schema 11→12 自动迁移）。同 `user_id+device_id` 再登录先撤销本设备旧会话再计数；升级前无 device_id 的旧会话首次以相同 User-Agent 登录时替换一条；不同设备仍各占名额并受上限约束。生产 `max_sessions_per_user` 由 3 调为 **5**（后台可调 1–10）。实测：同设备连续登录两次均 200、旧 token 立即 401、active 仅保留 1 个；不同设备超限仍 409。旧版 APK 仍可用但需更新到 3.9.0 才带 device_id。
- **固定公网地址（Cloudflare Named Tunnel，已完成）**：新增 [docs/NAMED_TUNNEL_SETUP.md](docs/NAMED_TUNNEL_SETUP.md) 与 `scripts/setup_named_tunnel.ps1`（`cloudflared tunnel login` → 创建/复用 `quantdesk` 隧道 → `tunnel route dns -f` → 写 `cloudflared-named.yml` → 停旧 Quick Tunnel、启动命名隧道、更新 remote_url、验证 `https://<域名>/api/health`、重启看门狗）。`watch_backend.ps1` 现同时守护命名隧道（掉线自动拉起，地址固定）与后端；`update_backend.ps1 -NoToken/-UseToken` 改版保留 URL。**DigitalPlat 弹窗的 NS1/NS2 需填 Cloudflare 分配的两个 nameserver（不是 ns1/ns2.digitalplat.net）**：先在 Cloudflare 添加 `quantai.dpdns.org`（Free）拿到 NS，回填注册，待 zone Active，再在本机登录 Cloudflare 运行脚本。**2026-12-28 18:52 已完成切换**：`quantai.dpdns.org` 的 NS 为 Cloudflare（haley/agustin.ns.cloudflare.com，Active）；创建隧道 `quantdesk`（`bab5a6d5-156c-445a-9a0b-10dc009ba1af`）并绑定 CNAME；旧 Quick Tunnel 已停，固定地址 **`https://quantai.dpdns.org`** 实测 `/api/health` 200=3.9.0/schema 12、`/api/auth/status` user_count=7、根页面 200、未登录 `/api/market` 401；看门狗杀隧道后约15s自动拉起（固定 URL 恢复）；`remote_url.txt`=`https://quantai.dpdns.org`、`provider=cloudflare_named`。
- **保留此前热更新**：访问口令层临时关闭（账号登录仍强制，自助注册关闭）、`no_access_token.flag`、追高/打板研究候选 `v38_aggressive_chase`（策略库 14 条）、14 条策略报告仍在。
- **开机自启（已完成并实测）**：新增 `scripts\start_named_stack.ps1`（隐藏幂等启动 后端+命名隧道+看门狗）与 `scripts\install_startup.ps1`；计划任务因无管理员权限被拒，回退为**启动文件夹快捷方式**（当前用户登录自动运行）。运行时脚本部署到 `C:\Users\Public\QuantDesk\`。实测 19:00:46 停掉全部相关进程 → 运行隐藏启动脚本 → 19:00:49 后端启动、19:00:53 就绪/隧道/看门狗、**19:00:57 固定域名恢复 200**；`startup.log` 留痕。需 Windows 用户登录（可锁屏）；系统服务级自启需管理员运行安装脚本。
- **测试/版本**：`pytest` **133 passed**（新增 `tests/test_v39_features.py` 5 项：刷新阈值策略、schema12/device_id 迁移、同设备替换+旧UA替换+不同设备上限、`/api/market?lite=1` 与 `/api/market/meta`、后台自动刷新线程；更新 schema 12 断言）；`verify.py` 更新为 3.9+/schema 12；dev verify **31/31 PASS**。版本 **3.9.0**、schema **12**、APK **3.9.0(versionCode40)**（约4.2MB，同签名）、EXE约82.7MB、Service Worker `quantdesk-shell-v3.9.0`。
- **生产部署**：后端经 `update_backend.ps1 -NoToken` 替换（云隧道 PID 保留、临时地址不变），DB 10→11→12 自动迁移，7 用户/14 策略报告/会话保留；`max_sessions_per_user=5`、`allow_registration=0`。公网复核：Named Tunnel 固定域名 `https://quantai.dpdns.org`（旧 Quick Tunnel 已停）`/api/health` 200 = 3.9.0/schema 12；`/api/auth/status` user_count=7；用同一 device_id 连续登录两次旧 token 401；`/api/market/meta` 轻量、`?lite=1` universe_omitted=true、完整版 universe=7449；策略 14 条。首次加载仍需下载轻量快照（公网隧道链路慢时可能数秒；缓存命中后秒开）。

## V3.8.0 热更新 — 2026-12-28 下午 · 追高/打板研究候选 · 临时取消访问口令 · 改版保留公网地址

- **新增用户偏好研究候选 `v38_aggressive_chase`**「研究候选 · 追高/打板强势·2日（极高风险）」：今日涨幅≥7%（含涨停/打板）、当日及5日主力净流入、量比≥1.5、成交额≥3亿；按5日主力净流入率排序；T+1开盘不涨停且高开≤9%可追；持有2日或收盘-5%止损。生产引擎回测（116只流动性池，2026-07-03~12-25，120交易日）：全期 **+44.45%**、回撤 **-11.12%**、144笔、胜率 **52.1%**；7–9月校准 **+1.35%**、10–12月验证 **+43.61%**；同窗口基准 -7.02%。策略库 **14 条**（9示例+2验证+3研究候选）；不标 validated、不自动进入稳健计划，仅小仓/模拟。回测按 T+1 开盘成交（开盘涨停不可买，未模拟盘中打板排队/炸板），样本仅120日、阈值事后选择、多重比较；极高风险，不保证收益。
- **`amount_yi` 特征**加入 `indicators.compute_features`（`amount_wan/10000`，亿元），用于首板/追高类排序与流动性过滤；生产与 `load_features` 研究口径对齐。新增 `v38_aggressive_chase` 报告已写入 data/quant、dev、seed、probe 与生产库。
- **执行纪律说明**：稳健模型保留“涨停/接近涨停不追、高开>5%不追、过热只软扣分(0–3)”；追高/打板改为用户主动选择 `v38_aggressive_chase`（高开≤9%可追、开盘涨停不成交），规则交易仍写明“开盘涨停无法买入/不追高开>9%”。**没有把默认自动计划改成追板。**
- **临时关闭访问口令（可选开关）**：新增 `data\quant\no_access_token.flag`；`scripts\update_backend.ps1 -NoToken` 仅重启后端并保留 cloudflared/原公网 URL；`start_remote.ps1` 同样识别该标志（`-UseToken` 恢复）。关闭口令后账号登录/会话仍强制；**自助注册临时关闭**（防止陌生人注册；管理员可在后台重开）。生产已按此执行。
- **改版不换地址**：新增 `scripts\update_backend.ps1`（只替换/重启 QuantDesk.exe、不触碰 cloudflared、保留 URL；并启停看门狗）与 `scripts\watch_backend.ps1`（后端掉线自动重启，不重启隧道）。已用其部署下午版并验证原地址仍可用。注意：免费 Cloudflare Quick Tunnel 在隧道进程退出/重启/电脑重启后仍会变地址；要永久固定需自有域名+Cloudflare Named Tunnel / Tailscale Funnel / ngrok 静态域名，或带静态公网 IP 的云服务器（本机无法免费获得静态公网 IP）。
- **GitHub 侧边栏提醒**：`未找到 gh 命令` 是编辑器/客户端的 GitHub 集成提示，不影响 QuantDesk 服务与 git push。已安装 GitHub CLI（winget v2.108）并用本机 git 凭据登录（`gh pr list` 可用；缺 `read:org` 仅影响组织功能，需要时 `gh auth refresh -h github.com -s read:org`）。如侧边栏仍缓存旧提示，重启对应客户端。
- **验证**：`pytest` **128 passed**（更新 14 策略/3 研究候选断言；修复 2 项依赖实时缓存价格的旧测试，改为断言内部一致性/None 容错）；`scripts/verify.py` 更新为 14 策略检查；生产 13:31 刷新成功（客户端12.15s/服务端9.48s；44涨停/首板39/2板4/3板1；梅雁吉祥2板），计划 雷赛智能100股+蔚蓝锂芯600股；开发/生产数据与报告同步。
- **版本**：后端/EXE 仍 **3.8.0**（同版本热更新）；APK 仍 **3.8.0(versionCode39)**，前端无改动、无需重装即可看到新策略（策略库由 API 动态渲染）。

## V3.8.0 — 2026-12-28午间 · 刷新None修复与提速 · 五项导航 · 短线强势/涨停观察 · 规则交易（同花顺口令）· 过热软扣分 · 资金流研究候选

- **手机刷新失败根因+修复**：`TypeError: unsupported format string passed to NoneType.__format__` 来自 `_strategy_reasons` 对盘中缺失字段（大单平均成本/主力成本等 `None`）直接 `:.2f` 格式化，整次刷新中断。新增 `_fmt_num` 全链路 None 安全格式化；缺失值降级为“—”/中性分。修复后 12:36 实测 60/60 深研、60/60 分钟热力、刷新成功。
- **刷新提速**：A股快照/基金宇宙并行（基金宇宙 10 分钟内复用磁盘缓存）、K线 24 路+30 分钟缓存、分钟 32 路并发+8s 限时+后台补全、深研“批量报价→分钟→仅缓存组装→慢缓存组装后置后台预热”、指数/情绪/基金深研并行、8 秒刷新冷却。实测：热刷新 **13.5s**（原 17.5–20.8s）、重启后冷分钟 **17.6s**、8 秒内重复点击 **0.47s**（复用快照）。阶段耗时日志保留。
- **五项导航**：底部/侧栏统一为 **决策 / 选股 / AI策略 / 交易 / 我的**（AI 居中）；选股子标签：全市场选股 / 深研因子 / **短线强势**；交易子标签：**规则交易** / 策略库 / 影子盘 / 复盘 / 条件单·实盘；返回键层级同步更新；`v10.css`；版本文案 3.8.0/schema 11。
- **选股模型改进（过热只软扣分，不硬拦截）**：`advanced` 保留 `final_score` 原值；新增 `overheat_penalty`(0–3)、`action_score=final_score−penalty`、`risk_flags`、`risk_level`(normal/watch/high)、`position_multiplier`(1.0/0.5)、`entry_note`；`final_rank`/`action_plan`/`min_score` 按 `action_score`。标签=[5日涨幅≥15%、RSI≥70、获利盘≥85%、现价高于主力成本≥10%、今日涨幅≥7%]，`penalty=min(3, 标签数+(5日≥20%?1:0))`；3+ 标签或极端读数 → high+建议半仓。`execution_ok` 不再因过热为 False，`block_reasons` 不再有“短线过热”。`meta.scoring_note` + `strategy.overheat_policy="soft_penalty_only"` 说明两套分数与执行纪律（高开>5–7%不追）。依据：116 池 51,221 样本中 RSI≥75 等过热信号次日开→收反而高于对照；真正负期望的是 T+1 高开>7%（-2.00% vs +0.27%）。
- **短线强势 / 涨停观察（`short_term`，独立高风险模型）**：盘中使用今日涨跌停池；`limit_up`（最多 60 条，首板/2板/高标、封板资金、炸板、换手、行业、风险标签，首板优先；仅观察/复盘）、`momentum`（Top20 非涨停资金强势，short_score/metrics/risk_flags）、`meta.zt_stats`（今日涨停 41/首板 37/2 板 3/3 板 1，昨日涨停今日均值 +0.72%/上涨 45.8%/再涨停 4 只）、`meta.first_board_backtest`（**同时给出** 13 日小票样本：首板 538 次/43.3%/-0.69%/大面 18.8%/再涨停率 12.6%/按日聚类 -0.25% t=-0.45；与 116 池 2 年样本：823 次/+0.71%/54.3%；方向相反+幸存者偏差声明）。梅雁吉祥(600868) 今日在涨停观察中为 2 板；稳健模型仍按原规则回避涨停/低价。
- **规则交易（条件单与策略规则一体化，新 `quantdesk/trade_rules.py`）**：`POST /api/trade/rule-plan` 生成：同花顺口令（**必含股票名称+代码、买入条件、卖出条件**；解决同花顺 AI 策略编辑助手因缺名称/买卖描述失败的问题；附简化版）、精确规则、止损价/移动止盈/最长持有/高开不追、回测摘要（含窗口说明）、券商/同花顺设置清单与风险提示。`/api/trade/plans` 持久化（schema 11 `rule_trade_plans`，每用户独立）：保存/列表/详情/改状态（待设置→已在券商或同花顺设置→已触发或已成交/已取消/已过期）/备注/删除；普通成员可用；只生成计划，**不代下单、不登录同花顺/券商**（无官方个人自动交易 API）。前端“选股/抽屉→制定交易规则→预选→生成→复制→保存并跟踪”。
- **策略库 13 条**（9 同花顺示例 + 2 验证候选 + 2 短线研究候选）；`STRATEGIES` 新增 `v38_flow_mom_strong`、`v38_flow_mom_cool`（`group=short_term`、`flow_required=True`、`max_hold_days=2`、`max_entry_gap_pct=5.0`、`stop_loss_pct=0.05`、`backtest_window=["2026-07-03","2026-12-25"]`）。引擎新增 `max_hold_days`（到期次日开盘卖）、`max_entry_gap_pct`（高开超限跳过并记事件）、`score`/`rank` 同日排序、`sell=None`、`strategy.params`；`indicators` 新增 `main_net_rate/main_net_5d/main_net_5d_rate/cost_dev_pct/limit_up_today`。`/api/strategies`、`/api/strategies/{id}` 返回 `backtest_window/window_note/max_hold_days/max_entry_gap_pct/trail_stop_pct`（旧报告自动回填）。`scripts/import_flow_cache.py` 将 116 只×120 日新浪资金流导入 `fund_flow_daily`；生产引擎复现研究：strong 全期 +14.50%/-21.45%/221 笔/46.2%（7–9 月 +2.00%、10–12 月 +12.60%）；cool +3.88%/-15.20%/142 笔/37.3%（-4.62%/+9.90%）。**两者仅研究候选·高风险·小仓，不标 validated。**
- **研究结论（诚实披露）**：没有稳健正期望的短线策略。首板 13 日小票样本负、116 池 2 年样本正；过热≠会跌；追高开>5–7% 才是负期望；B1 OOS 为负、C2 跑输基准且与 13 日证据矛盾 → 不写入自动买入；成本是短线最大侵蚀项（A2 零成本 +11.70%→净 +3.88%）；资金流仅 120 日、无独立长期训练期、多重比较、强势区间/幸存者偏差。报告 `build/v38_quant_research.md` + `docs/DAILY_REVIEW_2026-12-28.md`。
- **数据/迁移**：schema 10→11 自动建 `rule_trade_plans` + 索引；保留用户/会话/对话/设置。生产 Public 库导入 116 只资金流、补 2 条策略报告并替换为 V3.8 预刷新快照。
- **测试/验证**：`pytest` **128 passed**（109 原有 + 19 新增 `tests/test_v38_backend.py`：schema11/迁移、None 安全、过热公式与刷新、short_term、规则计划与 CRUD/权限/隔离、引擎 max_hold/gap/rank、策略详情回填、情绪缓存）；前端冒烟 **61/61** + 移动端 390/360/返回键/K线回归；`scripts/verify.py` 更新为 V3.8 体检（13 策略/2 验证/2 短线候选、软过热字段、双样本首板、规则计划端点、资金流候选报告窗口）。
- **公网部署验证（2026-12-28 12:46–12:47）**：仅重启后端、保留 cloudflared 隧道 → 原公网 URL 与口令不变（不写入仓库）；Public 库 schema 10→11（7 用户全部 active、当前主用管理员为 super_admin、9 会话保留、策略报告 13、fund_flow_daily 26280、rule_trade_plans 建表）；缓存 12:46:16 预刷新（elapsed 14.63s、V3.8、short_term 20/41、liquid116、scoring_note）；公网 `/api/health` 200（3.8.0/schema 11）、`/api/auth/status` user_count=7、根页面 200 为 V3.8、v10.css 200；无口令与未登录 `/api/market` 均 401；dev verify **31/31 PASS**；旧库备份 `build/v38_prod_backup/`。
- **版本**：EXE/前端 **3.8.0**、APK **3.8.0(versionCode39)**、SQLite **schema 11**、Service Worker `quantdesk-shell-v3.8.0`（含 `v9.css`、`v10.css`）。保留 V3.7 的我的/K线/超管/登录上限/返回键/管理后台无缝切换与 V3.0–V3.6 全部能力。

## V3.7.0 — 2026-12-27晚 · 我的中心 · K线近一年缩放 · 超级管理员/登录上限 · 系统返回键 · 管理后台无缝切换

- **超级管理员（schema v10）**：`users` 新增 `super_admin`；首个初始化账号自动成为超级管理员（`role=admin` + `is_super=true`），迁移旧库时最早创建的启用中管理员自动提升，始终保证存在一位启用中的超级管理员。**任何情况下不可被删除/停用/降级**（含本人；后端403 + 管理端禁用）；可用 `scripts/set_super_admin.py --username <管理员>` 本地转移。公共用户对象（登录/注册/me/用户列表/概览/会话）统一带 `is_super`。
- **管理员权限分层**：普通管理员只能创建/管理普通成员（改显示名、重置密码、停用/启用、删除、撤销会话）；不能创建管理员、提升/降级/停用/删除/重置管理员、不能撤销管理员会话、不能修改系统设置（403 明确中文提示）。超级管理员可管理其他管理员与系统设置；自身仍不可被停用/降级/删除。中间件/路由/auth 三层校验，管理端界面同步禁用/隐藏并显示原因。
- **登录与账号数量限制**：`system_settings` 新增 `max_users`（默认20，范围1–500，不得低于当前账号数）与 `max_sessions_per_user`（默认3，范围1–10）；`GET/PATCH /api/admin/settings` 返回/接受 `{allow_registration, max_users, max_sessions_per_user}` + `{user_count, can_edit}`（仅超级管理员可 PATCH）。每账号有效会话达到上限时新登录/注册自动登录返回 **409**（旧会话保留）；账号总数达到上限时自助注册/管理员新建返回 **409**；`/api/auth/status` 增加 `max_users/max_sessions_per_user/registration_full`，`/api/auth/me` 增加 `limits/active_sessions`，`/api/auth/sessions` 增加 `limit`，`/api/admin/overview` 增加 `viewer/stats.super_admins/limits`，管理端设置页可编辑并显示使用量，支持 1–10 台设备限制测试。
- **近一年 K 线 + 可缩放清晰图表**：`market.fetch_kline/get_kline` 默认 **300 个交易日**（`KLINE_DAYS=300`；抓取起始日改为当前日期-480天，保证任何月份可取满约一年；缓存记录请求窗口并兼容旧160根缓存自动刷新）；`/api/stock/{symbol}` 返回最多300根、`history_source` 更新为“近300个交易日，约1年以上”；筹码/主力成本模型仍保留160日窗口。前端个股详情：默认近一年（约250根）、3月/6月/1年/全部范围、双指捏合/单指平移/桌面滚轮/＋－/重置、全屏放大、十字光标与tooltip、高DPI/大字体/自适应重绘，标题显示实际日期范围与交易日数。
- **个股抽屉排版**：关闭按钮移出视口固定定位，改为头部独立列（44px点击区、安全区、窄屏换行）；320/360/390/414/430px 与桌面1440px 均不与股价/名称重叠、不横向溢出；加载/失败状态同样适配。
- **“我的”个人中心**：底部第7项“设置”→“我的”（位置/AI居中不变）；个人资料头（头像、显示名、@用户名、超级管理员/管理员/普通成员徽章、当前服务器、已登录设备数/上限）；分组：账号（账号与安全=改密/登录设备、退出登录）、设置（服务器连接/口令、策略参数、AI模型设置、刷新全市场、管理后台）、其他（关于/版本）；普通成员隐藏管理员项；桌面用户头像/账号弹窗同步显示超管与登录限制。
- **Android 返回键逐级返回**：`MainActivity` 使用 `OnBackPressedDispatcher` 拦截返回，调用 `window.__handleAndroidBack()`；页面返回 `'handled'` 只关闭当前层，`'exit'` 才 `moveTaskToBack(true)` 回桌面（保留状态）；AndroidManifest 明确 `enableOnBackInvokedCallback=false` 保证兼容。客户端顺序：最上层 dialog → 个股抽屉 → 搜索下拉 → 策略模拟子页/策略详情 → 交易账户子视图 → 其他子层 → 一级模块才 exit；登录页 exit。管理后台：先关弹窗，否则返回客户端。原生拦截已编译进 APK；网页层通过自动化验证，真机返回/捏合仍需你实机确认。
- **管理后台↔客户端无缝切换**：根因是浏览器端打开 `API_BASE + "/admin"` 造成跨 origin、丢失同源 localStorage 的服务器地址/口令/会话。改为同源 `/admin`（原生仍 `/admin.html`）；管理与客户端共用存储，进入后台/返回终端均免重连免重登；两端增加 `storage` + `focus/visibilitychange` 会话同步（跨标签退出/登录/切换服务器自动回到正确页面，不打断流式输出）。
- **本地恢复/管理脚本**：`scripts/reset_admin_password.py`（重置管理员密码）、`scripts/set_super_admin.py`（转移超级管理员）；`scripts/verify.py` 升级为 V3.7 体检（schema 10、超级管理员、设置/限制、300根K线跨度≥300天）。
- **测试**：`tests/test_v37_super_limits.py` 新增 26 项（schema10/迁移、超管保护、普通管理员越权403与优先级、设置类型/范围校验、账号/设备上限、K线与缓存、恢复脚本子进程）；全量 **pytest 109 passed**（83+26）。`scripts/verify.py` 在8791 **24/24 PASS**。管理端 **221/221**（核心155+同步66）；客户端 **443/443**（UI134/返回键57/K线72/抽屉132/限制26/注册22）；负责人集成 E2E **76/76**。
- **截图**：`screenshots/v3/85–95`（我的·超级管理员/普通成员、抽屉头部×与股价分离、近一年K线、全屏K线+光标、管理后台概览/超管与受保护行/上限设置/普通管理员受限与只读设置、手机第3台设备登录被拒409）；管理端截图已脱敏网络地址。
- **公网部署验证（2026-12-27 23:05）**：V3.7.0 EXE 部署到 Public，Public 库自动迁移 schema9→10（原账号/对话/消息保留；迁移时自动提升最早创建的启用中管理员，随后按实际使用用 `scripts/set_super_admin.py` 指定当前主用管理员为超级管理员；7 个账号、默认上限20/3）；公网外部抓取根页面200且为V3.7（无511）、无口令401、带口令200（3.7.0/schema10）、CORS预检放行PATCH/DELETE、`/admin`登录页与主页面V3.7登录门正常。新地址/口令只写远程窗口与 Public 文件，不写入仓库。
- **版本**：EXE/前端 **3.7.0**、APK **3.7.0(versionCode38)**、SQLite **schema v10**、Service Worker `quantdesk-shell-v3.7.0`（含 `v9.css`）。保留 V3.6 账号/多用户/管理后台、V3.5 AI 多对话/底部七项导航/安全区与 V3.0–V3.5 全部能力。

## V3.6.0 — 2026-12-27晚 · 账号注册/登录 · 多用户隔离 · 独立管理后台 · 公网地址说明

- **SQLite 账号体系（schema v9）**：新增 `users`、`user_sessions`、`user_settings`、`system_settings`、`admin_events`；`ai_conversations` 新增 `user_id`（旧库自动迁移，旧行保留）。新增 `quantdesk/auth.py`（stdlib 实现）：PBKDF2-HMAC-SHA256（240,000 次迭代、随机盐）、256-bit 会话 token（DB 只存 SHA-256）、30 天过期、停用/改密/重置密码自动撤销会话、登录/注册限流、最后管理员/自身保护、删除用户级联清理其对话/消息/设置/会话。
- **首次初始化与旧数据认领**：无用户时显示“初始化管理员账号”，第一个账号自动为 `admin` 并认领旧版 AI 对话与 `settings.json` 策略参数；后续成员由管理员创建或自助注册（管理员可关闭）。新增 `scripts/reset_admin_password.py` 本地恢复忘记的管理员密码。
- **独立用户识别/隔离**：`/api/auth/status|register|login|me|logout|change-password|sessions`；AI 会话 CRUD/流式接口全部按当前用户过滤（跨用户返回404/错误事件）；`get_ai_latest_for_user` 仅返回本人最新作战报告，不再把全局 AI 缓存复制给新用户或出现在其他用户 `/api/market` 中；`user_settings` 按用户保存策略参数，`/api/market`、`/api/stock`、`/api/ai/*` 使用各自参数；管理员保存参数同时同步旧 `settings.json` 供后台自动化使用。普通成员只能看策略库/影子盘/复盘（只读）。
- **角色权限（前后端双重）**：中间件对 `/api/accounts*`、`/api/orders*`、`/api/conditional*`、`/api/automation*`、`/api/audit`、`/api/db/stats`、`/api/refresh`、`/api/llm/config|test`、回测/模拟/复盘写操作、`/api/admin/*` 强制 admin，否则403；主界面普通成员锁定“交易账户”，策略实验室只读并隐藏写操作，隐藏刷新/模型配置/管理后台入口；管理员保持全部功能。
- **独立管理后台 `/admin`**：新增 `terminal/admin.html`/`admin.css`/`admin.js`（APK 构建同步为根级 `admin.html`）：管理员登录/首次初始化、概览统计（用户/在线会话/对话消息/数据库/公网地址/模型）、用户管理（搜索/新增/编辑/重置密码/停用启用/撤销会话/删除）、登录会话与设备（撤销）、自助注册开关、操作日志；响应式桌面与390px手机；支持服务器访问口令+会话双头；普通成员显示无权限。
- **主应用账号 UX**：全屏登录/初始化/注册页、服务器切换、右上角账号头像与“账号与安全”弹窗（改密、我的登录设备/撤销、管理后台入口、退出登录）、手机设置新增账号与管理后台项；`authHeaders()` 改为服务器口令走 `X-QuantDesk-Token`、用户会话走 `Authorization: Bearer`，流式AI/导出同样带会话；401 会话失效自动回登录页。
- **公网地址稳定性（去误解+改进）**：说明免费隧道不保证永久固定地址；`start_remote.ps1` 优先固定 LocalTunnel 子域名并显示“固定地址：已获取固定子域名/本次为随机地址”；重连期间不再先删除 `remote_url.txt`，成功后自愈覆盖；避免重复启动窗口互相清理；文档给出永久固定方案（ngrok静态域名/Cloudflare Named Tunnel/Tailscale Funnel/云主机）见 [docs/ACCOUNTS_AND_ADMIN.md](docs/ACCOUNTS_AND_ADMIN.md)。
- **测试**：新增 `tests/test_v36_auth_admin.py` 33项（账号/会话/多用户隔离/权限矩阵/管理端/删除级联等）；旧测试适配 schema v9 与登录；全量 pytest **83 passed**；`scripts/verify.py` 支持管理员登录（`--username/--password` 或环境变量）并校验 V3.6 账号/管理端。
- **跨局域网连接修复（同日21:10）**：修复“同局域网可用、不同局域网连不上”。根因：Cloudflare隧道已注册时因本机代理/DNS fake-IP自检失败被旧启动器误杀并回退LocalTunnel，而LocalTunnel对外部请求返回511提醒页（Tunnel website ahead）。`start_remote.ps1`现改为Cloudflare注册成功即保留（仅提示本机自检失败），Cloudflare不可用才回退LocalTunnel（固定子域名优先）/Serveo；当前公网实例已切Cloudflare Quick Tunnel并通过外部抓取（根页面200、无拦截页）、无口令401/带口令200、`http://localhost`模拟Capacitor跨域`/api/auth/status` 200验证；公开根页面正确显示登录页（needs_setup=false，已有2用户）。
- **截图**：`screenshots/v3/72–84`（登录/首次初始化/手机登录/管理后台概览/用户管理/手机管理端/账号与安全/成员交易账户锁定/成员实验室只读/会话设备/系统设置/手机设置/手机注册）；管理端截图为本地演示库并脱敏网络地址。
- **公网部署验证**：3.6.0 EXE部署后，Public库自动迁移到 schema v9，原有对话与策略参数保留；首次管理员待用户初始化（`needs_setup=true`），未登录 `/api/market` 返回401 `login_required`，主界面与 `/admin` 均显示“初始化管理员账号”；公网无口令401、带服务器口令200（3.6.0/schema 9）。完整账号/多用户/管理端链路在独立测试实例验证（pytest 83、主应用284、管理端112/112、移动44/44、连接/响应式34/34、远程口令45/45）。
- **版本**：EXE/前端 **3.6.0**、APK **3.6.0(versionCode37)**、SQLite schema v9；Service Worker 缓存更新；保留 V3.5 的 AI 多对话、手机底部七项导航/AI居中/安全区与全部 V3.0–V3.5 能力。

## V3.5.0 — 2026-12-27晚 · 手机安全区 + 底部七项导航 + AI策略中枢合并/多对话

- **手机状态栏安全区**：修复 Android 15+ edge-to-edge 下页面标题与状态栏重叠。`terminal/index.html` viewport 增加 `viewport-fit=cover`；新增 `terminal/v7.css` 定义 `--safe-top/--safe-bottom` 并应用到手机顶栏、底部导航高度与 padding、workspace 底部留白、toast、设置弹窗与抽屉；`mobile/capacitor.config.json` 增加 `"android.adjustMarginsForEdgeToEdge": "auto"`；`styles.xml` 设置深色 `windowBackground/statusBarColor/navigationBarColor` 与 `windowLightStatusBar=false`。390px注入44/34px安全区实测：顶栏padding-top=52px、标题顶边=52px、底栏高92px、workspace底部留白102px。
- **底部七项核心导航（AI居中）**：修复 `terminal/v4.css` 的 `.native-shell .sidebar{display:none}` 令APK导航整体消失的问题；`v7.css` 对原生壳恢复侧栏并在≤800px固定底部七项：决策终端 / 全市场选股 / 深研因子 / **AI策略中枢** / 交易账户 / 策略模拟 / 设置；AI项正中间（390px中心195）、金色高亮+圆点；新增手机快捷设置弹窗（服务器连接/口令、策略参数、AI模型、刷新、关于）；桌面侧栏同步更名“AI策略中枢/交易账户”。320–800px验证7项标签均单行、不溢出。
- **AI策略中枢合并为独立核心模块**：移除决策终端重复的 `#aiPanel`，新增 `#aiEntryCard` 入口卡（位于三张市场卡后、多因子机会榜前）；`view-ai` 重构为三栏 `.ai-hub`（对话记录248px / 当前对话 / 数据边界268px，≤1180px数据边界下移，手机单列+对话卡片横滑+正文全文展开）；统一UI命名“AI策略中枢”，移除“AI 策略官”旧标签。
- **多对话后端（schema v8）**：`ai_conversations` 新增 `pinned INTEGER NOT NULL DEFAULT 0`，`init_db` 自动迁移旧库；`QuantService` 新增 `list_ai_conversations/create_ai_conversation/update_ai_conversation/delete_ai_conversation`；新增 `GET/POST /api/ai/conversations`、`PATCH/DELETE /api/ai/conversations/{id}`；CORS 允许 `PATCH/DELETE`；显式不存在id返回404（不再静默回退最新），流式接口对无效id返回error事件；`pinned`在详情/创建/更新中统一为bool；列表预览去除Markdown符号并截断；旧 `GET /api/ai/conversation` 保持兼容。
- **多对话前端**：左侧/上方对话卡显示标题、纯文本预览、消息数、时间；支持新建（空对话）、切换、`☆ 保留/★ 已保留`置顶、取消保留、删除（`confirm`确认，永久删除该对话及全部消息）；删除当前对话自动切下一会话或新建；置顶/新建/切换后自动把当前卡片滚入可视区；首条问题自动生成≤32字标题；生成新作战报告另存新对话，不覆盖旧聊天；标题30字截断+tooltip。
- **测试**：新增 `tests/test_v35_ai_conversations.py`（20项：schema8/旧库迁移、创建、自动标题、预览、流式fake、pin排序、改名、删除级联、不存在id、消息隔离等）；全量 pytest **50 passed**。浏览器端到端：API CRUD/CORS/404、UI新建→切换(5条历史)→保留→取消→删当前→删非当前、最终恢复1对话/5条；390px全部视图docOverflow=0且无JS错误；桌面1440 AI三栏248/822/268px、终端AI入口卡首屏可见。
- **版本/构建**：EXE与前端 **3.5.0**，APK **3.5.0(versionCode36)**，SQLite schema v8；Service Worker缓存 `quantdesk-shell-v3.5.0`（含`v7.css`）；新增截图`60,62–69`（手机安全区/七项导航、AI多对话、新建、保留置顶、设置弹窗、桌面三栏、桌面入口卡、全页长图、360px）。
- **GitHub**：新建 `fubai-creator/QuantDesk`（Private，后续可转Public展示）；补齐 `.gitignore`（`data/`、`dist/`、`build/`、`.toolchains/`、手机生成物、APK/EXE、个人截图目录、日志/凭据等）；脱敏文档中的真实口令/公网URL/邮箱/内网IP，移除会泄露内网地址的旧截图引用；提交源码/测试/脚本/文档/移动端工程源文件与展示截图。
- **公网部署验证**：新EXE经远程启动器部署（LocalTunnel本次为随机子域名，稳定子域名被旧连接占用时自动回退）；`verify.py`全PASS、无口令401/带口令200（3.5.0/schema8）、`/api/market` 6.58MB约4.5s、CORS预检PATCH/DELETE 200、公网多对话写路径（创建→置顶→删除）与APK等价跨域整页加载（7项导航/AI 1对话5消息/无溢出/无JS错误）均通过。

## V3.4.0 — 2026-12-27晚 · 手机端适配：多因子卡片分页/搜索/因子排序/AI完整展示/对齐修复

- **多因子机会榜手机端重构**：新增`terminal/v6.css`+`app.js` `screenerCardHtml`/`isMobileScreener`等；≤800px隐藏原947px宽表，改全宽卡片（排名、名称/代码/板块、价格/涨跌幅、综合分/评级、六因子进度条与数值、主力净流入/净占比、成交额、换手、量比、PE、入选/执行状态、未执行原因），点卡片打开详情；桌面1440保持原12列表格。
- **分页**：手机`SCREENER_MOBILE_SIZE=10`，实战候选28只=3页（10/10/8），`上一页/下一页`+`第x/y页`，翻页回滚榜单顶部；切换tab/搜索/排序重置第1页；桌面保持初始25条+加载更多（实测25→28）。
- **搜索/排序**：新增工具栏（搜索名称/代码/symbol，清空×；排序字段：综合分、六因子、涨跌幅、主力净流入、成交额、换手率、量比、PE、最新价；降序/升序按钮，默认排序时禁用）；全量过滤/排序后分页，缺失值末尾；实测“盐田”/“000088”各1条、动量降序首卡南凌科技98.6/升序首卡奥普光电81.2、桌面资金流降/升序榜首切换。
- **手机AI完整展示**：≤800px `.ai-thread`/`.ai-scroll`/`.ai-full-scroll`取消固定高度，改为全文随页面展开（390px实测clientHeight=scrollHeight=3894、消息重叠0）；AI Markdown表格mobile改为`table-layout:fixed;width:100%;min-width:0`+换行（实测宽328/容器330，无横向滚动，三列完整）；桌面保持内部滚动。
- **对齐/溢出修复**：手机顶部指数条每卡=`calc((100vw-16px)/3)`，实测360/390/412/460/520/800均3个完整等宽卡（第三卡右缘=视口右缘），≤520隐藏走势线，可横滑其余指数；深研因子头部`tiny-muted`允许换行；`-webkit-text-size-adjust:100%`；390px全部视图/策略4标签审计docOverflow=0、无越界元素、无JS错误；桌面1440无溢出。
- 版本：桌面EXE/前端3.4.0，APK **3.4.0(versionCode35)**；Service Worker缓存`quantdesk-shell-v3.4.0`包含v6.css；无后端数据结构变化（schema v7），策略/影子盘/复盘数据保留。
- 截图：50手机卡片第1页、51第2页、52搜索、53动量降序、54 AI表格完整、55桌面工具栏、56 460px全页长截图。

## V3.3.1 — 2026-12-27 · 远程启动器锁冲突修复 + LocalTunnel主备用 + APK兼容头

- 修复用户实测 `start-quantdesk-remote.cmd` 报 `Copy-Item 文件 C:\Users\Public\QuantDesk\QuantDesk.exe 正由另一进程使用`：先停旧QuantDesk/cloudflared/SSH/node隧道实例并等待退出，再带重试复制EXE/cloudflared，之后才启动；实测连续第二次启动成功停止旧PID并更新，无锁冲突。
- 远程隧道链路改为 **Cloudflare Quick Tunnel → LocalTunnel（稳定子域名 `quantdesk-<token前8位>`）→ Serveo SSH** 自动兜底：Cloudflare近期429限流时自动切LocalTunnel；Serveo只能传小响应、会截断 `/api/market`，降为最后兜底。
- 前端所有API/健康检查增加 `bypass-tunnel-reminder: true`，后端CORS允许 `Bypass-Tunnel-Reminder`；解决LocalTunnel下APK WebView跨域fetch被511拦截。实测本地页面模拟APK跨域（Origin对LocalTunnel公网API）：CORS预检/GET均200带`Access-Control-Allow-Origin`；整页加载约9–12秒、25行候选、0 JS错误、复盘2卡正常；`scripts/verify.py --url <公网> --token <口令>`全部PASS。
- 手机错误提示改进：`Failed to fetch`时自动弹服务器连接并说明“旧公网地址已失效（重启后地址变化/电脑远程窗口关闭）”，不再只显示NetworkError；初始化网络失败与401均弹口令/地址修复窗口；更新“已启用访问口令保护”帮助文案，去掉旧“无鉴权”误导；`/api/network`可读取当前 `remote_url.txt`/`remote_provider.txt`。
- APK升级为 **3.3.1 / versionCode34**，覆盖安装即可更新；EXE保持3.3.0但已重新打包（17:30）含CORS头与GZip；当前远程实例可用（真实公网地址以启动窗口/`remote_url.txt`为准，口令 `access_token.txt` 不变；文档中不硬编码地址与口令）。

## V3.3.0 — 2026-12-27 · 公网隧道远程访问 + 访问口令 + 每日复盘/偏差预警/防守模式

### 公网远程（路线A：本机后端+隧道；电脑仍需开机）
- 下载cloudflared 2026.12.2到`.toolchains/cloudflared/`；新增`start-quantdesk-remote.cmd`与`scripts/start_remote.ps1`：复制最新EXE→带口令启动本机后端→启动Cloudflare Quick Tunnel（固定`--protocol http2`，默认QUIC在本机曾失败）→解析公网`https://*.trycloudflare.com`（排除api.trycloudflare.com文档URL）→验证/打印公网地址+随机访问口令→自动打开带token本机地址→监控并自动重连隧道；退出清理子进程和`remote_url.txt`。手机任意网络服务器连接填公网HTTPS+口令。
- 访问口令中间件：设置`QUANTDESK_ACCESS_TOKEN`时所有`/api/*`（OPTIONS预检除外）要求`Authorization: Bearer`或`X-QuantDesk-Token`，`hmac.compare_digest`比较，否则401；CORS允许Authorization/X-QuantDesk-Token；静态壳可公开加载。
- 前端：读取URL `?token=`/localStorage，存后从地址栏移除；`api()`、AI SSE、条件单导出、服务器健康测试统一带口令；服务器对话框新增访问口令输入、公网HTTPS说明；401时自动弹口令输入；`normalizeServerUrl`支持公网HTTPS/HTTP域名默认端口；`/api/network`返回`public_url/auth_required/tunnel`。
- 实测：本机无口令401/错口令401/正确口令200/静态200/CORS预检200；cloudflared HTTP/2注册成功；外部r.jina.ai访问公网`/api/health`返回本后端401（公网路由+口令保护生效）；本机代理fake-IP无法直连trycloudflare TLS，脚本标注“本机边缘自检失败但隧道已注册”，以手机4G/5G实测为准（无真机条件）。
### 每日复盘/实际偏差/防守模式（V3.3核心）
- `quantdesk/review.py`：`POST /api/review/run`先回放最新交易日→生成并持久化每个影子盘复盘；`GET /api/review`最新快照；schema v7新增`review_snapshots`。
- 信号价vs次日实际开盘/收盘：开盘跳空%（≥3%标记）、次日收盘变动%（买入次日收跌≥2%/卖出次日收涨≥2%标记）、有利变动%、涨跌停未成交、应回放未回放、待下一交易日验证；执行回执与实际成交价对照。
- 策略健康：当前/最大回撤vs回测最大回撤（75%黄、≥回测MDD或-35%红）、近20日滚动超额vs同池等权基准（-5pp黄/-10pp红）、连续亏损≥4、近期胜率vs回测、市场状态（等权基准vsMA20/MA60、站上均线比例、20日中位涨幅）；触发+健康分+建议+研究层候选调整（不自动改参数）。
- 防守模式：`POST /api/sim/accounts/{id}/defense`支持normal/half/paused；half新仓预算×0.5；paused跳过新买入并留回执；已有持仓止损/止盈/卖出不变；`params_json`记录模式/原因/时间；界面按钮应用并复盘刷新。当前周日市场risk_on，2账户warming（98/100），主盘6信号待周一验证。
- 前端“策略模拟”新增“每日复盘/偏差预警”标签：市场状态面板、账户状态/健康分、回撤/滚动超额/连亏、触发卡片、建议与研究候选、偏差表、防守按钮；桌面1440与移动390实测无溢出、口令登录→复盘→切half→恢复normal全流程通过。
- 新增`tests/test_v33_review_auth.py`2项（401/200/CORS与复盘跳空/涨停跳过/防守paused/half）；总计30项通过；新增`docs/REMOTE_REVIEW.md`，更新README/CLOUD_DEPLOYMENT。

## V3.2.0 — 2026-12-27 · 同花顺指标策略复刻 / 广泛样本回测 / 前瞻影子模拟盘

### 纠偏理解（依据用户10张同花顺截图）
- 截图是**同花顺AI策略编辑助手/问财策略的指标买卖条件**（VR上穿60、KDJ超买、站上5日均线、ROC超买且获利盘>85%、三天跌幅不到5%、获利盘95%、RSI即将金叉或KDJ J<10、MACD顶背离、WR<15、缩量上涨、主力净流入等），是单票近两年回测，不是固定价格券商条件单，也不是全市场验证。原券商条件单清单保留在交易执行页。
### 新增：策略实验室（策略模拟）
- `quantdesk/indicators.py`：MA/MACD(12,26,9)/RSI6,12,14/KDJ(9,3,3)/VR24/ROC12/WR14/CCI14，以及按日换手率+日内三角分布滚动筹码模型估算获利盘（非同等同花顺专有口径）；资金流按新浪四档日期对齐。
- `quantdesk/strategy_lab.py`：9个截图示例显式化复刻 + 2个改进候选（G双均线趋势、H放量突破+移动止盈）；116只成交额前列非ST A股×520根日K；T日收盘信号→T+1开盘成交、最多5只/每只约20%、100股整数倍、佣金0.03%(最低5元)、卖出印花税0.05%、滑点0.07%、开盘涨跌停不成交；全期/训练期/样本外三窗口；等权每日再平衡基准。
- 结果：示例全期+19.56%~+73.98%但全部跑输基准+104.63%，样本外多数+2.04%~+13.77%低于基准+17.37%；保留G（全期+218.42%、最大回撤-31.59%、样本外+39.26%/回撤-29.52%）与H（全期+261.74%、回撤-31.55%、样本外+47.08%/回撤-27.68%）。淘汰记录、口径、数据限制详见`docs/STRATEGY_RESEARCH.md`。
- SQLite schema v6：`strategy_reports`、`sim_accounts`、`sim_positions`、`sim_trades`、`sim_pending_orders`、`sim_equity`、`sim_signals`。
- API：`GET /api/strategies`、`GET /api/strategies/{id}`、`POST /api/strategies/backtest`；`GET /api/sim`、`POST /api/sim/accounts`、`GET /api/sim/accounts/{id}`、`POST /api/sim/accounts/{id}/run`。
- `quantdesk/simulation.py`：T日收盘信号→次日开盘仿真成交、先卖后买、T+1、涨跌停不可成交、仓位满/资金不足跳过并留回执；若多日未运行，下次按交易日逐日回放补记；幂等重跑。
- 已开2个影子盘（各¥100,000虚拟资金）：主模拟盘H（6条周五收盘待买信号，周一开盘前5只成交/第6只满仓跳过）、对照盘G（等待金叉）。
- 新增前端第6导航“策略模拟”：策略库卡/示例对比表→策略详情（同花顺口令复制、量化定义、三窗口指标、Canvas净值曲线vs基准、交易明细）→模拟交易（账户切换、待成交信号/跳过回执、虚拟持仓、净值、成交流水、再开10万虚拟盘）→同花顺使用/边界/淘汰记录指南；桌面与390px移动端实测无横向溢出。
- `scripts/run_backtests.py`一键重算回测/建默认模拟盘；新增`tests/test_v32_strategy_sim.py`（指标范围、次日开盘/费用/无偷价、影子盘T+1回放/幂等）。
### 云部署评估（未擅自开通）
- 只读查看用户Supabase（Free组织0项目）；未创建项目/PAT、未改账号。新增`docs/CLOUD_DEPLOYMENT.md`：Supabase Free不能原样跑Python FastAPI；Edge Functions仅TS/Deno(2s CPU/150s墙钟)、Free项目7天低活动可能暂停；SQLite不宜放Serverless；Firebase Spark Functions需Blaze。建议云主机跑完整版（Railway/Fly，公网前必须加鉴权）或经用户授权做Supabase轻量云端版（策略报告/影子盘/定时规则TS重写）。
- 手机`normalizeServerUrl`支持公网HTTPS/HTTP域名（默认端口）；CORS白名单含Capacitor壳来源；APK/EXE待本版重建。
### 同花顺模拟赛边界
- 复查旧B站视频：仅行情/预警/模拟账户零成交，明确不自动买入，无模拟赛自动下单接口。同花顺模拟赛无个人公开自动交易API，服务协议禁止未授权第三方接入；问财SkillHub官方“模拟炒股”Skill为独立虚拟户非模拟赛。QuantDesk不保存/不代登录同花顺、不自动点击下单；提供口令复制+人工对照影子盘。

## V3.1.0 — 2026-12-26 · 券商原生条件单 / 手机APK / 桌面EXE / AI重叠修复 / cmd修复

### 新增：券商条件单工作台（零QMT门槛）
- 新增 `quantdesk/conditional_orders.py`、SQLite `conditional_rules`（schema v5）、`/api/conditional*` 五个端点。
- 每只A股入选候选生成3条：低吸买入（区间）+止损卖出+目标止盈（全仓），当前2只共6条；含逐项填写步骤、风控备注、替代方案、有效期、券商常见功能名；可复制单条/整股/全部、导出TXT/CSV。
- 本地状态机 `draft→armed→triggered`/`canceled`/`expired`/重置；`conditional.generated`/`conditional.status`入SHA-256审计；同一快照强制重生成保留确认状态；新快照新批次；空计划拒绝编造规则。
- 交易执行页默认进入券商条件单；QMT/真实人工账本移为“进阶”标签。
### AI策略中枢文字重叠修复
- 根因：`.ai-thread`固定高度flex列，窄屏/单列/手机端消息被压缩导致文字重叠；修复 `flex:0 0 auto; min-height:max-content`、内层取消固定高度、滚动容器显式高度档；1920/1440/1366/1280/1024/390验证overlap=0。
- Service Worker静态资源改network-first，缓存版本`v3.1.0`；旧缓存不再卡住UI修复。
### 启动器修复
- `start-quantdesk.cmd`从UTF-8/LF/中文改为纯ASCII+CRLF；修复双击乱码/`CMD_EXIT=1`；优先启动打包EXE，回退源码；新增`start-quantdesk-lan.cmd`；`cmd /c`与服务健康实测通过。
### 手机端与桌面打包
- Capacitor 7.6.11 Android工程（`mobile/`），包名`cn.quantdesk.mobile`，应用名「量策 QuantDesk」，版本3.1.0(31)，minSdk23/targetSdk35，品牌图标；构建`dist/QuantDesk-Mobile-Android.apk`（约4MB，debug签名）。
- 前端支持`API_BASE`/`?server=`/localStorage服务器地址；首次原生启动弹出服务器连接向导；FastAPI CORS只允许localhost/127.0.0.1/capacitor壳来源；`/api/network`显示局域网地址；`--lan`/`start-quantdesk-lan.cmd`启动局域网模式。
- PyInstaller 6.22 onefile打包`dist/QuantDesk.exe`（约80MB，控制台+图标+种子数据25MB）；`--lan`、`--no-browser`、`--data-dir`；首次释放种子到exe旁`data/quant`；因PyInstaller onefile在中文exe路径解压失败，启动器自动复制/更新到ASCII目录`C:\Users\Public\QuantDesk\QuantDesk.exe`后启动；实测health3.1.0/schema5/条件单6/会话5正常。
### 文档与测试
- 新增 `docs/CONDITIONAL_ORDERS.md`、`docs/MOBILE_APP.md`；更新README/ARCHITECTURE/MOBILE_ROADMAP；新增`tests/test_v31_conditional.py`（3项）；总计25项通过。

## V3.0.0 — 2026-12-26 · 企业级实盘网关 / 深研因子扩展 / 沪深A股+场内基金

### 新因子（A股深研）
- 新增 **大单/超大单/主力20日正净流入额加权平均成本、平均获利%、平均每股浮盈、估算合计浮盈（万元）、日均流入/流出与均额比、60日窗口**；独立 `smart_money_score` 纳入综合分10%。
- 综合分权重改为：基础六因子50% + 技术15% + 订单流15% + 大单成本/获利10% + 筹码5% + 情绪5%。
- 因子实验室新增“大单成本 / 平均获利”榜；个股详情新增大单盈利结构面板；AI上下文和追问可使用这些数值；快照/研究记录/导出保留新指标。

### 标的范围
- 沪深交易所人民币品种：沪深A股 + 场内ETF/LOF/REITs/封闭基金；排除北交所、B股、港股通、可转债。
- 全量：5,225 A股 + 2,221 场内基金 = 7,446；搜索/详情/榜单覆盖；新增基金独立五因子+技术/盘口/成本热力模型与精选20；不与A股混排。
- 基金并行批量抓取（80只/批，8并发），冷启动并行；盘后K线缓存复用，热刷新约17s。

### AI策略中枢
- 新增 `/api/ai/chat` SSE流式追问与 `/api/ai/conversation`；真实DeepSeek流式首token约0.95s，总响应约4s。
- SQLite `ai_conversations`/`ai_messages` 多轮记忆；追问不再覆盖/丢失基础报告；前端气泡线程、流式光标、表格渲染、错误重试提示、自动滚动；AI输入支持1500字。
- 系统提示明确区分A股/基金模型，要求引用大单成本/浮盈并标注模型估算边界。

### 账户中心（真实优先）
- 安装 `xtquant 250807.1.2`；新增真实QMT适配器 `broker_qmt.py`、真实同步/对账/下单/撤单 `broker_service.py`。
- 新增SQLite镜像表：`broker_account_snapshots / broker_positions / broker_orders / broker_trades / broker_connections`。
- 真实资产/持仓/委托/成交/资金写入SQLite；真实限价委托发往QMT，成交只认券商回报，撤单需券商确认；外部QMT委托同步显示；账户页连接向导/失败诊断。
- **下线生产模拟入口**：默认不创建paper账户；`/api/paper`返回410；`accounts.account_type`新schema为paper(测试)/manual_live/qmt_real。真实人工账本仍支持真实成交回填与待办规则。
- QMT真实自动发单尚未启用（需真实终端联调验证）；当前手动真实委托+同步可用，自动规则只对真实人工待办生效。

### 工程/交付
- DB schema v4（含AI会话与券商镜像）；真实审计链；QMT同步失败不写虚构数据。
- 项目规范：`pyproject.toml`、`requirements-dev.txt`、`scripts/verify.py`、`docs/ARCHITECTURE.md`、`docs/FACTOR_LIBRARY.md`、`docs/BROKER_QMT.md`、`docs/MOBILE_ROADMAP.md`。
- PWA移动基础：manifest、service worker（API不缓存）、192/512图标；移动端390px实测。
- 测试：22 passed（V2/V2.1/V3），含大单成本获利公式、基金模型、SSE会话、QMT映射/下单/成交/撤单。

### 移除/弃用
- 删除旧`quantdesk/paper.py`与`/api/paper/trades`等旧接口；`/api/paper`410。
- 默认模拟主账户与V2.1验收账户均已从生产DB清除。

## V2.1.0 — 2026-12-26
- 深研因子：订单流/五档、四档历史、分钟热力、主力成本/筹码、公告/媒体/研报情绪、涨跌停微观情绪。
- SQLite WAL、PaperBroker自动交易、实盘人工确认账本、审计链、AI策略官。

## V2.0.0
- 全A六因子选股、AI策略官、模拟交易、响应式终端。
