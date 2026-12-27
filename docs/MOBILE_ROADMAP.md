# 移动化路线（V3.1已交付APK与桌面EXE · 后续）

## V3.1 已落地（取代下方“已落地PWA基础”为起点）

- 已构建Android安装包 `dist/QuantDesk-Mobile-Android.apk`（Capacitor7.6.11 WebView壳，内置最新前端；包名/版本/权限/签名已核对）；完整源码在`mobile/`。
- 已构建桌面单文件 `dist/QuantDesk.exe`（PyInstaller onefile + 图标 + 种子数据）；修复后的`start-quantdesk.cmd`优先复制/更新到ASCII目录`C:\Users\Public\QuantDesk\QuantDesk.exe`并启动，规避PyInstaller在中文exe路径下无法解压的兼容问题。
- 手机连接：PC `QuantDesk.exe --lan`或`start-quantdesk-lan.cmd`→控制台显示`http://局域网IP:8765`→手机App首次启动弹连接向导输入→测试并连接；CORS白名单仅`localhost/127.0.0.1/capacitor`来源；明文HTTP仅限可信Wi-Fi。
- 手机是**电脑端配套客户端**（数据/AI/SQLite仍在PC），不是独立离线Python后端；无真机/模拟器可安装实测，已用390×844模拟+原生壳标记完成连接/布局/交互验证。详见 [MOBILE_APP.md](MOBILE_APP.md)。

## V3.0 已落地（PWA基础）

- `terminal/manifest.webmanifest`：应用名、主题色、独立窗口、竖屏、192/512图标（`icon-192.png`、`icon-512.png`）。
- `terminal/sw.js`：仅缓存应用壳（HTML/CSS/JS/图标）；`/api/*` 永不缓存，真实账户/行情/AI始终走网络。
- `app.js` 注册service worker；支持“添加到主屏幕”（在HTTPS或localhost环境）。
- 390×844移动端布局已实测：决策终端、深研因子、个股详情（K线/雷达/筹码/热力图）、账户中心均无横向溢出；表格在卡片内横向滚动。
- `v3.css` 响应式：五因子pillars、AI聊天气泡/表格、QMT连接面板、移动端表单。

## 现在怎么在手机用

1. 手机与运行QuantDesk的电脑同一局域网；本机服务默认只绑`127.0.0.1`，需要你明确决定跨设备访问时用 `python -m quantdesk --host 0.0.0.0 --port 8765`（或反代），并配置Windows防火墙。
2. **安全前提**：当前无登录鉴权；不要在公共Wi-Fi或直接把8765端口映射到互联网；建议仅可信局域网+防火墙限制来源IP，或加Caddy/Nginx HTTPS+Basic/OIDC鉴权。
3. PWA安装需要安全上下文（HTTPS或localhost）；纯局域网HTTP可能只能用浏览器访问、不能注册service worker/安装。正式手机打包下一步用Capacitor（Android/iOS）或Tauri Mobile，把`terminal/`静态资源嵌入WebView，并配置后端URL/证书。

## 后续移动封装路线

1. **阶段A（PWA完善）**：HTTPS/反代+访问鉴权、离线壳、安装引导、推送（Web Push）AI策略与风险提醒。
2. **阶段B（Capacitor壳）**：Android先行为主；手机端只做研究/AI/真实人工回填；QMT终端仍在Windows电脑运行；移动端通过加密API连接本机网关；证书固定/仅允许HTTPS；生物识别解锁本地token。
3. **阶段C（产品级）**：账号体系/多租户可选；设备管理；审计导出；推送与告警；隐私合规（金融数据/个人信息）；上架前需专业安全评估与合规审查。
4. **不建议**：把QMT终端/券商资金账号直接搬到手机WebView；移动端不直接存券商密码或绕过官方终端。

## 手机端真实交易边界

- QMT官方柜台通常运行在Windows电脑；手机App作为远程控制/研究/通知端，不直接连接券商柜台。
- 任何真实委托需要有权限的QMT终端在线且用户在可信设备上明确操作；当前V3只支持桌面浏览器/手机浏览器访问同一后端，后续Capacitor打包再评估移动端二次确认/生物识别与安全存储。
