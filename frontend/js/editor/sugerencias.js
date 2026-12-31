/**
 * sugerencias.js — «Sugerir respuesta» (IA asistida; desde la 3.15 en TODOS los tipos, junto a «Mejorar redacción»).
 *
 * La IA PROPONE la respuesta de una pregunta. Reglas del producto que aquí se cumplen:
 *   · nunca se aplica sola: primero se muestra la propuesta (con su motivo y, si la pregunta ya tenía
 *     respuesta, la del docente al lado) y solo «Aceptar» la pone en la tarjeta;
 *   · se resuelve ENTERA: un emparejamiento con todas sus parejas, un «Completar» con todos sus espacios
 *     (el servidor rechaza una propuesta a medias);
 *   · si la pregunta no tenía respuesta, «Aceptar» la marca; si coincide con la del docente, solo se avisa;
 *   · queda marcada: la pregunta sale «Revisar» (origen «sugerida») mientras el docente no la edite;
 *   · es reversible: «Deshacer» devuelve la respuesta que había.
 * En «Desarrollo» propone la respuesta esperada para quien califica, en el campo de la rúbrica.
 * El servidor valida la propuesta contra las opciones de la pregunta (backend/ayuda_ia.py).
 */
import { apiFetch } from '../api.js';
import { notificar } from '../estado.js';
import { showToast } from '../ui/toast.js';
import { crearIconos, esc_html, scrollBehavior } from '../util.js';
import { collectEditorData, filasDeParejas, proponerTexto, rehacerParejas } from './tarjetas.js';
import { casoDePropuesta, describirSugerencia } from './sugerencias-logica.js';
import { filasConSugerencia } from './emparejamiento-logica.js';
import { estadoDeOrden, ponerOrden } from './ordenar.js';
import { pedirClaveSiFalta } from '../ui/clave.js';

const MAX_SIMULTANEAS = 2;
let enCurso = 0;

const tarjetas = () => Array.from(document.querySelectorAll('#editor-questions-container .editor-card'));

// ── La respuesta que hay ahora en la tarjeta, en la forma de la propuesta ─────
/** Las opciones con texto de un espacio de «Completar» (las posiciones del servidor cuentan solo esas). */
const opcionesConTexto = (hueco) => Array.from(hueco.querySelectorAll('.cloze-option-row'))
  .filter(f => f.querySelector('.cloze-option-input')?.value.trim());

function respuestaActual(card, tipo, pregunta, clave) {
  if (tipo === 'multichoice') {
    return { letras: [...card.querySelectorAll('.q-opt-correct')].filter(c => c.checked).map(c => c.dataset.letter) };
  }
  if (tipo === 'truefalse') return { respuesta: card.querySelector('.q-ans:checked')?.value || '' };
  if (tipo === 'shortanswer' || tipo === 'numerical') {
    return { respuesta: card.querySelector('.q-sa-answer, .q-nu-answer')?.value || '' };
  }
  if (tipo === 'matching') {
    // En los datos de la tarjeta cada concepto n lleva la letra de su fila; vacía si la fila no tiene pareja.
    const colB = pregunta.data.col_b || {};
    const pares = {};
    Object.entries((clave && clave.pairs) || {}).forEach(([n, l]) => { if (String(colB[l] || '').trim()) pares[n] = l; });
    return { pares };
  }
  if (tipo === 'ordering') { const o = estadoDeOrden(card); return { orden: o.fijado ? o.orden : null }; }
  if (tipo === 'cloze') {
    const huecos = {};
    ((clave && clave.huecos) || []).forEach(h => {
      const escrita = !h.elegir && (h.options || []).length < 2;
      huecos[h.letra] = escrita ? (h.options || []).slice(0, 1) : h.correct_idx || [];
    });
    return { huecos };
  }
  return null;
}

function opcionesCloze(clave) {
  const out = {};
  ((clave && clave.huecos) || []).forEach(h => { out[h.letra] = h.options || []; });
  return out;
}

// ── Aplicar la propuesta a la tarjeta, y poder deshacerla ─────────────────
const CONTROLES = '.q-opt-correct, .q-ans, .q-sa-answer, .q-nu-answer, .cloze-escrita, .cloze-option-row input[type="radio"], .cloze-option-row input[type="checkbox"]';

/** Foto de lo que define la respuesta (para «Deshacer»). En un emparejamiento, sus filas. */
function fotoRespuesta(card, tipo) {
  // También la marca «sugerida» que hubiera (de una propuesta aceptada antes): deshacer la devuelve tal cual.
  const firma = card.dataset.firmaSugerida;
  if (tipo === 'matching') return { firma, filas: filasDeParejas(card) };
  if (tipo === 'ordering') return { firma, ordenados: estadoDeOrden(card) };
  return { firma, controles: Array.from(card.querySelectorAll(CONTROLES)).map(el => ({ el, checked: el.checked, value: el.value })) };
}

function restaurar(card, foto) {
  if (!card.isConnected) return;
  if (foto.ordenados) ponerOrden(card, foto.ordenados.orden, foto.ordenados.fijado);
  if (foto.filas) rehacerParejas(card, foto.filas);
  (foto.controles || []).forEach(({ el, checked, value }) => {
    if (el.type === 'checkbox' || el.type === 'radio') el.checked = checked; else el.value = value;
  });
  if (foto.firma) card.dataset.firmaSugerida = foto.firma; else delete card.dataset.firmaSugerida;
  avisarCambio(card);
}

function avisarCambio(card) {
  // Desde un control de la tarjeta (y no desde la tarjeta): así lo oyen también los que escuchan dentro,
  // como el constructor de «Completar», que vuelve a pintar sus espacios sin marcar.
  (card.querySelector(CONTROLES) || card).dispatchEvent(new Event('change', { bubbles: true }));
  notificar('respuesta sugerida');
}

/** Pone la propuesta en los controles de la tarjeta. Devuelve false si no pudo (no se aplica a medias). */
export function aplicarSugerencia(card, tipo, sug, pregunta) {
  if (tipo === 'multichoice') {
    const casillas = [...card.querySelectorAll('.q-opt-correct')];
    const letras = new Set(sug.letras);
    if (![...letras].every(L => casillas.some(cb => cb.dataset.letter === L))) return false;
    casillas.forEach(cb => { cb.checked = letras.has(cb.dataset.letter); });
  } else if (tipo === 'truefalse') {
    const elegido = [...card.querySelectorAll('.q-ans')].find(b => b.value === sug.respuesta);
    if (!elegido) return false;
    elegido.checked = true;
  } else if (tipo === 'shortanswer' || tipo === 'numerical') {
    const campo = card.querySelector('.q-sa-answer, .q-nu-answer');
    if (!campo) return false;
    campo.value = sug.respuesta;
  } else if (tipo === 'matching') {
    const d = (pregunta && pregunta.data) || {};
    const filas = filasConSugerencia(d.col_a, d.col_b, sug.pares);
    if (!filas || !rehacerParejas(card, filas)) return false;
  } else if (tipo === 'ordering') {
    if (!ponerOrden(card, sug.orden || [])) return false;
  } else if (tipo === 'cloze') {
    const huecos = Array.from(card.querySelectorAll('.cloze-blank-card'));
    const cambios = [], escritas = [];
    for (const [letra, idx] of Object.entries(sug.huecos)) {
      const hueco = huecos[letra.charCodeAt(0) - 65];
      if (typeof idx === 'string') {
        const campo = hueco && hueco.querySelector('.cloze-escrita');
        if (!campo) return false;
        escritas.push([campo, idx]);
        continue;
      }
      const fila = hueco ? opcionesConTexto(hueco)[idx] : null;
      if (!fila) return false;
      cambios.push([hueco, fila]);
    }
    escritas.forEach(([campo, texto]) => { campo.value = texto; });
    cambios.forEach(([hueco, fila]) => hueco.querySelectorAll('.cloze-option-row').forEach(f => {
      const m = f.querySelector('input[type="radio"], input[type="checkbox"]');
      if (m) m.checked = f === fila;
    }));
  } else {
    return false;
  }
  return true;
}

// ── La propuesta en pantalla ──────────────────────────────────────────────
const TITULO = {
  vacia: 'Respuesta sugerida por la IA',
  distinta: 'La IA propone otra respuesta',
  igual: 'La IA coincide con tu respuesta',
};
const NOTA = {
  vacia: 'La pregunta no tiene respuesta. Verifica la propuesta antes de aceptarla: si la aceptas, queda marcada y la pregunta pasa a «Revisar».',
  distinta: 'Verifica cuál es la correcta. Si aceptas, la propuesta reemplaza tu respuesta y la pregunta pasa a «Revisar» (puedes deshacerlo).',
  igual: 'No hay nada que cambiar.',
};

/** Lo que importa de la pregunta para la propuesta: si cambió desde que se pidió, la propuesta ya no vale. */
function huellaDePregunta(pregunta) {
  const d = (pregunta && pregunta.data) || {};
  return JSON.stringify([pregunta && pregunta.type, d.stem, d.text, d.options, d.col_a, d.col_b, d.items]);
}

function mostrarPropuesta(card, pos, pregunta, clave, datos) {
  const ancla = card.querySelector('.q-sugerir');
  if (!ancla) return;
  ancla.replaceChildren();
  const tipo = datos.tipo;
  const extra = { opcionesCloze: opcionesCloze(clave) };
  const actual = respuestaActual(card, tipo, pregunta, clave);
  const caso = casoDePropuesta(tipo, actual, datos.sugerencia, pregunta);
  const propuesta = describirSugerencia(tipo, datos.sugerencia, pregunta, extra);
  const box = document.createElement('div');
  // `q-ia-propuesta`: «Generar XML» avisa de las propuestas sin aceptar ni rechazar.
  box.className = `q-ia-propuesta q-ia-respuesta q-ia-${caso}`;
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', `Respuesta sugerida por la IA para la pregunta ${pos}`);
  const filas = caso === 'distinta'
    ? `<dl class="q-ia-comparar">
        <div><dt>Tu respuesta</dt><dd>${esc_html(describirSugerencia(tipo, actual, pregunta, extra))}</dd></div>
        <div><dt>Propuesta de la IA</dt><dd><strong>${esc_html(propuesta)}</strong></dd></div>
      </dl>`
    : `<p class="q-ia-cambios-texto"><strong>${esc_html(propuesta)}</strong></p>`;
  const icono = datos.aviso ? 'triangle-alert' : caso === 'igual' ? 'circle-check' : 'lightbulb';
  box.innerHTML = `
    <p class="q-ia-cambios-titulo"><i data-lucide="${icono}" aria-hidden="true"></i> ${TITULO[caso]}${caso === 'igual' ? '' : ' <span class="opcional">— no se aplica hasta que la aceptes</span>'}</p>
    ${filas}
    ${datos.motivo ? `<p class="card-note"><strong>Motivo:</strong> ${esc_html(datos.motivo)}</p>` : ''}
    ${datos.aviso ? `<p class="card-note q-ia-aviso"><i data-lucide="triangle-alert" class="ico-14" aria-hidden="true"></i> ${esc_html(datos.aviso)}</p>` : ''}
    <p class="card-note">${datos.aviso && caso === 'igual' ? 'Revisa la pregunta: puede estar mal la respuesta o el enunciado.' : NOTA[caso]}</p>
    <div class="q-ia-acciones">
      ${caso === 'igual'
        ? `<button type="button" class="btn btn-ghost btn-sm q-ia-descartar"><i data-lucide="x" style="width:14px;height:14px;"></i> Cerrar</button>`
        : `<button type="button" class="btn btn-success btn-sm q-ia-aceptar"><i data-lucide="check" style="width:14px;height:14px;"></i> ${caso === 'distinta' ? 'Aceptar y reemplazar' : 'Aceptar'}</button>
           <button type="button" class="btn btn-ghost btn-sm q-ia-descartar"><i data-lucide="x" style="width:14px;height:14px;"></i> Rechazar</button>`}
    </div>`;
  ancla.appendChild(box);
  crearIconos(box);

  const huella = huellaDePregunta(pregunta);
  box.querySelector('.q-ia-aceptar')?.addEventListener('click', () => {
    // Si el docente cambió las opciones, las parejas o los espacios mientras miraba, la propuesta se pidió
    // para otra pregunta: no se aplica (podría marcar una opción que ya no es la que la IA leyó).
    const ahora = collectEditorData({ conImagenes: false }).questions[tarjetas().indexOf(card)];
    if (huellaDePregunta(ahora) !== huella) {
      box.remove();
      showToast(`Cambiaste la pregunta ${pos} después de pedir la propuesta. Vuelve a pedirla.`, 'info');
      return;
    }
    const foto = fotoRespuesta(card, tipo);
    if (!aplicarSugerencia(card, tipo, datos.sugerencia, pregunta)) {
      restaurar(card, foto);
      box.remove();
      showToast('No se pudo aplicar la propuesta a esta pregunta. Márcala tú.', 'error');
      return;
    }
    box.remove();
    // La firma de la respuesta recién puesta: mientras siga igual, el origen es «sugerida»;
    // si el docente la cambia después, la marca se quita (ver collectEditorData).
    const firmas = [];
    collectEditorData({ conImagenes: false, firmas });
    card.dataset.firmaSugerida = firmas[tarjetas().indexOf(card)];
    avisarCambio(card);
    showToast(`Respuesta sugerida aplicada en la pregunta ${pos}. Verifícala con tu documento`, 'success', {
      accion: { texto: 'Deshacer', alPulsar: () => { restaurar(card, foto); return null; } },
    });
  });
  box.querySelector('.q-ia-descartar').addEventListener('click', () => {
    box.remove();
    notificar(caso === 'igual' ? 'propuesta cerrada' : 'propuesta descartada');
  });
  (box.querySelector('.q-ia-aceptar') || box.querySelector('.q-ia-descartar')).focus({ preventScroll: true });
  box.scrollIntoView({ block: 'nearest', behavior: scrollBehavior() });
}

/** Desarrollo: la respuesta esperada va al campo de la rúbrica, como las otras propuestas de texto. */
function mostrarEsperada(card, pos, datos) {
  const area = card.querySelector('.q-rubrica');
  if (!area) return;
  area.closest('details').open = true;
  proponerTexto(area, datos.sugerencia.respuesta, {
    que: 'la rúbrica', pos, aviso: 'Respuesta esperada aplicada',
    nota: area.value.trim()
      ? 'Si la aceptas, reemplaza lo que hay en la rúbrica (puedes deshacerlo). En Moodle la ve quien califica, no el estudiante.'
      : 'Es la respuesta que espera quien califica. En Moodle la ve quien califica, no el estudiante.',
  });
}

/** Acción del botón «Sugerir respuesta» (data-accion="sugerirRespuesta"). */
export async function sugerirRespuesta(btn) {
  const card = btn.closest('.editor-card');
  if (!card || btn.disabled) return;
  if (enCurso >= MAX_SIMULTANEAS) {
    showToast(`Ya hay ${MAX_SIMULTANEAS} peticiones a la IA en curso. Espera a que termine una y vuelve a intentarlo.`, 'info');
    return;
  }
  if (!(await pedirClaveSiFalta('ayuda')) || !card.isConnected) return;
  const pos = tarjetas().indexOf(card);
  const { questions, answer_key } = collectEditorData();
  const pregunta = questions[pos];
  if (!pregunta) return;
  const clave = answer_key[pregunta.num] ?? null;

  const etiqueta = btn.querySelector('span');
  const textoBtn = etiqueta.textContent;
  btn.style.minWidth = `${btn.offsetWidth}px`;
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  etiqueta.textContent = 'Pensando…';
  btn.querySelector('svg, i')?.classList.add('girando');
  enCurso++;
  try {
    const res = await apiFetch('/api/sugerir_respuesta', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pregunta, respuesta: clave }),
    });
    const datos = await res.json().catch(() => ({}));
    if (!res.ok) {
      const d = datos.detail;
      throw new Error(typeof d === 'string' ? d : 'La IA no pudo responder. Intenta de nuevo.');
    }
    if (!card.isConnected) {
      showToast('La pregunta cambió mientras la IA respondía y su propuesta se descartó. Vuelve a pedirla.', 'info');
      return;
    }
    if (datos.tipo === 'essay') mostrarEsperada(card, pos + 1, datos);
    else mostrarPropuesta(card, pos + 1, pregunta, clave, datos);
  } catch (e) {
    showToast(e instanceof TypeError ? 'No se pudo conectar con la aplicación.' : e.message, 'error');
  } finally {
    enCurso--;
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    btn.style.minWidth = '';
    etiqueta.textContent = textoBtn;
    btn.querySelectorAll('.girando').forEach(el => el.classList.remove('girando'));
  }
}
