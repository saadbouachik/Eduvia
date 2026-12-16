// Keep account data and course content out of offline storage.
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate' || new URL(event.request.url).pathname !== '/') return;
  event.respondWith(fetch(event.request).catch(() => new Response(
    `<!doctype html><html lang="fr"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Eduvia</title><body style="background:#141838;color:white;text-align:center;font:120% system-ui;padding:12vh 6vw">
    <h1>Eduvia</h1><p>Connexion impossible. Vérifie ta connexion et réessaie.</p>
    <p lang="ar" dir="rtl">تعذر الاتصال. تحقق من اتصالك وحاول مرة أخرى.</p>
    <a href="/" style="color:#ffd84d">Réessayer · إعادة المحاولة</a></body></html>`,
    {headers:{'Content-Type':'text/html; charset=utf-8'}}
  )));
});
