/* ==========================================================================
   QuantDesk V3.6 — Admin Console controller
   Vanilla ES2022. No frameworks, no build step, no external dependencies.
   - Auth: optional server access token (X-QuantDesk-Token) + user session Bearer.
   - All user-provided strings are rendered with textContent / DOM nodes only.
   - Tokens are never logged. Storage keys are shared with the main terminal.
   ========================================================================== */
(() => {
  "use strict";

  // -------------------------------------------------------------------------
  // Constants & state
  // -------------------------------------------------------------------------
  const LS = {
    base: "quantdesk_api_base",
    access: "quantdesk_access_token",
    session: "quantdesk_session_token",
    user: "quantdesk_user",
    lastUser: "quantdesk_admin_last_username",
  };
  const USERNAME_RE = /^[A-Za-z0-9_.\-\u4e00-\u9fff]{2,32}$/;
  const SIMPLE_PASSWORDS = new Set(["12345678", "password", "qwerty123", "11111111", "admin123", "quantdesk"]);
  const SECTION_IDS = ["overview", "users", "sessions", "settings", "events"];
  const ROLE_LABEL = { admin: "管理员", user: "普通成员" };
  const STATUS_LABEL = { active: "启用", disabled: "已停用" };
  const LIMIT_DEFAULT_MAX_USERS = 20;
  const LIMIT_DEFAULT_MAX_SESSIONS = 3;
  const USER_SYNC_KEYS = ["id", "username", "display_name", "role", "status", "is_super"];
  const SERVER_HINT = "请核对电脑端远程窗口显示的访问口令；远程 / 公网访问时必填。保存后会立即重试连接。";
  const NETWORK_HINT = "请确认服务器地址正确且电脑端 QuantDesk 正在运行；同一 Wi-Fi 请填写带端口的局域网地址（如 http://192.168.1.20:8765），跨网络请确认公网隧道仍然有效。";
  const ACTION_META = {
    "admin.bootstrap": { label: "初始化管理员", tone: "gold", icon: "shield" },
    "user.register": { label: "成员自助注册", tone: "cyan", icon: "user-plus" },
    "user.create": { label: "新增用户", tone: "green", icon: "user-plus" },
    "user.update": { label: "修改用户", tone: "cyan", icon: "edit" },
    "user.delete": { label: "删除用户", tone: "red", icon: "trash" },
    "user.reset_password": { label: "重置密码", tone: "amber", icon: "key" },
    "user.revoke_sessions": { label: "撤销用户会话", tone: "amber", icon: "logout" },
    "user.reset_totp": { label: "重置两步验证", tone: "amber", icon: "shield" },
    "session.revoke": { label: "撤销登录会话", tone: "amber", icon: "devices" },
    "settings.update": { label: "修改系统设置", tone: "violet", icon: "settings" },
    "auth.totp_enable": { label: "开启两步验证", tone: "green", icon: "shield" },
    "auth.totp_disable": { label: "关闭两步验证", tone: "amber", icon: "shield" },
    "auth.totp_recovery_codes": { label: "重新生成恢复码", tone: "amber", icon: "key" },
    "auth.login_2fa": { label: "两步验证登录", tone: "cyan", icon: "lock" },
    "auth.login_2fa_failed": { label: "两步验证失败", tone: "red", icon: "shield" },
  };

  const state = {
    apiBase: "",
    accessToken: "",
    sessionToken: "",
    user: null,
    session: null,
    status: null,
    view: "boot",

    // Auth gate
    authMode: "login", // login | setup | connection | no-access
    connectionForm: "login", // login | setup while authMode === "connection"
    authError: "",
    authErrorHint: "",
    authNotice: "",
    authBusy: false,
    openServer: false,
    serverDraft: { address: "", token: "" },
    loginUsernameDraft: "",
    loggingOut: false,

    // Dashboard data
    data: { overview: null, users: [], usersTotal: 0, sessions: [], events: [], llm: null, settings: null },
    errors: { overview: "", users: "", sessions: "", events: "" },
    userQuery: "",
    usersSeq: 0,
    usersLoading: false,
    reloadSeq: 0,
    refreshing: false,
    loadedOnce: false,
    lastLoadedAt: null,

    // Settings (saved values live in data.settings; draft holds raw form values while editing)
    settingDraft: null,
    settingsSaving: false,

    // Cross-tab / focus session sync
    lastStorageReloadAt: 0,
    lastFocusSyncAt: 0,
    focusSyncInFlight: false,

    // Dialogs
    userDialogMode: "create",
    userDialogTarget: null,
    resetMode: "reset",
    resetTarget: null,
    dialogBusy: false,
    confirmResolver: null,
  };

  // -------------------------------------------------------------------------
  // Tiny DOM helpers
  // -------------------------------------------------------------------------
  const $ = (id) => document.getElementById(id);
  const on = (target, type, handler, options) => {
    if (target) target.addEventListener(type, handler, options);
  };
  const prefersFinePointer = () => {
    try { return window.matchMedia("(hover: hover) and (pointer: fine)").matches; } catch (_) { return false; }
  };

  function append(parent, children) {
    for (const child of children.flat(Infinity)) {
      if (child === null || child === undefined || child === false) continue;
      parent.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
  }

  /** Create an element. User data must only ever be passed via `text` or text children. */
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = String(value);
      else if (key === "dataset") {
        for (const [dk, dv] of Object.entries(value)) {
          if (dv !== null && dv !== undefined) node.dataset[dk] = String(dv);
        }
      } else if (key === "style") Object.assign(node.style, value);
      else if (value === true) node.setAttribute(key, "");
      else node.setAttribute(key, String(value));
    }
    append(node, children);
    return node;
  }

  function icon(name, className = "icon") {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", className);
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", `#i-${name}`);
    svg.append(use);
    return svg;
  }

  function spinner(className = "btn-spinner") {
    return el("span", { class: className, "aria-hidden": "true" });
  }

  // -------------------------------------------------------------------------
  // Formatting helpers
  // -------------------------------------------------------------------------
  const pad2 = (n) => String(n).padStart(2, "0");

  function parseDate(value) {
    if (!value) return null;
    if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  function formatDateTime(value, withSeconds = false) {
    const d = parseDate(value);
    if (!d) return "—";
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}${withSeconds ? ":" + pad2(d.getSeconds()) : ""}`;
  }
  function formatShort(value) {
    const d = parseDate(value);
    if (!d) return "—";
    return `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }
  function formatDateOnly(value) {
    const d = parseDate(value);
    if (!d) return "—";
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
  }
  function formatEventTime(value) {
    const d = parseDate(value);
    if (!d) return "—";
    const now = new Date();
    if (d.getFullYear() === now.getFullYear()) return formatShort(d);
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }
  function formatClock(d) {
    const date = d instanceof Date ? d : parseDate(d);
    if (!date) return "—";
    return `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
  }
  function formatRelative(value) {
    const d = parseDate(value);
    if (!d) return "—";
    const diff = Date.now() - d.getTime();
    if (diff < 0) return diff > -300000 ? "刚刚" : formatShort(d);
    const sec = Math.floor(diff / 1000);
    if (sec < 45) return "刚刚";
    const min = Math.floor(sec / 60);
    if (min < 60) return `${min} 分钟前`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `${hr} 小时前`;
    const day = Math.floor(hr / 24);
    if (day < 30) return `${day} 天前`;
    return formatShort(d);
  }
  function toFiniteNumber(value, fallback = 0) {
    const n = Number(value);
    return Number.isFinite(n) ? n : fallback;
  }
  function formatInt(value) {
    const n = Number(value);
    return Number.isFinite(n) ? n.toLocaleString("en-US") : "—";
  }
  function formatMb(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return "—";
    return n >= 100 ? n.toFixed(1) : n.toFixed(2);
  }
  function clip(text, max = 180) {
    const s = String(text ?? "");
    return s.length > max ? `${s.slice(0, max - 1)}…` : s;
  }
  function firstGlyph(text) {
    const chars = Array.from(String(text || "").trim());
    if (!chars.length) return "?";
    return chars[0].toUpperCase();
  }
  function toneForUser(user) {
    const key = String((user && (user.id || user.username)) || "quantdesk");
    let hash = 2166136261;
    for (const ch of key) {
      hash ^= ch.codePointAt(0);
      hash = Math.imul(hash, 16777619);
    }
    return Math.abs(hash) % 6;
  }
  function displayNameOf(user) {
    if (!user) return "该成员";
    return String(user.display_name || user.username || "该成员");
  }
  function avatarEl(user, size = "") {
    return el("span", { class: `avatar ${size} avatar-${toneForUser(user)}`.trim(), "aria-hidden": "true", text: firstGlyph(displayNameOf(user)) });
  }
  function rolePill(roleOrUser) {
    const isObject = Boolean(roleOrUser) && typeof roleOrUser === "object";
    const role = isObject ? roleOrUser.role : roleOrUser;
    const superFlag = isObject && isSuper(roleOrUser);
    const admin = role === "admin";
    if (superFlag) return el("span", { class: "pill pill-role-super" }, icon("crown"), "超级管理员");
    return el("span", { class: `pill ${admin ? "pill-role-admin" : "pill-role-user"}` }, icon(admin ? "shield" : "user"), admin ? "管理员" : "普通成员");
  }
  function statusPill(status) {
    const active = status === "active";
    return el("span", { class: `pill ${active ? "pill-status-active" : "pill-status-disabled"}` }, el("span", { class: `status-dot ${active ? "is-on" : "is-off"}` }), active ? "启用" : "已停用");
  }
  function isSelfUser(user) {
    const me = state.user;
    if (!me || !user) return false;
    if (me.id && user.id) return String(me.id) === String(user.id);
    return Boolean(me.username) && String(me.username).toLowerCase() === String(user.username || "").toLowerCase();
  }
  function isSuper(user) {
    return Boolean(user && (user.is_super === true || user.is_super === 1 || user.is_super === "true"));
  }
  function roleKeyOf(user) {
    if (!user) return "user";
    if (isSuper(user)) return "super";
    return user.role === "admin" ? "admin" : "user";
  }
  function roleTextOf(user) {
    const key = roleKeyOf(user);
    return key === "super" ? "超级管理员" : key === "admin" ? "管理员" : "普通成员";
  }
  function roleNounOf(user) {
    const key = roleKeyOf(user);
    return key === "super" ? "超级管理员" : key === "admin" ? "管理员" : "成员";
  }
  function viewerIsSuper() {
    return isSuper(state.user);
  }
  function canEditSettings() {
    const settings = state.data.settings;
    if (settings && typeof settings.can_edit === "boolean") return Boolean(settings.can_edit);
    return viewerIsSuper();
  }
  function canEditUserAccount(target) {
    if (!target) return false;
    if (isSelfUser(target)) return true; // own display name only; role/status are handled separately
    if (target.role === "admin") return viewerIsSuper();
    return true;
  }
  function canChangeUserRole(target) {
    return Boolean(target) && viewerIsSuper() && !isSelfUser(target) && !isSuper(target);
  }
  function canChangeUserStatus(target) {
    // Regular admins may disable/enable ordinary members; only super admins may manage admin accounts.
    if (!target || isSelfUser(target) || isSuper(target)) return false;
    return target.role !== "admin" || viewerIsSuper();
  }
  function canResetOtherPassword(target) {
    if (!target || isSelfUser(target)) return false;
    return target.role !== "admin" || viewerIsSuper();
  }
  function canRevokeUserSessions(target) {
    if (!target || isSelfUser(target)) return false;
    return target.role !== "admin" || viewerIsSuper();
  }
  function canDeleteAccount(target) {
    if (!target || isSelfUser(target) || isSuper(target)) return false;
    return target.role !== "admin" || viewerIsSuper();
  }
  function canToggleAccountStatus(target) {
    if (!target || isSelfUser(target) || isSuper(target)) return false;
    return target.role !== "admin" || viewerIsSuper();
  }
  function canRevokeSession(session) {
    if (!session || session.current) return false;
    if (viewerIsSuper()) return true;
    // Contract: regular admins cannot revoke admin/super sessions (even own other devices use 我的 → 登录设备).
    return session.role !== "admin";
  }
  function toNumberOrNull(value) {
    if (value === null || value === undefined || value === "") return null;
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }
  function userLimitInfo() {
    const settings = state.data.settings || {};
    const stats = (state.data.overview && state.data.overview.stats) || {};
    const count = toNumberOrNull(settings.user_count) ?? toNumberOrNull(stats.users_total) ?? toFiniteNumber(state.data.usersTotal);
    const max = toNumberOrNull(settings.max_users) ?? toNumberOrNull(stats.max_users);
    const maxSessions = toNumberOrNull(settings.max_sessions_per_user) ?? toNumberOrNull(stats.max_sessions_per_user);
    return { count, max, maxSessions, full: max !== null && count >= max };
  }

  /** Parse a raw User-Agent into a human-friendly device summary. Input is untrusted text. */
  function parseDevice(uaRaw) {
    const ua = String(uaRaw || "").trim();
    if (!ua) return { icon: "monitor", summary: "未知设备", os: "", browser: "" };

    const isAndroid = /Android/i.test(ua);
    const isIOS = /iPhone|iPad|iPod/i.test(ua);
    const isTablet = /iPad/i.test(ua) || (isAndroid && !/Mobile/i.test(ua));
    const isMobile = isAndroid || isIOS || /Mobile/i.test(ua);

    let os = "";
    if (isAndroid) {
      const m = ua.match(/Android\s+([\d.]+)/i);
      os = m ? `Android ${m[1].split(".")[0]}` : "Android";
    } else if (isIOS) {
      const m = ua.match(/(?:iPhone OS|CPU OS|OS)\s+([\d_]+)/i);
      os = m ? `iOS ${m[1].split(/[._]/)[0]}` : "iOS";
    } else if (/Windows NT 10\.0/i.test(ua)) os = "Windows 10/11";
    else if (/Windows NT 6\.3/i.test(ua)) os = "Windows 8.1";
    else if (/Windows NT 6\.1/i.test(ua)) os = "Windows 7";
    else if (/Windows/i.test(ua)) os = "Windows";
    else if (/Macintosh|Mac OS X/i.test(ua)) os = "macOS";
    else if (/CrOS/i.test(ua)) os = "ChromeOS";
    else if (/Linux/i.test(ua)) os = "Linux";

    const isWechat = /MicroMessenger/i.test(ua);
    const isEdge = /Edg(?:e|A|iOS)?\//i.test(ua);
    const isOpera = /OPR\/|Opera/i.test(ua);
    const isSamsung = /SamsungBrowser\//i.test(ua);
    const isFirefox = /Firefox\/|FxiOS\//i.test(ua);
    const isChrome = /Chrome\/|CriOS\//i.test(ua);
    const isSafari = /Safari\//i.test(ua) && !isChrome && !isEdge && !isOpera && !isFirefox;
    const androidWebView = isAndroid && (/;\s*wv\)/i.test(ua) || (/Version\/[\d.]+/i.test(ua) && /Chrome\//i.test(ua) && !/Chrome\/[\d.]+ Mobile Safari/i.test(ua)));
    const iosWebView = isIOS && !/Safari\//i.test(ua) && !/CriOS\//i.test(ua) && !/FxiOS\//i.test(ua) && !/EdgiOS\//i.test(ua);
    const nativeApp = /QuantDesk|Capacitor/i.test(ua);

    let browser = "";
    if (isWechat) browser = "微信";
    else if (isEdge) browser = "Edge";
    else if (isOpera) browser = "Opera";
    else if (isSamsung) browser = "Samsung Internet";
    else if (isFirefox) browser = "Firefox";
    else if (iosWebView) browser = "iOS WebView";
    else if (androidWebView) browser = "Android WebView";
    else if (isChrome) browser = "Chrome";
    else if (isSafari) browser = "Safari";
    else if (/curl\//i.test(ua)) browser = "curl";
    else if (/python-requests|httpx|aiohttp|python/i.test(ua)) browser = "脚本客户端";
    else if (/PostmanRuntime/i.test(ua)) browser = "Postman";
    else if (/okhttp/i.test(ua)) browser = "OkHttp";
    else if (/Mozilla\//i.test(ua)) browser = "浏览器";

    if (nativeApp) {
      if (androidWebView) browser = "量策 App · Android WebView";
      else if (iosWebView) browser = "量策 App · iOS WebView";
      else if (browser === "Chrome" || browser === "浏览器") browser = "量策 App";
    }

    const parts = [];
    if (browser) parts.push(browser);
    if (os) parts.push(os);
    let summary = parts.join(" · ");
    if (!summary) summary = os ? `${os} 设备` : "未知设备";
    return { icon: isMobile ? "phone" : "monitor", summary, os, browser, tablet: isTablet };
  }

  // -------------------------------------------------------------------------
  // Storage (shared keys with terminal/app.js)
  // -------------------------------------------------------------------------
  function safeGet(key) {
    try { return window.localStorage.getItem(key) || ""; } catch (_) { return ""; }
  }
  function safeSet(key, value) {
    try { window.localStorage.setItem(key, String(value)); return true; } catch (_) { return false; }
  }
  function safeRemove(key) {
    try { window.localStorage.removeItem(key); } catch (_) { /* ignore */ }
  }
  function normalizeServerUrl(raw) {
    let v = String(raw || "").trim();
    if (!v) return "";
    if (!/^https?:\/\//i.test(v)) v = "http://" + v;
    try {
      const u = new URL(v);
      if (!/^https?:$/.test(u.protocol) || !u.hostname) return "";
      if (u.username || u.password) return "";
      // LAN servers need an explicit port; public domains may use default ports.
      const local = ["localhost", "127.0.0.1", "10.0.0.1"].includes(u.hostname) || /^192\.168\.|^10\.|^172\.(1[6-9]|2\d|3[01])\./.test(u.hostname);
      if (!u.port && (local || (u.protocol === "http:" && !/^[^.]+(\.[^.]+)+$/.test(u.hostname)))) return "";
      return `${u.protocol}//${u.host}`.replace(/\/+$/, "");
    } catch (_) { return ""; }
  }
  function readStoredUser() {
    try {
      const raw = safeGet(LS.user);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_) { return null; }
  }
  function loadConfig() {
    const storedRawBase = safeGet(LS.base);
    state.apiBase = normalizeServerUrl(storedRawBase);
    state.accessToken = safeGet(LS.access).trim();
    state.sessionToken = safeGet(LS.session).trim();
    state.serverDraft = { address: storedRawBase.trim(), token: state.accessToken };
    state.loginUsernameDraft = safeGet(LS.lastUser);
    if (!state.sessionToken) { safeRemove(LS.user); state.user = null; state.session = null; }
  }
  function persistSession() {
    if (state.sessionToken) safeSet(LS.session, state.sessionToken);
    if (state.user) safeSet(LS.user, JSON.stringify(state.user));
  }
  function clearStoredSession() {
    state.sessionToken = "";
    state.user = null;
    state.session = null;
    safeRemove(LS.session);
    safeRemove(LS.user);
  }
  function getBackHref() {
    const native = Boolean(window.Capacitor && typeof window.Capacitor.isNativePlatform === "function" && window.Capacitor.isNativePlatform()) || location.protocol === "capacitor:";
    return native ? "/index.html" : "/";
  }
  function updateBackLinks() {
    const href = getBackHref();
    document.querySelectorAll("#backTerminal, .js-back-terminal").forEach((a) => a.setAttribute("href", href));
  }
  function placeBackTerminal(where) {
    const link = $("backTerminal");
    if (!link) return;
    const target = where === "app" ? $("topActions") : $("authTopActions");
    if (target && link.parentElement !== target) target.prepend(link);
  }
  function updateSkipLink() {
    const link = $("skipLink");
    if (link) link.setAttribute("href", state.view === "app" ? "#mainContent" : "#authPanel");
  }

  // -------------------------------------------------------------------------
  // API layer
  // -------------------------------------------------------------------------
  async function api(path, { method = "GET", body, auth = true, signal } = {}) {
    const headers = { "bypass-tunnel-reminder": "true", Accept: "application/json" };
    if (state.accessToken) headers["X-QuantDesk-Token"] = state.accessToken;
    if (auth && state.sessionToken) headers.Authorization = `Bearer ${state.sessionToken}`;
    const init = { method, headers, cache: "no-store" };
    if (signal) init.signal = signal;
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch((state.apiBase || "") + path, init);
    } catch (error) {
      if (error && error.name === "AbortError") throw error;
      const err = new Error("无法连接服务器，请检查网络或服务器地址。");
      err.code = "network";
      err.cause = error;
      throw err;
    }
    let text = "";
    try { text = await res.text(); } catch (_) { text = ""; }
    let payload = null;
    if (text) {
      try { payload = JSON.parse(text); } catch (_) { payload = null; }
    }
    if (!res.ok) {
      let detail = "";
      if (payload) {
        if (typeof payload.detail === "string") detail = payload.detail.trim();
        else if (Array.isArray(payload.detail) && payload.detail[0] && typeof payload.detail[0].msg === "string") detail = payload.detail[0].msg.trim();
      }
      if (!detail) detail = res.status === 401 ? "请求未授权，请检查访问口令或重新登录。" : `请求失败（HTTP ${res.status}）`;
      const err = new Error(detail);
      err.status = res.status;
      err.code = (payload && payload.code) || "";
      err.payload = payload;
      throw err;
    }
    return payload || {};
  }
  function isServerTokenError(error) {
    return Boolean(error) && error.status === 401 && error.code !== "login_required" && /访问口令|access token|X-QuantDesk-Token/i.test(String(error.message || ""));
  }
  function isAdminPermissionError(error) {
    return Boolean(error) && error.status === 403 && /管理员权限/.test(String(error.message || ""));
  }

  // -------------------------------------------------------------------------
  // Toasts
  // -------------------------------------------------------------------------
  const toastTimers = new WeakMap();
  function dismissToast(node) {
    if (!node || !node.isConnected) return;
    const timer = toastTimers.get(node);
    if (timer) window.clearTimeout(timer);
    node.classList.add("is-leaving");
    window.setTimeout(() => node.remove(), 220);
  }
  function toast(message, type = "success", duration) {
    const region = $("toastRegion");
    if (!region) return;
    const icons = { success: "check-circle", error: "alert", info: "info", warn: "alert" };
    const node = el("div", { class: `toast is-${type}`, role: type === "error" ? "alert" : "status" });
    node.append(el("span", { class: "toast-icon", "aria-hidden": "true" }, icon(icons[type] || "info")));
    node.append(el("span", { class: "toast-text", text: String(message || "") }));
    const closeBtn = el("button", { type: "button", class: "toast-close", "aria-label": "关闭提示" }, icon("x"));
    closeBtn.addEventListener("click", () => dismissToast(node));
    node.append(closeBtn);
    const limit = window.matchMedia("(max-width: 620px)").matches ? 2 : 3;
    while (region.children.length >= limit) region.firstElementChild.remove();
    region.append(node);
    const ms = duration ?? (type === "error" ? 6000 : type === "warn" ? 5000 : 3600);
    toastTimers.set(node, window.setTimeout(() => dismissToast(node), ms));
  }

  // -------------------------------------------------------------------------
  // Button busy helpers
  // -------------------------------------------------------------------------
  const btnIdleHtml = new WeakMap();
  function setBtnBusy(btn, busy, text = "处理中…") {
    if (!btn) return;
    if (busy) {
      if (!btnIdleHtml.has(btn)) btnIdleHtml.set(btn, btn.innerHTML);
      btn.disabled = true;
      btn.classList.add("is-busy");
      btn.setAttribute("aria-busy", "true");
      btn.replaceChildren(spinner(), document.createTextNode(text));
    } else {
      if (btnIdleHtml.has(btn)) {
        btn.innerHTML = btnIdleHtml.get(btn);
        btnIdleHtml.delete(btn);
      }
      btn.disabled = false;
      btn.classList.remove("is-busy");
      btn.removeAttribute("aria-busy");
    }
  }
  async function withActionBusy(btn, task) {
    if (btn) {
      if (btn.dataset.busy === "1") return;
      btn.dataset.busy = "1";
      btn.disabled = true;
      btn.classList.add("is-busy");
      btn.setAttribute("aria-busy", "true");
    }
    try {
      await task();
    } finally {
      if (btn && btn.isConnected) {
        btn.dataset.busy = "";
        btn.disabled = false;
        btn.classList.remove("is-busy");
        btn.removeAttribute("aria-busy");
      }
    }
  }

  // -------------------------------------------------------------------------
  // Alerts, field errors, password visibility
  // -------------------------------------------------------------------------
  function fillAlert(target, { message = "", hint = "", iconName = "alert" } = {}) {
    if (!target) return;
    target.replaceChildren();
    target.append(icon(iconName));
    const body = el("div", { class: "alert-body" });
    body.append(el("span", { class: "alert-text", text: message || "" }));
    if (hint) body.append(el("span", { class: "alert-hint", text: hint }));
    target.append(body);
  }
  function setFormAlert(target, message, type = "error") {
    if (!target) return;
    if (!message) {
      target.hidden = true;
      target.replaceChildren();
      return;
    }
    target.className = `alert ${type === "info" ? "alert-info" : "alert-danger"}`;
    target.setAttribute("role", type === "info" ? "status" : "alert");
    fillAlert(target, { message, iconName: type === "info" ? "info" : "alert" });
    target.hidden = false;
  }
  function setFieldError(input, message) {
    if (!input) return;
    const field = input.closest(".field");
    if (!field) return;
    const errEl = field.querySelector(".field-error");
    const has = Boolean(message);
    field.classList.toggle("has-error", has);
    if (has) input.setAttribute("aria-invalid", "true");
    else input.removeAttribute("aria-invalid");
    if (errEl) {
      errEl.textContent = has ? message : "";
      errEl.hidden = !has;
    }
  }
  function clearFieldErrors(root) {
    if (!root) return;
    root.querySelectorAll(".field.has-error").forEach((field) => {
      field.classList.remove("has-error");
      const input = field.querySelector("input, select");
      if (input) input.removeAttribute("aria-invalid");
      const errEl = field.querySelector(".field-error");
      if (errEl) { errEl.textContent = ""; errEl.hidden = true; }
    });
  }
  function focusFirstError(root) {
    if (!root) return;
    const input = root.querySelector(".field.has-error input:not([disabled]), .field.has-error select:not([disabled])");
    if (input) input.focus({ preventScroll: false });
  }
  function setPasswordVisible(btn, visible) {
    if (!btn) return;
    const input = $(btn.dataset.togglePassword);
    if (!input) return;
    input.type = visible ? "text" : "password";
    btn.setAttribute("aria-pressed", String(visible));
    btn.setAttribute("aria-label", visible ? "隐藏密码" : "显示密码");
    const use = btn.querySelector("use");
    if (use) use.setAttribute("href", visible ? "#i-eye-off" : "#i-eye");
  }
  function togglePassword(btn) {
    const input = $(btn && btn.dataset.togglePassword);
    if (!input) return;
    setPasswordVisible(btn, input.type === "password");
  }
  function resetPasswordVisibility(root) {
    if (!root) return;
    root.querySelectorAll("[data-toggle-password]").forEach((btn) => setPasswordVisible(btn, false));
  }

  // -------------------------------------------------------------------------
  // Dialog helpers (native <dialog>)
  // -------------------------------------------------------------------------
  function syncModalState() {
    const anyOpen = Boolean(document.querySelector("dialog.modal[open]"));
    document.documentElement.classList.toggle("has-modal", anyOpen);
  }
  function openModal(dialog) {
    if (!dialog) return;
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
    }
    syncModalState();
  }
  function closeModal(dialog) {
    if (!dialog || !dialog.open) return;
    if (typeof dialog.close === "function") dialog.close();
    else {
      dialog.removeAttribute("open");
      dialog.dispatchEvent(new Event("close"));
    }
    syncModalState();
  }
  function closeAllDialogs() {
    document.querySelectorAll("dialog.modal[open]").forEach((dialog) => closeModal(dialog));
    if (state.confirmResolver) {
      const resolve = state.confirmResolver;
      state.confirmResolver = null;
      resolve(false);
    }
    state.dialogBusy = false;
    syncModalState();
  }
  function openConfirm({ title, message, extra = "", confirmLabel = "确认", cancelLabel = "取消", tone = "danger", iconName = "alert" }) {
    return new Promise((resolve) => {
      const dialog = $("confirmDialog");
      if (!dialog) { resolve(false); return; }
      if (state.confirmResolver) {
        const previous = state.confirmResolver;
        state.confirmResolver = null;
        previous(false);
      }
      state.confirmResolver = resolve;
      $("confirmTitle").textContent = String(title || "确认操作");
      $("confirmMessage").textContent = String(message || "");
      const extraEl = $("confirmExtra");
      extraEl.textContent = String(extra || "");
      extraEl.hidden = !extra;
      const iconEl = $("confirmIcon");
      iconEl.className = `confirm-icon${tone === "primary" ? " is-primary" : tone === "warning" ? " is-warn" : ""}`;
      iconEl.replaceChildren(icon(iconName));
      const okBtn = $("confirmOkBtn");
      okBtn.textContent = confirmLabel;
      okBtn.className = `btn ${tone === "danger" ? "btn-danger-solid" : "btn-primary"}`;
      $("confirmCancelBtn").textContent = cancelLabel;
      openModal(dialog);
      requestAnimationFrame(() => { const cancel = $("confirmCancelBtn"); if (cancel) cancel.focus({ preventScroll: true }); });
    });
  }

  // -------------------------------------------------------------------------
  // Auth helpers
  // -------------------------------------------------------------------------
  function updateVersionTexts(status) {
    const version = String((status && status.version) || (state.data.overview && state.data.overview.version) || "").trim();
    if (!version) return;
    // The auth hero keeps the product brand (V3.6); the dashboard footer shows the live server version.
    const foot = $("footVersion");
    if (foot) foot.textContent = `V${version.replace(/^v/i, "")}`;
  }
  function authSetBusy(btn, busy, text) {
    state.authBusy = busy;
    if (btn && btn.isConnected) setBtnBusy(btn, busy, text);
  }
  function syncServerDraftFromDom() {
    const addr = $("serverAddress");
    const tok = $("serverToken");
    if (addr) state.serverDraft.address = addr.value;
    if (tok) state.serverDraft.token = tok.value;
  }
  /** Persist the server connection fields. Returns {ok} or {ok:false, field, message}. */
  function commitServerInputs() {
    syncServerDraftFromDom();
    const rawAddr = state.serverDraft.address.trim();
    const token = state.serverDraft.token.trim();
    const norm = normalizeServerUrl(rawAddr);
    if (rawAddr && !norm) {
      return { ok: false, field: "serverAddress", message: "服务器地址格式不正确：请填写 http://IP:端口 或 https://域名（例如 http://192.168.1.20:8765）。" };
    }
    state.apiBase = norm;
    state.accessToken = token;
    if (norm) safeSet(LS.base, norm); else safeRemove(LS.base);
    if (token) safeSet(LS.access, token); else safeRemove(LS.access);
    state.serverDraft = { address: norm || rawAddr, token };
    const addrEl = $("serverAddress");
    if (addrEl && rawAddr) addrEl.value = norm || rawAddr;
    const tokEl = $("serverToken");
    if (tokEl && tokEl.value !== token) tokEl.value = token;
    updateServerSummary();
    return { ok: true };
  }
  function updateServerSummary() {
    const elSummary = $("serverSummaryValue");
    if (!elSummary) return;
    if (state.apiBase) {
      let host = state.apiBase;
      try { host = new URL(state.apiBase).host; } catch (_) { /* keep raw */ }
      elSummary.textContent = `${host}${state.accessToken ? " · 已填访问口令" : " · 未填访问口令"}`;
    } else {
      elSummary.textContent = `当前站点${state.accessToken ? " · 已填访问口令" : ""}`;
    }
    const useCurrentBtn = $("useCurrentSiteBtn");
    if (useCurrentBtn) useCurrentBtn.hidden = !state.apiBase && !state.accessToken;
  }
  function showServerFieldError(result) {
    state.authError = result.message;
    state.authErrorHint = "";
    state.authNotice = "";
    state.openServer = true;
    state.authErrorField = result.field || "";
    renderAuth();
    requestAnimationFrame(() => { const field = $(result.field || "serverAddress"); if (field) field.focus(); });
  }
  function enterConnectionError(error, { network = false, form = "login" } = {}) {
    state.authMode = "connection";
    state.connectionForm = form;
    state.authError = network ? (error.message || "无法连接服务器。") : (error.message || "需要服务器访问口令。");
    state.authErrorHint = network ? NETWORK_HINT : SERVER_HINT;
    state.authNotice = "";
    state.openServer = true;
    state.authBusy = false;
    renderAuth();
    if (prefersFinePointer()) {
      requestAnimationFrame(() => {
        const field = $(network ? "serverAddress" : "serverToken");
        if (field) field.focus({ preventScroll: true });
      });
    }
  }
  function applySession(res) {
    const token = String((res && res.token) || "");
    const user = res && res.user;
    if (!token || !user || typeof user !== "object") throw new Error("服务器返回的登录信息不完整，请稍后重试。");
    state.sessionToken = token;
    state.user = user;
    state.session = res.session || null;
    persistSession();
    if (user.username) {
      state.loginUsernameDraft = String(user.username);
      safeSet(LS.lastUser, String(user.username));
    }
    if (state.status) state.status = { ...state.status, needs_setup: false, has_users: true };
  }
  function resetDashboardState() {
    state.data = { overview: null, users: [], usersTotal: 0, sessions: [], events: [], llm: null, settings: null };
    state.errors = { overview: "", users: "", sessions: "", events: "" };
    state.userQuery = "";
    state.usersSeq += 1;
    state.usersLoading = false;
    state.reloadSeq += 1;
    state.refreshing = false;
    state.loadedOnce = false;
    state.lastLoadedAt = null;
    state.settingDraft = null;
    state.settingsSaving = false;
    state.userDialogMode = "create";
    state.userDialogTarget = null;
    state.resetMode = "reset";
    state.resetTarget = null;
    state.dialogBusy = false;
    state.lastFocusSyncAt = 0;
    state.focusSyncInFlight = false;
    const input = $("userSearchInput");
    if (input) input.value = "";
  }

  // -------------------------------------------------------------------------
  // Auth gate rendering
  // -------------------------------------------------------------------------
  function authLoginTemplate(isConnection) {
    return `
      <form id="loginForm" class="auth-form" novalidate>
        <div class="field">
          <label for="loginUsername">用户名</label>
          <div class="input-wrap has-leading">
            <span class="input-leading" aria-hidden="true"><svg class="icon"><use href="#i-user"></use></svg></span>
            <input id="loginUsername" name="username" type="text" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="64" placeholder="请输入管理员用户名" required>
          </div>
          <p class="field-error" role="alert" hidden></p>
        </div>
        <div class="field">
          <label for="loginPassword">密码</label>
          <div class="input-wrap">
            <input id="loginPassword" name="password" type="password" autocomplete="current-password" maxlength="72" placeholder="请输入登录密码" required>
            <button type="button" class="input-icon-btn" data-toggle-password="loginPassword" aria-label="显示密码" aria-pressed="false"><svg class="icon" aria-hidden="true"><use href="#i-eye"></use></svg></button>
          </div>
          <p class="field-error" role="alert" hidden></p>
        </div>
        <button type="submit" class="btn btn-primary btn-lg btn-block"><svg class="icon" aria-hidden="true"><use href="#i-arrow-right"></use></svg><span>${isConnection ? "保存连接并登录" : "登录管理后台"}</span></button>
      </form>`;
  }

  function authRegisterTemplate(isConnection, knownSetup) {
    return `
      <form id="registerForm" class="auth-form" novalidate>
        <div class="setup-callout">
          <svg class="icon" aria-hidden="true"><use href="#i-shield"></use></svg>
          <div><strong>首次启用 · 仅此一次</strong>首位账号将成为<strong style="display:inline;color:inherit">超级管理员</strong>（可管理管理员账号与系统设置）。本机已有的 AI 对话、消息与策略设置将自动归属到该账号，不会丢失；此后新增的成员各自拥有独立的对话与设置。</div>
        </div>
        <div class="field">
          <label for="registerDisplayName">显示名称（可选）</label>
          <input id="registerDisplayName" name="display_name" type="text" autocomplete="name" maxlength="32" placeholder="例如：张老师">
          <p class="field-error" role="alert" hidden></p>
        </div>
        <div class="field">
          <label for="registerUsername">用户名</label>
          <input id="registerUsername" name="username" type="text" autocomplete="username" autocapitalize="none" spellcheck="false" maxlength="32" placeholder="2–32 位，中英文、数字、下划线等" required>
          <p class="field-hint">2–32 位，仅支持中英文、数字、下划线、短横线和点。</p>
          <p class="field-error" role="alert" hidden></p>
        </div>
        <div class="field">
          <label for="registerPassword">密码</label>
          <div class="input-wrap">
            <input id="registerPassword" name="password" type="password" autocomplete="new-password" maxlength="72" placeholder="至少 8 位，不能与用户名相同" required>
            <button type="button" class="input-icon-btn" data-toggle-password="registerPassword" aria-label="显示密码" aria-pressed="false"><svg class="icon" aria-hidden="true"><use href="#i-eye"></use></svg></button>
          </div>
          <p class="field-hint">至少 8 位、不超过 72 位，不能与用户名相同；请避免常见弱口令。</p>
          <p class="field-error" role="alert" hidden></p>
        </div>
        <div class="field">
          <label for="registerConfirm">确认密码</label>
          <div class="input-wrap">
            <input id="registerConfirm" name="confirm_password" type="password" autocomplete="new-password" maxlength="72" placeholder="再次输入密码" required>
            <button type="button" class="input-icon-btn" data-toggle-password="registerConfirm" aria-label="显示密码" aria-pressed="false"><svg class="icon" aria-hidden="true"><use href="#i-eye"></use></svg></button>
          </div>
          <p class="field-error" role="alert" hidden></p>
        </div>
        <button type="submit" class="btn btn-primary btn-lg btn-block"><svg class="icon" aria-hidden="true"><use href="#i-shield"></use></svg><span>${isConnection ? "保存连接并初始化" : "初始化管理员账号"}</span></button>
      </form>`;
  }

  function authServerTemplate(open) {
    return `
      <details id="serverSettings" class="server-settings"${open ? " open" : ""}>
        <summary>
          <span class="server-summary-icon" aria-hidden="true"><svg class="icon"><use href="#i-server"></use></svg></span>
          <span class="server-summary-text"><strong>服务器连接设置</strong><small id="serverSummaryValue">当前站点</small></span>
          <svg class="icon server-chevron" aria-hidden="true"><use href="#i-chevron-down"></use></svg>
        </summary>
        <form id="serverForm" class="server-body" novalidate>
          <div class="field">
            <label for="serverAddress">服务器地址（可留空=当前站点）</label>
            <input id="serverAddress" name="server_address" type="text" inputmode="url" autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="300" placeholder="留空 = 当前站点；远程填 http://IP:8765 或 https://xxx.trycloudflare.com">
            <p class="field-error" role="alert" hidden></p>
          </div>
          <div class="field">
            <label for="serverToken">服务器访问口令</label>
            <div class="input-wrap">
              <input id="serverToken" name="server_token" type="password" autocomplete="off" maxlength="256" placeholder="本机模式可留空">
              <button type="button" class="input-icon-btn" data-toggle-password="serverToken" aria-label="显示密码" aria-pressed="false"><svg class="icon" aria-hidden="true"><use href="#i-eye"></use></svg></button>
            </div>
            <p class="field-error" role="alert" hidden></p>
          </div>
          <p class="field-hint">远程 / 公网访问时必填；同一 Wi-Fi 直连请填写电脑的局域网地址（含端口）。口令与会话只保存在当前设备，不会写入日志。</p>
          <div class="server-actions">
            <button type="submit" class="btn btn-secondary btn-block" id="saveServerBtn"><svg class="icon" aria-hidden="true"><use href="#i-refresh"></use></svg><span>保存并重试连接</span></button>
            <button type="button" class="btn btn-quiet btn-block" data-auth-action="use-current-site" id="useCurrentSiteBtn" hidden>恢复为当前站点</button>
          </div>
        </form>
      </details>`;
  }

  function renderNoAccess(panel) {
    const user = state.user || {};
    const name = displayNameOf(user);
    const username = user.username || "—";
    panel.innerHTML = `
      <div class="auth-card auth-card-denied" data-mode="no-access">
        <div class="auth-card-head">
          <span class="auth-card-icon tone-red" aria-hidden="true"><svg class="icon"><use href="#i-lock"></use></svg></span>
          <p class="eyebrow">ACCESS RESTRICTED</p>
          <h2 class="auth-card-title" id="authTitle">当前账号不是管理员</h2>
          <p class="auth-card-sub">该账号已登录，但没有管理后台的访问权限。</p>
        </div>
        <div id="authNotice" class="alert alert-info" role="status" hidden></div>
        <div class="denied-who">
          <span class="avatar avatar-${toneForUser(user)}" id="deniedAvatar" aria-hidden="true"></span>
          <div class="denied-who-meta"><strong id="deniedName"></strong><span id="deniedHandle"></span></div>
          <span class="pill pill-role-user"><svg class="icon" aria-hidden="true"><use href="#i-user"></use></svg>普通成员</span>
        </div>
        <p class="denied-text">你已登录，但当前角色为「普通成员」，无法进入管理后台。你仍可以返回终端，继续使用行情、策略库、模拟盘与自己的 AI 对话。</p>
        <div class="denied-actions">
          <button type="button" class="btn btn-primary btn-lg btn-block" data-auth-action="logout"><svg class="icon" aria-hidden="true"><use href="#i-logout"></use></svg><span>退出登录并切换账号</span></button>
          <a class="btn btn-secondary btn-lg btn-block js-back-terminal" href="/"><svg class="icon" aria-hidden="true"><use href="#i-terminal"></use></svg><span>返回终端</span></a>
        </div>
        <p class="auth-secure-note"><svg class="icon" aria-hidden="true"><use href="#i-info"></use></svg><span>如需管理后台权限，请联系现有管理员在「用户管理」中将你的角色调整为管理员。</span></p>
      </div>`;
    $("deniedAvatar").textContent = firstGlyph(name);
    $("deniedName").textContent = name;
    $("deniedHandle").textContent = `@${username} · ${ROLE_LABEL[user.role] || "普通成员"}`;
    updateBackLinks();
    applyAuthBanners();
    resetPasswordVisibility(panel);
  }

  function renderAuth() {
    const panel = $("authPanel");
    if (!panel) return;
    if (state.authMode === "no-access") {
      renderNoAccess(panel);
      return;
    }
    const mode = state.authMode;
    const isConnection = mode === "connection";
    const formMode = isConnection ? (state.connectionForm === "setup" ? "setup" : "login") : (mode === "setup" ? "setup" : "login");
    const isSetup = formMode === "setup";
    const knownSetup = Boolean(state.status && state.status.needs_setup);
    const iconName = isSetup ? "shield" : isConnection ? "server" : "lock";
    const eyebrow = isSetup ? "FIRST-RUN SETUP" : isConnection ? "SERVER CONNECTION" : "SECURE ACCESS";
    const title = isSetup ? "初始化管理员账号" : isConnection ? "连接到管理后台" : "管理员登录";
    const subtitle = isSetup
      ? "首次启用：创建第一位超级管理员，随后可邀请团队成员加入。"
      : isConnection
        ? "验证服务器连接后，登录或初始化管理员账号。"
        : "使用管理员账号进入量策 QuantDesk 管理后台。";

    let switchHtml = "";
    if (isConnection) {
      switchHtml = isSetup
        ? `<button type="button" class="link-btn" data-auth-action="switch-form" data-form="login">已有管理员账号？去登录</button>`
        : `<button type="button" class="link-btn" data-auth-action="switch-form" data-form="setup">首次部署？初始化管理员账号</button>`;
    } else if (isSetup) {
      switchHtml = knownSetup ? "" : `<button type="button" class="link-btn" data-auth-action="switch-login">已有管理员账号？去登录</button>`;
    } else {
      switchHtml = `<span>账号由管理员创建；无法登录时请联系管理员重置密码。</span>`;
    }

    const serverOpen = isConnection || state.openServer;
    const formLabel = isConnection ? `<p class="auth-form-label">${isSetup ? "或直接初始化管理员账号" : "或直接登录管理员账号"}</p>` : "";
    panel.innerHTML = `
      <div class="auth-card" data-mode="${mode}">
        <div class="auth-card-head">
          <span class="auth-card-icon tone-${isSetup ? "gold" : isConnection ? "cyan" : "gold"}" aria-hidden="true"><svg class="icon"><use href="#i-${iconName}"></use></svg></span>
          <p class="eyebrow">${eyebrow}</p>
          <h2 class="auth-card-title" id="authTitle">${title}</h2>
          <p class="auth-card-sub">${subtitle}</p>
        </div>
        <div id="authAlert" class="alert alert-danger" role="alert" hidden></div>
        <div id="authNotice" class="alert alert-info" role="status" hidden></div>
        ${isConnection ? authServerTemplate(serverOpen) + formLabel : ""}
        ${isSetup ? authRegisterTemplate(isConnection, knownSetup) : authLoginTemplate(isConnection)}
        ${isConnection ? "" : authServerTemplate(serverOpen)}
        ${switchHtml ? `<div class="auth-switch">${switchHtml}</div>` : ""}
        <p class="auth-secure-note"><svg class="icon" aria-hidden="true"><use href="#i-lock"></use></svg><span>登录状态保存在当前设备；公共设备使用后请退出登录。</span></p>
      </div>`;

    // Fill drafts & dynamic text through properties (never unsanitised HTML).
    const addrEl = $("serverAddress");
    if (addrEl) addrEl.value = state.serverDraft.address;
    const tokEl = $("serverToken");
    if (tokEl) tokEl.value = state.serverDraft.token;
    if (!isSetup) {
      const userEl = $("loginUsername");
      if (userEl) userEl.value = state.loginUsernameDraft || safeGet(LS.lastUser) || "";
    }
    updateServerSummary();
    applyAuthBanners();
    resetPasswordVisibility(panel);
    if (state.authErrorField) {
      const field = $(state.authErrorField);
      if (field) setFieldError(field, state.authError || "请检查填写内容。");
      state.authErrorField = "";
    }
  }

  function applyAuthBanners() {
    const alert = $("authAlert");
    if (alert) {
      if (state.authError) {
        alert.className = "alert alert-danger";
        alert.setAttribute("role", "alert");
        fillAlert(alert, { message: state.authError, hint: state.authErrorHint || "", iconName: "alert" });
        alert.hidden = false;
      } else {
        alert.hidden = true;
        alert.replaceChildren();
      }
    }
    const notice = $("authNotice");
    if (notice) {
      if (state.authNotice) {
        notice.className = "alert alert-info";
        notice.setAttribute("role", "status");
        fillAlert(notice, { message: state.authNotice, iconName: "info" });
        notice.hidden = false;
      } else {
        notice.hidden = true;
        notice.replaceChildren();
      }
    }
  }

  function showAuthView({ focus = "" } = {}) {
    state.view = "auth";
    document.body.dataset.view = "auth";
    $("bootView").hidden = true;
    $("appView").hidden = true;
    $("authView").hidden = false;
    placeBackTerminal("auth");
    updateSkipLink();
    updateBackLinks();
    renderAuth();
    window.scrollTo(0, 0);
    if (focus) requestAnimationFrame(() => { const node = $(focus); if (node) node.focus({ preventScroll: true }); });
  }

  async function routeAfterStatus({ fromRetry = false } = {}) {
    const status = state.status || {};
    if (status.needs_setup) {
      clearStoredSession();
      state.authMode = "setup";
      state.connectionForm = "setup";
      state.authError = "";
      state.authErrorHint = "";
      state.authNotice = fromRetry ? "服务器连接成功，请创建第一位管理员。" : "";
      state.openServer = false;
      showAuthView();
      return;
    }
    if (state.sessionToken) {
      try {
        const me = await api("/api/auth/me");
        if (me && me.user && typeof me.user === "object") {
          state.user = me.user;
          state.session = me.session || null;
          safeSet(LS.user, JSON.stringify(me.user));
          if (me.user.role === "admin") {
            await enterDashboard();
            return;
          }
          state.authMode = "no-access";
          state.authError = "";
          state.authErrorHint = "";
          state.authNotice = "";
          state.openServer = false;
          showAuthView();
          return;
        }
        clearStoredSession();
      } catch (error) {
        if (isServerTokenError(error)) {
          state.authMode = "connection";
          state.connectionForm = "login";
          state.authError = error.message || "需要服务器访问口令。";
          state.authErrorHint = SERVER_HINT;
          state.authNotice = "";
          state.openServer = true;
          showAuthView({ focus: prefersFinePointer() ? "serverToken" : "" });
          return;
        }
        if (error.status === 401) {
          clearStoredSession();
          state.authMode = "login";
          state.authError = "";
          state.authErrorHint = "";
          state.authNotice = "登录状态已失效，请重新登录。";
          state.openServer = false;
          showAuthView();
          return;
        }
        if (error.status === 403) {
          if (isAdminPermissionError(error)) {
            state.user = state.user || readStoredUser();
            state.authMode = "no-access";
            state.authError = "";
            state.authErrorHint = "";
            state.authNotice = "";
            state.openServer = false;
            showAuthView();
            return;
          }
          clearStoredSession();
          state.authMode = "login";
          state.authError = "";
          state.authErrorHint = "";
          state.authNotice = error.message || "";
          state.openServer = false;
          showAuthView();
          return;
        }
        state.authMode = "connection";
        state.connectionForm = "login";
        state.authError = error.message || "无法连接服务器。";
        state.authErrorHint = error.code === "network" ? NETWORK_HINT : SERVER_HINT;
        state.authNotice = "";
        state.openServer = true;
        showAuthView({ focus: prefersFinePointer() ? "serverAddress" : "" });
        return;
      }
    }
    state.authMode = "login";
    state.connectionForm = "login";
    state.authError = "";
    state.authErrorHint = "";
    state.authNotice = fromRetry ? "服务器连接成功，请登录管理员账号。" : "";
    state.openServer = false;
    state.loginUsernameDraft = state.loginUsernameDraft || safeGet(LS.lastUser);
    showAuthView({ focus: fromRetry && prefersFinePointer() ? "loginPassword" : "" });
  }

  async function bootstrapAuth() {
    state.view = "boot";
    document.body.dataset.view = "boot";
    $("authView").hidden = true;
    $("appView").hidden = true;
    $("bootView").hidden = false;
    try {
      const status = await api("/api/auth/status", { auth: false });
      state.status = status;
      updateVersionTexts(status);
      await routeAfterStatus();
    } catch (error) {
      if (error && error.status === 401) {
        state.authMode = "connection";
        state.connectionForm = "login";
        state.authError = error.message || "需要服务器访问口令。";
        state.authErrorHint = SERVER_HINT;
        state.authNotice = "";
        state.openServer = true;
        showAuthView({ focus: prefersFinePointer() ? "serverToken" : "" });
        return;
      }
      state.authMode = "connection";
      state.connectionForm = "login";
      state.authError = error && error.message ? error.message : "无法连接服务器。";
      state.authErrorHint = error && error.code === "network" ? NETWORK_HINT : "";
      state.authNotice = "";
      state.openServer = true;
      showAuthView({ focus: prefersFinePointer() ? "serverAddress" : "" });
    }
  }

  // -------------------------------------------------------------------------
  // Auth handlers
  // -------------------------------------------------------------------------
  function validateUsername(value) {
    const v = String(value || "").trim();
    if (!v) return "请输入用户名。";
    if (!USERNAME_RE.test(v)) return "用户名需为 2–32 位，仅支持中英文、数字、下划线、短横线和点。";
    return "";
  }
  function validateNewPassword(password, username) {
    const pwd = String(password || "");
    if (!pwd) return "请输入密码。";
    if (pwd.length < 8) return "密码至少需要 8 位。";
    if (pwd.length > 72) return "密码不能超过 72 位。";
    if (username && pwd.toLowerCase() === String(username).trim().toLowerCase()) return "密码不能与用户名相同。";
    if (SIMPLE_PASSWORDS.has(pwd.toLowerCase())) return "密码过于简单，请使用更难猜的密码。";
    return "";
  }

  function showInlineAuthError(message, hint = "") {
    const alertEl = $("authAlert");
    if (!alertEl) return;
    alertEl.className = "alert alert-danger";
    alertEl.setAttribute("role", "alert");
    fillAlert(alertEl, { message, hint, iconName: "alert" });
    alertEl.hidden = false;
  }

  async function handleLogin(form) {
    if (state.authBusy) return;
    clearFieldErrors(form);
    const usernameEl = $("loginUsername");
    const passwordEl = $("loginPassword");
    const username = usernameEl.value.trim();
    const password = passwordEl.value;
    let ok = true;
    if (!username) { setFieldError(usernameEl, "请输入用户名。"); ok = false; }
    if (!password) { setFieldError(passwordEl, "请输入密码。"); ok = false; }
    if (!ok) { focusFirstError(form); return; }
    state.loginUsernameDraft = username;
    const conn = commitServerInputs();
    if (!conn.ok) { showServerFieldError(conn); return; }
    const btn = form.querySelector('button[type="submit"]');
    authSetBusy(btn, true, state.authMode === "connection" ? "正在连接并登录…" : "正在登录…");
    try {
      if (state.authMode === "connection" || !state.status || state.status.needs_setup) {
        const status = await api("/api/auth/status", { auth: false });
        state.status = status;
        updateVersionTexts(status);
        if (status.needs_setup) {
          state.authMode = "setup";
          state.connectionForm = "setup";
          state.authError = "";
          state.authErrorHint = "";
          state.openServer = false;
          state.authNotice = "连接成功，该服务器尚未初始化，请先创建第一位管理员。";
          state.authBusy = false;
          renderAuth();
          return;
        }
      }
      const res = await api("/api/auth/login", { method: "POST", body: { username, password }, auth: false });
      applySession(res);
      state.authError = "";
      state.authErrorHint = "";
      state.authNotice = "";
      state.openServer = false;
      state.authBusy = false;
      if (res.user && res.user.role === "admin") {
        await enterDashboard({ welcome: `欢迎回来，${displayNameOf(res.user)}。` });
      } else {
        state.authMode = "no-access";
        showAuthView();
      }
    } catch (error) {
      state.authBusy = false;
      if (isServerTokenError(error)) { enterConnectionError(error, { form: "login" }); return; }
      if (error.code === "network" || !error.status) { enterConnectionError(error, { network: true, form: "login" }); return; }
      showInlineAuthError(
        error.message || "登录失败，请稍后重试。",
        error.status === 401 ? "请检查用户名与密码后重试。"
          : error.status === 403 ? "账号可能已被停用，请联系管理员。"
            : error.status === 409 ? "可在终端「我的 → 登录设备」退出其他设备，或联系管理员在管理后台撤销会话。"
              : error.status === 429 ? "请稍候片刻再试。" : "",
      );
      if (error.status === 401) passwordEl.value = "";
      passwordEl.focus();
    } finally {
      if (btn && btn.isConnected && !state.authBusy) setBtnBusy(btn, false);
    }
  }

  async function handleRegister(form) {
    if (state.authBusy) return;
    clearFieldErrors(form);
    const nameEl = $("registerDisplayName");
    const userEl = $("registerUsername");
    const passEl = $("registerPassword");
    const confirmEl = $("registerConfirm");
    const displayName = nameEl.value.trim().replace(/\s+/g, " ");
    const username = userEl.value.trim();
    const password = passEl.value;
    const confirmPwd = confirmEl.value;
    let ok = true;
    if (displayName.length > 32) { setFieldError(nameEl, "显示名称最多 32 个字符。"); ok = false; }
    const unErr = validateUsername(username);
    if (unErr) { setFieldError(userEl, unErr); ok = false; }
    const pwErr = validateNewPassword(password, username);
    if (pwErr) { setFieldError(passEl, pwErr); ok = false; }
    if (!confirmPwd) { setFieldError(confirmEl, "请再次输入密码。"); ok = false; }
    else if (confirmPwd !== password) { setFieldError(confirmEl, "两次输入的密码不一致。"); ok = false; }
    if (!ok) { focusFirstError(form); return; }
    const conn = commitServerInputs();
    if (!conn.ok) { showServerFieldError(conn); return; }
    const btn = form.querySelector('button[type="submit"]');
    authSetBusy(btn, true, state.authMode === "connection" ? "正在保存连接并初始化…" : "正在创建管理员…");
    try {
      if (state.authMode === "connection" || !state.status) {
        const status = await api("/api/auth/status", { auth: false });
        state.status = status;
        updateVersionTexts(status);
        if (!status.needs_setup) {
          state.authMode = "login";
          state.connectionForm = "login";
          state.authError = "";
          state.authErrorHint = "";
          state.openServer = false;
          state.authNotice = "该服务器已经初始化，请直接登录管理员账号。";
          state.loginUsernameDraft = username;
          safeSet(LS.lastUser, username);
          state.authBusy = false;
          showAuthView({ focus: prefersFinePointer() ? "loginPassword" : "" });
          return;
        }
      }
      const payload = { username, password };
      if (displayName) payload.display_name = displayName;
      const res = await api("/api/auth/register", { method: "POST", body: payload, auth: false });
      applySession(res);
      state.authError = "";
      state.authErrorHint = "";
      state.authNotice = "";
      state.openServer = false;
      state.authBusy = false;
      if (res.user && res.user.role === "admin") {
        await enterDashboard({ welcome: "超级管理员账号已创建，本机历史对话与设置已归属到当前账号。" });
      } else {
        state.authMode = "no-access";
        showAuthView();
      }
    } catch (error) {
      state.authBusy = false;
      if (error.code === "network" || !error.status) { enterConnectionError(error, { network: true, form: "setup" }); return; }
      if (isServerTokenError(error)) { enterConnectionError(error, { form: "setup" }); return; }
      showInlineAuthError(error.message || "初始化失败，请稍后重试。", error.status === 403 ? "如果服务器已经初始化，请切换到「去登录」。" : error.status === 409 ? "请更换一个用户名后重试。" : "");
      if (error.status === 409) { setFieldError(userEl, error.message || "该用户名已被使用。"); userEl.focus(); }
      else if (error.status === 400) { passEl.focus(); }
    } finally {
      if (btn && btn.isConnected && !state.authBusy) setBtnBusy(btn, false);
    }
  }

  async function handleRetryConnection() {
    if (state.authBusy) return;
    const serverForm = $("serverForm");
    const serverBtn = $("saveServerBtn");
    const wasSetup = Boolean($("registerForm"));
    syncServerDraftFromDom();
    clearFieldErrors(serverForm);
    const conn = commitServerInputs();
    if (!conn.ok) {
      const field = $(conn.field || "serverAddress");
      if (field) setFieldError(field, conn.message);
      state.authError = conn.message;
      state.authErrorHint = "";
      state.openServer = true;
      state.authBusy = false;
      renderAuth();
      const again = $(conn.field || "serverAddress");
      if (again) again.focus();
      return;
    }
    authSetBusy(serverBtn, true, "正在重试连接…");
    try {
      const status = await api("/api/auth/status", { auth: false });
      state.status = status;
      updateVersionTexts(status);
      state.authError = "";
      state.authErrorHint = "";
      state.authBusy = false;
      await routeAfterStatus({ fromRetry: true });
    } catch (error) {
      state.authBusy = false;
      if (error.status === 401 || isServerTokenError(error)) {
        state.authMode = "connection";
        state.connectionForm = wasSetup ? "setup" : "login";
        state.authError = error.message || "需要服务器访问口令。";
        state.authErrorHint = SERVER_HINT;
        state.authNotice = "";
        state.openServer = true;
        renderAuth();
        if (prefersFinePointer()) requestAnimationFrame(() => { const t = $("serverToken"); if (t) t.focus({ preventScroll: true }); });
      } else if (error.code === "network" || !error.status) {
        state.authMode = "connection";
        state.connectionForm = wasSetup ? "setup" : "login";
        state.authError = error.message || "无法连接服务器。";
        state.authErrorHint = NETWORK_HINT;
        state.authNotice = "";
        state.openServer = true;
        renderAuth();
      } else {
        state.authMode = "connection";
        state.connectionForm = wasSetup ? "setup" : "login";
        state.authError = error.message || "连接服务器失败。";
        state.authErrorHint = "";
        state.authNotice = "";
        state.openServer = true;
        renderAuth();
      }
    } finally {
      if (serverBtn && serverBtn.isConnected && !state.authBusy) setBtnBusy(serverBtn, false);
    }
  }

  async function handleUseCurrentSite() {
    if (state.authBusy) return;
    state.serverDraft = { address: "", token: "" };
    state.apiBase = "";
    state.accessToken = "";
    safeRemove(LS.base);
    safeRemove(LS.access);
    const addrEl = $("serverAddress");
    if (addrEl) addrEl.value = "";
    const tokEl = $("serverToken");
    if (tokEl) tokEl.value = "";
    const wasSetup = Boolean($("registerForm"));
    const btn = $("saveServerBtn");
    authSetBusy(btn, true, "正在重试连接…");
    try {
      const status = await api("/api/auth/status", { auth: false });
      state.status = status;
      updateVersionTexts(status);
      state.authError = "";
      state.authErrorHint = "";
      state.authBusy = false;
      await routeAfterStatus({ fromRetry: true });
    } catch (error) {
      state.authBusy = false;
      state.authMode = "connection";
      state.connectionForm = wasSetup ? "setup" : "login";
      state.authError = error.message || "无法连接当前站点。";
      state.authErrorHint = error.status === 401 ? SERVER_HINT : NETWORK_HINT;
      state.authNotice = "";
      state.openServer = true;
      renderAuth();
    } finally {
      if (btn && btn.isConnected && !state.authBusy) setBtnBusy(btn, false);
    }
  }

  async function handleLogout({ notice = "已安全退出登录。", switchAccount = false } = {}) {
    if (state.loggingOut) return;
    state.loggingOut = true;
    const token = state.sessionToken;
    try {
      if (token) await api("/api/auth/logout", { method: "POST", body: {}, auth: true });
    } catch (_) { /* best effort: always clear local credentials */ }
    state.loggingOut = false;
    closeAllDialogs();
    resetDashboardState();
    clearStoredSession();
    state.authBusy = false;
    state.authError = "";
    state.authErrorHint = "";
    state.openServer = false;
    state.connectionForm = "login";
    state.authNotice = notice || "";
    state.authMode = state.status && state.status.needs_setup ? "setup" : "login";
    state.loginUsernameDraft = safeGet(LS.lastUser);
    showAuthView({ focus: prefersFinePointer() ? (state.authMode === "login" ? "loginPassword" : "registerDisplayName") : "" });
    if (switchAccount) toast("已退出当前账号，可切换管理员重新登录。", "info");
  }

  function onAuthPanelClick(event) {
    const actionBtn = event.target.closest("[data-auth-action]");
    if (!actionBtn) return;
    const action = actionBtn.dataset.authAction;
    if (action === "switch-form") {
      const next = actionBtn.dataset.form === "setup" ? "setup" : "login";
      state.connectionForm = next;
      state.authError = "";
      state.authErrorHint = "";
      state.authNotice = "";
      state.openServer = true;
      renderAuth();
      return;
    }
    if (action === "switch-login") {
      state.authMode = "login";
      state.connectionForm = "login";
      state.openServer = false;
      state.authError = "";
      state.authErrorHint = "";
      state.authNotice = "";
      renderAuth();
      return;
    }
    if (action === "switch-setup") {
      state.connectionForm = "setup";
      state.authError = "";
      state.authErrorHint = "";
      state.authNotice = "";
      state.openServer = true;
      renderAuth();
      return;
    }
    if (action === "use-current-site") { handleUseCurrentSite(); return; }
    if (action === "logout") { handleLogout({ notice: "已退出登录，可切换管理员账号重新登录。", switchAccount: true }); }
  }

  function onAuthPanelInput(event) {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;
    if (target.id === "serverAddress") {
      state.serverDraft.address = target.value;
      updateServerSummary();
    } else if (target.id === "serverToken") {
      state.serverDraft.token = target.value;
      updateServerSummary();
    } else if (target.id === "loginUsername") {
      state.loginUsernameDraft = target.value;
    }
  }

  function onAuthPanelSubmit(event) {
    event.preventDefault();
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (state.authBusy) return;
    if (form.id === "loginForm") handleLogin(form);
    else if (form.id === "registerForm") handleRegister(form);
    else if (form.id === "serverForm") handleRetryConnection();
  }

  // =========================================================================
  // Dashboard: shell, loading, overview
  // =========================================================================
  const USERS_CARDS_MQ = window.matchMedia("(max-width: 1079px)");

  function updateAdminChip() {
    const user = state.user || {};
    const name = displayNameOf(user);
    const roleText = roleTextOf(user);
    const superFlag = isSuper(user);
    const avatar = $("chipAvatar");
    if (avatar) {
      avatar.textContent = firstGlyph(name);
      avatar.className = `avatar avatar-sm avatar-${toneForUser(user)}`;
    }
    const chipName = $("chipName");
    if (chipName) { chipName.textContent = name; chipName.title = name; }
    const handle = $("chipHandle");
    if (handle) { handle.textContent = `@${user.username || "admin"}`; handle.title = `@${user.username || "admin"}`; }
    const roleEl = document.querySelector("#adminChip .chip-role");
    if (roleEl) {
      roleEl.className = `chip-role${superFlag ? " is-super" : ""}`;
      if (superFlag) roleEl.replaceChildren(icon("crown"), document.createTextNode(roleText));
      else roleEl.textContent = roleText;
    }
    const chip = $("adminChip");
    if (chip) {
      chip.classList.toggle("is-super", superFlag);
      chip.title = `${name}（@${user.username || "admin"}）· ${roleText}`;
      chip.setAttribute("aria-label", `当前管理员：${name}（@${user.username || "admin"}）· ${roleText}`);
    }
  }

  function measureHeader() {
    if (state.view !== "app") return;
    const header = $("appHeader");
    if (header) {
      const h = header.offsetHeight;
      if (h > 0) document.documentElement.style.setProperty("--header-h", `${h}px`);
    }
  }
  let navRaf = 0;
  function updateNavSpy() {
    if (state.view !== "app") return;
    const header = $("appHeader");
    const offset = (header ? header.offsetHeight : 0) + 70;
    let active = SECTION_IDS[0];
    for (const id of SECTION_IDS) {
      const section = $(id);
      if (!section) continue;
      if (section.getBoundingClientRect().top - offset <= 0) active = id;
    }
    const doc = document.documentElement;
    if (window.innerHeight + window.scrollY >= doc.scrollHeight - 6) active = SECTION_IDS[SECTION_IDS.length - 1];
    document.querySelectorAll(".section-link").forEach((link) => {
      const isActive = link.dataset.nav === active;
      link.classList.toggle("is-active", isActive);
      if (isActive) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }
  function scheduleNavSpy() {
    if (navRaf) return;
    navRaf = requestAnimationFrame(() => { navRaf = 0; updateNavSpy(); });
  }

  function emptyState({ iconName = "info", title = "", message = "", action = "", actionAttrs = {} } = {}) {
    const block = el("div", { class: "state-block" },
      el("span", { class: "state-icon", "aria-hidden": "true" }, icon(iconName)),
      el("p", { class: "state-title", text: title }),
      message ? el("p", { class: "state-desc", text: message }) : null,
    );
    if (action) {
      const actions = el("div", { class: "state-actions" });
      actions.append(el("button", { type: "button", class: "btn btn-secondary btn-sm", ...actionAttrs }, action));
      block.append(actions);
    }
    return block;
  }
  function errorState({ title = "加载失败", message = "", compact = false } = {}) {
    return el("div", { class: `state-block is-error${compact ? " is-compact" : ""}` },
      el("span", { class: "state-icon", "aria-hidden": "true" }, icon("alert")),
      el("p", { class: "state-title", text: title }),
      el("p", { class: "state-desc", text: message || "请稍后重试。" }),
      el("div", { class: "state-actions" },
        el("button", { type: "button", class: "btn btn-secondary btn-sm", dataset: { retry: "all" } }, icon("refresh"), "重试"),
      ),
    );
  }

  function statSkeletonCard() {
    return el("div", { class: "stat-card sk-card", "aria-hidden": "true" },
      el("div", { class: "stat-top" },
        el("span", { class: "sk sk-line", style: { width: "38%", height: "11px" } }),
        el("span", { class: "sk", style: { width: "32px", height: "32px", borderRadius: "10px" } }),
      ),
      el("span", { class: "sk sk-line", style: { width: "60%", height: "26px", marginTop: "auto" } }),
      el("span", { class: "sk sk-line", style: { width: "78%", height: "9px" } }),
    );
  }
  function skeletonRow({ avatar = true, avatarSize = 38, lines = ["", "w-15", "w-15", "w-20", "w-10"] } = {}) {
    const row = el("div", { class: "skeleton-row" });
    if (avatar) row.append(el("span", { class: "sk sk-circle", style: { width: `${avatarSize}px`, height: `${avatarSize}px`, flex: "none" } }));
    for (const cls of lines) row.append(el("span", { class: `sk sk-line${cls ? ` ${cls}` : ""}` }));
    return row;
  }
  function skeletonList(rows, options = {}) {
    const wrap = el("div", { class: "skeleton-list", "aria-hidden": "true" });
    for (let i = 0; i < rows; i += 1) wrap.append(skeletonRow(options));
    return wrap;
  }

  function renderInitialSkeletons() {
    const grid = $("statsGrid");
    grid.setAttribute("aria-busy", "true");
    grid.replaceChildren(...Array.from({ length: 8 }, statSkeletonCard));
    const errorEl = $("overviewError");
    if (errorEl) { errorEl.hidden = true; errorEl.replaceChildren(); }
    $("overviewUpdated").textContent = "正在加载…";
    $("usersContent").replaceChildren(skeletonList(5, { lines: ["", "w-15", "w-15", "w-20", "w-10"] }));
    $("sessionsContent").replaceChildren(skeletonList(3, { lines: ["", "w-20", "w-25", "w-10"] }));
    $("eventsContent").replaceChildren(skeletonList(5, { avatarSize: 30, lines: ["", "w-20", "w-10"] }));
    $("usersCount").textContent = "—";
    $("sessionsCount").textContent = "—";
    $("eventsCount").textContent = "—";
    $("userSearchNote").hidden = true;
    $("settingsState").textContent = "加载中…";
    $("settingsDirtyHint").hidden = true;
    const toggle = $("allowRegistrationToggle");
    if (toggle) { toggle.checked = false; toggle.disabled = true; }
    ["maxUsersInput", "maxSessionsInput"].forEach((id) => {
      const input = $(id);
      if (input) { input.value = ""; input.disabled = true; }
    });
    const readOnlyNote = $("settingsReadOnlyNote");
    if (readOnlyNote) readOnlyNote.hidden = true;
    const settingsAlert = $("settingsAlert");
    if (settingsAlert) { settingsAlert.hidden = true; settingsAlert.replaceChildren(); }
    const usageText = $("accountsUsageText");
    if (usageText) usageText.textContent = "已使用 — / 上限 —";
    const usageBar = $("accountsUsageBar");
    if (usageBar) usageBar.style.width = "0%";
    const usageBox = $("accountsUsage");
    if (usageBox) usageBox.classList.remove("is-full");
    const saveBtn = $("saveSettingsBtn");
    if (saveBtn) saveBtn.disabled = true;
    ["infoVersion", "infoSchema", "infoSuperAdmins", "infoPublicUrl", "infoProvider", "infoLlmProvider", "infoModel", "infoAccountLimit", "infoSessionLimit", "infoAuth", "infoBind"].forEach((id) => setInfo(id, "…"));
    const banner = $("usersLimitBanner");
    if (banner) banner.hidden = true;
    updateSearchUi();
  }

  function setInfo(id, value, title = "") {
    const node = $(id);
    if (!node) return;
    node.textContent = value;
    if (title) node.title = title; else node.removeAttribute("title");
  }

  async function reloadAll({ initial = false, notify = "" } = {}) {
    const seq = ++state.reloadSeq;
    if (initial) renderInitialSkeletons();
    const q = state.userQuery;
    const usersSeq = ++state.usersSeq;
    const requests = [
      api("/api/admin/overview"),
      api("/api/admin/users" + (q ? `?q=${encodeURIComponent(q)}` : "")),
      api("/api/admin/sessions"),
      api("/api/admin/events?limit=50"),
      api("/api/admin/settings"),
      api("/api/llm").catch(() => null),
    ];
    const [ovR, usR, seR, evR, stR, llmR] = await Promise.allSettled(requests);
    if (seq !== state.reloadSeq) return { stale: true };

    // Any auth failure (expired session, missing server token, lost admin role) takes over the view.
    for (const result of [ovR, usR, seR, evR, stR]) {
      if (result.status === "rejected" && handleAuthFailure(result.reason)) return { handled: true };
    }

    const failures = [];
    if (ovR.status === "fulfilled") {
      const ov = ovR.value || {};
      state.data.overview = ov;
      state.errors.overview = "";
      state.lastLoadedAt = new Date();
      updateVersionTexts({ version: ov.version || (ov.server && ov.server.version) });
      // overview.viewer is the authoritative current admin (role + is_super may have changed elsewhere).
      if (ov.viewer && typeof ov.viewer === "object") {
        state.user = { ...(state.user || {}), ...ov.viewer };
        persistSession();
        updateAdminChip();
      }
    } else {
      state.errors.overview = (ovR.reason && ovR.reason.message) || "概览加载失败";
      failures.push("运行概览");
    }

    if (usersSeq === state.usersSeq) {
      if (usR.status === "fulfilled") {
        const data = usR.value || {};
        state.data.users = Array.isArray(data.users) ? data.users : [];
        state.data.usersTotal = Number.isFinite(Number(data.total)) ? Number(data.total) : state.data.users.length;
        state.errors.users = "";
      } else {
        state.errors.users = (usR.reason && usR.reason.message) || "用户列表加载失败";
        failures.push("用户");
      }
    }
    if (seR.status === "fulfilled") {
      const data = seR.value || {};
      state.data.sessions = Array.isArray(data.sessions) ? data.sessions : [];
      state.errors.sessions = "";
    } else {
      state.errors.sessions = (seR.reason && seR.reason.message) || "会话列表加载失败";
      failures.push("会话");
    }
    if (evR.status === "fulfilled") {
      const data = evR.value || {};
      state.data.events = Array.isArray(data.events) ? data.events : [];
      state.errors.events = "";
    } else {
      state.errors.events = (evR.reason && evR.reason.message) || "操作日志加载失败";
      failures.push("操作日志");
    }
    if (llmR && llmR.status === "fulfilled" && llmR.value) state.data.llm = llmR.value;

    // System settings & limits (GET is readable by every admin; can_edit is super-only).
    const stats = (state.data.overview && state.data.overview.stats) || {};
    if (stR.status === "fulfilled") {
      state.data.settings = normalizeAdminSettings(stR.value, fallbackSettingsFromStats(stats, state.user));
    } else if (ovR.status === "fulfilled") {
      // Graceful degradation if only the settings endpoint is unavailable.
      state.data.settings = normalizeAdminSettings(fallbackSettingsFromStats(stats, state.user), state.data.settings || {});
    } else if (!state.data.settings) {
      failures.push("系统设置");
    }
    if (state.data.settings) {
      const saved = settingsSavedValues();
      if (state.settingDraft && draftEqualsSaved(state.settingDraft, saved)) state.settingDraft = null;
      if (!canEditSettings()) state.settingDraft = null;
    }
    if (usersSeq === state.usersSeq) state.usersLoading = false;
    state.loadedOnce = true;
    renderAll();
    if (notify) {
      if (failures.length) toast(`部分数据刷新失败：${failures.join("、")}`, "error");
      else toast(notify, "success");
    }
    return { ok: failures.length === 0, failures };
  }

  async function refreshAfterMutation({ usersFallback, sessionsFallback } = {}) {
    if (Array.isArray(usersFallback) && !state.userQuery && !state.usersLoading) {
      state.data.users = usersFallback;
      state.data.usersTotal = usersFallback.length;
      state.errors.users = "";
      state.usersSeq += 1;
      renderUsers();
    }
    if (Array.isArray(sessionsFallback)) {
      state.data.sessions = sessionsFallback;
      state.errors.sessions = "";
      renderSessions();
    }
    const result = await reloadAll();
    if (result && !result.handled && !result.stale && result.failures && result.failures.length) {
      toast(`操作已生效，但部分数据刷新失败：${result.failures.join("、")}`, "warn");
    }
    return result;
  }

  async function manualRefresh(btn) {
    if (state.refreshing || state.view !== "app") return;
    state.refreshing = true;
    if (btn) setBtnBusy(btn, true, "刷新中…");
    try {
      const result = await reloadAll();
      if (!result || result.handled || result.stale) return;
      if (result.failures && result.failures.length) toast(`部分数据刷新失败：${result.failures.join("、")}`, "error");
      else toast("数据已更新", "success");
    } finally {
      state.refreshing = false;
      if (btn && btn.isConnected && (btnIdleHtml.has(btn) || btn.classList.contains("is-busy"))) setBtnBusy(btn, false);
    }
  }

  function updateOverviewUpdated() {
    const node = $("overviewUpdated");
    if (!node) return;
    if (state.lastLoadedAt) {
      node.textContent = state.errors.overview ? `上次更新 ${formatClock(state.lastLoadedAt)} · 刷新失败` : `数据更新于 ${formatClock(state.lastLoadedAt)}`;
      return;
    }
    node.textContent = state.errors.overview ? "数据加载失败" : "数据更新于 —";
  }

  function statCard({ tone = "cyan", iconName = "activity", label = "", value = "", sub = "", subWarn = false, textValue = false, pair = null, url = "", urlTitle = "", copyText = "", copyLabel = "", copyToast = "", dot = "", wide = false } = {}) {
    const card = el("article", { class: `stat-card${wide ? " is-wide" : ""}`, dataset: { tone } });
    card.append(el("div", { class: "stat-top" },
      el("span", { class: "stat-label", text: label }),
      el("span", { class: "stat-icon", "aria-hidden": "true" }, icon(iconName)),
    ));
    if (url) {
      const row = el("div", { class: "stat-value-row" });
      row.append(el("div", { class: "stat-value is-text stat-url", title: urlTitle || url, text: url }));
      if (copyText) {
        row.append(el("button", {
          type: "button",
          class: "stat-copy",
          dataset: { copyText, copyToast: copyToast || "地址已复制", copyLabel: copyLabel || "复制" },
          title: copyLabel || "复制",
          "aria-label": copyLabel || "复制",
        }, icon("copy")));
      }
      card.append(row);
    } else if (pair) {
      card.append(el("div", { class: "stat-value stat-value-pair" },
        el("span", { text: formatInt(pair[0]) }),
        el("i", { "aria-hidden": "true", text: "/" }),
        el("span", { text: formatInt(pair[1]) }),
      ));
    } else {
      card.append(el("div", { class: `stat-value${textValue ? " is-text" : ""}`, text: value }));
    }
    const foot = el("div", { class: "stat-foot" });
    if (dot) foot.append(el("span", { class: `status-dot ${dot}` }));
    foot.append(el("span", { class: `stat-sub${subWarn ? " is-warn" : ""}`, text: sub }));
    card.append(foot);
    return card;
  }

  function renderOverview() {
    const grid = $("statsGrid");
    const errorEl = $("overviewError");
    const ov = state.data.overview;
    const err = state.errors.overview;
    grid.setAttribute("aria-busy", "false");
    updateOverviewUpdated();
    if (errorEl) {
      if (err && ov) {
        errorEl.className = "alert alert-danger";
        errorEl.setAttribute("role", "alert");
        fillAlert(errorEl, { message: `运行概览刷新失败：${err}`, hint: "当前显示的是上一次成功加载的数据。", iconName: "alert" });
        errorEl.hidden = false;
      } else {
        errorEl.hidden = true;
        errorEl.replaceChildren();
      }
    }
    if (!ov) {
      if (err) grid.replaceChildren(errorState({ title: "运行概览加载失败", message: err }));
      return;
    }
    const s = ov.stats || {};
    const srv = ov.server || {};
    const total = toFiniteNumber(s.users_total);
    const active = toFiniteNumber(s.users_active);
    const disabled = toFiniteNumber(s.users_disabled);
    const admins = toFiniteNumber(s.admins);
    const activeSessions = toFiniteNumber(s.active_sessions);
    const conversations = toFiniteNumber(s.conversations_total);
    const messages = toFiniteNumber(s.messages_total);
    const unowned = toFiniteNumber(s.unowned_conversations);
    const pub = String(srv.public_url || s.public_url || "").trim();
    const lanUrls = Array.isArray(srv.lan_urls) ? srv.lan_urls.filter((u) => typeof u === "string" && u.trim()) : [];
    const lanUrl = lanUrls[0] || "";
    const copyTarget = pub || lanUrl || state.apiBase || (location.protocol.startsWith("http") ? location.origin : "");
    const activePct = total > 0 ? Math.round((active / total) * 100) : 0;
    const model = String(srv.llm_model || "未配置");
    const superAdmins = toNumberOrNull(s.super_admins);
    const maxUsers = toNumberOrNull(s.max_users);
    const maxSessions = toNumberOrNull(s.max_sessions_per_user);
    const atUserLimit = maxUsers !== null && total >= maxUsers;

    const cards = [
      statCard({
        tone: "gold", iconName: "users", label: "用户总数", value: formatInt(total), subWarn: atUserLimit,
        sub: atUserLimit
          ? `已达上限 ${formatInt(maxUsers)} 个 · 启用 ${formatInt(active)} · 停用 ${formatInt(disabled)}`
          : maxUsers !== null
            ? `启用 ${formatInt(active)} · 停用 ${formatInt(disabled)} · 上限 ${formatInt(maxUsers)} 个`
            : `启用 ${formatInt(active)} · 停用 ${formatInt(disabled)}`,
      }),
      statCard({ tone: "green", iconName: "check-circle", label: "启用用户", value: formatInt(active), sub: total > 0 ? `占全部成员 ${activePct}%` : "暂无成员" }),
      statCard({ tone: "violet", iconName: "shield", label: "管理员", value: formatInt(admins), sub: superAdmins !== null ? `含超级管理员 ${formatInt(superAdmins)} 位` : "启用中的管理员账号" }),
      statCard({ tone: "cyan", iconName: "devices", label: "在线会话", value: formatInt(activeSessions), sub: maxSessions !== null ? `每账号上限 ${formatInt(maxSessions)} 台 · 当前有效登录` : "当前有效的登录设备" }),
      statCard({ tone: "blue", iconName: "message", label: "对话 / 消息", pair: [conversations, messages], sub: unowned > 0 ? `含 ${formatInt(unowned)} 条未归属对话` : "全部对话均已归属成员", subWarn: unowned > 0 }),
      statCard({ tone: "neutral", iconName: "database", label: "数据库", value: `${formatMb(s.db_size_mb)} MB`, sub: `Schema v${ov.schema ?? srv.schema ?? "—"}` }),
      statCard({
        tone: "cyan", iconName: "globe", label: "当前公网地址", wide: true,
        url: pub || "局域网 / 本机", urlTitle: pub || lanUrl || "当前站点",
        copyText: copyTarget, copyLabel: pub ? "复制公网地址" : "复制局域网地址", copyToast: pub ? "公网地址已复制" : "地址已复制",
        sub: pub ? `公网访问入口 · ${srv.auth_required ? "已启用访问口令" : "未启用访问口令"}` : (lanUrl ? `未开启公网隧道 · 局域网 ${lanUrl}` : "未开启公网隧道 · 当前仅本机访问"),
      }),
      statCard({
        tone: srv.llm_connected ? "green" : "red", iconName: "sparkles", label: "模型状态", value: model, textValue: true, wide: true,
        dot: srv.llm_connected ? "is-on" : "is-off",
        sub: srv.llm_connected ? "模型服务已连接" : "模型服务未连接 · 请到终端配置",
      }),
    ];
    grid.replaceChildren(...cards);
  }

  // =========================================================================
  // Users
  // =========================================================================
  function countsCell(user) {
    const conv = toFiniteNumber(user.conversation_count);
    const msg = toFiniteNumber(user.message_count);
    return el("span", { class: "counts-cell", title: `AI 对话 ${conv} 条 · 消息 ${msg} 条` },
      el("span", { class: `num${conv === 0 ? " is-zero" : ""}`, text: formatInt(conv) }),
      el("span", { class: "sep", "aria-hidden": "true", text: "/" }),
      el("span", { class: `num${msg === 0 ? " is-zero" : ""}`, text: formatInt(msg) }),
    );
  }
  function lastLoginCell(value) {
    if (!parseDate(value)) return el("span", { class: "time-cell is-empty", text: "从未登录" });
    return el("span", { class: "time-cell", text: formatDateTime(value), title: formatDateTime(value, true) });
  }
  function sessionsCountCell(value, limit = null) {
    const count = toFiniteNumber(value);
    return el("span", { class: `session-count${count > 0 ? " has-active" : ""}`, title: `当前有效登录会话 ${count} 个${limit !== null ? `（每账号上限 ${limit} 台）` : ""}` },
      el("span", { class: `status-dot ${count > 0 ? "is-on" : "is-idle"}` }),
      formatInt(count),
    );
  }
  function buildUserActions(user, inCard = false) {
    const self = isSelfUser(user);
    const active = user.status === "active";
    const count = toFiniteNumber(user.active_sessions);
    const label = displayNameOf(user);
    const superTarget = isSuper(user);
    const adminTarget = user.role === "admin";
    const noun = roleNounOf(user);
    const adminOnlyHint = "只有超级管理员可以管理管理员账号";
    const superProtectedHint = "超级管理员账号受保护，不能停用、降级或删除";
    const items = [];
    const add = (action, text, { variant = "", disabled = false, tip = "" } = {}) => {
      const btn = el("button", {
        type: "button",
        class: `action-btn${variant ? ` action-${variant}` : ""}`,
        dataset: { userAction: action, userId: String(user.id) },
      }, text);
      if (disabled) { btn.disabled = true; btn.setAttribute("aria-disabled", "true"); }
      if (tip) btn.setAttribute("title", tip);
      items.push(disabled && tip ? el("span", { class: "action-wrap", title: tip }, btn) : btn);
    };
    // 编辑：超级管理员可编辑所有账号；普通管理员仅可编辑普通成员与自己（仅显示名）。
    if (canEditUserAccount(user)) add("edit", "编辑", { tip: self ? "编辑自己的显示名称" : `编辑${noun} ${label} 的显示名称与权限` });
    else add("edit", "编辑", { disabled: true, tip: adminOnlyHint });
    // 密码：自己能改密（change-password）；他人由超级管理员或普通成员管理员重置。
    if (self) add("change-password", "修改密码", { variant: "key", tip: "修改当前登录账号的密码" });
    else if (canResetOtherPassword(user)) add("reset-password", "重置密码", { variant: "key", tip: `重置${noun} ${label} 的登录密码` });
    else add("reset-password", "重置密码", { variant: "key", disabled: true, tip: adminOnlyHint });
    // 两步验证重置：仅在对方丢失验证器且恢复码不可用时使用；重置会撤销该账号全部会话。
    if (self) add("reset-totp", "重置2FA", { variant: "warn", disabled: true, tip: "请到客户端「我的 → 账号与安全」管理自己的两步验证" });
    else if (!canResetOtherPassword(user)) add("reset-totp", "重置2FA", { variant: "warn", disabled: true, tip: adminOnlyHint });
    else add("reset-totp", "重置2FA", { variant: "warn", tip: `清除${noun} ${label} 的两步验证并撤销全部会话（用于丢失验证器且恢复码不可用）` });
    // 撤销会话：自己不可一次撤销全部（含当前）；普通管理员不可撤销管理员账号。
    if (self) add("revoke-sessions", "撤销会话", { variant: "warn", disabled: true, tip: "不能在当前登录中撤销自己的全部会话，请使用右上角「退出登录」" });
    else if (!canRevokeUserSessions(user)) add("revoke-sessions", "撤销会话", { variant: "warn", disabled: true, tip: adminOnlyHint });
    else if (count <= 0) add("revoke-sessions", "撤销会话", { variant: "warn", disabled: true, tip: `该${noun}当前没有在线会话` });
    else add("revoke-sessions", "撤销会话", { variant: "warn", tip: `撤销${noun} ${label} 的全部 ${count} 个在线会话` });
    // 停用 / 启用：超级管理员账号任何人不可停用；自己不可停用；普通管理员不可操作管理员账号。
    if (active) {
      if (self) add("toggle-status", "停用", { variant: "warn", disabled: true, tip: superTarget ? "超级管理员账号受保护，不能停用或降级" : "不能停用当前登录的管理员账号" });
      else if (superTarget) add("toggle-status", "停用", { variant: "warn", disabled: true, tip: superProtectedHint });
      else if (!canToggleAccountStatus(user)) add("toggle-status", "停用", { variant: "warn", disabled: true, tip: adminOnlyHint });
      else add("toggle-status", "停用", { variant: "warn", tip: `停用${noun} ${label} 并注销其全部会话` });
    } else {
      if (superTarget) add("toggle-status", "启用", { variant: "ok", disabled: true, tip: superProtectedHint });
      else if (!canToggleAccountStatus(user)) add("toggle-status", "启用", { variant: "ok", disabled: true, tip: adminOnlyHint });
      else add("toggle-status", "启用", { variant: "ok", tip: `重新启用${noun} ${label}` });
    }
    // 删除：超级管理员账号任何人不可删除；自己不可删除；普通管理员仅可删除普通成员。
    if (self) add("delete", "删除", { variant: "danger", disabled: true, tip: superTarget ? "超级管理员账号受保护，不能删除" : "不能删除当前登录的账号" });
    else if (superTarget) add("delete", "删除", { variant: "danger", disabled: true, tip: "超级管理员账号受保护，不能删除" });
    else if (!canDeleteAccount(user)) add("delete", "删除", { variant: "danger", disabled: true, tip: adminOnlyHint });
    else add("delete", "删除", { variant: "danger", tip: `永久删除${noun} ${label} 及其对话、消息与设置` });
    return el("div", { class: inCard ? "user-card-actions" : "row-actions" }, items);
  }

  function buildUserRow(user) {
    const self = isSelfUser(user);
    const superFlag = isSuper(user);
    const row = el("tr", {
      class: `${self ? "is-self" : ""}${superFlag ? " is-super" : ""}${user.status === "disabled" ? " is-disabled" : ""}`.trim(),
      dataset: { userId: String(user.id) },
    });
    const nameEl = el("div", { class: "user-line" },
      el("strong", { class: "user-name", text: displayNameOf(user), title: displayNameOf(user) }),
      self ? el("span", { class: "tag-me", text: "我" }) : null,
    );
    row.append(el("td", {},
      el("div", { class: "user-cell" },
        avatarEl(user),
        el("div", { class: "user-meta" }, nameEl, el("span", { class: "user-handle", text: `@${user.username || "—"}`, title: `@${user.username || "—"}` })),
      ),
    ));
    row.append(el("td", {}, rolePill(user)));
    row.append(el("td", {}, statusPill(user.status)));
    row.append(el("td", { class: "col-num" }, countsCell(user)));
    row.append(el("td", {}, lastLoginCell(user.last_login_at)));
    row.append(el("td", { class: "col-num" }, sessionsCountCell(user.active_sessions, userLimitInfo().maxSessions)));
    row.append(el("td", { class: "col-actions" }, buildUserActions(user, false)));
    return row;
  }

  function buildUsersTable(users) {
    const tbody = el("tbody");
    for (const user of users) tbody.append(buildUserRow(user));
    const table = el("table", { class: "data-table users-table" },
      el("thead", {}, el("tr", {},
        el("th", { scope: "col", text: "成员" }),
        el("th", { scope: "col", text: "角色" }),
        el("th", { scope: "col", text: "状态" }),
        el("th", { scope: "col", class: "col-num", text: "对话 / 消息" }),
        el("th", { scope: "col", text: "最近登录" }),
        el("th", { scope: "col", class: "col-num", text: "在线会话" }),
        el("th", { scope: "col", class: "col-actions", text: "操作" }),
      )),
      tbody,
    );
    return el("div", { class: "table-wrap" }, table);
  }

  function buildUserCards(users) {
    const wrap = el("div", { class: "user-cards" });
    for (const user of users) {
      const self = isSelfUser(user);
      const superFlag = isSuper(user);
      const count = toFiniteNumber(user.active_sessions);
      const maxSessions = userLimitInfo().maxSessions;
      const card = el("article", {
        class: `user-card${self ? " is-self" : ""}${superFlag ? " is-super" : ""}${user.status === "disabled" ? " is-disabled" : ""}`,
        dataset: { userId: String(user.id) },
      });
      card.append(el("div", { class: "user-card-head" },
        el("div", { class: "user-cell" },
          avatarEl(user),
          el("div", { class: "user-meta" },
            el("div", { class: "user-line" },
              el("strong", { class: "user-name", text: displayNameOf(user) }),
              self ? el("span", { class: "tag-me", text: "我" }) : null,
            ),
            el("span", { class: "user-handle", text: `@${user.username || "—"}` }),
          ),
        ),
        el("div", { class: "user-card-pills" }, rolePill(user), statusPill(user.status)),
      ));
      const last = parseDate(user.last_login_at) ? formatDateTime(user.last_login_at) : "从未登录";
      const conv = toFiniteNumber(user.conversation_count);
      const msg = toFiniteNumber(user.message_count);
      card.append(el("div", { class: "user-card-meta" },
        el("span", { class: "meta-chip" }, icon("clock"), "最近登录", el("b", { text: last })),
        el("span", { class: "meta-chip" }, icon("message"), "对话 / 消息", el("b", { text: `${formatInt(conv)} / ${formatInt(msg)}` })),
        el("span", { class: `meta-chip${count > 0 ? " is-online" : ""}`, title: maxSessions !== null ? `每账号同时登录设备上限 ${maxSessions} 台` : "" }, icon("devices"), "在线会话", el("b", { text: formatInt(count) })),
      ));
      card.append(buildUserActions(user, true));
      wrap.append(card);
    }
    return wrap;
  }

  function updateSearchUi() {
    const input = $("userSearchInput");
    const clear = $("userSearchClear");
    const spinnerEl = $("userSearchSpinner");
    const box = $("userSearchForm");
    const content = $("usersContent");
    if (clear) clear.hidden = !(input && input.value);
    if (spinnerEl) spinnerEl.hidden = !state.usersLoading;
    if (box) box.classList.toggle("is-searching", state.usersLoading);
    if (content) {
      content.classList.toggle("is-refreshing", state.usersLoading && state.loadedOnce);
      content.setAttribute("aria-busy", state.usersLoading ? "true" : "false");
    }
  }

  function renderUsers() {
    const content = $("usersContent");
    const badge = $("usersCount");
    const note = $("userSearchNote");
    const q = state.userQuery;
    renderUserLimitUi();
    if (state.errors.users) {
      badge.textContent = "—";
      note.hidden = true;
      content.replaceChildren(errorState({ title: "用户列表加载失败", message: state.errors.users }));
      return;
    }
    const users = state.data.users || [];
    badge.textContent = q ? `${formatInt(users.length)} 条结果` : `共 ${formatInt(state.data.usersTotal || users.length)} 位`;
    if (q) {
      note.hidden = false;
      note.replaceChildren(document.createTextNode("搜索 "), el("strong", { text: `“${q}”` }), document.createTextNode(` · 找到 ${formatInt(users.length)} 位成员`));
    } else {
      note.hidden = true;
      note.replaceChildren();
    }
    if (!users.length) {
      if (q) {
        content.replaceChildren(emptyState({
          iconName: "search",
          title: "没有找到匹配的成员",
          message: `没有用户名或显示名包含“${q}”的成员，换个关键词试试。`,
          action: "清除搜索",
          actionAttrs: { dataset: { clearSearch: "1" } },
        }));
      } else {
        content.replaceChildren(emptyState({
          iconName: "users",
          title: "还没有成员",
          message: "新增第一位成员，为 TA 分配角色与初始密码。",
          action: "＋ 新增用户",
          actionAttrs: { dataset: { addUser: "1" } },
        }));
      }
      return;
    }
    content.replaceChildren(USERS_CARDS_MQ.matches ? buildUserCards(users) : buildUsersTable(users));
  }

  function renderUserLimitUi() {
    const { count, max, full } = userLimitInfo();
    const btn = $("addUserBtn");
    const banner = $("usersLimitBanner");
    const bannerText = $("usersLimitBannerText");
    if (full) {
      const superViewer = viewerIsSuper();
      const hint = `账号数量已达上限（${formatInt(max)} 个），${superViewer ? "请前往「系统设置」调高“账号总数上限”，或删除不再使用的账号。" : "请联系超级管理员在管理后台“系统设置”中调高上限。"}`;
      if (btn) {
        btn.disabled = true;
        btn.setAttribute("aria-disabled", "true");
        btn.setAttribute("title", hint);
      }
      if (banner) banner.hidden = false;
      if (bannerText) {
        bannerText.textContent = `账号数量已达上限：已使用 ${formatInt(count)} / 上限 ${formatInt(max)} 个。${superViewer ? "可在「系统设置」调高上限。" : "请联系超级管理员调高上限。"} 达到上限后无法新增或自助注册账号。`;
      }
    } else {
      if (btn) {
        btn.disabled = false;
        btn.removeAttribute("aria-disabled");
        btn.removeAttribute("title");
      }
      if (banner) banner.hidden = true;
      if (bannerText) bannerText.textContent = "";
    }
  }

  async function runUserSearch(query) {
    const q = String(query || "").trim();
    const seq = ++state.usersSeq;
    state.usersLoading = true;
    updateSearchUi();
    try {
      const data = await api("/api/admin/users" + (q ? `?q=${encodeURIComponent(q)}` : ""));
      if (seq !== state.usersSeq) return;
      state.data.users = Array.isArray(data.users) ? data.users : [];
      state.data.usersTotal = Number.isFinite(Number(data.total)) ? Number(data.total) : state.data.users.length;
      state.errors.users = "";
      state.userQuery = q;
      state.usersLoading = false;
      updateSearchUi();
      renderUsers();
    } catch (error) {
      if (seq !== state.usersSeq) return;
      state.usersLoading = false;
      if (handleAuthFailure(error)) return;
      state.userQuery = q;
      state.errors.users = error.message || "搜索失败，请稍后重试";
      updateSearchUi();
      renderUsers();
    }
  }

  let searchTimer = 0;
  function clearUserSearch(refocus = true) {
    window.clearTimeout(searchTimer);
    const input = $("userSearchInput");
    if (input) input.value = "";
    updateSearchUi();
    if (state.userQuery) runUserSearch("");
    if (refocus && input) input.focus();
  }
  function onSearchInput() {
    const input = $("userSearchInput");
    if (!input) return;
    updateSearchUi();
    window.clearTimeout(searchTimer);
    const value = input.value.trim();
    searchTimer = window.setTimeout(() => {
      if (value !== state.userQuery) runUserSearch(value);
    }, 300);
  }
  function onSearchSubmit(event) {
    event.preventDefault();
    window.clearTimeout(searchTimer);
    const input = $("userSearchInput");
    const value = input ? input.value.trim() : "";
    if (value === state.userQuery && !state.errors.users) { updateSearchUi(); return; }
    runUserSearch(value);
  }

  // =========================================================================
  // Sessions
  // =========================================================================
  function buildSessionRow(session) {
    const device = parseDevice(session.user_agent);
    const current = Boolean(session.current);
    const display = session.display_name || session.username || "未知成员";
    const username = session.username || "—";
    const roleText = roleTextOf({ role: session.role, is_super: session.is_super });
    const superSession = Boolean(session.is_super) && session.role === "admin";
    const ownSession = Boolean(state.user && state.user.id && String(state.user.id) === String(session.user_id));
    const ipText = String(session.ip || "").trim() || "未记录";
    const uaText = String(session.user_agent || "").trim() || "未提供 User-Agent";
    const row = el("article", {
      class: `session-row${current ? " is-current" : ""}${superSession && !current ? " is-super" : ""}`,
      role: "listitem",
      dataset: { sessionId: String(session.id) },
    });
    row.append(el("div", { class: "session-device" },
      el("span", { class: "device-icon", "aria-hidden": "true" }, icon(device.icon)),
      el("div", { class: "device-meta" },
        el("div", { class: "device-line" },
          el("strong", { class: "device-name", text: device.summary }),
          current ? el("span", { class: "pill pill-current", text: "当前设备" }) : null,
        ),
        el("span", { class: "device-ua", text: uaText, title: uaText }),
        el("span", { class: "device-ip" }, el("span", { class: "ip-label", text: "IP" }), el("span", { class: "ip-value", text: ipText })),
      ),
    ));
    row.append(el("div", { class: "session-user" },
      avatarEl({ id: session.user_id, username: session.username, display_name: display }, "avatar-xs"),
      el("div", { class: "session-user-meta" },
        el("strong", { text: display, title: display }),
        el("span", { text: `@${username} · ${roleText}`, title: `@${username} · ${roleText}` }),
      ),
    ));
    row.append(el("dl", { class: "session-times" },
      el("div", { class: "time-item" }, el("dt", { text: "登录" }), el("dd", { text: formatShort(session.created_at), title: formatDateTime(session.created_at, true) })),
      el("div", { class: "time-item" }, el("dt", { text: "最近活动" }), el("dd", { text: formatRelative(session.last_seen_at), title: formatDateTime(session.last_seen_at, true) })),
      el("div", { class: "time-item" }, el("dt", { text: "到期" }), el("dd", { text: formatDateOnly(session.expires_at), title: formatDateTime(session.expires_at, true) })),
    ));
    let revokeBtn;
    if (current) {
      revokeBtn = el("span", { class: "action-wrap", title: "当前会话请在右上角「退出登录」中退出" },
        el("button", { type: "button", class: "btn btn-danger btn-sm", disabled: true, "aria-disabled": "true", title: "当前会话请在右上角「退出登录」中退出" }, "撤销"),
      );
    } else if (!canRevokeSession(session)) {
      const tip = !viewerIsSuper() && session.role === "admin" && ownSession
        ? "普通管理员不能在此撤销管理员会话；请到终端「我的 → 登录设备」管理自己的其他设备"
        : "只有超级管理员可以管理管理员账号";
      revokeBtn = el("span", { class: "action-wrap", title: tip },
        el("button", { type: "button", class: "btn btn-danger btn-sm", disabled: true, "aria-disabled": "true", title: tip }, "撤销"),
      );
    } else {
      revokeBtn = el("button", {
        type: "button",
        class: "btn btn-danger btn-sm",
        dataset: { sessionAction: "revoke", sessionId: String(session.id) },
        title: `撤销 ${display} 在该设备上的登录会话`,
      }, "撤销");
    }
    row.append(el("div", { class: "session-action" },
      el("span", { class: "pill pill-online" }, el("span", { class: "status-dot is-on" }), "在线"),
      revokeBtn,
    ));
    return row;
  }

  function renderSessions() {
    const content = $("sessionsContent");
    const badge = $("sessionsCount");
    if (state.errors.sessions) {
      badge.textContent = "—";
      content.replaceChildren(errorState({ title: "会话列表加载失败", message: state.errors.sessions }));
      return;
    }
    const sessions = [...(state.data.sessions || [])];
    sessions.sort((a, b) => {
      if (Boolean(b.current) !== Boolean(a.current)) return b.current ? 1 : -1;
      if (Boolean(b.active) !== Boolean(a.active)) return b.active ? 1 : -1;
      const ta = parseDate(a.last_seen_at); const tb = parseDate(b.last_seen_at);
      return (tb ? tb.getTime() : 0) - (ta ? ta.getTime() : 0);
    });
    badge.textContent = `${formatInt(sessions.length)} 个在线`;
    if (!sessions.length) {
      content.replaceChildren(emptyState({
        iconName: "devices",
        title: "暂无在线会话",
        message: "成员登录终端或管理后台后，对应的浏览器或移动设备会显示在这里。",
      }));
      return;
    }
    const list = el("div", { class: "session-list", role: "list" });
    for (const session of sessions) list.append(buildSessionRow(session));
    content.replaceChildren(list);
  }

  // =========================================================================
  // Settings
  // =========================================================================
  function providerLabel(provider) {
    if (!provider) return "本机 / 局域网";
    const map = { cloudflare_quick_tunnel: "Cloudflare 快速隧道", public_url: "公网地址 / 反向代理" };
    return map[String(provider)] || String(provider);
  }

  function fallbackSettingsFromStats(stats, viewer) {
    const s = stats || {};
    return {
      allow_registration: Boolean(s.allow_registration),
      max_users: toNumberOrNull(s.max_users) ?? LIMIT_DEFAULT_MAX_USERS,
      max_sessions_per_user: toNumberOrNull(s.max_sessions_per_user) ?? LIMIT_DEFAULT_MAX_SESSIONS,
      user_count: toNumberOrNull(s.users_total) ?? 0,
      can_edit: isSuper(viewer || state.user),
    };
  }
  function normalizeAdminSettings(raw, fallback = {}) {
    const r = raw && typeof raw === "object" ? raw : {};
    const f = fallback && typeof fallback === "object" ? fallback : {};
    const allow = typeof r.allow_registration === "boolean" ? r.allow_registration
      : typeof f.allow_registration === "boolean" ? f.allow_registration : true;
    const maxUsers = toNumberOrNull(r.max_users) ?? toNumberOrNull(f.max_users) ?? LIMIT_DEFAULT_MAX_USERS;
    const maxSessions = toNumberOrNull(r.max_sessions_per_user) ?? toNumberOrNull(f.max_sessions_per_user) ?? LIMIT_DEFAULT_MAX_SESSIONS;
    const userCount = toNumberOrNull(r.user_count) ?? toNumberOrNull(f.user_count) ?? 0;
    const canEdit = typeof r.can_edit === "boolean" ? r.can_edit
      : typeof f.can_edit === "boolean" ? f.can_edit : viewerIsSuper();
    return {
      allow_registration: allow,
      max_users: Math.trunc(maxUsers),
      max_sessions_per_user: Math.trunc(maxSessions),
      user_count: Math.trunc(userCount),
      can_edit: canEdit,
    };
  }
  function settingsSavedValues() {
    const s = state.data.settings;
    if (!s) return null;
    return {
      allow_registration: Boolean(s.allow_registration),
      max_users: Number(s.max_users),
      max_sessions_per_user: Number(s.max_sessions_per_user),
    };
  }
  function settingsDraftFromSaved(saved) {
    if (!saved) return { allow_registration: false, max_users: "", max_sessions_per_user: "" };
    return {
      allow_registration: Boolean(saved.allow_registration),
      max_users: String(saved.max_users),
      max_sessions_per_user: String(saved.max_sessions_per_user),
    };
  }
  function draftEqualsSaved(draft, saved) {
    if (!draft || !saved) return false;
    const rawUsers = String(draft.max_users ?? "").trim();
    const rawSessions = String(draft.max_sessions_per_user ?? "").trim();
    if (rawUsers === "" || rawSessions === "") return false;
    return Boolean(draft.allow_registration) === Boolean(saved.allow_registration)
      && Number(rawUsers) === Number(saved.max_users)
      && Number(rawSessions) === Number(saved.max_sessions_per_user);
  }
  function readSettingsForm() {
    const toggle = $("allowRegistrationToggle");
    const maxUsers = $("maxUsersInput");
    const maxSessions = $("maxSessionsInput");
    return {
      allow_registration: Boolean(toggle && toggle.checked),
      max_users: maxUsers ? maxUsers.value.trim() : "",
      max_sessions_per_user: maxSessions ? maxSessions.value.trim() : "",
    };
  }
  function validateSettingsForm(draft, userCount) {
    const errors = { max_users: "", max_sessions_per_user: "" };
    let maxUsers = null;
    let maxSessions = null;
    const rawUsers = String(draft.max_users ?? "").trim();
    if (!/^\d+$/.test(rawUsers)) errors.max_users = "请输入 1–500 的整数。";
    else {
      maxUsers = Number(rawUsers);
      if (maxUsers < 1 || maxUsers > 500) errors.max_users = "账号总数上限需在 1–500 之间。";
      else if (maxUsers < userCount) errors.max_users = `账号总数上限不能低于当前账号数（${formatInt(userCount)} 个）。`;
    }
    const rawSessions = String(draft.max_sessions_per_user ?? "").trim();
    if (!/^\d+$/.test(rawSessions)) errors.max_sessions_per_user = "请输入 1–10 的整数。";
    else {
      maxSessions = Number(rawSessions);
      if (maxSessions < 1 || maxSessions > 10) errors.max_sessions_per_user = "每账号同时登录设备上限需在 1–10 台之间。";
    }
    return { ok: !errors.max_users && !errors.max_sessions_per_user, errors, max_users: maxUsers, max_sessions_per_user: maxSessions };
  }

  function renderSettings() {
    const ov = state.data.overview;
    const stats = (ov && ov.stats) || {};
    const srv = (ov && ov.server) || {};
    const settings = state.data.settings;
    const saved = settingsSavedValues();
    const canEdit = Boolean(saved) && canEditSettings();
    if (!canEdit) state.settingDraft = null;
    const { count, max, maxSessions, full } = userLimitInfo();
    const userCount = toNumberOrNull(settings && settings.user_count) ?? toNumberOrNull(stats.users_total) ?? count;

    const formValues = state.settingDraft || settingsDraftFromSaved(saved);
    const toggle = $("allowRegistrationToggle");
    if (toggle) {
      toggle.checked = Boolean(formValues.allow_registration);
      toggle.disabled = !canEdit || state.settingsSaving;
    }
    const maxUsersInput = $("maxUsersInput");
    if (maxUsersInput) {
      if (document.activeElement !== maxUsersInput) maxUsersInput.value = formValues.max_users;
      maxUsersInput.disabled = !canEdit || state.settingsSaving;
      maxUsersInput.min = String(Math.max(1, userCount || 1));
      maxUsersInput.max = "500";
    }
    const maxSessionsInput = $("maxSessionsInput");
    if (maxSessionsInput) {
      if (document.activeElement !== maxSessionsInput) maxSessionsInput.value = formValues.max_sessions_per_user;
      maxSessionsInput.disabled = !canEdit || state.settingsSaving;
      maxSessionsInput.min = "1";
      maxSessionsInput.max = "10";
    }
    const accountCard = $("settingsAccessCard");
    if (accountCard) accountCard.classList.toggle("is-readonly", Boolean(saved) && !canEdit);
    const readOnlyNote = $("settingsReadOnlyNote");
    if (readOnlyNote) readOnlyNote.hidden = !(saved && !canEdit);

    const usageBox = $("accountsUsage");
    const usageText = $("accountsUsageText");
    const usageBar = $("accountsUsageBar");
    const usageSub = $("accountsUsageSub");
    if (usageText) usageText.textContent = saved && max !== null ? `已使用 ${formatInt(userCount)} / 上限 ${formatInt(max)}` : "已使用 — / 上限 —";
    if (usageBar) usageBar.style.width = saved && max ? `${Math.min(100, Math.round((userCount / max) * 100))}%` : "0%";
    if (usageBox) usageBox.classList.toggle("is-full", Boolean(saved) && full);
    if (usageSub) {
      usageSub.textContent = saved && max !== null
        ? `当前账号数 ${formatInt(userCount)} / 账号总数上限 ${formatInt(max)}${full ? " · 已达上限，无法新增或自助注册" : ` · 还可新增 ${formatInt(Math.max(0, max - userCount))} 个`}`
        : "达到上限后将无法新增或自助注册账号；上限可由超级管理员随时调整。";
    }
    const maxUsersHint = $("maxUsersHint");
    if (maxUsersHint) maxUsersHint.textContent = `1–500，且不能低于当前账号总数（${formatInt(userCount)} 个）。`;

    const draft = state.settingDraft;
    const dirty = Boolean(draft) && Boolean(saved) && !draftEqualsSaved(draft, saved);
    const saveBtn = $("saveSettingsBtn");
    if (saveBtn && !state.settingsSaving) saveBtn.disabled = !canEdit || !dirty;
    const hint = $("settingsDirtyHint");
    if (hint) {
      hint.hidden = !dirty;
      if (dirty) hint.textContent = "有尚未保存的更改";
    }
    const stateEl = $("settingsState");
    if (stateEl) {
      if (!saved) stateEl.textContent = state.errors.overview || !ov ? "加载失败，暂无法读取当前设置" : "加载中…";
      else stateEl.textContent = `当前：${saved.allow_registration ? "已开启自助注册" : "已关闭自助注册，仅管理员可创建账号"} · 每账号最多 ${formatInt(saved.max_sessions_per_user)} 台设备`;
    }

    const version = ov ? String(ov.version || srv.version || "") : "";
    const schema = ov ? (ov.schema ?? srv.schema ?? null) : null;
    const pub = String(srv.public_url || stats.public_url || "").trim();
    setInfo("infoVersion", version ? `v${version.replace(/^v/i, "")}` : "—");
    setInfo("infoSchema", schema !== null && schema !== undefined ? `v${schema}` : "—");
    const superAdmins = toNumberOrNull(stats.super_admins);
    setInfo("infoSuperAdmins", ov ? (superAdmins !== null ? `${formatInt(superAdmins)} 位` : "—") : (state.errors.overview ? "加载失败" : "—"));
    setInfo("infoPublicUrl", ov ? (pub || "未开启（本机 / 局域网）") : (state.errors.overview ? "加载失败" : "—"), pub);
    setInfo("infoProvider", ov ? providerLabel(srv.provider) : (state.errors.overview ? "加载失败" : "—"));
    const llm = state.data.llm;
    let llmProvider = "—";
    if (llm) {
      llmProvider = llm.provider_label
        || (llm.provider === "openai_compatible" ? "OpenAI 兼容 API" : llm.provider === "dsh_account" ? "DeepSeek 账号 · 本机 DSH 登录" : String(llm.provider || "—"));
    }
    setInfo("infoLlmProvider", llmProvider);
    setInfo("infoModel", ov ? `${srv.llm_model || "未配置"} · ${srv.llm_connected ? "已连接" : "未连接"}` : (state.errors.overview ? "加载失败" : "—"));
    setInfo("infoAccountLimit", saved && max !== null ? `已使用 ${formatInt(userCount)} / 上限 ${formatInt(max)}` : (ov ? "—" : "加载失败"));
    const sessionLimit = saved ? saved.max_sessions_per_user : maxSessions;
    setInfo("infoSessionLimit", sessionLimit !== null ? `${formatInt(sessionLimit)} 台/账号` : "—");
    setInfo("infoAuth", ov ? (srv.auth_required ? "已启用访问口令" : "未启用（本机 / 局域网）") : "—");
    setInfo("infoBind", ov ? (srv.bind_host ? `${srv.bind_host}:${srv.port ?? "—"}` : "—") : "—");
  }

  function onSettingsChanged() {
    if (state.settingsSaving || !canEditSettings()) return;
    const saved = settingsSavedValues();
    if (!saved) return;
    const draft = readSettingsForm();
    state.settingDraft = draftEqualsSaved(draft, saved) ? null : draft;
    ["maxUsersInput", "maxSessionsInput"].forEach((id) => { const input = $(id); if (input) setFieldError(input, ""); });
    const alertEl = $("settingsAlert");
    if (alertEl && !alertEl.hidden) { alertEl.hidden = true; alertEl.replaceChildren(); }
    renderSettings();
  }

  async function saveSettings() {
    if (state.settingsSaving) return;
    const saved = settingsSavedValues();
    if (!saved || !canEditSettings()) {
      toast("只有超级管理员可以修改系统设置。", "warn");
      return;
    }
    const btn = $("saveSettingsBtn");
    if (!btn || btn.disabled) return;
    const draft = readSettingsForm();
    const userCount = toNumberOrNull((state.data.settings || {}).user_count)
      ?? toNumberOrNull(((state.data.overview || {}).stats || {}).users_total)
      ?? userLimitInfo().count;
    ["maxUsersInput", "maxSessionsInput"].forEach((id) => { const input = $(id); if (input) setFieldError(input, ""); });
    setFormAlert($("settingsAlert"), "");
    const validation = validateSettingsForm(draft, userCount);
    if (!validation.ok) {
      if (validation.errors.max_users) setFieldError($("maxUsersInput"), validation.errors.max_users);
      if (validation.errors.max_sessions_per_user) setFieldError($("maxSessionsInput"), validation.errors.max_sessions_per_user);
      const first = validation.errors.max_users ? $("maxUsersInput") : $("maxSessionsInput");
      if (first) first.focus();
      return;
    }
    const patch = {};
    if (Boolean(draft.allow_registration) !== saved.allow_registration) patch.allow_registration = Boolean(draft.allow_registration);
    if (validation.max_users !== saved.max_users) patch.max_users = validation.max_users;
    if (validation.max_sessions_per_user !== saved.max_sessions_per_user) patch.max_sessions_per_user = validation.max_sessions_per_user;
    if (!Object.keys(patch).length) {
      state.settingDraft = null;
      renderSettings();
      return;
    }
    state.settingDraft = draft;
    state.settingsSaving = true;
    renderSettings();
    setBtnBusy(btn, true, "保存中…");
    try {
      const res = await api("/api/admin/settings", { method: "PATCH", body: patch });
      const normalized = normalizeAdminSettings(res, { ...(state.data.settings || {}), ...saved });
      state.settingsSaving = false;
      state.data.settings = normalized;
      state.settingDraft = null;
      if (btn.isConnected) setBtnBusy(btn, false);
      setFormAlert($("settingsAlert"), "");
      ["maxUsersInput", "maxSessionsInput"].forEach((id) => { const input = $(id); if (input) setFieldError(input, ""); });
      renderSettings();
      renderUserLimitUi();
      toast("系统设置已保存", "success");
      await reloadAll();
    } catch (error) {
      state.settingsSaving = false;
      if (btn.isConnected) setBtnBusy(btn, false);
      if (handleAuthFailure(error)) return;
      renderSettings();
      const alertEl = $("settingsAlert");
      if (alertEl) {
        alertEl.className = "alert alert-danger";
        alertEl.setAttribute("role", "alert");
        fillAlert(alertEl, {
          message: error.message || "保存设置失败，请稍后重试。",
          hint: error.status === 403 ? "只有超级管理员可以修改系统设置；正在刷新权限与设置状态。" : "",
          iconName: "alert",
        });
        alertEl.hidden = false;
      }
      toast(error.message || "保存设置失败，请稍后重试。", "error");
      if (error.status === 400 || error.status === 403 || error.status === 409) await reloadAll();
    }
  }

  // =========================================================================
  // Events
  // =========================================================================
  function formatEventDetail(action, rawDetail) {
    let detail = rawDetail;
    if (typeof detail === "string") {
      const text = detail.trim();
      if (text.startsWith("{") || text.startsWith("[")) {
        try { detail = JSON.parse(text); } catch (_) { return text; }
      } else {
        return text;
      }
    }
    const emptyFallback = {
      "user.delete": "账号及其对话、消息与个人设置已永久删除",
      "user.update": "成员资料已更新",
      "user.reset_password": "已重置登录密码",
      "user.reset_totp": "已重置两步验证并撤销全部在线会话",
      "admin.bootstrap": "已接管本机历史对话与设置",
      "user.revoke_sessions": "已撤销该成员的全部在线会话",
    };
    if (detail === null || detail === undefined || detail === "") return emptyFallback[action] || "";
    if (typeof detail !== "object" || Array.isArray(detail)) return clip(typeof detail === "string" ? detail : JSON.stringify(detail), 180);
    const parts = [];
    for (const [key, value] of Object.entries(detail)) {
      if (value === null || value === undefined) continue;
      if (/password(?!_reset)|token|secret|hash/i.test(key)) continue;
      if (key === "role") parts.push(`角色：${ROLE_LABEL[value] || String(value)}`);
      else if (key === "status") parts.push(`状态：${STATUS_LABEL[value] || String(value)}`);
      else if (key === "display_name") parts.push(value === "" ? "显示名：清空（改用用户名）" : `显示名：${value}`);
      else if (key === "allow_registration") parts.push(`自助注册：${value ? "已开启" : "已关闭"}`);
      else if (key === "max_users") parts.push(`账号总数上限：${value} 个`);
      else if (key === "max_sessions_per_user") parts.push(`每账号登录设备上限：${value} 台`);
      else if (key === "is_super") { if (value) parts.push("超级管理员"); }
      else if (key === "revoked") parts.push(`撤销 ${value} 个在线会话`);
      else if (key === "revoked_sessions") parts.push(`撤销 ${value} 个在线会话`);
      else if (key === "method") parts.push(`方式：${value === "totp" ? "动态验证码" : value === "recovery" ? "恢复码" : String(value)}`);
      else if (key === "attempts") parts.push(`尝试次数：${value}`);
      else if (key === "session_id") parts.push(`会话 ${value}`);
      else if (key === "claimed_legacy") { if (value) parts.push("已接管本机历史对话、消息与设置"); }
      else if (key === "source") parts.push(value === "self" ? "来源：自助注册" : value === "admin" ? "来源：管理员创建" : `来源：${value}`);
      else if (key === "password_reset") { if (value) parts.push("已重置登录密码"); }
      else if (typeof value === "object") parts.push(`${key}：${clip(JSON.stringify(value), 80)}`);
      else if (value !== "") parts.push(`${key}：${clip(String(value), 80)}`);
    }
    if (!parts.length) return emptyFallback[action] || "";
    return parts.join(" · ");
  }

  function buildEventRow(ev) {
    const action = String(ev.action || "");
    const meta = ACTION_META[action] || { label: action || "未知操作", tone: "neutral", icon: "activity" };
    const actor = String(ev.actor_username || "").trim();
    const target = String(ev.target_username || "").trim();
    const detailText = formatEventDetail(action, ev.detail);
    return el("article", { class: "event-row" },
      el("span", { class: `event-icon tone-${meta.tone}`, "aria-hidden": "true" }, icon(meta.icon)),
      el("div", { class: "event-body" },
        el("div", { class: "event-line" },
          el("span", { class: "event-actor", text: actor ? `@${actor}` : "系统" }),
          el("span", { class: `event-action tone-${meta.tone}`, text: meta.label }),
          target ? el("span", { class: "event-target", text: `@${target}` }) : null,
          el("time", { class: "event-time", datetime: String(ev.created_at || ""), title: formatDateTime(ev.created_at, true), text: formatEventTime(ev.created_at) }),
        ),
        el("div", { class: "event-meta" },
          el("span", { class: "event-code", text: action || "unknown" }),
          detailText ? el("span", { class: "event-detail", text: detailText }) : null,
        ),
      ),
    );
  }

  function renderEvents() {
    const content = $("eventsContent");
    const badge = $("eventsCount");
    if (state.errors.events) {
      badge.textContent = "—";
      content.replaceChildren(errorState({ title: "操作日志加载失败", message: state.errors.events }));
      return;
    }
    const events = state.data.events || [];
    badge.textContent = `最近 ${formatInt(events.length)} 条`;
    if (!events.length) {
      content.replaceChildren(emptyState({
        iconName: "log",
        title: "暂无操作记录",
        message: "当管理员新增成员、调整权限或修改系统设置后，操作记录会显示在这里。",
      }));
      return;
    }
    const list = el("div", { class: "event-list" });
    for (const ev of events) list.append(buildEventRow(ev));
    content.replaceChildren(list);
  }

  function renderAll() {
    renderOverview();
    renderUsers();
    renderSessions();
    renderSettings();
    renderEvents();
    scheduleNavSpy();
  }

  async function enterDashboard({ welcome = "" } = {}) {
    state.view = "app";
    document.body.dataset.view = "app";
    $("bootView").hidden = true;
    $("authView").hidden = true;
    $("appView").hidden = false;
    placeBackTerminal("app");
    updateSkipLink();
    updateBackLinks();
    updateAdminChip();
    resetDashboardState();
    window.scrollTo(0, 0);
    measureHeader();
    await reloadAll({ initial: true });
    if (state.view !== "app") return;
    measureHeader();
    updateNavSpy();
    if (welcome) toast(welcome, "success");
  }

  // =========================================================================
  // Auth failure handling for authenticated dashboard calls
  // =========================================================================
  function handleAuthFailure(error) {
    if (!error || typeof error !== "object") return false;
    if (error.status === 401) {
      closeAllDialogs();
      if (isServerTokenError(error)) {
        // Server access token was rejected: keep the session token, ask for the token again.
        state.authMode = "connection";
        state.connectionForm = "login";
        state.authError = error.message || "需要服务器访问口令。";
        state.authErrorHint = SERVER_HINT;
        state.authNotice = "";
        state.openServer = true;
        state.authBusy = false;
        state.serverDraft = { address: safeGet(LS.base), token: state.accessToken };
        showAuthView({ focus: prefersFinePointer() ? "serverToken" : "" });
        return true;
      }
      resetDashboardState();
      clearStoredSession();
      state.authMode = "login";
      state.connectionForm = "login";
      state.authError = "";
      state.authErrorHint = "";
      state.openServer = false;
      state.authNotice = "登录状态已失效，请重新登录。";
      showAuthView({ focus: prefersFinePointer() ? "loginPassword" : "" });
      toast("登录状态已失效，请重新登录。", "error");
      return true;
    }
    if (isAdminPermissionError(error)) {
      closeAllDialogs();
      if (state.user) {
        state.user = { ...state.user, role: "user" };
        safeSet(LS.user, JSON.stringify(state.user));
      }
      resetDashboardState();
      state.authMode = "no-access";
      state.authError = "";
      state.authErrorHint = "";
      state.openServer = false;
      state.authNotice = "账号权限已变更：当前账号不再是管理员。";
      showAuthView();
      return true;
    }
    return false;
  }

  function findUserById(id) {
    const wanted = String(id);
    const fromList = (state.data.users || []).find((u) => String(u.id) === wanted);
    if (fromList) return fromList;
    if (state.user && String(state.user.id) === wanted) return state.user;
    return null;
  }

  // =========================================================================
  // Add / edit member dialog
  // =========================================================================
  function openUserDialog(mode, user = null) {
    if (state.view !== "app") return;
    state.userDialogMode = mode === "edit" && user ? "edit" : "create";
    state.userDialogTarget = state.userDialogMode === "edit" ? user : null;
    const isEdit = state.userDialogMode === "edit";
    const target = state.userDialogTarget;
    const isViewerSuper = viewerIsSuper();
    if (!isEdit) {
      const limit = userLimitInfo();
      if (limit.full) {
        toast(isViewerSuper
          ? "账号数量已达上限，请先在「系统设置」中调高账号总数上限。"
          : "账号数量已达上限，请联系超级管理员在管理后台“系统设置”中调高上限。", "warn");
        return;
      }
    } else if (!target || !canEditUserAccount(target)) {
      toast("只有超级管理员可以管理管理员账号。", "warn");
      return;
    }
    state.dialogBusy = false;
    const dialog = $("userDialog");
    const form = $("userForm");
    if (!dialog || !form) return;
    setBtnBusy($("userSubmitBtn"), false);
    form.reset();
    clearFieldErrors(form);
    setFormAlert($("userFormAlert"), "");
    resetPasswordVisibility(form);
    const closeBtn = dialog.querySelector(".modal-close");
    if (closeBtn) closeBtn.disabled = false;
    const noun = isEdit ? roleNounOf(target) : "成员";
    $("userDialogEyebrow").textContent = isEdit ? "EDIT MEMBER" : "NEW MEMBER";
    $("userDialogTitle").textContent = isEdit
      ? (target.role === "admin" ? `编辑${isSuper(target) ? "超级管理员" : "管理员"}` : "编辑用户")
      : "新增用户";
    $("userDialogIcon").replaceChildren(icon(isEdit ? "edit" : "user-plus"));
    $("userUsername").disabled = isEdit;
    $("userPasswordField").hidden = isEdit;
    $("userStatusField").hidden = !isEdit;
    $("userCreateHint").hidden = isEdit;
    $("userSelfNote").hidden = true;
    $("userRoleLimitNote").hidden = true;
    const roleSelect = $("userRole");
    const statusSelect = $("userStatus");
    const adminOption = roleSelect.querySelector('option[value="admin"]');
    roleSelect.disabled = false;
    statusSelect.disabled = false;
    if (adminOption) adminOption.disabled = !isViewerSuper;
    $("userRoleHint").textContent = isViewerSuper
      ? "管理员可进入管理后台并访问实盘、模型配置与用户管理；超级管理员可管理管理员账号与系统设置。"
      : "只有超级管理员可以创建或设置管理员账号；你只能创建普通成员。";
    $("userStatusHint").textContent = isEdit && target && target.role === "admin"
      ? `停用后该${noun}无法进入管理后台，现有会话会被注销。`
      : "停用后该成员无法登录，现有会话会被注销。";
    $("userSubmitBtn").textContent = isEdit ? "保存修改" : "创建用户";
    if (isEdit) {
      $("userUsername").value = user.username || "";
      $("userDisplayName").value = user.display_name || "";
      roleSelect.value = user.role === "admin" ? "admin" : "user";
      statusSelect.value = user.status === "disabled" ? "disabled" : "active";
      const self = isSelfUser(user);
      const superTarget = isSuper(user);
      const roleAllowed = canChangeUserRole(user);
      const statusAllowed = canChangeUserStatus(user);
      roleSelect.disabled = !roleAllowed;
      statusSelect.disabled = !statusAllowed;
      if (self) {
        $("userSelfNote").hidden = false;
        $("userSelfNoteText").textContent = superTarget
          ? "这是当前登录的超级管理员账号：可以修改显示名称、使用「修改密码」；超级管理员账号受保护，不能停用、降级或删除。"
          : "这是当前登录的管理员账号：可以修改显示名称、使用「修改密码」；不能修改自己的角色，也不能停用或删除自己。";
      } else if (superTarget) {
        $("userRoleLimitNote").hidden = false;
        $("userRoleLimitNoteText").textContent = "超级管理员账号受保护：不能停用或降级；仅可修改显示名称、重置密码或撤销会话。";
      } else if (!roleAllowed && user.role === "user") {
        $("userRoleLimitNote").hidden = false;
        $("userRoleLimitNoteText").textContent = "只有超级管理员可以调整成员角色；你仍可修改显示名称、重置密码与账号状态。";
      }
    } else {
      $("userUsername").value = "";
      $("userDisplayName").value = "";
      $("userPassword").value = "";
      roleSelect.value = "user";
      statusSelect.value = "active";
      if (!isViewerSuper) {
        roleSelect.disabled = true;
        $("userRoleLimitNote").hidden = false;
        $("userRoleLimitNoteText").textContent = "只有超级管理员可以创建管理员账号；普通管理员只能创建普通成员。";
      }
      const limit = userLimitInfo();
      $("userCreateHintText").textContent = `新成员创建后可立即使用用户名与初始密码登录终端；请通过安全渠道告知对方，并建议其登录后修改密码。当前账号数：已使用 ${formatInt(limit.count)} / 上限 ${limit.max !== null ? formatInt(limit.max) : "—"}。`;
    }
    openModal(dialog);
    requestAnimationFrame(() => {
      const target = isEdit ? $("userDisplayName") : $("userUsername");
      if (target) target.focus({ preventScroll: true });
    });
  }

  async function onUserFormSubmit(event) {
    event.preventDefault();
    if (state.dialogBusy) return;
    const form = $("userForm");
    const alertEl = $("userFormAlert");
    const submitBtn = $("userSubmitBtn");
    const dialog = $("userDialog");
    const closeBtn = dialog ? dialog.querySelector(".modal-close") : null;
    clearFieldErrors(form);
    setFormAlert(alertEl, "");
    const mode = state.userDialogMode;
    const target = state.userDialogTarget;
    const usernameEl = $("userUsername");
    const displayEl = $("userDisplayName");
    const passwordEl = $("userPassword");
    const username = usernameEl.value.trim();
    const displayName = displayEl.value.trim().replace(/\s+/g, " ");
    const isViewerSuper = viewerIsSuper();
    const roleValue = $("userRole").value === "admin" ? "admin" : "user";
    const status = $("userStatus").value === "disabled" ? "disabled" : "active";

    let ok = true;
    if (displayName.length > 32) { setFieldError(displayEl, "显示名称最多 32 个字符。"); ok = false; }
    if (mode === "create") {
      const unErr = validateUsername(username);
      if (unErr) { setFieldError(usernameEl, unErr); ok = false; }
      const pwErr = validateNewPassword(passwordEl.value, username);
      if (pwErr) { setFieldError(passwordEl, pwErr); ok = false; }
    }
    if (!ok) { focusFirstError(form); return; }
    if (mode === "edit" && !target) { closeModal(dialog); return; }

    let url = "/api/admin/users";
    let method = "POST";
    let payload = {};
    if (mode === "create") {
      // Only super admins can create admins; regular admins always create members (backend enforces too).
      const role = isViewerSuper ? roleValue : "user";
      payload = { username, password: passwordEl.value, role };
      if (displayName) payload.display_name = displayName;
    } else {
      const canRole = canChangeUserRole(target);
      const canStatus = canChangeUserStatus(target);
      payload = {};
      const originalName = String(target.display_name || target.username || "").trim();
      if (displayName !== originalName) payload.display_name = displayName;
      if (canRole && roleValue !== target.role) payload.role = roleValue;
      if (canStatus && status !== target.status) payload.status = status;
      if (!Object.keys(payload).length) {
        setFormAlert(alertEl, "没有需要保存的修改。", "info");
        return;
      }
      url = `/api/admin/users/${encodeURIComponent(target.id)}`;
      method = "PATCH";
    }

    state.dialogBusy = true;
    if (closeBtn) closeBtn.disabled = true;
    setBtnBusy(submitBtn, true, mode === "create" ? "创建中…" : "保存中…");
    const label = displayName || username || displayNameOf(target);
    try {
      const res = await api(url, { method, body: payload });
      state.dialogBusy = false;
      if (closeBtn) closeBtn.disabled = false;
      if (mode === "edit" && target && isSelfUser(target) && res && res.user) {
        state.user = { ...state.user, ...res.user };
        safeSet(LS.user, JSON.stringify(state.user));
        updateAdminChip();
      }
      closeModal(dialog);
      const createdNoun = payload.role === "admin" ? "管理员" : "成员";
      toast(mode === "create" ? `已创建${createdNoun} ${label}` : `已更新${roleNounOf(target)} ${label} 的资料`, "success");
      await refreshAfterMutation({ usersFallback: res && res.users });
    } catch (error) {
      state.dialogBusy = false;
      if (closeBtn) closeBtn.disabled = false;
      if (submitBtn.isConnected) setBtnBusy(submitBtn, false);
      if (handleAuthFailure(error)) return;
      if (mode === "create" && error.status === 409) {
        const message = String(error.message || "");
        if (/上限|账号数量/.test(message)) {
          // Account count limit: keep dialog open with the server message and refresh usage.
          setFormAlert(alertEl, message || "账号数量已达上限。", "error");
          reloadAll();
        } else {
          setFieldError(usernameEl, message || "该用户名已被使用，请换一个。");
          usernameEl.focus();
        }
        return;
      }
      if (error.status === 403) {
        setFormAlert(alertEl, error.message || (mode === "create" ? "只有超级管理员可以创建或设置管理员账号。" : "只有超级管理员可以管理管理员账号。"), "error");
        if (mode === "edit") reloadAll();
        return;
      }
      setFormAlert(alertEl, error.message || "操作失败，请稍后重试。", "error");
      if (mode === "edit" && error.status === 404) reloadAll();
    }
  }

  // =========================================================================
  // Reset / change password dialog
  // =========================================================================
  function openResetDialog(mode, user) {
    if (state.view !== "app") return;
    const self = mode === "self";
    const target = self ? (user || state.user) : user;
    if (!target) return;
    if (!self && !canResetOtherPassword(target)) {
      toast("只有超级管理员可以管理管理员账号。", "warn");
      return;
    }
    state.resetMode = self ? "self" : "reset";
    state.resetTarget = target;
    state.dialogBusy = false;
    const dialog = $("resetDialog");
    const form = $("resetForm");
    if (!dialog || !form) return;
    setBtnBusy($("resetSubmitBtn"), false);
    form.reset();
    clearFieldErrors(form);
    setFormAlert($("resetFormAlert"), "");
    resetPasswordVisibility(form);
    const closeBtn = dialog.querySelector(".modal-close");
    if (closeBtn) closeBtn.disabled = false;
    $("resetDialogEyebrow").textContent = self ? "ACCOUNT SECURITY" : "RESET CREDENTIALS";
    const noun = roleNounOf(target);
    $("resetDialogTitle").textContent = self ? "修改我的密码" : `重置${noun}密码`;
    $("resetDialogIcon").replaceChildren(icon(self ? "lock" : "key"));
    $("resetFieldCurrent").hidden = !self;
    const targetLabel = self ? `@${target.username || "—"}` : `${displayNameOf(target)}（@${target.username || "—"}）`;
    $("resetTarget").replaceChildren(
      document.createTextNode(self ? "修改当前登录账号 " : `为${noun} `),
      el("strong", { text: targetLabel }),
      document.createTextNode(self ? " 的登录密码。" : " 设置新的登录密码。"),
    );
    const note = $("resetNote");
    note.className = `note ${self ? "note-info" : "note-warn"}`;
    const noteUse = note.querySelector("use");
    if (noteUse) noteUse.setAttribute("href", self ? "#i-info" : "#i-alert");
    $("resetNoteText").textContent = self
      ? "修改成功后，除当前设备外的其他登录会话会自动退出；当前设备保持登录。"
      : `重置后，该${noun}现有的登录会话会被立即注销，需要使用新密码重新登录；请通过安全渠道告知新密码。`;
    $("resetSubmitBtn").textContent = self ? "确认修改" : "确认重置";
    openModal(dialog);
    requestAnimationFrame(() => {
      const targetEl = self ? $("resetCurrentPassword") : $("resetNewPassword");
      if (targetEl) targetEl.focus({ preventScroll: true });
    });
  }

  async function onResetFormSubmit(event) {
    event.preventDefault();
    if (state.dialogBusy) return;
    const form = $("resetForm");
    const alertEl = $("resetFormAlert");
    const submitBtn = $("resetSubmitBtn");
    const dialog = $("resetDialog");
    const closeBtn = dialog ? dialog.querySelector(".modal-close") : null;
    clearFieldErrors(form);
    setFormAlert(alertEl, "");
    const self = state.resetMode === "self";
    const target = state.resetTarget || (self ? state.user : null);
    if (!target) return;
    if (!self && !canResetOtherPassword(target)) {
      setFormAlert(alertEl, "只有超级管理员可以管理管理员账号。", "error");
      return;
    }
    const currentEl = $("resetCurrentPassword");
    const nextEl = $("resetNewPassword");
    const confirmEl = $("resetConfirmPassword");
    const username = target.username || (state.user && state.user.username) || "";
    const currentPwd = currentEl.value;
    const nextPwd = nextEl.value;
    const confirmPwd = confirmEl.value;
    let ok = true;
    if (self && !currentPwd) { setFieldError(currentEl, "请输入当前密码。"); ok = false; }
    const pwErr = validateNewPassword(nextPwd, username);
    if (pwErr) { setFieldError(nextEl, pwErr); ok = false; }
    if (!confirmPwd) { setFieldError(confirmEl, "请再次输入新密码。"); ok = false; }
    else if (confirmPwd !== nextPwd) { setFieldError(confirmEl, "两次输入的新密码不一致。"); ok = false; }
    if (self && currentPwd && nextPwd && currentPwd === nextPwd) { setFieldError(nextEl, "新密码不能与当前密码相同。"); ok = false; }
    if (!ok) { focusFirstError(form); return; }

    state.dialogBusy = true;
    if (closeBtn) closeBtn.disabled = true;
    setBtnBusy(submitBtn, true, self ? "修改中…" : "重置中…");
    try {
      let res;
      if (self) res = await api("/api/auth/change-password", { method: "POST", body: { current_password: currentPwd, new_password: nextPwd } });
      else res = await api(`/api/admin/users/${encodeURIComponent(target.id)}`, { method: "PATCH", body: { password: nextPwd } });
      state.dialogBusy = false;
      if (closeBtn) closeBtn.disabled = false;
      closeModal(dialog);
      toast(self ? "密码已修改，其他设备已退出登录。" : `已重置 ${displayNameOf(target)} 的登录密码，其现有会话已注销`, "success");
      await refreshAfterMutation({ usersFallback: self ? undefined : (res && res.users) });
    } catch (error) {
      state.dialogBusy = false;
      if (closeBtn) closeBtn.disabled = false;
      if (submitBtn.isConnected) setBtnBusy(submitBtn, false);
      if (handleAuthFailure(error)) return;
      if (self && error.status === 403 && /当前密码/.test(String(error.message || ""))) {
        setFieldError(currentEl, error.message || "当前密码不正确。");
        currentEl.focus();
        return;
      }
      setFormAlert(alertEl, error.message || "操作失败，请稍后重试。", "error");
      if (error.status === 403) reloadAll();
    }
  }

  // =========================================================================
  // User actions: status, delete, revoke sessions
  // =========================================================================
  function onUsersContentClick(event) {
    const retry = event.target.closest("[data-retry]");
    if (retry) { manualRefresh(retry); return; }
    const addBtn = event.target.closest("[data-add-user]");
    if (addBtn) { openUserDialog("create"); return; }
    const clearBtn = event.target.closest("[data-clear-search]");
    if (clearBtn) { clearUserSearch(true); return; }
    const btn = event.target.closest("[data-user-action]");
    if (!btn || btn.disabled) return;
    const user = findUserById(btn.dataset.userId);
    if (!user) {
      toast("该成员的信息已变化，请刷新后重试。", "error");
      manualRefresh(null);
      return;
    }
    const action = btn.dataset.userAction;
    if (action === "edit") openUserDialog("edit", user);
    else if (action === "reset-password") openResetDialog("reset", user);
    else if (action === "change-password") openResetDialog("self", user);
    else if (action === "reset-totp") confirmResetUserTotp(user, btn);
    else if (action === "revoke-sessions") confirmRevokeUserSessions(user, btn);
    else if (action === "toggle-status") toggleUserStatus(user, btn);
    else if (action === "delete") confirmDeleteUser(user, btn);
  }

  async function toggleUserStatus(user, btn) {
    if (isSelfUser(user)) return;
    if (isSuper(user)) { toast("超级管理员账号受保护，不能停用或降级。", "warn"); return; }
    if (!canToggleAccountStatus(user)) { toast("只有超级管理员可以管理管理员账号。", "warn"); return; }
    const active = user.status === "active";
    const label = displayNameOf(user);
    const noun = roleNounOf(user);
    if (active) {
      const ok = await openConfirm({
        title: `停用该${noun}账号？`,
        message: `停用后，${label} 将立即退出所有登录设备，并无法再次登录，直到管理员重新启用。`,
        extra: user.role === "admin"
          ? `该${noun}的管理后台访问将立即失效，其对话、消息与个人设置会保留；重新启用后可继续使用。此操作不会删除任何数据。`
          : "该成员的对话、消息与个人设置会保留，重新启用后可继续使用；此操作不会删除任何数据。",
        confirmLabel: "停用账号",
        tone: "warning",
        iconName: "ban",
      });
      if (!ok) return;
    }
    await withActionBusy(btn, async () => {
      try {
        const res = await api(`/api/admin/users/${encodeURIComponent(user.id)}`, { method: "PATCH", body: { status: active ? "disabled" : "active" } });
        toast(active ? `已停用 ${label}，其全部登录会话已注销` : `已启用 ${label}`, "success");
        await refreshAfterMutation({ usersFallback: res && res.users });
      } catch (error) {
        if (handleAuthFailure(error)) return;
        toast(error.message || "操作失败，请稍后重试。", "error");
        if (error.status === 403 || error.status === 404 || error.status === 409) await reloadAll();
      }
    });
  }

  async function confirmDeleteUser(user, btn) {
    if (isSelfUser(user)) return;
    if (isSuper(user)) { toast("超级管理员账号受保护，不能删除。", "warn"); return; }
    if (!canDeleteAccount(user)) { toast("只有超级管理员可以管理管理员账号。", "warn"); return; }
    const label = displayNameOf(user);
    const noun = roleNounOf(user);
    const conv = toFiniteNumber(user.conversation_count);
    const msgs = toFiniteNumber(user.message_count);
    const ok = await openConfirm({
      title: `永久删除该${noun}？`,
      message: `将永久删除${noun} ${label}（@${user.username || "—"}）的账号，以及 TA 的全部 AI 对话、消息与个人设置（当前 ${formatInt(conv)} 条对话 / ${formatInt(msgs)} 条消息）。删除后无法恢复。`,
      extra: `该${noun}的所有登录会话会立即失效；历史操作日志会保留用于审计。`,
      confirmLabel: "永久删除",
      tone: "danger",
      iconName: "trash",
    });
    if (!ok) return;
    await withActionBusy(btn, async () => {
      try {
        const res = await api(`/api/admin/users/${encodeURIComponent(user.id)}`, { method: "DELETE" });
        toast(`已永久删除${noun} ${label}`, "success");
        await refreshAfterMutation({ usersFallback: res && res.users });
      } catch (error) {
        if (handleAuthFailure(error)) return;
        toast(error.message || "删除失败，请稍后重试。", "error");
        if (error.status === 403 || error.status === 404) await reloadAll();
      }
    });
  }

  async function confirmResetUserTotp(user, btn) {
    if (isSelfUser(user)) return;
    if (!canResetOtherPassword(user)) { toast("只有超级管理员可以管理管理员账号。", "warn"); return; }
    const label = displayNameOf(user);
    const noun = roleNounOf(user);
    const ok = await openConfirm({
      title: `重置${noun}的两步验证？`,
      message: `将清除 ${label}（@${user.username || "—"}）的两步验证（TOTP）及全部恢复码，并立即撤销其所有在线会话。`,
      extra: "仅在对方丢失身份验证器且恢复码不可用时使用。重置后该账号只需账号密码即可登录，并可重新开启两步验证；请通过可信渠道告知本人。",
      confirmLabel: "重置两步验证",
      tone: "warning",
      iconName: "shield",
    });
    if (!ok) return;
    await withActionBusy(btn, async () => {
      try {
        const res = await api(`/api/admin/users/${encodeURIComponent(user.id)}/reset-totp`, { method: "POST", body: {} });
        const revoked = toFiniteNumber(res && res.revoked_sessions, 0);
        toast(`已重置两步验证，并撤销 ${formatInt(revoked)} 个在线会话`, "success");
        await refreshAfterMutation({ sessionsFallback: res && res.sessions });
      } catch (error) {
        if (handleAuthFailure(error)) return;
        toast(error.message || "重置两步验证失败，请稍后重试。", "error");
        if (error.status === 400 || error.status === 403 || error.status === 404) await reloadAll();
      }
    });
  }

  async function confirmRevokeUserSessions(user, btn) {
    if (isSelfUser(user)) return;
    if (!canRevokeUserSessions(user)) { toast("只有超级管理员可以管理管理员账号。", "warn"); return; }
    const label = displayNameOf(user);
    const noun = roleNounOf(user);
    const count = toFiniteNumber(user.active_sessions);
    if (count <= 0) {
      toast(`该${noun}当前没有在线会话。`, "info");
      await reloadAll();
      return;
    }
    const ok = await openConfirm({
      title: `撤销该${noun}的全部会话？`,
      message: `将立即注销 ${label}（@${user.username || "—"}）在所有设备上的 ${count} 个在线登录会话。该${noun}需要重新登录后才能继续使用终端${user.role === "admin" ? "与管理后台" : ""}。`,
      extra: "此操作不会停用账号，也不会删除任何数据；如需再次登录，使用原密码即可。",
      confirmLabel: "撤销全部会话",
      tone: "warning",
      iconName: "logout",
    });
    if (!ok) return;
    await withActionBusy(btn, async () => {
      try {
        const res = await api(`/api/admin/users/${encodeURIComponent(user.id)}/revoke-sessions`, { method: "POST", body: {} });
        const revoked = toFiniteNumber(res && res.revoked, count);
        toast(`已撤销 ${formatInt(revoked)} 个在线会话`, "success");
        await refreshAfterMutation({ sessionsFallback: res && res.sessions });
      } catch (error) {
        if (handleAuthFailure(error)) return;
        toast(error.message || "撤销会话失败，请稍后重试。", "error");
        if (error.status === 400 || error.status === 403 || error.status === 404) await reloadAll();
      }
    });
  }

  // =========================================================================
  // Session actions
  // =========================================================================
  function onSessionsContentClick(event) {
    const retry = event.target.closest("[data-retry]");
    if (retry) { manualRefresh(retry); return; }
    const btn = event.target.closest('[data-session-action="revoke"]');
    if (!btn || btn.disabled) return;
    const session = (state.data.sessions || []).find((s) => String(s.id) === String(btn.dataset.sessionId));
    if (!session) {
      toast("该会话已不存在，可能已被撤销。", "info");
      reloadAll();
      return;
    }
    if (session.current) {
      toast("当前会话请在右上角「退出登录」中退出。", "info");
      return;
    }
    if (!canRevokeSession(session)) {
      const own = Boolean(state.user && state.user.id && String(state.user.id) === String(session.user_id));
      toast(own
        ? "普通管理员不能在此撤销管理员会话；请到终端「我的 → 登录设备」管理自己的其他设备。"
        : "只有超级管理员可以管理管理员账号。", "info");
      return;
    }
    confirmRevokeSession(session, btn);
  }

  async function confirmRevokeSession(session, btn) {
    if (!canRevokeSession(session)) {
      toast(session.current ? "当前会话请在右上角「退出登录」中退出。" : "只有超级管理员可以管理管理员账号。", "info");
      return;
    }
    const device = parseDevice(session.user_agent);
    const display = session.display_name || session.username || "未知成员";
    const ip = String(session.ip || "").trim();
    const ok = await openConfirm({
      title: "撤销此登录会话？",
      message: `将立即注销 ${display}（@${session.username || "—"}）在「${device.summary}」上的登录会话${ip ? `（IP ${ip}）` : ""}。该账号在其他设备上的会话不受影响。`,
      extra: "如果这是你自己的另一台设备，该设备将需要重新登录；当前设备不受影响。",
      confirmLabel: "撤销会话",
      tone: "warning",
      iconName: "logout",
    });
    if (!ok) return;
    await withActionBusy(btn, async () => {
      try {
        const res = await api(`/api/admin/sessions/${encodeURIComponent(session.id)}`, { method: "DELETE" });
        toast("会话已撤销，该设备需重新登录。", "success");
        await refreshAfterMutation({ sessionsFallback: res && res.sessions });
      } catch (error) {
        if (handleAuthFailure(error)) return;
        toast(error.message || "撤销会话失败，请稍后重试。", "error");
        if (error.status === 400 || error.status === 403 || error.status === 404) await reloadAll();
      }
    });
  }

  // =========================================================================
  // Copy helpers
  // =========================================================================
  async function copyText(text) {
    const value = String(text || "");
    if (!value) return false;
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(value);
        return true;
      }
    } catch (_) { /* fall through to legacy path (insecure LAN origins, older WebViews) */ }
    try {
      const area = document.createElement("textarea");
      area.value = value;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.top = "-1000px";
      area.style.opacity = "0";
      document.body.append(area);
      area.select();
      area.setSelectionRange(0, value.length);
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    } catch (_) { return false; }
  }

  async function onStatsGridClick(event) {
    const retry = event.target.closest("[data-retry]");
    if (retry) { manualRefresh(retry); return; }
    const copyBtn = event.target.closest("[data-copy-text]");
    if (!copyBtn) return;
    const text = copyBtn.dataset.copyText || "";
    if (!text) return;
    const ok = await copyText(text);
    toast(ok ? (copyBtn.dataset.copyToast || "地址已复制") : "复制失败，请手动选择地址复制。", ok ? "success" : "error");
  }

  // =========================================================================
  // Cross-tab session sync + focus validation
  // =========================================================================
  function sameUserSemantic(a, b) {
    if (!a || !b) return false;
    return USER_SYNC_KEYS.every((key) => {
      if (key === "is_super") return isSuper(a) === isSuper(b);
      return String(a[key] ?? "") === String(b[key] ?? "");
    });
  }

  /** Another same-origin tab wrote/cleared one of the shared storage keys. */
  function onStorageSync(event) {
    try {
      if (event.storageArea && window.localStorage && event.storageArea !== window.localStorage) return;
      const key = event.key;
      const watched = [LS.session, LS.user, LS.base, LS.access];
      if (key !== null && !watched.includes(key)) return;
      // A pure user-metadata rewrite (e.g. last_login_at) with the same identity/permissions needs no reload.
      if (key === LS.user && event.newValue) {
        try {
          const incoming = JSON.parse(event.newValue);
          if (incoming && state.user && sameUserSemantic(state.user, incoming)) {
            state.user = { ...state.user, ...incoming };
            return;
          }
        } catch (_) { /* corrupt value -> reload */ }
      }
      // Loop guard: two tabs converging on the same server state should settle within one reload.
      if (Date.now() - state.lastStorageReloadAt < 1500) return;
      state.lastStorageReloadAt = Date.now();
      window.location.reload();
    } catch (_) { /* storage unavailable; focus validation still covers session loss */ }
  }

  /** Validate the session when the tab regains focus/visibility; never polls. */
  async function syncSessionOnFocus(force = false) {
    if (state.view !== "app" || !state.sessionToken || state.loggingOut) return;
    if (document.visibilityState === "hidden" && !force) return;
    if (state.focusSyncInFlight) return;
    const now = Date.now();
    if (!force && now - state.lastFocusSyncAt < 1200) return;
    state.lastFocusSyncAt = now;
    state.focusSyncInFlight = true;
    const tokenAtStart = state.sessionToken;
    try {
      const me = await api("/api/auth/me");
      if (state.view !== "app" || state.sessionToken !== tokenAtStart) return;
      const fresh = me && me.user;
      if (!fresh || typeof fresh !== "object") return;
      const prev = state.user || {};
      if (prev.id && fresh.id && String(prev.id) !== String(fresh.id)) {
        // Session token now resolves to another account (switched elsewhere): rebootstrap cleanly.
        window.location.reload();
        return;
      }
      if (fresh.role !== "admin") {
        state.user = { ...prev, ...fresh };
        persistSession();
        closeAllDialogs();
        resetDashboardState();
        state.authMode = "no-access";
        state.authError = "";
        state.authErrorHint = "";
        state.openServer = false;
        state.authNotice = "账号权限已变更：当前账号不再是管理员。";
        showAuthView();
        return;
      }
      const semanticChanged = !sameUserSemantic(prev, fresh);
      state.user = { ...prev, ...fresh };
      persistSession();
      if (semanticChanged) {
        updateAdminChip();
        await reloadAll();
      }
    } catch (error) {
      if (state.view !== "app") return;
      if (error && error.status === 401) {
        handleAuthFailure(error);
        return;
      }
      // Transient network failures must not log the user out.
    } finally {
      state.focusSyncInFlight = false;
    }
  }

  function scheduleSessionSync() {
    if (state.view !== "app" || !state.sessionToken || state.loggingOut) return;
    if (document.visibilityState === "hidden") return;
    if (state.focusSyncInFlight) return;
    if (Date.now() - state.lastFocusSyncAt < 1200) return;
    syncSessionOnFocus();
  }

  // Android hardware back: close topmost dialog, otherwise return to the terminal (same-origin).
  // Native MainActivity reads the synchronous return value ('handled' | 'exit').
  window.__handleAndroidBack = function handleAndroidBack() {
    try {
      const openDialogs = Array.from(document.querySelectorAll("dialog[open]"));
      if (openDialogs.length) {
        closeModal(openDialogs[openDialogs.length - 1]);
        return "handled";
      }
      window.location.href = getBackHref();
      return "handled";
    } catch (_) {
      return "exit";
    }
  };

  // =========================================================================
  // Dialog behavior & static event wiring
  // =========================================================================
  function bindDialogEvents() {
    const dialogs = Array.from(document.querySelectorAll("dialog.modal"));
    for (const dialog of dialogs) {
      on(dialog, "click", (event) => {
        if (event.target !== dialog) return;
        if ((dialog.id === "userDialog" || dialog.id === "resetDialog") && state.dialogBusy) return;
        closeModal(dialog);
      });
      on(dialog, "cancel", (event) => {
        if (state.dialogBusy) event.preventDefault();
      });
      on(dialog, "close", () => {
        if (dialog.id === "userDialog" || dialog.id === "resetDialog") {
          state.dialogBusy = false;
          const closeBtn = dialog.querySelector(".modal-close");
          if (closeBtn) closeBtn.disabled = false;
          const submitBtn = dialog.id === "userDialog" ? $("userSubmitBtn") : $("resetSubmitBtn");
          setBtnBusy(submitBtn, false);
          clearFieldErrors(dialog);
          const alertEl = dialog.querySelector(".modal-body > .alert");
          if (alertEl) { alertEl.hidden = true; alertEl.replaceChildren(); }
          resetPasswordVisibility(dialog);
        }
        if (dialog.id === "confirmDialog" && state.confirmResolver) {
          const resolve = state.confirmResolver;
          state.confirmResolver = null;
          resolve(false);
        }
        syncModalState();
      });
    }
  }

  function bindStaticEvents() {
    on($("logoutBtn"), "click", () => handleLogout({ notice: "已安全退出登录。" }));
    on($("refreshAllBtn"), "click", () => manualRefresh($("refreshAllBtn")));
    on($("usersRefreshBtn"), "click", () => manualRefresh($("usersRefreshBtn")));
    on($("sessionsRefreshBtn"), "click", () => manualRefresh($("sessionsRefreshBtn")));
    on($("eventsRefreshBtn"), "click", () => manualRefresh($("eventsRefreshBtn")));
    on($("addUserBtn"), "click", () => openUserDialog("create"));

    on($("userSearchForm"), "submit", onSearchSubmit);
    on($("userSearchInput"), "input", onSearchInput);
    on($("userSearchInput"), "keydown", (event) => {
      if (event.key === "Escape" && (event.target.value || state.userQuery)) {
        event.preventDefault();
        clearUserSearch(true);
      }
    });
    on($("userSearchClear"), "click", () => clearUserSearch(true));
    on($("usersContent"), "click", onUsersContentClick);
    on($("sessionsContent"), "click", onSessionsContentClick);
    on($("statsGrid"), "click", onStatsGridClick);
    on($("eventsContent"), "click", (event) => {
      const retry = event.target.closest("[data-retry]");
      if (retry) manualRefresh(retry);
    });

    on($("allowRegistrationToggle"), "change", onSettingsChanged);
    ["maxUsersInput", "maxSessionsInput"].forEach((id) => {
      const input = $(id);
      on(input, "input", onSettingsChanged);
      on(input, "keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          const saveBtn = $("saveSettingsBtn");
          if (saveBtn && !saveBtn.disabled && !state.settingsSaving) saveSettings();
        }
      });
    });
    on($("saveSettingsBtn"), "click", saveSettings);

    on($("authPanel"), "click", onAuthPanelClick);
    on($("authPanel"), "submit", onAuthPanelSubmit);
    on($("authPanel"), "input", onAuthPanelInput);
    on($("authPanel"), "toggle", (event) => {
      const target = event.target;
      if (target && target.id === "serverSettings") state.openServer = Boolean(target.open);
    }, true);

    on($("userForm"), "submit", onUserFormSubmit);
    on($("resetForm"), "submit", onResetFormSubmit);
    on($("confirmForm"), "submit", (event) => {
      event.preventDefault();
      const resolve = state.confirmResolver;
      state.confirmResolver = null;
      closeModal($("confirmDialog"));
      if (resolve) resolve(true);
    });
    on($("confirmCancelBtn"), "click", () => closeModal($("confirmDialog")));

    // Global delegated handlers: password toggles, dialog close buttons, field error cleanup.
    document.addEventListener("click", (event) => {
      const target = event.target instanceof Element ? event.target : null;
      if (!target) return;
      const toggleBtn = target.closest("[data-toggle-password]");
      if (toggleBtn) { togglePassword(toggleBtn); return; }
      const closeBtn = target.closest("[data-close-dialog]");
      if (closeBtn) {
        const dialog = closeBtn.closest("dialog");
        if (!dialog) return;
        if ((dialog.id === "userDialog" || dialog.id === "resetDialog") && state.dialogBusy) return;
        closeModal(dialog);
      }
    });
    document.addEventListener("input", (event) => {
      const target = event.target;
      if (!(target instanceof HTMLElement) || !target.matches(".field input, .field select")) return;
      const field = target.closest(".field");
      if (field && field.classList.contains("has-error")) setFieldError(target, "");
      const form = target.closest("form");
      if (form && (form.id === "userForm" || form.id === "resetForm")) {
        const alertEl = form.querySelector(".modal-body > .alert");
        if (alertEl && !alertEl.hidden) { alertEl.hidden = true; alertEl.replaceChildren(); }
      }
    });

    USERS_CARDS_MQ.addEventListener("change", () => {
      if (state.view === "app" && !state.errors.users) renderUsers();
    });

    window.addEventListener("scroll", scheduleNavSpy, { passive: true });
    window.addEventListener("resize", () => { measureHeader(); scheduleNavSpy(); }, { passive: true });

    // Cross-tab sync (shared localStorage keys) and focus/visibility revalidation.
    window.addEventListener("storage", onStorageSync);
    window.addEventListener("focus", scheduleSessionSync);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") scheduleSessionSync();
    });
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) scheduleSessionSync();
    });
    if (typeof ResizeObserver !== "undefined") {
      const header = $("appHeader");
      if (header) {
        const observer = new ResizeObserver(() => { measureHeader(); scheduleNavSpy(); });
        observer.observe(header);
      }
    }
  }

  async function init() {
    loadConfig();
    updateBackLinks();
    bindStaticEvents();
    bindDialogEvents();
    await bootstrapAuth();
  }

  init();
})();
