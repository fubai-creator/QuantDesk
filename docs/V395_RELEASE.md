# QuantDesk V3.9.5 — 股票/基金分区 · 原生 App 体验 · 双页跟手横滑 · 正式 release 签名

> 版本：**V3.9.5 / Android versionCode 45 / SQLite schema 13（无迁移）**。
> 发布时间：2026-12-29 下午。这是首个 **release 签名**版本；旧 debug 签名 APK（versionCode ≤ 44）不能覆盖安装，需卸载一次旧版后安装本包。

## 1. 用户本轮要求与交付

根据反馈：① 选股页股票和基金分开；② 体验更像原生 App；③ 正式 release 签名能做就直接做；④ 上次的双页跟手横滑优化保留到本次一起更新。

### 1.1 选股页：股票 / 场内基金彻底分区

- **顶部原生式资产分段切换**：`股票`（显示当前 A 股数量） / `场内基金`（显示当前基金数量），大触控区、金色激活态。
- **股票视图**（默认）：`全部A股` / `可交易池` / `精筛60` / `策略入选`；只从 `universe` 中取 `asset_class=stock`，不再混入基金。
- **基金视图**：`全部基金`（全部 ETF / LOF / REITs / 封闭基金）与 `模型精选20`；从 `universe` 中只取 `asset_class=fund`，独立标题/表格列/排序口径：
  - 标题“A股选股器 / 场内基金选基器”，副标题、页脚数据口径、空态/加载文案随资产切换；
  - 表头切换为“股票 / 基金”“综合/执行分 / 基金模型分”“主力净流入 / 主动买盘”“PE(TTM) / 规模(亿)”“六因子热力 / 基金因子热力”；
  - 基金行显示 `final_score ?? quant_score`；未进入模型精选20的基金显示量化分，不伪造模型分；PE 列改为 `size_yi` 规模；因子热力对基金展示实际基金因子；
  - 基金视图隐藏/禁用“主力净流入”排序，避免把基金主动买盘当作个股主力净流入；排序选项文案随资产更新；
  - 切换资产时清空当前筛选文本；分别记住股票/基金上次所在榜单。
- **选股表分批渲染**（承接 V3.9.4 待发布优化）：移动端首屏 18 行、桌面 64 行；距底部 140px 内自动按 48 行/批追加，最多仍 200 行；页脚实时显示“已显示 N 只”；切换/搜索/筛选/切榜单从轻量首屏重新开始，后台行情刷新保留已加载行数。
- 结果：`全部A股` 只显示 A 股（主板/创业板/科创板）；`可交易池` 只含 A 股可交易池（不再混入基金池）；`全部基金` 与 `模型精选20` 只显示基金；排序/筛选/点击详情沿用原有接口。

### 1.2 更像原生 App 的体验

1. **双页跟手横滑**（V3.9.4 待发布优化并入本版）：页面顶部（`scrollY≤6`）左右滑时，当前页与相邻页同时作为 GPU 合成层跟随手指；前 42% 屏宽 1:1 跟手、之后柔和阻尼到 90%；松手按 240ms 同一曲线完成两页滑动并立即更新标题/导航，未达阈值 220ms 回弹。只有当前页在顶部时启用双页预览；已向下滚动时沿用原横滑兜底；看股表格“先原生横滑 → 第一次只图形提示 → 3 秒内第二次才切页”、首末页白条保持不变。
2. **原生式下拉刷新**：在任一主页面滚动到最顶部，从空白/内容区域向下拉，顶部滑出胶囊式刷新指示器（旋转进度 → 旋转 loading → 结果）；达到 64px 松手后同步服务器最新行情快照（`/api/market/meta` → 有更新时拉 `/api/market` 并渲染），显示“行情已更新 / 行情已是最新”；失败显示“同步失败，请稍后重试”。不会在按钮/输入框、横向滚动表格、弹窗、抽屉里误触发；不影响纵向滚动；不必是管理员，也不会触发昂贵的全市场重算（管理员仍可用刷新按钮手动重算）。
3. **点当前底部标签回到顶部**：再次点击已激活的底部标签，平滑滚回页面顶部（不重建页面）；符合原生底部 Tab 习惯。
4. 保留 V3.9.4 的大图标底部导航、平滑指示器、柔和动效/精简/关闭偏好、看股防误触与边界白条。底部导航/登录/更新逻辑保持原样。

### 1.3 正式 release 签名

- 生成独立 **PKCS12 release keystore**：`quantdesk-release.p12`，RSA 4096，有效期 10000 天，别名 `quantdesk-release`，证书主题 `CN=QuantDesk, OU=Mobile, O=QuantDesk, L=Shanghai, ST=Shanghai, C=CN`。
- 证书 SHA-256：**`acb56644cde76a8c232a06748485fb886f7db2fa4cdb5d9de23c735326fa3b1b`**（SHA-1 `0324fbdb92b145187aeca0c03626911fe3183081`）。
- 本地位置：
  - 构建用：`mobile/android/signing/quantdesk-release.p12`（`.gitignore` 已忽略 `mobile/android/signing/` 与 `*.p12`）；
  - 备份：`C:\Users\常先生\QuantDesk-Signing\quantdesk-release.p12`；
  - 凭据/备份说明：同目录 `SIGNING-CREDENTIALS.txt`（**未入库，不要公开/提交**）；
  - Gradle 读取 `mobile/android/keystore.properties`（已忽略，内部用 ASCII 相对路径 `../signing/quantdesk-release.p12`，避免中文路径在 Java Properties 中乱码）。
- `mobile/android/app/build.gradle`：增加 `signingConfigs.release`，release 指定该签名；`minifyEnabled false`、`proguard-rules.pro` 保持；versionCode **45**、versionName **3.9.5**。
- `scripts/build_apk.ps1`：改为 `assembleRelease` → `app-release.apk`；构建后必须通过 `apksigner verify --print-certs`，且拒绝任何仍由 `Android Debug` 签名的包。`scripts/publish_apk_update.ps1` 的提示更新为签名迁移逻辑。
- **签名切换迁移策略**：
  - Android 要求覆盖安装的证书一致；debug（V3.9.1–3.9.4）→ release（3.9.5）无法直接覆盖，**需卸载旧版后手动安装 3.9.5 APK**。
  - 下载/安装不会删除服务端账号、自选/策略/交易/复盘数据；仅应用本地存储（登录会话、本地偏好、离线缓存、已下载更新）随卸载清除，装好后重新登录即可。
  - 后端 `/api/app/update` 对 `versionCode < 45` 的旧 debug 客户端返回 `update_available=false`、`migration_required=true`、`reason=signature_migration_required` 和迁移说明，**不再让旧版下载必然安装失败的包**；`version_code=45` 返回当前无更新。服务端前端（旧 APK 从服务器加载）会在“我的 → 应用更新”显示“需手动安装 / 请卸载旧版后手动安装…”且不触发下载。
  - 安装 3.9.5 后，后续版本继续由同一 release keystore 签名，恢复常规应用内更新（`version_code=45` 对应后续清单时 `update_available=true`）。
  - **keystore 与密码必须离线备份/妥善保管**：丢失后已安装用户将无法再应用内更新，只能再次卸载重装。

## 2. 产物与发布

| 项目 | 值 |
|---|---|
| APK | `dist/QuantDesk-Mobile-Android.apk`，**3.9.5 / versionCode 45**，**3,390,210 字节（3.23 MB）** |
| APK SHA-256 | `eb02f1ac7bb63ba50accd22ae687f2024034e14b2e1152c8ca64041aa8035385` |
| APK 签名 | `CN=QuantDesk, OU=Mobile, O=QuantDesk, L=Shanghai, ST=Shanghai, C=CN`；证书 SHA-256 `acb56644…fa3b1b` |
| EXE | `dist/QuantDesk.exe`，**86,986,436 字节（82.96 MB）**，SHA-256 `fe763cee6750650d94bb069bd183b4e2f5838c5e4b6221c7f12a0bc8ce63b6e3` |
| Schema | SQLite **13**，无新增迁移 |
| 更新清单 | `latest.json`：3.9.5 / 45 / 3,390,210 字节 / 上述 SHA；`publishedAt=2026-12-29T13:47:05+08:00`；已发布到生产 `C:\Users\Public\QuantDesk\data\quant\updates\` |
| 部署 | `update_backend.ps1 -NoToken` 已把 3.9.5 部署到 `C:\Users\Public\QuantDesk`；本机与公网 `/api/health`=3.9.5/schema 13；保留 cloudflared 命名隧道/固定域名/看门狗 |
| 公网下载 | `https://quantai.dpdns.org/api/app/download?v=3.9.5`（实测 3,390,210 字节，SHA-256 与本地/清单一致） |

APK 内嵌 `index.html`、`app.js`、`v13.css`、`v12.css`、`sw.js` 与磁盘一致；`classes.dex` 含 `AppUpdaterPlugin`/`downloadProgress`；`aapt2` 确认 versionCode 45/versionName 3.9.5；release 签名校验通过。

## 3. 验证记录

- **新功能回归 12/12**（`build/v395_features_test.py`）：A股默认股票视图且 boards 仅主板/创业板/科创板；可交易池只含股票；精筛60 只含股票并自动加载完 60；策略入选只含股票；切基金清空股票筛选并切换标题/表头/排序/计数；全部基金只含 ETF/LOF/REITs/封闭基金并加载到 200 上限；模型精选20 独立加载完 20；资产切换记忆上次榜单；下拉未达阈值收起、达到阈值显示原生指示器并完成同步；点当前底部标签从 scrollY 700 平滑回 0；无 JS 错误/无横向溢出。
- **双页横滑回归 28/28**（`build/v395_polish_test.py`）：双页拖拽相邻几何/1:1 跟手、AI/交易/我的预览、反向预览、短拖取消、边界白条回弹、看股原生滚动与两次守卫、分批加载 18→66→114→162→200、切页/搜索重置、精简模式、桌面 64 行、无残留 WAAPI/transform 等。
- **旧 UI 回归 34/34**（`build/v394_ui_smoke.py`）：导航/切页/看股守卫/偏好/窄屏/减少动态效果/桌面与策略检索全部保持。
- **pytest 140 项通过**（`build/v395-pytest-full.log`，exit 0；含更新契约新用例：debug 44 → migration_required、release 45 → future 46 正常更新、下载哈希/公开访问）。
- **公网生产核验 14/14**（`build/v395_prod_verify.py`，经 `https://quantai.dpdns.org`）：真实 HTTPS/Cloudflare（HSTS/cf-ray）、3.9.5/schema 13、43/44→迁移提示、45→无更新、APK 3,390,210 字节与清单/本地一致、v3.9.5 资源与 Service Worker；公网原生壳登录、股票/基金分区、下拉刷新、活动标签回顶、双页跟手横滑；模拟已装 debug 44 时“我的→应用更新”显示“需手动安装”且 `AppUpdater.download` 调用 0 次；无 JS 错误/无溢出。
- **数据基线**：users 5、reports 14、fund_flow_daily 39353 经核验前后不变；活跃会话 6→6；诊断会话已退出/清理（残留 0）。
- **构建检查**：`aapt2 dump badging` versionCode 45/versionName 3.9.5；`apksigner verify --print-certs` CN=QuantDesk / 证书 SHA-256 `acb56644…fa3b1b`；APK 内嵌资源与磁盘一致；classes.dex 含 AppUpdaterPlugin；Exe 与生产 EXE 哈希一致。

## 4. 截图

- `screenshots/v3/129-mobile-v395-stock-select.png`：股票视图（顶部“股票 / 场内基金”切换，全部A股，18 行首屏 + 加载提示）。
- `screenshots/v3/130-mobile-v395-fund-select.png`：基金视图（全部基金 / 模型精选20，基金模型分、主动买盘、规模、基金因子列）。
- `screenshots/v3/131-mobile-v395-pull-refresh.png`：下拉刷新指示器“松手同步最新行情”。
- `screenshots/v3/132-desktop-v395-stock-select.png`：桌面股票视图。

均为 dev 数据/测试账号，无生产会话内容。

## 5. 已知边界与后续

- 本机无真机/Android 模拟器：未实际执行“卸载旧版 → 安装 release APK”及系统安装器流程；APK 签名/版本/插件/资源通过静态与模拟验证。**首次安装必须由你在手机上完成**：先卸载旧 QuantDesk（debug 3.9.4），再安装 3.9.5 release APK，重新登录。
- 旧 debug 客户端由于签名不一致，不会也不能通过应用内更新自动迁移；这是 Android 安全机制的必然结果，已在更新接口与前端做迁移提示。卸载会清除本地偏好/登录状态，服务端账号与业务数据不受影响。
- keystore 仅在本地（仓库忽略目录 + 用户目录备份）；未上传 Git/云。请另行离线备份 `quantdesk-release.p12` 与 `SIGNING-CREDENTIALS.txt`；丢失将无法继续应用内更新。
- 下拉刷新是“同步服务器最新快照”，不是管理员手动全市场重算；管理员仍可用刷新按钮触发 `/api/refresh`。
- 未做真机陀螺仪/触感反馈、Tab 滚动位置记忆（双页预览与恢复滚动位置的平滑衔接需单独设计）；真实 Android 系统边缘返回手势与极边缘横滑仍需真机确认。
- 上轮“横滑待发布说明”见 [PENDING_SWIPE_SMOOTHNESS.md](PENDING_SWIPE_SMOOTHNESS.md)（已并入本版）。
