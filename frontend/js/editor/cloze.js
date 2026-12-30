/**
 * cloze.js — constructor visual de preguntas de completar,
 * para no escribir la sintaxis de corchetes a mano.
 */
import { autoGrowTextareas } from './altos.js';
import { showToast } from '../ui/toast.js';
import { construirClozeDesdeSegmentos, parseClozeSegments } from './cloze-segmentos.js';
import { crearIconos, esc_html } from '../util.js';
import { atributoRico, ricoDe } from './campo-rico.js';
import { cortar, desdePlano, unir } from './texto-rico-logica.js';

// (parseClozeSegments vive en cloze-segmentos.js: es lógica pura con pruebas.)
export { parseClozeSegments };

export function renderClozeBuilder(qIdx, segments) {
  let html = `<div class="cloze-builder" id="cloze-builder-${qIdx}">`;
  html += `<div class="cloze-preview"></div>`;
  let blankNum = 0;
  let textNum = 0;
  segments.forEach((seg) => {
    if (seg.type === 'text') {
      textNum++;
      // Textarea de una sola línea lógica que crece con el texto: antes
      // era un <input> y los fragmentos largos quedaban cortados.
      html += `<div class="cloze-text-row">
        <textarea class="form-input cloze-text-input single-line" rows="1" placeholder="Texto de la pregunta…" aria-label="Fragmento de texto ${textNum}"${atributoRico(seg.rico)}>\n${esc_html(seg.value)}</textarea>
        <button type="button" class="cloze-insert-btn" data-accion="clozeInsertBlank" data-este title="Inserta un espacio en blanco donde esté el cursor"><i data-lucide="plus"></i> Espacio en blanco</button>
      </div>`;
    } else {
      const n = ++blankNum;
      const groupName = `cloze-correct-${qIdx}-${n}`;
      const inputType = seg.multi ? 'checkbox' : 'radio';
      if (seg.escribir) {
        html += espacioDeEscribir(seg.options[0] || '', n);
        return;
      }
      const sinMarca = seg.correctIndices.length === 0;
      html += `<div class="cloze-blank-card${sinMarca ? ' is-unmarked' : ''}" role="group" aria-label="Espacio en blanco ${n}">
        <div class="cloze-blank-header">
          <strong><i data-lucide="circle-dot"></i> Espacio ${n} — marca la opción correcta</strong>
          <button type="button" class="btn btn-icon btn-danger-text" data-accion="clozeRemoveBlank" data-este aria-label="Quitar el espacio ${n}" title="Quitar este espacio">
            <i data-lucide="trash-2" style="width:14px;height:14px;"></i>
          </button>
        </div>
        <p class="cloze-unmarked-note"${sinMarca ? '' : ' hidden'}><i data-lucide="circle-alert" aria-hidden="true"></i> Falta marcar la opción correcta.</p>
        <label class="cloze-multi-toggle">
          <input type="checkbox" class="cloze-multi-checkbox" ${seg.multi ? 'checked' : ''} data-accion-cambio="clozeToggleMulti" data-este />
          Permitir varias respuestas correctas en este espacio
        </label>
        <div class="cloze-options">`;
      seg.options.forEach((opt, oi) => {
        const isChecked = seg.correctIndices.includes(oi);
        html += `<div class="cloze-option-row">
          <input type="${inputType}" name="${groupName}" ${isChecked ? 'checked' : ''} aria-label="La opción ${oi + 1} es correcta" title="Marcar como respuesta correcta" />
          <input type="text" class="form-input cloze-option-input" value="${esc_html(opt)}" placeholder="Opción ${oi + 1}" aria-label="Opción ${oi + 1} del espacio ${n}" />
          <button type="button" class="btn btn-icon btn-danger-text" data-accion="clozeRemoveOption" data-este aria-label="Quitar la opción ${oi + 1}" title="Quitar esta opción">
            <i data-lucide="x" style="width:14px;height:14px;"></i>
          </button>
        </div>`;
      });
      html += `</div>
        <div class="cloze-pie">
          <button type="button" class="btn btn-quiet btn-sm" data-accion="clozeAddOption" data-este><i data-lucide="plus" style="width:13px;height:13px;"></i> Agregar opción</button>
          <button type="button" class="btn btn-quiet btn-sm" data-accion="clozeEscribir" data-este title="El estudiante escribe la respuesta: queda solo la opción marcada"><i data-lucide="pencil-line" style="width:13px;height:13px;"></i> Que la escriba el estudiante</button>
        </div>
      </div>`;
    }
  });
  html += `</div>`;
  return html;
}

/** Un espacio sin lista de opciones: el estudiante escribe la respuesta. */
function espacioDeEscribir(respuesta, n) {
  const falta = !respuesta.trim();
  return `<div class="cloze-blank-card${falta ? ' is-unmarked' : ''}" data-escribir role="group" aria-label="Espacio en blanco ${n}">
    <div class="cloze-blank-header">
      <strong><i data-lucide="pencil-line"></i> Espacio ${n} — el estudiante escribe la respuesta</strong>
      <button type="button" class="btn btn-icon btn-danger-text" data-accion="clozeRemoveBlank" data-este aria-label="Quitar el espacio ${n}" title="Quitar este espacio">
        <i data-lucide="trash-2" style="width:14px;height:14px;"></i>
      </button>
    </div>
    <p class="cloze-unmarked-note"${falta ? '' : ' hidden'}><i data-lucide="circle-alert" aria-hidden="true"></i> Falta la respuesta.</p>
    <input type="text" class="form-input cloze-option-input cloze-escrita" value="${esc_html(respuesta)}" placeholder="Respuesta correcta" aria-label="Respuesta correcta del espacio ${n}" />
    <div class="cloze-pie">
      <button type="button" class="btn btn-quiet btn-sm" data-accion="clozeDarOpciones" data-este><i data-lucide="list" style="width:13px;height:13px;"></i> Dar opciones para elegir</button>
    </div>
  </div>`;
}

function clozeGetBuilder(el) { return el.closest('.cloze-builder'); }

function clozeSegmentIndexOf(builderEl, el) {
  const list = Array.from(builderEl.querySelectorAll(':scope > .cloze-text-row, :scope > .cloze-blank-card'));
  return list.indexOf(el);
}

// Lee el estado actual (ya editado por el usuario) directamente del DOM.
function readClozeSegmentsFromDOM(builderEl) {
  const segments = [];
  builderEl.querySelectorAll(':scope > .cloze-text-row, :scope > .cloze-blank-card').forEach(el => {
    if (el.classList.contains('cloze-text-row')) {
      const campo = el.querySelector('.cloze-text-input');
      segments.push({ type: 'text', value: campo.value, rico: ricoDe(campo) });
    } else if (el.hasAttribute('data-escribir')) {
      const valor = el.querySelector('.cloze-escrita').value;
      segments.push({ type: 'blank', options: [valor], correctIndices: valor.trim() ? [0] : [], multi: false, escribir: true });
    } else {
      const multi = !!el.querySelector('.cloze-multi-checkbox')?.checked;
      const options = [];
      const correctIndices = [];
      el.querySelectorAll('.cloze-option-row').forEach((row, idx) => {
        options.push(row.querySelector('.cloze-option-input').value);
        const marker = row.querySelector('input[type="radio"], input[type="checkbox"]');
        if (marker && marker.checked) correctIndices.push(idx);
      });
      segments.push({ type: 'blank', options, correctIndices, multi });
    }
  });
  return segments;
}

// Marca (o desmarca) cada espacio sin opción correcta elegida, mientras el
// docente edita: sin esto el aviso solo aparecía al volver a dibujar.
function clozeUpdateMarks(builderEl) {
  builderEl.querySelectorAll(':scope > .cloze-blank-card').forEach(card => {
    const sinMarca = card.hasAttribute('data-escribir') ? !card.querySelector('.cloze-escrita').value.trim() : !card.querySelector('.cloze-option-row input[type="radio"]:checked, .cloze-option-row input[type="checkbox"]:checked');
    card.classList.toggle('is-unmarked', sinMarca);
    const nota = card.querySelector('.cloze-unmarked-note');
    if (nota) nota.hidden = !sinMarca;
  });
}

function clozeUpdatePreview(builderEl) {
  const preview = builderEl.querySelector('.cloze-preview');
  if (!preview) return;
  clozeUpdateMarks(builderEl);
  const segments = readClozeSegmentsFromDOM(builderEl);
  let html = '';
  segments.forEach(seg => {
    if (seg.type === 'text') {
      html += esc_html(seg.value);
    } else {
      const correctTexts = seg.correctIndices.map(i => seg.options[i]).filter(t => t && t.trim());
      const label = correctTexts.length ? correctTexts.map(esc_html).join(' + ') : seg.escribir ? '(escribe la respuesta)' : '(elige una opción)';
      html += `<span class="blank-tag">${label} <i data-lucide="${seg.escribir ? 'pencil-line' : seg.multi ? 'list-checks' : 'chevron-down'}"></i></span>`;
    }
  });
  preview.innerHTML = html.trim() ? html : '<em>Escribe el enunciado de la pregunta…</em>';
  if (preview.querySelector('[data-lucide]')) crearIconos(preview);
}

// Cambia un espacio de "una sola respuesta correcta" (radio) a "varias"
// (casillas) o viceversa. Al volver a "una sola" se conserva únicamente
// la primera opción que estuviera marcada, para no dejar el estado ambiguo.
export function clozeToggleMulti(checkbox) {
  const builderEl = clozeGetBuilder(checkbox);
  const card = checkbox.closest('.cloze-blank-card');
  const segments = readClozeSegmentsFromDOM(builderEl);
  const idx = clozeSegmentIndexOf(builderEl, card);
  const seg = segments[idx];
  seg.multi = checkbox.checked;
  if (!seg.multi && seg.correctIndices.length > 1) {
    seg.correctIndices = [seg.correctIndices[0]];
  }
  clozeRerender(builderEl, segments, { i: idx, sel: '.cloze-multi-checkbox' });
}

/** Con `medir: false`, quien dibuja muchos a la vez ajusta los altos de todos después (renderEditor). */
export function initClozeBuilder(builderEl, { medir = true } = {}) {
  if (medir) autoGrowTextareas(builderEl.querySelectorAll('textarea'));
  if (builderEl.dataset.bound) { clozeUpdatePreview(builderEl); return; }
  builderEl.addEventListener('input', () => clozeUpdatePreview(builderEl));
  builderEl.addEventListener('change', () => clozeUpdatePreview(builderEl));
  builderEl.dataset.bound = '1';
  clozeUpdatePreview(builderEl);
}

// Vuelve a dibujar el constructor y devuelve el foco al control equivalente:
// `foco = { i, sel, n }` es el segmento `i`, el control `sel` dentro de él y
// cuál de ellos (`n`; -1 = el último). Sin esto, cada botón (Agregar opción,
// Quitar, Espacio en blanco) dejaba el foco en <body> y el teclado o el
// lector de pantalla perdían su lugar.
function clozeRerender(builderEl, segments, foco = null) {
  const qIdx = builderEl.id.replace('cloze-builder-', '');
  const temp = document.createElement('div');
  temp.innerHTML = renderClozeBuilder(qIdx, segments);
  const newBuilderEl = temp.firstElementChild;
  builderEl.replaceWith(newBuilderEl);
  crearIconos(newBuilderEl);
  initClozeBuilder(newBuilderEl);
  if (foco) clozeRestoreFocus(newBuilderEl, foco);
}

function clozeRestoreFocus(builderEl, { i, sel, n = 0 }) {
  const lista = Array.from(builderEl.querySelectorAll(':scope > .cloze-text-row, :scope > .cloze-blank-card'));
  const seg = lista[Math.min(Math.max(i, 0), lista.length - 1)];
  if (!seg) return;
  const controles = seg.querySelectorAll(sel);
  const destino = controles[n < 0 ? controles.length - 1 : Math.min(n, controles.length - 1)];
  if (destino) destino.focus({ preventScroll: true });
}

export function clozeInsertBlank(btn) {
  const builderEl = clozeGetBuilder(btn);
  const row = btn.closest('.cloze-text-row');
  const input = row.querySelector('.cloze-text-input');
  const pos = input.selectionStart != null ? input.selectionStart : input.value.length;
  const before = input.value.slice(0, pos);
  const after = input.value.slice(pos);
  const segments = readClozeSegmentsFromDOM(builderEl);
  const idx = clozeSegmentIndexOf(builderEl, row);
  const doc = ricoDe(input);
  segments[idx] = { type: 'text', value: before, rico: doc && cortar(doc, 0, pos) };
  segments.splice(idx + 1, 0,
    { type: 'blank', options: ['', ''], correctIndices: [], multi: false },     // vacío y sin marcar: lo escribe el docente
    { type: 'text', value: after, rico: doc && cortar(doc, pos, input.value.length) }
  );
  // El foco va a la primera opción del espacio nuevo, listo para escribirla.
  clozeRerender(builderEl, segments, { i: idx + 1, sel: '.cloze-option-input' });
}

export function clozeRemoveBlank(btn) {
  const builderEl = clozeGetBuilder(btn);
  const card = btn.closest('.cloze-blank-card');
  const segments = readClozeSegmentsFromDOM(builderEl);
  const idx = clozeSegmentIndexOf(builderEl, card);
  const prev = segments[idx - 1], next = segments[idx + 1];
  if (prev && prev.type === 'text' && next && next.type === 'text') {
    if (prev.rico || next.rico) prev.rico = unir(prev.rico || desdePlano(prev.value), next.rico || desdePlano(next.value));
    prev.value = prev.value + next.value;
    segments.splice(idx, 2);
  } else {
    segments.splice(idx, 1);
  }
  if (segments.length === 0) segments.push({ type: 'text', value: '' });
  // El foco pasa al fragmento de texto que quedó en su lugar (el que se unió).
  clozeRerender(builderEl, segments, { i: Math.max(idx - 1, 0), sel: 'textarea, [data-accion="clozeRemoveBlank"]' });
}

export function clozeAddOption(btn) {
  const builderEl = clozeGetBuilder(btn);
  const card = btn.closest('.cloze-blank-card');
  const segments = readClozeSegmentsFromDOM(builderEl);
  const idx = clozeSegmentIndexOf(builderEl, card);
  segments[idx].options.push('');
  clozeRerender(builderEl, segments, { i: idx, sel: '.cloze-option-input', n: -1 });
}

/** De escribir a elegir: la respuesta que había queda como la opción correcta y se abre otra para escribirla. */
export function clozeDarOpciones(btn) {
  const builderEl = clozeGetBuilder(btn);
  const segments = readClozeSegmentsFromDOM(builderEl);
  const idx = clozeSegmentIndexOf(builderEl, btn.closest('.cloze-blank-card'));
  const { options, correctIndices } = segments[idx];
  segments[idx] = { type: 'blank', options: [options[0], ''], correctIndices, multi: false };
  clozeRerender(builderEl, segments, { i: idx, sel: '.cloze-option-input', n: options[0].trim() ? 1 : 0 });
}

/** De elegir a escribir: queda la opción marcada (si no hay ninguna, el campo vacío). No borra una lista escrita sin avisar. */
export function clozeEscribir(btn) {
  const builderEl = clozeGetBuilder(btn);
  const segments = readClozeSegmentsFromDOM(builderEl);
  const idx = clozeSegmentIndexOf(builderEl, btn.closest('.cloze-blank-card'));
  const antes = segments[idx];
  if (antes.correctIndices.length > 1) {
    showToast('Deja marcada una sola respuesta: es la que escribirá el estudiante', 'info');
    return;
  }
  const llenas = antes.options.filter(o => o.trim()).length;
  if (llenas > 1 && !antes.correctIndices.length) {
    showToast('Marca primero la opción correcta: es la que escribirá el estudiante', 'info');
    return;
  }
  const respuesta = antes.correctIndices.length ? antes.options[antes.correctIndices[0]] : (antes.options.find(o => o.trim()) || '');
  segments[idx] = { type: 'blank', options: [respuesta], correctIndices: respuesta.trim() ? [0] : [], multi: false, escribir: true };
  clozeRerender(builderEl, segments, { i: idx, sel: '.cloze-escrita' });
  if (llenas < 2) return;
  const nuevo = document.getElementById(builderEl.id);
  showToast('Se quitaron las demás opciones: el estudiante escribirá la respuesta', 'info', {
    accion: { texto: 'Deshacer', alPulsar: () => {
      const ahora = nuevo?.isConnected ? readClozeSegmentsFromDOM(nuevo) : [];
      // Si mientras tanto se cambió ese espacio o se quitó, no se pisa lo nuevo.
      if (!ahora[idx]?.escribir || ahora[idx].options[0] !== respuesta || ahora.length !== segments.length) {
        showToast('Ya no se puede deshacer: el espacio cambió', 'info');
        return null;
      }
      ahora[idx] = antes;
      clozeRerender(nuevo, ahora, { i: idx, sel: '.cloze-option-input' });
      return null;
    } },
  });
}

export function clozeRemoveOption(btn) {
  const builderEl = clozeGetBuilder(btn);
  const card = btn.closest('.cloze-blank-card');
  const row = btn.closest('.cloze-option-row');
  const segments = readClozeSegmentsFromDOM(builderEl);
  const idx = clozeSegmentIndexOf(builderEl, card);
  if (segments[idx].options.length <= 2) {
    showToast('Una lista necesita al menos 2 opciones. Si no quieres dar opciones, usa «Que la escriba el estudiante»', 'info');
    return;
  }
  const optIdx = Array.from(card.querySelectorAll('.cloze-option-row')).indexOf(row);
  const seg = segments[idx];
  seg.options.splice(optIdx, 1);
  seg.correctIndices = seg.correctIndices
    .filter(i => i !== optIdx)
    .map(i => (i > optIdx ? i - 1 : i));
  // Si se quitó la opción que estaba marcada, el espacio queda sin marcar
  // (no se elige otra por el docente): tendrá que elegir la correcta.
  clozeRerender(builderEl, segments, { i: idx, sel: '[data-accion="clozeRemoveOption"]', n: optIdx });
}

// Reconstruye el texto "[A: opt1 / opt2]", la clave de respuesta que el
// backend espera y la estructura de cada hueco (opciones como lista y
// correctas por posición: una opción como "10 / 2" o "x | y" no se parte al
// volver a leerla), a partir del estado actual del builder. Varias respuestas
// correctas para un mismo espacio se unen con " | " en la clave — eso es lo
// que hace que el backend elija MULTIRESPONSE_S en vez de MULTICHOICE_S al
// generar el XML. La construcción es lógica pura: cloze-segmentos.js.
export function clozeBuildTextAndAnswer(builderEl) {
  return construirClozeDesdeSegmentos(readClozeSegmentsFromDOM(builderEl));
}
