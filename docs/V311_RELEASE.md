# QuantDesk V3.11.0 — 高标极热 C2 paper 候选 · 真实 QMT 中间人链路与验收

> 版本：**V3.11.0 / Android versionCode 48 / SQLite schema 14（无新迁移）**。
> 发布时间：2026-12-31 晚。Android 继续使用 V3.9.5 启用的同一 release 证书（`CN=QuantDesk`，证书 SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`）。
> 研究证据见 [V311_PROFIT_RESEARCH.md](V311_PROFIT_RESEARCH.md)；QMT 真机验收见 [QMT_REAL_ACCEPTANCE.md](QMT_REAL_ACCEPTANCE.md)；上一版见 [V310_RELEASE.md](V310_RELEASE.md)。

## 1. 本轮重点与诚实回答

用户要求：继续提高短期盈利能力，不要只反复说“不能保证”；同时把 QMT 做成真正的中间人接口（用户自行开户/验资/程序化报备，QuantDesk 只转发限价委托并做风控/声明），不能拿模拟测试当作真实交付。

**这轮交付**：

- **找到并落地一个高风险 paper 主候选 C2**：高标极热 `W1_k54` + 卡位新龙头 `W2`，T+1 开盘买、最早 T+2 收盘卖、5 仓×20%。10 万训练 +14.71%、2026 OOS +82.71%（回撤 -11.11%、Sharpe 3.17、去最好 5 日 +43.54%）；1 万训练 +8.00%、OOS +49.37%（回撤 -4.62%、去最好 5 日 +27.54%）；OOS H1/H2 均正、12 个月全部为正。**但严格多重检验未过（k54 阈值族 BH q=0.529、C2 并集族 q=0.146），2024 训练 -4.88%/-3.13%，W2 单独训练为负且贡献约 56% OOS 毛利；只做 paper/影子盘，不直接小额实盘、不自动下单。** 这不等于“已解决盈利能力”，但这是一个可以继续前瞻验证的真实候选，而不是空泛结论。
- **高标候选已进产品**：新增冻结 800 名单/130 日种子 + 收盘更新逻辑，短线强势页新增 C2 paper 卡片；当前（2026-12-31）热度 k=16/60，未到 54/60，无 W1 计划，卡片如实显示“不热/无信号”。
- **真实 QMT 中间人链路**：`open_bridge → broker_service → QmtClient → xtquant` 是真实执行路径，生产代码无 Fake 分支；本机真实 `XtQuantTrader.connect()` 返回 -1（未安装/未登录 QMT 终端）→ 失败闭锁、orders/broker_orders/fills/positions 均为 0，不假装成功。**真机下单/撤单/部成/废单/费用仍未验收**，必须由用户在已获券商授权并登录终端的环境完成 `probe → read → 小仓 order`；本次交付是真实适配 + 失败闭锁 + 可执行验收，不是“已经实盘跑通”的声明。

## 2. 交付内容

### 2.1 短期盈利研究（C2）

- 研究目录：`build/research_v311/profit/`（report 60KB、results、candidate_rules_v2、脚本、数据）；探索目录：`build/research_v311/explore/`（R1j/C1 备选、拒绝方向）。
- W1_k54：T 日非 ST、连板 ≥3、`k_step=round(lu_ma3_pct60*60) >= 54`（0.90；不能直接比较 float32 0.9，否则漏掉 54/60）；旧 W1 k≥39（0.65）。
- W2：连板 ≥2、等于当日样本最高板、低于昨日最高板、前日涨停（卡位新龙头）。
- 并集、W1 优先、去重；W1 全部优先于 W2；同源按 T 日成交额降序，5 仓×20%；100 股整手、无杠杆、不补仓；T+1 开盘买（开盘涨停/停牌不买）；T+2 收盘卖（跌停/停牌顺延至下一可成交开盘）；不加个股止损/止盈（本轮测 stop5/7 降收益）。
- 成本：10 万往返 0.302%、1 万往返 0.752%；单边滑点 0.20%/0.30% 时 C2 10 万 OOS +77.37%/+71.85%、1 万 +44.22%/+42.61%；训练 10 万 +9.77%/+6.98%。额外再假设一个 -10% 最坏压力后 OOS 10 万 +77.06%、1 万 +44.87%，但训练降至 +0.83%/+0.79%。
- 阈值平台（10 万 train/OOS）：0.875(k53) +9.83/+32.85；0.90(k54) +12.24/+49.56；0.9167(k55) +10.06/+43.06；0.925(k56) +3.63/+44.29；0.95(k57) +0.05/+32.92；0.975(k59) -1.43/+27.85。train 网格 argmax 为 k54；walk-forward 2025Q4 选 k54、2026Q1 选 k55、之后选 k54，自适应 k+W2 OOS 仍 +80.03%/+44.04%。但整个阈值方向是看到 2026 分桶后发起，仍属探索性。
- C1（W1_k54 单腿）10 万 OOS +49.56%、1 万 +27.81%；C3（k54+gap≤7+非T字板）10 万 OOS +41.32%/回撤 -5.27%、1 万 +19.94%，但 1 万训练 +0.70%、滑点 0.3% 后训练接近 0。探索备选 C1_explore（W1+R1j 急跌反抽、排除龙虎榜净卖出）10 万 OOS +59.42%/回撤 -19.62%、H2 -4.30%，只作影子观察。
- 拒绝：k≥0.8+gap≤7、max_streak≥5+gap≤7、k≥0.8+max_streak≥5、W3 加入 C2、固定止损/止盈/移动止损、延长持有/regime 收益增强；详见研究文档。

### 2.2 高标数据管道与 UI

- 新增 `quantdesk/high_board_seed.py`（由 `build/research_v311/build_high_board_seed.py` 生成）：冻结 800 名单、130 日 `n_lu/max_streak`、2026-12-31 快照（仅 1 只非 ST 连板≥2，最高 2 板）。
- 新增 `quantdesk/high_board.py`：收盘刷新时用 `market_cache.universe` 的冻结 800 只按板块/ST 涨跌幅阈值估算 `n_lu`（12-31 实测 22，与研究 daily 的 22 一致）；用 `short_term.limit_up` 中属于冻结 800 只、非 ST、连板≥2 的行生成高标；计算 k/热度/W1/W2/5 仓计划；盘中不更新、数据源失败保留上次状态；写 `high_board_state.json`；`auto_order=false`。
- `service.py` 刷新写入 `cache["high_board"]`，`/api/market` 返回；短线强势页新增 C2 卡片（热度 k/60、W1/W2 计划、训练/OOS、回撤、ex-top5、成本/多重检验/数据缺口，仅 paper）。当前生产状态 k=16/60、0 计划；这不是看空信号，只是当前无 C2 入场。
- **边界/待办**：冻结 800 是当前存续股，非全市场；历史 ST/涨停/连板为近似；2026-12-29 样本涨停 0 而全市场约 60，代理存在结构性误差；种子 n_lu 来自研究导出，需要每日核对；paper 至少 50 笔/30 个信号日后才考虑小额人工实盘。目标与条件见研究文档。

### 2.3 真实 QMT 中间人执行

- `broker_qmt.py`：连接阶段跟踪（check_xtquant→check_path→load_xtquant→create_trader→start→connect→subscribe→ready）；真实 import 检查 `import_ok/import_error`；只读 `probe_qmt_connection`（connect/subscribe/query asset/positions/orders/trades，绝不 order/cancel）；`order_stock` 仅 >0 接受，None/0/负值/非整数判拒绝；cancel 非 0 判失败；`QmtError.stage`。
- `broker_service.py`：按账户 RLock 串行 sync/submit/cancel/probe；connect/subscribe 失败判 failed；order_stock 传输异常判 unknown（不自动重试）；价格 finite 校验；**修复跨日成交问题**：xtquant 只返回当日成交，原 DELETE 全部 qfill 会抹掉历史，现按 broker_trade_id upsert；新增 `probe_qmt_account`。
- `open_bridge.py`：新增 `POST /api/bridge/accounts/{id}/probe`（本人已绑定 qmt_real）与 `POST /api/admin/bridge/accounts/{id}/probe`；`/api/bridge/status`、`/api/admin/bridge/overview` 增加脱敏 `qmt_runtime`（installed/version/import_ok/import_error/terminal_detected/ready_for_connection，无路径/完整账号）与 probe 端点；错误分类统一 qmt_unavailable/qmt_order_status_unknown。
- `scripts/qmt_real_acceptance.py`：真实验收脚本，无 Fake/mock；默认 `--stage probe` 只读；`--stage read` 用临时库真实同步；`--stage order` 必须 `--confirm-real-order I_UNDERSTAND_REAL_ORDER_RISK`，默认金额上限 5000，先 probe 失败即停，不自动重试，账号脱敏；任何模式都用临时数据目录，不打开生产库。
- 本机真实结果：xtquant 250807.1.2 已安装且 import_ok=true；无 QMT 终端；`XtQuantTrader.connect()` 返回 -1（约 3.1s），probe/sync/submit 失败闭锁，orders_sent=0、orders/fills/positions=0；真实 open_bridge 订单返回 503 qmt_unavailable，幂等记录 failed/503，重放不再连接。**未发送任何真实委托。**
- 用户资格：自行向券商申请 QMT/miniQMT、自行验资/适当性/程序化报备、自有真实资金账号并确认风险声明（`2026-12-31-v1`）；QuantDesk 不代开账户、不代客理财、不接收资金、不保证权限获批/成交/收益。开放接口与外部交易仍默认关闭（`QUANTDESK_OPEN_BRIDGE=0`、`QUANTDESK_BRIDGE_TRADING=0`），五层门控不变；停用不自动撤单。

## 3. 测试与验证

| 项目 | 结果 |
|---|---|
| pytest 全套 | **195 passed**（exit 0；V3.11 新增/更新测试：高标 5 项、真实 QMT 适配 10 项、open_bridge 增量、版本/更新契约 47→48 等） |
| QMT 定向 | `test_v310_open_bridge.py` + `test_v310_qmt_real_adapter.py` **30 passed**（真实 xtquant 失败闭锁、只读探针、返回码、RLock、跨日成交保留、验收脚本错误路径等） |
| node | `node --check terminal/app.js`、`admin.js` 通过 |
| 高标 UI 冒烟 | 5/5：C2 卡片渲染、热度 16/60、OOS 82.71%、BH q=0.146 证据、390px 无横向溢出、无 JS 错误、版本 3.11 加载（`D:\Temp\v311_highboard_ui.json`） |
| 旧 Bridge UI | V3.10 期间 390px 默认关闭/双环境开关/Key/XSS 回归已通过；本轮 QMT 后端为增量字段，未重跑完整 Bridge UI 套件 |
| EXE 临时启动 | 临时端口 8793/临时目录：`/api/health`=3.11.0/schema 14、根页 V3.11.0 + `app.js?v=3.11.0`；随后停止 |
| 真实 QMT 验收脚本 | 本机 probe：exit=1、`result=failed`、`orders_sent_by_script=0`、connect 返回 -1（真实 xtquant，非 mock） |

## 4. 版本与产物

| 项目 | 值 |
|---|---|
| 应用版本 | **3.11.0** |
| Android versionCode | **48** |
| SQLite schema | **14（无新迁移）** |
| 签名 | 同 release keystore，`CN=QuantDesk`，证书 SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b` |
| APK | `dist/QuantDesk-Mobile-Android.apk`；**3,432,790 字节（3.27MB）**；SHA-256 `2fca3b2fb6fc170dae789c3a8ee3a4d9678b9f94dd593392bd1b60a904afa616` |
| EXE | `dist/QuantDesk.exe`；**87,229,380 字节（83.19MB）**；SHA-256 `19634f8cdb943b86f52d268ad2d970de028bdcb5b29a71b160f4434c833dd747` |
| 更新清单 | 生产 `updates/latest.json`：3.11.0 / 48 / 同 APK 哈希 |
| 前端缓存版本 | `app.js?v=3.11.0` / `v13.css?v=3.11.0` / `admin.js?v=3.11.0` / SW `quantdesk-shell-v3.11.0` |
| 升级前 DB 备份 | `build/release_v311/quantdesk_pre_v311_backup.db`；119,529,472 字节 |

**升级路径**：已安装 release 3.9.5/3.9.6/3.10.0（versionCode 45/46/47）可直接应用内更新到 3.11.0；debug 旧版（≤44）仍需卸载重装一次。schema 仍为 14，无迁移。

## 5. 生产部署与公网核验（2026-12-31 20:59 左右）

| 项目 | 结果 |
|---|---|
| 本机 `/api/health` | **3.11.0 / schema 14 / qmt.import_ok=True / terminal_detected=False** |
| 公网 `/api/health` | **3.11.0 / schema 14**；`qmt.import_ok=True` |
| 生产 EXE 哈希 | 与 `dist/QuantDesk.exe` 一致（87,229,380；`19634f8c…3dd747`） |
| 生产 APK 哈希 | 与本地/清单一致（3,432,790；`2fca3b2f…afa616`） |
| 更新接口 | vc=44 migration_required=true/update=false；vc=45/46/47 update=true；vc=48 current；公网 vc=47 update=true→3.11.0/48 |
| 公网根页 | V3.11.0、`app.js?v=3.11.0`、高标极热卡片文案；SW `quantdesk-shell-v3.11.0` |
| 生产数据 | `users=5/user_sessions=10/accounts=1/strategy_reports=14/factor_snapshots=10,019/signals=1,945/fund_flow_daily=52,069`；`api_keys/bridge_settings/bridge_accounts/api_audit=0`（开放接口未开启，无 Key/绑定/确认） |
| 高标状态 | `high_board_state.json` 已初始化：signal_date=2026-12-31、heat k=16/60、n_lu=22、plans=0、history=130；仅 paper |
| 开放接口 | 公网 `/api/bridge/v1/health` enabled=false、trading.available=false |
| 数据库迁移 | schema 仍 14；无新表/新版本迁移 |

### 未验证项

- **真实 QMT 终端下单/撤单/部成/废单/回报时延/资金冻结/费用未验收**；必须用户在获得券商 QMT/miniQMT 权限并登录终端的机器上运行 `QMT_REAL_ACCEPTANCE.md` §4 的 probe→read→小仓 order；Fake 结果不算实盘验收。
- QMT `query_stock_orders/query_stock_trades` 只返回当日；本地fills保留跨日，但昨日未结/未撤委托不会自动对账最终状态；历史成交若被券商更正/删除不会自动移除；`QmtClient.timeout` 未传入 SDK；账户锁仅单进程。
- C2 仅 paper：严格多重检验未过、2024训练负、W2单独训练负、1万成交受限、800当前存续股偏差；生产前瞻验证未完成（当前 k=16/60、无信号）。不自动下单、不直接小额实盘。
- 高标状态估算的 n_lu/连板需与真实涨停池逐日核对；2026-12-29 样本 0 vs 全市场约 60 的异常仍存在。

## 6. 下一步

1. 按 [V311_PROFIT_RESEARCH.md](V311_PROFIT_RESEARCH.md) 对 C2 做 3–6 个月 paper/影子跟踪（≥50 笔/≥30 信号日），记录真实开盘可成交、滑点、回撤、热度 k、W1/W2 计划；达标后才谈小额人工实盘。
2. 用户在已获授权的 QMT 终端环境下按 [QMT_REAL_ACCEPTANCE.md](QMT_REAL_ACCEPTANCE.md) 完成 probe→read→小仓 order；如真实下单结果与本地状态有差异，按文档核对/修正。
3. 若继续提升盈利：优先用全A历史日线/涨停池重算热度和连板（去除 800 当前存续偏差），并补竞价/分时/席位后验证执行与滑点；继续迭代而不是把 paper 当实盘。
