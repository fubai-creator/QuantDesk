/* QuantDesk V3 PWA app-shell cache. Market data and real broker APIs are NEVER served from cache. */
const CACHE = "quantdesk-shell-v3.9.5";
const SHELL = ["/", "/assets/style.css", "/assets/v3.css", "/assets/v4.css", "/assets/v5.css", "/assets/v6.css", "/assets/v7.css?v=3.9.3", "/assets/v8.css", "/assets/v9.css", "/assets/v10.css", "/assets/v11.css", "/assets/v12.css?v=3.9.3", "/assets/v13.css?v=3.9.5", "/assets/app.js?v=3.9.5", "/assets/admin.css", "/assets/admin.js?v=3.9.5", "/assets/manifest.webmanifest", "/assets/favicon.svg", "/assets/icon-192.png", "/assets/icon-512.png"];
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
    // V3.9: stale-while-revalidate for the page shell. The cached shell paints instantly while the
    // fresh HTML is fetched in the background (helps a lot on slow mobile tunnels).
    event.respondWith(caches.match("/").then((cached) => {
      const network = fetch(req).then((resp) => {
        if (resp && resp.ok) { const copy = resp.clone(); caches.open(CACHE).then((cache) => cache.put("/", copy)); }
        return resp;
      }).catch(() => cached);
      return cached || network;
    }));
    return;
  }
  // V3.9: assets are stale-while-revalidate too: cached CSS/JS renders immediately and updates in
  // background. app.js is referenced with ?v=<version> so a UI release always gets a fresh cache key.
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(caches.match(req).then((cached) => {
      const network = fetch(req).then((resp) => {
        if (resp && resp.ok) { const copy = resp.clone(); caches.open(CACHE).then((cache) => cache.put(req, copy)); }
        return resp;
      }).catch(() => cached);
      return cached || network;
    }));
    return;
  }
  event.respondWith(fetch(req).catch(() => caches.match(req)));
});
