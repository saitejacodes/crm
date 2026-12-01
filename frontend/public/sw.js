// SV Fitness: app shell cache. Page loads try the network first and fall back to the saved shell;
// built files (/assets/*, named by their content) come from the cache. Nothing else is touched:
// /api and /iclock always go straight to the server. Built files are named by their content, so old ones are
// harmless; bump CACHE to clear them.
const CACHE = "sv-shell-v1";
const SHELL = ["/", "/index.html", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png", "/logo.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL).catch(() => {})).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (req.mode === "navigate") {
    // keep the saved shell in step with the latest deploy, so offline opens the current build
    e.respondWith(fetch(req).then((res) => {
      if (res.ok && res.headers.get("content-type")?.includes("text/html")) {
        const copy = res.clone(); caches.open(CACHE).then((c) => c.put("/index.html", copy));
      }
      return res;
    }).catch(() => caches.match("/index.html")));
    return;
  }
  if (url.pathname.startsWith("/assets/") && /\.(js|css)$/.test(url.pathname)) {
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
      return res;
    })));
  }
});
