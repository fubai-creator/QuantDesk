# QuantDesk V3.0 · 架构与工程规范

## 1. 总体分层

```text
浏览器 / 可安装 PWA（手机、桌面）
   │ 原生 HTML/CSS/ES2022 + Canvas2D；无打包器、无外部 CDN
   ▼  HTTP REST + SSE（/api/*）
FastAPI + Uvicorn（quantdesk/main.py）
   │
   ├─ Research 域：service.py  refresh/payload/detail/AI 编排
   │    ├─ market.py    腾讯全市场/指数/前复权日K（磁盘K线缓存）
   │    ├─ factors.py   全A基础六因子、横截面排名、市场宽度
   │    ├─ deep.py      订单流/大单成本获利/筹码/热力/新闻；SQLite深研缓存
   │    └─ funds.py     ETF/LOF/REITs/封闭基金独立五因子+盘后深研
   ├─ Trading 域：
   │    ├─ accounts.py        真实人工账本 + QMT镜像快照 + 旧Paper引擎（仅测试，无API入口）
   │    ├─ conditional_orders.py  券商原生条件单规则生成/本地状态/导出/审计（不发送券商指令）
   │    ├─ indicators.py      技术指标 + 滚动筹码获利盘代理 + 资金流对齐（策略实验室特征）
   │    ├─ strategy_lab.py    同花顺指标策略目录 / 广泛样本回测 / 训练-样本外 / 交易成本模型
   │    ├─ simulation.py      虚拟影子模拟盘：T日收盘信号→次日开盘、逐日回放、SQLite账本
   │    ├─ automation.py      真实人工待办的规则引擎（Paper仅测试）
   │    ├─ broker_qmt.py      官方 xtquant 封装：连接/查询/下单/撤单
   │    └─ broker_service.py  QMT同步→SQLite镜像→本地订单对账→真实下单/撤单
   ├─ AI 域：llm.py（DSH DeepSeek账号 / OpenAI兼容；流式SSE）+ service AI会话编排
   └─ Data 域：db.py（SQLite WAL schema v4；SHA-256审计链）
```

## 2. 模块职责与文件地图

| 路径 | 职责 | 关键约束 |
|---|---|---|
| `quantdesk/__main__.py` | CLI 启动 `python -m quantdesk` | 默认绑定 `127.0.0.1:8765` |
| `quantdesk/config.py` | 路径、默认参数、因子权重与标签、免责声明 | 权重唯一来源 |
| `quantdesk/db.py` | 连接、schema、审计链、统计 | WAL；写锁；DB路径可被测试monkeypatch |
| `quantdesk/market.py` | 全市场/基金标的快照、指数、K线 | 公开只读源；失败显式抛出/降级 |
| `quantdesk/factors.py` | 基础六因子、过滤、宽度 | 全A截面只含沪深A股 |
| `quantdesk/deep.py` | 单票/短名单深研和缓存 | 缺失数据降级不伪造；所有估算带口径说明 |
| `quantdesk/funds.py` | 场内基金列表、全量行情、基金模型、精选20 | 不与A股混排、不进入A股执行计划 |
| `quantdesk/service.py` | 研究刷新流水线、payload、详情、AI上下文与会话 | 可重入锁；快照schema校验；缓存可回退 |
| `quantdesk/accounts.py` | 账户/委托/成交/批次/括号/审计；真实人工账本 | QMT真实账户禁止本地撮合 |
| `quantdesk/broker_qmt.py` | xtquant官方SDK适配 | 惰性导入；未安装/未连接显式报错 |
| `quantdesk/broker_service.py` | 真实券商同步、落库、对账、下单/撤单 | 绝不在券商回报前写成交或持仓 |
| `quantdesk/automation.py` | 自动规则（当前：真实人工待办；Paper仅单测） | T+1、防重复、防当日追回 |
| `quantdesk/conditional_orders.py` | 券商条件单工作台：低吸买入/止损/目标止盈规则、状态机、TXT/CSV导出 | 仅本地填写清单，不发送券商；先成交后撤另一条提示；默认固定目标全仓避免数量冲突 |
| `quantdesk/llm.py` | LLM状态/配置/非流式/流式 | 不向浏览器回显令牌/Key |
| `quantdesk/main.py` | API、SSE、静态文件、后台线程 | 输入校验、错误映射、本地绑定 |
| `terminal/` | 单页应用、CSS、PWA manifest/SW/icons | 移动端390px无横向溢出 |
| `mobile/` | Capacitor 7.6.11 Android壳工程 + www同步脚本 + 原生工程 | 首次连接电脑局域网地址；API_BASE可配置；仅可信Wi-Fi |
| `dist/QuantDesk.exe` · `dist/QuantDesk-Mobile-Android.apk` | 桌面单文件EXE · 手机Android安装包 | EXE由PyInstaller onefile+种子数据；APK由Gradle构建、debug签名 |
| `tests/` | 18项V2/V2.1 + 4项V3专项（共22） | 确定性单测不碰生产DB；live contract只读 |
| `scripts/verify.py` | 一键运行态体检 | 非零退出表示异常 |
| `docs/` | 架构、因子口径、券商接入、移动路线 | 与代码同步维护 |

## 3. 数据刷新流水线（`QuantService.refresh`）

1. **并行冷启动**：`fetch_full_snapshot()`（腾讯全A）与 `fund_engine.fetch_fund_universe()`（新浪基金列表 + 腾讯批量基金行情）并行；指数、涨停池独立失败降级。
2. **全A基础评分**：`prepare_market` → `score_market`（六因子横截面）→ `breadth_from_market`。
3. **A股短名单**：可交易池前60 → 并发20路读取/复用前复权K线（V3.7：默认读取并保留300个交易日，约一年以上，供图表缩放/平移；筹码/主力成本模型仍取最近160日）→ 技术确认 → 深研60。
4. **基金独立短名单**：全量基金评分→过滤→前20 → 复用K线缓存 + 分钟线 → 技术/盘口/成本热力 → 独立综合分。
5. **深研缓存**：新浪四档资金流、公告、媒体、研报、分钟线、涨停池写入SQLite；`deep_fetch_log` 记录成功/失败时间；TTL内不重复请求；失败可回退旧缓存或中性降级。
6. **市场温度**：基础宽度 82% + 涨停/炸板/昨涨停微观 18%，风险乘数映射后影响账户级额度。
7. **计划**：仅A股 `advanced` 中 `execution_ok` 且综合分≥`min_score` 的标的；按账户/策略资金、风险预算、单票上限、风险乘数算仓位；基金永不进入 `action_plan`。
8. **持久化与缓存**：市场快照 JSON 原子替换（schema=4）；研究因子/信号节流写DB；研究缓存供下次热启动。

### 性能基线（本机，2026-12-26周末）

| 场景 | 耗时 |
|---|---:|
| 服务重启读取已有市场快照 | 即时（页面约1–2秒可交互） |
| 冷启动重建（新DB、首次全量抓公告/媒体/研报/四档/分钟/K线） | 约 58 秒 |
| 热缓存整轮刷新（全A+2221基金+60深研+20基金） | 约 17 秒（其中深研约6.8秒） |
| 盘后/非交易时段K线缓存TTL | 6小时（手动刷新也复用完整日K） |
| 盘中K线TTL | 90秒；手动刷新强制拉取；后台15秒快照轮询 |
| 单只非深研池个股详情按需深研 | 约 6 秒（可接受） |

## 4. 数据库（SQLite WAL，schema v4）

- **账户与执行**：`accounts`（meta_json含QMT路径/券商账号，仅本机；公开快照只暴露脱敏后4位）、`orders`、`fills`、`lots`、`brackets`、`audit_logs`。
- **券商条件单（V3.1）**：`conditional_rules`（规则字段、触发/限价/数量/说明、本地状态、券商/编号/备注、时间戳）。
- **策略实验室与虚拟影子盘（V3.2，schema v6）**：`strategy_reports`；`sim_accounts`、`sim_positions`、`sim_trades`、`sim_pending_orders`、`sim_equity`、`sim_signals`。影子盘与真实账户/QMT完全隔离，不写真实交易审计链。
- **真实券商镜像**：`broker_account_snapshots`（资产快照）、`broker_positions`、`broker_orders`、`broker_trades`、`broker_connections`（连接状态/错误/延迟）。
- **研究缓存**：`fund_flow_daily`、`minute_bars`、`news_items`、`research_reports`、`deep_fetch_log`、`market_sentiment`、`factor_snapshots`、`signals`。
- **AI会话**：`ai_conversations`、`ai_messages`（role/kind/meta/时间；追问多轮持久化）。

**迁移策略**：当前为早期单文件本地产品，schema升级前清空的是验收测试账户数据库；正式生产升级应新增 `migrations/00X_*.sql` 并备份。V3/V3.1在`init_db`以`CREATE IF NOT EXISTS`建新表，`schema_migrations`记录版本（当前v5）；不兼容旧`accounts` CHECK约束的V2.1测试库需重建（本项目交付前已重建，最终库无测试账户）。

**审计链**：`audit_logs.hash = SHA256(prev_hash|ts|account_id|event|payload_json)`；`verify_audit_chain`重算。注意：任何对历史审计行的删除/篡改都会使链校验失败；生产环境不可删除审计行，只可追加。

## 5. 安全与运行边界

- 仅绑定 `127.0.0.1`；无登录鉴权。**不要暴露公网或直接端口映射到手机所在网络**；若必须跨设备，需加反向代理+HTTPS+强鉴权与访问控制。
- 券商资金账号、QMT终端路径仅写入本机SQLite `accounts.meta_json`，不返回完整账号；不保存券商密码/验证码。
- `llm_config.json` 与 `data/quant/*.db*`、`settings.json`、`ai_latest.json`、`market_cache.json` 已在 `.gitignore`；LLM Key只留本机。
- 外部公开接口只读；媒体搜索使用 `curl_cffi`，对本机证书链异常的端点仅公共只读请求 `verify=False`，不带凭据。
- QMT真实下单只在用户显式点击后发生；未连接时所有下单路径fail-closed；任何成交必须等券商同步回报。

## 6. 可观测性与排障

- 日志：`quantdesk.*` 标准 logging；刷新各阶段耗时；深研失败降级警告；后台线程异常traceback。
- `GET /api/health`：版本、快照时间、A股/基金数量、深研数量、DB counts、审计链、QMT运行态、真实连接状态。
- `GET /api/accounts`：brokers能力注册表、QMT runtime、账户快照及 `broker_sync.last_error`。
- `python scripts/verify.py`：一键检查版本/范围/因子/审计/真实账户/策略库/影子盘/每日复盘；`python -m pytest -q tests`：**83项**单测/契约测试（含条件单、指标范围、回测无偷价、影子盘T+1回放、V3.5多对话CRUD/置顶排序/删除级联、V3.6账号/会话/多用户隔离/管理端权限）。
- V3.2新增：策略实验室/影子盘页面与API、`docs/STRATEGY_RESEARCH.md`、`docs/CLOUD_DEPLOYMENT.md`、`scripts/run_backtests.py`；云主机部署尚未开通，详见云部署文档。
- V3.1新增：`/api/conditional*`、`/api/network`；`start-quantdesk.cmd`/`start-quantdesk-lan.cmd` ASCII+CRLF；手机首次连接向导与CORS白名单；AI线程flex重叠修复+SW network-first。

## 7. 后续工程化路线

1. 将`deep.py`/`service.py`按领域拆包（`research/`, `trading/`, `data/`），引入Pydantic response models与OpenAPI schema版本化。
2. 引入Alembic/SQL迁移目录、结构化日志、任务队列（抓取与自动执行隔离）、指标（抓取成功率/延迟/缓存命中）。
3. 风控服务独立：实盘单笔/单日损失熔断、账户级并发锁、人工二次确认、订单幂等键与券商回报对账任务。
4. 生产部署：反向代理TLS+鉴权、密钥管理、只读研究库与交易库分权；券商QMT终端专用主机/虚拟机隔离。
