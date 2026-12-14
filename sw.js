/* 오프라인 캐시: 앱 껍데기 + 자료(blocks.json, 도식 그림) */
const CACHE = 'pe141-v1';
const SHELL = ['./', 'index.html', 'app.css', 'app.js', 'manifest.webmanifest', 'icons/icon-192.png', 'icons/icon-512.png', 'icons/icon-180.png', 'data/blocks.json'];
self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(SHELL);
    try {
      const data = await (await c.match('data/blocks.json')).json();
      const imgs = new Set();
      for (const b of data.blocks) for (const n of (b.body || [])) if (n.t === 'fig') imgs.add('data/img/' + n.img);
      await c.addAll([...imgs]);
    } catch (err) {}
    self.skipWaiting();
  })());
});
self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k);
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== location.origin) return;
  // 자료는 네트워크 우선(새 판 반영), 실패하면 캐시. 나머지는 캐시 우선.
  const isData = req.url.includes('data/blocks.json') || req.mode === 'navigate';
  e.respondWith((async () => {
    const c = await caches.open(CACHE);
    if (isData) {
      try { const r = await fetch(req); if (r.ok) c.put(req, r.clone()); return r; }
      catch (err) { return (await c.match(req, { ignoreSearch: true })) || (await c.match('index.html')); }
    }
    const hit = await c.match(req, { ignoreSearch: true });
    if (hit) return hit;
    const r = await fetch(req); if (r.ok) c.put(req, r.clone()); return r;
  })());
});
