# QuantDesk 开放 API（QMT 执行中介）使用与安全说明

**文档版本：2026-12-31（V3.10 功能，V3.12/V3.13 增加只读 research 端点；SQLite schema 14，开放 API v1）**
**风险声明版本：`2026-12-31-v1`（见 [RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)）**
**适用代码：`quantdesk/open_bridge.py`、`quantdesk/broker_service.py`、`quantdesk/broker_qmt.py`、`quantdesk/main.py`、`quantdesk/db.py`**

> 一句话结论：QuantDesk 现在为“合格用户”提供面向外部程序的 `/api/bridge/v1/*` 开放 API，用于读取本人已绑定的 QMT 实盘账户、同步券商数据，并在通过多层安全开关后提交限价委托/撤单。
> **外部 API 默认关闭；外部交易默认关闭。** 软件仅作为本地研究工具和向券商 QMT 转交指令的执行中介，不构成投资建议，不保证成交或收益，不承担法律允许范围外的责任。启用前必须阅读并确认 [RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)。
> **当前交付环境没有真实 QMT 终端/真实资金账号，未做真实券商联调与真实下单验收。** 所有自动化测试使用 Fake 客户端。

---

## 1. 当前状态与默认开关（最重要）

| 能力 | 默认状态 | 如何开启 | 说明 |
|---|---|---|---|
| 登录后的 API Key 管理、状态、审计查看 | **可用**（需登录会话） | 无需额外开关 | `/api/bridge/status`、`/api/bridge/keys*`、`/api/bridge/trading/*`、`/api/bridge/audit` |
| 管理员绑定 QMT 账户、全局开关、风险限额、总览 | **可用**（需管理员会话） | 无需额外开关 | `/api/admin/bridge/*` |
| 外部只读/同步 API `/api/bridge/v1/*` | **关闭** | 服务端环境变量 `QUANTDESK_OPEN_BRIDGE=1` 并重启 | 未开启时除健康检查外均返回 `403 bridge_disabled`；健康检查返回 `200` 且 `enabled:false` |
| 外部交易（下单、撤单） | **关闭** | 同时满足下列全部条件 | 缺一不可，详见 §3 |
| 管理员全局交易开关 | 默认开启（不熔断） | `POST /api/admin/bridge/trading {"enabled": false}` 可一键熔断 | 关闭后立即拒绝所有 `/api/bridge/v1/orders*` 下单/撤单请求 |
| 用户个人交易开关 | 默认关闭 | 确认当前风险声明后 `POST /api/bridge/trading/enable` | `POST /api/bridge/trading/disable` 一键停用 |
| 账户绑定 | 默认无绑定 | 管理员 `PATCH /api/admin/bridge/accounts/{account_id}` | 未绑定的账户对开放 API 完全不可见 |
| API Key | 需手动创建 | 登录后 `POST /api/bridge/keys` | 明文只返回一次，服务器只存 SHA-256 哈希 + 前缀 |

**外部交易生效的必要条件（全部满足）：**

1. `QUANTDESK_OPEN_BRIDGE=1`（外部接口总开关；默认 `0`）；
2. `QUANTDESK_BRIDGE_TRADING=1`（交易环境开关；默认 `0`）；
3. 管理员全局开关 `bridge_trading_global != "0"`（默认开启，可紧急关闭）；
4. 用户已确认当前风险声明版本（`risk_ack_version == "2026-12-31-v1"`）；
5. 用户个人开关 `bridge_settings.trading_enabled == 1`；
6. 目标账户已由管理员绑定到 API Key 所属用户，且 `accounts.account_type == 'qmt_real'`；
7. API Key 有效、未吊销/过期、具有 `trade` scope，来源 IP 在 `allowed_ips` 中（若配置），且未触发限流/风控限额；
8. 委托参数通过开放接口校验与既有 `broker_service.submit_qmt_order` 校验。

> **为什么外部 API 默认关闭？** 生产/测试机可能通过公网隧道或反向代理访问，开放 API 会扩大攻击面；默认关闭、默认不暴露，是安全默认。`QUANTDESK_OPEN_BRIDGE=0` 时健康检查仍可访问，便于监控。

### 1.1 环境变量清单

| 变量 | 默认 | 作用 |
|---|---|---|
| `QUANTDESK_OPEN_BRIDGE` | `0` | `1/true/yes/on` 开启 `/api/bridge/v1/*` 外部接口；否则除 `/health` 外返回 403 |
| `QUANTDESK_BRIDGE_TRADING` | `0` | `1/true/yes/on` 开启进程级交易门；否则下单/撤单返回 403 `bridge_trading_env_disabled` |
| `QUANTDESK_BRIDGE_TRUST_PROXY` | `0` | 设为 `1` 时从 `X-Forwarded-For` / `CF-Connecting-IP` 取客户端 IP 用于 IP 白名单与审计；**仅在可信反向代理覆盖这些头时开启** |
| `QUANTDESK_BRIDGE_KEY_DAYS` | `30` | 新 API Key 默认有效期（天）；请求可另行指定 1–365 |
| `QUANTDESK_BRIDGE_MAX_ORDER_AMOUNT` | `10000` | 默认单笔最大委托金额（元，`shares*price`） |
| `QUANTDESK_BRIDGE_MAX_DAILY_ORDERS` | `10` | 默认每用户每日真实委托笔数上限 |
| `QUANTDESK_BRIDGE_MAX_DAILY_AMOUNT` | `50000` | 默认每用户每日真实委托金额上限（元） |
| `QUANTDESK_BRIDGE_MAX_POSITION_PCT` | `25` | 默认单票集中度上限（占账户权益 %） |
| `QUANTDESK_BRIDGE_RPM` | `120` | 每个 API Key 每分钟请求数上限 |
| `QUANTDESK_BRIDGE_TRADE_RPM` | `10` | 每个 API Key 每分钟下单/撤单请求数上限 |
| `QUANTDESK_BRIDGE_SYNC_RPM` | `6` | 每个 API Key 每分钟同步请求数上限 |

- 限额优先级：管理员在运行时通过 `PATCH /api/admin/bridge/limits` 设置的值（SQLite `system_settings.bridge_limits_json`）> 环境变量默认值 > 内置保守默认值。
- 环境变量是进程级默认值；管理员运行时可调（在上下限范围内）。**紧急停用请用 `QUANTDESK_BRIDGE_TRADING=0` 或管理员全局开关**，不要依赖改限额。
- `QUANTDESK_ACCESS_TOKEN`（既有共享访问口令）与开放 API 的关系见 §4.5。

---

## 2. 架构

```text
外部程序（Python/脚本/交易机器人等）
        │  HTTPS/本机 HTTP；Authorization: Bearer <API Key> 或 X-API-Key
        ▼
FastAPI  /api/bridge/v1/*            （main.py 挂载 open_bridge.router；仅 API Key 认证）
        │
        ├─ open_bridge.py：API Key 校验/scope/限流/IP 白名单/审计
        ├─ bridge_accounts：管理员把 QMT 实盘账户绑定给用户（归属隔离）
        ├─ bridge_settings：风险声明确认版本/时间、个人交易开关
        ├─ bridge_idempotency：user+client_order_id 幂等、每日限额计数
        ├─ api_audit：用户/Key 维度访问审计（普通 SQLite 表）
        ├─ audit_logs：关键操作哈希链审计（db.audit）
        │
        ├─ 只读：account snapshot / 同步：broker_service.sync_qmt_account
        └─ 下单/撤单：broker_service.submit_qmt_order / cancel_qmt_order
                              │
                              ▼
                   broker_qmt.QmtClient（xtquant）
                              │
                              ▼
                   本机已登录的 QMT/miniQMT 终端 → 券商柜台
```

- **不新增独立交易引擎。** 下单/撤单复用现有 `broker_service` 与 `QmtClient`；真实成交只在券商 `query_stock_trades` 返回后由既有同步逻辑写入 `fills`，开放接口不会伪造成交或持仓。
- **不修改既有全局账户模型。** `accounts` 表仍是管理员管理的全局实盘账户；开放 API 通过 `bridge_accounts(account_id, user_id)` 建立“桥接归属”，未绑定即不可见；绑定到用户 A 后，即使用户 B 是管理员，其 API Key 也不能访问该账户（管理员仍可通过既有登录后台 `/api/accounts` 操作）。
- **schema 14 新增表**（`quantdesk/db.py`，`CREATE TABLE IF NOT EXISTS`，旧库启动时自动迁移，保留数据）：
  - `api_keys`：`id, user_id, label, key_prefix, key_hash, scopes_json, allowed_ips_json, created_at, expires_at, revoked_at, last_used_at, last_used_ip, rotated_at`
  - `bridge_settings`：`user_id, trading_enabled, risk_ack_version, risk_ack_at, risk_ack_source, risk_ack_ip, updated_at`
  - `bridge_accounts`：`account_id, user_id, bound_by, bound_at`
  - `bridge_idempotency`：`user_id, client_order_id, endpoint, account_id, request_hash, amount, status, http_status, order_id, broker_order_id, response_json, error_code, created_at, updated_at`（`UNIQUE(user_id, client_order_id)`）
  - `api_audit`：`ts, user_id, key_id, method, path, status, ip, detail_json`

---

## 3. 启用与关闭（操作步骤）

> **资格与合规先于开关：** 用户必须自行向券商申请 QMT/miniQMT 权限、自行完成验资/适当性/程序化交易报备、使用自有真实资金账号，并阅读确认 [RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)。QuantDesk 不代开账户、不代客理财、不接收资金、不保证 QMT 权限获批；开关默认关闭不代表建议启用。真实链路审计与真实验收步骤见 [QMT_REAL_ACCEPTANCE.md](QMT_REAL_ACCEPTANCE.md)。

### 3.1 启动服务端

在**启动 QuantDesk 的同一进程环境**中设置变量（示例 PowerShell）：

```powershell
# 仅开启外部只读/同步 API（推荐先这样验证）
$env:QUANTDESK_OPEN_BRIDGE = "1"
$env:QUANTDESK_BRIDGE_TRADING = "0"
# 启动 QuantDesk（按你的实际启动方式）
.\QuantDesk.exe
```

开启外部交易（在完成风险审阅、QMT 测试和券商确认之后）：

```powershell
$env:QUANTDESK_OPEN_BRIDGE = "1"
$env:QUANTDESK_BRIDGE_TRADING = "1"
.\QuantDesk.exe
```

- 启动时会自动执行 schema 迁移到 14，并记录启动日志（外部接口/交易环境/全局开关/schema 版本）。启动日志不含 Key、资金账号或终端路径。
- 如生产/打包版通过 `start-quantdesk.cmd` 或计划任务/服务启动，请把变量写入对应启动脚本/服务环境；仅设置当前终端窗口不会影响已在运行的服务。
- 健康检查：`GET /api/bridge/v1/health`。`enabled=true` 才表示外部接口已开启；`trading.available=true` 仅表示进程级交易门（开放 API + 环境变量 + 管理员开关）已满足，**仍需用户确认/个人开关/账户绑定/Key 权限**。

### 3.2 管理员绑定 QMT 账户到用户

账户需先在 QuantDesk 中登记为 `qmt_real`（见 [BROKER_QMT.md](BROKER_QMT.md)），并成功同步过券商数据。然后管理员登录会话调用：

```http
PATCH /api/admin/bridge/accounts/qmt_xxxxxxxx
Authorization: Bearer <管理员会话令牌>
Content-Type: application/json

{"user_id": "usr_xxxxxxxxxxxx"}
```

- 只能绑定 `qmt_real` 账户；`manual_live`、`paper`、已下线 sim 均返回 `400 account_type_not_allowed`。
- `{"user_id": null}` 解除绑定；解绑后该账户立即对开放 API 不可见，但不会影响既有订单/持仓数据。
- 管理员会话可通过既有 `/admin` 或 `/api/auth/login` 获取；**不要用 API Key 调用 `/api/bridge/*` 管理接口**（管理接口不接受 API Key）。

### 3.3 用户确认风险声明并开启个人开关

登录用户会话：

```http
POST /api/bridge/trading/ack
Content-Type: application/json

{"ack_version": "2026-12-31-v1", "confirm": true}
```

```http
POST /api/bridge/trading/enable
```

- 未确认或版本不匹配：不能 enable，下单/撤单返回 `403 risk_ack_required`。
- `{"confirm": false}` 返回 `400 risk_ack_not_confirmed`；错误版本返回 `400 risk_ack_version_mismatch`。
- 一键停用（建议随时可用）：`POST /api/bridge/trading/disable`。
- 确认记录：`bridge_settings` + `audit_logs`（`bridge.risk_ack`，包含 ack_version/user_id/时间/来源/IP）+ `api_audit`。

### 3.4 创建 API Key

```http
POST /api/bridge/keys
Authorization: Bearer <用户会话令牌>
Content-Type: application/json

{
  "label": "my-trading-bot",
  "scopes": ["read", "trade"],
  "expires_in_days": 30,
  "allowed_ips": ["127.0.0.1"]
}
```

- 响应 `201`，`api_key` 字段为明文，**只返回这一次**；随后只能看到 `key_prefix`（前 12 字符）。
- 默认 scope 为 `["read"]`（最小权限）；需要下单/撤单才加 `"trade"`。建议为只读程序和交易程序分别创建独立 Key。
- 默认有效期 30 天，可请求 1–365 天；同一用户最多 10 个有效 Key（不含已吊销/已过期）。
- `allowed_ips` 可留空；支持 IPv4/IPv6 与 CIDR（如 `203.0.113.0/24`），最多 20 条。配置后来源 IP 不在列表内返回 `403 ip_not_allowed`。
- 列表：`GET /api/bridge/keys`；轮换：`POST /api/bridge/keys/{key_id}/rotate`（旧 Key 立即失效，新明文只返回一次）；吊销：`DELETE /api/bridge/keys/{key_id}`。

### 3.5 管理员全局开关与限额

```http
POST /api/admin/bridge/trading
Authorization: Bearer <管理员会话令牌>
Content-Type: application/json

{"enabled": false}
```

```http
PATCH /api/admin/bridge/limits
Authorization: Bearer <管理员会话令牌>
Content-Type: application/json

{
  "max_order_amount": 10000,
  "max_daily_orders": 10,
  "max_daily_amount": 50000,
  "max_position_pct": 25,
  "requests_per_minute": 120,
  "trade_requests_per_minute": 10,
  "sync_requests_per_minute": 6
}
```

- 全局开关默认 `enabled=true`（不熔断）；`enabled=false` 后，所有外部下单/撤单立即返回 `403 bridge_trading_kill_switch`。
- 限制字段可部分提交；越界返回 `422 invalid_request`（Pydantic 范围校验）或 `400 invalid_limit`。
- 管理员总览：`GET /api/admin/bridge/overview`（含环境开关、限额、Key 摘要（无哈希/明文）、账户绑定、用户风险确认/开关状态、最近 `api_audit` 与 `bridge.*` 审计事件）。
- 管理员吊销任意 Key：`DELETE /api/admin/bridge/keys/{key_id}`。

### 3.6 一键停用/紧急处置

| 处置 | 接口/方式 | 效果 |
|---|---|---|
| 用户个人停用 | `POST /api/bridge/trading/disable` | 该用户后续外部下单/撤单全部 403 `trading_disabled`；只读/同步仍可用 |
| 管理员全局熔断 | `POST /api/admin/bridge/trading {"enabled": false}` | 所有用户后续外部下单/撤单全部 403 `bridge_trading_kill_switch`；只读/同步仍可用 |
| 进程级关闭交易 | 设置 `QUANTDESK_BRIDGE_TRADING=0` 并重启 | 所有外部下单/撤单 403 `bridge_trading_env_disabled` |
| 关闭外部 API | 设置 `QUANTDESK_OPEN_BRIDGE=0` 并重启 | 除健康检查外全部 403 `bridge_disabled` |
| 吊销 Key | 用户/管理员 DELETE Key | 使用该 Key 的请求立即 401 `api_key_revoked` |
| 解绑账户 | 管理员 `PATCH ... {"user_id": null}` | 该账户立即对开放 API 不可见 |

> **重要：** 上述任何停用都只阻止 QuantDesk 继续接受开放 API 请求，**不会自动撤销、平仓或修改已经在券商/QMT 的委托**。已存在的委托请到 QMT/券商官方终端或 QuantDesk 的账户界面处理。停用期间如需撤单，请使用 QMT/界面；开放 API 的撤单同样受开关限制。

---

## 4. 认证、权限与安全机制

### 4.1 外部 API 认证

- 方式 A：`Authorization: Bearer <api_key>`
- 方式 B：`X-API-Key: <api_key>`
- 两者同时提供且不同 → `401 conflicting_api_key_headers`；同时提供且相同 → 允许。
- 缺失 → `401 missing_api_key`；不存在 → `401 invalid_api_key`；已过期 → `401 api_key_expired`；已吊销 → `401 api_key_revoked`；所属用户被停用 → `401 user_disabled`。
- Key 格式：`qdb_<16位随机hex>_<43字符随机secret>`。数据库仅存 `SHA-256(完整 key)` 与展示前缀（前 12 字符）；不存明文、不可找回。创建/轮换时响应中的 `api_key` 是唯一一次明文。
- `last_used_at/last_used_ip` 在成功校验后更新（最多每 30 秒写一次，首次必写）。

### 4.2 scope

| scope | 允许的外部端点 |
|---|---|
| `read` | 账户列表/详情、触发同步、订单查询、`signals/latest`、`research/high-board` |
| `trade` | `POST /orders`（含 `dry_run`）、`POST /orders/{id}/cancel` |

- 只读 Key 调下单/撤单 → `403 insufficient_scope`；仅有 `trade` 的 Key 调 GET 查询 → `403 insufficient_scope`。
- 建议：只读程序使用 `["read"]`；交易程序使用 `["read","trade"]` 或单独的 `["trade"]`。**不要**把 `trade` Key 放进浏览器前端、移动端或不可信脚本。

### 4.3 会话与管理接口

- `/api/bridge/status`、`/api/bridge/trading/*`、`/api/bridge/keys*`、`/api/bridge/audit` 使用既有登录会话（`Authorization: Bearer <session_token>`），**不接受 API Key**。
- `/api/admin/bridge/*` 还需 `role=admin`（既有管理中间件强制）；普通用户调用返回 403。
- 管理/审计响应均带 `Cache-Control: no-store`；不返回 Key 哈希、明文或完整资金账号。

### 4.4 速率限制

- 每个 API Key：`requests_per_minute`（默认 120）通用限流；`trade_requests_per_minute`（默认 10）下单/撤单限流；`sync_requests_per_minute`（默认 6）同步限流。窗口为 60 秒滑动窗口，超限返回 `429 rate_limited` + `Retry-After`。
- 认证失败：每个来源 IP 每分钟最多 30 次失败，超过后返回 `429 rate_limited`（不查库）。
- 限额是**进程内内存计数**，重启清零，多进程/多实例不共享；公网部署建议叠加 Cloudflare/WAF 或反向代理限流。
- 每日订单数/金额限制是 SQLite 持久化的（Asia/Shanghai 自然日 00:00 重置），重启不清零。

### 4.5 与 `QUANTDESK_ACCESS_TOKEN` 的关系

- `/api/bridge/v1/*` 外部接口**只使用 API Key 认证**，不再要求 `QUANTDESK_ACCESS_TOKEN` 或登录会话；即使服务端设置了共享访问口令，外部程序也只需 API Key（仍受 IP 白名单/限流/风控约束）。
- `/api/bridge/*` 管理接口与 `/api/admin/bridge/*` 仍受既有共享口令（如启用）和登录会话/管理员校验保护。
- 如果你希望共享口令也保护开放 API，当前版本不提供该叠加；请通过关闭外部 API、仅回环监听、反向代理访问控制等方式实现。

### 4.6 客户端 IP 与 IP 白名单

- 默认 `request.client.host`（TCP 对端）。若 QuantDesk 部署在 Cloudflare Tunnel/反向代理后，对端可能是 `127.0.0.1`，此时 IP 白名单只能看到本机，**不要把 `127.0.0.1` 当作公网用户白名单**。
- 仅在可信代理**覆盖/追加** `X-Forwarded-For` 或 `CF-Connecting-IP` 且直连源站不可绕过时，才设置 `QUANTDESK_BRIDGE_TRUST_PROXY=1`。否则客户端可伪造头部绕过 IP 白名单。
- 公网暴露的最小建议：仅本机/内网监听或严格网络 ACL、HTTPS、独立只读 Key、短有效期、IP 白名单、限流、监控、定期轮换/吊销；外部交易非必要不开启。

---

## 5. 端点清单

### 5.1 外部 API（`/api/bridge/v1/*`，API Key）

| 方法 | 路径 | 权限 | 说明 |
|---|---|---|---|
| GET | `/api/bridge/v1/health` | 无 | 无需敏感信息；返回启用状态、版本、风险声明摘要、进程级交易门状态。即使外部 API 关闭也返回 200（`enabled:false`） |
| GET | `/api/bridge/v1/accounts` | `read` | 仅返回调用者（API Key 所属用户）被管理员绑定的 `qmt_real` 账户摘要，脱敏 |
| GET | `/api/bridge/v1/accounts/{account_id}` | `read` | 返回该账户资产/持仓/委托/成交/同步状态摘要，脱敏；未绑定/非本人 → 403/404 |
| POST | `/api/bridge/v1/accounts/{account_id}/sync` | `read` | 触发既有 `broker_service.sync_qmt_account`，拉取 QMT 真实资产/持仓/委托/成交并写入本地镜像 |
| POST | `/api/bridge/v1/orders` | `trade` | 限价单（LIMIT）；必须带 `client_order_id`；支持 `dry_run` |
| GET | `/api/bridge/v1/orders/{order_id}` | `read` | 查询本人已绑定账户的订单及券商状态（脱敏） |
| POST | `/api/bridge/v1/orders/{order_id}/cancel` | `trade` | 撤单；校验订单归属与可撤状态；不自动重试 |
| GET | `/api/bridge/v1/signals/latest` | `read` | 仅返回当前用户自己的 `rule_trade_plans` 研究计划（**非投资建议，不会自动执行**） |
| GET | `/api/bridge/v1/research/high-board` | `read` | 只读 C2 高标极热/卡位新龙头 paper 信号（热度 k/60、计划、前瞻 paper 汇总、研究证据/风险）；`auto_order=false`，不构成投资建议、不会自动下单；需另行显式调用 `POST /orders` |

### 5.2 用户管理接口（登录会话）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/bridge/status` | 返回外部接口/交易开关/块原因/限额/今日用量/Key 摘要/绑定账户/风险声明版本 |
| POST | `/api/bridge/accounts/{account_id}/probe` | 只读真实 QMT 探针：真实连接/订阅/查询资产/持仓/委托/成交，**不发送委托/撤单、不写账户镜像**；仅本人已绑定且为 `qmt_real` 的账户；返回 `probe{ok,stage,connected,subscribed,asset,positions_count,orders_count,trades_count,error...}` |
| POST | `/api/bridge/trading/ack` | 确认风险声明；`{"ack_version":"2026-12-31-v1","confirm":true}` |
| POST | `/api/bridge/trading/enable` | 开启个人交易开关（需当前 ack） |
| POST | `/api/bridge/trading/disable` | 一键停用个人交易开关 |
| GET | `/api/bridge/keys` | 列出自己的 Key（仅前缀/元数据，无明文/哈希） |
| POST | `/api/bridge/keys` | 创建 Key，明文仅返回一次（201） |
| POST | `/api/bridge/keys/{key_id}/rotate` | 轮换自己的 Key；旧 Key 立即失效 |
| DELETE | `/api/bridge/keys/{key_id}` | 吊销自己的 Key（幂等） |
| GET | `/api/bridge/audit?limit=50` | 查看自己的 `api_audit` 与 `bridge.*` 哈希链审计事件（`limit` 1–200） |

### 5.3 管理员接口（管理员会话）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/admin/bridge/overview` | 环境开关、限额、全部 Key 摘要、账户绑定、用户确认/开关状态、最近审计 |
| POST | `/api/admin/bridge/accounts/{account_id}/probe` | 管理员只读真实 QMT 探针；仅 `qmt_real`，不发送委托/撤单、不写账户镜像 |
| POST | `/api/admin/bridge/trading` | 全局交易开关（`{"enabled": false}` 紧急熔断） |
| PATCH | `/api/admin/bridge/limits` | 调整风险限额（部分字段） |
| PATCH | `/api/admin/bridge/accounts/{account_id}` | 绑定/解绑 QMT 账户到用户（`{"user_id": "usr_..."}` / `null`） |
| DELETE | `/api/admin/bridge/keys/{key_id}` | 吊销任意用户 Key |

> UI 集成注意：`GET /api/bridge/status` 已包含渲染“开放 API”面板所需的全部字段（`external_api.enabled`、`trading.effective/block_reasons/risk_ack_*`、`limits`、`usage_today`、`keys`、`bound_accounts`、`qmt_runtime{installed,version,import_ok,import_error,terminal_detected,ready_for_connection}`、`qmt_probe_endpoint`）。管理端还需要绑定账户入口（调用 `PATCH /api/admin/bridge/accounts/{id}`）和只读探针入口（`POST /api/admin/bridge/accounts/{id}/probe`）；全局开关/限额在 `/api/admin/bridge/overview` 中。状态中的 `trading.block_reasons` 顺序即为下方错误码；UI 应展示中文映射并引导用户完成 ack → enable。探针是实际连接测试，可能耗时数秒，失败时 HTTP 仍为 200 但 `ok=false`（`probe.error.stage/message` 说明真实原因，如未安装/路径不存在/终端未登录/订阅失败/超时）。

---

## 6. 快速开始（curl 示例）

以下示例默认服务地址 `http://127.0.0.1:8765`；请替换 `<SESSION_TOKEN>`（登录会话）、`<ADMIN_SESSION_TOKEN>`、`<API_KEY>`、`<ACCOUNT_ID>`、`<USER_ID>`。Windows 使用 `curl.exe` 或在 PowerShell 中注意引号。

### 6.1 获取会话（可用已有登录流程）

```bash
curl -s -X POST http://127.0.0.1:8765/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"your-user","password":"your-password","device_id":"my-script"}'
# 响应中 token 为会话令牌，仅用于管理接口
```

### 6.2 管理员绑定 QMT 账户

```bash
curl -s -X PATCH http://127.0.0.1:8765/api/admin/bridge/accounts/qmt_xxxxxxxx \
  -H "Authorization: Bearer $ADMIN_SESSION_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"user_id":"usr_xxxxxxxxxxxx"}'
```

### 6.3 用户确认风险并开启

```bash
curl -s -X POST http://127.0.0.1:8765/api/bridge/trading/ack \
  -H "Authorization: Bearer $USER_SESSION_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"ack_version":"2026-12-31-v1","confirm":true}'

curl -s -X POST http://127.0.0.1:8765/api/bridge/trading/enable \
  -H "Authorization: Bearer $USER_SESSION_TOKEN"
```

### 6.4 创建 Key

```bash
curl -s -X POST http://127.0.0.1:8765/api/bridge/keys \
  -H "Authorization: Bearer $USER_SESSION_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"label":"my-bot","scopes":["read","trade"],"expires_in_days":30}'
# 响应: {"ok":true,"api_key":"qdb_...","key":{...}}
```

### 6.5 外部只读与同步

```bash
curl -s http://127.0.0.1:8765/api/bridge/v1/health

curl -s http://127.0.0.1:8765/api/bridge/v1/accounts \
  -H "Authorization: Bearer $API_KEY"

curl -s http://127.0.0.1:8765/api/bridge/v1/accounts/qmt_xxxxxxxx \
  -H "X-API-Key: $API_KEY"

curl -s -X POST http://127.0.0.1:8765/api/bridge/v1/accounts/qmt_xxxxxxxx/sync \
  -H "Authorization: Bearer $API_KEY"
```

### 6.6 dry-run（仅本地校验，不下单）

```bash
curl -s -X POST http://127.0.0.1:8765/api/bridge/v1/orders \
  -H "Authorization: Bearer $API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{
    "client_order_id": "bot-20261231-0001",
    "account_id": "qmt_xxxxxxxx",
    "symbol": "sz000088",
    "side": "buy",
    "shares": 100,
    "price": 5.00,
    "order_type": "LIMIT",
    "reason": "dry run",
    "dry_run": true
  }'
```

- dry_run 仍要求 trade scope + 全部交易开关开启；返回校验结果、预估金额/费用、当前限额与今日用量。
- **不下单、不写订单、不占用幂等键、不计入当日订单数/金额**；真实下单会再次走全部校验。
- 即使 dry_run 通过，真实下单时券商仍可能因价格、权限、资金、可卖数量等拒绝；以券商回报为准。

### 6.7 真实限价委托

把同一个 body 的 `dry_run` 去掉或设为 `false`，并换一个新的 `client_order_id`（例如 `bot-20261231-0002`）：

```bash
curl -s -X POST http://127.0.0.1:8765/api/bridge/v1/orders \
  -H "Authorization: Bearer $API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{
    "client_order_id": "bot-20261231-0002",
    "account_id": "qmt_xxxxxxxx",
    "symbol": "000088",
    "side": "buy",
    "shares": 100,
    "price": 5.00,
    "order_type": "LIMIT",
    "reason": "外部程序委托"
  }'
```

成功响应示例（字段可能随版本增加；以下为结构示例）：

```json
{
  "ok": true,
  "dry_run": false,
  "order_id": "qord_0123456789ab",
  "broker_order_id": 9001,
  "status": "submitted",
  "client_order_id": "bot-20261231-0002",
  "account_id": "qmt_xxxxxxxx",
  "symbol": "sz000088",
  "side": "buy",
  "shares": 100,
  "price": 5.0,
  "order_type": "LIMIT",
  "source": "bridge_api",
  "sync_ok": true,
  "sync_error": null,
  "usage_today": {"orders": 1, "amount": 500.0},
  "idempotent_replay": false,
  "broker_response_required": true,
  "notice": "委托已发送至 QMT 券商柜台；本地 status=submitted 仅表示已报，是否成交、部分成交或撤单成功均以券商回报为准。软件不保证成交，不会在券商确认前记入成交或持仓。",
  "disclaimer": {
    "version": "2026-12-31-v1",
    "summary": "QuantDesk 仅为本地研究工具与向券商转交委托的执行中介……",
    "document": "docs/RISK_DISCLAIMER.md",
    "broker_of_record": "以券商回报为准",
    "notice": "软件仅为本地研究工具与执行中介，不构成投资建议、不保证成交或收益；委托、成交、费用、税费与损失由用户自行承担，最终状态以券商回报为准。"
  },
  "request_id": "breq_0123456789abcdef",
  "as_of": "2026-12-31T20:00:00+08:00"
}
```

- `status=submitted` 仅表示**券商已受理/已报**（视券商回报），不代表成交。
- 成交/部分成交/撤单/废单最终由券商回报决定，通过 `GET /orders/{order_id}` 或同步后查看；本地不会在券商确认成交前写 `fills`。
- `sync_ok=false` 表示委托已发送但委托后的自动同步失败；`sync_error` 已脱敏路径/账号/长数字；请稍后手动调用同步或查询。

### 6.8 幂等重放与冲突

- 相同用户 + 相同 `client_order_id` + 相同规范化请求体（账户、代码、方向、股数、价格、`order_type`、`reason`、`dry_run`）：返回第一次结果（成功或失败均如此），响应带 `"idempotent_replay": true`，**不会再次调用券商**。
- 相同 `client_order_id` 但任一字段不同 → `409 idempotency_conflict`，不覆盖原记录、不下单。
- 原请求仍处理中 → `409 idempotency_in_progress`；不要重复下单，先查询/同步核对。
- 重放不要求当前交易开关仍开启（但 API Key 仍需有效、有 trade scope、通过限流）；如果原请求失败，重放返回相同的失败结果，**不会自动重试**。
- 建议：外部程序用稳定、可重放的业务单号作为 `client_order_id`，超时后先用 GET 或同步核对，不要直接换新 ID 重复下单。

### 6.9 查询与撤单

```bash
curl -s http://127.0.0.1:8765/api/bridge/v1/orders/qord_0123456789ab \
  -H "Authorization: Bearer $API_KEY"

curl -s -X POST http://127.0.0.1:8765/api/bridge/v1/orders/qord_0123456789ab/cancel \
  -H "Authorization: Bearer $API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"reason":"策略撤单"}'
```

- 撤单成功响应 `status="cancel_requested"`，仅表示撤单请求已发送；最终是否撤单成功以券商回报为准。撤单会触发既有同步（若同步失败仍返回请求已发送，请核对）。
- 可撤状态集合与 `broker_service.cancel_qmt_order` 一致：`submitted / partial / pending_submit / unknown`；已成交、已撤、废单、失败等返回 `409 order_not_cancelable`。
- 仅可撤**本人已绑定 QMT 账户**下的订单；非本人账户订单返回 `403 order_not_owned`，订单不存在返回 `404 order_not_found`。
- 不自动重试；重复撤单请先查询状态并按需人工处理。

### 6.10 研究计划

```bash
curl -s 'http://127.0.0.1:8765/api/bridge/v1/signals/latest?limit=20' \
  -H "X-API-Key: $API_KEY"
```

- 仅返回调用者自己的 `rule_trade_plans`（最近 20 条，最多 50），不会返回其他用户数据。
- 响应含 `"scope":"own_rule_trade_plans"` 与明确提示：**仅研究计划，不构成投资建议，不保证收益，不会自动下单**。
- 当前不返回 `signal_review` 的全市场前瞻核对/高分散研究结果；如需可后续扩展或由 UI 集成。

### 6.11 轮换与吊销

```bash
curl -s -X POST http://127.0.0.1:8765/api/bridge/keys/key_xxxxxxxx/rotate \
  -H "Authorization: Bearer $USER_SESSION_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"expires_in_days":30}'

curl -s -X DELETE http://127.0.0.1:8765/api/bridge/keys/key_xxxxxxxx \
  -H "Authorization: Bearer $USER_SESSION_TOKEN"
```

### 6.12 管理员紧急停用

```bash
curl -s -X POST http://127.0.0.1:8765/api/admin/bridge/trading \
  -H "Authorization: Bearer $ADMIN_SESSION_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"enabled":false}'
```

---

## 7. 订单语义与风控规则

### 7.1 允许范围

- **仅限价单**：`order_type` 必须为 `"LIMIT"`，缺省或 `"MARKET"` 均返回 `422 invalid_request`。
- **仅 QMT 实盘账户**：目标账户必须由管理员绑定给调用者且 `account_type='qmt_real'`；拒绝 `manual_live`、`paper`、`sim`。
- **仅本人账户**：账户必须绑定到 API Key 所属用户；未绑定/绑定给他人 → `403 account_not_owned`；不存在 → `404 account_not_found`。
- 代码格式：6 位沪深代码（`600000` → `sh600000`；`000001` → `sz000001`）或 `sh`/`sz` 前缀 8 位（`sh600000`、`sz000088`），也接受 `000001.SZ` / `600000.SH` 形式；不支持北交所、B股、港股通、可转债。未知代码最终由券商拒绝。
- 方向：`buy` / `sell`；股数：正整数（Pydantic 拒绝布尔值、负数、超 1000 万股）；价格：>0 且 ≤1,000,000，按 3 位小数舍入；`reason` ≤200 字符；`client_order_id` 1–64 位，仅字母/数字/`_.:-`。
- **必须已成功同步券商数据**（`broker_sync.fetched_at` 存在）；否则 `409 account_not_synced`。

### 7.2 复用的既有校验（与 `broker_service.submit_qmt_order` 一致）

1. 账户配置存在（资金账号/终端目录）；凭证/路径在服务端内部使用，响应不返回。
2. 已成功同步券商资产/持仓；否则拒绝，**不创建订单**。
3. 股数规则：
   - 科创板（`sh688`）：买入/卖出至少 200 股，之后 1 股递增（沿用现有规则；不满足 → `400 invalid_lot_size`）；
   - 其他 A 股/场内基金：100 股整数倍（沿用 `_lot_rule`）。
4. 买入：按 `shares*price + 估算费用` 校验券商同步可用资金；不足 → `400 risk_insufficient_funds`。
5. 卖出：按券商同步的 `available_shares` 校验可卖数量（真实 T+1，当日买入不可卖）；不足 → `400 risk_insufficient_position`。
6. 账户自动规则单票上限（`accounts.auto_max_position_pct`，默认 25%）：`existing_position_value + this_order_amount <= equity * pct`；否则 `400 risk_account_position_cap`（`broker_service` 也会再次检查）。
7. 买入时若本地行情快照可用且标的 `reason` 含 `停牌/ST/新股/涨停/跌停`，与 Web 手动下单一致拒绝（`400 risk_market_status`）；不使用/不保证实时涨跌停计算，最终以券商/交易所规则为准。
8. 真实委托仍调用 `broker_service.submit_qmt_order`，其内部再次完成全部校验并写入 `orders`/审计；`source="bridge_api"`，`plan_json` 含 `client_order_id/user_id/key_id/key_prefix` 用于关联。

### 7.3 开放接口新增的风控限额（默认保守，可配置）

| 限额 | 默认 | 作用域 | 说明 |
|---|---|---|---|
| `max_order_amount` | 10,000 元 | 单笔 | `shares * price`；买卖均适用；超过 → `400 risk_max_order_amount` |
| `max_daily_orders` | 10 笔 | 每用户/自然日 | 统计 `bridge_idempotency` 当日所有真实下单尝试（含失败/状态未知/处理中；`dry_run` 不计）；达到 → `429 risk_daily_order_limit` |
| `max_daily_amount` | 50,000 元 | 每用户/自然日 | 当日已记录真实委托金额 + 本单金额；超过 → `429 risk_daily_amount_limit` |
| `max_position_pct` | 25% | 账户/单票（买入） | `existing_position_value + 在途未成交买单金额 + 本单金额 <= equity * pct`；超过 → `400 risk_position_concentration`；比既有账户上限更严格或更宽，账户自动规则上限仍独立生效 |
| `requests_per_minute` | 120 | 每 API Key | 所有 v1 请求（认证后） |
| `trade_requests_per_minute` | 10 | 每 API Key | `/orders` 与撤销端点 |
| `sync_requests_per_minute` | 6 | 每 API Key | `/accounts/{id}/sync` |

- 每日统计按 Asia/Shanghai 自然日；以 `bridge_idempotency.created_at` 为准，**跨账户累计到用户**，不因重启清零；同一 `client_order_id` 重放不重复计数。
- 失败/状态未知的下单也占用当日笔数与金额（保守），避免失败重试绕过限额；`dry_run` 与本地校验拒绝（未创建幂等记录）不占用。
- “单票集中度”的在途买单包含该账户同标的、本地 `orders` 中状态为 `pending_manual/pending_submit/submitting/submitted/partial/unknown` 的未成交买入剩余金额（不区分手动/API 来源）。因此本接口比既有 `submit_qmt_order` 多一层在途买单集中度约束。
- 所有限额均为“降低风险”而非“保证不超限”；并发多进程/多实例不在锁/限流保护内（见 §14）。

### 7.4 dry_run 语义

- 仍要求：有效 API Key + `trade` scope + 全部交易开关 + 本人已绑定 `qmt_real` 账户。
- 执行与真实下单相同的本地校验（账户同步状态、股数、资金、可卖、单票集中度、账户上限、单笔/单日限额、行情状态、代码格式等），但**不创建订单、不连接券商、不占用幂等键、不计入当日订单/金额、不写 `bridge.order_submitted`**；会写 `bridge.order_dry_run` 审计与 `api_audit`。
- `dry_run` 不参与幂等键：先用同一 `client_order_id` 做 dry_run 后，再用同一 ID 真实下单是允许的（建议仍使用新 ID 更清晰）。
- dry_run 通过不代表券商一定接受。

### 7.5 幂等、重试与“状态未知”

- 幂等键：`(user_id, client_order_id)`；请求哈希包含规范化后的 `account_id/symbol/side/shares/price/order_type/reason/dry_run`。
- 关键顺序：认证→scope→限流→（已有记录：相同 payload 返回存储结果/不同 payload 返回冲突）→交易开关→账户归属→校验→（订单锁内）复查→预占幂等记录→调用 `broker_service.submit_qmt_order`→持久化结果。
- **无论成功/失败，都不会自动重试下单**。失败响应会带 `error.details.retryable=false`；状态未知时 `may_have_reached_broker=true`，必须先用 GET/同步/券商终端核对。
- 极端情况下（进程在调用券商期间崩溃），幂等记录可能停留在 `in_progress`，后续重放返回 `409 idempotency_in_progress`，绝不二次下单；需人工/上游核对券商后使用新的 `client_order_id` 或联系管理员处理。不要直接删除数据库记录。
- `broker_service` 产生的 `orders.error` 可能包含本地诊断文本；开放 API 不返回原始错误，只返回脱敏摘要（`<path>`、`****` 等），并在账户/订单响应中仅暴露 `has_error`/`last_error_present`。

### 7.6 撤单

- 权限：`trade` scope + 全部交易开关 + 本人已绑定 `qmt_real` 账户下的订单（不限制来源；即该账户下手动/API/券商外部导入的订单均可撤，符合账户归属模型）。
- 可撤状态：`submitted/partial/pending_submit/unknown` 且存在券商委托号；否则 `409 order_not_cancelable`。
- 调用 `broker_service.cancel_qmt_order`，成功后自动同步；最终状态以券商回报为准。重复撤单不会自动重试。
- `trade_requests_per_minute` 同样限流，`api_audit` 记录，成功写 `bridge.cancel_requested`，失败写 `bridge.cancel_failed`。

---

## 8. 错误响应格式与错误码

### 8.1 统一错误格式（桥接口）

```json
{
  "ok": false,
  "error": {
    "code": "risk_max_order_amount",
    "message": "单笔委托金额 ¥20,000.00 超过开放接口单笔上限 ¥10,000.00；……",
    "details": {"amount": 20000.0, "limit": 10000.0},
    "request_id": "breq_0123456789abcdef"
  },
  "disclaimer": {
    "version": "2026-12-31-v1",
    "summary": "……",
    "document": "docs/RISK_DISCLAIMER.md",
    "broker_of_record": "以券商回报为准",
    "notice": "……"
  },
  "as_of": "2026-12-31T20:00:00+08:00"
}
```

- 请求体字段类型/范围错误（Pydantic）返回 `422`，`error.code="invalid_request"`，`details.errors` 仅含 `loc/msg/type`，不回显原始输入；其他路径的既有 422 行为保持不变。
- 管理接口未登录/非管理员可能仍由既有中间件返回 `{"detail": "..."}`（401/403），这是既有行为；进入桥路由后的业务错误使用上述格式。

### 8.2 错误码表

| code | HTTP | 含义/处理 |
|---|---|---|
| `bridge_disabled` | 403 | 外部接口未开启：设置 `QUANTDESK_OPEN_BRIDGE=1` 并重启（健康检查仍 200/enabled=false） |
| `missing_api_key` | 401 | 缺少 `Authorization: Bearer` 或 `X-API-Key` |
| `invalid_api_key` | 401 | Key 不存在/错误 |
| `api_key_expired` | 401 | Key 过期，请轮换/新建 |
| `api_key_revoked` | 401 | Key 已吊销 |
| `user_disabled` | 401/400 | 用户被停用（外部 401；管理员绑定到停用用户 400） |
| `conflicting_api_key_headers` | 401 | 两个 Key 头同时提供且不一致 |
| `insufficient_scope` | 403 | Key 缺少所需 scope（read/trade） |
| `ip_not_allowed` | 403 | 来源 IP 不在该 Key 的 `allowed_ips` |
| `rate_limited` | 429 | 超过通用/交易/同步/认证失败限流；按 `Retry-After` 等待 |
| `bridge_trading_env_disabled` | 403 | 服务端 `QUANTDESK_BRIDGE_TRADING` 未开启 |
| `bridge_trading_kill_switch` | 403 | 管理员全局交易熔断 |
| `trading_disabled` | 403 | 用户个人交易开关关闭 |
| `risk_ack_required` | 403 | 用户未确认当前风险声明版本（或版本过旧） |
| `risk_ack_not_confirmed` | 400 | ack 请求未带 `confirm=true` |
| `risk_ack_version_mismatch` | 400 | ack 版本不是当前版本 |
| `account_not_found` | 404 | 账户/订单不存在（账户路径） |
| `account_not_owned` | 403 | 账户未绑定到当前 API Key 所属用户 |
| `account_type_not_allowed` | 403/400 | 仅允许 `qmt_real`（账户端点 403；管理员绑定 400） |
| `account_not_synced` | 409 | 尚未成功同步券商数据；先同步 |
| `account_config_invalid` | 409 | 账户缺少 QMT 资金账号/终端目录配置；先在界面重新登记 |
| `invalid_symbol` | 400 | 代码格式/市场不支持 |
| `invalid_lot_size` | 400 | 股数不符合板块/科创板规则 |
| `invalid_order` | 400 | 订单参数无效（价格、股数、方向等） |
| `risk_market_status` | 400 | 本地行情快照显示停牌/ST/新股/涨停/跌停等，拒绝买入 |
| `risk_max_order_amount` | 400 | 单笔金额超限 |
| `risk_daily_order_limit` | 429 | 当日真实委托笔数达到上限 |
| `risk_daily_amount_limit` | 429 | 当日真实委托金额将达到上限 |
| `risk_insufficient_funds` | 400 | 券商可用资金不足 |
| `risk_insufficient_position` | 400 | 券商可卖数量不足（含 T+1） |
| `risk_position_concentration` | 400 | 超过桥接单票集中度上限（含在途买单） |
| `risk_account_position_cap` | 400 | 超过账户自动规则单票上限 |
| `idempotency_conflict` | 409 | 相同 client_order_id、不同请求体 |
| `idempotency_in_progress` | 409 | 原请求处理中/异常中断；勿重复下单，先核对 |
| `order_rejected` | 409 | 券商前置校验在竞态下拒绝（未成功发送） |
| `qmt_order_failed` | 502 | QMT 明确返回失败/拒绝（订单已标记 failed；不自动重试） |
| `qmt_order_status_unknown` | 502 | 结果未知（订单状态 unknown；`may_have_reached_broker=true`，先同步核对） |
| `qmt_unavailable` | 503 | QMT 未安装/终端未连接/目录不存在/连接失败等 |
| `qmt_sync_failed` | 502 | 同步失败（非不可用类） |
| `qmt_cancel_failed` | 502 | 撤单请求失败 |
| `order_not_found` | 404 | 订单不存在（查询/撤单路径） |
| `order_not_owned` | 403 | 订单不属于当前用户绑定账户 |
| `order_not_cancelable` | 409 | 当前状态不可撤/缺少券商委托号 |
| `invalid_request` | 422 | 请求体字段校验失败（含额外未知字段、market 单等） |
| `invalid_scope` | 400/422 | scopes 为空或含未知值 |
| `invalid_allowed_ip` | 400/422 | allowed_ips 含非法 IP/CIDR 或超条数 |
| `invalid_expiry` | 400/422 | expires_in_days 越界 |
| `too_many_keys` | 409 | 同一用户有效 Key 超过 10 个 |
| `key_not_found` | 404 | Key 不存在或不属于当前用户/不存在 |
| `key_revoked` | 409 | 已吊销 Key 不能轮换 |
| `invalid_limit` | 400 | 限额字段非法/越界 |
| `user_not_found` | 404 | 管理员绑定目标用户不存在 |

> 说明：上表为当前接口定义；实际 HTTP 状态可能与个别竞态路径略有差异，请同时以 `error.code` 为准。`503 qmt_unavailable`、`502 qmt_order_failed` 等情况下不会伪造成交/持仓。

---

## 9. 响应脱敏与审计

### 9.1 外部响应绝不包含

- 完整 API Key（仅创建/轮换时返回一次；列表只显示前缀）或 Key 哈希；
- 完整券商资金账号（仅 `****` + 后 4 位，如 `****5678`）；
- QMT 用户数据目录/终端路径（`qmt_path`、`userdata_mini` 路径、`terminal_path`）；
- 券商原始 `raw_json`（其 `account_id` 等）；
- 令牌/会话/密码；
- 其他用户数据或其他未绑定账户数据。

外部账户详情响应包含脱敏后的资产、持仓、本地/券商委托、本地成交、券商成交、同步状态（只给成功/失败/最近时间，不给原始错误文本）。订单响应包含 `has_error` 而不返回原始错误文本。`reason`/状态说明等自由文本会经过路径/长数字/Key 脱敏。

### 9.2 审计落点

| 事件示例 | 写入 |
|---|---|
| `bridge.key_created/key_rotated/key_revoked` | `audit_logs` 哈希链（payload 含 user_id/key_id/前缀/scope/到期/操作者，无明文/哈希）+ `api_audit` |
| `bridge.risk_ack` | `audit_logs`（ack_version/ack_at/source/ip/user_id）+ `api_audit` |
| `bridge.trading_enabled/disabled`、`bridge.global_trading_enabled/disabled` | `audit_logs` + `api_audit`（管理接口） |
| `bridge.account_bound/unbound` | `audit_logs`（actor/account/user/previous）+ `admin_events` + `api_audit` |
| `bridge.limits_updated` | `audit_logs`（before/after）+ `admin_events` + `api_audit` |
| `bridge.account_synced/sync_failed` | `audit_logs` + `api_audit` |
| `bridge.order_dry_run/order_submitted/order_failed/order_rejected` | `audit_logs`（user_id/key_id/client_order_id/order_id/symbol/side/shares/price/code 等；无 key/账号/路径）+ `api_audit` |
| `bridge.cancel_requested/cancel_failed` | `audit_logs` + `api_audit` |
| 认证成功后的所有外部/管理桥请求（含 4xx/5xx） | `api_audit`（ts/user_id/key_id/method/path/status/ip；无请求体、无 Key）；外部认证失败 `auth_failed` 只记 user/key（若存在）与 reason，不记 Key；未认证访问管理接口由既有中间件直接拒绝，不写 `api_audit` |
| 既有 `broker.sync/order.submitting/order.submitted/order.failed/order.cancel_requested` | `audit_logs`（既有逻辑不变） |

- `audit_logs` 具有 `prev_hash`/`hash` 哈希链，可用 `db.verify_audit_chain()` 或 `/api/bridge/audit` 返回的 `audit_chain` 校验。`api_audit` 是普通 SQLite 审计表，不是哈希链，不应单独作为不可抵赖证据。
- 管理/外部响应不返回服务器本地路径；既有 `/api/audit`（仅管理员会话）仍可能返回历史 `broker.sync_failed` 诊断详情（包含本机路径），这是既有管理员审计能力，外部 API 不暴露。
- 请求日志中不记录完整 Key、完整资金账号、路径或会话令牌；`api_audit.path` 只含路径（可能含内部 order/key id）。

---

## 10. 安全与合规边界

1. **默认关闭 + 纵深防御。** 默认外部 API、外部交易均关闭；交易需 env + 管理员 + 用户确认/开关 + 账户绑定 + Key scope + 风控全部满足；每一层都可独立停用。
2. **最小权限。** read/trade 分离；独立 Key、标签、到期时间；定期轮换；泄露立即吊销。管理员可吊销任意 Key。Key 不存明文。
3. **网络。** 优先仅本机/受控内网；如公网暴露，必须 HTTPS（Cloudflare/反向代理终止 TLS）、WAF/限流、IP 白名单、防火墙、最小暴露面；不要将 QuantDesk 端口直接映射到公网。生产已有命名隧道，如开启外部 API 请评估暴露面并至少启用 IP 白名单/短 TTL/只读 Key；外部交易非必要不建议在公网开放。
4. **IP 白名单注意。** 见 §4.6；未正确配置可信代理时，白名单值 `127.0.0.1` 可能形同虚设（所有隧道流量都来自本机）。不要把来源 IP 白名单当作唯一安全措施。
5. **共享口令与开放 API。** 外部 v1 接口只认 API Key，不受 `QUANTDESK_ACCESS_TOKEN` 保护；如需更强网络门禁，请关闭外部 API 或使用网络 ACL/WAF。管理接口仍受共享口令/会话保护。
6. **请求体安全。** Pydantic 严格校验（额外字段拒绝、数值范围、`LIMIT` 限定、`client_order_id` 正则），错误不回显输入；解析在鉴权之后（外部 v1 依赖在路由装饰器上，先认证再校验请求体）。
7. **不存券商密码/验证码。** 不自动登录 QMT，需要你本人先登录官方终端；QuantDesk 不采集交易密码、验证码或券商登录凭据。
8. **程序化交易合规。** 由用户自行向券商/监管确认 QMT 权限、程序化/外接报备、异常交易监控、适当性、数据/算法合规；软件不构成合规意见。
9. **风险声明。** 启用前必须确认当前版本；声明完整版为 [RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)。本接口响应/健康检查/管理状态均带版本摘要。
10. **真实 QMT 未验收。** 本交付环境未连接真实券商；真实终端/柜台上的连接、回报时延、撤单返回码、部成/废单状态机和实际成交必须由你在本机用券商授权环境完成联调（见 §12）。

---

## 11. 与既有 QMT/界面/模拟功能的关系

- 既有 `/api/accounts`、`/api/orders` 等管理/手动交易接口保持不变（登录 + 管理员）；开放 API 是新增并行入口。桥接订单在既有账户/订单界面可见（`source=bridge_api`，本地 `SOURCE_LABEL` 可能尚未添加中文标签，UI 集成时可补充为“开放 API 委托”）。
- QMT 自动执行器边界：现有真实 QMT 账户仍不会由 QuantDesk 的自动规则/自动交易 worker 自动发单（详见 [BROKER_QMT.md](BROKER_QMT.md)）；开放 API 允许**外部程序**在满足全部安全条件后提交限价单/撤单，但 QuantDesk 内部不新增自动选股下单执行器。`rule_trade_plans`/`signals/latest` 仅研究计划，不自动下单。
- 既有模拟账户入口已下线（`/api/paper` 410）；开放 API 不提供模拟/纸面交易账户，只服务已绑定的 QMT 实盘账户。
- 管理员全局开关/环境变量只影响开放 API 的下单/撤单，**不影响**既有登录界面手动下单、人工确认账本、QMT 终端自身操作或模拟/复盘 worker；如你在界面/QMT 终端另有委托，请自行核对。
- 既有 `docs/BROKER_QMT.md`、`docs/SECURITY.md` 中的部分表述（如“仅本机/无鉴权”“QMT 自动发单未开放”）需要由发布负责人结合本功能同步更新；本文件只描述 V3.10 开放 API 的行为。

---

## 12. QMT 准备与联调验收

### 12.1 券商侧（用户自行完成）

1. 向券商申请开通 QMT / miniQMT（或券商支持的 QMT 版本）及程序化/外接权限；确认普通 `STOCK` 或信用 `CREDIT` 类型、报备要求与可交易品种。
2. 安装券商官方 QMT/miniQMT，登录并保持终端运行；找到 `userdata_mini` 目录。
3. 在本机 Python 安装券商要求的 `xtquant` 版本（项目 `requirements.txt` 已含；以券商实际支持为准）。
4. 在 QuantDesk 登记 `qmt_real` 账户并成功同步（见 [BROKER_QMT.md](BROKER_QMT.md)）；确认账户资产、持仓、可用数量与 QMT/券商一致。

### 12.2 无真实 QMT 的自动化验收（已执行）

运行：

```powershell
python -m pytest tests\test_v310_open_bridge.py -q
```

已覆盖（FakeQmtClient + 临时 SQLite，无网络/真实 QMT）：

- 默认关闭：健康检查、外部接口 403、管理仍可用；schema 14 与旧库迁移/数据保留；
- 无 Key/错误 Key/过期/吊销/两次头冲突；read vs trade scope；Key 列表/创建/轮换/吊销/归属；IP 白名单与非法配置；
- 风险 ack 版本/未确认/禁用；个人停用、`QUANTDESK_BRIDGE_TRADING`、管理员全局熔断；
- 账户/订单归属隔离（包括管理员 Key 也不能访问绑定给其他用户的账户）；仅 qmt_real；未绑定不可见；解绑立即失效；
- 订单参数、非 LIMIT、股数/科创板、单笔/单日数量与金额、资金不足、可卖/T+1、单票集中度（含在途买单）、账户单票上限、未同步/配置缺失；
- dry_run 不产生订单/占用幂等键/计数；FakeQmt 成功下单（submitted、不伪造成交/持仓）、幂等重放、payload 冲突、新 client_order_id、GET 订单、撤单成功、重复撤单拒绝；
- QMT 未安装/连接失败 fail-closed、路径/账号脱敏、幂等失败重放不再次连接、未知状态不重试警告；
- 限流（通用/交易/同步/认证失败）、每日限额、审计链与 `api_audit`、响应/审计不泄露明文 Key/完整账号/路径；
- `signals/latest` 仅返回本人计划、非投资建议声明；
- 共享访问口令开启时 v1 仍仅用 API Key，管理接口仍需共享口令。

> 另有既有 QMT/账户/鉴权/管理后台/V3.9 回归测试同步运行；详细数量与结果见交付说明/最终消息。

### 12.3 有真实 QMT 后的手工验收清单（必须由用户/运维完成）

1. 先只开 `QUANTDESK_OPEN_BRIDGE=1`、不开交易；创建只读 Key，验证 `GET health/accounts/accounts/{id}` 与同步。
2. 核对响应/日志/审计不包含完整资金账号、`userdata_mini` 路径、Key；确认脱敏后余额/持仓/委托/成交与 QMT 一致。
3. 管理员绑定账户到用户；用该用户 Key 与另一用户 Key 验证归属隔离；验证未绑定账户返回 403/404。
4. 用户确认风险并开启；设置保守限额；dry_run 验证资金/可卖/股数/单笔/单日/集中度错误码。
5. 用极低风险、远离成交价的限价单（1 手 ETF/股票）验证：`submitted`、幂等重放不二次发单、券商回报与本地同步一致、撤单请求与最终状态以券商回报为准。
6. 断开 QMT 终端/网络，验证：返回 `503 qmt_unavailable` 或 `502 qmt_order_status_unknown`，无虚构成交/持仓，重放不自动重试；重连后同步核对。
7. 验证停用个人开关、管理员全局熔断、`QUANTDESK_BRIDGE_TRADING=0`、吊销 Key 后下单/撤单均被拒绝；已有券商委托不会自动撤销，需自行处理。
8. 核对 `audit_logs` 哈希链与 `api_audit`、`admin_events`；确认 Key 仅存哈希、响应无明文。
9. 完成券商/监管/税务合规确认，再做小资金、低频率试运行；不要在未验证前放开大额/高频/自动重试。

---

## 13. 当前限制、未完成项与风险点（诚实边界）

1. **无真实 QMT 实盘验收（已做真实适配器失败验收）。** 当前环境 xtquant `250807.1.2` 已安装且可导入，但没有 QMT/miniQMT 终端/真实资金账号；真实 `XtQuantTrader.connect()` 返回 -1，验收脚本及真实 `broker_service.sync_qmt_account`/`submit_qmt_order` 在临时库均如实失败，0 委托/0 成交/0 持仓；生产路径没有 Fake 分支。真实券商柜台上的下单、撤单、部成/废单、回报时延、资金冻结、费用与 T+1 仍未用真实资金验收；上线前必须按 [QMT_REAL_ACCEPTANCE.md](QMT_REAL_ACCEPTANCE.md) 与 §12.3 联调，Fake 测试不能当实盘验收。
2. **只支持 LIMIT。** 不支持市价单、条件单自动执行、算法拆单、批量下单、改单、融资融券自动、期权/期货、北交所/B股/港股通/可转债。
3. **`signals/latest` 范围有限。** 只返回当前用户 `rule_trade_plans`；不返回全市场因子候选、`signal_review` 前瞻核对/高分散研究或 AI 对话内容。如需可后续扩展，但必须保持“非投资建议/不自动执行”标注与用户隔离。
4. **无自动执行器。** QuantDesk 不因信号/计划自动向 QMT 发单；开放 API 只响应外部程序明确提交的限价单/撤单。既有真实 QMT 账户的自动规则不会自动发单（见 BROKER_QMT.md）。
5. **限流/订单锁是单进程内存级。** 多个 QuantDesk 进程/实例、容器副本或直接操作 QMT 的其它程序不受本进程锁/限流约束；每日限额虽在 SQLite 中，但多实例共享数据库时的并发竞争不在当前测试范围。不要并行运行多个会向同一券商账户发单的实例。
6. **幂等记录异常中断处理有限。** 崩溃/断电可能留下 `in_progress` 记录，重放会 409；当前没有自动清理/人工“放行”API，需要核对券商后换新 `client_order_id` 或由管理员手工处理数据库。请先小规模验证。
7. **`api_audit` 非哈希链。** 关键操作在 `audit_logs`（哈希链）中，但 `api_audit` 是可被有数据库权限的人修改的普通表；不能作为唯一不可抵赖证据。审计日志写入失败不会回滚已发送的券商委托（失败时仅记应用日志）。
8. **Key 管理仅会话保护。** 创建/轮换 Key、开启外部交易不要求再次输入密码/TOTP（依赖当前会话）；高安全环境请结合 TOTP、短会话、设备管理。Key 不可按账户细分 scope（只能按用户绑定账户）；缺少管理员审批流/双人复核。
9. **IP 白名单依赖部署拓扑。** 见 §4.6；未正确设置可信代理时可能无效；`allowed_ips` 不支持动态 DNS 主机名。
10. **响应/错误脱敏为模式匹配。** 通过正则替换路径、长数字、Key 形态，不保证覆盖所有格式；如券商返回的异常文本包含其它敏感信息，可能仅在外部响应中出现脱敏后的片段；内部 `broker.sync_failed` 管理员审计仍可能含原始本地诊断（不对外部 API 暴露）。
11. **单票集中度/资金/可卖校验基于最近一次同步镜像。** 与券商实际状态存在时间差；行情/账户变化、在途订单、手工 QMT 终端操作、部分成交可能使本地校验与券商不一致；最终以券商为准。开放接口的待买/待卖检查是保守近似，不构成保证。
12. **行情状态过滤依赖可选本地快照。** 若本地市场快照未加载/过期，`risk_market_status` 可能不触发；不提供实时涨跌停/停牌识别；券商柜台拒绝仍是最终结果。
13. **管理 UI/浏览器集成由 UI 负责人完成。** 本次仅交付后端路由与文档；前端“开放 API”面板、Key 管理、确认/开关、管理员绑定/总览/限额 UI 尚待集成（可由 UI 按 §5/§6 调用）。README/`docs/SECURITY.md`/`docs/BROKER_QMT.md` 的同步更新由发布负责人/lead 完成。
14. **应用版本号。** 本功能按 V3.10/schema 14 交付；`quantdesk/__init__.py` 的 `__version__` 由发布流程统一更新，`/api/bridge/v1/health` 返回实际 `version` 字段为准；schema 必为 14。
15. **未预期异常的处理。** 若在预占幂等记录后、调用券商或持久化结果时发生未预期异常（非业务错误），框架可能返回 500，幂等记录可能停留在 `in_progress`；绝不要删除该记录或盲目重试，先同步券商核对。业务校验/券商失败均有结构化 JSON 错误。
16. **浏览器 CORS。** 既有 CORS 仅允许本地 App 壳/回环来源；开放 API 面向服务端/脚本。不要把 API Key 放在浏览器前端；CORS 不是开放 API 的认证边界。

---

## 14. UI 集成清单（给前端/管理端）

- 需要新增/更新的界面（建议位置：账户/我的 → 开放 API；管理后台 → 开放 API）：
  - **我的开放 API 面板**：调用 `GET /api/bridge/status` 展示：
    - 外部接口是否开启（`external_api.enabled`；若 false 提示需管理员设 `QUANTDESK_OPEN_BRIDGE=1` 并重启）；
    - 风险声明确认状态（`trading.risk_ack_current`、版本、时间）；按钮调用 `POST /api/bridge/trading/ack`（需展示 `RISK_DISCLAIMER` 全文链接与勾选确认）；
    - 个人开关按钮（enable/disable）与 `block_reasons` 中文解释；`trading.effective` 才表示当前可用；
    - API Key 列表/创建（scope 选择、label、有效期、allowed_ips）、一次性明文展示弹窗（复制 + 强提示只显示一次）、轮换确认、吊销确认；
    - 已绑定账户列表（只读展示）与今日用量/限额；跳转/邮箱提示管理员绑定；
    - 个人审计（`GET /api/bridge/audit`）。
  - **管理员开放 API 面板**：`GET /api/admin/bridge/overview` 展示环境/全局开关/限额/Key 摘要/绑定/用户状态/审计；提供：
    - 全局紧急熔断开关（`POST /api/admin/bridge/trading {"enabled": false}`，需二次确认文案“只拦截开放 API 后续下单/撤单，不会撤销已有券商委托”）；
    - 账户绑定/解绑（`PATCH /api/admin/bridge/accounts/{account_id}`，只允许 qmt_real；显示脱敏账号）；
    - 限额编辑（`PATCH /api/admin/bridge/limits`，带范围校验与影响说明）；
    - 吊销任意 Key（`DELETE /api/admin/bridge/keys/{key_id}`）。
  - 既有账户页订单列表：为 `source=bridge_api` 增加中文标签“开放 API 委托”（目前既有 `SOURCE_LABEL` 无此键，可显示原始英文）。
  - 所有 UI 文案必须标注：默认关闭、风险自担、不保证成交/收益、以券商回报为准、停用不等于撤单。
- 路由/字段契约以本文件 §5–§8 与 `quantdesk/open_bridge.py` 为准；如需新增字段，保持向后兼容。

---

## 15. 测试与验收命令

```powershell
# 新增开放 API 测试（Fake QMT、临时 SQLite、无网络）
python -m pytest tests\test_v310_open_bridge.py -q

# 受影响的相关既有回归（schema 断言、QMT、鉴权/管理后台、V3.9 特性）
python -m pytest tests\test_v3_enterprise.py tests\test_v36_auth_admin.py tests\test_v37_super_limits.py tests\test_v38_backend.py tests\test_v39_features.py tests\test_v21_deep_accounts.py tests\test_v33_review_auth.py -q
```

测试全部离线运行，不连接真实券商、不访问真实账户、不修改生产目录 `C:\Users\Public\QuantDesk`。生产数据库只可只读参考，严禁删除/覆盖；本次未触碰生产数据。

---

## 16. 相关文件与文档

- 代码：`quantdesk/open_bridge.py`（新）、`quantdesk/db.py`（schema 14）、`quantdesk/main.py`（路由/中间件/启动检查接入）
- 测试：`tests/test_v310_open_bridge.py`（新）、`tests/test_v310_qmt_real_adapter.py`（真实适配器失败闭锁/探针/验收脚本/成交历史保留）
- 真实 QMT 链路审计与验收：[docs/QMT_REAL_ACCEPTANCE.md](QMT_REAL_ACCEPTANCE.md)
- 真实验收脚本：`scripts/qmt_real_acceptance.py`（`--stage probe` 只读；`read` 临时库同步；`order` 需显式确认短语与 `--symbol/--side/--shares/--price`，默认金额上限 5000，绝不会由本交付环境执行真实下单）
- 风险声明：[docs/RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)
- 既有 QMT/券商：[docs/BROKER_QMT.md](BROKER_QMT.md)（其自动发单/纯本机等描述需发布负责人同步更新）
- 既有安全模型：[docs/SECURITY.md](SECURITY.md)（需发布负责人补充开放 API/密钥/多层开关说明）
- 既有账户/管理：[docs/ACCOUNTS_AND_ADMIN.md](ACCOUNTS_AND_ADMIN.md)

---

**最终提醒：** 开放 API 与 QMT 外部程序化交易默认关闭，启用前请先阅读并确认 [RISK_DISCLAIMER.md](RISK_DISCLAIMER.md)。软件仅作为本地研究工具与执行中介，不构成投资建议，不保证成交或收益；所有委托、成交、费用、税费、损失与第三方后果由你自行负责。真实 QMT 联调和小资金试运行完成前，请勿用于真实资金自动化交易。
