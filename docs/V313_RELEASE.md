# QuantDesk V3.13.0 — 抓板 Top20 快照观察 · 短线组合研究结论 · 只读研究端点

> 版本：**V3.13.0 / Android versionCode 50 / SQLite schema 14（无新迁移）**。
> 发布时间：2026-12-31 晚。Android 继续使用同一 release 证书（`CN=QuantDesk`，SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`）。
> 研究：[V313_SHORT_TERM_RESEARCH.md](V313_SHORT_TERM_RESEARCH.md)；抓板 ML：[report](../build/research_v312/limitup_ml/report.md)；组合：[C2+R1j](../build/research_v312/combine/report.md)、[C2+ML](../build/research_v312/ml_combine/report.md)；上一版：[V312_RELEASE.md](V312_RELEASE.md)。

## 1. 本轮新增

1. **抓板 Top20 快照观察（新增产品能力，仅观察）**：
   - 新增 `quantdesk/limitup_watch.py`、`quantdesk/limitup_watch_model.py`：纯 Python 部署 `snapshot_logit_S0`（12 个 T 日收盘快照特征：price、change_pct、turnover_rate、volume_ratio、zdf_d5/d10/d20/d60、amplitude、float_cap_yi、turnover_yi、is_dual），不依赖 L2/竞价/全历史，不调用外部服务。
   - 市场刷新时基于生产 `market_cache.universe` 计算并写入 `cache["limitup_watch"]`；`build_market_payload` 返回该字段，旧缓存由 payload 回退即时计算（V3.13 部署后生产缓存仍为 2026-12-31 15:09:48 快照，因此当前由回退路径产出，下一次刷新写入缓存）。
   - 过滤：`asset_class=stock`、主板/创业板/科创板、`eligible=true`、非 ST/退市、T 日非涨停、`zdf_d60`/价格/成交额存在；缺失可选值按训练中位数填充。输出 Top20（排名、名称/代码/板块、模型分、涨幅、换手、5/10/20/60 日涨幅、振幅、成交额、流通市值、标签）、候选数、`auto_order=false`、证据与警告。
   - 短线强势页“涨停·首板观察”新增“抓板 Top20 观察（模型）”面板：展示研究 OOS Top5/Top20 命中、全 A 代理命中、可执行组合负结果，标注“模型分未校准”、`只做观察，不自动下单、不进入计划`，点击行进入个股详情。未新增任何计划/委托入口。
   - 当前生产快照：2026-12-31 收盘，候选 **1,265** 只、Top20 已生成。前五为峨眉山Ａ、秦川机床、电科网安、榕基软件、安妮股份（**模型观察名单，不是买入推荐，不保证次日涨停**）。模型 Top20 OOS 命中 9.664%（基数 1.567%，lift 6.168x）；生产类似池代理 9.391%（基数 1.624%，lift 5.781x）。当前分数 24%~47% 是外推极值，不能当日涨停概率使用。
   - **只做命中率/相对强弱观察**：快照模型可执行组合 OOS 为负（logit S0 Top5 10 万 -21.43%/MDD -45.19%；LightGBM 快照 Top5 -23.16%/-54.39%）；不进入 paper PnL、不进入计划、不自动下单。
2. **短线研究结论落地**（详见 [V313_SHORT_TERM_RESEARCH.md](V313_SHORT_TERM_RESEARCH.md)）：
   - 全特征抓板 ML（165 特征 LightGBM）OOS 排序有效：Top5 命中 12.353%、Top20 9.853%（base 1.567%）；Top5 gap7 10 万 OOS +124.94%/MDD -34.76%，但验证期 +1.16%、walk-forward 降至 +25.02%/-40.90%、1 万训练 -48.74%。**仅高风险研究/10 万 paper，不上实盘、不用 1 万**。
   - **C2 仍是风险调整后最佳主 paper 候选**；C2+R1j 四个预注册组合 OOS +89.65%~+109.49%，但 MDD -16.30%~-20.08%、H2 掉队、bootstrap P(Sharpe>C2) 仅 0.26~0.29，不替换 C2。
   - **3C2+2ML（C2 优先、C2 并发≤3、ML 并发≤2）**为 10 万进攻型 paper 候选：OOS +173.32%/MDD -22.19%/Sharpe 2.81；但 Sharpe 低于 C2 3.18、回撤约为 2 倍、bootstrap P(Sharpe>C2)=35.4%、2024 -8.54%，且槽位用 OOS 选择，**不是干净 OOS**；1 万只保留 C2，不推荐组合。
3. **开放接口新增只读研究端点**：`GET /api/bridge/v1/research/high-board`（read scope，返回 C2 热度、计划、前瞻 paper 汇总与证据/风险，`auto_order=false`）。外部 API 仍默认关闭；默认公网请求返回 403。文档见 [OPEN_API_QMT.md](OPEN_API_QMT.md)。
4. **文档与测试**：新增研究文档与发布文档；README/CHANGELOG/MOBILE_APP/APP_UPDATES/SECURITY/使用说明同步。新增 `tests/test_v313_limitup_watch.py`；服务刷新/payload、OpenAPI 默认关闭与只读路径测试扩展。QMT 真机验收按用户要求暂缓，本轮未改 QMT 执行链路、未做真机下单。
5. **版本**：3.13.0 / Android versionCode 50 / schema 14。前端 `index.html`、`app.js?v=3.13.0`、`v13.css?v=3.13.0`、SW `quantdesk-shell-v3.13.0`、admin `admin.js?v=3.13.0` 已统一。

## 2. 验证

| 项目 | 结果 |
|---|---|
| pytest 全套 | **201 collected / 201 passed**，exit 0（`D:\Temp\v313-full-pytest.log`） |
| 新增/相关测试 | `test_v313_limitup_watch.py`（3）、`test_v311_high_board.py`、`test_v38_backend.py`（含 refresh/payload 断言）、`test_v310_open_bridge.py` 合跑 **50 passed** |
| 快照模型一致性 | 纯 Python 打分器 vs pandas/numpy 概率最大误差 1.67e-16；生产 2026-12-31 快照 1,265 只候选、Top20 与参考 `snapshot_scorer.py` **顺序一致、分数差异 0** |
| `node --check terminal/app.js` | 通过 |
| 390px UI 冒烟（隔离端口 8791） | **7/7**：面板渲染、20 行/Top1、命中统计与负结果、未校准/不自动下单声明、无横向溢出、无 JS 错误、点击行打开个股详情（`D:\Temp\v313_limitup_watch_ui.json`、`v313_limitup_watch_header.png`） |
| 打包 EXE 隔离启动（8792） | V3.13.0/schema14；根页 V3.13.0、`app.js?v=3.13.0`；登录后 `/api/market?lite=1` 返回 `limitup_watch`：1,265 候选、Top20、`auto_order=false`、字段 `model_score`、无 `prob_limit_next`（验证旧缓存回退）；打包 EXE 下浏览器 UI **5/5**（3.13 标题/asset、面板 20 行/Top1、统计与风险、390px 无溢出无 JS 错误、点击行开详情；`D:\Temp\v313_packaged_ui.json`） |
| 签名 | APK `apksigner` 校验通过，证书 SHA-256 `acb56644…fa3b1b` |

## 3. 产物

| 项目 | 值 |
|---|---|
| 版本 | **3.13.0 / Android versionCode 50 / schema 14** |
| 签名 | 同 release keystore，`CN=QuantDesk`，证书 SHA-256 `acb56644…fa3b1b` |
| APK | `dist/QuantDesk-Mobile-Android.apk`；**3,434,955 字节（3.28 MB）**；SHA-256 `ef810c77ad841595074c20d1840784efedef68e481861bdfc2e8e85f0b28c756` |
| EXE | `dist/QuantDesk.exe`；**87,246,458 字节（83.20 MB）**；SHA-256 `277c9b7695916bbf157730f1ded05a289b4dd8e6a0bc73815a7701a7bc4a9524` |
| 更新清单 | 生产 `updates/latest.json`：3.13.0 / 50 / 同 APK 哈希；`QuantDesk-3.13.0.apk` 已发布 |
| 前端缓存 | `app.js?v=3.13.0` / `v13.css?v=3.13.0` / SW `quantdesk-shell-v3.13.0` |
| 升级前 DB 备份 | `build/release_v313/quantdesk_pre_v313_backup.db`；119,541,760 字节；SHA-256 `ad771f89d148d234d67882063f34708ffd9e17ac023ed7eaf019b6b7677d5500` |
| 使用说明 | `dist/使用说明.txt` 已更新 V3.13.0 更新项与升级路径 |

**升级**：已安装 release 3.9.5/3.9.6/3.10.0/3.11.0/3.12.0（45/46/47/48/49）可直接应用内更新到 3.13.0；debug ≤44 仍需卸载后手动安装一次；schema 14 无迁移。

## 4. 生产部署与公网核验（2026-12-31 21:57~22:00 左右）

- 本机/公网 `/api/health` = **3.13.0 / schema 14**、`market_loaded=true`、行情时间 2026-12-31T15:09:48+08:00；QMT `terminal_detected=false`、`real_broker_connected=false`。
- 公网根页 V3.13.0、`app.js?v=3.13.0`、`v13.css?v=3.13.0`；SW `quantdesk-shell-v3.13.0` 已生效。
- 公网 APK 下载：**3,434,955 字节**，SHA-256 `ef810c77…28c756`，与本地构建一致。
- 更新接口：vc=44 → `migration_required=true`/`update_available=false`；vc=49 → `update_available=true` 最新 3.13.0/50；vc=50 → 当前版本无更新。
- 开放接口：启动日志 `external_api=False trading_env=False process_trading=False`；`api_keys/bridge_settings/bridge_accounts/bridge_idempotency/api_audit` 均 0；公网 `GET /api/bridge/v1/research/high-board` 返回 **403**（默认关闭）。只读端点的路径/scope/`auto_order=false` 由测试覆盖（`test_high_board_research_feed_is_read_only`）。
- 数据库计数（升级后）：`users=5`、`user_sessions=10`、`accounts=1`、`strategy_reports=14`、`factor_snapshots=10,019`、`signals=1,945`、`fund_flow_daily=52,069`；无 schema 迁移。
- 高标状态保持：`high_board_state.json` signal_date 2026-12-31、热度 k=16/60、plans=0、paper_trades=0（无新增计划/记录）。
- 生产后端日志无异常，仅见健康检查/页面/更新/默认关闭 403 请求；隧道 PID 39524 未重启，公网地址不变。

## 5. 边界

- 抓板 Top20 是**模型输出观察名单**，不是买入建议、不保证涨停/收益、不自动下单；当前分数未校准，日度波动大（OOS 有 48 天 Top20 全未命中，单日命中 0~9 个）；指标来自 800 只存续样本训练与全 A 代理验证，迁移到实盘未验证。
- 全特征 ML、C2、C2+R1j、3C2+2ML 均为历史研究/paper，不是实盘许可；C2 严格多重检验未过、2024 为负；3+2 与 no_ebb 使用 OOS 诊断/槽位选择，不能冒充干净 OOS。
- QMT 真机下单/撤单/部成/费用仍未验收；用户已要求暂缓真机接入，本轮不改变开放接口默认关闭与交易门控。
- A 股 T+1、涨跌停/停牌、一字板、整手和最低佣金规则使“命中率”不等于“可成交收益”；1 万账户尤其受限。所有策略在扩大资金或自动化前必须重新验证。
