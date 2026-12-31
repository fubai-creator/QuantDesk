# QuantDesk V3.10.0 — 多源因子研究 · 资金流时效 · 研究门派/游资量化 · 高分池前瞻修复 · QMT 开放接口（默认关闭）

> 版本：**V3.10.0 / Android versionCode 47 / SQLite schema 14（13→14 自动迁移）**。
> 发布时间：2026-12-31 晚。Android 继续使用 V3.9.5 启用的同一 release 证书（`CN=QuantDesk`，证书 SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`）。
> 完整研究、无效结论、数据缺口与复现索引见 [V310_RESEARCH.md](V310_RESEARCH.md)；开放接口见 [OPEN_API_QMT.md](OPEN_API_QMT.md)，风险声明见 [RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)。

## 1. 本轮要求与诚实回答

用户要求：① 选股仍差、高分次日跌，且观察到股价与特大单资金流关系大但信息滞后；② 蒸馏巴菲特/西蒙斯等投资门派与 B 站游资“乌江望月”打法；③ 反复回测、样本外验证、模拟盘评估，追求短期高收益；④ 后续对接 QMT 后对有条件的用户开放券商自动化执行接口，软件只做中间执行，须声明风险、不承担责任；⑤ 不降低标准，最终价值是盈利能力。

**诚实回答**：

- **没有找到扣费后、跨训练/样本外/多 regime 的稳健可交易 alpha**。没有为“通过”而降低标准，也没有把 4 天 live、幸存者偏差样本或少样本回测包装成盈利能力。高分池更多是“高动量/高换手/偏高 beta 趋势篮子”，不是次日上涨预测。
- 本轮真正落地的是：**统计完整性修复、可执行/可实现口径、执行护栏、资金流 as-of 与滞后透明、大师/游资真实检验、风险声明与默认安全的开放接口**。
- 软件只做研究与执行中介：不提供投资建议、不代客理财、不保证收益/成交/撤单、不对交易决策与损失承担责任（不排除法定责任）；所有研究/策略/Open API 使用后果由用户自行承担。
- **没有真实 QMT 终端/资金账号联调**；所有 QMT/开放接口验证均用 FakeQmtClient 与临时 SQLite，未发真实订单。

## 2. 交付内容

### 2.1 研究结论与产品化

1. **高分池前瞻修复（P0）**：修复 12-31 旧缓存仅 1/60 覆盖却把奇安信-U 单只 +18.68% 当整日的问题。`signal_review.py` `HIGH_SCORE_VERSION="1.2"`；覆盖 <80% 标 `partial` 并剔除；partial/pending 缓存 600 秒后强制重试；worker 检查版本/as_of/partial/pending_data/pending 信号；K 线 8 线程并发。修复后 12-31 为 60/60，4 个完整入场日/240 个事件（T+1 +1.20%、相对 800 等权 +0.30pp、t=0.44；T+2 最早可实现毛 +1.90%、10 万净 +1.60%、1 万净 +1.30%）。12-31 14:59 快照对应 **2027-01-04**。
2. **可执行/可实现面板**：新增可执行子集/action_score Top5、原始综合分 Top5 对照、T+2 净（10 万 0.30%、1 万 0.60%）、Rank IC（原始/可执行）、execution_ok 占比/覆盖率；partial 日单列；界面/脚注明示 T+1 开→收不可当日卖、样本不足。12-31 当前池 60 只中 34 只不可执行，原始综合分 Top5 有 3 只不可执行。
3. **交易日历**：新增 `quantdesk/trading_calendar.py`，12-31 盘后入场 2027-01-04；修复 `next_session` 落在 2027-01-01 的问题。
4. **资金流时效透明**：`deep.get_flow_history` 按新浪字段解析并填充 close/change_pct/净占比；新增 `flow_date/flow_info_date/flow_lag_sessions/flow_is_stale`；深研显示“多档资金截至 X、落后 N 个交易日、不可当当日超大单；以腾讯当日主力/实时盘口为主”。研究覆盖 1,022 只/120 日与 DB 430 只/123 日：主口径 L0 无稳健预测力（T+1 收→T+2 收 IC −0.012，tNW −0.81）；L1 正 IC 为符号翻转，不是衰减有效；`super_large_share` 负向与 `main_accel` 弱正向仅探索，扣费/多重检验后不能上线。**未修复审计缺口**：15:09 快照 `order_flow_score` 约 56% 权重仍来自 T-1 新浪四档；`factor_snapshots.deep_json` 未保存 `flow_date`；数据库最后快照 14:59:41、`market_cache` 15:09:48，收盘最终快照未落库；`main_net_5d_rate_pct` 用“当日成交额×5”作 5 日分母。详见 V310_RESEARCH §3.2 第 6 条。
5. **大师门派**：5 派 43 因子、17 个月（780 只有效股票）月度/T+1 开盘/扣费检验；无稳健正 alpha（12-1 动量 IC −0.0301、趋势模板扣费后 ≈ 等权、低波只降回撤、分析师 EY 弱且覆盖少）；全部 `auto_live_allowed=false`，仅 paper 候选。
6. **游资视频拆解与量化**：`BV1VDUhzJEEw`（上山打老股，2026-12-18，34m30s）；ASR 541 段/120 帧 OCR/79 证据帧；所谓“亿级”为含融资总资产（12-16 总资产 1.03195 亿、净资产 8539.47 万）；审计红旗与 12 假设均入报告。量化 105 规则 × 15 收益标签 × 7 区间 = **3,135** 个检验，正向候选 **0**；`tb_all` 10 万 OOS +81.08% 但训练 −21.65%；`tb_hot` 训练 +3.93%/OOS +32.74% 但 OOS 前 5 日贡献 76.1%、日度 t<2、BH 不显著，仅可影子盘。只保留排除/风险护栏（G1 高开>7% 不追；G2 首板流通市值≥300 亿不接力；G3 样本最高连板≥4 时首板不接力，待真实全市场涨停池复核）与 OOS-only 观察名单；全部不自动实盘。
7. **研究门派进策略库**：`quantdesk/research_playbooks.py`（由 `build/research_v310/build_playbooks.py` 生成）+ `GET /api/research/playbooks` + `/api/strategies` 的 `research_playbooks`；策略库展示 5 派、paper 候选、本地实证、forward findings、游资视频、游资量化护栏/观察名单/OOS 证据。修复 `S.labData.researchPlaybooks` 映射（此前 `research_playbooks` 未映射导致研究门派卡片不显示）。
8. **QMT 开放接口**：`quantdesk/open_bridge.py`、schema 14 五表、`/api/bridge/v1/*`（API Key，read/trade scope）、管理 `/api/bridge/*`（登录会话）、管理员 `/api/admin/bridge/*`；默认 `QUANTDESK_OPEN_BRIDGE=0`、`QUANTDESK_BRIDGE_TRADING=0`；五层门控、默认限额单笔 ¥10,000/日 10 笔/日 ¥50,000/单票 25%、幂等/ dry-run/限流/IP 白名单/审计/脱敏。交易页新增“开放接口”页（风险确认、个人开关、Key、绑定状态、QMT 本机只读环境摘要、管理员全局熔断、示例与审计）。
9. **风险声明**：[RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)（`2026-12-31-v1`）；启用前需用户显式确认并记录审计。**停用开关不会自动撤销已有券商委托**。

### 2.2 未做/边界

- 仍只有 **4 个完整入场日/240 个高分事件**；不足以证明长期选股能力。12-31 为普涨日。
- 无 Level-2/逐笔/竞价/盘口历史；无 PIT 财务、历史估值/行业、ST/退市/IPO/停复牌日历；资金流仅 117 个完整日且 430 只（新抓 1,022 只/120 日）；东财全量对照被限流，三家口径未完整对齐；所有实时探测为盘后，未验证盘中/竞价延迟。
- 无真实 QMT 终端/账户联调：真实连接、下单、撤单、部成/废单、回报时延、资金冻结、费用均未实测；`/signals/latest` 仅返回本人 `rule_trade_plans`；限流/订单锁为单进程内存级；幂等 `in_progress` 异常中断后重放 409、不自动重试。
- 前端 UI 验证仅 Edge headless Chromium 390×844（另有 736px 截图）；未测 Android WebView/真机/iOS/Safari；退出/会话过期清理明文 Key 的浏览器触发路径未单独断言；未执行任何外部 v1 交易接口；`bound_accounts` 非空账户卡片只做字段级复核。
- 策略/研究全部不构成收益承诺；大师/游资全部不自动实盘；不保证盈利。

## 3. 测试与验证

| 项目 | 结果 |
|---|---|
| pytest 全套 | **177 passed**（exit 0；`D:\Tmp\v310-full-pytest-3.log`；含 `test_v310_open_bridge.py` 17 项、`test_v310_research_playbooks.py`、`test_v310_flow_parse.py`、`test_v310_trading_calendar.py`、前瞻/隔离/版本/更新契约） |
| node 静态检查 | `node --check terminal/app.js`、`admin.js` 通过 |
| 开放接口后端 | FakeQmtClient + 临时 DB；schema 14 迁移、默认关闭、五层门控、Key 哈希/一次性明文、限流、幂等、dry_run、脱敏、审计、管理员绑定等 17 项测试通过 |
| Bridge UI（工程师） | Phase A 34/35（唯一失败为测试脚本截断审计文本，页面与 API 正常；A2 19/19 重验通过）；A2 19/19（审计/错误态/别名/普通成员）；Phase B 12/12（env 全开 effective=true 展示）；回归+XSS 11/11；最终复核 4/4。覆盖 390px 无横向溢出、无 JS 错误、风险确认/个人开关/Key 创建·轮换·吊销/管理员熔断/审计转义/XSS |
| Bridge UI（lead 复跑） | 最终复核 4/4 通过（`D:\Temp\bridge_ui_finalcheck.json`） |
| 研究门派 UI（lead） | 3/3 通过：研究门派 + 游资量化卡片（105 规则/3,135 检验、G1 护栏/W1 观察名单）正常渲染，390px 页面无横向溢出、无 JS 错误（`D:\Temp\v310_research_ui_smoke.json`） |
| EXE 临时启动 | 构建产物在临时端口 8793/临时数据目录启动：`/api/health`=3.10.0/schema 14、根页 V3.10.0 + `app.js?v=3.10.0`；随后停止 |
| 生产升级后 | 见第 5 节：schema 14、前瞻缓存 1.2 重建为 240/180/4 日/待 2027-01-04、开放接口默认关闭 |

## 4. 版本与产物

| 项目 | 值 |
|---|---|
| 应用版本 | **3.10.0** |
| Android versionCode | **47** |
| SQLite schema | **14（13→14 自动迁移，新增 5 表；旧数据保留）** |
| 签名 | 同 V3.9.5 release keystore，`CN=QuantDesk`，证书 SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b` |
| APK | `dist/QuantDesk-Mobile-Android.apk`；**3,431,356 字节（3.27MB）**；SHA-256 `5e872ce402249689a692b3a1f7e037ed002bb1256c07481fdcb37da7ae180093` |
| EXE | `dist/QuantDesk.exe`；**87,187,479 字节（83.15MB）**；SHA-256 `ef13c362c2ea802271ddbc9a0c5a6e141a66666f31c96bb057175d33b6412b4f` |
| 更新清单 | `updates/latest.json`：3.10.0 / 47 / 同 APK 哈希；生产 `C:\Users\Public\QuantDesk\data\quant\updates\` |
| 前端缓存版本 | `app.js?v=3.10.0` / `v13.css?v=3.10.0` / `admin.js?v=3.10.0` / SW `quantdesk-shell-v3.10.0` |
| 生产 DB 备份（升级前） | `build/release_v310/quantdesk_pre_v310_backup.db`；119,484,416 字节（V3.9.6/schema 13） |

**升级路径**：已安装 release 3.9.5/3.9.6（versionCode 45/46）可直接应用内更新到 3.10.0；debug 旧版（≤44）仍不会收到可安装包，需卸载后手动安装一次（服务端账号/数据保留）。3.10.0 启动时自动把 schema 13 迁移到 14；迁移前已做 DB 备份。

**回滚提示**：若必须回退，需同时还原 `C:\Users\Public\QuantDesk\QuantDesk.exe`（从 git tag `v3.9.6` 重建）与升级前 DB 备份；只回退 EXE 会因 schema 14 与旧代码不匹配而不安全。回滚会丢失升级后的新业务写入，请先另行备份当前 DB。云隧道无需改动。

## 5. 生产部署与公网核验

### 5.1 部署动作

- 备份生产 DB 到 `build/release_v310/quantdesk_pre_v310_backup.db`（119,484,416 字节，SQLite Online Backup API）。
- 执行 `scripts\update_backend.ps1 -NoToken`：替换 `C:\Users\Public\QuantDesk\QuantDesk.exe`，未触碰 cloudflared（PID 39524，`https://quantai.dpdns.org` 不变）；健康检查通过后重启看门狗。
- 发布 APK 到生产更新目录并生成 `latest.json`（`publish_apk_update.ps1`，3.10.0/47）。
- 未开启任何开放接口环境变量；未创建 API Key；未绑定 QMT 账户；未做风险确认。

### 5.2 部署后核验（2026-12-31 20:19–20:23 左右）

| 项目 | 结果 |
|---|---|
| 本机 `/api/health` | **3.10.0 / schema 14 / market_loaded=True / qmt.installed=True** |
| 公网 `/api/health` | **3.10.0 / schema 14** |
| 数据库迁移 | schema_version 14；旧表保持 `users=5 / user_sessions=10 / accounts=1 / strategy_reports=14 / factor_snapshots=10,019 / signals=1,945 / fund_flow_daily=52,069`；新增 `api_keys=0 / bridge_settings=0 / bridge_accounts=0 / bridge_idempotency=0 / api_audit=0` |
| 前瞻缓存重建 | `forward_check_cache.json` 于 **20:19:07** 由 worker 刷新；`high_score.version=1.2`、`as_of=2026-12-31`、`evaluated_t1=240`、`evaluated_t2=180`、`entry_days=4`、`execution_ok_events=107`、`blocked_events=133`、`pending_entry_days=["2027-01-04"]`；`by_entry_date` 中 12-28/29/30/31 各 60 只且 `status=settled`，无 partial |
| 开放接口默认值 | `GET /api/bridge/v1/health`：`enabled=False`、`trading.available=False`、`env_enabled=False`、`globally_enabled=True`（管理员不熔断）；生产无 Key/绑定/确认记录 |
| 更新接口（本机） | vc=44 → `update_available=false, migration_required=true`；vc=45/46 → `update_available=true`（latest 3.10.0/47）；vc=47 → current |
| 更新接口（公网 vc=46） | `update_available=true`；latest 3.10.0/47，size 3,431,356 |
| 公网根页 | 200；含 V3.10.0、`app.js?v=3.10.0`、开放接口 tab |
| 公网 SW | 200；`quantdesk-shell-v3.10.0`、`app.js?v=3.10.0` |
| 公网 APK 下载 | 3,431,356 字节；SHA-256 `5e872ce4…180093`，与本地/清单一致 |
| 公网开放接口 | `/api/bridge/v1/health` 200 且 `enabled=false, trading.available=false` |

### 5.3 未能在生产直接验证的部分

- 生产账号登录后的复盘/研究门派页面未直接用生产凭据点击验证（生产凭据不在此暴露）；已用临时数据目录的浏览器验证研究门派 UI、真实 API 响应与本机/公网健康/更新/缓存核验。
- 真实 QMT 联调与真实券商委托均未做；生产没有开启开放接口。
- 手机真机未测；APK 为 release 签名且构建脚本已校验证书。

## 6. 关联文档

- 研究/证据/无效结论/数据缺口：[V310_RESEARCH.md](V310_RESEARCH.md)
- 开放接口字段、curl、启用步骤、验收清单：[OPEN_API_QMT.md](OPEN_API_QMT.md)
- 风险免责声明（版本 `2026-12-31-v1`）：[RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)
- QMT 边界：[BROKER_QMT.md](BROKER_QMT.md)；安全模型：[SECURITY.md](SECURITY.md)；账号/管理员：[ACCOUNTS_AND_ADMIN.md](ACCOUNTS_AND_ADMIN.md)；App 更新：[APP_UPDATES.md](APP_UPDATES.md)
- 交付说明：[MOBILE_APP.md](MOBILE_APP.md)；根说明：[README.md](../README.md)；变更日志：[CHANGELOG.md](../CHANGELOG.md)；`dist/使用说明.txt`
- 原始研究（大文件不纳入 Git）：`build/research_v310/{strategy,masters,youzi,youzi_quant,lag,forward_verify}`

> 本发布说明记录的是 2026-12-31 部署时点；后续版本请以新的 release 文档为准。
