/* QuantDesk V3 PWA app-shell cache. Market data and real broker APIs are NEVER served from cache. */
const CACHE = "quantdesk-shell-v3.8.0";
const SHELL = ["/", "/assets/style.css", "/assets/v3.css", "/assets/v4.css", "/assets/v5.css", "/assets/v6.css", "/assets/v7.css", "/assets/v8.css", "/assets/v9.css", "/assets/v10.css", "/assets/app.js", "/assets/admin.css", "/assets/admin.js", "/assets/manifest.webmanifest", "/assets/favicon.svg", "/assets/icon-192.png", "/assets/icon-512.png"];
self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()).catch(() => self.skipWaiting()));
});
self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  // Never cache API/market/AI/broker responses: always live, fail closed to network.
  if (url.pathname.startsWith("/api/")) return;
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match("/")));
    return;
  }
  // Network-first for app assets so UI/CSS/JS fixes are picked up immediately; cache is offline fallback only.
  event.respondWith(fetch(req).then((resp) => {
    if (resp && resp.ok && url.pathname.startsWith("/assets/")) { const copy = resp.clone(); caches.open(CACHE).then((cache) => cache.put(req, copy)); }
    return resp;
  }).catch(() => caches.match(req)));
});
