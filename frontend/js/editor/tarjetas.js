/**
 * tarjetas.js — dibuja cada pregunta del editor y vuelve a leerla del DOM.
 */
import { autoGrowTextarea, autoGrowTextareas } from './altos.js';
import { claveDeOpcionMultiple, letrasCorrectasPorIndice } from './respuesta-indices.js';
import { clozeBuildTextAndAnswer, initClozeBuilder, parseClozeSegments, renderClozeBuilder } from './cloze.js';
import { buildReviewRail, scrollToEditorCard } from './panel.js';
import { abiertasEnOrden, aplicarPlegado } from './plegado.js';
import { prepararCinta } from './barra-formato.js';
import { panelDeBuscar } from './buscar.js';
import { datosDeFilas, filasConDistractores } from './emparejamiento-logica.js';
import { ordenarHtml, prepararOrdenar, estadoDeOrden } from './ordenar.js';
import { datosDeFilas as datosDeOrden } from './ordenar-logica.js';
import { abrirGrupoHtml, cerrarGrupoHtml, grupoPendienteHtml, hayCompartidoEnMarcha, prepararCompartidos, reiniciarCompartidos } from './compartido.js';
import { heredarContexto, marcarImagenesComunes, tramosCompartidos } from './compartido-logica.js';
import { atributoRico, ponerRico, prepararCamposRicos, ricoDe } from './campo-rico.js';
import { coincide, conservarFormato, enumerar, validar } from './texto-rico-logica.js';
import { movimientosDe } from './orden-logica.js';
import { _editorTotalPoints, sincronizarPanelPuntos } from './puntos-ui.js';
import { apiFetch } from '../api.js';
import { MAX_POR_PREGUNTA, imagenesAntesHtml, imagenesDeTarjeta, imagenesHtml, prepararImagenes } from './imagenes.js';
import { estado, notificar } from '../estado.js';
import { autoDistributePoints, fmtPoints, puntajeComunDe, puntosEnMoodle, leerPuntos } from '../puntos.js';
import { pintarDatosExamen } from './datos-examen.js';
import { MAX_OPCIONES, MIN_OPCIONES, conOpcionNueva, preguntaEnBlanco, sinOpcion } from './nuevo-logica.js';
import { showToast } from '../ui/toast.js';
import { crearIconos, esc_html, findClozeBrackets, humanizeSkipReason, scrollBehavior, splitAnswers } from '../util.js';
import { fraseDeComprobadas, frasesVigentes, huellaRevision } from './revision-logica.js';
import { avisosVigentes, copiaSinImagenes, firmaRespuesta, marcarSiCambio, motivosDeRevision, paginaHtml, respuestaCambio, revisionHtml, textosDe } from './procedencia.js';
import { pedirClaveSiFalta } from '../ui/clave.js';

// estado.currentParseResult es la única fuente de datos que usa renderEditor()
// para redibujar TODAS las tarjetas de golpe (al añadir una pregunta, o
// tras un reintento de generación fallido). Como nada más lo actualiza
// mientras el usuario edita o borra tarjetas a mano, hay que resincronizarlo
// con lo que de verdad hay en el DOM justo antes de cada re-render — si no,
// un renderEditor() puede "resucitar" preguntas que ya se habían borrado
// (estado.currentParseResult seguía teniendo la lista vieja completa) o revertir
// ediciones en curso a su texto original sin editar.
export function syncParseResultFromDOM() {
  const existingCards = document.querySelectorAll('.editor-card');
  // skipped_questions/completeness_notice/color_marks_notice no viven en
  // el DOM (son solo informativos, de la respuesta original de
  // /api/parse) — collectEditorData() no los conoce, así que se
  // preservan del estado anterior para que el aviso no desaparezca solo
  // por haber añadido o borrado una pregunta.
  const prevSkipped = estado.currentParseResult ? estado.currentParseResult.skipped_questions : undefined;
  const prevNotice = estado.currentParseResult ? estado.currentParseResult.completeness_notice : undefined;
  const prevColorNotice = estado.currentParseResult ? estado.currentParseResult.color_marks_notice : undefined;
  const prevEscaneado = estado.currentParseResult ? estado.currentParseResult.escaneado : undefined;
  const prevImportado = estado.currentParseResult ? estado.currentParseResult.importado : undefined;
  const prevPendiente = estado.currentParseResult ? estado.currentParseResult.compartido_pendiente : undefined;
  estado.currentParseResult = existingCards.length > 0
    ? collectEditorData()
    : { questions: [], answer_key: {} };
  if (prevSkipped) estado.currentParseResult.skipped_questions = prevSkipped;
  if (prevNotice) estado.currentParseResult.completeness_notice = prevNotice;
  if (prevColorNotice) estado.currentParseResult.color_marks_notice = prevColorNotice;
  if (prevEscaneado) estado.currentParseResult.escaneado = prevEscaneado;
  if (prevImportado) estado.currentParseResult.importado = prevImportado;
  if (prevPendiente) estado.currentParseResult.compartido_pendiente = prevPendiente;
}

// Borrar una pregunta ya no es definitivo: el aviso ofrece "Deshacer"
// durante 6 s y la devuelve a su lugar. Solo se guarda LA pregunta borrada
// (con su clave): al deshacer se vuelve a leer el editor tal como está
// AHORA y se reinserta esa pregunta, así que lo que se editó en las demás
// durante esos segundos no se pierde (antes se restauraba una foto de todo
// el examen y esas ediciones desaparecían).
export function deleteQuestionCard(btn) {
  const card = btn.closest('.editor-card');
  if (card) {
    syncParseResultFromDOM();
    const pos = Array.from(document.querySelectorAll('.editor-card')).indexOf(card);
    // Estos objetos no se vuelven a tocar: cada sync arma objetos nuevos.
    const borrada = estado.currentParseResult.questions[pos];
    const claveBorrada = borrada ? estado.currentParseResult.answer_key[borrada.num] : null;
    // Dónde está la tarjeta en la pantalla: tras borrarla, la que ocupe su lugar queda ahí mismo.
    const alturaAntes = card.getBoundingClientRect().top;
    card.remove();
    syncParseResultFromDOM();
    // Vuelve a dibujar TODAS las tarjetas restantes (mismo patrón que
    // addNewQuestion/recoverSkippedQuestion) para que sus data-idx queden
    // al día con el array ya reindexado. Sin esto, borrar una SEGUNDA
    // tarjeta (sin que medie otro render de por medio) usaba el data-idx
    // viejo contra el array ya más corto, y una tarjeta se quedaba con
    // metadatos (color_review_hint, low_confidence, answer_from_marks) de
    // OTRA pregunta distinta a la que en verdad muestra en pantalla.
    renderEditor(estado.currentParseResult);
    notificar('pregunta borrada');
    // El foco pasa a la tarjeta que ocupó su lugar (o a la anterior).
    const cards = document.querySelectorAll('.editor-card');
    const heredera = cards[pos];           // la que quedó en su lugar (si era la última, no hay)
    const ultima = cards[cards.length - 1];
    // «auto» es salto instantáneo (la página no usa scroll suave): vale en WebKit, que es el motor de la app.
    // Se repite un fotograma después: si el motor termina de acomodar la altura más tarde, la vista no se corre.
    const reanclar = () => {
      const ref = heredera && heredera.isConnected ? heredera.getBoundingClientRect().top
        : ultima && ultima.isConnected ? ultima.getBoundingClientRect().bottom : null;
      if (ref !== null && Math.abs(ref - alturaAntes) > 1) window.scrollBy({ top: ref - alturaAntes, behavior: 'auto' });
    };
    reanclar();
    requestAnimationFrame(reanclar);
    cards[Math.min(pos, cards.length - 1)]?.focus({ preventScroll: true });
    showToast(`Pregunta ${pos + 1} borrada`, 'info', {
      accion: { texto: 'Deshacer', alPulsar: () => {
        if (!borrada) return null;
        syncParseResultFromDOM();
        const res = estado.currentParseResult;
        const donde = Math.min(pos, res.questions.length);
        const abiertas = abiertasEnOrden();
        abiertas.splice(donde, 0, true);
        res.questions.splice(donde, 0, borrada);
        // Se renumera todo: la clave va por número de pregunta.
        const nuevaClave = {};
        res.questions.forEach((q, i) => {
          const clave = q === borrada ? claveBorrada : res.answer_key[q.num];
          q.num = i + 1;
          if (clave) nuevaClave[i + 1] = clave;
        });
        res.answer_key = nuevaClave;
        renderEditor(res, { abiertas });
        const back = document.querySelectorAll('.editor-card')[donde];
        if (back) scrollToEditorCard(back, { enfocar: true });
        showToast(`Pregunta ${pos + 1} restaurada`, 'info');
      } },
    });
  }
}

export function addNewQuestion(type) {
  syncParseResultFromDOM();
  const nextNum = document.querySelectorAll('.editor-card').length + 1;
  const nueva = crearPreguntaNueva(type, nextNum);
  if (!nueva) return;

  estado.currentParseResult.questions.push(nueva.pregunta);
  estado.currentParseResult.answer_key[nextNum] = nueva.clave;

  renderEditor(estado.currentParseResult);
  showToast(`Pregunta ${nextNum} (${QUESTION_TYPE_LABEL_MAP[type] || type}) agregada`);
  irAPreguntaNueva(nextNum);
}

/** { pregunta, clave } de una pregunta nueva, con sus puntos; null si no se puede. Se llama con el editor ya leído.
 * Llega vacía y sin respuesta: la app no pone texto ni respuestas por el docente. */
export function crearPreguntaNueva(type, nextNum) {
  const vacia = preguntaEnBlanco(type, nextNum);
  if (!vacia) return null;
  const newQ = vacia.pregunta;

  // Puntaje default para la pregunta nueva: el promedio de lo que ya
  // vale el resto (o un reparto equitativo si todavía no hay ninguna)
  // — nunca se recalculan las demás por el simple hecho de agregar una,
  // para no pisar ediciones manuales previas.
  const existingPoints = estado.currentParseResult.questions.map(q => Number(q.points) || 0).filter(p => p > 0);
  newQ.points = existingPoints.length
    ? Math.round((existingPoints.reduce((a, b) => a + b, 0) / existingPoints.length) * 100) / 100
    : Math.round((estado.currentUploadMetadata.total_points / (estado.currentParseResult.questions.length + 1)) * 100) / 100;
  // «Completar» vale puntos enteros (Moodle no admite decimales en sus huecos).
  if (type === 'cloze') newQ.points = puntosEnMoodle(newQ.data.text, newQ.points).enMoodle;

  return { pregunta: newQ, clave: vacia.clave };
}

// Lleva a la pregunta recién añadida y pone el cursor en su enunciado
// (antes se intentaba mover el scroll de un contenedor que no tiene
// scroll propio, así que la página no se movía).
export function irAPreguntaNueva(num) {
  requestAnimationFrame(() => {
    const card = document.querySelector(`.editor-card[data-qnum="${num}"]`);
    if (!card) return;
    scrollToEditorCard(card);
    // El enunciado, nunca los puntos: desde la 3.4 son un campo de texto que va antes en la tarjeta y se
    // quedaba con el cursor (lo que se escribía no llegaba al enunciado).
    const campo = card.querySelector('textarea') || card.querySelector('input[type="text"]:not(.q-points)');
    (campo || card).focus({ preventScroll: true });
    if (campo && campo.select) campo.select();
  });
}

// "Rescata" una pregunta omitida cuyo único problema era la respuesta
// (el backend ya confirmó que el enunciado/opciones/columnas se
// parsearon bien — ver recoverable_data en validator.py) — la añade al
// editor con todo eso ya prellenado, para que el usuario solo tenga que
// marcar/escribir la respuesta correcta en vez de reconstruirla desde 0.
export function recoverSkippedQuestion(skippedIdx) {
  syncParseResultFromDOM();
  const sq = (estado.currentParseResult.skipped_questions || [])[skippedIdx];
  if (!sq || !sq.recoverable_data) return;

  const qs = estado.currentParseResult.questions;
  // Una pregunta que la IA omitió vuelve a su lugar (después de la que la
  // precede en el documento); las demás, al final.
  const pos = Number.isInteger(sq.despues_de) ? Math.min(Math.max(sq.despues_de, 0), qs.length) : qs.length;
  const nextNum = pos + 1;
  const newQ = { num: nextNum, type: sq.type, data: { ...JSON.parse(JSON.stringify(sq.recoverable_data)), rescatada: true } };
  // Mismo puntaje default que "Añadir nueva pregunta": el promedio de
  // lo que ya vale el resto. Sin esto la pregunta rescatada entraba sin
  // `points`, su casilla salía vacía y el contador "X / Y pts" la
  // contaba como 0 sin que se notara por qué.
  const recoveredPeers = estado.currentParseResult.questions.map(q => Number(q.points) || 0).filter(p => p > 0);
  newQ.points = recoveredPeers.length
    ? Math.round((recoveredPeers.reduce((a, b) => a + b, 0) / recoveredPeers.length) * 100) / 100
    : Math.round((_editorTotalPoints() / (estado.currentParseResult.questions.length + 1)) * 100) / 100;
  if (newQ.type === 'cloze' && newQ.data && typeof newQ.data.text === 'string') newQ.points = puntosEnMoodle(newQ.data.text, newQ.points).enMoodle;

  // La respuesta llega en blanco: la completa el docente (se rescata justamente porque no la había).
  const claveNueva = sq.type === 'matching'
    ? { type: sq.type, answer: '', pairs: {} }
    : { type: sq.type, answer: '' };

  // Se inserta y se renumera todo (la clave va por número de pregunta).
  const ak = estado.currentParseResult.answer_key;
  qs.splice(pos, 0, newQ);
  heredarContexto(qs, pos);          // en medio de un grupo con enunciado compartido, pasa a ser parte de él
  // Con las del enunciado podría pasar del máximo: se quitan las últimas y se dice (antes se perdían al generar).
  const sobran = (newQ.data.images?.length || 0) - MAX_POR_PREGUNTA;
  if (sobran > 0) newQ.data.images.length = MAX_POR_PREGUNTA;
  const nuevaClave = {};
  qs.forEach((q, i) => {
    const clave = q === newQ ? claveNueva : ak[q.num];
    q.num = i + 1;
    if (clave) nuevaClave[i + 1] = clave;
  });
  estado.currentParseResult.answer_key = nuevaClave;
  estado.currentParseResult.skipped_questions.splice(skippedIdx, 1);
  // Las otras omitidas que iban más abajo se corren un lugar.
  // (Si iban en el mismo sitio, solo las que siguen a esta en el documento.)
  estado.currentParseResult.skipped_questions.forEach((o, k) => {
    if (Number.isInteger(o.despues_de) && (o.despues_de > pos || (o.despues_de === pos && k >= skippedIdx))) o.despues_de += 1;
  });

  const abiertas = abiertasEnOrden();
  abiertas.splice(pos, 0, true);
  renderEditor(estado.currentParseResult, { abiertas });
  showToast(sobran > 0 ? `Pregunta ${nextNum} agregada sin ${sobran === 1 ? 'su última imagen' : `sus ${sobran} últimas imágenes`}: admite ${MAX_POR_PREGUNTA} contando las del enunciado`
    : sq.type === 'essay' ? `Pregunta ${nextNum} agregada — revisa su enunciado` : `Pregunta ${nextNum} agregada — marca la respuesta correcta`, 'info');
  requestAnimationFrame(() => {
    const card = document.querySelector(`.editor-card[data-qnum="${nextNum}"]`);
    if (card) scrollToEditorCard(card, { enfocar: true });
  });
}

// ── Cloze builder ────────────────────────────────────────────────────
// Edita preguntas "completar" como bloques de texto + tarjetas de
// espacio-en-blanco (opciones + radio para marcar la correcta) en vez
// de exponer la sintaxis [A: opción1 / opción2] directamente. El texto
// con corchetes que el backend necesita se reconstruye automáticamente
// a partir de estas piezas — el usuario nunca tiene que escribirlo.

// Helper to extract Matching pairs from question and key info
function getMatchingPairs(q, keyInfo) {
  const pairs = [];
  const colA = (q.data && q.data.col_a) || {};
  const colB = (q.data && q.data.col_b) || {};
  const aKeys = Object.keys(colA).sort((a, b) => parseInt(a) - parseInt(b));

  // Priority 1: use the real número→letra answer key (keyInfo.pairs), so each
  // Columna A item is shown paired with its ACTUAL correct Columna B item —
  // not just whatever happens to share the same position (1st with 1st, etc.),
  // which is wrong whenever the correct order isn't literally 1-a, 2-b, 3-c...
  const pairsMap = (keyInfo && keyInfo.pairs) || {};
  if (Object.keys(pairsMap).length > 0) {
    aKeys.forEach(aKey => {
      const letter = String(pairsMap[aKey] || '').toLowerCase();
      const left = colA[aKey] || '';
      const right = letter && colB[letter] !== undefined ? colB[letter] : '';
      if (left || right) pairs.push({ left, right });
    });
  }

  // Fallback 1: legacy arrow-text key format "1. Item → Pareja"
  if (pairs.length === 0) {
    const rawKey = (keyInfo && keyInfo.answer) || '';
    const regex = /\d+\.\s*([^→;\n]+?)\s*→\s*([^;\n]+)/g;
    let match;
    while ((match = regex.exec(rawKey)) !== null) {
      pairs.push({ left: match[1].trim(), right: match[2].trim() });
    }
  }

  // Sin clave no se adivina ninguna pareja (antes se ponían en orden, 1-a, 2-b…, y quedaban como correctas):
  // cada concepto sale sin pareja y las opciones de la columna B, aparte, para que el docente las una.
  if (pairs.length === 0 && aKeys.length > 0) {
    aKeys.forEach(aKey => { if (colA[aKey]) pairs.push({ left: colA[aKey], right: '' }); });
  }

  if (pairs.length === 0) {
    pairs.push({ left: '', right: '' }, { left: '', right: '' });     // un emparejamiento necesita dos parejas
  }
  return pairs;
}

export function addMatchingPairRow(qIdx) {
  const container = document.getElementById(`matching-pairs-list-${qIdx}`);
  if (!container) return;
  const pairIdx = container.querySelectorAll('.matching-pair-row:not([data-distractor])').length + 1;
  const tmp = document.createElement('div');
  tmp.innerHTML = _matchingPairRowHtml({ left: '', right: '' }, pairIdx);
  const row = tmp.firstElementChild;
  // Las parejas van antes de las opciones de más: así el orden de la pantalla es el que se guarda.
  const primerDistractor = container.querySelector('.matching-pair-row[data-distractor]');
  container.insertBefore(row, primerDistractor);
  crearIconos(row);
  autoGrowTextareas(row.querySelectorAll('textarea'));
  row.querySelector('.pair-left').focus();
  _renumerarParejas(container);
}

// Una opción de la columna B que no es la pareja de ningún concepto (distractor).
// Con varias respuestas correctas, en Moodle cada opción INCORRECTA que el estudiante marque resta puntos
// (el XML lo escribe así: fracciones negativas); la nota de la pregunta no baja de 0. Se dice en la tarjeta.
const TEXTO_RESTAN = 'Con varias respuestas correctas, en Moodle cada opción <strong>incorrecta</strong> que el estudiante marque <strong>resta puntos</strong> (la nota de la pregunta no baja de 0).';

// Muestra u oculta esa nota según cuántas opciones están marcadas como correctas.
export function notaVariasCorrectas(casilla) {
  const campo = casilla.closest('fieldset');
  const nota = campo && campo.querySelector('.mc-resta-nota');
  if (nota) nota.hidden = campo.querySelectorAll('.q-opt-correct:checked').length < 2;
}

export function addMatchingDistractorRow(qIdx) {
  const container = document.getElementById(`matching-pairs-list-${qIdx}`);
  if (!container) return;
  const n = container.querySelectorAll('.matching-pair-row[data-distractor]').length + 1;
  const tmp = document.createElement('div');
  tmp.innerHTML = _matchingPairRowHtml({ left: '', right: '', distractor: true }, n);
  const row = tmp.firstElementChild;
  container.appendChild(row);
  crearIconos(row);
  autoGrowTextareas(row.querySelectorAll('textarea'));
  row.querySelector('.pair-right').focus();
}

const _ricoPorTexto = (docs, texto) => Object.values(docs || {}).find(d => coincide(d, texto));

function _matchingPairRowHtml(p, n, ricoA) {
  if (p.distractor) {
    return `<div class="matching-pair-row matching-distractor-row" data-distractor="1">
    <textarea class="pair-left form-input single-line" rows="1" disabled placeholder="Opción de más: no es pareja de ningún concepto" aria-label="Opción de más ${n}: sin concepto en la columna A"></textarea>
    <i data-lucide="minus" class="pair-arrow" aria-hidden="true"></i>
    <textarea class="pair-right form-input single-line" rows="1" placeholder="Opción de más (columna B)" aria-label="Opción de más ${n}, columna B">${esc_html(p.right)}</textarea>
    <button type="button" class="btn btn-icon btn-danger-text" data-accion="removeMatchingPairRow" data-este aria-label="Quitar la opción de más ${n}" title="Quitar opción de más">
      <i data-lucide="trash-2" style="width:15px;height:15px;"></i>
    </button>
  </div>`;
  }
  return `<div class="matching-pair-row">
    <textarea class="pair-left form-input single-line" rows="1" placeholder="Concepto (columna A)" aria-label="Concepto ${n}, columna A"${atributoRico(_ricoPorTexto(ricoA, p.left))}>${esc_html(p.left)}</textarea>
    <i data-lucide="arrow-right" class="pair-arrow" aria-hidden="true"></i>
    <textarea class="pair-right form-input single-line" rows="1" placeholder="Su pareja correcta (columna B)" aria-label="Pareja correcta del concepto ${n}, columna B">${esc_html(p.right)}</textarea>
    <button type="button" class="btn btn-icon btn-danger-text" data-accion="removeMatchingPairRow" data-este aria-label="Quitar la pareja ${n}" title="Quitar pareja">
      <i data-lucide="trash-2" style="width:15px;height:15px;"></i>
    </button>
  </div>`;
}

export function removeMatchingPairRow(btn) {
  const row = btn.closest('.matching-pair-row');
  const list = row?.parentElement;
  row?.remove();
  if (list) _renumerarParejas(list);
  list?.querySelector('.matching-pair-row:last-child .pair-left')?.focus();
}

// Tras quitar una pareja, las etiquetas para el lector de pantalla (que
// llevan el número) se corrigen: quedaba «Concepto 3» en la segunda fila.
function _renumerarParejas(list) {
  list.querySelectorAll('.matching-pair-row:not([data-distractor])').forEach((row, k) => {
    const n = k + 1;
    row.querySelector('.pair-left')?.setAttribute('aria-label', `Concepto ${n}, columna A`);
    row.querySelector('.pair-right')?.setAttribute('aria-label', `Pareja correcta del concepto ${n}, columna B`);
    const quitar = row.querySelector('[data-accion="removeMatchingPairRow"]');
    if (quitar) quitar.setAttribute('aria-label', `Quitar la pareja ${n}`);
  });
  list.querySelectorAll('.matching-pair-row[data-distractor]').forEach((row, k) => {
    const n = k + 1;
    row.querySelector('.pair-right')?.setAttribute('aria-label', `Opción de más ${n}, columna B`);
    const quitar = row.querySelector('[data-accion="removeMatchingPairRow"]');
    if (quitar) quitar.setAttribute('aria-label', `Quitar la opción de más ${n}`);
  });
}

// ── Opciones de selección múltiple: agregar y quitar ────────────────────
function _cambiarOpciones(boton, cambio) {
  const card = boton.closest('.editor-card');
  if (!card) return;
  const idx = Array.from(document.querySelectorAll('.editor-card')).indexOf(card);
  const marcadas = [...card.querySelectorAll('.q-opt-correct')].filter(x => x.checked).map(x => x.dataset.letter);
  syncParseResultFromDOM();
  const res = estado.currentParseResult;
  const q = res.questions[idx];
  const hecho = q && cambio(q.data.options || {}, marcadas);
  if (!hecho) return;
  q.data.options = hecho.options;
  // Al quitar una opción las letras se corren: el formato de cada una se va con su texto.
  if (q.data.rico?.options) {
    const libres = Object.entries(q.data.rico.options).sort(([a], [b]) => a.localeCompare(b)).map(([, doc]) => doc);
    q.data.rico = { ...q.data.rico, options: Object.fromEntries(Object.entries(hecho.options).flatMap(([letra, texto]) => {
      const k = libres.findIndex(doc => coincide(doc, texto));
      return k < 0 ? [] : [[letra, libres.splice(k, 1)[0]]];
    })) };
  }
  res.answer_key[q.num] = { type: q.type, ...claveDeOpcionMultiple(hecho.options, hecho.marcadas) };
  if (hecho.cambiaRespuesta) marcarSiCambio(q.data, true);
  const abiertas = abiertasEnOrden();
  renderEditor(res, { abiertas });
  const nueva = document.querySelectorAll('.editor-card')[idx];
  const campos = nueva?.querySelectorAll('.q-opt');
  campos?.[Math.min(hecho.foco, campos.length - 1)]?.focus({ preventScroll: true });
}

export function agregarOpcion(boton) {
  _cambiarOpciones(boton, (options, marcadas) => {
    const nuevas = conOpcionNueva(options);
    return nuevas && { options: nuevas, marcadas, foco: Object.keys(nuevas).length - 1 };
  });
}

export function quitarOpcion(boton) {
  const letra = boton.dataset.letter;
  _cambiarOpciones(boton, (options, marcadas) => {
    const r = sinOpcion(options, marcadas, letra);
    return r && { ...r, cambiaRespuesta: marcadas.includes(letra), foco: Object.keys(options).sort().indexOf(letra) };
  });
}

// Interactive Question Editor Renderer
//
// Orden de la pantalla (la tarea principal —revisar— va primero):
//   1. Avisos en UNA línea cada uno (omitidas plegadas, marcas del PDF).
//   2. Barra de herramientas plegada: Filtrar · Distribuir puntos.
//   3. Las tarjetas de pregunta.
//   4. "¿Falta alguna pregunta?" → Añadir pregunta, al final.
// Los datos llegan del servidor, del historial o del borrador guardado en
// este equipo, y se dibujan como HTML: "num" y "type" se fuerzan a valores
// conocidos antes de usarlos (un "type" con comillas o etiquetas podía
// colar código en la página al reabrir una revisión). Una pregunta de tipo
// desconocido no se podría exportar a Moodle: se descarta.
function _entero(v, porDefecto) {
  const n = Number(v);
  return Number.isInteger(n) ? n : porDefecto;
}

function _sanearDatos(data) {
  const tipos = new Set(QUESTION_TYPE_DEFS.map(t => t.key));
  const esObjeto = v => v !== null && typeof v === 'object';
  data.questions = (Array.isArray(data.questions) ? data.questions : [])
    .filter(q => esObjeto(q) && tipos.has(q.type) && esObjeto(q.data));
  // Un número inválido se reemplaza por el primero libre (no por la
  // posición, que podía repetir el de otra pregunta y cruzar su clave).
  data.questions.forEach(q => { q.num = _entero(q.num, null); });
  const usados = new Set(data.questions.map(q => q.num));
  let libre = 1;
  data.questions.forEach(q => {
    if (q.num !== null) return;
    while (usados.has(libre)) libre++;
    q.num = libre;
    usados.add(libre);
  });
  if (!esObjeto(data.answer_key)) data.answer_key = {};
  data.skipped_questions = (Array.isArray(data.skipped_questions) ? data.skipped_questions : []).filter(esObjeto);
  const pendiente = data.compartido_pendiente;
  if (pendiente !== undefined && !(esObjeto(pendiente) && typeof pendiente.texto === 'string')) delete data.compartido_pendiente;
  else if (pendiente && !Array.isArray(pendiente.images)) delete pendiente.images;
  data.skipped_questions.forEach(sq => {
    sq.num = _entero(sq.num, 0);
    if (!Array.isArray(sq.reasons)) sq.reasons = [String(sq.reasons ?? '')];
    if (!tipos.has(sq.type)) sq.recoverable_data = null;
  });
}

// `nuevo`: un examen recién abierto (se aplican los plegados por defecto).
// Sin él se conserva lo que el docente tenía abierto (`abiertas` lo fija quien
// inserta una pregunta en medio y desplaza las demás).
export function renderEditor(data, { nuevo = false, abiertas = null } = {}) {
  const abiertasPrevias = nuevo ? null : (abiertas || abiertasEnOrden());
  _sanearDatos(data);
  if (nuevo) { reiniciarCompartidos(); marcarImagenesComunes(data.questions); }
  estado.currentParseResult = data;
  const meta = estado.currentUploadMetadata;
  const desdeCero = !!meta?.desde_cero;
  // Mientras el docente no toque ningún punto, el total del examen se reparte solo entre las preguntas.
  if (desdeCero && meta.reparto_auto && data.questions.length) autoDistributePoints(data.questions, meta.total_points, 'byType');
  const container = document.getElementById('editor-questions-container');
  // Los puntos por tipo que el docente escribió en «Distribuir puntos» viven en inputs
  // que se reconstruyen con el resto de la barra: se leen antes y se vuelven
  // a poner después (para los tipos que siguen presentes).
  // Solo lo que el docente ESCRIBIÓ: lo demás se calcula de nuevo (si no, el panel se quedaba con los puntos de
  // antes de añadir o quitar preguntas). Un examen recién abierto no hereda nada del anterior.
  const pesosEscritos = {};
  if (!nuevo) document.querySelectorAll('.points-type-input[data-escrito]').forEach(inp => { pesosEscritos[inp.dataset.type] = inp.value; });
  const total = data.questions.length;

  // Subtítulo con el conteo real del examen.
  const sub = document.getElementById('editor-sub');
  const titulo = document.getElementById('editor-title');
  if (titulo) titulo.textContent = desdeCero ? 'Crea tu evaluación' : 'Revisa las preguntas';
  pintarDatosExamen();
  if (sub && desdeCero) {
    sub.innerHTML = `${total ? `${total} pregunta${total !== 1 ? 's' : ''}. ` : ''}Escribe cada pregunta, marca su respuesta correcta y genera el XML cuando esté listo. <button type="button" class="text-link" data-accion="openHelp" data-arg="review">¿Cómo funciona el editor?</button>`;
  } else if (sub) {
    const skippedN = (data.skipped_questions || []).length;
    sub.innerHTML = `${total} pregunta${total !== 1 ? 's' : ''}${skippedN ? ` · ${skippedN} no incluida${skippedN !== 1 ? 's' : ''}` : ''}. Compáralas con tu documento: puede haber errores o respuestas faltantes. <button type="button" class="text-link" data-accion="openHelp" data-arg="review">¿Cómo reviso?</button>`;
  }

  // Preguntas que el sistema NO pudo procesar: una línea plegable con el
  // conteo; al abrirla, el motivo de cada una y cómo rescatarla.
  let skippedHtml = '';
  const skipped = data.skipped_questions || [];
  if (skipped.length > 0) {
    const skippedItems = skipped.map((sq, sIdx) => `
      <div class="skipped-item">
        <p class="skipped-preview">${sq.preview ? esc_html(sq.preview) : `<em>(sin texto identificable — tipo ${esc_html(QUESTION_TYPE_LABEL_MAP[sq.type] || sq.type)})</em>`}</p>
        <p class="skipped-reason">${esc_html(humanizeSkipReason(sq.reasons[0]))}</p>
        <p class="skipped-num">${sq.despues_de === 0 ? 'En el documento va antes de la pregunta 1; se agrega ahí.' : Number.isInteger(sq.despues_de)
          ? `En el documento va después de la pregunta ${esc_html(sq.despues_de)}; se agrega ahí.`
          : `Ubicada como pregunta #${esc_html(sq.num)} — este número lo pone Cátedra, puede no coincidir con el del documento original.`}</p>
        ${_miniaturas(sq)}
        ${sq.recoverable_data ? `<button type="button" class="btn btn-ghost btn-sm" data-accion="recoverSkippedQuestion" data-arg-n="${sIdx}" style="margin-top:8px;"
          aria-label="Agregar con lo ya extraído: ${esc_html((sq.preview || '').slice(0, 60))}">
          <i data-lucide="list-plus" style="width:13px;height:13px;"></i> Agregar con lo ya extraído
        </button>` : ''}
      </div>`).join('');

    skippedHtml = `<details class="skipped-details">
      <summary>
        <i data-lucide="alert-triangle"></i>
        ${skipped.length} pregunta${skipped.length !== 1 ? 's' : ''} no se pud${skipped.length !== 1 ? 'ieron' : 'o'} incluir
        <span class="summary-more"><span class="si-cerrado">Ver motivos</span><span class="si-abierto">Ocultar</span> <i data-lucide="chevron-down"></i></span>
      </summary>
      <div class="skipped-body">
        ${skippedItems}
        <p class="skipped-reason" style="margin-top:10px;padding-top:10px;border-top:1px solid var(--color-border-subtle);">
          Usa «Agregar con lo ya extraído», créalas con «Agregar pregunta» o corrige el documento y vuelve a convertirlo.
        </p>
      </div>
    </details>`;
  }

  // Cato (3.6): qué se creó y que hay que revisarlo; los avisos generales (sin material, sin comprobación).
  const ia = data.catedra_ia;
  const catedraIaHtml = ia && ia.creadas ? `<div class="callout ia-aviso-editor"><i data-lucide="bot"></i><div>
      <p><strong>Cato creó ${ia.creadas} ${ia.creadas === 1 ? 'pregunta' : 'preguntas'}.</strong> Revísalas antes de usarlas${ia.para_revisar
    ? `: ${ia.para_revisar} ${ia.para_revisar === 1 ? 'tiene' : 'tienen'} la marca «Revisar» con el motivo` : ''}.</p>
      ${fraseDeComprobadas(ia.comprobadas) ? `<p>${esc_html(fraseDeComprobadas(ia.comprobadas))}</p>` : ''}
      ${(ia.avisos || []).map(a => `<p>${esc_html(a)}</p>`).join('')}</div></div>` : '';
  const completenessHtml = data.completeness_notice
    ? `<div class="callout is-warning"><i data-lucide="alert-triangle"></i><p>${esc_html(data.completeness_notice)}</p></div>` : '';

  // Aviso informativo (no de advertencia) de dónde salieron las
  // respuestas cuando el documento las marca. Neutro: el violeta es de
  // "Completar" y no se reutiliza para otro significado.
  // Documento escaneado (PDF sin capa de texto): el código no puede comprobar ninguna
  // marca, así que todas las respuestas de la IA quedan «para revisar» y este
  // letrero lo dice. Reemplaza al aviso genérico de marcas (dice lo mismo, en general).
  const escaneadoHtml = data.escaneado
    ? `<div class="callout is-warning"><i data-lucide="scan-line"></i><p><strong>Escaneado: verifica cada respuesta contra el original.</strong> La IA puede leer mal las marcas; todas quedan para revisar. ${estado.originalId ? 'Abre el original desde «Pág. N» en cada pregunta.' : ''}</p></div>` : '';
  const colorNoticeHtml = data.color_marks_notice && !data.escaneado
    ? `<div class="callout"><i data-lucide="highlighter"></i><p>${esc_html(data.color_marks_notice)}</p></div>` : '';

  // XML de Moodle abierto en el editor: las respuestas son las del archivo; ninguna IA interpretó nada.
  const importadoHtml = data.importado
    ? `<div class="callout"><i data-lucide="file-code-2"></i><p><strong>Abierto desde un Moodle XML.</strong> Las respuestas son las del archivo, sin IA.</p></div>` : '';

  const noticesHtml = (catedraIaHtml || skippedHtml || completenessHtml || colorNoticeHtml || escaneadoHtml || importadoHtml)
    ? `<div class="editor-notices">${catedraIaHtml}${importadoHtml}${escaneadoHtml}${skippedHtml}${completenessHtml}${colorNoticeHtml}</div>` : '';

  // Los paneles de la cinta (mostrar, buscar, Cato y puntos): van fuera de la lista, justo debajo de la barra.
  const typesPresent = [...new Set(data.questions.map(q => q.type))];
  const panelesHtml = !total ? '' : `
    <div id="filter-chips-bar" class="collapsible-panel"></div>${panelDeBuscar}
    <div id="cato-tool-panel" class="collapsible-panel cato-panel">
      <p class="points-help">Cato revisa toda la evaluación con IA (usa tu clave de Gemini). Nada cambia hasta que lo aceptes.</p>
      <div class="cato-accion">
        <div class="cato-accion-texto">
          <p class="cato-accion-nombre">Revisar la clave</p>
          <p>Contesta cada pregunta sin ver tu clave. Te marca para revisar las que no coinciden, las ambiguas y las que tienen otra opción que también se puede defender.</p>
        </div>
        <button type="button" class="btn btn-ghost btn-sm" data-accion="revisarClave" data-este><i data-lucide="key-round" style="width:14px;height:14px;"></i> <span>Revisar la clave</span></button>
      </div>
      <div class="cato-accion">
        <div class="cato-accion-texto">
          <p class="cato-accion-nombre">Escribir la retroalimentación</p>
          <p>De las preguntas que no la tienen. Cada una aparece en su pregunta para que la aceptes o la rechaces.</p>
        </div>
        <button type="button" class="btn btn-ghost btn-sm" data-accion="escribirRetroalimentaciones" data-este><i data-lucide="message-square-text" style="width:14px;height:14px;"></i> <span>Escribir la retroalimentación</span></button>
      </div>
      <p id="cato-tool-resultado" class="cato-resultado" role="status"></p>
    </div>
    <div id="points-tool-panel" class="collapsible-panel" style="flex-direction:column;gap:12px;">
      <div class="puntos-modos" role="group" aria-label="Cómo repartir los puntos">
        <button type="button" id="points-mode-equal" class="btn btn-ghost btn-sm" aria-pressed="false" data-accion="setPointsToolMode" data-arg="equal" style="flex:1;">Igual para todas</button>
        <button type="button" id="points-mode-byType" class="btn btn-primary btn-sm" aria-pressed="true" data-accion="setPointsToolMode" data-arg="byType" style="flex:1;">Según el tipo</button>
      </div>
      <p id="points-help-byType" class="points-help">Escribe cuántos puntos vale <strong style="color:var(--color-text);">cada pregunta</strong> de cada tipo. El total de la evaluación es la suma: 10 preguntas de 2 pts valen 20 pts.</p>
      <p id="points-help-equal" class="points-help" hidden>Reparte los <strong style="color:var(--color-text);">${fmtPoints(_editorTotalPoints())} pts</strong> de la evaluación en partes iguales entre las ${data.questions.length} preguntas.</p>
      <div id="points-weights-editor" style="display:flex;flex-direction:column;gap:8px;">
        ${typesPresent.map(t => {
          const def = QUESTION_TYPE_DEFS.find(d => d.key === t) || { label: t, colorVar: 'var(--color-text)' };
          const delTipo = data.questions.filter(q => q.type === t);
          const comun = puntajeComunDe(delTipo.map(q => q.points));    // null: valen distinto → campo vacío, «varía»
          const esCompletar = t === 'cloze';
          return `<div class="points-type-row">
            <span class="type-name" style="color:${def.colorVar};">${esc_html(def.label)}</span>
            <div class="points-type-calc">
              <span class="points-type-count">${delTipo.length} ${delTipo.length === 1 ? 'pregunta' : 'preguntas'} ×</span>
              <input type="text" inputmode="decimal" autocomplete="off" class="form-input points-type-input" data-type="${esc_html(t)}" value="${comun === null ? '' : esc_html(comun)}" placeholder="${comun === null ? 'varía' : ''}" aria-label="Puntos de cada pregunta de ${esc_html(def.label)}${comun === null ? ' (hoy valen distinto)' : ''}"${esCompletar ? ' title="Completar vale puntos enteros: al menos uno por espacio"' : ''} />
              <span class="points-type-sub" data-type="${esc_html(t)}">—</span>
            </div>
          </div>`;
        }).join('')}
        <p class="points-type-total" id="points-type-total" role="status"></p>
      </div>
      <button type="button" class="btn btn-primary btn-sm" data-accion="applyPointsDistribution">Aplicar a todas las preguntas</button>
    </div>`;

  // «Agregar pregunta» al final: al revisar es una tarea ocasional y no debe estar entre el docente y la
  // primera pregunta. Al escribir desde cero es lo principal: los tipos quedan a la vista. Sin ninguna
  // pregunta, la pantalla invita a agregar la primera. En los tres casos son las mismas tarjetas.
  // Mientras un enunciado compartido recibe preguntas, sus tipos van dentro de su marco y este panel no sale.
  const grupos = tramosCompartidos(data.questions);
  const hayGrupos = grupos.length > 0;
  const addQuestionHtml = hayCompartidoEnMarcha(grupos, data.compartido_pendiente) ? ''
    : !total
    ? `<div class="elegir-tipo editor-vacio">
    <h3>Agrega tu primera pregunta</h3>
    <p>Elige el tipo. Después puedes cambiar el orden, duplicarlas o borrarlas.</p>
    ${_tarjetasDeTipo('Tipo de la primera pregunta')}
  </div>`
    : desdeCero ? `<div class="elegir-tipo">
    <h3>${hayGrupos ? 'Agrega una pregunta independiente' : 'Agrega otra pregunta'}</h3>
    <p>Elige el tipo. La nueva queda al final de la lista${hayGrupos ? ', fuera de los enunciados compartidos' : ''}.</p>
    ${_tarjetasDeTipo('Tipo de la pregunta nueva', '', { conPreguntas: true })}
  </div>` : `<div class="elegir-tipo">
    <div class="add-head">
      <h3>¿Falta alguna pregunta del documento?</h3>
      <button type="button" class="btn btn-ghost btn-sm" data-accion="toggleAddQuestionMenu" aria-expanded="false" aria-controls="add-question-types">
        <i data-lucide="plus" style="width:15px;height:15px;"></i> Agregar pregunta
      </button>
    </div>
    ${_tarjetasDeTipo('Tipo de la pregunta nueva', 'add-question-types', { conPreguntas: true })}
  </div>`;

  // Todas las tarjetas se arman en un solo string y se insertan de una
  // vez (antes se hacía innerHTML += por cada pregunta, que vuelve a
  // parsear todo el contenedor en cada vuelta: lento con 50+ preguntas).
  // Las preguntas de un enunciado compartido van dentro de su marco: se abre antes de la primera y se cierra tras la última.
  const abre = new Map(grupos.map(t => [t.desde, abrirGrupoHtml(data.questions, t)]));
  const cierra = new Map(grupos.map(t => [t.hasta, cerrarGrupoHtml(t)]));
  const cardsHtml = data.questions.map((q, i) => (abre.get(i) || '')
    + _cardHtml(q, i, data.answer_key[q.num] || { answer: '' }, movimientosDe(data.questions, i)) + (cierra.get(i) || '')).join('')
    + (data.compartido_pendiente ? grupoPendienteHtml(data.questions, data.compartido_pendiente) : '');

  // Al vaciar y volver a llenar el contenedor, la página se queda sin altura un instante y el
  // navegador recorta el scroll: con 50 preguntas, borrar la 49 estando en la 50 devolvía la vista a
  // las primeras. Se reserva la altura que había y se vuelve a la misma posición. (Un examen
  // recién abierto empieza arriba; quien necesite otra posición, como añadir una pregunta, la fija
  // después de llamar a renderEditor.)
  const yAntes = nuevo ? 0 : window.scrollY;
  const altoAntes = nuevo ? 0 : container.offsetHeight;
  if (altoAntes) container.style.minHeight = `${altoAntes}px`;
  container.innerHTML = noticesHtml + cardsHtml + addQuestionHtml;
  const paneles = document.getElementById('cinta-paneles');
  paneles.innerHTML = panelesHtml;
  crearIconos(paneles);
  prepararCinta(total > 0);
  if (altoAntes) {
    window.scrollTo({ top: yAntes, behavior: 'auto' });
    requestAnimationFrame(() => { container.style.minHeight = ''; });
  }
  // El HTML de la barra siempre trae «Según el tipo» y los puntos de hoy:
  // se ponen el modo y lo que el docente había escrito, si no el botón decía una
  // cosa y «Aplicar» hacía otra.
  sincronizarPanelPuntos(pesosEscritos);

  // Los textos con formato se ven con su formato (campo-rico.js); los demás crecen para mostrarse enteros.
  prepararOrdenar(container);
  prepararCamposRicos(container);
  container.querySelectorAll('.cloze-builder').forEach(b => initClozeBuilder(b, { medir: false }));
  prepararCompartidos(container);
  prepararImagenes(container);
  _observarAncho(container);
  // La respuesta tal como quedó dibujada: lo que se compara después para saber
  // si el docente la cambió.
  const firmas = [];
  collectEditorData({ conImagenes: false, firmas });
  container.querySelectorAll('.editor-card').forEach((card, k) => _firmaInicial.set(card, firmas[k]));
  // Un solo aviso: los chips de filtro, el mapa del examen y el contador
  // de puntos se actualizan solos (ver suscripciones en app.js).
  notificar('editor redibujado');
  if (!total) buildReviewRail();       // sin preguntas no hay filtros que lo redibujen: «Sin preguntas»
  aplicarPlegado(abiertasPrevias);
  // Al final, ya con cada tarjeta abierta o plegada: una sola medida para todo.
  autoGrowTextareas(container.querySelectorAll('.editor-card textarea'));
  crearIconos(container);
  // Un examen recién abierto entra en cascada (solo la primera pantalla);
  // al añadir o borrar una pregunta no se repite.
  if (nuevo) {
    container.classList.add('entrando');
    setTimeout(() => container.classList.remove('entrando'), 700);
  }
}

// Para qué sirve cada tipo, en una línea, y su ícono.
const PARA_QUE = {
  multichoice: ['list-checks', 'Elegir una o varias opciones'], truefalse: ['circle-check', 'Decidir si una afirmación es cierta'],
  matching: ['arrow-left-right', 'Unir cada concepto con su pareja'], cloze: ['text-cursor-input', 'Llenar espacios en un texto'],
  essay: ['pencil-line', 'Respuesta abierta; la calificas tú'], shortanswer: ['type', 'Una palabra o frase exacta'],
  numerical: ['hash', 'Un número exacto'], ordering: ['arrow-down-0-1', 'Poner los pasos en su secuencia'],
};

// El ícono de un tipo sobre su color: el mismo en las tarjetas para añadir, en cada pregunta y en el resumen final.
export { _iconoDeTipo as iconoDeTipo };
function _iconoDeTipo(tipo, clase) {
  const t = QUESTION_TYPE_DEFS.find(x => x.key === tipo);
  if (!t) return '';
  return `<span class="${clase}" style="color:${t.colorVar};background:${t.bgVar};border-color:${t.borderVar};" title="${t.label}" aria-hidden="true"><i data-lucide="${PARA_QUE[t.key][0]}"></i></span>`;
}

// Los tipos como tarjetas: «Ordenar» cierra la cuadrícula, detrás de «Enunciado compartido», y Cato va debajo a todo el ancho. Con `plegable` (su id) arrancan ocultas y las abre un botón (paneles.js).
// Dentro de un enunciado compartido (`enCompartido`) agregan a ese enunciado y no ofrecen crear otro.
function _tarjetasDeTipo(etiqueta, plegable = '', { enCompartido = false, conPreguntas = false } = {}) {
  const tarjeta = t => `<button type="button" class="tipo-nuevo" ${enCompartido
    ? `data-accion="agregarEnCompartido" data-este data-tipo="${t.key}"` : `data-accion="addNewQuestion" data-arg="${t.key}"`}>
        ${_iconoDeTipo(t.key, 'tipo-nuevo-icono')}
        <span><strong>${t.label}</strong><small>${PARA_QUE[t.key][1]}</small></span>
      </button>`;
  const ordenar = QUESTION_TYPE_DEFS.filter(t => t.key === 'ordering').map(tarjeta).join('');
  return `<div${plegable ? ` id="${plegable}"` : ''} class="tipos-grid${plegable ? ' collapsible-panel' : ''}" role="group" aria-label="${etiqueta}">
      ${QUESTION_TYPE_DEFS.filter(t => t.key !== 'ordering').map(tarjeta).join('')}
      ${enCompartido ? ordenar : `<button type="button" class="tipo-nuevo" data-accion="nuevoCompartido">
        <span class="tipo-nuevo-icono tipo-compartido-icono" aria-hidden="true"><i data-lucide="text-quote"></i></span>
        <span><strong>Enunciado compartido</strong><small>Un caso o texto para varias preguntas</small></span>
      </button>
      ${ordenar}
      <button type="button" class="tipo-nuevo tipo-catedra-ia" data-accion="abrirCatedraIA">
        <span class="tipo-nuevo-icono tipo-ia-icono" aria-hidden="true"><i data-lucide="bot"></i></span>
        <span>${conPreguntas ? '<strong>Agregar con Cato</strong><small>La IA escribe las que le faltan, desde tu material o un tema</small>'
    : '<strong>Crear con Cato</strong><small>La IA escribe las preguntas desde tu material o un tema</small>'}</span>
      </button>`}
    </div>`;
}

export function tarjetasParaCompartido(etiqueta) {
  return _tarjetasDeTipo(etiqueta, '', { enCompartido: true });
}

// Miniaturas de las imágenes de una pregunta no incluida: el motivo dice
// «tiene una imagen», así que se muestra cuál.
function _miniaturas(sq) {
  const imgs = ((sq.recoverable_data && sq.recoverable_data.images) || [])
    .filter(im => im && /^image\/(png|jpeg)$/.test(im.mime) && /^[A-Za-z0-9+/]+={0,2}$/.test(im.b64 || ''));
  if (!imgs.length) return '';
  return `<div class="skipped-imgs">${imgs.map((im, k) =>
    `<img src="data:${im.mime};base64,${im.b64}" alt="Imagen ${k + 1} de esta pregunta">`).join('')}</div>`;
}

// Ensayo, respuesta corta, numérica y verdadero/falso comparten la misma
// forma en el cuerpo (un enunciado sin opciones ni columnas — ver REGLA 12
// del prompt): la IA a veces confunde la intención entre ellas, así que se
// pueden cambiar entre sí sin perder nada. Selección múltiple, emparejamiento,
// completar y ordenar ya traen datos propios (opciones, columnas, espacios, elementos) que no
// tienen a dónde ir en otro tipo, así que esos no se pueden cambiar.
const SWITCHABLE_TYPES = ['truefalse', 'essay', 'shortanswer', 'numerical'];

function _tipoBadgeHtml(q, N, T) {
  if (!SWITCHABLE_TYPES.includes(q.type)) {
    return `<span class="type-badge ${T}" title="Este tipo no se puede cambiar: ya tiene datos propios (opciones, columnas, espacios o elementos) que no tienen a dónde ir en otro tipo.">${esc_html(QUESTION_TYPE_LABEL_MAP[q.type] || q.type)}</span>`;
  }
  const opciones = SWITCHABLE_TYPES.map(t => `<option value="${t}" ${t === q.type ? 'selected' : ''}>${esc_html(QUESTION_TYPE_LABEL_MAP[t])}</option>`).join('');
  return `<select class="type-badge type-badge-select ${T}" data-accion-cambio="changeQuestionType" data-este
      aria-label="Cambiar el tipo de la pregunta ${N}" title="Cambiar tipo: la IA a veces confunde estos tipos entre sí">${opciones}</select>`;
}

// Cambia el tipo de una pregunta "simple" (ensayo/respuesta corta/numérica/
// verdadero-falso) por otro de esos mismos 4 — para cuando la IA acertó el
// enunciado pero interpretó mal la intención de la pregunta. El enunciado,
// las imágenes y la retroalimentación no se tocan; solo cambia cómo se
// captura la respuesta correcta.
export function changeQuestionType(select) {
  const card = select.closest('.editor-card');
  if (!card) return;
  const oldType = card.dataset.qtype;
  const newType = select.value;
  if (newType === oldType || !SWITCHABLE_TYPES.includes(oldType)) return;

  syncParseResultFromDOM();
  const idx = Array.from(document.querySelectorAll('.editor-card')).indexOf(card);
  const q = estado.currentParseResult.questions[idx];
  const qNum = q.num;
  const oldAnswer = (estado.currentParseResult.answer_key[qNum] || {}).answer || '';
  q.type = newType;
  // Cambiar el tipo cambia lo que significa la respuesta: queda como editada por el docente.
  marcarSiCambio(q.data, true);
  estado.currentParseResult.answer_key[qNum] = { type: newType, answer: _respuestaAlCambiarTipo(oldType, newType, oldAnswer) };

  renderEditor(estado.currentParseResult);
  showToast(`Pregunta ${qNum} cambiada a ${QUESTION_TYPE_LABEL_MAP[newType]}`, 'info');
  requestAnimationFrame(() => {
    const back = document.querySelectorAll('.editor-card')[idx];
    if (back) scrollToEditorCard(back, { enfocar: true });
  });
}

// Conserva la respuesta anterior cuando todavía tiene sentido en el tipo
// nuevo (ej. "42" sigue sirviendo si pasa de numérica a respuesta corta);
// si no, la deja en blanco para que sea evidente que falta completarla.
function _respuestaAlCambiarTipo(oldType, newType, oldAnswer) {
  const a = oldAnswer.trim();
  if (newType === 'essay') return '';
  if (newType === 'truefalse') {
    return /^(verdadero|falso)$/i.test(a) ? a : '';
  }
  if (newType === 'numerical') {
    return /^-?\d+([.,]\d+)?$/.test(a) ? a : '';
  }
  // shortanswer acepta cualquier texto corto tal cual (incluida una
  // respuesta numérica); de essay no queda nada que conservar.
  return oldType === 'essay' ? '' : a;
}

// Subir, bajar y duplicar. En un enunciado compartido las flechas mueven dentro del grupo.
function _ordenHtml(N, mov) {
  const boton = (clase, accion, icono, texto, activo, motivo) => `<button type="button" class="btn btn-icon ${clase}" data-accion="${accion}" data-este
      aria-label="${texto} la pregunta ${N}" title="${activo ? `${texto} pregunta` : motivo}"${activo ? '' : ' disabled'}>
      <i data-lucide="${icono}" style="width:15px;height:15px;" aria-hidden="true"></i></button>`;
  const tope = lado => (mov.enGrupo ? `Es la ${lado} de su enunciado compartido: mueve el grupo con las flechas de su bloque` : `Ya es la ${lado}`);
  return `<div class="card-orden">
    ${boton('btn-mover btn-subir', 'subirPregunta', 'arrow-up', 'Subir', mov.subir, tope('primera'))}
    ${boton('btn-mover btn-bajar', 'bajarPregunta', 'arrow-down', 'Bajar', mov.bajar, tope('última'))}
    ${boton('btn-duplicar', 'duplicarTarjeta', 'copy', 'Duplicar', true, '')}
  </div>`;
}

function _cardHtml(q, i, keyInfo, mov) {
  const motivos = motivosDeRevision(q.data, q.type);
  const procedencia = paginaHtml(q.data, { original: !!estado.originalId, tipo: estado.originalTipo }) + revisionHtml(motivos);

  // num y type ya vienen saneados (_sanearDatos); se escapan igual, por si
  // algún día se llama a esta función con datos sin pasar por ahí.
  const N = esc_html(q.num), T = esc_html(q.type);
  let html = `<article class="editor-card" tabindex="-1" data-idx="${i}" data-qnum="${N}" data-qtype="${T}"${motivos.length ? ` data-review="1" data-motivo="${esc_html(motivos.join(' · '))}"` : ''} aria-labelledby="q-title-${i}">
    <div class="card-head">
      ${_iconoDeTipo(q.type, 'card-tipo-icono')}
      <div class="card-title">
        <h3 id="q-title-${i}"><button type="button" class="card-toggle" data-accion="alternarTarjeta" data-este aria-expanded="false" aria-label="Abrir la pregunta ${N}">
          <i data-lucide="chevron-right" class="card-chevron" aria-hidden="true"></i>Pregunta ${N}</button></h3>
        ${_tipoBadgeHtml(q, N, T)}
      </div>
      <p class="card-resumen"></p>
      <span class="card-estado"></span>
      ${_ordenHtml(N, mov)}
      <div class="card-meta">
        <input type="text" inputmode="decimal" autocomplete="off" class="q-points form-input" value="${q.points != null ? esc_html(q.points) : ''}" aria-label="Puntos de la pregunta ${N}" title="Puntos que vale esta pregunta" />
        <span class="pts-unit" aria-hidden="true">pts</span>
        <button type="button" class="btn btn-icon btn-danger-text" data-accion="deleteQuestionCard" data-este aria-label="Eliminar la pregunta ${N}" title="Eliminar pregunta">
          <i data-lucide="trash-2" style="width:15px;height:15px;"></i>
        </button>
      </div>
    </div>
    ${procedencia ? `<div class="card-procedencia">${procedencia}</div>` : ''}${imagenesAntesHtml(q, mov.enGrupo)}`;

  if (q.type !== 'cloze') {
    // El enunciado se ESCAPA: un examen con "<" o "</textarea>" rompía la
    // tarjeta (el texto se insertaba como HTML dentro del <textarea>).
    html += `<div><div class="stem-cabecera"><label class="field-label" for="q-stem-${i}">Enunciado</label>
      <div class="stem-ia">
      <button type="button" class="btn btn-ghost btn-sm" data-accion="mejorarEnunciado" data-este
        aria-label="Mejorar redacción del enunciado de la pregunta ${N} (con IA)" title="Con IA (usa tu clave de Gemini): corrige ortografía, tildes y claridad sin cambiar datos, código ni fórmulas">
        <i data-lucide="wand-sparkles" style="width:14px;height:14px;"></i> <span>Mejorar redacción</span>
      </button>${_botonSugerirHtml(q, N)}${_botonMasHtml(N)}</div></div><textarea id="q-stem-${i}" class="q-stem" rows="2" placeholder="Escribe el enunciado de la pregunta"${atributoRico(q.data.rico?.stem)}>\n${esc_html(q.data.stem || '')}</textarea></div>`;
    // Las imágenes van junto al enunciado, como en Moodle: son parte de la
    // pregunta (el código de «¿Cuántos errores tiene?»), no de la respuesta.
    html += imagenesHtml(q, N, mov.enGrupo);
  }

  if (q.type === 'multichoice') {
    const optEntries = Object.entries(q.data.options || {});
    // Si la clave trae las correctas por posición (y concuerdan con su texto),
    // esas son las marcadas: no se vuelve a partir el texto.
    const letrasPorIndice = letrasCorrectasPorIndice(q.data.options, keyInfo);
    const answerTargets = splitAnswers(keyInfo.answer).map(s => s.toLowerCase());
    // Un objetivo de la clave que coincide EXACTO con el texto de
    // alguna opción es esa opción y NINGUNA otra: con opciones
    // A: Python / B: Java / C: JavaScript / D: C y la respuesta
    // "Java | C", antes se marcaban también JavaScript (por la letra
    // C, y porque "java" está contenido en "javascript").
    const allOptTexts = optEntries.map(([, txt]) => txt.trim().toLowerCase());
    const isOptCorrect = (letter, optText) => {
      if (letrasPorIndice) return letrasPorIndice.includes(letter);
      const optClean = optText.trim().toLowerCase();
      return answerTargets.some(t => {
        if (t === optClean) return true;
        if (allOptTexts.includes(t)) return false;
        if (t === letter.toLowerCase()) return true;
        // Coincidencia parcial solo para respuestas largas (la clave trae
        // el texto completo de la opción en vez de su letra).
        if (t.length < 4 || optClean.length < 4) return false;
        return t.includes(optClean) || optClean.includes(t);
      });
    };
    html += `<fieldset class="sec">
      <legend class="field-label">Opciones <span class="sec-ayuda">marca la correcta; puede haber varias</span></legend>`;
    optEntries.forEach(([letter, optText]) => {
      const checked = isOptCorrect(letter, optText);
      const L = esc_html(letter);
      html += `<div class="mc-option-row">
        <input type="checkbox" id="q-opt-ok-${i}-${L}" class="q-opt-correct" data-letter="${L}" data-accion-cambio="notaVariasCorrectas" data-este ${checked ? 'checked' : ''} aria-label="La opción ${L} es correcta" />
        <label for="q-opt-ok-${i}-${L}" class="mc-option-letter" title="Marcar como correcta">${L}</label>
        <textarea class="form-input q-opt" data-letter="${L}" rows="1" placeholder="Texto de la opción ${L}" aria-label="Texto de la opción ${L}"${atributoRico(q.data.rico?.options?.[letter])}>\n${esc_html(optText)}</textarea>
        ${optEntries.length > MIN_OPCIONES ? `<button type="button" class="btn btn-icon btn-danger-text q-opt-quitar" data-accion="quitarOpcion" data-este data-letter="${L}" aria-label="Quitar la opción ${L}" title="Quitar la opción"><i data-lucide="x" style="width:15px;height:15px;" aria-hidden="true"></i></button>` : ''}
      </div>`;
    });
    // Herramientas de las opciones: agregar una y, con IA, mejorar las incorrectas (la propuesta sale en `.q-opciones-ia`).
    html += `<div class="q-opt-herramientas">${optEntries.length < MAX_OPCIONES
      ? `<button type="button" class="btn btn-ghost btn-sm q-opt-agregar" data-accion="agregarOpcion" data-este><i data-lucide="plus" style="width:14px;height:14px;" aria-hidden="true"></i> Agregar opción</button>` : ''}
      <button type="button" class="btn btn-ghost btn-sm q-opt-mejorar" data-accion="mejorarOpciones" data-este
        aria-label="Mejorar con IA las opciones incorrectas de la pregunta ${N}" title="Con IA (usa tu clave de Gemini): propone opciones incorrectas más creíbles y de largo parecido a la correcta; solo se aplican si las aceptas">
        <i data-lucide="wand-sparkles" style="width:14px;height:14px;" aria-hidden="true"></i> <span>Mejorar opciones incorrectas</span>
      </button></div><div class="q-opciones-ia"></div>`;
    html += `<p class="card-note mc-resta-nota"${optEntries.filter(([l, t]) => isOptCorrect(l, t)).length > 1 ? '' : ' hidden'}><i data-lucide="info" style="width:13px;height:13px;vertical-align:-2px;"></i> ${TEXTO_RESTAN}</p></fieldset>`;

  } else if (q.type === 'truefalse') {
    html += `<fieldset class="sec">
      <legend class="field-label">Respuesta correcta</legend>
      <div class="vpdf-segmentos vf-segmentos">
        ${['Verdadero', 'Falso'].map(v => `<label><input type="radio" class="q-ans" name="vf-${i}" value="${v}"${String(keyInfo.answer || '').toLowerCase() === v.toLowerCase() ? ' checked' : ''}><span>${v}</span></label>`).join('')}
      </div>
    </fieldset>`;

  } else if (q.type === 'cloze') {
    html += `<div class="sec"><div class="stem-cabecera"><p class="field-label">Enunciado con espacios en blanco</p>
      <div class="stem-ia">${_botonSugerirHtml(q, N)}${_botonMasHtml(N)}</div></div>
      <p class="card-note" style="margin:0 0 8px;">Escribe el texto normal y haz clic en <strong>Espacio en blanco</strong> donde falte una palabra; luego marca la opción correcta, o deja que el estudiante la escriba.</p>
    </div>`;
    const segments = parseClozeSegments(q.data.text || '', keyInfo.answer, keyInfo.huecos, q.data.rico?.text);
    html += renderClozeBuilder(i, segments);

  } else if (q.type === 'matching') {
    const pairs = filasConDistractores(getMatchingPairs(q, keyInfo), q.data && q.data.col_a, q.data && q.data.col_b, keyInfo && keyInfo.pairs);
    html += `<div class="matching-box sec">
      <p class="field-label">Parejas <span class="sec-ayuda">cada concepto con su pareja correcta</span></p>
      <div id="matching-pairs-list-${i}" class="matching-pairs-list">
        ${(() => { let np = 0, nd = 0; return pairs.map(p => _matchingPairRowHtml(p, p.distractor ? ++nd : ++np, q.data.rico?.col_a)).join(''); })()}
      </div>
      <div class="matching-add-row">
        <button type="button" class="btn btn-ghost btn-sm" data-accion="addMatchingPairRow" data-arg-n="${i}">
          <i data-lucide="plus" style="width:14px;height:14px;"></i> Pareja
        </button>
        <button type="button" class="btn btn-ghost btn-sm" data-accion="addMatchingDistractorRow" data-arg-n="${i}" title="Una opción de la columna B que no es la pareja de ningún concepto: sirve para que no se adivine por descarte">
          <i data-lucide="plus" style="width:14px;height:14px;"></i> Opción de más
        </button>
      </div>
    </div>`;

  } else if (q.type === 'ordering') {
    html += ordenarHtml(q, i, keyInfo);

  } else if (q.type === 'essay') {
    html += `<p class="card-note sec">Respuesta abierta: el docente la califica a mano en Moodle. No necesita respuesta correcta.</p>`;
    // Rúbrica (3.6): va a Moodle como «Información para el calificador» (la ve quien califica, no el estudiante).
    const rubrica = typeof q.data.info_calificador === 'string' ? q.data.info_calificador : '';
    html += `<details class="q-feedback-box q-rubrica-box"${rubrica ? ' open' : ''}>
      <summary><i data-lucide="chevron-right" class="q-feedback-chevron" aria-hidden="true"></i> Rúbrica para quien califica <span class="opcional">(opcional)</span></summary>
      <textarea id="q-rub-${i}" class="q-rubrica" rows="3" aria-label="Rúbrica de la pregunta ${N} (opcional)" aria-describedby="q-rub-nota-${i}"
        placeholder="Ej.: Conceptos: usa bien los términos del tema."${atributoRico(q.data.rico?.info_calificador)}>${esc_html(rubrica)}</textarea>
      <p id="q-rub-nota-${i}" class="card-note">En Moodle sale como «Información para el calificador»: la ves tú al calificar, no el estudiante.</p>
    </details>`;

  } else if (q.type === 'shortanswer') {
    html += `<div class="sec"><label class="field-label" for="q-sa-${i}">Respuesta correcta <span class="sec-ayuda">palabra o frase corta</span></label>
      <input id="q-sa-${i}" class="q-sa-answer q-correcta form-input" value="${esc_html(keyInfo.answer || '')}" placeholder="Escribe la respuesta correcta" />
      <p class="card-note">Moodle no distingue mayúsculas y también acepta la respuesta sin tildes, pero una tilde mal puesta cuenta como error.</p>
    </div>`;

  } else if (q.type === 'numerical') {
    html += `<div class="sec"><label class="field-label" for="q-nu-${i}">Respuesta correcta <span class="sec-ayuda">un número</span></label>
      <input id="q-nu-${i}" class="q-nu-answer q-correcta form-input" type="text" inputmode="decimal" autocomplete="off" value="${esc_html(keyInfo.answer || '')}" placeholder="Escribe el número correcto" aria-describedby="q-nu-nota-${i}" />
      <p id="q-nu-nota-${i}" class="card-note">Moodle compara el número <strong>exacto</strong> (tolerancia 0): si la respuesta es 9,8, un estudiante que escriba 9,81 queda mal. Escríbelo sin separador de miles (1000, no 1.000 ni 1,000).</p>
    </div>`;
  }

  // En «Completar» el enunciado es el constructor de espacios: las
  // imágenes van debajo de él.
  return html + (q.type === 'cloze' ? imagenesHtml(q, N, mov.enGrupo) : '') + _sugerirHtml(q)
    + `<div class="card-pie">${_retroalimentacionHtml(q, i, N)}</div></article>`;
}

// «Sugerir respuesta» (2.0; en la cabecera junto a «Mejorar redacción» desde la 3.15): en TODOS los tipos y
// aunque la pregunta ya tenga respuesta. Lo que propone la IA aparece en `.q-sugerir` (debajo de la respuesta)
// y no se aplica hasta que el docente lo acepta (ver sugerencias.js). En «Desarrollo» propone la respuesta
// esperada para quien califica, que se muestra bajo la rúbrica.
function _botonSugerirHtml(q, N) {
  const ayuda = q.type === 'essay'
    ? 'Con IA (usa tu clave de Gemini): propone la respuesta esperada para quien califica; solo se aplica si la aceptas'
    : 'Con IA (usa tu clave de Gemini): propone la respuesta correcta; solo se aplica si la aceptas, y queda para revisar';
  return `<button type="button" class="btn btn-ghost btn-sm q-sugerir-btn" data-accion="sugerirRespuesta" data-este
        aria-label="Sugerir con IA la respuesta de la pregunta ${N}" title="${ayuda}">
        <i data-lucide="lightbulb" style="width:14px;height:14px;"></i> <span>Sugerir respuesta</span>
      </button>`;
}

function _sugerirHtml(q) {
  return (q.type === 'essay' ? '' : '<div class="q-sugerir"></div>') + '<div class="q-tipo-ia"></div>';
}

// «Más con Cato» (3.30): dame otra, reescribir en otro tipo y agregar formato. Un solo botón, para no llenar la
// cabecera; cada una dice lo que hace. Nada cambia hasta aceptar la propuesta (ver cato-editor.js).
function _botonMasHtml(N) {
  return `<button type="button" class="btn btn-ghost btn-sm q-tipo-btn" data-accion="abrirMasConCato" data-este aria-expanded="false"
        aria-label="Más ayudas de Cato para la pregunta ${N}" title="Con IA (usa tu clave de Gemini): otra pregunta en su lugar, la misma en otro tipo o con formato">
        <i data-lucide="bot" style="width:14px;height:14px;"></i> <span>Más con Cato</span>
      </button>`;
}

// Retroalimentación OPCIONAL: la ve el estudiante después de responder.
// Si el documento traía una justificación llega completada (y abierta); si
// no, queda plegada y vacía, y así se exporta sin retroalimentación.
function _retroalimentacionHtml(q, i, N) {
  const fb = typeof q.data.feedback === 'string' ? q.data.feedback : '';
  return `<details class="q-feedback-box"${fb ? ' open' : ''}>
    <summary><i data-lucide="chevron-right" class="q-feedback-chevron" aria-hidden="true"></i> Retroalimentación <span class="opcional">(opcional)</span></summary>
    <textarea id="q-fb-${i}" class="q-feedback" rows="2" aria-label="Retroalimentación de la pregunta ${N} (opcional)"
      placeholder="Explicación que verá el estudiante después de responder. Puedes dejarlo vacío o pedírsela a la IA."${atributoRico(q.data.rico?.feedback)}>${esc_html(fb)}</textarea>
    <div class="q-feedback-acciones">
      <button type="button" class="btn btn-ghost btn-sm q-feedback-ia" data-accion="generarRetroalimentacion" data-este
        aria-label="Escribir con IA la retroalimentación de la pregunta ${N}">
        <i data-lucide="sparkles" style="width:14px;height:14px;"></i> <span>Escribir con IA</span>
      </button>
      <span class="card-note">Usa tu clave de Gemini. Revísala antes de exportar.</span>
    </div>
  </details>`;
}

/**
 * Botones de IA de una tarjeta («Escribir con IA», «Mejorar redacción»):
 * mandan ESTA pregunta tal como está ahora en la tarjeta (incluida la
 * respuesta correcta). Lo que devuelve la IA es una PROPUESTA: se muestra
 * debajo del campo (con lo que cambia) y el campo no se toca hasta que el
 * docente pulsa «Aceptar». Nada de la IA entra al XML sin su visto bueno.
 */
// Cuántas llamadas de IA de tarjetas hay a la vez: cada una gasta cuota de la
// API del docente, y lanzar veinte de golpe (una por tarjeta) satura el
// límite por minuto de Google. Con el tope, las demás piden esperar.
const MAX_IA_SIMULTANEAS = 2;
let _iaEnCurso = 0;

async function _pedirIA(btn, url, cuerpo, aplicar, ocupado) {
  const card = btn.closest('.editor-card');
  if (!card || btn.disabled) return;
  if (_iaEnCurso >= MAX_IA_SIMULTANEAS) {
    showToast(`Ya hay ${MAX_IA_SIMULTANEAS} peticiones a la IA en curso. Espera a que termine una y vuelve a intentarlo.`, 'info');
    return;
  }
  if (!(await pedirClaveSiFalta('ayuda')) || !card.isConnected) return;
  const pos = Array.from(document.querySelectorAll('.editor-card')).indexOf(card);
  const { questions, answer_key } = collectEditorData();
  const pregunta = questions[pos];
  if (!pregunta) return;

  const etiqueta = btn.querySelector('[data-etiqueta]') || btn.querySelector('span');
  const textoBtn = etiqueta.textContent;
  // El botón no cambia de ancho al pasar a «Mejorando…».
  btn.style.minWidth = `${btn.offsetWidth}px`;
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  etiqueta.textContent = ocupado;
  btn.querySelector('svg, i')?.classList.add('girando');
  _iaEnCurso++;
  try {
    const res = await apiFetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cuerpo(pregunta, answer_key[pos + 1] ?? null)),
    });
    const datos = await res.json().catch(() => ({}));
    if (!res.ok) {
      const d = datos.detail;
      throw new Error(typeof d === 'string' ? d : 'La IA no pudo responder. Intenta de nuevo.');
    }
    // Si mientras la IA respondía la tarjeta se borró o el editor se volvió a
    // dibujar, la propuesta no tiene dónde mostrarse: se avisa en vez de
    // perderla sin decir nada (la llamada ya se gastó).
    if (!card.isConnected) {
      showToast('La pregunta cambió mientras la IA respondía y su propuesta se descartó. Vuelve a pedirla.', 'info');
      return;
    }
    aplicar(card, datos, pos + 1);
  } catch (e) {
    const msg = e instanceof TypeError ? 'No se pudo conectar con la aplicación.' : e.message;
    showToast(msg, 'error');
  } finally {
    _iaEnCurso--;
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    btn.style.minWidth = '';
    etiqueta.textContent = textoBtn;
    // Se busca de nuevo: lucide.createIcons() (al dibujar la propuesta)
    // reemplaza el <svg> del botón por uno nuevo que copia la clase, y el
    // ícono se quedaba girando.
    btn.querySelectorAll('.girando').forEach(el => el.classList.remove('girando'));
  }
}

// Diferencias por palabra (LCS) entre el texto actual y la propuesta de la
// IA, para que el docente vea QUÉ cambia en vez de comparar de memoria.
function _palabras(t) { return t.match(/\s+|[^\s]+/g) || []; }

function _diffHtml(antes, despues) {
  const a = _palabras(antes), b = _palabras(despues);
  if (a.length * b.length > 400000) return null; // textos enormes: sin diff
  const n = a.length, m = b.length;
  const L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    }
  }
  // Operaciones palabra a palabra (los espacios también), luego agrupadas
  // en tramos: «~~Del siguiente código~~» se lee de corrido, no en piezas.
  const ops = [];
  let i = 0, j = 0, cambios = 0;
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) { ops.push(['=', a[i]]); i++; j++; }
    else if (j < m && (i === n || L[i][j + 1] > L[i + 1][j])) {  // ante empate, primero lo borrado
      if (/\S/.test(b[j])) cambios++;
      ops.push(['+', b[j]]); j++;
    } else {
      if (/\S/.test(a[i])) cambios++;
      ops.push(['-', a[i]]); i++;
    }
  }
  // Un espacio sin cambios entre dos tramos iguales se une al tramo.
  for (let k = 1; k < ops.length - 1; k++) {
    if (ops[k][0] === '=' && !/\S/.test(ops[k][1]) && ops[k - 1][0] !== '=' && ops[k - 1][0] === ops[k + 1][0]) ops[k][0] = ops[k - 1][0];
  }
  let html = '';
  for (let k = 0; k < ops.length;) {
    const tipo = ops[k][0];
    let texto = '';
    while (k < ops.length && ops[k][0] === tipo) texto += ops[k++][1];
    if (tipo === '=') { html += esc_html(texto); continue; }
    const t = texto.trim();
    if (!t) { if (tipo === '+') html += esc_html(texto); continue; }
    const lead = texto.match(/^\s*/)[0], trail = texto.match(/\s*$/)[0];
    html += esc_html(lead) + (tipo === '-' ? `<del>${esc_html(t)}</del>` : `<ins>${esc_html(t)}</ins>`) + esc_html(trail);
    // Entre lo borrado y lo nuevo, un espacio para que no se peguen.
    if (tipo === '-' && ops[k]?.[0] === '+' && !trail) html += ' ';
  }
  return cambios ? html : null;
}

/**
 * Muestra la propuesta de la IA bajo `campo`, con «Aceptar» y «Rechazar».
 * Si el campo tenía texto, se ven las diferencias; si estaba vacío, el
 * texto propuesto. Solo «Aceptar» cambia el campo (con «Deshacer»).
 */
function _proponer(campo, propuesta, { que, pos, aviso, nota = '', alAplicar = () => {}, enfocar = true, rico = null }) {
  const contenedor = campo.parentElement;
  contenedor.querySelector(':scope > .q-ia-propuesta')?.remove();
  const base = campo.value;
  const cuerpo = base.trim() ? (_diffHtml(base, propuesta) ?? esc_html(propuesta)) : esc_html(propuesta);
  // Si la propuesta trae su formato (código, negritas), vale el suyo. Si no, el que había se lleva a lo que no cambia, y
  // lo que se perdería se dice antes.
  const suyoNuevo = rico ? validar(rico) : null;
  const trae = suyoNuevo && coincide(suyoNuevo, propuesta) ? suyoNuevo : null;
  const formato = ricoDe(campo);
  const pierde = formato && !trae ? conservarFormato(formato, propuesta).perdido : [];

  const box = document.createElement('div');
  box.className = 'q-ia-propuesta';
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', `Propuesta de la IA para ${que} de la pregunta ${pos}`);
  box.innerHTML = `
    <p class="q-ia-cambios-titulo"><i data-lucide="wand-sparkles" aria-hidden="true"></i> Propuesta de la IA <span class="opcional">— no se aplica hasta que la aceptes</span></p>
    <p class="q-ia-cambios-texto">${cuerpo}</p>
    ${nota ? `<p class="card-note">${esc_html(nota)}</p>` : ''}
    ${pierde.length ? `<p class="q-ia-pierde">Si la aceptas, se pierde ${esc_html(enumerar(pierde))}.</p>` : ''}
    <p class="q-ia-desactualizada" hidden>Editaste el campo después de pedir la propuesta: si la aceptas, reemplaza lo que escribiste.</p>
    <div class="q-ia-acciones">
      <button type="button" class="btn btn-success btn-sm q-ia-aceptar"><i data-lucide="check" style="width:14px;height:14px;"></i> Aceptar</button>
      <button type="button" class="btn btn-ghost btn-sm q-ia-descartar"><i data-lucide="x" style="width:14px;height:14px;"></i> Rechazar</button>
    </div>`;
  campo.insertAdjacentElement('afterend', box);
  crearIconos(box);

  const marcarDesactualizada = () => { box.querySelector('.q-ia-desactualizada').hidden = campo.value === base; };
  campo.addEventListener('input', marcarDesactualizada);
  const cerrar = () => { campo.removeEventListener('input', marcarDesactualizada); box.remove(); };

  box.querySelector('.q-ia-aceptar').addEventListener('click', () => {
    const anterior = campo.value;
    const suyo = ricoDe(campo);
    const llevado = trae || (suyo ? conservarFormato(suyo, propuesta).doc : null);
    const poner = (t, doc) => {
      campo.value = t;                    // sin `doc` (al deshacer) el campo recupera el formato que tenía
      if (doc) ponerRico(campo, doc);
      autoGrowTextarea(campo);
      campo.dispatchEvent(new Event('input', { bubbles: true }));
      alAplicar();
    };
    cerrar();
    poner(propuesta, llevado);
    campo.classList.remove('q-ia-aplicado');
    void campo.offsetWidth;
    campo.classList.add('q-ia-aplicado');
    campo.focus({ preventScroll: true });
    notificar(aviso);
    showToast(`${aviso} en la pregunta ${pos}`, 'success', {
      accion: { texto: 'Deshacer', campo, alPulsar: () => { poner(anterior); return campo; } },
    });
  });
  box.querySelector('.q-ia-descartar').addEventListener('click', () => {
    cerrar();
    campo.focus({ preventScroll: true });
    notificar('propuesta descartada');
  });
  // El foco va a «Aceptar»: con teclado, decidir es un Enter (o Tab + Enter). Con varias propuestas a la vez
  // (retroalimentación de toda la evaluación) no se mueve nada: el docente las recorre.
  if (!enfocar) return;
  box.querySelector('.q-ia-aceptar').focus({ preventScroll: true });
  box.scrollIntoView({ block: 'nearest', behavior: scrollBehavior() });
}

export { _proponer as proponerTexto, _pedirIA as pedirIA, _diffHtml as diffHtml };

/** Las filas de un emparejamiento tal como están en la tarjeta ([{left, right, distractor}]). */
export function filasDeParejas(card) {
  return Array.from(card.querySelectorAll('.matching-pairs-list .matching-pair-row')).map(row => ({
    left: row.dataset.distractor ? '' : (row.querySelector('.pair-left')?.value || ''),
    right: row.querySelector('.pair-right')?.value || '',
    distractor: Boolean(row.dataset.distractor),
  }));
}

/** Vuelve a dibujar las filas de un emparejamiento (al aceptar o deshacer una respuesta sugerida). */
export function rehacerParejas(card, filas) {
  const list = card.querySelector('.matching-pairs-list');
  if (!list) return false;
  let np = 0, nd = 0;
  const docsA = Array.from(list.querySelectorAll('.pair-left'), ricoDe).filter(Boolean);     // el formato sigue a su texto
  list.innerHTML = filas.map(p => _matchingPairRowHtml(p, p.distractor ? ++nd : ++np, docsA)).join('');
  crearIconos(list);
  autoGrowTextareas(list.querySelectorAll('textarea'));
  return true;
}

/** Propuestas de la IA que el docente aún no aceptó ni descartó. */
export function propuestasPendientes() {
  return Array.from(document.querySelectorAll('#editor-questions-container .q-ia-propuesta'));
}

/** «Escribir con IA»: propuesta de retroalimentación para esta pregunta. */
export function generarRetroalimentacion(btn) {
  return _pedirIA(btn, '/api/retroalimentacion',
    (pregunta, respuesta) => ({ pregunta, respuesta }),
    (card, datos, pos) => {
      const area = card.querySelector('.q-feedback');
      if (!area) return;
      area.closest('details').open = true;
      _proponer(area, datos.retroalimentacion || '', {
        que: 'la retroalimentación', pos, aviso: 'Retroalimentación aplicada', rico: datos.rico,
      });
    }, 'Escribiendo…');
}

/** «Mejorar redacción»: propuesta de ortografía y claridad del enunciado,
 * sin tocar datos, código ni fórmulas (el servidor lo comprueba). */
export function mejorarEnunciado(btn) {
  return _pedirIA(btn, '/api/mejorar_enunciado',
    (pregunta) => ({ pregunta }),
    (card, datos, pos) => {
      const stem = card.querySelector('.q-stem');
      if (!stem) return;
      if (!datos.cambio) {
        showToast(`La pregunta ${pos} ya se lee bien: no encontré una forma más clara de decirla.`, 'info');
        return;
      }
      _proponer(stem, datos.enunciado || stem.value, {
        que: 'el enunciado', pos, aviso: 'Redacción aplicada', nota: datos.nota || '',
      });
    }, 'Mejorando…');
}

// Al cambiar el ancho de la ventana, los textos se re-envuelven y su
// alto cambia: sin esto el enunciado quedaba cortado tras redimensionar.
let _ro = null;
let _ultimoAncho = 0;
function _observarAncho(container) {
  if (_ro || typeof ResizeObserver === 'undefined') return;
  _ro = new ResizeObserver(entries => {
    const w = Math.round(entries[0].contentRect.width);
    if (w === _ultimoAncho) return;
    _ultimoAncho = w;
    requestAnimationFrame(() => autoGrowTextareas(container.querySelectorAll('.editor-card textarea')));
  });
  _ro.observe(container);
}

// Lee el examen tal como está AHORA en las tarjetas. Con `conImagenes: false`
// las imágenes (base64, varios MB) ni se leen ni se copian: la revisión en
// vivo de preguntas incompletas corre tras cada pausa al escribir y no las
// necesita.
//
// Respuesta editada por el docente: al dibujar cada tarjeta se guarda un
// resumen de su respuesta correcta (_firmaInicial). Aquí se lee de nuevo y, si
// cambió, la pregunta sale con origen_respuesta = «docente» (ver procedencia.js);
// un foco o clic sin cambio no cuenta. `confianza`, `page` y `recuadro` viajan
// tal cual (vienen dentro de `data`, que se copia entero).
// `firmas` (interno): si se pasa un arreglo, recibe el resumen de cada tarjeta.
const _firmaInicial = new WeakMap();
// Ídem con sus textos (los de la primera lectura de la tarjeta, recién dibujada), para saber si el docente ya corrigió
// las palabras que «Revisar» señala (avisosVigentes).
const _textosIniciales = new WeakMap();

export function collectEditorData({ conImagenes = true, firmas = null } = {}) {
  const qs = [];
  const ak = {};
  const cards = document.querySelectorAll('.editor-card');

  cards.forEach((card, newIndex) => {
    const qNum = newIndex + 1; // Re-index questions cleanly 1, 2, 3...
    const idxAttr = card.getAttribute('data-idx');
    const originalQ = (estado.currentParseResult && estado.currentParseResult.questions && idxAttr !== null && estado.currentParseResult.questions[parseInt(idxAttr)]) 
                      ? estado.currentParseResult.questions[parseInt(idxAttr)] 
                      : { num: qNum, type: 'multichoice', data: {} };

    // Copia profunda SIN las imágenes: se vuelven a leer de la tarjeta más
    // abajo (o se omiten), así que copiarlas con JSON era trabajo perdido.
    const newQ = copiaSinImagenes(originalQ);
    newQ.num = qNum; // Update question number if additions/deletions happened

    // El formato se vuelve a leer de los campos; el del enunciado compartido lo lleva compartido.js.
    const rico = newQ.data.rico?.contexto ? { contexto: newQ.data.rico.contexto } : {};
    delete newQ.data.rico;
    const anotar = (campo, el, clave) => {
      const doc = el && ricoDe(el);
      if (!doc) return;
      if (clave === undefined) rico[campo] = doc;
      else (rico[campo] = rico[campo] || {})[clave] = doc;
    };

    // Puntaje propio de esta pregunta (editable a mano o por el panel
    // de "Distribuir puntos") — se manda tal cual al backend, que ya
    // no decide el puntaje, solo lo usa.
    const pointsEl = card.querySelector('.q-points');
    newQ.points = pointsEl ? leerPuntos(pointsEl.value) : 0;   // null = vacío o no es un número: no se inventa un 0

    // Detect type from card badge
    const badgeEl = card.querySelector('.type-badge');
    if (badgeEl) {
      const typeClass = Array.from(badgeEl.classList).find(c => ['multichoice', 'truefalse', 'cloze', 'matching', 'essay', 'shortanswer', 'numerical', 'ordering'].includes(c));
      if (typeClass) newQ.type = typeClass;
    }

    // Lo que define la respuesta correcta de esta tarjeta (ver firmaRespuesta).
    const partesFirma = {};

    if (newQ.type !== 'cloze') {
      const stemEl = card.querySelector('.q-stem');
      if (stemEl) newQ.data.stem = stemEl.value;
      anotar('stem', stemEl);
    }

    if (newQ.type === 'multichoice') {
      const optEls = card.querySelectorAll('.q-opt');
      newQ.data.options = newQ.data.options || {};
      optEls.forEach(optEl => {
        newQ.data.options[optEl.getAttribute('data-letter')] = optEl.value;
        anotar('options', optEl, optEl.getAttribute('data-letter'));
      });
      // Puede haber más de una casilla marcada ("selecciona todas las
      // que correspondan") — se unen con " | " para que el backend
      // sepa que son varias respuestas correctas, no solo una. Además viajan
      // como posiciones (correct_idx): una opción cuyo texto lleva " | " no
      // se parte al leerla (ver respuesta-indices.js).
      const marcadas = [];
      card.querySelectorAll('.q-opt-correct').forEach(cb => {
        if (cb.checked) marcadas.push(cb.getAttribute('data-letter'));
      });
      partesFirma.letras = marcadas.slice();
      ak[qNum] = { type: newQ.type, ...claveDeOpcionMultiple(newQ.data.options, marcadas) };

    } else if (newQ.type === 'truefalse') {
      // Dos botones: sin ninguno marcado la pregunta queda sin respuesta (no se elige una por el docente).
      ak[qNum] = { type: newQ.type, answer: card.querySelector('.q-ans:checked')?.value || '' };

    } else if (newQ.type === 'cloze') {
      const builderEl = card.querySelector('.cloze-builder');
      if (builderEl) {
        const { text, answer, huecos, rico: docTexto } = clozeBuildTextAndAnswer(builderEl);
        newQ.data.text = text;
        if (docTexto) rico.text = docTexto;
        partesFirma.huecos = findClozeBrackets(text).map(b => `${b.letter}:${b.optionsRaw}`);
        // `huecos`: opciones como lista y correctas por posición (ver cloze-segmentos.js).
        ak[qNum] = { type: newQ.type, answer, huecos };
      } else {
        ak[qNum] = { type: newQ.type, answer: '' };
      }

    } else if (newQ.type === 'matching') {
      const filas = Array.from(card.querySelectorAll('.matching-pair-row')).map(row => ({
        left: row.querySelector('.pair-left').value,
        right: row.querySelector('.pair-right').value,
        distractor: row.dataset.distractor === '1',
      }));
      // Parejas numeradas seguidas y, después, las opciones de más (distractores): ver emparejamiento-logica.js
      const { colA, colB, pares: pairsMap, clave } = datosDeFilas(filas);

      newQ.data.col_a = colA;
      newQ.data.col_b = colB;
      const docsA = Array.from(card.querySelectorAll('.pair-left'), ricoDe).filter(Boolean);
      Object.entries(colA).forEach(([k, v]) => {
        const doc = docsA.find(d => coincide(d, v));
        if (doc) (rico.col_a = rico.col_a || {})[k] = doc;
      });
      Object.assign(partesFirma, { colA, colB, pares: pairsMap });
      ak[qNum] = { type: newQ.type, answer: clave, pairs: pairsMap };

    } else if (newQ.type === 'ordering') {
      const { fijado } = estadoDeOrden(card);
      const filas = Array.from(card.querySelectorAll('.orden-fila'), f => {
        const campo = f.querySelector('.orden-texto');
        return { letra: f.dataset.letra, texto: campo.value, campo };
      });
      const { items, clave } = datosDeOrden(filas, fijado);
      newQ.data.items = items;
      filas.forEach(f => anotar('items', f.campo, f.letra));        // las letras de la pantalla ya van seguidas
      partesFirma.orden = clave.orden || null;
      ak[qNum] = { type: newQ.type, ...clave };

    } else if (newQ.type === 'essay') {
      // Sin respuesta que guardar — se califica manualmente en Moodle. La rúbrica, si la hay, va aparte.
      ak[qNum] = { type: newQ.type, answer: '' };
      const rubEl = card.querySelector('.q-rubrica');
      if (rubEl) {
        const rub = rubEl.value.trim();
        if (rub) newQ.data.info_calificador = rub; else delete newQ.data.info_calificador;
        anotar('info_calificador', rubEl);
      }

    } else if (newQ.type === 'shortanswer') {
      const ansEl = card.querySelector('.q-sa-answer');
      ak[qNum] = { type: newQ.type, answer: ansEl ? ansEl.value.trim() : '' };

    } else if (newQ.type === 'numerical') {
      const ansEl = card.querySelector('.q-nu-answer');
      ak[qNum] = { type: newQ.type, answer: ansEl ? ansEl.value.trim() : '' };
    }

    partesFirma.respuesta = (ak[qNum] || {}).answer;
    const firma = firmaRespuesta(newQ.type, partesFirma);
    if (firmas) firmas.push(firma);
    // «sugerida»: la respuesta es EXACTAMENTE la que propuso la IA y el docente aceptó (sugerencias.js).
    marcarSiCambio(newQ.data, respuestaCambio(_firmaInicial.get(card), firma), card.dataset.firmaSugerida === firma);

    // Imágenes que siguen en la tarjeta (el docente puede quitarlas) y
    // retroalimentación opcional (vacía = sin retroalimentación).
    if (conImagenes) {
      const quedan = imagenesDeTarjeta(card, qNum);
      if (quedan.length) newQ.data.images = quedan;
    }
    const fbEl = card.querySelector('.q-feedback');
    if (fbEl) {
      const fb = fbEl.value.trim();
      if (fb) newQ.data.feedback = fb; else delete newQ.data.feedback;
      anotar('feedback', fbEl);
    }
    if (Object.keys(rico).length) newQ.data.rico = rico;
    // La revisión de Cato vale para la pregunta que revisó: si cambió el enunciado, las opciones o la respuesta, sus
    // frases de «Revisar» ya no dicen la verdad y se quitan.
    if (newQ.data.revision_ia && !frasesVigentes(newQ.data.revision_ia, huellaRevision(newQ, ak[qNum])).length) {
      delete newQ.data.revision_ia;
    }

    if (newQ.data.avisos_ia) {
      const textos = textosDe(newQ.data);
      if (!_textosIniciales.has(card)) _textosIniciales.set(card, textos);
      newQ.data.avisos_ia = avisosVigentes(newQ.data.avisos_ia, _textosIniciales.get(card), textos);
    }

    qs.push(newQ);
  });
  return { questions: qs, answer_key: ak };
}

// Stats Updater
export const QUESTION_TYPE_DEFS = [
  { key: 'multichoice', label: 'Selección múltiple', colorVar: 'var(--color-mc)', bgVar: 'var(--color-mc-bg)', borderVar: 'var(--color-mc-border)' },
  { key: 'truefalse',   label: 'Verdadero o falso', colorVar: 'var(--color-tf)', bgVar: 'var(--color-tf-bg)', borderVar: 'var(--color-tf-border)' },
  { key: 'matching',    label: 'Emparejamiento', colorVar: 'var(--color-mt)', bgVar: 'var(--color-mt-bg)', borderVar: 'var(--color-mt-border)' },
  { key: 'cloze',       label: 'Completar',     colorVar: 'var(--color-cl)', bgVar: 'var(--color-cl-bg)', borderVar: 'var(--color-cl-border)' },
  { key: 'essay',       label: 'Desarrollo',    colorVar: 'var(--color-es)', bgVar: 'var(--color-es-bg)', borderVar: 'var(--color-es-border)' },
  { key: 'shortanswer', label: 'Respuesta corta', colorVar: 'var(--color-sa)', bgVar: 'var(--color-sa-bg)', borderVar: 'var(--color-sa-border)' },
  { key: 'numerical',   label: 'Numérica',      colorVar: 'var(--color-nu)', bgVar: 'var(--color-nu-bg)', borderVar: 'var(--color-nu-border)' },
  { key: 'ordering',    label: 'Ordenar',       colorVar: 'var(--color-or)', bgVar: 'var(--color-or-bg)', borderVar: 'var(--color-or-border)' },
];

// Único mapa tipo→etiqueta en español, reusado por el badge de cada
// tarjeta, los chips de filtro, "Añadir pregunta", los avisos y el
// resumen final: un mismo tipo se llama igual en toda la app (antes
// convivían "Cierto/Falso" y "Verdadero/Falso", "Emparejar" y
// "Emparejamiento").
export const QUESTION_TYPE_LABEL_MAP = Object.fromEntries(QUESTION_TYPE_DEFS.map(t => [t.key, t.label]));
