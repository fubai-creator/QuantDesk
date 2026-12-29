# QuantDesk V3.9.6 — 抓板/选股复盘 · 前瞻核对 · 多用户隔离 · 前瞻闭环 · 流畅切页与选股加速

> 版本：**V3.9.6 / Android versionCode 46 / SQLite schema 13（无迁移）**。<br>
> 发布时间：2026-12-29 晚。发布签名仍为 V3.9.5 启用的同一 release 证书（`CN=QuantDesk`，SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`）。<br>
> 完整研究/性能依据见 [V396_STRATEGY_AND_PERF.md](V396_STRATEGY_AND_PERF.md)；审计底稿在 `build/research_v396/` 与 `build/perf_v396/`。

## 1. 本轮用户要求与回答边界

用户反馈：抓板能力弱；高分股/推荐股不保证涨，涨得少还常跌；选股能力/策略不够强；希望蒸馏学习“股神”短期高收益打法；软件要“确实能获益”；界面卡、切换不流畅、选股页下的界面加载慢。

**诚实回答**：

- 没有在现有数据中找到可以对外宣称的稳健短线/抓板样本外 alpha；高分是研究质量/资金关注度评分，**不是次日涨幅预测**。把“高分”包装成“会上涨”是不诚实的，V3.9.6 反而把真实前瞻结果和高分池对照直接放到界面。
- 没有照搬任何“股神”收益宣传；只把常见短线打法拆成可检验假设（首板/连板、高开、量能、封单、资金流、过热、市场状态、退出与成本），用本地可得的日线/资金流数据检验，证据不足就不上线自动买入。
- 可确认并落地的是：**执行端高开护栏**、多用户口径修复、可验证的前瞻记录与前瞻闭环、成本/基准/样本外集中度的诚实披露，以及**实测有效的性能优化**。
- 软件仍不能保证盈利、不能保本、不能保证胜率；所有前瞻/回测均为历史仿真/描述性统计，不构成投资建议。

详细证据、样本量与“不可宣称”清单见 [V396_STRATEGY_AND_PERF.md](V396_STRATEGY_AND_PERF.md)。

## 2. 交付内容

### 2.1 策略/研究复盘与产品化

1. **决策页“系统候选 · 前瞻核对”面板**：
   - 当前账号试错候选（T+1 开→收、2日、胜率、最差、计划区间内参考）；
   - 高分池每日前 60（最后快照）的统一前瞻：全体、综合分 Top5、最终排名 Top5、rank IC、2日；
   - 旧版历史记录单列为“多用户混合口径”，明确不计入当前账号；
   - 明确“样本不足 / 高分 ≠ 必涨 / 不是收益证据”。
2. **多用户前瞻隔离（P0 修复）**：`signals` 写入带 `_meta.user_id/settings/settings_hash`，按用户幂等；`factor_snapshots.selected` 不再写用户名单；`/api/signals/review` 只统计当前用户；修复前旧记录隔离展示。
3. **前瞻闭环**：`_sim_review_worker` 每完成交易日自动回放虚拟账户 → 复盘 → 刷新前瞻缓存；修复 due 判断；信号核对刷新与 sim 账户解耦。新增 `/api/signals/review`（登录）与管理员 `/api/signals/review/refresh`。
4. **执行护栏**：
   - 计划卡新增“执行护栏（比评分更重要）”：高于区间上沿/高开>5%–7% 作废；开盘涨停不买；“目标价”改“技术止盈参考（非预测）”；
   - 首板/短线页明确高开不追；按证据保留 aggressive chase 的 gap>9% 上限，不收紧/放松；
   - 策略库“已验证候选”改“池内检验候选/非实盘保证”，披露 116 池幸存者偏差、10 万 vs 1 万成本、短线去最好 5 天/前 5 笔集中度与“没有足够证据支持自动买入”。
5. **时点/成本口径**：入场日按 `market_fetched_at`；成本分 10 万/1 万档；主统计与计划区间子样本并列。
6. **高分池研究**：120 个独立高分样本，12-28 全体 −0.31%、12-29 +1.41%（Top5 −0.34%）、rank IC 约 +0.14/0.00；12-29 仅比 800 只等权多约 +0.15pp。首板宽样本 2024/2025/2026 分别 −0.20%/+0.25%/+0.68%，但主要靠 2026-11 单月；gap>7% 训练/OOS 均稳定为负。

### 2.2 界面性能与体验

- 去掉整页/面板 transform 动画；点击切页/子页即时绘制，保留导航滑动指示器与横滑跟手动画。
- 只重绘当前可见模块；切页缓存（深研/短线/全市场表）与 `selectTab`/`tradeTab` 记忆；`scrollTo` 仅在已滚动时执行。
- 手机首屏分片：深研先 20 行、短线先 8 张卡，其余空闲补齐；桌面空闲预热；手机不做预热以免中低端启动窗口长任务。
- 紧凑全市场包 `/api/market/universe`：数组编码 7,450 行，**1,580KB JSON / 307KB gzip**（旧全量 **6,374KB / 888KB gzip**）；前端启动/轮询不再拉完整 `/api/market`；紧凑池存 IndexedDB，重复打开可离线还原选股表。
- AI 历史懒加载；重复进入不重拉；启动非关键请求后置。
- **PWA SW 作用域修复**：根路径 `/sw.js`（scope `/`，`Service-Worker-Allowed: /`），注销旧 `/assets/` scope，SHELL 移除 admin 资源；实测 scope `/`、`controller=true`、缓存 18 项、无 admin。
- 本地 dev 实测：首屏可见 **0.35–0.51s**；进入选股同步 27.6–38ms、无长任务；深研首次同步 **37.3–38.4ms**、首帧 20/60 行空闲补齐、**长任务 0**、最大帧缺口 **33.3–33.4ms**（旧 65–84ms 同步 / 65–84ms 长任务 / 72–172ms 缺口）；再进入同步 12ms；主导航切换最大缺口 16.8–33.4ms（旧 150–211ms）；桌面首屏 0.39–0.48s。

### 2.3 未做/边界

- 仍只有 2 个可评估前瞻入场日；不能证明/否定策略。需要继续积累 ≥30 笔/≥10 个入场日、经历震荡/下跌市。
- 旧混合记录无法准确归属；v38 资金流研究策略仍无每日实时流覆盖/无 sim 账户，仍只是研究候选。
- 本机无 Android 真机/模拟器；未做真机触感/系统边缘返回手势验证；4× CPU 最终版未重新做节流回归；公网登录后的首屏未直接实测（公网凭据与 dev 不一致），性能结论为本地 headless + 结构/载荷实测。
- 未新增“抓板稳赚”策略；不保证收益；不能把 10 万回测收益当 1 万账户可实现收益。

## 3. 测试与验证

| 项目 | 结果 |
|---|---|
| pytest 全套 | **148 passed**（含 `tests/test_v396_signal_review.py` 6 项、`tests/test_v396_forward_isolation.py` 2 项、更新后的 update feed 契约 45→46 等） |
| V3.9.6 发布回归（`build/v396_release_test.py`） | **16/16 PASS**：紧凑池/大包兼容、boot 无全量/无 AI、前瞻面板、高分/旧记录、子页缓存/DOM 复用、计划护栏、策略库标签、AI 懒加载、无错误 |
| V3.9.5 功能回归（`build/v396_features_test.py`） | **12/12 PASS**：股票/基金分区、懒加载、下拉刷新、回顶、无溢出 |
| 双页横滑/懒加载（`build/v396_polish_test.py`） | **28/28 PASS**（更新了“重进选股保留已加载行”和“切页无整页动画”的新预期） |
| 旧 UI/偏好/横滑/看股守卫（`build/v396_ui_smoke.py`） | **34/34 PASS**（更新了切页动画预期；SW 在测试中阻断；离线缓存项按无 SW 校验） |
| 性能对比（`build/v396_final_probe.py`） | `build/perf_v396/final_after.json`：见 2.2 与研究报告 |
| 开发库前瞻闭环 | 主模拟盘回放 12-28/12-29 产生 5 笔成交、权益 3 行、累计约 +5.42%；对照盘尚无成交；复盘生成 2 账户、数据截至 12-29 |
| 公网/生产核验 | 见下方第 5 节（部署后填写） |

## 4. 版本与产物

| 项目 | 值 |
|---|---|
| 应用版本 | **3.9.6** |
| Android versionCode | **46** |
| SQLite schema | **13（无迁移）** |
| 签名 | release keystore（同 V3.9.5），`CN=QuantDesk`，证书 SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b` |
| APK | `dist/QuantDesk-Mobile-Android.apk`；**3,400,147 字节**；SHA-256 `f49c356b6029db3973593f4ccfe79ca47917048e10bc8164ba65b9e8ef2825bc` |
| EXE | `dist/QuantDesk.exe`；**87,026,700 字节**；SHA-256 `971b8ebd6a612d0f681301bbc6cec5e3bd79c4f7f95ef5a37e1f2490b986b797` |
| 更新清单 | `updates/latest.json`：3.9.6 / 46 / 同 APK 哈希 |
| 前端缓存版本 | `app.js?v=3.9.6` / `v13.css?v=3.9.6` / SW `quantdesk-shell-v3.9.6` |

**升级**：3.9.5（release 签名，versionCode 45）可直接应用内更新到 3.9.6；旧 debug（≤44）仍不会收到可安装包，需卸载后手动安装一次（服务端账号/数据不受影响）。安装 3.9.6 后仍保留同一 release 签名，后续版本可继续应用内更新。

## 5. 生产部署与公网核验

### 5.1 公网边缘（`https://quantai.dpdns.org`，2026-12-29 20:25 左右）

- `/api/health` 200 = **3.9.6 / schema 13**；HTTPS 正常；
- 更新接口：`version_code=44` → `update_available=false`、`migration_required=true`；`version_code=45`（release 3.9.5）→ **`update_available=true`**；`version_code=46` → current；
- 公网 APK 下载 `3,400,147` 字节，SHA-256 `f49c356b6029db3973593f4ccfe79ca47917048e10bc8164ba65b9e8ef2825bc`，与清单/本地一致，`no-store`；
- 公网根页 200，引用 `app.js?v=3.9.6`、V3.9.6；
- 公网 `/sw.js` 200，`Service-Worker-Allowed: /`，`no-cache`，SHELL 为 `quantdesk-shell-v3.9.6` 且不含 admin 资源；
- 公网 `/assets/app.js?v=3.9.6` 含 `/api/market/universe`、`/sw.js` 根作用域注册。

### 5.2 生产数据/功能（本机 8765，18/18 PASS）

- 登录/启动：3.9.6 原生壳模拟 + 真实生产账号登录成功；启动 API 不含完整 `/api/market`、不含 `/api/ai/*`（AI 历史延后到进入 AI 页）。
- 前瞻面板：当前账号 0 笔已评估 / 待下一交易日 3 笔（本次登录写入当前账号专属信号）；高分池已评估 **120 只 / 2 个入场日 / 待 60 只**，明确“高分 ≠ 必涨”；旧版历史记录单列 **8 笔** 多用户混合口径。
- 生产前瞻缓存：`forward_check_cache.json` 已由后台 worker 生成（`as_of=2026-12-29`，高分池 n=120）。
- 选股页：紧凑全市场池显示 A 股 5,225 只、首屏 18 行；深研因子 60 行（手机首屏 20 行，空闲补齐 60/60）。
- 执行护栏：生产计划卡显示“次日开盘高于区间上沿 ¥63.24（约 +2.0%）→ 计划作废、不追”、目标列“技术止盈参考”。
- 策略库：显示“池内检验候选”“池内检验 · 非实盘保证”，含 1 万账户成本与“没有足够证据支持自动买入推荐”。
- 前瞻闭环（真实生产库）：`_sim_review_worker` 已把两个虚拟账户推进到 **2026-12-29**；主模拟盘 `v2_breakout_trail` 产生 **5 笔成交、6 条权益、现金 ¥3,625.70**，对照盘尚无成交；复盘写入 12-29 快照（主盘 `watch` 健康分 78，对照盘 `warming` 98），共 4 条 review 快照、11 条待成交信号。
- 多用户隔离：当前账号的 action_plan 已写入 6 行带 `_meta(user_id/settings/hash)` 的 `signals`；旧混合行仍为 **184 行** 且不混入当前账号；新快照 `factor_snapshots.selected=1` 行数为 0。
- 数据基线：users **5→5**、strategy_reports **14→14**、fund_flow_daily **40,315→40,315** 保持不变；诊断会话已退出/清理（lingering 0，活跃会话 9→9）；`signals` 因当前账号新写入由 184→190（预期）。

### 5.3 公网登录态限制

- 本环境在若干次自动化请求时收到 Cloudflare 人机验证（`Just a moment...` / 403 challenge）；公网 API/清单/APK/根页/SW 的只读请求在 20:25 左右复核为 200。**公网登录后的 UI 未能在本环境稳定自动化验证**，因此完整 UI 登录验证在生产数据上的本机 8765 完成，公网侧验证的是真实 HTTPS 边缘 + 更新/下载/静态/SW 契约。
- 用户手机如遇 Cloudflare 人机验证，属边缘 bot 防护；正常浏览器/客户端通过后即可使用。若 Android WebView 出现验证页，需要在 Cloudflare 侧调整 Bot 规则或使用可用浏览器完成验证；本轮未修改 Cloudflare 安全设置，也不会为测速而关闭防护。

## 6. 关键文件

- 策略/性能研究：[docs/V396_STRATEGY_AND_PERF.md](V396_STRATEGY_AND_PERF.md)
- 审计报告：[build/research_v396/audit_report.md](../build/research_v396/audit_report.md)、[build/perf_v396/REPORT.md](../build/perf_v396/REPORT.md)
- 新增后端：`quantdesk/signal_review.py`、`_sim_review_worker`、`/api/market/universe`、`/api/signals/review`
- 回归：`tests/test_v396_signal_review.py`、`tests/test_v396_forward_isolation.py`、`build/v396_release_test.py`、`build/v396_features_test.py`、`build/v396_polish_test.py`、`build/v396_ui_smoke.py`、`build/v396_final_probe.py`
- 截图：`screenshots/v3/133-mobile-v396-forward-review.png` … `139-desktop-v396-strategy-pool.png`（133/134 采集自开发示例库：旧混合记录 7 笔、高分池两日均值 +0.59%；生产审计口径为旧记录 8 笔、+0.55%，以正文为准）
