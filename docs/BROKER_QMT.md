# 真实券商接入（QMT / miniQMT · xtquant）

> **V3.11 真实验收补充（2026-12-31）**：真实 `xtquant` 适配已增加连接阶段跟踪、import 检查、order_stock 返回码仅 >0 接受、连接失败/传输异常 failed/unknown 分类（不自动重试）、每账户 RLock、跨日成交 upsert 保留与只读探针。真机验收工具见 [QMT_REAL_ACCEPTANCE.md](QMT_REAL_ACCEPTANCE.md)（`scripts/qmt_real_acceptance.py --stage probe|read|order`）；用户自行向券商申请 QMT/miniQMT 权限、开户/验资/程序化报备并确认风险声明，QuantDesk 只做中间人转发；本机无 QMT 终端，真实 connect 失败闭锁，真机下单/撤单/部成/费用尚未验收。

> **V3.10 更新（2026-12-31）**：V3.10 新增 **开放接口 `/api/bridge/v1/*`**：合格用户可在本机已登录官方 QMT/miniQMT 终端、并由管理员把 `qmt_real` 账户绑定到本人后，通过 API Key 读取账户/同步/提交限价委托/撤单（`client_order_id` 幂等 + `dry_run`），配额、限速、风险确认、个人开关、管理员全局熔断与审计见 [OPEN_API_QMT.md](OPEN_API_QMT.md)；软件仅作执行中介、不保证成交/收益、不承担交易责任，必须阅读 [RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)。**内置 AutoTrader 对 QMT 真实账户仍未启用**；外部自动化由用户自有程序通过开放 API 完成。真实 QMT 终端连接/下单/撤单/部成/废单尚未实测（无真实 QMT 环境），当前验证为 FakeQmtClient 与临时库；本页 §5/§6 中“仅本机无鉴权/不暴露 API”等旧表述仅适用于 V3.9.6 之前的管理接口，开放 API 的安全边界以新文档为准。

## 1. 先明确边界

- **本终端不提供模拟默认账户，也不提供“通用直连任何券商”的假接口。** 真实交易只通过两种诚实路径：
  1. **QMT / miniQMT 官方柜台（`account_type=qmt_real`）**：需券商已为你开通 QMT/miniQMT 程序化权限，官方终端已安装、启动并登录；通过官方 Python SDK `xtquant` 连接。
  2. **真实人工确认账本（`account_type=manual_live`）**：无QMT权限时的替代；只在你自己于券商官方App真实成交后回填价格、股数、备注，不自动发单、不模拟撮合。
- 个人客户外部程序化接入受监管与券商政策限制；部分券商已停用 miniQMT/外部接口，标准 QMT/PTrade 需审批报备。**先在券商处确认你的权限与合规要求**；本项目不提供绕过审批、UI自动化、模拟点击、验证码识别、外挂等功能。
- 本交付环境没有安装任何券商 QMT 终端，也没有用户资金账号，因此**未进行真实资金下单验收**。已验证：xtquant 250807.1.2 可安装/导入；实际连接失败路径3秒内返回错误且不产生任何订单/持仓；FakeQmtClient 完整测试同步→下单→成交回报→撤单→SQLite映射。真实QMT终端上的连接、回报时延、撤单返回码与实盘成交需你本机联调确认。

## 2. 开通与准备（你在券商侧完成）

1. 向券商申请开通 QMT / miniQMT（或 PTrade，但本项目当前只适配 QMT/xtquant）；确认普通账户 `STOCK` 或信用账户 `CREDIT` 类型、程序化报备要求及可交易品种（A股/场内ETF/LOF/REITs 是否全部允许）。
2. 安装券商提供的官方 QMT/miniQMT 客户端；用资金账号登录，保持终端运行。
3. 找到 `userdata_mini` 目录（终端数据目录，常位于QMT安装目录下；不同券商名称不同）。示例 `D:\国金QMT\userdata_mini`，以你实际目录为准。
4. 本机 Python 已安装 `xtquant==250807.1.2`（`requirements.txt`已包含；`pip install xtquant`）。
5. 确认本机终端是官方版本、账号有交易权限且未开启会拦截外部QMT策略/程序化的设置。

## 3. 在 QuantDesk 登记并连接

1. 打开 [账户交易](http://127.0.0.1:8765) → “连接 QMT 实盘账户”。
2. 填写：账户名称、券商名称、完整资金账号（仅本机SQLite，UI只显示后4位）、`userdata_mini`绝对路径、账户类型 STOCK/CREDIT。
3. 创建后点击“连接并同步”（或账户页右上“同步券商”）。等价API：
   ```http
   POST /api/accounts
   {"name":"我的实盘","account_type":"qmt_real","broker":"XX证券","account_no":"12345678","qmt_path":"D:\\XXQMT\\userdata_mini","qmt_account_type":"STOCK"}
   POST /api/accounts/{account_id}/sync
   ```
4. 同步成功：账户页显示真实总资产、可用资金、持仓/可用数量、委托、成交；`broker_sync.connected=true`；SQLite写入资产快照、持仓、委托、成交与审计 `broker.sync`。
5. 失败：返回明确原因，页面显示 `broker_sync.last_error`；不会写入任何虚构资产/持仓/订单。常见原因：
   - `xtquant`未安装/导入失败；
   - `userdata_mini`不存在；
   - 返回码−1：QMT终端未启动/未登录、路径错、权限未开、券商终端版本不匹配；
   - 订阅失败：资金账号或账户类型STOCK/CREDIT错误；
   - 防火墙/杀毒拦截本地SDK通信。

## 4. 真实下单/撤单（当前支持范围）

- 手动实盘区（账户页或个股详情“实盘下单”）：仅支持 **LIMIT 限价单**；选 `qmt_real` 账户并提交。
- 服务端流程：
  1. 检查已成功同步过券商资产，校验代码为沪深A股/场内基金、股数整手规则（科创板≥200后1股递增；其他A股/场内基金100股整数倍）、方向、限价；
  2. 买入校验券商同步可用资金、单票上限（账户自动规则里的单票%默认25%）、估算费用；卖出校验券商同步可用数量（真实T+1）；
  3. 本地插入 `orders.status=submitting` 并写审计 `order.submitting`；
  4. `XtQuantTrader.order_stock(...price_type=FIX_PRICE, strategy_name="QuantDesk", order_remark=本地订单ID)`；返回券商 `order_id`；
  5. 本地状态更新 `submitted`（已报），审计 `order.submitted`；自动调用同步拉取券商委托/成交；
  6. **只有券商 `query_stock_trades` 返回成交后**，同步才更新 `orders.status=filled/partial`、写 `fills`（`qfill_*`）与持仓。未成交/部成未成不记成交、不写持仓。
- 撤单：QMT订单行点“撤单”→ `cancel_order_stock`；成功返回0后自动同步；最终状态以券商回报为准。已成交/废单不可撤；`unknown`状态需先同步核对，绝不自动重试下单。
- 本地QMT镜像表：`broker_account_snapshots / broker_positions / broker_orders / broker_trades / broker_connections`；同时将券商委托/成交归一化到 `orders`/`fills`，外部QMT终端下的委托以 `source=broker_external` 显示。
- 状态映射：未报/待报→`pending_submit`；已报/已报待撤→`submitted`；部成→`partial`；已成→`filled`；已撤/部撤→`canceled`；废单→`rejected`；未知→`unknown`。页面优先显示券商原始状态标签与 `status_msg`。
- 费用：QMT真实成交费用来自回报 `commission`写入镜像成交；更细过户费/印花税以券商对账单为准。真实账户的 `realized_pnl` 不本地臆算，页面显示“以券商回报为准”。

## 5. 自动交易当前边界（必须读）

- **真实 QMT 账户：当前不自动动用资金。** 账户页 QMT 面板明确提示“自动规则需完成连接验证与单独授权后启用”；自动规则表单仅对 **真实人工待办账本 (`manual_live`)** 生效：生成待办订单，不会向券商发单，需你本人官方App成交后回填。
- 为什么不在未验证真实终端前直接开启QMT自动发单：自动入场/止损/目标/移动止损会反复向真实券商提交委托；没有在你的QMT柜台验证连接稳定性、回报时延、部成/撤单/废单状态机之前直接放开，是用真实资金承担软件缺陷风险。必须先完成模拟/小资金单笔试跑与对账，再实现QMT自动执行器（复用同一信号、风控、账户DB与审计，逐笔确认/幂等/熔断）。
- 旧 `PaperBroker` 自动引擎仅保留在测试域验证逻辑；**生产API与页面已下线模拟入口**，`/api/paper`返回410，默认DB不创建模拟账户。`manual_live` 自动规则是真实待办，不是模拟成交。

## 6. 安全与合规清单

- 仅本机 `127.0.0.1` 访问；不对公网暴露；无鉴权，不可端口映射给手机/互联网；跨设备必须加TLS+认证+网络ACL。
- `accounts.meta_json`含完整资金账号与路径，不返回前端完整账号；`quantdesk.db`不要上传/外传。
- 不保存券商登录密码、交易密码、验证码；本终端不自动登录QMT，需要你本人先登录官方终端。
- 所有真实下单/撤单需本人主动点击并二次确认；当前仅LIMIT，无市价、无融资融券自动、无期权期货、无北交所/B股/港股通/可转债。
- 实盘资金账号/路径/委托/成交属于敏感数据；请先小仓核对标的、方向、数量、价格、账户类型、费用和回报。

## 7. 联调验收清单（有真实QMT环境后）

1. 填入真实路径/账号 → 同步成功，核对总资产/可用资金/持仓数量与QMT终端一致；
2. 在QMT终端手动下一笔未成交限价单 → 同步，确认显示为 `broker_external` 且状态一致；
3. 本终端提交1手低风险ETF/股票限价单（远离成交价）→ 确认券商委托号、`submitted`、资金冻结；在QMT撤单或本终端撤单 → 同步确认 `canceled`，资金恢复；
4. 小仓可成交单 → 同步确认 `filled`、成交价/量/费用、持仓可用数量与券商一致；
5. 次日验证可卖数量与T+1；核对审计链；确认断网/关闭终端时本终端fail-closed不重试、不伪造；
6. 通过后再设计QMT自动执行器并加入单日亏损熔断、最大发单次数、人工暂停开关和通知。
