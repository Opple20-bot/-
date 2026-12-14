/* 오프라인 캐시: 앱 껍데기 + 자료(blocks.json, 도식 그림)
   캐시에 있으면 바로 보여 주고(지하철·엘리베이터에서도 빠르게), 뒤에서 새 판을 받아 다음 실행 때 반영 */
const CACHE = 'pe141-v2';
const SHELL = ['./', 'index.html', 'app.css', 'app.js', 'manifest.webmanifest', 'icons/icon-192.png', 'icons/icon-512.png', 'icons/icon-180.png', 'data/blocks.json'];
self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(SHELL.map(u => new Request(u, { cache: 'reload' })));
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
  const isImg = req.url.includes('/data/img/') || req.url.includes('/icons/');
  e.respondWith((async () => {
    const c = await caches.open(CACHE);
    const hit = await c.match(req, { ignoreSearch: true }) || (req.mode === 'navigate' ? await c.match('index.html') : null);
    const net = fetch(req).then(r => { if (r.ok) c.put(req, r.clone()); return r; }).catch(() => null);
    if (hit) { if (!isImg) e.waitUntil(net); return hit; }
    return (await net) || new Response('오프라인', { status: 503 });
  })());
});
