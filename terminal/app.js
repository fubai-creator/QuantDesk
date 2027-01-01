/* QuantDesk V3 — dependency-free dark terminal: A-shares + exchange funds, smart-money factors, streaming AI, real QMT accounts. */
(() => {
  "use strict";

  const S = {
    data: null,
    accounts: [],
    accountsRendered: false,
    brokers: [],
    selectedAccountId: null,
    auditLogs: [],
    auditChain: null,
    dbMeta: null,
    lastAutoResult: null,
    autoFormAccount: null,
    autoRunning: false,
    accountSyncing: false,
    accountsLoading: false,
    view: "terminal",
    pageScroll: {},
    factorTab: "orderflow",
    screenerTab: "picks",
    screenerLimit: 25,
    screenerPage: 1,
    screenerQuery: "",
    screenerSortKey: "default",
    screenerSortDir: "desc",
    marketMode: "all",
    marketStockMode: "all",
    marketFundMode: "fund_all",
    marketSort: "score",
    marketQuery: "",
    universeLoading: null,
    universeFetchedAt: "",
    prewarmSignature: "",
    factorRenderedKey: "",
    shortRenderedKey: "",
    marketRenderedKey: "",
    aiBusy: false,
    aiStreaming: false,
    aiStreamText: "",
    aiStreamController: null,
    aiHomeBusy: false,
    execMode: "conditional",
    conditional: null,
    condSelectedGroup: null,
    condBusy: false,
    pendingCondLegId: null,
    labTab: "strategies",
    labData: null,
    labDetail: null,
    labSelectedId: "v2_breakout_trail",
    labLoaded: false,
    labBusy: false,
    labDetailBusy: false,
    labFilter: "all",
    labQuery: "",
    labFilterTimer: null,
    simSelectedId: null,
    simState: null,
    simBusy: false,
    simNewStrategy: "v2_ma_trend",
    reviewState: null,
    reviewBusy: false,
    reviewLoaded: false,
    signalReview: null,
    signalReviewBusy: false,
    signalReviewLoaded: false,
    signalReviewExpanded: false,
    signalReviewError: "",
    selectTab: "market",
    shortTab: "momentum",
    tradeTab: "rules",
    detailSource: null,
    ruleStrategies: null,
    ruleStrategiesLoaded: false,
    ruleStrategiesLoading: false,
    rulePlans: [],
    rulePlansLoaded: false,
    rulePlansLoading: false,
    rulePlan: null,
    rulePlanBusy: false,
    rulePreselect: null,
    rulePreselectName: "",
    rulePreselectSource: "",
    ruleStockQuery: "",
    ruleStrategyTouched: false,
    rulePlanExpandedId: null,
    rulePlansError: "",
    ruleDataError: "",
    ruleSelectedSymbol: "",
    ruleSelectedStrategy: "",
    rulePreferredShort: false,
    ruleStockMap: {},
    ruleStrategyMap: {},
    ruleSaving: false,
    rulePlanSavedId: null,
    rulePlanUpdating: null,
    ruleStockOrigins: {},
    ruleStockSeen: null,
    ruleSearchCount: null,
    ruleStockSearchTimer: 0,
    simListOnly: false,
    conversationId: null,
    messages: [],
    conversationLoaded: false,
    conversations: [],
    conversationsLoaded: false,
    aiDirty: false,
    detail: null,
    detailSymbol: null,
    searchFocus: -1,
    searchResults: [],
    lastFocus: null,
    polling: false,
    refreshing: false,
    sessionsLoading: false,
    sessionRevoking: false,
    passwordSaving: false,
    loggingOut: false,
    sessionRevalidating: false,
    lastRevalidateAt: 0,
    authRevalidatePending: false,
    authRevalidateTimer: null,
    kline: null,
    klineExpanded: false,
    klineHome: null,
    klineRO: null,
    klineRaf: 0,
    paperListOnly: false,
    detailReqSeq: 0,
    resizeTimer: null,
  };

  const $ = (id) => document.getElementById(id);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  // Server base: empty means same-origin desktop. The packaged Android app defaults to the fixed
  // public HTTPS endpoint and only needs an explicit URL for a private/LAN deployment.
  const DEFAULT_REMOTE_BASE = "https://quantai.dpdns.org";
  const LEGACY_QUICK_TUNNEL_RE = /\.trycloudflare\.com$/i;
const APP_VERSION = "3.14.0";
const APP_VERSION_CODE = 51;
  // ---------------- V3.9.4 device UI preferences (local to this browser / APK install) ----------------
  const UI_PREFS_KEY = "quantdesk_ui_prefs_v1";
  const UI_MOTION_VALUES = ["soft", "lite", "off"];
  const UI_START_VIEWS = ["last", "terminal", "select", "ai", "trade", "profile"];
  const UI_VIEW_IDS = ["terminal", "select", "ai", "trade", "profile"];
  const UI_MOTION_LABELS = { soft: "柔和", lite: "精简", off: "关闭" };
  const UI_START_VIEW_LABELS = { last: "上次停留", terminal: "决策", select: "选股", ai: "AI策略", trade: "交易", profile: "我的" };
  const UI_PREFS_DEFAULT = { motion: "soft", swipeNav: true, startView: "last", autoRefresh: true, lastView: "terminal" };
  let STARTUP_VIEW_APPLIED = false;
  function normalizeUiPrefs(raw) {
    const src = raw && typeof raw === "object" ? raw : {};
    return {
      motion: UI_MOTION_VALUES.includes(src.motion) ? src.motion : UI_PREFS_DEFAULT.motion,
      swipeNav: src.swipeNav !== false,
      startView: UI_START_VIEWS.includes(src.startView) ? src.startView : UI_PREFS_DEFAULT.startView,
      autoRefresh: src.autoRefresh !== false,
      lastView: UI_VIEW_IDS.includes(src.lastView) ? src.lastView : UI_PREFS_DEFAULT.lastView,
    };
  }
  function loadUiPrefs() {
    try { return normalizeUiPrefs(JSON.parse(window.localStorage.getItem(UI_PREFS_KEY) || "{}")); }
    catch (_) { return normalizeUiPrefs({}); }
  }
  let UI_PREFS = loadUiPrefs();
  function saveUiPrefs(patch = {}) {
    UI_PREFS = normalizeUiPrefs({ ...UI_PREFS, ...patch });
    try { window.localStorage.setItem(UI_PREFS_KEY, JSON.stringify(UI_PREFS)); } catch (_) { /* ignore */ }
    return UI_PREFS;
  }
  function applyUiPrefsToDocument() {
    const root = document.documentElement;
    root.dataset.motion = UI_PREFS.motion;
    root.classList.toggle("swipe-nav-off", !UI_PREFS.swipeNav);
  }
  applyUiPrefsToDocument();
  let API_BASE = "";
  let ACCESS_TOKEN = "";
  // V3.6 two-layer auth: optional server access token (X-QuantDesk-Token) + per-user session (Authorization: Bearer).
  const SESSION_TOKEN_KEY = "quantdesk_session_token";
  const USER_KEY = "quantdesk_user";
  let SESSION_TOKEN = "";
  let CURRENT_USER = null;
  let AUTH_STATUS = null;
  let AUTH_MODE = "login";
  let AUTH_BOOTING = true;
  let AUTH_PENDING = false;
  // True once market data (live or cached) has been painted; lets a transient refresh failure keep
  // the cached terminal on screen instead of kicking the user back to the login gate.
  let APP_DATA_READY = false;
  let lastExpiryNoticeAt = 0;
  let AUTH_LIMITS = { max_users: 0, max_sessions_per_user: 0 };
  let AUTH_ACTIVE_SESSIONS = null;
  let AUTH_2FA_CHALLENGE = "";
  let AUTH_TOTP_ENABLED = false;
  let TOTP_SETUP_STATE = null;
  let TOTP_RECOVERY_CACHE = [];
  const UPDATE_STATE = {
    supported: false, info: null, latest: null, available: false, downloading: false,
    downloaded: null, progress: 0, error: "", checking: false, dismissedCode: 0,
    lastCheckedAt: 0, listenerAttached: false, promptPermission: false,
    migrationRequired: false, migrationMessage: "",
  };
  const isAdmin = () => CURRENT_USER?.role === "admin";
  const isSuper = () => CURRENT_USER?.role === "admin" && Boolean(CURRENT_USER?.is_super);
  const KLINE_MIN_BARS = 20;
  const KLINE_DEFAULT_BARS = 250;
  const KLINE_RANGES = { "3m": 60, "6m": 120, "1y": 250, "all": Infinity };
  const isNativeShell = () => Boolean(window.Capacitor?.isNativePlatform?.()) || location.protocol === "capacitor:" || (location.hostname === "localhost" && !location.port);
  function isLegacyQuickTunnel(url) {
    try { return LEGACY_QUICK_TUNNEL_RE.test(new URL(url).hostname); } catch (_) { return false; }
  }
  function normalizeServerUrl(raw) {
    let v = String(raw || "").trim();
    if (!v) return "";
    if (!/^https?:\/\//i.test(v)) v = "http://" + v;
    try {
      const u = new URL(v);
      if (!/^https?:$/.test(u.protocol) || !u.hostname) return "";
      if (u.username || u.password) return "";
      // LAN server requires an explicit port; a public HTTPS/HTTP domain may use the default port (443/80).
      const local = ["localhost", "127.0.0.1", "10.0.0.1"].includes(u.hostname) || /^192\.168\.|^10\.|^172\.(1[6-9]|2\d|3[01])\./.test(u.hostname);
      if (!u.port && (local || u.protocol === "http:" && !/^[^.]+(\.[^.]+)+$/.test(u.hostname))) return "";
      return `${u.protocol}//${u.host}`.replace(/\/+$/, "");
    } catch (_) { return ""; }
  }
  function apiUrl(path) { return API_BASE ? API_BASE + path : path; }
  try {
    const params = new URLSearchParams(location.search);
    const qp = params.get("server");
    const qt = params.get("token") || "";
    const stored = window.localStorage.getItem("quantdesk_api_base") || "";
    const native = isNativeShell();
    let storedNorm = normalizeServerUrl(stored);
    if (storedNorm && isLegacyQuickTunnel(storedNorm)) storedNorm = "";
    const qpNorm = normalizeServerUrl(qp);
    if (native) {
      // V3.9.1: the APK no longer asks for a server address. It automatically connects to the
      // fixed Named Tunnel domain; only an explicit user-saved LAN/private URL overrides it.
      API_BASE = qpNorm || storedNorm || DEFAULT_REMOTE_BASE;
      document.documentElement.classList.add("native-shell");
      // Persist the resolved base so cross-tab/focus checks and the advanced dialog agree on it.
      try { window.localStorage.setItem("quantdesk_api_base", API_BASE); } catch (_) { /* ignore */ }
    } else {
      API_BASE = qpNorm || storedNorm || "";
      // A stored ephemeral Quick Tunnel URL is dead once the tunnel restarts; fall back to the
      // desktop app's own origin instead of trapping the browser on an obsolete address.
      if (isLegacyQuickTunnel(stored)) {
        try { window.localStorage.removeItem("quantdesk_api_base"); } catch (_) { /* ignore */ }
      }
    }
    ACCESS_TOKEN = String(qt || window.localStorage.getItem("quantdesk_access_token") || "").trim();
    SESSION_TOKEN = String(window.localStorage.getItem(SESSION_TOKEN_KEY) || "").trim();
    if (qt) {
      try { window.localStorage.setItem("quantdesk_access_token", ACCESS_TOKEN); } catch (_) { /* ignore */ }
      try { params.delete("token"); const qs = params.toString(); history.replaceState(null, "", location.pathname + (qs ? "?" + qs : "") + location.hash); } catch (_) { /* ignore */ }
    }
  } catch (_) { API_BASE = isNativeShell() ? DEFAULT_REMOTE_BASE : ""; }
  function authHeaders(extra = {}) {
    // Layer 1: optional server access token (remote/tunnel mode). Layer 2: per-user session token.
    // Tunnel warning-skipping headers are harmless for other transports.
    const h = { "bypass-tunnel-reminder": "true", "ngrok-skip-browser-warning": "true", ...extra };
    if (ACCESS_TOKEN) h["X-QuantDesk-Token"] = ACCESS_TOKEN;
    if (SESSION_TOKEN) h.Authorization = `Bearer ${SESSION_TOKEN}`;
    return h;
  }
  // Public auth endpoints (/api/auth/status, login, register): server token if any, never a user session.
  function authPublicHeaders(extra = {}) {
    const h = { "bypass-tunnel-reminder": "true", "ngrok-skip-browser-warning": "true", ...extra };
    if (ACCESS_TOKEN) h["X-QuantDesk-Token"] = ACCESS_TOKEN;
    return h;
  }
  // V3.9: stable per-browser / per-APK-install device id. The server replaces this device's old
  // session on re-login, so opening another tab or updating the APK does not consume a new slot.
  function getDeviceId() {
    try {
      let id = window.localStorage.getItem("quantdesk_device_id") || "";
      if (!/^[A-Za-z0-9_-]{8,80}$/.test(id)) {
        id = (window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : ("dev-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 12)));
        window.localStorage.setItem("quantdesk_device_id", id);
      }
      return id;
    } catch (_) { return ""; }
  }
  // V3.9 cache-first first paint: keep the light market payload (no 5MB universe, no AI data) in
  // IndexedDB for this user so reopening the app renders instantly, then refreshes in background.
  const MARKET_CACHE_DB = "quantdesk_market_cache_v1";
  function marketCacheKey() { return "market_lite:" + (CURRENT_USER?.id || CURRENT_USER?.username || "anon"); }
  function idbOpenMarketCache() {
    return new Promise((resolve, reject) => {
      try {
        const req = indexedDB.open(MARKET_CACHE_DB, 1);
        req.onupgradeneeded = () => { if (!req.result.objectStoreNames.contains("kv")) req.result.createObjectStore("kv"); };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
      } catch (e) { reject(e); }
    });
  }
  async function marketCacheGet(key) {
    try {
      const db = await idbOpenMarketCache();
      return await new Promise((resolve) => {
        const tx = db.transaction("kv", "readonly");
        const rq = tx.objectStore("kv").get(key);
        rq.onsuccess = () => resolve(rq.result || null);
        rq.onerror = () => resolve(null);
      });
    } catch (_) { return null; }
  }
  async function marketCachePut(key, data) {
    try {
      const db = await idbOpenMarketCache();
      const lite = { ...data, universe: [], ai: null, meta: { ...(data.meta || {}), universe_omitted: true } };
      await new Promise((resolve) => {
        const tx = db.transaction("kv", "readwrite");
        tx.objectStore("kv").put({ ts: Date.now(), data: lite }, key);
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      });
    } catch (_) { /* private mode / quota: cache is best-effort only */ }
  }
  function cacheMarketLite() { try { if (S.data && S.data.meta) marketCachePut(marketCacheKey(), S.data); } catch (_) { /* ignore */ } }
  // V3.9.6: keep the compact universe payload separately so repeated opens render the
  // full-market list instantly, before the background refresh returns.
  function universeCacheKey() { return "universe:" + (CURRENT_USER?.id || CURRENT_USER?.username || "anon"); }
  async function universeCacheGet() {
    try {
      const db = await idbOpenMarketCache();
      return await new Promise((resolve) => {
        const tx = db.transaction("kv", "readonly");
        const rq = tx.objectStore("kv").get(universeCacheKey());
        rq.onsuccess = () => resolve(rq.result || null);
        rq.onerror = () => resolve(null);
      });
    } catch (_) { return null; }
  }
  async function universeCachePut(payload) {
    try {
      const db = await idbOpenMarketCache();
      await new Promise((resolve) => {
        const tx = db.transaction("kv", "readwrite");
        tx.objectStore("kv").put({ ts: Date.now(), payload }, universeCacheKey());
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      });
    } catch (_) { /* private mode / quota: best effort */ }
  }
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);

  const FACTORS = [
    ["momentum", "动量", "fg-momentum", "#ff6472"],
    ["trend", "趋势", "fg-trend", "#f1be62"],
    ["volume", "量价", "fg-volume", "#48b9ff"],
    ["flow", "资金", "fg-flow", "#2ad3a1"],
    ["volatility", "波动", "fg-volatility", "#a18cff"],
    ["valuation", "估值", "fg-valuation", "#d7deea"],
  ];
  const STATUS_LABEL = {
    selected: ["试错候选", "sig-selected"],
    qualified: ["合格 · 候补", "sig-qualified"],
    qualified_no_lot: ["合格 · 一手超预算", "sig-qualified_no_lot"],
    watch: ["观察 · 等确认", "sig-watch"],
    below_threshold: ["低于分数门槛", "sig-below"],
    fund_watch: ["场内基金 · 模型关注", "sig-qualified"],
  };
  const VIEW_META = {
    terminal: ["决策", "沪深A股 + 场内基金 · 多因子短线作战室"],
    select: ["选股", "全市场选股 · 深研因子 · 短线强势（观察与复盘，不构成买入推荐）"],
    ai: ["AI策略", "AI策略中枢 · 多对话 · 连续追问 · SQLite会话记忆"],
    trade: ["交易", "规则交易（同花顺口令）· 策略库 · 影子盘 · 复盘 · 条件单·实盘 · 开放接口"],
    profile: ["我的", "两步验证 · 设备会话 · 应用更新"],
  };
  // Old module/tab values accepted by switchView/data-view links (backward compatible deep links).
  const VIEW_ALIASES = {
    market: ["select", "market"], factors: ["select", "factors"], short: ["select", "short"],
    rules: ["trade", "rules"], strategies: ["trade", "strategies"], sim: ["trade", "sim"], review: ["trade", "review"],
    lab: ["trade", "strategies"], paper: ["trade", "paper"],
    bridge: ["trade", "bridge"], openapi: ["trade", "bridge"],
  };
  const API_PRESETS = {
    openai: { base: "https://api.openai.com/v1", model: "gpt-5", key: "" },
    deepseek: { base: "https://api.deepseek.com/v1", model: "deepseek-v4-flash", key: "" },
    ollama: { base: "http://127.0.0.1:11434/v1", model: "qwen3:8b", key: "ollama" },
  };

  // ------------------------- formatting -------------------------
  const nf = (min, max) => new Intl.NumberFormat("zh-CN", { minimumFractionDigits: min, maximumFractionDigits: max });
  function fmtNum(v, digits = 2) {
    const n = num(v);
    return n === null ? "—" : nf(digits, digits).format(n);
  }
  function fmtMoney(v, digits = 2) {
    const n = num(v);
    if (n === null) return "—";
    return `${n < 0 ? "−" : ""}¥${nf(digits, digits).format(Math.abs(n))}`;
  }
  function fmtMoneySigned(v, digits = 2) {
    const n = num(v);
    if (n === null) return "—";
    return `${n > 0 ? "+" : n < 0 ? "−" : ""}¥${nf(digits, digits).format(Math.abs(n))}`;
  }
  function fmtPct(v, digits = 2) {
    const n = num(v);
    return n === null ? "—" : `${n.toFixed(digits)}%`;
  }
  function fmtSignedPct(v, digits = 2) {
    const n = num(v);
    if (n === null) return "—";
    const abs = Math.abs(n).toFixed(digits);
    if (Number(abs) === 0) return `${(0).toFixed(digits)}%`;
    return `${n > 0 ? "+" : "−"}${abs}%`;
  }
  function pctClass(v) {
    const n = num(v);
    if (n === null || n === 0) return "neutral";
    return n > 0 ? "positive" : "negative";
  }
  function fmtFlow(wan) {
    const n = num(wan);
    if (n === null) return "—";
    return `${n > 0 ? "+" : n < 0 ? "−" : ""}${(Math.abs(n) / 10000).toFixed(2)}亿`;
  }
  function fmtAmount(yi) {
    const n = num(yi);
    return n === null ? "—" : `${n.toFixed(2)}亿`;
  }
  function fmtDateTime(v) {
    if (!v) return "—";
    const d = new Date(v);
    if (Number.isNaN(d.getTime())) return String(v);
    const p = Object.fromEntries(new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(d).map((x) => [x.type, x.value]));
    return `${p.month}-${p.day} ${p.hour}:${p.minute}`;
  }
  function fmtTime(v) {
    if (!v) return "—";
    const d = new Date(v);
    if (Number.isNaN(d.getTime())) return String(v);
    return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(d);
  }
  function fmtDateShort(v) {
    const parts = String(v || "").split("-");
    return parts.length === 3 ? `${parts[1]}-${parts[2]}` : v || "—";
  }
  function fmtDateTimeOnly(v) {
    if (!v) return "—";
    const d = new Date(v);
    if (Number.isNaN(d.getTime())) return String(v);
    const p = Object.fromEntries(new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(d).map((x) => [x.type, x.value]));
    return `${p.month}-${p.day} ${p.hour}:${p.minute}`;
  }
  function safeApiMessage(body, status) {
    let detail = body?.detail;
    if (Array.isArray(detail)) detail = detail.map((x) => x.msg || JSON.stringify(x)).join("；");
    else if (detail && typeof detail === "object") detail = detail.message || JSON.stringify(detail);
    // V3.10 bridge 错误封套：{ok:false,error:{code,message,details}}（没有 detail 字段）
    if (!detail && body?.error && typeof body.error === "object") detail = body.error.message || body.error.code || "";
    if (!detail && typeof body?.error === "string") detail = body.error;
    return detail || `请求失败（HTTP ${status}）`;
  }
  async function api(path, options = {}) {
    const res = await fetch(apiUrl(path), { cache: "no-store", ...options, headers: authHeaders({ "Content-Type": "application/json", ...(options.headers || {}) }) });
    let body = null;
    try { body = await res.json(); } catch (_) { /* ignore */ }
    if (!res.ok) {
      const err = new Error(safeApiMessage(body, res.status));
      err.status = res.status; err.code = body?.code || body?.error?.code || ""; err.body = body || null;
      // Session invalid/expired (never during a boot, and never for auth endpoints themselves): clear + show login gate.
      if (res.status === 401 && body?.code === "login_required" && !AUTH_BOOTING && !String(path).startsWith("/api/auth/")) handleSessionExpired();
      throw err;
    }
    return body;
  }
  function toast(message, type = "success", ms = 3600) {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    $("toastStack").appendChild(el);
    window.setTimeout(() => { el.style.opacity = "0"; el.style.transform = "translateY(5px)"; el.style.transition = ".2s"; window.setTimeout(() => el.remove(), 220); }, ms);
  }
  function showLoading(title, detail) {
    $("loadingTitle").textContent = title || "正在计算全市场…";
    $("loadingDetail").textContent = detail || "全市场快照 → 六因子初筛 → 订单流/筹码/情绪深研";
    $("globalLoading").hidden = false;
  }
  function hideLoading() { $("globalLoading").hidden = true; }

  // ------------------------- markdown (sanitized) -------------------------
  function inlineMd(s) {
    return esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
  }
  function mdToHtml(md) {
    const lines = String(md || "").replace(/\r/g, "").split("\n");
    const out = [];
    let listOpen = false, listTag = "ul";
    const closeList = () => { if (listOpen) { out.push(`</${listTag}>`); listOpen = false; } };
    const splitRow = (line) => line.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
    for (let i = 0; i < lines.length; i++) {
      const raw = lines[i], line = raw.trim();
      if (!line) { closeList(); continue; }
      // Markdown table: header row + separator row + body rows.
      if (line.startsWith("|") && line.endsWith("|") && i + 1 < lines.length && /^\|?\s*:?-{2,}/.test(lines[i + 1].trim()) && lines[i + 1].includes("|")) {
        closeList();
        const head = splitRow(line);
        let j = i + 2; const body = [];
        while (j < lines.length && lines[j].trim().startsWith("|") && lines[j].trim().endsWith("|")) { body.push(splitRow(lines[j].trim())); j++; }
        out.push(`<div class="ai-table-wrap"><table class="ai-table"><thead><tr>${head.map((c) => `<th>${inlineMd(c)}</th>`).join("")}</tr></thead><tbody>${body.map((row) => `<tr>${head.map((_, k) => `<td>${inlineMd(row[k] || "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
        i = j - 1; continue;
      }
      if (/^-{3,}$/.test(line)) { closeList(); continue; }
      if (/^#{1,4}\s+/.test(line)) { closeList(); out.push(`<h4>${inlineMd(line.replace(/^#{1,4}\s+/, ""))}</h4>`); continue; }
      const check = line.match(/^[-*]\s+\[[ xX]\]\s+(.+)$/);
      if (check) { if (!listOpen || listTag !== "ul") { closeList(); out.push("<ul>"); listOpen = true; listTag = "ul"; } out.push(`<li class="ai-check"><span class="ai-check-box"></span>${inlineMd(check[1])}</li>`); continue; }
      const bullet = line.match(/^[-*]\s+(.+)$/);
      if (bullet) { if (!listOpen || listTag !== "ul") { closeList(); out.push("<ul>"); listOpen = true; listTag = "ul"; } out.push(`<li>${inlineMd(bullet[1])}</li>`); continue; }
      const ordered = line.match(/^\d+[.)]\s+(.+)$/);
      if (ordered) { if (!listOpen || listTag !== "ol") { closeList(); out.push("<ol>"); listOpen = true; listTag = "ol"; } out.push(`<li>${inlineMd(ordered[1])}</li>`); continue; }
      closeList();
      out.push(`<p>${inlineMd(line)}</p>`);
    }
    closeList();
    return out.join("");
  }

  // ------------------------- ticker + market cards -------------------------
  function sparklinePoints(values, width = 58, height = 28) {
    if (!values || values.length < 2) return "";
    const min = Math.min(...values), max = Math.max(...values);
    const span = max - min || 1;
    return values.map((v, i) => `${((i / (values.length - 1)) * width).toFixed(1)},${(height - 2 - ((v - min) / span) * (height - 5)).toFixed(1)}`).join(" ");
  }
  function renderTicker() {
    const items = S.data.indices || [];
    if (!items.length) { $("tickerStrip").innerHTML = ""; return; }
    $("tickerStrip").innerHTML = items.map((it) => {
      const cls = pctClass(it.change_pct);
      const color = cls === "positive" ? "#ff5364" : cls === "negative" ? "#16d192" : "#7c8ba3";
      const pts = sparklinePoints(it.sparkline || []);
      const spark = pts ? `<svg class="ticker-spark" viewBox="0 0 58 28" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.45" stroke-linejoin="round" stroke-linecap="round"/><polyline points="0,28 ${pts} 58,28" fill="${color}" opacity=".065"/></svg>` : "";
      return `<div class="ticker-item"><div class="ticker-info"><span class="ticker-name">${esc(it.name)}</span><span class="ticker-price ${cls}">${fmtNum(it.price, 2)}</span><span class="ticker-change ${cls}">${fmtSignedPct(it.change_pct, 2)} <span class="neutral">${num(it.change) !== null ? (it.change > 0 ? "+" : "") + fmtNum(it.change, 2) : ""}</span></span></div>${spark}</div>`;
    }).join("");
  }
  function renderMarketCards() {
    const d = S.data, m = d.meta, b = d.breadth, sum = d.summary;
    $("tempValue").textContent = fmtNum(b.temperature, 1);
    $("tempGaugePointer").style.left = `${Math.max(1, Math.min(99, b.temperature))}%`;
    $("tempMeta").textContent = `${fmtDateTime(m.fetched_at)} 沪深A股+基金快照`;
    const reg = $("tempRegime");
    reg.className = `regime-badge regime-${b.regime}`;
    reg.textContent = b.regime_label;
    $("tempAdvice").textContent = b.advice;
    const total = Math.max(1, b.advancing + b.flat + b.declining);
    $("breadthAdv").textContent = b.advancing.toLocaleString();
    $("breadthFlat").textContent = b.flat.toLocaleString();
    $("breadthDecl").textContent = b.declining.toLocaleString();
    $("breadthBarAdv").style.width = `${(b.advancing / total) * 100}%`;
    $("breadthBarFlat").style.width = `${(b.flat / total) * 100}%`;
    $("breadthBarDecl").style.width = `${(b.declining / total) * 100}%`;
    $("breadthMeta").textContent = `A股 ${m.stock_count.toLocaleString()} + 基金 ${m.fund_count.toLocaleString()} 只 · ${d.market_status.label}`;
    $("breadthAdvPct").textContent = `${fmtNum(b.advance_ratio, 1)}%`;
    const med = $("breadthMed");
    med.textContent = fmtSignedPct(b.median_change_pct, 2);
    med.className = pctClass(b.median_change_pct);
    $("breadthLimitUp").textContent = b.limit_up;
    $("breadthLimitDown").textContent = b.limit_down;
    $("breadthTurnover").textContent = `${(b.total_turnover_yi / 10000).toFixed(2)}万亿`;
    const ms = b.micro_sentiment || {};
    $("microSentimentNote").innerHTML = ms.available
      ? `涨跌停微观情绪：涨停池 <b>${ms.limit_up_pool}</b> 家 · 炸板 <b>${ms.broken_board_pool}</b> 家（炸板率 <b>${fmtNum(ms.broken_rate_pct, 1)}%</b>）· 最高 <b>${ms.max_boards}</b> 连板（${esc((ms.highest_board_names || []).join("、") || "—")}）· 昨日涨停今日均 <b>${fmtSignedPct(ms.prev_limit_up_avg_chg_pct, 2)}</b> · 微观情绪 <b>${fmtNum(ms.micro_sentiment_score, 1)}</b>/100（基础温度 ${fmtNum(b.temperature_base, 1)} → 综合 ${fmtNum(b.temperature, 1)}）`
      : "涨停/炸板微观情绪暂不可用，保留全A宽度基础温度。" ;
    $("accountRiskMode").textContent = `跟随温度 ×${fmtNum(sum.risk_multiplier, 2)}`;
    $("acctPlanned").textContent = `${fmtMoney(sum.planned_amount, 0)} · ${fmtPct(sum.planned_weight_pct, 1)}`;
    $("acctExposure").textContent = fmtMoney(sum.effective_total_exposure_cap, 0);
    $("acctRiskBudget").textContent = fmtMoney(sum.effective_risk_budget, 0);
    $("acctMaxPositions").textContent = `${sum.effective_max_positions} 只`;
    $("acctHeadline").textContent = sum.headline;
    if ($("mbTemp")) $("mbTemp").textContent = `${fmtNum(b.temperature, 1)} · ${b.regime_label}`;
    if ($("mbBreadth")) $("mbBreadth").textContent = `${b.advancing.toLocaleString()} / ${b.declining.toLocaleString()}`;
    if ($("mbPlan")) $("mbPlan").textContent = `${sum.selected_count}只 · ${fmtPct(sum.planned_weight_pct, 1)}`;
    $("formulaText").textContent = `${d.strategy.final_formula || "综合分 = 基础×50% + 技术×15% + 订单流×15% + 大单成本/获利×10% + 筹码×5% + 情绪×5%"} · 执行分 = 综合分 − 风险扣分（短线急涨 + 筹码结构，软扣分）· S/A/B/C 是研究质量等级，不是上涨概率或买入评级`;

    const state = $("marketState");
    state.classList.toggle("is-open", d.market_status.state === "open");
    $("marketStateLabel").textContent = d.market_status.label;
    const warning = $("warningBanner");
    if (d.warning) { warning.textContent = d.warning; warning.hidden = false; } else warning.hidden = true;
  }
  // ---------------- V3.9.6 honest forward check for persisted trial candidates ----------------
  function signalReviewStatusLabel(x) {
    if (x.status === "pending" || x.status === "pending_data") return "待下一交易日";
    if (x.status === "no_session") return "待交易日历";
    if (x.status === "done") {
      if (x.limit_up_open) return "开盘涨停 · 不可买";
    if (x.gap_too_high) return "高开>5% · 保守观察（>7%为默认放弃阈值）";
      return "已核对";
    }
    return x.status || "—";
  }
  function renderSignalReview() {
    const root = $("signalReviewBody"), meta = $("signalReviewMeta"), toggle = $("signalReviewToggleBtn");
    if (!root) return;
    if (toggle) {
      toggle.textContent = S.signalReviewExpanded ? "收起逐笔明细" : "展开逐笔明细";
      toggle.setAttribute("aria-expanded", S.signalReviewExpanded ? "true" : "false");
    }
    const r = S.signalReview;
    if (!r) {
      if (meta) meta.textContent = S.signalReviewBusy ? "正在核对…" : (S.signalReviewError ? "读取失败" : "正在读取已记录信号…");
      root.innerHTML = S.signalReviewError
        ? `<div class="signal-review-empty">前瞻核对暂时不可用：${esc(S.signalReviewError)}。这不影响行情与策略库。<button type="button" class="btn btn-outline btn-small" data-signal-review-retry>重试</button></div>`
        : `<div class="lab-loading">正在核对信号与后续日K…</div>`;
      return;
    }
    const hsEarly = r.high_score || {};
    const legacyEarly = (r.legacy && r.legacy.available !== false) ? r.legacy : null;
    if (r.available === false && !hsEarly.available && !legacyEarly) {
      if (meta) meta.textContent = "暂无已记录信号";
      root.innerHTML = `<div class="signal-review-empty">${esc(r.reason || "暂无已记录的系统试错候选信号。")}<br><span>下一次收盘/刷新后系统会自动写入信号，并持续核对真实后续表现。</span></div>`;
      return;
    }
    const hasOwn = r.available !== false;
    const cov = r.coverage || {}, sm = r.summary || {};
    const t1 = sm.t1 || {}, t2 = sm.t2 || {}, t2n10 = sm.t2_net_10w || {}, t2n1 = sm.t2_net_1w || {}, plan = sm.t1_within_plan_range || {};
    if (toggle) toggle.hidden = !hasOwn;
    if (meta) meta.textContent = hasOwn
      ? `当前账号已核对 ${cov.evaluated_t1 ?? 0} 笔 · 待下一交易日 ${cov.pending ?? 0} 笔 · 数据截至 ${r.as_of || "—"}`
      : `当前账号专属记录 0 笔 · 高分池已核对 ${hsEarly.coverage?.evaluated_t1 ?? 0} 只 · 数据截至 ${r.as_of || hsEarly.as_of || "—"}`;
    const pct = (v) => (num(v) === null ? "—" : fmtSignedPct(v, 2));
    const toneCls = (v) => (num(v) === null || num(v) === 0 ? "" : (num(v) > 0 ? "up-text" : "down-text"));
    const insufficient = !hasOwn || sm.tone === "insufficient_sample";
    const byDay = (r.by_entry_date || []).map((d) => `<span class="sr-day"><b>入场 ${esc(d.entry_date || "—")}</b> · ${d.n || 0} 笔 · 入场日开→收 <i class="${toneCls(d.avg_pct)}">${pct(d.avg_pct)}</i> · 可实现2日净(10万) <i class="${toneCls(d.t2_net_10w?.avg_pct)}">${pct(d.t2_net_10w?.avg_pct)}</i> · 胜率 ${d.win_rate_pct == null ? "—" : fmtNum(d.win_rate_pct, 1) + "%"} · 最差 ${pct(d.worst_pct)}${d.gap_skipped ? ` · 纪律剔除 ${d.gap_skipped}` : ""}</span>`).join("");
    const rows = (r.rows || []).slice(0, 48).map((x) => {
      const status = signalReviewStatusLabel(x);
      const stCls = x.status === "done" && x.disciplined ? "ok" : (x.status === "done" ? "skip" : "pending");
      const rangeTxt = x.in_plan_range === true ? "区间内" : (x.in_plan_range === false ? "区间外" : "—");
      return `<tr>
        <td>${esc(x.entry_date || "—")}<small>${esc(String(x.signal_at || "").slice(5, 16).replace("T", " "))} 信号</small></td>
        <td class="name">${esc(x.name || "—")}<small>${esc(x.code || x.symbol || "")}</small></td>
        <td class="num">${fmtNum(x.score, 1)}</td>
        <td class="num ${toneCls(x.gap_pct)}">${x.gap_pct == null ? "—" : pct(x.gap_pct)}</td>
        <td class="num ${toneCls(x.t1_pct)}">${pct(x.t1_pct)}</td>
        <td class="num ${toneCls(x.t2_pct)}">${pct(x.t2_pct)}</td>
        <td>${rangeTxt}</td>
        <td><span class="sr-status ${stCls}">${esc(status)}</span></td>
      </tr>`;
    }).join("");
    const detail = S.signalReviewExpanded ? `<div class="sr-detail">
        <div class="lab-table-wrap"><table class="lab-table sr-table">
          <thead><tr><th>入场日 / 信号时间</th><th>股票</th><th class="num">综合分</th><th class="num">开盘缺口</th><th class="num">入场日开→收（不可卖）</th><th class="num">2日开→次日收（可实现毛）</th><th>计划区间</th><th>核对状态</th></tr></thead>
          <tbody>${rows || `<tr><td colspan="8" class="lab-empty">暂无信号明细。</td></tr>`}</tbody>
        </table></div>
        <p class="sr-footnote">“计划区间”仅对照该信号保存的入场区间；主统计按 T+1 开盘可买、高开≤5% 且非涨停开盘计算，不要求开盘落在区间内。A股 T+1 下入场日开→收不可当日卖出，最早可实现为第2日收盘；净收益按约0.30%/0.60%往返成本估算。待核对信号会随每日收盘自动补上结果。最多展示最近 48 笔，完整数据可在 API 查看。</p>
      </div>` : "";
    const hs = r.high_score || {};
    let highScoreHtml = "";
    if (hs.available) {
      const hcov = hs.coverage || {}, hsm = hs.summary || {};
      const ht1 = hsm.t1 || {}, ht2 = hsm.t2 || {}, ht2n10 = hsm.t2_net_10w || {}, ht2n1 = hsm.t2_net_1w || {}, htop5 = hsm.top5_score || {}, htop5r = hsm.top5 || {}, hexec = hsm.execution_ok || {}, hex5 = hsm.exec_top5 || {}, hex5t2n10 = hsm.execution_ok_t2_net_10w || {};
      const execPct = (hcov.evaluated_t1 ?? 0) > 0 ? Math.round((hcov.execution_ok_events ?? 0) / hcov.evaluated_t1 * 100) : 0;
      const hsDay = (hs.by_entry_date || []).filter((d) => d.status === "settled" ? d.n > 0 : d.status === "partial").map((d) => {
        if (d.status === "partial") {
          return `<span class="sr-day sr-day-partial"><b>入场 ${esc(d.entry_date || "—")}</b> · <i>数据不完整 ${d.raw_n ?? 0}/${d.all_rows ?? 0} 只，已从统计剔除</i> · 待补齐后自动重算</span>`;
        }
        return `<span class="sr-day"><b>入场 ${esc(d.entry_date || "—")}</b> · ${d.n} 只${d.execution_ok_n != null ? `（可执行 ${d.execution_ok_n}）` : ""} · 2日净(10万) <i class="${toneCls(d.t2_net_10w?.avg_pct)}">${pct(d.t2_net_10w?.avg_pct)}</i> · 可执行Top5 <i class="${toneCls(d.exec_top5_avg_pct)}">${pct(d.exec_top5_avg_pct)}</i> · 原始综合分Top5 <i class="${toneCls(d.top5_score_avg_pct)}">${pct(d.top5_score_avg_pct)}</i> · 胜率 ${d.win_rate_pct == null ? "—" : fmtNum(d.win_rate_pct, 1) + "%"} · 最差 ${pct(d.worst_pct)}</span>`;
      }).join("");
      const ics = Object.entries(hsm.rank_ic_by_day || {}).map(([d, v]) => `${String(d).slice(5)} ${num(v) == null ? "—" : (num(v) >= 0 ? "+" : "") + fmtNum(v, 3)}`).join(" · ");
      const partialDays = Array.isArray(hcov.partial_entry_days) ? hcov.partial_entry_days : [];
      highScoreHtml = `<div class="sr-highscore">
        <div class="sr-subhead"><div><h4>高分池 · 每日前60（最后快照）</h4><p>这栏专门回答“高分股是否更会涨”：高分池是研究质量排名，不是涨幅保证。原始综合分Top5可能含不可执行/风险扣分偏高的标的；可执行子集按 execution_ok 过滤，可执行Top5按 action_score 排名。数据不完整的入场日不计入统计。</p></div><span class="sr-submeta">已评估 ${hcov.evaluated_t1 ?? 0} 只 · 可执行 ${hcov.execution_ok_events ?? 0} 只（${execPct}%）· ${hcov.entry_days ?? 0} 个完整入场日 · 待核对/补齐 ${hcov.pending ?? 0} 只${partialDays.length ? ` · 不完整 ${partialDays.length} 日` : ""}</span></div>
        <div class="sr-kpis">
          <div class="sr-kpi"><small>最早可实现：T+1开→T+2收（毛）</small><strong class="${toneCls(ht2.avg_pct)}">${pct(ht2.avg_pct)}</strong><span>10万净 ${pct(ht2n10.avg_pct)} · 1万净 ${pct(ht2n1.avg_pct)} · n=${ht2.n ?? 0} · 最差 ${pct(ht2.worst_pct)}</span></div>
          <div class="sr-kpi"><small>可执行高分池 · 入场日开→收</small><strong class="${toneCls(hexec.avg_pct)}">${pct(hexec.avg_pct)}</strong><span>execution_ok 子集 · 胜率 ${hexec.win_rate_pct == null ? "—" : fmtNum(hexec.win_rate_pct, 1) + "%"} · n=${hexec.n ?? 0}${hex5t2n10.n ? ` · 可实现2日净(10万) ${pct(hex5t2n10.avg_pct)}` : ""}</span></div>
          <div class="sr-kpi"><small>可执行Top5（action_score）</small><strong class="${toneCls(hex5.avg_pct)}">${pct(hex5.avg_pct)}</strong><span>原始综合分Top5 ${pct(htop5.avg_pct)} · 可执行Top5胜率 ${hex5.win_rate_pct == null ? "—" : fmtNum(hex5.win_rate_pct, 1) + "%"} · n=${hex5.n ?? 0}</span></div>
          <div class="sr-kpi"><small>Rank IC（原始综合分 vs 入场日）</small><strong>${hsm.rank_ic_mean == null ? "—" : (hsm.rank_ic_mean >= 0 ? "+" : "") + fmtNum(hsm.rank_ic_mean, 3)}</strong><span>可执行子集 ${hsm.exec_rank_ic_mean == null ? "—" : (hsm.exec_rank_ic_mean >= 0 ? "+" : "") + fmtNum(hsm.exec_rank_ic_mean, 3)} · ${esc(ics || "样本不足")}</span></div>
        </div>
        ${hsDay ? `<div class="sr-byday">${hsDay}</div>` : ""}
        <div class="sr-verdict ${hsm.tone === "accumulating" ? "accumulating" : "insufficient"}"><strong>高分 ≠ 必涨</strong><span>${esc(hsm.verdict || "")}</span></div>
        <p class="sr-footnote">${esc(hs.method || "")} ${esc(hs.cost_note || "")} ${esc(hs.disclaimer || "")}</p>
      </div>`;
    } else if (hs.reason) {
      highScoreHtml = `<div class="sr-highscore"><div class="sr-subhead"><div><h4>高分池 · 每日前60</h4></div></div><div class="signal-review-empty">${esc(hs.reason)}</div></div>`;
    }
    let legacyHtml = "";
    if (legacyEarly) {
      const lsm = legacyEarly.summary || {}, lcov = legacyEarly.coverage || {}, lt1 = lsm.t1 || {}, lt2 = lsm.t2 || {};
      legacyHtml = `<div class="sr-legacy">
        <div class="sr-subhead"><div><h4>旧版历史记录 · 多用户混合口径</h4><p>修复前 signals 没有保存用户/资金信息；以下数字混有不同本金账户的名单，<b>不计入你的专属统计</b>，仅作历史参考。</p></div><span class="sr-submeta">${lcov.evaluated_t1 ?? 0} 笔 · ${lcov.evaluable_entry_days ?? 0} 个入场日</span></div>
        <div class="sr-kpis">
          <div class="sr-kpi"><small>旧记录 T+1 开→收</small><strong class="${toneCls(lt1.avg_pct)}">${pct(lt1.avg_pct)}</strong><span>胜率 ${lt1.win_rate_pct == null ? "—" : fmtNum(lt1.win_rate_pct, 1) + "%"} · n=${lt1.n ?? 0} · 最差 ${pct(lt1.worst_pct)}</span></div>
          <div class="sr-kpi"><small>旧记录 2日</small><strong class="${toneCls(lt2.avg_pct)}">${pct(lt2.avg_pct)}</strong><span>胜率 ${lt2.win_rate_pct == null ? "—" : fmtNum(lt2.win_rate_pct, 1) + "%"} · n=${lt2.n ?? 0} · 最差 ${pct(lt2.worst_pct)}</span></div>
          <div class="sr-kpi"><small>旧记录待核对</small><strong>${lcov.pending ?? 0} <em>笔</em></strong><span>${lcov.unique_events ?? 0} 笔独立信号</span></div>
          <div class="sr-kpi"><small>口径</small><strong>混合</strong><span>可能包含10万元账户名单</span></div>
        </div>
        <p class="sr-footnote">这些旧记录不用于当前账号的专属统计；例如修复前12-28深夜的最终名单是10万元口径、计划金额合计超过1万元。修复后系统按当前账号的资金/仓位/风险设置写入并核对。</p>
      </div>`;
    }
    const planSection = hasOwn
      ? `<div class="sr-verdict ${insufficient ? "insufficient" : "accumulating"}"><strong>${insufficient ? "样本不足 · 仅供持续核对" : "样本积累中 · 非有效性结论"}</strong><span>${esc(sm.verdict || "")}</span></div>
        <div class="sr-kpis">
          <div class="sr-kpi"><small>最早可实现：T+1开→T+2收（2日）</small><strong class="${toneCls(t2.avg_pct)}">${pct(t2.avg_pct)}</strong><span>毛 · 10万净 ${pct(t2n10.avg_pct)} · 1万净 ${pct(t2n1.avg_pct)} · 胜率 ${t2.win_rate_pct == null ? "—" : fmtNum(t2.win_rate_pct, 1) + "%"} · n=${t2.n ?? 0}</span></div>
          <div class="sr-kpi"><small>入场日开→收（T+1不可当日卖）</small><strong class="${toneCls(t1.avg_pct)}">${pct(t1.avg_pct)}</strong><span>高开≤5%纪律子集 · 胜率 ${t1.win_rate_pct == null ? "—" : fmtNum(t1.win_rate_pct, 1) + "%"} · n=${t1.n ?? 0} · 最差 ${pct(t1.worst_pct)}</span></div>
          <div class="sr-kpi"><small>计划区间内（参考）</small><strong class="${toneCls(plan.avg_pct)}">${pct(plan.avg_pct)}</strong><span>胜率 ${plan.win_rate_pct == null ? "—" : fmtNum(plan.win_rate_pct, 1) + "%"} · n=${plan.n ?? 0}${sm.gap_skipped ? ` · 纪律剔除 ${sm.gap_skipped}` : ""}</span></div>
          <div class="sr-kpi"><small>待核对 / 样本覆盖</small><strong>${cov.pending ?? 0} <em>笔</em></strong><span>${cov.evaluable_entry_days ?? 0} 个可评估入场日 · ${cov.unique_events ?? 0} 笔独立信号</span></div>
        </div>
        ${byDay ? `<div class="sr-byday">${byDay}</div>` : ""}
        <p class="sr-method"><b>口径：</b>${esc(r.method || "")} <b>成本：</b>${esc(r.cost_note || "")}</p>`
      : `<div class="sr-verdict insufficient"><strong>当前账号 · 暂无专属记录</strong><span>${esc(r.reason || "下一次收盘/刷新后系统会按当前账号的资金与仓位设置写入候选，并在下一交易日核对。")}</span></div>`;
    root.innerHTML = `${planSection}
      ${highScoreHtml}
      ${legacyHtml}
      ${hasOwn ? detail : ""}
      <p class="sr-disclaimer">${esc(r.disclaimer || "")}</p>`;
  }
  async function loadSignalReview(force = false) {
    if (S.signalReviewBusy) return;
    if (S.signalReviewLoaded && !force) return;
    S.signalReviewBusy = true;
    S.signalReviewError = "";
    if (!S.signalReview) renderSignalReview();
    try {
      const r = await api("/api/signals/review");
      S.signalReview = r;
      S.signalReviewLoaded = true;
    } catch (error) {
      S.signalReviewError = error.message || String(error);
    } finally {
      S.signalReviewBusy = false;
      renderSignalReview();
    }
  }
  async function refreshSignalReview() {
    if (!isAdmin()) { toast("需要管理员权限：刷新日K核对仅供管理员操作。", "error", 4200); return; }
    if (S.signalReviewBusy) return;
    S.signalReviewBusy = true;
    S.signalReviewError = "";
    renderSignalReview();
    try {
      const res = await api("/api/signals/review/refresh", { method: "POST", body: "{}" });
      if (res.review) { S.signalReview = res.review; S.signalReviewLoaded = true; }
      toast(res.message || "信号核对已刷新。", "success", 4600);
    } catch (error) {
      toast(`刷新信号核对失败：${error.message}`, "error", 5200);
    } finally {
      S.signalReviewBusy = false;
      renderSignalReview();
    }
  }
  function updateClock() {
    const now = new Date();
    $("marketClock").textContent = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(now);
  }

  // ------------------------- factor table helpers -------------------------
  function factorStack(factors) {
    return `<span class="factor-stack">${FACTORS.map(([k, label, cls]) => {
      const v = factors ? num(factors[k]) : null;
      if (v === null) return `<i class="empty" title="${label}：无评分"></i>`;
      const h = Math.max(3, Math.round((Math.max(0, Math.min(100, v)) / 100) * 18));
      return `<i class="${cls}" style="height:${h}px" title="${label} ${v.toFixed(1)} / 100"></i>`;
    }).join("")}</span>`;
  }
  function chipHtml(label, cls, title = "") {
    return `<span class="signal-chip ${cls}"${title ? ` title="${esc(title)}"` : ""}>${esc(label)}</span>`;
  }
  function statusChipForAdv(item) {
    const [label, cls] = STATUS_LABEL[item.strategy_status] || ["观察", "sig-watch"];
    return chipHtml(label, cls, (item.block_reasons || []).join("；"));
  }
  function statusChipForUniverse(item) {
    if (item.asset_class === "fund") {
      if (item.final_score !== null && item.final_score !== undefined) return chipHtml("基金模型 · 关注", "sig-qualified");
      if (item.eligible) return chipHtml("基金因子池", "sig-eligible");
      return chipHtml(item.reason || "基金未入池", "sig-filtered");
    }
    if (item.execution_ok && item.final_score !== null) return chipHtml("通过执行门槛", "sig-qualified");
    if (item.eligible && item.final_score !== null) return chipHtml("高分观察 · 等确认", "sig-watch");
    if (item.eligible) return chipHtml("因子入池", "sig-eligible");
    return chipHtml(item.reason || "未入池", "sig-filtered");
  }
  function gradeBadgeHtml(grade, cls = "mini-grade", label = "研究质量评级") {
    const g = String(grade || "").trim().toUpperCase();
    if (!["S", "A", "B", "C"].includes(g)) return "";
    const tip = `${label} ${g}：按执行分分档，只是研究质量/纪律排序，不是上涨概率或买入评级`;
    return `<span class="${cls} g-${g}" title="${esc(tip)}" aria-label="${esc(label)} ${g}">${g}</span>`;
  }
  function advScoreExecHtml(item) {
    const action = num(item?.action_score), over = num(item?.overheat_penalty);
    if (action === null && over === null) return "";
    const parts = [];
    if (action !== null) parts.push(`执行 ${action.toFixed(1)}`);
    if (over !== null) parts.push(`风险扣 ${over.toFixed(1)}`);
    return parts.length ? `<span class="score-exec">${esc(parts.join(" · "))}</span>` : "";
  }
  function advRiskCellHtml(item, max = 2) {
    return advRiskChipsHtml(item, max);
  }
  function baseNameHtml(item) {
    const tone = ["", "b-board-创业板", "b-board-科创板", "b-board-北交所"][({ 主板: 0, 创业板: 1, 科创板: 2, 北交所: 3 }[item.board] ?? 0)];
    return `<div class="stock-cell"><span class="stock-badge ${tone}">${esc((item.name || "?").slice(0, 1))}</span><span class="stock-lines"><strong>${esc(item.name)}</strong><small>${esc(item.code)}<span class="board-chip">${esc(item.board)}</span></small></span></div>`;
  }
  function tableRowHtml(item, rank, origin) {
    const adv = origin === "advanced";
    const fund = item.asset_class === "fund";
    const raw = (adv || fund) ? (item.raw || {}) : (item.raw && Object.keys(item.raw).length ? item.raw : item);
    const factors = item.factors || {};
    const score = fund ? num(item.final_score ?? item.quant_score) : (adv ? num(item.final_score) : num(item.quant_score));
    const cls = pctClass(item.change_pct);
    const flow = num(raw.main_net_wan ?? item.main_net_wan);
    const flowCls = pctClass(flow);
    let total;
    if (fund) {
      const fundModel = num(item.final_score) !== null;
      total = `<span class="score-main"><strong>${score === null ? "—" : score.toFixed(1)}</strong>${gradeBadgeHtml(item.signal_grade)}</span><span class="score-sub" title="${fundModel ? `基金五因子 ${fmtNum(item.quant_score, 1)} · 技术 ${fmtNum(item.technical_score, 1)} · 盘口主动买卖 ${fmtNum(item.order_flow_score, 1)} · 成本热力 ${fmtNum(item.chip_score, 1)}；不含PE/PB、个股主力四档与新闻` : "基金量化分；尚未进入模型精选20"}">${fundModel ? `基${fmtNum(item.quant_score, 1)} 技${fmtNum(item.technical_score, 1)} 盘${fmtNum(item.order_flow_score, 1)} 本${fmtNum(item.chip_score, 1)}` : `量化分 ${fmtNum(item.quant_score, 1)} · 基金因子`}</span>`;
    } else if (adv) {
      total = `<span class="score-main"><strong>${score === null ? "—" : score.toFixed(1)}</strong>${gradeBadgeHtml(item.signal_grade)}</span>${advScoreExecHtml(item)}<span class="score-sub" title="基础六因子 ${fmtNum(item.quant_score, 1)} · 技术/价格行为 ${fmtNum(item.technical_score, 1)} · 订单流 ${fmtNum(item.order_flow_score, 1)} · 大单平均成本/获利 ${fmtNum(item.smart_money_score, 1)} · 筹码成本 ${fmtNum(item.chip_score, 1)} · 公告情绪 ${fmtNum(item.news_score, 1)}">技${fmtNum(item.technical_score, 1)} 流${fmtNum(item.order_flow_score, 1)} 盈${fmtNum(item.smart_money_score, 1)} 情${fmtNum(item.news_score, 1)}</span>`;
    } else {
      total = `<span class="score-main"><strong style="color:${item.eligible ? "#d8b16e" : "#697b91"}">${score === null ? "—" : score.toFixed(1)}</strong></span><span class="score-sub">${item.eligible ? "六因子量化分" : "基础过滤未入池"}</span>`;
    }
    const chip = adv ? statusChipForAdv(item) : statusChipForUniverse(item);
    const rowCls = adv && item.strategy_status === "selected" ? "row-selected" : (adv && !item.execution_ok ? "row-watch" : "");
    const flowCell = fund ? `<div class="flow-cell"><strong class="${(raw.active_buy_ratio ?? 0.5) >= 0.5 ? "up-text" : "down-text"}">${fmtNum((raw.active_buy_ratio ?? 0) * 100, 1)}%</strong><small>主动买盘 · 委比 ${fmtSignedPct((raw.queue_imbalance ?? 0) * 100, 1)}</small></div>` : `<div class="flow-cell"><strong class="${flowCls}">${fmtFlow(flow)}</strong><small>${num(raw.main_net_rate_pct) !== null ? fmtSignedPct(raw.main_net_rate_pct, 2) + " / 额" : "—"}</small></div>`;
    const peCell = fund ? `<span class="num-muted">${fmtNum(raw.size_yi ?? item.size_yi, 1)}</span>` : `<span class="num-muted ${(num(raw.pe_ttm) ?? 0) <= 0 ? "down-text" : ""}">${fmtNum(raw.pe_ttm ?? item.pe_ttm, 1)}</span>`;
    return `<tr class="${rowCls}" data-symbol="${esc(item.symbol)}" tabindex="0" aria-label="打开 ${esc(item.name)} 详情">
      <td><span class="rank-num ${rank <= 3 ? "rank-top" : ""}">${String(rank).padStart(2, "0")}</span></td>
      <td>${baseNameHtml(item)}</td>
      <td class="align-r"><span class="price-main">${fmtNum(item.price, 2)}</span></td>
      <td class="align-r"><span class="chg-pct ${cls}">${fmtSignedPct(item.change_pct, 2)}</span></td>
      <td class="align-r">${total}</td>
      <td>${factorStack(item.eligible || adv || fund ? factors : null)}</td>
      <td class="align-r">${flowCell}</td>
      <td class="align-r"><span class="num-muted">${fmtAmount(raw.turnover_yi ?? item.turnover_yi)}</span></td>
      <td class="align-r"><span class="num-muted">${fmtNum(raw.turnover_rate ?? item.turnover_rate, 2)}%</span></td>
      <td class="align-r"><span class="num-muted">${fmtNum(raw.volume_ratio ?? item.volume_ratio, 2)}</span></td>
      <td class="align-r">${peCell}</td>
      <td>${chip}${adv ? advRiskCellHtml(item, 2) : ""}</td>
    </tr>`;
  }

  function screenerRows(tab) {
    const d = S.data;
    if (tab === "picks") {
      return d.advanced.filter((x) => x.execution_ok).sort((a, b) => (Number(b.selected_for_action) - Number(a.selected_for_action)) || ((num(b.action_score ?? b.final_score) ?? 0) - (num(a.action_score ?? a.final_score) ?? 0)));
    }
    if (tab === "top60") return d.advanced;
    if (tab === "funds") return d.fund_advanced || [];
    if (tab === "universe") return d.universe;
    if (tab === "flow") return d.universe.filter((x) => x.eligible).sort((a, b) => (b.raw?.main_net_wan ?? b.main_net_wan ?? -1e20) - (a.raw?.main_net_wan ?? a.main_net_wan ?? -1e20));
    if (tab === "gainers") return d.universe.filter((x) => x.eligible).sort((a, b) => (b.change_pct || -99) - (a.change_pct || -99));
    return [];
  }
  const SCREENER_MOBILE_SIZE = 10;
  const SCREENER_DEFAULT_LIMIT = 25;
  const SCREENER_SORT_LABELS = { default: "默认排序", score: "执行分/综合分", momentum: "动量因子", trend: "趋势因子", volume: "量价因子", flow: "资金流因子", volatility: "波动适配因子", valuation: "估值弹性因子", change_pct: "涨跌幅", main_net_wan: "主力净流入", turnover_yi: "成交额", turnover_rate: "换手率", volume_ratio: "量比", pe_ttm: "PE(TTM)", price: "最新价" };
  const isMobileScreener = () => window.matchMedia("(max-width: 800px)").matches;
  function screenerSortMeta(item, key, origin) {
    const adv = origin === "advanced";
    const fund = item.asset_class === "fund";
    const raw = (adv || fund) ? (item.raw || {}) : ((item.raw && Object.keys(item.raw).length) ? item.raw : item);
    if (key === "score") return num((adv || fund) ? (adv ? (item.action_score ?? item.final_score) : item.final_score) : item.quant_score);
    if (FACTORS.some(([k]) => k === key)) return num((item.factors || {})[key]);
    if (key === "change_pct") return num(item.change_pct);
    if (key === "price") return num(item.price);
    if (key === "main_net_wan") return num(raw.main_net_wan ?? item.main_net_wan);
    if (key === "turnover_yi") return num(raw.turnover_yi ?? item.turnover_yi);
    if (key === "turnover_rate") return num(raw.turnover_rate ?? item.turnover_rate);
    if (key === "volume_ratio") return num(raw.volume_ratio ?? item.volume_ratio);
    if (key === "pe_ttm") return num(raw.pe_ttm ?? item.pe_ttm);
    return null;
  }
  function screenerCardHtml(item, rank, origin) {
    const adv = origin === "advanced";
    const fund = item.asset_class === "fund";
    const raw = (adv || fund) ? (item.raw || {}) : ((item.raw && Object.keys(item.raw).length) ? item.raw : item);
    const factors = item.factors || {};
    const score = num((adv || fund) ? item.final_score : item.quant_score);
    const cls = pctClass(item.change_pct);
    const flow = num(raw.main_net_wan ?? item.main_net_wan);
    const flowCls = pctClass(flow);
    const chip = adv ? statusChipForAdv(item) : statusChipForUniverse(item);
    const rowCls = adv && item.strategy_status === "selected" ? "row-selected" : (adv && !item.execution_ok ? "row-watch" : "");
    const scoreBlock = fund
      ? `<strong>${score === null ? "—" : score.toFixed(1)}</strong>${gradeBadgeHtml(item.signal_grade)}<small>基金五因子 基${fmtNum(item.quant_score, 1)} · 技${fmtNum(item.technical_score, 1)} · 盘${fmtNum(item.order_flow_score, 1)} · 本${fmtNum(item.chip_score, 1)}</small>`
      : adv
      ? `<strong>${score === null ? "—" : score.toFixed(1)}</strong>${gradeBadgeHtml(item.signal_grade)}${advScoreExecHtml(item)}<small>技术技${fmtNum(item.technical_score, 1)} · 订单流${fmtNum(item.order_flow_score, 1)} · 大单盈利${fmtNum(item.smart_money_score, 1)} · 情绪${fmtNum(item.news_score, 1)}</small>`
      : `<strong style="color:${item.eligible ? "#d8b16e" : "#7b8ea6"}">${score === null ? "—" : score.toFixed(1)}</strong><small>${item.eligible ? "六因子量化分" : esc(item.reason || "基础过滤未入池")}</small>`;
    const showFactors = adv || fund || item.eligible;
    const factorHtml = showFactors
      ? `<div class="sc-factors" aria-label="六因子得分">${FACTORS.map(([k, label, fcls]) => { const v = num(factors[k]); const w = v === null ? 0 : Math.max(0, Math.min(100, v)); return `<div class="sc-factor"><span class="scf-label">${esc(label)}</span><span class="scf-bar"><i class="${fcls}" style="width:${w}%"></i></span><b>${v === null ? "—" : v.toFixed(1)}</b></div>`; }).join("")}</div>`
      : "";
    const flowMain = fund ? `${fmtNum((raw.active_buy_ratio ?? 0) * 100, 1)}%` : fmtFlow(flow);
    const flowSub = fund ? `委比 ${fmtSignedPct((raw.queue_imbalance ?? 0) * 100, 1)}` : (num(raw.main_net_rate_pct) !== null ? `净占比 ${fmtSignedPct(raw.main_net_rate_pct, 2)}` : "净占比 —");
    const pe = num(raw.pe_ttm ?? item.pe_ttm);
    return `<div class="screener-card ${rowCls}" data-open-symbol="${esc(item.symbol)}" role="button" tabindex="0" aria-label="打开 ${esc(item.name)} 详情">
      <div class="sc-top"><span class="rank-num ${rank <= 3 ? "rank-top" : ""}">${String(rank).padStart(2, "0")}</span><div class="sc-name">${baseNameHtml(item)}</div><div class="sc-quote"><strong class="price-main">${fmtNum(item.price, 2)}</strong><span class="chg-pct ${cls}">${fmtSignedPct(item.change_pct, 2)}</span></div></div>
      <div class="sc-score-row"><div class="sc-score">${scoreBlock}</div><div class="sc-chip">${chip}</div></div>
      ${adv ? `<div class="sc-risk-row">${advRiskChipsHtml(item, 2)}</div>` : ""}
      ${factorHtml}
      <div class="sc-metrics">
        <div><small>${fund ? "主动买盘 / 委比" : "主力净流入 / 净占比"}</small><strong class="${fund ? ((raw.active_buy_ratio ?? 0.5) >= 0.5 ? "up-text" : "down-text") : flowCls}">${flowMain}</strong><span>${flowSub}</span></div>
        <div><small>成交额</small><strong>${fmtAmount(raw.turnover_yi ?? item.turnover_yi)}</strong></div>
        <div><small>换手率</small><strong>${fmtNum(raw.turnover_rate ?? item.turnover_rate, 2)}%</strong></div>
        <div><small>量比</small><strong>${fmtNum(raw.volume_ratio ?? item.volume_ratio, 2)}</strong></div>
        <div><small>PE(TTM)</small><strong class="${(pe ?? 0) <= 0 ? "down-text" : ""}">${fmtNum(pe, 1)}</strong></div>
        ${adv ? `<div><small>入选 / 执行门槛</small><strong>${item.selected_for_action ? "已入计划" : "未入计划"} · ${item.execution_ok ? "可执行" : "观察"}</strong></div>` : fund ? `<div><small>盘口主动 / 成本热力</small><strong>${fmtNum(item.order_flow_score, 1)} / ${fmtNum(item.chip_score, 1)}</strong></div>` : `<div><small>区间涨幅</small><strong>${fmtSignedPct(raw.zdf_d5 ?? null, 1)} / 5日</strong></div>`}
      </div>
      ${adv && item.reason ? `<div class="sc-reason">${esc(item.reason)}</div>` : ""}
    </div>`;
  }
  function renderScreener() {
    const d = S.data;
    const tab = S.screenerTab;
    if (d?.meta?.universe_omitted && !(d.universe || []).length && ["universe", "flow", "gainers"].includes(tab)) {
      if (!S.universeLoading) loadUniverse();
      $("tabUniverseCount").textContent = "…";
      $("screenerSub").textContent = "正在后台载入全市场股票池（精简包约1.6MB，仅首次打开需要）…";
      if ($("screenerBody")) $("screenerBody").innerHTML = `<tr class="table-empty-row"><td colspan="12">正在后台载入全市场股票池，请稍候…</td></tr>`;
      if ($("screenerCards")) $("screenerCards").innerHTML = `<div class="sc-empty">正在后台载入全市场股票池…</div>`;
      return;
    }
    const baseRows = screenerRows(tab);
    const origin = tab === "picks" || tab === "top60" ? "advanced" : tab === "funds" ? "fund" : "universe";
    const mobile = isMobileScreener();
    const q = String(S.screenerQuery || "").trim().toLowerCase();
    let rowsAll = q ? baseRows.filter((x) => [x.name, x.code, x.symbol].some((v) => String(v || "").toLowerCase().includes(q))) : baseRows.slice();
    if (S.screenerSortKey !== "default") {
      const dir = S.screenerSortDir === "asc" ? 1 : -1;
      rowsAll.sort((a, b) => {
        const va = screenerSortMeta(a, S.screenerSortKey, origin), vb = screenerSortMeta(b, S.screenerSortKey, origin);
        if (va === null && vb === null) return 0;
        if (va === null) return 1;
        if (vb === null) return -1;
        return (va - vb) * dir;
      });
    }
    const total = rowsAll.length;
    const pageCount = Math.max(1, Math.ceil(total / SCREENER_MOBILE_SIZE));
    S.screenerPage = Math.min(Math.max(1, S.screenerPage || 1), pageCount);
    const page = S.screenerPage;
    const rows = mobile ? rowsAll.slice((page - 1) * SCREENER_MOBILE_SIZE, page * SCREENER_MOBILE_SIZE) : rowsAll.slice(0, S.screenerLimit);
    $("tabPicksCount").textContent = d.advanced.filter((x) => x.execution_ok).length;
    $("tabTopCount").textContent = d.advanced.length;
    const universeCount = d.universe.length || ((Number(d.meta?.stock_count) || 0) + (Number(d.meta?.fund_count) || 0));
    $("tabUniverseCount").textContent = universeCount.toLocaleString();
    $("tabFundsCount").textContent = (d.fund_advanced || []).length;
    $$("#screenerTabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    $("screenerSub").textContent = `沪深A股 ${d.meta.stock_count.toLocaleString()} + 场内基金 ${d.meta.fund_count.toLocaleString()} → A股深研 ${d.meta.technical_shortlist} / 基金精选 ${d.meta.fund_shortlist} → A股可执行 ${d.summary.selected_count}`;
    const tableWrap = $("screenerTableWrap"), cards = $("screenerCards"), pager = $("screenerPager"), more = $("screenerMoreBtn");
    if (tableWrap) tableWrap.hidden = mobile;
    if (cards) cards.hidden = !mobile;
    if (tableWrap) {
      if (!rows.length) $("screenerBody").innerHTML = `<tr class="table-empty-row"><td colspan="12">${q ? `没有匹配“${esc(q)}”的标的；可清空搜索或切换榜单。` : "当前筛选条件下没有标的。试试切换“高分观察”或“全市场”。"}</td></tr>`;
      else $("screenerBody").innerHTML = rows.map((row, i) => tableRowHtml(row, (origin === "advanced" && tab !== "picks" && S.screenerSortKey === "default" && !q) ? (row.final_rank || i + 1) : i + 1, origin)).join("");
    }
    if (cards) {
      if (!rows.length) cards.innerHTML = `<div class="sc-empty">${q ? `没有匹配“${esc(q)}”的标的；可清空搜索或切换榜单。` : "当前筛选条件下没有标的。"}</div>`;
      else cards.innerHTML = rows.map((row, i) => screenerCardHtml(row, (page - 1) * SCREENER_MOBILE_SIZE + i + 1, origin)).join("");
    }
    if (more) more.hidden = mobile || rows.length >= rowsAll.length;
    if (pager) pager.hidden = !mobile;
    if ($("screenerPageInfo")) $("screenerPageInfo").textContent = `${page} / ${pageCount}`;
    if ($("screenerPrevBtn")) $("screenerPrevBtn").disabled = page <= 1;
    if ($("screenerNextBtn")) $("screenerNextBtn").disabled = page >= pageCount;
    const sortLabel = S.screenerSortKey === "default" ? "" : ` · 按${SCREENER_SORT_LABELS[S.screenerSortKey]}${S.screenerSortDir === "asc" ? "升序" : "降序"}`;
    const desc = {
      picks: "通过全部执行门槛（质量/资金/技术/估值弹性），按入选优先、执行分（综合−风险扣分）降序；短线急涨/高位筹码结构风险标的执行分被扣减",
      top60: "量化初筛前60名，含高分但风险扣分偏高/亏损/资金流不合格的观察标的",
      funds: "场内ETF/LOF/REITs独立模型：五因子+技术+盘口+成本热力；不含PE/PB、个股四档与个股新闻，不混入A股计划",
      universe: "沪深A股 + 场内基金全量；未入池标的列出基础过滤原因",
      flow: "可交易池内按当日主力净流入额降序",
      gainers: "可交易池内按当日涨幅降序（已排除涨跌停）",
    }[tab];
    $("screenerFoot").textContent = mobile
      ? `共 ${total} 只 · 第 ${page}/${pageCount} 页 · 每页 ${SCREENER_MOBILE_SIZE} 条${q ? ` · 搜索“${q}”` : ""}${sortLabel}`
      : `显示 ${rows.length} / ${rowsAll.length} 只${q ? ` · 搜索“${q}”` : ""}${sortLabel} · ${desc}`;
    const dirBtn = $("screenerSortDir");
    if (dirBtn) { dirBtn.textContent = S.screenerSortDir === "asc" ? "升序 ↑" : "降序 ↓"; dirBtn.disabled = S.screenerSortKey === "default"; }
    const clearBtn = $("screenerSearchClear");
    if (clearBtn) clearBtn.hidden = !S.screenerQuery;
  }

  // ------------------------- AI strategy -------------------------
  function aiMessageHtml(m, full) {
    if (m.role === "user") return `<div class="ai-msg user"><div class="ai-msg-label">你 · 追问</div><div class="ai-bubble">${esc(m.content)}</div></div>`;
    const kind = m.kind || "followup";
    const cls = kind === "briefing" ? "briefing" : (kind === "error" || kind === "followup_error" ? "followup error" : "followup");
    const meta = m.meta || {};
    if (kind === "error" || kind === "followup_error") return `<div class="ai-msg assistant ${cls}"><div class="ai-msg-label">AI策略中枢 · 连接中断</div><div class="ai-bubble">${esc(m.content)}</div></div>`;
    const mdCls = full ? "ai-full-scroll" : "ai-scroll";
    const metaBits = [];
    if (kind !== "briefing" && meta.model_display) metaBits.push(esc(meta.model_display));
    if (meta.elapsed_seconds) metaBits.push(`用时 ${fmtNum(meta.elapsed_seconds, 1)}s`);
    if (meta.usage && (meta.usage.output_tokens || meta.usage.input_tokens)) metaBits.push(`输入 ${meta.usage.input_tokens ?? "—"} · 输出 ${meta.usage.output_tokens ?? "—"} tokens`);
    if (kind === "briefing" && m.created_at) metaBits.push(`生成 ${esc(fmtDateTimeOnly(m.created_at))}`);
    return `<div class="ai-msg assistant ${cls}"><div class="ai-msg-label">${kind === "briefing" ? "AI策略中枢 · 今日作战报告" : "AI策略中枢 · 追问回复"}</div><div class="ai-md ai-markdown ${mdCls}">${mdToHtml(m.content)}</div>${metaBits.length ? `<div class="ai-msg-meta">${metaBits.join(" · ")}</div>` : ""}</div>`;
  }
  function aiThreadHtml(full) {
    const llm = S.data?.llm || {};
    if (S.aiBusy) return `<div class="ai-loading"><span>正在结合最新数据重新生成今日作战报告…</span><i></i><i></i><i></i><i></i><i></i></div>`;
    if (!S.messages.length) {
      const cur = S.conversations.find((c) => c.id === S.conversationId);
      if (cur && (Number(cur.message_count || 0) === 0 || String(cur.title || "").startsWith("新对话"))) {
        return `<div class="ai-empty ai-new-empty"><span class="orb-placeholder"></span><strong>新对话已创建</strong><span>直接输入问题开始，AI会基于当前全市场快照、因子、资金流与作战计划回答。也可以点下方快捷问题，或点“重新生成今日策略”生成一份完整作战会议（会另存为新对话，不覆盖当前聊天）。</span></div>`;
      }
      if (S.data?.ai?.analysis) return aiMessageHtml({ role: "assistant", kind: "briefing", content: S.data.ai.analysis, created_at: S.data.ai.created_at, meta: {} }, full);
      return `<div class="ai-empty"><span class="orb-placeholder"></span><span>${llm.connected ? "点击下方按钮生成今日作战策略，然后可以就任意结论连续追问。" : (isAdmin() ? "内置模型尚未连接，请在模型设置中配置。" : "内置模型尚未连接，请联系管理员配置模型。")}</span></div>`;
    }
    let html = S.messages.map((m) => aiMessageHtml(m, full)).join("");
    if (S.aiStreaming) {
      const body = S.aiStreamText ? `<div class="ai-md ai-markdown ai-full-scroll">${mdToHtml(S.aiStreamText)}</div>` : `<div class="ai-thinking"><i></i><i></i><i></i><span>正在读取最新快照、核对数值并组织回答…</span></div>`;
      html += `<div class="ai-msg assistant followup streaming"><div class="ai-msg-label">AI策略中枢 · 正在回复</div>${body}</div>`;
    }
    return html;
  }
  function aiConvListHtml() {
    const convs = S.conversations || [];
    if (!convs.length) return `<div class="ai-conv-empty">还没有保存的对话。点右上角“＋ 新对话”开始。</div>`;
    return convs.map((c) => {
      const active = c.id === S.conversationId, pin = Boolean(c.pinned);
      return `<div class="ai-conv-item ${active ? "active" : ""} ${pin ? "pinned" : ""}" data-conv-id="${esc(c.id)}">
        <button type="button" class="ai-conv-open" data-conv-open="${esc(c.id)}" title="打开此对话">
          <span class="ai-conv-title">${pin ? `<i class="pin-mark">★</i> ` : ""}${esc(c.title || "未命名对话")}</span>
          <small>${esc(c.preview || "暂无消息")}</small>
          <em>${Number(c.message_count || 0)}条消息 · ${esc(fmtDateTime(c.updated_at || c.created_at))}</em>
        </button>
        <div class="ai-conv-actions">
          <button type="button" class="ai-conv-btn ${pin ? "on" : ""}" data-conv-pin="${esc(c.id)}" title="${pin ? "取消保留" : "保留并置顶"}">${pin ? "★ 已保留" : "☆ 保留"}</button>
          <button type="button" class="ai-conv-btn danger" data-conv-del="${esc(c.id)}" title="删除对话">删除</button>
        </div>
      </div>`;
    }).join("");
  }
  function renderAI() {
    const d = S.data; if (!d) return;
    const ai = d.ai;
    const llm = d.llm || {};
    $("llmPillText").textContent = llm.model_display || llm.model || "未配置";
    $("llmPill").querySelector(".status-light").classList.toggle("offline", !llm.connected);
    const stale = Boolean(ai && (S.aiDirty || ai.market_fetched_at !== d.meta.fetched_at));
    const followups = S.messages.filter((m) => m.role === "user").length;
    const badgeText = S.aiBusy ? "研判中…" : S.aiStreaming ? "对话中…" : ai ? (stale ? "需更新" : "已生成") : "待生成";
    const badge = $("aiFullBadge");
    if (badge) { badge.textContent = badgeText; badge.className = `ai-badge${stale && !S.aiBusy && !S.aiStreaming ? " stale" : ""}`; }
    const cur = S.conversations.find((c) => c.id === S.conversationId);
    if ($("aiConvTitle")) {
      const fullTitle = cur?.title || "AI策略中枢";
      $("aiConvTitle").textContent = fullTitle.length > 30 ? fullTitle.slice(0, 30) + "…" : fullTitle;
      $("aiConvTitle").title = fullTitle;
    }
    if ($("aiConvCount")) $("aiConvCount").textContent = S.conversations.length ? `${S.conversations.length} 个` : "";
    if ($("aiConvList")) $("aiConvList").innerHTML = aiConvListHtml();
    const meta = $("aiFullMeta");
    if (meta) {
      if (ai) meta.innerHTML = `<b>${esc(ai.model_display || ai.model || llm.model_display)}</b><span class="sep">/</span>报告 ${esc(fmtDateTimeOnly(ai.created_at))}<span class="sep">/</span>用时 ${fmtNum(ai.elapsed_seconds, 1)}s${followups ? `<span class="sep">/</span><span class="chat-count">本对话追问 ${followups} 轮 · 已记入 SQLite</span>` : ""}`;
      else meta.innerHTML = `<b>${esc(llm.model_display || llm.model || "模型未配置")}</b><span class="sep">/</span>${llm.connected ? "已连接，等待生成今日策略" : "尚未连接模型"}`;
    }
    const area = $("aiFullMarkdown");
    if (area) { area.innerHTML = aiThreadHtml(true); if (S.aiStreaming) area.scrollTop = area.scrollHeight; }
    const dis = S.aiBusy || S.aiStreaming;
    for (const id of ["aiFullRegenerateBtn", "aiFullInput", "aiNewChatBtn"]) { const e = $(id); if (e) e.disabled = dis; }
    $$("#aiFullQuickPrompts button").forEach((b) => { b.disabled = dis; });
    const regen = $("aiFullRegenerateBtn");
    if (regen) regen.innerHTML = S.aiBusy ? `<span>AI 正在研判…</span><small>全市场数据推理中…</small>` : `<span>重新生成今日策略</span><small>最新全市场快照 + 当前策略参数</small>`;
    if ($("aiContextMarket")) $("aiContextMarket").textContent = `${d.breadth.regime_label} · 温度 ${fmtNum(d.breadth.temperature, 1)}/100 · A股${d.meta.stock_count}只 + 基金${d.meta.fund_count}只 · 基金精选${d.meta.fund_shortlist}只`;
    if ($("aiContextModel")) $("aiContextModel").textContent = `${llm.model_display || llm.model || "—"}${llm.connected ? " · 已连接" : " · 未连接"}`;
    if ($("aiContextModelNote")) $("aiContextModelNote").textContent = llm.note || "—";
  }
  function revealActiveConversation() {
    const list = $("aiConvList"); if (!list) return;
    const item = list.querySelector(".ai-conv-item.active"); if (!item) return;
    const lr = list.getBoundingClientRect(), r = item.getBoundingClientRect();
    if (r.left < lr.left) list.scrollLeft -= (lr.left - r.left) + 10;
    else if (r.right > lr.right) list.scrollLeft += (r.right - lr.right) + 10;
  }
  async function loadConversations() {
    try {
      const res = await api("/api/ai/conversations");
      S.conversations = res.conversations || [];
      S.conversationsLoaded = true;
    } catch (error) {
      // During boot, let an expired session bubble up so bootAuth can show the login gate cleanly.
      if (error?.status === 401 && error.code === "login_required" && AUTH_BOOTING) throw error;
      console.warn("loadConversations", error);
    }
  }
  async function loadConversation(id = null) {
    try {
      const target = id || S.conversationId;
      const q = target ? `?conversation_id=${encodeURIComponent(target)}` : "";
      const res = await api("/api/ai/conversation" + q);
      S.conversationId = res.conversation?.id || null;
      S.messages = res.messages || [];
      if (res.latest_report && S.data && !S.data.ai) S.data.ai = res.latest_report;
      S.conversationLoaded = true;
      if (!S.conversationsLoaded || !S.conversations.some((c) => c.id === S.conversationId)) await loadConversations();
      if (S.data && S.view === "ai") renderAI();
    } catch (error) {
      console.warn("loadConversation", error);
      if (id) toast(`对话加载失败：${error.message}`, "error", 4200);
    }
  }
  // V3.9.6: load AI history only when the AI view is opened (never during first paint).
  // Reuses already-loaded state on later visits; keeps the no-blank-conversation rule by
  // only calling /api/ai/conversation when the list is non-empty.
  async function loadAiHome() {
    if (!S.conversationsLoaded) await loadConversations();
    if (S.conversations.length && !S.conversationLoaded) await loadConversation();
  }
  async function selectConversation(id) {
    if (!id) return;
    if (S.aiBusy || S.aiStreaming) { toast("AI正在生成/回复中，请稍候再切换对话。", "info"); return; }
    if (id === S.conversationId && S.conversationLoaded) return;
    S.conversationId = id; S.conversationLoaded = false;
    await loadConversation(id);
    renderAI();
    revealActiveConversation();
  }
  async function newConversation() {
    if (S.aiBusy || S.aiStreaming) { toast("AI正在生成/回复中，请稍候再新建对话。", "info"); return; }
    try {
      const res = await api("/api/ai/conversations", { method: "POST", body: "{}" });
      S.conversations = res.conversations || S.conversations;
      S.conversationId = res.conversation?.id || null;
      S.messages = res.messages || [];
      S.conversationLoaded = true;
      renderAI();
      revealActiveConversation();
      $("aiFullInput")?.focus();
      toast("已新建对话，可开始追问；所有对话独立保存在SQLite。", "success", 3600);
    } catch (error) { toast(`新建对话失败：${error.message}`, "error", 5000); }
  }
  async function togglePinConversation(id) {
    if (S.aiBusy || S.aiStreaming) return;
    const c = S.conversations.find((x) => x.id === id); if (!c) return;
    try {
      const res = await api(`/api/ai/conversations/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ pinned: !c.pinned }) });
      S.conversations = res.conversations || S.conversations;
      renderAI();
      revealActiveConversation();
      toast(c.pinned ? "已取消保留。" : "已保留并置顶该对话。", "success", 2600);
    } catch (error) { toast(`保留对话失败：${error.message}`, "error", 5000); }
  }
  async function deleteConversation(id) {
    if (S.aiBusy || S.aiStreaming) { toast("AI正在生成/回复中，请稍候再删除对话。", "info"); return; }
    const c = S.conversations.find((x) => x.id === id); if (!c) return;
    if (!window.confirm(`确定删除对话「${c.title || "未命名对话"}」吗？\n\n其全部${Number(c.message_count || 0)}条消息将从SQLite永久删除，无法恢复；其他对话不受影响。`)) return;
    try {
      const res = await api(`/api/ai/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
      S.conversations = res.conversations || [];
      if (S.conversationId === id) {
        S.conversationId = null; S.messages = []; S.conversationLoaded = false;
        if (S.conversations.length) await loadConversation(S.conversations[0].id);
        else await newConversation();
      } else { await loadConversations(); renderAI(); }
      revealActiveConversation();
      toast("对话已删除。", "success", 2600);
    } catch (error) { toast(`删除对话失败：${error.message}`, "error", 5000); }
  }
  async function generateAI(question = "") {
    if (S.aiBusy) return;
    if (!S.data?.llm?.connected) {
      if (isAdmin()) { openLlmDialog(); toast("请先连接内置模型。", "info"); }
      else toast("AI 模型尚未连接，请联系管理员配置模型。", "info", 4200);
      return;
    }
    S.aiBusy = true;
    renderAI();
    try {
      const rec = await api("/api/ai/analyze", { method: "POST", body: JSON.stringify({ question }) });
      S.data.ai = rec;
      S.aiDirty = false;
      S.conversationId = null;
      await loadConversation();
      await loadConversations();
      renderAI();
      toast("AI 今日作战策略已生成，并保存为新的“今日作战会议”对话（不覆盖已有聊天）。");
    } catch (error) {
      toast(`AI 生成失败：${error.message}`, "error", 6500);
    } finally {
      S.aiBusy = false;
      if (S.authRevalidatePending) revalidateSession("after-stream");
      renderAI();
    }
  }
  function applyChatEvent(ev, state) {
    if (ev.type === "meta") {
      if (ev.conversation_id) S.conversationId = ev.conversation_id;
    } else if (ev.type === "delta") {
      S.aiStreamText += ev.text || "";
      renderAI();
    } else if (ev.type === "done") {
      state.finished = true;
      if (ev.assistant_message) S.messages.push(ev.assistant_message);
      S.aiStreamText = "";
    } else if (ev.type === "error") {
      state.failed = true;
      const partial = ev.partial ? ev.partial + "\n\n---\n" : "";
      S.messages.push({ role: "assistant", kind: "error", content: partial + "回复中断：" + (ev.message || "模型流式输出失败"), created_at: new Date().toISOString() });
      S.aiStreamText = "";
      toast(`AI 追问失败：${ev.message || "连接中断"}`, "error", 6500);
    }
  }
  async function sendChat(question) {
    const q = String(question || "").trim();
    if (!q || S.aiBusy || S.aiStreaming) return;
    if (!S.data?.llm?.connected) {
      if (isAdmin()) { openLlmDialog(); toast("请先连接内置模型。", "info"); }
      else toast("AI 模型尚未连接，请联系管理员配置模型。", "info", 4200);
      return;
    }
    if (!S.conversationLoaded) await loadConversation();
    if (!S.conversationId) { await newConversation(); if (!S.conversationId) return; }
    S.messages.push({ role: "user", kind: "followup", content: q, created_at: new Date().toISOString() });
    S.aiStreaming = true; S.aiStreamText = ""; const state = { finished: false, failed: false };
    const controller = new AbortController(); S.aiStreamController = controller;
    renderAI();
    { const a = $("aiFullMarkdown"); if (a) a.scrollTop = a.scrollHeight; }
    let gotAny = false;
    try {
      const resp = await fetch(apiUrl("/api/ai/chat"), { method: "POST", headers: authHeaders({ "Content-Type": "application/json" }), body: JSON.stringify({ question: q, conversation_id: S.conversationId }), signal: controller.signal });
      if (!resp.ok) {
        let detail = "";
        let errBody = null;
        try { errBody = await resp.json(); detail = typeof errBody.detail === "string" ? errBody.detail : JSON.stringify(errBody.detail || errBody); } catch (_) { detail = await resp.text().catch(() => ""); }
        if (resp.status === 401 && errBody?.code === "login_required") handleSessionExpired();
        throw new Error(`HTTP ${resp.status}${detail ? " · " + detail.slice(0, 180) : ""}`);
      }
      if (!resp.body) throw new Error("浏览器不支持流式响应");
      const reader = resp.body.getReader(); const decoder = new TextDecoder("utf-8"); let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buffer.indexOf("\n\n")) >= 0) {
          const chunk = buffer.slice(0, idx); buffer = buffer.slice(idx + 2);
          for (const line of chunk.split("\n")) {
            if (!line.startsWith("data:")) continue;
            try { const ev = JSON.parse(line.slice(5).trim()); gotAny = true; applyChatEvent(ev, state); } catch (parseErr) { console.warn("SSE parse", parseErr); }
          }
        }
      }
      if (!state.finished && !state.failed) {
        if (S.aiStreamText.trim()) {
          S.messages.push({ role: "assistant", kind: "followup", content: S.aiStreamText.trim(), created_at: new Date().toISOString(), meta: {} });
          toast("连接提前结束：已保留收到的部分回复，可重试或继续追问。", "info", 5200);
        } else if (!gotAny) {
          throw new Error("服务器未返回任何流式事件");
        } else { throw new Error("流式响应意外中断，未收到完成标记"); }
        S.aiStreamText = "";
      }
    } catch (error) {
      if (error && error.name === "AbortError") {
        if (S.aiStreamText.trim()) S.messages.push({ role: "assistant", kind: "followup", content: S.aiStreamText.trim() + "\n\n（生成已停止）", created_at: new Date().toISOString(), meta: {} });
        S.aiStreamText = "";
      } else if (!state.failed) {
        S.messages.push({ role: "assistant", kind: "error", content: "回复失败：" + (error?.message || String(error)) + "\n\n你的问题已保留，可点击重试。", created_at: new Date().toISOString() });
        S.aiStreamText = "";
        toast(`AI 追问失败：${error?.message || "未知错误"}`, "error", 6500);
      }
    } finally {
      S.aiStreaming = false; S.aiStreamText = ""; S.aiStreamController = null;
      const revalidatingAfterStream = Boolean(S.authRevalidatePending);
      if (revalidatingAfterStream) revalidateSession("after-stream");
      // If a session revalidation is pending (focus during streaming), skip the post-chat conversation
      // refresh: an expired session will be handled by revalidateSession() and show the login gate without
      // an extra 401 warning behind it. A valid session reloads its conversations on the next AI view open.
      if (!revalidatingAfterStream && SESSION_TOKEN && !($("authGate") && !$("authGate").hidden)) {
        try { await loadConversations(); } catch (_) { /* ignore */ }
      }
      renderAI();
      { const a = $("aiFullMarkdown"); if (a) a.scrollTop = a.scrollHeight; }
    }
  }

  // ------------------------- broker-native conditional order workbench -------------------------
  function condLegPlainText(x) {
    return [
      `【${x.name} ${x.code}】${x.rule_label} · ${x.side_label} ${x.shares}股`,
      `触发条件：${x.trigger_text}`,
      `委托价：${fmtNum(x.limit_price, 2)} 元（${x.price_type}）`,
      `券商功能：${x.broker_function}`,
      `有效期：${x.validity}`,
      `怎么填：${x.broker_instruction}`,
      `风控备注：${x.risk_note}`,
    ].join("\n");
  }
  function condLegHtml(x) {
    const statusCls = ["armed", "triggered", "canceled", "expired"].includes(x.status) ? x.status : "";
    let actions = "";
    const copy = `<button type="button" class="cond-action" data-cond-copy="${esc(x.id)}">复制本条</button>`;
    if (x.status === "draft") actions = `<button type="button" class="cond-action primary" data-cond-mark="${esc(x.id)}">标记已在券商设置</button>${copy}`;
    else if (x.status === "armed") actions = `<button type="button" class="cond-action primary" data-cond-trigger="${esc(x.id)}">已触发 / 已成交</button><button type="button" class="cond-action danger" data-cond-cancel="${esc(x.id)}">取消 / 作废</button>${copy}`;
    else actions = `${copy}<button type="button" class="cond-action" data-cond-reset="${esc(x.id)}">${x.status === "triggered" ? "重置为待设置" : "重新设为待设置"}</button>`;
    const armedMeta = [x.broker, x.broker_ref ? "单号 " + x.broker_ref : "", x.note].filter(Boolean).join(" · ");
    return `<div class="cond-leg ${esc(x.side)}" data-cond-leg="${esc(x.id)}">
      <div class="cond-leg-num">${String(x.sort_order).padStart(2, "0")}</div>
      <div class="cond-leg-body">
        <div class="cond-leg-top"><div class="cond-leg-title"><strong>${esc(x.rule_label)}</strong><span class="cond-side-chip ${esc(x.side)}">${esc(x.side_label)}</span><span class="cond-fn">券商功能：${esc(x.broker_function)}</span></div><span class="cond-status ${statusCls}">${esc(x.status_label || x.status)}</span></div>
        <div class="cond-trigger-line"><span>触发条件</span><strong>${esc(x.trigger_text)}</strong><em>有效期：${esc(x.validity)}</em></div>
        <div class="cond-fields"><div class="cond-field">委托价 <b>${fmtNum(x.limit_price, 2)} 元</b></div><div class="cond-field">数量 <b>${Number(x.shares).toLocaleString()} 股</b></div><div class="cond-field">价格类型 <b>${esc(x.price_type)}</b></div></div>
        <p class="cond-instruction"><b>怎么填：</b>${esc(x.broker_instruction)}</p>
        <p class="cond-risk"><b>风控备注：</b>${esc(x.risk_note)}</p>
        <div class="cond-leg-actions">${actions}${armedMeta ? `<span class="cond-armed-meta">本地记录：${esc(armedMeta)}</span>` : ""}</div>
      </div>
    </div>`;
  }
  function renderConditional() {
    const box = $("conditionalWorkspace");
    if (!box) return;
    const ws = S.conditional;
    if (!ws || !ws.group) {
      box.innerHTML = `<div class="panel conditional-empty"><div class="ai-loading"><span>正在把今日计划翻译成券商条件单填写清单…</span><i></i><i></i><i></i><i></i></div></div>`;
      return;
    }
    const g = ws.group, counts = g.status_counts || {}, progress = g.setting_progress || {};
    const stale = Boolean(S.data?.meta?.fetched_at && g.market_fetched_at !== S.data.meta.fetched_at);
    const brokerSaved = (() => { try { return window.localStorage.getItem("quantdesk_cond_broker") || ""; } catch (_) { return ""; } })();
    const groupOptions = (ws.groups || []).map((x) => `<option value="${esc(x.group_id)}" ${x.group_id === g.group_id ? "selected" : ""}>${esc(String(x.title || x.group_id).replace("今日券商条件单 · ", ""))} · ${x.arms ?? x.armed ?? 0}条已设置/${x.legs}条</option>`).join("");
    const groupsHtml = (ws.per_symbol || []).map((sym) => {
      const legs = ws.legs.filter((x) => x.symbol === sym.symbol);
      const item = (S.data?.action_plan || []).find((x) => x.symbol === sym.symbol) || (S.data?.advanced || []).find((x) => x.symbol === sym.symbol) || {};
      const p = item.plan || {};
      const armed = legs.filter((x) => x.status === "armed").length, triggered = legs.filter((x) => x.status === "triggered").length;
      return `<section class="panel cond-group" data-cond-group="${esc(sym.symbol)}">
        <div class="cond-group-head"><div class="cond-stock"><span class="stock-badge">${esc((sym.name || "?").slice(0, 1))}</span><div><h3>${esc(sym.name)} <small>${esc(sym.code)} · ${esc(item.board || "A股")}</small></h3><div class="cond-quote">参考价 <b>${fmtNum(item.price, 2)}</b> <span class="${pctClass(item.change_pct)}">${fmtSignedPct(item.change_pct, 2)}</span> · 综合 <b>${fmtNum(item.final_score, 1)}</b> ${item.signal_grade ? esc(item.signal_grade) + "级" : ""} · 计划 <b>${p.shares || "—"}股 / ${fmtMoney(p.estimated_amount, 0)}</b> · 止损 <b>${fmtNum(p.stop_loss, 2)}</b> → 目标 <b>${fmtNum(p.target_price, 2)}</b>（RR ${fmtNum(p.reward_risk_ratio, 1)}）</div></div></div>
          <div class="cond-group-meta"><span class="cond-progress">券商设置进度 <b>${armed + triggered}/${legs.length}</b></span>${triggered ? `<span class="cond-status triggered">已触发 ${triggered}</span>` : ""}<button type="button" class="cond-action" data-cond-copy-group="${esc(sym.symbol)}">复制本股清单</button></div></div>
        <div class="cond-legs">${legs.map(condLegHtml).join("")}</div>
      </section>`;
    }).join("");
    box.innerHTML = `<section class="panel cond-hero">
      <div class="cond-hero-head"><div><span class="panel-eyebrow">BROKER-NATIVE CONDITIONAL ORDERS · ZERO QMT THRESHOLD</span><h2>券商条件单工作台 <span class="cond-tag">券商端自动盯盘 · 自动触发</span></h2><p class="cond-hero-sub">把量策的买点、止损、止盈翻译成<b>券商官方App能直接填写的条件单</b>：你在券商平台设置一次，之后由券商系统盯盘触发并成交，<b>不需要QMT权限、不需要电脑一直开着盯盘</b>。本页只生成填写清单并记录你的本地确认状态，<b>不向券商发送任何指令、不读取券商条件单、不保证成交</b>。</p></div><div class="cond-group-meta"><button type="button" class="cond-action" id="condHowToBtn">设置步骤 ↓</button></div></div>
      <div class="cond-stats"><div class="cond-stat"><span>规则总数</span><strong>${ws.legs.length}</strong></div><div class="cond-stat buy"><span>买入条件</span><strong>${g.buy_legs || 0}</strong></div><div class="cond-stat sell"><span>卖出保护</span><strong>${g.sell_legs || 0}</strong></div><div class="cond-stat armed"><span>已在券商设置</span><strong>${counts.armed || 0}</strong></div><div class="cond-stat triggered"><span>已触发 / 成交</span><strong>${counts.triggered || 0}</strong></div></div>
      <div class="cond-toolbar"><label>券商App <input id="condBrokerInput" type="text" maxlength="60" placeholder="如 华泰涨乐 / 东方财富" value="${esc(brokerSaved)}"></label>${(ws.groups || []).length > 1 ? `<label>条件单批次 <select id="condGroupSelect">${groupOptions}</select></label>` : ""}<span class="spacer"></span><button type="button" class="btn btn-outline" id="condCopyAllBtn">复制全部填写清单</button><button type="button" class="btn btn-outline" id="condExportCsvBtn">导出CSV</button><button type="button" class="btn btn-primary" id="condRegenerateBtn">重新生成清单</button></div>
      ${stale ? `<div class="cond-generate-box"><b>行情快照已更新：</b>本清单基于 ${esc(g.market_fetched_at)}，最新为 ${esc(S.data.meta.fetched_at)}。请点击“重新生成清单”获取最新触发价；已标记“已在券商设置”的条目会保留状态，但触发价可能变化，请自行核对券商端是否同步修改。</div>` : `<div class="cond-generate-box">当前清单基于 <b>${esc(g.market_fetched_at)}</b> 行情快照与你的已保存参数（本金 ${fmtMoney(ws.settings?.capital, 0)} · 单票 ${fmtNum(ws.settings?.max_position_pct, 0)}% · 单笔风险 ${fmtNum(ws.settings?.risk_per_trade_pct, 1)}% · RR ${fmtNum(ws.settings?.reward_risk_ratio, 1)} · 最低分 ${fmtNum(ws.settings?.min_score, 0)}）。每只A股生成 <b>买入1条 + 止损1条 + 目标止盈1条</b>；为兼容多数券商，止盈默认<b>全仓固定目标</b>，不默认叠加分批/移动止盈以免数量冲突。</div>`}
    </section>
    <div class="cond-grid"><div class="cond-main">${groupsHtml || `<div class="panel conditional-empty">当前没有可生成的A股候选规则。</div>`}</div>
      <aside class="cond-side">
        <div class="panel cond-guide"><span class="panel-eyebrow">HOW TO SET ON BROKER APP</span><h3>5步在券商平台设置</h3><ol><li>打开你券商官方App → “交易” → 搜索或进入 <b>条件单 / 智能条件单 / 止盈止损 / 智能交易</b>（不同券商入口名称不同）。</li><li>按每只股票的3条规则，逐条选择证券、买入/卖出、触发条件、委托价、数量、有效期；<b>先设买入条件，成交后再设/保留卖出条件</b>（若你已有持仓，不要重复设买入）。</li><li>确认券商账户有足够<b>可用资金/可卖股份</b>；条件单可能冻结资金或股份，请预留。</li><li>成交后回本页点 <b>“已触发 / 已成交”</b>，并到券商App撤销同组另一条未成交的卖出条件单（先触发者成交后，另一条不要继续挂）。</li><li>券商规则可能要求签风险揭示书、限制条件单类型/有效期/触发次数；<b>一切以你券商App实际可选项和成交回报为准</b>。</li></ol></div>
        <div class="panel cond-guide"><span class="panel-eyebrow">ALTERNATIVES & LIMITS</span><h3>券商不支持时怎么办</h3><ul class="alt-list"><li><b>不支持“区间买入”：</b>只用“到价买入/智能买入”设触发 ≤ 区间上沿；若开盘跌破区间下沿或高于上沿，不启用、不追高。保守者干脆不设买入条件单，等盘中确认后手动。</li><li><b>支持“回落卖出/移动止盈”：</b>可二选一替代固定止盈全卖——达到目标价后，自最高价回落 3% 卖出全部；<b>不要与固定止盈同时启用</b>。</li><li><b>只支持“止盈止损”：</b>直接按本页止损+目标两条设置即可，这是兼容性最好的组合；先触发成交后撤另一条。</li><li><b>条件单失效：</b>涨跌停、停牌、集合竞价、除权除息、资金/股份不足、有效期到期、券商系统规则都可能使条件单未触发或废单；不保证成交价。</li></ul><p class="warn-text">本页不是券商委托，也不会替你操作App。QuantDesk无券商账户权限，无法确认你是否真的设置了条件单；“已在券商设置”只是你的本地记录。</p></div>
      </aside></div>
      <div class="panel cond-templates"><span class="panel-eyebrow">BROKER CONDITIONAL ORDER TEMPLATES</span><h3>券商常见条件单类型（按你券商实际支持选择）</h3><p class="sub">本页默认只生成“低吸买入 + 止损 + 固定目标止盈”三条；下面这些是券商平台常见的其他自动化类型，可自行设置或作为替代方案。</p><div class="cond-template-grid"><div class="cond-template"><span>01 · BUY DIP</span><strong>到价 / 区间买入</strong><p>到价买入、区间买入、智能买入。适合按计划区间低吸；不追高。本页默认买入规则用法。</p></div><div class="cond-template"><span>02 · STOP / TARGET</span><strong>止盈止损</strong><p>同时设置止损价与目标价，由券商自动卖出保护；多数券商都有，优先使用。本页卖出规则用法。</p></div><div class="cond-template"><span>03 · TRAILING</span><strong>回落卖出 / 移动止盈</strong><p>从阶段最高价回落X%卖出，或达到目标价后启动回落卖出；适合趋势仓，不是每家券商都有。</p></div><div class="cond-template"><span>04 · REBOUND BUY</span><strong>反弹买入</strong><p>从阶段最低价反弹X%买入，避免下跌途中直接接飞刀；本页默认不生成，适合你想等止跌确认时使用。</p></div><div class="cond-template"><span>05 · GRID</span><strong>网格交易</strong><p>设置价格区间、步长、每格股数/金额，自动高抛低吸；适合波动ETF，有破网、资金占用与手续费风险，本页默认不生成。</p></div></div></div>`;
  }
  async function loadConditional(groupId = null) {
    if (!isAdmin()) { toast("需要管理员权限：条件单工作台仅管理员可用。", "error", 4200); return null; }
    try {
      const q = groupId ? `?group_id=${encodeURIComponent(groupId)}` : "";
      const data = await api(`/api/conditional${q}`);
      S.conditional = data;
      S.condSelectedGroup = data.group?.group_id || groupId;
      renderConditional();
      return data;
    } catch (error) {
      const box = $("conditionalWorkspace");
      if (box) box.innerHTML = `<div class="panel conditional-empty"><strong style="color:#ffb3bb">条件单清单暂时不可用</strong><br>${esc(error.message)}<br><button type="button" class="btn btn-outline btn-small" id="condRetryBtn" style="margin-top:10px">重试生成</button></div>`;
      return null;
    }
  }
  function renderExecMode() {
    const cond = S.execMode === "conditional";
    $$("#execModeTabs button[data-exec-mode]").forEach((b) => b.classList.toggle("active", b.dataset.execMode === S.execMode));
    const cw = $("conditionalWorkspace"), aw = $("accountsWorkspace");
    if (cw) cw.hidden = !cond;
    if (aw) aw.hidden = cond;
  }
  async function setExecMode(mode) {
    if (!isAdmin()) { toast("需要管理员权限：实盘账户与条件单仅管理员可操作。", "error", 4200); return; }
    S.execMode = mode === "accounts" ? "accounts" : "conditional";
    S.paperListOnly = false;
    try { window.localStorage.setItem("quantdesk_exec_mode", S.execMode); } catch (_) { /* ignore */ }
    renderExecMode();
    if (S.execMode === "conditional") { if (!S.conditional) await loadConditional(S.condSelectedGroup); else renderConditional(); }
    else await loadAccounts(S.selectedAccountId);
  }
  async function updateCondStatus(legId, status, extra = {}) {
    if (!isAdmin()) { toast("需要管理员权限：条件单状态仅管理员可更新。", "error", 4200); return null; }
    try {
      const broker = $("condBrokerInput")?.value?.trim() || extra.broker || "";
      if (broker) { try { window.localStorage.setItem("quantdesk_cond_broker", broker); } catch (_) { /* ignore */ } }
      const res = await api(`/api/conditional/legs/${encodeURIComponent(legId)}/status`, { method: "POST", body: JSON.stringify({ status, broker, ...extra }) });
      S.conditional = res; renderConditional(); toast(res.message || "本地状态已更新。", status === "triggered" ? "success" : "info", 4800);
      return res;
    } catch (error) { toast(`更新条件单状态失败：${error.message}`, "error", 6000); return null; }
  }
  async function regenerateConditional() {
    if (!isAdmin()) { toast("需要管理员权限：重新生成条件单仅管理员可操作。", "error", 4200); return; }
    if (S.condBusy) return; S.condBusy = true;
    const btn = $("condRegenerateBtn"); if (btn) { btn.disabled = true; btn.textContent = "正在重算…"; }
    try {
      const res = await api("/api/conditional/generate", { method: "POST", body: JSON.stringify({ force: true }) });
      S.conditional = res; S.condSelectedGroup = res.group?.group_id || null; renderConditional(); toast(res.message || "已重新生成券商条件单填写清单。", "success", 5200);
      if (S.data?.llm) await loadAudit().catch(() => {});
    } catch (error) { toast(`重新生成失败：${error.message}`, "error", 6500); }
    finally { S.condBusy = false; if (btn) { btn.disabled = false; btn.textContent = "重新生成清单"; } renderConditional(); }
  }
  async function copyConditionalText(text, label = "条件单清单") {
    if (!text) { toast("当前没有可复制的条件单清单。", "info"); return; }
    const ok = await copyText(text);
    toast(ok ? `${label}已复制，可粘贴到备忘录/微信文件传输助手，再在券商App逐条填写。` : "复制失败，请手动选择文本或导出CSV。", ok ? "success" : "error", 4800);
  }

  // ------------------------- deep factors -------------------------
  const FACTOR_META = {
    orderflow: ["订单流榜", "外盘/内盘主动买卖量 + 买五/卖五档委托 + 新浪超大单/大单/中单/小单历史 + 资金持续性"],
    smartmoney: ["大单平均成本 / 平均获利 / 平均盈亏榜", "近20日正净流入额加权当日VWAP：超大单/大单/主力平均成本、平均浮盈%、平均每股浮盈、估算合计浮盈、平均流入/流出与均额比（模型估算，未计中途卖出）"],
    chip: ["主力成本 / 筹码榜", "主力成本 = 正主力净流入额加权 VWAP（回退：20日成交额加权）；筹码 = 日换手率×日内三角分布估算"],
    news: ["新闻 / 公告 / 研报情绪榜", "东方财富公告、财经媒体搜索与券商研报评级的规则词典情绪；重大问题公告近14日直接拦截"],
  };
  function flowCls(v) { return pctClass(v); }
  // V3.9.6 render caches: a tab switch should reuse already-built DOM when neither the
  // data signature nor the selected sub-tab changed. This removes the 65–84ms first-render
  // cost on re-entry to 深研因子 / 短线强势 and lets the existing batch rows survive.
  function marketDataSignature() {
    const d = S.data || {};
    const meta = d.meta || {};
    const picks = (d.action_plan || []).map((x) => x.symbol).join(",");
    return [meta.fetched_at || "", meta.updated_at || "", d.updated_at || "", d.summary?.selected_count ?? "", d.summary?.planned_amount ?? "", picks].join("|");
  }
  // V3.9.6: on phones, paint only the first visible screen of a heavy list and reveal the
  // rest in idle chunks.  Hidden rows stay in the DOM (counts/search unchanged), so the
  // initial layout/paint no longer scales with all 60 rows / 54 cards at once.
  function deferSelectRows(container, selector, firstVisible, chunkSize) {
    if (!container || !window.matchMedia("(max-width: 800px)").matches) return;
    const items = Array.from(container.querySelectorAll(selector)).slice(firstVisible);
    if (!items.length) return;
    items.forEach((el) => el.classList.add("lazy-defer"));
    let i = 0;
    const reveal = () => {
      if (!items[0]?.isConnected) return;
      const next = items.slice(i, i + chunkSize);
      i += chunkSize;
      next.forEach((el) => el.classList.remove("lazy-defer"));
      if (i < items.length) schedule();
    };
    const schedule = () => {
      try {
        if (window.requestIdleCallback) window.requestIdleCallback(reveal, { timeout: 220 });
        else window.setTimeout(reveal, 40);
      } catch (_) { window.setTimeout(reveal, 40); }
    };
    schedule();
  }
  function renderFactorView() {
    const d = S.data;
    if (!d || !d.advanced?.length) return;
    const factorKey = `${marketDataSignature()}|${S.factorTab}`;
    if (S.factorRenderedKey === factorKey && $("factorTableBody")?.children.length) return;
    S.factorRenderedKey = factorKey;
    const adv = d.advanced;
    const ds = d.deep_stats || {};
    $("deepHeroMeta").textContent = `深研池 ${ds.enriched ?? adv.length}/${d.meta.technical_shortlist} · 多档资金 ${ds.multi_tier_flow ?? 0}${ds.multi_tier_stale ? `（其中 ${ds.multi_tier_stale} 只多档历史落后快照）` : ""} · 大单成本盈亏 ${ds.smart_money_available ?? 0} · 分钟热力 ${ds.minute_heatmap ?? 0} · 重大风险 ${ds.news_risk_alerts ?? 0}`;
    const topFlow = [...adv].sort((a, b) => (b.order_flow_score || 0) - (a.order_flow_score || 0))[0];
    const f = topFlow?.deep?.order_flow || {};
    const topChip = [...adv].sort((a, b) => (b.chip_score || 0) - (a.chip_score || 0))[0];
    const c = topChip?.deep?.chip || {};
    const topSM = [...adv].sort((a, b) => (b.smart_money_score || 0) - (a.smart_money_score || 0))[0];
    const sm = topSM?.deep?.chip || {};
    const topNews = [...adv].sort((a, b) => (b.news_score || 0) - (a.news_score || 0))[0];
    const n = topNews?.deep?.news || {};
    const ms = d.breadth.micro_sentiment || {};
    const pillar = (label, tag, name, score, cls, desc) => `<div class="deep-pillar"><div class="dp-head"><span>${label}</span><em>${tag}</em></div><strong>${esc(name || "—")} <i class="${cls}">${fmtNum(score, 1)}</i></strong><p>${desc}</p></div>`;
    $("deepPillars").innerHTML = [
      pillar("订单流最强", "ORDER FLOW", topFlow?.name, topFlow?.order_flow_score, "", `主动买盘 ${fmtNum((f.active_buy_ratio ?? 0) * 100, 1)}% · 五档委比 ${fmtSignedPct((f.queue_imbalance ?? 0) * 100, 1)} · 当日超大单 ${fmtFlow((f.latest || {}).super_large_net_wan)}`),
      pillar("大单盈利最佳", "SMART MONEY P&L", topSM?.name, topSM?.smart_money_score, "gold", `超大单均本 ${fmtMoney(sm.super_avg_cost)} · 均获 ${fmtSignedPct(sm.super_avg_profit_pct, 2)}% · 大单均本 ${fmtMoney(sm.large_avg_cost)} · 均获 ${fmtSignedPct(sm.large_avg_profit_pct, 2)}%`),
      pillar("成本/筹码最佳", "CHIPS & COST", topChip?.name, topChip?.chip_score, "gold", `主力成本估算 ${fmtMoney(c.main_cost_estimate)} · 现价偏离 ${fmtSignedPct(c.main_cost_premium_pct, 2)} · 获利盘 ${fmtNum(c.profit_ratio_pct, 1)}%`),
      pillar("事件情绪最高", "NEWS & ANALYST", topNews?.name, topNews?.news_score, "purple", `正面 ${n.positive_count ?? 0} 条 · 风险 ${n.risk_count ?? 0} 条 · 研报 ${n.analyst_rating ? `${esc(n.analyst_rating)}（${esc(n.analyst_institution || "—")}）` : "暂无覆盖"}`),
      pillar("市场微观情绪", "LIMIT-UP POOLS", ms.available ? "涨停/炸板池" : "暂不可用", ms.available ? ms.micro_sentiment_score : null, "red", ms.available ? `涨停 ${ms.limit_up_pool} · 炸板 ${ms.broken_board_pool} 家（${fmtNum(ms.broken_rate_pct, 1)}%）· 最高 ${ms.max_boards} 连板 · 昨涨停今日均 ${fmtSignedPct(ms.prev_limit_up_avg_chg_pct, 2)}` : "保留基础温度"),
    ].join("");
    const tab = S.factorTab;
    $$("#factorTabs button").forEach((b) => b.classList.toggle("active", b.dataset.factorTab === tab));
    $("factorTitle").textContent = FACTOR_META[tab][0];
    $("factorSub").textContent = FACTOR_META[tab][1];
    let cols, rows;
    if (tab === "orderflow") {
      cols = ["#", "股票", "订单流分", "主动买盘", "五档委比", "当日超大单 / 大单", "5日主力 / 超大单", "净流入持续性", "资金加速度 / 价量关系", "状态"];
      rows = [...adv].sort((a, b) => (b.order_flow_score || 0) - (a.order_flow_score || 0)).map((x, i) => {
        const q = x.deep.order_flow || {}; const latest = q.latest || {}; const w5 = q.window5 || {};
        const acc = q.flow_accel_pct;
        const status = x.execution_ok ? `<span class="mini-tag pos">通过门槛${x.selected_for_action ? " · 入选" : ""}</span>` : `<span class="mini-tag risk" title="${esc((x.block_reasons || []).join("；"))}">${esc((x.block_reasons || ["拦截"])[0].slice(0, 15))}</span>`;
        return `<tr data-symbol="${esc(x.symbol)}"><td><span class="rank-num">${String(i + 1).padStart(2, "0")}</span></td><td>${baseNameHtml(x)}</td><td class="align-r"><span class="deep-score">${fmtNum(x.order_flow_score, 1)}</span></td><td class="align-r"><span class="${(q.active_buy_ratio ?? 0.5) >= 0.5 ? "up-text" : "down-text"}">${fmtNum((q.active_buy_ratio ?? 0) * 100, 1)}%</span><span class="subline"> ${q.multi_tier_available ? "外盘/内盘" : "盘口"}</span></td><td class="align-r"><span class="${pctClass(q.queue_imbalance)}">${fmtSignedPct((q.queue_imbalance ?? 0) * 100, 1)}</span></td><td class="align-r"><span class="${flowCls(latest.super_large_net_wan)}">${fmtFlow(latest.super_large_net_wan)}</span><span class="subline"> / ${fmtFlow(latest.large_net_wan)}</span></td><td class="align-r"><span class="${flowCls(w5.main_net_wan)}">${fmtFlow(w5.main_net_wan)}</span><span class="subline"> / ${fmtFlow(w5.super_large_net_wan)}</span></td><td><div class="deep-name-cell"><span class="subline">主力 ${w5.main_positive_days ?? "—"}/${w5.days ?? "—"} 日 · 超大单 ${w5.super_positive_days ?? "—"}/5 日</span><span class="subline">连续净流入 ${q.main_inflow_streak ?? "—"} 日${(q.super_inflow_streak ?? 0) >= 3 ? " · 超大单连入 " + q.super_inflow_streak + " 日" : ""}</span></div></td><td><div class="deep-name-cell"><span class="subline ${pctClass(acc)}">加速度 ${acc === null || acc === undefined ? "—" : (acc > 0 ? "+" : "") + fmtNum(acc, 2) + "pct"}</span><span class="subline">${esc(q.flow_divergence || "—")}</span></div></td><td><div class="mini-tags">${status}</div></td></tr>`;
      });
    } else if (tab === "smartmoney") {
      cols = ["#", "股票", "大单盈利分", "超大单平均成本", "超大单平均获利", "超大单平均每股浮盈 / 估算浮盈", "大单平均成本", "大单平均获利", "大单平均每股浮盈 / 估算浮盈", "主力平均成本 / 平均获利", "主力日均流入 / 流出 / 均额比", "状态"];
      rows = [...adv].sort((a, b) => (b.smart_money_score || 0) - (a.smart_money_score || 0)).map((x, i) => {
        const c = x.deep.chip || {};
        const status = x.execution_ok ? `<span class="mini-tag pos">通过门槛${x.selected_for_action ? " · 入选" : ""}</span>` : `<span class="mini-tag risk" title="${esc((x.block_reasons || []).join("；"))}">${esc((x.block_reasons || ["拦截"])[0].slice(0, 15))}</span>`;
        return `<tr data-symbol="${esc(x.symbol)}"><td><span class="rank-num">${String(i + 1).padStart(2, "0")}</span></td><td>${baseNameHtml(x)}</td><td class="align-r"><span class="deep-score gold">${fmtNum(x.smart_money_score, 1)}</span><span class="subline">20日正流入加权</span></td><td class="align-r"><span class="smart-cost">${c.super_avg_cost === null || c.super_avg_cost === undefined ? "—" : fmtMoney(c.super_avg_cost, 3)}</span></td><td class="align-r"><span class="${pctClass(c.super_avg_profit_pct)}">${c.super_avg_profit_pct === null || c.super_avg_profit_pct === undefined ? "—" : fmtSignedPct(c.super_avg_profit_pct, 2)}</span></td><td class="align-r"><span class="${pctClass(c.super_avg_pnl_per_share)}">${c.super_avg_pnl_per_share === null || c.super_avg_pnl_per_share === undefined ? "—" : (c.super_avg_pnl_per_share >= 0 ? "+" : "−") + fmtNum(Math.abs(c.super_avg_pnl_per_share), 2) + " 元"}</span><span class="subline">估算合计 ${c.super_float_pnl_wan === null || c.super_float_pnl_wan === undefined ? "—" : (c.super_float_pnl_wan >= 0 ? "+" : "−") + fmtNum(Math.abs(c.super_float_pnl_wan), 0) + " 万"}</span></td><td class="align-r"><span class="smart-cost">${c.large_avg_cost === null || c.large_avg_cost === undefined ? "—" : fmtMoney(c.large_avg_cost, 3)}</span></td><td class="align-r"><span class="${pctClass(c.large_avg_profit_pct)}">${c.large_avg_profit_pct === null || c.large_avg_profit_pct === undefined ? "—" : fmtSignedPct(c.large_avg_profit_pct, 2)}</span></td><td class="align-r"><span class="${pctClass(c.large_avg_pnl_per_share)}">${c.large_avg_pnl_per_share === null || c.large_avg_pnl_per_share === undefined ? "—" : (c.large_avg_pnl_per_share >= 0 ? "+" : "−") + fmtNum(Math.abs(c.large_avg_pnl_per_share), 2) + " 元"}</span><span class="subline">估算合计 ${c.large_float_pnl_wan === null || c.large_float_pnl_wan === undefined ? "—" : (c.large_float_pnl_wan >= 0 ? "+" : "−") + fmtNum(Math.abs(c.large_float_pnl_wan), 0) + " 万"}</span></td><td class="align-r"><span class="num-muted">${fmtMoney(c.main_cost_estimate, 3)}</span><span class="subline ${pctClass(c.main_cost_premium_pct)}">平均获利 ${fmtSignedPct(c.main_cost_premium_pct, 2)}</span></td><td><div class="deep-name-cell"><span class="subline up-text">流入 ${fmtFlow(c.main_avg_inflow_wan)} / 日</span><span class="subline down-text">流出 ${fmtFlow(c.main_avg_outflow_wan)} / 日</span><span class="subline">均额比 ${fmtNum(c.main_inflow_outflow_ratio, 2)} · 超大单 ${fmtNum(c.super_avg_profit_pct_60, 2)}%（60日）</span></div></td><td><div class="mini-tags">${status}</div></td></tr>`;
      });
    } else if (tab === "chip") {
      cols = ["#", "股票", "筹码/成本分", "主力成本估算", "现价偏离", "筹码平均成本", "获利盘", "90%筹码宽度", "筹码峰", "分钟成交密集峰 / 70%价值区", "状态"];
      rows = [...adv].sort((a, b) => (b.chip_score || 0) - (a.chip_score || 0)).map((x, i) => {
        const c = x.deep.chip || {}; const h = c.heatmap || {};
        const status = x.execution_ok ? `<span class="mini-tag pos">通过门槛${x.selected_for_action ? " · 入选" : ""}</span>` : `<span class="mini-tag risk" title="${esc((x.block_reasons || []).join("；"))}">${esc((x.block_reasons || ["拦截"])[0].slice(0, 15))}</span>`;
        return `<tr data-symbol="${esc(x.symbol)}"><td><span class="rank-num">${String(i + 1).padStart(2, "0")}</span></td><td>${baseNameHtml(x)}</td><td class="align-r"><span class="deep-score purple">${fmtNum(x.chip_score, 1)}</span><span class="subline">${esc(x.signal_grade || "")} 级</span></td><td class="align-r"><span class="num-muted">${fmtMoney(c.main_cost_estimate)}</span><span class="subline">${c.main_cost_coverage_days ? `近${c.main_cost_coverage_days}日流入加权` : "回退VWAP"}</span></td><td class="align-r"><span class="${pctClass(c.main_cost_premium_pct)}">${fmtSignedPct(c.main_cost_premium_pct, 2)}</span></td><td class="align-r"><span class="num-muted">${fmtMoney(c.chip_avg_cost)}</span></td><td class="align-r"><span class="${(c.profit_ratio_pct ?? 0) >= 95 ? "up-text" : ""}">${fmtNum(c.profit_ratio_pct, 1)}%</span><span class="subline">套牢 ${fmtNum(c.overhead_supply_pct, 1)}%</span></td><td class="align-r"><span class="num-muted">${fmtNum(c.concentration90_width_pct, 1)}%</span></td><td class="align-r"><span class="num-muted">${fmtMoney(c.chip_poc_price)}</span></td><td><div class="deep-name-cell"><span class="subline">POC ${fmtMoney(h.poc_price)}</span><span class="subline">价值区 ${fmtMoney(h.value_area_low)} – ${fmtMoney(h.value_area_high)}</span></div></td><td><div class="mini-tags">${status}</div></td></tr>`;
      });
    } else {
      cols = ["#", "股票", "情绪分", "正面 / 负面 / 风险", "最新研报评级", "行业", "最新媒体/公告标题", "风险提示关键词", "状态"];
      rows = [...adv].sort((a, b) => (b.news_score || 0) - (a.news_score || 0)).map((x, i) => {
        const n = x.deep.news || {}; const first = (n.items || [])[0] || {};
        const riskText = [...(n.severe_recent || []), ...(n.risk_warnings || [])].slice(0, 2).map((r) => r.title).join("；") || "无";
        const status = x.execution_ok ? `<span class="mini-tag pos">通过门槛${x.selected_for_action ? " · 入选" : ""}</span>` : `<span class="mini-tag risk" title="${esc((x.block_reasons || []).join("；"))}">${esc((x.block_reasons || ["拦截"])[0].slice(0, 15))}</span>`;
        return `<tr data-symbol="${esc(x.symbol)}"><td><span class="rank-num">${String(i + 1).padStart(2, "0")}</span></td><td>${baseNameHtml(x)}</td><td class="align-r"><span class="deep-score ${n.score >= 68 ? "gold" : ""}">${fmtNum(x.news_score, 1)}</span><span class="subline">${esc(({ positive: "偏正面", neutral: "中性", negative: "偏负面", risk: "风险" })[n.bias] || "中性")}</span></td><td class="align-r"><span class="up-text">${n.positive_count ?? 0}</span> / <span class="down-text">${n.negative_count ?? 0}</span> / <span class="gold-text">${n.risk_count ?? 0}</span></td><td><div class="deep-name-cell"><span class="subline">${n.analyst_rating ? `<span class="rating-chip">${esc(n.analyst_rating)}</span>${esc(n.analyst_institution || "")}` : "暂无研报覆盖"}</span><span class="subline">${esc(n.analyst_date || "")}</span></div></td><td><span class="subline">${esc(n.industry || "—")}</span></td><td><span class="subline" title="${esc(first.title || "")}" style="display:inline-block;max-width:270px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#a9c0d7">${esc(first.title || "暂无近期新闻")}</span><span class="subline"> ${esc(String(first.date || "").slice(0, 10))} ${esc(first.source || "")}</span></td><td><div class="mini-tags">${(n.severe_recent || []).length ? `<span class="mini-tag risk">重大风险 ${n.severe_recent.length}</span>` : ""}${(n.risk_warnings || []).slice(0, 2).map((r) => `<span class="mini-tag warn" title="${esc(r.title)}">${esc((r.terms || ["风险提示"])[0])}</span>`).join("") || (!(n.severe_recent || []).length ? `<span class="mini-tag pos">无风险命中</span>` : "")}</div></td><td><div class="mini-tags">${status}</div></td></tr>`;
      });
    }
    $("factorTableHead").innerHTML = `<tr>${cols.map((c, i) => `<th class="${i >= 2 && i < cols.length - 2 && c !== "最新媒体/公告标题" && c !== "风险提示关键词" && c !== "最新研报评级" && c !== "行业" && c !== "净流入持续性" && c !== "资金加速度 / 价量关系" && c !== "分钟成交密集峰 / 70%价值区" ? "align-r" : ""}">${esc(c)}</th>`).join("")}</tr>`;
    $("factorTableBody").innerHTML = rows.join("");
    deferSelectRows($("factorTableBody"), "tr", 20, 20);
    const tbl = $("factorTableBody")?.closest("table"); if (tbl) tbl.classList.toggle("smart-table", tab === "smartmoney");
    $("factorTableFoot").textContent = `${FACTOR_META[tab][0]}：展示深研池 ${rows.length} 只 · 更新 ${fmtDateTime(d.meta.fetched_at)} · 核心来源：${tab === "orderflow" ? "腾讯五档/主动买卖 + 新浪四档资金流" : tab === "smartmoney" ? "新浪四档日净额 + 腾讯前复权日K VWAP（20日正净流入加权，估算未计卖出）" : tab === "chip" ? "腾讯前复权日K换手率/成交额 + 近5日分钟行情" : "东方财富公告 API + 财经媒体搜索 + 券商研报"}`;
  }

  // ------------------------- accounts & execution -------------------------
  const AUDIT_EVENT_LABEL = {
    "account.created": "真实账户登记", "account.reset": "模拟账户重置", "automation.config": "规则变更", "automation.cycle": "规则循环",
    "order.filled": "订单成交", "order.pending_manual": "生成实盘人工待办", "order.manual_fill_confirmed": "回填实盘成交", "order.canceled": "订单撤单/作废",
    "broker.sync": "QMT券商同步", "broker.sync_failed": "QMT连接失败", "order.submitting": "QMT委托提交中", "order.submitted": "QMT委托已报", "order.failed": "QMT委托失败", "order.cancel_requested": "QMT撤单请求",
    "conditional.generated": "券商条件单清单生成", "conditional.status": "券商条件单本地状态",
  };
  function currentAccount() { return S.accounts.find((a) => a.id === S.selectedAccountId) || S.accounts[0] || null; }
  function auditSummary(log) {
    const p = log.payload || {};
    switch (log.event) {
      case "account.created": return `登记「${p.name || "—"}」· ${p.type === "qmt_real" ? "QMT真实券商" : p.type === "manual_live" ? "真实人工账本" : "模拟"} · ${p.broker || ""}${p.account_no_masked ? " " + p.account_no_masked : ""} · 初始 ${fmtMoney(p.initial_cash, 0)}`;
      case "account.reset": return `重置为 ${fmtMoney(p.initial_cash, 0)}，自动规则关闭`;
      case "automation.config": return `${p.enabled ? "启用" : "停用"} · 最多 ${p.max_new_positions} 只 · 单票${p.max_position_pct}% · 风险${p.risk_pct}%${p.allow_risk_off ? " · 允许冰点" : ""}`;
      case "automation.cycle": return `${p.simulated ? "演练" : "运行"}：新开 ${p.opened || 0} · 退出 ${p.closed || 0}${p.events?.length ? " · " + p.events[0].slice(0, 75) : ""}`;
      case "order.filled": return `${p.side === "buy" ? "买入" : "卖出"} ${p.symbol} ${p.shares} 股 @ ${fmtNum(p.price, 2)} · ${p.source || "manual"} · 费 ${fmtNum(p.fee, 2)}`;
      case "order.pending_manual": return `${p.side === "buy" ? "买入" : "卖出"} ${p.symbol} ${p.shares} 股 @ ${fmtNum(p.price, 2)} · 待人工`;
      case "order.manual_fill_confirmed": return `${p.symbol} ${p.side === "buy" ? "买入" : "卖出"}回填 ${p.shares} 股 @ ${fmtNum(p.price, 2)} · ${p.status}`;
      case "order.canceled": return `${p.symbol} ${p.side === "buy" ? "买入" : "卖出"}待办作废 ${p.unfilled} 股`;
      case "broker.sync": return `QMT真实资产同步 · 总资产 ${fmtMoney(p.asset_total, 0)} · 持仓 ${p.positions ?? 0} · 委托 ${p.orders ?? 0} · 成交 ${p.trades ?? 0} · ${fmtNum(p.latency_ms, 0)}ms`;
      case "broker.sync_failed": return `QMT连接/同步失败：${String(p.error || "").slice(0, 120)}`;
      case "order.submitting": return `QMT实盘${p.side === "buy" ? "买入" : "卖出"} ${p.symbol} ${p.shares} 股 @ ${fmtNum(p.price, 2)} · 提交中`;
      case "order.submitted": return `QMT已受理 · 券商委托号 ${p.broker_order_id} · ${p.symbol} ${p.side === "buy" ? "买入" : "卖出"} ${p.shares} 股 @ ${fmtNum(p.price, 2)}`;
      case "order.failed": return `QMT委托失败（${p.status || "failed"}）· ${p.symbol} ${p.side === "buy" ? "买入" : "卖出"} ${p.shares} 股 @ ${fmtNum(p.price, 2)} · ${String(p.error || "").slice(0, 90)}`;
      case "order.cancel_requested": return `向QMT请求撤单 ${p.broker_order_id} · ${p.reason || ""}`;
      case "conditional.generated": return `生成「${p.title || "券商条件单"}」· ${p.legs ?? 0}条规则 · ${p.symbols?.length ?? 0}只标的 · 仅填写清单，不发送券商`;
      case "conditional.status": return `${p.code || p.symbol} ${p.rule_type}：${p.from} → ${p.to}${p.broker ? " · " + p.broker : ""}${p.broker_ref ? " · 单号 " + p.broker_ref : ""}${p.note ? " · " + p.note : ""}`;
      default: return JSON.stringify(p).slice(0, 120);
    }
  }
  function renderAudit() {
    const chain = S.auditChain || { ok: true, count: S.auditLogs.length };
    $("auditBadge").textContent = `${chain.ok ? "哈希链校验通过" : "校验失败"} · ${chain.count ?? S.auditLogs.length} 条`;
    $("auditBadge").className = `tiny-muted ${chain.ok ? "audit-ok" : "audit-bad"}`;
    if (S.dbMeta?.counts) {
      const c = S.dbMeta.counts;
      $("dbCountsBrief").textContent = `账户 ${c.accounts} · 订单 ${c.orders} · 成交 ${c.fills} · 新闻 ${c.news_items} · 因子快照 ${c.factor_snapshots}`;
    }
    $("auditList").innerHTML = S.auditLogs.length ? S.auditLogs.slice(0, 30).map((l) => `<div class="audit-row"><time>${esc(String(l.ts || "").slice(0, 19).replace("T", " "))}</time><span class="audit-event">${esc(AUDIT_EVENT_LABEL[l.event] || l.event)}</span><span class="audit-payload" title="${esc(auditSummary(l))}">${esc(auditSummary(l))}</span></div>`).join("") : `<div class="news-empty">暂无审计记录。</div>`;
  }
  async function loadAudit() {
    if (!isAdmin()) return; // defense in depth: /api/audit is admin-only
    try {
      const res = await api(`/api/audit?account_id=${encodeURIComponent(S.selectedAccountId || "")}&limit=40`);
      S.auditLogs = res.logs || []; S.auditChain = res.chain || null; renderAudit();
    } catch (_) { /* non-fatal */ }
  }
  async function loadAccounts(preferredId = null) {
    if (!isAdmin()) { toast("需要管理员权限：实盘账户仅管理员可用。", "error", 4200); return null; }
    const res = await api("/api/accounts");
    S.accounts = res.accounts || []; S.brokers = res.brokers || []; S.qmtRuntime = res.qmt_runtime || S.brokers?.find((b) => b.id === "qmt_real")?.runtime || null; S.dbMeta = res.db || null; S.auditChain = res.audit_chain || S.auditChain;
    const ids = new Set(S.accounts.map((a) => a.id));
    if (preferredId && ids.has(preferredId)) S.selectedAccountId = preferredId;
    else if (!ids.has(S.selectedAccountId)) S.selectedAccountId = S.accounts[0]?.id || null;
    S.autoFormAccount = null;
    renderAccounts(true);
    await loadAudit();
  }
  function autoPreviewText(acc, maxNewOverride = null, multOverride = null) {
    const mult = multOverride ?? (S.data?.breadth?.risk_multiplier ?? 1);
    let maxNew = maxNewOverride ?? acc?.automation?.max_new_positions ?? 2;
    maxNew = Math.max(1, Math.min(10, Number(maxNew) || 1));
    return `${Math.max(1, Math.min(maxNew, Math.round(maxNew * mult)))} 只（温度 ×${fmtNum(mult, 2)} 后）`;
  }
  function fillAutoForm(acc, force = false) {
    if (!acc || !$("autoForm")) return;
    if (!force && S.autoFormAccount === acc.id) return;
    const f = $("autoForm"), a = acc.automation;
    f.elements.enabled.checked = Boolean(a.enabled);
    f.elements.allow_risk_off.checked = Boolean(a.allow_risk_off);
    f.elements.max_new_positions.value = a.max_new_positions;
    f.elements.max_position_pct.value = a.max_position_pct;
    f.elements.risk_pct.value = a.risk_pct;
    f.elements.tp_mode.value = a.tp_mode;
    f.elements.trail_pct.value = a.trail_pct;
    f.elements.effectivePreview.value = autoPreviewText(acc);
    S.autoFormAccount = acc.id;
  }
  function renderBrokerList() {
    $("brokerList").innerHTML = (S.brokers || []).map((b) => {
      const rt = b.runtime || null;
      const runtime = rt ? `<div class="qmt-runtime">xtquant ${rt.installed ? "已安装 " + esc(rt.version || "") : "未安装"} · 官方QMT/miniQMT终端 ${rt.terminal_detected ? "检测到 " + esc((rt.detected_paths || [])[0] || "") : "未检测到（需手动登录官方终端后填写 userdata_mini 路径）"}</div>` : "";
      return `<div class="broker-item ${b.status === "missing" ? "missing" : "ready"}"><div class="bi-head"><strong>${esc(b.name)}</strong><span class="broker-badge ${b.status === "missing" ? "" : "ready"}">${esc(b.badge)}</span></div><p>${esc(b.description)}</p>${runtime}</div>`;
    }).join("");
  }
  function renderAccounts(forceForm = false) {
    S.accountsRendered = true;
    const acc = currentAccount();
    const mainEl = document.querySelector(".account-main");
    $("accountOnboarding").hidden = Boolean(acc);
    if (mainEl) mainEl.classList.toggle("is-empty", !acc);
    const layoutEl = document.querySelector(".accounts-layout");
    if (layoutEl) layoutEl.classList.toggle("paper-list-only", Boolean(S.paperListOnly) && S.accounts.length > 0);
    renderBrokerList();
    const rt = S.qmtRuntime || S.brokers?.find((b) => b.id === "qmt_real")?.runtime || {};
    if (!acc) {
      $("accountList").innerHTML = `<div class="news-empty">尚未登记真实券商账户。<br>点击右上角“＋ 新建”或下方按钮连接 QMT；也支持登记真实人工确认账本。</div>`;
      $("onboardingText").textContent = `首选 QMT / miniQMT 官方柜台（xtquant ${rt.installed ? "已安装 " + (rt.version || "") : "未安装"}，官方终端${rt.terminal_detected ? "已检测到" : "未检测到"}）。登记券商、资金账号与 userdata_mini 路径后点击“同步券商”，真实资产/持仓/委托/成交写入 SQLite；未连接时不会产生任何委托或虚构仓位。暂无 QMT 权限可登记真实人工确认账本，用券商官方 App 成交后回填。`;
      $("sidebarCash").textContent = "—"; $("sidebarAccountName").textContent = "未连接真实券商";
      renderAudit();
      return;
    }
    const qmt = acc.account_type === "qmt_real";
    const manual = acc.account_type === "manual_live";
    const connected = Boolean(acc.broker_sync?.connected && !acc.broker_sync?.last_error);
    const notSynced = qmt && !acc.broker_sync?.fetched_at;
    $("accountList").innerHTML = S.accounts.map((a) => {
      const active = a.id === acc.id;
      const isQ = a.account_type === "qmt_real";
      const dot = isQ ? `<span class="account-auto-dot ${a.broker_sync?.connected ? "on" : ""}">${a.broker_sync?.connected ? "QMT ONLINE" : "QMT OFFLINE"}</span>` : `<span class="account-auto-dot ${a.automation.enabled ? "on" : ""}">${a.automation.enabled ? "待办 ON" : "待办 OFF"}</span>`;
      return `<button type="button" class="account-item ${active ? "active" : ""}" data-account-id="${esc(a.id)}"><div class="ai-top"><span class="account-type-badge ${isQ ? "" : "manual"}">${esc(a.account_type_label)}</span>${dot}</div><strong>${esc(a.name)}</strong><small>${esc(a.broker)}${a.account_no_masked ? " · " + esc(a.account_no_masked) : ""}</small><div class="ai-money"><b>${isQ && !a.broker_sync?.fetched_at ? "待同步" : fmtMoney(a.equity)}</b><span class="${pctClass(a.total_pnl)}">${isQ && !a.broker_sync?.fetched_at ? "—" : fmtSignedPct(a.total_return_pct, 2)}</span></div></button>`;
    }).join("");
    const avail = num(acc.available_cash) ?? acc.cash;
    $("sidebarCash").textContent = fmtMoney(avail);
    $("sidebarAccountName").textContent = `${acc.name}${qmt ? (connected ? " · QMT已连接" : " · QMT未连接") : " · 真实账本"}`;
    $("accountEquityLabel").textContent = qmt ? "QMT 实盘总资产" : "实盘账本总资产";
    $("accountCashLabel").textContent = qmt ? "券商可用资金" : "账本可用现金";
    $("accountEquity").textContent = notSynced ? "待同步" : fmtMoney(acc.equity);
    $("accountReturn").textContent = notSynced ? "尚未读取券商真实资产 · 不虚构仓位或余额" : `累计 ${fmtSignedPct(acc.total_return_pct, 2)} · ${fmtMoneySigned(acc.total_pnl)}${qmt ? "（相对首次同步基线）" : ""}`;
    $("accountReturn").className = pctClass(acc.total_pnl);
    $("accountCash").textContent = notSynced ? "—" : fmtMoney(avail);
    $("accountCashPct").textContent = notSynced ? "等待官方QMT同步可用资金" : (qmt ? `可用占比 ${fmtPct(acc.equity ? avail / acc.equity * 100 : 0, 1)}${acc.frozen_cash ? ` · 冻结 ${fmtMoney(acc.frozen_cash, 0)}` : ""} · 券商同步` : `占总资产 ${fmtPct(acc.equity ? avail / acc.equity * 100 : 0, 1)}${acc.pending_orders ? ` · 待办 ${acc.pending_orders} 笔` : ""}`);
    $("accountMarketValue").textContent = notSynced ? "—" : fmtMoney(acc.market_value);
    $("accountHoldingsCost").textContent = `持仓成本 ${fmtMoney(acc.holdings_cost)}`;
    $("accountRealizedLabel").textContent = "已实现盈亏";
    $("accountRealized").textContent = qmt ? "—" : fmtMoneySigned(acc.realized_pnl);
    $("accountRealized").className = qmt ? "" : pctClass(acc.realized_pnl);
    $("accountRealizedSub").textContent = qmt ? "真实盈亏以券商回报为准" : "真实成交回填已实现";
    if (qmt) {
      $("accountAutoMode").className = `signal-chip ${connected ? "sig-selected" : (acc.broker_sync?.last_error ? "sig-watch" : "sig-filtered")}`;
      $("accountAutoMode").textContent = connected ? "QMT 实盘 · ONLINE" : (acc.broker_sync?.last_error ? "QMT · 连接失败" : "QMT · 待连接");
    } else {
      $("accountAutoMode").className = `signal-chip ${acc.automation.enabled ? "sig-watch" : "sig-filtered"}`;
      $("accountAutoMode").textContent = acc.automation.enabled ? "真实待办 · ON" : "待办规则 · OFF";
    }
    $("accountResetBtn").hidden = true;
    $("accountSyncBtn").hidden = !qmt;
    $("accountSyncBtn").disabled = S.accountSyncing;
    $("accountSyncBtn").textContent = S.accountSyncing ? "正在连接官方QMT…" : (connected ? "同步券商" : "连接并同步");
    $("accountPositionCount").textContent = `${acc.positions.length} 只 · 市值 ${fmtMoney(acc.market_value, 0)}`;
    $("orderCount").textContent = `${acc.orders.length} 笔${acc.pending_orders ? ` · 待处理 ${acc.pending_orders}` : ""}`;
    $("accountFillCount").textContent = `${acc.fills.length} 笔`;
    // positions
    if (!acc.positions.length) {
      $("accountPositionsBody").innerHTML = `<tr class="empty-cell"><td colspan="7">${qmt ? (acc.broker_sync?.fetched_at ? "券商同步成功，当前真实持仓为空。" : "尚未同步券商真实持仓。点击“连接并同步”读取 QMT 资产与持仓；未同步前不会显示任何虚构仓位。") : "真实人工账本暂无持仓。请在券商官方 App 成交后，于下方登记待办并回填真实成交。"}</td></tr>`;
    } else {
      $("accountPositionsBody").innerHTML = acc.positions.map((p) => {
        const b = p.bracket;
        const br = b ? `<div class="bracket-chip"><span>止损 <b>${fmtNum(b.stop_price, 2)}</b></span><span>目标 <b class="tp">${fmtNum(b.target_price, 2)}</b></span><span>峰值 ${fmtNum(b.peak_price, 2)}</span>${b.target_hit ? `<span class="hit">已触发目标·余仓跟踪 ${fmtNum(b.trail_pct, 1)}%</span>` : ""}</div>` : `<span class="neutral">${qmt ? "券商真实持仓 · 本地未挂自动风控" : "真实人工持仓 · 未挂自动风控"}</span>`;
        return `<tr data-symbol="${esc(p.symbol)}" style="cursor:pointer"><td><span class="stock-mini-name">${esc(p.name)}</span><span class="stock-mini-code">${esc(p.code)}${qmt ? ' <span class="mini-tag pos">QMT真实</span>' : ""}</span></td><td class="align-r">${p.shares.toLocaleString()} / ${p.available_shares.toLocaleString()}</td><td class="align-r">${fmtNum(p.avg_cost, 3)}</td><td class="align-r">${fmtNum(p.last_price, 2)}</td><td class="align-r">${fmtNum(p.market_value, 0)}</td><td class="align-r ${pctClass(p.unrealized_pnl)}">${fmtSignedPct(p.unrealized_pnl_pct, 2)}<span class="subline">${fmtMoneySigned(p.unrealized_pnl, 0)}</span></td><td>${br}</td></tr>`;
      }).join("");
    }
    // orders
    if (!acc.orders.length) {
      $("accountOrdersBody").innerHTML = `<tr class="empty-cell"><td colspan="8">${qmt ? "暂无QMT委托记录。同步券商后会显示今日委托；通过本终端提交的真实委托也会出现在这里。" : "暂无真实人工待办/回填记录。"}</td></tr>`;
    } else {
      $("accountOrdersBody").innerHTML = acc.orders.slice(0, 40).map((o) => {
        let actions = "";
        if (qmt) {
          const canCancel = ["submitted", "partial", "pending_submit", "unknown"].includes(o.status) && o.broker_order_id;
          actions = canCancel ? `<div class="order-actions"><button type="button" data-cancel-order="${esc(o.id)}">撤单</button></div>` : `<span class="neutral" style="font-size:8.5px">${esc(o.status === "filled" ? "券商已成" : (o.broker_status_msg || o.error || o.status_label || "—"))}</span>`;
        } else {
          const canAct = ["pending_manual", "partial"].includes(o.status);
          actions = canAct ? `<div class="order-actions"><button type="button" class="confirm" data-confirm-order="${esc(o.id)}">回填成交</button><button type="button" data-cancel-order="${esc(o.id)}">作废</button></div>` : `<span class="neutral" style="font-size:8.5px">${o.status === "filled" ? "已完成" : esc(o.status_label)}</span>`;
        }
        return `<tr><td style="color:#708aa3;font-size:9px">${esc(String(o.created_at || "").slice(5, 16).replace("T", " "))}</td><td><span class="order-status ${esc(o.status)}">${esc(o.status_label)}</span>${o.filled_shares && o.status === "partial" ? `<span class="subline"> ${o.filled_shares}/${o.shares}</span>` : ""}</td><td><span class="stock-mini-name">${esc(o.name)}</span><span class="stock-mini-code">${esc(o.code || o.symbol.slice(-6))}</span></td><td><span class="order-side-${esc(o.side)}">${esc(o.side_label)}</span><span class="subline"> ${esc(o.source_label)}</span></td><td class="align-r">${fmtNum(o.price, 3)}</td><td class="align-r">${Number(o.shares).toLocaleString()}${o.filled_shares && o.filled_shares !== o.shares ? `<span class="subline">成 ${o.filled_shares}</span>` : ""}</td><td><span class="order-reason" title="${esc(o.error || o.reason || "")}">${esc(o.error || o.reason || "—")}</span>${o.broker_order_id ? `<span class="subline">券商单号 ${esc(String(o.broker_order_id))}</span>` : ""}</td><td>${actions}</td></tr>`;
      }).join("");
    }
    // fills
    if (!acc.fills.length) {
      $("accountFillsBody").innerHTML = `<tr><td colspan="7" class="account-fills-empty">${qmt ? "尚无券商真实成交回报。" : "尚无真实成交回填。"}</td></tr>`;
    } else {
      $("accountFillsBody").innerHTML = acc.fills.slice(0, 40).map((f) => `<tr><td style="color:#708aa3;font-size:9px">${esc(String(f.executed_at || "").slice(5, 16).replace("T", " "))}</td><td><span class="stock-mini-name">${esc(f.symbol.slice(-6))}</span></td><td><span class="order-side-${esc(f.side)}">${esc(f.side_label)}</span></td><td class="align-r">${fmtNum(f.price, 3)}</td><td class="align-r">${Number(f.shares).toLocaleString()}</td><td class="align-r">${fmtNum(f.total_fee, 2)}</td><td class="align-r ${pctClass(f.realized_pnl)}">${f.realized_pnl === null || f.realized_pnl === undefined ? "—" : fmtMoneySigned(f.realized_pnl, 0)}</td></tr>`).join("");
    }
    // automation / QMT connection panel
    const autoForm = $("autoForm"), autoActions = document.querySelector(".auto-panel .auto-actions"), autoBanner = $("autoModeBanner"), qmtNotice = $("autoQmtNotice");
    if (qmt) {
      autoForm.hidden = true; if (autoActions) autoActions.hidden = true; autoBanner.hidden = true; qmtNotice.hidden = false;
      const bs = acc.broker_sync || {}; const rt2 = S.qmtRuntime || {};
      $("autoMarketState").textContent = `QMT 实盘 · ${S.data.market_status.label}`;
      qmtNotice.innerHTML = `<div class="qmt-status-line"><span class="mini-tag ${connected ? "pos" : "warn"}">${connected ? "官方QMT已连接" : "未连接"}</span><span class="mini-tag ${rt2.installed ? "pos" : "risk"}">xtquant ${rt2.installed ? esc(rt2.version || "已安装") : "未安装"}</span><span class="mini-tag ${rt2.terminal_detected ? "pos" : "warn"}">官方终端${rt2.terminal_detected ? "检测到" : "未检测到"}</span></div><b>${esc(acc.name)}</b> · ${esc(acc.broker)} · ${esc(acc.account_no_masked || "")}<br>终端目录：<code>${esc(bs.terminal_path || acc.qmt?.qmt_path || "未配置")}</code><br>最近同步：${bs.fetched_at ? esc(String(bs.fetched_at).slice(0, 19).replace("T", " ")) : "尚未成功"} · 最近尝试：${bs.last_attempt_at ? esc(String(bs.last_attempt_at).slice(0, 19).replace("T", " ")) : "—"}<br><b>实盘下单：</b>通过下方“实盘下单”提交真实限价委托到 QMT；未成交不记持仓，成交以券商回报为准。<br><b>自动执行：</b>当前 QMT 账户不自动动用真实资金；自动规则仅对真实人工待办账本生效。QMT 自动规则需完成连接验证与单独授权后启用。${bs.last_error ? `<br><span class="down-text">最近错误：${esc(bs.last_error)}</span>` : ""}`;
      $("autoLastMessage").textContent = bs.last_error ? `连接/同步失败：${bs.last_error}` : (bs.fetched_at ? `最近成功同步 QMT 真实资产、持仓、委托与成交（${String(bs.fetched_at).slice(11, 19)}）。` : "尚未同步券商；点击“连接并同步”向官方QMT读取真实账户。未连接前不会产生任何真实委托。");
      $("autoLastRun").textContent = bs.fetched_at ? `数据已写入 SQLite · 经纪商 ${acc.broker}` : "等待真实券商连接";
      $("autoEvents").innerHTML = "";
    } else {
      autoForm.hidden = false; if (autoActions) autoActions.hidden = false; autoBanner.hidden = false; qmtNotice.hidden = true;
      fillAutoForm(acc, forceForm);
      const a = acc.automation;
      $("autoMarketState").textContent = `${S.data.market_status.label} · 人工待办引擎${S.data.market_status.state === "open" ? "运行中" : "待机"}`;
      autoBanner.className = "auto-banner manual";
      autoBanner.textContent = a.enabled ? "真实人工待办已启用：自动规则只创建“待你到券商官方App提交”的待办订单，不会向券商自动发单，也不会把待办当成成交。仅交易时段生成待办。" : "这是真实券商人工确认账本。启用规则后只会生成待办；你在券商官方 App 真实提交并成交后回来回填价格/股数。";
      $("autoEnableHelp").textContent = "真实人工账本：只生成待办，不自动成交、不向券商发单";
      $("autoLastMessage").textContent = a.last_message || "尚未运行自动规则。";
      $("autoLastRun").textContent = a.last_run ? `最近运行 ${String(a.last_run).slice(0, 19).replace("T", " ")}` : "";
      const lastCycle = S.lastAutoResult?.accounts?.find((x) => x.account_id === acc.id);
      $("autoEvents").innerHTML = lastCycle?.events?.length ? lastCycle.events.map((e) => `<div class="auto-event ${e.type.includes("entry") ? "entry" : e.type.includes("exit") ? "exit" : "warn"}">${esc(e.message || "")}</div>`).join("") : "";
      $("autoRunHint").textContent = "仅交易时段生成真实人工待办；不会自动向券商发单。回填必须基于官方App真实成交。";
      $("runAutoBtn").textContent = "生成一次真实人工待办（仅交易时段）";
      $("runAutoBtn").disabled = S.autoRunning || !a.enabled;
    }
    // real order ticket hints
    $("manualAccountLabel").textContent = `· ${acc.name}`;
    $("manualModeChip").className = `signal-chip ${qmt ? "sig-selected" : "sig-watch"}`;
    $("manualModeChip").textContent = qmt ? "QMT 真实委托" : "真实人工待办";
    if (qmt) {
      $("manualOrderHint").innerHTML = `<b>真实券商委托，可能产生实际盈亏。</b>提交后通过 xtquant 发往 QMT 官方柜台；仅限价单，必须已在“同步券商”取得真实可用资金/可卖数量。成交与费用以券商回报为准，未成交不记持仓。先小仓核对证券代码、方向、价格、数量。`;
    } else {
      $("manualOrderHint").innerHTML = `<b>不会自动发送券商指令，也不模拟撮合。</b>提交后仅生成待办；请你在券商官方 App 真实限价委托并成交后，点订单右侧“回填成交”登记真实价格与股数（支持部分成交）。`;
    }
    renderAudit();
  }
  function openBrokerAccountDialog(type = "qmt_real") {
    if (!isAdmin()) { toast("需要管理员权限：实盘账户仅管理员可用。", "error", 4200); return; }
    const f = $("accountForm"); f.reset();
    const radio = f.querySelector(`input[name="account_type"][value="${type}"]`); if (radio) radio.checked = true;
    f.elements.initial_cash.value = S.data?.settings?.capital ?? 10000;
    syncAccountForm();
    $("brokerAccountDialog").showModal();
  }
  function syncAccountForm() {
    const f = $("accountForm");
    const typ = f.querySelector('input[name="account_type"]:checked')?.value || "qmt_real";
    $$("#accountForm .qmt-field").forEach((l) => { l.hidden = typ !== "qmt_real"; });
    $$("#accountForm .manual-field").forEach((l) => { l.hidden = typ !== "manual_live"; });
    f.elements.qmt_path.required = typ === "qmt_real";
    f.elements.initial_cash.required = typ === "manual_live";
    f.elements.broker.placeholder = typ === "qmt_real" ? "如：国金证券（与你QMT终端开通券商一致）" : "如：华泰证券（仅作真实账本标识）";
    f.elements.account_no.placeholder = typ === "qmt_real" ? "券商资金账号（用于xtquant订阅，仅本机保存）" : "券商资金账号（本地保存完整或后4位用于对账）";
    $("accountTypeHint").textContent = typ === "qmt_real" ? "QMT 实盘：需要券商已为你开通 QMT/miniQMT 程序化权限，官方终端正在运行并登录，且 xtquant 已安装；未连接时不会产生任何委托，也不会伪造仓位。" : "真实人工确认账本：不模拟撮合、不自动发单。只用于登记你在券商官方App真实成交的记录，便于 SQLite 对账与盈亏统计。";
  }
  async function submitAccountForm(event) {
    event.preventDefault();
    if (!isAdmin()) { toast("需要管理员权限：实盘账户仅管理员可用。", "error", 4200); return; }
    const f = $("accountForm"), fd = new FormData(f);
    const typ = String(fd.get("account_type") || "qmt_real");
    const payload = { name: String(fd.get("name") || "").trim(), account_type: typ, initial_cash: typ === "manual_live" ? Number(fd.get("initial_cash")) : 0, broker: String(fd.get("broker") || "").trim(), account_no: String(fd.get("account_no") || "").trim(), qmt_path: String(fd.get("qmt_path") || "").trim(), qmt_account_type: String(fd.get("qmt_account_type") || "STOCK") };
    if (!payload.broker) { toast("请填写券商名称。", "error"); return; }
    try {
      const res = await api("/api/accounts", { method: "POST", body: JSON.stringify(payload) });
      S.accounts = res.accounts || S.accounts; S.selectedAccountId = res.account.id; S.autoFormAccount = null;
      $("brokerAccountDialog").close(); renderAccounts(true); await loadAudit(); toast(res.message || "真实账户已登记。", "success", 5200);
    } catch (error) { toast(`登记真实账户失败：${error.message}`, "error", 7000); }
  }
  async function syncQmtAccount() {
    if (!isAdmin()) { toast("需要管理员权限：实盘账户仅管理员可用。", "error", 4200); return; }
    const acc = currentAccount(); if (!acc || acc.account_type !== "qmt_real" || S.accountSyncing) return;
    S.accountSyncing = true; renderAccounts(false);
    try {
      const res = await api(`/api/accounts/${encodeURIComponent(acc.id)}/sync`, { method: "POST", body: "{}" });
      S.accounts = res.accounts || S.accounts; S.auditChain = res.audit_chain || S.auditChain; S.autoFormAccount = null;
      renderAccounts(true); await loadAudit(); toast(res.message || "已同步QMT真实账户数据。", "success", 6200);
    } catch (error) {
      try { const list = await api("/api/accounts"); S.accounts = list.accounts || S.accounts; S.brokers = list.brokers || S.brokers; S.dbMeta = list.db || S.dbMeta; S.auditChain = list.audit_chain || S.auditChain; S.qmtRuntime = list.qmt_runtime || S.qmtRuntime; } catch (_) { /* ignore */ }
      renderAccounts(false); await loadAudit(); toast(`QMT 连接/同步失败：${error.message}`, "error", 9500);
    } finally { S.accountSyncing = false; renderAccounts(false); }
  }
  async function cancelOrderUi(orderId) {
    if (!isAdmin()) { toast("需要管理员权限：订单操作仅管理员可用。", "error", 4200); return; }
    const acc = currentAccount(); const qmt = acc?.account_type === "qmt_real";
    const msg = qmt ? "确定向 QMT 发送撤单请求吗？这将请求撤销真实券商委托；最终是否撤单成功以券商回报为准，已成交部分无法撤销。" : "确定将这笔真实人工待办作废吗？仅影响本地待办，不会向券商发送撤单指令；若已在券商App提交，请到官方App核对/撤单。";
    if (!window.confirm(msg)) return;
    try {
      const res = await api(`/api/orders/${encodeURIComponent(orderId)}/cancel`, { method: "POST", body: JSON.stringify({}) });
      S.accounts = res.accounts || S.accounts; S.autoFormAccount = null; renderAccounts(true); await loadAudit(); toast(res.message || (qmt ? "撤单请求已发送，等待券商回报。" : "待办已作废。"), qmt ? "info" : "success", 6200);
    } catch (error) { toast(`${qmt ? "QMT撤单" : "作废"}失败：${error.message}`, "error", 7000); }
  }
  function renderLegacyPaperAccounts(forceForm = false) {
    const acc = currentAccount();
    if (!S.accounts.length) {
      $("accountList").innerHTML = `<div class="news-empty">尚无账户。</div>`;
      return;
    }
    $("accountList").innerHTML = S.accounts.map((a) => {
      const active = a.id === acc.id;
      const manual = a.account_type !== "paper";
      return `<button type="button" class="account-item ${active ? "active" : ""}" data-account-id="${esc(a.id)}"><div class="ai-top"><span class="account-type-badge ${manual ? "manual" : ""}">${esc(a.account_type_label)}</span><span class="account-auto-dot ${a.automation.enabled ? "on" : ""}">${a.automation.enabled ? "AUTO ON" : "AUTO OFF"}</span></div><strong>${esc(a.name)}</strong><small>${esc(a.broker)}${a.account_no_masked ? " · " + esc(a.account_no_masked) : ""}</small><div class="ai-money"><b>${fmtMoney(a.equity)}</b><span class="${pctClass(a.total_pnl)}">${fmtSignedPct(a.total_return_pct, 2)}</span></div></button>`;
    }).join("");
    $("brokerList").innerHTML = (S.brokers || []).map((b) => `<div class="broker-item ${b.status === "locked" ? "locked" : ""}"><div class="bi-head"><strong>${esc(b.name)}</strong><span class="broker-badge">${esc(b.badge)}</span></div><p>${esc(b.description)}</p></div>`).join("");
    const paper = acc.account_type === "paper";
    const manual = acc.account_type === "manual_live";
    $("sidebarCash").textContent = fmtMoney(acc.cash);
    $("sidebarAccountName").textContent = acc.name;
    $("accountEquityLabel").textContent = paper ? "模拟总资产" : "人工账本总资产";
    $("accountCashLabel").textContent = paper ? "模拟可用现金" : "账本可用现金";
    $("accountRealizedLabel").textContent = "已实现盈亏";
    $("accountEquity").textContent = fmtMoney(acc.equity);
    $("accountReturn").textContent = `累计 ${fmtSignedPct(acc.total_return_pct, 2)} · ${fmtMoneySigned(acc.total_pnl)}`;
    $("accountReturn").className = pctClass(acc.total_pnl);
    $("accountCash").textContent = fmtMoney(acc.cash);
    $("accountCashPct").textContent = `占总资产 ${fmtPct(acc.equity ? acc.cash / acc.equity * 100 : 0, 1)}${acc.pending_orders ? ` · 待办 ${acc.pending_orders} 笔` : ""}`;
    $("accountMarketValue").textContent = fmtMoney(acc.market_value);
    $("accountHoldingsCost").textContent = `持仓成本 ${fmtMoney(acc.holdings_cost)}`;
    $("accountRealized").textContent = fmtMoneySigned(acc.realized_pnl);
    $("accountRealized").className = pctClass(acc.realized_pnl);
    $("accountRealizedSub").textContent = paper ? "模拟成交已实现" : "人工回填成交已实现";
    $("accountAutoMode").className = `signal-chip ${acc.automation.enabled ? (manual ? "sig-watch" : "sig-selected") : "sig-filtered"}`;
    $("accountAutoMode").textContent = acc.automation.enabled ? (manual ? "人工待办 · ON" : "模拟自动 · ON") : "自动规则 · OFF";
    $("accountResetBtn").hidden = !paper;
    $("accountPositionCount").textContent = `${acc.positions.length} 只 · 市值 ${fmtMoney(acc.market_value, 0)}`;
    $("orderCount").textContent = `${acc.orders.length} 笔${acc.pending_orders ? ` · 待办 ${acc.pending_orders}` : ""}`;
    $("accountFillCount").textContent = `${acc.fills.length} 笔`;
    // positions
    if (!acc.positions.length) {
      $("accountPositionsBody").innerHTML = `<tr class="empty-cell"><td colspan="7">账户暂无持仓。${paper ? "可在“自动交易控制台”演练自动入场，或在下方手动模拟买入。" : "在下方提交人工待办，并在券商官方 App 成交后回填。"}</td></tr>`;
    } else {
      $("accountPositionsBody").innerHTML = acc.positions.map((p) => {
        const b = p.bracket;
        const br = b ? `<div class="bracket-chip"><span>止损 <b>${fmtNum(b.stop_price, 2)}</b></span><span>目标 <b class="tp">${fmtNum(b.target_price, 2)}</b></span><span>峰值 ${fmtNum(b.peak_price, 2)}</span>${b.target_hit ? `<span class="hit">已触发目标·余仓跟踪 ${fmtNum(b.trail_pct, 1)}%</span>` : ""}</div>` : `<span class="neutral">手动持仓 · 未挂自动风控</span>`;
        return `<tr data-symbol="${esc(p.symbol)}" style="cursor:pointer"><td><span class="stock-mini-name">${esc(p.name)}</span><span class="stock-mini-code">${esc(p.code)}</span></td><td class="align-r">${p.shares.toLocaleString()} / ${p.available_shares.toLocaleString()}</td><td class="align-r">${fmtNum(p.avg_cost, 3)}</td><td class="align-r">${fmtNum(p.last_price, 2)}</td><td class="align-r">${fmtNum(p.market_value, 0)}</td><td class="align-r ${pctClass(p.unrealized_pnl)}">${fmtSignedPct(p.unrealized_pnl_pct, 2)}<span class="subline">${fmtMoneySigned(p.unrealized_pnl, 0)}</span></td><td>${br}</td></tr>`;
      }).join("");
    }
    // orders
    if (!acc.orders.length) {
      $("accountOrdersBody").innerHTML = `<tr class="empty-cell"><td colspan="8">暂无委托记录。</td></tr>`;
    } else {
      $("accountOrdersBody").innerHTML = acc.orders.slice(0, 30).map((o) => {
        const canAct = ["pending_manual", "partial"].includes(o.status);
        const actions = canAct ? `<div class="order-actions"><button type="button" class="confirm" data-confirm-order="${esc(o.id)}">确认成交</button><button type="button" data-cancel-order="${esc(o.id)}">作废</button></div>` : `<span class="neutral" style="font-size:8.5px">${o.status === "filled" ? "已完成" : o.status_label}</span>`;
        return `<tr><td style="color:#708aa3;font-size:9px">${esc(String(o.created_at || "").slice(5, 16).replace("T", " "))}</td><td><span class="order-status ${esc(o.status)}">${esc(o.status_label)}</span>${o.filled_shares && o.status === "partial" ? `<span class="subline"> ${o.filled_shares}/${o.shares}</span>` : ""}</td><td><span class="stock-mini-name">${esc(o.name)}</span><span class="stock-mini-code">${esc(o.code || o.symbol.slice(-6))}</span></td><td><span class="order-side-${esc(o.side)}">${esc(o.side_label)}</span><span class="subline"> ${esc(o.source_label)}</span></td><td class="align-r">${fmtNum(o.price, 2)}</td><td class="align-r">${Number(o.shares).toLocaleString()}${o.filled_shares && o.filled_shares !== o.shares ? `<span class="subline">成 ${o.filled_shares}</span>` : ""}</td><td><span class="order-reason" title="${esc(o.reason || "")}">${esc(o.reason || "—")}</span></td><td>${actions}</td></tr>`;
      }).join("");
    }
    // fills
    if (!acc.fills.length) {
      $("accountFillsBody").innerHTML = `<tr><td colspan="7" class="account-fills-empty">暂无成交记录。</td></tr>`;
    } else {
      $("accountFillsBody").innerHTML = acc.fills.slice(0, 30).map((f) => `<tr><td style="color:#708aa3;font-size:9px">${esc(String(f.executed_at || "").slice(5, 16).replace("T", " "))}</td><td><span class="stock-mini-name">${esc(f.symbol.slice(-6))}</span></td><td><span class="order-side-${esc(f.side)}">${esc(f.side_label)}</span></td><td class="align-r">${fmtNum(f.price, 3)}</td><td class="align-r">${Number(f.shares).toLocaleString()}</td><td class="align-r">${fmtNum(f.total_fee, 2)}</td><td class="align-r ${pctClass(f.realized_pnl)}">${f.realized_pnl === null ? "—" : fmtMoneySigned(f.realized_pnl, 0)}</td></tr>`).join("");
    }
    // automation panel
    fillAutoForm(acc, forceForm);
    const a = acc.automation;
    $("autoMarketState").textContent = `${S.data.market_status.label} · 自动引擎${S.data.market_status.state === "open" ? "运行中" : "待机"}`;
    $("autoModeBanner").className = `auto-banner ${manual ? "manual" : ""}`;
    $("autoModeBanner").textContent = manual
      ? (a.enabled ? "人工待办模式已启用：自动规则只创建“待人工提交/回填”的订单，不会向券商发送任何指令。交易时段才生成实盘待办；非交易时段不生成。" : "这是实盘人工确认账本。启用规则后只会生成待确认订单；你需要在券商官方 App 手动委托，成交后回填。")
      : (a.enabled ? "PaperBroker 全自动已启用：按入选名单在可执行区间模拟入场，并自动监控 ATR 止损 / 目标止盈 / 移动止损；仅作用于模拟账户。" : "自动规则未启用：当前只能手动模拟下单。启用后可按市场温度自动小仓试错。");
    $("autoEnableHelp").textContent = manual ? "实盘人工账户：只生成待办，不自动成交" : "模拟账户：PaperBroker 自动入场并管理退出";
    $("autoLastMessage").textContent = a.last_message || "尚未运行自动规则。";
    $("autoLastRun").textContent = a.last_run ? `最近运行 ${String(a.last_run).slice(0, 19).replace("T", " ")}` : "";
    const lastCycle = S.lastAutoResult?.accounts?.find((x) => x.account_id === acc.id);
    $("autoEvents").innerHTML = lastCycle?.events?.length ? lastCycle.events.map((e) => `<div class="auto-event ${e.type.includes("entry") ? "entry" : e.type.includes("exit") ? "exit" : "warn"}">${esc(e.message || "")}</div>`).join("") : "";
    $("autoRunHint").textContent = paper ? "休市时仅模拟演练，用最近快照价；交易时段按最新快照自动模拟。" : "实盘人工模式仅交易时段生成待办单；当前不会自动发单给券商。";
    $("runAutoBtn").textContent = paper ? (S.data.market_status.state === "open" ? "运行一次自动策略" : "非交易时段 · 模拟演练一次") : "生成一次实盘人工待办（仅交易时段）";
    $("runAutoBtn").disabled = S.autoRunning || !a.enabled;
    // manual order form hints
    $("manualAccountLabel").textContent = `· ${acc.name}`;
    $("manualModeChip").className = `signal-chip ${paper ? "sig-qualified" : "sig-watch"}`;
    $("manualModeChip").textContent = paper ? "模拟即时撮合" : "人工确认待办";
    $("manualOrderHint").innerHTML = paper ? `模拟账户：提交后按委托价立即撮合（仅模拟），买入收佣金/过户费、卖出另收印花税，执行 T+1。当前单票上限 ${fmtNum(a.max_position_pct, 0)}%。` : `<b>不会发送券商指令。</b>提交后生成待办；请在券商官方 App 手动限价委托，成交后点订单右侧“确认成交”回填真实价格与股数（支持部分成交）。`;
    renderAudit();
  }
  async function selectAccount(id) {
    if (!isAdmin()) { toast("需要管理员权限：实盘账户仅管理员可用。", "error", 4200); return; }
    if (!S.accounts.some((a) => a.id === id)) return;
    S.selectedAccountId = id; S.autoFormAccount = null; S.lastAutoResult = null;
    S.paperListOnly = false;
    try { window.localStorage.setItem("quantdesk_account", id); } catch (_) { /* ignore */ }
    renderAccounts(true);
    if (window.matchMedia("(max-width: 800px)").matches) { const main = document.querySelector(".account-main"); if (main) main.scrollIntoView({ behavior: "smooth", block: "start" }); }
    await loadAudit();
  }
  function legacyOpenAccountDialog() {
    if (!isAdmin()) { toast("需要管理员权限：实盘账户仅管理员可用。", "error", 4200); return; }
    const f = $("accountForm"); f.reset();
    f.elements.initial_cash.value = S.data?.settings?.capital ?? 10000;
    syncAccountForm();
    $("brokerAccountDialog").showModal();
  }
  function legacySyncAccountForm() {
    const typ = $("accountForm").querySelector('input[name="account_type"]:checked')?.value || "paper";
    $$("#accountForm .broker-field").forEach((l) => { l.hidden = typ === "paper"; });
    $("accountTypeHint").textContent = typ === "paper" ? "模拟账户使用本地即时撮合与真实 A 股费用 / T+1 规则，可完整自动交易。" : "实盘人工账号需填写券商名称；资金账号仅保存后 4 位作为本地账本标识，不用于登录，不连接券商。";
  }
  async function legacySubmitAccountForm(event) {
    event.preventDefault();
    if (!isAdmin()) { toast("需要管理员权限：实盘账户仅管理员可用。", "error", 4200); return; }
    const f = $("accountForm"), fd = new FormData(f);
    const typ = String(fd.get("account_type") || "paper");
    const payload = { name: String(fd.get("name") || "").trim(), account_type: typ, initial_cash: Number(fd.get("initial_cash")), broker: String(fd.get("broker") || "").trim(), account_no: String(fd.get("account_no") || "").trim() };
    if (typ === "manual_live" && !payload.broker) { toast("实盘人工确认账户请填写券商名称（仅作账本标识）。", "error"); return; }
    try {
      const res = await api("/api/accounts", { method: "POST", body: JSON.stringify(payload) });
      S.accounts = res.accounts || S.accounts; S.selectedAccountId = res.account.id; S.autoFormAccount = null;
      $("brokerAccountDialog").close(); renderAccounts(true); await loadAudit(); toast(res.message || "账户已创建。");
    } catch (error) { toast(`创建账户失败：${error.message}`, "error"); }
  }
  async function saveAutomation(event) {
    event.preventDefault(); const acc = currentAccount(); if (!acc) return;
    if (!isAdmin()) { toast("需要管理员权限：自动规则仅管理员可操作。", "error", 4200); return; }
    const f = $("autoForm"), fd = new FormData(f);
    const payload = { enabled: f.elements.enabled.checked, allow_risk_off: f.elements.allow_risk_off.checked, max_new_positions: Number(f.elements.max_new_positions.value), max_position_pct: Number(f.elements.max_position_pct.value), risk_pct: Number(f.elements.risk_pct.value), tp_mode: f.elements.tp_mode.value, trail_pct: Number(f.elements.trail_pct.value) };
    try {
      const res = await api(`/api/accounts/${encodeURIComponent(acc.id)}/automation`, { method: "POST", body: JSON.stringify(payload) });
      S.accounts = res.accounts || S.accounts; S.autoFormAccount = null; renderAccounts(true); await loadAudit(); toast(res.message || "自动规则已保存。");
    } catch (error) { toast(`保存自动规则失败：${error.message}`, "error"); }
  }
  async function runAutomationOnce() {
    if (!isAdmin()) { toast("需要管理员权限：自动规则仅管理员可操作。", "error", 4200); return; }
    if (S.autoRunning) return; const acc = currentAccount(); if (!acc) return;
    if (!acc.automation.enabled) { toast("请先勾选“启用自动规则”并保存。", "info"); return; }
    S.autoRunning = true; const btn = $("runAutoBtn"); btn.classList.add("loading"); btn.disabled = true;
    try {
      const res = await api("/api/automation/run", { method: "POST", body: JSON.stringify({ account_id: acc.id, force: acc.account_type === "paper" }) });
      S.accounts = res.accounts || S.accounts; S.lastAutoResult = res.result || null; S.autoFormAccount = null; renderAccounts(true); await loadAudit();
      const r = res.result?.accounts?.find((x) => x.account_id === acc.id);
      if (r?.ran) {
        const msg = r.message || (r.events?.length ? r.events[0].message : "自动策略已执行。");
        toast(msg, r.opened || r.closed ? "success" : "info", 6200);
      } else { toast(r?.reason || res.result?.reason || res.result?.summary || "没有可执行的自动动作。", "info", 5200); }
    } catch (error) { toast(`自动策略运行失败：${error.message}`, "error", 6000); }
    finally { S.autoRunning = false; renderAccounts(false); }
  }
  function openFillDialog(orderId) {
    if (!isAdmin()) { toast("需要管理员权限：订单回填仅管理员可用。", "error", 4200); return; }
    const acc = currentAccount(); const o = acc?.orders?.find((x) => x.id === orderId); if (!o) return;
    S.confirmOrderId = orderId; const f = $("fillForm");
    $("fillOrderInfo").innerHTML = `待办：<b>${esc(o.name)}（${esc(o.code || o.symbol.slice(-6))}）</b> · ${o.side === "buy" ? "买入" : "卖出"} · 委托 ${Number(o.shares).toLocaleString()} 股 @ ${fmtNum(o.price, 2)} · 来源 ${esc(o.source_label)}。<br>请填入券商官方 App 的<b>真实成交回单</b>，可部分成交分次回填。`;
    f.elements.fill_price.value = o.filled_price || o.price;
    f.elements.fill_shares.value = Math.max(1, Number(o.shares) - Number(o.filled_shares || 0)); f.elements.note.value = "";
    $("fillDialog").showModal();
  }
  async function submitFill(event) {
    event.preventDefault(); if (!S.confirmOrderId) return;
    if (!isAdmin()) { toast("需要管理员权限：订单回填仅管理员可用。", "error", 4200); return; }
    const f = $("fillForm");
    try {
      const res = await api(`/api/orders/${encodeURIComponent(S.confirmOrderId)}/confirm`, { method: "POST", body: JSON.stringify({ fill_price: Number(f.elements.fill_price.value), fill_shares: Number(f.elements.fill_shares.value), note: f.elements.note.value.trim() }) });
      S.accounts = res.accounts || S.accounts; S.autoFormAccount = null; $("fillDialog").close(); S.confirmOrderId = null; renderAccounts(true); await loadAudit(); toast(res.message || "已回填成交。", "success", 5200);
    } catch (error) { toast(`回填失败：${error.message}`, "error", 5200); }
  }
  async function legacyCancelOrderUi(orderId) {
    if (!isAdmin()) { toast("需要管理员权限：订单操作仅管理员可用。", "error", 4200); return; }
    if (!window.confirm("确定将这笔待人工确认订单撤单/作废吗？仅影响本地待办，不会向券商发送撤单指令。")) return;
    try {
      const res = await api(`/api/orders/${encodeURIComponent(orderId)}/cancel`, { method: "POST", body: JSON.stringify({}) });
      S.accounts = res.accounts || S.accounts; S.autoFormAccount = null; renderAccounts(true); await loadAudit(); toast(res.message || "待办已作废。");
    } catch (error) { toast(`作废失败：${error.message}`, "error"); }
  }
  async function resetSelectedAccount() {
    if (!isAdmin()) { toast("需要管理员权限：实盘账户仅管理员可用。", "error", 4200); return; }
    const acc = currentAccount(); if (!acc || acc.account_type !== "paper") return;
    if (!window.confirm(`确定重置模拟账户「${acc.name}」吗？所有模拟持仓、订单、成交、盈亏将清空，自动规则关闭；初始资金恢复为 ${fmtMoney(acc.initial_cash)}。`)) return;
    try {
      const res = await api(`/api/accounts/${encodeURIComponent(acc.id)}/reset`, { method: "POST", body: JSON.stringify({ cash: acc.initial_cash }) });
      S.accounts = res.accounts || S.accounts; S.lastAutoResult = null; S.autoFormAccount = null; renderAccounts(true); await loadAudit(); toast(res.message || "模拟账户已重置。");
    } catch (error) { toast(`重置失败：${error.message}`, "error"); }
  }
  async function submitManualOrder(event) {
    event.preventDefault(); const acc = currentAccount(); if (!acc) return;
    if (!isAdmin()) { toast("需要管理员权限：实盘下单仅管理员可用。", "error", 4200); return; }
    const f = $("manualOrderForm"), fd = new FormData(f); const btn = f.querySelector("button[type=submit]");
    const payload = { symbol: String(fd.get("symbol") || "").trim(), side: String(fd.get("side") || "buy"), shares: Number(fd.get("shares")), price: Number(fd.get("price")), note: String(fd.get("note") || "") };
    if (btn) btn.disabled = true;
    try {
      const res = await api(`/api/accounts/${encodeURIComponent(acc.id)}/orders`, { method: "POST", body: JSON.stringify(payload) });
      S.accounts = res.accounts || S.accounts; S.autoFormAccount = null; renderAccounts(false); await loadAudit();
      toast(res.message || "订单已提交。", "success", 5200);
      f.elements.symbol.value = ""; f.elements.price.value = ""; f.elements.shares.value = ""; f.elements.note.value = "";
    } catch (error) { toast(`下单被拒绝：${error.message}`, "error", 5600); }
    finally { if (btn) btn.disabled = false; }
  }

  // ------------------------- market view -------------------------
  function getUniverseSortValue(x, key) {
    const r = x.raw || {};
    if (key === "change") return num(x.change_pct) ?? -999;
    if (key === "flow") return num(r.main_net_wan ?? x.main_net_wan) ?? ((num(r.active_buy_ratio ?? x.active_buy_ratio) ?? 0) * 1e6 - 2e6);
    if (key === "turnover") return num(r.turnover_yi ?? x.turnover_yi) ?? -1;
    if (key === "volume") return num(r.turnover_rate ?? x.turnover_rate) ?? -1;
    return num(x.action_score ?? x.final_score ?? x.quant_score) ?? -1;
  }
  // V3.9.4+ swipe polish: the market table can be 200 rows x 12 cells (~10k DOM nodes).
  // Rendering/painting all of that synchronously on a page switch caused 140-200ms main-thread
  // long tasks and was the main reason swipe/tap transitions felt sticky. Render a light first
  // batch (36 rows mobile / 80 desktop) and append the rest in 48-row batches as the user nears
  // the bottom of the table. The 200-row cap and all data stay unchanged.
  const MARKET_RENDER_MAX = 200;
  const MARKET_BATCH_SIZE = 48;
  const STOCK_MARKET_MODES = ["all", "eligible", "advanced", "picks"];
  const FUND_MARKET_MODES = ["fund_all", "funds"];
  const MARKET_LABELS = {
    all: "A股 · 全部沪深A股（主板/创业板/科创板）",
    eligible: "A股 · 通过基础流动性/风控过滤的可交易池",
    advanced: "A股 · 进入深研的前60（按执行分 final_rank 排序）",
    picks: "A股 · 系统已选入的试错候选（按执行分 action_score 排序）",
    fund_all: "场内基金 · 全部 ETF / LOF / REITs / 封闭基金",
    funds: "场内基金 · 独立模型精选20（ETF/LOF/REITs）",
  };
  const MARKET_VIEW = { rows: [], origin: "universe", labels: "", shown: 0, mode: "", query: "", sort: "" };
  // V3.9.6 compact universe: array rows (~1.6MB JSON / ~0.3MB gzip) replace the old
  // 5.3MB object universe inside /api/market, so the select page no longer waits for a
  // 6.5MB payload. Normalization restores the exact row shape used by the existing UI.
  const UNIVERSE_FIELDS = ["symbol", "code", "name", "board", "asset_class", "price", "change_pct", "quant_score", "final_score", "technical_score", "order_flow_score", "chip_score", "eligible", "reason", "execution_ok", "fund_type", "is_t0_possible", "main_net_wan", "main_net_rate_pct", "turnover_yi", "turnover_rate", "volume_ratio", "pe_ttm", "active_buy_ratio", "queue_imbalance", "size_yi"];
  const UNIVERSE_FACTOR_FIELDS = ["momentum", "trend", "volume", "flow", "volatility", "valuation"];
  function normalizeUniversePayload(payload) {
    const fields = Array.isArray(payload?.fields) ? payload.fields : UNIVERSE_FIELDS;
    const factorFields = Array.isArray(payload?.factor_fields) ? payload.factor_fields : UNIVERSE_FACTOR_FIELDS;
    const out = [];
    for (const row of (payload?.rows || [])) {
      const obj = {};
      for (let i = 0; i < fields.length; i++) obj[fields[i]] = row[i];
      const fac = row[fields.length] || [];
      const factors = {};
      for (let i = 0; i < factorFields.length; i++) factors[factorFields[i]] = fac[i];
      obj.factors = factors;
      out.push(obj);
    }
    return out;
  }
  function applyUniversePayload(payload) {
    if (!payload || !Array.isArray(payload.rows) || !S.data) return false;
    if (payload.as_of && S.data.meta?.universe_as_of && payload.as_of < S.data.meta.universe_as_of) return false;
    S.data.universe = normalizeUniversePayload(payload);
    S.data.meta = { ...(S.data.meta || {}), universe_omitted: false, universe_as_of: payload.as_of || S.data.meta?.fetched_at || "" };
    S.universeFetchedAt = S.data.meta.universe_as_of || "";
    try { universeCachePut(payload); } catch (_) { /* best effort */ }
    return true;
  }
  function universeNeededNow() {
    return S.view === "select" || (S.view === "terminal" && ["universe", "flow", "gainers"].includes(S.screenerTab));
  }
  async function loadUniverse(force = false) {
    if (!S.data) return null;
    if (S.universeLoading) return S.universeLoading;
    const wantAt = S.data.meta?.fetched_at || "";
    if (!force && (S.data.universe || []).length && S.universeFetchedAt === wantAt) return null;
    S.universeLoading = (async () => {
      try {
        const payload = await api("/api/market/universe");
        if (!S.data) return;
        if (applyUniversePayload(payload)) {
          if (S.view === "select") {
            if (S.selectTab === "market") renderMarketView({ preserve: true });
            // factors/short-term do not depend on the full universe; do not rebuild them here.
          } else if (S.view === "terminal" && ["universe", "flow", "gainers"].includes(S.screenerTab)) {
            renderScreener();
          }
          if ($("globalSearch")?.value) { try { updateSearchResults(); } catch (_) { /* ignore */ } }
          if (S.view === "select" && S.selectTab === "market") requestAnimationFrame(maybeLoadMoreMarketRows);
        }
      } catch (_) { /* keep lite snapshot; next poll / manual refresh retries */ }
      finally { S.universeLoading = null; }
    })();
    return S.universeLoading;
  }
  // V3.9.6: build the two heavy select sub-panes during idle time while the user is still
  // on the decision page. Their DOM is hidden (display:none), so this avoids paying a
  // 50–80ms render when the user later taps 深研因子 / 短线强势.
  function scheduleSelectPrewarm() {
    if (!S.data?.advanced?.length || S.view !== "terminal") return;
    if (document.querySelector("dialog[open]")) return;
    // V3.9.6: prewarm only on desktop-class devices.  On phones the hidden build itself
    // showed up as boot-window long tasks under 4× CPU throttling; mobile instead gets
    // deferred first-screen rows plus the DOM render cache on re-entry.
    if (window.matchMedia("(max-width: 800px)").matches) return;
    if ((navigator.hardwareConcurrency || 8) < 6) return;
    const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
    if (conn && (conn.saveData || /(^|-)2g$/.test(String(conn.effectiveType || "")))) return;
    const sig = marketDataSignature();
    if (S.prewarmSignature === sig) return;
    S.prewarmSignature = sig;
    const tasks = [
      () => { if (S.view === "terminal") renderFactorView(); },
      () => { if (S.view === "terminal") renderShortTerm(); },
    ];
    let i = 0;
    const run = () => {
      if (i >= tasks.length || S.view !== "terminal" || document.querySelector("dialog[open]")) {
        if (S.view !== "terminal") S.prewarmSignature = "";
        return;
      }
      try { tasks[i++](); } catch (_) { /* non-fatal prewarm */ }
      schedule();
    };
    const schedule = () => {
      if (i >= tasks.length || S.view !== "terminal") { if (S.view !== "terminal") S.prewarmSignature = ""; return; }
      try {
        if (window.requestIdleCallback) window.requestIdleCallback(run, { timeout: 2500 });
        else window.setTimeout(run, 350);
      } catch (_) { window.setTimeout(run, 350); }
    };
    schedule();
  }
  let MARKET_MORE_RAF = 0;
  function isFundMarketMode(mode = S.marketMode) {
    return FUND_MARKET_MODES.includes(mode);
  }
  function syncMarketChrome() {
    const fund = isFundMarketMode();
    const d = S.data || {};
    const universe = d.universe || [];
    const stockN = universe.length ? universe.filter((x) => x.asset_class !== "fund").length : Number(d.meta?.stock_count || 0);
    const fundN = universe.length ? universe.filter((x) => x.asset_class === "fund").length : Number(d.meta?.fund_count || 0);
    const countText = (n) => n ? n.toLocaleString() : "—";
    if ($("marketStockCount")) $("marketStockCount").textContent = countText(stockN);
    if ($("marketFundCount")) $("marketFundCount").textContent = countText(fundN);
    $$("#marketAssetTabs button[data-market-asset]").forEach((b) => {
      const on = (b.dataset.marketAsset === "fund") === fund;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    if ($("marketTabs")) $("marketTabs").hidden = fund;
    if ($("fundMarketTabs")) $("fundMarketTabs").hidden = !fund;
    $$("#marketTabs button[data-market-mode], #fundMarketTabs button[data-market-mode]").forEach((b) => {
      const on = b.dataset.marketMode === S.marketMode;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    if ($("marketTitle")) $("marketTitle").textContent = fund ? "场内基金选基器" : "A股选股器";
    if ($("marketLiveTag")) $("marketLiveTag").textContent = fund ? "ETF · LOF · REITs" : "A-SHARES";
    if ($("marketSub")) $("marketSub").textContent = fund
      ? "场内 ETF / LOF / REITs / 封闭基金 · 展示前 200 条；独立基金模型，不混入 A 股计划；顶部全局搜索直达任意品种"
      : "沪深 A 股（主板 / 创业板 / 科创板）· 展示前 200 条，顶部全局搜索直达任意品种；股票与场内基金已分开展示";
    if ($("marketNameHead")) $("marketNameHead").textContent = fund ? "基金" : "股票";
    if ($("marketScoreHead")) $("marketScoreHead").textContent = fund ? "基金模型分" : "综合/执行分";
    if ($("marketHeatHead")) $("marketHeatHead").textContent = fund ? "基金因子热力" : "六因子热力";
    if ($("marketFlowHead")) $("marketFlowHead").textContent = fund ? "主动买盘 / 盘口" : "主力净流入 / 盘口主动";
    if ($("marketPeHead")) $("marketPeHead").textContent = fund ? "规模(亿)" : "PE(TTM)";
    if ($("marketFootMuted")) $("marketFootMuted").textContent = fund ? "数据源：腾讯证券 · 场内基金独立模型（不混入A股计划）" : "数据源：腾讯证券 · 全A基础过滤后计算六因子";
    if ($("marketFilterSearch")) $("marketFilterSearch").placeholder = fund ? "在本结果中筛选基金…" : "在本结果中筛选 A 股…";
    const sortSel = $("marketSort");
    if (sortSel) {
      const flowOpt = sortSel.querySelector('option[value="flow"]');
      if (flowOpt) { flowOpt.hidden = fund; flowOpt.disabled = fund; }
      if (fund && S.marketSort === "flow") { S.marketSort = "score"; sortSel.value = "score"; }
    if (sortSel.options[0]) sortSel.options[0].textContent = fund ? "按基金模型分 / 量化分" : "按执行分（综合−风险扣分）/ 量化分";
    }
  }
  function marketInitialRows() {
    return window.matchMedia("(max-width: 800px)").matches ? 18 : 64;
  }
  function marketRowsHtml(rows, start, end, origin) {
    return rows.slice(start, end).map((x, i) => tableRowHtml(x, start + i + 1, origin)).join("");
  }
  function marketCardHtml(item, rank, origin) {
    const adv = origin === "advanced", fund = origin === "fund" || item.asset_class === "fund";
    const raw = (adv || fund) ? (item.raw || {}) : (item.raw && Object.keys(item.raw).length ? item.raw : item);
    const score = adv ? num(item.final_score) : (fund ? num(item.final_score ?? item.quant_score) : num(item.quant_score));
    const action = adv ? num(item.action_score) : null;
    const cls = pctClass(item.change_pct);
    const flow = num(raw.main_net_wan ?? item.main_net_wan);
    const flowCls = fund ? ((raw.active_buy_ratio ?? 0.5) >= 0.5 ? "up-text" : "down-text") : pctClass(flow);
    const flowTxt = fund ? `${fmtNum((raw.active_buy_ratio ?? 0) * 100, 1)}%` : fmtFlow(flow);
    const chip = adv ? statusChipForAdv(item) : statusChipForUniverse(item);
    const rowCls = adv && item.strategy_status === "selected" ? "row-selected" : (adv && !item.execution_ok ? "row-watch" : "");
    const riskRow = adv ? advRiskChipsHtml(item, 2) : "";
    return `<div class="screener-card market-mobile-card ${rowCls}" data-open-symbol="${esc(item.symbol)}" role="button" tabindex="0" aria-label="打开 ${esc(item.name)} 详情">
      <div class="mc-top">
        <span class="rank-num ${rank <= 3 ? "rank-top" : ""}">${String(rank).padStart(2, "0")}</span>
        <div class="mc-name">${baseNameHtml(item)}</div>
        <div class="mc-quote"><strong class="price-main">${fmtNum(item.price, 2)}</strong><span class="chg-pct ${cls}">${fmtSignedPct(item.change_pct, 2)}</span></div>
      </div>
      <div class="mc-mid">
        <div class="mc-score"><strong>${score === null ? "—" : score.toFixed(1)}</strong>${gradeBadgeHtml(item.signal_grade)}${adv && action !== null ? `<span class="mc-exec">执行 ${action.toFixed(1)}</span>` : ""}<small>${adv ? "综合分" : "量化分"}</small></div>
        <div class="mc-metrics">
          <div><small>${fund ? "主动买盘" : "主力净流入"}</small><strong class="${flowCls}">${flowTxt}</strong></div>
          <div><small>成交额</small><strong>${fmtAmount(raw.turnover_yi ?? item.turnover_yi)}</strong></div>
          <div><small>换手率</small><strong>${fmtNum(raw.turnover_rate ?? item.turnover_rate, 2)}%</strong></div>
        </div>
      </div>
      <div class="mc-foot">${chip}${riskRow}</div>
    </div>`;
  }
  function marketCardsHtml(rows, start, end, origin) {
    return rows.slice(start, end).map((x, i) => marketCardHtml(x, start + i + 1, origin)).join("");
  }
  function updateMarketFoot() {
    const el = $("marketFoot"); if (!el) return;
    const total = MARKET_VIEW.rows.length, shown = Math.min(MARKET_VIEW.shown, total);
    if (!total) { el.textContent = `${MARKET_VIEW.labels}：共 0 只`; return; }
    const cap = Math.min(MARKET_RENDER_MAX, total);
    el.textContent = `${MARKET_VIEW.labels}：共 ${total.toLocaleString()} 只，已显示 ${shown} 只${shown < cap ? "（继续下滑加载更多；可用搜索框或顶部全局搜索精确定位）" : "（用搜索框或顶部全局搜索精确定位）"}`;
  }
  function scheduleMarketMoreCheck() {
    if (MARKET_MORE_RAF) return;
    MARKET_MORE_RAF = requestAnimationFrame(() => {
      MARKET_MORE_RAF = 0;
      maybeLoadMoreMarketRows();
    });
  }
  function maybeLoadMoreMarketRows() {
    if (S.view !== "select" || S.selectTab !== "market") return;
    const viewEl = $("view-select"), pane = $("view-market");
    if (!viewEl?.classList.contains("active") || pane?.hidden) return;
    const rows = MARKET_VIEW.rows, cap = Math.min(MARKET_RENDER_MAX, rows.length);
    if (!rows.length || MARKET_VIEW.shown >= cap) return;
    const mobile = window.matchMedia("(max-width: 800px)").matches;
    const body = $(mobile ? "marketCards" : "marketTableBody"); if (!body) return;
    const rect = body.getBoundingClientRect();
    if (rect.bottom > window.innerHeight + 140) return;
    const start = MARKET_VIEW.shown, end = Math.min(cap, start + MARKET_BATCH_SIZE);
    const html = mobile ? marketCardsHtml(rows, start, end, MARKET_VIEW.origin) : marketRowsHtml(rows, start, end, MARKET_VIEW.origin);
    if (html) body.insertAdjacentHTML("beforeend", html);
    MARKET_VIEW.shown = end;
    updateMarketFoot();
    if (MARKET_VIEW.shown < cap) scheduleMarketMoreCheck();
  }
  function renderMarketView(options = {}) {
    const d = S.data || {};
    syncMarketChrome();
    const mobile = window.matchMedia("(max-width: 800px)").matches;
    const marketKey = `${marketDataSignature()}|${S.marketMode}|${S.marketQuery}|${S.marketSort}|${(d.universe || []).length}|${d?.meta?.universe_omitted ? 1 : 0}|${mobile ? "m" : "d"}`;
    const tableWrap = document.querySelector(".market-table-wrap"), cardsEl = $("marketCards");
    const hint = document.querySelector("#view-market .mobile-scroll-hint");
    if (tableWrap) tableWrap.hidden = mobile;
    if (cardsEl) cardsEl.hidden = !mobile;
    if (hint) hint.hidden = mobile;
    const hasContent = mobile ? cardsEl?.children.length : $("marketTableBody")?.children.length;
    if (!options.force && S.marketRenderedKey === marketKey && hasContent) return;
    S.marketRenderedKey = marketKey;
    const fundView = isFundMarketMode();
    if (d?.meta?.universe_omitted && !(d.universe || []).length && ["all", "eligible", "fund_all"].includes(S.marketMode)) {
      if (!S.universeLoading) loadUniverse();
      $("marketTableBody").innerHTML = `<tr class="table-empty-row"><td colspan="12">正在后台载入${fundView ? "场内基金池" : "全市场A股"}，请稍候…</td></tr>`;
      if (cardsEl) cardsEl.innerHTML = `<div class="sc-empty">正在后台载入${fundView ? "场内基金池" : "全市场A股"}…</div>`;
      $("marketFoot").textContent = `正在后台载入${fundView ? "场内基金池" : "全市场A股股票池"}（精简包约1.6MB，仅首次打开需要）…`;
      MARKET_VIEW.rows = []; MARKET_VIEW.shown = 0; MARKET_VIEW.labels = "";
      return;
    }
    let rows, origin;
    if (S.marketMode === "all") { rows = (d.universe || []).filter((x) => x.asset_class !== "fund"); origin = "universe"; }
    else if (S.marketMode === "eligible") { rows = (d.universe || []).filter((x) => x.asset_class !== "fund" && x.eligible); origin = "universe"; }
    else if (S.marketMode === "advanced") { rows = (d.advanced || []).slice(); origin = "advanced"; }
    else if (S.marketMode === "funds") { rows = (d.fund_advanced || []).slice(); origin = "fund"; }
    else if (S.marketMode === "fund_all") { rows = (d.universe || []).filter((x) => x.asset_class === "fund"); origin = "fund"; }
    else { rows = (d.action_plan || []).slice(); origin = "advanced"; }
    const q = S.marketQuery.trim().toLowerCase();
    if (q) rows = rows.filter((x) => [x.name, x.code, x.symbol, x.board, x.reason].some((v) => String(v || "").toLowerCase().includes(q)));
    const key = S.marketSort;
    // “策略入选”默认保留后端 action_plan 的执行分顺序；其它排序/其它榜单照常排序。
    if (!(S.marketMode === "picks" && key === "score")) rows.sort((a, b) => getUniverseSortValue(b, key) - getUniverseSortValue(a, key) || String(a.code).localeCompare(String(b.code)));
    const cap = Math.min(MARKET_RENDER_MAX, rows.length);
    let showCount = Math.min(marketInitialRows(), cap);
    // A background market refresh (renderAll) keeps the rows the user already scrolled through;
    // explicit filter/sort/tab/view changes start light again.
    if (options.preserve && MARKET_VIEW.rows.length && MARKET_VIEW.mode === S.marketMode && MARKET_VIEW.query === S.marketQuery && MARKET_VIEW.sort === key) {
      showCount = Math.min(Math.max(showCount, MARKET_VIEW.shown || showCount), cap);
    }
    MARKET_VIEW.rows = rows; MARKET_VIEW.origin = origin; MARKET_VIEW.labels = MARKET_LABELS[S.marketMode] || "";
    MARKET_VIEW.mode = S.marketMode; MARKET_VIEW.query = S.marketQuery; MARKET_VIEW.sort = key;
    MARKET_VIEW.shown = showCount;
    if (mobile) {
      const html = marketCardsHtml(rows, 0, showCount, origin);
      if (cardsEl) cardsEl.innerHTML = html || `<div class="sc-empty">没有符合筛选条件的品种。</div>`;
    } else {
      const html = marketRowsHtml(rows, 0, showCount, origin);
      $("marketTableBody").innerHTML = html || `<tr class="table-empty-row"><td colspan="12">没有符合筛选条件的品种。</td></tr>`;
      if (cardsEl) cardsEl.innerHTML = "";
    }
    updateMarketFoot();
    scheduleMarketMoreCheck();
  }

  // ------------------------- rendering root (V3.8: 5 modules) -------------------------
  // V3.9.3 navigation polish: one gliding active indicator + gentle view transitions. The nav
  // buttons themselves only change colour; no per-item highlight or tap flash.
  const NAV_ORDER = ["terminal", "select", "ai", "trade", "profile"];
  function initCompactDetails() {
    if (window.matchMedia?.("(min-width: 801px)").matches) return;
    for (const id of ["marketDetails", "deepDetails", "deepMethodDetails"]) {
      const el = $(id); if (el) el.open = false;
    }
  }
  let NAV_GLIDER_READY = false;
  function positionNavGlider(instant = false) {
    const nav = document.querySelector(".side-nav"), glider = nav?.querySelector(".nav-glider");
    if (!nav || !glider) return;
    const active = nav.querySelector(".nav-item.active");
    if (!active) { glider.style.opacity = "0"; return; }
    const navRect = nav.getBoundingClientRect(), itemRect = active.getBoundingClientRect();
    if (itemRect.width < 1 || itemRect.height < 1) { glider.style.opacity = "0"; return; }
    if (instant) nav.classList.add("nav-glider-instant");
    glider.style.width = `${itemRect.width}px`;
    glider.style.height = `${itemRect.height}px`;
    const x = itemRect.left - navRect.left - nav.clientLeft;
    const y = itemRect.top - navRect.top - nav.clientTop;
    glider.style.transform = `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0)`;
    nav.classList.add("has-glider");
    glider.style.opacity = "1";
    if (instant) {
      void glider.offsetWidth;
      requestAnimationFrame(() => nav.classList.remove("nav-glider-instant"));
    }
  }
  function initNavGlider() {
    if (NAV_GLIDER_READY) return;
    const nav = document.querySelector(".side-nav");
    if (!nav?.querySelector(".nav-glider")) return;
    NAV_GLIDER_READY = true;
    nav.classList.add("nav-glider-instant");
    positionNavGlider(true);
    let raf = 0;
    const reposition = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => positionNavGlider(true));
    };
    if (window.ResizeObserver) { try { new ResizeObserver(reposition).observe(nav); } catch (_) { /* ignore */ } }
    window.addEventListener("resize", reposition, { passive: true });
    window.addEventListener("orientationchange", reposition, { passive: true });
    window.setTimeout(() => positionNavGlider(true), 240);
    if (document.fonts?.ready) document.fonts.ready.then(() => positionNavGlider(true)).catch(() => {});
  }
  function isPaperView() { return S.view === "trade" && S.tradeTab === "paper"; }
  function renderAll() {
    // V3.9.6: refresh only the visible module. Building hidden AI threads, screener
    // cards, account forms and select panes was the main source of periodic 170–377ms
    // long tasks when a background snapshot arrived. Hidden views render on entry.
    const view = S.view;
    if (!S.accountsRendered) {
      renderAccounts(false);
      S.accountsRendered = true;
    }
    if (view === "terminal") {
      renderTicker();
      renderMarketCards();
      renderScreener();
    } else if (view === "ai") {
      renderAI();
    } else if (view === "select") {
      if (S.selectTab === "market") renderMarketView({ preserve: true });
      else if (S.selectTab === "factors") renderFactorView();
      else renderShortTerm();
    } else if (view === "trade") {
      renderAccounts(false);
      if (S.tradeTab === "rules") renderRuleTrade();
      else if (S.tradeTab === "strategies" || S.tradeTab === "sim" || S.tradeTab === "review") renderLab();
      else if (S.tradeTab === "bridge") renderBridge();
    }
    renderTabsActive();
    $("footerSources").textContent = `数据：${S.data.meta.source} · 日K：腾讯前复权 · 更新时间 ${fmtDateTime(S.data.meta.updated_at)} · 量化引擎本地计算`;
  }
  function renderTabsActive() {
    const view = VIEW_META[S.view] ? S.view : "terminal";
    if (document.documentElement) document.documentElement.dataset.activeView = view;
    $$(".nav-item[data-view]").forEach((b) => {
      const on = b.dataset.view === view;
      b.classList.toggle("active", on);
      if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    });
    for (const v of ["terminal", "select", "ai", "trade", "profile"]) {
      const el = $(`view-${v}`); if (el) el.classList.toggle("active", v === view);
    }
    $$("#selectTabs [data-select-tab]").forEach((b) => {
      const on = b.dataset.selectTab === S.selectTab;
      b.classList.toggle("active", on); b.setAttribute("aria-selected", on ? "true" : "false");
    });
    $$("#view-select > [data-select-pane]").forEach((p) => { p.hidden = p.dataset.selectPane !== S.selectTab; });
    $$("#tradeTabs [data-trade-tab]").forEach((b) => {
      const on = b.dataset.tradeTab === S.tradeTab;
      b.classList.toggle("active", on); b.setAttribute("aria-selected", on ? "true" : "false");
    });
    $$("#view-trade [data-trade-pane]").forEach((p) => { p.hidden = p.dataset.tradePane !== S.tradeTab; });
    const labFocus = S.tradeTab === "strategies" || S.tradeTab === "sim" || S.tradeTab === "review";
    const labWrap = $("view-lab"); if (labWrap) labWrap.hidden = !labFocus;
    const meta = VIEW_META[view];
    $("pageTitle").textContent = meta[0];
    $("pageSubtitle").textContent = meta[1];
    const main = document.querySelector(".main-area");
    requestAnimationFrame(() => positionNavGlider(main?.dataset.navSource === "boot"));
  }
  // V3.14: remember each page/sub-tab's own scroll position. Switching pages used to call
  // window.scrollTo(0) every time, so coming back always lost the reader's place.
  let PAGE_SCROLL_RESTORE_TOKEN = 0;
  function pageScrollKey(view = S.view, selectTab = S.selectTab, tradeTab = S.tradeTab) {
    if (view === "select") return `select:${selectTab || "market"}`;
    if (view === "trade") return `trade:${tradeTab || "rules"}`;
    return String(view);
  }
  function savePageScroll(view = S.view, selectTab = S.selectTab, tradeTab = S.tradeTab) {
    if (!VIEW_META[view]) return;
    S.pageScroll = S.pageScroll || {};
    S.pageScroll[pageScrollKey(view, selectTab, tradeTab)] = Math.max(0, Math.round(window.scrollY || 0));
  }
  function restorePageScroll(view, key = pageScrollKey(view)) {
    const target = Math.max(0, Math.round((S.pageScroll || {})[key] || 0));
    const token = ++PAGE_SCROLL_RESTORE_TOKEN;
    const apply = (attempt = 0) => {
      if (token !== PAGE_SCROLL_RESTORE_TOKEN || S.view !== view) return;
      const maxY = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      const y = Math.min(target, maxY);
      window.scrollTo({ top: y, behavior: "instant" });
      if (target > maxY + 4 && attempt < 14) {
        // Mobile cards/batches may still be lazy-loading; ask for another batch and re-apply.
        try {
          if (view === "select" && S.selectTab === "market") maybeLoadMoreMarketRows();
        } catch (_) { /* ignore */ }
        window.setTimeout(() => apply(attempt + 1), 28);
      }
    };
    requestAnimationFrame(() => requestAnimationFrame(() => apply(0)));
  }
  function setSelectTab(tab) {
    if (!["market", "factors", "short"].includes(tab)) return;
    if (VIEW_META[S.view]) savePageScroll(S.view, S.selectTab, S.tradeTab);
    S.selectTab = tab;
    if (S.view !== "select") S.view = "select";
    renderTabsActive();
    if (tab === "market") { loadUniverse(); renderMarketView(); }
    else if (tab === "factors") renderFactorView();
    else renderShortTerm();
    restorePageScroll("select", pageScrollKey("select", tab, S.tradeTab));
  }
  function enterTradeTab(tab) {
    if (tab === "rules") {
      renderRuleTrade();
      ensureRuleTradeData();
    } else if (tab === "strategies" || tab === "sim" || tab === "review") {
      if (!S.labLoaded && !S.labBusy) loadLab();
      else renderLab();
    } else if (tab === "paper") {
      if (!isAdmin()) { S.execMode = "conditional"; return; } // member: CSS lock only, no admin API
      renderExecMode();
      if (S.execMode === "conditional") loadConditional(S.condSelectedGroup).catch((e) => toast(`条件单清单刷新失败：${e.message}`, "error"));
      else loadAccounts(S.selectedAccountId).catch((e) => toast(`账户刷新失败：${e.message}`, "error"));
    } else if (tab === "bridge") {
      renderBridge();
      ensureBridgeLoaded();
    }
  }
  function setTradeTab(tab) {
    if (!["rules", "strategies", "sim", "review", "paper", "bridge"].includes(tab)) return;
    if (VIEW_META[S.view]) savePageScroll(S.view, S.selectTab, S.tradeTab);
    if (tab === "paper") S.paperListOnly = false;
    if (tab === "sim") S.simListOnly = false;
    S.tradeTab = tab;
    if (S.view !== "trade") S.view = "trade";
    renderTabsActive();
    enterTradeTab(tab);
    restorePageScroll("trade", pageScrollKey("trade", S.selectTab, tab));
  }
  function switchView(view, options = {}) {
    const previousView = VIEW_META[S.view] ? S.view : null;
    if (previousView) savePageScroll(previousView, S.selectTab, S.tradeTab);
    let module = view, selectTab = null, tradeTab = null;
    if (VIEW_ALIASES[view]) {
      module = VIEW_ALIASES[view][0];
      if (module === "select") selectTab = VIEW_ALIASES[view][1]; else tradeTab = VIEW_ALIASES[view][1];
    }
    if (!VIEW_META[module]) return;
    // V3.9.6: re-entering a module keeps the user's last select/trade sub-tab
    // instead of forcing 全市场选股 / 规则交易 every time (avoids re-paying the
    // heavy 深研因子 / 短线强势 first render and loses fewer scroll positions).
    if (module === "select" && selectTab && ["market", "factors", "short"].includes(selectTab)) S.selectTab = selectTab;
    if (module === "trade") {
      if (tradeTab && ["rules", "strategies", "sim", "review", "paper", "bridge"].includes(tradeTab)) S.tradeTab = tradeTab;
      if (!["rules", "strategies", "sim", "review", "paper", "bridge"].includes(S.tradeTab)) S.tradeTab = "rules";
      if (S.tradeTab === "paper") S.paperListOnly = false;
      if (S.tradeTab === "sim") S.simListOnly = false;
    }
    const source = ["tap", "swipe", "boot"].includes(options.source) ? options.source : "tap";
    const skipContent = Boolean(options.skipContent);
    const preserveSwipe = Boolean(options.preserveSwipe);
    const main = document.querySelector(".main-area");
    if (main) main.classList.remove("swipe-settled");
    if (previousView && previousView !== module) {
      const prevIdx = NAV_ORDER.indexOf(previousView), nextIdx = NAV_ORDER.indexOf(module);
      const dir = typeof options.direction === "number" ? options.direction : (nextIdx >= prevIdx ? 1 : -1);
      if (main) {
        main.dataset.navDirection = dir >= 0 ? "forward" : "backward";
        main.dataset.navSource = source;
      }
      if (!preserveSwipe) {
        resetSwipePreview(true);
        hideSwipeGuardHint(true);
        clearSwipeEdgeFlash();
        SWIPE_ARM = { dir: 0, until: 0 };
      }
    } else if (main) {
      main.dataset.navSource = source;
      if (source === "tap" && !preserveSwipe) {
        resetSwipePreview(true);
        hideSwipeGuardHint(true);
        SWIPE_ARM = { dir: 0, until: 0 };
      }
    }
    if (UI_PREFS.lastView !== module) saveUiPrefs({ lastView: module });
    S.view = module;
    renderTabsActive();
    if (module === "terminal") {
      if (!skipContent) {
        renderTicker();
        renderMarketCards();
        renderScreener();
      }
      window.setTimeout(scheduleSelectPrewarm, 350);
    } else if (module === "select") {
      if (!skipContent) {
        if (S.selectTab === "market") renderMarketView();
        else if (S.selectTab === "factors") renderFactorView();
        else renderShortTerm();
      }
    } else if (module === "ai") {
      // V3.9.6: render cached AI immediately; only fetch history on the first (or unloaded)
      // visit. This removes the boot-path /api/ai/conversations → /api/ai/conversation
      // round-trips and avoids rebuilding the same conversation twice on every entry.
      const refreshAI = () => {
        if (S.view !== "ai") return;
        renderAI();
        if (S.aiHomeBusy) return;
        if (S.conversationsLoaded && S.conversationLoaded) return;
        S.aiHomeBusy = true;
        loadAiHome().catch(() => {}).finally(() => {
          S.aiHomeBusy = false;
          if (S.view === "ai") renderAI();
        });
      };
      // V3.9.4+ swipe polish: a prepared swipe already rendered AI during the drag; refresh the
      // conversation list after the slide settles so DOM rebuilds never compete with the animation.
      if (skipContent) window.setTimeout(refreshAI, SWIPE_RELEASE_MS + 40);
      else if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) refreshAI();
      else requestAnimationFrame(() => requestAnimationFrame(refreshAI));
    } else if (module === "trade") {
      if (!skipContent) enterTradeTab(S.tradeTab);
    } else if (module === "profile") {
      if (!skipContent) renderProfileView();
    }
    if (module === "terminal" && !S.signalReviewLoaded && !S.signalReviewBusy) loadSignalReview();
    if (module === "select") loadUniverse();
    restorePageScroll(module, pageScrollKey(module, S.selectTab, S.tradeTab));
    updateSwipeBoundaryUi();
    if (module === "select" && S.selectTab === "market") requestAnimationFrame(maybeLoadMoreMarketRows);
  }

  // ======================================================================
  // Horizontal swipe between the five main views (mobile).
  //   - At page top, the outgoing and incoming views follow the finger together
  //     on two GPU-composited layers, then share one 240ms ease to finish.
  //   - The first/last page shows a white edge bar and only rubber-bands.
  //   - Horizontally scrollable boards keep native scrolling; the first swipe at
  //     their edge only shows a hint, the next within 3s switches.
  // Vertical scrolling and native horizontal scrolling are never blocked.
  // ======================================================================
  const SWIPE_ARM_WINDOW = 3000;
  const SWIPE_MIN_EDGE = 26;
  const SWIPE_SWITCH_PX = 44;
  const SWIPE_FOLLOW_RATIO = 0.42;
  const SWIPE_MAX_RATIO = 0.90;
  const SWIPE_RELEASE_MS = 240;
  const SWIPE_CANCEL_MS = 220;
  const SWIPE_EASE = "cubic-bezier(.22, 1, .36, 1)";
  let SWIPE_ARM = { dir: 0, until: 0 };
  let SWIPE_HINT_TIMER = 0, SWIPE_ARM_TIMER = 0, SWIPE_EDGE_TIMER = 0;
  let SWIPE_INITIALIZED = false;
  const SWIPE = {
    active: false, startX: 0, startY: 0, dx: 0, dy: 0, startT: 0,
    mode: "idle", dir: 0, hscroll: null, hintShown: false, armed: false, suppressClickUntil: 0,
    dual: false, out: null, peer: null, width: 0, target: "", applied: 0, raf: 0,
    animations: null, leavingEl: null, targetEl: null, animToken: 0,
  };
  const SWIPE_PAGE_LABELS = { terminal: "决策", select: "选股", ai: "AI策略", trade: "交易", profile: "我的" };
  function isSwipeNavEnabled() {
    return Boolean(UI_PREFS.swipeNav)
      && window.matchMedia("(max-width: 800px)").matches
      && (("ontouchstart" in window) || (navigator.maxTouchPoints || 0) > 0);
  }
  function swipePreviewAllowed() {
    return UI_PREFS.motion === "soft" && !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  }
  function canDualSwipePreview() {
    return swipePreviewAllowed() && Math.abs(window.scrollY || 0) <= 6 && !document.querySelector("dialog[open]");
  }
  function nearestHorizontalScroller(target) {
    let node = target instanceof Element ? target : null;
    while (node && node !== document.body && node !== document.documentElement) {
      if (node.nodeType === 1) {
        const ox = window.getComputedStyle(node).overflowX;
        const rect = node.getBoundingClientRect();
        if ((ox === "auto" || ox === "scroll" || ox === "overlay") && rect.width > 20 && rect.height > 20 && node.scrollWidth > node.clientWidth + 6) return node;
      }
      node = node.parentElement;
    }
    return null;
  }
  function swipeTargetAllowed(target) {
    if (!(target instanceof Element)) return false;
    if (document.documentElement.classList.contains("auth-locked")) return false;
    if (document.querySelector("dialog[open]")) return false;
    if ($("stockDrawer")?.classList.contains("open")) return false;
    if (target.closest("#authGate, dialog, .modal, .stock-drawer, .drawer-backdrop, #globalLoading, [data-swipe-ignore], input, textarea, select, button, a, summary, [role='button'], [role='slider'], [contenteditable='true'], canvas, .kline-wrap")) return false;
    return true;
  }
  // Fallback (scrolled / no peer preview): keep the subtle nudge used before.
  function swipePreviewOffset(dx) {
    return Math.sign(dx) * Math.min(26, Math.pow(Math.abs(dx), 0.82) * 0.9);
  }
  function swipePageOffset(dx, dir, width) {
    if (!width) return 0;
    const dist = Math.max(0, -dir * dx);
    const follow = width * SWIPE_FOLLOW_RATIO;
    let travel = Math.min(dist, follow);
    if (dist > follow) {
      // 1:1 with the finger up to ~42% of the page, then gentle resistance to 90%.
      const extra = dist - follow;
      travel += (width * SWIPE_MAX_RATIO - follow) * (1 - Math.exp(-extra / (width * 0.42)));
    }
    return -dir * Math.min(travel, width * SWIPE_MAX_RATIO);
  }
  function swipeBoundaryOffset(dx) {
    return Math.sign(dx) * Math.min(9, Math.abs(dx) * 0.12);
  }
  function setSwipeX(el, x) {
    if (el) el.style.transform = `translate3d(${x.toFixed(1)}px, 0, 0)`;
  }
  function clearSwipeEl(el) {
    if (!el) return;
    el.classList.remove("swipe-peer", "swipe-leaving");
    for (const prop of ["transform", "will-change", "position", "left", "top", "width", "pointer-events", "z-index", "display"]) {
      el.style.removeProperty(prop);
    }
  }
  function finalizeSwipeVisuals(cancelAnimations = true) {
    SWIPE.animToken += 1;
    if (cancelAnimations && SWIPE.animations) {
      for (const anim of SWIPE.animations) { try { anim.cancel(); } catch (_) { /* already finished */ } }
    }
    SWIPE.animations = null;
    if (SWIPE.raf) { cancelAnimationFrame(SWIPE.raf); SWIPE.raf = 0; }
    const leaving = SWIPE.leavingEl, out = SWIPE.out, peer = SWIPE.peer, targetEl = SWIPE.targetEl;
    SWIPE.leavingEl = null; SWIPE.out = null; SWIPE.peer = null; SWIPE.targetEl = null;
    for (const el of [leaving, out, peer]) if (el) clearSwipeEl(el);
    if (targetEl) {
      clearSwipeEl(targetEl);
      targetEl.style.removeProperty("--view-enter-x");
    }
    const main = document.querySelector(".main-area");
    if (main) main.classList.remove("is-swiping", "is-swipe-releasing");
    SWIPE.dual = false; SWIPE.width = 0; SWIPE.target = ""; SWIPE.applied = 0;
  }
  // The old helper name is kept as the single cleanup entry for non-gesture callers
  // (switchView, motion preference changes, resize/visibility cancellation).
  function resetSwipePreview() {
    finalizeSwipeVisuals(true);
  }
  function beginSwipeLayer() {
    const main = document.querySelector(".main-area"), out = $("view-" + S.view);
    if (!main || !out) return false;
    main.classList.add("is-swiping");
    SWIPE.out = out;
    out.style.willChange = "transform";
    return true;
  }
  function prepareSwipeTargetContent(target) {
    // Render into the still-hidden target view, mirroring switchView's content step without
    // touching active navigation/tab state. Deliberately no AI rebuild here (it is deferred).
    if (target === "terminal") {
      // Terminal is the leftmost page (only reachable by swiping back), and its content
      // is no longer rebuilt while hidden by renderAll.
      renderTicker();
      renderMarketCards();
      renderScreener();
    } else if (target === "select") {
      if (S.selectTab === "market") renderMarketView();
      else if (S.selectTab === "factors") renderFactorView();
      else renderShortTerm();
    } else if (target === "ai") {
      renderAI();
    } else if (target === "trade") {
      enterTradeTab(S.tradeTab);
    } else if (target === "profile") {
      renderProfileView();
    }
  }
  function startDualSwipePreview(dir) {
    if (!canDualSwipePreview()) return false;
    const idx = NAV_ORDER.indexOf(S.view), target = NAV_ORDER[idx + dir];
    if (!target) return false;
    const out = $("view-" + S.view), peer = $("view-" + target), main = document.querySelector(".main-area");
    if (!out || !peer || !main || typeof out.animate !== "function") return false;
    try { prepareSwipeTargetContent(target); }
    catch (error) { console.warn("prepareSwipeTargetContent", error); return false; }
    main.classList.add("is-swiping");
    const left = out.offsetLeft, top = out.offsetTop, width = out.offsetWidth;
    if (!width) { main.classList.remove("is-swiping"); return false; }
    SWIPE.dual = true; SWIPE.out = out; SWIPE.peer = peer; SWIPE.width = width; SWIPE.target = target;
    peer.classList.add("swipe-peer");
    peer.style.position = "absolute";
    peer.style.left = `${left}px`;
    peer.style.top = `${top}px`;
    peer.style.width = `${width}px`;
    peer.style.pointerEvents = "none";
    peer.style.willChange = "transform";
    peer.style.display = "block";
    out.style.willChange = "transform";
    applySwipePreview(swipePageOffset(SWIPE.dx, dir, width));
    return true;
  }
  function applySwipePreview(offset) {
    if (!swipePreviewAllowed()) return;
    const out = SWIPE.out || $("view-" + S.view);
    if (!out) return;
    if (SWIPE.dual && SWIPE.peer) {
      setSwipeX(out, offset);
      setSwipeX(SWIPE.peer, offset + SWIPE.dir * SWIPE.width);
    } else {
      setSwipeX(out, offset);
    }
    SWIPE.applied = offset;
  }
  function flushSwipePreview() {
    if (SWIPE.raf) { cancelAnimationFrame(SWIPE.raf); SWIPE.raf = 0; }
    if (!swipePreviewAllowed()) return;
    if (SWIPE.mode === "page") {
      applySwipePreview(SWIPE.dual ? swipePageOffset(SWIPE.dx, SWIPE.dir, SWIPE.width) : swipePreviewOffset(SWIPE.dx));
    } else if (SWIPE.mode === "boundary") {
      applySwipePreview(swipeBoundaryOffset(SWIPE.dx));
    }
  }
  function scheduleSwipePreviewFrame() {
    if (SWIPE.raf) return;
    SWIPE.raf = requestAnimationFrame(() => {
      SWIPE.raf = 0;
      if (!SWIPE.active || !swipePreviewAllowed()) return;
      if (SWIPE.mode === "page") applySwipePreview(SWIPE.dual ? swipePageOffset(SWIPE.dx, SWIPE.dir, SWIPE.width) : swipePreviewOffset(SWIPE.dx));
      else if (SWIPE.mode === "boundary") applySwipePreview(swipeBoundaryOffset(SWIPE.dx));
    });
  }
  function updateSwipeBoundaryUi() {
    const root = document.documentElement;
    const enabled = isSwipeNavEnabled();
    const idx = NAV_ORDER.indexOf(S.view);
    root.classList.toggle("swipe-nav-off", !UI_PREFS.swipeNav);
    root.classList.toggle("swipe-at-first", enabled && idx === 0);
    root.classList.toggle("swipe-at-last", enabled && idx === NAV_ORDER.length - 1);
    if (!enabled) {
      clearSwipeEdgeFlash();
      hideSwipeGuardHint(true);
    }
  }
  function setSwipeEdgeFlash(side) {
    const root = document.documentElement;
    const cls = side === "left" ? "swipe-edge-left" : "swipe-edge-right";
    if (root.classList.contains(cls)) return;
    root.classList.remove("swipe-edge-left", "swipe-edge-right");
    root.classList.add(cls);
    clearTimeout(SWIPE_EDGE_TIMER); SWIPE_EDGE_TIMER = 0;
  }
  function fadeSwipeEdgeFlash(delay = 280) {
    clearTimeout(SWIPE_EDGE_TIMER);
    SWIPE_EDGE_TIMER = window.setTimeout(() => {
      document.documentElement.classList.remove("swipe-edge-left", "swipe-edge-right");
      SWIPE_EDGE_TIMER = 0;
    }, delay);
  }
  function clearSwipeEdgeFlash() {
    clearTimeout(SWIPE_EDGE_TIMER); SWIPE_EDGE_TIMER = 0;
    document.documentElement.classList.remove("swipe-edge-left", "swipe-edge-right");
  }
  function armSwipeGuard(dir) {
    SWIPE_ARM = { dir, until: performance.now() + SWIPE_ARM_WINDOW };
    clearTimeout(SWIPE_ARM_TIMER);
    SWIPE_ARM_TIMER = window.setTimeout(() => {
      if (SWIPE_ARM.dir === dir && performance.now() >= SWIPE_ARM.until - 20) SWIPE_ARM = { dir: 0, until: 0 };
      SWIPE_ARM_TIMER = 0;
    }, SWIPE_ARM_WINDOW + 30);
  }
  function showSwipeGuardHint(dir) {
    const hint = $("swipeGuardHint"), text = $("swipeGuardText");
    if (!hint || !text) return;
    const idx = NAV_ORDER.indexOf(S.view) + dir;
    const label = SWIPE_PAGE_LABELS[NAV_ORDER[idx]] || "";
    text.textContent = `再${dir > 0 ? "左" : "右"}滑一次${label ? " · 切到「" + label + "」" : " · 切换板块"}`;
    hint.classList.toggle("is-prev", dir < 0);
    hint.classList.toggle("is-next", dir > 0);
    const reveal = hint.hidden || !hint.classList.contains("show");
    hint.hidden = false;
    if (reveal) { void hint.offsetWidth; hint.classList.add("show"); }
    clearTimeout(SWIPE_HINT_TIMER);
    SWIPE_HINT_TIMER = window.setTimeout(() => { hideSwipeGuardHint(); }, SWIPE_ARM_WINDOW);
  }
  function hideSwipeGuardHint(immediate = false) {
    clearTimeout(SWIPE_HINT_TIMER); SWIPE_HINT_TIMER = 0;
    clearTimeout(SWIPE_ARM_TIMER); SWIPE_ARM_TIMER = 0;
    SWIPE_ARM = { dir: 0, until: 0 };
    const hint = $("swipeGuardHint"); if (!hint) return;
    hint.classList.remove("show");
    if (immediate) { hint.hidden = true; return; }
    SWIPE_HINT_TIMER = window.setTimeout(() => {
      hint.hidden = true; SWIPE_HINT_TIMER = 0;
    }, 240);
  }
  function enterSwipePageMode(armed) {
    SWIPE.mode = "page"; SWIPE.armed = Boolean(armed);
    if (!swipePreviewAllowed()) return;
    if (!SWIPE.dual) startDualSwipePreview(SWIPE.dir);
    if (SWIPE.dual) {
      const main = document.querySelector(".main-area");
      if (main) main.classList.add("is-swiping");
    } else if (!beginSwipeLayer()) return;
    applySwipePreview(SWIPE.dual ? swipePageOffset(SWIPE.dx, SWIPE.dir, SWIPE.width) : swipePreviewOffset(SWIPE.dx));
  }
  function enterSwipeBoundaryMode(dir) {
    SWIPE.mode = "boundary";
    SWIPE_ARM = { dir: 0, until: 0 };
    hideSwipeGuardHint(true);
    setSwipeEdgeFlash(dir > 0 ? "right" : "left");
    if (!swipePreviewAllowed()) return;
    if (!beginSwipeLayer()) return;
    applySwipePreview(swipeBoundaryOffset(SWIPE.dx));
  }
  function settleSwipeBack() {
    const main = document.querySelector(".main-area");
    // Keep the current active view from replaying viewSettle after the canvas is released.
    if (main) main.classList.add("swipe-settled");
    const out = SWIPE.out, peer = SWIPE.peer, dual = SWIPE.dual, dir = SWIPE.dir, width = SWIPE.width, off = SWIPE.applied;
    if (!out || typeof out.animate !== "function" || (!off && !dual)) { finalizeSwipeVisuals(true); return; }
    const outStart = out.style.transform || "translate3d(0px, 0, 0)";
    const peerStart = peer?.style.transform || `translate3d(${(dir * width).toFixed(1)}px, 0, 0)`;
    const animations = [out.animate(
      [{ transform: outStart }, { transform: "translate3d(0px, 0, 0)" }],
      { duration: SWIPE_CANCEL_MS, easing: SWIPE_EASE, fill: "both" },
    )];
    if (dual && peer) {
      animations.push(peer.animate(
        [{ transform: peerStart }, { transform: `translate3d(${(dir * width).toFixed(1)}px, 0, 0)` }],
        { duration: SWIPE_CANCEL_MS, easing: SWIPE_EASE, fill: "both" },
      ));
    }
    SWIPE.animations = animations;
    const token = SWIPE.animToken;
    Promise.all(animations.map((a) => a.finished.catch(() => null))).then(() => {
      if (token === SWIPE.animToken) finalizeSwipeVisuals(true);
    });
  }
  function commitDualSwipe(target, dir) {
    const out = SWIPE.out, peer = SWIPE.peer, width = SWIPE.width, off = SWIPE.applied;
    const main = document.querySelector(".main-area");
    if (!out || !peer || !main || typeof out.animate !== "function") {
      finalizeSwipeVisuals(true);
      hideSwipeGuardHint(true);
      clearSwipeEdgeFlash();
      SWIPE_ARM = { dir: 0, until: 0 };
      switchView(target, { source: "swipe", direction: dir });
      return;
    }
    const token = SWIPE.animToken;
    const left = out.offsetLeft, top = out.offsetTop, w = out.offsetWidth;
    const startTarget = off + dir * width, endOut = -dir * width;
    hideSwipeGuardHint(true); clearSwipeEdgeFlash(); SWIPE_ARM = { dir: 0, until: 0 };
    // The outgoing page stays visible as an absolutely-positioned overlay while both pages
    // finish the same 240ms slide; the incoming page gets a matching CSS viewSwipeIn from
    // its current off-screen offset (inline --view-enter-x overrides the default 13px).
    main.classList.remove("is-swiping");
    main.classList.add("is-swipe-releasing");
    out.classList.add("swipe-leaving");
    out.style.position = "absolute";
    out.style.left = `${left}px`;
    out.style.top = `${top}px`;
    out.style.width = `${w}px`;
    out.style.zIndex = "3";
    out.style.pointerEvents = "none";
    out.style.willChange = "transform";
    out.style.transform = `translate3d(${off.toFixed(1)}px, 0, 0)`;
    clearSwipeEl(peer);
    peer.style.setProperty("--view-enter-x", `${startTarget.toFixed(1)}px`);
    SWIPE.out = null; SWIPE.peer = null; SWIPE.leavingEl = out; SWIPE.targetEl = peer; SWIPE.dual = false;
    const outAnim = out.animate([
      { transform: `translate3d(${off.toFixed(1)}px, 0, 0)` },
      { transform: `translate3d(${endOut.toFixed(1)}px, 0, 0)` },
    ], { duration: SWIPE_RELEASE_MS, easing: SWIPE_EASE, fill: "both" });
    SWIPE.animations = [outAnim];
    // Commit navigation state immediately (title, nav glider, tabs) without re-rendering the
    // prepared content; preserveSwipe tells switchView this is a live two-page transition.
    switchView(target, { source: "swipe", direction: dir, skipContent: true, preserveSwipe: true });
    const finish = () => {
      if (token !== SWIPE.animToken) return;
      finalizeSwipeVisuals(true);
    };
    outAnim.finished.then(() => window.setTimeout(finish, 24)).catch(() => { if (token === SWIPE.animToken) finalizeSwipeVisuals(true); });
    window.setTimeout(() => { if (token === SWIPE.animToken) finish(); }, SWIPE_RELEASE_MS + 160);
  }
  function resetSwipeTracking() {
    SWIPE.active = false; SWIPE.mode = "idle"; SWIPE.dir = 0; SWIPE.hscroll = null;
    SWIPE.dx = 0; SWIPE.dy = 0; SWIPE.startX = 0; SWIPE.startY = 0; SWIPE.startT = 0;
    SWIPE.hintShown = false; SWIPE.armed = false;
  }
  function cancelSwipeGesture() {
    if (SWIPE.active) {
      const main = document.querySelector(".main-area");
      if (main) main.classList.add("swipe-settled");
    }
    finalizeSwipeVisuals(true);
    resetSwipeTracking();
    clearSwipeEdgeFlash();
  }
  function onSwipeTouchStart(event) {
    if (!isSwipeNavEnabled() || SWIPE.active) return;
    // Re-grabbing during a settle/leave animation cancels that decoration immediately; the
    // committed target is already active, so the next gesture starts from a clean state.
    finalizeSwipeVisuals(true);
    if (event.touches?.length !== 1) return;
    if (!swipeTargetAllowed(event.target)) return;
    const t = event.touches[0];
    SWIPE.active = true; SWIPE.startX = t.clientX; SWIPE.startY = t.clientY;
    SWIPE.dx = 0; SWIPE.dy = 0; SWIPE.startT = performance.now();
    SWIPE.mode = "pending"; SWIPE.dir = 0; SWIPE.armed = false; SWIPE.hintShown = false;
    SWIPE.hscroll = nearestHorizontalScroller(event.target);
  }
  function onSwipeTouchMove(event) {
    if (!SWIPE.active) return;
    if (event.touches?.length !== 1) { cancelSwipeGesture(); return; }
    const t = event.touches[0];
    const dx = t.clientX - SWIPE.startX, dy = t.clientY - SWIPE.startY;
    SWIPE.dx = dx; SWIPE.dy = dy;
    const mode = SWIPE.mode;
    if (mode === "abort" || mode === "free") return;
    if (mode === "pending") {
      const adx = Math.abs(dx), ady = Math.abs(dy);
      if (adx < 9 && ady < 9) return;
      if (ady >= adx * 0.9) { SWIPE.mode = "abort"; return; }
      const dir = dx < 0 ? 1 : -1;
      SWIPE.dir = dir;
      const idx = NAV_ORDER.indexOf(S.view);
      const targetIdx = idx + dir;
      const atPageBoundary = targetIdx < 0 || targetIdx >= NAV_ORDER.length;
      const scroller = SWIPE.hscroll;
      if (scroller) {
        const max = Math.max(0, scroller.scrollWidth - scroller.clientWidth);
        const outward = dir === 1 ? scroller.scrollLeft >= max - 2 : scroller.scrollLeft <= 2;
        if (!outward) { SWIPE.mode = "free"; return; }
        if (event.cancelable) event.preventDefault();
        if (atPageBoundary) { enterSwipeBoundaryMode(dir); return; }
        if (SWIPE_ARM.dir === dir && performance.now() < SWIPE_ARM.until) {
          hideSwipeGuardHint(true);
          enterSwipePageMode(true);
          return;
        }
        if (Math.abs(dx) >= SWIPE_MIN_EDGE) {
          SWIPE.mode = "guard";
          if (!SWIPE.hintShown) { showSwipeGuardHint(dir); SWIPE.hintShown = true; }
        } else {
          SWIPE.mode = "guard-pending";
        }
        return;
      }
      if (atPageBoundary) {
        if (event.cancelable) event.preventDefault();
        enterSwipeBoundaryMode(dir);
        return;
      }
      if (event.cancelable) event.preventDefault();
      enterSwipePageMode(false);
      return;
    }
    if (mode === "guard-pending") {
      if (event.cancelable) event.preventDefault();
      if (Math.abs(dx) >= SWIPE_MIN_EDGE) {
        SWIPE.mode = "guard";
        if (!SWIPE.hintShown) { showSwipeGuardHint(SWIPE.dir); SWIPE.hintShown = true; }
      }
      return;
    }
    if (mode === "guard") { if (event.cancelable) event.preventDefault(); return; }
    if (mode === "page") {
      if (event.cancelable) event.preventDefault();
      scheduleSwipePreviewFrame();
      return;
    }
    if (mode === "boundary") {
      if (event.cancelable) event.preventDefault();
      setSwipeEdgeFlash(SWIPE.dir > 0 ? "right" : "left");
      scheduleSwipePreviewFrame();
    }
  }
  function onSwipeTouchEnd(event) {
    if (!SWIPE.active) return;
    const t = event.changedTouches?.[0];
    if (t) { SWIPE.dx = t.clientX - SWIPE.startX; SWIPE.dy = t.clientY - SWIPE.startY; }
    const mode = SWIPE.mode, dir = SWIPE.dir, armed = SWIPE.armed;
    const effective = dir ? dir * (-SWIPE.dx) : 0;
    const absDx = Math.abs(SWIPE.dx);
    const elapsed = Math.max(1, performance.now() - SWIPE.startT);
    const velocity = Math.max(0, effective) / elapsed;
    const shouldSuppress = absDx > 12 || ["free", "guard", "guard-pending", "page", "boundary"].includes(mode);
    if (shouldSuppress) SWIPE.suppressClickUntil = performance.now() + 420;
    const idx = NAV_ORDER.indexOf(S.view);
    const target = (mode === "page" && dir) ? NAV_ORDER[idx + dir] : null;
    const switchNow = mode === "page" && target && (effective >= SWIPE_SWITCH_PX || (effective >= 24 && velocity >= 0.55));
    if (switchNow) {
      if (SWIPE.dual) {
        flushSwipePreview();
        resetSwipeTracking();
        commitDualSwipe(target, dir);
        return;
      }
      resetSwipePreview();
      hideSwipeGuardHint(true);
      clearSwipeEdgeFlash();
      SWIPE_ARM = { dir: 0, until: 0 };
      resetSwipeTracking();
      switchView(target, { source: "swipe", direction: dir });
      return;
    }
    if (mode === "guard" || (mode === "guard-pending" && effective >= SWIPE_MIN_EDGE)) {
      resetSwipePreview();
      resetSwipeTracking();
      armSwipeGuard(dir);
      showSwipeGuardHint(dir);
      return;
    }
    if (mode === "boundary") {
      flushSwipePreview();
      resetSwipeTracking();
      settleSwipeBack();
      fadeSwipeEdgeFlash(280);
      return;
    }
    if (mode === "page") {
      flushSwipePreview();
      resetSwipeTracking();
      settleSwipeBack();
      if (armed) { armSwipeGuard(dir); showSwipeGuardHint(dir); }
      return;
    }
    resetSwipePreview();
    resetSwipeTracking();
  }
  function onSwipeTouchCancel() {
    if (!SWIPE.active) return;
    flushSwipePreview();
    resetSwipeTracking();
    settleSwipeBack();
    fadeSwipeEdgeFlash(120);
  }
  function initSwipeGestures() {
    if (SWIPE_INITIALIZED) return;
    SWIPE_INITIALIZED = true;
    document.addEventListener("touchstart", onSwipeTouchStart, { passive: true });
    document.addEventListener("touchmove", onSwipeTouchMove, { passive: false });
    document.addEventListener("touchend", onSwipeTouchEnd, { passive: true });
    document.addEventListener("touchcancel", onSwipeTouchCancel, { passive: true });
    // Swiping across a table row must not open the stock drawer / trigger a card click.
    document.addEventListener("click", (event) => {
      if (SWIPE.suppressClickUntil && performance.now() <= SWIPE.suppressClickUntil) {
        SWIPE.suppressClickUntil = 0;
        event.preventDefault();
        event.stopPropagation();
      }
    }, true);
    // A genuine tap after a guarded swipe cancels the "swipe again" window.
    document.addEventListener("click", () => {
      if (!SWIPE.active) hideSwipeGuardHint(true);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !SWIPE.active) hideSwipeGuardHint(true);
    });
    window.addEventListener("resize", () => {
      if (SWIPE.active) cancelSwipeGesture();
      updateSwipeBoundaryUi();
    }, { passive: true });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) { cancelSwipeGesture(); hideSwipeGuardHint(true); }
    });
    updateSwipeBoundaryUi();
  }

  // ======================================================================
  // V3.9.5 native-feel pull-to-refresh. Pulling down at the very top of a main page syncs the
  // latest published market snapshot from the server (the backend owns the refresh schedule).
  // It is independent of the horizontal swipe preference and never triggers on controls or
  // inside horizontally scrollable boards.
  // ======================================================================
  const PULL_THRESHOLD = 64;
  const PULL_STATE = { active: false, pulling: false, startX: 0, startY: 0, raw: 0, busy: false, hideTimer: 0 };
  function showPullProgress(raw) {
    const el = $("pullRefresh"), txt = $("pullRefreshText");
    if (!el || !txt) return;
    clearTimeout(PULL_STATE.hideTimer); PULL_STATE.hideTimer = 0;
    el.hidden = false;
    el.classList.add("is-visible");
    el.classList.remove("is-loading", "is-done");
    el.style.setProperty("--pull-y", `${Math.min(56, Math.max(0, raw * 0.42)).toFixed(1)}px`);
    el.style.setProperty("--pull-progress", `${Math.min(1, raw / PULL_THRESHOLD).toFixed(3)}`);
    txt.textContent = raw >= PULL_THRESHOLD ? "松手同步最新行情" : "下拉同步最新行情";
  }
  function showPullStatus(text, loading, ok) {
    const el = $("pullRefresh"), txt = $("pullRefreshText");
    if (!el || !txt) return;
    clearTimeout(PULL_STATE.hideTimer); PULL_STATE.hideTimer = 0;
    el.hidden = false;
    el.classList.add("is-visible");
    el.classList.toggle("is-loading", loading);
    el.classList.toggle("is-done", ok);
    el.style.setProperty("--pull-y", "56px");
    el.style.setProperty("--pull-progress", "1");
    txt.textContent = text;
  }
  function hidePullIndicator(delay = 0) {
    clearTimeout(PULL_STATE.hideTimer); PULL_STATE.hideTimer = 0;
    const el = $("pullRefresh");
    const hide = () => {
      if (el) {
        el.hidden = true;
        el.classList.remove("is-visible", "is-loading", "is-done");
        el.style.removeProperty("--pull-y");
        el.style.removeProperty("--pull-progress");
      }
      PULL_STATE.hideTimer = 0;
      PULL_STATE.busy = false;
    };
    if (delay > 0) PULL_STATE.hideTimer = window.setTimeout(hide, delay);
    else hide();
  }
  async function syncLatestMarketForPull() {
    const head = await api("/api/market/meta");
    const hm = head.meta || {};
    const changed = Boolean(hm.fetched_at && hm.fetched_at !== S.data?.meta?.fetched_at);
    const stateChanged = Boolean(head.market_status && S.data?.market_status && (head.market_status.state !== S.data.market_status.state || head.market_status.label !== S.data.market_status.label));
    if (!changed && !stateChanged) return "latest";
    const fresh = await api("/api/market?lite=1");
    const previousUniverse = S.data?.universe || [];
    const previousAi = S.data?.ai;
    S.data = fresh;
    if (previousUniverse.length) {
      S.data.universe = previousUniverse;
      S.data.meta = { ...(S.data.meta || {}), universe_omitted: false };
    }
    if (previousAi && fresh.ai && previousAi.id === fresh.ai.id) S.data.ai = previousAi;
    cacheMarketLite();
    if (!document.querySelector("dialog[open]")) renderAll();
    if (universeNeededNow() && S.universeFetchedAt !== (S.data.meta?.fetched_at || "")) loadUniverse();
    return "updated";
  }
  async function triggerPullRefresh() {
    if (PULL_STATE.busy) return;
    PULL_STATE.busy = true;
    showPullStatus("正在同步最新行情…", true, false);
    let text = "行情已是最新", ok = true;
    try {
      const result = await syncLatestMarketForPull();
      text = result === "updated" ? "行情已更新" : "行情已是最新";
    } catch (_) {
      ok = false;
      text = "同步失败，请稍后重试";
    }
    showPullStatus(text, false, ok);
    hidePullIndicator(750);
  }
  function resetPullTracking() {
    PULL_STATE.active = false; PULL_STATE.pulling = false; PULL_STATE.raw = 0;
  }
  function onPullTouchStart(event) {
    if (PULL_STATE.active || PULL_STATE.busy || SWIPE.committing) return;
    if (window.scrollY > 0 || event.touches?.length !== 1) return;
    if (!swipeTargetAllowed(event.target)) return;
    if (nearestHorizontalScroller(event.target)) return;
    const t = event.touches[0];
    PULL_STATE.active = true; PULL_STATE.pulling = false; PULL_STATE.startX = t.clientX; PULL_STATE.startY = t.clientY; PULL_STATE.raw = 0;
  }
  function onPullTouchMove(event) {
    if (!PULL_STATE.active) return;
    if (event.touches?.length !== 1) {
      if (PULL_STATE.pulling) hidePullIndicator();
      resetPullTracking();
      return;
    }
    const t = event.touches[0];
    const dx = t.clientX - PULL_STATE.startX, dy = t.clientY - PULL_STATE.startY;
    if (!PULL_STATE.pulling) {
      if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
      if (window.scrollY > 0 || dy <= 0 || Math.abs(dx) >= Math.abs(dy) * 0.9) { PULL_STATE.active = false; return; }
      PULL_STATE.pulling = true;
    }
    if (event.cancelable) event.preventDefault();
    PULL_STATE.raw = Math.max(0, dy);
    showPullProgress(PULL_STATE.raw);
  }
  function onPullTouchEnd() {
    if (!PULL_STATE.active) return;
    const wasPulling = PULL_STATE.pulling, raw = PULL_STATE.raw;
    resetPullTracking();
    if (!wasPulling) return;
    SWIPE.suppressClickUntil = performance.now() + 300;
    if (raw >= PULL_THRESHOLD && window.scrollY <= 0) triggerPullRefresh();
    else hidePullIndicator();
  }
  function onPullTouchCancel() {
    if (!PULL_STATE.active) return;
    resetPullTracking();
    hidePullIndicator();
  }
  function initPullToRefresh() {
    if (!(("ontouchstart" in window) || (navigator.maxTouchPoints || 0) > 0)) return;
    document.addEventListener("touchstart", onPullTouchStart, { passive: true });
    document.addEventListener("touchmove", onPullTouchMove, { passive: false });
    document.addEventListener("touchend", onPullTouchEnd, { passive: true });
    document.addEventListener("touchcancel", onPullTouchCancel, { passive: true });
  }

  // ======================================================================
  // V3.8 · 选股 → 短线强势（只读观察；数据来自 /api/market.short_term）
  // 不构成买入推荐、不进入自动买入/下单，展示真实历史样本与风险标签。
  // ======================================================================
  function riskTagsHtml(flags, max = 4) {
    const list = Array.isArray(flags) ? flags.filter((x) => x !== null && x !== undefined && String(x).trim()) : [];
    if (!list.length) return "";
    const shown = list.slice(0, max), rest = list.length - shown.length;
    return `<span class="risk-tags">${shown.map((f) => `<span class="risk-flag">${esc(f)}</span>`).join("")}${rest > 0 ? `<span class="risk-more" title="${esc(list.slice(max).join("；"))}">+${rest}</span>` : ""}</span>`;
  }
  function advRiskFlags(item) { return Array.isArray(item?.risk_flags) ? item.risk_flags.filter(Boolean) : []; }
  function advOverheat(item) { return num(item?.overheat_penalty); }
  // V3.14: momentum + contextual chip structure are soft risk deductions, never a hard block.
  function advRiskLevel(item) {
    const raw = String(item?.risk_level || "").toLowerCase();
    if (raw === "normal" || raw === "watch" || raw === "high") return raw;
    const over = advOverheat(item), flags = advRiskFlags(item);
    if ((over !== null && over >= 3) || flags.length >= 3) return "high";
    if ((over !== null && over > 0) || flags.length) return "watch";
    return "normal";
  }
  function advRiskLevelLabel(item) { return { normal: "正常", watch: "偏热观察", high: "高风险" }[advRiskLevel(item)] || "正常"; }
  function advPositionMult(item) {
    const n = num(item?.position_multiplier);
    return n !== null ? n : (advRiskLevel(item) === "high" ? 0.5 : 1.0);
  }
  function advEntryNote(item) {
    const own = String(item?.entry_note || "").trim();
    return own || "短线急涨与筹码结构只做风险提示与执行分降权，不硬性拦截；次日开盘涨停/一字无法买入。高开>7%历史赔率偏负，默认谨慎/放弃，不是强制禁令；5%–7%可减仓观察；若仍参与追高，应自行重算仓位与止损。";
  }
  function advIsHot(item) { return advRiskLevel(item) !== "normal" || advRiskFlags(item).length > 0; }
  function advHeatText(item) { return advEntryNote(item); }
  function chipRiskContextHtml(item) {
    const cr = item?.chip_risk || {};
    if (!cr.available) return "";
    const reasons = Array.isArray(cr.reasons) ? cr.reasons.join(" ") : "";
    if (advRiskLevel(item) !== "high" && cr.context === "low_locked_high_profit") {
      return `<span class="heat-flag good" title="${esc(reasons)}">${esc(cr.label || "低位高获利·筹码锁定")}</span>`;
    }
    return "";
  }
  function advRiskChipsHtml(item, maxFlags = 2) {
    const flags = advRiskFlags(item), lvl = advRiskLevel(item), mult = advPositionMult(item);
    const chips = [];
    const entry = advEntryNote(item);
    if (lvl === "high") chips.push(`<span class="heat-flag danger" title="${esc(`风险等级：高（短线急涨/高位筹码结构，软扣分不硬拦截）；建议单笔仓位减半。${entry}`)}">高风险${mult < 1 ? " · 半仓" : ""}</span>`);
    else if (lvl === "watch") chips.push(`<span class="heat-flag" title="${esc(`风险等级：偏热观察（软扣分，不硬性拦截）。${entry}`)}">偏热观察${mult < 1 ? " · 半仓" : ""}</span>`);
    else if (mult < 1) chips.push(`<span class="heat-flag danger" title="建议单笔仓位减半">仓位减半</span>`);
    return `<span class="risk-cell-tags">${chips.join("")}${riskTagsHtml(flags, maxFlags)}${chipRiskContextHtml(item)}</span>`;
  }
  function advScoreLine(item) {
    const parts = [];
    const over = advOverheat(item), action = num(item?.action_score), fin = num(item?.final_score);
    if (fin !== null) parts.push(`综合 ${fin.toFixed(1)}`);
    if (action !== null) parts.push(`执行 ${action.toFixed(1)}`);
    if (over !== null) parts.push(`风险扣 ${over.toFixed(1)}`);
    return parts;
  }
  function shortLegalTag(x) {
    const b = num(x?.boards) ?? 1;
    const raw = x?.tag ? String(x.tag) : (b <= 1 ? "首板" : (b === 2 ? "2板" : "高标"));
    const cls = b <= 1 ? "b1" : (b === 2 ? "b2" : "b3");
    return `<span class="lu-badge ${cls}" title="连板 ${b} 板">${esc(raw)}</span>`;
  }
  function shortLimitUpSorted(list) {
    return (Array.isArray(list) ? list : []).map((x, i) => ({ x, i })).sort((a, b) => {
      const ab = num(a.x.boards) ?? 1, bb = num(b.x.boards) ?? 1;
      const af = ab <= 1 ? 0 : 1, bf = bb <= 1 ? 0 : 1;
      if (af !== bf) return af - bf; // 首板优先展示
      if (ab !== bb) return ab - bb;
      const as = num(a.x.seal_wan) ?? -1, bs = num(b.x.seal_wan) ?? -1;
      return (bs - as) || (a.i - b.i);
    }).map((o) => o.x);
  }
  function shortWanToYi(v) { const n = num(v); return n === null ? "—" : `${(n / 10000).toFixed(2)}亿`; }
  function setShortTab(tab) {
    if (!["momentum", "limit-up"].includes(tab)) return;
    S.shortTab = tab;
    renderShortTerm();
  }
  function renderShortTerm() {
    const root = $("shortTermRoot"); if (!root) return;
    const d = S.data;
    if (!d) { root.innerHTML = `<div class="panel lab-loading">正在加载市场快照与短线强势数据…</div>`; return; }
    const st = d.short_term;
    if (!st || typeof st !== "object") {
      root.innerHTML = `<div class="panel short-empty">
        <span class="panel-eyebrow">SHORT-TERM STRENGTH · NO DATA</span>
        <h3>当前市场快照还没有“短线强势”数据</h3>
        <p>可能是后端尚未刷新出 <code>short_term</code> 字段，或当前读取的是旧缓存。请刷新全市场后再试；本页不会用旧数据或假数据填充。</p>
        <div class="short-empty-actions"><button type="button" class="btn btn-outline" data-short-refresh>刷新全市场</button><button type="button" class="btn btn-quiet" data-view="terminal">回决策页</button></div>
      </div>`;
      return;
    }
    const shortKey = `${marketDataSignature()}|${S.shortTab}|${st.meta?.generated_at || ""}|${st.meta?.trade_date || ""}|${(st.momentum || []).length}|${(st.limit_up || []).length}|${(d.high_board?.plans || []).length}|${d.high_board?.heat?.k_step ?? ""}|${(d.limitup_watch?.top20 || []).length}|${d.limitup_watch?.generated_at || ""}`;
    if (S.shortRenderedKey === shortKey && root.children.length) return;
    S.shortRenderedKey = shortKey;
    const meta = st.meta || {}, zt = meta.zt_stats || {}, bt = meta.first_board_backtest || {};
    const momentum = (Array.isArray(st.momentum) ? st.momentum : []).slice().sort((a, b) => (num(b.short_score) ?? -1) - (num(a.short_score) ?? -1));
    const limitUp = shortLimitUpSorted(st.limit_up);
    const boards = zt.boards_distribution || {};
    const boardKeys = Object.keys(boards);
    let firstN = num(boards["1"]), secondN = num(boards["2"]);
    let highN = boardKeys.filter((k) => Number(k) >= 3).reduce((sum, k) => sum + (num(boards[k]) || 0), 0);
    if (!boardKeys.length) {
      const bs = limitUp.map((x) => num(x.boards) ?? 1);
      firstN = bs.filter((b) => b === 1).length; secondN = bs.filter((b) => b === 2).length; highN = bs.filter((b) => b >= 3).length;
    }
    firstN = firstN ?? 0; secondN = secondN ?? 0; highN = highN ?? 0;
    const totalUp = num(zt.limit_up_count) ?? limitUp.length;
    const maxBoards = num(zt.max_boards) ?? Math.max(1, ...limitUp.map((x) => num(x.boards) ?? 1), 1);
    const prevN = num(zt.prev_limit_up_count), prevAvg = num(zt.prev_limit_up_avg_chg_pct);
    const prevUp = num(zt.prev_limit_up_up_ratio_pct), prevAgain = num(zt.prev_limit_up_again_limit);
    const fb = bt.first_board || {}, allBt = bt.all_limit_up || {}, sb = bt.second_board || {}, tp = bt.third_plus || bt.high_board || null;
    const liq = bt.liquid116 || bt.alt_116_liquid_2y || null;
    const liqFb = liq?.first_board || {}, liqYears = liq?.by_year || {};
    const btRows = [["all_limit_up", "全部涨停（13日）", allBt], ["first_board", "首板（13日）", fb], ["second_board", "2板（13日）", sb]];
    if (tp) btRows.push(["third_plus", "3板及以上（13日）", tp]);
    const traded = meta.trade_date ? `交易日 ${esc(meta.trade_date)}` : "交易日 —";
    const generated = meta.generated_at ? `生成于 ${esc(fmtDateTime(meta.generated_at))}` : "";
    const intradayTxt = meta.is_intraday ? "盘中快照" : (meta.market_state === "lunch" ? "午间快照" : "收盘快照");
    const disclaimer = meta.disclaimer || "短线强势/涨停观察为高风险研究，不构成买入建议，不保证胜率或收益；历史样本 ≠ 未来收益。";
    const riskLine = `<div class="short-risk-line" role="note"><strong>只做观察 / 复盘，不是买入推荐</strong><span>短线 1–3 日高风险；历史样本≠未来收益；不进入计划，不自动下单。</span></div>`;
    const guide = `<details class="short-guide">
      <summary>风险、模型口径与数据说明 <em>点击展开</em></summary>
      <div class="short-guide-body"><p>${esc(disclaimer)}</p>${meta.note ? `<p>${esc(meta.note)}</p>` : ""}<p>涨停/连板次日波动极大，可能单日大幅回撤；本页不构成买入信号。高开>7%历史赔率偏负，默认谨慎；5%–7%可减仓观察，不是强制禁令。</p></div>
    </details>`;
    const kpis = `<div class="short-kpi-grid">
      <div class="short-kpi"><span>今日涨停</span><strong>${totalUp}<small>只</small></strong><em>首板 ${firstN} · 2板 ${secondN} · 高标 ${highN} · 最高 ${maxBoards} 板</em><small>${zt.broken_board_pool != null ? `炸板 ${zt.broken_board_pool} 只${zt.broken_rate_pct != null ? `（${fmtNum(zt.broken_rate_pct, 1)}%）` : ""}` : esc(zt.source || "涨停池数据")}</small></div>
      <div class="short-kpi"><span>昨日涨停今日表现</span><strong class="${pctClass(prevAvg)}">${prevAvg === null ? "—" : fmtSignedPct(prevAvg, 2)}</strong><em>${prevN === null ? "—" : `${prevN} 只`}${prevUp !== null ? ` · 上涨 ${fmtPct(prevUp, 1)}` : ""}${prevAgain !== null ? ` · 再涨停 ${prevAgain} 只` : ""}</em><small>接力强弱参考</small></div>
      <div class="short-kpi short-kpi-dual"><span>首板历史（方向相反）</span><em class="short-dual"><b class="down-text">13日 ${fb.avg_oc_pct == null ? "—" : fmtSignedPct(fb.avg_oc_pct, 2)}</b></em>${liqFb.n != null ? `<em class="short-dual"><b class="up-text">116池2年 ${fmtSignedPct(liqFb.avg_oc_pct, 2)}</b></em>` : ""}<small>两组样本方向相反 · 下方可展开</small></div>
    </div>`;
    const fbDaily = (fb.daily_equal_mean_pct != null || fb.daily_t != null) ? `按日聚类均值 ${fb.daily_equal_mean_pct == null ? "—" : fmtSignedPct(fb.daily_equal_mean_pct, 2)}${fb.daily_t != null ? `（t=${fmtNum(fb.daily_t, 2)}${Array.isArray(fb.boot_ci95) ? `，95%CI ${fmtSignedPct(fb.boot_ci95[0], 2)}~${fmtSignedPct(fb.boot_ci95[1], 2)}` : ""}）` : ""}` : "";
    const compareBlock = (liqFb.n != null || fb.n != null) ? `<div class="short-bt-compare">
        <div class="short-bt-side neg"><span class="panel-eyebrow">① 近13个交易日 · 全市场涨停小票</span><strong class="${pctClass(fb.avg_oc_pct)}">${fb.avg_oc_pct == null ? "—" : fmtSignedPct(fb.avg_oc_pct, 2)}</strong><em>首板次日开盘→收盘 · 胜率 ${fb.win_rate_pct == null ? "—" : fmtPct(fb.win_rate_pct, 1)}% · n=${fb.n ?? "—"}</em><p>2026-12-08~12-25；中位 ${fb.median_oc_pct == null ? "—" : fmtSignedPct(fb.median_oc_pct, 2)} · 大面率(≤-5%) ${fb.big_loss_rate_pct == null ? "—" : fmtNum(fb.big_loss_rate_pct, 1) + "%"} · 再涨停(收盘达涨停价) ${fb.again_limit_rate_pct == null ? "—" : fmtNum(fb.again_limit_rate_pct, 1) + "%"}${fbDaily ? `；${fbDaily}` : ""}。</p></div>
        <div class="short-bt-vs">VS</div>
        <div class="short-bt-side pos"><span class="panel-eyebrow">② 116只流动性池 · 2年</span><strong class="${pctClass(liqFb.avg_oc_pct)}">${liqFb.avg_oc_pct == null ? "—" : fmtSignedPct(liqFb.avg_oc_pct, 2)}</strong><em>首板次日开盘→收盘 · 胜率 ${liqFb.win_rate_pct == null ? "—" : fmtPct(liqFb.win_rate_pct, 1)}% · n=${liqFb.n ?? "—"}${liqFb.avg_2d_pct != null ? ` · 2日均值 ${fmtSignedPct(liqFb.avg_2d_pct, 2)}` : ""}</em><p>${liq?.sample ? esc(liq.sample) + "；" : ""}${liqYears["2025"] ? `2025年 ${fmtSignedPct(liqYears["2025"].avg_oc_pct, 2)}/胜率 ${fmtPct(liqYears["2025"].win_rate_pct, 1)}%；` : ""}${liqYears["2026"] ? `2026年 ${fmtSignedPct(liqYears["2026"].avg_oc_pct, 2)}/胜率 ${fmtPct(liqYears["2026"].win_rate_pct, 1)}%。` : ""}${liq?.note ? esc(liq.note) + "。" : ""}</p></div>
      </div>
      <p class="short-bt-warn">两组数字方向相反：不能把任一方向当作规律（13日小票为负、116池2年为正）。${esc(bt.disclaimer || "历史样本≠未来收益；首板/连板仅观察与复盘，不构成自动买入推荐；未含交易成本，实盘可能更差。")}</p>` : "";
    const btBlock = `<details class="panel short-bt-panel short-collapse">
      <summary><span>首板 / 连板历史样本</span><em>13日 ${fb.avg_oc_pct == null ? "—" : fmtSignedPct(fb.avg_oc_pct, 2)} vs 116池2年 ${liqFb.n == null ? "—" : fmtSignedPct(liqFb.avg_oc_pct, 2)} · 点击展开</em></summary>
      <div class="short-collapse-body">
        <p class="short-bt-sample">${esc(bt.sample || "暂无样本")}</p>
        ${compareBlock}
        <div class="short-bt-grid">${btRows.map(([key, label, b]) => `<div class="short-bt-card ${key === "first_board" ? "focus" : ""}"><span>${label}</span><strong class="${pctClass(b.avg_oc_pct)}">${b.avg_oc_pct == null ? "—" : fmtSignedPct(b.avg_oc_pct, 2)}</strong><em>胜率 ${b.win_rate_pct == null ? "—" : fmtPct(b.win_rate_pct, 1)} · n=${b.n ?? "—"}</em><small>${b.median_oc_pct != null ? `中位 ${fmtSignedPct(b.median_oc_pct, 2)}` : "中位 —"}${b.big_loss_rate_pct != null ? ` · 大面率 ${fmtNum(b.big_loss_rate_pct, 1)}%` : ""}${b.again_limit_rate_pct != null ? ` · 再涨停 ${fmtNum(b.again_limit_rate_pct, 1)}%` : ""}</small></div>`).join("")}</div>
        <p class="short-bt-note"><b>历史样本、非收益承诺：</b>${esc(bt.note || "样本期较短、未含交易成本，仅作风险提示，不是收益预测。")}</p>
      </div>
    </details>`;
    const subTabs = `<div class="short-subtabs" role="tablist" aria-label="短线强势子视图">
      <button type="button" role="tab" aria-selected="${S.shortTab === "momentum"}" class="${S.shortTab === "momentum" ? "active" : ""}" data-short-tab="momentum">资金强势 Top20 <em>${momentum.length}</em></button>
      <button type="button" role="tab" aria-selected="${S.shortTab === "limit-up"}" class="${S.shortTab === "limit-up" ? "active" : ""}" data-short-tab="limit-up">涨停·首板观察 <em>${limitUp.length}</em></button>
    </div>`;
    const footBtns = (sym, name) => `<div class="short-actions"><button type="button" class="btn btn-outline btn-small" data-rule-from="${esc(sym)}" data-rule-name="${esc(name || "")}" data-rule-source="short">制定规则</button><button type="button" class="btn btn-primary btn-small" data-short-open="${esc(sym)}">查看详情</button></div>`;
    let pane = "";
    if (S.shortTab === "limit-up") {
      const warn = `<div class="short-risk-line compact" role="note"><strong>观察 / 复盘</strong><span>首板两组样本方向相反（13日 ${fb.avg_oc_pct == null ? "—" : fmtSignedPct(fb.avg_oc_pct, 2)} / 116池2年 ${liqFb.n == null ? "—" : fmtSignedPct(liqFb.avg_oc_pct, 2)}）；不自动买入，完整说明见下方历史样本。</span></div>`;
      const lw = d.limitup_watch || {};
      const lwRows = Array.isArray(lw.top20) ? lw.top20 : [];
      const lwResearch = lw.research || {};
      let lwBlock = "";
      if (lw.version) {
        const lwTableRows = lwRows.map((x) => {
          const sym = String(x.symbol || "");
          const tags = (Array.isArray(x.watch_tags) ? x.watch_tags : []).filter((t) => t !== "高分观察").slice(0, 3);
          const score = num(x.model_score);
          return `<tr class="lw-row" data-short-symbol="${esc(sym)}" tabindex="0" role="button" aria-label="查看 ${esc(x.name || "")} 详情">
            <td class="lw-rank">${num(x.rank) ?? ""}</td>
            <td class="lw-name"><b>${esc(x.name || "—")}</b><small>${esc(x.code || "")} · ${esc(x.board || "")}</small>${tags.length ? `<div class="lw-tags">${tags.map((t) => `<span class="lw-tag">${esc(t)}</span>`).join("")}</div>` : ""}</td>
            <td class="num lw-score" title="未校准模型分，仅用于同池排序，不是真实涨停概率">${score === null ? "—" : fmtNum(score * 100, 1)}</td>
            <td class="num ${pctClass(x.change_pct)}">${fmtSignedPct(x.change_pct, 2)}</td>
            <td class="num lw-col-turn">${x.turnover_rate == null ? "—" : fmtNum(x.turnover_rate, 1) + "%"}</td>
            <td class="num ${pctClass(x.zdf_d5)}">${fmtSignedPct(x.zdf_d5, 1)}</td>
          </tr>`;
        }).join("");
        const lwStats = `<div class="lw-stats">
          <span>研究OOS：Top5 <b>${fmtNum(lwResearch.oos_top5_hit_pct, 2)}%</b> / Top20 <b>${fmtNum(lwResearch.oos_top20_hit_pct, 2)}%</b>（基准 ${fmtNum(lwResearch.oos_base_rate_pct, 2)}%）</span>
          <span>全A代理OOS：Top20 <b>${fmtNum(lwResearch.prod_proxy_top20_hit_pct, 2)}%</b>（基数 ${fmtNum(lwResearch.prod_proxy_base_rate_pct, 2)}%）</span>
          <span class="lw-bad">可执行组合OOS未赚钱</span>
        </div>`;
        lwBlock = `<div class="panel lw-panel">
          <div class="lw-head"><div><span class="panel-eyebrow">V3.13 · NEXT-DAY LIMIT-UP WATCH · SNAPSHOT MODEL</span><h3>抓板 Top20 观察 <em>模型 · 仅观察</em></h3></div><span class="lw-chip">${lw.as_of ? `T日 ${esc(lw.as_of)}` : "T日快照"} · 候选 ${num(lw.candidate_count) ?? 0} 只</span></div>
          <p class="lw-rule">仅用T日收盘的12个快照特征（价格、涨幅、换手、量比、5/10/20/60日涨幅、振幅、流通市值、成交额、板别），按模型估计次日涨停的相对强弱。模型分未校准，只用于同池排序；点击任一行可查看详情。</p>
          ${lwStats}
          ${lwRows.length ? `<div class="lw-table-wrap"><table class="lw-table">
            <thead><tr><th>#</th><th>股票</th><th class="num">模型分</th><th class="num">今涨</th><th class="num lw-col-turn">换手</th><th class="num">5日</th></tr></thead>
            <tbody>${lwTableRows}</tbody>
          </table></div>` : `<div class="lw-empty">当前没有满足条件的非涨停可交易股票；可能尚未刷新或快照数据暂不可用。</div>`}
          <p class="lw-warn"><b>只做观察，不自动下单、不进入计划。</b>${esc(lwResearch.portfolio_warning || "快照模型可执行组合OOS为负，只做命中率观察，不是交易策略。")} ${esc(lwResearch.probability_note || "")} T+1涨停命中不等于买得到或赚钱。${esc(lw.data_note || "")}${lw.generated_at ? ` 生成于 ${esc(fmtDateTime(lw.generated_at))}。` : ""}</p>
        </div>`;
      }
      const cards = limitUp.map((x, i) => {
        const flags = Array.isArray(x.risk_flags) ? x.risk_flags : [];
        const sym = x.symbol || "";
        const seal = num(x.seal_wan), broken = num(x.broken) ?? 0;
        const fs = String(x.first_seal || "");
        const sealTime = fs.length === 6 ? `${fs.slice(0, 2)}:${fs.slice(2, 4)}:${fs.slice(4, 6)}` : (fs || "—");
        const rows = [
          ["封板资金", seal === null ? "—" : shortWanToYi(seal), seal === null ? "" : `封单 ${fmtNum(seal, 0)} 万`],
          ["连板 / 炸板", `${num(x.boards) ?? 1} 板 / ${broken} 次`, broken > 0 ? "盘中开板，封单不稳" : "未炸板"],
          ["换手率", x.turnover_rate == null ? "—" : `${fmtNum(x.turnover_rate, 2)}%`, x.amount_yi != null ? `成交额 ${fmtAmount(x.amount_yi)}` : ""],
          ["行业 / 流通市值", x.industry ? esc(x.industry) : "—", x.float_cap_yi != null ? `流通 ${fmtAmount(x.float_cap_yi)}` : ""],
          ["首次封板", sealTime, x.main_net_rate_pct != null ? `主力净占比 ${fmtSignedPct(x.main_net_rate_pct, 2)}` : ""],
          ["5日 / 20日涨幅", `${fmtSignedPct(x.zdf_d5, 2)} / ${fmtSignedPct(x.zdf_d20, 2)}`, "仅作位置参考"],
        ].map(([l, v, sub]) => `<div class="short-metric"><span>${l}</span><strong>${v}</strong>${sub ? `<small>${esc(sub)}</small>` : ""}</div>`).join("");
        return `<article class="short-card short-limit-card" data-short-symbol="${esc(sym)}" role="button" tabindex="0" aria-label="打开 ${esc(x.name || "")} 个股详情">
          <div class="short-card-head"><div class="short-card-name"><span class="short-rank">${String(i + 1).padStart(2, "0")}</span><div><h3>${esc(x.name || "—")}<small>${esc(x.code || "")}</small>${shortLegalTag(x)}</h3><div class="short-tags">${x.tag ? `<span class="short-tag">${esc(x.tag)}</span>` : ""}${x.industry ? `<span class="short-tag ghost">${esc(x.industry)}</span>` : ""}</div></div></div>
            <div class="short-quote"><strong class="price-main">${fmtNum(x.price, 2)}</strong><span class="chg-pct ${pctClass(x.change_pct)}">${fmtSignedPct(x.change_pct, 2)}</span></div></div>
          <div class="short-metrics">${rows}</div>
          ${flags.length ? `<div class="short-risk-row"><span class="short-risk-label">风险标签</span>${riskTagsHtml(flags, 5)}</div>` : ""}
          <div class="short-card-foot"><span class="short-disclaimer-mini">观察 / 复盘 · 不是买入推荐</span>${footBtns(sym, x.name)}</div>
        </article>`;
      }).join("");
      pane = `${warn}${lwBlock}${cards ? `<div class="short-cards">${cards}</div>` : `<div class="short-empty-inline">今日暂无涨停池数据（可能尚未刷新或数据源暂不可用）。</div>`}`;
    } else {
      const note = `<details class="short-guide short-guide-inline"><summary>观察池口径与高开说明 <em>点击展开</em></summary><div class="short-guide-body"><p><b>池子口径：</b>非涨停、非ST/新股、可交易；成交额≥1.5亿、价格≥2元、流通市值≥20亿；明显过热/极端者剔除或降权。<b>short_score</b> 仅用于观察排序，不是预期收益；短线 1–3 日高风险。跨样本证据显示开盘涨停或高开 >7% 追进期望偏负；5%–7% 证据较弱，按保守观察处理；不是强制禁令。</p></div></details>`;
      const cards = momentum.map((x, i) => {
        const m = x.metrics || {};
        const flags = Array.isArray(x.risk_flags) ? x.risk_flags : [];
        const tags = Array.isArray(x.tags) ? x.tags : [];
        const sym = x.symbol || "";
        const rows = [
          ["主力净流入（当日）", fmtFlow(m.main_net_wan), m.main_net_rate_pct != null ? `净占比 ${fmtSignedPct(m.main_net_rate_pct, 2)}` : "", pctClass(m.main_net_wan)],
          ["5日主力净流入", fmtFlow(m.main_net_5d_wan), m.main_net_5d_rate_pct != null ? `净占比 ${fmtSignedPct(m.main_net_5d_rate_pct, 2)}` : "", pctClass(m.main_net_5d_wan)],
          ["5日 / 10日涨幅", `${fmtSignedPct(m.zdf_d5, 2)} / ${fmtSignedPct(m.zdf_d10, 2)}`, m.zdf_d20 != null ? `20日 ${fmtSignedPct(m.zdf_d20, 2)}` : "", pctClass(m.zdf_d5)],
          ["量比 / 换手", `${fmtNum(m.volume_ratio, 2)} / ${fmtNum(m.turnover_rate, 2)}%`, m.turnover_yi != null ? `成交额 ${fmtAmount(m.turnover_yi)}` : "", ""],
          ["RSI(14)", fmtNum(m.rsi14, 1), m.extension_ma20_pct != null ? `距MA20 ${fmtSignedPct(m.extension_ma20_pct, 1)}` : "", ""],
          ["均线结构", m.ma_alignment ? esc(m.ma_alignment) : "—", m.profit_ratio_pct != null ? `获利盘 ${fmtNum(m.profit_ratio_pct, 1)}%` : (m.distance_from_high20_pct != null ? `距20日高 ${fmtSignedPct(m.distance_from_high20_pct, 1)}` : ""), ""],
        ].map(([l, v, sub, cls]) => `<div class="short-metric"><span>${l}</span><strong class="${cls || ""}">${v}</strong>${sub ? `<small>${esc(sub)}</small>` : ""}</div>`).join("");
        return `<article class="short-card short-momentum-card" data-short-symbol="${esc(sym)}" role="button" tabindex="0" aria-label="打开 ${esc(x.name || "")} 个股详情">
          <div class="short-card-head"><div class="short-card-name"><span class="short-rank">${String(i + 1).padStart(2, "0")}</span><div><h3>${esc(x.name || "—")}<small>${esc(x.code || "")}</small></h3><div class="short-tags">${tags.map((t) => `<span class="short-tag">${esc(t)}</span>`).join("")}</div></div></div>
            <div class="short-quote"><span class="short-score" title="短线资金动量评分（仅观察排序，不代表预期收益）"><small>短线分</small>${fmtNum(x.short_score, 1)}</span><strong class="price-main">${fmtNum(x.price, 2)}</strong><span class="chg-pct ${pctClass(x.change_pct)}">${fmtSignedPct(x.change_pct, 2)}</span></div></div>
          <div class="short-metrics">${rows}</div>
          ${flags.length ? `<div class="short-risk-row"><span class="short-risk-label">风险标签</span>${riskTagsHtml(flags, 5)}</div>` : `<div class="short-risk-row short-risk-ok"><span class="short-risk-label">风险标签</span><span class="short-ok-tag">模型未见明显过热标签（仍需自行核对公告与位置）</span></div>`}
          <div class="short-card-foot"><span class="short-disclaimer-mini">非涨停 · 短线 1–3 日高风险 · 仅观察</span>${footBtns(sym, x.name)}</div>
        </article>`;
      }).join("");
      pane = `${note}${cards ? `<div class="short-cards">${cards}</div>` : `<div class="short-empty-inline">今日暂无符合“短线资金强势”条件的标的。这不是看空或看多信号；可切换到“涨停·首板观察”复盘连板结构。</div>`}`;
    }
    const hb = d.high_board || {};
    const hbPlans = Array.isArray(hb.plans) ? hb.plans : [];
    const hbHeat = hb.heat || {};
    let highBoardBlock = "";
    if (hb && hb.version) {
      const hk = num(hbHeat.k_step);
      const hot = hk !== null && hk >= (num(hbHeat.k_min) || 54);
      const ev = hb.evidence || {};
      const p10 = ev.portfolio_10w || {}, p1 = ev.portfolio_1w || {};
      const hp = hb.paper || {}, hp10 = hp.net_10w || {}, hp1 = hp.net_1w || {};
      const hpStates = hp.states || {};
      const hbPct = (v) => (v === null || v === undefined ? "—" : fmtSignedPct(v, 2));
      const planHtml = hbPlans.map((p) => `<div class="hb-plan"><b>${esc(p.name || p.symbol || "")}</b><small>${esc(p.symbol || "")} · ${esc(p.source_label || p.source || "")} · ${num(p.boards) ?? "—"}板</small></div>`).join("");
      const caveats = (ev.caveats || []).map((x) => `<li>${esc(x)}</li>`).join("");
      const emptyTxt = hot ? "极热已满足，但当前 800 样本内无符合连板/龙头条件的标的。" : "当前涨停热度未达 54/60（0.90），C2 不产生 W1 信号；W2 仅在出现新最高板卡位时产生信号。";
      highBoardBlock = `<div class="panel hb-panel">
        <div class="hb-head"><div><span class="panel-eyebrow">V3.11 · HIGH-BOARD HEAT · PAPER CANDIDATE</span><h3>${esc(hb.name || "C2 高标极热 + 卡位新龙头")} <em>paper only</em></h3></div><span class="hb-chip ${hot ? "hot" : ""}">热度 ${hk === null ? "—" : hk}/60 · ${hot ? "极热" : "未达极热"}</span></div>
        <p class="hb-rule">${esc(ev.rule || "")}</p>
        <div class="hb-stats"><span>10万 训练 <b>${hbPct(p10.train_net_pct)}</b></span><span>10万 OOS <b>${hbPct(p10.oos_net_pct)}</b></span><span>OOS 回撤 <b>${hbPct(p10.oos_dd_pct)}</b></span><span>1万 OOS <b>${hbPct(p1.oos_net_pct)}</b></span><span>ex-top5 <b>${hbPct(p10.oos_ex_top5_pct)}</b></span></div>
        <div class="hb-paper">前瞻 paper（逐笔事件，非复利组合）：已记录 <b>${num(hp.total) ?? 0}</b> 笔 · 已平仓 <b>${num(hp.closed_n) ?? 0}</b> 笔${(num(hpStates.entered) || 0) ? ` · 已入场跟踪 ${num(hpStates.entered)}` : ""}${(num(hpStates.pending_entry) || 0) ? ` · 待入场 ${num(hpStates.pending_entry)}` : ""} · 10万净均 <b>${hbPct(hp10.avg_pct)}</b> · 1万净均 <b>${hbPct(hp1.avg_pct)}</b></div>
        <div class="hb-plans">${planHtml || `<div class="hb-empty">${esc(emptyTxt)}</div>`}</div>
        <details class="hb-more"><summary>研究证据、失败场景与实盘边界（点击展开）</summary><ul>${caveats}</ul><p class="hb-note">${esc(hb.disclaimer || "")} ${esc(hb.data_note || "")}</p></details>
      </div>`;
    }
    root.innerHTML = `<div class="panel short-hero">
        <div class="short-hero-top"><div><span class="panel-eyebrow">V3.14 · SHORT-TERM WATCH · OBSERVE ONLY</span>
          <h2>短线强势观察 <span class="short-model-chip">${esc(meta.model || "短线资金动量")}</span></h2>
          <p class="short-hero-meta">${traded} · ${intradayTxt} · ${generated} · 观察池：涨停 ${limitUp.length} / 资金强势 ${momentum.length}</p></div>
          <span class="short-observe-pill">仅观察 · 不自动买入</span></div>
        ${riskLine}
        ${kpis}
        ${guide}
      </div>
      ${subTabs}
      <div class="short-pane">${pane}</div>
      ${highBoardBlock}
      ${btBlock}`;
    deferSelectRows(root.querySelector(".short-cards"), ".short-card", 8, 8);
  }

  // ======================================================================
  // V3.8 · 交易 → 规则交易工作台（同花顺口令 / 风控 / 回测 / 券商清单 / 我的计划）
  // 只生成计划与口令；不登录同花顺、不代下单。规则计划 CRUD 走 /api/trade/plans（仅本人）。
  // ======================================================================
  const RULE_STATUS_META = {
    planned: ["待设置", "rp-planned"],
    armed: ["已在券商或同花顺设置", "rp-armed"],
    triggered: ["已触发或已成交", "rp-triggered"],
    canceled: ["已取消", "rp-canceled"],
    expired: ["已过期", "rp-expired"],
  };
  const RULE_STATUS_KEYS = ["planned", "armed", "triggered", "canceled", "expired"];
  const RULE_GROUP_LABEL = { improved: "池内检验候选", user_example: "同花顺示例", short_term: "研究候选 · 短线高风险", short: "研究候选 · 短线高风险" };
  function ruleGroupLabel(group) { return RULE_GROUP_LABEL[String(group || "")] || (group ? String(group) : "策略"); }
  function ruleStatusMeta(status, label) {
    const key = RULE_STATUS_META[status] ? status : "planned";
    return [label || RULE_STATUS_META[key][0], RULE_STATUS_META[key][1]];
  }
  function ruleText(v) {
    if (v === null || v === undefined || v === "") return "—";
    if (Array.isArray(v)) return v.map(ruleText).join("；");
    if (typeof v === "object") return JSON.stringify(v);
    return String(v);
  }
  function rulePctValue(v) {
    const n = num(v);
    if (n === null) return null;
    return Math.abs(Math.abs(n) < 1 ? n * 100 : n);
  }
  function rulePctOrDash(v, digits = 1) { return v === null || v === undefined ? "—" : `${fmtNum(v, digits)}%`; }
  function ruleStrategyList() {
    if (Array.isArray(S.ruleStrategies) && S.ruleStrategies.length) return S.ruleStrategies;
    if (Array.isArray(S.labData?.strategies) && S.labData.strategies.length) return S.labData.strategies;
    return [];
  }
  function defaultRuleStrategyId(preferShort) {
    const list = ruleStrategyList();
    if (!list.length) return "";
    if (preferShort) {
      const shortStrat = list.find((s) => s.group === "short_term" || s.group === "short" || /short/i.test(String(s.id || "")));
      if (shortStrat) return shortStrat.id;
    }
    const h = list.find((s) => s.id === "v2_breakout_trail");
    if (h) return h.id;
    const imp = list.find((s) => s.group === "improved");
    return (imp || list[0]).id;
  }
  function ruleStrategyById(id) { return ruleStrategyList().find((s) => s.id === id) || null; }

  // ------------------------- data loading -------------------------
  async function loadRuleStrategies(force = false) {
    if (S.ruleStrategiesLoading) return;
    if (S.ruleStrategiesLoaded && !force && ruleStrategyList().length) { fillRuleStrategySelect(); updateRuleStrategyMeta(); return; }
    S.ruleStrategiesLoading = true;
    try {
      const res = await api("/api/strategies");
      S.ruleStrategies = Array.isArray(res.strategies) ? res.strategies : [];
      S.ruleStrategiesLoaded = true;
      S.ruleDataError = "";
    } catch (err) {
      S.ruleDataError = err.message || "策略库加载失败";
    } finally {
      S.ruleStrategiesLoading = false;
      if (S.view === "trade" && S.tradeTab === "rules") { fillRuleStrategySelect(); updateRuleStrategyMeta(); }
    }
  }
  async function loadRulePlans(force = false) {
    if (S.rulePlansLoading) return;
    if (S.rulePlansLoaded && !force) { renderRulePlans(); return; }
    S.rulePlansLoading = true;
    S.rulePlansError = "";
    if (!S.rulePlansLoaded) renderRulePlans();
    try {
      const res = await api("/api/trade/plans");
      S.rulePlans = Array.isArray(res.plans) ? res.plans : [];
      S.rulePlansLoaded = true;
      if (S.rulePlanExpandedId && !S.rulePlans.some((p) => p.id === S.rulePlanExpandedId)) S.rulePlanExpandedId = null;
    } catch (err) {
      S.rulePlansError = err.message || "读取失败";
    } finally {
      S.rulePlansLoading = false;
      if (S.view === "trade" && S.tradeTab === "rules") renderRulePlans();
    }
  }
  function ensureRuleTradeData() {
    if (!S.ruleStrategiesLoaded && !S.ruleStrategiesLoading) {
      if (Array.isArray(S.labData?.strategies) && S.labData.strategies.length) {
        S.ruleStrategies = S.labData.strategies; S.ruleStrategiesLoaded = true;
        fillRuleStrategySelect(); updateRuleStrategyMeta();
      } else loadRuleStrategies();
    }
    if (!S.rulePlansLoaded && !S.rulePlansLoading) loadRulePlans();
  }

  // ------------------------- stock picker -------------------------
  function ruleCandidateStockGroups() {
    const d = S.data || {};
    const groups = [];
    const picks = (d.action_plan || []).slice().sort((a, b) => (num(b.action_score ?? b.final_score) ?? -1) - (num(a.action_score ?? a.final_score) ?? -1)).slice(0, 12);
    groups.push({
      label: `今日稳健候选（执行分排序 · ${picks.length}）`, origin: "pick", items: picks,
      suffix: (x) => { const a = num(x.action_score ?? x.final_score); return a === null ? "" : ` · 执行分 ${a.toFixed(1)}`; },
    });
    const st = d.short_term || {};
    const mom = (Array.isArray(st.momentum) ? st.momentum : []).slice().sort((a, b) => (num(b.short_score) ?? -1) - (num(a.short_score) ?? -1));
    if (mom.length) groups.push({ label: `短线强势 Top${mom.length}`, origin: "short", items: mom, suffix: (x) => (num(x.short_score) === null ? "" : ` · 短线分 ${fmtNum(x.short_score, 1)}`) });
    const lu = shortLimitUpSorted(st.limit_up);
    if (lu.length) groups.push({ label: `涨停·首板观察（${lu.length}）`, origin: "short", items: lu, suffix: (x) => (x.tag ? ` · ${x.tag}` : "") });
    return groups;
  }
  function ruleSearchStockList(q) {
    const d = S.data || {};
    const ql = String(q || "").trim().toLowerCase();
    if (!ql) return [];
    const pool = [], seen = new Set();
    const push = (x) => { if (x && x.symbol && x.name && !seen.has(x.symbol)) { seen.add(x.symbol); pool.push(x); } };
    for (const x of (d.universe || [])) push(x);
    for (const x of (d.action_plan || [])) push(x);
    for (const x of (d.advanced || [])) push(x);
    for (const x of ((d.short_term || {}).momentum || [])) push(x);
    for (const x of ((d.short_term || {}).limit_up || [])) push(x);
    const norm = (s) => String(s || "").toLowerCase();
    const rank = (x) => (norm(x.code) === ql || norm(x.symbol) === ql ? 0 : (norm(x.code).startsWith(ql) ? 1 : 2));
    return pool.filter((x) => norm(x.code).includes(ql) || norm(x.name).includes(ql) || norm(x.symbol).includes(ql)).sort((a, b) => rank(a) - rank(b) || String(a.code).localeCompare(String(b.code))).slice(0, 40);
  }
  function ruleStockOptionText(x, suffix) { return `${x.name || "—"}（${x.code || ""}）${suffix || ""}`; }
  function fillRuleStockSelect() {
    const sel = $("ruleStockSelect"); if (!sel) return;
    const q = String(S.ruleStockQuery || "").trim();
    const groups = [], seen = new Set(), map = {}, orig = {};
    const addItems = (label, items, origin, suffixFn) => {
      const fresh = [];
      for (const x of (items || [])) {
        if (!x || !x.symbol || seen.has(x.symbol)) continue;
        seen.add(x.symbol);
        fresh.push(x);
        map[x.symbol] = { symbol: x.symbol, code: x.code, name: x.name, board: x.board || "", price: x.price, change_pct: x.change_pct, origin };
        orig[x.symbol] = origin;
      }
      if (fresh.length) groups.push({ label, items: fresh.map((x) => ({ x, suffix: suffixFn ? suffixFn(x) : "" })) });
    };
    if (q) {
      const hits = ruleSearchStockList(q);
      addItems(`搜索结果 · “${q}”（${hits.length}）`, hits, "search", (x) => (x.board ? ` · ${x.board}` : ""));
      S.ruleSearchCount = hits.length;
    } else {
      S.ruleSearchCount = null;
      for (const g of ruleCandidateStockGroups()) addItems(g.label, g.items, g.origin, g.suffix);
    }
    // 搜索命中时优先跳到第一条（完全匹配/前缀匹配排前）；筛选词保留在输入框，方便继续收窄。
    if (q && S.ruleSearchCount > 0) {
      const firstHit = groups[0]?.items?.[0]?.x;
      if (firstHit && S.ruleSelectedSymbol !== firstHit.symbol) {
        S.ruleSelectedSymbol = firstHit.symbol;
        S.rulePreselect = null; S.rulePreselectName = ""; S.rulePreselectSource = "";
        S.rulePreferredShort = false;
        if (!S.ruleStrategyTouched) S.ruleSelectedStrategy = defaultRuleStrategyId(false) || S.ruleSelectedStrategy;
        clearRuleResult(true);
      }
    }
    // Keep the current / drawer-preselected stock selectable even when it is not in the candidate groups or filtered by search.
    const current = S.ruleSelectedSymbol || S.rulePreselect || "";
    if (current && !seen.has(current)) {
      const known = (S.data?.universe || []).find((x) => x.symbol === current) || (S.data?.advanced || []).find((x) => x.symbol === current)
        || ((S.data?.short_term?.momentum || []).find((x) => x.symbol === current)) || ((S.data?.short_term?.limit_up || []).find((x) => x.symbol === current));
      const fallback = known || { symbol: current, code: String(current).replace(/^[a-z]+/i, ""), name: S.rulePreselectName || current, board: "" };
      const fromDrawer = Boolean(S.rulePreselect && S.rulePreselect === current);
      const origin = (S.rulePreferredShort || (fromDrawer && S.rulePreselectSource === "short")) ? "short" : "preselect";
      addItems(fromDrawer ? "已选股票（来自个股抽屉 / 短线列表）" : "当前已选股票", [fallback], origin, () => "");
      if (fromDrawer && S.rulePreselectName && (!map[current] || map[current].name === current)) map[current].name = S.rulePreselectName;
    }
    const wanted = S.ruleSelectedSymbol || S.rulePreselect || "";
    const hasWanted = Boolean(wanted && seen.has(wanted));
    sel.innerHTML = groups.map((g) => `<optgroup label="${esc(g.label)}">${g.items.map(({ x, suffix }) => `<option value="${esc(x.symbol)}">${esc(ruleStockOptionText(x, suffix))}</option>`).join("")}</optgroup>`).join("");
    S.ruleStockMap = map; S.ruleStockOrigins = orig; S.ruleStockSeen = seen;
    if (hasWanted) sel.value = wanted;
    else {
      const first = sel.options[0]?.value || "";
      sel.value = first;
      S.ruleSelectedSymbol = first;
      S.rulePreselect = null; S.rulePreselectName = ""; S.rulePreselectSource = "";
      if (first && !S.ruleStrategyTouched) S.rulePreferredShort = orig[first] === "short";
    }
    const hint = $("ruleStockSearchHint");
    if (hint) {
      if (q) {
        hint.hidden = false;
        hint.textContent = S.ruleSearchCount ? `找到 ${S.ruleSearchCount} 只匹配“${q}”；选择后搜索会自动关闭。` : `未在本地快照中找到“${q}”，请检查代码/名称，或清空搜索回到候选列表。`;
      } else { hint.hidden = true; hint.textContent = ""; }
    }
    if (!S.ruleStrategyTouched) {
      const desired = defaultRuleStrategyId(S.rulePreferredShort) || S.ruleSelectedStrategy;
      if (desired) S.ruleSelectedStrategy = desired;
    }
  }
  function updateRuleStockMeta() {
    const el = $("ruleStockMeta"); if (!el) return;
    const sel = $("ruleStockSelect");
    const sym = sel?.value || S.ruleSelectedSymbol || "";
    const m = (S.ruleStockMap || {})[sym] || (sym ? { symbol: sym, name: S.rulePreselectName || sym, code: String(sym).replace(/^[a-z]+/i, "") } : null);
    if (!m) { el.textContent = S.data ? "请选择或搜索一只股票。" : "正在等待市场快照…"; return; }
    const bits = [];
    if (m.board) bits.push(m.board);
    if (num(m.price) !== null) bits.push(`现价 ${fmtNum(m.price, 2)}`);
    if (num(m.change_pct) !== null) bits.push(fmtSignedPct(m.change_pct, 2));
    const origin = (S.ruleStockOrigins || {})[sym] || "";
    if (origin === "short") bits.push("来自短线强势/涨停观察");
    else if (origin === "pick") bits.push("来自今日稳健候选");
    else if (origin === "search") bits.push("搜索选择");
    el.textContent = `${m.name || "—"}（${m.code || "—"}）${bits.length ? " · " + bits.join(" · ") : ""}`;
  }
  function applyRuleStockSearch() {
    const qEl = $("ruleStockSearch"); if (!qEl) return;
    S.ruleStockQuery = qEl.value.trim();
    fillRuleStockSelect();
    updateRuleStockMeta();
  }
  function onRuleStockChange() {
    const sel = $("ruleStockSelect"); if (!sel) return;
    const value = sel.value || "";
    if (!value) return;
    S.ruleSelectedSymbol = value;
    S.ruleStockQuery = ""; const qEl = $("ruleStockSearch"); if (qEl) qEl.value = "";
    S.rulePreselect = null; S.rulePreselectName = ""; S.rulePreselectSource = "";
    const origin = (S.ruleStockOrigins || {})[value] || "";
    S.rulePreferredShort = origin === "short";
    if (!S.ruleStrategyTouched) S.ruleSelectedStrategy = defaultRuleStrategyId(S.rulePreferredShort) || S.ruleSelectedStrategy;
    clearRuleError();
    clearRuleResult(true);
    renderRuleTrade();
  }

  // ------------------------- strategy picker -------------------------
  function fillRuleStrategySelect() {
    const sel = $("ruleStrategySelect"); if (!sel) return;
    const list = ruleStrategyList();
    if (!list.length) {
      sel.innerHTML = `<option value="">${S.ruleStrategiesLoading ? "正在加载策略…" : (S.ruleDataError ? "策略加载失败，请稍后重试" : "暂无可用策略")}</option>`;
      sel.value = "";
      return;
    }
    const isShort = (s) => s.group === "short_term" || s.group === "short" || /short/i.test(String(s.id || ""));
    const groups = [
      ["研究候选 · 短线（高风险 · 仅120日样本 · 仅小仓）", list.filter(isShort)],
      ["池内检验候选（训练/样本外）", list.filter((s) => s.group === "improved")],
      ["同花顺示例 / 其他", list.filter((s) => !["improved", "short_term", "short"].includes(s.group) && !isShort(s))],
    ];
    const valid = new Set(list.map((s) => s.id));
    if (!S.ruleSelectedStrategy || !valid.has(S.ruleSelectedStrategy)) S.ruleSelectedStrategy = defaultRuleStrategyId(S.rulePreferredShort) || list[0].id;
    sel.innerHTML = groups.filter(([, arr]) => arr.length).map(([label, arr]) => `<optgroup label="${esc(label)}">${arr.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}${s.group === "short_term" || s.group === "short" ? " · 仅小仓" : ""}</option>`).join("")}</optgroup>`).join("");
    sel.value = S.ruleSelectedStrategy;
    if (sel.value !== S.ruleSelectedStrategy) { S.ruleSelectedStrategy = sel.value || list[0].id; sel.value = S.ruleSelectedStrategy; }
  }
  function updateRuleStrategyMeta() {
    const el = $("ruleStrategyMeta"); if (!el) return;
    const s = ruleStrategyById(S.ruleSelectedStrategy);
    if (!s) { el.textContent = S.ruleStrategiesLoading ? "正在加载策略库…" : (S.ruleDataError ? `策略加载失败：${S.ruleDataError}` : "暂无可用策略（请稍后重试）。"); el.title = ""; return; }
    const isShort = s.group === "short_term" || s.group === "short";
    const parts = [];
    if (isShort) parts.push("研究候选 · 高风险 · 仅小仓（约120日样本，不保证收益）");
    else parts.push(ruleGroupLabel(s.group));
    if (s.flow_required) parts.push("依赖资金流历史（仅约120日）");
    if (s.ths_buy || s.buy_cn) parts.push(`买：${s.ths_buy || s.buy_cn}`);
    if (s.ths_sell || s.sell_cn) parts.push(`卖：${s.ths_sell || s.sell_cn}`);
    if (s.window_note) parts.push(`窗口：${s.window_note}`);
    el.textContent = parts.join(" · ");
    el.title = s.definition || s.thesis || "";
  }

  // ------------------------- generate / result -------------------------
  function showRuleError(msg) { const el = $("ruleGenerateError"); if (!el) return; el.textContent = msg; el.hidden = false; }
  function clearRuleError() { const el = $("ruleGenerateError"); if (el) { el.hidden = true; el.textContent = ""; } }
  function updateRuleBusyUi() {
    const btn = $("ruleGenerateBtn");
    if (btn) { btn.disabled = Boolean(S.rulePlanBusy); btn.textContent = S.rulePlanBusy ? "正在生成规则计划…" : "生成规则计划"; }
    const hint = $("ruleGenerateHint");
    if (hint) hint.textContent = S.rulePlanBusy ? "正在计算规则、止损价、回测摘要与券商清单，请稍候…" : "只生成计划与口令，不会下单、不会触碰真实账户。";
    const saveBtn = $("ruleSaveBtn");
    if (saveBtn) {
      const saved = Boolean(S.rulePlanSavedId || S.rulePlan?.saved_plan_id);
      saveBtn.disabled = Boolean(S.ruleSaving) || saved;
      saveBtn.textContent = S.ruleSaving ? "正在保存…" : (saved ? "已保存到我的交易计划 ✓" : "保存到我的交易计划");
    }
  }
  function ruleBtMetrics(win) {
    if (!win || typeof win !== "object") return null;
    const m = win.metrics && typeof win.metrics === "object" ? win.metrics : win;
    return m && typeof m === "object" ? m : null;
  }
  function ruleBtVal(m, keys) {
    if (!m) return null;
    for (const k of keys) {
      const v = m[k];
      if (v === null || v === undefined) continue;
      if (typeof v === "number" && Number.isFinite(v)) return v;
      if (typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v))) return Number(v);
      if (Array.isArray(v)) return v.length;
    }
    return null;
  }
  function ruleBtLabels(plan) {
    const win = plan?.backtest?.backtest_window || plan?.strategy?.backtest_window;
    const note = String(plan?.backtest?.window_note || plan?.strategy?.window_note || "");
    const research = Boolean(win) || /校准段|验证段/.test(note);
    return research ? { full: "全期", train: "校准段", oos: "验证段" } : { full: "全期", train: "训练期", oos: "样本外" };
  }
  function ruleBtCardHtml(label, win) {
    const m = ruleBtMetrics(win);
    if (!m) return `<div class="rule-bt-card empty"><span>${esc(label)}</span><strong>—</strong><em>暂无回测窗口数据</em></div>`;
    const ret = ruleBtVal(m, ["total_return_pct", "return_pct", "total_return"]);
    const dd = ruleBtVal(m, ["max_drawdown_pct", "max_dd_pct", "max_drawdown"]);
    const winRate = ruleBtVal(m, ["win_rate_pct", "win_rate"]);
    const trades = ruleBtVal(m, ["trades_closed", "trades_count", "trade_count", "n_trades", "trades"]);
    const bench = ruleBtVal(m, ["benchmark_return_pct", "benchmark_return", "excess_return_pct"]);
    const start = win?.start || win?.window?.start || "", end = win?.end || win?.window?.end || "";
    return `<div class="rule-bt-card"><div class="rule-bt-head"><span>${esc(label)}</span>${start || end ? `<small>${esc(start)} ~ ${esc(end)}</small>` : ""}</div>
      <strong class="${pctClass(ret)}">${fmtSignedPct(ret, 2)}</strong>
      <div class="rule-bt-sub"><span>最大回撤 <b class="down-text">${dd === null ? "—" : fmtNum(dd, 2) + "%"}</b></span><span>胜率 <b>${winRate === null ? "—" : fmtPct(winRate, 1)}</b></span><span>交易 <b>${trades ?? "—"}</b></span><span>基准/超额 <b>${bench === null ? "—" : fmtSignedPct(bench, 2)}</b></span></div>
    </div>`;
  }
  function ruleQuantHtml(plan) {
    const q = plan?.quant_rule || {};
    const rows = [["买入条件", q.buy], ["卖出条件", q.sell], ["止损", q.stop_loss], ["止盈", q.take_profit], ["最长持有", q.max_hold], ["入场过滤", q.entry_filter], ["仓位建议", q.position_hint]].filter(([, v]) => v !== null && v !== undefined && v !== "");
    if (!rows.length) return `<div class="rule-empty-inline">暂无精确规则字段。</div>`;
    return `<div class="rule-kv">${rows.map(([l, v]) => `<div class="rule-kv-row"><span>${l}</span><div>${esc(ruleText(v))}</div></div>`).join("")}</div>`;
  }
  function ruleRiskHtml(plan) {
    const r = plan?.risk || {};
    const stopPct = rulePctValue(r.stop_loss_pct), trailPct = rulePctValue(r.trail_stop_pct), gapPct = rulePctValue(r.max_entry_gap_pct);
    const stopPrice = num(r.stop_price), hold = num(r.max_hold_days);
    const rows = [];
    if (stopPrice !== null) rows.push(["止损价", `${fmtMoney(stopPrice, 2)}${stopPct !== null ? `（自成本 −${fmtNum(stopPct, 1)}%）` : ""}`]);
    else if (stopPct !== null) rows.push(["止损幅度", `自成本 −${fmtNum(stopPct, 1)}%`]);
    if (trailPct !== null) rows.push(["移动止盈", `自持仓最高收盘回撤 ${fmtNum(trailPct, 1)}%`]);
    if (hold !== null) rows.push(["最长持有", `${hold} 个交易日`]);
    if (gapPct !== null) rows.push(["高开不追", `次日开盘高开 > ${fmtNum(gapPct, 1)}% 不追`]);
    if (!rows.length) return `<div class="rule-empty-inline">本次未返回结构化风控字段，请以上方精确规则与券商清单为准。</div>`;
    return `<div class="rule-risk-grid">${rows.map(([l, v]) => `<div class="rule-risk-item"><span>${l}</span><strong>${esc(v)}</strong></div>`).join("")}</div>
      <p class="rule-risk-note">到价风控需你在券商条件单 / 同花顺价格预警中自行设置；QuantDesk 不代下单，也不会修改券商端委托。</p>`;
  }
  function ruleChecklistHtml(plan) {
    const items = Array.isArray(plan?.broker_checklist) ? plan.broker_checklist : [];
    if (!items.length) return `<div class="rule-empty-inline">暂无券商/同花顺设置清单；请按“同花顺口令”与“风控”手动设置。</div>`;
    return items.map((it, i) => {
      const steps = Array.isArray(it.steps) ? it.steps.filter(Boolean) : [];
      const lines = Array.isArray(it.lines) ? it.lines.filter(Boolean) : [];
      return `<div class="rule-check-card">
        <div class="rule-check-head"><span class="rule-check-no">${i + 1}</span><h4>${esc(it.title || "设置步骤")}</h4>${it.copy ? `<button type="button" class="btn btn-outline btn-small" data-rule-copy="checklist:${i}">${esc(it.copy_label || "复制")}</button>` : ""}</div>
        ${steps.length ? `<ol class="rule-check-steps">${steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>` : ""}
        ${lines.length ? `<ul class="rule-check-lines">${lines.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
      </div>`;
    }).join("");
  }
  function ruleWarningsHtml(plan) {
    const list = Array.isArray(plan?.warnings) ? plan.warnings.filter(Boolean).map(String) : [];
    const fixed = [
      "同花顺/券商没有面向个人的官方自动交易 API；QuantDesk 不登录同花顺/券商、不代下单，需你自行在同花顺或券商 App 设置并核对。",
      "回测/历史统计 ≠ 未来收益；短线 1–3 日波动大，请小仓、预设止损并独立判断。",
    ];
    for (const f of fixed) { const key = f.includes("API") ? "API" : "未来收益"; if (!list.some((x) => x.includes(key))) list.push(f); }
    return `<ul class="rule-warnings-list">${list.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  }
  function renderRuleResult() {
    const box = $("ruleResult"), clearTop = $("ruleClearResultBtn"); if (!box) return;
    const p = S.rulePlan;
    if (!p) { box.hidden = true; box.innerHTML = ""; if (clearTop) clearTop.hidden = true; return; }
    const ths = p.ths || {}, strat = p.strategy || {}, bt = p.backtest || {};
    const prompt = ths.prompt || "", simple = ths.prompt_simple || "";
    const savedId = S.rulePlanSavedId || p.saved_plan_id || "";
    const btLabels = ruleBtLabels(p);
    const isShortPlan = strat.group === "short_term" || strat.group === "short";
    box.innerHTML = `<div class="rule-result-head">
        <div>
          <span class="panel-eyebrow">GENERATED RULE PLAN · 同花顺口令 + 风控 + 回测 + 券商清单</span>
          <h2>${esc(p.name || "")} <small>${esc(p.code || "")} · ${esc(p.board || "")}</small></h2>
          <div class="rule-result-meta"><span>现价 <b>${fmtNum(p.price, 2)}</b></span><span class="${pctClass(p.change_pct)}">${fmtSignedPct(p.change_pct, 2)}</span><span>策略：<b>${esc(strat.name || "—")}</b>（${esc(ruleGroupLabel(strat.group))}）</span><span>生成于 ${esc(fmtDateTime(p.generated_at))}</span></div>
        </div>
        <div class="rule-result-badges"><span class="rule-observe-pill">仅生成计划 · 不下单</span>${isShortPlan ? `<span class="rule-risk-pill">研究候选 · 高风险 · 仅小仓</span>` : ""}<span class="rule-side-pill">${esc(p.symbol || "")}</span></div>
      </div>
      <div class="rule-prompt-card">
        <div class="rule-prompt-head"><div><span class="panel-eyebrow">① 同花顺 AI 策略编辑助手口令</span><h3>复制到同花顺：已含股票名称 + 买入 + 卖出</h3></div><button type="button" class="btn btn-primary" data-rule-copy="prompt">复制同花顺口令</button></div>
        <pre class="rule-prompt-text" id="rulePromptText" tabindex="0">${esc(prompt)}</pre>
        <p class="rule-prompt-note">${esc(ths.note || "粘贴后请核对同花顺识别出的股票名称、买入条件、卖出条件与回测；生成失败请用下方简化版。")}</p>
        ${simple ? `<div class="rule-simple-row"><div><span class="panel-eyebrow">简化版口令（生成失败时改用）</span><pre class="rule-simple-text" id="ruleSimpleText">${esc(simple)}</pre></div><button type="button" class="btn btn-outline btn-small" data-rule-copy="simple">复制简化版</button></div>` : ""}
      </div>
      <div class="rule-result-two-col">
        <div class="rule-result-block"><div class="rule-block-head"><span class="panel-eyebrow">② QUANT RULE · 精确规则</span><span class="rule-block-hint">回测/影子盘口径</span></div>${ruleQuantHtml(p)}</div>
        <div class="rule-result-block"><div class="rule-block-head"><span class="panel-eyebrow">③ RISK · 到价风控</span><span class="rule-block-hint">券商条件单 / 价格预警</span></div>${ruleRiskHtml(p)}</div>
      </div>
      <div class="rule-result-block"><div class="rule-block-head"><span class="panel-eyebrow">④ BACKTEST · 回测摘要</span><span class="rule-block-hint">历史回测 ≠ 未来收益</span></div>
        <div class="rule-bt-grid">${ruleBtCardHtml(btLabels.full, bt.full)}${ruleBtCardHtml(btLabels.train, bt.train)}${ruleBtCardHtml(btLabels.oos, bt.oos)}</div>
        <p class="rule-bt-window">${esc(bt.window_note || "回测口径以策略详情为准；历史收益不代表未来表现。")}</p>
      </div>
      <div class="rule-result-block"><div class="rule-block-head"><span class="panel-eyebrow">⑤ BROKER CHECKLIST · 同花顺 / 券商设置清单</span><span class="rule-block-hint">按步骤自行设置并核对</span></div>${ruleChecklistHtml(p)}</div>
      <div class="rule-result-block rule-warnings"><div class="rule-block-head"><span class="panel-eyebrow">⑥ WARNINGS · 风险提示与边界</span></div>${ruleWarningsHtml(p)}</div>
      <div class="rule-result-actions">
        <button type="button" id="ruleSaveBtn" class="btn btn-primary">保存到我的交易计划</button>
        <button type="button" class="btn btn-outline" data-rule-copy="prompt">复制同花顺口令</button>
        <button type="button" class="btn btn-quiet" data-rule-clear>清空当前结果</button>
        <span class="rule-save-hint">${savedId ? `已保存（计划 ID：${esc(savedId)}）。可在下方“我的交易规则计划”改状态、记备注或删除；保存不会同步到同花顺/券商。` : "保存只写入本机 SQLite（仅本人可见），不会发送到同花顺/券商，也不代表已在同花顺设置。"}</span>
      </div>`;
    box.hidden = false;
    if (clearTop) clearTop.hidden = false;
    updateRuleBusyUi();
  }
  function clearRuleResult(silent = false) {
    S.rulePlan = null; S.rulePlanSavedId = null; clearRuleError();
    renderRuleResult();
    if (!silent) window.setTimeout(() => { const b = $("ruleBuilder"); if (b) { try { b.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } } }, 20);
  }
  async function generateRulePlan() {
    if (S.rulePlanBusy) return;
    const sym = $("ruleStockSelect")?.value || S.ruleSelectedSymbol || "";
    const stratId = $("ruleStrategySelect")?.value || S.ruleSelectedStrategy || "";
    const sharesRaw = ($("ruleSharesInput")?.value || "").trim();
    const note = ($("ruleNoteInput")?.value || "").trim();
    clearRuleError();
    if (!sym) { showRuleError("请先选择一只股票（可在上方按代码/名称搜索）。"); return; }
    if (!stratId) { showRuleError("请先选择策略；若策略库仍在加载，请稍候重试。"); return; }
    let shares = null;
    if (sharesRaw) {
      shares = Number(sharesRaw);
      if (!Number.isFinite(shares) || !Number.isInteger(shares) || shares < 100) { showRuleError("股数需为 ≥100 的整数，或留空由规则/资金计算。"); return; }
    }
    S.ruleSelectedSymbol = sym; S.ruleSelectedStrategy = stratId;
    S.rulePlanBusy = true; updateRuleBusyUi();
    try {
      const res = await api("/api/trade/rule-plan", { method: "POST", body: JSON.stringify({ symbol: sym, strategy_id: stratId, shares, note }) });
      S.rulePlan = res || null;
      S.rulePlanSavedId = null;
      S.ruleDataError = "";
      renderRuleResult();
      window.setTimeout(() => { const box = $("ruleResult"); if (box && !box.hidden) { try { box.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } } }, 80);
    } catch (err) {
      showRuleError(`生成规则计划失败：${err.message || "请稍后重试"}`);
      toast(`生成规则计划失败：${err.message || "请稍后重试"}`, "error", 5600);
    } finally { S.rulePlanBusy = false; updateRuleBusyUi(); }
  }
  async function saveRulePlan() {
    if (S.ruleSaving || !S.rulePlan || S.rulePlanSavedId) return;
    const p = S.rulePlan;
    const payload = { symbol: p.symbol || S.ruleSelectedSymbol, strategy_id: p.strategy?.id || S.ruleSelectedStrategy };
    const sharesRaw = ($("ruleSharesInput")?.value || "").trim();
    if (sharesRaw) payload.shares = Number(sharesRaw);
    const note = ($("ruleNoteInput")?.value || "").trim();
    if (note) payload.note = note;
    S.ruleSaving = true;
    const saveBtn = $("ruleSaveBtn"); if (saveBtn) { saveBtn.disabled = true; saveBtn.textContent = "正在保存…"; }
    try {
      const res = await api("/api/trade/plans", { method: "POST", body: JSON.stringify(payload) });
      const saved = res?.plan || res || {};
      S.rulePlanSavedId = saved.id || "saved";
      p.saved_plan_id = S.rulePlanSavedId;
      clearRuleError();
      toast("已保存到我的交易计划。可在下方改状态、记备注或删除。", "success", 4200);
      renderRuleResult();
      await loadRulePlans(true);
    } catch (err) {
      showRuleError(`保存计划失败：${err.message || "请稍后重试"}`);
      toast(`保存计划失败：${err.message || "请稍后重试"}`, "error", 5200);
      if (saveBtn) { saveBtn.disabled = false; saveBtn.textContent = "保存到我的交易计划"; }
    } finally { S.ruleSaving = false; updateRuleBusyUi(); }
  }
  async function copyRuleText(kind) {
    const p = S.rulePlan; if (!p) return;
    const k = String(kind || "");
    let text = "", label = "同花顺口令";
    if (k === "prompt") { text = p.ths?.prompt || ""; label = "同花顺口令"; }
    else if (k === "simple") { text = p.ths?.prompt_simple || ""; label = "简化版口令"; }
    else if (k.startsWith("checklist:")) {
      const i = Number(k.split(":")[1]); const item = (p.broker_checklist || [])[i];
      text = item?.copy || ""; label = item?.copy_label || item?.title || "设置清单文本";
    }
    if (!text) { toast("当前没有可复制的文本。", "info", 3200); return; }
    const ok = await copyText(text);
    if (ok) toast(`${label}已复制。粘贴到同花顺 AI 策略编辑助手后，请核对股票名称/买入/卖出条件与回测；QuantDesk 不会操作同花顺或代下单。`, "success", 5400);
    else toast("复制失败，请长按或手动选择文本复制。", "error", 4200);
  }

  // ------------------------- saved plans -------------------------
  function rulePlanNorm(p) {
    const plan = (p && p.plan && typeof p.plan === "object") ? p.plan : (p || {});
    return {
      id: p?.id || plan.id || "",
      symbol: p?.symbol || plan.symbol || "",
      code: p?.code || plan.code || "",
      name: p?.name || plan.name || "",
      strategyId: p?.strategy_id || plan.strategy?.id || "",
      strategyName: p?.strategy_name || plan.strategy?.name || "",
      status: p?.status || "planned",
      statusLabel: p?.status_label || "",
      note: p?.note || "",
      createdAt: p?.created_at || plan.created_at || plan.generated_at || "",
      updatedAt: p?.updated_at || plan.updated_at || plan.generated_at || "",
      plan,
    };
  }
  function rulePlanCardHtml(p) {
    const r = rulePlanNorm(p);
    const [label, cls] = ruleStatusMeta(r.status, r.statusLabel);
    const expanded = S.rulePlanExpandedId === r.id;
    const plan = r.plan;
    const prompt = plan.ths?.prompt || "";
    const statusOpts = RULE_STATUS_KEYS.map((k) => `<option value="${k}" ${k === r.status ? "selected" : ""}>${RULE_STATUS_META[k][0]}</option>`).join("");
    return `<article class="rule-plan-card ${expanded ? "expanded" : ""}" data-plan-card="${esc(r.id)}">
      <div class="rule-plan-top">
        <div class="rule-plan-title"><h3>${esc(r.name || "—")} <small>${esc(r.code || "")}</small></h3><span class="rule-status ${cls}">${esc(label)}</span></div>
        <div class="rule-plan-actions"><button type="button" class="btn btn-quiet btn-small" data-plan-toggle="${esc(r.id)}" aria-expanded="${expanded ? "true" : "false"}">${expanded ? "收起详情" : "展开详情"}</button><button type="button" class="btn btn-quiet btn-small danger-quiet" data-plan-delete="${esc(r.id)}">删除</button></div>
      </div>
      <div class="rule-plan-meta"><span>策略：${esc(r.strategyName || "—")}</span><span>建立 ${esc(fmtDateTime(r.createdAt))}</span><span>更新 ${esc(fmtDateTime(r.updatedAt))}</span>${num(plan.price) !== null ? `<span>生成价 ¥${fmtNum(plan.price, 2)}</span>` : ""}</div>
      <div class="rule-plan-controls">
        <label class="rule-plan-field"><span>状态（仅本人记录）</span><select data-plan-status="${esc(r.id)}" aria-label="规则计划状态">${statusOpts}</select></label>
      <label class="rule-plan-field rule-plan-note-field"><span>备注</span><input type="text" maxlength="240" data-plan-note="${esc(r.id)}" value="${esc(r.note || "")}" placeholder="如：已在同花顺设置 / 观察中 / 已放弃…"></label>
        <div class="rule-plan-btns"><button type="button" class="btn btn-outline btn-small" data-plan-save-note="${esc(r.id)}">保存备注</button><button type="button" class="btn btn-outline btn-small" data-plan-copy="${esc(r.id)}" ${prompt ? "" : "disabled"}>复制口令</button></div>
      </div>
      ${expanded ? `<div class="rule-plan-detail">
        <div class="rule-plan-detail-head"><span class="panel-eyebrow">PLAN DETAIL · 规则 / 风控 / 回测 / 风险</span><span class="tiny-muted">保存于 ${esc(fmtDateTime(r.createdAt))}</span></div>
        ${prompt ? `<div class="rule-prompt-card compact"><div class="rule-prompt-head"><div><span class="panel-eyebrow">同花顺口令</span></div><button type="button" class="btn btn-primary btn-small" data-plan-copy="${esc(r.id)}">复制同花顺口令</button></div><pre class="rule-prompt-text">${esc(prompt)}</pre>${plan.ths?.note ? `<p class="rule-prompt-note">${esc(plan.ths.note)}</p>` : ""}</div>` : ""}
        <div class="rule-result-two-col">
          <div class="rule-result-block"><div class="rule-block-head"><span class="panel-eyebrow">精确规则</span></div>${ruleQuantHtml(plan)}</div>
          <div class="rule-result-block"><div class="rule-block-head"><span class="panel-eyebrow">到价风控</span></div>${ruleRiskHtml(plan)}</div>
        </div>
        <div class="rule-result-block"><div class="rule-block-head"><span class="panel-eyebrow">回测摘要</span><span class="rule-block-hint">历史 ≠ 未来${ruleBtLabels(plan).train === "校准段" ? " · 校准段/验证段（非独立长期样本外）" : ""}</span></div><div class="rule-bt-grid">${ruleBtCardHtml(ruleBtLabels(plan).full, plan.backtest?.full)}${ruleBtCardHtml(ruleBtLabels(plan).train, plan.backtest?.train)}${ruleBtCardHtml(ruleBtLabels(plan).oos, plan.backtest?.oos)}</div>${plan.backtest?.window_note ? `<p class="rule-bt-window">${esc(plan.backtest.window_note)}</p>` : ""}</div>
        <div class="rule-warnings"><div class="rule-block-head"><span class="panel-eyebrow">风险提示</span></div>${ruleWarningsHtml(plan)}</div>
        <div class="rule-plan-detail-foot tiny-muted">仅本账号可见 · 保存的计划不会发送到同花顺/券商，也不会自动执行；请自行设置并在此记录状态。</div>
      </div>` : ""}
    </article>`;
  }
  function renderRulePlans() {
    const root = $("rulePlansList"); if (!root) return;
    const countEl = $("rulePlansCount"), hero = $("ruleHeroPlanCount");
    const countTxt = S.rulePlansLoaded ? `${S.rulePlans.length} 份` : (S.rulePlansLoading ? "加载中…" : "");
    if (countEl) countEl.textContent = countTxt;
    if (hero) hero.textContent = S.rulePlansLoaded ? `${S.rulePlans.length} 份` : (S.rulePlansLoading ? "加载中…" : "—");
    // Never wipe an unsaved note while the user is typing in it (focus stays inside a note input).
    const active = document.activeElement;
    if (active && root.contains(active) && ["INPUT", "TEXTAREA"].includes(active.tagName) && active.matches("[data-plan-note]") && S.rulePlansLoaded) return;
    if (!S.rulePlansLoaded && S.rulePlansLoading) { root.innerHTML = `<div class="account-empty">正在读取我的规则计划…</div>`; return; }
    const errHtml = S.rulePlansError ? `<div class="account-msg error rule-plans-error" role="alert">读取我的规则计划失败：${esc(S.rulePlansError)} <button type="button" class="btn btn-quiet btn-small" data-rule-plans-retry>重试</button></div>` : "";
    if (!S.rulePlans.length) {
      root.innerHTML = `${errHtml}<div class="account-empty rule-plans-empty">${S.rulePlansError ? "暂时无法读取已保存的计划，请稍后重试。" : `还没有保存的规则计划。生成一份规则计划后点击“保存到我的交易计划”，即可在这里改状态、记备注与复盘。<br><button type="button" class="btn btn-outline btn-small" data-rule-goto-builder>去生成规则计划</button>`}</div>`;
      return;
    }
    root.innerHTML = `${errHtml}${S.rulePlans.map(rulePlanCardHtml).join("")}`;
  }
  async function updateRulePlan(id, patch) {
    if (!id || S.rulePlanUpdating) return;
    S.rulePlanUpdating = id;
    try {
      const res = await api(`/api/trade/plans/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(patch) });
      const updated = res?.plan || res || {};
      const idx = S.rulePlans.findIndex((x) => x.id === id);
      if (idx >= 0) {
        const base = S.rulePlans[idx];
        S.rulePlans[idx] = {
          ...base,
          ...(patch.status !== undefined ? { status: patch.status, status_label: updated.status_label || RULE_STATUS_META[patch.status]?.[0] || base.status_label } : {}),
          ...(patch.note !== undefined ? { note: patch.note } : {}),
          ...(updated.updated_at ? { updated_at: updated.updated_at } : {}),
        };
      }
      toast(patch.status !== undefined ? "计划状态已更新（仅本机记录，不会回传券商/同花顺）。" : "备注已保存。", "success", 3600);
      renderRulePlans();
      await loadRulePlans(true);
    } catch (err) {
      toast(`更新计划失败：${err.message || "请稍后重试"}`, "error", 5200);
      renderRulePlans();
    } finally { S.rulePlanUpdating = null; }
  }
  function saveRulePlanNote(id) {
    const input = $$("[data-plan-note]").find((el) => el.dataset.planNote === id);
    const rec = S.rulePlans.find((x) => x.id === id);
    if (!input || !rec) return;
    const note = input.value.trim();
    if (note === String(rec.note || "").trim()) { toast("备注没有变化。", "info", 2400); return; }
    input.blur();
    updateRulePlan(id, { note });
  }
  async function deleteRulePlan(id) {
    const rec = S.rulePlans.find((x) => x.id === id); if (!rec) return;
    const r = rulePlanNorm(rec);
    if (!window.confirm(`确定删除这份规则计划吗？\n\n${r.name || ""}（${r.code || ""}）· ${r.strategyName || "—"}\n\n仅删除本机保存的计划记录，不会影响同花顺/券商里已设置的内容；删除后不可恢复。`)) return;
    if (S.rulePlanUpdating) return;
    S.rulePlanUpdating = id;
    try {
      await api(`/api/trade/plans/${encodeURIComponent(id)}`, { method: "DELETE" });
      S.rulePlans = S.rulePlans.filter((x) => x.id !== id);
      if (S.rulePlanExpandedId === id) S.rulePlanExpandedId = null;
      if (S.rulePlanSavedId === id) { S.rulePlanSavedId = null; if (S.rulePlan) S.rulePlan.saved_plan_id = null; renderRuleResult(); }
      toast("规则计划已删除。", "success", 3600);
      renderRulePlans();
      await loadRulePlans(true);
    } catch (err) {
      toast(`删除失败：${err.message || "请稍后重试"}`, "error", 5200);
    } finally { S.rulePlanUpdating = null; }
  }
  async function copyPlanPrompt(id) {
    const rec = S.rulePlans.find((x) => x.id === id); if (!rec) return;
    const r = rulePlanNorm(rec);
    const text = r.plan.ths?.prompt || "";
    if (!text) { toast("这份计划没有同花顺口令。", "info", 3200); return; }
    const ok = await copyText(text);
    toast(ok ? `已复制 ${r.name} 的同花顺口令（含股票名称/买入/卖出）。请粘贴核对；QuantDesk 不会操作同花顺。` : "复制失败，请展开详情手动选择文本复制。", ok ? "success" : "error", 4800);
  }

  // ------------------------- entry points -------------------------
  function openRuleTrade(symbol, opts = {}) {
    if (!symbol) return;
    const known = (S.data?.universe || []).find((x) => x.symbol === symbol) || (S.data?.action_plan || []).find((x) => x.symbol === symbol)
      || ((S.data?.short_term?.momentum || []).find((x) => x.symbol === symbol)) || ((S.data?.short_term?.limit_up || []).find((x) => x.symbol === symbol));
    const name = opts.name || known?.name || S.ruleStockMap?.[symbol]?.name || S.rulePreselectName || "";
    S.rulePreselect = symbol; S.rulePreselectName = name;
    S.rulePreselectSource = opts.source || (opts.preferShort ? "short" : "drawer");
    S.ruleSelectedSymbol = symbol;
    S.rulePreferredShort = Boolean(opts.preferShort);
    S.ruleStrategyTouched = false;
    S.ruleSelectedStrategy = defaultRuleStrategyId(S.rulePreferredShort) || S.ruleSelectedStrategy || "";
    S.rulePlan = null; S.rulePlanSavedId = null; S.rulePlanExpandedId = null; S.ruleStockQuery = "";
    clearRuleError();
    const qEl = $("ruleStockSearch"); if (qEl) qEl.value = "";
    setTradeTab("rules");
    updateRuleStockMeta(); updateRuleStrategyMeta();
    window.setTimeout(() => { const b = $("ruleBuilder"); if (b) { try { b.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } } }, 60);
  }
  function openTradeGuide() {
    if (!(S.view === "trade" && S.tradeTab === "rules")) setTradeTab("rules");
    const d = $("tradeGuideDetails");
    if (d) {
      d.open = true;
      window.setTimeout(() => { try { d.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } }, 80);
    }
  }
  function renderRuleTrade() {
    fillRuleStockSelect();
    fillRuleStrategySelect();
    updateRuleStockMeta();
    updateRuleStrategyMeta();
    updateRuleBusyUi();
    renderRuleResult();
    renderRulePlans();
    const hint = $("rulePreselectHint");
    if (hint) hint.textContent = (S.ruleSelectedSymbol && S.ruleSelectedSymbol === S.rulePreselect) ? `${S.rulePreselectName || S.ruleSelectedSymbol} 已预选${S.rulePreselectSource === "short" ? "（短线来源）" : ""}` : "";
  }

  // ------------------------- detail charts -------------------------
  function calcMA(closes, period) {
    const out = new Array(closes.length).fill(null);
    let sum = 0;
    for (let i = 0; i < closes.length; i++) {
      sum += closes[i];
      if (i >= period) sum -= closes[i - period];
      if (i >= period - 1) out[i] = sum / period;
    }
    return out;
  }
  // ------------------------- V3.7 interactive K-line -------------------------
  function defaultKlineRange(n) {
    if (n <= 60) return "3m";
    if (n <= 120) return "6m";
    if (n <= 250) return "all";
    return "1y";
  }
  function createKlineState(bars) {
    const n = bars.length;
    const closes = bars.map((b) => Number(b.close));
    const range = defaultKlineRange(n);
    const count = range === "all" ? n : Math.min(KLINE_RANGES[range] || KLINE_DEFAULT_BARS, n);
    return {
      bars, n, range, count, start: Math.max(0, n - count),
      ma: { 5: calcMA(closes, 5), 10: calcMA(closes, 10), 20: calcMA(closes, 20), 60: calcMA(closes, 60) },
      hover: null, layout: null, W: 0, H: 0,
    };
  }
  function clampKlineView(st) {
    const minC = Math.min(KLINE_MIN_BARS, st.n);
    st.count = Math.max(minC, Math.min(st.n, st.count));
    st.start = Math.max(0, Math.min(st.n - st.count, st.start));
  }
  function klineRangeKeyFor(st) {
    if (Math.abs(st.start + st.count - st.n) > 0.01) return "custom";
    for (const key of ["3m", "6m", "1y", "all"]) {
      const target = key === "all" ? st.n : Math.min(KLINE_RANGES[key], st.n);
      if (Math.abs(st.count - target) < 0.5) return key;
    }
    return "custom";
  }
  function hideKlineTooltip() { const tip = $("klineTooltip"); if (tip) tip.hidden = true; }
  function scheduleKlineRedraw() {
    if (S.klineRaf) return;
    S.klineRaf = window.requestAnimationFrame(() => {
      S.klineRaf = 0;
      const cv = $("klineCanvas");
      if (!cv || !S.kline) return;
      drawKline(cv, S.kline.bars);
    });
  }
  function resetKlineZoom() {
    const st = S.kline; if (!st) return;
    const count = Math.max(Math.min(KLINE_MIN_BARS, st.n), Math.min(KLINE_DEFAULT_BARS, st.n));
    st.count = count; st.start = Math.max(0, st.n - count); st.hover = null;
    st.range = klineRangeKeyFor(st);
    hideKlineTooltip(); scheduleKlineRedraw();
  }
  function applyKlineZoom(anchorIndex, anchorFrac, newCount) {
    const st = S.kline; if (!st) return;
    const minC = Math.min(KLINE_MIN_BARS, st.n);
    newCount = Math.max(minC, Math.min(st.n, newCount));
    if (newCount >= st.n - 0.001) { st.count = st.n; st.start = 0; }
    else {
      st.count = newCount;
      st.start = Math.max(0, Math.min(st.n - newCount, anchorIndex - anchorFrac * newCount));
    }
    st.hover = null; st.range = klineRangeKeyFor(st);
    hideKlineTooltip(); scheduleKlineRedraw();
  }
  function setKlineRange(key) {
    const st = S.kline; if (!st) return;
    const target = key === "all" ? st.n : (KLINE_RANGES[key] || KLINE_DEFAULT_BARS);
    const count = Math.max(Math.min(KLINE_MIN_BARS, st.n), Math.min(st.n, target));
    st.count = count; st.start = Math.max(0, st.n - count); st.hover = null;
    st.range = klineRangeKeyFor(st);
    hideKlineTooltip(); scheduleKlineRedraw();
  }
  function barIndexAt(st, x) {
    const layout = st && st.layout; if (!layout) return -1;
    const f = (x - layout.left) / layout.plotW;
    if (f < 0 || f > 1) return -1;
    return Math.max(0, Math.min(st.n - 1, Math.floor(st.start + f * st.count)));
  }
  function syncKlineUi() {
    const st = S.kline; if (!st) return;
    const bars = st.bars, n = st.n;
    const total = $("klineRangeInfo");
    if (total) total.textContent = `数据 ${bars[0].date} ~ ${bars[n - 1].date} · ${n} 个交易日`;
    const i0 = Math.max(0, Math.floor(st.start)), i1 = Math.min(n - 1, Math.ceil(st.start + st.count - 1));
    const view = $("klineViewInfo");
    if (view) view.textContent = `当前显示 ${bars[i0].date} ~ ${bars[i1].date} · ${i1 - i0 + 1} 根`;
    $$("[data-kline-range]").forEach((b) => {
      const on = b.dataset.klineRange === st.range;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    const exp = $("klineExpandBtn");
    if (exp) {
      exp.classList.toggle("is-expanded", S.klineExpanded);
      exp.setAttribute("aria-expanded", S.klineExpanded ? "true" : "false");
      exp.setAttribute("aria-label", S.klineExpanded ? "退出全屏K线" : "全屏查看K线");
      exp.title = S.klineExpanded ? "退出全屏" : "全屏/放大图表";
      const icon = S.klineExpanded
        ? `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 4.5v5h-5M14.5 4.5v5h5M9.5 19.5v-5h-5M14.5 19.5v-5h5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`
        : `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4.5H4.5V9M15 4.5h4.5V9M9 19.5H4.5V15M15 19.5h4.5V15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
      exp.innerHTML = `${icon}<span>${S.klineExpanded ? "退出全屏" : "全屏"}</span>`;
    }
  }
  function expandKlineChart() {
    if (S.klineExpanded) return;
    const card = $("klineCard"), overlay = $("klineOverlay");
    if (!card || !overlay || !card.parentNode) return;
    S.klineHome = { parent: card.parentNode, next: card.nextSibling };
    overlay.appendChild(card);
    overlay.hidden = false; overlay.setAttribute("aria-hidden", "false");
    document.body.classList.add("kline-expanded-open");
    S.klineExpanded = true;
    const st = S.kline; if (st) { st.hover = null; st.W = 0; st.H = 0; }
    hideKlineTooltip(); syncKlineUi();
    window.requestAnimationFrame(() => {
      const cv = $("klineCanvas");
      if (cv && S.kline) drawKline(cv, S.kline.bars);
      const btn = $("klineExpandBtn"); if (btn) { try { btn.focus({ preventScroll: true }); } catch (_) { /* ignore */ } }
    });
  }
  function collapseKlineExpand(options = {}) {
    if (!S.klineExpanded) return false;
    const card = $("klineCard"), overlay = $("klineOverlay"), home = S.klineHome;
    if (card && home && home.parent) {
      if (home.next && home.next.parentNode === home.parent) home.parent.insertBefore(card, home.next);
      else home.parent.appendChild(card);
    }
    if (overlay) { overlay.hidden = true; overlay.setAttribute("aria-hidden", "true"); }
    document.body.classList.remove("kline-expanded-open");
    S.klineExpanded = false; S.klineHome = null;
    const st = S.kline; if (st) { st.hover = null; st.W = 0; st.H = 0; }
    hideKlineTooltip(); syncKlineUi();
    if (!options.silent) {
      window.requestAnimationFrame(() => {
        const cv = $("klineCanvas"); if (cv && S.kline) drawKline(cv, S.kline.bars);
        const btn = $("klineExpandBtn"); if (btn) { try { btn.focus({ preventScroll: true }); } catch (_) { /* ignore */ } }
      });
    }
    return true;
  }
  function toggleKlineExpand() { if (S.klineExpanded) collapseKlineExpand(); else expandKlineChart(); }
  function resetKlineChart() {
    if (S.klineRO) { try { S.klineRO.disconnect(); } catch (_) { /* ignore */ } S.klineRO = null; }
    if (S.klineRaf) { try { window.cancelAnimationFrame(S.klineRaf); } catch (_) { /* ignore */ } S.klineRaf = 0; }
    if (S.klineExpanded) collapseKlineExpand({ silent: true });
    S.kline = null;
    hideKlineTooltip();
  }
  function observeKlineSize(canvas) {
    if (S.klineRO) { try { S.klineRO.disconnect(); } catch (_) { /* ignore */ } S.klineRO = null; }
    if (typeof ResizeObserver === "undefined") return;
    const wrap = canvas?.parentElement; if (!wrap) return;
    S.klineRO = new ResizeObserver(() => { if (S.kline && S.detail && $("klineCanvas")) scheduleKlineRedraw(); });
    S.klineRO.observe(wrap);
  }
  function bindKlineInteractions(canvas) {
    if (!canvas || canvas.__klineBound) return;
    canvas.__klineBound = true;
    const pointers = new Map();
    let gesture = null;
    let longTimer = null;
    let downInfo = null;
    const getPos = (ev) => { const r = canvas.getBoundingClientRect(); return { x: ev.clientX - r.left, y: ev.clientY - r.top }; };
    const clearLong = () => { if (longTimer) { window.clearTimeout(longTimer); longTimer = null; } };
    const endDragClass = () => { canvas.parentElement?.classList.remove("dragging"); };
    const showAt = (st, x, y, touch) => {
      if (!st.layout) return;
      if (x < st.layout.left || x > st.layout.left + st.layout.plotW) return;
      const idx = barIndexAt(st, x);
      if (idx < 0) return;
      st.hover = { index: idx, px: x, py: y, touch: Boolean(touch) };
      scheduleKlineRedraw();
    };
    canvas.addEventListener("pointerdown", (ev) => {
      const st = S.kline; if (!st) return;
      if (ev.pointerType === "mouse" && ev.button !== 0) return;
      const p = getPos(ev);
      pointers.set(ev.pointerId, { x: p.x, y: p.y, clientX: ev.clientX, clientY: ev.clientY });
      try { canvas.setPointerCapture(ev.pointerId); } catch (_) { /* ignore */ }
      if (pointers.size === 1) {
        downInfo = { pointerType: ev.pointerType, x: ev.clientX, y: ev.clientY, moved: false, longFired: false };
        if (ev.pointerType !== "mouse") {
          clearLong();
          longTimer = window.setTimeout(() => {
            longTimer = null;
            if (!downInfo || downInfo.moved || pointers.size !== 1) return;
            const cur = Array.from(pointers.values())[0]; if (!cur) return;
            downInfo.longFired = true;
            showAt(S.kline, cur.x, cur.y, true);
          }, 420);
        }
      } else if (pointers.size === 2) {
        clearLong(); downInfo = null;
        if (st.layout) { st.hover = null; hideKlineTooltip(); }
        endDragClass();
        const pts = Array.from(pointers.values());
        const mid = { x: (pts[0].x + pts[1].x) / 2 };
        const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
        const layout = st.layout;
        const f = layout ? Math.max(0, Math.min(1, (mid.x - layout.left) / layout.plotW)) : 0.5;
        gesture = { type: "pinch", startDist: dist, startCount: st.count, anchorIndex: st.start + f * st.count };
        scheduleKlineRedraw();
      }
    });
    canvas.addEventListener("pointermove", (ev) => {
      const st = S.kline; if (!st) return;
      const p = getPos(ev);
      const ptr = pointers.get(ev.pointerId);
      if (ptr) { ptr.x = p.x; ptr.y = p.y; ptr.clientX = ev.clientX; ptr.clientY = ev.clientY; }
      if (pointers.size >= 2 && gesture?.type === "pinch") {
        ev.preventDefault();
        const layout = st.layout; if (!layout) return;
        const pts = Array.from(pointers.values());
        const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
        const midX = (pts[0].x + pts[1].x) / 2;
        const f = Math.max(0, Math.min(1, (midX - layout.left) / layout.plotW));
        const minC = Math.min(KLINE_MIN_BARS, st.n);
        const newCount = Math.max(minC, Math.min(st.n, gesture.startCount * (gesture.startDist / dist)));
        st.count = newCount;
        st.start = Math.max(0, Math.min(st.n - newCount, gesture.anchorIndex - f * newCount));
        st.range = klineRangeKeyFor(st);
        st.hover = null;
        scheduleKlineRedraw();
        return;
      }
      if (ptr && pointers.size === 1) {
        const dx = ev.clientX - (downInfo?.x ?? ev.clientX), dy = ev.clientY - (downInfo?.y ?? ev.clientY);
        if (downInfo && !downInfo.moved && Math.hypot(dx, dy) > 7) {
          clearLong();
          downInfo.moved = true;
          if (downInfo.pointerType === "mouse" || Math.abs(dx) >= Math.abs(dy)) {
            gesture = { type: "pan", lastX: p.x };
            st.hover = null; hideKlineTooltip();
            canvas.parentElement?.classList.add("dragging");
          } else {
            gesture = { type: "scroll" };
          }
        }
        if (gesture?.type === "pan") {
          if (ev.pointerType !== "mouse") ev.preventDefault();
          const layout = st.layout; if (!layout) return;
          const dxPix = p.x - gesture.lastX; gesture.lastX = p.x;
          st.start = Math.max(0, Math.min(st.n - st.count, st.start - (dxPix / layout.plotW) * st.count));
          st.range = klineRangeKeyFor(st);
          scheduleKlineRedraw();
          return;
        }
        if (gesture?.type === "scroll") return;
      }
      if (ev.pointerType === "mouse" && !pointers.size) {
        const layout = st.layout; if (!layout) return;
        if (p.x < layout.left || p.x > layout.left + layout.plotW || p.y < layout.top || p.y > layout.plotBottom) {
          if (st.hover) { st.hover = null; scheduleKlineRedraw(); }
          return;
        }
        const idx = barIndexAt(st, p.x); if (idx < 0) return;
        const prev = st.hover;
        if (prev && prev.index === idx && Math.abs((prev.px ?? -1) - p.x) < 12) { prev.py = p.y; return; }
        st.hover = { index: idx, px: p.x, py: p.y, touch: false };
        scheduleKlineRedraw();
      }
    });
    const finishPointer = (ev, cancelled = false) => {
      const st = S.kline; if (!st) return;
      pointers.delete(ev.pointerId);
      clearLong();
      if (gesture?.type === "pinch") {
        if (pointers.size < 2) { gesture = null; if (downInfo) downInfo.moved = true; }
        return;
      }
      if (gesture?.type === "pan") {
        if (pointers.size === 0) { gesture = null; endDragClass(); downInfo = null; }
        else if (pointers.size === 1) { const rest = Array.from(pointers.values())[0]; gesture = { type: "pan", lastX: rest.x }; }
        return;
      }
      if (pointers.size === 0) {
        const wasScroll = gesture?.type === "scroll";
        gesture = null; endDragClass();
        if (downInfo && !cancelled && !wasScroll) {
          const p = getPos(ev);
          const moved = Math.hypot(ev.clientX - downInfo.x, ev.clientY - downInfo.y);
          if (!downInfo.moved && moved <= 8) showAt(st, p.x, p.y, downInfo.pointerType !== "mouse");
        }
        downInfo = null;
      }
    };
    canvas.addEventListener("pointerup", (ev) => finishPointer(ev, false));
    canvas.addEventListener("pointercancel", (ev) => {
      pointers.delete(ev.pointerId); clearLong();
      if (pointers.size === 0) {
        const st = S.kline; if (st) { st.hover = null; hideKlineTooltip(); scheduleKlineRedraw(); }
        gesture = null; downInfo = null; endDragClass();
      }
    });
    canvas.addEventListener("pointerleave", (ev) => {
      if (ev.pointerType !== "mouse") return;
      const st = S.kline; if (!st || pointers.size) return;
      if (st.hover) { st.hover = null; scheduleKlineRedraw(); }
    });
    canvas.addEventListener("wheel", (ev) => {
      const st = S.kline; if (!st || !st.layout) return;
      ev.preventDefault();
      const r = canvas.getBoundingClientRect(); const x = ev.clientX - r.left;
      const layout = st.layout;
      const f = Math.max(0, Math.min(1, (x - layout.left) / layout.plotW));
      const anchor = st.start + f * st.count;
      const delta = ev.deltaMode === 1 ? ev.deltaY * 16 : ev.deltaY;
      const factor = Math.max(0.5, Math.min(2, Math.exp(delta * 0.0016)));
      applyKlineZoom(anchor, f, st.count * factor);
    }, { passive: false });
    canvas.addEventListener("contextmenu", (ev) => ev.preventDefault());
    canvas.addEventListener("dblclick", () => { resetKlineZoom(); });
  }
  function drawKline(canvas, allBars) {
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(4, window.devicePixelRatio || 1);
    if (rect.width < 40 || rect.height < 60 || !Array.isArray(allBars) || allBars.length < 3) {
      const w = Math.max(1, Math.round(rect.width || 1)), h = Math.max(1, Math.round(rect.height || 1));
      canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
      const c = canvas.getContext("2d"); c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, h);
      c.fillStyle = "#6f8aa3"; c.font = "11px 'Microsoft YaHei UI', 'PingFang SC', sans-serif"; c.textAlign = "center"; c.textBaseline = "middle";
      c.fillText(allBars && allBars.length ? "K线数据不足，暂无法绘图" : "暂无K线数据", w / 2, h / 2);
      hideKlineTooltip();
      const info = $("klineRangeInfo"); if (info) info.textContent = "K线数据不足";
      return;
    }
    if (!S.kline || S.kline.bars !== allBars) {
      if (S.klineRO) { try { S.klineRO.disconnect(); } catch (_) { /* ignore */ } S.klineRO = null; }
      S.kline = createKlineState(allBars);
      observeKlineSize(canvas);
    }
    bindKlineInteractions(canvas);
    const st = S.kline;
    const W = Math.round(rect.width), H = Math.round(rect.height);
    if (st.W !== W || st.H !== H) { st.W = W; st.H = H; st.hover = null; hideKlineTooltip(); }
    clampKlineView(st);
    const bw = Math.round(W * dpr), bh = Math.round(H * dpr);
    if (canvas.width !== bw || canvas.height !== bh) { canvas.width = bw; canvas.height = bh; }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const narrow = W < 420;
    const left = 6, right = narrow ? 50 : 56, top = 12, bottom = 20, gap = 8, volH = 44;
    const plotW = Math.max(20, W - left - right);
    const priceH = Math.max(40, H - top - bottom - gap - volH);
    const volTop = top + priceH + gap;
    const plotBottom = volTop + volH;
    const start = st.start, count = st.count, n = st.n;
    const i0 = Math.max(0, Math.floor(start)), i1 = Math.min(n - 1, Math.ceil(start + count - 1));
    const xOf = (i) => left + ((i + 0.5 - start) / count) * plotW;
    const step = plotW / count;
    const cw = Math.max(1, Math.min(9, step * 0.68));
    let hi = -Infinity, lo = Infinity, maxVol = 0;
    for (let i = i0; i <= i1; i++) {
      const b = st.bars[i]; if (b.high > hi) hi = b.high; if (b.low < lo) lo = b.low; if ((b.volume || 0) > maxVol) maxVol = b.volume || 0;
    }
    if (!Number.isFinite(hi) || !Number.isFinite(lo)) { hideKlineTooltip(); return; }
    const last = st.bars[n - 1];
    const lastVisible = i1 >= n - 1 && last && last.close != null;
    if (lastVisible) { if (last.close > hi) hi = last.close; if (last.close < lo) lo = last.close; }
    const pad = (hi - lo) * 0.08 || Math.max(0.01, Math.abs(hi) * 0.01);
    const yMax = hi + pad, yMin = lo - pad;
    const yP = (p) => top + ((yMax - p) / (yMax - yMin)) * priceH;
    st.layout = { left, right, top, priceH, plotW, volTop, volH, W, H, plotBottom, xOf, yP, step };

    ctx.lineWidth = 1; ctx.textBaseline = "middle";
    ctx.font = "10px 'Cascadia Code', Consolas, monospace";
    for (let g = 0; g <= 4; g++) {
      const y = Math.round(top + (g / 4) * priceH) + .5;
      ctx.strokeStyle = "#182638"; ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(W - right, y); ctx.stroke();
      ctx.fillStyle = "#7089a2"; ctx.textAlign = "left"; ctx.fillText(fmtNum(yMax - (g / 4) * (yMax - yMin), 2), W - right + 5, y);
    }
    ctx.strokeStyle = "#182638"; ctx.beginPath(); ctx.moveTo(left, Math.round(volTop) + .5); ctx.lineTo(W - right, Math.round(volTop) + .5); ctx.stroke();
    ctx.fillStyle = "#607c96"; ctx.textAlign = "left"; ctx.fillText("成交量", W - right + 5, volTop + 11);

    ctx.save(); ctx.beginPath(); ctx.rect(left, top, plotW, plotBottom - top); ctx.clip();
    for (let i = i0; i <= i1; i++) {
      const b = st.bars[i]; if (b.close == null || b.open == null) continue;
      const up = b.close >= b.open, x = Math.round(xOf(i)) + .5;
      ctx.strokeStyle = up ? "#ff5364" : "#16d192"; ctx.fillStyle = up ? "#ff5364" : "#16d192"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(x, yP(b.high)); ctx.lineTo(x, yP(b.low)); ctx.stroke();
      const topY = Math.min(yP(b.open), yP(b.close)), bodyH = Math.max(1, Math.abs(yP(b.close) - yP(b.open)));
      const bx = Math.round(xOf(i) - cw / 2);
      if (up) { ctx.fillStyle = "rgba(255,83,100,.2)"; ctx.fillRect(bx, topY, cw, bodyH); ctx.strokeStyle = "#ff5364"; ctx.strokeRect(bx + .5, topY + .5, Math.max(1, cw - 1), Math.max(1, bodyH - 1)); }
      else ctx.fillRect(bx, topY, cw, bodyH);
      const vh = Math.max(1, ((b.volume || 0) / (maxVol || 1)) * volH);
      ctx.globalAlpha = .5; ctx.fillStyle = up ? "#ff5364" : "#16d192"; ctx.fillRect(bx, volTop + volH - vh, cw, vh); ctx.globalAlpha = 1;
    }
    for (const [period, color] of [[5, "#f4c15e"], [10, "#4abcfa"], [20, "#b29aff"], [60, "#ff8d78"]]) {
      const ma = st.ma[period]; if (!ma) continue;
      ctx.strokeStyle = color; ctx.lineWidth = 1.2; ctx.beginPath(); let started = false;
      for (let i = i0; i <= i1; i++) {
        const val = ma[i]; if (val == null || !Number.isFinite(val)) continue;
        const x = xOf(i), y = yP(val); if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    if (lastVisible) {
      const lastUp = last.close >= last.open;
      ctx.strokeStyle = lastUp ? "rgba(255,83,100,.72)" : "rgba(22,209,146,.72)"; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(left, yP(last.close)); ctx.lineTo(W - right, yP(last.close)); ctx.stroke(); ctx.setLineDash([]);
    }
    const hover = st.hover;
    const hoverBar = hover && hover.index >= i0 && hover.index <= i1 ? st.bars[hover.index] : null;
    if (hoverBar && hoverBar.close != null) {
      const hx = xOf(hover.index), hy = yP(hoverBar.close);
      ctx.strokeStyle = "rgba(190,216,238,.5)"; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(hx, top); ctx.lineTo(hx, plotBottom); ctx.moveTo(left, hy); ctx.lineTo(W - right, hy); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = "#e3f0ff"; ctx.strokeStyle = "#0b121d"; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(hx, hy, 3, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    }
    ctx.restore();

    // right-gutter price tags (drawn outside the plot clip so they are never cut off)
    ctx.font = "700 10px 'Cascadia Code', Consolas, monospace"; ctx.textAlign = "left"; ctx.textBaseline = "middle";
    if (lastVisible) {
      const lastUp = last.close >= last.open;
      const tagY = Math.max(top + 9, Math.min(top + priceH - 9, yP(last.close)));
      ctx.fillStyle = lastUp ? "#ff5364" : "#16d192"; ctx.fillRect(W - right + 2, tagY - 8, right - 4, 16);
      ctx.fillStyle = "#071019"; ctx.fillText(fmtNum(last.close, 2), W - right + 6, tagY + .5);
    }
    if (hoverBar && hoverBar.close != null) {
      const tagY = Math.max(top + 9, Math.min(top + priceH - 9, yP(hoverBar.close)));
      ctx.fillStyle = "#294b6c"; ctx.fillRect(W - right + 2, tagY - 8, right - 4, 16);
      ctx.fillStyle = "#eef7ff"; ctx.fillText(fmtNum(hoverBar.close, 2), W - right + 6, tagY + .5);
    }
    // date labels
    ctx.font = "10px 'Cascadia Code', Consolas, monospace"; ctx.fillStyle = "#718ba5"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    const spanDays = (Date.parse(st.bars[i1].date) - Date.parse(st.bars[i0].date)) / 86400000;
    const dateFmt = (d) => (spanDays > 150 ? String(d).slice(0, 7) : String(d).slice(5, 10));
    const tickN = narrow ? 3 : 5;
    for (let t = 0; t < tickN; t++) {
      const idx = Math.max(i0, Math.min(i1, Math.round(start + (t / (tickN - 1)) * (count - 1))));
      const x = Math.max(left + 22, Math.min(W - right - 22, xOf(idx)));
      ctx.fillText(dateFmt(st.bars[idx].date), x, H - 9);
    }
    // crosshair tooltip, clamped inside the chart wrap
    const tip = $("klineTooltip");
    if (tip) {
      if (hover && hover.index >= 0 && hover.index < n && st.bars[hover.index]) {
        const hb = st.bars[hover.index], prev = st.bars[hover.index - 1] || hb;
        const ch = prev.close ? (hb.close / prev.close - 1) * 100 : 0;
        tip.innerHTML = `<b>${esc(hb.date)}</b><br>开 ${fmtNum(hb.open, 2)}　高 ${fmtNum(hb.high, 2)}<br>低 ${fmtNum(hb.low, 2)}　收 <span class="${pctClass(ch)}">${fmtNum(hb.close, 2)} ${fmtSignedPct(ch, 2)}</span>`;
        tip.hidden = false;
        const tw = tip.offsetWidth, th = tip.offsetHeight;
        const px = hover.px != null ? hover.px : xOf(hover.index), py = hover.py != null ? hover.py : top + 20;
        let tx = px + 14; if (tx + tw > W - 6) tx = px - tw - 14;
        tx = Math.max(6, Math.min(Math.max(6, W - tw - 6), tx));
        let ty = py - th - 12; if (ty < 6) ty = py + 16;
        ty = Math.max(6, Math.min(Math.max(6, H - th - 6), ty));
        tip.style.left = `${Math.round(tx)}px`; tip.style.top = `${Math.round(ty)}px`;
      } else tip.hidden = true;
    }
    syncKlineUi();
  }
  function drawRadar(canvas, factors) {
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 30) return;
    const dpr = window.devicePixelRatio || 1, W = rect.width, H = rect.height;
    canvas.width = W * dpr; canvas.height = H * dpr;
    const ctx = canvas.getContext("2d"); ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, W, H);
    const cx = W / 2, cy = H / 2 + 2, radius = Math.min(W * .245, H * .34);
    const n = 6, angle = (i) => -Math.PI / 2 + i * Math.PI * 2 / n;
    const pt = (i, frac) => [cx + Math.cos(angle(i)) * radius * frac, cy + Math.sin(angle(i)) * radius * frac];
    for (let level = 1; level <= 4; level++) {
      ctx.beginPath(); for (let i = 0; i < n; i++) { const [x, y] = pt(i, level / 4); if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); } ctx.closePath(); ctx.strokeStyle = level === 4 ? "#29405a" : "#1c2c40"; ctx.lineWidth = level === 4 ? 1.05 : 1; ctx.stroke();
    }
    for (let i = 0; i < n; i++) { const [x, y] = pt(i, 1); ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(x, y); ctx.strokeStyle = "#1d2d40"; ctx.stroke(); }
    const vals = FACTORS.map(([k]) => Math.max(0, Math.min(100, num(factors?.[k]) ?? 0)) / 100);
    ctx.beginPath(); for (let i = 0; i < n; i++) { const [x, y] = pt(i, vals[i]); if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); } ctx.closePath();
    const grad = ctx.createRadialGradient(cx, cy, 2, cx, cy, radius); grad.addColorStop(0, "rgba(54,186,245,.32)"); grad.addColorStop(1, "rgba(54,186,245,.10)"); ctx.fillStyle = grad; ctx.fill(); ctx.strokeStyle = "#45c5f3"; ctx.lineWidth = 1.5; ctx.stroke();
    for (let i = 0; i < n; i++) { const [x, y] = pt(i, vals[i]); ctx.beginPath(); ctx.arc(x, y, 2.3, 0, Math.PI * 2); ctx.fillStyle = FACTORS[i][3]; ctx.fill(); ctx.strokeStyle = "#0d1621"; ctx.lineWidth = 1.2; ctx.stroke(); }
    ctx.font = "9px 'Microsoft YaHei UI', sans-serif"; ctx.textBaseline = "middle"; ctx.fillStyle = "#8fa6be";
    for (let i = 0; i < n; i++) {
      const [x, y] = pt(i, 1.34); ctx.textAlign = Math.cos(angle(i)) > .25 ? "left" : Math.cos(angle(i)) < -.25 ? "right" : "center";
      ctx.fillText(FACTORS[i][1], x, y);
    }
  }
  function drawChipChart(canvas, chip, currentPrice) {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !chip?.distribution?.length) return;
    const dpr = window.devicePixelRatio || 1, W = rect.width, H = rect.height;
    canvas.width = W * dpr; canvas.height = H * dpr; const ctx = canvas.getContext("2d"); ctx.scale(dpr, dpr); ctx.clearRect(0, 0, W, H);
    const dist = chip.distribution; const left = 6, right = 43, top = 15, bottom = 17, plotW = W - left - right, plotH = H - top - bottom;
    const maxW = Math.max(...dist.map((d) => d.weight_pct)) || 1;
    ctx.font = "8px 'Cascadia Code', Consolas, monospace"; ctx.textBaseline = "middle";
    for (let g = 0; g <= 2; g++) { const y = top + g / 2 * plotH; ctx.strokeStyle = "#182739"; ctx.beginPath(); ctx.moveTo(left, y + .5); ctx.lineTo(W - right, y + .5); ctx.stroke(); ctx.fillStyle = "#5d7892"; ctx.textAlign = "left"; ctx.fillText(`${fmtNum(maxW * (1 - g / 2), 1)}%`, W - right + 4, y); }
    const xOf = (price) => left + ((price - dist[0].price) / Math.max(1e-9, dist[dist.length - 1].price - dist[0].price)) * plotW;
    const bw = Math.max(2, plotW / dist.length * .7);
    for (const d of dist) {
      const x = xOf(d.price), h = Math.max(.6, d.weight_pct / maxW * plotH);
      ctx.fillStyle = d.price <= currentPrice ? "rgba(242,189,97,.62)" : "rgba(86,137,183,.58)";
      ctx.fillRect(x - bw / 2, top + plotH - h, bw, h);
    }
    const marker = (price, color, label, dash = []) => { const x = Math.max(left, Math.min(W - right, xOf(price))); ctx.strokeStyle = color; ctx.setLineDash(dash); ctx.lineWidth = 1.1; ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, top + plotH); ctx.stroke(); ctx.setLineDash([]); ctx.fillStyle = color; ctx.textAlign = x > W - right - 30 ? "right" : "left"; ctx.fillText(label, x > W - right - 30 ? x - 3 : x + 3, top - 6); };
    if (chip.main_cost_estimate) marker(chip.main_cost_estimate, "#57d1e8", `主力成本 ${fmtNum(chip.main_cost_estimate, 2)}`);
    if (chip.chip_avg_cost) marker(chip.chip_avg_cost, "#c3a5ff", `筹码均 ${fmtNum(chip.chip_avg_cost, 2)}`, [3, 3]);
    marker(currentPrice, "#f4f8ff", `现价 ${fmtNum(currentPrice, 2)}`, [4, 2]);
    ctx.fillStyle = "#5e7892"; ctx.font = "8px 'Cascadia Code', Consolas, monospace"; ctx.textBaseline = "alphabetic";
    const lo = dist[0].price, hi = dist[dist.length - 1].price;
    ctx.textAlign = "left"; ctx.fillText(fmtNum(lo, 2), left, H - 4); ctx.textAlign = "center"; ctx.fillText(fmtNum((lo + hi) / 2, 2), left + plotW / 2, H - 4); ctx.textAlign = "right"; ctx.fillText(fmtNum(hi, 2), W - right, H - 4);
  }
  function heatColor(v) {
    if (v <= 0) return "rgba(12,23,36,.85)";
    const stops = [[0, [15, 31, 48]], [22, [21, 72, 110]], [48, [29, 139, 176]], [74, [215, 167, 88]], [100, [255, 114, 91]]];
    let a = stops[0], b = stops[stops.length - 1];
    for (let i = 0; i < stops.length - 1; i++) { if (v >= stops[i][0] && v <= stops[i + 1][0]) { a = stops[i]; b = stops[i + 1]; break; } }
    const k = (v - a[0]) / Math.max(1, b[0] - a[0]); const c = a[1].map((x, i) => Math.round(x + (b[1][i] - x) * k)); return `rgba(${c[0]},${c[1]},${c[2]},.94)`;
  }
  function drawHeatmap(canvas, heat) {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !heat?.available || !heat.matrix_pct?.length) return;
    const dpr = window.devicePixelRatio || 1, W = rect.width, H = rect.height;
    canvas.width = W * dpr; canvas.height = H * dpr; const ctx = canvas.getContext("2d"); ctx.scale(dpr, dpr); ctx.clearRect(0, 0, W, H);
    const left = 45, right = 11, top = 9, bottom = 20, plotW = W - left - right, plotH = H - top - bottom;
    const rows = heat.price_bins, cols = heat.time_slots, cw = plotW / cols, ch = plotH / rows;
    ctx.fillStyle = "#0a1521"; ctx.fillRect(left, top, plotW, plotH);
    for (let r = 0; r < rows; r++) {
      const y = top + (rows - 1 - r) * ch;
      for (let c = 0; c < cols; c++) {
        const v = heat.matrix_pct[r]?.[c] ?? 0; ctx.fillStyle = heatColor(v); ctx.fillRect(left + c * cw + .35, y + .35, Math.max(1, cw - .7), Math.max(1, ch - .7));
      }
    }
    const priceY = (p) => top + Math.max(0, Math.min(1, (heat.price_max - p) / Math.max(1e-9, heat.price_max - heat.price_min))) * plotH;
    const lineY = (p, color, dash, label) => {
      const y = priceY(p); ctx.strokeStyle = color; ctx.lineWidth = 1.1; ctx.setLineDash(dash); ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(left + plotW, y); ctx.stroke(); ctx.setLineDash([]);
      ctx.font = "700 8px 'Cascadia Code', Consolas, monospace"; const tw = ctx.measureText(label).width; const lx = left + plotW - tw - 7; ctx.fillStyle = "rgba(6,13,22,.8)"; ctx.fillRect(lx - 3, y - 12, tw + 6, 11); ctx.fillStyle = color; ctx.textAlign = "left"; ctx.textBaseline = "middle"; ctx.fillText(label, lx, y - 6.5);
    };
    lineY(heat.poc_price, "#ffd486", [3, 2], `POC ${fmtNum(heat.poc_price, 2)}`);
    lineY(heat.current_price, "rgba(255,255,255,.78)", [4, 3], `现价 ${fmtNum(heat.current_price, 2)}`);
    ctx.font = "8px 'Cascadia Code', Consolas, monospace"; ctx.textBaseline = "middle"; ctx.textAlign = "right"; ctx.fillStyle = "#68849e";
    for (let g = 0; g <= 3; g++) { const p = heat.price_max - g / 3 * (heat.price_max - heat.price_min); ctx.fillText(fmtNum(p, 2), left - 5, top + g / 3 * plotH); }
    ctx.textBaseline = "alphabetic"; ctx.textAlign = "center"; ctx.fillStyle = "#66829c";
    for (const idx of [0, 6, 12, 18, 23]) { if (idx < heat.slot_labels.length) ctx.fillText(heat.slot_labels[idx], left + (idx + .5) * cw, H - 5); }
    ctx.textAlign = "right"; ctx.fillStyle = "#4f6c86"; ctx.fillText("5日累计", left - 5, H - 5);
  }
  function drawDetailCharts() {
    if (!S.detail) return;
    const s = S.detail.stock || {}; const deep = s.deep || {};
    drawKline($("klineCanvas"), S.detail.history || []);
    drawRadar($("radarCanvas"), s.factors || {});
    if ($("chipCanvas") && deep.chip?.available) drawChipChart($("chipCanvas"), deep.chip, Number(s.price));
    if ($("heatmapCanvas") && deep.chip?.heatmap?.available) drawHeatmap($("heatmapCanvas"), deep.chip.heatmap);
  }

  // ------------------------- detail drawer -------------------------
  function signalMeta(item) {
    const st = item.strategy_status || (item.execution_ok ? "qualified" : "watch");
    const [label, cls] = STATUS_LABEL[st] || ["观察 · 等确认", "sig-watch"];
    return { st, label, cls };
  }
  function planHtml(s) {
    const meta = signalMeta(s);
    const p = s.plan;
    const reasons = (s.block_reasons || []).filter(Boolean);
    if (s.asset_class === "fund") {
      const r = s.raw || {};
      return `<div class="plan-card"><div class="plan-head"><div><span class="plan-eyebrow">ON-EXCHANGE FUND · INDEPENDENT MODEL</span><h3>场内基金独立观察 · 不生成A股止损计划</h3></div><div class="plan-score">${fmtNum(s.final_score, 1)}${gradeBadgeHtml(s.signal_grade || s.grade, "plan-grade")}</div></div>
        <div class="plan-grid">
          <div class="plan-metric"><span>5日 / 10日涨幅</span><strong>${fmtSignedPct(r.zdf_d5, 2)} / ${fmtSignedPct(r.zdf_d10, 2)}</strong><small>基金动量</small></div>
          <div class="plan-metric"><span>20日 / 60日涨幅</span><strong>${fmtSignedPct(r.zdf_d20, 2)} / ${fmtSignedPct(r.zdf_d60, 2)}</strong><small>趋势</small></div>
          <div class="plan-metric"><span>成交额 / 规模</span><strong>${fmtNum(r.turnover_yi, 2)} 亿</strong><small>规模 ${fmtNum(r.size_yi, 1)} 亿</small></div>
          <div class="plan-metric"><span>主动买盘 / 委比</span><strong>${fmtNum((r.active_buy_ratio ?? 0) * 100, 1)}%</strong><small>委比 ${fmtSignedPct((r.queue_imbalance ?? 0) * 100, 1)}</small></div>
          <div class="plan-metric"><span>换手 / 量比 / 振幅</span><strong>${fmtNum(r.turnover_rate, 2)}% / ${fmtNum(r.volume_ratio, 2)}</strong><small>振幅 ${fmtNum(r.amplitude, 2)}%</small></div>
          <div class="plan-metric"><span>交易属性</span><strong>${esc(s.fund_type || s.board)}</strong><small>${s.is_t0_possible ? "可能T+0（以券商/交易所规则为准）" : "通常T+1"}</small></div>
        </div>
        <p class="plan-note">基金模型权重：五因子基础×50% + 技术×25% + 盘口主动买卖×13% + 成本/热力×12%。场内基金没有PE/PB、没有个股主力四档、没有个股公告研报情绪，故不参与A股综合分、执行计划与自动交易候选。实盘交易请通过 QMT/券商官方通道，并先核对折溢价、流动性、申赎与T+0/T+1规则。</p></div>`;
    }
    if (p && p.shares > 0 && ["selected", "qualified", "qualified_no_lot"].includes(meta.st)) {
      const selected = meta.st === "selected";
      const title = selected ? "系统试错候选 · 条件式计划" : "通过执行门槛 · 未进入前序名额";
      const tag = selected ? "执行优先级：已入选" : "候补 · 不占用今日风险额度";
      return `<div class="plan-card ${selected ? "selected" : ""}">
        <div class="plan-head"><div><span class="plan-eyebrow">${esc(tag)}</span><h3>${title}</h3></div><div class="plan-score">${fmtNum(s.final_score, 1)}${gradeBadgeHtml(s.signal_grade, "plan-grade")}</div></div>
        <div class="plan-grid">
          <div class="plan-metric"><span>参考价</span><strong>${fmtNum(p.reference_price, 2)}</strong><small>最新快照</small></div>
          <div class="plan-metric"><span>计划区间</span><strong class="gold">${fmtNum(p.entry_low, 2)}–${fmtNum(p.entry_high, 2)}</strong><small>高于上限默认不追</small></div>
          <div class="plan-metric"><span>ATR 止损</span><strong class="down-text">${fmtNum(p.stop_loss, 2)}</strong><small>−${fmtNum(p.stop_distance_pct, 2)}%</small></div>
          <div class="plan-metric"><span>技术止盈参考</span><strong class="up-text">${fmtNum(p.target_price, 2)}</strong><small>+${fmtNum(p.target_return_pct, 2)}% 技术测算 · 非涨幅预测 · RR ${fmtNum(p.reward_risk_ratio, 1)}</small></div>
          <div class="plan-metric"><span>计划股数</span><strong>${p.shares.toLocaleString()} 股</strong><small>约 ${fmtMoney(p.estimated_amount, 0)}</small></div>
          <div class="plan-metric"><span>最大亏损</span><strong class="down-text">−${fmtMoney(p.max_loss, 0)}</strong><small>本金 ${fmtNum(p.max_loss_pct_of_capital, 2)}%</small></div>
        </div>
        <p class="plan-note">${esc(p.execution_note)}</p>
        <div class="plan-guard"><b>执行参考（默认风控，不是强制禁令）：</b>次日开盘高于计划上沿 ¥${fmtNum(p.entry_high, 2)}（约 +${fmtNum(p.max_chase_pct, 1)}%）时，默认不追入、不纳入本计划；如仍自行参与，需重算仓位与止损。历史样本显示开盘涨停或高开 >7% 赔率偏负，5%–7% 可减仓观察；开盘涨停/一字无法买入。综合分/等级只是研究质量分，不是上涨预测。</div>
        <div class="plan-actions"><button class="btn btn-gold btn-small" type="button" data-copy-plan="${esc(s.symbol)}">复制研究参考单票</button><small>研究参考、不是委托；真实下单请在实盘下单区核对真实账户：QMT发往券商，人工账本仅生成待办。</small></div>
      </div>`;
    }
    let reasonText = "当前不在系统的执行清单中。";
    if (!s.eligible) reasonText = `未进入基础可交易池：${s.reason || s.status_reason || "不满足基础过滤"}`;
    else if (reasons.length) reasonText = "虽然量化排名靠前，但以下条件未通过，系统不生成买点：";
    else if (!s.execution_ok) reasonText = "当前未通过执行门槛或未进入前60名精筛，不生成交易计划。";
    const badges = reasons.length ? reasons.map((r) => `<span class="reason-tag">${esc(r)}</span>`).join("") : (s.reason ? `<span class="reason-tag">${esc(s.reason)}</span>` : "");
    return `<div class="no-plan-card"><strong>${s.eligible ? "仅观察 · 不生成订单票" : "未入池 · 原因如下"}</strong><p>${esc(reasonText)}</p>${badges ? `<div class="reason-tags">${badges}</div>` : ""}</div>`;
  }
  function ticketText(s) {
    const p = s.plan;
    return [
      "【量策 QuantDesk · 研究参考单票（非实盘委托）】",
      `证券：${s.name}（${s.code}） · ${s.board}`,
      "方向：买入（限价）",
      `可执行区间：${fmtMoney(p.entry_low)} – ${fmtMoney(p.entry_high)}；高于 ${fmtMoney(p.entry_high)} 不追`,
      `参考价：${fmtMoney(p.reference_price)}；综合分 ${fmtNum(s.final_score, 1)}（${s.signal_grade || "—"}级）；基础 ${fmtNum(s.quant_score, 1)} / 技术 ${fmtNum(s.technical_score, 1)} / 订单流 ${fmtNum(s.order_flow_score, 1)} / 大单平均成本获利 ${fmtNum(s.smart_money_score, 1)} / 筹码 ${fmtNum(s.chip_score, 1)} / 事件情绪 ${fmtNum(s.news_score, 1)}`,
      `计划数量：${p.shares} 股，预计金额约 ${fmtMoney(p.estimated_amount)}（本金 ${fmtNum(p.position_weight_pct, 2)}%）`,
      `ATR 止损：${fmtMoney(p.stop_loss)}（−${fmtNum(p.stop_distance_pct, 2)}%）；技术止盈参考：${fmtMoney(p.target_price)}（+${fmtNum(p.target_return_pct, 2)}%，非涨幅预测）；盈亏比 ${fmtNum(p.reward_risk_ratio, 1)}`,
      `执行参考：次日开盘高于 ${fmtMoney(p.entry_high)}（约+${fmtNum(p.max_chase_pct, 1)}%）时默认不追入；如自行参与需重算仓位与止损。历史样本高开>7%赔率偏负，5%–7%可减仓观察；开盘涨停/一字无法买入。`,
      `最大亏损估算：${fmtMoney(p.max_loss)}（本金 ${fmtNum(p.max_loss_pct_of_capital, 3)}%）`,
      `执行口径：${p.execution_note}`,
      `复核规则：${(p.exit_rules || []).join(" ")}`,
      "声明：以上为量化规则研究结果，不构成投资建议或收益保证；不是券商委托，最后一单须本人在官方软件核对并手动提交。",
    ].join("\n");
  }
  function metricsHtml(s) {
    const r = s.raw || {}, t = s.technicals || {};
    if (s.asset_class === "fund") {
      const boxes = [
        ["今日涨跌", fmtSignedPct(s.change_pct, 2), pctClass(s.change_pct), "场内基金最新快照"],
        ["5日涨幅", fmtSignedPct(r.zdf_d5, 2), pctClass(r.zdf_d5), "基金短周期动量"],
        ["10日涨幅", fmtSignedPct(r.zdf_d10, 2), pctClass(r.zdf_d10), "基金动量"],
        ["20日涨幅", fmtSignedPct(r.zdf_d20, 2), pctClass(r.zdf_d20), "阶段趋势"],
        ["60日涨幅", fmtSignedPct(r.zdf_d60, 2), pctClass(r.zdf_d60), "中期趋势"],
        ["52周涨幅", fmtSignedPct(r.zdf_w52, 2), pctClass(r.zdf_w52), "长期位置"],
        ["换手率 / 量比", `${fmtNum(r.turnover_rate, 2)}% / ${fmtNum(r.volume_ratio, 2)}`, "", "基金活跃度"],
        ["振幅", fmtNum(r.amplitude, 2) + "%", "", "波动适配因子"],
        ["成交额", fmtAmount(r.turnover_yi), "", "场内成交金额"],
        ["基金规模", r.size_yi != null ? `${fmtNum(r.size_yi, 1)} 亿` : "—", "", "Tencent 估算规模"],
        ["主动买盘", fmtNum((r.active_buy_ratio ?? 0) * 100, 1) + "%", (r.active_buy_ratio ?? 0.5) >= 0.5 ? "up-text" : "down-text", "外盘/(外盘+内盘)"],
        ["五档委比", fmtSignedPct((r.queue_imbalance ?? 0) * 100, 1), pctClass(r.queue_imbalance), "盘口买卖挂单"],
        ["VWAP", fmtMoney(r.vwap), "", "当日成交均价"],
        ["基金类型", s.fund_type || s.board, "", s.is_t0_possible ? "可能T+0" : "通常T+1"],
      ];
      return `<div class="detail-section"><h3>场内基金行情 <small>${esc(s.fund_type || "ETF/LOF")} · 独立模型 · 无PE/PB/个股主力四档/个股新闻</small></h3><div class="metric-grid">${boxes.map(([l, v, c, sub]) => `<div class="metric-box"><span>${l}</span><strong class="${c}">${v}</strong><small>${sub}</small></div>`).join("")}</div></div>`;
    }
    const boxes = [
      ["今日涨跌", fmtSignedPct(s.change_pct, 2), pctClass(s.change_pct), "相对昨收"],
      ["5日涨幅", fmtSignedPct(r.zdf_d5, 2), pctClass(r.zdf_d5), "短周期动量"],
      ["20日涨幅", fmtSignedPct(r.zdf_d20, 2), pctClass(r.zdf_d20), "阶段趋势"],
      ["60日涨幅", fmtSignedPct(r.zdf_d60, 2), pctClass(r.zdf_d60), "中期趋势"],
      ["换手率", fmtNum(r.turnover_rate, 2) + "%", "", "活跃度"],
      ["量比", fmtNum(r.volume_ratio, 2), "", "相对近期均量"],
      ["成交额", fmtAmount(r.turnover_yi), "", "流动性"],
      ["主力净流入", fmtFlow(r.main_net_wan), pctClass(r.main_net_wan), r.main_net_rate_pct != null ? `占成交额 ${fmtSignedPct(r.main_net_rate_pct, 2)}` : "当日"],
      ["5日主力净流入", fmtFlow(r.main_net_5d_wan), pctClass(r.main_net_5d_wan), "资金持续性"],
      ["PE (TTM)", fmtNum(r.pe_ttm, 2), (r.pe_ttm ?? 1) <= 0 ? "down-text" : "", "估值弹性因子"],
      ["PB", fmtNum(r.pb, 2), "", "市净率"],
      ["总市值", r.total_cap_yi != null ? `${fmtNum(r.total_cap_yi, 1)}亿` : "—", "", r.float_cap_yi != null ? `流通 ${fmtNum(r.float_cap_yi, 1)}亿` : ""],
    ];
    return `<div class="detail-section"><h3>资金与量价 <small>快照字段 · 原始数据</small></h3><div class="metric-grid">${boxes.map(([l, v, c, sub]) => `<div class="metric-box"><span>${l}</span><strong class="${c}">${v}</strong><small>${sub}</small></div>`).join("")}</div></div>`;
  }
  function technicalHtml(s) {
    const t = s.technicals || {};
    if (!t.technical_score) return `<div class="detail-section"><h3>技术确认 <small>历史K线不足</small></h3><div class="no-plan-card"><p>该标的上市时间较短或K线数据不足，无法计算可靠的中期均线、ATR与止损位。</p></div></div>`;
    const boxes = [
      ["技术确认分", fmtNum(t.technical_score, 1), "满分100"], ["RSI(14)", fmtNum(t.rsi14, 1), t.rsi_state || "—"],
      ["MACD DIF / DEA", `${fmtNum(t.macd_dif, 3)} / ${fmtNum(t.macd_dea, 3)}`, t.macd_hist_rising ? "红柱抬头" : "动能未增强"],
      ["ATR(14)", `${fmtNum(t.atr14, 2)} / ${fmtNum(t.atr_pct, 2)}%`, "日均波幅"],
      ["距20日线", fmtSignedPct(t.extension_ma20_pct, 1), t.extension_ma20_pct > 20 ? "乖离偏大" : "趋势位置"],
      ["距20日高点", fmtSignedPct(t.distance_from_high20_pct, 1), "突破 proximity"],
      ["5日/20日量能", fmtNum(t.vol_ratio_5_20, 2) + "×", "量能扩张"],
      ["MA20 斜率(5日)", fmtSignedPct(t.ma20_slope_5d_pct, 2), t.ma_alignment || "—"],
    ];
    return `<div class="detail-section"><h3>技术确认 <small>前复权日K · 最近 ${t.history_rows || "—"} 根至 ${esc(t.last_date || "—")}</small></h3><div class="metric-grid">${boxes.map(([l, v, sub]) => `<div class="metric-box"><span>${l}</span><strong>${v}</strong><small>${esc(sub)}</small></div>`).join("")}</div></div>`;
  }
  function volText(v) { const n = num(v); return n === null ? "—" : Math.round(n).toLocaleString("zh-CN"); }
  function volWanText(v) { const n = num(v); if (n === null) return "—"; return n >= 10000 ? `${(n / 10000).toFixed(2)}万` : `${Math.round(n).toLocaleString("zh-CN")}`; }
  function deepOrderFlowHtml(s) {
    const deep = s.deep || {}; const flow = deep.order_flow || {};
    if (!flow.available) return "";
    const latest = flow.latest || {}, w5 = flow.window5 || {};
    const biasLabel = ({ strong_inflow: "强流入", inflow: "流入", neutral: "中性", outflow: "流出", divergence: "顶背离" })[flow.bias] || flow.bias || "—";
    let boxes = [
      ["订单流因子", fmtNum(flow.score, 1), `${biasLabel} · 0–100`],
      ["主动买盘", fmtNum((flow.active_buy_ratio ?? 0) * 100, 1) + "%", `主动卖 ${fmtNum((flow.active_sell_ratio ?? 0) * 100, 1)}%`],
      ["外盘 / 内盘", `${volWanText(flow.outer_volume)} / ${volWanText(flow.inner_volume)}`, "手 · 腾讯盘口"],
      ["五档委比", fmtSignedPct((flow.queue_imbalance ?? 0) * 100, 1), `买五 ${volWanText(flow.bid5_volume)} / 卖五 ${volWanText(flow.ask5_volume)}`],
      ["委差", volText(flow.weicha_lots) + " 手", "买五量 − 卖五量"],
      ["当日 VWAP", fmtMoney(flow.vwap_today), "腾讯盘口均价"],
      ["腾讯当日主力", fmtFlow(flow.main_net_wan), `净占比 ${fmtSignedPct(flow.main_net_rate_pct, 2)}`],
      ["腾讯 5 日主力", fmtFlow(flow.main_net_5d_wan), `5日净占比 ${fmtSignedPct(flow.main_net_5d_rate_pct, 2)}`],
    ];
    if (s.asset_class === "fund") {
      boxes = [
        ["盘口主动买卖分", fmtNum(flow.score, 1), "0–100 · 主动买盘65% + 五档委比35%"],
        ["主动买盘", fmtNum((flow.active_buy_ratio ?? 0) * 100, 1) + "%", `主动卖 ${fmtNum((flow.active_sell_ratio ?? 0) * 100, 1)}%`],
        ["外盘 / 内盘", `${volWanText(flow.outer_volume)} / ${volWanText(flow.inner_volume)}`, "手 · 腾讯场内基金盘口"],
        ["五档委比", fmtSignedPct((flow.queue_imbalance ?? 0) * 100, 1), `买五 ${volWanText(flow.bid5_volume)} / 卖五 ${volWanText(flow.ask5_volume)}`],
        ["委差", volText(flow.weicha_lots) + " 手", "买五量 − 卖五量"],
        ["当日 VWAP", fmtMoney(flow.vwap_today), "腾讯基金盘口均价"],
        ["模型边界", "无个股主力四档", "场内基金不计入个股超大单/大单/主力资金历史与新闻情绪；成本热力见下方"],
      ];
    }
    if (flow.multi_tier_available) {
      boxes.push(
        ["超大单净额(新浪)", fmtFlow(latest.super_large_net_wan), `成交额强度 ${fmtNum(flow.super_intensity_pct, 2)}%`],
        ["大单净额(新浪)", fmtFlow(latest.large_net_wan), `成交额强度 ${fmtNum(flow.large_intensity_pct, 2)}%`],
        ["中单净额", fmtFlow(latest.medium_net_wan), "散户/中户代理"],
        ["小单净额", fmtFlow(latest.small_net_wan), "散户代理"],
        ["5日主力净额", fmtFlow(w5.main_net_wan), `净流入 ${w5.main_positive_days ?? "—"}/${w5.days ?? "—"} 日`],
        ["5日超大单", fmtFlow(w5.super_large_net_wan), `净流入 ${w5.super_positive_days ?? "—"}/${w5.days ?? "—"} 日`],
        ["主力连续净流入", `${flow.main_inflow_streak ?? "—"} 日`, `超大单连续净流入 ${flow.super_inflow_streak ?? "—"} 日`],
        ["资金加速度", flow.flow_accel_pct === null || flow.flow_accel_pct === undefined ? "—" : `${flow.flow_accel_pct > 0 ? "+" : ""}${fmtNum(flow.flow_accel_pct, 2)}pct`, "近3日 vs 前3日主力强度"],
      );
    }
    const asks = (flow.asks || []).slice().sort((a, b) => b.price - a.price), bids = (flow.bids || []).slice().sort((a, b) => b.price - a.price);
    const maxVol = Math.max(1, ...asks.map((x) => x.volume), ...bids.map((x) => x.volume));
    const depthRow = (side, idx, x) => `<div class="depth-row ${side}"><span>${side === "ask" ? "卖" : "买"}${idx} ${fmtNum(x.price, 2)}</span><div class="bar"><i style="width:${Math.max(3, x.volume / maxVol * 100)}%"></i></div><strong>${volText(x.volume)}</strong></div>`;
    const depth = (asks.length || bids.length) ? `<div class="depth-box"><h4>五档盘口深度 · 买盘红 / 卖盘绿 · 单位手（收盘/最新快照）</h4><div class="depth-levels"><div class="depth-col">${asks.map((x, i) => depthRow("ask", 5 - i, x)).join("")}</div><div class="depth-col">${bids.map((x, i) => depthRow("bid", i + 1, x)).join("")}</div></div></div>` : "";
    const flowLag = Number(flow.flow_lag_sessions || 0);
    const scanDate = String(S.data?.meta?.fetched_at || "").slice(0, 10);
    const flowStale = flow.multi_tier_available && (flow.flow_is_stale === true || Boolean(flow.flow_date && scanDate && flow.flow_date < scanDate));
    const flowLagTxt = flowLag ? `落后最新行情 ${flowLag} 个交易日` : `早于行情快照 ${esc(scanDate || "—")}`;
    const flowDateNote = flow.multi_tier_available && flowStale
      ? `多档资金截至 ${esc(flow.flow_date || "—")}，${flowLagTxt}（不可当作当日超大单；以腾讯当日主力与实时盘口为主）`
      : `多档资金截至 ${esc(flow.flow_date || flow.quote_time || "—")}`;
    return `<div class="detail-section"><h3>订单流与盘口 <small>主动买卖 / 五档委托 / 多档资金历史 · ${flowDateNote}</small></h3><div class="metric-grid">${boxes.map(([l, v, sub]) => `<div class="metric-box"><span>${l}</span><strong>${v}</strong><small>${esc(sub)}</small></div>`).join("")}</div>${depth}</div>`;
  }
  function deepChipHtml(s) {
    const deep = s.deep || {}, chip = deep.chip || {};
    if (!chip.available) return "";
    const h = chip.heatmap || {};
    const cr = s.chip_risk || {};
    const crReasons = Array.isArray(cr.reasons) ? cr.reasons : [];
    const boxes = [
      ["筹码/成本分", fmtNum(chip.chip_score, 1), "0–100"],
      ["主力成本估算", fmtMoney(chip.main_cost_estimate), `覆盖 ${chip.main_cost_coverage_days ?? 0} 日`],
      ["现价相对主力成本", fmtSignedPct(chip.main_cost_premium_pct, 2), (chip.main_cost_premium_pct ?? 0) > 20 ? "成本上方；需结合位置/筹码" : ((chip.main_cost_premium_pct ?? 0) >= 0 ? "成本上方" : "低于估算成本")],
      ["筹码平均成本", fmtMoney(chip.chip_avg_cost), "日换手三角分布估算"],
      ["获利盘", fmtNum(chip.profit_ratio_pct, 1) + "%", "现价以下筹码占比"],
      ["套牢盘 / 上方供给", fmtNum(chip.overhead_supply_pct, 1) + "%", "现价以上筹码占比"],
      ["90%筹码宽度", fmtNum(chip.concentration90_width_pct, 1) + "%", "越小越集中"],
      ["底部筹码占比", chip.bottom_chip_pct == null ? "—" : fmtNum(chip.bottom_chip_pct, 1) + "%", "筹码分布下三分之一；越少越需防高位派发"],
      ["价格位置（160日）", chip.price_position_pct == null ? "—" : fmtNum(chip.price_position_pct, 0) + "%", "0=区间低点 · 100=区间高点"],
      ["筹码结构风险", cr.available ? `${fmtNum(cr.score, 0)}/100 · ${esc(cr.label || "")}` : "—", "位置/获利盘/宽度/底部筹码（启发式）"],
      ["筹码峰", fmtMoney(chip.chip_poc_price), "筹码分布最高峰"],
      ["VWAP5 / 10 / 20", `${fmtNum(chip.vwap5, 2)}/${fmtNum(chip.vwap10, 2)}/${fmtNum(chip.vwap20, 2)}`, "成交额加权均价"],
    ];
    const signedPctCell = (v) => v === null || v === undefined ? "—" : `<span class="${pctClass(v)}">${fmtSignedPct(v, 2)}</span>`;
    const signedShare = (v) => v === null || v === undefined ? "—" : `<span class="${pctClass(v)}">${v >= 0 ? "+" : "−"}${fmtNum(Math.abs(v), 2)} 元</span>`;
    const signedWan = (v) => v === null || v === undefined ? "—" : `<span class="${pctClass(v)}">${v >= 0 ? "+" : "−"}${fmtNum(Math.abs(v), 0)} 万</span>`;
    let smartHtml = "";
    if (s.asset_class !== "fund" && chip.smart_money_score !== undefined && chip.smart_money_score !== null) {
      const smBoxes = [
        ["大单盈利因子", fmtNum(chip.smart_money_score, 1), "超大单35% · 大单30% · 主力20% · 均额比15%"],
        ["超大单平均成本", fmtMoney(chip.super_avg_cost, 3), "20日正超大单净流入加权VWAP"],
        ["超大单平均获利", signedPctCell(chip.super_avg_profit_pct), "现价 / 平均成本 − 1"],
        ["超大单平均每股浮盈", signedShare(chip.super_avg_pnl_per_share), "现价 − 平均成本"],
        ["超大单估算合计浮盈", signedWan(chip.super_float_pnl_wan), "Σ正净流入额×(现价/当日VWAP−1)"],
        ["超大单日均流入 / 流出", `${fmtFlow(chip.super_avg_inflow_wan)} / ${fmtFlow(chip.super_avg_outflow_wan)}`, `均额比 ${fmtNum(chip.super_inflow_outflow_ratio, 2)} · 正流入 ${chip.super_positive_days_20 ?? "—"} 日`],
        ["大单平均成本", fmtMoney(chip.large_avg_cost, 3), "20日正大单净流入加权VWAP"],
        ["大单平均获利", signedPctCell(chip.large_avg_profit_pct), "现价 / 平均成本 − 1"],
        ["大单平均每股浮盈", signedShare(chip.large_avg_pnl_per_share), "现价 − 平均成本"],
        ["大单估算合计浮盈", signedWan(chip.large_float_pnl_wan), "Σ正净流入额×(现价/当日VWAP−1)"],
        ["大单日均流入 / 流出", `${fmtFlow(chip.large_avg_inflow_wan)} / ${fmtFlow(chip.large_avg_outflow_wan)}`, `均额比 ${fmtNum(chip.large_inflow_outflow_ratio, 2)} · 正流入 ${chip.large_positive_days_20 ?? "—"} 日`],
        ["主力平均流入 / 流出", `${fmtFlow(chip.main_avg_inflow_wan)} / ${fmtFlow(chip.main_avg_outflow_wan)}`, `均额流入/流出比 ${fmtNum(chip.main_inflow_outflow_ratio, 2)}`],
        ["超大单平均获利（60日）", signedPctCell(chip.super_avg_profit_pct_60), `60日平均成本 ${fmtMoney(chip.super_avg_cost_60, 3)}`],
        ["大单平均获利（60日）", signedPctCell(chip.large_avg_profit_pct_60), `60日平均成本 ${fmtMoney(chip.large_avg_cost_60, 3)}`],
      ];
      smartHtml = `<div class="detail-section smart-money-section"><h3>大单平均成本 · 平均获利 · 平均盈亏 <small>20日正净流入额加权VWAP · 模型估算，未计中途卖出，不是已实现盈亏</small></h3><div class="metric-grid">${smBoxes.map(([l, v, sub]) => `<div class="metric-box"><span>${l}</span><strong>${v}</strong><small>${esc(sub)}</small></div>`).join("")}</div><p class="chart-notes">读法：平均获利越高说明正净流入筹码浮盈越厚，但是否构成兑现压力要看价格位置与筹码结构——低位/刚突破且筹码锁定可从轻，高位+筹码发散+底部筹码少才更需防回吐。若价格低于大单平均成本，说明大单被套、反弹有解套抛压。估算合计浮盈仅把正净流入日视为仍未卖出的筹码，忽略实际减仓/调仓，因此只能作为“大单盈利结构”的代理变量，不能当作真实账户盈亏。</p></div>`;
    }
    const guide = [];
    if (cr.available && crReasons.length) {
      guide.push(...crReasons);
      guide.push("判定：低位/刚突破且筹码锁定，高获利盘更多是持仓稳定；高位、筹码发散、底部筹码减少同时出现，获利回吐警示才更强。");
      guide.push("这是位置与筹码结构的纪律提示，不是涨跌预测；筹码为日换手三角分布估算，不是真实账户持仓。");
    } else {
      if ((chip.main_cost_premium_pct ?? 0) > 25) guide.push("现价明显高于主力成本估算；若同时处于高位且筹码发散，获利回吐风险会上升。");
      else if ((chip.main_cost_premium_pct ?? 0) >= 0) guide.push("现价位于主力成本估算上方；需结合位置与筹码松紧判断主力兑现压力。");
      else guide.push("现价低于主力成本估算，存在被套筹码与反弹解套抛压，勿仅凭“便宜”抄底。");
      if ((chip.profit_ratio_pct ?? 0) >= 95) guide.push("获利盘超过95%；低位锁仓与高位派发的含义不同，需结合底部筹码与筹码宽度。");
      else if ((chip.profit_ratio_pct ?? 0) >= 55) guide.push("获利盘处于中高区间，趋势较强但已有一定浮盈盘。");
      else guide.push("获利盘偏低，套牢供给仍多，需要放量突破筹码峰/价值区确认。");
    }
    const crTone = cr.level === "high" ? "danger" : (cr.level === "moderate" ? "warn" : "good");
    const crHtml = cr.available ? `<div class="chip-risk-banner ${crTone}">
      <div><strong>${esc(cr.label || "筹码结构")} · 风险分 ${fmtNum(cr.score, 0)}/100</strong><span>${esc(crReasons.join(" "))}</span></div>
      <small>${esc(cr.note || "")}</small>
    </div>` : "";
    const heatText = h.available ? `分钟成交密集峰(POC) <b>${fmtMoney(h.poc_price)}</b>，70%价值区 <b>${fmtMoney(h.value_area_low)}–${fmtMoney(h.value_area_high)}</b>，近 ${h.session_count} 个交易日。` : "分钟热力暂不可用。";
    return `${smartHtml}${crHtml}<div class="detail-section"><h3>主力成本与筹码 <small>模型估算 · 非真实账户持仓成本</small></h3><div class="metric-grid">${boxes.map(([l, v, sub]) => `<div class="metric-box"><span>${l}</span><strong>${v}</strong><small>${esc(sub)}</small></div>`).join("")}</div>
      <div class="detail-two-col">
        <div class="chart-card"><div class="chart-head"><h3>筹码成本分布</h3><span class="tiny-muted">金色=获利盘 / 蓝色=上方套牢盘</span></div><div class="chip-wrap"><canvas id="chipCanvas"></canvas></div><p class="chart-notes">${esc(chip.method_note || "")}</p></div>
        <div class="chart-card"><div class="chart-head"><h3>如何读这张成本图</h3><span class="tiny-muted">模型口径提示</span></div><ul class="exit-rules" style="margin-top:9px">${guide.map((g) => `<li>${esc(g)}</li>`).join("")}<li>主力成本：${esc(chip.main_cost_method || "—")}；只作位置与回撤风险的代理变量。</li><li>持仓成本不是交易所披露数据，任何“主力成本”都无法被散户精确知道。</li></ul></div>
      </div>
      ${h.available ? `<div class="heatmap-card"><div class="chart-head"><h3>成交量热力 · 近 ${h.session_count} 日分钟量分布</h3><span class="tiny-muted">10分钟 × 24价格带 · 越亮成交越密</span></div><div class="heatmap-wrap"><canvas id="heatmapCanvas"></canvas></div><div class="heatmap-legend"><span>${heatText}</span><span class="heat-scale"><span>低</span><i style="background:#0f1f30"></i><i style="background:#15486e"></i><i style="background:#1d8bb0"></i><i style="background:#d7a758"></i><i style="background:#ff725b"></i><span>高</span></span></div><p class="chart-notes">读法：横向看日内什么时段成交密集，纵向看堆积在哪些价位；黄色虚线为成交密集峰(POC)，白色虚线为现价。历史已成交量不等于未来支撑，放量也可能是派发。</p></div>` : ""}
    </div>`;
  }
  function deepNewsHtml(s) {
    const deep = s.deep || {}, news = deep.news || {};
    if (s.asset_class === "fund") return `<div class="news-box"><div class="news-top"><h3>场内基金 · 不含个股公告/研报情绪因子</h3></div><p class="chart-notes">ETF/LOF/REITs 是基金份额，不适用个股公告、财经媒体个股情绪与券商个股评级模型。本终端对基金只使用价格行为、基金五因子、盘口主动买卖、成交额加权成本与分钟热力；未用个股新闻情绪给基金打分，也不会把基金与A股综合分混排。基金自身公告、分红、拆分、清盘/溢价风险请到基金管理人及交易所公告核对。</p></div>`;
    if (!news) return "";
    const media = news.media || [], notices = news.notices || [], research = news.research || [];
    const tagMap = { positive: "正面", neutral: "中性", negative: "负面", risk: "风险" };
    const item = (x, kind) => {
      const tag = `<span class="sentiment-tag ${esc(x.sentiment || "neutral")}">${tagMap[x.sentiment] || "信息"}</span>`;
      const inner = `<span class="news-title">${esc(x.title)}</span><div class="news-meta">${kind === "notice" ? `<span class="sentiment-tag neutral">公告</span>` : ""}${tag}<time>${esc(String(x.published_at || x.date || "").slice(0, 16))}</time><span>${esc(x.source || "")}</span></div>`;
      return x.url ? `<a class="news-item" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${inner}</a>` : `<div class="news-item">${inner}</div>`;
    };
    const riskList = [...(news.severe_recent || []), ...(news.risk_warnings || [])];
    return `<div class="news-box"><div class="news-top"><h3>公告、研报与媒体情绪 <small class="tiny-muted" style="font-weight:400">规则词典初判 · 点击标题核对原文</small></h3><div class="news-stats"><span class="news-stat pos">正面 ${news.positive_count ?? 0}</span><span class="news-stat neg">负面 ${news.negative_count ?? 0}</span><span class="news-stat">中性 ${news.neutral_count ?? 0}</span><span class="news-stat neg">风险命中 ${news.risk_count ?? 0}</span><span class="news-stat">情绪分 ${fmtNum(news.score, 1)}</span>${news.analyst_rating ? `<span class="news-stat">研报 ${esc(news.analyst_rating)} · ${esc(news.analyst_institution || "—")}</span>` : ""}</div></div>
      ${riskList.length ? `<div class="reason-tags">${riskList.slice(0, 6).map((r) => `<span class="reason-tag" title="${esc(r.title)}">${esc(String(r.published_at || r.date || "").slice(0, 10))} · ${esc((r.terms || []).join("、") || "风险提示")} · ${esc(String(r.title || "").slice(0, 30))}</span>`).join("")}</div>` : ""}
      <div class="news-cols"><div class="news-feed"><h4>财经媒体 <small>近14天 · ${media.length} 条</small></h4>${media.length ? media.slice(0, 6).map((m) => item(m, "media")).join("") : `<div class="news-empty">近14天未检索到相关媒体新闻。</div>`}</div>
        <div><div class="news-feed"><h4>交易所公告 <small>近50天 · ${notices.length} 条</small></h4>${notices.length ? notices.slice(0, 5).map((m) => item(m, "notice")).join("") : `<div class="news-empty">近期无公告。</div>`}</div>
        <div class="news-feed" style="margin-top:10px"><h4>券商研报 <small>${news.analyst_rating ? `最新 ${esc(news.analyst_rating)} · ${esc(news.analyst_institution || "—")} · ${esc(news.analyst_date || "")}` : "近1年无覆盖"}</small></h4>${research.length ? research.slice(0, 4).map((r) => `<a class="news-item" ${r.url ? `href="${esc(r.url)}" target="_blank" rel="noopener noreferrer"` : ""}><div class="research-line"><strong><span class="rating-chip">${esc(r.rating || "—")}</span>${esc(r.title)}</strong><small>${esc(r.institution || "")} · ${esc(r.published_at || "")}${r.industry ? " · " + esc(r.industry) : ""}${r.eps_2026 != null ? ` · 2026E EPS ${fmtNum(r.eps_2026, 2)} / PE ${fmtNum(r.pe_2026, 1)}` : ""}</small></div></a>`).join("") : `<div class="news-empty">券商覆盖较少，情绪分主要来自公告与媒体。</div>`}</div></div></div>
      <p class="chart-notes">情绪分为规则词典粗筛（正面词、风险词、公告/媒体时效权重、研报评级），不等于事实判断；可能把行业新闻误归为个股利好、把“解除质押/终止减持”等误判，系统已做部分短语修正并保留匹配词与原文链接。</p></div>`;
  }
  function detailHtml(detail) {
    const s = detail.stock;
    const meta = signalMeta(s);
    const r = s.raw || {}, t = s.technicals || {}, f = s.factors || {};
    const p = s.plan;
    const selected = meta.st === "selected";
    const factorsList = FACTORS.map(([k, label, cls, color]) => `<div class="factor-line"><span>${label}</span><div class="fbar"><i class="${cls}" style="width:${Math.max(0, Math.min(100, num(f[k]) ?? 0))}%"></i></div><strong>${num(f[k]) === null ? "—" : fmtNum(f[k], 1)}</strong></div>`).join("");
    const support = [...(s.strategy_reasons || [])];
    if (!support.length) support.push("当前量化因子或技术确认不足，未形成明确的正向交易逻辑。");
    const risks = [...(s.block_reasons || [])];
    const isFund = s.asset_class === "fund";
    const riskFlags = isFund ? [] : advRiskFlags(s);
    for (const flag of riskFlags) { const line = `风险标签：${flag}`; if (!risks.includes(line)) risks.push(line); }
    const overPen = isFund ? null : advOverheat(s), actionScore = isFund ? null : num(s.action_score);
    const riskLevel = isFund ? "normal" : advRiskLevel(s);
    const riskLevelLabel = { normal: "正常", watch: "偏热观察", high: "高风险" }[riskLevel] || "正常";
    const posMult = isFund ? 1 : advPositionMult(s);
    const entryNote = isFund ? "" : advEntryNote(s);
    if (!isFund) { const entryLine = `执行纪律：${entryNote}`; if (!risks.includes(entryLine)) risks.push(entryLine); }
    risks.push(`当前全市场温度 ${fmtNum(S.data.breadth.temperature, 1)}（${S.data.breadth.regime_label}），系统性风险会同时影响所有短线仓位。`);
    risks.push("订单流、五档盘口与资金流只是公开数据的近似观察，主力成本/筹码为模型估算，新闻情绪为关键词规则初筛；均可能误判或遗漏，重要公告必须核对原文。");
    risks.push("本终端只有在连接你授权的 QMT 官方柜台后才会同步真实账户级持仓/委托；未连接时不存在任何真实券商数据。隔夜消息、停牌、涨跌停、折溢价、流动性与交易权限可能导致实际结果显著偏离模型。");
    const plan = planHtml(s);
    const sharesDefault = p && p.shares > 0 ? p.shares : 100;
    const statusNote = isFund ? `基金五因子 ${fmtNum(s.quant_score, 1)} · 技术 ${fmtNum(s.technical_score, 1)} · 盘口主动买卖 ${fmtNum(s.order_flow_score, 1)} · 成本热力 ${fmtNum(s.chip_score, 1)} · 基金综合 ${fmtNum(s.final_score, 1)} ${s.signal_grade ? `· ${esc(s.signal_grade)} 级` : ""}（独立模型，不参与A股排名）` : `基础 ${fmtNum(s.quant_score, 1)} · 技术 ${fmtNum(s.technical_score, 1)} · 订单流 ${fmtNum(s.order_flow_score, 1)} · 大单盈利 ${fmtNum(s.smart_money_score, 1)} · 筹码 ${fmtNum(s.chip_score, 1)} · 情绪 ${fmtNum(s.news_score, 1)} · 综合 ${fmtNum(s.final_score, 1)}${actionScore !== null ? ` · 执行分 ${fmtNum(actionScore, 1)}` : ""}${overPen !== null ? ` · 风险扣 ${fmtNum(overPen, 1)}` : ""} ${s.signal_grade ? `· ${esc(s.signal_grade)} 级` : ""}`;
    const showRiskInfo = !isFund && (riskFlags.length || actionScore !== null || overPen !== null || riskLevel !== "normal" || entryNote);
    const riskStrip = showRiskInfo ? `<div class="drawer-risk-strip">
        ${(actionScore !== null || overPen !== null) ? `<div class="drawer-score-chips">${num(s.final_score) !== null ? `<span class="risk-metric"><small>综合分</small><b>${fmtNum(s.final_score, 1)}</b></span>` : ""}${actionScore !== null ? `<span class="risk-metric focus"><small>执行分</small><b>${fmtNum(actionScore, 1)}</b></span>` : ""}${overPen !== null ? `<span class="risk-metric ${overPen > 0 ? "warn" : ""}"><small>风险扣分(0–3)</small><b>${fmtNum(overPen, 1)}</b></span>` : ""}<span class="risk-metric ${riskLevel === "high" ? "warn" : riskLevel === "watch" ? "focus" : ""}"><small>风险等级</small><b>${esc(riskLevelLabel)}</b></span><span class="risk-metric ${posMult < 1 ? "warn" : ""}"><small>仓位提示</small><b>${posMult < 1 ? `半仓 ×${fmtNum(posMult, 1)}` : "正常 ×1.0"}</b></span><small class="risk-metric-note">执行分 = 综合分 − 风险扣分（短线急涨+筹码结构，软扣分；只影响排序与仓位提示）</small></div>` : ""}
        ${riskFlags.length ? `<div class="drawer-risk-row"><span class="drawer-risk-label">风险标签</span>${riskTagsHtml(riskFlags, 8)}</div>` : ""}
        <div class="drawer-heat-warning"><strong>${riskLevel === "high" ? "高风险 · 建议半仓" : riskLevel === "watch" ? "偏热观察 · 等确认" : "执行参考 · 重节奏"}</strong><span>${esc(entryNote)}</span></div>
      </div>` : "";
    const acctOptions = (S.accounts || []).map((a) => `<option value="${esc(a.id)}" ${a.id === S.selectedAccountId ? "selected" : ""}>${esc(a.name)} · ${esc(a.account_type_label)}</option>`).join("");
    const orderBox = S.accounts?.length ? `<div class="sim-box"><div class="sim-head"><strong>实盘下单 / 真实人工待办</strong><span>QMT账户 → 真实限价委托直达券商；人工账本 → 仅生成真实待办，官方App成交后回填</span></div>
        <form class="sim-form" data-sim-form>
          <input type="hidden" name="symbol" value="${esc(s.symbol)}">
          <label class="sim-field"><span>真实交易账户</span><select name="account_id">${acctOptions}</select></label>
          <label class="sim-field"><span>方向</span><select name="side"><option value="buy">买入</option><option value="sell">卖出</option></select></label>
          <label class="sim-field"><span>限价</span><input name="price" type="number" min="0.001" step="0.001" value="${esc(s.price)}" required></label>
          <label class="sim-field"><span>股数</span><input name="shares" type="number" min="${isFund ? 100 : (s.board === "科创板" ? 200 : 100)}" step="${isFund ? 100 : (s.board === "科创板" ? 1 : 100)}" value="${esc(sharesDefault)}" required></label>
          <button class="btn btn-primary" type="submit">${isFund ? "提交真实基金委托/待办" : "提交真实委托/待办"}</button>
        </form>
        <p class="sim-hint-detail"><b>不模拟撮合。</b>QMT实盘账户：先同步券商，再提交限价单，成交以券商回报为准、未成交不记持仓；真实人工账本：只生成待办，请到券商官方App真实成交后回账户中心回填。尚未连接真实券商时不会产生任何订单。</p>
      </div>` : `<div class="sim-box"><div class="sim-head"><strong>真实账户下单</strong><span>尚未连接真实券商</span></div><p class="sim-hint-detail">本版本已下线模拟撮合。请先到“账户交易”连接 QMT / miniQMT 官方柜台，或登记真实券商人工确认账本；未连接真实账户前不提供下单入口，也不会伪造持仓或成交。</p></div>`;
    return `<div class="drawer-header">
      <div class="drawer-top">
        <div class="drawer-id"><div class="drawer-overline">${esc(s.name)} · ${esc(s.board)} · ${esc(s.symbol.toUpperCase())}</div><div class="drawer-name-row"><h2>${esc(s.name)}</h2><span class="drawer-company-code">${esc(s.code)}</span><span class="board-pill">${esc(s.board)}</span></div></div>
        <div class="drawer-price-wrap"><span class="drawer-price">${fmtNum(s.price, 2)}</span><span class="drawer-change ${pctClass(s.change_pct)}">${fmtSignedPct(s.change_pct, 2)}</span></div>
        <button class="drawer-close" type="button" data-close-drawer aria-label="关闭详情" title="关闭详情（Esc）">×</button>
      </div>
      <div class="drawer-status-row">${chipHtml(meta.label, meta.cls)}<span class="drawer-status-note">${statusNote}</span><button type="button" class="btn btn-primary btn-small drawer-rule-cta" data-rule-open="${esc(s.symbol)}" data-rule-name="${esc(s.name)}" data-rule-source="${esc(S.detailSource || "")}">制定交易规则</button></div>
      ${riskStrip}
      </div>
      ${plan}
      <div class="detail-two-col">
        <div class="chart-card kline-card" id="klineCard">
          <div class="chart-head kline-head">
            <div class="kline-title-block"><h3>日K线 · 前复权</h3><div id="klineRangeInfo" class="kline-meta">—</div></div>
            <div class="chart-legend"><span class="ma5-color"><i class="ma5-color" style="background:#f4c15e"></i>MA5</span><span class="ma10-color"><i style="background:#4abcfa"></i>MA10</span><span class="ma20-color"><i style="background:#b29aff"></i>MA20</span><span class="ma60-color"><i style="background:#ff8d78"></i>MA60</span></div>
          </div>
          <div class="kline-toolbar">
            <div class="kline-ranges" role="group" aria-label="K线时间范围">
              <button type="button" class="kline-chip" data-kline-range="3m" aria-pressed="false" title="近 60 个交易日">3月</button>
              <button type="button" class="kline-chip" data-kline-range="6m" aria-pressed="false" title="近 120 个交易日">6月</button>
              <button type="button" class="kline-chip" data-kline-range="1y" aria-pressed="false" title="近 250 个交易日（默认）">1年</button>
              <button type="button" class="kline-chip" data-kline-range="all" aria-pressed="false" title="全部可用数据（最多 300 个交易日）">全部</button>
            </div>
            <div class="kline-actions" role="group" aria-label="K线缩放与全屏">
              <button type="button" class="kline-btn" data-kline-zoom="out" aria-label="缩小K线" title="缩小">−</button>
              <button type="button" class="kline-btn" data-kline-zoom="in" aria-label="放大K线" title="放大">＋</button>
              <button type="button" class="kline-btn" data-kline-zoom="reset" aria-label="重置为近一年" title="重置为近一年">↺</button>
              <button type="button" class="kline-btn kline-expand-btn" id="klineExpandBtn" aria-label="全屏查看K线" aria-expanded="false" title="全屏/放大图表"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4.5H4.5V9M15 4.5h4.5V9M9 19.5H4.5V15M15 19.5h4.5V15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg><span>全屏</span></button>
            </div>
          </div>
          <div class="kline-viewline"><span id="klineViewInfo">—</span><span class="kline-hint">双指缩放 · 拖动平移 · 滚轮缩放 · 点按查看十字光标</span></div>
          <div class="kline-wrap"><canvas id="klineCanvas" aria-label="日K线图，支持缩放、平移与十字光标"></canvas><div id="klineTooltip" class="kline-tooltip" hidden></div></div>
        </div>
        <div class="radar-card"><div class="chart-head"><h3>${isFund ? "基金五因子雷达" : "六因子雷达"}</h3><span class="tiny-muted">${isFund ? "0–100 · 基金池截面 · 无估值" : "0–100 · 全市场截面"}</span></div><div class="radar-wrap"><canvas id="radarCanvas"></canvas></div><div class="factor-list">${factorsList}</div></div>
      </div>
      ${metricsHtml(s)}
      ${technicalHtml(s)}
      ${deepOrderFlowHtml(s)}
      ${deepChipHtml(s)}
      ${deepNewsHtml(s)}
      <div class="thesis-grid">
        <div class="thesis-card good"><h4>＋ 支持逻辑</h4><ul>${support.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
        <div class="thesis-card bad"><h4>！ 风险提示与拦截条件</h4><ul>${[...new Set(risks)].map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
      </div>
      ${p ? `<div class="detail-section"><h3>离场与风控规则 <small>执行前先知道什么时候认错</small></h3><ul class="exit-rules">${p.exit_rules.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      <div class="ai-stock-box"><div class="ai-stock-head"><h3>AI 个股快问快答 · ${esc(S.data.llm?.model_display || "未配置")}</h3><button class="btn btn-outline btn-small" type="button" id="aiStockBtn" data-ai-stock="${esc(s.symbol)}">AI 解读这只股</button></div><div id="aiStockResult" class="ai-stock-result"></div></div>
      ${orderBox}
      <div class="source-foot">行情：${esc(detail.history_source || "腾讯证券公开行情")} · K线：${esc(detail.history_source || "腾讯前复权")} · 个股数据更新 ${esc(fmtDateTime(S.data.meta.fetched_at))} · 最新K线日期 ${esc(t.last_date || "—")}<br>${esc(S.data.app.disclaimer)}</div>
      <div class="drawer-rulebar">
        <div class="drawer-rulebar-text"><strong>把这只股票变成可执行规则</strong><span>生成同花顺口令（含股票名+买入+卖出）+ 止损价 + 回测 + 券商设置清单；仅生成计划，不下单。</span></div>
        <div class="drawer-rulebar-actions"><button type="button" class="btn btn-outline" data-close-drawer>先看看</button><button type="button" class="btn btn-primary" data-rule-open="${esc(s.symbol)}" data-rule-name="${esc(s.name)}" data-rule-source="${esc(S.detailSource || "")}">制定交易规则 →</button></div>
      </div>`;
  }
  function drawerLoadingHtml(symbol) {
    return `<div class="drawer-top">
        <div class="drawer-id"><div class="drawer-overline">STOCK DOSSIER · LOADING</div><div class="drawer-name-row"><h2>正在加载 ${esc(symbol)}…</h2></div></div>
        <button class="drawer-close" type="button" data-close-drawer aria-label="关闭详情" title="关闭详情（Esc）">×</button>
      </div>
      <div class="drawer-state"><div class="drawer-loading-row" aria-hidden="true"><i></i><i></i><i></i></div><strong>正在加载 K 线、因子和交易计划…</strong><small>读取近一年以上日K（最多 300 个交易日）、订单流、筹码与新闻情绪数据。加载过程中可随时关闭。</small></div>`;
  }
  function drawerErrorHtml(symbol, message) {
    return `<div class="drawer-top">
        <div class="drawer-id"><div class="drawer-overline">STOCK DOSSIER · UNAVAILABLE</div><div class="drawer-name-row"><h2>${esc(symbol)} · 详情加载失败</h2></div></div>
        <button class="drawer-close" type="button" data-close-drawer aria-label="关闭详情" title="关闭详情（Esc）">×</button>
      </div>
      <div class="drawer-state error"><strong>无法加载该股票的深度数据</strong><small>${esc(message || "请稍后重试")}</small><div class="drawer-state-actions"><button type="button" class="btn btn-outline" data-retry-detail="${esc(symbol)}">重试</button><button type="button" class="btn btn-quiet" data-close-drawer>关闭</button></div></div>`;
  }
  async function openDetail(symbol, source = null) {
    $("searchDropdown").hidden = true;
    S.lastFocus = document.activeElement;
    resetKlineChart();
    S.detail = null; S.detailSymbol = symbol; S.detailSource = source || null;
    const seq = ++S.detailReqSeq;
    const drawer = $("stockDrawer");
    $("drawerBackdrop").hidden = false;
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    drawer.scrollTop = 0;
    document.body.classList.add("drawer-open");
    $("drawerContent").innerHTML = drawerLoadingHtml(symbol);
    try {
      const detail = await api(`/api/stock/${encodeURIComponent(symbol)}`);
      if (seq !== S.detailReqSeq || !drawer.classList.contains("open")) return;
      S.detail = detail; S.detailSymbol = symbol;
      $("drawerContent").innerHTML = detailHtml(detail);
      window.requestAnimationFrame(() => window.requestAnimationFrame(drawDetailCharts));
    } catch (error) {
      if (seq !== S.detailReqSeq || !drawer.classList.contains("open")) return;
      $("drawerContent").innerHTML = drawerErrorHtml(symbol, error.message);
      toast(`个股详情加载失败：${error.message}`, "error");
    }
  }
  function closeDrawer() {
    const drawer = $("stockDrawer");
    if (!drawer.classList.contains("open")) return;
    S.detailReqSeq = (S.detailReqSeq || 0) + 1;
    resetKlineChart();
    drawer.classList.remove("open"); drawer.setAttribute("aria-hidden", "true");
    document.body.classList.remove("drawer-open");
    S.detail = null; S.detailSymbol = null;
    S.detailSource = null;
    window.setTimeout(() => { $("drawerBackdrop").hidden = true; $("drawerContent").innerHTML = ""; }, 320);
    if (S.lastFocus && S.lastFocus.focus) window.setTimeout(() => S.lastFocus.focus(), 50);
  }
  async function copyText(text) {
    try { if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; } } catch (_) { /* fallback */ }
    try { const a = document.createElement("textarea"); a.value = text; a.style.position = "fixed"; a.style.opacity = "0"; document.body.appendChild(a); a.select(); const ok = document.execCommand("copy"); a.remove(); return ok; } catch (_) { return false; }
  }
  async function aiStockAnalyze(button) {
    const symbol = button.dataset.aiStock;
    const box = $("aiStockResult");
    if (!box || button.disabled) return;
    button.disabled = true; button.textContent = "AI 正在读K线…"; box.className = "ai-stock-result loading"; box.textContent = "正在结合这只股票的因子、资金流、K线与风控计划进行研判…";
    try {
      const res = await api(`/api/stock/${encodeURIComponent(symbol)}/ai`, { method: "POST", body: JSON.stringify({ question: "" }) });
      box.className = "ai-stock-result"; box.textContent = res.analysis;
    } catch (error) { box.className = "ai-stock-result"; box.textContent = `分析失败：${error.message}`; toast(`AI 个股解读失败：${error.message}`, "error"); }
    finally { button.disabled = false; button.textContent = "重新解读"; }
  }

  // ------------------------- settings & model dialogs -------------------------
  function handleMobileAction(action) {
    if (action === "logout") {
      if (!window.confirm("确定退出当前账号吗？\n\n仅退出当前设备，不会影响其他设备上的登录。")) return;
      logoutCurrent();
      return;
    }
    if (action === "server") { openServerDialog().catch(() => {}); return; }
    if (action === "account") { openAccountDialog(); return; }
    if (action === "totp") { openAccountDialog({ focusTotp: true }); return; }
    if (action === "admin") { openAdminConsole(); return; }
    if (action === "strategy") { openStrategyDialog(); return; }
    if (action === "llm") { if (!isAdmin()) { toast("仅管理员可配置模型", "info"); return; } openLlmDialog(); return; }
    if (action === "refresh") { refreshAll(); return; }
    if (action === "tips") {
      toast("使用提示：空白区域左右滑可切换 5 个主页面（首/末页会亮起白色边条提示已到边界）；在股票横滑表格、行情条等区域滑动时先滚动内容，到边缘后第一次只显示“再滑一次”提示，3 秒内再滑一次才切换板块。可在“我的 → 体验与偏好”调整动效、横滑、启动默认页、行情自动刷新和本地缓存。App 内置固定服务器地址；新版本后台下载后提示安装；账号会话 30 天滑动续期，可在“账号与安全”开启两步验证（TOTP）。", "info", 9800);
      return;
    }
    if (action === "about") {
    toast(`量策 QuantDesk V${APP_VERSION} · 自动更新 · 两步验证 TOTP · 账号会话 30 天滑动续期 · 五项导航 · 研究门派 · 高标极热paper · 前瞻paper账本 · 真实QMT验收 · SQLite schema 14`, "info", 6600);
      return;
    }
  }
  function openStrategyDialog() {
    const f = $("strategyForm"), s = S.data.settings;
    for (const k of ["capital", "max_position_pct", "max_exposure_pct", "max_positions", "risk_per_trade_pct", "reward_risk_ratio", "min_score"]) f.elements[k].value = s[k];
    $("strategyDialog").showModal();
  }
  async function saveStrategySettings(event) {
    event.preventDefault();
    const fd = new FormData($("strategyForm"));
    const payload = {};
    for (const k of ["capital", "max_position_pct", "max_exposure_pct", "max_positions", "risk_per_trade_pct", "reward_risk_ratio", "min_score"]) payload[k] = Number(fd.get(k));
    showLoading("正在重算仓位与选股名单…", "新风险预算 → ATR止损 → 手数 → 总敞口约束");
    try {
      const res = await api("/api/settings", { method: "POST", body: JSON.stringify(payload) });
      S.data = res; S.aiDirty = true; renderAll(); $("strategyDialog").close(); toast("策略参数已保存，交易计划和风控额度已重算。");
    } catch (error) { toast(`保存失败：${error.message}`, "error"); } finally { hideLoading(); }
  }
  async function resetStrategy() {
    showLoading("恢复默认短线小资金参数…");
    try { S.data = await api("/api/settings/reset", { method: "POST", body: "{}" }); S.aiDirty = true; renderAll(); $("strategyDialog").close(); toast("已恢复默认参数并重算。"); }
    catch (error) { toast(`恢复失败：${error.message}`, "error"); } finally { hideLoading(); }
  }
  function syncProviderFields() {
    const checked = $("llmForm").querySelector('input[name="provider"]:checked')?.value || "dsh_account";
    $("dshFields").hidden = checked !== "dsh_account";
    $("apiFields").hidden = checked !== "openai_compatible";
  }
  function openLlmDialog() {
    if (!isAdmin()) { toast("仅管理员可配置模型", "info", 3800); return; }
    const llm = S.data.llm;
    const form = $("llmForm");
    const prov = llm.provider === "openai_compatible" ? "openai_compatible" : "dsh_account";
    form.querySelector(`input[name="provider"][value="${prov}"]`).checked = true;
    $("dshModel").value = llm.dsh_models?.includes(llm.model) ? llm.model : "deepseek-flash";
    $("apiBase").value = llm.provider === "openai_compatible" ? (llm.base_url || "") : "";
    $("apiModel").value = llm.provider === "openai_compatible" ? (llm.model || "") : "";
    $("apiKey").value = "";
    $("apiKey").placeholder = llm.provider === "openai_compatible" && llm.has_api_key ? "已保存在本机（留空保持不变）" : "sk-…（仅保存在本机后端）";
    $("providerDshState").textContent = llm.dsh_models && llm.provider === "dsh_account" && llm.connected ? "本机已登录" : (llm.has_api_key ? "API Key 已配置" : "可切换到账号登录");
    $("llmTestResult").hidden = true;
    syncProviderFields();
    $("llmDialog").showModal();
  }
  function llmFormPayload() {
    const form = $("llmForm");
    const provider = form.querySelector('input[name="provider"]:checked')?.value || "dsh_account";
    if (provider === "dsh_account") return { provider, model: $("dshModel").value };
    const payload = { provider, base_url: $("apiBase").value.trim(), model: $("apiModel").value.trim() };
    const key = $("apiKey").value.trim();
    if (key) payload.api_key = key;
    return payload;
  }
  async function saveLlmConfig(event, closeAfter = true) {
    if (event) event.preventDefault();
    if (!isAdmin()) { toast("需要管理员权限：仅管理员可配置模型。", "error", 4200); return false; }
    const resultBox = $("llmTestResult");
    try {
      const res = await api("/api/llm/config", { method: "POST", body: JSON.stringify(llmFormPayload()) });
      S.data.llm = res.llm;
      renderAI();
      if (closeAfter) { $("llmDialog").close(); toast("模型配置已保存。"); }
      return true;
    } catch (error) {
      resultBox.className = "llm-test-result error"; resultBox.textContent = `保存失败：${error.message}`; resultBox.hidden = false;
      return false;
    }
  }
  async function testLlm() {
    if (!isAdmin()) { toast("需要管理员权限：仅管理员可配置模型。", "error", 4200); return; }
    const box = $("llmTestResult");
    box.hidden = false; box.className = "llm-test-result"; box.textContent = "正在保存并测试模型连接…";
    if (!(await saveLlmConfig(null, false))) return;
    $("testLlmBtn").disabled = true;
    try {
      const res = await api("/api/llm/test", { method: "POST", body: "{}" });
      box.className = "llm-test-result"; box.textContent = `连接成功 · ${res.model} · ${fmtNum(res.elapsed_seconds, 2)} 秒 · ${String(res.result || "").replace(/\s+/g, " ").slice(0, 140)}`;
      toast("模型连接测试成功。");
    } catch (error) { box.className = "llm-test-result error"; box.textContent = `连接测试失败：${error.message}`; }
    finally { $("testLlmBtn").disabled = false; }
  }

  // ------------------------- global search -------------------------
  function updateSearchResults() {
    const q = $("globalSearch").value.trim().toLowerCase();
    const dd = $("searchDropdown");
    if (!q) { dd.hidden = true; S.searchResults = []; return; }
    S.searchResults = S.data.universe.filter((x) => (x.name || "").toLowerCase().includes(q) || x.code.includes(q) || x.symbol.includes(q)).slice(0, 10);
    S.searchFocus = -1;
    dd.hidden = false;
    dd.innerHTML = S.searchResults.length ? S.searchResults.map((x, i) => `<button type="button" class="search-result" data-search-symbol="${esc(x.symbol)}"><span class="sr-main"><strong>${esc(x.name)} <span class="neutral" style="font:500 9.5px var(--mono)">${esc(x.code)}</span></strong><small>${esc(x.asset_class === "fund" ? "场内" + x.board : x.board)} · ${esc(x.eligible ? (x.final_score !== null && x.final_score !== undefined ? (x.asset_class === "fund" ? "基金模型精选" : "已进技术精筛") : (x.asset_class === "fund" ? "基金因子池" : "因子入池")) : (x.reason || "未入池"))}</small></span><span class="sr-price ${pctClass(x.change_pct)}">${fmtNum(x.price, 2)} <small>${fmtSignedPct(x.change_pct, 2)}</small></span><span class="sr-score">${x.final_score !== null && x.final_score !== undefined ? fmtNum(x.final_score, 1) : (x.quant_score !== null && x.quant_score !== undefined ? fmtNum(x.quant_score, 1) : "—")}</span></button>`).join("") : `<div class="search-empty">没有找到“${esc(q)}”相关的沪深A股或场内基金。<br>当前范围：上交所/深交所人民币交易的A股、ETF/LOF/REITs/封闭基金（6位代码或名称）。北交所、B股、港股通、可转债不在范围。</div>`;
    setSearchFocus(S.searchFocus);
  }
  function setSearchFocus(index) {
    const items = $$(".search-result");
    if (!items.length) { S.searchFocus = -1; return; }
    S.searchFocus = (index + items.length) % items.length;
    items.forEach((el, i) => el.classList.toggle("focus", i === S.searchFocus));
    items[S.searchFocus].scrollIntoView({ block: "nearest" });
  }
  function chooseSearch(symbol) {
    $("globalSearch").value = ""; $("searchDropdown").hidden = true; $("globalSearch").blur();
    openDetail(symbol);
  }

  // ------------------------- loading / polling / events -------------------------
  async function refreshAll() {
    if (!isAdmin()) { toast("需要管理员权限：仅管理员可刷新全市场。", "error", 4200); return; }
    if (S.refreshing) return;
    S.refreshing = true;
    const btn = $("refreshBtn");
    btn.classList.add("loading"); btn.disabled = true; btn.querySelector("span").textContent = "刷新全市场中…";
    try {
      const previousUniverse = S.data?.universe || [];
      const res = await api("/api/refresh?lite=1", { method: "POST", body: "{}" });
      if (previousUniverse.length) {
        res.universe = previousUniverse;
        res.meta = { ...(res.meta || {}), universe_omitted: false };
      }
      S.data = res; S.aiDirty = Boolean(res.ai && res.ai.market_fetched_at !== res.meta.fetched_at);
      renderAll();
      loadUniverse(true);
      loadSignalReview(true);
      if (isAdmin() && isPaperView() && !$("autoForm").contains(document.activeElement)) await loadAccounts(S.selectedAccountId);
      toast(`全市场快照已更新 · ${res.meta.returned_rows} 行 · ${fmtNum(res.meta.elapsed_seconds, 1)} 秒`);
    } catch (error) { toast(`刷新失败：${error.message}（仍展示上次快照）`, "error", 6000); }
    finally { S.refreshing = false; btn.classList.remove("loading"); btn.disabled = false; btn.querySelector("span").textContent = "刷新全市场"; }
  }
  // ------------------------- V3.2 strategy lab + shadow simulation -------------------------
  function labNum(v, digits = 1) { const n = num(v); return n === null ? "—" : n.toFixed(digits); }
  function labSigned(v, digits = 1) { return fmtSignedPct(v, digits); }
  function labCls(v) { const n = num(v); return n === null || n === 0 ? "" : (n > 0 ? "up" : "down"); }
  function labWinLabel(key) { return { full: "全期", train: "训练期", oos: "样本外" }[key] || key; }
  function labWinLabelFor(d, key) {
    if (d && Array.isArray(d.backtest_window) && d.backtest_window.length) return { full: "全期", train: "校准段", oos: "验证段" }[key] || labWinLabel(key);
    return labWinLabel(key);
  }
  function labWinRange(key) { const w = S.labData?.windows?.[key]; return w ? `${w[0]} → ${w[1]}` : ""; }
  function labSummaryHtml(m) {
    if (!m || m.trades_closed === undefined) return "";
    return `<div class="lab-kpis">
      <div class="lab-kpi"><small>全期收益</small><strong class="${labCls(m.total_return_pct)}">${labSigned(m.total_return_pct)}</strong></div>
      <div class="lab-kpi"><small>最大回撤</small><strong class="down">${labNum(m.max_drawdown_pct)}%</strong></div>
      <div class="lab-kpi"><small>夏普</small><strong class="${num(m.sharpe) > 0 ? "gold" : ""}">${labNum(m.sharpe, 2)}</strong></div>
      <div class="lab-kpi"><small>平仓交易</small><strong>${m.trades_closed}</strong></div>
    </div>`;
  }
  function labVerdictHtml(s) {
    if (s.group !== "improved") {
      if (s.flow_required) return `<span class="lab-verdict flow">资金流仅近120日</span>`;
      return `<span class="lab-verdict fail">单票示例 · 未达广泛验证</span>`;
    }
    return `<span class="lab-verdict pass">训练+样本外均超池内基准</span>`;
  }
  async function loadStrategyDetail(id, render = true) {
    if (!id) return;
    S.labSelectedId = id; S.labDetailBusy = true;
    try {
      const r = await api(`/api/strategies/${encodeURIComponent(id)}`);
      if (S.labSelectedId === id) S.labDetail = r;
    } catch (error) {
      toast(`策略报告加载失败：${error.message}`, "error", 4500);
      if (render) renderLab();
    } finally { S.labDetailBusy = false; if (render) renderLab(); }
  }
  async function selectLabStrategy(id) {
    if (!id) return;
    S.labSelectedId = id; S.labDetail = null; renderLab();
    const el = $("labStrategyDetail"); if (el) el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    await loadStrategyDetail(id);
  }
  function closeLabDetailForBack() {
    S.labDetail = null; S.labSelectedId = null; S.labDetailBusy = false;
    if (S.view === "trade" && S.tradeTab === "strategies") renderLab();
    const list = $("labStrategyList");
    if (list) { try { list.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } }
  }
  async function loadSimAccount(id, render = true) {
    if (!id) return;
    S.simSelectedId = id;
    try {
      const r = await api(`/api/sim/accounts/${encodeURIComponent(id)}`);
      if (S.simSelectedId === id) S.simState = r;
    } catch (error) { toast(`模拟账户加载失败：${error.message}`, "error", 4500); }
    if (render) renderLab();
  }
  async function selectSimAccount(id) {
    if (!id) return;
    const same = id === S.simSelectedId;
    S.simListOnly = false;
    if (same && S.simState) { renderLab(); return; }
    S.simSelectedId = id; S.simState = null; renderLab();
    await loadSimAccount(id);
  }
  async function loadReview(run = false) {
    if (run && !isAdmin()) { toast("需要管理员权限：只有管理员可生成每日复盘。", "error", 4200); return; }
    if (S.reviewBusy) return;
    S.reviewBusy = true; renderLab();
    try {
      const r = run ? await api("/api/review/run", { method: "POST", body: "{}" }) : await api("/api/review");
      S.reviewState = run ? r.review : r; S.reviewLoaded = true;
      if (run) toast(r.message || "复盘已生成。", "success", 5000);
    } catch (error) { toast(`复盘${run ? "生成" : "加载"}失败：${error.message}`, "error", 5200); }
    finally { S.reviewBusy = false; renderLab(); }
  }
  async function applyDefense(accountId, mode) {
    if (!isAdmin()) { toast("需要管理员权限：防守模式仅管理员可调整。", "error", 4200); return; }
    if (!accountId || S.reviewBusy) return;
    const reason = { normal: "复盘后恢复常规风控", half: "复盘提醒：新开仓减半", paused: "复盘预警：暂停新开仓" }[mode] || "";
    S.reviewBusy = true; renderLab();
    try {
      const r = await api(`/api/sim/accounts/${encodeURIComponent(accountId)}/defense`, { method: "POST", body: JSON.stringify({ mode, reason }) });
      if (r.accounts) S.labData.simAccounts = r.accounts;
      if (S.simSelectedId === accountId) S.simState = r.state;
      toast(r.message || "防守模式已更新。", "success", 4600);
      S.reviewBusy = false;
      await loadReview(true);
    } catch (error) { toast(`设置防守模式失败：${error.message}`, "error", 5200); S.reviewBusy = false; renderLab(); }
  }
  function renderLabReview() {
    const root = $("labReviewRoot"); if (!root) return;
    const rv = S.reviewState;
    const badge = $("labReviewBadge");
    if (badge) badge.textContent = S.reviewBusy ? "…" : String(rv?.accounts?.length || 0);
    if (!rv) { root.innerHTML = `<div class="panel lab-loading">尚未生成复盘。${isAdmin() ? "点击“回放并生成今日复盘”，系统会按实际开盘/收盘价格核对信号偏差、回撤、相对基准与市场环境。" : "每日复盘由管理员回放生成；普通成员可在此查看已生成的复盘结果。"}</div>`; return; }
    const accts = rv.accounts || [];
    const mk = rv.market || {};
    const regimeCls = mk.regime === "risk_off" ? "alert" : (mk.regime === "risk_on" ? "healthy" : "watch");
    const modeLabel = { normal: "正常执行", half: "新仓减半", paused: "暂停新开仓" };
    const statusCls = { alert: "alert", watch: "watch", warming: "warming", normal: "healthy" };
    const levelBadge = { alert: "红色预警", watch: "黄色提醒", info: "提示" };
    const triggerHtml = (t) => `<div class="rv-trigger ${esc(t.level)}"><div class="rv-trigger-head"><span class="rv-level ${esc(t.level)}">${levelBadge[t.level] || esc(t.level)}</span><strong>${esc(t.title)}</strong></div><p>${esc(t.detail)}</p><p class="rv-action"><b>怎么做：</b>${esc(t.action)}</p></div>`;
    const execRows = (list) => (list || []).map((x) => {
      const stCls = x.status === "skipped" || x.status === "stale_pending" ? "bad" : (x.status === "filled" ? "good" : (x.status === "awaiting_next_session" ? "wait" : "info"));
      const gapTxt = x.open_gap_pct == null ? "—" : `${x.open_gap_pct > 0 ? "+" : ""}${Number(x.open_gap_pct).toFixed(2)}%`;
      const cmTxt = x.next_close_move_pct == null ? "—" : `${x.next_close_move_pct > 0 ? "+" : ""}${Number(x.next_close_move_pct).toFixed(2)}%`;
      const favTxt = x.favorable_move_pct == null ? "—" : `${x.favorable_move_pct > 0 ? "+" : ""}${Number(x.favorable_move_pct).toFixed(2)}%`;
      const flagTxt = (x.flags || []).length ? (x.flags || []).map((f) => ({ open_gap: "开盘跳空", close_reversal: "次日收盘反向", limit_skip: "涨跌停未成交" }[f] || f)).join(" / ") : "—";
      return `<tr><td>${esc(x.signal_date)}</td><td class="name">${esc(x.name)}<small>${esc(x.code)}</small></td><td><span class="lab-verdict ${x.action === "buy" ? "fail" : "pass"}">${x.action === "buy" ? "买入" : "卖出"}</span></td><td class="num">${fmtNum(x.signal_price, 2)}</td><td>${x.next_date ? esc(x.next_date) : "待下一交易日"}<small>${x.next_open == null ? "尚无实际开盘/收盘" : `开${fmtNum(x.next_open, 2)} / 收${fmtNum(x.next_close, 2)}`}</small></td><td class="num ${x.open_gap_pct == null ? "" : Math.abs(x.open_gap_pct) >= 3 ? "up" : ""}">${gapTxt}</td><td class="num ${x.next_close_move_pct == null ? "" : (x.next_close_move_pct > 0 ? "up" : x.next_close_move_pct < 0 ? "down" : "")}">${cmTxt}</td><td class="num ${x.favorable_move_pct == null ? "" : (x.favorable_move_pct > 0 ? "up" : x.favorable_move_pct < 0 ? "down" : "")}">${favTxt}</td><td><span class="rv-exec ${stCls}">${esc(x.status_label)}</span>${flagTxt !== "—" ? `<small class="rv-flag">${esc(flagTxt)}</small>` : ""}${x.order_note ? `<small>${esc(x.order_note)}</small>` : ""}</td></tr>`;
    }).join("");
    root.innerHTML = `<div class="panel rv-top"><div><span class="panel-eyebrow">DAILY REVIEW · SIGNAL vs ACTUAL · RISK THROTTLE</span><h3>每日复盘与偏差预警 <span class="rv-status ${regimeCls}">市场：${esc(mk.label || "—")}</span></h3><p>复盘把每笔信号价与<b>次日实际开盘/收盘</b>对齐，并对照回测/基准；只给风控建议，不会偷偷改指标参数。${rv.generated_at ? `生成于 ${esc(fmtDateTime(rv.generated_at))} · 数据截至 ${esc(rv.trade_date || "—")}。` : ""}</p></div><div class="rv-top-actions"><button type="button" class="btn btn-primary admin-only" data-review-run ${S.reviewBusy ? "disabled" : ""}>${S.reviewBusy ? "正在回放并计算…" : "回放并生成今日复盘"}</button></div></div>
      <div class="panel rv-market"><div class="rv-market-head"><span class="panel-eyebrow">MARKET REGIME · EQUAL-WEIGHT BASKET</span><span class="rv-status ${regimeCls}">${esc(mk.label || "—")}</span></div><div class="rv-market-grid"><div><small>基准指数</small><strong>${fmtNum(mk.benchmark_level, 0)}</strong><span>日涨跌 ${labSigned(mk.benchmark_day_pct ?? 0)}</span></div><div><small>MA20 / MA60</small><strong>${fmtNum(mk.ma20, 0)} / ${fmtNum(mk.ma60, 0)}</strong><span>${mk.below_ma20 ? "跌破MA20" : "站上MA20"} · ${mk.below_ma60 ? "跌破MA60" : "站上MA60"}</span></div><div><small>站上MA20个股</small><strong>${labNum(mk.above_ma20_pct, 1)}%</strong><span>站上MA60 ${labNum(mk.above_ma60_pct, 1)}%</span></div><div><small>20日涨幅中位数</small><strong>${labSigned(mk.median_ret20_pct ?? 0)}</strong><span>${mk.stocks_count || 0}只样本</span></div></div><p class="rv-market-note">${esc(mk.risk_note || "")}</p></div>
      ${accts.length ? accts.map((a) => {
        const sm = a.summary || {}, ex = a.execution || {};
        const mode = a.defense_mode || "normal", sug = a.suggested_defense || {};
        return `<div class="panel rv-card">
          <div class="rv-card-head"><div><div class="rv-title-line"><h3>${esc(a.name)}</h3><span class="rv-status ${statusCls[a.status] || "warming"}">${esc(a.status_label || a.status)}</span><span class="rv-score" title="复盘健康分（风控触发扣分，不是收益预测）">健康分 ${a.health_score}</span></div><p>${esc(a.strategy_name)} · 数据截至 ${esc(a.trade_date)} · 当前防守：<b>${esc(a.defense_label || modeLabel[mode])}</b></p></div><div class="rv-defense admin-only"><span>防守模式</span><div class="rv-defense-btns">${["normal", "half", "paused"].map((m) => `<button type="button" data-defense-account="${esc(a.account_id)}" data-defense-mode="${m}" class="rv-def-btn ${mode === m ? "active" : ""} ${sug.mode === m && mode !== m ? "suggest" : ""}" ${S.reviewBusy ? "disabled" : ""}>${modeLabel[m]}${sug.mode === m && mode !== m ? " · 建议" : ""}</button>`).join("")}</div></div></div>
          <div class="rv-summary-grid"><div><small>虚拟总资产</small><strong>${fmtMoney(sm.total_equity ?? 0, 0)}</strong><span>收益率 ${labSigned(sm.total_return_pct ?? 0)} · 相对基准 ${labSigned(sm.excess_return_pct ?? 0)}</span></div><div><small>当前回撤 / 最大回撤</small><strong class="${(sm.current_drawdown_pct || 0) < 0 ? "down" : ""}">${labNum(sm.current_drawdown_pct ?? 0, 2)}% / ${labNum(sm.max_drawdown_pct ?? 0, 2)}%</strong><span>回测全期最大回撤 ${labNum(sm.backtest_maxdd_pct ?? 0, 2)}%</span></div><div><small>近${sm.rolling_days || 0}日滚动超额</small><strong class="${labCls(sm.rolling_excess_pct)}">${sm.rolling_excess_pct == null ? "—" : labSigned(sm.rolling_excess_pct)}</strong><span>基准同窗口对照</span></div><div><small>近期平仓胜率 / 连亏</small><strong>${sm.recent_win_rate_pct == null ? "—" : labNum(sm.recent_win_rate_pct, 1) + "%"} <span class="rv-small">连亏 ${sm.consecutive_losses ?? 0}笔</span></strong><span>回测胜率 ${sm.backtest_win_rate_pct == null ? "—" : labNum(sm.backtest_win_rate_pct, 1) + "%"} · 回测全期收益 ${labSigned(sm.backtest_full_return_pct ?? 0)}</span></div></div>
          <div class="rv-suggest"><b>系统建议：</b>${esc(sug.label || "—")} — ${esc(sug.reason || "")} ${mode !== (sug.mode || "normal") ? (isAdmin() ? `<em>（当前与建议不一致，可直接点上方对应防守按钮应用）</em>` : `<em>（当前与建议不一致，防守模式调整仅管理员可操作）</em>`) : ""}</div>
          ${(a.triggers || []).length ? `<div class="rv-triggers">${(a.triggers || []).map(triggerHtml).join("")}</div>` : `<div class="rv-ok">当前没有风控触发；继续按规则执行并积累前瞻样本。</div>`}
          ${(a.recommendations || []).length ? `<div class="rv-rec"><h4>复盘结论与调整建议</h4><ul>${a.recommendations.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>${(a.research_notes || []).length ? `<div class="rv-research"><b>研究层候选调整（仅记录假设，不自动应用；须重新回测训练/样本外）：</b><ul>${a.research_notes.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}</div>` : ""}
          <div class="rv-exec-head"><h4>信号价 vs 次日实际开盘/收盘 <em>${ex.signals_reviewed || 0}条信号：待验证 ${ex.awaiting || 0} · 已成交 ${ex.filled || 0} · 跳过 ${ex.skipped || 0} · 跳空≥${ex.gap_threshold_pct || 3}% ${ex.gap_events || 0} · 次日收盘反向≥${ex.reversal_threshold_pct || 2}% ${ex.reversal_events || 0}</em></h4><span>“有利变动”：买入看次日收盘相对信号价涨幅；卖出看避免的跌幅。未成交/涨跌停不记为成交。</span></div>
          <div class="lab-table-wrap rv-exec-wrap"><table class="lab-table"><thead><tr><th>信号日</th><th>股票</th><th>方向</th><th class="num">信号收盘价</th><th>次日实际开/收</th><th class="num">开盘跳空</th><th class="num">次日收盘变动</th><th class="num">有利变动</th><th>执行状态 / 偏差标记</th></tr></thead><tbody>${execRows(ex.rows) || `<tr><td colspan="9" class="lab-empty">暂无信号。下一次收盘后生成待验证信号。</td></tr>`}</tbody></table></div>
          <div class="rv-foot">防守模式只影响<b>后续新买入</b>：减半=仓位预算×0.5；暂停新开仓=跳过新的买入信号；已有持仓的止损/止盈与卖出不受影响。当前为虚拟影子盘，不连接券商/同花顺。</div>
        </div>`;
      }).join("") : `<div class="panel lab-loading">还没有可复盘的模拟账户。</div>`}
      <div class="lab-disclaimer">${esc(rv.disclaimer || "")}</div>`;
  }
  async function loadLab(force = false) {
    if (S.labBusy) return;
    S.labBusy = true;
    try {
      const [strat, sim, review] = await Promise.all([api("/api/strategies"), api("/api/sim"), api("/api/review").catch(() => null)]);
      S.labData = {
        ...strat,
        researchPlaybooks: strat.researchPlaybooks || strat.research_playbooks || null,
        simAccounts: sim.accounts || [], simDefaults: sim.defaults || {}, simStrategies: sim.strategies || [], simDisclaimer: sim.disclaimer || "",
      };
      S.labLoaded = true;
      // 策略库与规则交易共用同一份 /api/strategies 结果，避免重复请求。
      if (Array.isArray(S.labData.strategies) && S.labData.strategies.length) { S.ruleStrategies = S.labData.strategies; S.ruleStrategiesLoaded = true; }
      if (review) { S.reviewState = review; S.reviewLoaded = true; }
      if (!S.labData.strategies.some((x) => x.id === S.labSelectedId)) S.labSelectedId = S.labData.strategies.find((x) => x.group === "improved")?.id || S.labData.strategies[0]?.id || null;
      const accounts = S.labData.simAccounts;
      if (!S.simSelectedId || !accounts.some((a) => a.account.id === S.simSelectedId)) {
        S.simSelectedId = (accounts.find((a) => a.account.strategy_id === "v2_breakout_trail") || accounts[0])?.account?.id || null;
      }
      if (S.simSelectedId) {
        try { S.simState = await api(`/api/sim/accounts/${encodeURIComponent(S.simSelectedId)}`); } catch (_) { S.simState = null; }
      } else S.simState = null;
      if (S.labSelectedId) {
        try { S.labDetail = await api(`/api/strategies/${encodeURIComponent(S.labSelectedId)}`); } catch (_) { S.labDetail = null; }
      }
    } catch (error) {
      S.labData = S.labData || null;
      const el = $("labStrategyList"); if (el) el.innerHTML = `<div class="panel lab-loading">策略实验室数据加载失败：${esc(error.message)}<br><button type="button" class="btn btn-outline" id="labRetryBtn" style="margin-top:8px">重试</button></div>`;
      toast(`策略实验室加载失败：${error.message}`, "error", 5000);
    } finally { S.labBusy = false; renderLab(); }
  }
  function setLabTab(tab) {
    if (tab === "guide") { openTradeGuide(); return; }
    if (!["strategies", "sim", "review"].includes(tab)) return;
    setTradeTab(tab);
  }
  function labPctScaled(v) {
    const n = num(v);
    if (n === null) return null;
    return Math.abs(n) < 1 ? n * 100 : n;
  }
  function labRuleRowsHtml(d) {
    const extra = [];
    const sl = labPctScaled(d.stop_loss_pct), tr = labPctScaled(d.trail_stop_pct);
    if (sl !== null && sl > 0) extra.push(`收盘风控止损：自买入成本跌${sl.toFixed(0)}%`);
    if (tr !== null && tr > 0) extra.push(`移动止盈：自持仓期最高收盘回撤${tr.toFixed(0)}%`);
    if (num(d.max_hold_days) !== null && num(d.max_hold_days) > 0) extra.push(`最长持有 ${num(d.max_hold_days)} 个交易日`);
    if (num(d.max_entry_gap_pct) !== null) extra.push(`次日高开 > ${fmtNum(labPctScaled(d.max_entry_gap_pct), 1)}% 不追`);
    return `<div class="lab-rule-box">
      <div class="lab-rule-row"><b class="buy">买入条件</b><div>${esc(d.ths_buy || d.buy_cn || "—")}<small>截图/同花顺自然语言口径；请在同花顺AI策略编辑助手中核对识别结果。</small></div></div>
      <div class="lab-rule-row"><b class="sell">卖出条件</b><div>${esc(d.ths_sell || d.sell_cn || "—")}<small>${extra.length ? "QuantDesk 影子盘/回测叠加风控：" + esc(extra.join("；")) + "。同花顺口令不自动包含该叠加项。" : "不含额外止损；同花顺与影子盘均按此条件执行。"}</small></div></div>
      <div class="lab-rule-row"><b>量化定义</b><div>${esc(d.definition || "—")}</div></div>
    </div>`;
  }
  function labTradesHtml(trades) {
    const list = (trades || []).slice(-24).reverse();
    if (!list.length) return `<div class="lab-empty">暂无已平仓交易。该规则在样本期内没有产生可成交的完整交易，或全部买入被涨跌停/仓位限制拦截。</div>`;
    return `<div class="lab-trades-wrap"><table class="lab-table"><thead><tr><th>日期</th><th>股票</th><th>方向</th><th class="num">价格</th><th class="num">股数</th><th class="num">盈亏</th><th>原因</th></tr></thead><tbody>${list.map((t) => `<tr><td>${esc(t.trade_date || "")}</td><td class="name">${esc(t.name || t.code || t.symbol)}<small>${esc(t.code || "")}</small></td><td><span class="lab-verdict ${t.side === "buy" ? "fail" : "pass"}">${t.side === "buy" ? "买入" : "卖出"}</span></td><td class="num">${fmtNum(t.price, 2)}</td><td class="num">${t.shares}</td><td class="num ${t.pnl == null ? "" : (t.pnl > 0 ? "up" : t.pnl < 0 ? "down" : "")}">${t.pnl == null ? "—" : `${t.pnl > 0 ? "+" : ""}${fmtNum(t.pnl, 0)}<small>${labSigned(t.pnl_pct)}</small>`}</td><td>${esc(t.reason || "")}</td></tr>`).join("")}</tbody></table></div>`;
  }
  // V3.9.3: searchable / filterable research index, inspired by the video's strategy-pool workflow
  // (find by name/source/method, then inspect assumptions and risk). It filters our existing reports;
  // it does not import the video's 758-entry dataset or present a return leaderboard.
  const LAB_GROUP_LABEL = { improved: "池内检验候选", short: "短线研究", examples: "截图复刻" };
  function labStrategyGroup(s) {
    if (s.group === "improved") return "improved";
    if (s.group === "short_term" || s.group === "short") return "short";
    return "examples";
  }
  function labFilteredStrategies(items = S.labData?.strategies || []) {
    const tokens = String(S.labQuery || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
    return items.filter((s) => {
      if (S.labFilter !== "all" && labStrategyGroup(s) !== S.labFilter) return false;
      if (!tokens.length) return true;
      const hay = [s.id, s.name, s.source, s.ths_buy, s.buy_cn, s.ths_sell, s.sell_cn, s.thesis, s.definition, s.window_note].filter(Boolean).join(" ").toLowerCase();
      return tokens.every((t) => hay.includes(t));
    });
  }
  function syncLabFilterControls(items = S.labData?.strategies || []) {
    const counts = { all: items.length, improved: 0, short: 0, examples: 0 };
    items.forEach((s) => { const key = labStrategyGroup(s); if (key in counts) counts[key] += 1; });
    $$(".lab-filter-chip[data-lab-filter]").forEach((btn) => {
      const key = btn.dataset.labFilter, on = key === S.labFilter;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      const em = btn.querySelector("em"); if (em) em.textContent = String(counts[key] ?? 0);
    });
    const input = $("labFilterInput");
    if (input && document.activeElement !== input && input.value !== S.labQuery) input.value = S.labQuery;
    const clear = $("labFilterClear"); if (clear) clear.hidden = !S.labQuery;
    const summary = $("labFilterSummary");
    const filtering = S.labFilter !== "all" || Boolean(S.labQuery.trim());
    const labWrap = $("view-lab"); if (labWrap) labWrap.classList.toggle("lab-filtering", filtering);
    if (summary) {
      const matched = labFilteredStrategies(items).length;
      const parts = [`显示 <strong class="lab-research-count">${matched}</strong> / ${items.length} 份研究`];
      if (S.labQuery.trim()) parts.push(`关键词「${esc(S.labQuery.trim())}」`);
      if (S.labFilter !== "all") parts.push(`分组「${LAB_GROUP_LABEL[S.labFilter] || esc(S.labFilter)}」`);
      summary.innerHTML = parts.join(" · ");
    }
  }
  function applyLabFilterChange() {
    if (!S.labData) return;
    const filtered = labFilteredStrategies();
    if (!S.labSelectedId || !filtered.some((s) => s.id === S.labSelectedId)) {
      S.labSelectedId = filtered[0]?.id || null;
      S.labDetail = null;
      if (S.labSelectedId) loadStrategyDetail(S.labSelectedId);
    }
    renderLab();
  }
  function setLabFilter(filter) {
    if (!["all", "improved", "short", "examples"].includes(filter) || filter === S.labFilter) return;
    S.labFilter = filter;
    applyLabFilterChange();
  }
  function rpClaimBadge(level, shortMap, tones) {
    const tone = (tones && tones[level]) || "muted";
    return `<span class="rp-claim ${esc(tone)}">${esc((shortMap && shortMap[level]) || level || "研究假设")}</span>`;
  }
  function researchPlaybooksHtml(rp) {
    if (!rp || !Array.isArray(rp.masters) || !rp.masters.length) return "";
    const claimShort = rp.claim_short || {}, tones = rp.claim_tones || {};
    const ruleNames = { universe: "股票池", entry: "入场", exit: "退出", position: "仓位", risk: "风险", execution_guardrails: "执行护栏" };
    const cards = rp.masters.map((s) => {
      const principles = (s.principles || []).slice(0, 4).map((x) => `<li>${esc(x)}</li>`).join("");
      const factors = (s.factors || []).slice(0, 6).map((f) => `<span class="rp-chip">${esc(f.name || f.id || "")}</span>`).join("");
      const rules = Object.entries(s.rules || {}).map(([k, v]) => `<li><b>${esc(ruleNames[k] || k)}：</b>${esc(String(v))}</li>`).join("");
      const failures = (s.failure_modes || []).slice(0, 5).map((x) => `<li>${esc(x)}</li>`).join("");
      const gaps = (s.data_missing || []).slice(0, 5).map((x) => `<li>${esc(x)}</li>`).join("");
      const paper = (s.paper || []).map((p) => `<div class="rp-paper"><span>${esc(p.name || p.id)}</span><em>${esc(p.status || "")} · 禁止自动实盘</em></div>`).join("");
      return `<article class="rp-card">
        <div class="rp-head"><div><span class="rp-eyebrow">${esc(s.short_name || "研究门派")}</span><h4>${esc(s.name || "")}</h4></div>${rpClaimBadge(s.claim_level, claimShort, tones)}</div>
        <p class="rp-summary">${esc(s.summary || "")}</p>
        <div class="rp-cols"><div><small>核心原则</small><ul>${principles}</ul></div><div><small>可检验因子</small><div class="rp-chips">${factors || '<span class="rp-chip">数据待补</span>'}</div></div></div>
        <details class="rp-more"><summary>规则、失效场景与数据缺口</summary>
          <small>A股翻译 / 规则</small><ul>${rules || "<li>—</li>"}</ul>
          <small>主要失效 / 不可照搬</small><ul>${failures || "<li>—</li>"}</ul>
          <small>本地数据缺口</small><ul>${gaps || "<li>—</li>"}</ul>
          ${paper}
        </details>
      </article>`;
    }).join("");
    let youziHtml = "";
    const y = rp.youzi || {};
    if (y && y.status && y.status !== "pending") {
      const yRules = (y.rules || []).slice(0, 8).map((x) => `<li>${esc(typeof x === "string" ? x : (x.rule || x.name || JSON.stringify(x)))}</li>`).join("");
      youziHtml = `<article class="rp-card rp-youzi"><div class="rp-head"><div><span class="rp-eyebrow">游资实盘拆解 · 仅研究</span><h4>${esc(y.title || "乌江望月 / 游资打法")}</h4></div>${rpClaimBadge(y.claim_level || "untestable", claimShort, tones)}</div><p class="rp-summary">${esc(y.summary || "")}</p>${yRules ? `<details class="rp-more"><summary>提炼规则与可检验假设</summary><ul>${yRules}</ul>${y.source ? `<p class="rp-src">来源：${esc(y.source)}</p>` : ""}</details>` : ""}</article>`;
    }
    let yqHtml = "";
    const yq = rp.youzi_quant || {};
    if (yq && yq.status === "ready") {
      const yqGuards = (yq.exclusion_guards || []).slice(0, 5).map((g) => `<li><b>${esc(g.id || "")} ${esc(g.name || "")}</b>：${esc(g.action || "")} <small>${esc(g.status || "")}</small></li>`).join("");
      const yqWatch = (yq.watchlist || []).map((w) => `<li><b>${esc(w.id || "")} ${esc(w.name || "")}</b>：${esc(w.status || "")}<br><small>${esc(w.reason_not_candidate || "")}</small></li>`).join("");
      const yqGaps = [...(yq.untestable || []), ...(yq.data_gaps || [])].slice(0, 10).map((x) => `<li>${esc(typeof x === "string" ? x : JSON.stringify(x))}</li>`).join("");
      yqHtml = `<article class="rp-card rp-youzi"><div class="rp-head"><div><span class="rp-eyebrow">游资打法量化检验 · 105 规则 / 3,135 检验</span><h4>没有可上线正 alpha；只留排除护栏</h4></div>${rpClaimBadge("negative_evidence", claimShort, tones)}</div><p class="rp-summary">${esc(yq.decision || "")}</p><details class="rp-more"><summary>排除护栏、OOS-only 观察名单与数据缺口</summary>${yqGuards ? `<small>排除 / 风险护栏（不是正 alpha）</small><ul>${yqGuards}</ul>` : ""}${yqWatch ? `<small>仅观察（严禁上线）</small><ul>${yqWatch}</ul>` : ""}${yqGaps ? `<small>未完成 / 数据缺口</small><ul>${yqGaps}</ul>` : ""}${yq.candidate_absence_reason ? `<p class="rp-src">候选通过率说明：${esc(yq.candidate_absence_reason)}</p>` : ""}<p class="rp-src">详细报告：build/research_v310/youzi_quant/report.md 与 candidate_rules.json；T+1 口径、真实成本、训练/OOS 双检验。</p></details></article>`;
    }
    const kr = (rp.masters_local_tests && rp.masters_local_tests.key_results) || {};
    const names = { mom_12_1: "12-1月动量", trend_template: "趋势模板 6/6", lowvol_60: "60日低波", ey_fwd: "分析师前瞻EY" };
    const evRows = Object.entries(kr).map(([k, v]) => {
      const ic = num(v.mean_ic), t = num(v.ic_t), net = num(v.head_net_100k_total_pct), ew = num(v.ew_total_pct), mdd = num(v.head_mdd_pct);
      return `<tr><td>${esc(names[k] || k)}</td><td class="num">${ic === null ? "—" : (ic >= 0 ? "+" : "") + fmtNum(ic, 4)}${t === null ? "" : ` <small>(t=${fmtNum(t, 2)})</small>`}</td><td class="num">${net === null ? "—" : labSigned(net) + "%"}</td><td class="num">${ew === null ? "—" : labSigned(ew) + "%"}</td><td class="num">${mdd === null ? "—" : fmtNum(mdd, 1) + "%"}</td></tr>`;
    }).join("");
    const fwd = rp.forward_review_findings || {}, fs = fwd.summary || {}, fc = fwd.coverage || {};
    let fwdHtml = "";
    if (fc.evaluated_t1) {
      const t2n = fs.t2_net_10w || {}, ex = fs.execution_ok || {}, ex2 = fs.execution_ok_t2_net_10w || {};
      fwdHtml = `<div class="rp-evidence-box"><h5>高分池前瞻核对（数据修复后）</h5><p>截至 ${esc(fwd.as_of || "—")}：${fc.evaluated_t1} 个有效样本（${fc.entry_days ?? 0} 个完整入场日），可执行子集 ${fc.execution_ok_events ?? 0} 个。最早可实现 T+1开→T+2收（毛）${fs.t2?.avg_pct == null ? "—" : labSigned(fs.t2.avg_pct) + "%"}，10万净 ${t2n.avg_pct == null ? "—" : labSigned(t2n.avg_pct) + "%"}；可执行子集 2日净(10万) ${ex2.avg_pct == null ? "—" : labSigned(ex2.avg_pct) + "%"}。入场日开→收（不可当日卖）${fs.t1?.avg_pct == null ? "—" : labSigned(fs.t1.avg_pct) + "%"}，可执行子集 ${ex.avg_pct == null ? "—" : labSigned(ex.avg_pct) + "%"}。rank IC ${fs.rank_ic_mean == null ? "—" : fmtNum(fs.rank_ic_mean, 3)}（可执行子集 ${fs.exec_rank_ic_mean == null ? "—" : fmtNum(fs.exec_rank_ic_mean, 3)}）。样本仍少，仅作核对。</p></div>`;
    }
    const papers = (rp.paper_portfolios || []).map((p) => `<div class="rp-paper"><b>${esc(p.name || p.id)}</b><span>${esc(p.notes || "")}</span><em>${esc(p.status || "")} · 禁止自动实盘</em></div>`).join("");
    return `<div class="rp-wrap">
      <div class="lab-section-title"><h3>研究门派 · 大师与游资经验蒸馏 <em>RESEARCH PLAYBOOKS</em></h3><p>${esc(rp.auto_live_notice || "")}</p></div>
      <div class="rp-warn">${esc(rp.disclaimer || "")}</div>
      ${youziHtml}
      ${yqHtml}
      <div class="rp-grid">${cards}</div>
      <details class="rp-evidence"><summary>本地实证、paper 候选与数据缺口（点击展开）</summary>
        <div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>因子/门派代理（17个月月度）</th><th class="num">RankIC</th><th class="num">头部100k净</th><th class="num">同覆盖等权</th><th class="num">头部最大回撤</th></tr></thead><tbody>${evRows || '<tr><td colspan="5" class="lab-empty">暂无数据</td></tr>'}</tbody></table></div>
        ${fwdHtml}
        ${papers ? `<div class="rp-papers"><h5>纸面/观察候选（全部禁止自动实盘）</h5>${papers}</div>` : ""}
        <p class="rp-src">详细报告：build/research_v310/masters/masters_report.md 与 build/research_v310/youzi/；所有结论以研究为准。</p>
      </details>
    </div>`;
  }
  function renderLabStrategies() {
    const list = $("labStrategyList"), detail = $("labStrategyDetail"); if (!list || !detail) return;
    const allItems = S.labData.strategies || [];
    syncLabFilterControls(allItems);
    const items = labFilteredStrategies(allItems);
    if (!items.length) {
      list.innerHTML = `<div class="panel lab-empty-research"><strong>没有找到匹配的策略</strong><span>当前检索与分组下没有研究条目。可以减少关键词，或恢复显示全部研究。</span><button type="button" class="btn btn-outline" data-lab-reset>清除检索与筛选</button></div>`;
      detail.hidden = true; detail.innerHTML = "";
      const discEmpty = $("labDisclaimer"); if (discEmpty) discEmpty.textContent = S.labData.disclaimer || "";
      return;
    }
    const improved = items.filter((x) => x.group === "improved");
    const shorts = items.filter((x) => x.group === "short_term" || x.group === "short");
    const examples = items.filter((x) => x.group !== "improved" && x.group !== "short_term" && x.group !== "short");
    const cards = improved.map((s) => {
      const f = s.windows?.full || {}, o = s.windows?.oos || {};
      return `<button type="button" class="lab-strat-card ${s.id === S.labSelectedId ? "selected" : ""}" data-lab-strategy="${esc(s.id)}">
        <div class="lab-strat-top"><h4>${esc(s.name)}</h4><span class="lab-badge gold">池内检验 · 非实盘保证</span></div>
        <div class="lab-strat-rule"><b>买</b><span>${esc(s.ths_buy || s.buy_cn)}</span><b class="sell">卖</b><span>${esc(s.ths_sell || s.sell_cn)}</span></div>
        ${labSummaryHtml(f)}
        <div class="lab-strat-foot"><span>基准全期 <b>${labSigned(f.benchmark_return_pct)}</b></span><span>训练期 <b class="${labCls(s.windows?.train?.total_return_pct)}">${labSigned(s.windows?.train?.total_return_pct)}</b></span><span>样本外 <b class="${labCls(o.total_return_pct)}">${labSigned(o.total_return_pct)}</b></span></div>
      </button>`;
    }).join("");
    const shortCards = shorts.map((s) => {
      const f = s.windows?.full || {}, tr = s.windows?.train || {}, o = s.windows?.oos || {};
      const shortWin = Array.isArray(s.backtest_window) && s.backtest_window.length;
      return `<button type="button" class="lab-strat-card short-strat-card ${s.id === S.labSelectedId ? "selected" : ""}" data-lab-strategy="${esc(s.id)}">
        <div class="lab-strat-top"><h4>${esc(s.name)}</h4><span class="lab-badge green">研究候选 · 高风险 · 仅小仓</span></div>
        <div class="lab-strat-rule"><b>买</b><span>${esc(s.ths_buy || s.buy_cn)}</span><b class="sell">卖</b><span>${esc(s.ths_sell || s.sell_cn)}</span></div>
        ${s.thesis ? `<p class="lab-strat-thesis">${esc(s.thesis)}</p>` : ""}
        ${s.window_note ? `<p class="lab-strat-window">${esc(s.window_note)}</p>` : ""}
        <div class="lab-strat-foot"><span>全期 <b class="${labCls(f.total_return_pct)}">${labSigned(f.total_return_pct)}</b></span><span>${shortWin ? "校准段(7–9月)" : "训练期"} <b class="${labCls(tr.total_return_pct)}">${labSigned(tr.total_return_pct)}</b></span><span>${shortWin ? "验证段(10–12月)" : "样本外"} <b class="${labCls(o.total_return_pct)}">${labSigned(o.total_return_pct)}</b></span></div>
      </button>`;
    }).join("");
    const rows = examples.map((s) => {
      const f = s.windows?.full || {}, tr = s.windows?.train || {}, o = s.windows?.oos || {};
      return `<tr class="${s.id === S.labSelectedId ? "selected" : ""}" data-lab-strategy="${esc(s.id)}">
        <td class="name">${esc(s.name.replace(/^.*?· /, ""))}<small>${esc(s.source || "")}</small></td>
        <td>${esc(s.ths_buy || s.buy_cn)} <span style="color:#5c7a94">→</span> ${esc(s.ths_sell || s.sell_cn)}</td>
        <td class="num ${labCls(f.total_return_pct)}">${labSigned(f.total_return_pct)}</td>
        <td class="num down">${labNum(f.max_drawdown_pct)}%</td>
        <td class="num ${labCls(tr.total_return_pct)}">${labSigned(tr.total_return_pct)}</td>
        <td class="num ${labCls(o.total_return_pct)}">${labSigned(o.total_return_pct)}</td>
        <td class="num">${labNum(f.sharpe, 2)}</td>
        <td class="num">${f.trades_closed ?? "—"}</td>
        <td>${labVerdictHtml(s)}</td>
      </tr>`;
    }).join("");
    const bench = allItems.find((x) => x.id === "v2_ma_trend");
    list.innerHTML = `
      ${researchPlaybooksHtml(S.labData.researchPlaybooks)}
      ${improved.length ? `<div class="lab-section-title"><h3>池内检验候选 <em>${improved.length} POOL-TESTED</em></h3><p>用同一116只流动性池做训练期/样本外双检验；${improved.length}个候选在两个区间都跑赢池内等权基准。但该池存在幸存者偏差、报告按10万元资金测算，1万元小账户成本后收益更低；<b>不等于全市场alpha，也不保证未来盈利</b>。点击查看规则、净值与交易明细。</p></div>
      <div class="lab-cards">${cards}</div>` : ""}
      ${shorts.length ? `<div class="lab-section-title"><h3>短线研究候选（仅约120日样本 · 高风险 · 仅小仓） <em>${shorts.length} RESEARCH ONLY</em></h3><p>依赖资金流历史（约最近120个交易日、部分个股缺失），无独立长期训练期；window_note 中的 train 为 7–9月校准段、oos 为 10–12月验证段（不是独立长期样本外），阈值也在全样本上参考过。仅研究候选、不保证收益、不构成买入推荐；可在“交易 → 规则交易”中选中后生成同花顺口令与风控，务必小仓+止损。</p></div><div class="lab-cards">${shortCards}</div>` : ""}
      ${examples.length ? `<div class="lab-section-title"><h3>你发来的同花顺截图 · ${examples.length} 个策略复刻 <em>${examples.length} USER EXAMPLES</em></h3><p>截图是单票近两年回测，不能直接当作广泛有效；下面把它们放到同一116只股票池、同一成本与T+1口径下复核。含资金流的策略历史覆盖不足，仅作模板/前瞻观察。短线策略单独列在上方；验证候选与短线策略在“规则交易”中可直接生成同花顺口令。</p></div>
      <div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>策略（点击查看）</th><th>同花顺买入 → 卖出</th><th class="num">全期收益</th><th class="num">最大回撤</th><th class="num">训练期</th><th class="num">样本外</th><th class="num">夏普</th><th class="num">交易</th><th>广泛样本结论</th></tr></thead><tbody>${rows}</tbody></table></div>` : ""}
      <div class="lab-section-title"><h3>同花顺回测 vs 本页广泛样本（同一策略，不同检验）</h3><p>基准=同股票池等权每日再平衡，全期 ${labSigned(bench?.windows?.full?.benchmark_return_pct ?? 0)}、训练期 ${labSigned(bench?.windows?.train?.benchmark_return_pct ?? 0)}、样本外 ${labSigned(bench?.windows?.oos?.benchmark_return_pct ?? 0)}。</p></div>`;
    // detail
    const d = S.labDetail;
    const selectedVisible = items.some((s) => s.id === S.labSelectedId);
    if (!selectedVisible) {
      detail.hidden = true; detail.innerHTML = "";
    } else if (!d || d.id !== S.labSelectedId) {
      detail.hidden = false; detail.innerHTML = `<div class="lab-loading">${S.labDetailBusy ? "正在加载策略回测明细…" : "选择上方任一策略查看净值曲线与交易明细。"}</div>`;
    } else {
      detail.hidden = false;
      const w = (k) => {
        const m = d[k]?.metrics || (d[k] && typeof d[k] === "object" ? d[k] : {});
        const range = (d[k]?.start && d[k]?.end) ? `${d[k].start} → ${d[k].end}` : labWinRange(k);
        return `<div class="lab-window"><small>${labWinLabelFor(d, k)} · ${range}</small><strong class="${num(m.total_return_pct) < 0 ? "neg" : ""}">${labSigned(m.total_return_pct)}</strong><span>基准 ${labSigned(m.benchmark_return_pct)} · 超额 <em>${labSigned(m.excess_return_pct)}</em><br>回撤 ${labNum(m.max_drawdown_pct)}% · 夏普 ${labNum(m.sharpe, 2)} · 平仓 ${m.trades_closed ?? 0} 笔 · 胜率 ${labNum(m.win_rate_pct)}%</span></div>`;
      };
      detail.innerHTML = `<div class="lab-detail-head">
          <div><span class="panel-eyebrow">STRATEGY DOSSIER · ${esc(d.group === "improved" ? "POOL-TESTED CANDIDATE" : ((d.group === "short_term" || d.group === "short") ? "SHORT-TERM STRATEGY · HIGH RISK" : (d.flow_required ? "USER EXAMPLE · FLOW DATA LIMITED" : "USER EXAMPLE · REPLICATED")))}</span>
            <h3>${esc(d.name)}</h3><div class="lab-detail-sub">${esc(d.source || "")} · ${d.group === "improved" ? "训练/样本外均超池内等权基准；基准有幸存者偏差、10万资金口径，不等于全市场alpha，仍不保证未来盈利" : ((d.group === "short_term" || d.group === "short") ? "研究候选 · 高风险 · 仅小仓（约120日样本：7–9月校准段 / 10–12月验证段，非独立长期样本外）；历史统计 ≠ 未来收益，不构成买入推荐" : "截图规则复刻，仅用于比较，不构成推荐")}</div></div>
          <div class="lab-detail-actions"><button type="button" class="btn btn-outline" data-lab-copy="ths">复制同花顺策略口令</button><button type="button" class="btn btn-quiet" data-lab-copy="definition">复制量化定义</button></div>
        </div>
        ${(d.group === "short_term" || d.group === "short") ? `<div class="lab-warn-line"><strong>研究候选 · 高风险 · 仅小仓：</strong>${esc(d.window_note || "仅约120日样本；无独立长期训练期；不保证未来收益。")}${d.flow_required ? " 资金流历史短、部分个股缺失。" : ""} 校准段/验证段不是独立长期样本外，阈值也在全样本上参考过。</div>` : (d.flow_required ? `<div class="lab-warn-line"><strong>数据限制：</strong>该策略依赖新浪四档资金流历史；当前仅约最近120个交易日、部分股票有数据。训练期(2025)无资金流记录、交易数为0；全期/样本外数字只反映近端区间，不能与完整2年策略直接比较，不能称为“已验证有效”。</div>` : "")}
        ${labRuleRowsHtml(d)}
        <p class="lab-thesis"><b>为什么这样做：</b>${esc(d.thesis || "")}</p>
        <div class="lab-window-grid">${w("full")}${w("train")}${w("oos")}</div>
        <div class="lab-chart-head"><h4>全期净值曲线（初始¥100,000）</h4><div class="lab-chart-legend"><span><i class="gold"></i>策略净值</span><span><i class="blue"></i>116只等权基准</span></div></div>
        <canvas id="labEquityCanvas" class="lab-equity-canvas" aria-label="策略与基准净值曲线"></canvas>
        <div class="lab-trades-title"><h4>最近平仓交易（全期共 ${d.full?.trades?.filter((t) => t.side === "sell").length || 0} 笔卖出，最多展示24条）</h4><span>盈亏已扣佣金/印花税；买入不显示盈亏</span></div>
        ${labTradesHtml(d.full?.trades || [])}
        <div class="lab-disclaimer">全期 ${d.full?.start} → ${d.full?.end}；${esc(S.labData.conventions || "")}</div>`;
    }
    const disc = $("labDisclaimer"); if (disc) disc.textContent = S.labData.disclaimer || "";
  }
  function simAccountSummary() {
    return (S.labData?.simAccounts || []).find((x) => x.account.id === S.simSelectedId) || null;
  }
  function renderLabSim() {
    const tabsEl = $("simAccountTabs"), box = $("simAccountDetail"), sel = $("simNewStrategy"); if (!tabsEl || !box) return;
    const accounts = S.labData.simAccounts || [];
    tabsEl.innerHTML = accounts.map((x) => {
      const a = x.account;
      return `<button type="button" class="sim-account-tab ${a.id === S.simSelectedId ? "active" : ""}" data-sim-account="${esc(a.id)}"><span><strong>${esc(a.name)}</strong><small>${esc(a.strategy_id === "v2_breakout_trail" ? "进攻 · 放量突破H" : "主策略 · 双均线G")} · 初始 ¥${nf(0, 0).format(a.initial_cash)}</small></span><em class="${num(a.total_return_pct) < 0 ? "neg" : ""}">${labSigned(a.total_return_pct)}</em></button>`;
    }).join("") || `<div class="lab-empty">还没有模拟账户。</div>`;
    if (sel && !sel.options.length && S.labData.simStrategies?.length) {
      sel.innerHTML = S.labData.simStrategies.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("");
      sel.value = S.simNewStrategy;
    }
    const newPanel = document.querySelector(".sim-new-panel");
    if (newPanel) newPanel.hidden = Boolean(S.simListOnly);
    if (S.simListOnly) {
      box.innerHTML = `<div class="panel sim-list-hint">已返回模拟盘列表：点击上方任一模拟盘标签，查看该账户的持仓、净值与成交明细。${isAdmin() ? "新增模拟盘入口在列表下方。" : ""}</div>`;
      return;
    }
    const st = S.simState;
    if (!st || st.account.id !== S.simSelectedId) { box.innerHTML = `<div class="panel lab-loading">${accounts.length ? "正在加载模拟账户明细…" : (isAdmin() ? "尚无模拟账户；可在下方开一个10万虚拟模拟盘。" : "尚无模拟账户；开新模拟盘仅管理员可操作。")}</div>`; return; }
    const a = st.account, m = st.metrics || {}, pos = st.positions || [], pend = st.pending_orders || [], trades = st.trades || [], eq = st.equity || [];
    const strat = st.strategy || {};
    const pendingRows = pend.length ? `<div class="lab-table-wrap" style="margin-bottom:7px"><table class="lab-table"><thead><tr><th>方向</th><th>股票</th><th>信号日</th><th class="num">信号收盘价</th><th>触发原因</th><th>执行安排</th></tr></thead><tbody>${pend.map((o) => `<tr><td><span class="lab-verdict ${o.side === "buy" ? "fail" : "pass"}">${o.side === "buy" ? "买入" : "卖出"}</span></td><td class="name">${esc(o.name)}<small>${esc(o.code)}</small></td><td>${esc(o.signal_date)}</td><td class="num">${fmtNum(o.signal_price, 2)}</td><td>${esc(o.reason || "")}</td><td>下一交易日开盘价仿真${o.side === "buy" ? "；按名单顺序，仓位满5只后其余跳过" : "；先卖后买"}</td></tr>`).join("")}</tbody></table></div><p class="sim-pending-note"><b>这是模拟挂单，不是券商委托。</b>下一交易日开盘按开盘价±滑点模拟成交；开盘涨停不买、开盘跌停不卖；T+1、100股整数倍、佣金0.03%（最低¥5）、卖出印花税0.05%。</p>` : `<div class="lab-empty">当前没有待成交信号。${a.last_signal_date ? `最近已评估 ${esc(a.last_signal_date)} 收盘信号。` : ""}<br>下一个交易日 15:05 后再点“运行/回放模拟盘”，才会用当日收盘数据生成新的次日信号。</div>`;
    const posRows = pos.length ? `<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>股票</th><th class="num">持仓股数</th><th class="num">成本价</th><th class="num">最新价</th><th class="num">市值</th><th class="num">浮动盈亏</th><th>买入日</th></tr></thead><tbody>${pos.map((p) => `<tr><td class="name">${esc(p.name)}<small>${esc(p.code)}</small></td><td class="num">${p.shares}</td><td class="num">${fmtNum(p.entry_price, 3)}</td><td class="num">${fmtNum(p.last_price, 2)}</td><td class="num">${fmtMoney(p.market_value, 0)}</td><td class="num ${p.unrealized_pnl > 0 ? "up" : p.unrealized_pnl < 0 ? "down" : ""}">${fmtMoneySigned(p.unrealized_pnl, 0)}<small>${labSigned(p.unrealized_pct)}</small></td><td>${esc(p.entry_date)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="lab-empty">尚未成交持仓。${pend.some((o) => o.side === "buy") ? "主模拟盘已有待买信号，待下一交易日开盘回放后生成持仓。" : "等待下一次金叉/突破信号。"}</div>`;
    const recent = (st.recent_orders || []).filter((o) => o.status !== "filled").slice(0, 8);
    const skippedNote = recent.length ? `<div class="lab-trades-title" style="margin-top:9px"><h4>被跳过/未成交的模拟信号</h4><span>涨跌停 / 仓位已满 / 资金不足时会跳过，不伪造成交</span></div><div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>方向</th><th>股票</th><th>信号日</th><th>状态</th><th>说明</th></tr></thead><tbody>${recent.map((o) => `<tr><td>${o.side === "buy" ? "买入" : "卖出"}</td><td class="name">${esc(o.name)}<small>${esc(o.code)}</small></td><td>${esc(o.signal_date)}</td><td><span class="lab-verdict fail">${o.status === "skipped" ? "已跳过" : esc(o.status)}</span></td><td>${esc(o.note || "")}</td></tr>`).join("")}</tbody></table></div>` : "";
    const chartHtml = eq.length >= 2 ? `<canvas id="simEquityCanvas" class="lab-equity-canvas" aria-label="模拟盘净值曲线"></canvas>` : `<div class="lab-empty" style="border:1px dashed #2b435a;border-radius:8px">净值曲线将从首个已回放的交易日开始记录。当前只有起点 ¥100,000；周一收盘后运行回放，即出现第2个净值点。</div>`;
    box.innerHTML = `<div class="panel sim-panel" style="padding:14px 15px">
      <div class="sim-top"><div><span class="panel-eyebrow">SHADOW PAPER ACCOUNT · VIRTUAL MONEY ONLY</span><h3>${esc(a.name)} <span class="lab-badge green">模拟中 · 虚拟资金</span></h3><p>跟随策略：${esc(a.strategy_name)} · 开始 ${esc(a.started_at?.slice(0, 10) || "")} · 最近运行 ${esc(fmtDateTime(a.last_run_at))}</p></div>
        <div class="sim-actions"><button type="button" class="btn btn-outline" data-open-guide>同花顺怎么对照？</button><button type="button" class="btn btn-primary admin-only" id="simRunBtn" data-sim-run ${S.simBusy ? "disabled" : ""}>${S.simBusy ? "正在回放…" : "运行 / 回放模拟盘"}</button></div></div>
      <div class="sim-metrics">
        <div class="sim-metric"><small>总资产（虚拟）</small><strong>${fmtMoney(a.total_equity, 0)}</strong><span>初始 ¥${nf(0, 0).format(a.initial_cash)}</span></div>
        <div class="sim-metric"><small>累计盈亏</small><strong class="${labCls(a.total_pnl)}">${fmtMoneySigned(a.total_pnl, 0)}</strong><span>收益率 ${labSigned(a.total_return_pct)}</span></div>
        <div class="sim-metric"><small>可用现金</small><strong>${fmtMoney(a.cash, 0)}</strong><span>仓位 ${labNum(m.avg_invested_pct ?? 0)}%</span></div>
        <div class="sim-metric"><small>持仓市值</small><strong>${fmtMoney(a.market_value, 0)}</strong><span>${pos.length} 只持仓 · 最多5只</span></div>
        <div class="sim-metric"><small>已实现 / 浮动</small><strong>${fmtMoneySigned(a.realized_pnl, 0)}</strong><span>浮动 ${fmtMoneySigned(a.unrealized_pnl, 0)}</span></div>
        <div class="sim-metric"><small>同期等权基准</small><strong class="gold">${labSigned(a.benchmark_return_pct ?? m.benchmark_return_pct)}</strong><span>超额 ${labSigned(a.excess_return_pct ?? m.excess_return_pct)}</span></div>
      </div>
      <div class="sim-two-col"><div class="sim-block"><div class="sim-block-head"><h4>待成交信号 <em>${pend.length} PENDING</em></h4><span>${a.last_signal_date ? "信号日 " + esc(a.last_signal_date) + " 收盘" : ""}</span></div>${pendingRows}${skippedNote}</div>
        <div class="sim-block"><div class="sim-block-head"><h4>策略纪律</h4><span>回测/模拟同规则</span></div><p class="lab-thesis">${labRuleRowsHtml(strat)}</p><p class="sim-rule-note"><b>日志：</b>${esc(st.disclaimer || "")}</p></div></div>
      <div class="sim-block" style="margin-bottom:10px"><div class="sim-block-head"><h4>虚拟持仓</h4><span>${pos.length} 只 · 市值 ${fmtMoney(a.market_value, 0)}</span></div>${posRows}</div>
      <div class="sim-block" style="margin-bottom:10px"><div class="sim-chart-head"><h4>模拟净值 vs 等权基准</h4><div class="lab-chart-legend"><span><i class="gold"></i>模拟总资产</span><span><i class="blue"></i>116只等权基准</span></div></div>${chartHtml}${eq.length >= 2 ? `<div class="sim-legend-note">起始 ${esc(eq[0].date)} ¥100,000；最新 ${esc(eq[eq.length - 1].date)} ¥${nf(0, 0).format(eq[eq.length - 1].equity)}；共 ${eq.length} 个净值点。</div>` : ""}</div>
      <div class="sim-block"><div class="sim-block-head"><h4>模拟成交流水 <em>${trades.length} TRADES</em></h4><span>先卖后买 · 次日开盘成交 · 费用已计</span></div>${labTradesHtml(trades)}</div>
      <div class="sim-disclaimer">${esc(st.disclaimer || S.labData.simDisclaimer || "")}</div>
    </div>`;
  }
  function drawLabEquityChart(canvasId, rows) {
    const cv = $(canvasId); if (!cv || !rows || rows.length < 2) return;
    const rect = cv.getBoundingClientRect(); if (rect.width < 50 || rect.height < 40) return;
    const dpr = window.devicePixelRatio || 1, W = rect.width, H = rect.height;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    const ctx = cv.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const left = 52, right = 12, top = 12, bottom = 22, pw = W - left - right, ph = H - top - bottom;
    const A = rows.map((x) => num(x.equity)).filter((x) => x !== null), B = rows.map((x) => num(x.benchmark)).filter((x) => x !== null);
    const all = A.concat(B); if (all.length < 2) return;
    let lo = Math.min(...all), hi = Math.max(...all); if (hi === lo) { hi = lo * 1.02; lo = lo * 0.98; }
    const pad = (hi - lo) * 0.07; hi += pad; lo -= pad;
    const x = (i) => left + (i / (rows.length - 1)) * pw;
    const y = (v) => top + ((hi - v) / (hi - lo)) * ph;
    ctx.font = "9px ui-monospace, Consolas, monospace"; ctx.textBaseline = "middle";
    for (let k = 0; k <= 4; k++) {
      const val = hi - ((hi - lo) * k) / 4, yy = top + (ph * k) / 4;
      ctx.strokeStyle = "rgba(114,148,180,.16)"; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(left, yy + .5); ctx.lineTo(W - right, yy + .5); ctx.stroke();
      ctx.fillStyle = "#718ea8"; ctx.textAlign = "right"; ctx.fillText((val >= 10000 ? (val / 10000).toFixed(1) + "万" : val.toFixed(0)), left - 6, yy);
    }
    const idxs = [0, Math.floor((rows.length - 1) / 2), rows.length - 1]; ctx.fillStyle = "#6d8ba5"; ctx.textAlign = "center";
    idxs.forEach((i, k) => { ctx.textAlign = k === 0 ? "left" : k === idxs.length - 1 ? "right" : "center"; ctx.fillText(String(rows[i].date || "").slice(5), x(i), H - 9); });
    // benchmark
    ctx.strokeStyle = "#5fb2ef"; ctx.lineWidth = 1.4; ctx.setLineDash([4, 3]); ctx.beginPath();
    rows.forEach((r, i) => { const v = num(r.benchmark); if (v === null) return; const xx = x(i), yy = y(v); if (i === 0) ctx.moveTo(xx, yy); else ctx.lineTo(xx, yy); });
    ctx.stroke(); ctx.setLineDash([]);
    // equity fill & line
    const grad = ctx.createLinearGradient(0, top, 0, H - bottom); grad.addColorStop(0, "rgba(242,190,98,.24)"); grad.addColorStop(1, "rgba(242,190,98,.01)");
    ctx.beginPath(); rows.forEach((r, i) => { const v = num(r.equity); if (v === null) return; if (i === 0) ctx.moveTo(x(i), y(v)); else ctx.lineTo(x(i), y(v)); });
    const lastY = y(num(rows[rows.length - 1].equity) ?? 0); ctx.lineTo(x(rows.length - 1), H - bottom); ctx.lineTo(x(0), H - bottom); ctx.closePath(); ctx.fillStyle = grad; ctx.fill();
    ctx.strokeStyle = "#f2bf65"; ctx.lineWidth = 2; ctx.lineJoin = "round"; ctx.beginPath();
    rows.forEach((r, i) => { const v = num(r.equity); if (v === null) return; if (i === 0) ctx.moveTo(x(i), y(v)); else ctx.lineTo(x(i), y(v)); });
    ctx.stroke();
    // end dot
    const endV = num(rows[rows.length - 1].equity); if (endV !== null) { ctx.fillStyle = "#f2bf65"; ctx.beginPath(); ctx.arc(x(rows.length - 1), y(endV), 2.6, 0, Math.PI * 2); ctx.fill(); }
  }
  function renderLab() {
    if (!S.labData) return;
    renderTabsActive();
    const items = S.labData.strategies || [];
    $("labUniverseCount").textContent = `${S.labData.universe?.count ?? "—"} 只`;
    $("labUniverseAsOf").textContent = `成交额前${S.labData.universe?.count ?? "—"}非ST A股 · ${S.labData.universe?.as_of ? fmtDateTime(S.labData.universe.as_of) : ""}`;
    const sum = simAccountSummary();
    if (sum) { $("labSimEquityHero").textContent = fmtMoney(sum.account.total_equity, 0); $("labSimHeroNote").textContent = `${sum.account.name} · ${labSigned(sum.account.total_return_pct)}`; }
    else { $("labSimEquityHero").textContent = "未开户"; $("labSimHeroNote").textContent = isAdmin() ? "可在模拟交易页开一个10万虚拟盘" : "影子模拟盘由管理员统一维护"; }
    $("labStratCount").textContent = String(items.length);
    $("labSimCount").textContent = String(S.labData.simAccounts?.length || 0);
    if (S.tradeTab === "strategies") renderLabStrategies();
    if (S.tradeTab === "sim") renderLabSim();
    if (S.tradeTab === "review") renderLabReview();
    if ($("labReviewBadge") && !S.reviewBusy) $("labReviewBadge").textContent = String(S.reviewState?.accounts?.length || 0);
    window.setTimeout(() => {
      if (S.tradeTab === "strategies" && S.labDetail?.id === S.labSelectedId) drawLabEquityChart("labEquityCanvas", S.labDetail.full?.equity || []);
      if (S.tradeTab === "sim" && S.simState?.equity?.length >= 2) drawLabEquityChart("simEquityCanvas", S.simState.equity);
    }, 60);
  }
  async function copyLabText(text, label) {
    if (!text) { toast("没有可复制的文本。", "info"); return; }
    const ok = await copyText(text);
    toast(ok ? `${label}已复制。请到同花顺AI策略编辑助手/问财策略粘贴核对；本页不会自动操作同花顺。` : "复制失败，请手动选择文本。", ok ? "success" : "error", 4800);
  }
  async function runSimAccount() {
    if (!isAdmin()) { toast("需要管理员权限：运行 / 回放模拟盘仅管理员可操作。", "error", 4200); return; }
    if (S.simBusy || !S.simSelectedId) return;
    S.simBusy = true; renderLab();
    try {
      const r = await api(`/api/sim/accounts/${encodeURIComponent(S.simSelectedId)}/run`, { method: "POST", body: "{}" });
      if (r.accounts) S.labData.simAccounts = r.accounts;
      S.simState = r.state;
      try { const rv = await api("/api/review/run", { method: "POST", body: "{}" }); if (rv.review) { S.reviewState = rv.review; S.reviewLoaded = true; } } catch (_) { /* review can be generated separately */ }
      toast((r.message || "模拟盘已回放。") + " 已同步生成复盘，可到“每日复盘 / 偏差预警”查看。", "success", 5200);
    } catch (error) { toast(`运行模拟盘失败：${error.message}`, "error", 5200); }
    finally { S.simBusy = false; renderLab(); }
  }
  async function createSimAccount() {
    if (!isAdmin()) { toast("需要管理员权限：开新模拟盘仅管理员可操作。", "error", 4200); return; }
    if (S.simBusy) return;
    const sid = $("simNewStrategy")?.value || "v2_ma_trend";
    S.simNewStrategy = sid; S.simBusy = true; renderLab();
    try {
      const r = await api("/api/sim/accounts", { method: "POST", body: JSON.stringify({ strategy_id: sid, initial_cash: 100000, max_positions: 5, position_pct: 0.20 }) });
      if (r.accounts) S.labData.simAccounts = r.accounts;
      S.simSelectedId = r.state.account.id; S.simState = r.state;
      toast(r.message || "已新开虚拟模拟盘。", "success", 5200);
    } catch (error) { toast(`开模拟账户失败：${error.message}`, "error", 5200); }
    finally { S.simBusy = false; renderLab(); }
  }
  async function pollMarket() {
    if (!UI_PREFS.autoRefresh) return;
    if (S.polling || S.refreshing || document.hidden || !S.data) return;
    S.polling = true;
    try {
      // V3.9: poll only the tiny freshness probe (a few hundred bytes) instead of downloading the
      // multi-megabyte market JSON every 20 seconds. Full payload is fetched only when data changed.
      const head = await api("/api/market/meta");
      const hm = head.meta || {};
      const changed = Boolean(hm.fetched_at && hm.fetched_at !== S.data.meta.fetched_at);
      const stateChanged = Boolean(head.market_status && S.data.market_status && (head.market_status.state !== S.data.market_status.state || head.market_status.label !== S.data.market_status.label));
      if (changed || stateChanged) {
        const fresh = await api("/api/market?lite=1");
        const previousUniverse = S.data.universe || [];
        const previousAi = S.data.ai;
        S.data = fresh;
        if (previousUniverse.length) {
          S.data.universe = previousUniverse;
          S.data.meta = { ...(S.data.meta || {}), universe_omitted: false };
        }
        if (previousAi && fresh.ai && previousAi.id === fresh.ai.id) S.data.ai = fresh.ai;
        cacheMarketLite();
        if (!document.querySelector("dialog[open]")) renderAll();
        if (universeNeededNow() && S.universeFetchedAt !== (S.data.meta?.fetched_at || "")) loadUniverse();
        if (isAdmin() && isPaperView() && !$("autoForm").contains(document.activeElement)) await loadAccounts(S.selectedAccountId);
        if (changed) toast("实时行情已更新。", "info", 1800);
      }
    } catch (_) { /* silent on a transient poll failure; manual refresh reports errors */ }
    finally { S.polling = false; }
  }
  async function loadFullMarket(initialFetchedAt) {
    // V3.9.6: kept as a tiny compatibility wrapper; boot now fetches the compact universe
    // separately via /api/market/universe (about 1.6MB JSON instead of a 6.5MB full payload).
    return loadUniverse();
  }

  // ======================================================================
  // V3.10 开放接口 / QMT 自动化（/api/bridge/*）
  //   - 管理接口只使用登录会话；Key 明文仅在创建/轮换响应中返回一次，只保留在内存中。
  //   - 任何失败/阻断都保留原状态并显示原因，绝不在 effective=false 时提示“可交易”。
  //   - 所有服务端字段渲染前一律 esc()；不写 localStorage，不引入外部库/CDN。
  // ======================================================================
  const BRIDGE = {
    loaded: false, loadedAt: 0, loading: false, loadPromise: null, error: "",
    status: null, keysData: null, keysError: "",
    health: null, healthError: "", qmtHealth: null, qmtHealthError: "",
    busy: "", secret: null,
    audit: null, auditLoading: false, auditLoadedAt: 0, auditError: "",
  };
  const BRIDGE_BLOCK_REASONS = {
    bridge_disabled: {
      label: "外部 API 未开启",
      detail: "服务端未设置 QUANTDESK_OPEN_BRIDGE=1（默认关闭）。除健康检查外，外部 API 会返回 403 bridge_disabled，只读/同步与交易都不可用；健康检查仍返回 200 且 enabled=false。",
      owner: "需要管理员/运维：在启动 QuantDesk 的同一进程环境设置 QUANTDESK_OPEN_BRIDGE=1 并重启",
    },
    bridge_trading_env_disabled: {
      label: "交易环境开关关闭",
      detail: "服务端未设置 QUANTDESK_BRIDGE_TRADING=1（默认关闭）。只读与同步仍可用；任何下单/撤单都会被拒绝。",
      owner: "需要管理员/运维：完成风险审阅、QMT 测试与券商确认后，再设置 QUANTDESK_BRIDGE_TRADING=1 并重启",
    },
    bridge_trading_kill_switch: {
      label: "管理员全局交易熔断",
      detail: "管理员已启用全局紧急停用，所有用户的开放 API 下单/撤单立即被拒绝（bridge_trading_kill_switch）。",
      owner: "需要管理员：确认风险后在管理后台或本页“管理员：全局交易开关”中恢复",
    },
    trading_disabled: {
      label: "我的交易开关未开启",
      detail: "你的个人外部交易开关尚未开启，或已被一键停用。",
      owner: "需要你：先确认当前风险声明，再点击本页“开启个人交易”",
    },
    risk_ack_required: {
      label: "未确认当前风险声明",
      detail: "尚未确认当前版本风险声明，或此前确认的版本已过期/不匹配。",
      owner: "需要你：阅读风险声明要点并勾选确认；之后才能开启个人交易",
    },
  };

  function bridgeArr(value) { return Array.isArray(value) ? value : []; }
  function bridgeStatus() { return BRIDGE.status && BRIDGE.status.ok ? BRIDGE.status : null; }
  function bridgeTrading() { return bridgeStatus()?.trading || {}; }
  function bridgeRiskState() {
    const st = bridgeStatus();
    const tr = st?.trading || {};
    const risk = st?.risk || {};
    return { st, tr, risk, required: tr.required_risk_ack_version || risk.version || "" };
  }
  function bridgeBlockReasonInfo(code) {
    const key = String(code || "");
    return BRIDGE_BLOCK_REASONS[key] || {
      label: key || "未知阻断原因",
      detail: "服务端返回了未识别的阻断代码，请查看服务端日志与 docs/OPEN_API_QMT.md，不要据此认为可以下单。",
      owner: "请以服务端校验结果为准",
    };
  }
  function bridgeChip(label, value, tone) {
    return `<span class="bridge-chip ${esc(tone || "off")}"><i aria-hidden="true"></i>${esc(label)}<b>${esc(value)}</b></span>`;
  }
  function setBridgeBadge(el, text, tone) {
    if (!el) return;
    el.className = `bridge-badge is-${tone || "off"}`;
    el.textContent = text;
  }
  function bridgeBadgeHtml(text, tone) {
    return `<span class="bridge-badge is-${esc(tone || "off")}">${esc(text)}</span>`;
  }
  function applyBridgeStatus(payload) {
    const next = payload && payload.status && payload.status.ok
      ? payload.status
      : (payload && payload.ok && (payload.trading || payload.external_api) ? payload : null);
    if (!next) return false;
    BRIDGE.status = next;
    BRIDGE.loaded = true;
    BRIDGE.loadedAt = Date.now();
    BRIDGE.error = "";
    return true;
  }

  // Read status + keys + both health probes together. Individual failures never block the rest.
  function loadBridge(options = {}) {
    const force = Boolean(options.force);
    if (BRIDGE.loading) {
      if (force && BRIDGE.loadPromise) return BRIDGE.loadPromise.then(() => loadBridge({ ...options, force: true }));
      return BRIDGE.loadPromise || Promise.resolve();
    }
    if (!force && BRIDGE.loadedAt && Date.now() - BRIDGE.loadedAt < 12000) { renderBridge(); return Promise.resolve(); }
    BRIDGE.loading = true;
    const refreshBtn = $("bridgeRefreshBtn");
    if (refreshBtn) { refreshBtn.disabled = true; refreshBtn.textContent = "刷新中…"; }
    let statusFailed = "";
    BRIDGE.loadPromise = (async () => {
      try {
        const results = await Promise.allSettled([
          api("/api/bridge/status"),
          api("/api/bridge/keys"),
          api("/api/bridge/v1/health"),
          api("/api/health"),
        ]);
        const [statusRes, keysRes, healthRes, qmtRes] = results;
        if (statusRes.status === "fulfilled" && applyBridgeStatus(statusRes.value)) {
          // ok
        } else {
          statusFailed = statusRes.status === "rejected"
            ? (statusRes.reason?.message || "状态读取失败")
            : "状态接口返回了无法识别的数据";
          BRIDGE.error = statusFailed;
        }
        if (keysRes.status === "fulfilled") {
          const kd = keysRes.value;
          BRIDGE.keysData = kd && Array.isArray(kd.keys) ? kd : { keys: [], error: "Key 列表返回格式异常" };
          BRIDGE.keysError = BRIDGE.keysData.error || "";
        } else {
          BRIDGE.keysError = keysRes.reason?.message || "API Key 列表读取失败";
        }
        if (healthRes.status === "fulfilled" && healthRes.value) {
          BRIDGE.health = healthRes.value; BRIDGE.healthError = "";
        } else {
          BRIDGE.health = null; BRIDGE.healthError = healthRes.reason?.message || "健康检查失败";
        }
        if (qmtRes.status === "fulfilled" && qmtRes.value) {
          BRIDGE.qmtHealth = qmtRes.value.qmt && typeof qmtRes.value.qmt === "object" ? qmtRes.value.qmt : null;
          BRIDGE.qmtHealthError = BRIDGE.qmtHealth ? "" : "未返回 QMT 运行环境";
        } else {
          BRIDGE.qmtHealth = null; BRIDGE.qmtHealthError = qmtRes.reason?.message || "QMT 运行环境读取失败";
        }
        if (statusFailed && BRIDGE.status) BRIDGE.error = `刷新失败，当前显示上次数据：${statusFailed}`;
      } catch (error) {
        statusFailed = statusFailed || (error?.message || "状态读取异常");
        BRIDGE.error = BRIDGE.error || `状态读取异常：${statusFailed}`;
      } finally {
        BRIDGE.loaded = true;
        BRIDGE.loadedAt = Date.now();
        BRIDGE.loading = false;
        BRIDGE.loadPromise = null;
        if (refreshBtn) { refreshBtn.disabled = false; refreshBtn.textContent = "刷新状态"; }
        renderBridge();
        if (statusFailed && options.notify) toast(`开放接口状态刷新失败：${statusFailed}`, "error", 5600);
      }
    })();
    return BRIDGE.loadPromise;
  }
  function ensureBridgeLoaded() {
    if (BRIDGE.loading) return;
    if (!BRIDGE.loadedAt || Date.now() - BRIDGE.loadedAt > 12000) { loadBridge().catch(() => {}); return; }
    renderBridge();
  }

  function renderBridge() {
    if (!$("tradePaneBridge")) return;
    renderBridgeError();
    renderBridgeTopChips();
    renderBridgeGates();
    renderBridgeReasons();
    renderBridgeUsage();
    renderBridgeRisk();
    renderBridgeKeys();
    renderBridgeSecret();
    renderBridgeAccounts();
    renderBridgeAdmin();
    updateBridgeScopeHint();
  }

  function renderBridgeError() {
    const box = $("bridgeLoadError"); if (!box) return;
    if (!BRIDGE.error) { box.hidden = true; box.textContent = ""; return; }
    box.hidden = false;
    box.textContent = BRIDGE.status
      ? BRIDGE.error
      : `无法读取开放接口状态：${BRIDGE.error}。若服务端尚未升级到 V3.10（没有 /api/bridge 管理接口）请先更新服务端；如会话过期请重新登录。`;
  }

  function renderBridgeTopChips() {
    const el = $("bridgeTopChips"); if (!el) return;
    const st = bridgeStatus();
    if (!st) {
      el.innerHTML = `<span class="bridge-chip off"><i aria-hidden="true"></i>${BRIDGE.loading ? "正在读取开放接口状态…" : "状态未读取，请刷新重试"}</span>`;
      return;
    }
    const ext = st.external_api || {}, tr = st.trading || {};
    const keys = st.keys || {};
    const bound = bridgeArr(st.bound_accounts).length;
    const healthy = Boolean(BRIDGE.health && BRIDGE.health.ok);
    const healthValue = healthy ? `enabled=${BRIDGE.health.enabled ? "true" : "false"}` : "不可用";
    const chips = [
      bridgeChip("外部 API", ext.enabled ? "已开启" : "默认关闭", ext.enabled ? "ok" : "warn"),
      bridgeChip("交易环境", tr.env_enabled ? "已开启" : "关闭", tr.env_enabled ? "ok" : "off"),
      bridgeChip("管理员全局", tr.global_enabled ? "开启" : "熔断", tr.global_enabled ? "ok" : "danger"),
      bridgeChip("我的交易", tr.user_enabled ? "已开启" : "未开启", tr.user_enabled ? "ok" : "off"),
      bridgeChip("风险声明", tr.risk_ack_current ? "已确认" : "未确认", tr.risk_ack_current ? "ok" : "warn"),
      bridgeChip("开关层", tr.effective ? "全部满足" : "未满足", tr.effective ? "ok" : "warn"),
      bridgeChip("已绑定账户", `${bound} 个`, bound ? "ok" : "off"),
      bridgeChip("有效 Key", `${Number(keys.active ?? 0)} / ${keys.max_active ?? "—"}`, Number(keys.active ?? 0) > 0 ? "info" : "off"),
      bridgeChip("健康检查", healthValue, healthy ? (BRIDGE.health.enabled ? "ok" : "off") : "off"),
    ];
    el.innerHTML = chips.join("");
  }

  function renderBridgeGates() {
    const grid = $("bridgeGateGrid"); if (!grid) return;
    const st = bridgeStatus();
    const meta = $("bridgeStatusMeta");
    if (!st) {
      grid.innerHTML = `<div class="bridge-loading">${BRIDGE.loading ? "正在读取开放接口状态…" : "尚未读取到状态，请点击“刷新状态”。"}</div>`;
      if (meta) meta.textContent = "—";
      return;
    }
    const ext = st.external_api || {}, tr = st.trading || {}, risk = st.risk || {};
    if (meta) meta.textContent = `V${st.version || "—"} · schema ${st.schema ?? "—"} · 更新 ${fmtDateTime(st.as_of)}`;
    const required = tr.required_risk_ack_version || risk.version || "—";
    const ackSub = tr.risk_ack_current
      ? `已确认 ${tr.risk_ack_version || "—"}${tr.risk_ack_at ? " · " + fmtDateTime(tr.risk_ack_at) : ""}`
      : (tr.risk_ack_version ? `旧确认 ${tr.risk_ack_version} 已失效；需确认 ${required}` : `尚未确认；当前版本 ${required}`);
    const healthLine = BRIDGE.health && BRIDGE.health.ok
      ? `健康检查 HTTP 200：enabled=${BRIDGE.health.enabled ? "true" : "false"} · api_version=${BRIDGE.health.api_version || "—"}`
      : (BRIDGE.healthError ? `健康检查失败：${BRIDGE.healthError}` : "");
    const cards = [
      {
        label: "外部 API（/api/bridge/v1/*）", value: ext.enabled ? "已开启" : "默认关闭", tone: ext.enabled ? "ok" : "warn",
        sub: `环境变量 ${ext.env || "QUANTDESK_OPEN_BRIDGE"}；${ext.enabled ? "外部程序可用 API Key 访问只读/同步/交易端点" : "除健康检查外均返回 403 bridge_disabled"}`,
        extra: healthLine,
      },
      {
        label: "交易环境开关", value: tr.env_enabled ? "已开启" : "关闭", tone: tr.env_enabled ? "ok" : "off",
        sub: `${tr.env || "QUANTDESK_BRIDGE_TRADING"}=1 才允许开放 API 下单/撤单（默认 0）；只读/同步不受影响`,
      },
      {
        label: "管理员全局开关", value: tr.global_enabled ? "开启（可随时熔断）" : "全局熔断中", tone: tr.global_enabled ? "ok" : "danger",
        sub: tr.global_enabled ? "默认开启；关闭后立即拒绝所有用户的开放 API 下单/撤单" : "所有用户开放 API 下单/撤单立即被拒绝；已存在的券商委托请到 QMT/券商终端处理",
      },
      {
        label: "我的交易开关", value: tr.user_enabled ? "已开启" : "未开启（默认）", tone: tr.user_enabled ? "ok" : "off",
        sub: tr.user_enabled ? "可在下方一键停用；停用只拒绝后续开放 API 请求，不会撤销已有委托" : "确认风险声明后，由你在下方显式开启",
      },
      {
        label: "风险声明确认（我的）", value: tr.risk_ack_current ? "已确认当前版本" : "未确认 / 需重新确认", tone: tr.risk_ack_current ? "ok" : "warn",
        sub: ackSub, extra: `风险声明版本 ${risk.version || "—"} · 完整版 ${risk.document || "docs/RISK_DISCLAIMER.md"}`,
      },
      {
        label: "外部交易 · 开关层", value: tr.effective ? "全部满足" : "未满足", tone: tr.effective ? "ok" : "warn",
        sub: tr.effective
          ? "仅代表 5 层开关满足；仍需本人账户绑定、有效 trade Key、限额与券商校验，不代表一定可成交"
          : "请按下方阻断原因逐项处理；界面不会替你修改服务端环境变量",
      },
    ];
    grid.innerHTML = cards.map((c) => `<div class="bridge-gate is-${esc(c.tone)}"><small>${esc(c.label)}</small><strong>${esc(c.value)}</strong><span>${esc(c.sub)}</span>${c.extra ? `<em>${esc(c.extra)}</em>` : ""}</div>`).join("");
  }

  function renderBridgeReasons() {
    const el = $("bridgeBlockReasons"); if (!el) return;
    const st = bridgeStatus();
    if (!st) { el.innerHTML = ""; return; }
    const tr = st.trading || {};
    const reasons = bridgeArr(tr.block_reasons);
    const rows = reasons.map((code) => {
      const info = bridgeBlockReasonInfo(code);
      return `<div class="bridge-reason" role="note"><b>${esc(info.label)} <code>${esc(String(code))}</code></b><span>${esc(info.detail)}</span><em>${esc(info.owner)}</em></div>`;
    });
    const notes = [];
    const bound = bridgeArr(st.bound_accounts);
    if (!bound.length) {
      notes.push(`<div class="bridge-reason is-soft"><b>尚未绑定 QMT 实盘账户</b><span>开放 API 只对管理员绑定到当前账号的 qmt_real 账户生效；未绑定时账户列表为空，无法查询或交易。</span><em>请联系管理员在管理后台绑定（PATCH /api/admin/bridge/accounts/{account_id}）</em></div>`);
    }
    if (BRIDGE.keysData) {
      const ks = bridgeArr(BRIDGE.keysData.keys);
      const active = ks.filter((k) => k && k.status === "active");
      const activeTrade = active.filter((k) => bridgeArr(k.scopes).includes("trade"));
      const activeRead = active.filter((k) => bridgeArr(k.scopes).includes("read"));
      if (!activeTrade.length) {
        notes.push(`<div class="bridge-reason is-soft"><b>没有有效的 trade scope Key</b><span>外部下单/撤单需要未过期、未吊销且含 trade scope 的 Key；只读/同步使用 read Key 即可。</span><em>可在下方“API Key 管理”创建；建议在确认风险声明后创建 trade Key</em></div>`);
      }
      if (!activeRead.length && !activeTrade.length) {
        notes.push(`<div class="bridge-reason is-soft"><b>没有有效的 API Key</b><span>外部程序访问 /api/bridge/v1/* 需要有效 API Key（read 或 trade）；当前没有可用 Key。</span><em>可在下方创建；明文只显示一次</em></div>`);
      }
    }
    let html = "";
    if (tr.effective && !reasons.length) {
      html += `<div class="bridge-ok-banner"><b>开关层已满足（effective=true）</b>：外部 API、交易环境、管理员全局、我的交易开关与风险声明确认均已开启。仍需本人账户绑定、有效 trade Key、IP 白名单/限流与券商校验；最终以券商回报为准。</div>`;
    } else if (!reasons.length) {
      html += `<div class="bridge-warn-banner"><b>开关层尚未生效</b>：服务端未返回阻断代码但 effective=false；请刷新状态或查看服务端日志，不要据此认为可以下单。</div>`;
    }
    html += rows.join("");
    if (notes.length) html += `<div class="bridge-notes-title">其他就绪检查（仅界面提示，不属于服务端 block_reasons）</div>${notes.join("")}`;
    el.innerHTML = html;
  }

  function bridgeStat(label, value, sub) {
    return `<div class="bridge-stat"><small>${esc(label)}</small><strong>${esc(value)}</strong><em>${esc(sub)}</em></div>`;
  }
  function renderBridgeUsage() {
    const el = $("bridgeUsageLimits"); if (!el) return;
    const st = bridgeStatus(); if (!st) { el.innerHTML = ""; return; }
    const u = st.usage_today || {}, l = st.limits || {};
    const orders = num(u.orders) ?? 0;
    const amount = num(u.amount) ?? 0;
    const dailyOrders = num(l.max_daily_orders), dailyAmount = num(l.max_daily_amount), maxOrder = num(l.max_order_amount);
    const maxPos = num(l.max_position_pct), rpm = num(l.requests_per_minute), tradeRpm = num(l.trade_requests_per_minute), syncRpm = num(l.sync_requests_per_minute);
    const stats = [
      bridgeStat("今日真实委托", `${orders} / ${dailyOrders == null ? "—" : dailyOrders} 笔`, "失败/状态未知也计入；dry_run 不计"),
      bridgeStat("今日委托金额", `${fmtMoney(amount)} / ${dailyAmount == null ? "—" : fmtMoney(dailyAmount, 0)}`, "Asia/Shanghai 自然日；重启不清零"),
      bridgeStat("单笔金额上限", maxOrder == null ? "—" : fmtMoney(maxOrder, 0), "shares × price；买卖均适用"),
      bridgeStat("单票集中度上限", maxPos == null ? "—" : `${fmtNum(maxPos, 1)}%`, "买入方向；含在途未成交买单"),
      bridgeStat("通用限流", rpm == null ? "—" : `${fmtNum(rpm, 0)} 次/分`, "每个 API Key；单进程内存计数"),
      bridgeStat("下单/撤单限流", tradeRpm == null ? "—" : `${fmtNum(tradeRpm, 0)} 次/分`, "每个 API Key；超限 429 rate_limited"),
      bridgeStat("同步限流", syncRpm == null ? "—" : `${fmtNum(syncRpm, 0)} 次/分`, "每个 API Key；触发同步时计数"),
    ];
    el.innerHTML = `<div class="bridge-usage-grid">${stats.join("")}</div><p class="bridge-hint">限额优先级：管理员运行时配置优先于环境变量默认值，环境变量默认值优先于内置保守默认值；本页只读展示，调整限额请在管理后台完成。每日限额持久化；限流/订单锁为单进程内存级，多实例不共享。</p>`;
  }

  function setBridgeRiskHint(text, tone) {
    const el = $("bridgeAckHint"); if (!el) return;
    el.className = `bridge-hint${tone === "error" ? " is-error" : tone === "warn" ? " is-warn" : ""}`;
    el.textContent = text;
  }
  function renderBridgeRisk() {
    const { st, tr, risk, required } = bridgeRiskState();
    const badge = $("bridgeRiskBadge"), summary = $("bridgeRiskSummary"), ver = $("bridgeRiskVersion"), doc = $("bridgeRiskDoc");
    const ackBtn = $("bridgeAckBtn"), enableBtn = $("bridgeEnableBtn"), disableBtn = $("bridgeDisableBtn");
    const switchText = $("bridgeMySwitchText"), ackCheck = $("bridgeAckCheck");
    if (ver) ver.textContent = required || "—";
    if (doc) doc.textContent = risk.document || "docs/RISK_DISCLAIMER.md";
    if (summary) summary.textContent = risk.summary || (st ? "服务端未返回风险声明摘要；请以 docs/RISK_DISCLAIMER.md 完整版为准。" : "正在读取风险声明摘要…");
    if (!st) {
      setBridgeBadge(badge, BRIDGE.loading ? "读取中" : "未读取", "off");
      if (switchText) switchText.textContent = "正在读取状态…";
      if (ackBtn) { ackBtn.hidden = true; ackBtn.disabled = true; }
      if (enableBtn) enableBtn.hidden = true;
      if (disableBtn) disableBtn.hidden = true;
      setBridgeRiskHint("正在读取风险声明与个人开关状态…", "");
      return;
    }
    const ack = Boolean(tr.risk_ack_current), userOn = Boolean(tr.user_enabled);
    const localBusy = BRIDGE.busy === "ack" || BRIDGE.busy === "enable" || BRIDGE.busy === "disable";
    if (ackBtn) {
      ackBtn.hidden = false;
      ackBtn.disabled = localBusy || !required;
      ackBtn.textContent = BRIDGE.busy === "ack" ? "正在记录确认…" : (ack ? "重新确认当前版本" : "确认风险声明");
    }
    if (enableBtn) {
      enableBtn.hidden = userOn;
      enableBtn.disabled = localBusy;
      enableBtn.textContent = BRIDGE.busy === "enable" ? "正在开启…" : "开启个人交易";
    }
    if (disableBtn) {
      disableBtn.hidden = !userOn;
      disableBtn.disabled = localBusy;
      disableBtn.textContent = BRIDGE.busy === "disable" ? "正在停用…" : "一键停用个人交易";
    }
    if (ack) setBridgeBadge(badge, `已确认 ${tr.risk_ack_version || ""}`.trim(), "ok");
    else if (tr.risk_ack_version) setBridgeBadge(badge, "需重新确认", "warn");
    else setBridgeBadge(badge, "未确认", "warn");
    if (switchText) {
      if (userOn && tr.effective) switchText.textContent = "已开启；当前 5 层开关均满足（仍需账户绑定、trade Key、限额与券商校验）。";
      else if (userOn) switchText.textContent = "已开启，但当前未生效；请查看上方阻断原因。";
      else switchText.textContent = "未开启（默认关闭）。确认风险声明后，由你手动开启。";
    }
    if (BRIDGE.busy === "ack") setBridgeRiskHint("正在记录风险知情确认…", "");
    else if (BRIDGE.busy === "enable") setBridgeRiskHint("正在请求开启个人交易开关…", "");
    else if (BRIDGE.busy === "disable") setBridgeRiskHint("正在请求一键停用个人交易开关…", "");
    else if (ack) {
      const at = tr.risk_ack_at ? ` · ${fmtDateTime(tr.risk_ack_at)}` : "";
      setBridgeRiskHint(`已确认当前版本 ${tr.risk_ack_version || required}${at}。确认不等于开启个人交易；版本更新后需重新确认。`, "");
    } else if (required) setBridgeRiskHint(`尚未确认当前版本风险声明（${required}）。请先勾选左侧确认框并点击“确认风险声明”，之后才能开启个人交易。`, "warn");
    else setBridgeRiskHint("未读取到风险声明版本，请刷新状态后重试。", "error");
  }

  function bridgeKeyStatusMeta(key) {
    const s = String(key?.status || "");
    if (s === "active") return { label: "有效", tone: "ok" };
    if (s === "expired") return { label: "已过期", tone: "warn" };
    if (s === "revoked") return { label: "已吊销", tone: "off" };
    return { label: s || "未知状态", tone: "off" };
  }
  function bridgeKeyScopes(key) {
    return bridgeArr(key?.scopes).map((s) => String(s || "").toLowerCase()).filter(Boolean);
  }
  function renderBridgeKeys() {
    const listEl = $("bridgeKeyList"); if (!listEl) return;
    const metaEl = $("bridgeKeyMeta");
    const kd = BRIDGE.keysData, st = bridgeStatus(), ksum = st?.keys || {};
    const keys = kd ? bridgeArr(kd.keys) : [];
    const maxDays = Math.min(Number(kd?.max_ttl_days) || 365, 365);
    const defDays = Number(kd?.default_ttl_days) || 30;
    const daysEl = $("bridgeKeyDays");
    if (daysEl) {
      daysEl.max = String(maxDays);
      if (!daysEl.dataset.touched && daysEl.value !== String(defDays)) daysEl.value = String(defDays);
    }
    if (metaEl) {
      if (!kd) metaEl.textContent = "—";
      else {
        const activeCount = st ? Number(ksum.active ?? 0) : keys.filter((k) => k && k.status === "active").length;
        const totalCount = st ? Number(ksum.total ?? keys.length) : keys.length;
        const maxActive = Number(kd.max_active_keys ?? ksum.max_active ?? 0);
        metaEl.textContent = `有效 ${activeCount}${maxActive ? ` / ${maxActive}` : ""} · 共 ${totalCount} 个 · 默认 ${defDays} 天 / 最长 ${maxDays} 天`;
      }
    }
    if (!kd) {
      listEl.innerHTML = BRIDGE.keysError
        ? `<div class="bridge-empty is-error"><b>API Key 列表读取失败</b><span>${esc(BRIDGE.keysError)}</span></div>`
        : `<div class="bridge-loading">${BRIDGE.loading ? "正在读取 API Key…" : "尚未读取到 API Key，请刷新状态重试。"}</div>`;
      return;
    }
    const busy = String(BRIDGE.busy || "");
    const anyBusy = Boolean(busy);
    const cards = keys.map((k) => {
      const id = String(k?.id || "");
      const scopes = bridgeKeyScopes(k);
      const hasTrade = scopes.includes("trade");
      const info = bridgeKeyStatusMeta(k);
      const revoked = info.label === "已吊销";
      const label = String(k?.label || "未命名密钥");
      const prefix = String(k?.key_prefix || "—");
      const rotating = busy === `rotate:${id}`, revoking = busy === `revoke:${id}`;
      const scopesHtml = scopes.length
        ? scopes.map((s) => `<span class="bridge-scope ${s === "trade" ? "trade" : "read"}">${esc(s)}</span>`).join("")
        : `<span class="bridge-scope">无 scope</span>`;
      const metaBits = [
        `创建 ${esc(fmtDateTime(k?.created_at))}`,
        `到期 ${esc(fmtDateTime(k?.expires_at))}${info.label === "已过期" ? "（已过期）" : ""}`,
        `最近使用 ${k?.last_used_at ? `${esc(fmtDateTime(k.last_used_at))}${k.last_used_ip ? ` · ${esc(String(k.last_used_ip))}` : ""}` : "从未使用"}`,
        `允许 IP ${bridgeArr(k?.allowed_ips).length ? esc(bridgeArr(k.allowed_ips).join("、")) : "未限制（建议生产配置白名单）"}`,
      ];
      if (k?.rotated_at) metaBits.push(`上次轮换 ${esc(fmtDateTime(k.rotated_at))}`);
      if (k?.revoked_at) metaBits.push(`吊销时间 ${esc(fmtDateTime(k.revoked_at))}`);
      const actions = revoked || !id ? "" : `
        <button type="button" class="btn btn-outline btn-small" data-bridge-key-rotate="${esc(id)}" ${anyBusy ? "disabled" : ""}>${rotating ? "轮换中…" : "轮换"}</button>
        <button type="button" class="btn btn-danger btn-small" data-bridge-key-revoke="${esc(id)}" ${anyBusy ? "disabled" : ""}>${revoking ? "吊销中…" : "吊销"}</button>`;
      return `<article class="bridge-key-card${hasTrade ? " is-trade" : ""}${revoked ? " is-dead" : ""}">
        <div class="bridge-key-head">
          <div class="bridge-key-title"><span class="bridge-key-prefix">${esc(prefix)}…</span><span class="bridge-key-label">${esc(label)}</span></div>
          ${bridgeBadgeHtml(info.label, info.tone)}
        </div>
        <div class="bridge-key-tags">${scopesHtml}${hasTrade ? `<span class="bridge-key-warn">含交易权限 · 仅可信服务端使用</span>` : `<span class="bridge-key-readnote">只读 · 不可下单</span>`}</div>
        <div class="bridge-key-meta">${metaBits.map((b) => `<span>${b}</span>`).join("")}</div>
        <div class="bridge-key-actions">${actions}</div>
      </article>`;
    }).join("");
    listEl.innerHTML = `${BRIDGE.keysError ? `<div class="bridge-warn-banner">Key 列表刷新失败，显示上次数据：${esc(BRIDGE.keysError)}</div>` : ""}${keys.length ? cards : `<div class="bridge-empty"><b>还没有 API Key</b><span>创建后请保存明文（只显示一次）；列表仅显示前缀。建议先创建只读 Key 验证，再按需创建独立的 trade Key。</span></div>`}`;
  }

  function renderBridgeSecret() {
    const el = $("bridgeKeySecret"); if (!el) return;
    const sec = BRIDGE.secret;
    if (!sec || !sec.value) { el.hidden = true; el.innerHTML = ""; return; }
    el.hidden = false;
    el.innerHTML = `<div class="bridge-secret-head"><strong>请立即保存：明文 API Key 只显示这一次</strong><span>${esc(sec.action || "创建")}成功 · 标签「${esc(sec.label || "未命名密钥")}」${sec.prefix ? ` · 前缀 ${esc(sec.prefix)}…` : ""}。关闭/刷新页面或点击隐藏后将无法再查看；服务器只保存哈希与前缀。</span></div>
      <code id="bridgeSecretValue">${esc(sec.value)}</code>
      <div class="bridge-secret-actions"><button type="button" class="btn btn-primary btn-small" data-bridge-copy-secret>复制 API Key</button><button type="button" class="btn btn-quiet btn-small" data-bridge-dismiss-secret>我已保存，隐藏明文</button></div>
      <div class="bridge-secret-warn">不要把它粘贴到聊天记录、代码仓库、浏览器前端或公共日志；请存入可信密钥管理器，并按需轮换/吊销。关闭本页后无法再次查看明文。</div>`;
  }

  function renderBridgeAccounts() {
    const listEl = $("bridgeBoundAccounts"), rtEl = $("bridgeQmtRuntime"), badge = $("bridgeAccountBadge");
    if (!listEl) return;
    const q = BRIDGE.qmtHealth;
    if (rtEl) {
      if (q && typeof q === "object") {
        const installed = q.installed ? "xtquant 已安装" : "xtquant 未检测到";
        const terminal = q.terminal_detected ? "已检测到 QMT 终端目录" : "未检测到 QMT 终端目录";
        const ready = q.ready_for_connection ? "库层面具备连接条件（不代表终端已登录）" : "尚不具备连接条件";
        rtEl.innerHTML = `<div class="bridge-runtime"><span class="bridge-runtime-title">本机 QMT 运行环境（服务端 /api/health 摘要，只读）</span><div class="bridge-runtime-chips"><span class="bridge-scope ${q.installed ? "read" : "trade"}">${esc(installed)}</span><span class="bridge-scope ${q.terminal_detected ? "read" : "trade"}">${esc(terminal)}</span><span class="bridge-scope ${q.ready_for_connection ? "read" : "trade"}">${esc(ready)}</span></div><p class="bridge-hint">仅展示是否检测到，不展示终端路径、资金账号或凭据；QMT 必须由你本人向券商申请开通并登录官方终端，实际连接与同步结果以 QMT/券商为准。</p></div>`;
      } else {
        rtEl.innerHTML = `<p class="bridge-hint">${BRIDGE.qmtHealthError ? `QMT 运行环境读取失败：${esc(BRIDGE.qmtHealthError)}` : "未读取到 QMT 运行环境信息。"}（不影响本页绑定账户展示；QMT 终端仍需你本人登录）</p>`;
      }
    }
    const st = bridgeStatus();
    if (!st) {
      setBridgeBadge(badge, "读取中", "off");
      listEl.innerHTML = `<div class="bridge-loading">正在读取绑定账户…</div>`;
      return;
    }
    const bound = bridgeArr(st.bound_accounts);
    setBridgeBadge(badge, bound.length ? `${bound.length} 个已绑定` : "未绑定", bound.length ? "ok" : "warn");
    if (!bound.length) {
      listEl.innerHTML = `<div class="bridge-empty"><b>尚未绑定 QMT 实盘账户</b><span>管理员尚未把任何 qmt_real 账户绑定到你的账号。未绑定时，开放 API 账户列表为空，也无法查询或交易。请联系管理员在管理后台完成绑定（PATCH /api/admin/bridge/accounts/{account_id}）；账户需先在 QuantDesk 登记为 QMT 实盘账户并成功同步。</span></div>`;
      return;
    }
    listEl.innerHTML = bound.map((a) => {
      const name = String(a?.name || a?.id || "未命名账户");
      const type = String(a?.account_type || "—");
      const broker = String(a?.broker || "—");
      const masked = String(a?.broker_account_masked || "****");
      const id = String(a?.id || "");
      const boundAt = a?.bound_at ? fmtDateTime(a.bound_at) : "—";
      return `<article class="bridge-account-card">
        <div class="bridge-account-head"><strong>${esc(name)}</strong><span class="bridge-scope ${type === "qmt_real" ? "read" : "trade"}">${esc(type)}</span>${bridgeBadgeHtml("已绑定", "ok")}</div>
        <div class="bridge-account-meta"><span>券商 ${esc(broker)}</span><span>资金账号 ${esc(masked)}</span><span>绑定时间 ${esc(boundAt)}</span>${id ? `<span>账户 ID <code>${esc(id)}</code></span>` : ""}</div>
        <p class="bridge-hint">仅该账户被开放 API 识别为本人账户；账户是否已同步、QMT 终端是否在线，请到“条件单·实盘”或 QMT 官方终端核对。</p>
      </article>`;
    }).join("");
  }

  function renderBridgeAdmin() {
    const admin = isAdmin();
    const openAdmin = $("bridgeOpenAdminBtn"); if (openAdmin) openAdmin.hidden = !admin;
    const panel = $("bridgeAdminPanel"); if (panel) panel.hidden = !admin;
    if (!admin || !panel) return;
    const st = bridgeStatus(), tr = st?.trading || {};
    const badge = $("bridgeAdminBadge"), info = $("bridgeAdminStatus");
    const dis = $("bridgeGlobalDisableBtn"), en = $("bridgeGlobalEnableBtn");
    if (!st) {
      setBridgeBadge(badge, "读取中", "off");
      if (info) info.textContent = "正在读取全局开关状态…";
      if (dis) dis.hidden = true;
      if (en) en.hidden = true;
      return;
    }
    setBridgeBadge(badge, tr.global_enabled ? "全局开启" : "全局熔断", tr.global_enabled ? "ok" : "danger");
    const envTxt = tr.env_enabled ? "交易环境开关已开启" : "交易环境开关关闭";
    const extTxt = st.external_api?.enabled ? "外部 API 已开启" : "外部 API 关闭";
    if (info) {
      info.textContent = `管理员全局交易开关：${tr.global_enabled ? "开启（默认，可随时熔断）" : "已熔断"} · ${envTxt} · ${extTxt}。全局紧急停用只拒绝开放 API 后续下单/撤单，不会撤销、平仓或修改已在券商的委托；不影响既有登录界面手动下单、人工确认账本或 QMT 终端自身操作。`;
    }
    if (dis) {
      dis.hidden = !tr.global_enabled;
      dis.disabled = BRIDGE.busy === "global";
      dis.textContent = BRIDGE.busy === "global" ? "正在处理…" : "全局紧急停用（开放 API 交易）";
    }
    if (en) {
      en.hidden = Boolean(tr.global_enabled);
      en.disabled = BRIDGE.busy === "global";
      en.textContent = BRIDGE.busy === "global" ? "正在处理…" : "恢复全局交易";
    }
  }

  function bridgeJsonBrief(value, limit = 240) {
    try {
      const text = JSON.stringify(value ?? {});
      const s = typeof text === "string" ? text : String(text);
      return s.length > limit ? `${s.slice(0, limit)}…` : s;
    } catch (_) { return "—"; }
  }
  function bridgeHttpTone(code) {
    const n = Number(code);
    if (!Number.isFinite(n)) return "off";
    if (n < 400) return "ok";
    if (500 > n) return "warn";
    return "bad";
  }
  function renderBridgeAudit() {
    const body = $("bridgeAuditBody"), meta = $("bridgeAuditMeta"); if (!body) return;
    const audit = BRIDGE.audit;
    if (meta) {
      if (BRIDGE.auditLoading) meta.textContent = "正在读取审计…";
      else if (BRIDGE.auditError && !audit) meta.textContent = `审计读取失败：${BRIDGE.auditError}`;
      else if (audit) meta.textContent = `api_audit ${bridgeArr(audit.api_audit).length} 条 · bridge.* 事件 ${bridgeArr(audit.events).length} 条${audit.as_of ? ` · 数据截至 ${fmtDateTime(audit.as_of)}` : ""}`;
      else meta.textContent = "展开后读取最近审计（limit=50）。";
    }
    if (!audit) {
      body.innerHTML = `<div class="bridge-audit-empty">${BRIDGE.auditLoading ? "正在读取审计…" : (BRIDGE.auditError ? `审计读取失败：${esc(BRIDGE.auditError)}` : "尚未加载审计。")}</div>`;
      return;
    }
    const chain = audit.audit_chain;
    const chainHtml = chain && typeof chain === "object" && "ok" in chain
      ? (chain.ok
        ? `<div class="bridge-ok-banner"><b>哈希链校验通过</b>：共 ${esc(String(chain.count ?? "—"))} 条 audit_logs；api_audit 为普通 SQLite 表，不单独作为不可抵赖证据。</div>`
        : `<div class="bridge-warn-banner"><b>哈希链校验失败</b>：broken_id=${esc(String(chain.broken_id ?? "—"))}，共 ${esc(String(chain.count ?? "—"))} 条；请管理员立即核查 audit_logs。</div>`)
      : `<div class="bridge-warn-banner">服务端未返回哈希链校验结果。</div>`;
    const apiRows = bridgeArr(audit.api_audit).map((row) => `<tr>
      <td class="mono">${esc(fmtDateTime(row?.ts))}</td>
      <td class="mono">${esc(String(row?.method || "—"))}</td>
      <td class="mono">${esc(String(row?.path || "—"))}</td>
      <td><span class="bridge-http is-${bridgeHttpTone(row?.status)}">${esc(String(row?.status ?? "—"))}</span></td>
      <td class="mono">${esc(String(row?.ip || "—"))}</td>
      <td class="mono">${row?.key_id ? esc(String(row.key_id)) : "会话"}</td>
      <td class="mono bridge-json">${esc(bridgeJsonBrief(row?.detail))}</td>
    </tr>`).join("");
    const eventRows = bridgeArr(audit.events).map((row) => `<tr>
      <td class="mono">${esc(fmtDateTime(row?.ts))}</td>
      <td class="mono">${esc(String(row?.event || "—"))}</td>
      <td class="mono">${esc(String(row?.account_id || "—"))}</td>
      <td class="mono bridge-json">${esc(bridgeJsonBrief(row?.payload))}</td>
    </tr>`).join("");
    body.innerHTML = `${BRIDGE.auditError ? `<div class="bridge-warn-banner">审计刷新失败，显示上次数据：${esc(BRIDGE.auditError)}</div>` : ""}
      ${chainHtml}
      <div class="bridge-audit-block"><h4>api_audit · 最近 ${bridgeArr(audit.api_audit).length} 条</h4><div class="bridge-table-wrap"><table class="bridge-table"><thead><tr><th>时间</th><th>方法</th><th>路径</th><th>状态</th><th>来源 IP</th><th>Key/会话</th><th>详情（截断）</th></tr></thead><tbody>${apiRows || `<tr><td colspan="7" class="bridge-audit-empty">暂无 api_audit 记录。</td></tr>`}</tbody></table></div></div>
      <div class="bridge-audit-block"><h4>audit_logs 哈希链 · bridge.* 事件（最近 ${bridgeArr(audit.events).length} 条）</h4><div class="bridge-table-wrap"><table class="bridge-table"><thead><tr><th>时间</th><th>事件</th><th>账户</th><th>载荷（截断）</th></tr></thead><tbody>${eventRows || `<tr><td colspan="4" class="bridge-audit-empty">暂无 bridge.* 哈希链事件。</td></tr>`}</tbody></table></div></div>`;
  }
  async function loadBridgeAudit(force = false) {
    if (BRIDGE.auditLoading) return;
    if (!force && BRIDGE.auditLoadedAt && Date.now() - BRIDGE.auditLoadedAt < 8000) { renderBridgeAudit(); return; }
    BRIDGE.auditLoading = true; BRIDGE.auditError = "";
    renderBridgeAudit();
    try {
      const res = await api("/api/bridge/audit?limit=50");
      if (res && res.ok !== false) BRIDGE.audit = res;
      else BRIDGE.auditError = "审计接口返回了无法识别的数据。";
      BRIDGE.auditLoadedAt = Date.now();
    } catch (error) {
      BRIDGE.auditError = error?.message || "审计读取失败";
    } finally {
      BRIDGE.auditLoading = false;
      renderBridgeAudit();
    }
  }

  function updateBridgeScopeHint() {
    const hint = $("bridgeScopeHint"); if (!hint) return;
    const read = Boolean($("bridgeScopeRead")?.checked), trade = Boolean($("bridgeScopeTrade")?.checked);
    const tr = bridgeTrading();
    let text, tone = "";
    if (!read && !trade) {
      text = "尚未选择权限范围：至少需要 read 或 trade 之一；后端会拒绝空或未知 scope。"; tone = "error";
    } else if (trade && !bridgeStatus()) {
      text = "你已选择 trade（下单/撤单）权限：请先刷新状态并确认当前风险声明；trade Key 只放在可信服务端/脚本，不要放进浏览器前端或不可信脚本。"; tone = "warn";
    } else if (trade && !tr.risk_ack_current) {
      text = `你已选择 trade（下单/撤单）权限，但当前尚未确认风险声明${tr.required_risk_ack_version ? `（${tr.required_risk_ack_version}）` : ""}。可以创建 Key，但外部下单/撤单会被后端拒绝，直到你确认风险声明并开启个人交易。建议先完成上方风险确认；不要把 trade Key 放进浏览器前端或不可信脚本。`; tone = "warn";
    } else if (trade) {
      text = "已选择 trade 权限：请仅用于可信服务端/脚本，并与只读 Key 分开创建；不要放在浏览器前端、移动端或代码仓库。建议先 dry_run，再用小仓单验证。"; tone = "warn";
    } else {
      text = "当前为只读 Key（read）：可查询账户/订单/信号与触发同步，不能下单/撤单。建议为只读程序与交易程序分别创建独立 Key。";
    }
    hint.textContent = text;
    hint.className = `bridge-hint${tone === "error" ? " is-error" : tone === "warn" ? " is-warn" : ""}`;
  }

  function setBridgeFormError(text) {
    const el = $("bridgeKeyFormError"); if (!el) return;
    el.hidden = !text; el.textContent = text || "";
  }

  async function onBridgeAck() {
    if (BRIDGE.busy) return;
    const { required } = bridgeRiskState();
    const check = $("bridgeAckCheck");
    if (!required) {
      setBridgeRiskHint("尚未读取到风险声明版本，请先刷新状态后再确认。", "error");
      toast("尚未读取到风险声明版本，请先刷新状态。", "error", 4200);
      return;
    }
    if (!check || !check.checked) {
      setBridgeRiskHint("请先勾选“我已完整阅读并理解风险声明”确认框；未勾选不会提交确认。", "error");
      toast("请先勾选确认已阅读并理解风险声明。", "error", 4200);
      return;
    }
    BRIDGE.busy = "ack"; renderBridgeRisk();
    let failure = "";
    try {
      const res = await api("/api/bridge/trading/ack", { method: "POST", body: JSON.stringify({ ack_version: required, confirm: true }) });
      applyBridgeStatus(res);
      if (check) check.checked = false;
      toast(res?.message || "已记录风险知情确认；外部交易仍需显式开启。", "success", 6200);
    } catch (error) {
      failure = error?.message || "确认失败";
      toast(`风险声明确认失败：${failure}`, "error", 5600);
    } finally {
      BRIDGE.busy = ""; renderBridge();
      if (failure) setBridgeRiskHint(`风险声明确认失败：${failure}`, "error");
    }
  }

  async function onBridgeEnable() {
    if (BRIDGE.busy) return;
    const tr = bridgeTrading();
    if (!tr.risk_ack_current) {
      const required = tr.required_risk_ack_version || bridgeStatus()?.risk?.version || "当前版本";
      setBridgeRiskHint(`开启失败：必须先确认当前版本风险声明（${required}）。本次未调用开启接口。`, "error");
      toast("请先完成当前版本风险声明确认，再开启个人交易。", "error", 4600);
      return;
    }
    BRIDGE.busy = "enable"; renderBridgeRisk();
    let failure = "";
    try {
      const res = await api("/api/bridge/trading/enable", { method: "POST" });
      applyBridgeStatus(res);
      const reasons = bridgeArr(res?.block_reasons).map((code) => bridgeBlockReasonInfo(code).label);
      if (res?.effective) toast("个人交易开关已开启，开关层全部满足；仍需账户绑定、trade Key、限额与券商校验，实际成交以券商回报为准。", "success", 6600);
      else if (res?.trading_enabled) toast(`个人交易开关已开启，但尚未生效：${reasons.join("、") || "仍有服务端阻断条件"}。请查看页面“当前阻断原因”。`, "info", 6800);
      else toast(res?.message || "已提交开启请求，但服务端未确认开启；请查看状态与阻断原因。", "info", 6200);
    } catch (error) {
      failure = error?.message || "开启失败";
      toast(`开启个人交易失败：${failure}`, "error", 5600);
    } finally {
      BRIDGE.busy = ""; renderBridge();
      if (failure) setBridgeRiskHint(`开启个人交易失败：${failure}`, "error");
    }
  }

  async function onBridgeDisable() {
    if (BRIDGE.busy) return;
    if (!bridgeTrading().user_enabled) { toast("个人交易开关当前未开启，无需停用。", "info", 3200); return; }
    BRIDGE.busy = "disable"; renderBridgeRisk();
    let failure = "";
    try {
      const res = await api("/api/bridge/trading/disable", { method: "POST" });
      applyBridgeStatus(res);
      toast("已一键停用个人外部交易：后续开放 API 下单/撤单将被拒绝（trading_disabled）。已存在券商委托/持仓不会自动撤销，请到 QMT/券商官方终端处理；只读/同步仍可用。", "success", 7000);
    } catch (error) {
      failure = error?.message || "停用失败";
      toast(`一键停用失败：${failure}`, "error", 5800);
    } finally {
      BRIDGE.busy = ""; renderBridge();
      if (failure) setBridgeRiskHint(`一键停用失败：${failure}`, "error");
    }
  }

  async function onBridgeGlobalToggle(enabled) {
    if (BRIDGE.busy) return;
    if (!isAdmin()) { toast("需要管理员权限：全局交易开关仅管理员可操作。", "error", 4200); return; }
    const confirmText = enabled
      ? "确认恢复管理员全局交易开关？\n\n恢复后，各用户仍需自身风险确认、个人开关、账户绑定、有效 trade Key 与限额校验，且服务端环境变量必须开启，外部委托才可能生效。"
      : "确认启用全局紧急停用？\n\n这会立即拒绝所有用户的开放 API 下单与撤单（bridge_trading_kill_switch），但不会撤销、平仓或修改已发送到券商的委托；已存在委托请到 QMT/券商官方终端或 QuantDesk 界面处理。\n\n仅影响开放 API，不影响既有登录界面手动下单、人工确认账本或 QMT 终端自身操作。";
    if (!window.confirm(confirmText)) return;
    BRIDGE.busy = "global"; renderBridgeAdmin();
    let failure = "";
    try {
      const res = await api("/api/admin/bridge/trading", { method: "POST", body: JSON.stringify({ enabled: Boolean(enabled) }) });
      toast(res?.message || (enabled ? "已请求恢复全局交易。" : "全局紧急停用已启用；已存在券商委托不会自动撤销。"), enabled ? "info" : "success", 6800);
    } catch (error) {
      failure = error?.message || "操作失败";
    } finally {
      await loadBridge({ force: true });
      BRIDGE.busy = ""; renderBridge();
      if (failure) toast(`全局交易开关操作失败：${failure}`, "error", 5800);
    }
  }

  async function onBridgeCreateKey(event) {
    event.preventDefault();
    if (BRIDGE.busy) return;
    setBridgeFormError("");
    const labelEl = $("bridgeKeyLabel"), daysEl = $("bridgeKeyDays"), ipsEl = $("bridgeKeyIps");
    const read = Boolean($("bridgeScopeRead")?.checked), trade = Boolean($("bridgeScopeTrade")?.checked);
    if (!read && !trade) {
      setBridgeFormError("至少选择 read 或 trade 之一；默认最小权限为 read。");
      toast("请至少选择一个 API Key 权限范围。", "error", 4200);
      return;
    }
    const scopes = [];
    if (read) scopes.push("read");
    if (trade) scopes.push("trade");
    const kd = BRIDGE.keysData || {};
    const maxDays = Math.min(Number(kd.max_ttl_days) || 365, 365);
    let days;
    if (daysEl && String(daysEl.value || "").trim() !== "") {
      days = Number(daysEl.value);
      if (!Number.isInteger(days) || days < 1 || days > maxDays) {
        setBridgeFormError(`有效期需为 1–${maxDays} 天的整数。`);
        toast(`有效期需为 1–${maxDays} 天的整数。`, "error", 4200);
        daysEl.focus();
        return;
      }
    }
    const ipsRaw = String(ipsEl?.value || "").trim();
    const ips = ipsRaw ? ipsRaw.split(/[\s,;，；]+/).map((s) => s.trim()).filter(Boolean) : [];
    if (ips.length > 20) {
      setBridgeFormError("allowed_ips 最多 20 条，请精简后重试。");
      toast("allowed_ips 最多 20 条。", "error", 4200);
      return;
    }
    const label = String(labelEl?.value || "").trim();
    const tr = bridgeTrading();
    if (trade && !tr.risk_ack_current) {
      const ok = window.confirm(`风险声明尚未确认当前版本（${tr.required_risk_ack_version || "—"}）。\n\n后端仍允许创建 trade Key，但在你确认风险声明并开启个人交易之前，任何外部下单/撤单都会被拒绝（risk_ack_required / trading_disabled）。\n\n建议先完成风险声明确认。是否仍要创建含 trade 权限的 Key？`);
      if (!ok) return;
    }
    const payload = { label, scopes, allowed_ips: ips };
    if (days !== undefined) payload.expires_in_days = days;
    BRIDGE.busy = "create";
    const btn = $("bridgeKeyCreateBtn");
    if (btn) { btn.disabled = true; btn.textContent = "正在创建…"; }
    let failure = "";
    try {
      const res = await api("/api/bridge/keys", { method: "POST", body: JSON.stringify(payload) });
      if (!res || !res.api_key) throw new Error("服务端未返回 API Key 明文，请刷新列表确认是否已创建。");
      BRIDGE.secret = {
        value: String(res.api_key),
        keyId: String(res.key?.id || ""),
        prefix: String(res.key?.key_prefix || ""),
        label: String(res.key?.label || label || "未命名密钥"),
        action: "创建",
      };
      const form = $("bridgeKeyForm");
      if (form) form.reset();
      if (daysEl) { delete daysEl.dataset.touched; daysEl.value = String(Number(kd.default_ttl_days) || 30); }
      if ($("bridgeScopeRead")) $("bridgeScopeRead").checked = true;
      if ($("bridgeScopeTrade")) $("bridgeScopeTrade").checked = false;
      setBridgeFormError("");
      toast("API Key 已创建。明文只显示这一次，请立即保存；列表只显示前缀。", "success", 5600);
    } catch (error) {
      failure = error?.message || "创建失败";
      setBridgeFormError(`创建 API Key 失败：${failure}`);
      toast(`创建 API Key 失败：${failure}`, "error", 5600);
    } finally {
      await loadBridge({ force: true });
      BRIDGE.busy = "";
      if (btn) { btn.disabled = false; btn.textContent = "创建 API Key"; }
      renderBridge();
      if (failure) setBridgeFormError(`创建 API Key 失败：${failure}`);
    }
  }

  function bridgeKeyById(id) {
    const ks = bridgeArr(BRIDGE.keysData?.keys);
    return ks.find((k) => k && String(k.id || "") === String(id || "")) || null;
  }
  async function onBridgeRotate(id) {
    if (BRIDGE.busy) return;
    const key = bridgeKeyById(id);
    if (!key) { toast("未找到该 API Key，请刷新列表后重试。", "error", 4200); return; }
    if (key.status === "revoked") { toast("已吊销的 API Key 不能轮换，请创建新 Key。", "info", 4200); return; }
    const ok = window.confirm(`确认轮换 API Key「${key.label || "未命名密钥"}」？\n\n旧 Key（前缀 ${key.key_prefix || "—"}…）会立即失效，正在使用旧 Key 的程序将立即无法访问；新明文只返回这一次，请立即保存。`);
    if (!ok) return;
    BRIDGE.busy = `rotate:${id}`; renderBridgeKeys();
    let failure = "";
    try {
      const res = await api(`/api/bridge/keys/${encodeURIComponent(id)}/rotate`, { method: "POST", body: JSON.stringify({}) });
      if (!res || !res.api_key) throw new Error("服务端未返回新的 API Key 明文，请刷新列表并检查 Key 状态。");
      BRIDGE.secret = {
        value: String(res.api_key),
        keyId: String(res.key?.id || id),
        prefix: String(res.key?.key_prefix || ""),
        label: String(res.key?.label || key.label || "未命名密钥"),
        action: "轮换",
      };
      toast("API Key 已轮换：旧 Key 立即失效；新明文只显示这一次，请立即保存。", "success", 5600);
    } catch (error) {
      failure = error?.message || "轮换失败";
      toast(`轮换 API Key 失败：${failure}`, "error", 5600);
    } finally {
      await loadBridge({ force: true });
      BRIDGE.busy = ""; renderBridge();
    }
  }
  async function onBridgeRevoke(id) {
    if (BRIDGE.busy) return;
    const key = bridgeKeyById(id);
    if (!key) { toast("未找到该 API Key，请刷新列表后重试。", "error", 4200); return; }
    if (key.status === "revoked") { toast("该 API Key 已吊销，无需重复操作。", "info", 3800); return; }
    const ok = window.confirm(`确认吊销 API Key「${key.label || "未命名密钥"}」？\n\n吊销后使用该 Key 的外部请求会立即返回 401 api_key_revoked，且不可恢复（可重新创建）。此操作不会撤销已有券商委托。`);
    if (!ok) return;
    BRIDGE.busy = `revoke:${id}`; renderBridgeKeys();
    let failure = "";
    try {
      const res = await api(`/api/bridge/keys/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (BRIDGE.secret && BRIDGE.secret.keyId === String(id)) BRIDGE.secret = null;
      toast(res?.message || "API Key 已吊销，立即失效。", "success", 4800);
    } catch (error) {
      failure = error?.message || "吊销失败";
      toast(`吊销 API Key 失败：${failure}`, "error", 5200);
    } finally {
      await loadBridge({ force: true });
      BRIDGE.busy = ""; renderBridge();
    }
  }
  async function onBridgeCopySecret() {
    const sec = BRIDGE.secret;
    if (!sec || !sec.value) { toast("没有可复制的 API Key 明文（明文只显示一次）。", "info", 3600); return; }
    const ok = await copyText(sec.value);
    toast(ok ? "API Key 已复制。请立即保存到可信密钥管理器；关闭或隐藏后不可再查看。" : "复制失败：请手动选中上方明文复制。", ok ? "success" : "error", 4800);
  }
  function setBridgeExample(name) {
    const which = name === "python" ? "python" : "curl";
    $$("#bridgeExampleTabs [data-bridge-example]").forEach((b) => {
      const on = b.dataset.bridgeExample === which;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    const curlEl = $("bridgeExampleCurl"), pyEl = $("bridgeExamplePython");
    if (curlEl) curlEl.hidden = which !== "curl";
    if (pyEl) pyEl.hidden = which !== "python";
  }
  function bridgeDocumentClick(event) {
    const t = event.target instanceof Element ? event.target : null;
    if (!t) return;
    const ex = t.closest("[data-bridge-example]");
    if (ex) { setBridgeExample(ex.dataset.bridgeExample); return; }
    const rot = t.closest("[data-bridge-key-rotate]");
    if (rot) { onBridgeRotate(rot.dataset.bridgeKeyRotate); return; }
    const rev = t.closest("[data-bridge-key-revoke]");
    if (rev) { onBridgeRevoke(rev.dataset.bridgeKeyRevoke); return; }
    if (t.closest("[data-bridge-copy-secret]")) { onBridgeCopySecret(); return; }
    if (t.closest("[data-bridge-dismiss-secret]")) {
      BRIDGE.secret = null; renderBridgeSecret();
      toast("已隐藏 API Key 明文；如未保存只能重新创建/轮换。", "info", 4200);
      return;
    }
  }
  function bindBridgeEvents() {
    const on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };
    on("bridgeRefreshBtn", "click", () => loadBridge({ force: true, notify: true }));
    on("bridgeAckBtn", "click", onBridgeAck);
    on("bridgeEnableBtn", "click", onBridgeEnable);
    on("bridgeDisableBtn", "click", onBridgeDisable);
    on("bridgeGlobalDisableBtn", "click", () => onBridgeGlobalToggle(false));
    on("bridgeGlobalEnableBtn", "click", () => onBridgeGlobalToggle(true));
    on("bridgeKeyForm", "submit", onBridgeCreateKey);
    on("bridgeKeyDays", "input", () => { const el = $("bridgeKeyDays"); if (el) el.dataset.touched = "1"; });
    on("bridgeScopeRead", "change", updateBridgeScopeHint);
    on("bridgeScopeTrade", "change", updateBridgeScopeHint);
    on("bridgeAuditRefreshBtn", "click", () => loadBridgeAudit(true));
    const details = $("bridgeAuditDetails");
    if (details) details.addEventListener("toggle", () => { if (details.open) loadBridgeAudit(); });
    document.addEventListener("click", bridgeDocumentClick);
  }

  // Logout / session expiry: never leave the previous user's bridge status, audit, bound accounts or
  // one-time plaintext API Key in memory/DOM for the next login on this page.
  function resetBridgeClientState() {
    BRIDGE.loaded = false; BRIDGE.loadedAt = 0; BRIDGE.loading = false; BRIDGE.loadPromise = null; BRIDGE.error = "";
    BRIDGE.status = null; BRIDGE.keysData = null; BRIDGE.keysError = "";
    BRIDGE.health = null; BRIDGE.healthError = ""; BRIDGE.qmtHealth = null; BRIDGE.qmtHealthError = "";
    BRIDGE.busy = ""; BRIDGE.secret = null;
    BRIDGE.audit = null; BRIDGE.auditLoading = false; BRIDGE.auditLoadedAt = 0; BRIDGE.auditError = "";
    try { renderBridgeSecret(); } catch (_) { /* ignore */ }
    try {
      const setHtml = (id, html) => { const el = $(id); if (el) el.innerHTML = html; };
      setHtml("bridgeTopChips", `<span class="bridge-chip off"><i aria-hidden="true"></i>正在读取开放接口状态…</span>`);
      setHtml("bridgeGateGrid", `<div class="bridge-loading">正在读取开放接口状态…</div>`);
      setHtml("bridgeBlockReasons", "");
      setHtml("bridgeUsageLimits", "");
      setHtml("bridgeKeyList", `<div class="bridge-loading">正在读取 API Key…</div>`);
      setHtml("bridgeBoundAccounts", `<div class="bridge-loading">正在读取绑定账户…</div>`);
      setHtml("bridgeQmtRuntime", "");
      setHtml("bridgeAuditBody", "");
      const loadError = $("bridgeLoadError"); if (loadError) { loadError.hidden = true; loadError.textContent = ""; }
      const meta = $("bridgeStatusMeta"); if (meta) meta.textContent = "—";
      const keyMeta = $("bridgeKeyMeta"); if (keyMeta) keyMeta.textContent = "—";
      const auditMeta = $("bridgeAuditMeta"); if (auditMeta) auditMeta.textContent = "展开后读取最近审计…";
      const details = $("bridgeAuditDetails"); if (details) details.open = false;
      const riskSummary = $("bridgeRiskSummary"); if (riskSummary) riskSummary.textContent = "正在读取风险声明摘要…";
      const riskDoc = $("bridgeRiskDoc"); if (riskDoc) riskDoc.textContent = "docs/RISK_DISCLAIMER.md";
      const riskVersion = $("bridgeRiskVersion"); if (riskVersion) riskVersion.textContent = "—";
      setBridgeBadge($("bridgeRiskBadge"), "读取中", "off");
      setBridgeBadge($("bridgeAccountBadge"), "读取中", "off");
      setBridgeBadge($("bridgeAdminBadge"), "读取中", "off");
      setBridgeRiskHint("正在读取风险声明与个人开关状态…", "");
      const switchText = $("bridgeMySwitchText"); if (switchText) switchText.textContent = "正在读取状态…";
      const ackBtn = $("bridgeAckBtn"); if (ackBtn) { ackBtn.hidden = true; ackBtn.disabled = true; }
      const enableBtn = $("bridgeEnableBtn"); if (enableBtn) enableBtn.hidden = true;
      const disableBtn = $("bridgeDisableBtn"); if (disableBtn) disableBtn.hidden = true;
      const adminPanel = $("bridgeAdminPanel"); if (adminPanel) adminPanel.hidden = true;
      const openAdmin = $("bridgeOpenAdminBtn"); if (openAdmin) openAdmin.hidden = true;
      const adminStatus = $("bridgeAdminStatus"); if (adminStatus) adminStatus.textContent = "—";
      const form = $("bridgeKeyForm"); if (form) form.reset();
      const daysEl = $("bridgeKeyDays"); if (daysEl) { delete daysEl.dataset.touched; daysEl.value = "30"; }
      if ($("bridgeScopeRead")) $("bridgeScopeRead").checked = true;
      if ($("bridgeScopeTrade")) $("bridgeScopeTrade").checked = false;
      setBridgeFormError("");
      setBridgeExample("curl");
      updateBridgeScopeHint();
    } catch (_) { /* ignore */ }
  }

  function bindEvents() {
    window.addEventListener("scroll", scheduleMarketMoreCheck, { passive: true });
    window.addEventListener("resize", scheduleMarketMoreCheck, { passive: true });
    const labFilterInput = $("labFilterInput");
    if (labFilterInput) {
      labFilterInput.addEventListener("input", () => {
        S.labQuery = labFilterInput.value || "";
        const clear = $("labFilterClear"); if (clear) clear.hidden = !S.labQuery;
        clearTimeout(S.labFilterTimer);
        S.labFilterTimer = window.setTimeout(() => { S.labFilterTimer = null; applyLabFilterChange(); }, 160);
      });
      labFilterInput.addEventListener("keydown", (event) => {
        if (event.key !== "Escape" || !labFilterInput.value) return;
        event.preventDefault();
        labFilterInput.value = ""; S.labQuery = "";
        clearTimeout(S.labFilterTimer); S.labFilterTimer = null;
        applyLabFilterChange();
      });
    }
    const prefSwipe = $("prefSwipeNav");
    if (prefSwipe) prefSwipe.addEventListener("change", () => {
      saveUiPrefs({ swipeNav: prefSwipe.checked });
      applyUiPrefsToDocument();
      if (!prefSwipe.checked) { cancelSwipeGesture(); hideSwipeGuardHint(true); }
      renderUiPrefsUi();
      toast(prefSwipe.checked ? "已开启横滑切换板块。" : "已关闭横滑切换板块。", "info", 2400);
    });
    const prefAuto = $("prefAutoRefresh");
    if (prefAuto) prefAuto.addEventListener("change", () => {
      saveUiPrefs({ autoRefresh: prefAuto.checked });
      if (prefAuto.checked) { pollMarket(); toast("已开启行情自动刷新（约每 10 秒检查一次）。", "info", 2600); }
      else toast("已关闭行情自动刷新；仍可在需要时手动刷新。", "info", 2800);
    });
    const prefStart = $("prefStartView");
    if (prefStart) prefStart.addEventListener("change", () => {
      if (!UI_START_VIEWS.includes(prefStart.value)) { prefStart.value = UI_PREFS.startView; return; }
      saveUiPrefs({ startView: prefStart.value });
      toast(`启动默认页已设为“${UI_START_VIEW_LABELS[UI_PREFS.startView]}”，下次打开或刷新后生效。`, "info", 3000);
    });
    document.addEventListener("click", async (event) => {
      const nav = event.target.closest("[data-view]");
      if (nav) {
        const targetView = nav.dataset.view;
        if (targetView === S.view && VIEW_META[targetView]) {
          // Native-app convention: tapping the already-active tab returns to the top.
          if (window.scrollY > 0) {
            const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
            window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
          }
          return;
        }
        switchView(targetView);
        return;
      }
      if (event.target.closest("#signalReviewToggleBtn")) {
        S.signalReviewExpanded = !S.signalReviewExpanded;
        renderSignalReview();
        return;
      }
      if (event.target.closest("#signalReviewRefreshBtn")) { refreshSignalReview(); return; }
      if (event.target.closest("[data-signal-review-retry]")) { loadSignalReview(true); return; }
      // ---- V3.8: module sub-tabs, short-term panel, rule-trade workbench, plans ----
      const selectTabBtn = event.target.closest("[data-select-tab]");
      if (selectTabBtn) { setSelectTab(selectTabBtn.dataset.selectTab); return; }
      const tradeTabBtn = event.target.closest("[data-trade-tab]");
      if (tradeTabBtn) { S.simListOnly = false; setTradeTab(tradeTabBtn.dataset.tradeTab); return; }
      const shortTabBtn = event.target.closest("[data-short-tab]");
      if (shortTabBtn) { setShortTab(shortTabBtn.dataset.shortTab); return; }
      if (event.target.closest("[data-open-guide]")) { openTradeGuide(); return; }
      if (event.target.closest("[data-short-refresh]")) { if (isAdmin()) refreshAll(); else toast("请管理员刷新全市场后再查看短线强势数据。", "info", 3600); return; }
      const ruleOpen = event.target.closest("[data-rule-open]");
      if (ruleOpen) {
        const sym = ruleOpen.dataset.ruleOpen || S.detailSymbol || S.detail?.stock?.symbol || "";
        const name = ruleOpen.dataset.ruleName || S.detail?.stock?.name || "";
        const source = ruleOpen.dataset.ruleSource || S.detailSource || "";
        if ($("stockDrawer")?.classList.contains("open")) closeDrawer();
        openRuleTrade(sym, { name, preferShort: source === "short", source });
        return;
      }
      const ruleFrom = event.target.closest("[data-rule-from]");
      if (ruleFrom) { openRuleTrade(ruleFrom.dataset.ruleFrom, { name: ruleFrom.dataset.ruleName || "", preferShort: ruleFrom.dataset.ruleSource === "short", source: ruleFrom.dataset.ruleSource || "short" }); return; }
      const shortCard = event.target.closest("[data-short-symbol]");
      if (shortCard) { openDetail(shortCard.dataset.shortSymbol, "short"); return; }
      if (event.target.closest("#ruleGenerateBtn")) { generateRulePlan(); return; }
      if (event.target.closest("#ruleClearResultBtn")) { clearRuleResult(); return; }
      if (event.target.closest("[data-rule-clear]")) { clearRuleResult(); return; }
      const ruleCopy = event.target.closest("[data-rule-copy]");
      if (ruleCopy) { copyRuleText(ruleCopy.dataset.ruleCopy); return; }
      if (event.target.closest("#ruleSaveBtn")) { saveRulePlan(); return; }
      if (event.target.closest("#rulePlansRefreshBtn, [data-rule-plans-retry]")) { loadRulePlans(true); return; }
      if (event.target.closest("[data-rule-goto-builder]")) { const b = $("ruleBuilder"); if (b) { try { b.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } } const s = $("ruleStockSelect"); if (s) s.focus(); return; }
      const planToggle = event.target.closest("[data-plan-toggle]");
      if (planToggle) { const id = planToggle.dataset.planToggle; S.rulePlanExpandedId = S.rulePlanExpandedId === id ? null : id; renderRulePlans(); return; }
      const planDel = event.target.closest("[data-plan-delete]");
      if (planDel) { deleteRulePlan(planDel.dataset.planDelete); return; }
      const planCopy = event.target.closest("[data-plan-copy]");
      if (planCopy) { copyPlanPrompt(planCopy.dataset.planCopy); return; }
      const planSaveNote = event.target.closest("[data-plan-save-note]");
      if (planSaveNote) { saveRulePlanNote(planSaveNote.dataset.planSaveNote); return; }
      if (event.target.id === "klineOverlay") { collapseKlineExpand(); return; }
      const klineRangeBtn = event.target.closest("[data-kline-range]");
      if (klineRangeBtn) { setKlineRange(klineRangeBtn.dataset.klineRange); return; }
      const klineZoomBtn = event.target.closest("[data-kline-zoom]");
      if (klineZoomBtn) {
        const st = S.kline;
        if (st) {
          const mode = klineZoomBtn.dataset.klineZoom;
          if (mode === "reset") resetKlineZoom();
          else {
            const atRight = st.start + st.count >= st.n - 0.01;
            const frac = atRight ? 1 : 0.5;
            applyKlineZoom(st.start + frac * st.count, frac, st.count * (mode === "in" ? 0.72 : 1.38));
          }
        }
        return;
      }
      if (event.target.closest("#klineExpandBtn")) { toggleKlineExpand(); return; }
      const retryDetail = event.target.closest("[data-retry-detail]");
      if (retryDetail) { openDetail(retryDetail.dataset.retryDetail); return; }
      const searchResult = event.target.closest("[data-search-symbol]");
      if (searchResult) { chooseSearch(searchResult.dataset.searchSymbol); return; }
      const mobileCard = event.target.closest("[data-open-symbol]");
      if (mobileCard) { openDetail(mobileCard.dataset.openSymbol); return; }
      const row = event.target.closest("tr[data-symbol]");
      if (row) { openDetail(row.dataset.symbol); return; }
      if (event.target.closest("[data-close-drawer]") || event.target === $("drawerBackdrop")) { closeDrawer(); return; }
      const tab = event.target.closest("#screenerTabs button[data-tab]");
      if (tab) { S.screenerTab = tab.dataset.tab; S.screenerLimit = SCREENER_DEFAULT_LIMIT; S.screenerPage = 1; if (["universe", "flow", "gainers"].includes(S.screenerTab)) loadUniverse(); renderScreener(); return; }
      const assetTab = event.target.closest("#marketAssetTabs button[data-market-asset]");
      if (assetTab) {
        const wantFund = assetTab.dataset.marketAsset === "fund";
        if (wantFund !== isFundMarketMode()) {
          S.marketMode = wantFund ? S.marketFundMode : S.marketStockMode;
          if (!FUND_MARKET_MODES.includes(S.marketMode) && !STOCK_MARKET_MODES.includes(S.marketMode)) S.marketMode = wantFund ? "fund_all" : "all";
          S.marketQuery = "";
          if ($("marketFilterSearch")) $("marketFilterSearch").value = "";
          renderMarketView();
        }
        return;
      }
      const mtab = event.target.closest("#marketTabs button[data-market-mode], #fundMarketTabs button[data-market-mode]");
      if (mtab) {
        const mode = mtab.dataset.marketMode;
        if (!FUND_MARKET_MODES.includes(mode) && !STOCK_MARKET_MODES.includes(mode)) return;
        S.marketMode = mode;
        if (FUND_MARKET_MODES.includes(mode)) { S.marketFundMode = mode; if (S.marketSort === "flow") S.marketSort = "score"; }
        else S.marketStockMode = mode;
        renderMarketView();
        return;
      }
      const ftab = event.target.closest("#factorTabs button[data-factor-tab]");
      if (ftab) { S.factorTab = ftab.dataset.factorTab; renderFactorView(); return; }
      const execTab = event.target.closest("#execModeTabs button[data-exec-mode]");
      if (execTab) { setExecMode(execTab.dataset.execMode); return; }
      const labTabBtn = event.target.closest("[data-lab-tab]");
      if (labTabBtn) { setLabTab(labTabBtn.dataset.labTab); return; }
      const labFilterBtn = event.target.closest(".lab-filter-chip[data-lab-filter]");
      if (labFilterBtn) { setLabFilter(labFilterBtn.dataset.labFilter); return; }
      if (event.target.closest("#labFilterClear")) {
        S.labQuery = ""; S.labFilterTimer && clearTimeout(S.labFilterTimer); S.labFilterTimer = null;
        const input = $("labFilterInput"); if (input) { input.value = ""; input.focus(); }
        applyLabFilterChange();
        return;
      }
      if (event.target.closest("[data-lab-reset]")) {
        S.labFilter = "all"; S.labQuery = "";
        S.labFilterTimer && clearTimeout(S.labFilterTimer); S.labFilterTimer = null;
        const input = $("labFilterInput"); if (input) input.value = "";
        applyLabFilterChange();
        return;
      }
      const labStratBtn = event.target.closest("[data-lab-strategy]");
      if (labStratBtn) { selectLabStrategy(labStratBtn.dataset.labStrategy); return; }
      const simAccBtn = event.target.closest("[data-sim-account]");
      if (simAccBtn) { selectSimAccount(simAccBtn.dataset.simAccount); return; }
      if (event.target.closest("#simRunBtn, [data-sim-run]")) { runSimAccount(); return; }
      if (event.target.closest("#simNewBtn")) { createSimAccount(); return; }
      if (event.target.closest("#labRetryBtn")) { loadLab(true); return; }
      if (event.target.closest("[data-review-run]")) { loadReview(true); return; }
      const defenseBtn = event.target.closest("[data-defense-mode]");
      if (defenseBtn) { applyDefense(defenseBtn.dataset.defenseAccount, defenseBtn.dataset.defenseMode); return; }
      const labCopyBtn = event.target.closest("[data-lab-copy]");
      if (labCopyBtn) {
        const d = S.labDetail;
        if (d) {
          if (labCopyBtn.dataset.labCopy === "ths") {
            await copyLabText(`【QuantDesk 策略实验室 → 同花顺 AI策略编辑助手 / 问财策略】\n策略：${d.name}\n买入条件：${d.ths_buy || d.buy_cn}\n卖出条件：${d.ths_sell || d.sell_cn}\n\n请粘贴到同花顺AI策略编辑助手，核对识别结果与回测；QuantDesk不登录/不操作同花顺。${d.stop_loss_pct || d.trail_stop_pct ? "\n注意：同花顺口令不含 QuantDesk 的额外风控叠加；请另设预警或人工执行。" : ""}`, "同花顺策略口令");
          } else {
            await copyLabText(`【QuantDesk 量化定义 · ${d.name}】\n买入：${d.definition || d.buy_cn}\n卖出：${d.sell_cn}\n回测口径：${S.labData?.conventions || ""}`, "量化定义");
          }
        }
        return;
      }
      if (event.target.closest("#condRegenerateBtn")) { regenerateConditional(); return; }
      if (event.target.closest("#condRetryBtn")) { loadConditional(S.condSelectedGroup); return; }
      if (event.target.closest("#condHowToBtn")) { document.querySelector(".cond-side")?.scrollIntoView({ behavior: "smooth", block: "start" }); return; }
      if (event.target.closest("#condCopyAllBtn")) {
        try {
          const q = S.condSelectedGroup ? `&group_id=${encodeURIComponent(S.condSelectedGroup)}` : "";
          const r = await fetch(apiUrl(`/api/conditional/export?format=txt${q}`), { headers: authHeaders() });
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          await copyConditionalText(await r.text(), "全部券商条件单填写清单");
        } catch (error) { toast(`复制清单失败：${error.message}`, "error", 5200); }
        return;
      }
      if (event.target.closest("#condExportCsvBtn")) {
        try {
          const q = S.condSelectedGroup ? `&group_id=${encodeURIComponent(S.condSelectedGroup)}` : "";
          const r = await fetch(apiUrl(`/api/conditional/export?format=csv${q}`), { headers: authHeaders() });
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          const blob = await r.blob();
          const url = URL.createObjectURL(blob); const a = document.createElement("a");
          a.href = url; a.download = `QuantDesk_券商条件单_${String(S.conditional?.group?.market_fetched_at || "").slice(0, 10).replace(/-/g, "") || "today"}.csv`;
          document.body.appendChild(a); a.click(); a.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1500);
          toast("CSV已导出：可发到手机用WPS/Excel打开，或作为填写核对表。", "success", 4200);
        } catch (error) { toast(`导出CSV失败：${error.message}`, "error", 5200); }
        return;
      }
      const condCopy = event.target.closest("[data-cond-copy]");
      if (condCopy) {
        const leg = S.conditional?.legs?.find((x) => x.id === condCopy.dataset.condCopy);
        if (leg) await copyConditionalText(condLegPlainText(leg), `${leg.name}·${leg.rule_label}`); else toast("未找到该条规则，请刷新清单。", "info");
        return;
      }
      const condCopyGroup = event.target.closest("[data-cond-copy-group]");
      if (condCopyGroup) {
        const sym = condCopyGroup.dataset.condCopyGroup; const legs = (S.conditional?.legs || []).filter((x) => x.symbol === sym);
        const text = legs.length ? [`【${legs[0].name} ${legs[0].code} · 券商条件单填写清单】`, ...legs.map((x, i) => `\n${i + 1}. ` + condLegPlainText(x))].join("\n") : "";
        await copyConditionalText(text, `${legs[0]?.name || ""}条件单清单`);
        return;
      }
      const condMark = event.target.closest("[data-cond-mark]");
      if (condMark) {
        const leg = S.conditional?.legs?.find((x) => x.id === condMark.dataset.condMark); if (!leg) return;
        S.pendingCondLegId = leg.id; const f = $("conditionalForm");
        $("conditionalDialogInfo").innerHTML = `规则：<b>${esc(leg.name)}（${esc(leg.code)}）· ${esc(leg.rule_label)} · ${esc(leg.side_label)} ${leg.shares}股</b><br>触发条件 <b>${esc(leg.trigger_text)}</b>；委托价 <b>${fmtNum(leg.limit_price, 2)} 元</b>；券商功能：${esc(leg.broker_function)}。<br>只有你已在券商官方App真实设置好该条件单后，才确认下方登记。`;
        f.elements.broker.value = $("condBrokerInput")?.value?.trim() || ""; f.elements.broker_ref.value = ""; f.elements.note.value = "";
        $("conditionalDialog").showModal(); return;
      }
      const condTrigger = event.target.closest("[data-cond-trigger]");
      if (condTrigger) {
        if (!window.confirm("确认这笔条件单已在券商平台触发/成交？\\n\\n本操作只记录本地状态，不会改变券商端委托。请同时到券商App撤销同组另一条未成交的卖出条件单。")) return;
        await updateCondStatus(condTrigger.dataset.condTrigger, "triggered"); return;
      }
      const condCancel = event.target.closest("[data-cond-cancel]");
      if (condCancel) {
        if (!window.confirm("确定标记为“已取消/作废”吗？请确认你已在券商App撤销该条件单；本操作仅更新本地跟踪。")) return;
        await updateCondStatus(condCancel.dataset.condCancel, "canceled"); return;
      }
      const condReset = event.target.closest("[data-cond-reset]");
      if (condReset) { await updateCondStatus(condReset.dataset.condReset, "draft", { broker: "", broker_ref: "", note: "" }); return; }
      const accountItem = event.target.closest("[data-account-id]");
      if (accountItem) { selectAccount(accountItem.dataset.accountId); return; }
      if (event.target.closest("#openCreateAccountBtn")) { openBrokerAccountDialog(); return; }
      if (event.target.closest("#onboardQmtBtn")) { openBrokerAccountDialog("qmt_real"); return; }
      if (event.target.closest("#onboardManualBtn")) { openBrokerAccountDialog("manual_live"); return; }
      if (event.target.closest("#accountSyncBtn")) { syncQmtAccount(); return; }
      if (event.target.closest("#accountResetBtn")) { resetSelectedAccount(); return; }
      if (event.target.closest("#runAutoBtn")) { runAutomationOnce(); return; }
      const confirmOrder = event.target.closest("[data-confirm-order]");
      if (confirmOrder) { openFillDialog(confirmOrder.dataset.confirmOrder); return; }
      const cancelOrder = event.target.closest("[data-cancel-order]");
      if (cancelOrder) { cancelOrderUi(cancelOrder.dataset.cancelOrder); return; }
      const quick = event.target.closest("[data-ai-question]");
      if (quick) { if (!quick.disabled) sendChat(quick.dataset.aiQuestion); return; }
      if (event.target.closest("#aiFullRegenerateBtn")) { generateAI(""); return; }
      if (event.target.closest("#aiNewChatBtn")) { newConversation(); return; }
      const convOpen = event.target.closest("[data-conv-open]");
      if (convOpen) { selectConversation(convOpen.dataset.convOpen); return; }
      const convPin = event.target.closest("[data-conv-pin]");
      if (convPin) { togglePinConversation(convPin.dataset.convPin); return; }
      const convDel = event.target.closest("[data-conv-del]");
      if (convDel) { deleteConversation(convDel.dataset.convDel); return; }
      const prefChoice = event.target.closest("[data-pref-choice='motion']");
      if (prefChoice) { setMotionPreference(prefChoice.dataset.prefValue); return; }
      if (event.target.closest("#prefResetBtn")) { resetUiPrefs(); return; }
      if (event.target.closest("#prefClearCache")) { clearLocalCaches($("prefClearCache")); return; }
      const mobileAction = event.target.closest("[data-mobile-action]");
      if (mobileAction) { handleMobileAction(mobileAction.dataset.mobileAction); return; }
      if (event.target.closest("#userChip")) { openAccountDialog(); return; }
      const openAccountBtn = event.target.closest("[data-open-account]");
      if (openAccountBtn) { openAccountDialog(); return; }
      const openAdminBtn = event.target.closest("[data-open-admin]");
      if (openAdminBtn) { openAdminConsole({ allowNonAdmin: Boolean(openAdminBtn.closest("#paperAdminNotice")) }); return; }
      const revokeBtn = event.target.closest("[data-revoke-session]");
      if (revokeBtn) { revokeSession(revokeBtn.dataset.revokeSession, revokeBtn); return; }
      if (event.target.closest("[data-sessions-retry]")) { loadSessionsList({ force: true }); return; }
      if (event.target.closest("#refreshBtn")) { refreshAll(); return; }
      if (event.target.closest("#openStrategySettings, #openStrategySettingsSide")) { openStrategyDialog(); return; }
      if (event.target.closest("#llmPill, #aiViewOpenLlm")) {
        if (!isAdmin()) { toast("仅管理员可配置模型", "info", 3800); return; }
        openLlmDialog(); return;
      }
      if (event.target.closest("#serverConfigBtn")) { openServerDialog().catch(() => {}); return; }
      const closeBtn = event.target.closest("[data-close]");
      if (closeBtn) { $(closeBtn.dataset.close).close(); return; }
      if (event.target.classList?.contains("modal")) { event.target.close(); return; }
      if (event.target.closest("#screenerMoreBtn")) { S.screenerLimit += 25; renderScreener(); return; }
      if (event.target.closest("#screenerSortDir")) { S.screenerSortDir = S.screenerSortDir === "asc" ? "desc" : "asc"; S.screenerPage = 1; renderScreener(); return; }
      if (event.target.closest("#screenerPrevBtn")) { if (S.screenerPage > 1) { S.screenerPage -= 1; renderScreener(); const panel = document.querySelector(".screener-panel"); if (panel && isMobileScreener()) panel.scrollIntoView({ behavior: "smooth", block: "start" }); } return; }
      if (event.target.closest("#screenerNextBtn")) { S.screenerPage += 1; renderScreener(); const panel = document.querySelector(".screener-panel"); if (panel && isMobileScreener()) panel.scrollIntoView({ behavior: "smooth", block: "start" }); return; }
      if (event.target.closest("#screenerSearchClear")) { S.screenerQuery = ""; S.screenerPage = 1; if ($("screenerSearch")) $("screenerSearch").value = ""; renderScreener(); return; }
      if (event.target.closest("#strategyResetBtn")) { resetStrategy(); return; }
      if (event.target.closest("#testLlmBtn")) { testLlm(); return; }
      const preset = event.target.closest("[data-preset]");
      if (preset) {
        const p = API_PRESETS[preset.dataset.preset]; $("apiBase").value = p.base; $("apiModel").value = p.model; $("apiKey").value = p.key; return;
      }
      const copy = event.target.closest("[data-copy-plan]");
      if (copy) {
        const s = (S.detail && S.detail.stock) || S.data.advanced.find((x) => x.symbol === copy.dataset.copyPlan);
        if (!s || !s.plan) { toast("当前没有可复制的交易计划。", "info"); return; }
        const ok = await copyText(ticketText(s));
        toast(ok ? "人工参考单票已复制。它不是券商委托，请自行核对并手动限价提交。" : "复制失败，请手动选择单票文本。", ok ? "success" : "error");
        return;
      }
      const aiBtn = event.target.closest("[data-ai-stock]");
      if (aiBtn) { aiStockAnalyze(aiBtn); return; }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && S.klineExpanded) { collapseKlineExpand(); return; }
      if (event.key === "Escape" && S.detailSymbol) { closeDrawer(); return; }
      if ($("authGate") && !$("authGate").hidden) return; // login gate is modal: keep app shortcuts inert
      const tgt = event.target;
      if (event.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(tgt?.tagName) && !tgt?.isContentEditable) { event.preventDefault(); $("globalSearch").focus(); return; }
      if (event.key === "Enter" && tgt?.matches?.("[data-plan-note]")) { event.preventDefault(); saveRulePlanNote(tgt.dataset.planNote); return; }
      const shortCardKey = tgt?.closest?.("[data-short-symbol]");
      if (shortCardKey && (event.key === "Enter" || event.key === " ")) { if (tgt.closest("button")) return; event.preventDefault(); openDetail(shortCardKey.dataset.shortSymbol, "short"); return; }
      const openCardKey = tgt?.closest?.("[data-open-symbol]");
      if (openCardKey && (event.key === "Enter" || event.key === " ")) { if (tgt.closest("button")) return; event.preventDefault(); openDetail(openCardKey.dataset.openSymbol); return; }
      const row = tgt?.closest?.("tr[data-symbol]");
      if (row && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); openDetail(row.dataset.symbol); }
    });
    $("globalSearch").addEventListener("input", updateSearchResults);
    $("globalSearch").addEventListener("focus", () => { if ($("globalSearch").value.trim()) updateSearchResults(); });
    $("globalSearch").addEventListener("keydown", (event) => {
      const dd = $("searchDropdown");
      if (event.key === "ArrowDown" && !dd.hidden) { event.preventDefault(); setSearchFocus(S.searchFocus + 1); }
      else if (event.key === "ArrowUp" && !dd.hidden) { event.preventDefault(); setSearchFocus(S.searchFocus - 1); }
      else if (event.key === "Enter") { if (!dd.hidden && S.searchResults.length) { event.preventDefault(); chooseSearch(S.searchResults[S.searchFocus >= 0 ? S.searchFocus : 0].symbol); } }
      else if (event.key === "Escape") { dd.hidden = true; $("globalSearch").blur(); }
    });
    document.addEventListener("click", (event) => { if (!event.target.closest("#globalSearchWrap")) $("searchDropdown").hidden = true; });
    if ($("aiFullForm")) $("aiFullForm").addEventListener("submit", (event) => { event.preventDefault(); const q = $("aiFullInput").value.trim(); if (!q) return; $("aiFullInput").value = ""; sendChat(q); });
    $("strategyForm").addEventListener("submit", saveStrategySettings);
    $("llmForm").addEventListener("submit", (event) => saveLlmConfig(event, true));
    $("llmForm").addEventListener("change", (event) => { if (event.target.name === "provider") syncProviderFields(); });
    $("accountForm").addEventListener("submit", submitAccountForm);
    $("accountForm").addEventListener("change", (event) => { if (event.target.name === "account_type") syncAccountForm(); });
    $("conditionalForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      const legId = S.pendingCondLegId; if (!legId) { $("conditionalDialog").close(); return; }
      const f = $("conditionalForm");
      const res = await updateCondStatus(legId, "armed", { broker: f.elements.broker.value.trim() || $("condBrokerInput")?.value?.trim() || "券商App", broker_ref: f.elements.broker_ref.value.trim(), note: f.elements.note.value.trim() });
      if (res) { $("conditionalDialog").close(); S.pendingCondLegId = null; }
    });
    $("conditionalForm").addEventListener("click", (event) => { if (event.target.closest("[data-close='conditionalDialog']")) { S.pendingCondLegId = null; } });
    $("serverForm").addEventListener("submit", async (event) => { event.preventDefault(); await connectToServer($("serverUrlInput").value, $("serverTokenInput").value); });
    $("serverTestBtn").addEventListener("click", async () => { await connectToServer($("serverUrlInput").value, $("serverTokenInput").value); });
    $("serverResetBtn").addEventListener("click", async () => {
      const target = isNativeShell() ? DEFAULT_REMOTE_BASE : "";
      $("serverUrlInput").value = target; $("serverTokenInput").value = "";
      await connectToServer(target, "");
    });
    document.addEventListener("change", async (event) => {
      if (event.target.id === "condGroupSelect") { S.condSelectedGroup = event.target.value; await loadConditional(event.target.value); }
      if (event.target.matches?.("[data-plan-status]")) { await updateRulePlan(event.target.dataset.planStatus, { status: event.target.value }); }
    });
    document.addEventListener("input", (event) => {
      if (event.target.id === "condBrokerInput") { try { window.localStorage.setItem("quantdesk_cond_broker", event.target.value.trim()); } catch (_) { /* ignore */ } }
    });
    $("fillForm").addEventListener("submit", submitFill);
    $("manualOrderForm").addEventListener("submit", submitManualOrder);
    $("autoForm").addEventListener("submit", saveAutomation);
    $("autoForm").addEventListener("input", () => {
      const acc = currentAccount(); const f = $("autoForm");
      if (!acc) return;
      f.elements.effectivePreview.value = autoPreviewText(acc, Number(f.elements.max_new_positions.value));
    });
    $("marketSort").addEventListener("change", (event) => {
      S.marketSort = (isFundMarketMode() && event.target.value === "flow") ? "score" : event.target.value;
      event.target.value = S.marketSort;
      renderMarketView();
    });
    $("marketFilterSearch").addEventListener("input", (event) => { S.marketQuery = event.target.value; renderMarketView(); });
    document.addEventListener("submit", async (event) => {
      const form = event.target.closest?.("[data-sim-form]");
      if (!form) return;
      event.preventDefault();
      const fd = new FormData(form);
      const payload = { symbol: String(fd.get("symbol")), side: String(fd.get("side")), shares: Number(fd.get("shares")), price: Number(fd.get("price")), note: String(fd.get("note") || "") };
      const accountId = String(fd.get("account_id") || S.selectedAccountId || S.accounts?.[0]?.id || "");
      if (!accountId) { toast("请先在“账户交易”连接真实券商账户或登记真实人工确认账本。", "info", 5200); return; }
      const btn = form.querySelector("button[type='submit']"); if (btn) btn.disabled = true;
      try {
        const res = await api(`/api/accounts/${encodeURIComponent(accountId)}/orders`, { method: "POST", body: JSON.stringify(payload) });
        S.accounts = res.accounts || S.accounts; S.autoFormAccount = null; S.selectedAccountId = accountId;
        if (S.detail) {
          const freshAcc = S.accounts.find((a) => a.id === accountId);
          toast(res.message || "订单已提交。", "success", 5200);
          if (freshAcc) $("sidebarCash").textContent = fmtMoney(freshAcc.available_cash ?? freshAcc.cash);
        } else toast(res.message || "订单已提交。");
        if (isPaperView()) { renderAccounts(false); await loadAudit(); }
      } catch (error) { toast(`下单被拒绝：${error.message}`, "error", 5600); }
      finally { if (btn) btn.disabled = false; }
    });
    if ($("screenerSearch")) $("screenerSearch").addEventListener("input", (event) => { S.screenerQuery = event.target.value || ""; S.screenerPage = 1; S.screenerLimit = SCREENER_DEFAULT_LIMIT; renderScreener(); });
    if ($("screenerSortKey")) $("screenerSortKey").addEventListener("change", (event) => { S.screenerSortKey = event.target.value || "default"; S.screenerPage = 1; S.screenerLimit = SCREENER_DEFAULT_LIMIT; renderScreener(); });
    // ---- V3.8 rule-trade builder controls ----
    if ($("ruleStockSearch")) {
      $("ruleStockSearch").addEventListener("input", () => {
        window.clearTimeout(S.ruleStockSearchTimer);
        S.ruleStockSearchTimer = window.setTimeout(applyRuleStockSearch, 180);
      });
      $("ruleStockSearch").addEventListener("keydown", (event) => {
        if (event.key === "Enter") { event.preventDefault(); window.clearTimeout(S.ruleStockSearchTimer); applyRuleStockSearch(); }
      });
    }
    if ($("ruleStockSearchBtn")) $("ruleStockSearchBtn").addEventListener("click", () => { window.clearTimeout(S.ruleStockSearchTimer); applyRuleStockSearch(); });
    if ($("ruleStockSelect")) $("ruleStockSelect").addEventListener("change", onRuleStockChange);
    if ($("ruleStrategySelect")) $("ruleStrategySelect").addEventListener("change", (event) => {
      S.ruleStrategyTouched = true;
      S.ruleSelectedStrategy = event.target.value || "";
      updateRuleStrategyMeta();
      clearRuleError();
      clearRuleResult(true);
    });
    if ($("ruleSharesInput")) $("ruleSharesInput").addEventListener("input", clearRuleError);
    if ($("ruleNoteInput")) $("ruleNoteInput").addEventListener("input", clearRuleError);
    window.addEventListener("resize", () => {
      window.clearTimeout(S.resizeTimer);
      S.resizeTimer = window.setTimeout(() => {
        if (S.detailSymbol) drawDetailCharts();
        if (S.data && S.view === "terminal") {
          const nowMobile = isMobileScreener();
          if (nowMobile !== S._screenerMobile) { S._screenerMobile = nowMobile; S.screenerPage = 1; renderScreener(); }
        }
      }, 180);
    });
    bindBridgeEvents();
    bindAuthEvents();
    window.setInterval(updateClock, 1000);
    window.setInterval(pollMarket, 10000);
  }

  async function fetchServerHealth(base, token = "") {
    const ctrl = new AbortController(); const timer = window.setTimeout(() => ctrl.abort(), 9000);
    try {
      const tk = String(token || "").trim();
      // Server access token goes in X-QuantDesk-Token (never as a user session Bearer token); /api/health needs no session.
      const headers = { "bypass-tunnel-reminder": "true", "ngrok-skip-browser-warning": "true" };
      if (tk) headers["X-QuantDesk-Token"] = tk;
      const res = await fetch((base || "") + "/api/health", { cache: "no-store", signal: ctrl.signal, headers });
      if (res.status === 401) throw new Error("访问口令错误或缺失（HTTP 401）");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const health = await res.json();
      if (!health || health.ok !== true) throw new Error("服务器健康检查未通过");
      return health;
    } finally { window.clearTimeout(timer); }
  }
  async function openServerDialog() {
    const input = $("serverUrlInput"), tokenInput = $("serverTokenInput"), result = $("serverTestResult"), hint = $("serverLocalHint");
    if (!input) return;
    input.value = API_BASE || "";
    if (tokenInput) tokenInput.value = ACCESS_TOKEN || "";
    result.hidden = true; result.textContent = ""; result.className = "llm-test-result";
    hint.textContent = "";
    let tokenRequired = Boolean(ACCESS_TOKEN);
    try {
      const ctrl = new AbortController(); const timer = window.setTimeout(() => ctrl.abort(), 4500);
      let net = null;
      try { net = await api("/api/network", { signal: ctrl.signal }); } finally { window.clearTimeout(timer); }
      if (net?.auth_required) tokenRequired = true;
      if (net.public_url) {
        hint.innerHTML = `<b>当前公网地址：</b><code>${esc(net.public_url)}</code> ${net.auth_required ? "（启用了访问口令）" : "（访问口令层未启用；仍强制账号登录）"}${net.lan_urls?.length ? `；同一Wi-Fi备选：${net.lan_urls.slice(0, 2).map((u) => `<code>${esc(u)}</code>`).join("、")}` : ""}`;
      } else if (net.lan_urls?.length) {
        hint.innerHTML = net.lan_enabled
          ? `电脑端局域网地址：${net.lan_urls.map((u) => `<code>${esc(u)}</code>`).join("、")}（同一Wi-Fi）；跨网络请用电脑端 <code>start-quantdesk-remote.cmd</code> 开启公网隧道。`
          : `当前电脑端仅本机监听，手机还连不上。同一Wi-Fi请用 <code>start-quantdesk-lan.cmd</code>；不同网络请用 <code>start-quantdesk-remote.cmd</code> 生成公网地址+访问口令。${net.notice ? " " + esc(net.notice) : ""}`;
      } else hint.textContent = net.notice || "当前为电脑本机直连。";
    } catch (_) { hint.textContent = "暂时无法读取电脑端网络信息（可能当前离线）。默认固定地址已内置，通常无需修改；保持当前地址直接关闭即可。"; }
    const tokenDetails = $("serverTokenDetails");
    if (tokenDetails) tokenDetails.open = tokenRequired;
    $("serverDialog").showModal();
  }
  function serverResult(ok, html) {
    const el = $("serverTestResult"); if (!el) return;
    el.hidden = false; el.className = `llm-test-result ${ok ? "ok" : "bad"}`; el.innerHTML = html;
  }
  async function connectToServer(raw, tokenRaw) {
    const norm = normalizeServerUrl(raw);
    const native = isNativeShell();
    // V3.9.1: clearing the address in the APK means "use the built-in fixed endpoint", never
    // Capacitor's local asset origin (https://localhost).
    const target = norm || (native ? DEFAULT_REMOTE_BASE : "");
    const token = String(tokenRaw ?? $("serverTokenInput")?.value ?? "").trim();
    if (String(raw || "").trim() && !norm) { serverResult(false, "地址格式错误：默认请留空（自动使用固定地址 <code>https://quantai.dpdns.org</code>）；私有部署可填 <code>https://你的域名</code> 或同一Wi-Fi的 <code>http://192.168.1.100:8765</code>（含端口）。"); return; }
    if (!target && !token) {
      API_BASE = ""; ACCESS_TOKEN = "";
      try { window.localStorage.removeItem("quantdesk_api_base"); window.localStorage.removeItem("quantdesk_access_token"); } catch (_) { /* ignore */ }
      window.location.reload(); return;
    }
    serverResult(true, `正在测试 <code>${esc(target || location.origin)}</code>${token ? "（携带访问口令）" : ""} …`);
    try {
      const health = await fetchServerHealth(target || "", token);
      API_BASE = target;
      ACCESS_TOKEN = token;
      try {
        if (target) window.localStorage.setItem("quantdesk_api_base", target); else window.localStorage.removeItem("quantdesk_api_base");
        if (token) window.localStorage.setItem("quantdesk_access_token", token); else window.localStorage.removeItem("quantdesk_access_token");
        window.localStorage.setItem("quantdesk_exec_mode", "conditional");
      } catch (_) { /* ignore */ }
      serverResult(true, `连接成功：QuantDesk ${esc(health.version || "")} · 快照 ${esc(String(health.market_fetched_at || "—").slice(0, 16).replace("T", " "))} · 正在载入…`);
      window.setTimeout(() => window.location.reload(), 350);
    } catch (error) {
      const msg = error?.name === "AbortError" ? "连接超时（9秒）" : (error?.message || String(error));
      const netHint = /Failed to fetch|NetworkError|Load failed|fetch/i.test(msg)
        ? `<br><b>为什么 Failed to fetch：</b>通常不是口令错，而是连不上该地址——电脑端 QuantDesk/固定域名隧道离线、手机网络或代理/VPN 拦截，或地址填错。请确认电脑开机联网；默认固定地址请留空即可，无需手动填写。`
        : "";
      serverResult(false, `连接失败：${esc(msg)}。${netHint}<br>默认固定地址：<code>${esc(DEFAULT_REMOTE_BASE)}</code>（访问口令留空即可；仍强制账号登录）。<br>私有部署 / 同一Wi-Fi：可填 <code>http://电脑局域网IP:8765</code>，电脑运行 <code>start-quantdesk-lan.cmd</code>；自建公网需在电脑端开启隧道/反代，并按需启用访问口令。`);
    }
  }
  // ==========================================================================
  // V3.6 · Auth gate (first-run setup / login / register), account security & role UI
  // ==========================================================================
  const AUTH_COPY = {
    setup: { eyebrow: "FIRST-RUN SETUP", title: "初始化管理员账号", subtitle: "首次启动：第一个账号将成为超级管理员，并接管现有本机数据。", submit: "创建管理员并进入", pending: "正在创建管理员…" },
    login: { eyebrow: "ACCOUNT LOGIN", title: "登录", subtitle: "使用已有账号进入你的研究终端。", submit: "登录", pending: "正在登录…" },
    register: { eyebrow: "CREATE ACCOUNT", title: "注册成员账号", subtitle: "创建你的个人账号，拥有独立的 AI 对话与策略参数。", submit: "注册并进入", pending: "正在注册…" },
  };
  function isAccessTokenError(body) { return Boolean(body && typeof body.detail === "string" && body.detail.includes("访问口令")); }
  function storeAuthSession(payload) {
    SESSION_TOKEN = String(payload?.token || "");
    CURRENT_USER = payload?.user || null;
    try {
      if (SESSION_TOKEN) window.localStorage.setItem(SESSION_TOKEN_KEY, SESSION_TOKEN);
      if (CURRENT_USER) window.localStorage.setItem(USER_KEY, JSON.stringify(CURRENT_USER));
    } catch (_) { /* ignore */ }
  }
  function clearAuthSession() {
    SESSION_TOKEN = "";
    CURRENT_USER = null;
    try { window.localStorage.removeItem(SESSION_TOKEN_KEY); window.localStorage.removeItem(USER_KEY); } catch (_) { /* ignore */ }
    applyRoleUi();
  }
  function resetClientStateForAuth() {
    APP_DATA_READY = false;
    AUTH_TOTP_ENABLED = false;
    try { S.aiStreamController?.abort(); } catch (_) { /* ignore */ }
    S.data = null; S.accounts = []; S.brokers = []; S.selectedAccountId = null; S.qmtRuntime = null;
    S.auditLogs = []; S.auditChain = null; S.dbMeta = null;
    S.conditional = null; S.condSelectedGroup = null; S.pendingCondLegId = null;
    S.conversations = []; S.conversationId = null; S.messages = []; S.conversationLoaded = false; S.conversationsLoaded = false;
    S.aiBusy = false; S.aiStreaming = false; S.aiStreamText = ""; S.aiStreamController = null;
    S.labData = null; S.labDetail = null; S.labLoaded = false; S.labBusy = false; S.labDetailBusy = false;
    S.labFilter = "all"; S.labQuery = "";
    clearTimeout(S.labFilterTimer); S.labFilterTimer = null;
    const labFilterInput = $("labFilterInput"); if (labFilterInput) labFilterInput.value = "";
    S.simSelectedId = null; S.simState = null; S.simBusy = false;
    S.reviewState = null; S.reviewBusy = false; S.reviewLoaded = false;
    S.detail = null; S.detailSymbol = null; S.searchResults = []; S.searchFocus = -1;
    S.paperListOnly = false; AUTH_ACTIVE_SESSIONS = null;
    STARTUP_VIEW_APPLIED = false;
    try { hideSwipeGuardHint(true); clearSwipeEdgeFlash(); resetSwipePreview(true); resetSwipeTracking(); } catch (_) { /* ignore */ }
    try { resetKlineChart(); } catch (_) { /* ignore */ }
    try { $("searchDropdown").hidden = true; } catch (_) { /* ignore */ }
    try { resetBridgeClientState(); } catch (_) { /* ignore */ }
  }
  function userRoleLabel(user = CURRENT_USER) {
    if (user?.role === "admin") return user?.is_super ? "超级管理员" : "管理员";
    return "普通成员";
  }
  function userInitial(user = CURRENT_USER) {
    const name = String(user?.display_name || user?.username || "?").trim();
    return Array.from(name)[0] || "?";
  }
  function serverHostLabel() {
    if (!API_BASE) return "本机直连";
    try { const u = new URL(API_BASE); return u.host || API_BASE; } catch (_) { return API_BASE; }
  }
  function registrationOpen() {
    // Unknown/unreachable server: never advertise self-registration until /api/auth/status says it is allowed.
    if (!AUTH_STATUS) return false;
    if (AUTH_STATUS.allow_registration === false) return false;
    if (AUTH_STATUS.registration_full === true) return false;
    return true;
  }
  function registrationClosedMessage() {
    if (AUTH_STATUS && AUTH_STATUS.allow_registration === false) return "管理员已关闭自助注册，请联系管理员创建账号。";
    if (AUTH_STATUS && AUTH_STATUS.registration_full === true) {
      const n = AUTH_STATUS.max_users || AUTH_STATUS.user_count || "—";
      return `账号数量已达上限（${n} 个），请联系超级管理员在管理后台“系统设置”中调高上限。`;
    }
    return "当前暂不可自助注册。";
  }
  function currentLimits() {
    const s = AUTH_STATUS || {};
    return {
      maxUsers: Number(AUTH_LIMITS.max_users || s.max_users || 0) || 0,
      maxSessions: Number(AUTH_LIMITS.max_sessions_per_user || s.max_sessions_per_user || 0) || 0,
    };
  }
  function renderAuthLimits(sessionCountOverride, limitOverride) {
    const lim = currentLimits();
    const limit = Number(limitOverride || lim.maxSessions || 0) || 0;
    const hasOverride = sessionCountOverride !== undefined && sessionCountOverride !== null && Number.isFinite(Number(sessionCountOverride));
    const count = hasOverride ? Number(sessionCountOverride) : (AUTH_ACTIVE_SESSIONS !== null && Number.isFinite(Number(AUTH_ACTIVE_SESSIONS)) ? Number(AUTH_ACTIVE_SESSIONS) : null);
    const set = (id, text) => { const el = $(id); if (el) el.textContent = text; };
    const dev = count === null ? "—" : (limit ? `${count} / ${limit} 台` : `${count} 台`);
    set("accountLimits", `登录设备 ${dev}${lim.maxUsers ? ` · 账号上限 ${lim.maxUsers} 个` : ""}`);
    set("accountSessionsLimit", count === null ? "" : (limit ? `当前 ${count} / ${limit} 台` : `当前 ${count} 台`));
    set("mobileProfileDevices", dev);
    set("mobileAccountSecurityHint", count === null ? "修改密码 · 我的登录设备 · 退出登录" : `修改密码 · 登录设备 ${dev} · ${AUTH_TOTP_ENABLED ? "两步验证已开启" : "两步验证未开启"} · 退出登录`);
    set("mobileTotpHint", AUTH_TOTP_ENABLED ? "已开启 · 新设备登录需动态验证码" : "开启后新设备登录需动态验证码");
  }
  function setRoleBadgeClass(el, admin, superAdmin) {
    if (!el) return;
    el.classList.toggle("is-super", superAdmin);
    el.classList.toggle("is-member", !admin);
  }
  function applyRoleUi() {
    const admin = isAdmin();
    const superAdmin = isSuper();
    document.documentElement.classList.toggle("is-admin", admin);
    document.documentElement.classList.toggle("is-super", superAdmin);
    const u = CURRENT_USER;
    if (!u) return;
    const name = u.display_name || u.username || "用户";
    const role = userRoleLabel(u);
    const initial = userInitial(u);
    const set = (id, text) => { const el = $(id); if (el) el.textContent = text; };
    set("userChipAvatar", initial); set("userChipName", name); set("userChipRole", role);
    set("accountAvatar", initial); set("accountDisplayName", name); set("accountUsername", `@${u.username || "—"}`);
    set("accountRoleBadge", role);
    set("accountRoleDesc", superAdmin
      ? "超级管理员 · 全部权限：管理管理员与普通成员、修改系统设置、撤销管理员会话；实盘账户 / 条件单 / 模型配置 / 管理后台"
      : (admin
        ? "管理员 · 可管理普通成员与会话；不可管理其他管理员或修改系统设置；实盘账户 / 条件单 / 模型配置 / 管理后台"
        : "普通成员 · 行情 / 选股 / 因子 / 自己的 AI 与参数；策略实验室只读；实盘与模型配置仅管理员可用"));
    set("accountServer", API_BASE || "本机（同源）");
    set("mobileAccountAvatar", initial); set("mobileAccountName", name);
    set("mobileAccountHandle", `@${u.username || "—"}`);
    set("mobileAccountRole", role);
    set("mobileProfileServer", serverHostLabel());
    const conn = $("mobileProfileConn");
    if (conn) { const online = navigator.onLine !== false; conn.classList.toggle("offline", !online); conn.innerHTML = `<i></i>${online ? "在线" : "离线"}`; }
    set("mobileAdminItemHint", superAdmin ? "超级管理员：管理员/用户管理、系统设置、会话与审计" : (admin ? "管理员：管理普通成员、会话与审计（系统设置只读）" : "用户管理、会话设备与操作审计（仅管理员）"));
    setRoleBadgeClass($("accountRoleBadge"), admin, superAdmin);
    setRoleBadgeClass($("mobileAccountRole"), admin, superAdmin);
    const chipRole = $("userChipRole"); if (chipRole) chipRole.classList.toggle("is-super", superAdmin);
    renderAuthLimits();
    const chip = $("userChip");
    if (chip) { chip.title = `${name} · @${u.username || ""} · ${role}`; chip.setAttribute("aria-label", `账号与安全：${name}，${role}`); }
    const pill = $("llmPill");
    if (pill) pill.title = admin ? "配置内置大模型" : "查看当前模型（仅管理员可配置）";
  }
  function updateAuthGateServerLabel() {
    const el = $("authServerLabel");
    if (el) el.textContent = API_BASE || "本机（同源）";
  }
  function setAuthGateMessage(kind, message) {
    const err = $("authGateError"), notice = $("authGateNotice");
    if (err) { err.hidden = !(kind === "error" && message); err.textContent = kind === "error" ? (message || "") : ""; }
    if (notice) { notice.hidden = !(kind === "notice" && message); notice.textContent = kind === "notice" ? (message || "") : ""; }
  }
  function clearAuthFieldErrors() {
    $$("#authForm .auth-field").forEach((f) => f.classList.remove("is-invalid"));
    $$("#authForm input").forEach((i) => i.removeAttribute("aria-invalid"));
  }
  function setAuthMode(mode, options = {}) {
    const allowReg = registrationOpen();
    let target = ["setup", "login", "register"].includes(mode) ? mode : "login";
    if (target === "setup" && AUTH_STATUS && !AUTH_STATUS.needs_setup) target = "login";
    if (target === "register" && !allowReg) target = "login";
    AUTH_MODE = target;
    AUTH_2FA_CHALLENGE = "";
    const totpField = $("authTotpField"), totpHint = $("authTotpHint"), totpBack = $("authTotpBack"), totpInput = $("authTotpCode");
    if (totpField) totpField.hidden = true;
    if (totpHint) totpHint.hidden = true;
    if (totpBack) totpBack.hidden = true;
    if (totpInput) { totpInput.value = ""; totpInput.required = false; totpInput.classList.remove("is-invalid"); totpInput.removeAttribute("aria-invalid"); }
    // Credential fields without data-auth-field (username/password) are always visible in normal modes.
    $$("#authForm [data-auth-cred]").forEach((el) => { if (!el.hasAttribute("data-auth-field")) el.hidden = false; });
    const gate = $("authGate");
    if (!gate) return;
    const copy = AUTH_COPY[target];
    const set = (id, text) => { const el = $(id); if (el) el.textContent = text; };
    set("authGateEyebrow", copy.eyebrow); set("authGateTitle", copy.title); set("authGateSubtitle", copy.subtitle);
    const btn = $("authSubmitBtn");
    if (btn && !btn.classList.contains("is-busy")) btn.textContent = copy.submit;
    const isNew = target !== "login";
    $$("#authForm [data-auth-field]").forEach((el) => { el.hidden = !isNew; });
    if ($("authConfirm")) $("authConfirm").required = isNew;
    if ($("authDisplayName")) $("authDisplayName").required = false;
    if ($("authPassword")) $("authPassword").autocomplete = isNew ? "new-password" : "current-password";
    if ($("authConfirm")) $("authConfirm").autocomplete = "new-password";
    const tabs = $("authModeTabs");
    const showTabs = target !== "setup" && allowReg;
    if (tabs) {
      tabs.hidden = !showTabs;
      ["login", "register"].forEach((m) => {
        const b = tabs.querySelector(`[data-auth-mode="${m}"]`);
        if (!b) return;
        const on = m === target;
        b.setAttribute("aria-selected", on ? "true" : "false");
        b.tabIndex = on ? 0 : -1;
        b.classList.toggle("active", on);
      });
    }
    const toggle = $("authToggleRow");
    if (toggle) {
      if (target === "login" && allowReg) { toggle.hidden = false; toggle.innerHTML = `<span>没有账号？</span><button type="button" class="auth-link" data-auth-mode="register">注册</button>`; }
      else if (target === "register") { toggle.hidden = false; toggle.innerHTML = `<span>已有账号？</span><button type="button" class="auth-link" data-auth-mode="login">返回登录</button>`; }
      else { toggle.hidden = true; toggle.innerHTML = ""; }
    }
    const setupNote = $("authSetupNote"), regNote = $("authRegisterNote"), loginNote = $("authLoginNote");
    if (setupNote) setupNote.hidden = target !== "setup";
    if (regNote) regNote.hidden = target !== "register";
    if (loginNote) {
      if (target === "login" && !allowReg) {
        loginNote.hidden = false; loginNote.classList.add("is-warn");
        const full = AUTH_STATUS && AUTH_STATUS.allow_registration !== false && AUTH_STATUS.registration_full === true;
        loginNote.innerHTML = `<b>${full ? "注册受限" : "自助注册已关闭"}：</b>${esc(registrationClosedMessage())}`;
      } else { loginNote.hidden = true; loginNote.innerHTML = ""; loginNote.classList.remove("is-warn"); }
    }
    if (!options.keepMessage) setAuthGateMessage("none", "");
    clearAuthFieldErrors();
    if ($("authForm")) $("authForm").setAttribute("data-mode", target);
  }
  function showAuthGate(mode = "login", options = {}) {
    hideLoading();
    AUTH_BOOTING = false; AUTH_PENDING = false;
    $$("dialog[open]").forEach((d) => { if (d.id !== "serverDialog") { try { d.close(); } catch (_) { /* ignore */ } } });
    S.lastFocus = null;
    if ($("stockDrawer")?.classList.contains("open")) closeDrawer();
    const wb = $("warningBanner"); if (wb) wb.hidden = true;
    document.documentElement.classList.add("auth-locked");
    const app = $("app"); if (app) { app.inert = true; app.setAttribute("aria-hidden", "true"); }
    const gate = $("authGate"); if (gate) gate.hidden = false;
    updateAuthGateServerLabel();
    setAuthGateMessage(options.error ? "error" : (options.notice ? "notice" : "none"), options.error || options.notice || "");
    setAuthMode(mode, { keepMessage: true });
    const focusTarget = AUTH_MODE === "login" ? $("authUsername") : ($("authDisplayName") || $("authUsername"));
    window.setTimeout(() => { const g = $("authGate"); if (g && !g.hidden) { try { focusTarget?.focus?.({ preventScroll: true }); } catch (_) { focusTarget?.focus?.(); } } }, 80);
  }
  function hideAuthGate() {
    const gate = $("authGate"); if (gate) gate.hidden = true;
    document.documentElement.classList.remove("auth-locked");
    const app = $("app"); if (app) { app.inert = false; app.removeAttribute("aria-hidden"); }
  }
  function handleSessionExpired(message = "登录已过期，请重新登录") {
    if (AUTH_BOOTING) return;
    if ($("authGate") && !$("authGate").hidden) return;
    clearAuthSession();
    resetClientStateForAuth();
    showAuthGate("login", { notice: message });
    const now = Date.now();
    if (now - lastExpiryNoticeAt > 1500) { lastExpiryNoticeAt = now; toast(message, "info", 4200); }
  }
  // V3.7 cross-tab / focus sync: revalidate the session when the tab becomes visible again,
  // without interrupting an in-flight AI stream. Token/server changes via storage -> clean reboot.
  function revalidateSession(reason = "focus") {
    if (!CURRENT_USER || !SESSION_TOKEN || AUTH_BOOTING) return;
    const gate = $("authGate"); if (gate && !gate.hidden) return;
    // Another tab may have cleared/switched session, server URL or access token without us seeing a storage event.
    try {
      if ((window.localStorage.getItem(SESSION_TOKEN_KEY) || "") !== SESSION_TOKEN) { window.location.reload(); return; }
      if ((window.localStorage.getItem("quantdesk_api_base") || "") !== API_BASE) { window.location.reload(); return; }
      if ((window.localStorage.getItem("quantdesk_access_token") || "") !== ACCESS_TOKEN) { window.location.reload(); return; }
      if (!window.localStorage.getItem(USER_KEY)) { window.location.reload(); return; }
    } catch (_) { /* ignore storage access errors */ }
    if (S.aiStreaming || S.aiBusy) {
      S.authRevalidatePending = true;
      if (!S.authRevalidateTimer) S.authRevalidateTimer = window.setTimeout(() => { S.authRevalidateTimer = null; revalidateSession("deferred"); }, 1600);
      return;
    }
    const now = Date.now();
    if (S.sessionRevalidating || now - (S.lastRevalidateAt || 0) < 1000) {
      if (S.authRevalidatePending && !S.authRevalidateTimer) S.authRevalidateTimer = window.setTimeout(() => { S.authRevalidateTimer = null; revalidateSession("deferred"); }, 1100);
      return;
    }
    S.authRevalidatePending = false;
    S.sessionRevalidating = true;
    S.lastRevalidateAt = now;
    fetchAuthMeRaw().then(({ res, body }) => {
      if (res.status === 401) {
        if (isAccessTokenError(body)) {
          clearAuthSession(); resetClientStateForAuth();
          showAccessTokenRequired(safeApiMessage(body, 401));
        } else {
          handleSessionExpired("登录已过期，请重新登录");
        }
        return;
      }
      if (!res.ok || !body?.user) return;
      if (body.limits) {
        AUTH_LIMITS = {
          max_users: Number(body.limits.max_users || 0) || AUTH_LIMITS.max_users || 0,
          max_sessions_per_user: Number(body.limits.max_sessions_per_user || 0) || AUTH_LIMITS.max_sessions_per_user || 0,
        };
      }
      if (Number.isFinite(Number(body.active_sessions))) AUTH_ACTIVE_SESSIONS = Number(body.active_sessions);
      if (typeof body.totp_enabled === "boolean") AUTH_TOTP_ENABLED = body.totp_enabled;
      const old = CURRENT_USER || {};
      const nu = body.user;
      const permChanged = old.id !== nu.id || old.username !== nu.username || old.role !== nu.role || Boolean(old.is_super) !== Boolean(nu.is_super) || old.status !== nu.status;
      CURRENT_USER = nu;
      try { window.localStorage.setItem(USER_KEY, JSON.stringify(nu)); } catch (_) { /* ignore */ }
      if (permChanged) { window.location.reload(); return; }
      applyRoleUi();
      if ($("accountDialog")?.open) loadSessionsList({ force: true });
      if (S.view === "profile") loadProfileSummary();
    }).catch(() => { /* transient network failure: keep current UI; the next API call revalidates */ })
      .finally(() => { S.sessionRevalidating = false; });
  }
  function authFieldFail(input, message) {
    if (input) {
      const field = input.closest(".auth-field");
      if (field) field.classList.add("is-invalid");
      input.setAttribute("aria-invalid", "true");
      try { input.focus({ preventScroll: false }); } catch (_) { input.focus(); }
    }
    setAuthGateMessage("error", message);
  }
  function showAuth2faStep(info) {
    AUTH_2FA_CHALLENGE = String(info?.challenge || "");
    AUTH_MODE = "login";
    AUTH_PENDING = false;
    $$("#authForm [data-auth-cred]").forEach((el) => { el.hidden = true; });
    const tabs = $("authModeTabs"); if (tabs) tabs.hidden = true;
    const toggle = $("authToggleRow"); if (toggle) { toggle.hidden = true; toggle.innerHTML = ""; }
    ["authSetupNote", "authRegisterNote", "authLoginNote"].forEach((id) => { const el = $(id); if (el) el.hidden = true; });
    const totpField = $("authTotpField"), totpHint = $("authTotpHint"), totpBack = $("authTotpBack"), codeInput = $("authTotpCode");
    if (totpField) totpField.hidden = false;
    if (totpHint) totpHint.hidden = false;
    if (totpBack) totpBack.hidden = false;
    const username = String(info?.username || $("authUsername")?.value || "").trim();
    const set = (id, text) => { const el = $(id); if (el) el.textContent = text; };
    set("authGateEyebrow", "TWO-FACTOR VERIFICATION");
    set("authGateTitle", "两步验证");
    set("authGateSubtitle", `账号 @${username || "当前用户"} 已通过密码校验，请输入身份验证器动态码或一次性恢复码。`);
    const btn = $("authSubmitBtn");
    if (btn) { btn.disabled = false; btn.classList.remove("is-busy"); btn.removeAttribute("aria-busy"); btn.textContent = "验证并进入"; }
    // Do not leave the already-verified password sitting in the hidden form.
    if ($("authPassword")) $("authPassword").value = "";
    if ($("authConfirm")) $("authConfirm").value = "";
    if (codeInput) {
      codeInput.value = ""; codeInput.required = true; codeInput.classList.remove("is-invalid"); codeInput.removeAttribute("aria-invalid");
    }
    setAuthGateMessage("notice", "验证码每 30 秒刷新，每个验证码只能使用一次；丢失验证器时可使用一次性恢复码。");
    window.setTimeout(() => { try { codeInput?.focus?.({ preventScroll: true }); } catch (_) { codeInput?.focus?.(); } }, 60);
  }
  async function submitAuth2fa() {
    const input = $("authTotpCode");
    const code = String(input?.value || "").trim();
    if (!code) {
      if (input) { input.classList.add("is-invalid"); input.setAttribute("aria-invalid", "true"); input.focus(); }
      setAuthGateMessage("error", "请输入 6 位两步验证码或一次性恢复码。");
      return;
    }
    AUTH_PENDING = true;
    const btn = $("authSubmitBtn");
    if (btn) { btn.disabled = true; btn.classList.add("is-busy"); btn.textContent = "正在验证…"; btn.setAttribute("aria-busy", "true"); }
    try {
      const res = await fetch(apiUrl("/api/auth/login/2fa"), {
        method: "POST", cache: "no-store", headers: authPublicHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ challenge: AUTH_2FA_CHALLENGE, code, device_id: getDeviceId() }),
      });
      let body = null; try { body = await res.json(); } catch (_) { /* ignore */ }
      if (!res.ok) {
        const msg = safeApiMessage(body, res.status);
        if (res.status === 401 && /过期|重新登录|次数过多/.test(msg)) {
          setAuthMode("login");
          setAuthGateMessage("error", msg);
          $("authUsername")?.focus?.();
          return;
        }
        if (res.status === 401 && isAccessTokenError(body)) {
          setAuthGateMessage("error", `${msg} 请点击下方“服务器连接（高级）”填写访问口令后重试。`);
          return;
        }
        setAuthGateMessage("error", msg);
        if (input) { input.value = ""; input.classList.add("is-invalid"); input.setAttribute("aria-invalid", "true"); input.focus(); }
        return;
      }
      if (!body?.token || !body?.user) { setAuthGateMessage("error", "服务器响应异常：未返回会话信息，请稍后重试。"); return; }
      AUTH_2FA_CHALLENGE = "";
      storeAuthSession(body);
      if (btn) btn.textContent = "验证成功，正在进入…";
      AUTH_PENDING = false;
      await bootAuth();
    } catch (error) {
      const msg = String(error?.message || error || "");
      if (isNetworkFailureMessage(msg)) setAuthGateMessage("error", "无法连接服务器。请检查网络后重试；当前两步验证步骤仍然有效。");
      else setAuthGateMessage("error", `请求失败：${msg}`);
    } finally {
      AUTH_PENDING = false;
      if (btn && AUTH_2FA_CHALLENGE) { btn.disabled = false; btn.classList.remove("is-busy"); btn.removeAttribute("aria-busy"); btn.textContent = "验证并进入"; }
    }
  }
  async function submitAuthForm(event) {
    event?.preventDefault?.();
    if (AUTH_PENDING) return;
    if (AUTH_2FA_CHALLENGE) { await submitAuth2fa(); return; }
    clearAuthFieldErrors();
    setAuthGateMessage("none", "");
    const mode = AUTH_MODE;
    const allowReg = registrationOpen();
    if (mode === "register" && !allowReg) { setAuthMode("login"); setAuthGateMessage("error", registrationClosedMessage()); return; }
    const displayName = $("authDisplayName")?.value.trim() || "";
    const username = $("authUsername")?.value.trim() || "";
    const password = $("authPassword")?.value || "";
    const confirm = $("authConfirm")?.value || "";
    if (!username) { authFieldFail($("authUsername"), "请输入用户名。"); return; }
    if (mode !== "login" && !/^[A-Za-z0-9_.\-\u4e00-\u9fff]{2,32}$/.test(username)) { authFieldFail($("authUsername"), "用户名需为 2–32 位，仅支持中英文、数字、下划线、短横线和点。"); return; }
    if (!password) { authFieldFail($("authPassword"), "请输入密码。"); return; }
    if (mode !== "login") {
      if (password.length < 8) { authFieldFail($("authPassword"), "密码至少需要 8 位。"); return; }
      if (password.length > 72) { authFieldFail($("authPassword"), "密码不能超过 72 位。"); return; }
      if (password.toLowerCase() === username.toLowerCase()) { authFieldFail($("authPassword"), "密码不能与用户名相同。"); return; }
      if (!confirm) { authFieldFail($("authConfirm"), "请再次输入密码进行确认。"); return; }
      if (password !== confirm) { authFieldFail($("authConfirm"), "两次输入的密码不一致，请重新确认。"); return; }
    }
    AUTH_PENDING = true;
    const copy = AUTH_COPY[mode];
    const btn = $("authSubmitBtn");
    if (btn) { btn.disabled = true; btn.classList.add("is-busy"); btn.textContent = copy.pending; btn.setAttribute("aria-busy", "true"); }
    try {
      const path = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const payload = mode === "login" ? { username, password, device_id: getDeviceId() } : { username, password, device_id: getDeviceId(), ...(displayName ? { display_name: displayName } : {}) };
      const res = await fetch(apiUrl(path), { method: "POST", cache: "no-store", headers: authPublicHeaders({ "Content-Type": "application/json" }), body: JSON.stringify(payload) });
      let body = null; try { body = await res.json(); } catch (_) { /* ignore */ }
      if (!res.ok) {
        const msg = safeApiMessage(body, res.status);
        if (res.status === 401 && isAccessTokenError(body)) {
          setAuthGateMessage("error", `${msg} 请点击下方“服务器连接（高级）”，填写电脑端显示的访问口令后重试。`);
        } else if (res.status === 401 && mode === "login") {
          authFieldFail($("authPassword"), msg);
        } else if (res.status === 409 && mode !== "login" && /已被使用/.test(msg)) {
          authFieldFail($("authUsername"), msg);
        } else {
          setAuthGateMessage("error", msg);
        }
        return;
      }
      if (mode === "login" && body?.requires_totp && body?.challenge) {
        showAuth2faStep(body);
        return;
      }
      if (!body?.token || !body?.user) { setAuthGateMessage("error", "服务器响应异常：未返回会话信息，请稍后重试。"); return; }
      storeAuthSession(body);
      if (btn) btn.textContent = mode === "login" ? "登录成功，正在进入…" : (mode === "setup" ? "管理员已创建，正在进入…" : "注册成功，正在进入…");
      // V3.9: boot in place instead of a full page reload; avoids re-fetching the whole shell/assets
      // over a slow mobile tunnel after every login. bootAuth() shows the loading overlay and hides it.
      AUTH_PENDING = false;
      await bootAuth();
      return;
    } catch (error) {
      const msg = String(error?.message || error || "");
      if (isNetworkFailureMessage(msg)) {
        setAuthGateMessage("error", "无法连接服务器。请检查手机/电脑网络、确认电脑端已开机联网后重试；已内置固定地址时会自动连接，无需填写服务器或访问口令。");
      } else {
        setAuthGateMessage("error", `请求失败：${msg}`);
      }
    } finally {
      AUTH_PENDING = false;
      if (btn) { btn.disabled = false; btn.classList.remove("is-busy"); btn.removeAttribute("aria-busy"); if (AUTH_MODE === mode && !AUTH_2FA_CHALLENGE) btn.textContent = copy.submit; }
    }
  }
  function bindAuthEvents() {
    $("authForm")?.addEventListener("submit", submitAuthForm);
    $("authForm")?.addEventListener("input", (event) => {
      const field = event.target.closest?.(".auth-field");
      if (field) field.classList.remove("is-invalid");
      event.target.removeAttribute?.("aria-invalid");
      const err = $("authGateError"); if (err && !err.hidden) { err.hidden = true; err.textContent = ""; }
    });
    $("authServerBtn")?.addEventListener("click", () => { openServerDialog().catch(() => {}); });
    $("authModeTabs")?.addEventListener("click", (event) => { const b = event.target.closest("[data-auth-mode]"); if (b) setAuthMode(b.dataset.authMode); });
    $("authModeTabs")?.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      if (!$("authModeTabs") || $("authModeTabs").hidden) return;
      event.preventDefault();
      if (AUTH_MODE === "login") { setAuthMode("register"); $("authTabRegister")?.focus(); }
      else { setAuthMode("login"); $("authTabLogin")?.focus(); }
    });
    $("authToggleRow")?.addEventListener("click", (event) => { const b = event.target.closest("[data-auth-mode]"); if (b) setAuthMode(b.dataset.authMode); });
    // Keep keyboard focus inside the fixed auth gate while it is open.
    $("authGate")?.addEventListener("keydown", (event) => {
      if (event.key !== "Tab") return;
      const gate = $("authGate"); if (!gate || gate.hidden) return;
      const items = $$('button:not([disabled]), input:not([disabled]), a[href]', gate).filter((el) => el.getClientRects().length > 0 && !el.closest("[hidden]"));
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    });
    $("passwordForm")?.addEventListener("submit", submitPasswordChange);
    $("sessionsRefreshBtn")?.addEventListener("click", () => { loadSessionsList({ force: true }); });
    $("logoutBtn")?.addEventListener("click", logoutCurrent);
    $("authTotpBack")?.addEventListener("click", () => {
      setAuthMode("login");
      setAuthGateMessage("none", "");
      window.setTimeout(() => { try { $("authUsername")?.focus?.(); } catch (_) { /* ignore */ } }, 50);
    });
    $("totpSetupOpenBtn")?.addEventListener("click", openTotpSetupFlow);
    $("totpSetupCancelBtn")?.addEventListener("click", cancelTotpFlow);
    $("totpScanCancelBtn")?.addEventListener("click", cancelTotpFlow);
    $("totpGenerateBtn")?.addEventListener("click", generateTotpSetup);
    $("totpEnableBtn")?.addEventListener("click", enableTotp);
    $("totpRecoveryDoneBtn")?.addEventListener("click", finishTotpEnable);
    $("totpCopySecretBtn")?.addEventListener("click", copyTotpSecret);
    $("totpCopyRecoveryBtn")?.addEventListener("click", copyTotpRecoveryCodes);
    $("totpDisableOpenBtn")?.addEventListener("click", openTotpDisableFlow);
    $("totpDisableCancelBtn")?.addEventListener("click", cancelTotpFlow);
    $("totpDisableConfirmBtn")?.addEventListener("click", disableTotp);
    $("checkUpdateBtn")?.addEventListener("click", () => { checkForAppUpdate({ auto: false }); });
    $("installUpdateBtn")?.addEventListener("click", () => { installReadyUpdate(); });
    $("updateDialogInstallBtn")?.addEventListener("click", () => { installReadyUpdate(); });
    $("updateLaterBtn")?.addEventListener("click", () => { dismissUpdatePrompt(); });
    $("updateDialog")?.addEventListener("close", () => {
      if (UPDATE_STATE.downloaded) UPDATE_STATE.dismissedCode = Number(UPDATE_STATE.downloaded.versionCode) || 0;
    });
    // V3.7 cross-tab sync (main app ↔ /admin): any auth/server credential change in another tab -> clean reboot.
    window.addEventListener("storage", (event) => {
      if (AUTH_BOOTING) return;
      const keys = ["quantdesk_session_token", "quantdesk_user", "quantdesk_api_base", "quantdesk_access_token"];
      if (event.key === null || keys.includes(event.key)) window.location.reload();
    });
    window.addEventListener("focus", () => revalidateSession("focus"));
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        revalidateSession("visible");
        maybePromptUpdateReady();
        if (nativeUpdaterAvailable() && (!UPDATE_STATE.lastCheckedAt || Date.now() - UPDATE_STATE.lastCheckedAt > 6 * 60 * 60 * 1000)) {
          checkForAppUpdate({ auto: true });
        }
      }
    });
    window.addEventListener("pageshow", (event) => { if (event.persisted) revalidateSession("pageshow"); });
    window.addEventListener("online", () => applyRoleUi());
    window.addEventListener("offline", () => applyRoleUi());
  }
  function isNetworkFailureMessage(msg) {
    return /Failed to fetch|NetworkError|Load failed|fetch failed|timed out|timeout/i.test(String(msg || ""));
  }
  function showAppWarning(message) {
    const wb = $("warningBanner"); if (!wb) return;
    wb.textContent = message; wb.hidden = false;
  }
  // V3.9.1: connection problems are shown inline on the login gate / app banner. The server
  // connection dialog is an explicit "advanced" action only and is never opened automatically.
  function showAuthConnectionError(prefix = "无法连接服务器") {
    const target = API_BASE || "本机服务";
    showAuthGate("login", { error: `${prefix}（${target}）。请检查网络并确认电脑端 QuantDesk 已开机联网，然后再次点击“登录”重试。已内置固定地址时会自动连接，无需填写服务器或访问口令。` });
  }
  function showAccessTokenRequired(message) {
    showAuthGate("login", { error: `${message} 当前电脑端启用了访问口令：请点击下方“服务器连接（高级）”填写后再登录；固定域名默认部署无需访问口令。` });
  }
  async function fetchAuthMeRaw() {
    const res = await fetch(apiUrl("/api/auth/me"), { cache: "no-store", headers: authHeaders() });
    let body = null; try { body = await res.json(); } catch (_) { /* ignore */ }
    return { res, body };
  }
  async function bootAuth() {
    AUTH_BOOTING = true;
    APP_DATA_READY = false;
    showLoading("正在验证账号与会话…", "安全连接 · 账号会话 · 本地优先进入你的研究终端");
    if (isNativeShell() && !API_BASE) {
      // Defensive fallback; app initialization already defaults the APK to DEFAULT_REMOTE_BASE.
      API_BASE = DEFAULT_REMOTE_BASE;
      try { window.localStorage.setItem("quantdesk_api_base", API_BASE); } catch (_) { /* ignore */ }
    }
    // V3.9: issue /api/auth/me in parallel with /api/auth/status to save a full tunnel round-trip.
    const mePromise = SESSION_TOKEN ? fetchAuthMeRaw().catch((err) => ({ __error: err })) : null;
    let status = null;
    try {
      const res = await fetch(apiUrl("/api/auth/status"), { cache: "no-store", headers: authPublicHeaders() });
      let body = null; try { body = await res.json(); } catch (_) { /* ignore */ }
      if (!res.ok) {
        hideLoading();
        AUTH_BOOTING = false;
        if (res.status === 401 && isAccessTokenError(body)) {
          showAccessTokenRequired(safeApiMessage(body, 401));
          return;
        }
        throw Object.assign(new Error(safeApiMessage(body, res.status)), { status: res.status, body: body || null });
      }
      status = body || {};
    } catch (error) {
      hideLoading();
      AUTH_BOOTING = false;
      const msg = String(error?.message || error || "");
      if (isNetworkFailureMessage(msg)) {
        // V3.9.1: no automatic server/token popup. Stay on the login gate with an actionable note;
        // tapping 登录 retries the fixed endpoint. The advanced dialog is always user-opened.
        showAuthConnectionError();
        return;
      }
      showAuthGate("login", { error: `终端初始化失败：${msg}。请稍后重试；若持续失败，请检查电脑端服务状态。` });
      return;
    }
    AUTH_STATUS = status || {};
    if (AUTH_STATUS.needs_setup) { showAuthGate("setup"); return; }
    if (!SESSION_TOKEN) { clearAuthSession(); showAuthGate("login"); return; }
    let me = null;
    try { me = await mePromise; if (me && me.__error) throw me.__error; }
    catch (error) {
      hideLoading();
      AUTH_BOOTING = false;
      const msg = String(error?.message || error || "");
      if (isNetworkFailureMessage(msg)) {
        showAuthConnectionError();
        return;
      }
      showAuthGate("login", { error: `终端初始化失败：${msg}。请稍后重试。` });
      return;
    }
    const { res: meRes, body: meBody } = me;
    if (!meRes.ok || !meBody?.user) {
      hideLoading();
      AUTH_BOOTING = false;
      if (meRes.status === 401 && isAccessTokenError(meBody)) {
        showAccessTokenRequired(safeApiMessage(meBody, 401));
        return;
      }
      if (meRes.status === 401 || !meBody?.user) {
        // Expired / revoked session stored in localStorage: clear it and show the login gate (never a broken app).
        clearAuthSession(); resetClientStateForAuth();
        showAuthGate("login", { notice: "登录已过期，请重新登录" });
        toast("登录已过期，请重新登录", "info", 4200);
        return;
      }
      showAuthGate("login", { error: `终端初始化失败：${safeApiMessage(meBody, meRes.status)}。请稍后重试。` });
      return;
    }
    if (meBody.limits) {
      AUTH_LIMITS = {
        max_users: Number(meBody.limits.max_users || AUTH_STATUS?.max_users || 0) || 0,
        max_sessions_per_user: Number(meBody.limits.max_sessions_per_user || AUTH_STATUS?.max_sessions_per_user || 0) || 0,
      };
    }
    AUTH_ACTIVE_SESSIONS = Number.isFinite(Number(meBody.active_sessions)) ? Number(meBody.active_sessions) : null;
    if (typeof meBody.totp_enabled === "boolean") AUTH_TOTP_ENABLED = meBody.totp_enabled;
    CURRENT_USER = meBody.user;
    try { window.localStorage.setItem(USER_KEY, JSON.stringify(CURRENT_USER)); } catch (_) { /* ignore */ }
    try {
      await bootApp();
    } catch (error) {
      hideLoading();
      AUTH_BOOTING = false;
      if (error?.status === 401) {
        if (error.code === "login_required") {
          clearAuthSession(); resetClientStateForAuth();
          showAuthGate("login", { notice: "登录已过期，请重新登录" });
          toast("登录已过期，请重新登录", "info", 4200);
          return;
        }
        if (isAccessTokenError(error.body)) {
          showAccessTokenRequired(safeApiMessage(error.body, 401));
          return;
        }
      }
      const msg = String(error?.message || error || "");
      if (APP_DATA_READY) {
        // The user already completed login and the terminal is painted (possibly from the local
        // cache). Keep the app usable and surface the outage as a banner instead of a modal.
        showAppWarning(`暂时无法获取最新行情（${msg}）。当前显示上次缓存，请检查网络后刷新重试。`);
        return;
      }
      if (isNetworkFailureMessage(msg)) {
        showAuthConnectionError("暂时无法获取行情数据");
        return;
      }
      showAuthGate("login", { error: `终端初始化失败：${msg}。请稍后重试。` });
    }
    if (CURRENT_USER && APP_DATA_READY) maybePromptUpdateReady();
  }
  async function loadInitialData() {
    const admin = isAdmin();
    const cacheKey = marketCacheKey();
    let cached = null;
    try { cached = await marketCacheGet(cacheKey); } catch (_) { cached = null; }
    const cachedOk = Boolean(cached && cached.data && cached.data.meta && cached.data.meta.fetched_at && (Date.now() - Number(cached.ts || 0)) < 3 * 86400 * 1000);
    if (cachedOk) {
      // Instant paint from last session (light payload only; stripped of AI/universe data).
      S.data = cached.data;
      try {
        const cu = await universeCacheGet();
        if (cu?.payload?.rows?.length && (Date.now() - Number(cu.ts || 0)) < 3 * 86400 * 1000) applyUniversePayload(cu.payload);
      } catch (_) { /* best effort */ }
      S.accounts = []; S.brokers = []; S.qmtRuntime = null; S.dbMeta = null; S.auditChain = null; S.auditLogs = [];
      S.selectedAccountId = null; S.execMode = "conditional";
      renderAll(); hideLoading(); APP_DATA_READY = true;
    } else {
      showLoading("正在接入沪深A股与场内基金行情…", "沪深A股快照 + 场内基金列表 → 六因子初筛 → 订单流/大单成本获利/热力/情绪深研 → 基金独立模型");
    }
    let market;
    if (admin) {
      // Admins keep the full V3.5 boot: market + real broker accounts in parallel.
      const [m, accountPayload] = await Promise.all([api("/api/market?lite=1"), api("/api/accounts")]);
      market = m;
      S.accounts = accountPayload.accounts || []; S.brokers = accountPayload.brokers || []; S.qmtRuntime = accountPayload.qmt_runtime || S.brokers.find((b) => b.id === "qmt_real")?.runtime || null; S.dbMeta = accountPayload.db || null; S.auditChain = accountPayload.audit_chain || null;
      let remembered = null; try { remembered = window.localStorage.getItem("quantdesk_account"); } catch (_) { /* ignore */ }
      S.selectedAccountId = S.accounts.some((a) => a.id === remembered) ? remembered : (S.accounts[0]?.id || null);
      let savedMode = null; try { savedMode = window.localStorage.getItem("quantdesk_exec_mode"); } catch (_) { /* ignore */ }
      S.execMode = savedMode === "accounts" ? "accounts" : "conditional";
    } else {
      // Regular members: NEVER call admin-only endpoints here (/api/accounts, /api/audit, /api/conditional).
      market = await api("/api/market?lite=1");
      S.accounts = []; S.brokers = []; S.qmtRuntime = null; S.dbMeta = null; S.auditChain = null; S.auditLogs = [];
      S.selectedAccountId = null; S.execMode = "conditional";
    }
    const previousUniverse = S.data?.universe || [];
    S.data = market;
    if (previousUniverse.length) {
      S.data.universe = previousUniverse;
      S.data.meta = { ...(S.data.meta || {}), universe_omitted: false, universe_as_of: S.universeFetchedAt || "" };
    }
    marketCachePut(cacheKey, market);
    // V3.9.6: first paint no longer waits for AI history. /api/ai/conversations and
    // /api/ai/conversation are loaded lazily when the AI view is opened (see switchView).
    renderAll();
    renderExecMode();
    hideLoading();
    APP_DATA_READY = true;
    AUTH_BOOTING = false;
    // V3.9.6: first paint uses the lite snapshot; the compact universe (≈1.6MB JSON) is fetched
    // separately in the background, so select/screener no longer wait for a 6.5MB full payload.
    loadUniverse();
    window.setTimeout(pollMarket, 2500);
    // V3.9.6: load the honest forward check after first paint so it never delays the market view.
    window.setTimeout(() => { if (!S.signalReviewLoaded && !S.signalReviewBusy) loadSignalReview(); }, 1100);
    window.setTimeout(scheduleSelectPrewarm, 1600);
    if (admin) {
      // Audit/conditional data are not needed for first paint or for the startup view switch.
      loadAudit().catch(() => {});
      if (S.execMode === "conditional") loadConditional().catch(() => {});
    }
    if (!isNativeShell() && "serviceWorker" in navigator) {
      try {
        // V3.9.6: root-scoped SW (was /assets/sw.js with scope /assets/ so navigations were
        // never controlled). Remove the legacy scope first to avoid stale /assets caches.
        navigator.serviceWorker.getRegistrations().then((regs) => {
          for (const reg of regs || []) {
            try { if (reg.scope && new URL(reg.scope).pathname === "/assets/") reg.unregister(); } catch (_) { /* ignore */ }
          }
        }).catch(() => {});
        navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
      } catch (_) { /* PWA optional */ }
    }
  }
  async function bootApp() {
    applyRoleUi();
    hideAuthGate();
    try { await loadInitialData(); }
    finally { AUTH_BOOTING = false; }
    applyStartupView();
  }
  function resolveStartupView() {
    const pref = UI_PREFS.startView;
    if (pref === "last") return UI_VIEW_IDS.includes(UI_PREFS.lastView) ? UI_PREFS.lastView : "terminal";
    return UI_VIEW_IDS.includes(pref) ? pref : "terminal";
  }
  function applyStartupView() {
    if (STARTUP_VIEW_APPLIED) return;
    STARTUP_VIEW_APPLIED = true;
    const target = resolveStartupView();
    if (target !== S.view && VIEW_META[target]) switchView(target, { source: "boot" });
    else {
      if (target === "profile") renderProfileView();
      updateSwipeBoundaryUi();
    }
  }

  // ---------------- V3.9.2 Android in-app updater ----------------
  function nativeUpdaterAvailable() {
    return Boolean(isNativeShell() && window.Capacitor && typeof window.Capacitor.nativePromise === "function");
  }
  function updaterCall(method, payload = {}) {
    return window.Capacitor.nativePromise("AppUpdater", method, payload);
  }
  function updaterBytes(n) {
    const v = Number(n) || 0;
    if (v >= 1024 * 1024) return `${(v / 1024 / 1024).toFixed(2)} MB`;
    if (v >= 1024) return `${Math.round(v / 1024)} KB`;
    return `${v} B`;
  }
  function renderUpdaterUi() {
    const badge = $("updaterBadge"), status = $("updaterStatus"), cur = $("updaterCurrent"), latestEl = $("updaterLatest");
    if (!badge || !status) return;
    const supported = UPDATE_STATE.supported || nativeUpdaterAvailable();
    const info = UPDATE_STATE.info || { versionName: APP_VERSION, versionCode: APP_VERSION_CODE };
    const latest = UPDATE_STATE.latest;
    const downloaded = UPDATE_STATE.downloaded;
    if (cur) cur.textContent = `v${info.versionName || APP_VERSION} (${info.versionCode || APP_VERSION_CODE})`;
    if (latestEl) latestEl.textContent = latest ? `v${latest.version} (${latest.versionCode})` : "—";
    const notesEl = $("updaterNotes");
    if (notesEl) {
      const notes = latest?.notes || "";
      notesEl.hidden = !notes;
      notesEl.textContent = notes;
    }
    const progressWrap = $("updaterProgressWrap"), bar = $("updaterProgressBar"), progressText = $("updaterProgressText");
    const pct = Math.max(0, Math.min(100, Number(UPDATE_STATE.progress) || 0));
    const showProgress = supported && UPDATE_STATE.downloading;
    if (progressWrap) progressWrap.hidden = !showProgress;
    if (showProgress) {
      if (bar) bar.style.width = `${pct}%`;
      if (progressText) progressText.textContent = pct > 0 ? `正在后台下载并校验 ${pct}%` : "正在准备下载更新包…";
    }
    const checkBtn = $("checkUpdateBtn"), installBtn = $("installUpdateBtn");
    if (checkBtn) {
      checkBtn.hidden = !supported;
      checkBtn.disabled = Boolean(UPDATE_STATE.checking || UPDATE_STATE.downloading);
      checkBtn.textContent = UPDATE_STATE.checking ? "检查中…" : "检查更新";
    }
    if (installBtn) installBtn.hidden = !(supported && downloaded && !UPDATE_STATE.downloading);
    let badgeText = "等待检查", badgeCls = "", text = "启动时自动检查；发现新版本后自动后台下载并校验，完成后提示一次系统安装。";
    const migration = Boolean(UPDATE_STATE.migrationRequired && latest && Number(latest.versionCode) > Number(info.versionCode));
    if (!supported) {
      badgeText = "仅 App 可用"; badgeCls = "";
      text = "应用内自动更新仅在 Android App 中可用；浏览器端会自动使用服务器最新前端。";
    } else if (UPDATE_STATE.downloading) {
      badgeText = `下载中 ${pct}%`; badgeCls = " is-busy";
      text = "正在后台下载并校验更新包；可以继续使用终端，完成后会提示安装。";
    } else if (downloaded) {
      badgeText = "待安装"; badgeCls = " is-new";
      text = `v${downloaded.version} 已下载并通过 SHA-256 校验。点击“立即安装”打开 Android 系统安装确认。`;
    } else if (UPDATE_STATE.checking) {
      badgeText = "检查中…"; badgeCls = " is-busy";
      text = "正在检查服务器上的最新版本…";
    } else if (UPDATE_STATE.error) {
      badgeText = "检查失败"; badgeCls = " is-error";
      text = `更新检查/下载失败：${UPDATE_STATE.error}。可点击“检查更新”重试。`;
    } else if (UPDATE_STATE.available && latest) {
      badgeText = "发现新版本"; badgeCls = " is-new";
      text = `发现 v${latest.version}，准备在后台下载…`;
    } else if (migration && latest) {
      badgeText = "需手动安装"; badgeCls = " is-warn";
      text = UPDATE_STATE.migrationMessage || `v${latest.version} 起改用正式 release 签名，旧版无法覆盖安装。请卸载旧版后安装新版 APK；服务端账号与数据不受影响，登录一次即可继续使用。`;
    } else if (latest) {
      badgeText = "已是最新"; badgeCls = " is-ok";
      text = `当前已是最新版本（v${latest.version}）。`;
    } else if (UPDATE_STATE.lastCheckedAt) {
      badgeText = "已是最新"; badgeCls = " is-ok";
      text = "当前已是最新版本（服务器尚未发布新的 APK）。";
    }
    badge.textContent = badgeText;
    badge.className = "update-badge" + badgeCls;
    status.textContent = text;
  }
  async function initUpdater() {
    if (!nativeUpdaterAvailable()) { UPDATE_STATE.supported = false; renderUpdaterUi(); return; }
    UPDATE_STATE.supported = true;
    try {
      const info = await updaterCall("getInfo", {});
      UPDATE_STATE.info = {
        versionCode: Number(info?.versionCode) || APP_VERSION_CODE,
        versionName: String(info?.versionName || APP_VERSION),
      };
    } catch (_) {
      UPDATE_STATE.info = { versionCode: APP_VERSION_CODE, versionName: APP_VERSION };
    }
    if (!UPDATE_STATE.listenerAttached && typeof window.Capacitor.addListener === "function") {
      try {
        window.Capacitor.addListener("AppUpdater", "downloadProgress", (ev) => {
          const pct = Number(ev?.percent);
          const code = Number(ev?.versionCode || UPDATE_STATE.latest?.versionCode || 0);
          if (UPDATE_STATE.latest && code && code !== Number(UPDATE_STATE.latest.versionCode)) return;
          if (Number.isFinite(pct)) {
            UPDATE_STATE.progress = Math.max(0, Math.min(100, Math.round(pct)));
            renderUpdaterUi();
          }
        });
        UPDATE_STATE.listenerAttached = true;
      } catch (_) { /* progress events are optional; the final result still resolves */ }
    }
    renderUpdaterUi();
    checkForAppUpdate({ auto: true });
    window.setInterval(() => { if (document.visibilityState !== "hidden") checkForAppUpdate({ auto: true }); }, 6 * 60 * 60 * 1000);
  }
  async function checkForAppUpdate({ auto = false } = {}) {
    if (!nativeUpdaterAvailable()) {
      if (!auto) toast("应用内自动更新仅在 Android App 中可用。", "info", 3600);
      return;
    }
    if (UPDATE_STATE.checking) return;
    if (UPDATE_STATE.downloading) {
      if (!auto) toast("更新包正在后台下载，请稍候。", "info", 3000);
      return;
    }
    UPDATE_STATE.checking = true;
    UPDATE_STATE.lastCheckedAt = Date.now();
    if (!auto) UPDATE_STATE.error = "";
    renderUpdaterUi();
    try {
      const info = UPDATE_STATE.info || { versionCode: APP_VERSION_CODE, versionName: APP_VERSION };
      const res = await fetch(apiUrl(`/api/app/update?platform=android&version_code=${encodeURIComponent(info.versionCode)}`), {
        cache: "no-store", headers: authPublicHeaders(),
      });
      let body = null; try { body = await res.json(); } catch (_) { /* ignore */ }
      if (!res.ok) throw new Error(safeApiMessage(body, res.status));
      const latest = body?.latest && Number(body.latest.versionCode) > 0 ? body.latest : null;
      UPDATE_STATE.latest = latest;
      UPDATE_STATE.migrationRequired = Boolean(body?.migration_required && latest && Number(latest.versionCode) > Number(info.versionCode));
      UPDATE_STATE.migrationMessage = String(body?.message || "");
      UPDATE_STATE.available = Boolean(!UPDATE_STATE.migrationRequired && body?.update_available && latest && Number(latest.versionCode) > Number(info.versionCode));
      UPDATE_STATE.error = "";
      if (UPDATE_STATE.available && latest) {
        startUpdateDownload().catch(() => {});
      } else {
        UPDATE_STATE.available = false;
        if (!auto) {
          if (UPDATE_STATE.migrationRequired) toast(UPDATE_STATE.migrationMessage || "此版本需要卸载旧版后手动安装正式签名版。", "info", 5600);
          else toast(latest ? "当前已是最新版本。" : "服务器尚未发布新的客户端更新。", "success", 3200);
        }
      }
    } catch (error) {
      UPDATE_STATE.error = String(error?.message || error || "检查更新失败");
      if (!auto) toast(`检查更新失败：${UPDATE_STATE.error}`, "error", 4400);
    } finally {
      UPDATE_STATE.checking = false;
      renderUpdaterUi();
    }
  }
  async function startUpdateDownload() {
    const latest = UPDATE_STATE.latest;
    if (!UPDATE_STATE.supported || !latest || !UPDATE_STATE.available) return;
    if (UPDATE_STATE.downloading || UPDATE_STATE.downloaded) return;
    const info = UPDATE_STATE.info || { versionCode: APP_VERSION_CODE };
    if (Number(latest.versionCode) <= Number(info.versionCode)) return;
    const sha = String(latest.sha256 || "").toLowerCase();
    if (!/^[0-9a-f]{64}$/.test(sha)) {
      UPDATE_STATE.error = "服务器更新清单缺少有效的 SHA-256 校验值";
      renderUpdaterUi();
      return;
    }
    let url;
    try {
      const base = API_BASE || location.origin;
      url = new URL(String(latest.downloadUrl || ""), base + "/").href;
      const target = new URL(url);
      if (!/^https?:$/.test(target.protocol) || target.origin !== new URL(base, location.href).origin) {
        throw new Error("更新下载地址与当前服务器不一致");
      }
    } catch (error) {
      UPDATE_STATE.error = String(error?.message || error || "更新下载地址无效");
      renderUpdaterUi();
      return;
    }
    UPDATE_STATE.downloading = true;
    UPDATE_STATE.progress = 0;
    UPDATE_STATE.downloaded = null;
    UPDATE_STATE.error = "";
    renderUpdaterUi();
    toast(`发现新版本 v${latest.version}，正在后台下载并校验…`, "info", 4200);
    try {
      const result = await updaterCall("download", {
        url,
        sha256: sha,
        size: Number(latest.size) || 0,
        versionCode: Number(latest.versionCode),
      });
      if (!result?.path) throw new Error("原生下载器未返回保存路径");
      UPDATE_STATE.downloaded = {
        path: String(result.path),
        bytes: Number(result.bytes) || 0,
        sha256: String(result.sha256 || sha).toLowerCase(),
        version: String(latest.version || ""),
        versionCode: Number(latest.versionCode),
      };
      UPDATE_STATE.progress = 100;
      UPDATE_STATE.downloading = false;
      renderUpdaterUi();
      toast(`新版本 v${latest.version} 已下载并校验，点击“立即安装”即可更新。`, "success", 5600);
      maybePromptUpdateReady();
    } catch (error) {
      UPDATE_STATE.downloading = false;
      UPDATE_STATE.error = String(error?.message || error || "下载更新失败");
      renderUpdaterUi();
      toast(`更新下载失败：${UPDATE_STATE.error}`, "error", 5600);
    }
  }
  function showUpdatePrompt(permissionNeeded = false) {
    const downloaded = UPDATE_STATE.downloaded;
    const dlg = $("updateDialog");
    if (!downloaded || !dlg) return;
    UPDATE_STATE.promptPermission = Boolean(permissionNeeded);
    const info = UPDATE_STATE.info || { versionName: APP_VERSION, versionCode: APP_VERSION_CODE };
    const latest = UPDATE_STATE.latest || {};
    $("updateDialogTitle").textContent = permissionNeeded ? "允许安装未知应用" : `发现新版本 v${downloaded.version}`;
    $("updateDialogText").textContent = permissionNeeded
      ? "已打开“安装未知应用”权限页。请允许 QuantDesk 安装应用，返回后再次点击下方按钮继续。"
      : "新版本已在后台下载并通过 SHA-256 校验。点击“立即安装”将打开 Android 系统安装确认；系统会校验签名并覆盖升级，保留账号与应用数据。";
    $("updateDialogNotes").textContent = latest.notes || "包含功能改进与安全更新。";
    $("updateDialogMeta").textContent = `当前 v${info.versionName} (${info.versionCode}) → 新版本 v${downloaded.version} (${downloaded.versionCode}) · 更新包 ${updaterBytes(downloaded.bytes)} · 首次安装需允许“安装未知应用”，之后只需确认系统安装提示。`;
    const installBtn = $("updateDialogInstallBtn");
    if (installBtn) { installBtn.disabled = false; installBtn.textContent = permissionNeeded ? "重新尝试安装" : "立即安装"; }
    if (!dlg.open) dlg.showModal();
  }
  function maybePromptUpdateReady() {
    if (!UPDATE_STATE.downloaded || !CURRENT_USER) return;
    const gate = $("authGate"); if (gate && !gate.hidden) return;
    const code = Number(UPDATE_STATE.downloaded.versionCode) || 0;
    if (UPDATE_STATE.dismissedCode && Number(UPDATE_STATE.dismissedCode) === code) return;
    const dlg = $("updateDialog"); if (dlg?.open) return;
    if ($$("dialog[open]").some((d) => d.id !== "updateDialog")) return;
    showUpdatePrompt(false);
  }
  async function installReadyUpdate() {
    const downloaded = UPDATE_STATE.downloaded;
    if (!downloaded) return;
    const btn = $("updateDialogInstallBtn");
    if (btn) { btn.disabled = true; btn.textContent = "正在打开系统安装器…"; }
    try {
      const res = await updaterCall("install", { path: downloaded.path });
      if (res?.needsPermission) {
        showUpdatePrompt(true);
        toast("已打开“安装未知应用”权限页；允许后返回并再次点击“重新尝试安装”。", "info", 6000);
        return;
      }
      if (!res?.started) throw new Error("系统未启动安装器");
      UPDATE_STATE.dismissedCode = Number(downloaded.versionCode) || 0;
      const dlg = $("updateDialog"); if (dlg?.open) dlg.close();
      toast("已打开 Android 系统安装器，请确认更新。", "success", 4400);
      renderUpdaterUi();
    } catch (error) {
      const msg = String(error?.message || error || "无法打开系统安装器");
      toast(`无法启动安装：${msg}`, "error", 5200);
      if ($("updateDialogMeta")) $("updateDialogMeta").textContent = `无法启动安装器：${msg}。请确认已允许“安装未知应用”后重试。`;
      if (btn) { btn.disabled = false; btn.textContent = "立即安装"; }
    }
  }
  function dismissUpdatePrompt() {
    if (UPDATE_STATE.downloaded) UPDATE_STATE.dismissedCode = Number(UPDATE_STATE.downloaded.versionCode) || 0;
    const dlg = $("updateDialog"); if (dlg?.open) dlg.close();
  }

  // ---------- account & security dialog ----------
  function openAdminConsole(options = {}) {
    if (!isAdmin() && !options.allowNonAdmin) { toast("需要管理员权限：请使用管理员账号登录管理后台。", "error", 4200); return; }
    const dlg = $("accountDialog"); if (dlg?.open) dlg.close();
    if (isNativeShell()) { window.location.href = "/admin.html"; return; }
    // V3.7: the admin console is always served by the SAME origin as this page. It reads the shared
    // same-origin localStorage (api_base / access_token / session_token), so no re-login is needed even
    // when API_BASE points at another origin (e.g. page 127.0.0.1:8791 → API http://localhost:8791).
    const url = "/admin";
    try { window.open(url, "_blank", "noopener"); } catch (_) { window.location.href = url; }
  }
  function openMobileProfile() {
    if (!CURRENT_USER) return;
    switchView("profile");
  }
  // ---------------- V3.9.4 experience preferences UI ----------------
  function renderUiPrefsUi() {
    $$("[data-pref-choice='motion']").forEach((btn) => {
      const on = btn.dataset.prefValue === UI_PREFS.motion;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.classList.toggle("active", on);
    });
    const swipe = $("prefSwipeNav"); if (swipe) swipe.checked = Boolean(UI_PREFS.swipeNav);
    const auto = $("prefAutoRefresh"); if (auto) auto.checked = Boolean(UI_PREFS.autoRefresh);
    const start = $("prefStartView"); if (start) start.value = UI_PREFS.startView;
    updateSwipeBoundaryUi();
  }
  let CACHE_HINT_SEQ = 0;
  async function refreshCacheHint(prefix = "") {
    const el = $("prefCacheHint"); if (!el) return;
    const seq = ++CACHE_HINT_SEQ;
    let usage = null;
    try {
      const est = await navigator.storage?.estimate?.();
      usage = Number.isFinite(Number(est?.usage)) ? Number(est.usage) : null;
    } catch (_) { usage = null; }
    if (seq !== CACHE_HINT_SEQ) return;
    if (usage !== null) {
      const text = usage >= 1048576 ? `${(usage / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(usage / 1024))} KB`;
      el.textContent = `${prefix ? prefix + " · " : ""}本机占用约 ${text}；清理不会退出登录`;
    } else if (prefix) {
      el.textContent = prefix;
    }
  }
  function setMotionPreference(value) {
    if (!UI_MOTION_VALUES.includes(value) || UI_PREFS.motion === value) return;
    saveUiPrefs({ motion: value });
    applyUiPrefsToDocument();
    if (value !== "soft") { resetSwipePreview(true); hideSwipeGuardHint(true); }
    renderUiPrefsUi();
    const hint = value === "soft" ? "轻柔过渡" : value === "lite" ? "去掉切页动画" : "关闭动效";
    toast(`界面动效已切换为“${UI_MOTION_LABELS[value]}”（${hint}）。`, "info", 2400);
  }
  function resetUiPrefs() {
    const wasAuto = UI_PREFS.autoRefresh;
    saveUiPrefs({ motion: "soft", swipeNav: true, startView: "last", autoRefresh: true, lastView: UI_PREFS.lastView });
    applyUiPrefsToDocument();
    resetSwipePreview(true);
    hideSwipeGuardHint(true);
    renderUiPrefsUi();
    if (!wasAuto) pollMarket();
    toast("已恢复默认界面偏好：动效柔和、横滑开启、启动页跟随上次、行情自动刷新开启。", "info", 3600);
  }
  async function clearLocalCaches(button) {
    if (button?.disabled) return;
    if (!window.confirm("清理本地行情缓存与离线资源？\n\n不会退出登录，也不会清除账号、策略参数或偏好设置。")) return;
    if (button) { button.disabled = true; button.textContent = "清理中…"; }
    let ok = true;
    try {
      const db = await idbOpenMarketCache();
      await new Promise((resolve) => {
        try {
          const tx = db.transaction("kv", "readwrite");
          tx.objectStore("kv").clear();
          tx.oncomplete = () => resolve();
          tx.onerror = () => resolve();
          tx.onabort = () => resolve();
        } catch (_) { resolve(); }
      });
      try { db.close(); } catch (_) { /* ignore */ }
    } catch (_) { ok = false; }
    try {
      if ("caches" in window) {
        const keys = await caches.keys();
        await Promise.all(keys.map((k) => caches.delete(k)));
      }
    } catch (_) { ok = false; }
    if (button) { button.disabled = false; button.textContent = "清理"; }
    await refreshCacheHint(ok ? "已清理本地缓存" : "部分缓存未能清理");
    toast(ok ? "本地行情缓存与离线资源已清理；登录状态与偏好设置已保留。" : "部分缓存未能清理，请稍后重试。", ok ? "success" : "error", 3600);
  }
  function renderProfileView() {
    applyRoleUi();
    loadProfileSummary();
    loadTotpStatus();
    renderUiPrefsUi();
    refreshCacheHint();
    renderUpdaterUi();
    maybePromptUpdateReady();
  }
  async function loadProfileSummary() {
    if (!CURRENT_USER) return;
    try {
      const res = await api("/api/auth/sessions");
      const sessions = (res.sessions || []).filter((x) => x && x.active !== false);
      AUTH_ACTIVE_SESSIONS = sessions.length;
      if (res.limit) AUTH_LIMITS.max_sessions_per_user = Number(res.limit) || AUTH_LIMITS.max_sessions_per_user;
      renderAuthLimits(sessions.length, res.limit);
    } catch (_) { renderAuthLimits(); }
  }
  // ---------------- V3.9.2 TOTP two-factor management (account dialog) ----------------
  function totpSetMessage(text, bad = false) {
    const msg = $("totpMsg"); if (!msg) return;
    msg.hidden = !text; msg.textContent = text || "";
    msg.className = "account-msg" + (text ? (bad ? " totp-msg-bad" : " totp-msg-ok") : "");
  }
  function resetTotpUi() {
    TOTP_SETUP_STATE = null; TOTP_RECOVERY_CACHE = [];
    ["totpSetupFlow", "totpDisableFlow"].forEach((id) => { const el = $(id); if (el) el.hidden = true; });
    const pwdStep = $("totpPasswordStep"), scanStep = $("totpScanStep"), recStep = $("totpRecoveryStep");
    if (pwdStep) pwdStep.hidden = false;
    if (scanStep) scanStep.hidden = true;
    if (recStep) recStep.hidden = true;
    ["totpSetupPassword", "totpEnableCode", "totpDisablePassword", "totpDisableCode"].forEach((id) => { const el = $(id); if (el) el.value = ""; });
    const qr = $("totpQrWrap"); if (qr) { qr.innerHTML = ""; qr.hidden = false; }
    const secret = $("totpSecretText"); if (secret) secret.textContent = "";
    const codes = $("totpRecoveryCodes"); if (codes) codes.innerHTML = "";
    totpSetMessage("");
  }
  function renderTotpStatus(data) {
    AUTH_TOTP_ENABLED = Boolean(data?.enabled);
    const st = $("accountTotpStatus");
    if (st) {
      st.textContent = data?.enabled ? "已开启" : (data?.pending ? "待验证" : "未开启");
      st.classList.toggle("is-on", Boolean(data?.enabled));
    }
    const enabledBox = $("accountTotpEnabledBox"), disabledBox = $("accountTotpDisabledBox");
    if (enabledBox) enabledBox.hidden = !data?.enabled;
    if (disabledBox) disabledBox.hidden = Boolean(data?.enabled);
    const count = $("accountTotpRecoveryCount"); if (count) count.textContent = String(Number(data?.recovery_codes_remaining || 0));
    applyRoleUi();
  }
  async function loadTotpStatus() {
    if (!CURRENT_USER) return;
    try {
      const res = await api("/api/auth/totp/status");
      renderTotpStatus(res);
    } catch (_) {
      const st = $("accountTotpStatus"); if (st) st.textContent = "读取失败";
    }
  }
  function openTotpSetupFlow() {
    if (!CURRENT_USER) return;
    resetTotpUi();
    const setup = $("totpSetupFlow"); if (setup) setup.hidden = false;
    const enabledBox = $("accountTotpEnabledBox"), disabledBox = $("accountTotpDisabledBox");
    if (enabledBox) enabledBox.hidden = true;
    if (disabledBox) disabledBox.hidden = true;
    const st = $("accountTotpStatus"); if (st) { st.textContent = "配置中…"; st.classList.remove("is-on"); }
    window.setTimeout(() => { try { $("totpSetupPassword")?.focus?.(); } catch (_) { /* ignore */ } }, 50);
  }
  function openTotpDisableFlow() {
    if (!CURRENT_USER) return;
    resetTotpUi();
    const flow = $("totpDisableFlow"); if (flow) flow.hidden = false;
    window.setTimeout(() => { try { $("totpDisablePassword")?.focus?.(); } catch (_) { /* ignore */ } }, 50);
  }
  function cancelTotpFlow() {
    resetTotpUi();
    loadTotpStatus();
  }
  async function generateTotpSetup() {
    const input = $("totpSetupPassword");
    const password = String(input?.value || "");
    if (!password) { totpSetMessage("请输入当前密码以确认身份。", true); input?.focus?.(); return; }
    const btn = $("totpGenerateBtn");
    if (btn) { btn.disabled = true; btn.classList.add("is-busy"); btn.textContent = "生成中…"; }
    totpSetMessage("正在生成绑定二维码…");
    try {
      const res = await api("/api/auth/totp/setup", { method: "POST", body: JSON.stringify({ password }) });
      TOTP_SETUP_STATE = { secret: res.secret || "", uri: res.otpauth_uri || "" };
      const qr = $("totpQrWrap");
      if (qr) { qr.innerHTML = res.qr_svg || ""; qr.hidden = !res.qr_svg; }
      const secret = $("totpSecretText"); if (secret) secret.textContent = res.secret || "";
      const pwdStep = $("totpPasswordStep"), scanStep = $("totpScanStep"), recStep = $("totpRecoveryStep");
      if (pwdStep) pwdStep.hidden = true;
      if (scanStep) scanStep.hidden = false;
      if (recStep) recStep.hidden = true;
      if (input) input.value = "";
      const st = $("accountTotpStatus"); if (st) st.textContent = "扫码并验证";
      totpSetMessage("二维码已生成。请用身份验证器扫码（或手动输入密钥），再填写 6 位验证码。");
      window.setTimeout(() => { try { $("totpEnableCode")?.focus?.(); } catch (_) { /* ignore */ } }, 60);
    } catch (error) {
      totpSetMessage(String(error?.message || error || "生成失败"), true);
      if (input && /密码/.test(String(error?.message || ""))) input.focus();
    } finally {
      if (btn) { btn.disabled = false; btn.classList.remove("is-busy"); btn.textContent = "生成绑定二维码"; }
    }
  }
  async function enableTotp() {
    const input = $("totpEnableCode");
    const code = String(input?.value || "").trim();
    if (!/^\d{6}$/.test(code)) { totpSetMessage("请输入验证器上的 6 位数字验证码。", true); input?.focus?.(); return; }
    const btn = $("totpEnableBtn");
    if (btn) { btn.disabled = true; btn.classList.add("is-busy"); btn.textContent = "验证中…"; }
    try {
      const res = await api("/api/auth/totp/enable", { method: "POST", body: JSON.stringify({ code }) });
      TOTP_RECOVERY_CACHE = Array.isArray(res.recovery_codes) ? res.recovery_codes : [];
      const box = $("totpRecoveryCodes");
      if (box) box.innerHTML = TOTP_RECOVERY_CACHE.map((c) => `<code>${esc(c)}</code>`).join("");
      const scanStep = $("totpScanStep"), recStep = $("totpRecoveryStep");
      if (scanStep) scanStep.hidden = true;
      if (recStep) recStep.hidden = false;
      const qr = $("totpQrWrap"); if (qr) qr.innerHTML = "";
      const secret = $("totpSecretText"); if (secret) secret.textContent = "";
      TOTP_SETUP_STATE = null;
      AUTH_TOTP_ENABLED = true;
      renderAuthLimits();
      const st = $("accountTotpStatus"); if (st) { st.textContent = "已开启"; st.classList.add("is-on"); }
      totpSetMessage("两步验证已开启。请立即保存以下恢复码；关闭窗口后将不会再次完整显示。");
      window.setTimeout(() => { try { $("totpCopyRecoveryBtn")?.focus?.(); } catch (_) { /* ignore */ } }, 80);
    } catch (error) {
      totpSetMessage(String(error?.message || error || "验证失败"), true);
      if (input) { input.value = ""; input.focus(); }
    } finally {
      if (btn) { btn.disabled = false; btn.classList.remove("is-busy"); btn.textContent = "验证并开启"; }
    }
  }
  function finishTotpEnable() {
    TOTP_RECOVERY_CACHE = [];
    resetTotpUi();
    loadTotpStatus();
    toast("两步验证已启用；新设备登录将需要动态验证码。", "success", 4200);
  }
  async function disableTotp() {
    const pwd = $("totpDisablePassword"), codeInput = $("totpDisableCode");
    const password = String(pwd?.value || ""), code = String(codeInput?.value || "").trim();
    if (!password) { totpSetMessage("请输入当前密码。", true); pwd?.focus?.(); return; }
    if (!code) { totpSetMessage("请输入 6 位动态码或一次性恢复码。", true); codeInput?.focus?.(); return; }
    if (!window.confirm("确定关闭两步验证吗？\n\n关闭后，新设备只需账号密码即可登录。")) return;
    const btn = $("totpDisableConfirmBtn");
    if (btn) { btn.disabled = true; btn.classList.add("is-busy"); btn.textContent = "关闭中…"; }
    try {
      await api("/api/auth/totp/disable", { method: "POST", body: JSON.stringify({ password, code }) });
      AUTH_TOTP_ENABLED = false;
      resetTotpUi();
      await loadTotpStatus();
      toast("两步验证已关闭。", "success", 3600);
    } catch (error) {
      totpSetMessage(String(error?.message || error || "关闭失败"), true);
      if (codeInput) { codeInput.value = ""; codeInput.focus(); }
    } finally {
      if (btn) { btn.disabled = false; btn.classList.remove("is-busy"); btn.textContent = "确认关闭两步验证"; }
    }
  }
  async function copyTotpSecret() {
    const secret = TOTP_SETUP_STATE?.secret || $("totpSecretText")?.textContent || "";
    if (!secret) return;
    const ok = await copyText(secret);
    toast(ok ? "已复制 TOTP 密钥。" : "复制失败，请手动选择密钥复制。", ok ? "success" : "error", 2800);
  }
  async function copyTotpRecoveryCodes() {
    if (!TOTP_RECOVERY_CACHE.length) { toast("恢复码已不在内存中，请重新生成/开启以获取新恢复码。", "info", 3600); return; }
    const ok = await copyText(TOTP_RECOVERY_CACHE.join("\n"));
    toast(ok ? "已复制 8 个一次性恢复码，请保存到安全位置。" : "复制失败，请手动抄写恢复码。", ok ? "success" : "error", 3600);
  }

  function openAccountDialog(options = {}) {
    if (!CURRENT_USER) return;
    applyRoleUi();
    const dlg = $("accountDialog"); if (!dlg) return;
    resetTotpUi();
    if (!dlg.open) dlg.showModal();
    const msg = $("passwordMsg"); if (msg) { msg.hidden = true; msg.textContent = ""; msg.className = "account-msg"; }
    const form = $("passwordForm"); if (form) { form.reset(); $$("#passwordForm input").forEach((i) => i.classList.remove("is-invalid")); }
    loadSessionsList({ force: true });
    loadTotpStatus();
    if (options.focusTotp) {
      window.setTimeout(() => { try { $("accountTotpSection")?.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } }, 220);
    }
  }
  function parseSessionDevice(ua) {
    const s = String(ua || "");
    let os = "未知设备", kind = "other";
    if (/iPhone|iPad|iPod/i.test(s)) { os = "iOS"; kind = "phone"; }
    else if (/Android/i.test(s)) { os = "Android"; kind = "phone"; }
    else if (/Windows/i.test(s)) { os = "Windows"; kind = "desktop"; }
    else if (/Mac OS X|Macintosh/i.test(s)) { os = "macOS"; kind = "desktop"; }
    else if (/Linux/i.test(s)) { os = "Linux"; kind = "desktop"; }
    let browser = "";
    if (/Capacitor|QuantDeskApp/i.test(s)) browser = "量策 App";
    else if (/Edg\//i.test(s)) browser = "Edge";
    else if (/OPR\//i.test(s)) browser = "Opera";
    else if (/Chrome\//i.test(s)) browser = "Chrome";
    else if (/Firefox\//i.test(s)) browser = "Firefox";
    else if (/Safari\//i.test(s)) browser = "Safari";
    else if (/Python|urllib|requests|curl|node|axios|Go-http/i.test(s)) { browser = "脚本 / API 客户端"; kind = "script"; }
    else if (!s) browser = "未知客户端";
    else browser = "浏览器";
    return { os, browser, kind, label: `${os} · ${browser}` };
  }
  function sessionDeviceIcon(kind) {
    if (kind === "phone") return `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="2.8" width="10" height="18.4" rx="2.2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M10.6 18.2h2.8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>`;
    if (kind === "script") return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m8.5 8-4 4 4 4m7-8 4 4-4 4M13.6 5.4l-3.2 13.2" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4.4" width="18" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M8.6 20h6.8M12 16.6V20" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>`;
  }
  function renderSessions(sessions) {
    const box = $("sessionsList"); if (!box) return;
    const list = (sessions || []).filter((x) => x && x.active !== false);
    if (!list.length) { box.innerHTML = `<div class="account-empty">当前没有有效的登录设备记录。</div>`; return; }
    const sorted = list.slice().sort((a, b) => Number(Boolean(b.current)) - Number(Boolean(a.current)) || String(b.last_seen_at || "").localeCompare(String(a.last_seen_at || "")));
    box.innerHTML = sorted.map((s) => {
      const dev = parseSessionDevice(s.user_agent);
      return `<div class="session-item ${s.current ? "current" : ""}" data-session-id="${esc(s.id)}">
        <span class="session-device-icon" aria-hidden="true">${sessionDeviceIcon(dev.kind)}</span>
        <div class="session-body">
          <div class="session-title">${esc(dev.label)}${s.current ? `<span class="session-current-badge">当前设备</span>` : ""}</div>
          <div class="session-meta">${s.ip ? `IP <b>${esc(s.ip)}</b> · ` : ""}最近活动 <b>${esc(fmtDateTime(s.last_seen_at))}</b> · 登录于 ${esc(fmtDateTime(s.created_at))} · 有效至 ${esc(fmtDateTime(s.expires_at))}</div>
        </div>
        ${s.current ? "" : `<button type="button" class="btn btn-danger btn-small session-revoke" data-revoke-session="${esc(s.id)}">退出该设备</button>`}
      </div>`;
    }).join("");
  }
  async function loadSessionsList(options = {}) {
    const box = $("sessionsList"); if (!box || !CURRENT_USER) return;
    if (S.sessionsLoading) return;
    S.sessionsLoading = true;
    if (options.force || !box.querySelector(".session-item")) box.innerHTML = `<div class="account-empty">正在读取登录设备…</div>`;
    try {
      const res = await api("/api/auth/sessions");
      const sessions = (res.sessions || []).filter((x) => x && x.active !== false);
      AUTH_ACTIVE_SESSIONS = sessions.length;
      if (res.limit) AUTH_LIMITS.max_sessions_per_user = Number(res.limit) || AUTH_LIMITS.max_sessions_per_user;
      renderSessions(sessions);
      renderAuthLimits(sessions.length, res.limit);
    } catch (error) {
      if (error?.status !== 401) box.innerHTML = `<div class="account-empty">登录设备读取失败：${esc(error.message)}<br><button type="button" class="btn btn-quiet btn-small" data-sessions-retry style="margin-top:8px">重试</button></div>`;
    } finally { S.sessionsLoading = false; }
  }
  async function revokeSession(sessionId, button) {
    if (!sessionId || S.sessionRevoking) return;
    if (!window.confirm("确定让该设备退出登录吗？\n\n该设备需要重新输入账号密码；不会影响当前设备。")) return;
    S.sessionRevoking = true;
    const oldText = button?.textContent || "退出该设备";
    if (button) { button.disabled = true; button.textContent = "正在退出…"; }
    try {
      const res = await api(`/api/auth/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
      const sessions = (res.sessions || []).filter((x) => x && x.active !== false);
      AUTH_ACTIVE_SESSIONS = sessions.length;
      renderSessions(sessions);
      renderAuthLimits(sessions.length);
      toast("已退出该设备。", "success", 3200);
    } catch (error) {
      if (error?.status !== 401) toast(`退出设备失败：${error.message}`, "error", 4800);
      if (button && button.isConnected) { button.disabled = false; button.textContent = oldText; }
    } finally { S.sessionRevoking = false; }
  }
  async function submitPasswordChange(event) {
    event?.preventDefault?.();
    if (!CURRENT_USER || S.passwordSaving) return;
    const form = $("passwordForm"), msg = $("passwordMsg"), btn = $("passwordSubmitBtn");
    if (!form) return;
    const current = form.elements.current_password.value;
    const next = form.elements.new_password.value;
    const confirm = form.elements.confirm_password.value;
    const show = (text, kind = "error") => { if (!msg) return; msg.hidden = false; msg.className = `account-msg ${kind}`; msg.textContent = text; };
    const mark = (name) => { const el = form.elements[name]; el?.classList.add("is-invalid"); try { el?.focus(); } catch (_) { /* ignore */ } };
    $$("#passwordForm input").forEach((i) => i.classList.remove("is-invalid"));
    if (!current) { mark("current_password"); show("请输入当前密码。"); return; }
    if (!next) { mark("new_password"); show("请输入新密码。"); return; }
    if (next.length < 8) { mark("new_password"); show("新密码至少需要 8 位。"); return; }
    if (next.length > 72) { mark("new_password"); show("新密码不能超过 72 位。"); return; }
    if (CURRENT_USER.username && next.toLowerCase() === String(CURRENT_USER.username).toLowerCase()) { mark("new_password"); show("新密码不能与用户名相同。"); return; }
    if (next === current) { mark("new_password"); show("新密码不能与当前密码相同。"); return; }
    if (!confirm) { mark("confirm_password"); show("请再次输入新密码进行确认。"); return; }
    if (next !== confirm) { mark("confirm_password"); show("两次输入的新密码不一致，请重新确认。"); return; }
    S.passwordSaving = true;
    if (btn) { btn.disabled = true; btn.textContent = "正在保存…"; }
    try {
      const res = await api("/api/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: current, new_password: next }) });
      form.reset();
      const extra = Number(res.revoked_other_sessions || 0);
      show(`${res.message || "密码已修改。"}${extra ? `（已撤销 ${extra} 个其他设备会话）` : ""}`, "success");
      toast("密码已修改。", "success", 3600);
      loadSessionsList({ force: true });
    } catch (error) {
      if (error?.status !== 401) {
        show(`修改失败：${error.message}`);
        if (/当前密码/.test(String(error.message))) mark("current_password");
        else if (/新密码|密码至少|密码不能|密码过于简单/.test(String(error.message))) mark("new_password");
      }
    } finally { S.passwordSaving = false; if (btn) { btn.disabled = false; btn.textContent = "保存新密码"; } }
  }
  async function logoutCurrent() {
    if (S.loggingOut) return;
    S.loggingOut = true;
    const btn = $("logoutBtn"); if (btn) { btn.disabled = true; btn.textContent = "正在退出…"; }
    try { if (SESSION_TOKEN) await api("/api/auth/logout", { method: "POST", body: "{}" }); }
    catch (_) { /* session may already be invalid; still clear locally and return to the login gate */ }
    clearAuthSession();
    resetClientStateForAuth();
    try { window.localStorage.removeItem("quantdesk_account"); } catch (_) { /* ignore */ }
    window.location.reload();
  }

  // ==========================================================================
  // V3.8 · Android hardware back hook (synchronous; called by native MainActivity)
  // Priority: open dialog -> expanded K-line -> stock drawer -> search dropdown
  //           -> 选股 sub-tab -> 交易: plan expand/result -> rules -> strategy detail -> sim detail/list
  //           -> paper: account detail/list -> conditional -> rules -> exit
  // No module-to-module back: at a top-level module the native shell backgrounds the app.
  // ==========================================================================
  function handleAndroidBack() {
    try {
      // 1) topmost open native <dialog> (last in DOM order = top of the modal stack)
      const openDialogs = $$("dialog[open]");
      if (openDialogs.length) {
        const d = openDialogs[openDialogs.length - 1];
        try {
          if (d.id === "conditionalDialog") S.pendingCondLegId = null;
          if (d.id === "fillDialog") S.confirmOrderId = null;
          d.close();
        } catch (_) { try { d.removeAttribute("open"); } catch (__) { /* ignore */ } }
        return "handled";
      }
      // Auth gate / first-run setup without a dialog: hand control back to the native shell.
      if ($("authGate") && !$("authGate").hidden) return "exit";
      // 2) full-screen K-line overlay sits on top of the drawer
      if (S.klineExpanded) { collapseKlineExpand(); return "handled"; }
      // 3) stock detail drawer
      if ($("stockDrawer")?.classList.contains("open")) { closeDrawer(); return "handled"; }
      // 4) global search dropdown
      const dd = $("searchDropdown");
      if (dd && !dd.hidden) { dd.hidden = true; $("globalSearch")?.blur(); return "handled"; }
      // 5) 选股模块：子标签非“全市场选股” → 回默认；默认子标签 → exit（一级模块之间不回退）
      if (S.view === "select") {
        if (S.selectTab !== "market") { setSelectTab("market"); return "handled"; }
        return "exit";
      }
      // 6) 交易模块：规则计划展开/生成结果 → 回列表；策略详情→列表；影子盘详情→列表；paper 子层逐级；
      //    任一非默认子标签最终回到默认“规则交易”；在“规则交易”默认态 → exit。
      if (S.view === "trade") {
        if (S.tradeTab === "rules") {
          if (S.rulePlanExpandedId) { S.rulePlanExpandedId = null; renderRulePlans(); return "handled"; }
          if (S.rulePlan) { clearRuleResult(); return "handled"; }
          return "exit";
        }
        if (S.tradeTab === "strategies") {
          if (S.labDetail || S.labDetailBusy || (S.labData && S.labSelectedId)) { closeLabDetailForBack(); return "handled"; }
          setTradeTab("rules"); return "handled";
        }
        if (S.tradeTab === "sim") {
          if (!S.simListOnly && S.simSelectedId) { S.simListOnly = true; renderLab(); const tabs = $("simAccountTabs"); if (tabs) { try { tabs.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } } return "handled"; }
          setTradeTab("rules"); return "handled";
        }
        if (S.tradeTab === "review") { setTradeTab("rules"); return "handled"; }
        if (S.tradeTab === "bridge") { setTradeTab("rules"); return "handled"; }
        if (S.tradeTab === "paper") {
          if (isAdmin() && S.execMode === "accounts") {
            if (S.accounts.length && !S.paperListOnly) {
              S.paperListOnly = true;
              renderAccounts(false);
              const layout = document.querySelector(".accounts-layout");
              if (layout) { try { layout.scrollIntoView({ behavior: "smooth", block: "start" }); } catch (_) { /* ignore */ } }
              return "handled";
            }
            setExecMode("conditional");
            return "handled";
          }
          setTradeTab("rules"); return "handled";
        }
        return "exit";
      }
      // 7) top-level module (决策 / AI策略) or closed "我的": exit.
      return "exit";
    } catch (_) {
      return "exit";
    }
  }
  window.__handleAndroidBack = handleAndroidBack;

  async function init() {
    bindEvents(); updateClock(); initNavGlider(); initSwipeGestures(); initPullToRefresh(); initCompactDetails(); renderUiPrefsUi();
    window.addEventListener("resize", () => {
      if (S.view !== "trade") return;
      if (S.tradeTab === "strategies" && S.labDetail?.id === S.labSelectedId) drawLabEquityChart("labEquityCanvas", S.labDetail.full?.equity || []);
      if (S.tradeTab === "sim" && S.simState?.equity?.length >= 2) drawLabEquityChart("simEquityCanvas", S.simState.equity);
    });
    await bootAuth();
    initUpdater();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
