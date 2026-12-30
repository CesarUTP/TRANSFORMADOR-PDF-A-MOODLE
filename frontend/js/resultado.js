/**
 * resultado.js — generar el XML, resumen final y descarga.
 */
import { apiFetch } from './api.js';
import { borrarBorrador, guardarBorradorAhora } from './borrador.js';
import { showError } from './carga.js';
import { irACompartido } from './editor/compartido.js';
import { selectFilter } from './editor/filtros.js';
import { buildReviewRail, refreshQuestionIssues, scrollToEditorCard } from './editor/panel.js';
import { QUESTION_TYPE_DEFS, collectEditorData, iconoDeTipo, propuestasPendientes } from './editor/tarjetas.js';
import { estado } from './estado.js';
import { mostrarExito } from './materias.js';
import { showPanel } from './navegacion.js';
import { cierre } from './avance.js';
import { progresoBreve, stopProgress } from './progreso.js';
import { showToast } from './ui/toast.js';
import { animarCifras } from './ui/cuenta.js';
import { pedirClaveSiFalta } from './ui/clave.js';
import { fraseDeExigencia, minutosDeEvaluacion, repartoDeNiveles, textoDeMinutos } from './editor/revision-logica.js';
import { avisosDelXml, crearIconos, detalleDeError, esc_html, findClozeBrackets, friendlyHttpError, humanizeSkipReason, scrollBehavior } from './util.js';

// Recibe las preguntas TAL COMO se acaban de enviar a generar el XML
// (con su `type` y `points` reales) y arma el resumen final: una sola
// vista con preguntas y puntos por tipo, más una barra con el peso de cada uno.
function updateSuccessStats(questions) {
  const numero = n => Number(n).toFixed(2).replace(/\.?0+$/, '');
  const fmt = n => numero(n) + ' pts';
  const plural = (n, palabra) => `${n} ${palabra}${n !== 1 ? 's' : ''}`;
  const counts = {};
  const sums = {};
  QUESTION_TYPE_DEFS.forEach(t => { counts[t.key] = 0; sums[t.key] = 0; });
  (questions || []).forEach(q => {
    if (!(q.type in counts)) return;
    counts[q.type]++;
    sums[q.type] += Number(q.points) || 0;
  });
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  const totalPts = Object.values(sums).reduce((a, b) => a + b, 0);

  const skippedCount = (estado.currentParseResult && estado.currentParseResult.skipped_questions)
    ? estado.currentParseResult.skipped_questions.length : 0;
  document.getElementById('success-subtitle').textContent =
    `${plural(total, 'pregunta')} · ${numero(totalPts)} punto${Number(numero(totalPts)) !== 1 ? 's' : ''}`;
  document.getElementById('success-archivo').textContent = estado.downloadFilename;

  // Omitidas: mismo motivo que en el editor. Ahora se puede volver a la
  // revisión para añadirlas (antes el texto decía "la próxima vez").
  const skippedNoticeEl = document.getElementById('success-skipped-notice');
  if (skippedCount > 0) {
    const skippedItemsHtml = estado.currentParseResult.skipped_questions.map(sq => `
      <li style="margin-bottom:6px;">
        <strong style="color:var(--color-text);">${esc_html(sq.preview ? sq.preview.slice(0, 80) : `Pregunta ${sq.num}`)}</strong>
        — ${esc_html(humanizeSkipReason(sq.reasons[0]))}
      </li>`).join('');
    skippedNoticeEl.innerHTML = `
      <i data-lucide="alert-triangle"></i>
      <div style="min-width:0;">
        <p style="font-weight:700;font-size:var(--text-md);color:var(--color-warning);margin:0 0 6px;">${skippedCount} pregunta${skippedCount !== 1 ? 's' : ''} no incluida${skippedCount !== 1 ? 's' : ''} en este XML</p>
        <ul style="margin:0 0 8px 18px;padding:0;font-size:var(--text-sm);line-height:1.5;">${skippedItemsHtml}</ul>
        <p style="margin:0;font-size:var(--text-sm);">Puedes ${skippedCount === 1 ? 'crearla' : 'crearlas'} en el editor con «Agregar pregunta».</p>
      </div>`;
    skippedNoticeEl.style.display = 'flex';
    crearIconos(skippedNoticeEl);
  } else {
    skippedNoticeEl.style.display = 'none';
  }

  const items = QUESTION_TYPE_DEFS
    .map(t => ({ ...t, count: counts[t.key], subtotal: sums[t.key] || 0 }))
    .filter(t => t.count > 0);

  // La barra solo aparece con 2 tipos o más con puntos (con uno sería una franja entera que no dice nada).
  const conPuntos = items.filter(i => i.subtotal > 0);
  const barra = document.getElementById('points-bar');
  barra.hidden = conPuntos.length < 2;
  barra.innerHTML = conPuntos.map(i => `<span style="flex-grow:${i.subtotal};background:${i.colorVar};" title="${i.label}: ${fmt(i.subtotal)}"></span>`).join('');

  const lista = document.getElementById('points-list');
  lista.innerHTML = items.map(item => `<li>
    ${iconoDeTipo(item.key, 'breakdown-icono')}
    <span class="breakdown-label">${item.label}</span>
    <span class="breakdown-count">${plural(item.count, 'pregunta')}</span>
    <span class="breakdown-pct">${conPuntos.length > 1 ? `${Math.round(item.subtotal / totalPts * 100)}%` : ''}</span>
    <span class="breakdown-points">${fmt(item.subtotal)}</span>
  </li>`).join('');
  crearIconos(lista);
  document.getElementById('breakdown-total').textContent = `Total: ${fmt(totalPts)}`;
  animarCifras(document.getElementById('points-chart-card'), '.breakdown-points, .breakdown-total');
  return total;
}

// La línea de la tarjeta de Moodle: todo va en el archivo, o cuánto hay que revisar (y un botón que lleva allí).
function pintarEstadoDelArchivo(total, omitidas, avisos) {
  const linea = document.getElementById('success-estado');
  const partes = [];
  if (omitidas) partes.push(`${omitidas} pregunta${omitidas !== 1 ? 's' : ''} no incluida${omitidas !== 1 ? 's' : ''}`);
  if (avisos) partes.push(`${avisos} aviso${avisos !== 1 ? 's' : ''}`);
  linea.classList.toggle('is-aviso', partes.length > 0);
  linea.innerHTML = partes.length
    ? `<i data-lucide="triangle-alert" aria-hidden="true"></i><span>${partes.join(' · ')}</span><button type="button" class="text-link">Revisar</button>`
    : `<i data-lucide="circle-check" aria-hidden="true"></i><span>${total === 1 ? 'La pregunta va en el archivo' : `Las ${total} preguntas van en el archivo`}</span>`;
  crearIconos(linea);
  linea.querySelector('button')?.addEventListener('click', () => {
    const detalle = document.getElementById(omitidas ? 'success-skipped-notice' : 'success-avisos');
    detalle.scrollIntoView({ behavior: scrollBehavior(), block: 'center' });
    detalle.focus({ preventScroll: true });
  });
}

// Conversion Step 2: Generate XML
// Función nombrada (en vez de addEventListener) porque el botón vive
// dentro de editor-questions-container, cuyo innerHTML se reconstruye
// por completo en cada renderEditor() — un listener adjunto al nodo
// anterior se perdería con cada re-render.
export async function generateXml() {
  // Una propuesta de la IA sin decidir no entra al XML: se avisa y se lleva
  // al docente a la primera, en vez de exportar sin que lo note.
  const pendientes = propuestasPendientes();
  if (pendientes.length) {
    const card = pendientes[0].closest('.editor-card');
    if (card?.style.display === 'none') selectFilter('all');
    if (card) scrollToEditorCard(card);
    pendientes[0].querySelector('.q-ia-aceptar')?.focus({ preventScroll: true });
    showToast(pendientes.length === 1
      ? 'Hay 1 propuesta de la IA sin aceptar ni descartar'
      : `Hay ${pendientes.length} propuestas de la IA sin aceptar ni descartar`, 'error');
    return;
  }
  // Un enunciado compartido escrito pero sin preguntas no saldría en el XML: se avisa en vez de perderlo.
  const sinPreguntas = estado.currentParseResult?.compartido_pendiente;
  if (sinPreguntas && (sinPreguntas.texto.trim() || sinPreguntas.images?.length)) {
    irACompartido('pendiente');
    showToast('El enunciado compartido todavía no tiene preguntas: agrégale una o quítalo', 'error');
    return;
  }
  if (!document.querySelector('#editor-questions-container .editor-card')) {
    showToast('Agrega al menos una pregunta antes de generar el XML', 'error');
    return;
  }
  // Con preguntas incompletas el backend rechazaría el XML: se avisa
  // aquí y se lleva al docente a la primera, en vez de mostrar un error.
  const incomplete = refreshQuestionIssues();
  if (incomplete > 0) {
    buildReviewRail();
    const first = document.querySelector('#editor-questions-container .editor-card.is-incomplete');
    if (first) {
      if (first.style.display === 'none') selectFilter('all');
      scrollToEditorCard(first, { enfocar: true });
    }
    showToast(incomplete === 1
      ? 'Falta completar 1 pregunta antes de generar el XML'
      : `Faltan completar ${incomplete} preguntas antes de generar el XML`, 'error');
    return;
  }
  const { questions, answer_key } = collectEditorData();
  const payload = {
    filename: estado.currentUploadMetadata.filename,
    category: estado.currentUploadMetadata.category,
    total_points: estado.currentUploadMetadata.total_points,
    questions,
    answer_key,
    // Mis materias (el servidor ignora una materia que ya no existe).
    materia_id: estado.currentUploadMetadata.materia_id ?? null,
    actividad: estado.currentUploadMetadata.actividad ?? null,
  };

  // Se guarda el borrador antes de salir del editor: si algo falla aquí,
  // el trabajo sigue a salvo.
  guardarBorradorAhora();
  showPanel('progress');
  // Este paso es local (sin llamada a IA) y casi instantáneo: la misma pantalla, sin
  // cronómetro ni botón de cancelar.
  progresoBreve('Generando el archivo XML', 'Verificando cada pregunta y armando el archivo…');

  // Dos pasos con errores distintos: pedir el XML (red) y mostrar el resultado
  // (dibujo). Si fallara lo segundo no es un problema de conexión, y el XML
  // ya se generó (y se guardó en el Historial).
  let filename = 'examen_moodle.xml';
  let stats = {};
  try {
    const res = await apiFetch('/api/generate_xml', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    stopProgress(res.ok);
    if (!res.ok) {
      let errMsg = friendlyHttpError(res.status);
      try { const json = await res.json(); errMsg = detalleDeError(json.detail, errMsg); } catch (_) {}
      showError(errMsg, 'editor');
      return;
    }

    // Se usa directamente lo que se acaba de enviar (con el `points`
    // real de cada pregunta) para el resumen — una sola fuente de verdad, y
    // el resumen final siempre coincide exactamente con el XML generado. De
    // la cabecera X-Question-Stats solo se leen los avisos.
    const disposition = res.headers.get('Content-Disposition');
    // El nombre real (con tildes) viene en filename*=UTF-8''…; filename="…"
    // es solo una versión ASCII de respaldo.
    const utf8 = disposition && disposition.match(/filename\*=UTF-8''([^;]+)/i);
    const ascii = disposition && disposition.match(/filename="([^"]+)"/);
    if (utf8) {
      try { filename = decodeURIComponent(utf8[1]); } catch (_) { if (ascii) filename = ascii[1]; }
    } else if (ascii) {
      filename = ascii[1];
    }
    try { stats = JSON.parse(res.headers.get('X-Question-Stats') || '{}') || {}; } catch (_) { stats = {}; }

    const [blob] = await Promise.all([res.blob(), cierre()]);   // que se alcance a ver el cierre de la barra
    estado.downloadBlob = blob;
    estado.downloadFilename = filename;
    estado.exportable = { filename: payload.filename, total_points: payload.total_points, questions, answer_key, materia_id: payload.materia_id, actividad: payload.actividad };
    estado.historialId = Number.isInteger(stats.historial_id) ? stats.historial_id : null;
  } catch (err) {
    stopProgress(false);
    showError('No se pudo conectar con la aplicación para generar el archivo. Tu trabajo está intacto: vuelve e inténtalo de nuevo. (Detalle: ' + err.message + ')', 'editor');
    return;
  }

  try {
    // Después de guardar el nombre del archivo: el resumen lo muestra, y
    // si se calculaba antes salía un "•" suelto al final de la frase.
    const total = updateSuccessStats(questions);
    pintarTiempoYExigencia(questions);
    const historialGuardado = stats.historial_guardado !== false;
    mostrarAvisosDelXml(stats);
    pintarEstadoDelArchivo(total, estado.currentParseResult?.skipped_questions?.length || 0, avisosDelXml(stats).length);
    const dlLabel = document.getElementById('btn-download-label');
    if (dlLabel) dlLabel.textContent = 'Descargar Moodle XML';
    showPanel('success');
    mostrarExito(stats.historial_id, payload.materia_id);
    if (historialGuardado) {
      // Ya quedó en el Historial (desde donde se puede reabrir): el
      // borrador local deja de hacer falta.
      borrarBorrador();
    } else {
      // No se pudo guardar en el Historial: el borrador es la ÚNICA copia de
      // la revisión, así que se conserva. El XML sí se descarga igual.
      showToast(typeof stats.aviso_historial === 'string' && stats.aviso_historial.trim()
        ? stats.aviso_historial
        : 'El XML se generó, pero no se pudo guardar en Mis materias. Descárgalo ahora.', 'error');
    }
    // El guardado nativo se dispara solo una vez, cuando el usuario
    // presiona "Descargar Moodle XML" — no automáticamente aquí, para
    // no pedirle guardar el mismo archivo dos veces seguidas.
  } catch (err) {
    showError('Se generó el XML pero no se pudo mostrar el resultado (' + (err && err.message ? err.message : 'error desconocido') + '). Tu trabajo está intacto: vuelve al editor y genera el XML otra vez.', 'editor', 'No se pudo mostrar el resultado');
  }
}

// Avisos no bloqueantes que trae la respuesta: los del constructor de XML
// (`avisos`, lista de textos) y, si no se guardó en el Historial, su motivo.
// Van en un recuadro junto al resumen; se vacía y oculta si no hay ninguno.
function mostrarAvisosDelXml(stats) {
  const box = document.getElementById('success-avisos');
  if (!box) return;
  const textos = avisosDelXml(stats);
  if (!textos.length) { box.style.display = 'none'; box.textContent = ''; return; }
  box.innerHTML = `<i data-lucide="alert-triangle"></i>
    <div style="min-width:0;">
      <p style="font-weight:700;font-size:var(--text-md);margin:0 0 6px;">${textos.length === 1 ? 'Un aviso sobre este XML' : `${textos.length} avisos sobre este XML`}</p>
      <ul style="margin:0 0 0 18px;padding:0;font-size:var(--text-sm);line-height:1.5;">${textos.map(t => `<li>${esc_html(t)}</li>`).join('')}</ul>
    </div>`;
  box.style.display = 'flex';
  crearIconos(box);
}

// Download XML Event
// Guarda un archivo en el equipo del usuario. Dentro de la app empaquetada
// (pywebview), el truco de <a download> con un blob: URL no dispara un
// diálogo real de "Guardar como" — la ventana nativa simplemente MUESTRA
// el contenido en pantalla en vez de descargarlo (el bug reportado con
// el historial). Por eso, cuando existe el puente pywebview.api, se usa
// save_xml_file() (implementado en Python, sí abre el diálogo nativo);
// el truco <a download> queda solo como respaldo para cuando se corre
// en un navegador normal (modo desarrollo, sin pywebview).
function _readBlobAsBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => resolve(reader.result.split(',')[1]);
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

export async function saveFileToUser(blob, filename, successMsg) {
  // Un fallo al guardar (puente nativo caído, disco lleno, sin permiso) antes
  // se perdía sin decir nada y el docente creía que el archivo se guardó.
  const fallo = () => showToast('No se pudo guardar el archivo en tu equipo. Vuelve a intentarlo, o elige otra carpeta.', 'error');
  try {
    if (window.pywebview && window.pywebview.api) {
      const b64 = await _readBlobAsBase64(blob);
      const res = await window.pywebview.api.save_xml_file(filename, b64);
      if (res && res.saved) showToast(successMsg);
      // {saved: false} a secas = el docente canceló el diálogo; con `error`, falló.
      else if (res && res.error) fallo();
      return !!(res && res.saved);
    }

    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
    showToast(successMsg);
    return true;
  } catch (_) {
    fallo();
    return false;
  }
}

// ── Tiempo y exigencia (3.15) ────────────────────────────────────────────
// El tiempo sale del tipo de cada pregunta (las mismas cifras que usa Cato al crear; completar y emparejamiento
// según sus espacios y parejas). La exigencia la clasifica Cato SOLO si el docente lo pide: usa su clave de Gemini.
const BOTON_EXIGENCIA = `<button type="button" class="btn btn-ghost btn-sm" data-accion="calcularExigencia" data-este>
  <i data-lucide="sparkles" class="ico-16" aria-hidden="true"></i> <span>Calcular con Cato</span></button>
  <p class="exigencia-nota">Cato mira si cada pregunta pide recordar, aplicar o analizar.</p>`;

function pintarTiempoYExigencia(questions) {
  const caja = document.getElementById('final-exigencia');
  if (!caja) return;
  const minutos = minutosDeEvaluacion(questions, texto => findClozeBrackets(texto).length);
  caja.hidden = !minutos;
  document.getElementById('exigencia-tiempo').innerHTML = minutos
    ? `<strong>${esc_html(textoDeMinutos(minutos))}</strong><p class="exigencia-nota">Un cálculo según el tipo de cada pregunta: ajústalo a tu grupo.</p>` : '';
  const niveles = document.getElementById('exigencia-niveles');
  niveles.innerHTML = BOTON_EXIGENCIA;
  crearIconos(caja);
}

export async function calcularExigencia(btn) {
  const exp = estado.exportable;
  if (!btn || btn.disabled || !exp || !Array.isArray(exp.questions)) return;
  if (!(await pedirClaveSiFalta('ayuda'))) return;
  const etiqueta = btn.querySelector('span');
  btn.disabled = true;
  btn.setAttribute('aria-busy', 'true');
  etiqueta.textContent = 'Calculando…';
  btn.querySelector('svg, i')?.classList.add('girando');
  const caja = document.getElementById('exigencia-niveles');
  try {
    const res = await apiFetch('/api/niveles', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      // Sin imágenes: el nivel se clasifica con el texto (el servidor no las usa y pesarían en la petición).
      body: JSON.stringify({ preguntas: exp.questions.map(q => ({ ...q, data: { ...(q.data || {}), images: [] } })), clave: exp.answer_key || {} }),
    });
    const datos = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof datos.detail === 'string' ? datos.detail : 'Cato no pudo responder. Inténtalo de nuevo.');
    if (estado.exportable !== exp || !caja.isConnected) return;     // ya es otra evaluación
    const r = repartoDeNiveles(datos.niveles, exp.questions.map(q => q.num));
    const fila = (n, texto) => `<li><span class="exigencia-n">${n}</span>${texto}</li>`;
    caja.innerHTML = `<ul class="exigencia-lista">
        ${fila(r.bajo, 'recordar o comprender')}${fila(r.medio, 'aplicar')}${fila(r.alto, 'analizar, evaluar o crear')}
        ${r.sin ? fila(r.sin, 'sin clasificar') : ''}
      </ul>
      <p class="exigencia-nota">${esc_html([fraseDeExigencia(r), 'Lo clasificó Cato: es una orientación.'].filter(Boolean).join('. '))}</p>`;
  } catch (e) {
    if (btn.isConnected) {
      btn.disabled = false;
      btn.removeAttribute('aria-busy');
      etiqueta.textContent = 'Calcular con Cato';
      btn.querySelectorAll('.girando').forEach(el => el.classList.remove('girando'));
    }
    showToast(e instanceof TypeError ? 'No se pudo conectar con la aplicación.' : e.message, 'error');
  }
}
