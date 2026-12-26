/**
 * original.js — «Revisión con el original»: un modal con el recorte de la página
 * del documento donde está la pregunta, y junto a él la respuesta que propone la
 * app, de dónde salió y, si conviene revisarla, el motivo.
 *
 * Se abre desde el chip «Pág. N» de cada tarjeta (solo si el servidor conserva el
 * PDF de esta sesión: ver backend/originales.py; en el Historial, con Word o TXT el
 * chip es solo informativo). El recorte lo dibuja el servidor bajo demanda: aquí no
 * se guarda ninguna imagen. Con un Word (3.26) no hay páginas: el servidor manda los
 * párrafos, tablas e imágenes de la pregunta (con las marcas de color del docente) y
 * aquí se dibujan con el DOM (nunca con innerHTML: el texto es del documento). Dentro del modal se pasa a la pregunta anterior o
 * siguiente (y a la anterior o siguiente «para revisar») sin cerrarlo; Esc lo cierra.
 */
import { apiFetch } from '../api.js';
import { collectEditorData } from '../editor/tarjetas.js';
import { resumenDe, abrirTarjeta } from '../editor/plegado.js';
import { scrollToEditorCard } from '../editor/panel.js';
import { origenHtml, requiereRevision, revisionHtml } from '../editor/procedencia.js';
import { estado } from '../estado.js';
import { crearIconos } from '../util.js';
import { abrirModal, cerrarModal } from './modales.js';
import { anchoReal } from './densidad.js';
import { bloquesDe, CONTEXTO_WORD, paginaDe, recuadroValido, urlDocumento, urlOriginal, vecino, zoomVecino } from './original-logica.js';

const $ = id => document.getElementById(id);

const esWord = () => estado.originalTipo === 'docx';

// Lo que el modal tiene a la vista ahora. Se arma al abrirlo (con lo que hay en el
// editor en ese momento) y no cambia mientras está abierto: el fondo está inerte.
let ctx = null; // { cards, datos: [{ card, q, key, pagina, recuadro }], pos, vista, zoom, peticion, url }

function _tarjetasVisibles() {
  return Array.from(document.querySelectorAll('#editor-questions-container .editor-card'))
    .filter(c => c.style.display !== 'none');
}

function _armarContexto(cardInicial) {
  const todas = Array.from(document.querySelectorAll('#editor-questions-container .editor-card'));
  const { questions, answer_key } = collectEditorData({ conImagenes: false });
  const datos = _tarjetasVisibles().map(card => {
    const i = todas.indexOf(card);
    const q = questions[i];
    const data = (q && q.data) || {};
    return { card, q, key: q ? answer_key[q.num] : null, pagina: paginaDe(data), recuadro: recuadroValido(data.recuadro) ? data.recuadro : null, bloques: bloquesDe(data) };
  });
  const pos = Math.max(0, datos.findIndex(d => d.card === cardInicial));
  return { datos, pos, vista: 'recorte', zoom: 1, peticion: 0, url: null };
}

/** Acción del chip «Pág. N» (data-accion="verOriginal"). */
export function verOriginal(btn) {
  const card = btn.closest('.editor-card');
  if (!card || !estado.originalId) return;
  ctx = _armarContexto(card);
  abrirModal($('modal-original'), { foco: $('orig-cerrar'), onClose: _alCerrar });
  _mostrar();
}

function _alCerrar() {
  _soltarImagen();
  const d = ctx && ctx.datos[ctx.pos];
  ctx = null;
  // El docente queda en la última pregunta que miró, abierta y a la vista.
  if (d && d.card.isConnected) {
    abrirTarjeta(d.card);
    scrollToEditorCard(d.card, { enfocar: true });
  }
}

function _soltarImagen() {
  const img = $('orig-imagen');
  if (img && img.dataset.objeto) URL.revokeObjectURL(img.dataset.objeto);
  if (img) { img.removeAttribute('src'); delete img.dataset.objeto; img.hidden = true; }
  const doc = $('orig-doc');
  if (doc) { doc.replaceChildren(); doc.hidden = true; }
}

function _estadoImagen(texto, { error = false } = {}) {
  const el = $('orig-estado');
  el.hidden = !texto;
  el.textContent = texto || '';
  el.classList.toggle('es-error', error);
}

function _marcas() {
  return ctx.datos.map(d => d.card.dataset.review === '1' || !!(d.q && requiereRevision(d.q.data, d.q.type)));
}

function _actualizarPie() {
  const marcas = _marcas();
  const hay = (delta, solo) => vecino(marcas, ctx.pos, delta, solo) >= 0;
  $('orig-ant').disabled = !hay(-1, false);
  $('orig-sig').disabled = !hay(1, false);
  $('orig-ant-rev').disabled = !hay(-1, true);
  $('orig-sig-rev').disabled = !hay(1, true);
}

function _mostrar() {
  const d = ctx.datos[ctx.pos];
  const q = d.q;
  const tipo = q ? q.type : '';
  const word = esWord();
  $('orig-titulo').textContent = `Pregunta ${q ? q.num : ctx.pos + 1}${!word && d.pagina ? ` · Pág. ${d.pagina}` : ''}`;
  $('orig-posicion').textContent = `${ctx.pos + 1} de ${ctx.datos.length}`;

  // La respuesta que propone la app, de dónde salió y por qué revisarla (lo mismo que dice su tarjeta).
  const r = resumenDe(d.card, { largoEnunciado: 400, largoRespuesta: 300 });
  $('orig-enunciado').textContent = r.enunciado || 'Sin enunciado';
  const resp = $('orig-respuesta');
  resp.textContent = tipo === 'essay' ? 'Respuesta abierta: se califica a mano en Moodle.'
    : (r.falta ? 'Sin respuesta marcada todavía.' : r.respuesta);
  resp.classList.toggle('falta', !!r.falta && tipo !== 'essay');
  const motivos = d.card.dataset.motivo ? d.card.dataset.motivo.split(' · ') : [];
  // Si la marca ya dice que fue la IA, la etiqueta de origen lo repetiría.
  const loDiceLaMarca = motivos.length && ['ia', 'sugerida'].includes(q?.data?.origen_respuesta);
  $('orig-chips').innerHTML = (loDiceLaMarca ? '' : origenHtml(q && q.data, tipo)) + revisionHtml(motivos);
  crearIconos($('orig-chips'));

  if (word) { _mostrarWord(d); return; }
  // Recorte o página completa. Sin recuadro solo hay página completa.
  $('orig-zoom-menos').parentElement.hidden = false;
  $('orig-vista-recorte').textContent = 'Recorte';
  $('orig-vista-pagina').textContent = 'Página completa';
  $('orig-vista-pagina').title = '';
  $('orig-vista-pagina').disabled = false;
  const conRecuadro = !!d.recuadro;
  if (!conRecuadro) ctx.vista = 'pagina';
  $('orig-vista-recorte').disabled = !conRecuadro;
  $('orig-vista-recorte').title = conRecuadro ? '' : 'No se pudo ubicar esta pregunta dentro de la página: se muestra la página completa.';
  $('orig-vista-recorte').setAttribute('aria-pressed', ctx.vista === 'recorte' ? 'true' : 'false');
  $('orig-vista-pagina').setAttribute('aria-pressed', ctx.vista === 'pagina' ? 'true' : 'false');
  // El zoom agranda la imagen (el servidor la dibuja a esa resolución): el visor se desplaza.
  $('orig-imagen').style.width = `${ctx.zoom * 100}%`;
  $('orig-zoom-etiqueta').textContent = `${Math.round(ctx.zoom * 100)} %`;
  $('orig-zoom-menos').disabled = ctx.zoom <= 1;
  $('orig-zoom-mas').disabled = ctx.zoom >= 3;
  $('orig-nota').hidden = conRecuadro;
  _actualizarPie();
  _pedirImagen();
}

// Un Word: sin páginas ni zoom. «Recorte» = los párrafos de la pregunta; «Con lo de alrededor» suma
// los de antes y después. Sin ubicación (el enunciado no se encontró) se dice y no se adivina.
function _mostrarWord(d) {
  const conLugar = !!d.bloques;
  if (!conLugar) ctx.vista = 'pagina';
  $('orig-zoom-menos').parentElement.hidden = true;
  $('orig-vista-recorte').textContent = 'Recorte';
  $('orig-vista-pagina').textContent = 'Con lo de alrededor';
  $('orig-vista-recorte').disabled = !conLugar;
  $('orig-vista-pagina').disabled = !conLugar;
  $('orig-vista-recorte').title = conLugar ? '' : 'No se pudo ubicar esta pregunta dentro del documento.';
  $('orig-vista-recorte').setAttribute('aria-pressed', ctx.vista === 'recorte' ? 'true' : 'false');
  $('orig-vista-pagina').setAttribute('aria-pressed', ctx.vista === 'pagina' ? 'true' : 'false');
  $('orig-nota').hidden = true;
  _actualizarPie();
  _pedirDocumento();
}

async function _pedirDocumento() {
  const d = ctx.datos[ctx.pos];
  const mia = ++ctx.peticion;
  _soltarImagen();
  if (!d.bloques) {
    _estadoImagen('No se pudo ubicar esta pregunta dentro del documento de Word: búscala por su enunciado. '
      + 'Pasa cuando el enunciado cambió respecto al documento o la pregunta está dentro de una tabla.', { error: true });
    return;
  }
  _estadoImagen('Cargando el original…');
  try {
    const res = await apiFetch(urlDocumento(estado.originalId, d.bloques, ctx.vista === 'pagina' ? CONTEXTO_WORD : 0));
    if (!ctx || mia !== ctx.peticion) return; // el docente ya pasó a otra
    if (!res.ok) {
      const datos = await res.json().catch(() => ({}));
      _estadoImagen(typeof datos.detail === 'string' ? datos.detail : 'No se pudo cargar el original.', { error: true });
      return;
    }
    const datos = await res.json();
    if (!ctx || mia !== ctx.peticion) return;
    _dibujarDocumento(datos);
    _estadoImagen('');
    $('orig-visor').scrollTop = 0;
    const primero = $('orig-doc').querySelector('.orig-dentro');
    if (primero && ctx.vista === 'pagina') primero.scrollIntoView({ block: 'center' });
  } catch (e) {
    if (!ctx || mia !== ctx.peticion) return;
    _estadoImagen('No se pudo conectar con la aplicación para cargar el original.', { error: true });
  }
}

/** Los párrafos (con sus marcas), tablas e imágenes; los de la pregunta resaltados. Todo con textContent. */
function _dibujarDocumento(datos) {
  const raiz = $('orig-doc');
  raiz.replaceChildren();
  const tramos = (padre, lista) => {
    for (const [texto, marca] of lista || []) {
      const s = document.createElement('span');
      if (marca) s.className = `orig-m orig-m-${marca}`;
      s.textContent = String(texto);
      padre.append(s);
    }
  };
  const imagenes = (padre, ids) => {
    for (const n of ids || []) {
      const url = datos.imagenes && datos.imagenes[String(n)];
      if (typeof url !== 'string' || !url.startsWith('data:image/jpeg;base64,')) continue;
      const img = document.createElement('img');
      img.className = 'orig-doc-imagen';
      img.alt = 'Imagen del documento original';
      img.src = url;
      padre.append(img);
    }
  };
  datos.bloques.forEach((b, k) => {
    const i = datos.primero + k;
    const dentro = i >= datos.desde && i <= datos.hasta;
    let el;
    if (b.t) {
      el = document.createElement('table');
      el.className = 'orig-doc-tabla';
      for (const fila of b.t) {
        const tr = el.insertRow();
        for (const celda of fila) tramos(tr.insertCell(), celda);
      }
    } else {
      el = document.createElement('p');
      el.className = 'orig-doc-parrafo';
      tramos(el, b.p);
      if (!el.textContent.trim() && !(b.i || []).length) el.classList.add('orig-vacio');
    }
    el.classList.add(dentro ? 'orig-dentro' : 'orig-fuera');
    imagenes(el, b.i);
    raiz.append(el);
  });
  raiz.hidden = false;
}

async function _pedirImagen() {
  const d = ctx.datos[ctx.pos];
  const mia = ++ctx.peticion;
  _soltarImagen();
  if (!d.pagina) {
    _estadoImagen('Esta pregunta no tiene una página del original asociada.', { error: true });
    return;
  }
  _estadoImagen('Cargando el original…');
  try {
    const res = await apiFetch(urlOriginal(estado.originalId, d.pagina,
      { vista: ctx.vista, recuadro: d.recuadro, zoom: ctx.zoom, ancho: anchoReal($('orig-visor').clientWidth * ctx.zoom, window.devicePixelRatio) }));
    if (!ctx || mia !== ctx.peticion) return; // el docente ya pasó a otra
    if (!res.ok) {
      const datos = await res.json().catch(() => ({}));
      _estadoImagen(typeof datos.detail === 'string' ? datos.detail : 'No se pudo cargar el original.', { error: true });
      return;
    }
    const blob = await res.blob();
    if (!ctx || mia !== ctx.peticion) return;
    const img = $('orig-imagen');
    const url = URL.createObjectURL(blob);
    img.dataset.objeto = url;
    img.alt = `${ctx.vista === 'recorte' ? 'Recorte de la pregunta' : 'Página completa'} ${d.q ? d.q.num : ''} en la página ${d.pagina} del documento original`;
    img.src = url;
    img.hidden = false;
    _estadoImagen('');
    $('orig-visor').scrollTop = 0;
    // En la página completa la vista baja sola hasta la pregunta (como con un Word).
    if (ctx.vista === 'pagina' && d.recuadro) {
      await img.decode().catch(() => {});
      if (!ctx || mia !== ctx.peticion) return;
      const visor = $('orig-visor');   // (con getBoundingClientRect: `offsetTop` depende de quién sea el padre posicionado)
      const arriba = img.getBoundingClientRect().top - visor.getBoundingClientRect().top + visor.scrollTop;
      visor.scrollTop = Math.max(0, arriba + img.clientHeight * d.recuadro[1] - 24);
    }
  } catch (e) {
    if (!ctx || mia !== ctx.peticion) return;
    _estadoImagen('No se pudo conectar con la aplicación para cargar el original.', { error: true });
  }
}

function _ir(delta, solo = false) {
  const i = vecino(_marcas(), ctx.pos, delta, solo);
  if (i < 0) return;
  ctx.pos = i;
  _mostrar();
}

/** Registra los botones del modal (una sola vez, desde app.js). */
export function iniciarOriginal() {
  const modal = $('modal-original');
  if (!modal) return;
  $('orig-cerrar').addEventListener('click', () => cerrarModal(modal));
  modal.addEventListener('click', e => { if (e.target === modal) cerrarModal(modal); });
  $('orig-ant').addEventListener('click', () => _ir(-1));
  $('orig-sig').addEventListener('click', () => _ir(1));
  $('orig-ant-rev').addEventListener('click', () => _ir(-1, true));
  $('orig-sig-rev').addEventListener('click', () => _ir(1, true));
  $('orig-vista-recorte').addEventListener('click', () => { if (ctx) { ctx.vista = 'recorte'; _mostrar(); } });
  $('orig-vista-pagina').addEventListener('click', () => { if (ctx) { ctx.vista = 'pagina'; _mostrar(); } });
  $('orig-zoom-menos').addEventListener('click', () => { if (ctx) { ctx.zoom = zoomVecino(ctx.zoom, -1); _mostrar(); } });
  $('orig-zoom-mas').addEventListener('click', () => { if (ctx) { ctx.zoom = zoomVecino(ctx.zoom, 1); _mostrar(); } });
  // Flechas: de una pregunta a otra (acción de teclado: sin animación).
  modal.addEventListener('keydown', e => {
    if (!ctx || e.ctrlKey || e.metaKey || e.altKey || e.target.closest('input, textarea, select')) return;
    if (e.key === 'ArrowLeft') { e.preventDefault(); _ir(-1, e.shiftKey); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); _ir(1, e.shiftKey); }
  });
}
