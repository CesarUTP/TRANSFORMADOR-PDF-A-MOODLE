/**
 * cato-editor.js — «Ayuda de Cato» en el editor (3.15, pedido del docente).
 *
 *   De TODA la evaluación (botón «Ayuda de Cato» de la barra):
 *     · Revisar la clave: Cato contesta sin ver la clave; lo que no cuadra queda como frase de «Revisar».
 *     · Escribir la retroalimentación de las preguntas que no la tienen: una propuesta en cada pregunta.
 *   De UNA pregunta:
 *     · Mejorar opciones incorrectas (selección múltiple): propuesta por opción, con lo que cambia.
 *     · Reescribir en otro tipo: se elige el tipo y se ve la pregunta nueva antes de reemplazar nada.
 *
 * Regla de siempre: la IA PROPONE. Nada cambia hasta «Aceptar»; lo aceptado se puede deshacer y queda «para
 * revisar». Las propuestas sin decidir llevan `q-ia-propuesta` («Generar XML» avisa de ellas).
 * La lógica pura (huellas, minutos, niveles, vista previa) está en revision-logica.js.
 */
import { apiFetch } from '../api.js';
import { estado, notificar } from '../estado.js';
import { puntosEnMoodle } from '../puntos.js';
import { pedirClaveSiFalta } from '../ui/clave.js';
import { showToast } from '../ui/toast.js';
import { ponerRico, ricoDe } from './campo-rico.js';
import { conservarFormato, enumerar, formatoAlReescribir } from './texto-rico-logica.js';
import { crearIconos, esc_html, scrollBehavior } from '../util.js';
import { FILTRO_REVISAR } from './procedencia.js';
import { abrirTarjeta, abiertasEnOrden } from './plegado.js';
import { togglePanel } from './paneles.js';
import { scrollToEditorCard } from './panel.js';
import { QUESTION_TYPE_DEFS, collectEditorData, diffHtml, iconoDeTipo, pedirIA, proponerTexto,
  renderEditor, syncParseResultFromDOM } from './tarjetas.js';
import { huellaRevision, resumenDeRevision, textoDeRevision, vistaDePregunta } from './revision-logica.js';

const tarjetas = () => Array.from(document.querySelectorAll('#editor-questions-container .editor-card'));
const BOTONES = (aceptar) => `
    <div class="q-ia-acciones">
      <button type="button" class="btn btn-success btn-sm q-ia-aceptar"><i data-lucide="check" style="width:14px;height:14px;"></i> ${aceptar}</button>
      <button type="button" class="btn btn-ghost btn-sm q-ia-descartar"><i data-lucide="x" style="width:14px;height:14px;"></i> Rechazar</button>
    </div>`;

export function toggleCatoMenu() {
  togglePanel('cato-tool-panel', 'flex');
}

// ── Acciones de toda la evaluación ──────────────────────────────────────

let _enCurso = false;   // una a la vez: cada una ya hace varias llamadas a la IA

async function _post(url, cuerpo) {
  const res = await apiFetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  const datos = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = datos.detail;
    throw new Error(typeof d === 'string' ? d : 'Cato no pudo responder. Inténtalo de nuevo.');
  }
  return datos;
}

function _salida(html = '') {
  const el = document.getElementById('cato-tool-resultado');
  if (!el) return null;
  el.innerHTML = html;
  crearIconos(el);
  return el;
}

async function _deTodaLaEvaluacion(btn, ocupado, trabajo) {
  if (!btn || btn.disabled) return;
  if (_enCurso) {
    showToast('Cato ya está trabajando en la evaluación. Espera a que termine.', 'info');
    return;
  }
  if (!(await pedirClaveSiFalta('ayuda'))) return;
  const etiqueta = btn.querySelector('span');
  const texto = etiqueta.textContent;
  btn.style.minWidth = `${btn.offsetWidth}px`;
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  etiqueta.textContent = ocupado;
  btn.querySelector('svg, i')?.classList.add('girando');
  _enCurso = true;
  try {
    await trabajo();
  } catch (e) {
    _salida('');
    showToast(e instanceof TypeError ? 'No se pudo conectar con la aplicación.' : e.message, 'error');
  } finally {
    _enCurso = false;
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    btn.style.minWidth = '';
    etiqueta.textContent = texto;
    btn.querySelectorAll('.girando').forEach(el => el.classList.remove('girando'));
  }
}

/** Las tarjetas siguen siendo las mismas que se mandaron (nadie volvió a dibujar el editor mientras Cato trabajaba). */
const siguenIgual = (cards) => cards.length > 0 && cards.every(c => c.isConnected) && tarjetas().length === cards.length;

/** «Revisar la clave»: las frases quedan en la pregunta revisada (data.revision_ia) mientras no cambie. */
export function revisarClave(btn) {
  return _deTodaLaEvaluacion(btn, 'Revisando…', async () => {
    const cards = tarjetas();
    const { questions, answer_key } = collectEditorData();
    const huellas = questions.map(q => huellaRevision(q, answer_key[q.num]));
    _salida('<span class="cato-trabajando">Cato está contestando tu evaluación sin ver la clave…</span>');
    const datos = await _post('/api/revisar_clave', { preguntas: questions, clave: answer_key });
    if (!siguenIgual(cards)) {
      _salida('');
      showToast('La evaluación cambió mientras Cato revisaba. Vuelve a pedirlo.', 'info');
      return;
    }
    const res = estado.currentParseResult;
    const porNum = new Map((datos.resultados || []).map(r => [r.num, r]));
    cards.forEach((card, i) => {
      const q = res && res.questions && res.questions[Number(card.dataset.idx)];
      const r = porNum.get(i + 1);
      if (!q || !q.data || !r || r.estado === 'sin_comprobar') return;
      if (Array.isArray(r.frases) && r.frases.length) q.data.revision_ia = { huella: huellas[i], frases: r.frases };
      else delete q.data.revision_ia;
    });
    notificar('revisión de la clave');
    const resumen = resumenDeRevision(datos.resultados);
    const texto = textoDeRevision(resumen, datos.otros_tipos || 0);
    _salida(`<span>${esc_html(texto)}</span>${resumen.revisar
      ? ` <button type="button" class="text-link" data-accion="selectFilter" data-arg="${FILTRO_REVISAR}">Ver las que revisar</button>` : ''}`);
    showToast(resumen.revisar ? `Cato marcó ${resumen.revisar} para revisar` : 'Cato revisó la clave', resumen.revisar ? 'info' : 'success');
  });
}

/** «Escribir la retroalimentación»: una propuesta en cada pregunta que no la tiene. */
export function escribirRetroalimentaciones(btn) {
  return _deTodaLaEvaluacion(btn, 'Escribiendo…', async () => {
    const cards = tarjetas();
    const { questions, answer_key } = collectEditorData();
    const faltan = questions.filter((q, i) => !String((q.data || {}).feedback || '').trim()
      && !cards[i].querySelector('.q-feedback-box .q-ia-propuesta'));
    if (!faltan.length) {
      _salida('');
      showToast('Todas las preguntas ya tienen retroalimentación.', 'info');
      return;
    }
    _salida(`<span class="cato-trabajando">Cato está escribiendo la retroalimentación de ${faltan.length === 1 ? '1 pregunta' : `${faltan.length} preguntas`}…</span>`);
    const datos = await _post('/api/retroalimentaciones', { preguntas: faltan, clave: answer_key });
    if (!siguenIgual(cards)) {
      _salida('');
      showToast('La evaluación cambió mientras Cato escribía. Vuelve a pedirlo.', 'info');
      return;
    }
    let primera = null, puestas = 0;
    (datos.retroalimentaciones || []).forEach(({ num, texto }) => {
      const card = cards[num - 1];
      const area = card && card.querySelector('.q-feedback');
      if (!area || area.value.trim() || !texto) return;      // el docente la escribió mientras: no se le propone encima
      abrirTarjeta(card);
      area.closest('details').open = true;
      proponerTexto(area, texto, { que: 'la retroalimentación', pos: num, aviso: 'Retroalimentación aplicada', enfocar: false });
      puestas++;
      primera = primera || card;
    });
    if (!puestas) {
      _salida('');
      showToast('Cato no pudo escribir la retroalimentación. Inténtalo de nuevo.', 'error');
      return;
    }
    const faltaron = (datos.sin_escribir || []).length;
    _salida(`<span>${esc_html(`Cato propuso ${puestas === 1 ? '1 retroalimentación' : `${puestas} retroalimentaciones`}: acéptalas o recházalas en cada pregunta.${faltaron ? ` ${faltaron === 1 ? '1 quedó' : `${faltaron} quedaron`} sin escribir.` : ''}`)}</span> <button type="button" class="text-link cato-ir-primera">Ir a la primera</button>`)
      ?.querySelector('.cato-ir-primera')?.addEventListener('click', () => {
        if (primera && primera.isConnected) {
          scrollToEditorCard(primera);
          primera.querySelector('.q-feedback-box .q-ia-aceptar')?.focus({ preventScroll: true });
        }
      });
    notificar('retroalimentación propuesta');
  });
}

// ── Mejorar opciones incorrectas (una pregunta) ─────────────────────────

function _opcionesDe(card) {
  return Object.fromEntries(Array.from(card.querySelectorAll('.q-opt')).map(el => [el.dataset.letter, el.value]));
}

function _marcadasDe(card) {
  return Array.from(card.querySelectorAll('.q-opt-correct')).filter(x => x.checked).map(x => x.dataset.letter).join();
}

export function mejorarOpciones(btn) {
  const card = btn.closest('.editor-card');
  if (!card) return undefined;
  const antes = _opcionesDe(card), marcadas = _marcadasDe(card);
  return pedirIA(btn, '/api/mejorar_opciones', (pregunta, respuesta) => ({ pregunta, respuesta }),
    (c, datos, pos) => mostrarOpciones(c, datos, pos, antes, marcadas), 'Mejorando…');
}

function mostrarOpciones(card, datos, pos, antes, marcadas) {
  const ancla = card.querySelector('.q-opciones-ia');
  if (!ancla) return;
  ancla.replaceChildren();
  const cambios = Object.entries(datos.opciones || {}).filter(([L]) => L in antes);
  if (!cambios.length) {
    showToast(`Las opciones incorrectas de la pregunta ${pos} ya estaban bien`, 'info');
    return;
  }
  const campoDe = L => card.querySelector(`.q-opt[data-letter="${CSS.escape(L)}"]`);
  const pierden = cambios.filter(([L, t]) => { const doc = ricoDe(campoDe(L)); return doc && conservarFormato(doc, t).perdido.length; })
    .map(([L]) => L);
  const box = document.createElement('div');
  box.className = 'q-ia-propuesta';
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', `Opciones incorrectas propuestas por la IA para la pregunta ${pos}`);
  box.innerHTML = `
    <p class="q-ia-cambios-titulo"><i data-lucide="wand-sparkles" aria-hidden="true"></i> Propuesta de la IA <span class="opcional">— no se aplica hasta que la aceptes</span></p>
    <ul class="q-ia-opciones">${cambios.map(([L, t]) => `<li><span class="q-ia-letra">${esc_html(L)}</span><p class="q-ia-cambios-texto">${diffHtml(antes[L], t) ?? esc_html(t)}</p></li>`).join('')}</ul>
    ${datos.motivo ? `<p class="card-note"><strong>Motivo:</strong> ${esc_html(datos.motivo)}</p>` : ''}
    <p class="card-note">La correcta no cambia. Comprueba que cada opción nueva siga siendo incorrecta.</p>
    ${pierden.length ? `<p class="q-ia-pierde">Si la aceptas, se pierde parte del formato de ${pierden.length === 1 ? 'la opción' : 'las opciones'} ${esc_html(enumerar(pierden))}.</p>` : ''}
    ${BOTONES('Aceptar')}`;
  ancla.appendChild(box);
  crearIconos(box);
  const poner = (textos, llevar = false) => {
    Object.entries(textos).forEach(([L, t]) => {
      const el = campoDe(L);
      if (!el) return;
      const doc = llevar ? ricoDe(el) : null;
      el.value = t;                                       // al deshacer, el campo recupera su formato
      if (doc) ponerRico(el, conservarFormato(doc, t).doc);
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.classList.remove('q-ia-aplicado');
      void el.offsetWidth;
      el.classList.add('q-ia-aplicado');
    });
  };
  box.querySelector('.q-ia-aceptar').addEventListener('click', () => {
    const ahora = _opcionesDe(card);
    if (_marcadasDe(card) !== marcadas || Object.keys(antes).some(L => ahora[L] !== antes[L]) || Object.keys(ahora).length !== Object.keys(antes).length) {
      box.remove();
      showToast(`Cambiaste las opciones de la pregunta ${pos} después de pedir la propuesta. Vuelve a pedirla.`, 'info');
      return;
    }
    box.remove();
    const previas = Object.fromEntries(cambios.map(([L]) => [L, antes[L]]));
    poner(Object.fromEntries(cambios), true);
    notificar('opciones mejoradas');
    card.querySelector(`.q-opt[data-letter="${CSS.escape(cambios[0][0])}"]`)?.focus({ preventScroll: true });
    showToast(`Opciones incorrectas aplicadas en la pregunta ${pos}`, 'success', {
      accion: { texto: 'Deshacer', alPulsar: () => { if (card.isConnected) { poner(previas); notificar('opciones restauradas'); } return null; } },
    });
  });
  box.querySelector('.q-ia-descartar').addEventListener('click', () => {
    box.remove();
    card.querySelector('.q-opt-mejorar')?.focus({ preventScroll: true });
    notificar('propuesta descartada');
  });
  box.querySelector('.q-ia-aceptar').focus({ preventScroll: true });
  box.scrollIntoView({ block: 'nearest', behavior: scrollBehavior() });
}

// ── Reescribir en otro tipo (una pregunta) ──────────────────────────────

function _cerrarTipo(card, devolverFoco = false) {
  card.querySelector('.q-tipo-ia')?.replaceChildren();
  const btn = card.querySelector('.q-tipo-btn');
  btn?.setAttribute('aria-expanded', 'false');
  if (devolverFoco) btn?.focus({ preventScroll: true });
}

/** Primer paso: elegir el tipo. No llama a la IA. */
export function abrirCambioTipo(btn) {
  const card = btn.closest('.editor-card');
  const ancla = card && card.querySelector('.q-tipo-ia');
  if (!ancla) return;
  if (ancla.querySelector('.q-tipo-elegir')) { _cerrarTipo(card, true); return; }
  const actual = card.dataset.qtype;
  ancla.replaceChildren();
  const box = document.createElement('div');
  box.className = 'q-tipo-elegir';
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', 'Tipo en el que Cato reescribe la pregunta');
  box.innerHTML = `
    <p class="q-ia-cambios-titulo"><i data-lucide="replace" aria-hidden="true"></i> ¿En qué tipo la reescribe Cato?</p>
    <div class="q-tipo-opciones">${QUESTION_TYPE_DEFS.filter(t => t.key !== actual).map(t => `
      <button type="button" class="btn btn-ghost btn-sm q-tipo-opcion" data-tipo="${t.key}">${iconoDeTipo(t.key, 'q-tipo-icono')}<span data-etiqueta>${esc_html(t.label)}</span></button>`).join('')}
    </div>
    <p class="card-note">Escribe la misma pregunta en el tipo que elijas. La ves antes de que cambie nada.</p>
    <div class="q-ia-acciones"><button type="button" class="btn btn-ghost btn-sm q-tipo-cancelar">Cancelar</button></div>`;
  ancla.appendChild(box);
  crearIconos(box);
  btn.setAttribute('aria-expanded', 'true');
  box.querySelector('.q-tipo-cancelar').addEventListener('click', () => _cerrarTipo(card, true));
  box.querySelectorAll('.q-tipo-opcion').forEach(b => b.addEventListener('click', () => {
    const tipo = b.dataset.tipo;
    const pos = tarjetas().indexOf(card);
    const { questions, answer_key } = collectEditorData({ conImagenes: false });
    const huella = huellaRevision(questions[pos], answer_key[pos + 1]);
    pedirIA(b, '/api/cambiar_tipo', (pregunta, respuesta) => ({ pregunta, respuesta, tipo }),
      (c, datos, n) => mostrarTipo(c, datos, n, huella), 'Reescribiendo…');
  }));
  box.querySelector('.q-tipo-opcion')?.focus({ preventScroll: true });
}

function _vistaHtml(datos) {
  const v = vistaDePregunta(datos.pregunta, datos.respuesta);
  const tipo = datos.pregunta.type;
  const items = v.items.length ? `<ul class="q-ia-opciones">${v.items.map(it => `
      <li${it.correcta ? ' class="es-correcta"' : ''}><span class="q-ia-letra">${esc_html(it.etiqueta)}</span>
        <p class="q-ia-cambios-texto">${esc_html(it.texto)}${it.correcta ? ' <span class="q-ia-correcta">correcta</span>' : ''}</p></li>`).join('')}</ul>` : '';
  const etiqueta = tipo === 'truefalse' ? 'La afirmación es' : 'Respuesta';
  return `<p class="q-ia-cambios-texto q-ia-enunciado">${esc_html(v.enunciado)}</p>${items}
    ${v.respuesta ? `<p class="card-note"><strong>${etiqueta}:</strong> ${esc_html(v.respuesta)}</p>` : ''}
    ${v.rubrica ? `<p class="card-note"><strong>Rúbrica:</strong> ${esc_html(v.rubrica)}</p>` : ''}
    ${datos.pregunta.data.feedback ? `<p class="card-note"><strong>Retroalimentación:</strong> ${esc_html(datos.pregunta.data.feedback)}</p>` : ''}`;
}

function mostrarTipo(card, datos, pos, huella) {
  const ancla = card.querySelector('.q-tipo-ia');
  if (!ancla || !datos.pregunta) return;
  ancla.replaceChildren();
  card.querySelector('.q-tipo-btn')?.setAttribute('aria-expanded', 'false');
  const nombre = (QUESTION_TYPE_DEFS.find(t => t.key === datos.pregunta.type) || {}).label || datos.pregunta.type;
  const box = document.createElement('div');
  box.className = 'q-ia-propuesta q-ia-tipo';
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', `Pregunta ${pos} reescrita por la IA como ${nombre}`);
  const idxActual = tarjetas().indexOf(card);
  const actual = collectEditorData({ conImagenes: false }).questions[idxActual];
  const { perdido } = formatoAlReescribir(actual && actual.data, datos.pregunta.data);
  box.innerHTML = `
    <p class="q-ia-cambios-titulo">${iconoDeTipo(datos.pregunta.type, 'q-tipo-icono')} La pregunta como ${esc_html(nombre.toLowerCase())} <span class="opcional">— no se aplica hasta que la aceptes</span></p>
    ${_vistaHtml(datos)}
    <p class="card-note">Al aceptarla reemplaza la pregunta ${pos}; conserva sus puntos, sus imágenes y su enunciado compartido. Queda para revisar.</p>
    ${perdido.length ? `<p class="q-ia-pierde">Al aceptarla se pierde ${esc_html(enumerar(perdido))}.</p>` : ''}
    ${BOTONES('Aceptar y reemplazar')}`;
  ancla.appendChild(box);
  crearIconos(box);
  box.querySelector('.q-ia-aceptar').addEventListener('click', () => {
    const idx = tarjetas().indexOf(card);
    const { questions, answer_key } = collectEditorData({ conImagenes: false });
    if (idx < 0 || huellaRevision(questions[idx], answer_key[idx + 1]) !== huella) {
      box.remove();
      showToast(`Cambiaste la pregunta ${pos} después de pedir la propuesta. Vuelve a pedirla.`, 'info');
      return;
    }
    reemplazarPregunta(idx, datos);
  });
  box.querySelector('.q-ia-descartar').addEventListener('click', () => {
    box.remove();
    card.querySelector('.q-tipo-btn')?.focus({ preventScroll: true });
    notificar('propuesta descartada');
  });
  box.querySelector('.q-ia-aceptar').focus({ preventScroll: true });
  box.scrollIntoView({ block: 'nearest', behavior: scrollBehavior() });
}

function reemplazarPregunta(idx, datos) {
  syncParseResultFromDOM();
  const res = estado.currentParseResult;
  const vieja = res.questions[idx];
  if (!vieja) return;
  const claveVieja = res.answer_key[vieja.num];
  const data = { ...datos.pregunta.data };
  // Lo que es de la pregunta y no de su tipo: el enunciado compartido, las imágenes y la página del original.
  ['contexto', 'images', 'page'].forEach(k => { if (vieja.data && vieja.data[k] !== undefined) data[k] = vieja.data[k]; else delete data[k]; });
  delete data.origen_respuesta;
  delete data.confianza;
  const { rico } = formatoAlReescribir(vieja.data, data);
  if (rico) data.rico = rico;
  else delete data.rico;
  res.questions[idx] = { ...vieja, type: datos.pregunta.type, data };
  // «Completar» vale puntos enteros, al menos uno por espacio (Moodle suma los de sus espacios): como al agregar una.
  if (datos.pregunta.type === 'cloze') res.questions[idx].points = puntosEnMoodle(data.text || '', vieja.points).enMoodle;
  res.answer_key[vieja.num] = { ...(datos.respuesta || {}), type: datos.pregunta.type };
  renderEditor(res, { abiertas: abiertasEnOrden() });
  const nueva = tarjetas()[idx];
  if (nueva) {
    abrirTarjeta(nueva);
    scrollToEditorCard(nueva);
    nueva.querySelector('.q-stem, .cloze-builder [contenteditable], .cloze-builder textarea')?.focus({ preventScroll: true });
  }
  notificar('tipo cambiado');
  showToast(`La pregunta ${idx + 1} quedó como ${(QUESTION_TYPE_DEFS.find(t => t.key === datos.pregunta.type) || {}).label?.toLowerCase() || 'otro tipo'}`, 'success', {
    accion: {
      texto: 'Deshacer', alPulsar: () => {
        const i = nueva ? tarjetas().indexOf(nueva) : -1;
        if (i < 0) { showToast('Ya no se puede deshacer: la evaluación cambió.', 'info'); return null; }
        syncParseResultFromDOM();
        const r = estado.currentParseResult;
        const num = r.questions[i].num;
        r.questions[i] = { ...vieja, num };
        r.answer_key[num] = claveVieja;
        renderEditor(r, { abiertas: abiertasEnOrden() });
        notificar('tipo restaurado');
        return tarjetas()[i]?.querySelector('.q-tipo-btn') || null;
      },
    },
  });
}
