/* Cátedra · página institucional y página de descargas. Sin dependencias. Lo que hace:
   1) la versión vigente: sale de versiones.json (se guarda con la página) y, si GitHub ya tiene una más nueva, de ahí;
   2) destaca el instalador del equipo que visita y, en un teléfono, envía el enlace a la computadora;
   3) el menú, que en pantallas angostas se pliega, y la sección que se está leyendo;
   4) la presentación en video, que solo se baja al pedirla;
   5) los cuatro pasos de Cato (pestañas) y las imágenes que se amplían. Sin JavaScript se ven todos los pasos, cada
      imagen abre su archivo y la página de descargas funciona igual. */
(() => {
  'use strict';

  const REPO = 'https://github.com/CesarUTP/TRANSFORMADOR-PDF-A-MOODLE/releases';
  const URL_API = 'https://api.github.com/repos/CesarUTP/TRANSFORMADOR-PDF-A-MOODLE/releases/latest';
  const CLAVE_CACHE = 'catedra.landing.release';
  const VIDA_CACHE_MS = 10 * 60 * 1000;
  const NOMBRES = { mac: 'macOS', win: 'Windows' };
  const ARCHIVOS = { mac: 'Catedra.dmg', win: 'Catedra_Setup.exe' };
  const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];

  const $$ = (sel, raiz = document) => [...raiz.querySelectorAll(sel)];

  // ── 1. La versión vigente ─────────────────────────────────────────────
  function detectarSO() {
    const plataforma = ((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '').toLowerCase();
    const ua = (navigator.userAgent || '').toLowerCase();
    if (/android|iphone|ipad|ipod|cros/.test(ua)) return 'otro';
    if (/mac/.test(plataforma) && navigator.maxTouchPoints > 1) return 'otro';   // iPad con «Macintosh» en su agente
    if (/win/.test(plataforma) || /windows/.test(ua)) return 'win';
    if (/mac/.test(plataforma) || /macintosh|mac os x/.test(ua)) return 'mac';
    return 'otro';
  }

  const enlaceDe = (r, s) => `${REPO}/download/v${r.version}/${ARCHIVOS[s]}`;
  const mb = a => `${Math.max(1, Math.round(a.bytes / 1e6))} MB`;
  const esNueva = (a, b) => {                                       // ¿la versión «a» es posterior a la «b»?
    const [x, y] = [a, b].map(v => v.split('.').map(Number));
    for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
    return false;
  };

  /** Lo útil de la respuesta de GitHub, o null si no se entiende. */
  function interpretar(d) {
    const version = String((d && d.tag_name) || '').replace(/^v/i, '');
    if (!/^\d+(\.\d+){1,2}$/.test(version) || !Array.isArray(d.assets)) return null;
    const de = s => { const a = d.assets.find(x => x && x.name === ARCHIVOS[s]); return a ? { bytes: Number(a.size) || 0 } : null; };
    return { version, fecha: String(d.published_at || ''), mac: de('mac'), win: de('win') };
  }

  async function pedir(url, opciones) {
    const control = new AbortController();
    const plazo = setTimeout(() => control.abort(), 6000);
    try {
      const res = await fetch(url, { ...opciones, signal: control.signal });
      return res.ok ? await res.json() : null;
    } catch (_) {
      return null;
    } finally {
      clearTimeout(plazo);
    }
  }

  async function deGitHub() {
    try {
      const guardado = JSON.parse(sessionStorage.getItem(CLAVE_CACHE) || 'null');
      if (guardado && Date.now() - guardado.t < VIDA_CACHE_MS) return interpretar(guardado.datos);
    } catch (_) { /* sin almacenamiento: se consulta */ }
    const datos = await pedir(URL_API, { headers: { Accept: 'application/vnd.github+json' } });
    if (!datos) return null;
    try { sessionStorage.setItem(CLAVE_CACHE, JSON.stringify({ t: Date.now(), datos })); } catch (_) { /* da igual */ }
    return interpretar(datos);
  }

  const so = detectarSO();

  /** Portada de la página principal: el botón baja el instalador de este equipo; si no hay, lleva a las descargas. */
  function pintarPortada(r) {
    const boton = document.querySelector('[data-dl-boton]');
    if (!boton || so === 'otro' || !r[so]) return;
    boton.href = enlaceDe(r, so);
    document.querySelector('[data-dl-texto]').textContent = `Descargar para ${NOMBRES[so]}`;
    document.querySelector('[data-dl-otras]').textContent = 'Elegir otra versión';
    document.querySelector('[data-dl-meta]').textContent =
      [`Versión ${r.version}`, mb(r[so]), so === 'mac' ? 'Mac con chip Apple (M1 o posterior)' : 'Windows 10 u 11'].join(' · ');
  }

  /** Página de descargas: solo si GitHub tiene una versión que esta página todavía no conoce. */
  function pintarDescargas(r) {
    if (!document.querySelector('[data-v-numero]')) return;
    const f = new Date(r.fecha);
    document.querySelector('[data-v-numero]').textContent = r.version;
    if (!Number.isNaN(f.getTime())) document.querySelector('[data-v-fecha]').textContent = `${f.getDate()} de ${MESES[f.getMonth()]} de ${f.getFullYear()}`;
    for (const s of ['mac', 'win']) {
      const ficha = document.querySelector(`[data-sistema="${s}"]`);
      if (!ficha) continue;
      ficha.hidden = !r[s];
      if (!r[s]) continue;
      ficha.querySelector('[data-v-enlace]').href = enlaceDe(r, s);
      ficha.querySelector('[data-v-mb]').textContent = mb(r[s]);
    }
    $$('[data-etiqueta-vigente]').forEach(e => e.remove());
  }

  const suya = document.querySelector(`[data-sistema="${so}"]`);
  if (suya) suya.classList.add('es-suyo');

  (async () => {
    const [lista, nueva] = await Promise.all([pedir('versiones.json'), deGitHub()]);
    const conocida = Array.isArray(lista) && lista[0] ? lista[0] : null;
    if (conocida) pintarPortada(conocida);
    if (nueva && (nueva.mac || nueva.win) && (!conocida || esNueva(nueva.version, conocida.version))) { pintarPortada(nueva); pintarDescargas(nueva); }
  })();

  // ── 2. Enviar el enlace y copiar una huella ───────────────────────────
  const decir = (sel, texto) => $$(sel).forEach(e => { e.textContent = texto; });

  $$('[data-enviar]').forEach(b => b.addEventListener('click', async () => {
    const url = new URL('descargar.html', location.href).href;
    try {
      if (navigator.share) { await navigator.share({ title: 'Descargar Cátedra', url }); return; }
      await navigator.clipboard.writeText(url);
      decir('[data-enviado]', 'Enlace copiado: péguelo en un correo o en un mensaje para abrirlo en la computadora.');
    } catch (e) {
      if (e && e.name === 'AbortError') return;                       // cerró «Compartir»
      decir('[data-enviado]', `No se pudo copiar. Escriba esta dirección en la computadora: ${url}`);
    }
  }));

  $$('[data-copiar]').forEach(b => b.addEventListener('click', async () => {
    let bien = true;
    try { await navigator.clipboard.writeText(b.dataset.copiar); } catch (_) { bien = false; }
    b.textContent = bien ? 'Copiada' : 'Selecciónela a mano';
    decir('[data-copiado]', bien ? 'Huella copiada' : 'No se pudo copiar la huella');
    setTimeout(() => { b.textContent = 'Copiar'; }, 2500);
  }));

  // ── 3. El menú ────────────────────────────────────────────────────────
  const menu = document.getElementById('menu');
  const botonMenu = document.querySelector('.menu-boton');
  function abrirMenu(si) {
    menu.classList.toggle('abierto', si);
    botonMenu.setAttribute('aria-expanded', String(si));
  }
  if (menu && botonMenu) {
    botonMenu.addEventListener('click', () => abrirMenu(!menu.classList.contains('abierto')));
    menu.addEventListener('click', e => { if (e.target.closest('a')) abrirMenu(false); });
    document.addEventListener('keydown', e => {
      if (e.key !== 'Escape' || !menu.classList.contains('abierto')) return;
      abrirMenu(false);
      botonMenu.focus();
    });
    document.addEventListener('click', e => { if (!e.target.closest('.cabecera')) abrirMenu(false); });
  }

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

  // ── 4. La presentación en video ───────────────────────────────────────
  const video = document.getElementById('video');
  if (video) {
    const marco = video.closest('.presentacion__marco');
    const partes = $$('[data-parte]');
    video.controls = false;                                           // hasta que se pida, solo la portada con su botón

    function ver(segundo) {
      marco.classList.add('visto');
      video.controls = true;
      if (segundo !== undefined) {
        const ir = () => { video.currentTime = segundo; };
        if (video.readyState >= 1) ir(); else video.addEventListener('loadedmetadata', ir, { once: true });
      }
      video.focus({ preventScroll: true });
      const r = marco.getBoundingClientRect();
      if (r.top < 72 || r.bottom > innerHeight) marco.scrollIntoView({ block: r.height > innerHeight - 88 ? 'start' : 'center' });
      const p = video.play();
      if (p) p.catch(() => { /* el navegador no lo dejó empezar: quedan los controles */ });
    }

    marco.querySelector('.presentacion__ver').addEventListener('click', () => ver());
    video.addEventListener('play', () => { marco.classList.add('visto'); video.controls = true; });
    partes.forEach(a => a.addEventListener('click', e => {
      if (e.metaKey || e.ctrlKey || e.shiftKey) return;
      e.preventDefault();
      ver(Number(a.dataset.parte));
    }));
    video.addEventListener('timeupdate', () => {
      const ahora = partes.filter(a => Number(a.dataset.parte) <= video.currentTime + 0.3).pop();
      partes.forEach(a => { if (a === ahora) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current'); });
    });
  }

  // ── 5. Los pasos de Cato ──────────────────────────────────────────────
  const pestanas = $$('[role="tab"]');
  const panelDe = t => document.querySelector(`[role="tabpanel"][aria-labelledby="${t.id}"]`);

  function elegir(nueva, conFoco) {
    pestanas.forEach(t => {
      const si = t === nueva;
      t.setAttribute('aria-selected', String(si));
      t.tabIndex = si ? 0 : -1;
      const panel = panelDe(t);
      if (si) panel.removeAttribute('hidden'); else panel.setAttribute('hidden', 'until-found');
    });
    if (conFoco) nueva.focus();
  }

  // Las capturas de los otros pasos se piden al acercarse a las pestañas: al elegir uno, ya está dibujado.
  const pedirCapturas = () => $$('.paso img').forEach(i => { i.loading = 'eager'; });
  const barra = document.querySelector('.recorrido__pasos');
  if (barra) ['pointerenter', 'focusin'].forEach(ev => barra.addEventListener(ev, pedirCapturas, { once: true }));

  pestanas.forEach((t, i) => {
    t.addEventListener('click', () => { t.closest('.recorrido').classList.add('usado'); elegir(t); });
    t.addEventListener('keydown', e => {
      const n = pestanas.length;
      const destino = { ArrowRight: (i + 1) % n, ArrowLeft: (i - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
      if (destino === undefined) return;
      e.preventDefault();
      elegir(pestanas[destino], true);
    });
    panelDe(t).addEventListener('beforematch', () => elegir(t));      // «Buscar en la página» encontró algo en ese paso
  });

  // ── 6. Ampliar una imagen ─────────────────────────────────────────────
  const visor = document.getElementById('visor');
  if (visor && visor.showModal) {
    const img = visor.querySelector('img');
    const cerrar = () => visor.close();
    $$('.ampliar').forEach(a => a.addEventListener('click', e => {
      if (e.metaKey || e.ctrlKey || e.shiftKey) return;               // abrir en otra pestaña sigue funcionando
      e.preventDefault();
      const chica = a.querySelector('img');
      img.src = chica.currentSrc || a.getAttribute('href');           // en un teléfono, la captura tomada para el teléfono
      img.alt = chica.alt;
      img.width = chica.naturalWidth || chica.getAttribute('width');
      img.height = chica.naturalHeight || chica.getAttribute('height');
      visor.classList.toggle('visor--alta', img.height > img.width);
      visor.showModal();
      visor.querySelector('.visor__marco').scrollTo(0, 0);
    }));
    visor.querySelector('.visor__cerrar').addEventListener('click', cerrar);
    visor.addEventListener('click', e => { if (e.target === visor) cerrar(); });
  }
})();
