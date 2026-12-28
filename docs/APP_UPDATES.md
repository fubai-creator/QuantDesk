# QuantDesk Android 应用内更新（V3.9.3）

> 目标：不再每次让用户“传 APK → 手机上点安装”。3.9.2 起，旧客户端启动时会自动检查服务器更新，**后台下载新版 APK、校验 SHA-256，下载完成后提示一次系统安装确认**；后续版本无需再手动传文件。
>
> 重要限制先说：**标准 Android 不允许普通 App 静默覆盖自己**。系统安装器一定会让用户点一次“更新/安装”；首次还需授权“安装未知应用”。只有企业 MDM / Device Owner / Root 设备才能完全静默。本方案把能自动化的部分全部自动化，并保留 Android 的安全确认。

## 1. 最后需要手动装机一次

- **3.9.1 及更早 APK 没有更新器代码**，无法被服务器“推送”升级；必须手动安装一次 **3.9.2+ APK**（当前可直接安装 **3.9.3**，覆盖安装、保留数据）。
- 从 **3.9.2 起**，安装 3.9.3 / 3.9.4… 时：App 自动检查 → 自动后台下载 → 校验 → 提示安装，无需再传 APK 文件。**3.9.3 已发布，已装 3.9.2 的手机可直接通过 App 内更新到 3.9.3。**
- 如果当前手机是 3.9.0/3.9.1：直接安装 3.9.3（或先装 3.9.2 再自动升 3.9.3）即可，属于最后一次手动步骤。

## 2. 客户端流程（3.9.2+）

1. App 启动后（以及每 6 小时/从后台回到前台时）请求 `GET /api/app/update?platform=android&version_code=<当前 versionCode>`。
2. 服务器返回 `update_available=true` 时，App 立即在后台通过 `AppUpdater` 原生插件下载 `downloadUrl`（不阻塞终端使用），内容保存到 App 私有目录 `files/updates/QuantDesk-<versionCode>.apk`。
3. 原生下载器边下边算 SHA-256；下载完成后校验：
   - SHA-256 必须与清单一致；
   - 文件大小必须与清单一致（若清单提供）；
   - 如果同版本 APK 已在私有目录且哈希一致，直接复用，不重复下载。
4. 下载完成且用户已登录时，弹出“发现新版本”提示；也可在 **我的 → 应用更新** 查看进度、当前/最新版本、点击“立即安装”。
5. 点击“立即安装”调用 `AppUpdater.install()`：
   - 首次会跳转到系统“安装未知应用”权限页；允许后返回，再次点“立即安装”（或弹窗按钮）；
   - 之后调用系统安装器（`FileProvider` + `ACTION_VIEW`），由 Android 校验**包名、签名一致、versionCode 提升**并覆盖安装；数据/账号保留。
6. 用户点“稍后”不会丢安装包；下次启动或从“我的 → 应用更新”仍可安装。已下载的 APK 在应用私有目录，其他 App 无法读取。
7. 下载失败/网络异常只影响更新，不影响正常使用；可在“我的 → 应用更新”重试。

### Android 权限与限制

- 新增权限：`REQUEST_INSTALL_PACKAGES`（安装未知应用；Android 8+ 还需用户在系统设置中按 App 授权一次）。
- `FileProvider` 仅暴露 `files/updates/`；原生 `install()` 会拒绝安装该目录之外的任意路径，避免被诱导安装任意文件。
- 系统安装确认无法跳过；这不是实现缺陷，而是 Android 安全模型。
- APK 由 **debug 证书**签名（与 3.9.0/3.9.1 相同的 `c5eeb8a7…2078b`），所以可覆盖安装；调试签名不是正式发布签名，正式上架前应切换 release keystore（切换签名需要用户卸载重装一次，届时另行安排）。

## 3. 服务端接口与文件

数据目录默认 `<DATA_DIR>/updates/`（可在测试/运维时用 `QUANTDESK_UPDATE_DIR` 覆盖）：

```
updates/
  latest.json                  # 当前发布版本清单
  QuantDesk-3.9.3.apk          # 对应 APK（按版本命名）
```

`latest.json` 示例：

```json
{
  "platform": "android",
  "version": "3.9.3",
  "versionCode": 43,
  "fileName": "QuantDesk-3.9.3.apk",
  "size": 4346815,
  "sha256": "7df10e0d723206fef7b5d61977836d64987bc5d961ca3f4bcc1a176128133b0e",
  "publishedAt": "2026-12-28T23:20:36+08:00",
  "notes": "V3.9.3：导航平滑切换（滑动指示器/方向感转场/无点击蓝光闪烁）；AI策略导航取消特殊高亮与小黄点；策略库检索+分组筛选；整体 UI 与手机顶部栏/提示优化。"
}
```

公开接口（无需登录、无需共享访问口令，便于旧/坏客户端自更新；只暴露版本信息与 APK，不含用户数据）：

- `GET /api/app/update?platform=android&version_code=42`
  - 返回 `update_available`、`latest{version,versionCode,size,sha256,notes,publishedAt,downloadUrl}`。
  - 比较 `latest.versionCode > 客户端 versionCode` 才算可更新。
  - 文件名经过严格白名单校验；APK 大小必须与清单一致；清单缺失/损坏时返回“无更新”，不暴露文件系统路径。
- `GET /api/app/download?v=3.9.3`
  - 仅当 `v` 等于当前清单版本时返回当前 APK；`application/vnd.android.package-archive`，`Cache-Control: no-store`，`X-QuantDesk-SHA256` / `X-QuantDesk-Size` 响应头。
  - 旧版本 URL 在发布新版本后返回 404，避免缓存错包；客户端的 SHA-256 校验兜底。

> 安全说明：更新接口被加入 `PUBLIC_UPDATE_PATHS`，即使私有部署启用了共享访问口令，也可读取更新（否则旧客户端会因口令/登录问题永远拿不到修复）。更新包仍有 TLS、SHA-256 与 Android 签名校验。不要将 `updates/` 换成可被未授权写入的共享目录。

## 4. 以后发布新版：推荐流程

1. 修改版本号（四处必须一致）：
   - `mobile/android/app/build.gradle`：`versionCode` / `versionName`
   - `terminal/app.js`：`APP_VERSION_CODE` / `APP_VERSION`
   - `quantdesk/__init__.py`、`pyproject.toml`、`mobile/package.json`
   - `terminal/index.html`、`terminal/sw.js` 版本化资源
2. 运行测试：`python -m pytest tests -q`（`QUANTDESK_AUTO_REFRESH=0`）。
3. 构建并发布 APK 到服务器更新目录（默认 `%PUBLIC%\QuantDesk\data\quant\updates`）：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_apk.ps1 -Publish -Notes "3.9.4：更新说明..."
   ```
   - 也会同步 `terminal` → Capacitor www、编译 `AppUpdater` 原生插件、复制到 `dist\QuantDesk-Mobile-Android.apk`。
   - 只发布 APK 不重建 EXE 也可；客户端会在下次检查时看到更新。
   - 若服务器数据目录不在默认位置：`-TargetDir "D:\QuantDesk\data\quant\updates"`。
   - 也可分开执行：`scripts\build_apk.ps1` 然后 `scripts\publish_apk_update.ps1 -Notes "..."`。
4. 若本次同时改了后端：构建 EXE 并部署：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_exe.ps1
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\update_backend.ps1 -NoToken
   ```
   部署不会删除 `data\quant\updates`，已发布 APK 保留。
5. 验证（固定域名）：
   ```powershell
   (Invoke-RestMethod "https://quantai.dpdns.org/api/app/update?version_code=43").update_available
   # 旧 versionCode 应为 True；当前版本应为 False
   ```
   并确认 `/api/app/download?v=新版本` 返回的 SHA-256 与本地 APK 一致。
6. 手机：已装 3.9.2+ 的客户端下次启动会自动检查/下载/提示安装；老客户端（<=3.9.1）仍需手动装一次 3.9.2/3.9.3 作为“跳板”。V3.9.3 起 `v7.css`、`v12.css`、`app.js`、`admin.js` 均带 `?v=3.9.3`，避免 Cloudflare 返回旧 UI 资源；`sw.js` 缓存升级为 `quantdesk-shell-v3.9.3`。

## 5. 实际验证与本轮边界

- 本机 Android 工具链成功编译 3.9.3 APK（versionCode 43），已核对清单权限 `REQUEST_INSTALL_PACKAGES`、`FileProvider`、`classes4.dex` 中的 `AppUpdaterPlugin`、同签名证书与内嵌 www 资源一致（含新版 `index.html`、`app.js`、`v7.css`、`v12.css`、`sw.js`、`admin.js`）。
- 浏览器 + 模拟原生 `AppUpdater` 插件（V3.9.2 新增，V3.9.3 保留）的 Playwright 测试 11/11 通过：自动检查/后台下载参数/进度/登录后自动弹窗/稍后/我的更新面板/安装调用/无 JS 错误。V3.9.3 新增 UI/动效测试 44/44。
- 生产 3.9.3 实测：更新接口 3.9.2(42)→available、3.9.3(43)→current；公网 APK 下载 4,346,815 字节，SHA-256 与清单及本地 APK 一致，`Cache-Control: no-store`；生产 EXE 与构建产物哈希一致。
- **未在本机实际点过 Android 系统安装器**：当前环境没有 Android 模拟器/真机。`AppUpdaterPlugin` 已编译并静态校验，但“未知应用授权 → 系统安装确认 → 覆盖重启”必须在真机完成首次验证（最直接路径：3.9.2 → 3.9.3 首次自动更新）。若插件运行时有异常，请把手机上的错误提示/日志反馈回来。
- 3.9.3 仍为 debug 签名；正式发布签名、Keystore 等仍见 [SECURITY.md](SECURITY.md) 第 4 节。

## 6. 回滚/应急

- **暂停推送**：删除/重命名服务器 `data\quant\updates\latest.json`（不必删 APK），客户端即视为“无更新”；已下载但未安装的包仍在手机私有目录，可通过“我的 → 应用更新”或重启后手动安装。
- **发布修复版**：不要试图让客户端降级（Android 默认拒绝降级）；把 `versionCode` 再 +1，构建并发布即可。
- **SHA/签名不匹配**：下载器会删除临时文件并拒绝进入安装；系统也会拒绝签名不一致的包。排查清单文件与实际 APK 是否一致（重新运行 `publish_apk_update.ps1` 会自动重算）。
- **服务器地址**：更新请求使用 App 当前的 `API_BASE`（默认固定 `https://quantai.dpdns.org`）；私有部署请保证 `updates/` 在对应后端数据目录，或设置 `QUANTDESK_UPDATE_DIR`。
