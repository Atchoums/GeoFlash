const CACHE = 'geoscroll-v13';
const FILES = [
  './',
  './index.html',
  './manifest.json',
  './icon.svg',
  './sujets.json',
  './css/styles.css',
  './js/tailwind-config.js',
  './js/firebase.js',
  './js/data.js',
  './js/quiz.js',
  './js/storage.js',
  './js/app.js',
  './icons/ethiopie-obelisque.svg',
  './icons/egypte-pyramide.png',
  './icons/singapour-mbs.svg',
  './icons/bresil-christ.svg',
  './icons/russie-kremlin.png',
  './icons/inde-taj.png',
  './icons/france-eiffel.png',
  './icons/uk-bigben.png',
  './icons/japon-fuji.png',
  './icons/chine-muraille.png',
  './icons/usa-liberte.png'
];

self.addEventListener('install', (event) => {
  // Contourner le cache HTTP du navigateur : sans cela, le nouveau
  // cache peut être rempli avec les anciens fichiers et l'ancienne
  // version continue à s'afficher malgré le changement de version.
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => Promise.all(FILES.map((file) =>
        fetch(new Request(file, { cache: 'reload' }))
          .then((response) => cache.put(file, response))
      )))
      .then(() => self.skipWaiting())
  );
});


self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys
          .filter((key) => key.startsWith('geoscroll-') && key !== CACHE)
          .map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;

  const isTopicsRequest = new URL(event.request.url).pathname.endsWith('/sujets.json');
  if (isTopicsRequest) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          if (!response.ok) return response;
          return caches.open(CACHE)
            .then((cache) => cache.put('./sujets.json', response.clone()))
            .then(() => response);
        })
        .catch((error) => caches.match('./sujets.json').then((cached) => {
          if (cached) return cached;
          throw error;
        }))
    );
    return;
  }

  event.respondWith(
    caches.match(event.request).then((cached) => {
      if (cached) return cached;

      return fetch(event.request)
        .then((response) => {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, copy));
          return response;
        })
        .catch((error) => {
          if (event.request.mode === 'navigate') {
            return caches.match('./index.html');
          }
          throw error;
        });
    })
  );
});