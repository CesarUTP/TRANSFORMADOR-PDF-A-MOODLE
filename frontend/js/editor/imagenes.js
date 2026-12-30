/**
 * imagenes.js — Imágenes de cada pregunta en el editor.
 *
 * La asignación automática (backend/imagenes.py) puede equivocarse, así que
 * el docente tiene la última palabra:
 *   - elegirla (tocándola) y, en la pestaña «Imagen» de la cinta, decidir con
 *     qué tamaño y en qué sitio se ve en Moodle, si va antes o después del
 *     enunciado, moverla a otra pregunta con «Mover a…» (la alternativa sin
 *     arrastrar: WCAG 2.5.7) o quitarla (3.34);
 *   - arrastrarla y soltarla sobre cualquier otra pregunta;
 *   - agregar una imagen propia (botón, soltando un archivo sobre la
 *     pregunta o pegándola). Se reduce y comprime aquí, igual que las del
 *     documento.
 * La vista previa es a tamaño real y está donde saldrá; lo elegido va en el data-tam,
 * data-alin y data-lugar de su <figure>.
 *
 * La tarjeta es la fuente de verdad: cada <figure class="q-image"> lleva su
 * imagen en el src (data URL) y collectEditorData() las lee de ahí, así que
 * mover una imagen es mover su nodo.
 *
 * Las de un enunciado compartido se ven una sola vez, en la cabecera de su
 * marco (`.bloque-compartido`): al leer cada pregunta del grupo se le suman,
 * marcadas con `compartida`. Una pregunta admite MAX_POR_PREGUNTA contando
 * las suyas y las del enunciado.
 */

import { notificar } from '../estado.js';
import { sacariaDeLaApp } from './arrastre-logica.js';
import { ANTES, ajustesDe, imagenesPegadas, medidasDe, medidasEnMoodle } from './imagen-logica.js';
import { recortar } from './plegado-logica.js';
import { showToast } from '../ui/toast.js';
import { crearIconos, esc_html, scrollBehavior } from '../util.js';

export const MAX_POR_PREGUNTA = 5;
const LADO_MAX = 1000;                    // mismo tope que backend/imagenes.py
const MAX_BYTES_PNG = 350 * 1024;         // por encima, JPEG
const MAX_BYTES_IMAGEN = 2 * 1024 * 1024; // lo que acepta el validador
const MAX_BYTES_ARCHIVO = 20 * 1024 * 1024;
const TIPOS_ARCHIVO = /^image\/(png|jpeg|gif|webp|bmp)$/;

const _valida = im => im && /^image\/(png|jpeg)$/.test(im.mime) && /^[A-Za-z0-9+/]+={0,2}$/.test(im.b64 || '');

/** El ancho con que se verá en Moodle: la vista previa es a tamaño real (si no cabe en la ventana, se encoge). */
function _anchoPrevia(b64, tam) {
  const m = medidasDe(b64);
  return m ? `${medidasEnMoodle(m.ancho, m.alto, tam).ancho}px` : '';
}

// La imagen sola, sin botones: tocarla la elige y sus controles están en la cinta, como los de una tabla.
function _figuraHtml(im, delEnunciado = false) {
  const { tam = '', alin = '', lugar = '' } = ajustesDe(im);
  const ancho = _anchoPrevia(im.b64, tam);
  return `<figure class="q-image"${delEnunciado ? '' : ' draggable="true"'} data-tam="${tam}" data-alin="${alin}" data-lugar="${lugar}">
    <div class="q-image-hoja" role="button" tabindex="0" aria-pressed="false" title="Tócala para cambiar su tamaño y su sitio${delEnunciado ? ' o quitarla' : ', moverla o quitarla. También puedes arrastrarla a otra pregunta'}">
      <img src="data:${im.mime};base64,${im.b64}" alt="" draggable="false"${ancho ? ` style="width:${ancho}"` : ''}>
    </div>
  </figure>`;
}

const _de = (imagenes, lugar) => imagenes.filter(im => (ajustesDe(im).lugar || '') === lugar);

/** Las que van antes del enunciado: su sitio es encima de él. Siempre está, aunque vacío no se vea. */
function _antesHtml(imagenes, delEnunciado) {
  return `<div class="q-images q-images-antes">
    <p class="field-label">${delEnunciado ? 'Imágenes antes del enunciado compartido' : 'Imágenes antes del enunciado'}</p>
    <div class="q-images-fila" role="list" aria-label="Imágenes antes del enunciado">${_de(imagenes, ANTES).map(im => _figuraHtml(im, delEnunciado)).join('')}</div>
  </div>`;
}

function _bloqueHtml({ titulo, figuras, rotulo, aria, pista, soltar }) {
  return `<div class="q-images q-images-despues${figuras ? '' : ' vacia'}">
    <p class="field-label">${titulo} <span class="opcional">(toca una para ajustarla o quitarla)</span></p>
    <div class="q-images-fila" role="list" aria-label="${rotulo}">${figuras}</div>
    <div class="q-images-acciones">
      <button type="button" class="btn btn-ghost btn-sm" data-accion="agregarImagen" data-este aria-label="${aria}" title="${pista}">
        <i data-lucide="image-plus" style="width:14px;height:14px;"></i> <span>Agregar imagen</span>
      </button>
      <span class="q-soltar-nota" aria-hidden="true"><i data-lucide="download" style="width:14px;height:14px;"></i> ${soltar}</span>
      <input type="file" class="q-image-archivo" accept="image/png,image/jpeg,image/gif,image/webp" multiple hidden
        data-accion-cambio="imagenElegida" data-este tabindex="-1" aria-hidden="true">
    </div>
  </div>`;
}

// En un grupo, la tarjeta solo muestra las suyas.
const _propias = (q, enGrupo) => (Array.isArray(q.data.images) ? q.data.images : []).filter(im => _valida(im) && !(enGrupo && im.compartida));

/** Lo que va encima del enunciado de una tarjeta. */
export const imagenesAntesHtml = (q, enGrupo = false) => _antesHtml(_propias(q, enGrupo), false);

/** Bloque de imágenes de una tarjeta, debajo del enunciado (siempre presente: permite agregar). */
export function imagenesHtml(q, N, enGrupo = false) {
  return _bloqueHtml({
    titulo: 'Imágenes', rotulo: `Imágenes de la pregunta ${N}`,
    figuras: _de(_propias(q, enGrupo), '').map(im => _figuraHtml(im)).join(''), aria: `Agregar imagen a la pregunta ${N}`,
    pista: 'También puedes pegarla o arrastrarla a la pregunta', soltar: `Soltar en la pregunta ${N}`,
  });
}

/** Lo que va encima del texto de un enunciado compartido. */
export const imagenesAntesDelCompartido = imagenes => _antesHtml((imagenes || []).filter(_valida), true);

/** Las imágenes de la cabecera de un enunciado compartido, debajo de su texto. */
export function bloqueDeImagenesHtml(imagenes) {
  return _bloqueHtml({
    titulo: 'Imágenes del enunciado', rotulo: 'Imágenes del enunciado',
    figuras: _de((imagenes || []).filter(_valida), '').map(im => _figuraHtml(im, true)).join(''), aria: 'Agregar imagen al enunciado compartido',
    pista: 'También puedes pegarla o arrastrarla al enunciado', soltar: 'Soltar en el enunciado',
  });
}

/** Dónde se pone una imagen de este contenedor según vaya antes o después del enunciado. */
const _filaDe = (contenedor, lugar) => contenedor.querySelector(`.q-images-${lugar === ANTES ? 'antes' : 'despues'} > .q-images-fila`);

// El src de cada imagen lo escribe SOLO este archivo (imagen ya validada al
// dibujar, o recién reducida en el navegador) y nunca cambia: se separa en
// tipo + base64 una vez por <img> y se recuerda. Antes cada lectura pasaba
// una expresión regular por los varios MB de base64 de cada imagen, tras
// cada pausa al escribir. Se comprueba solo el largo para detectar un cambio.
const _PREFIJO = /^data:(image\/(?:png|jpeg));base64,/;
const _leidas = new WeakMap(); // <img> → { largo, mime, b64 } | { largo, nada: true }

function _imagenDe(img) {
  const src = img.getAttribute('src') || '';
  const previa = _leidas.get(img);
  if (previa && previa.largo === src.length) return previa.nada ? null : previa;
  const m = _PREFIJO.exec(src.slice(0, 40)); // solo el comienzo, nunca el base64 entero
  const dato = m && src.length > m[0].length
    ? { largo: src.length, mime: m[1], b64: src.slice(m[0].length) }
    : { largo: src.length, nada: true };
  _leidas.set(img, dato);
  return dato.nada ? null : dato;
}

/** La imagen con lo que eligió el docente. */
function _conAjustes(img) {
  const im = _imagenDe(img);
  return im && { mime: im.mime, b64: im.b64, ...ajustesDe(img.closest('.q-image').dataset) };
}

const _bloqueDe = contenedor => contenedor.closest('.grupo-compartido')?.querySelector(':scope > .bloque-compartido') || null;
const _esEnunciado = contenedor => contenedor.classList.contains('bloque-compartido');
const _cuantas = contenedor => contenedor.querySelectorAll('.q-image').length;

/** Las imágenes de la cabecera de un enunciado. */
export function imagenesDeEnunciado(bloque) {
  return [...bloque.querySelectorAll('.q-image img')].map(_conAjustes).filter(Boolean);
}

/** Las imágenes que tiene ahora una tarjeta (primero las de su enunciado compartido), listas para el XML. */
export function imagenesDeTarjeta(card, qNum) {
  const bloque = _bloqueDe(card);
  const todas = [
    ...(bloque ? imagenesDeEnunciado(bloque).map(im => ({ ...im, compartida: true })) : []),
    ...[...card.querySelectorAll('.q-image img')].map(_conAjustes).filter(Boolean),
  ];
  return todas.slice(0, MAX_POR_PREGUNTA).map((im, k) => ({
    name: `pregunta${qNum}-${k + 1}.${im.mime === 'image/png' ? 'png' : 'jpg'}`, mime: im.mime, b64: im.b64,
    ...(im.compartida ? { compartida: true } : {}), ...ajustesDe(im),
  }));
}

/** Cuántas imágenes caben todavía en una pregunta o en la cabecera de un enunciado. */
function _libres(contenedor) {
  if (!_esEnunciado(contenedor)) {
    const bloque = _bloqueDe(contenedor);
    return MAX_POR_PREGUNTA - _cuantas(contenedor) - (bloque ? _cuantas(bloque) : 0);
  }
  const propias = [...contenedor.closest('.grupo-compartido').querySelectorAll(':scope > .editor-card')].map(_cuantas);
  return MAX_POR_PREGUNTA - _cuantas(contenedor) - Math.max(0, ...propias);
}

// Cómo se nombra el sitio en los avisos: «a la pregunta 3», «al enunciado compartido».
const _nombre = (contenedor, prep) => (_esEnunciado(contenedor)
  ? `${{ a: 'al', de: 'del' }[prep]} enunciado compartido` : `${prep} la pregunta ${contenedor.dataset.qnum}`);

/** Textos alternativos y estado vacío de una tarjeta o de la cabecera de un enunciado. */
function _etiquetar(card) {
  const figs = card.querySelectorAll('.q-image');
  figs.forEach((f, k) => {
    f.setAttribute('role', 'listitem');
    f.querySelector('img').alt = `Imagen ${k + 1} ${_nombre(card, 'de')}`;   // y así se llama su botón
  });
  card.querySelector('.q-images-despues')?.classList.toggle('vacia', !_filaDe(card, '').children.length);
}

/** Tras cualquier cambio: etiquetas, y guarda el borrador y revisa la
 * pregunta (el mismo camino que al escribir en un campo). */
function _actualizar(card) {
  if (!card) return;
  _etiquetar(card);
  card.dispatchEvent(new Event('input', { bubbles: true }));
}

/** Después de dibujar el editor. */
export function prepararImagenes(container) {
  _elegir(null);
  container.querySelectorAll('.editor-card, .bloque-compartido').forEach(_etiquetar);
}

function _tarjetas() { return Array.from(document.querySelectorAll('.editor-card')); }

/** La imagen que acaba de llegar se señala un momento: sin esto, al
 * moverla o agregarla no se veía qué cambió (y el aviso la tapaba). */
function _senalar(fig) {
  fig.classList.remove('llegando');
  void fig.offsetWidth;
  fig.classList.add('llegando');
  fig.addEventListener('animationend', () => fig.classList.remove('llegando'), { once: true });
  // Centrada: el aviso de abajo no la tapa.
  fig.scrollIntoView({ block: 'center', behavior: scrollBehavior() });
}

// «Deshacer» de mover/quitar una imagen: si entretanto se borró una pregunta
// o el editor se volvió a dibujar, esas tarjetas ya no están en la página y
// deshacer actuaría sobre nodos sueltos (parecía funcionar y no hacía nada).
// Se avisa en vez de fingir. Y si el hermano que había detrás de la imagen ya
// no está en su fila (se quitó), se la deja al final en lugar de fallar.
function _avisoNoSePuedeDeshacer() {
  showToast('No se pudo deshacer: la pregunta cambió desde entonces. Mueve la imagen a mano.', 'info');
}

function _puedeDeshacer(fig, fila, ...tarjetas) {
  if (fila.isConnected && tarjetas.every(t => t.isConnected)) return true;
  _avisoNoSePuedeDeshacer();
  return false;
}

function _hermanoVigente(siguiente, fila) {
  return siguiente && siguiente.parentNode === fila ? siguiente : null;
}

function _mover(fig, destino) {
  const origen = fig.closest('.editor-card');
  if (!destino || destino === origen) return false;
  if (_libres(destino) <= 0) {
    showToast(`La pregunta ${destino.dataset.qnum} ya tiene ${MAX_POR_PREGUNTA} imágenes`, 'error');
    return false;
  }
  const filaOrigen = fig.parentElement, siguiente = fig.nextSibling;
  _filaDe(destino, fig.dataset.lugar).append(fig);
  _actualizar(origen);
  _actualizar(destino);
  _senalar(fig);
  notificar('imagen movida');
  showToast(`Imagen movida de la pregunta ${origen.dataset.qnum} a la ${destino.dataset.qnum}`, 'info', {
    accion: { texto: 'Deshacer', alPulsar: () => {
      if (!_puedeDeshacer(fig, filaOrigen, origen, destino)) return null;
      filaOrigen.insertBefore(fig, _hermanoVigente(siguiente, filaOrigen));
      _actualizar(origen);
      _actualizar(destino);
      _senalar(fig);
      return fig.querySelector('.q-image-hoja');
    } },
  });
  return true;
}

/** «Mover a…» de la cinta: la lista se arma al abrirla (las preguntas cambian). */
export function llenarDestinos(select) {
  const cards = _tarjetas(), propia = _elegida?.closest('.editor-card'), k = cards.indexOf(propia);
  const opciones = cards.map((card, n) => {
    const corto = recortar(card.querySelector('.q-stem')?.value || card.querySelector('.cloze-preview')?.textContent, 42);
    return `<option value="${n}"${card === propia ? ' disabled' : ''}>Pregunta ${esc_html(card.dataset.qnum || n + 1)}${corto ? ` — ${esc_html(corto)}` : ''}</option>`;
  });
  const vecina = (n, texto) => (cards[n] ? `<option value="${n}">${texto}</option>` : '');
  select.innerHTML = `<option value="">Mover a…</option>${k < 0 ? '' : vecina(k - 1, 'La pregunta anterior') + vecina(k + 1, 'La pregunta siguiente')}${opciones.join('')}`;
}

/** Lleva la imagen elegida a la tarjeta número `n`; sigue elegida. */
export function moverElegida(n) {
  const destino = _tarjetas()[n];
  if (_elegida?.isConnected && destino) _mover(_elegida, destino);
}

// Una imagen de una pregunta soltada en un enunciado pasa a ser del enunciado (de todas sus preguntas).
function _moverAlEnunciado(fig, bloque) {
  const origen = fig.closest('.editor-card');
  if (!origen) return false;
  const filaOrigen = fig.parentElement, siguiente = fig.nextSibling;
  const im = _conAjustes(fig.querySelector('img'));
  fig.remove();
  if (!im || _libres(bloque) <= 0) {
    filaOrigen.insertBefore(fig, _hermanoVigente(siguiente, filaOrigen));
    showToast(`No caben más imágenes: una pregunta admite ${MAX_POR_PREGUNTA} contando las del enunciado`, 'error');
    return false;
  }
  const fila = _filaDe(bloque, im.lugar);
  fila.insertAdjacentHTML('beforeend', _figuraHtml(im, true));
  const nueva = fila.lastElementChild;
  crearIconos(nueva);
  if (fig === _elegida) _elegir(nueva);
  _actualizar(origen);
  _actualizar(bloque);
  _senalar(nueva);
  notificar('imagen movida');
  showToast(`Imagen movida de la pregunta ${origen.dataset.qnum} al enunciado compartido`, 'info', {
    accion: { texto: 'Deshacer', alPulsar: () => {
      if (!_puedeDeshacer(nueva, filaOrigen, origen, bloque)) return null;
      nueva.remove();
      if (nueva === _elegida) _elegir(null);
      filaOrigen.insertBefore(fig, _hermanoVigente(siguiente, filaOrigen));
      _actualizar(origen);
      _actualizar(bloque);
      _senalar(fig);
      return fig.querySelector('.q-image-hoja');
    } },
  });
  return true;
}

const _CONTENEDOR = '.editor-card, .bloque-compartido';

// ── La imagen elegida (pestaña «Imagen» de la cinta) ────────────────────

let _elegida = null;
const _alElegir = new Set();
/** `fn` se llama cuando se elige una imagen, se suelta o cambia algo suyo. */
export function alElegirImagen(fn) { _alElegir.add(fn); }

/** {tam, alin, lugar, medidas, delEnunciado, unica} de la imagen elegida, o null. */
export function imagenElegidaAhora() {
  if (!_elegida?.isConnected) return null;
  const im = _imagenDe(_elegida.querySelector('img'));
  const { tam, alin, lugar } = _elegida.dataset;
  return { tam, alin, lugar, medidas: im && medidasDe(im.b64), delEnunciado: !_elegida.closest('.editor-card'), unica: _tarjetas().length < 2 };
}

function _marcar(fig, si) {
  fig.classList.toggle('elegida', si);
  fig.querySelector('.q-image-hoja').setAttribute('aria-pressed', String(si));
}

function _elegir(fig) {
  if (fig === _elegida) return;
  if (_elegida) _marcar(_elegida, false);
  _elegida = fig;
  if (fig) _marcar(fig, true);
  _alElegir.forEach(fn => fn());
}

/** Suelta la imagen elegida (al escribir en un campo, al tocar otra cosa o al volver a dibujar el editor). */
export function soltarImagen() { _elegir(null); }

/** Cambia el tamaño (`tam`), la posición (`alin`) o el lugar (`lugar`) de la imagen elegida. */
export function ajustarImagen(que, valor) {
  const fig = _elegida;
  if (!fig?.isConnected || fig.dataset[que] === valor) return;
  fig.dataset[que] = valor;
  if (que === 'tam') fig.querySelector('img').style.width = _anchoPrevia(_imagenDe(fig.querySelector('img'))?.b64 || '', valor);
  if (que === 'lugar') {
    _filaDe(fig.closest(_CONTENEDOR), valor)[valor === ANTES ? 'append' : 'prepend'](fig);
    _senalar(fig);
  }
  _actualizar(fig.closest(_CONTENEDOR));
  _alElegir.forEach(fn => fn());
}

/** Quita la imagen elegida de su pregunta o de su enunciado (no llegará a Moodle). */
export function quitarElegida() {
  const fig = _elegida;
  const card = fig?.closest(_CONTENEDOR);
  if (!fig || !card) return;
  const fila = fig.parentElement, siguiente = fig.nextSibling;
  fig.remove();
  _elegir(null);
  _actualizar(card);
  (_esEnunciado(card) ? card.querySelector('.compartido-texto') : card).focus({ preventScroll: true });
  notificar('imagen quitada');
  showToast(`Imagen quitada ${_nombre(card, 'de')}`, 'info', {
    accion: { texto: 'Deshacer', alPulsar: () => {
      if (!_puedeDeshacer(fig, fila, card)) return null;
      fila.insertBefore(fig, _hermanoVigente(siguiente, fila));
      _actualizar(card);
      _senalar(fig);
      return fig.querySelector('.q-image-hoja');
    } },
  });
}

export function agregarImagen(btn) {
  btn.closest('.q-images')?.querySelector('.q-image-archivo')?.click();
}

/** «Insertar → Imagen»: en la pregunta (o el enunciado compartido) del campo en que se escribe. */
export function agregarImagenDesde(elemento) {
  elemento.closest(_CONTENEDOR)?.querySelector('.q-image-archivo')?.click();
}

export function imagenElegida(input) {
  const card = input.closest(_CONTENEDOR);
  const archivos = Array.from(input.files || []);
  input.value = '';
  if (card) _agregarArchivos(card, archivos);
}

// ── Archivo → imagen reducida en base64 ─────────────────────────────────

function _base64(blob) {
  return new Promise((ok, mal) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(',')[1] || '');
    r.onerror = () => mal(r.error);
    r.readAsDataURL(blob);
  });
}

function _canvasBlob(canvas, tipo, calidad) {
  return new Promise(ok => canvas.toBlob(ok, tipo, calidad));
}

async function _procesar(archivo) {
  if (!TIPOS_ARCHIVO.test(archivo.type)) throw new Error('Solo imágenes PNG, JPG, GIF o WebP.');
  if (archivo.size > MAX_BYTES_ARCHIVO) throw new Error('La imagen es demasiado grande (máximo 20 MB).');
  const bmp = await createImageBitmap(archivo);
  const escala = Math.min(1, LADO_MAX / Math.max(bmp.width, bmp.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(bmp.width * escala));
  canvas.height = Math.max(1, Math.round(bmp.height * escala));
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#fff'; // sin transparencia: en JPEG saldría negra
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
  bmp.close?.();
  let blob = await _canvasBlob(canvas, 'image/png');
  if (!blob || blob.size > MAX_BYTES_PNG) blob = await _canvasBlob(canvas, 'image/jpeg', 0.85);
  if (!blob || blob.size > MAX_BYTES_IMAGEN) throw new Error('No se pudo reducir la imagen lo suficiente.');
  return { mime: blob.type, b64: await _base64(blob) };
}

async function _agregarArchivos(card, archivos) {
  const fila = _filaDe(card, '');
  if (!fila || !archivos.length) return;
  // Reducir una foto grande tarda: el botón lo dice mientras tanto.
  const btn = card.querySelector('[data-accion="agregarImagen"]');
  const etiqueta = btn?.querySelector('span');
  if (btn) { btn.disabled = true; btn.setAttribute('aria-busy', 'true'); btn.style.minWidth = `${btn.offsetWidth}px`; }
  if (etiqueta) etiqueta.textContent = 'Procesando…';
  const nuevas = [];
  let error = '';
  try {
    for (const archivo of archivos) {
      if (_libres(card) <= 0) {
        error = `Cada pregunta admite hasta ${MAX_POR_PREGUNTA} imágenes, contando las de su enunciado compartido.`;
        break;
      }
      try {
        fila.insertAdjacentHTML('beforeend', _figuraHtml(await _procesar(archivo), _esEnunciado(card)));
        nuevas.push(fila.lastElementChild);
      } catch (e) {
        error = `«${archivo.name}»: ${e?.message || 'no se pudo leer la imagen.'}`;
      }
    }
  } finally {
    if (btn) { btn.disabled = false; btn.removeAttribute('aria-busy'); btn.style.minWidth = ''; }
    if (etiqueta) etiqueta.textContent = 'Agregar imagen';
  }
  if (!nuevas.length) {
    if (error) showToast(error, 'error');
    return;
  }
  crearIconos(fila);
  _actualizar(card);
  _senalar(nuevas[nuevas.length - 1]);
  _elegir(nuevas[nuevas.length - 1]);     // como al insertar una tabla: sus controles salen solos
  notificar('imagen agregada');
  // Un solo aviso con el resultado. Si algo se agregó, no es un error
  // (antes salía en rojo aunque la imagen sí entrara).
  const hecho = nuevas.length === 1 ? `Imagen agregada ${_nombre(card, 'a')}` : `${nuevas.length} imágenes agregadas ${_nombre(card, 'a')}`;
  showToast(error ? `${hecho}. ${error}` : hecho, error ? 'info' : 'success', {
    accion: { texto: 'Deshacer', alPulsar: () => {
      if (!card.isConnected) { _avisoNoSePuedeDeshacer(); return null; }
      nuevas.forEach(f => f.remove());
      if (nuevas.includes(_elegida)) _elegir(null);
      _actualizar(card);
      return btn;
    } },
  });
}

// ── Arrastrar y soltar ──────────────────────────────────────────────────
// Una imagen de otra pregunta o un archivo del equipo, soltados en
// cualquier parte de la tarjeta.

let _arrastrada = null;

function _hayArchivos(e) {
  return Array.from(e.dataTransfer?.types || []).includes('Files');
}

function _sacariaDeLaApp(e) {
  const donde = e.target?.closest ? e.target : e.target?.parentElement;
  return sacariaDeLaApp(e.dataTransfer?.types, !!donde?.closest('input, textarea, [contenteditable="true"]'));
}

export function iniciarArrastreImagenes(container) {
  // Un archivo o un enlace soltado fuera de una tarjeta (o de la zona de subida) haría
  // que la ventana lo abra y se perdería la revisión en curso.
  window.addEventListener('dragover', e => {
    if (!e.defaultPrevented && _sacariaDeLaApp(e)) { e.preventDefault(); e.dataTransfer.dropEffect = 'none'; }
  });
  window.addEventListener('drop', e => { if (_sacariaDeLaApp(e)) e.preventDefault(); });

  // Tocar la imagen la elige; tocar cualquier otra cosa (menos la cinta) la suelta.
  container.addEventListener('click', e => {
    const fig = e.target.closest?.('.q-image');
    if (fig) _elegir(fig);
  });
  // Con el teclado: Entrar o Espacio la elige y lleva a la cinta, que está mucho más arriba (Escape vuelve a la
  // imagen); Suprimir la quita, con su «Deshacer».
  container.addEventListener('keydown', e => {
    if (!e.target.classList?.contains('q-image-hoja') || e.metaKey || e.ctrlKey || e.altKey) return;
    if (!['Enter', ' ', 'Delete', 'Backspace'].includes(e.key)) return;
    e.preventDefault();
    _elegir(e.target.closest('.q-image'));
    if (e.key === 'Delete' || e.key === 'Backspace') quitarElegida();
    else document.querySelector('#cinta-panel-imagen [aria-pressed="true"]')?.focus();
  });
  document.addEventListener('pointerdown', e => {
    if (_elegida && !e.target.closest?.('.q-image, .cinta, .toast')) _elegir(null);
  });
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || !_elegida || e.defaultPrevented) return;
    const boton = _elegida.querySelector('.q-image-hoja');
    if (document.activeElement?.closest('.cinta')) boton.focus();
    _elegir(null);
  });

  // Pegar una imagen copiada (una captura, «Copiar imagen»): entra en la pregunta donde está el cursor. En la fase de
  // captura: el campo con formato se quedaría con ella y no haría nada.
  container.addEventListener('paste', e => {
    const card = e.target.closest?.(_CONTENEDOR);
    const archivos = card ? imagenesPegadas(e.clipboardData) : [];
    if (!archivos.length) return;
    e.preventDefault();
    e.stopPropagation();
    _agregarArchivos(card, archivos);
  }, true);

  container.addEventListener('dragstart', e => {
    const fig = e.target.closest?.('.q-image');
    if (!fig) return;
    _arrastrada = fig;
    fig.classList.add('arrastrando');
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', 'imagen-de-pregunta');
    document.body.classList.add('arrastrando-imagen');
  });
  container.addEventListener('dragend', () => {
    _arrastrada?.classList.remove('arrastrando');
    _arrastrada = null;
    document.body.classList.remove('arrastrando-imagen');
    container.querySelectorAll('.soltar-aqui').forEach(c => c.classList.remove('soltar-aqui'));
  });
  container.addEventListener('dragover', e => {
    const card = e.target.closest?.(_CONTENEDOR);
    if (!card || !(_arrastrada || _hayArchivos(e))) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = _arrastrada ? 'move' : 'copy';
    if (!card.classList.contains('soltar-aqui')) {
      container.querySelectorAll('.soltar-aqui').forEach(c => c.classList.remove('soltar-aqui'));
      if (card !== _arrastrada?.closest(_CONTENEDOR)) card.classList.add('soltar-aqui');
    }
  });
  container.addEventListener('dragleave', e => {
    const card = e.target.closest?.(_CONTENEDOR);
    if (card && !card.contains(e.relatedTarget)) card.classList.remove('soltar-aqui');
  });
  container.addEventListener('drop', e => {
    const card = e.target.closest?.(_CONTENEDOR);
    if (!card) return;
    card.classList.remove('soltar-aqui');
    if (_arrastrada) {
      e.preventDefault();
      if (_esEnunciado(card)) _moverAlEnunciado(_arrastrada, card);
      else _mover(_arrastrada, card);
    } else if (_hayArchivos(e)) {
      e.preventDefault();
      _agregarArchivos(card, Array.from(e.dataTransfer.files));
    }
  });
}
