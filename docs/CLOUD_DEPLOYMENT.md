# 脱离个人电脑 / 非局域网使用：现状、方案与下一步（2026-12-27）

> **V3.3更新（用户已选择路线A）**：已实现**零成本公网访问**：`start-quantdesk-remote.cmd` = 本机Python后端 + Cloudflare Tunnel + 强制访问口令，手机任意网络（4G/5G）可填公网HTTPS地址+口令连接；仍要求电脑开机/联网（本机/闲置主机方案）。**Oracle Cloud/Railway常驻云主机尚未部署**（需要你的云账号/信用卡/SSH或部署授权）；拿到后可沿用同一应用、把数据目录/持久卷与环境变量迁过去，实现彻底关机。公网隧道与复核闭环用法见 [REMOTE_REVIEW.md](REMOTE_REVIEW.md)。以下为选型依据保留。

## 0. 先说结论（不绕弯）

**V3.2当前仍是“电脑运行Python后端 + 手机连它”的架构；电脑关闭时手机App无法取新数据/跑AI。** 本轮已完成策略实验室、回测、影子模拟盘，并把手机服务器地址扩展为支持公网HTTPS域名；但**云端部署尚未实际开通**，原因不是代码一行改不了，而是：

1. 已只读查看你的Supabase（你的 Supabase 账号，Free计划，0个项目；邮箱等个人信息不在仓库文档中出现）；**没有擅自创建项目、生成PAT或改动你的账号**。
2. 现有QuantDesk后端是 **Python FastAPI + pandas/numpy/AKShare + SQLite + DSH/DeepSeek AI**；Supabase Free **不能原样运行这个Python服务**（Edge Functions仅TS/JS/Deno，CPU 2秒/请求、墙钟150秒；Compute私有Alpha不等于免费现成后端）。
3. 真正“电脑关机也能用完整功能”，必须把计算搬到一台**常在线云主机**，或把核心功能用TS重写到Supabase Edge Functions/云数据库。后者是重写一个缩小版，不是点一下迁移；本轮没有偷偷用Stub/静态假数据冒充完成。

---

## 1. 三条可选路线（按“保留完整功能”优先）

### 路线A（推荐，最省事保留现有全部功能）：Python后端上云 + 可选Supabase云数据库

- 把现有Docker化/依赖装到云主机，挂持久卷保存SQLite或迁Postgres；手机App把服务器地址改成 `https://你的域名`（V3.2 `normalizeServerUrl`已支持默认443端口HTTPS域名；CORS仍允许Capacitor壳的`http://localhost`来源）。
- 2026-12现状：
  - **Railway Hobby $5/月**（含$5用量、需绑卡）：常驻、可挂卷、原生Cron；最省心。
  - **Fly.io**：$5/月免费用量、需绑卡；512MB+1GB卷约$4.5/月，容器内可自调度。
  - **Railway Free**：$5用量/月、免卡，但5–10分钟无出站会睡、无原生Cron；不适合无人值守定时模拟盘。
  - **Render Free**：15分钟无入站睡、Free无持久盘→SQLite会丢，不推荐直接存重要模拟账本。
  - **Cloud Run**：需绑卡，缩到0冷启动、SQLite不持久→需配Supabase Postgres/外部存储。
  - Koyeb新用户已仅付费；HF Spaces新建Docker/Gradio需PRO，免费不适用。
- **重要安全前提**：当前QuantDesk无登录鉴权，只能局域网用。上公网前必须加访问控制（至少登录/Token、HTTPS、限流；AI/LLM Key仅放服务器环境变量，绝不进APK）；否则任何人拿到地址都能看/改模拟盘/触发刷新。建议在云主机前加Cloudflare Access/Tailscale等零信任网关，或先实现登录鉴权再公开。
- **需要你提供/确认**：一个云主机账号（Railway/Fly等，需你本人登录/绑卡）+ 期望域名（平台给的`*.up.railway.app`也可）；或你授权我用你已登录的浏览器创建Railway/Fly项目（仍需你完成验证/绑卡）。我可以在下一轮完成部署、迁移数据、配HTTPS和鉴权并实测手机4G/5G访问。

### 路线B（只用你已登录的Supabase Free）：云端轻量版/只读+定时函数

能在Free内做的：
- 云数据库表保存：**策略报告/回测指标（静态，可云端直接读）**、影子模拟盘账户/持仓/成交/净值、条件单本地状态、AI历史会话、市场快照JSON等（当前已按关系表设计，可直接迁Postgres）。
- Edge Function(TS/Deno)+`pg_cron`/`pg_net`可做**轻量定时任务**：例如每个交易日收盘后取腾讯日K→计算G/H两个规则→更新云端影子盘；或代理调用LLM（Key放Edge secrets）。手机直接读Supabase或调Function，电脑关闭也能看策略库、回测和云端模拟盘。
- 不能/不宜：原Python深度因子/AI完整报告/行情全量刷新（CPU2秒、150秒墙钟、内存256MB，pandas/akshare不适用）；静态HTML在Storage/Edge返回纯文本，不适合SPA托管（Capacitor已内置前端，无需托管）。
- 风险：Free项目低活动7天可能暂停，暂停后API 540不可用，需Dashboard恢复；只适合“轻量随身”，不能承诺7×24稳定；AI/LLM密钥与模型调用需另配。
- **需要你**：①在Supabase Dashboard新建一个Free项目（或明确授权我通过已登录网页创建；项目建后region不可改，建议Singapore/Tokyo）；②提供范围受限PAT（`SUPABASE_ACCESS_TOKEN`，Edge Functions/项目只读权限即可，不要把全权令牌发聊天；可放本机环境变量）或允许我在你已登录的Dashboard部署；③若需AI，给DeepSeek/OpenAI兼容API Key（写入Edge secrets，勿发聊天）。
- 这样实现的是“**云端策略库+模拟盘+轻量行情**”；完整Python深研/AI仍要路线A或电脑在线。是否接受“缩小版云端功能”需你确认，因为重写TS仍需较大工作量。

### 路线C：Firebase Spark

- Spark免卡但有Hosting/Firestore/Auth；**Cloud Functions仅Blaze（需绑卡）**，不能$0跑定时策略或LLM代理；Firestore 1GiB/5万读/2万写每天，Hosting 10GB，适合静态+读数据。要定时模拟/LLM需升级Blaze。
- 结论：仅云数据库/静态站可以，但不比Supabase更适合本项目完整后端；不建议为当前需求新开Firebase。

---

## 2. 本轮已为云端做的准备

- 数据关系化：`strategy_reports`（策略回测JSON）、`sim_accounts/sim_positions/sim_trades/sim_pending_orders/sim_equity/sim_signals`（影子盘全部状态）、`conditional_rules`等，易映射Postgres；纯规则计算在 `quantdesk/strategy_lab.py`、`indicators.py`，可移植TS/Edge Function。
- 手机连接：`normalizeServerUrl`支持HTTPS/HTTP公网域名（默认443/80端口），局域网仍要求显式端口；连接测试 `/api/health` 可验证任意云端/隧道地址；CORS白名单包含Capacitor壳来源`http://localhost`。
- 数据清单：`data/quant/strategy_reports_summary.json`（研究摘要）、SQLite `data/quant/quantdesk.db`；`mobile/www`与`dist/QuantDesk-Mobile-Android.apk`内置同一前端。
- 已评估但没有擅自实施：创建Supabase项目/PAT/部署Edge Function、创建Railway/Fly账户或绑卡、把无鉴权服务直接暴露公网（安全不可接受）。

## 3. 下次拿到授权后的最短落地顺序

1. 你二选一：**“A：用云主机跑完整版”** 或 **“B：Supabase Free轻量云端版”**；A还需你选择平台（Railway/Fly/已有服务器）并完成账号/付款方式；B需你建项目并提供受限PAT（或授权网页操作）。
2. A：加登录/Token和HTTPS→Docker部署→持久卷/云DB→迁移→手机改云端URL→4G/5G实测；B：建表→迁数据→TS Edge Function实现策略报告/影子盘/定时任务→Capacitor改cloud地址与只读/模拟交互→实测。
3. 无论哪条：AI Key只放服务端；同花顺模拟赛仍由你本人登录操作，QuantDesk不保存同花顺凭据。

## 4. 调研来源

### 云/Supabase/Firebase
- Supabase Free暂停：https://supabase.com/docs/guides/platform/free-project-pausing
- 价格/额度：https://supabase.com/pricing ；计费FAQ：https://supabase.com/docs/guides/platform/billing-faq
- Edge Functions限制：https://supabase.com/docs/guides/functions/limits ；快速开始：https://supabase.com/docs/guides/functions/quickstart
- Cron：https://supabase.com/docs/guides/cron ；pg_net：https://supabase.com/docs/guides/database/extensions/pg_net
- Storage HTML限制：https://supabase.com/docs/guides/storage/quickstart
- Compute私有Alpha：https://supabase.com/blog/supabase-compute-private-alpha
- CLI functions deploy：https://supabase.com/docs/reference/cli/supabase-functions-deploy ；PAT：https://supabase.com/docs/guides/platform/personal-access-tokens
- Firebase定价：https://firebase.google.com/pricing ；Functions FAQ：https://firebase.google.com/docs/functions/faq-and-troubleshooting
- Railway Free：https://docs.railway.com/pricing/free-plan ；定价：https://railway.com/pricing
- Render Free：https://render.com/docs/free ；定价：https://render.com/pricing
- Fly定价：https://fly.io/pricing ；任务调度：https://fly.io/docs/blueprints/task-scheduling/
- Koyeb公告：https://www.koyeb.com/blog/koyeb-is-joining-mistral-ai-to-build-the-future-of-ai-infrastructure
- Cloud Run：https://cloud.google.com/run/pricing

### 同花顺（只读调研，未登录、未下单、未联系客服）
- 同花顺服务协议（第16条禁止未授权第三方接入等）：https://i.10jqka.com.cn/mobile/v2/userAgreement.html
- 问财SkillHub（官方“模拟炒股”Skill）：https://www.iwencai.com/skillhub
- 官方模拟炒股下载页（手动委托演示）：https://download.10jqka.com.cn/moni/
- PC策略回测说明（单股、费用滑点、幸存者偏差提示）：https://mp.10jqka.com.cn/lgt/article_detail/index.html?contentId=dv59oxqz3u76r5965fc1e
- i问财回测教学（全市场、次日开盘、双边0.1%费用等）：https://www.iwencai.com/search/yike/detail/auid/32106e4806c35a9c
- 同花顺远航版帮助：https://help.10jqka.com.cn/faq/front/1/main
- iFinD QuantAPI手册（数据接口，无下单函数）：https://quantapi.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/manual.html
- 第三方easytrader文档：https://easytrader.readthedocs.io/zh-cn/latest/
- 第三方模拟MCP（非官方、需人工登录浏览器）：https://github.com/trading-a/ai_ths_moni_trading_mcp
- 证监会程序化交易管理规定（试行）：https://www.csrc.gov.cn/csrc/c101954/c7480579/content.shtml

> 调研结论中“官方未提供模拟赛自动交易API”“AI策略编辑器算法未公开”等为公开资料核查结果，不保证同花顺未来版本不变；实际以同花顺App/协议为准。QuantDesk未接入任何未授权第三方自动化。
