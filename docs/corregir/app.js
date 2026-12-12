// app.js — el corrector del celular: cámara en vivo, lectura de la hoja y lista de lo corregido.
// Todo ocurre en este aparato: las imágenes no se guardan y nada se envía (la página ni siquiera puede: ver su CSP).

import { decodificar, validar } from './enlace.js';
import { conCambio, corregirImagen, totales } from './calificar.js';
import { desdeRGBA, proyectar, homografiaEn } from './omr.js';
import { RADIO_BURBUJA } from './disposicion.js';

const $ = (id) => document.getElementById(id);
const ALMACEN = 'catedra.corregir.v1';
const MAX_LADO = 1600;            // la imagen que se analiza (el video puede ser más grande)
const PERIODO_MS = 260;           // cada cuánto se mira un cuadro del video
const ESTABLE = 3;                // cuántas lecturas iguales seguidas hacen falta para dar la hoja por leída

// ── Lo guardado en este teléfono ──────────────────────────────────────────────
function leer() {
  const vacio = { evaluaciones: {} };
  try {
    const guardado = JSON.parse(localStorage.getItem(ALMACEN));
    if (!guardado || typeof guardado.evaluaciones !== 'object') return vacio;
    const buenas = {};
    for (const [k, e] of Object.entries(guardado.evaluaciones)) {
      try {
        buenas[k] = { datos: validar(e.datos), hojas: (Array.isArray(e.hojas) ? e.hojas : []).filter((h) => h && typeof h === 'object'),
          pendiente: pendienteValido(e.pendiente), guardada: e.guardada || 0 };
      } catch { /* una evaluación dañada se descarta sola */ }
    }
    return { evaluaciones: buenas };
  } catch { return vacio; }
}
function guardar() {
  try { localStorage.setItem(ALMACEN, JSON.stringify(almacen)); } catch { /* sin espacio o modo privado: se sigue sin guardar */ }
}
let almacen = leer();
let clave = null;                 // la llave de la evaluación abierta (almacen.evaluaciones[clave])

const evaluacion = () => (clave ? almacen.evaluaciones[clave] : null);
// El mismo papel impreso y el mismo título: la misma evaluación (aunque después se corrija la clave).
const llaveDe = (datos) => `${datos.ver.map((v) => v.i).join('.')}:${datos.t}`;

/** Lo que quedó de un estudiante a medias (su hoja tiene más de una página), si es legible. */
function pendienteValido(p) {
  if (!p || !Number.isInteger(p.version) || !p.paginas || typeof p.paginas !== 'object') return null;
  const numero = (x) => typeof x === 'number' && Number.isFinite(x);
  const paginas = Object.entries(p.paginas).filter(([, x]) => x && numero(x.puntos) && numero(x.de) && numero(x.dudosas));
  return paginas.length ? { version: p.version, paginas: Object.fromEntries(paginas) } : null;
}

// ── Vistas ────────────────────────────────────────────────────────────────────
function mostrar(nombre) {
  for (const v of ['inicio', 'camara', 'lista']) $(`vista-${v}`).hidden = v !== nombre;
  if (nombre === 'camara') iniciarCamara(); else detenerCamara();
  if (nombre === 'inicio') pintarInicio();
  if (nombre === 'lista') pintarLista();
}

function pintarInicio() {
  const lista = $('guardadas-lista');
  lista.replaceChildren();
  const claves = Object.keys(almacen.evaluaciones);
  $('guardadas').hidden = !claves.length;
  for (const k of claves) {
    const e = almacen.evaluaciones[k];
    const li = document.createElement('li');
    const texto = document.createElement('div');
    const t = document.createElement('strong');
    t.textContent = e.datos.t || 'Evaluación';
    const d = document.createElement('div');
    d.className = 'nota ayuda';
    d.textContent = `${e.datos.ver.length} versión${e.datos.ver.length === 1 ? '' : 'es'} · ${e.hojas.length} hoja${e.hojas.length === 1 ? '' : 's'} corregida${e.hojas.length === 1 ? '' : 's'}`;
    texto.append(t, d);
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'boton boton-principal abrir'; b.textContent = 'Abrir';
    b.addEventListener('click', () => abrirEvaluacion(k));
    li.append(texto, b);
    lista.append(li);
  }
}

function abrirEvaluacion(k) {
  clave = k;
  estudiante = evaluacion().pendiente || null;
  descongelar();
  const e = evaluacion().datos;
  $('evaluacion-titulo').textContent = e.t || 'Evaluación';
  $('evaluacion-detalle').textContent = e.ver.length > 1 ? `${e.ver.length} versiones` : 'Lista para corregir';
  actualizarContador();
  mostrar('camara');
  if (estudiante) avisar('Quedó un estudiante a medias: apunta a la hoja que le falta (o vuelve al inicio para cerrarlo así).', true);
}

// ── Cámara ────────────────────────────────────────────────────────────────────
let flujo = null, temporizador = 0, trabajo = null, previa = null, estables = 0, congelado = null;
let abriendo = false, turnoCamara = 0, avisoHasta = 0;

const apagar = (s) => { for (const pista of s.getTracks()) pista.stop(); };

/** El teléfono suele entregar los primeros cuadros acostados (o en otra medida) y corregirse al instante: el video se
 *  muestra cuando su tamaño dejó de cambiar, para que no salga en un recuadro pequeño y salte a grande. */
function videoAsentado(v, turno) {
  return new Promise((listo) => {
    const inicio = performance.now();
    let medida = '', desde = inicio;
    const mirar = () => {
      const ahora = performance.now(), nueva = `${v.videoWidth}x${v.videoHeight}`;
      if (nueva !== medida) { medida = nueva; desde = ahora; }
      const derecho = (innerHeight >= innerWidth) === (v.videoHeight >= v.videoWidth);
      // una cámara que de verdad es apaisada (la de una computadora) se muestra al cumplirse el plazo
      if (turno !== turnoCamara || (v.videoWidth && derecho && ahora - desde >= 250) || ahora - inicio >= 1500) return listo();
      setTimeout(mirar, 50);
    };
    mirar();
  });
}

async function iniciarCamara() {
  if (flujo) { if (!congelado) bucle(); return; }
  if (abriendo) return;
  if (!navigator.mediaDevices?.getUserMedia) return estado('Este navegador no deja usar la cámara: usa «Usar una foto».');
  abriendo = true;
  const turno = turnoCamara;
  if (!congelado && Date.now() >= avisoHasta) estado('Abriendo la cámara…');
  $('video').classList.add('asentando');
  try {
    const s = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } } });
    // se salió de la cámara (o se guardó el teléfono) mientras el navegador la abría: se apaga
    if (turno !== turnoCamara) { apagar(s); return; }
    flujo = s;
    $('video').srcObject = flujo;
    await $('video').play();
    await videoAsentado($('video'), turno);
    if (turno !== turnoCamara) return;
    if (!congelado && Date.now() >= avisoHasta) estado('Encuadra la hoja completa: que se vean todas las marcas negras (esquinas y costados).');
    bucle();
  } catch (error) {
    if (turno !== turnoCamara) return;
    // se apaga sin contar un turno nuevo: si no, el «finally» volvería a pedir la cámara sin parar
    if (flujo) apagar(flujo);
    flujo = null;
    $('video').srcObject = null;
    if (!congelado && Date.now() >= avisoHasta) estado(error?.name === 'NotAllowedError'
      ? 'No diste permiso para usar la cámara. Actívalo en los ajustes del navegador o usa «Usar una foto».'
      : 'No se pudo abrir la cámara. Puedes usar «Usar una foto».');
  } finally {
    $('video').classList.remove('asentando');
    abriendo = false;
    // pidieron volver a la cámara mientras esta apertura se descartaba
    if (!flujo && turno !== turnoCamara && !$('vista-camara').hidden && !document.hidden) iniciarCamara();
  }
}

function detenerCamara() {
  turnoCamara++;
  clearTimeout(temporizador);
  if (flujo) apagar(flujo);
  flujo = null;
  $('video').srcObject = null;
}

function estado(texto, bien = false) {
  const e = $('estado');
  if (e.textContent !== texto) e.textContent = texto;
  e.classList.toggle('bien', bien);
}

function cuadro(fuente, ancho, alto) {
  const escala = Math.min(1, MAX_LADO / Math.max(ancho, alto));
  const w = Math.round(ancho * escala), h = Math.round(alto * escala);
  trabajo ||= document.createElement('canvas');
  if (trabajo.width !== w || trabajo.height !== h) { trabajo.width = w; trabajo.height = h; }
  const ctx = trabajo.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(fuente, 0, 0, w, h);
  return { ctx, w, h };
}

function bucle() {
  clearTimeout(temporizador);
  if (!flujo || congelado) return;
  const v = $('video');
  if (v.videoWidth) {
    const { ctx, w, h } = cuadro(v, v.videoWidth, v.videoHeight);
    let r;
    try {
      r = corregirImagen(desdeRGBA(ctx.getImageData(0, 0, w, h).data, w, h), evaluacion().datos);
    } catch {
      r = { ok: false, motivo: 'marcas' };                      // un cuadro raro no detiene la cámara: se sigue con el próximo
    }
    if (!r.ok) {
      estables = 0; previa = null;
      $('escena').classList.remove('leyendo');
      if (Date.now() >= avisoHasta) estado(MOTIVOS[r.motivo] || MOTIVOS.marcas);      // un aviso recién dado se deja leer
    } else {
      $('escena').classList.add('leyendo');
      const firma = `${r.version}/${r.hoja}/${r.filas.map((f) => f.marcadas.join('')).join('|')}`;
      estables = firma === previa ? estables + 1 : 1;
      previa = firma;
      estado(`Hoja ${r.hoja + 1} de ${r.hojas}: leyendo… mantén firme el teléfono.`, true);
      if (estables >= ESTABLE) return congelar(r, ctx, w, h);
    }
  }
  temporizador = setTimeout(bucle, PERIODO_MS);
}

const MOTIVOS = {
  marcas: 'Encuadra la hoja completa: que se vean todas las marcas negras (esquinas y costados), con buena luz y la hoja plana.',
  codigo: 'Veo la hoja pero no leo su código: acércate un poco y evita las sombras.',
  costados: 'Veo la hoja, pero las marcas no calzan: ponla plana y que se vean todas las marcas negras (esquinas y costados).',
  otra: 'Esta hoja no coincide con el código que escaneaste: es de otra evaluación, o cambió algo de lo impreso. Escanea el código QR que le corresponde.',
  sinburbujas: 'Esta página no tiene burbujas: su puntaje se anota a mano. Apunta a la siguiente.',
};

// ── Resultado congelado ───────────────────────────────────────────────────────
let estudiante = null;            // las hojas ya leídas del estudiante en curso (si su hoja tiene más de una página)

function congelar(r, ctx, w, h) {
  clearTimeout(temporizador);
  const foto = $('foto');
  foto.width = w; foto.height = h;
  foto.getContext('2d').drawImage(trabajo, 0, 0);
  congelado = { r, w, h, base: foto.getContext('2d').getImageData(0, 0, w, h) };
  $('video').hidden = true; foto.hidden = false; $('guia').hidden = true;
  $('acciones-vivo').hidden = true; $('resultado').hidden = false;
  if (navigator.userActivation?.hasBeenActive) navigator.vibrate?.(40);      // sin un toque previo el navegador lo bloquea
  pintarResultado();
}

/** Vuelve a la cámara en vivo (después de guardar una hoja o de «Volver a leer»). */
function reanudar() {
  descongelar();
  iniciarCamara();
}

function descongelar() {
  congelado = null;
  estables = 0; previa = null; avisoHasta = 0;
  $('video').hidden = false; $('foto').hidden = true; $('guia').hidden = false;
  $('acciones-vivo').hidden = false; $('resultado').hidden = true;
  $('escena').classList.remove('leyendo');
}

function centro(r, fila, j) {
  const [x, y] = r.lugar(fila, j);
  const H = homografiaEn(r.hallazgo, y);
  const [X, Y] = proyectar(H, x, y);
  const [X2, Y2] = proyectar(H, x + RADIO_BURBUJA, y);
  return { X, Y, radio: Math.hypot(X2 - X, Y2 - Y) };
}

function pintarResultado() {
  const { r, w, base } = congelado;
  const ctx = $('foto').getContext('2d');
  ctx.putImageData(base, 0, 0);
  ctx.lineCap = 'round';
  const ancho = Math.max(2, w / 360);
  for (const f of r.filas) {
    for (let j = 0; j < f.letras.length; j++) {
      const letra = f.letras[j], marcada = f.marcadas.includes(letra), esCorrecta = f.correctas.includes(letra);
      const { X, Y, radio } = centro(r, f.fila, j);
      if (marcada) {
        ctx.fillStyle = f.dudosa && !f.manual ? 'rgba(245,158,11,.55)' : esCorrecta ? 'rgba(16,185,129,.55)' : 'rgba(244,63,94,.6)';
        ctx.beginPath(); ctx.arc(X, Y, radio * 1.25, 0, 7); ctx.fill();
      } else if (esCorrecta && f.puntos < f.de) {                 // la que debía marcar
        ctx.strokeStyle = '#10b981'; ctx.lineWidth = ancho * 1.4; ctx.setLineDash([ancho * 2, ancho * 1.5]);
        ctx.beginPath(); ctx.arc(X, Y, radio * 1.35, 0, 7); ctx.stroke(); ctx.setLineDash([]);
      }
    }
  }
  const t = totales(r.filas);
  r.puntos = t.puntos;
  $('puntos').textContent = formato(t.puntos);
  $('de').textContent = formato(t.de);
  const ver = evaluacion().datos.ver[r.version];
  const partes = [];
  if (ver?.m) partes.push(`A mano en la hoja: <b>${formato(ver.m / 100)} pts</b>`);
  if (r.hojas > 1) partes.push(`Hoja ${r.hoja + 1} de ${r.hojas}`);
  if (ver && evaluacion().datos.ver.length > 1) partes.push(`Versión <b>${esc(ver.e)}</b>`);
  const dudosas = t.dudosas ? `<span class="dudosas">${t.dudosas} para revisar (en amarillo)</span>` : '';
  const sin = t.sinMarca ? `${t.sinMarca} sin marcar` : '';
  $('detalle').innerHTML = [...partes, dudosas, sin].filter(Boolean).join(' · ');
  estado(t.dudosas ? 'Revisa las burbujas en amarillo.' : 'Listo.', !t.dudosas);
}

const formato = (n) => (Math.round(n * 100) / 100).toLocaleString('es', { maximumFractionDigits: 2 });
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

$('foto').addEventListener('click', (ev) => {
  if (!congelado) return;
  const lienzo = $('foto'), caja = lienzo.getBoundingClientRect();
  // el canvas se muestra con object-fit: contain: se deshace la escala y el margen
  const escala = Math.min(caja.width / lienzo.width, caja.height / lienzo.height);
  const x = (ev.clientX - caja.left - (caja.width - lienzo.width * escala) / 2) / escala;
  const y = (ev.clientY - caja.top - (caja.height - lienzo.height * escala) / 2) / escala;
  let mejor = null;
  for (const f of congelado.r.filas) {
    for (let j = 0; j < f.letras.length; j++) {
      const c = centro(congelado.r, f.fila, j);
      const d = Math.hypot(c.X - x, c.Y - y);
      if (d < c.radio * 1.6 && (!mejor || d < mejor.d)) mejor = { d, f, letra: f.letras[j] };
    }
  }
  if (!mejor) return;
  const i = congelado.r.filas.indexOf(mejor.f);
  congelado.r.filas[i] = conCambio(mejor.f, mejor.letra);
  pintarResultado();
});

// ── Guardar la hoja y seguir con la siguiente ─────────────────────────────────
function cerrarEstudiante(incompleto) {
  if (!estudiante || !evaluacion()) { estudiante = null; return; }
  const paginas = Object.values(estudiante.paginas);
  const ver = evaluacion().datos.ver[estudiante.version];
  evaluacion().hojas.push({
    n: evaluacion().hojas.length + 1, version: ver?.e || '', puntos: Math.round(paginas.reduce((a, p) => a + p.puntos, 0) * 100) / 100,
    de: Math.round(paginas.reduce((a, p) => a + p.de, 0) * 100) / 100, aMano: (ver?.m || 0) / 100,
    dudosas: paginas.reduce((a, p) => a + p.dudosas, 0), incompleta: !!incompleto, hora: Date.now(),
  });
  estudiante = null;
  evaluacion().pendiente = null;
  guardar();
  actualizarContador();
}

function siguiente() {
  if (!congelado) return;
  const { r } = congelado;
  const t = totales(r.filas);
  if (!estudiante || estudiante.version !== r.version || estudiante.paginas[r.hoja]) {
    cerrarEstudiante(true);                       // la hoja anterior quedó a medias
    estudiante = { version: r.version, paginas: {} };
  }
  estudiante.paginas[r.hoja] = { puntos: t.puntos, de: t.de, dudosas: t.dudosas };
  const faltan = r.paginas.filter((p) => !estudiante.paginas[p]).length;
  if (!faltan) cerrarEstudiante(false);
  else { evaluacion().pendiente = estudiante; guardar(); }
  reanudar();
  avisar(faltan ? `Falta ${faltan === 1 ? '1 hoja' : `${faltan} hojas`} de este estudiante: apunta a la siguiente.` : 'Guardada. Apunta a la siguiente hoja.', true);
}

function actualizarContador() {
  const n = evaluacion()?.hojas.length || 0;
  $('contador').hidden = !n;
  $('contador').textContent = String(n);
}

// ── Lista ─────────────────────────────────────────────────────────────────────
function pintarLista() {
  const e = evaluacion();
  const ol = $('lista-hojas');
  ol.replaceChildren();
  $('lista-vacia').hidden = !!e.hojas.length;
  $('lista-detalle').textContent = e.datos.t || '';
  for (const h of e.hojas) {
    const li = document.createElement('li');
    const izq = document.createElement('div');
    const nombre = document.createElement('div');
    nombre.className = 'nombre';
    nombre.textContent = `Hoja ${h.n}${h.version && e.datos.ver.length > 1 ? ` · versión ${h.version}` : ''}`;
    const nota = document.createElement('div');
    nota.className = 'nota';
    nota.textContent = [h.aMano ? `${formato(h.aMano)} pts a mano` : '', h.dudosas ? `${h.dudosas} dudosa${h.dudosas === 1 ? '' : 's'}` : '', h.incompleta ? 'faltó una hoja' : '',
      h.claveAnterior ? 'con la clave anterior: vuelve a pasarla' : ''].filter(Boolean).join(' · ') || 'sin dudas';
    izq.append(nombre, nota);
    const cifra = document.createElement('div');
    cifra.className = 'cifra';
    cifra.textContent = `${formato(h.puntos)} / ${formato(h.de)}`;
    li.append(izq, cifra);
    ol.append(li);
  }
}

async function copiarTabla() {
  const e = evaluacion();
  const filas = [['Hoja', 'Versión', 'Puntos (burbujas)', 'De', 'Puntos a mano', 'Dudosas'], ...e.hojas.map((h) => [h.n, h.version, h.puntos, h.de, h.aMano, h.dudosas])];
  const texto = filas.map((f) => f.join('\t')).join('\n');
  try { await navigator.clipboard.writeText(texto); $('copiar').textContent = 'Copiado'; } catch { $('copiar').textContent = 'No se pudo copiar'; }
  setTimeout(() => { $('copiar').textContent = 'Copiar como tabla'; }, 1800);
}

// ── Una foto en vez de la cámara en vivo ──────────────────────────────────────
$('archivo').addEventListener('change', async (ev) => {
  const archivo = ev.target.files?.[0];
  ev.target.value = '';
  if (!archivo || !evaluacion()) return;
  try {
    const bmp = await createImageBitmap(archivo);
    const { ctx, w, h } = cuadro(bmp, bmp.width, bmp.height);
    bmp.close?.();
    const r = corregirImagen(desdeRGBA(ctx.getImageData(0, 0, w, h).data, w, h), evaluacion().datos);
    if (!r.ok) return avisar(MOTIVOS[r.motivo] || MOTIVOS.marcas);
    congelar(r, ctx, w, h);
  } catch { avisar('No se pudo leer esa foto.'); }
});

/** Un aviso que la cámara en vivo no pisa enseguida. */
function avisar(texto, bien = false) {
  avisoHasta = Date.now() + 5000;
  estado(texto, bien);
}

// ── Eventos ───────────────────────────────────────────────────────────────────
$('siguiente').addEventListener('click', siguiente);
$('repetir').addEventListener('click', reanudar);
$('atras').addEventListener('click', () => { cerrarEstudiante(true); mostrar('inicio'); });
$('ir-lista').addEventListener('click', () => mostrar('lista'));
$('lista-atras').addEventListener('click', () => mostrar('camara'));
$('copiar').addEventListener('click', copiarTabla);
$('borrar').addEventListener('click', () => {
  if (!confirm('¿Borrar la lista de hojas corregidas de esta evaluación?')) return;
  estudiante = null;
  evaluacion().hojas = []; evaluacion().pendiente = null;
  guardar(); actualizarContador(); pintarLista();
});
$('olvidar').addEventListener('click', () => {
  if (!confirm('¿Quitar esta evaluación y sus puntajes de este teléfono? Para volver a corregir tendrás que escanear su código QR otra vez.')) return;
  estudiante = null;
  delete almacen.evaluaciones[clave]; guardar(); clave = null; mostrar('inicio');
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) detenerCamara();
  else if (!$('vista-camara').hidden) iniciarCamara();
});

// ── Arranque: ¿viene un código QR en la dirección? ────────────────────────────
async function arrancar() {
  const hash = location.hash;
  if (/^#d=/.test(hash)) {
    $('inicio-error').hidden = true;
    try {
      const datos = await decodificar(hash.slice(3));
      const k = llaveDe(datos);
      const previo = almacen.evaluaciones[k];
      let hojas = previo?.hojas || [], pendiente = previo?.pendiente || null;
      // el mismo papel con otra clave u otros puntos: lo ya corregido se calificó con la de antes
      if (previo && JSON.stringify(previo.datos.ver) !== JSON.stringify(datos.ver)) {
        hojas = hojas.map((h) => ({ ...h, claveAnterior: true }));
        pendiente = null;
      }
      almacen.evaluaciones[k] = { datos, hojas, pendiente, guardada: Date.now() };
      guardar();
      history.replaceState(null, '', location.pathname);   // las claves no se quedan en la barra de direcciones
      return abrirEvaluacion(k);
    } catch {
      history.replaceState(null, '', location.pathname);
      mostrar('inicio');
      const e = $('inicio-error');
      e.hidden = false;
      e.textContent = typeof DecompressionStream === 'undefined'
        ? 'El navegador de este teléfono es muy antiguo para abrir el código. Actualiza el teléfono o usa otro.'
        : 'Ese código QR no se pudo leer. Vuelve a generarlo en Cátedra (Exportar → Corregir con el celular).';
      return;
    }
  }
  mostrar('inicio');
}

// Un segundo código QR puede abrirse en esta misma pestaña: solo cambia lo que va tras el «#» y la página no se recarga.
window.addEventListener('hashchange', () => { if (/^#d=/.test(location.hash)) { arrancar(); } });
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
arrancar();
