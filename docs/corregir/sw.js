// sw.js — deja el corrector funcionando sin internet después de la primera vez (solo guarda los archivos de esta página).
const VERSION = 'corregir-11';
const ARCHIVOS = ['./', 'index.html', 'estilos.css', 'app.js', 'omr.js', 'calificar.js', 'disposicion.js', 'enlace.js', 'cedula.js', 'grupo.js', 'registro.js', 'informe.js', 'archivos.js', 'correo.js', 'reporte.html', 'reporte.js', 'logo-correo.png', 'manifest.webmanifest',
  'tema.js', 'codigo.js', 'escaner.js', 'instalar.js', 'vendor/jsQR.js',
  'partes.js', 'guardado.js', 'fotos.js', 'lote.js', 'lector.js', 'lector-trabajo.js', 'revisar.js', 'extras.js', 'logo-claro.svg', 'logo-oscuro.svg',
  'icono.svg', 'icono-180.png', 'icono-192.png', 'icono-512.png', 'icono-maskable-512.png', 'fonts/outfit-latin-wght-normal.woff2', 'fonts/hanken-grotesk-latin-wght-normal.woff2'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(ARCHIVOS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((k) => Promise.all(k.filter((n) => n !== VERSION).map((n) => caches.delete(n)))).then(() => self.clients.claim()));
});
// Primero la red (así nunca se mezclan archivos de dos versiones) y, sin conexión, lo guardado. Con una red que no contesta
// (la del salón, un ascensor) no se espera para siempre: lo decide la página, a los 3 s, y sus archivos la siguen.
const ESPERA_PAGINA = 3000, ESPERA_ARCHIVO = 8000, MINUTO = 60000;
let lentaHasta = 0;

async function deLaRed(c, request, espera) {
  const corte = new AbortController();
  const reloj = setTimeout(() => corte.abort(), espera);
  try {
    const r = await fetch(request, { signal: corte.signal });
    if (r.ok) await c.put(request, r.clone());
    return r;
  } finally { clearTimeout(reloj); }
}

self.addEventListener('fetch', (e) => {
  const { request } = e;
  if (request.method !== 'GET' || new URL(request.url).origin !== self.location.origin) return;
  e.respondWith(caches.open(VERSION).then(async (c) => {
    const guardado = await c.match(request, { ignoreSearch: true });
    if (!guardado) return fetch(request).then((r) => { if (r.ok) c.put(request, r.clone()); return r; });
    const pagina = request.mode === 'navigate';
    if (!pagina && Date.now() < lentaHasta) return guardado;
    try {
      const r = await deLaRed(c, request, pagina ? ESPERA_PAGINA : ESPERA_ARCHIVO);
      if (pagina) lentaHasta = 0;
      return r.ok || r.type === 'opaqueredirect' ? r : guardado;
    } catch {
      lentaHasta = Date.now() + MINUTO;
      return guardado;
    }
  }));
});
