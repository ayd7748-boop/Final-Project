/* sw.js — service worker لتطبيق StudyFlow على الجوال (PWA)
 *
 * - ملفات static (CSS و JS والصور): من الكاش أول، وتتحدث بالخلفية.
 * - الصفحات: من النت دايمًا (عشان البيانات تكون جديدة)، وإذا النت مقطوع نعرض صفحة /offline.
 * - ما نحفظ أي صفحة فيها بيانات المستخدم في الكاش.
 */
const CACHE = 'studyflow-v2';
const PRECACHE = ['/offline', '/static/css/style.css', '/static/js/main.js', '/static/img/logo.svg', '/static/img/icon-192.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;

  if (request.mode === 'navigate') {
    event.respondWith(fetch(request).catch(() => caches.match('/offline')));
    return;
  }

  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.open(CACHE).then((cache) => cache.match(request).then((cached) => {
        const fresh = fetch(request).then((response) => {
          if (response.ok) cache.put(request, response.clone());
          return response;
        }).catch(() => cached);
        return cached || fresh;
      }))
    );
  }
});
