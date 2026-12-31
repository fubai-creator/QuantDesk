# 真实 QMT/miniQMT 执行链路审计与验收

**日期：2026-12-31**
**范围：`open_bridge.py → broker_service.py → broker_qmt.py → xtquant → 本机 QMT/miniQMT 终端 → 券商柜台`**
**当前环境：Windows，xtquant `250807.1.2` 已安装可导入；未检测到本机 QMT/miniQMT 终端，无真实资金账号。**

> 结论先说：**生产代码没有 Fake 分支，真实路径确实调用 xtquant。** 但本交付环境没有真实 QMT 终端，因此真实下单/撤单/成交回报仍未通过实盘验收；所有“真实连接”测试在此环境都诚实地失败在 `XtQuantTrader.connect() 返回 -1`，并验证了无终端时不产生任何委托、成交或持仓。真实资金验收必须由你在已获券商 QMT 权限、已登录终端的机器上按本文步骤完成。

---

## 1. 逐段审计：生产路径到底调用了什么

| 层 | 生产调用 | 是否真实 xtquant | 说明 |
|---|---|---|---|
| 开放 API `open_bridge.py` | `broker_service.sync_qmt_account` / `broker_service.submit_qmt_order` / `broker_service.cancel_qmt_order` / `broker_service.probe_qmt_account` | 是（通过 broker_service） | 未 import Fake；测试中的 `FakeQmtClient` 只通过 pytest `monkeypatch` 注入，生产模块默认 `QmtClient` 是真实类 |
| 服务层 `broker_service.py` | `QmtClient(cfg)`；`client.connect()`；`query_asset/positions/orders/trades`；`submit_order`；`cancel_order` | 是 | 每个调用新建一个短生命周期 `XtQuantTrader` 会话；资金/股数/单票上限/同步/T+1 等校验在此层；成交只在同步收到 `query_stock_trades` 后写入 `fills` |
| 适配器 `broker_qmt.py` | `from xtquant.xttrader import XtQuantTrader`；`from xtquant.xttype import StockAccount`；`from xtquant import xtconstant` | 是 | `XtQuantTrader(path, session)` → `start()` → `connect()`（0 成功）；`StockAccount(account_id, account_type)` → `subscribe()`（0 成功）；`query_stock_*`；`order_stock(...)`；`cancel_order_stock(...)` |
| 终端/券商 | 本机官方 QMT/miniQMT 已登录终端 | 第三方 | QuantDesk 不自动登录、不保存券商密码/验证码、不绕过券商审批 |

已核对的本机 xtquant API 签名（250807.1.2）：

- `XtQuantTrader(path, session)`；`start()`；`connect()`；`stop()`；`subscribe(account)`；`set_timeout(timeout=0)`（未使用，见 §5）
- `order_stock(account, stock_code, order_type, order_volume, price_type, price, strategy_name='', order_remark='')`；文档返回值：成功为大于 0 的委托编号，`-1` 为失败
- `cancel_order_stock(account, order_id)`；`0` 成功，`-1` 失败
- `query_stock_asset(account)`、`query_stock_positions(account)`、`query_stock_orders(account, cancelable_only=False)`（当日委托）、`query_stock_trades(account)`（当日成交）

**Fake 仅存在于测试中**：`tests/test_v3_enterprise.py`、`tests/test_v310_open_bridge.py` 中确定的成功路径使用测试内 `FakeQmtClient`，用于验证桥接状态机、幂等、归属隔离与风控；它们不是实盘验收。真实适配器失败闭锁测试在 [test_v310_qmt_real_adapter.py](../tests/test_v310_qmt_real_adapter.py) 与 [test_v310_open_bridge.py](../tests/test_v310_open_bridge.py) 的 `test_real_qmt_adapter_through_open_bridge_fails_closed` 中。

---

## 2. 本次发现并补齐的缺口

### 2.1 `order_stock` 返回码

**原缺口：** `submit_order` 只把 `None` 或 `< 0` 当失败；`order_stock` 若返回 `0` 会被当作成功并写入 `broker_order_id=0`，属于“伪造已报”的风险。
**已修复：** 现在把 `None`、非整数、`<= 0` 一律视为拒绝，抛出 `QmtError("QMT 拒绝委托（返回 ...）")`，状态为 `failed`。成功只接受 `> 0` 的委托编号。
**测试：** `test_order_stock_zero_or_negative_is_rejected_and_cancel_negative_is_rejected` 用 stub 覆盖 `0/-1/None` 与撤单 `-1`，并核对 `order_stock` 的代码/方向/数量/价格类型/策略名/remark 映射。

### 2.2 `order_remark` 与本地订单映射

- 真实提交时 `order_remark = 本地 qord_XXXXXXXXXXXX`（17 字符，适配 xtquant 备注长度）；`strategy_name="QuantDesk"`。
- 同步时 `_persist_sync` 优先用 `broker_order_id`，其次用 `order_remark` 回连本地订单；券商外部委托映射为 `source=broker_external`。
- 本次新增测试断言 stub 收到的 `order_remark` 未被错误截断（17 字符原样传递）。

### 2.3 失败阶段误判

**原缺口：** `submit_qmt_order` 只靠错误字符串判断 failed/unknown；例如 `XtQuantTrader.subscribe()` 失败（资金账号/账户类型错误）在连接之后、下单之前发生，旧逻辑可能标为 `unknown`，让用户误以为委托“可能已到券商”。
**已修复：**

- `QmtClient` 记录连接阶段：`check_xtquant → check_path → load_xtquant → create_trader → start → connect → subscribe → ready`，`QmtError` 携带 `stage`；
- `submit_qmt_order` 区分：未连接成功（`connected=False`）→ `failed`；`order_stock` 明确拒绝 → `failed`；`order_stock` 传输异常（可能已到券商）→ `unknown`；
- 订单失败审计增加 `qmt_stage`、`connected` 字段；
- 开放 API 对连接/安装/订阅/加载类错误统一映射 `503 qmt_unavailable`（新增 `qmt_unavailable_message`），对真实拒绝/未知状态保留 `502 qmt_order_failed` / `502 qmt_order_status_unknown`。

**仍未自动重试**：`unknown` 仍要求先同步券商核对，桥接层幂等重放返回同一失败结果；绝不自动重发。

### 2.4 回报同步：跨日成交历史丢失

**原缺口：** xtquant `query_stock_trades` 只返回**当日**成交；旧 `_persist_sync` 每次同步先 `DELETE FROM fills WHERE account_id=? AND id LIKE 'qfill_%'` 再写入当日成交。第二个交易日同步时，会把上一交易日的真实 QMT 成交从 `fills` 全部删除。
**已修复：** 去掉全量删除，改为按 `broker_trade_id` 幂等 `INSERT OR REPLACE`（同一个成交回报重复同步不会重复计；新交易日不会抹掉历史成交）。`broker_orders/broker_trades` 仍是“当日券商镜像”表，跨日清空属于镜像语义；本地 `orders` 保留。
**测试：** `test_qmt_sync_keeps_prior_day_fills_when_broker_returns_only_today` 直接验证 day1 成交在 day2 空成交列表同步后仍存在，且重复同步不重复。

### 2.5 并发 QMT 会话

全流程按 `account_id` 加了进程内重入锁（`sync / submit / cancel / probe` 串行），避免同一资金账号的多个 `XtQuantTrader` 会话并发使用同一个 `session_id`、同步与下单互相交叠。跨进程/多实例仍不共享该锁（见 §5）。

### 2.6 真实终端只读探针

新增 `broker_qmt.probe_qmt_connection(cfg, timeout=..., include_orders=True)` 与 `broker_service.probe_qmt_account(account_id, ...)`：

- 只做 `connect → subscribe → query_stock_asset → query_stock_positions → query_stock_orders → query_stock_trades`，**绝不调用** `order_stock` / `cancel_order_stock`；
- 返回真实阶段、connected/subscribed、资产摘要、持仓/委托/成交数量、延迟、错误类型/阶段/消息、`orders_sent=0/cancels_sent=0`；
- 8 秒线程等待上限，超时如实返回 `timed_out=true`，不会伪称连接成功；
- 管理端新增（均需登录会话，User 端点校验账户绑定，Admin 端点校验管理员）：
  - `POST /api/bridge/accounts/{account_id}/probe`
  - `POST /api/admin/bridge/accounts/{account_id}/probe`
- `GET /api/bridge/status` / `GET /api/admin/bridge/overview` 增加 `qmt_runtime` 摘要与 `qmt_probe_endpoint`；不返回 `detected_paths`/路径/完整账号。

`qmt_runtime_status()` 现在除了 `find_spec` 还会实际 import `xtquant.xttrader/xttype/xtconstant`，新增 `import_ok/import_error`，`ready_for_connection = installed and import_ok`；避免“包已安装但 ABI/DLL 导入失败”被误报可用。

---

## 3. 独立真实验收脚本

### 3.1 位置与原则

`scripts/qmt_real_acceptance.py`：

- **不使用 FakeQmtClient，没有任何 mock 分支**；只调用真实 `broker_qmt`/`broker_service`；
- **默认 `--stage probe` 只读**：连接、订阅、查询资产/持仓/委托/成交，不发单、不撤单；
- `--stage read` 只在**临时数据目录/临时 SQLite** 中创建 `qmt_real` 账户并调用真实 `broker_service.sync_qmt_account`，不打开生产数据库；
- `--stage order` 是唯一会真实发单的模式：必须同时提供 `--symbol/--side/--shares/--price` 且显式输入确认短语 `I_UNDERSTAND_REAL_ORDER_RISK`；默认金额安全上限 `--max-notional 5000`；先只读 probe，失败则绝不下单；同步失败也绝不下单；不自动重试；`--cancel-after` 才测试撤单链路；
- 输出中资金账号脱敏（`****` + 后 4 位）、长数字脱敏；错误消息中的完整账号被替换；报告可能包含你提供的本机路径，请勿公开分享。

### 3.2 命令与退出码

在仓库根目录运行（Windows 使用 `python`；`^` 为 cmd 续行符，PowerShell 用反引号）：

```powershell
# 1) 只读探针（推荐先跑；不写数据库、不发单）
python scripts\qmt_real_acceptance.py --stage probe `
  --qmt-path "D:\XXQMT\userdata_mini" --account-id 12345678 --account-type STOCK `
  --report qmt_probe_report.json

# 2) 临时库真实同步（只读券商；写临时 SQLite；不触碰生产 data/quant）
python scripts\qmt_real_acceptance.py --stage read `
  --qmt-path "D:\XXQMT\userdata_mini" --account-id 12345678 --account-type STOCK `
  --report qmt_read_report.json
```

退出码：`0` 成功；`1` 验证失败（如未连接/未安装/同步失败，报告 `result=failed`）；`2` 本地参数错误或真实下单确认被拒绝（`result=refused`，不会尝试连接/下单）。

可选只读查询跳过委托/成交：`--no-orders`（仍查资产/持仓）。`--broker "XX证券"` 仅用于临时账户展示。`--session-id` 可指定会话 id。

### 3.3 真实下单阶段（仅在你完成 probe/read 且确认券商授权后）

```powershell
python scripts\qmt_real_acceptance.py --stage order `
  --qmt-path "D:\XXQMT\userdata_mini" --account-id 12345678 --account-type STOCK `
  --symbol sz000088 --side buy --shares 100 --price 5.00 `
  --confirm-real-order I_UNDERSTAND_REAL_ORDER_RISK `
  --report qmt_order_report.json
```

- 只提交 **1 笔 LIMIT 限价单**，`order_type=LIMIT`，`source=qmt_acceptance`；默认金额上限 5000 元（可用 `--max-notional` 调整，但请保持小仓、远离成交价）；不自动重试。
- 报告记录 `orders_sent_by_script=1`、`order_id/broker_order_id/status/sync_ok`；失败时记录脱敏错误、`db_counts` 与本地 `order_rows` 状态（可能为 failed/unknown）；`unknown` 时请勿重复下单。
- 追加 `--cancel-after` 会在成功后调用真实 `cancel_qmt_order`，报告 `cancels_sent_by_script=1` 及撤单后的订单状态；撤单失败不自动重试。
- 该脚本把账户登记在临时 DB 中，不会使用你生产 QuantDesk 里已登记账户的配置；请传入正确资金账号/终端路径/账户类型。生产 UI/开放 API 仍按 [OPEN_API_QMT.md](OPEN_API_QMT.md) 的开关流程启用。

### 3.4 当前环境真实运行结果（无 QMT 终端）

已在当前机器执行（不修改生产数据、不发真实订单）：

```text
xtquant: installed=True version=250807.1.2 import_ok=True
real connect stage: connect connected=False subscribed=False
account: ****5678 | orders_sent=0 cancels_sent=0 read_only=True
probe failed truthfully: [QmtError/connect] QMT 终端连接失败（返回码 -1）。请确认 QMT/miniQMT 已启动并登录，且已开通程序化/QMT权限。
没有连接真实 QMT 终端；本脚本没有发送任何委托或撤单，也不会伪造成交/持仓。
RESULT: failed (exit=1)
```

对应 JSON 报告（摘要）：`ok=false, stage="connect", connected=false, subscribed=false, orders_sent=0, cancels_sent=0, timed_out=false, latency_ms≈3.1s, error.type="QmtError", error.stage="connect"`。

此外，测试在临时 SQLite 中走真实 `broker_service.sync_qmt_account` 与真实 `broker_service.submit_qmt_order`（未 monkeypatch `QmtClient`）：

- 同步失败：`broker_account_snapshots/broker_positions/broker_orders/broker_trades/orders/fills` 全部为 0，`broker_connections.last_success_at=NULL`、`last_error` 有真实连接失败原因；
- 预置上次同步快照后提交：委托行 `status=failed`、`broker_order_id=NULL`、`filled_shares=0`，`fills=0`、`broker_positions=0`；审计 `order.failed` 带 `connected=false/qmt_stage=connect`；
- 通过开放 API 的真实适配器订单测试：`503 qmt_unavailable`，`idempotency` 记录 `failed/503`，重放不再次连接、不产生第二个订单；
- 验收脚本 `--stage order` 无确认短语 → `exit=2/result=refused/orders_sent_by_script=0`；带确认短语但无终端 → 先 probe 失败 → `exit=1`，不会同步/下单，临时库 `db_counts` 全 0。

这些是**真实的失败验收**（证明没有终端时不会假装成功），不是实盘成交验收；真实柜台行为仍需 §4 按步骤完成。

---

## 4. 真实 QMT 环境验收步骤（由用户/运维完成）

### 4.0 前置与合规确认（必须）

1. 你本人已向券商申请并获批 QMT/miniQMT 程序化/外接权限；按券商要求完成程序化交易报备/风控/合规确认。
2. 你使用自己的真实资金账号，自行完成开户、验资/适当性、资金划转与风险确认；QuantDesk 不代开账户、不代客理财、不接收资金、不保证收益或成交。
3. 已阅读并确认 [RISK_DISCLAIMER.md](RISK_DISCLAIMER.md) 当前版本 `2026-12-31-v1`；理解所有委托、成交、费用、税费与损失由你自行承担。
4. 本机已安装券商官方 QMT/miniQMT、已启动并登录；Python 可导入 xtquant；关闭会拦截外部策略的终端设置（以券商实际要求为准）。

### 4.1 只读探针（不发单）

1. 运行 `--stage probe`，记录报告；成功条件：`ok=true, connected=true, subscribed=true, asset_ok=true`，并核对 `available_cash/total_asset/positions_count/orders_count/trades_count` 与 QMT 终端一致。
2. 失败时按 `error.stage/error.message` 处理：`check_xtquant` → 安装/导入 xtquant；`check_path` → 修正 userdata_mini 路径；`connect` → 启动/登录 QMT、确认程序化权限；`subscribe` → 核对资金账号/STOCK 或 CREDIT；`timeout` → 终端/SDK 无响应，检查终端/网络/杀毒。
3. Probe 仅查询，报告中的 `orders_sent/cancels_sent` 必为 0。

### 4.2 临时库真实同步（只读券商）

1. 运行 `--stage read`，成功条件：`result=ok`；核对 `sync.account` 的权益/可用资金/持仓数/委托数/成交数与 QMT 终端一致；`db_counts` 可辅证映射。
2. 不开真实下单也能验证 `query_stock_asset/positions/orders/trades` 与 SQLite 镜像。
3. 失败时不产生任何虚构资产/持仓/订单。

### 4.3 小资金真实下单/撤单（仅在 4.1/4.2 通过后）

1. 建议先用远低于/远离成交价的限价单验证“已报”和撤单，而非立即成交；选择流动性好的 ETF/股票，1 手，金额小。
2. 运行 `--stage order`（显式确认短语），检查报告 `order_id/broker_order_id/status=sync_ok`、QMT 终端委托号、资金冻结/可用数量变化；同步后本地 `orders.status=submitted` 或券商实际状态；未成交前不得记为持仓。
3. 机工撤单：在 QMT 终端撤单，或在脚本追加 `--cancel-after` / 通过 QuantDesk 界面撤单；同步后确认 `status=canceled`、资金/可用数量恢复；最终以券商回报为准。
4. 可成交单（如你决定）成交后同步，核对 `filled/partial`、成交价/量、佣金、持仓可卖（T+1）；只有券商成交回报写入 `fills`。
5. 断网/关闭终端，确认返回 `503 qmt_unavailable` 或 `502 qmt_order_status_unknown`，本地状态 failed/unknown，无虚构成交；重放/重试不重复下单。
6. 验证当日委托/成交之外的历史成交仍在 `fills`（跨日保留修复）；如遇昨日未撤委托，QMT 仅返回当日委托，需到券商终端核对历史委托（见 §5）。

### 4.4 开放 API 生产启用（与 UI/运维一起）

1. 生产默认：`QUANTDESK_OPEN_BRIDGE=0`、`QUANTDESK_BRIDGE_TRADING=0`；管理界面可用但外部接口/交易均关闭。
2. 先用 `QUANTDESK_OPEN_BRIDGE=1`、`QUANTDESK_BRIDGE_TRADING=0` 开启只读/同步，创建 read Key，验证账户与同步。
3. 完成券商/风险确认后，再决定是否设 `QUANTDESK_BRIDGE_TRADING=1`；还需要用户 `POST /api/bridge/trading/ack` 当前声明、`POST /api/bridge/trading/enable`、管理员绑定账户；管理员全局开关默认开启、可一键熔断。
4. 建议在开放 API 面板先点“只读探针”（`POST /api/bridge/accounts/{id}/probe`）再启用；探针失败时不要开启交易。
5. 公开隧道/公网部署按 [OPEN_API_QMT.md](OPEN_API_QMT.md) 的默认关闭、IP 白名单、最小权限、HTTPS、限流与监控要求执行；所有已有券商委托不会因熔断自动撤销，需自行处理。

---

## 5. 仍然存在的真实路径限制（未解决/需实盘确认）

1. **无真实终端/真实账户实盘验收**：本环境无 QMT 终端，所有真实连接均失败于 connect（-1）；下单/撤单/成交/部成/废单/费用/时延尚未在真实柜台验证。必须以 §4 的手工验收为准，Fake 测试结果不得当作实盘验收。
2. **QMT 仅返回当日委托/成交**：xtquant `query_stock_orders/query_stock_trades` 文档明确为当日数据。`broker_orders/broker_trades` 镜像每次同步只反映当日；历史成交 `fills` 已改为保留，但**昨日未结/未撤委托不会自动从当日列表消失**——本地旧 `submitted/unknown` 订单可能保持旧状态，需到券商终端/对账单核对；不要仅凭本地状态重复下单。未实现历史委托查询（不同券商/版本接口可能不同）。
3. **成交更正/撤销**：`fills` 按 `broker_trade_id` upsert；若券商对同一成交做删除/回溯更正而不再返回该 id，本地旧记录不会自动删除（当前未遇到、也未在实盘验证）。
4. **超时/阻塞**：`QmtClient` 的 `timeout` 参数未传给 `XtQuantTrader.set_timeout`（其单位未在安装包中明示，避免误用）；探针用独立线程等待并返回 `timed_out`，但同步/下单/撤单的同步 SDK 调用本身可能等待终端响应；真实环境需确认终端响应与网络稳定性。
5. **多进程/多实例**：按账户锁仅在单进程内生效；不要同时运行多个 QuantDesk 实例或其它 QMT 程序操作同一资金账号。开放 API 的限流/每日限额仍是单实例/共享 SQLite 假设。
6. **QMT 自动执行器**：QuantDesk 内置 AutoTrader 对真实 QMT 账户仍不自动发单；真实自动化由用户程序通过开放 API 发起限价单/撤单，或在 QMT 终端自行操作。本次没有也不会新增自动选股下单执行器。
7. **券商/监管合规**：QMT 权限、程序化交易报备、API 使用、异常交易限制、税率/费用由用户自行确认；本软件不是券商或投资顾问。

---

## 6. 自动化测试与复跑

```powershell
# 真实适配器失败闭锁 + 验收脚本 + 成交历史保留
python -m pytest tests\test_v310_qmt_real_adapter.py -q

# 开放 API（含真实 QmtClient 经由 open_bridge 的失败闭锁、探针路由）
python -m pytest tests\test_v310_open_bridge.py -q

# 既有 QMT 映射/状态机
python -m pytest tests\test_v3_enterprise.py -q
```

测试不连接真实券商下单：真实适配器测试均指向空的临时 `userdata_mini`，`XtQuantTrader.connect()` 真实返回 -1 后断言失败闭锁；没有任何测试调用真实 `order_stock`（仅在无连接的 stub 单元测试里核对返回码/参数映射，或 Fake 状态机里验证桥接逻辑）。

**最近一次本机结果：**

- `tests/test_v310_qmt_real_adapter.py`：10 passed（真实 xtquant 连接失败闭锁、只读探针、验收脚本、返回码/remark、同步与提交失败闭锁、跨日成交保留）
- `tests/test_v310_open_bridge.py`：20 passed（含真实 QmtClient 经 open_bridge 的失败闭锁、真实终端探针路由的失败验收、探针路由脱敏/归属）
- 全量 `python -m pytest --tb=short`：**195 passed, 3 warnings in 91.29s，exit=0**（2026-12-31 本机复跑；无真实券商下单，无生产数据修改；并行开发期间如遇 `terminal/sw.js` 版本断言的瞬时失败，以当前工作区最终复跑为准）。

---

## 7. 本次变更文件

- `quantdesk/broker_qmt.py`：阶段跟踪/真实 import 检查/`order_stock` 返回码修复/`qmt_unavailable_message`/只读探针 `probe_qmt_connection`
- `quantdesk/broker_service.py`：按账户锁、同步/下单/撤单包装、连接失败与下单异常区分、`probe_qmt_account`、成交历史跨日保留
- `quantdesk/open_bridge.py`：不可用错误分类复用、探针管理/管理端路由、状态/总览中的 `qmt_runtime` 与 `qmt_probe_endpoint`、探针结果脱敏
- `scripts/qmt_real_acceptance.py`：独立真实 QMT 验收脚本
- `tests/test_v310_qmt_real_adapter.py`：真实适配器/探针/验收脚本测试
- `tests/test_v310_open_bridge.py`：新增真实适配器经开放 API 的失败闭锁与探针路由测试
- `docs/QMT_REAL_ACCEPTANCE.md`（本文）
- `docs/OPEN_API_QMT.md`：补充探针端点与真实适配器/验收引用
- 未改生产数据/生产目录；未发送真实订单。
