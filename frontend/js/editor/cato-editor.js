/**
 * cato-editor.js — «Ayuda de Cato» en el editor (3.15, pedido del docente).
 *
 *   De TODA la evaluación (botón «Ayuda de Cato» de la barra):
 *     · Revisar la clave: Cato contesta sin ver la clave; lo que no cuadra queda como frase de «Revisar».
 *     · Escribir la retroalimentación de las preguntas que no la tienen: una propuesta en cada pregunta.
 *   De UNA pregunta:
 *     · Mejorar opciones incorrectas (selección múltiple): propuesta por opción, con lo que cambia.
 *     · «Más con Cato» (3.30): dame otra (una pregunta nueva del mismo tema), reescribir en otro tipo y agregar formato
 *       (tabla, fórmula o código). Las tres muestran la pregunta como quedaría antes de cambiar nada.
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
import { conservarFormato, desdePlano, enumerar, formatoAlReescribir } from './texto-rico-logica.js';
import { vistaDeDoc } from './rico-pm.js';
import { crearIconos, esc_html, scrollBehavior } from '../util.js';
import { FILTRO_REVISAR } from './procedencia.js';
import { abrirTarjeta, abiertasEnOrden } from './plegado.js';
import { togglePanel } from './paneles.js';
import { scrollToEditorCard } from './panel.js';
import { QUESTION_TYPE_DEFS, collectEditorData, diffHtml, iconoDeTipo, pedirIA, proponerTexto,
  renderEditor, syncParseResultFromDOM } from './tarjetas.js';
import { huellaRevision, pedidoDeOtra, resumenDeRevision, textoDeRevision, vistaDePregunta } from './revision-logica.js';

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
    _salida('<span class="cato-trabajando">Cato está resolviendo tu evaluación para compararla con la clave…</span>');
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
    (datos.retroalimentaciones || []).forEach(({ num, texto, rico }) => {
      const card = cards[num - 1];
      const area = card && card.querySelector('.q-feedback');
      if (!area || area.value.trim() || !texto) return;      // el docente la escribió mientras: no se le propone encima
      abrirTarjeta(card);
      area.closest('details').open = true;
      proponerTexto(area, texto, { que: 'la retroalimentación', pos: num, aviso: 'Retroalimentación aplicada', enfocar: false, rico });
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
  const suyo = L => (datos.rico || {})[L] || null;         // el código que escribió la IA en la opción nueva
  const pierden = cambios.filter(([L, t]) => { const doc = !suyo(L) && ricoDe(campoDe(L)); return doc && conservarFormato(doc, t).perdido.length; })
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
      if (llevar && suyo(L)) ponerRico(el, suyo(L));
      else if (doc) ponerRico(el, conservarFormato(doc, t).doc);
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

// ── «Más con Cato» (una pregunta) ───────────────────────────────────────

function _cerrarMas(card, devolverFoco = false) {
  card.querySelector('.q-tipo-ia')?.replaceChildren();
  const btn = card.querySelector('.q-tipo-btn');
  btn?.setAttribute('aria-expanded', 'false');
  if (devolverFoco) btn?.focus({ preventScroll: true });
}

/** Una caja dentro de la pregunta (reemplaza a la que hubiera) con su «Cancelar». Devuelve la caja. */
function _caja(card, etiqueta, html, clase = '') {
  const ancla = card.querySelector('.q-tipo-ia');
  const box = document.createElement('div');
  box.className = `q-tipo-elegir ${clase}`.trim();
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', etiqueta);
  box.innerHTML = html;
  ancla.replaceChildren(box);
  crearIconos(box);
  card.querySelector('.q-tipo-btn')?.setAttribute('aria-expanded', 'true');
  box.querySelector('.q-tipo-cancelar')?.addEventListener('click', () => _cerrarMas(card, true));
  box.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    e.stopPropagation();
    _cerrarMas(card, true);
  });
  return box;
}

/** Lo que tenía la pregunta al pedir la propuesta: si cambió mientras tanto, no se reemplaza. */
function _huellaDe(card) {
  const pos = tarjetas().indexOf(card);
  const { questions, answer_key } = collectEditorData({ conImagenes: false });
  const q = questions[pos];
  return q ? `${huellaRevision(q, answer_key[pos + 1])}·${JSON.stringify([q.data.rico, q.data.col_a, q.data.col_b, q.data.items, answer_key[pos + 1]?.pairs, answer_key[pos + 1]?.orden])}` : '';
}

/** ¿Trae la pregunta? Sin ella no hay nada que mostrar: se dice, en vez de que el botón parezca no hacer nada. */
function _llego(datos) {
  if (datos.pregunta?.data) return true;
  showToast('Cato no devolvió la pregunta. Vuelve a intentarlo.', 'error');
  return false;
}

const nombreDeTipo = tipo => (QUESTION_TYPE_DEFS.find(t => t.key === tipo) || {}).label || tipo;

export function abrirMasConCato(btn) {
  const card = btn.closest('.editor-card');
  if (!card) return;
  if (card.querySelector('.q-tipo-ia .q-tipo-elegir')) { _cerrarMas(card, true); return; }
  const accion = (que, icono, nombre, texto) => `
    <button type="button" class="q-mas-opcion" data-mas="${que}"><i data-lucide="${icono}" aria-hidden="true"></i>
      <span class="q-mas-nombre" data-etiqueta>${nombre}</span><span class="q-mas-texto">${texto}</span></button>`;
  const box = _caja(card, 'Más ayudas de Cato', `
    <p class="q-ia-cambios-titulo"><i data-lucide="bot" aria-hidden="true"></i> ¿Qué hago con esta pregunta? <span class="opcional">— la ves antes de que cambie nada</span></p>
    ${accion('otra', 'refresh-cw', 'Dame otra', 'Una pregunta nueva en su lugar: mismo tema y mismo tipo. Puedes pedirla con una tabla, más exigente o más corta.')}
    ${accion('formato', 'table-2', 'Agregar formato', 'Los datos en una tabla, la fórmula escrita como fórmula y el código como código, sin cambiar palabras ni números.')}
    ${accion('tipo', 'replace', 'Reescribir en otro tipo', 'La misma pregunta escrita, por ejemplo, como completar o como desarrollo.')}
    <div class="q-ia-acciones"><button type="button" class="btn btn-ghost btn-sm q-tipo-cancelar">Cancelar</button></div>`);
  box.querySelector('[data-mas="otra"]').addEventListener('click', () => _elegirOtra(card));
  box.querySelector('[data-mas="tipo"]').addEventListener('click', () => _elegirTipo(card));
  box.querySelector('[data-mas="formato"]').addEventListener('click', e => _pedirFormato(card, e.currentTarget));
  box.querySelector('[data-mas="otra"]').focus({ preventScroll: true });
}

function _elegirTipo(card) {
  const actual = card.dataset.qtype;
  const box = _caja(card, 'Tipo en el que Cato reescribe la pregunta', `
    <p class="q-ia-cambios-titulo"><i data-lucide="replace" aria-hidden="true"></i> ¿En qué tipo la reescribo?</p>
    <div class="q-tipo-opciones">${QUESTION_TYPE_DEFS.filter(t => t.key !== actual).map(t => `
      <button type="button" class="btn btn-ghost btn-sm q-tipo-opcion" data-tipo="${t.key}">${iconoDeTipo(t.key, 'q-tipo-icono')}<span data-etiqueta>${esc_html(t.label)}</span></button>`).join('')}
    </div>
    <div class="q-ia-acciones"><button type="button" class="btn btn-ghost btn-sm q-tipo-cancelar">Cancelar</button></div>`);
  box.querySelectorAll('.q-tipo-opcion').forEach(b => b.addEventListener('click', () => {
    const tipo = b.dataset.tipo, huella = _huellaDe(card);
    pedirIA(b, '/api/cambiar_tipo', (pregunta, respuesta) => ({ pregunta, respuesta, tipo }), (c, datos, pos) => {
      if (!b.isConnected || !_llego(datos)) return;      // la canceló mientras Cato escribía
      const actualizada = collectEditorData({ conImagenes: false }).questions[pos - 1];
      const nombre = nombreDeTipo(datos.pregunta.type).toLowerCase();
      mostrarNueva(c, datos, pos, huella, {
        titulo: `La pregunta como ${nombre}`, aceptar: 'Aceptar y reemplazar', hecho: n => `La pregunta ${n} quedó como ${nombre}`,
        // Desde cero y sin puntos tocados, el total se reparte según el tipo: el nuevo puede valer otra cosa.
        nota: `Al aceptarla reemplaza la pregunta ${pos}; conserva ${estado.currentUploadMetadata?.reparto_auto ? '' : 'sus puntos, '}sus imágenes y su enunciado compartido. Queda para revisar.`,
        perdido: formatoAlReescribir(actualizada && actualizada.data, datos.pregunta.data).perdido,
      });
    }, 'Reescribiendo…');
  }));
  box.querySelector('.q-tipo-opcion')?.focus({ preventScroll: true });
}

// Lo que se puede pedir de la otra. Cada grupo admite una sola: marcar «Más sencilla» quita «Más exigente».
const PEDIR = [['recurso', 'tabla', 'Con una tabla'], ['recurso', 'formula', 'Con una fórmula'], ['recurso', 'codigo', 'Con código'],
  ['cambio', 'mas', 'Más exigente'], ['cambio', 'menos', 'Más sencilla'], ['corta', 'si', 'Más corta']];

function _elegirOtra(card) {
  const tipo = card.dataset.qtype;
  const caben = PEDIR.filter(([grupo]) => grupo !== 'recurso' || !['matching', 'cloze', 'ordering'].includes(tipo));
  const id = `otra-texto-${tarjetas().indexOf(card)}`;
  const box = _caja(card, 'Cómo quieres la otra pregunta', `
    <p class="q-ia-cambios-titulo"><i data-lucide="refresh-cw" aria-hidden="true"></i> ¿Cómo quieres la otra?</p>
    <div class="ia-chips q-otra-chips" role="group" aria-label="Lo que le pides (opcional)">${caben.map(([grupo, valor, texto]) => `
      <label class="ia-chip"><input type="checkbox" data-grupo="${grupo}" value="${valor}"><span>${texto}</span></label>`).join('')}</div>
    <label class="field-label" for="${id}">Algo más <span class="opcional">(opcional)</span></label>
    <input type="text" class="form-input q-otra-texto" id="${id}" maxlength="240" autocomplete="off" placeholder="Ej.: que use decimales">
    <p class="card-note">Será del mismo tema y del mismo tipo, sin repetir las que ya tienes.</p>
    <div class="q-ia-acciones">
      <button type="button" class="btn btn-primary btn-sm q-otra-pedir"><i data-lucide="refresh-cw" style="width:14px;height:14px;"></i> <span>Dame otra</span></button>
      <button type="button" class="btn btn-ghost btn-sm q-tipo-cancelar">Cancelar</button>
    </div>`);
  const marcas = Array.from(box.querySelectorAll('.q-otra-chips input'));
  marcas.forEach(m => m.addEventListener('change', () => {
    if (m.checked) marcas.forEach(x => { if (x !== m && x.dataset.grupo === m.dataset.grupo) x.checked = false; });
  }));
  const pedir = box.querySelector('.q-otra-pedir');
  box.querySelector('.q-otra-texto').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); pedir.click(); } });
  pedir.addEventListener('click', () => {
    const huella = _huellaDe(card);
    const pedido = pedidoDeOtra(marcas.filter(m => m.checked).map(m => [m.dataset.grupo, m.value]), box.querySelector('.q-otra-texto').value);
    const pos = tarjetas().indexOf(card);
    const { questions } = collectEditorData({ conImagenes: false });
    const otras = questions.filter((_, i) => i !== pos).map(q => String(q.data.stem || q.data.text || '').slice(0, 300)).filter(Boolean);
    pedirIA(pedir, '/api/otra_pregunta',
      (pregunta, respuesta) => ({ pregunta, respuesta, pedido, otras, base: (estado.catoBases || {})[pregunta.data.lote_ia] || {} }),
      (c, datos, n) => {
        if (!pedir.isConnected || !_llego(datos)) return;
        mostrarNueva(c, datos, n, huella, {
          titulo: 'La otra pregunta', aceptar: 'Aceptar y reemplazar', hecho: x => `Cato cambió la pregunta ${x} por otra`, sinFormatoViejo: true,
          nota: `Al aceptarla reemplaza la pregunta ${n}; conserva sus puntos, sus imágenes y su enunciado compartido.`, otraVez: () => _elegirOtra(c),
        });
      }, 'Escribiéndola…');
  });
  marcas[0]?.focus({ preventScroll: true });
}

function _pedirFormato(card, btn) {
  const huella = _huellaDe(card);
  pedirIA(btn, '/api/agregar_formato', (pregunta, respuesta) => ({ pregunta, respuesta }), (c, datos, pos) => {
    if (!btn.isConnected || !_llego(datos)) return;
    if (!datos.cambio) {
      _cerrarMas(c, true);
      showToast(`En la pregunta ${pos} no vi datos para una tabla, fórmulas ni código que poner con formato.`, 'info');
      return;
    }
    const conTabla = Object.values(datos.pregunta.data.rico || {}).some(d => Array.isArray(d) && d.some(b => b.t === 'tabla'));
    mostrarNueva(c, datos, pos, huella, {
      titulo: 'La pregunta con formato', aceptar: 'Aceptar', hecho: n => `Formato agregado en la pregunta ${n}`, entera: true, perdido: datos.perdido || [],
      nota: `No cambié palabras ni números.${conTabla ? ' Comprueba que cada dato quedó en su sitio de la tabla.' : ''}`,
    });
  }, 'Dando formato…');
}

/** La pregunta propuesta, como se verá: con sus tablas, su código y sus fórmulas. */
function _vista(datos) {
  const { data, type } = datos.pregunta;
  const v = vistaDePregunta(datos.pregunta, datos.respuesta);
  const rico = data.rico || {};
  const caja = document.createElement('div');
  const texto = (contenido, doc, clase) => {
    const el = vistaDeDoc(doc || desdePlano(contenido));
    if (clase) el.classList.add(clase);
    return el;
  };
  // En «Completar» el enunciado se muestra sin las opciones dentro de sus espacios: el formato, en el editor.
  caja.appendChild(texto(v.enunciado, type === 'cloze' ? null : rico.stem, 'q-ia-enunciado'));
  if (v.items.length) {
    const lista = document.createElement('ul');
    lista.className = 'q-ia-opciones';
    v.items.forEach(it => {
      const li = document.createElement('li');
      if (it.correcta) li.className = 'es-correcta';
      li.innerHTML = `<span class="q-ia-letra">${esc_html(it.etiqueta)}</span>`;
      const cuerpo = document.createElement('div');
      cuerpo.appendChild(texto(it.texto, type === 'multichoice' ? (rico.options || {})[it.etiqueta] : type === 'ordering' ? (rico.items || {})[it.letra] : null));
      if (it.correcta) cuerpo.insertAdjacentHTML('beforeend', '<span class="q-ia-correcta">correcta</span>');
      li.appendChild(cuerpo);
      lista.appendChild(li);
    });
    caja.appendChild(lista);
  }
  const aparte = (nombre, contenido, doc) => {
    if (!contenido) return;
    const el = document.createElement('div');
    el.className = 'q-ia-aparte';
    el.innerHTML = `<strong>${nombre}:</strong>`;
    el.appendChild(texto(contenido, doc));
    caja.appendChild(el);
  };
  aparte(type === 'truefalse' ? 'La afirmación es' : 'Respuesta', v.respuesta);
  aparte('Rúbrica', v.rubrica, rico.info_calificador);
  aparte('Retroalimentación', data.feedback, rico.feedback);
  return caja;
}

/**
 * La propuesta de una pregunta entera, con «Aceptar» y «Rechazar». `modo`: titulo, aceptar, hecho(n) (el aviso al
 * aceptar), nota, perdido (formato que no pasa), entera (los datos vuelven completos: «Agregar formato»),
 * sinFormatoViejo (es otra pregunta: nada de la anterior le sirve) y otraVez (vuelve a pedirla).
 */
function mostrarNueva(card, datos, pos, huella, modo) {
  const ancla = card.querySelector('.q-tipo-ia');
  if (!ancla) return;
  card.querySelector('.q-tipo-btn')?.setAttribute('aria-expanded', 'false');
  const box = document.createElement('div');
  box.className = 'q-ia-propuesta q-ia-tipo';
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', `${modo.titulo}: propuesta de la IA para la pregunta ${pos}`);
  const avisos = modo.entera ? [] : (datos.pregunta.data.avisos_ia || []);
  const perdido = modo.perdido || [];
  box.innerHTML = `
    <p class="q-ia-cambios-titulo">${iconoDeTipo(datos.pregunta.type, 'q-tipo-icono')} ${esc_html(modo.titulo)} <span class="opcional">— no se aplica hasta que la aceptes</span></p>
    <div class="q-ia-vista"></div>
    ${avisos.length ? `<p class="q-ia-pierde"><strong>Revisar:</strong> ${avisos.map(esc_html).join('. ')}.</p>` : ''}
    <p class="card-note">${esc_html(modo.nota)}</p>
    ${perdido.length ? `<p class="q-ia-pierde">Al aceptarla se pierde ${esc_html(enumerar(perdido))}.</p>` : ''}
    ${BOTONES(modo.aceptar)}`;
  box.querySelector('.q-ia-vista').appendChild(_vista(datos));
  if (modo.otraVez) {
    box.querySelector('.q-ia-acciones').insertAdjacentHTML('beforeend', '<button type="button" class="btn btn-ghost btn-sm q-ia-otra"><i data-lucide="refresh-cw" style="width:14px;height:14px;"></i> Pedir otra</button>');
    box.querySelector('.q-ia-otra').addEventListener('click', modo.otraVez);
  }
  ancla.replaceChildren(box);
  crearIconos(box);
  box.querySelector('.q-ia-aceptar').addEventListener('click', () => {
    const idx = tarjetas().indexOf(card);
    if (idx < 0 || _huellaDe(card) !== huella) {
      box.remove();
      showToast(`Cambiaste la pregunta ${pos} después de pedir la propuesta. Vuelve a pedirla.`, 'info');
      return;
    }
    reemplazarPregunta(idx, datos, modo);
  });
  box.querySelector('.q-ia-descartar').addEventListener('click', () => {
    _cerrarMas(card, true);
    notificar('propuesta descartada');
  });
  box.querySelector('.q-ia-aceptar').focus({ preventScroll: true });
  box.scrollIntoView({ block: 'nearest', behavior: scrollBehavior() });
}

function reemplazarPregunta(idx, datos, modo) {
  syncParseResultFromDOM();
  const res = estado.currentParseResult;
  const vieja = res.questions[idx];
  if (!vieja) return;
  const claveVieja = res.answer_key[vieja.num];
  const data = { ...datos.pregunta.data };
  // Lo que es de la pregunta y no de su tipo: el enunciado compartido, las imágenes, la página y el material de Cato.
  ['contexto', 'images', 'page', 'lote_ia'].forEach(k => { if (vieja.data && vieja.data[k] !== undefined) data[k] = vieja.data[k]; else delete data[k]; });
  if (!modo.entera) {
    delete data.origen_respuesta;
    delete data.confianza;
    const contexto = vieja.data?.rico?.contexto;
    const antes = modo.sinFormatoViejo ? { rico: contexto ? { contexto } : {} } : vieja.data;
    const { rico } = formatoAlReescribir(antes, data);
    if (rico) data.rico = rico;
    else delete data.rico;
  }
  res.questions[idx] = { ...vieja, type: datos.pregunta.type, data };
  // «Completar» vale puntos enteros, al menos uno por espacio (Moodle suma los de sus espacios): como al agregar una.
  if (datos.pregunta.type === 'cloze' && !modo.entera) res.questions[idx].points = puntosEnMoodle(data.text || '', vieja.points).enMoodle;
  res.answer_key[vieja.num] = { ...(datos.respuesta || {}), type: datos.pregunta.type };
  renderEditor(res, { abiertas: abiertasEnOrden() });
  const nueva = tarjetas()[idx];
  if (nueva) {
    abrirTarjeta(nueva);
    scrollToEditorCard(nueva);
    nueva.querySelector('.q-stem, .cloze-builder [contenteditable], .cloze-builder textarea')?.focus({ preventScroll: true });
  }
  notificar('pregunta reemplazada');
  showToast(modo.hecho(idx + 1), 'success', {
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
        notificar('pregunta restaurada');
        return tarjetas()[i]?.querySelector('.q-tipo-btn') || null;
      },
    },
  });
}
