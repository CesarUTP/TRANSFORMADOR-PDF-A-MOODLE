/* Cátedra · página institucional. Sin dependencias. Lo que hace:
   1) detecta el sistema y pone el botón de descarga con la versión y el tamaño REALES de la última versión publicada
      en GitHub (si la consulta falla, queda el enlace a «la última versión»);
   2) completa la tabla de instaladores con lo que de verdad está publicado;
   3) el índice lateral sigue la lectura. */
(() => {
  'use strict';

  const REPO = 'CesarUTP/TRANSFORMADOR-PDF-A-MOODLE';
  const URL_ULTIMA = `https://github.com/${REPO}/releases/latest`;
  const URL_API = `https://api.github.com/repos/${REPO}/releases/latest`;
  const CLAVE_CACHE = 'catedra.landing.release';
  const VIDA_CACHE_MS = 10 * 60 * 1000;

  const $$ = (sel, raiz = document) => [...raiz.querySelectorAll(sel)];
  const NOMBRES = { mac: 'macOS', win: 'Windows' };

  // ── 1. Descarga ───────────────────────────────────────────────────────
  function detectarSO() {
    const plataforma = ((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '').toLowerCase();
    const ua = (navigator.userAgent || '').toLowerCase();
    if (/android|iphone|ipad|ipod|cros/.test(ua)) return 'otro';
    if (/mac/.test(plataforma) && navigator.maxTouchPoints > 1) return 'otro';   // iPad con «Macintosh» en su agente
    if (/win/.test(plataforma) || /windows/.test(ua)) return 'win';
    if (/mac/.test(plataforma) || /macintosh|mac os x/.test(ua)) return 'mac';
    return 'otro';
  }

  /** Lo útil de la respuesta de GitHub, o null si no se entiende. Solo se aceptan enlaces de github.com. */
  function interpretar(datos) {
    if (!datos || !Array.isArray(datos.assets)) return null;
    const segura = u => typeof u === 'string' && u.startsWith('https://github.com/');
    const asset = ext => {
      const a = datos.assets.find(x => x && typeof x.name === 'string' && x.name.toLowerCase().endsWith(ext) && segura(x.browser_download_url));
      return a ? { url: a.browser_download_url, mb: Math.max(1, Math.round(Number(a.size || 0) / 1e6)) } : null;
    };
    return {
      version: String(datos.tag_name || '').replace(/^v/i, ''),
      url: segura(datos.html_url) ? datos.html_url : URL_ULTIMA,
      mac: asset('.dmg'),
      win: asset('.exe'),
    };
  }

  function leerCache() {
    try {
      const guardado = JSON.parse(sessionStorage.getItem(CLAVE_CACHE) || 'null');
      if (guardado && Date.now() - guardado.t < VIDA_CACHE_MS) return guardado.datos;
    } catch (_) { /* sin almacenamiento: se consulta */ }
    return null;
  }

  async function cargarRelease() {
    const enCache = leerCache();
    if (enCache) return interpretar(enCache);
    const control = new AbortController();
    const plazo = setTimeout(() => control.abort(), 6000);
    try {
      const res = await fetch(URL_API, { headers: { Accept: 'application/vnd.github+json' }, signal: control.signal });
      if (!res.ok) return null;
      const datos = await res.json();
      try { sessionStorage.setItem(CLAVE_CACHE, JSON.stringify({ t: Date.now(), datos })); } catch (_) { /* da igual */ }
      return interpretar(datos);
    } catch (_) {
      return null;
    } finally {
      clearTimeout(plazo);
    }
  }

  function pintar(r, so) {
    const asset = r && so !== 'otro' ? r[so] : null;
    let texto = 'Descargar desde GitHub';
    let enlace = r ? r.url : URL_ULTIMA;
    let secundario = false;
    let aviso = '';
    let meta = '';
    if (r && so === 'otro') {
      texto = 'Ver las descargas';
      aviso = 'Cátedra es una aplicación de escritorio: descárguela desde un equipo con macOS o Windows.';
    } else if (r && asset) {
      texto = `Descargar para ${NOMBRES[so]}`;
      enlace = asset.url;
      meta = [`Versión ${r.version}`, `${asset.mb} MB`, so === 'mac' ? 'Macs con chip Apple (M1 o posterior)' : ''].filter(Boolean).join(' · ');
    } else if (r) {
      texto = 'Ver la versión en GitHub';
      secundario = true;
      meta = `Versión ${r.version}`;
      aviso = `El instalador para ${NOMBRES[so]} de esta versión todavía no está publicado.`;
    }

    $$('[data-dl-boton]').forEach(b => { b.href = enlace; b.classList.toggle('boton--secundario', secundario); });
    $$('[data-dl-texto]').forEach(t => { t.textContent = texto; });
    $$('[data-dl-meta]').forEach(m => { m.textContent = meta; });
    $$('[data-dl-aviso]').forEach(a => { a.textContent = aviso; a.hidden = !aviso; });

    if (!r) return;
    if (r.version) $$('[data-version]').forEach(e => { e.textContent = `${r.version}, en GitHub`; });
    const estado = (a, nombre) => (a ? `Publicado · ${a.mb} MB` : `Aún no publicado para ${nombre}`);
    $$('[data-estado="mac"]').forEach(e => { e.textContent = estado(r.mac, 'macOS'); });
    $$('[data-estado="win"]').forEach(e => { e.textContent = estado(r.win, 'Windows'); });
  }

  const so = detectarSO();
  pintar(null, so);
  cargarRelease().then(r => { if (r) pintar(r, so); });

  // ── 2. El índice sigue la lectura ─────────────────────────────────────
  const enlaces = new Map($$('[data-indice]').map(a => [a.getAttribute('href').slice(1), a]));
  const capitulos = [...enlaces.keys()].map(id => document.getElementById(id)).filter(Boolean);
  let actual = null;

  function seguirLectura() {
    if (!capitulos.length) return;
    const linea = innerHeight * 0.3;
    let id = null;
    for (const c of capitulos) if (c.getBoundingClientRect().top <= linea) id = c.id;
    if (innerHeight + scrollY >= document.documentElement.scrollHeight - 4) id = capitulos[capitulos.length - 1].id;
    if (id === actual) return;
    actual = id;
    enlaces.forEach((a, k) => { if (k === id) a.setAttribute('aria-current', 'location'); else a.removeAttribute('aria-current'); });
  }

  let pendiente = false;
  addEventListener('scroll', () => {
    if (pendiente) return;
    pendiente = true;
    requestAnimationFrame(() => { pendiente = false; seguirLectura(); });
  }, { passive: true });
  addEventListener('resize', seguirLectura);
  seguirLectura();
})();
