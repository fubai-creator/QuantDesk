# QuantDesk V3.12.0 — C2 前瞻 paper 账本 · 信号回放校验 · C2 口径修正

> 版本：**V3.12.0 / Android versionCode 49 / SQLite schema 14（无新迁移）**。
> 发布时间：2026-12-31 晚。Android 继续使用同一 release 证书（`CN=QuantDesk`，SHA-256 `acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`）。
> 研究/规则：[V311_PROFIT_RESEARCH.md](V311_PROFIT_RESEARCH.md)；上一版：[V311_RELEASE.md](V311_RELEASE.md)；QMT 验收：[QMT_REAL_ACCEPTANCE.md](QMT_REAL_ACCEPTANCE.md)。

## 1. 本轮新增

1. **C2 前瞻 paper 账本**：`quantdesk/high_board.py` 在每期计划生成后追加 `paper_trades`，后续收盘刷新用真实 K 线核对：
   - T+1 开盘是否涨停/停牌（不可买则 `blocked`）；
   - T+2 收盘是否跌停/停牌（跌停按下一可成交开盘顺延）；
   - 逐笔计算毛收益、10万净（扣 0.302%）、1万净（扣 0.752%，且 100 股 ≤ ¥2,000 才计）；
   - `public_status()` 的 `paper` 字段提供 total、closed_n、pending/entered/blocked、10万/1万净均/胜率/最差、最近 15 笔；
   - 短线强势页 C2 卡片显示“前瞻 paper（逐笔事件，非复利组合）已记录/已平仓/待入场/净均”。
   - **当前生产 2026-12-31 热度 16/60、0 计划、0 paper 记录（closed_n=0）**；这是诚实状态，后续出现信号并到 T+1/T+2 时才产生前瞻记录。仅 paper，不自动下单。
2. **离线回放校验**：新增 `build/research_v311/verify_high_board.py`，用研究 800 样本对 2025-01-01..2026-12-31 共 485 个交易日逐日重算并调用生产模块：
   - `k_step` 与研究报告 **0 不一致**；
   - 75 个出现信号日共 **161 个 W1/W2 信号**，与 C2 研究定义 **完全一致（0漏/0多）**。
   - 验证的是信号逻辑/热度计算复刻；不等于前瞻收益已验证。
3. **C2 口径修正**：计划 `entry_rule` 去掉误套的“高开>7%硬不追”，改为“开盘涨停/一字/停牌不买；本 C2 候选不额外设高开阈值；仅 paper/人工执行”。研究定义 C2 不加 gap 过滤；其他策略/页面的追高护栏不变。
4. **测试**：`tests/test_v311_high_board.py` 新增 paper 入场/退出/成本与开盘涨停 blocked 断言；全套 **197 passed**。

## 2. 验证

| 项目 | 结果 |
|---|---|
| pytest 全套 | **197 passed**（exit 0；`D:\Tmp\v312-full-pytest-1.log`） |
| 高标测试 | `tests/test_v311_high_board.py` 7 项通过（种子/热度、W1、W2、市场更新、盘中不覆盖、paper 生命周期、开盘涨停 blocked） |
| 高标回放 | 485 日、k 0 不一致、75 个信号日 161 信号与 C2 定义完全一致（`build/research_v311/verify_high_board.py`） |
| node | `node --check terminal/app.js` 通过 |
| UI 冒烟 | 6/6：C2 卡片、前瞻 paper 行、热度 16/60/证据、390px 无溢出、无 JS 错误、版本 3.12 加载（`D:\Temp\v311_highboard_ui.json`） |
| EXE 临时启动 | V3.12.0/schema 14、根页 V3.12.0 + `app.js?v=3.12.0`；随后停止 |

## 3. 产物

| 项目 | 值 |
|---|---|
| 版本 | **3.12.0 / Android versionCode 49 / schema 14** |
| 签名 | 同 release keystore，`CN=QuantDesk`，证书 SHA-256 `acb56644…fa3b1b` |
| APK | `dist/QuantDesk-Mobile-Android.apk`；**3,433,070 字节（3.27MB）**；SHA-256 `83d32b040d251abb43a61f587dc4cca885fcd79b4d192783f5a564332a959a9d` |
| EXE | `dist/QuantDesk.exe`；**87,235,246 字节（83.20MB）**；SHA-256 `cd3a68c62ef590dc8fdd15c4d9c6829a1de52d2fddee9bb866a353865fee0c40` |
| 更新清单 | 生产 `updates/latest.json`：3.12.0 / 49 / 同 APK 哈希 |
| 前端缓存 | `app.js?v=3.12.0` / `v13.css?v=3.12.0` / SW `quantdesk-shell-v3.12.0` |
| 升级前 DB 备份 | `build/release_v312/quantdesk_pre_v312_backup.db`；119,541,760 字节 |

**升级**：已安装 release 3.9.5/3.9.6/3.10.0/3.11.0（45/46/47/48）可直接应用内更新到 3.12.0；debug ≤44 仍需卸载后手动安装一次；schema 14 无迁移。

## 4. 生产部署与公网核验（2026-12-31 21:05 左右）

- 本机/公网 `/api/health` = **3.12.0 / schema 14**；qmt.import_ok=true、terminal_detected=false。
- 生产 EXE/APK 哈希与本地一致；公网根页 V3.12.0/`app.js?v=3.12.0`；SW `quantdesk-shell-v3.12.0`。
- 公网 APK 下载：3,433,070 字节，SHA-256 `83d32b04…959a9d`。
- 更新接口：vc=44 migration_required=true/update=false；vc=48 update=true→3.12.0/49；vc=49 current。
- 开放接口公网 `enabled=false`、`trading.available=false`；真机 QMT 仍未验收。
- 生产 `high_board_state.json`：signal_date 2026-12-31、k=16/60、n_lu=22、plans=0、paper_trades=0（仅 paper；尚无前瞻记录）。
- 数据库表计数与 V3.11 相同（无新迁移）；无 API Key/绑定/确认。

## 5. 边界

- C2 仍只做 paper：严格多重检验未过、2024 训练为负、W2 单独训练为负、1万成交受限；前瞻 paper 尚未积累（当前 0 记录）。
- 真实 QMT 真机下单/撤单/部成/费用仍未验收；本机无 QMT 终端；验收需用户按 [QMT_REAL_ACCEPTANCE.md](QMT_REAL_ACCEPTANCE.md) 在已授权机器执行。
- 高标热度/连板使用冻结 800 当前存续样本与启发式 ST/涨停；n_lu 每日估算需与真实涨停池核对；2026-12-29 样本 0 vs 全市场约 60 的代理异常未解决。
- C2 的 paper 为逐笔事件级、非复利、非完整组合净值；不能直接当实盘资金曲线。
