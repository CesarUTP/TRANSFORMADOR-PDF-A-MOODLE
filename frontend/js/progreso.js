/**
 * progreso.js — pantalla de carga: barra, tiempo estimado y avance real.
 * Aprende de las conversiones anteriores (localStorage) para afinar la estimación.
 */
import { formatBytes } from './util.js';
import { crearAvance, decirEstado } from './avance.js';
import { ETAPAS } from './avance-logica.js';

// Progress Simulation + tiempo transcurrido/estimado
//
// No hay forma de conocer el progreso REAL del backend (es una sola
// llamada HTTP bloqueante, sin WebSocket/SSE de por medio) — pero sí
// podemos aprender de cuánto ha tardado ESTE mismo navegador en
// conversiones anteriores del mismo "tipo" (texto plano, PDF con
// imágenes, o normalizar con IA — cada uno tiene un costo muy distinto)
// y usar ese promedio como estimado inicial, ajustándolo en vivo si la
// corrida actual va más lenta de lo previsto (para que el restante
// nunca llegue a 0:00 mientras el servidor sigue trabajando).
const TIMING_HISTORY_KEY = 'moodle_conversion_timings_v1';

const TIMING_DEFAULTS = { text: 12, images: 40, normalize: 90 };

const TIMING_HISTORY_MAX = 5;

// Una conversión real dura entre unos segundos y (un PDF enorme leído como
// imagen) unos cuantos minutos. Lo que caiga fuera de ese rango no es una
// duración medida: es un dato dañado, y promediarlo daba estimaciones
// absurdas (p. ej. «29 millones de minutos»). Se descarta al leer y al guardar.
export const DURACION_MIN_S = 1;
export const DURACION_MAX_S = 3600;

export function duracionValida(s) {
  return typeof s === 'number' && Number.isFinite(s) && s >= DURACION_MIN_S && s <= DURACION_MAX_S;
}

/** Promedio de las duraciones válidas de `lista`; si no hay ninguna, el valor por defecto de `kind`. */
export function estimarDuracion(lista, kind) {
  const buenas = (Array.isArray(lista) ? lista : []).filter(duracionValida);
  if (buenas.length > 0) return buenas.reduce((a, b) => a + b, 0) / buenas.length;
  return TIMING_DEFAULTS[kind] || TIMING_DEFAULTS.text;
}

function _loadTimingHistory() {
  try {
    const d = JSON.parse(localStorage.getItem(TIMING_HISTORY_KEY));
    return d && typeof d === 'object' && !Array.isArray(d) ? d : {};
  } catch (_) {
    return {};
  }
}

function _getEstimatedDuration(kind) {
  return estimarDuracion(_loadTimingHistory()[kind], kind);
}

function _recordDuration(kind, seconds) {
  if (!duracionValida(seconds)) return;
  try {
    const all = _loadTimingHistory();
    const list = (Array.isArray(all[kind]) ? all[kind] : []).filter(duracionValida);
    list.push(seconds);
    while (list.length > TIMING_HISTORY_MAX) list.shift();
    all[kind] = list;
    localStorage.setItem(TIMING_HISTORY_KEY, JSON.stringify(all));
  } catch (_) {
    // localStorage no disponible (modo privado, cuota llena, etc.) — no
    // es crítico, simplemente no se aprende de esta corrida.
  }
}

// La barra y el reloj son la pieza común (avance.js): la misma que usa Cato.
const barra = crearAvance({
  pieza: 'progress-pieza', estado: 'progress-subtitle',
  transcurrido: 'progress-elapsed', restante: 'progress-eta', fila: 'progress-timer-row',
});
const [LEER, ORDENAR, REVISAR] = [0, 1, 2]; // ETAPAS.convertir
const nPreguntas = n => `${n} ${n === 1 ? 'pregunta' : 'preguntas'}`;

// true entre startProgress() y stopProgress(): generateXml también llama a
// stopProgress() (su pantalla de «Generando el XML…» no lleva cronómetro) y
// entonces NO hay una conversión que medir. Sin esta marca se guardaba
// «ahora − inicio» como duración (toda la revisión, o —si se reabrió desde el
// Historial, con el inicio en 0— unos 1,7 mil millones de segundos) y la
// estimación de las siguientes conversiones quedaba absurda.
let progressActivo = false;

let progressKind = 'text';

// Avance REAL que informa el backend (ver lectorDeAvance en carga.js). Mientras
// no llegue ningún evento se usa la secuencia estimada de siempre; en
// cuanto llega uno, la pantalla pasa a reflejar lo que de verdad ocurre.
let progressReal = false;

// true mientras se muestra el aviso «En cola» (ver onProgressQueue).
let progressAvisoCola = false;

let secuencia = null;

let aiStartTime = 0;

let aiExpected = 0;

let aiDone = 0;

let aiMessage = '';

// Segundos por pregunta medidos en la evaluación (tests/eval_results):
// JSON ~0.7, texto ~0.3; con todas las páginas como imagen, más.
const SECONDS_PER_QUESTION_DEFAULTS = { json: 0.75, text: 0.35, normalize: 1.2 };

const SPQ_KEY = 'moodle_seconds_per_question_v1';

function _spqKey() {
  return progressKind === 'normalize' ? 'normalize' : (window._aiMode || 'json');
}

const _spqValido = v => typeof v === 'number' && Number.isFinite(v) && v >= 0.02 && v <= 120;

function _getSecondsPerQuestion() {
  try {
    const list = ((JSON.parse(localStorage.getItem(SPQ_KEY)) || {})[_spqKey()] || []).filter(_spqValido);
    if (list.length) return list.reduce((a, b) => a + b, 0) / list.length;
  } catch (_) {}
  return SECONDS_PER_QUESTION_DEFAULTS[_spqKey()] || 0.75;
}

function _recordSecondsPerQuestion(value) {
  if (!_spqValido(value)) return;
  try {
    const all = JSON.parse(localStorage.getItem(SPQ_KEY)) || {};
    const list = all[_spqKey()] || [];
    list.push(value);
    while (list.length > TIMING_HISTORY_MAX) list.shift();
    all[_spqKey()] = list;
    localStorage.setItem(SPQ_KEY, JSON.stringify(all));
  } catch (_) {}
}

function _setProgressDetail(text) {
  document.getElementById('progress-detail').textContent = text;
}

function _setSubtitle(text) {
  decirEstado('progress-subtitle', text);
}

// «En cola»: el backend avisa (etapa key "queue") de que otra conversión
// ocupa el turno. Solo se muestra el mensaje en la línea de detalle: NO se
// marca progressReal ni se frena nada, así la animación y la estimación
// siguen como siempre y, al llegar la primera etapa normal, el aviso se quita.
export function onProgressQueue(ev = {}) {
  progressAvisoCola = true;
  _setProgressDetail((ev && typeof ev.message === 'string' && ev.message.trim()) || 'En cola: esperando otra conversión…');
}

function _quitarAvisoCola() {
  if (!progressAvisoCola) return;
  progressAvisoCola = false;
  _setProgressDetail('');
}

export function onProgressStage(ev) {
  // La etapa «queue» no es una etapa de trabajo: solo un aviso.
  if (ev && (ev.key === 'queue' || ev.key === 'queued')) { onProgressQueue(ev); return; }
  _quitarAvisoCola();
  progressReal = true;
  const elapsedSec = barra.transcurrido;
  if (ev.message) _setSubtitle(ev.message);
  if (ev.key === 'extract') {
    barra.etapa(LEER);
    barra.tramo(4, 8, 3);
    _setProgressDetail('');
  } else if (ev.key === 'ai') {
    window._aiMode = ev.mode || 'json';
    aiMessage = ev.message || '';
    aiStartTime = Date.now();
    aiExpected = ev.expected || 0;
    aiDone = 0;
    // Sin conteo (páginas como imagen), la barra igual avanza hacia el 94 % frenando: nunca se queda quieta.
    const falta = aiExpected > 0 ? 3 + aiExpected * _getSecondsPerQuestion() : Math.max(barra.previsto - elapsedSec, 8);
    barra.previsto = elapsedSec + falta;
    barra.etapa(ORDENAR);
    barra.tramo(8, 94, falta);
    _setProgressDetail('');
    if (aiExpected > 0) barra.contar(ORDENAR, `0 de ~${nPreguntas(aiExpected)}`);
    else barra.contar(ORDENAR, ev.images ? `${ev.images} ${ev.images === 1 ? 'página' : 'páginas'} como imagen` : '');
  } else if (ev.key === 'retry') {
    // Google saturado o límite por minuto: el backend espera y reintenta.
    // La respuesta vuelve a empezar desde cero, así que el ritmo se mide
    // de nuevo (aiStartTime = 0 → se reinicia con el próximo avance).
    const wait = Number((/(\d+)\s*s/.exec(ev.message || '') || [])[1] || 10);
    aiStartTime = 0;
    aiDone = 0;
    barra.contar(ORDENAR, '');   // vuelve a empezar: la cuenta anterior ya no vale
    _setProgressDetail('Esperando al servicio de IA…');
    barra.previsto = elapsedSec + wait + 3 + (aiExpected || 20) * _getSecondsPerQuestion();
  } else if (ev.key === 'review') {
    barra.etapa(REVISAR);
    barra.tramo(Math.max(barra.posicion, 94), 99, 2);
    _setProgressDetail('');
    barra.previsto = elapsedSec + 2;
  }
}

export function onProgressCount(ev) {
  _quitarAvisoCola();
  _setProgressDetail(''); // la IA ya respondió: fuera «Esperando al servicio de IA…»
  progressReal = true;
  aiDone = ev.done || 0;
  if (ev.expected) aiExpected = ev.expected;
  const now = Date.now();
  if (!aiStartTime) {
    // Primer avance tras un reintento: la IA volvió a responder.
    aiStartTime = now;
    if (aiMessage) _setSubtitle(aiMessage);
  }
  const elapsedSec = barra.transcurrido;
  const aiElapsed = (now - aiStartTime) / 1000;
  // La estimación inicial se corrige con el ritmo REAL de esta
  // conversión en cuanto hay un par de preguntas para medirlo.
  const measured = aiDone >= 2 ? aiElapsed / aiDone : null;
  const spq = measured ?? _getSecondsPerQuestion();
  const total = aiExpected > 0 ? Math.max(aiExpected, aiDone) : 0;
  if (total > 0) {
    const falta = Math.max(total - aiDone, 0) * spq + 1.5;
    barra.previsto = elapsedSec + falta;
    barra.fijar(8 + 86 * Math.min(aiDone / total, 1));
    barra.tramo(barra.posicion, 94, falta);
    // El total es aproximado: en cuanto la IA pasa del estimado, se
    // deja de mostrar un "de ~N" que ya no es cierto ("33 de ~27").
    barra.contar(ORDENAR, aiExpected && aiDone <= aiExpected ? `${aiDone} de ~${nPreguntas(aiExpected)}` : nPreguntas(aiDone));
  } else {
    barra.contar(ORDENAR, nPreguntas(aiDone));
  }
}

// ── Subida del archivo (antes de que el servidor empiece a trabajar) ──
// La subida es la primera parte de «Leer»: su avance real mueve ese tramo
// ("12,3 MB de 60,0 MB" va escrito debajo del estado) y la barra nunca
// retrocede al empezar a procesar. Con archivos chicos dura un instante.
let subiendo = false;

export function onUploadProgress(enviados, total) {
  if (!total) return;
  subiendo = true;
  barra.congelar(true);
  const f = enviados / total;
  _setSubtitle('Subiendo tu archivo…');
  barra.fijar(4 * f);
  _setProgressDetail(`${formatBytes(enviados)} de ${formatBytes(total)} (${Math.round(f * 100)}%)`);
}

export function onUploadDone() {
  if (!subiendo) return;
  subiendo = false;
  barra.congelar(false);
  barra.fijar(barra.posicion);
  _setSubtitle('Leyendo el texto de la evaluación…');
  _setProgressDetail('');
  if (secuencia) secuencia.desde = Date.now();
}

export function startProgress(kind = 'text') {
  const pasos = [
    { time: 0,  text: 'Leyendo el texto de la evaluación…' },
    { time: 3,  text: 'Identificando las preguntas…' },
    { time: 7,  text: 'Ordenando preguntas y respuestas con IA…' },
    { time: 14, text: 'Preparando el editor…' }
  ];

  progressKind = kind;
  progressActivo = true;
  progressReal = false;
  progressAvisoCola = false;
  subiendo = false;
  aiStartTime = 0;
  aiExpected = 0;
  aiDone = 0;
  aiMessage = '';
  _setProgressDetail('');

  document.getElementById('progress-timer-row').style.display = '';
  document.getElementById('btn-cancel-progress').style.display = '';
  document.getElementById('progress-title').textContent = 'Procesando tu evaluación';
  _setSubtitle(pasos[0].text);

  const previsto = _getEstimatedDuration(kind);
  barra.iniciar(previsto, ETAPAS.convertir);
  // Sin eventos del backend todavía: la barra avanza hacia el 92 % según lo previsto.
  barra.tramo(0, 92, previsto);

  // Mientras el servidor no informa etapas, el subtítulo sigue la secuencia estimada de siempre.
  clearInterval(secuencia?.intervalo);
  secuencia = { desde: Date.now(), intervalo: null };
  secuencia.intervalo = setInterval(() => {
    if (progressReal || subiendo || !progressActivo) return;
    const procesoSec = (Date.now() - secuencia.desde) / 1000;
    const paso = pasos.slice().reverse().find(s => procesoSec >= s.time);
    const sub = document.getElementById('progress-subtitle');
    if (paso && sub.textContent !== paso.text) sub.textContent = paso.text;
  }, 1000);
}

/** La pantalla de espera sin reloj (Generar XML: es local y casi instantáneo). */
export function progresoBreve(titulo, subtitulo) {
  document.getElementById('progress-title').textContent = titulo;
  _setSubtitle(subtitulo);
  _setProgressDetail('');
  document.getElementById('progress-timer-row').style.display = 'none';
  document.getElementById('btn-cancel-progress').style.display = 'none';
  barra.iniciar(2, ETAPAS.generar);
  barra.tramo(10, 95, 1.5);
}

export function stopProgress(success) {
  clearInterval(secuencia?.intervalo);
  const midiendo = progressActivo;
  progressActivo = false;
  if (!midiendo) {
    barra.terminar(success);
    return;
  }
  const finalElapsed = barra.terminar(success);
  if (success) {
    // Solo se aprende de corridas EXITOSAS — una que falló a medio
    // camino (ej. error de red) no refleja cuánto tarda una conversión
    // real de este tipo, y contaminaría el promedio hacia abajo.
    _recordDuration(progressKind, finalElapsed);
    if (aiDone >= 3 && aiStartTime) {
      _recordSecondsPerQuestion((Date.now() - aiStartTime) / 1000 / aiDone);
    }
  }
}
