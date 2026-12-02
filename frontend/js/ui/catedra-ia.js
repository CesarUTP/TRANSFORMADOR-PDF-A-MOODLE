/**
 * catedra-ia.js — la pantalla de Cátedra IA (3.6): unas preguntas por pasos (con «Otro» en cada una), el resumen
 * visual que aprueba el docente y la creación con avance. Al terminar, las preguntas se suman al editor, que es
 * donde el docente las revisa. Se abre desde la tarjeta «Cátedra IA» del editor (data-accion="abrirCatedraIA").
 *
 * La lógica pura (comprobaciones, pedido, resumen, cómo se suman las preguntas) está en catedra-ia-logica.js; el
 * servidor, en backend/asistente_ia.py. Formulario según Modern Web Guidance («forms», «progress»): <form> con
 * fieldset y legend por grupo, radios con la etiqueta al lado, foco al título de cada paso, pasos inactivos
 * ocultos, errores al pulsar «Siguiente» con el foco en el primero, y <progress> nativo con un estado anunciado.
 */
import { CABECERA_TOKEN, TOKEN } from '../api.js';
import { guardarBorradorAhora } from '../borrador.js';
import { estado } from '../estado.js';
import { autoDistributePoints } from '../puntos.js';
import { subir } from '../subida.js';
import { crearIconos, detalleDeError, esc_html, friendlyHttpError } from '../util.js';
import { QUESTION_TYPE_DEFS, collectEditorData, renderEditor, syncParseResultFromDOM } from '../editor/tarjetas.js';
import { scrollToEditorCard } from '../editor/panel.js';
import { pedirClaveSiFalta } from './clave.js';
import { abrirModal, cerrarModal } from './modales.js';
import { showToast } from './toast.js';
import * as L from './catedra-ia-logica.js';

const $ = id => document.getElementById(id);
const vista = () => $('vista-ia');

// El estado vive mientras la app está abierta: si el docente cierra y vuelve, sus respuestas siguen ahí.
const S = {
  r: null, paso: 1, archivos: [], resumen: null, filas: null, pedido: null, abort: null, armado: false,
};

const COLOR_TIPO = Object.fromEntries(QUESTION_TYPE_DEFS.map(d => [d.key, d]));

// ── Plantillas ──────────────────────────────────────────────────────────

function radios(nombre, opciones, { otro = null, columnas = false } = {}) {
  const ops = opciones.map(o => {
    const [valor, texto, ayuda] = Array.isArray(o) ? o : [o, o, ''];
    return `<label class="ia-op"><input type="radio" name="${nombre}" value="${esc_html(valor)}">
      <span><strong>${esc_html(texto)}</strong>${ayuda ? `<small>${esc_html(ayuda)}</small>` : ''}</span></label>`;
  }).join('');
  const conOtro = otro ? `<label class="ia-op ia-op-otro"><input type="radio" name="${nombre}" value="otro"><span><strong>Otro</strong></span></label>
    <input type="text" id="ia-${nombre}-otro" name="${nombre}Otro" class="form-input ia-otro" autocomplete="off"
      ${otro.numero ? 'inputmode="numeric" maxlength="2"' : 'maxlength="120"'} aria-label="${esc_html(otro.etiqueta)}" placeholder="${esc_html(otro.ejemplo)}">` : '';
  return `<div class="ia-opciones${columnas ? ' ia-opciones-columnas' : ''}">${ops}${conOtro}</div>`;
}

function formularioHtml() {
  const cantidades = L.TIPOS.map(([t, nombre]) => `<div class="ia-cant">
      <label for="ia-cant-${t}"><span class="ia-punto" style="--c:${COLOR_TIPO[t].colorVar}"></span>${nombre}</label>
      <input type="text" id="ia-cant-${t}" name="cant-${t}" class="form-input" inputmode="numeric" maxlength="2" autocomplete="off" value="0">
    </div>`).join('');
  return `<nav class="ia-pasos" aria-label="Pasos de Cátedra IA"><ol id="ia-pasos-lista"></ol></nav>
  <form id="ia-form" class="ia-form" novalidate aria-labelledby="ia-titulo">
    <div id="ia-errores" class="callout is-warning ia-errores" role="alert" tabindex="-1" hidden></div>

    <section class="ia-paso" data-paso="1" aria-labelledby="ia-p1">
      <h3 id="ia-p1" class="ia-paso-titulo" tabindex="-1">¿De dónde salen las preguntas?</h3>
      <fieldset class="ia-grupo"><legend class="sr-only">De dónde salen las preguntas</legend>
        ${radios('origen', [['material', 'De mi material', 'Recomendado. PDF, Word o TXT, hasta 5 archivos'],
    ['texto', 'De un texto que pego', 'Apuntes, una lectura, un resumen'], ['tema', 'Solo del tema', 'Sin material: usa conocimiento general']], { columnas: true })}
      </fieldset>
      <div class="ia-origen" data-origen="material">
        <div id="ia-zona" class="ia-zona">
          <i data-lucide="upload" aria-hidden="true"></i>
          <p><button type="button" id="ia-elegir" class="btn btn-ghost btn-sm" aria-describedby="ia-archivo-ayuda">Elegir archivos</button> o arrástralos aquí</p>
          <p id="ia-archivo-ayuda" class="ia-ayuda">PDF, Word (.docx) o TXT, hasta ${L.MAX_ARCHIVOS}. Se leen en tu equipo y no se guardan.</p>
          <input type="file" id="ia-archivo" multiple accept=".pdf,.docx,.txt" hidden>
        </div>
        <ul id="ia-archivos" class="ia-archivos" aria-live="polite"></ul>
      </div>
      <div class="ia-origen form-group" data-origen="texto" hidden>
        <label class="field-label" for="ia-texto">Pega el texto</label>
        <textarea id="ia-texto" name="texto" class="form-input" rows="8" aria-describedby="ia-texto-ayuda"></textarea>
        <p id="ia-texto-ayuda" class="ia-ayuda">Al menos ${L.PALABRAS_MIN_TEXTO} palabras.</p>
      </div>
      <p class="ia-origen ia-sugerencia" data-origen="tema" hidden><i data-lucide="lightbulb" aria-hidden="true"></i>
        <span>Te sugiero adjuntar tu material: así la evaluación va con lo que viste en clase y Cátedra IA comprueba cada dato. Sin él, revisa bien los datos de cada pregunta.</span></p>
      <p class="ia-privacidad">Con la clave gratuita de Gemini, Google puede usar lo que se envía para mejorar sus productos. Usa material tuyo o de uso permitido.</p>
    </section>

    <section class="ia-paso" data-paso="2" aria-labelledby="ia-p2" hidden>
      <h3 id="ia-p2" class="ia-paso-titulo" tabindex="-1">¿Qué evaluación es?</h3>
      <fieldset class="ia-grupo"><legend class="ia-legend">Tipo de evaluación</legend>
        ${radios('evaluacion', L.OPCIONES.evaluacion, { otro: { etiqueta: 'Otro tipo de evaluación', ejemplo: 'Ej.: Taller práctico' } })}
      </fieldset>
      <div class="form-group ia-grupo">
        <label class="field-label" for="ia-tema">Tema <span class="opcional" id="ia-tema-nota">(opcional)</span></label>
        <input type="text" id="ia-tema" name="tema" class="form-input" maxlength="300" autocomplete="off" placeholder="Ej.: Gestión de la calidad del proyecto">
      </div>
      <fieldset class="ia-grupo"><legend class="ia-legend">¿Para quién es?</legend>
        ${radios('nivel', L.OPCIONES.nivel, { otro: { etiqueta: 'Para quién es la evaluación', ejemplo: 'Ej.: Técnico superior' } })}
      </fieldset>
      <div class="form-group ia-grupo">
        <label class="field-label" for="ia-materia">Materia <span class="opcional">(opcional)</span></label>
        <input type="text" id="ia-materia" name="materia" class="form-input" maxlength="120" autocomplete="off" placeholder="Ej.: Gerencia de proyectos de TI">
      </div>
    </section>

    <section class="ia-paso" data-paso="3" aria-labelledby="ia-p3" hidden>
      <h3 id="ia-p3" class="ia-paso-titulo" tabindex="-1">¿Cuántas preguntas y de qué tipos?</h3>
      <fieldset class="ia-grupo"><legend class="ia-legend">Número de preguntas</legend>
        ${radios('cantidad', L.OPCIONES.cantidad, { otro: { etiqueta: `Otro número de preguntas, de 1 a ${L.MAX_PREGUNTAS}`, ejemplo: 'Ej.: 15', numero: true } })}
      </fieldset>
      <fieldset class="ia-grupo"><legend class="ia-legend">Tipos de pregunta</legend>
        ${radios('modoTipos', [['mezcla', 'Mezcla recomendada', 'De todo un poco, con un desarrollo si pasan de 10'],
    ['solo_mc', 'Solo selección múltiple', ''], ['personalizado', 'Elijo cuántas de cada tipo', '']], { columnas: true })}
        <div id="ia-cantidades" class="ia-cantidades" hidden>
          ${cantidades}
          <p id="ia-suma" class="ia-suma" role="status"></p>
        </div>
      </fieldset>
      <div class="ia-grupo">
        <label class="ia-check"><input type="checkbox" name="casos"> <span><strong>Con casos para varias preguntas</strong>
          <small>Un mismo caso, texto o tabla del que salen de 2 a 4 preguntas (enunciado compartido)</small></span></label>
      </div>
    </section>

    <section class="ia-paso" data-paso="4" aria-labelledby="ia-p4" hidden>
      <h3 id="ia-p4" class="ia-paso-titulo" tabindex="-1">¿Qué tan exigente?</h3>
      <fieldset class="ia-grupo"><legend class="ia-legend">Exigencia</legend>
        ${radios('exigencia', L.OPCIONES.exigencia, { otro: { etiqueta: 'Qué tan exigente la quieres', ejemplo: 'Ej.: solo casos clínicos' }, columnas: true })}
      </fieldset>
      <fieldset class="ia-grupo"><legend class="ia-legend">Dificultad</legend>
        ${radios('dificultad', L.OPCIONES.dificultad)}
      </fieldset>
      <fieldset class="ia-grupo"><legend class="ia-legend">Incluir <span class="opcional">(opcional)</span></legend>
        <div class="ia-opciones">${L.OPCIONES.extras.map(([v, t]) => `<label class="ia-op"><input type="checkbox" name="extras" value="${v}"><span><strong>${esc_html(t)}</strong></span></label>`).join('')}</div>
      </fieldset>
      <div class="form-group ia-grupo">
        <label class="field-label" for="ia-objetivos">Objetivos o competencias que debe medir <span class="opcional">(opcional)</span></label>
        <textarea id="ia-objetivos" name="objetivos" class="form-input" rows="3" maxlength="3000" placeholder="Ej.: Distinguir el aseguramiento del control de calidad"></textarea>
      </div>
      <div class="form-group ia-grupo">
        <label class="field-label" for="ia-indicaciones">¿Algo más? <span class="opcional">(opcional)</span></label>
        <textarea id="ia-indicaciones" name="indicaciones" class="form-input" rows="3" maxlength="2000" placeholder="Ej.: Usa ejemplos de proyectos de software"></textarea>
      </div>
    </section>

    <div class="ia-nav">
      <button type="button" id="ia-atras" class="btn btn-ghost"><i data-lucide="arrow-left" class="ico-16" aria-hidden="true"></i> Atrás</button>
      <button type="submit" id="ia-siguiente" class="btn btn-primary"><span>Siguiente</span> <i data-lucide="arrow-right" class="ico-16" aria-hidden="true"></i></button>
    </div>
  </form>

  <section id="ia-resumen" class="ia-resumen" aria-labelledby="ia-resumen-titulo" hidden></section>

  <section id="ia-trabajando" class="ia-trabajando" aria-labelledby="ia-trabajando-titulo" hidden>
    <h3 id="ia-trabajando-titulo" class="ia-paso-titulo" tabindex="-1"></h3>
    <label for="ia-progreso" class="sr-only">Avance</label>
    <progress id="ia-progreso" class="ia-progreso"></progress>
    <p id="ia-estado" class="ia-estado" role="status"></p>
    <button type="button" id="ia-cancelar" class="btn btn-ghost">Cancelar</button>
  </section>`;
}

// ── El formulario ↔ las respuestas ─────────────────────────────────────

function form() { return $('ia-form'); }

/** Pone en el formulario lo que dicen las respuestas (al abrir y al volver). */
function volcar() {
  const f = form();
  const r = S.r;
  for (const nombre of ['origen', 'evaluacion', 'nivel', 'cantidad', 'modoTipos', 'exigencia', 'dificultad']) {
    const conocido = [...f.querySelectorAll(`input[name="${nombre}"]`)].some(x => x.value === r[nombre]);
    f.querySelectorAll(`input[name="${nombre}"]`).forEach(x => { x.checked = x.value === (conocido ? r[nombre] : 'otro'); });
  }
  for (const [nombre, campo] of [['evaluacionOtro', 'evaluacionOtro'], ['nivelOtro', 'nivelOtro'], ['cantidadOtro', 'cantidadOtro'],
    ['exigenciaOtro', 'exigenciaOtro'], ['texto', 'texto'], ['tema', 'tema'], ['materia', 'materia'], ['objetivos', 'objetivos'], ['indicaciones', 'indicaciones']]) {
    const el = f.elements[nombre];
    if (el) el.value = r[campo] || '';
  }
  f.elements.casos.checked = !!r.casos;
  f.querySelectorAll('input[name="extras"]').forEach(x => { x.checked = r.extras.includes(x.value); });
  L.TIPOS.forEach(([t]) => { $(`ia-cant-${t}`).value = String(r.cantidades[t] || 0); });
  actualizarDependientes();
}

/** Lee el formulario a las respuestas. */
function leer(origenDelCambio = null) {
  const f = form();
  const r = S.r;
  const marcado = nombre => f.querySelector(`input[name="${nombre}"]:checked`)?.value ?? r[nombre];
  const antesEvaluacion = L.elegido(r.evaluacion, r.evaluacionOtro);
  for (const nombre of ['origen', 'evaluacion', 'nivel', 'cantidad', 'modoTipos', 'exigencia', 'dificultad']) r[nombre] = marcado(nombre);
  for (const nombre of ['evaluacionOtro', 'nivelOtro', 'cantidadOtro', 'exigenciaOtro', 'texto', 'tema', 'materia', 'objetivos', 'indicaciones']) {
    r[nombre] = f.elements[nombre]?.value ?? r[nombre];
  }
  r.casos = f.elements.casos.checked;
  r.extras = [...f.querySelectorAll('input[name="extras"]:checked')].map(x => x.value);
  L.TIPOS.forEach(([t]) => { r.cantidades[t] = L.entero($(`ia-cant-${t}`).value) ?? 0; });
  if (origenDelCambio && (origenDelCambio.name === 'cantidad' || origenDelCambio.name === 'cantidadOtro')) r.cantidadElegida = true;
  // Mientras el docente no elija cuántas, se propone según la evaluación (quiz 10, parcial 20, final 30).
  const ahora = L.elegido(r.evaluacion, r.evaluacionOtro);
  if (!r.cantidadElegida && ahora !== antesEvaluacion && L.TOTAL_SUGERIDO[ahora]) {
    r.cantidad = L.TOTAL_SUGERIDO[ahora];
    f.querySelectorAll('input[name="cantidad"]').forEach(x => { x.checked = x.value === r.cantidad; });
  }
}

function actualizarDependientes() {
  const r = S.r;
  form().querySelectorAll('.ia-origen').forEach(el => { el.hidden = el.dataset.origen !== r.origen; });
  $('ia-tema-nota').textContent = r.origen === 'tema' ? '(obligatorio sin material)' : '(opcional)';
  $('ia-tema').required = r.origen === 'tema';
  $('ia-cantidades').hidden = r.modoTipos !== 'personalizado';
  const total = L.totalDe(r);
  const suma = L.sumaCantidades(r.cantidades);
  $('ia-suma').textContent = total ? `Suman ${suma} de ${total}.` : `Suman ${suma}.`;
  $('ia-suma').classList.toggle('ia-suma-mal', !!total && suma !== total);
  pintarArchivos();
}

// ── Pasos ───────────────────────────────────────────────────────────────

function pintarPasos(actual, { navegable = true } = {}) {
  // En el resumen, el 5; los anteriores son botones para volver a una pregunta (no mientras Cátedra IA trabaja).
  $('ia-pasos-lista').innerHTML = L.PASOS.map((nombre, k) => {
    const n = k + 1;
    const hecho = n < actual;
    const contenido = `<span class="ia-paso-num" aria-hidden="true">${hecho ? '<i data-lucide="check"></i>' : n}</span><span>${nombre}</span>`;
    const etiqueta = `${nombre}${hecho ? ' (hecho)' : ''}`;
    return `<li class="${n === actual ? 'es-actual' : hecho ? 'es-hecho' : ''}"${n === actual ? ' aria-current="step"' : ''}>${hecho && navegable
      ? `<button type="button" class="ia-paso-ir" data-ir="${n}" aria-label="Volver a ${etiqueta}">${contenido}</button>` : `<span class="ia-paso-ir" aria-label="${etiqueta}">${contenido}</span>`}</li>`;
  }).join('');
  crearIconos($('ia-pasos-lista'));
}

function mostrar(que) {
  form().hidden = que !== 'pasos';
  $('ia-resumen').hidden = que !== 'resumen';
  $('ia-trabajando').hidden = que !== 'trabajando';
}

function irAPaso(n, { enfocar = true } = {}) {
  S.paso = n;
  mostrar('pasos');
  form().querySelectorAll('.ia-paso').forEach(s => { s.hidden = Number(s.dataset.paso) !== n; });
  $('ia-atras').hidden = n === 1;
  $('ia-siguiente').querySelector('span').textContent = n === 4 ? 'Ver el resumen' : 'Siguiente';
  pintarPasos(n);
  limpiarErrores();
  if (enfocar) $(`ia-p${n}`)?.focus({ preventScroll: true });
  $('ia-cuerpo').scrollTop = 0;
}

function limpiarErrores() {
  const caja = $('ia-errores');
  caja.hidden = true;
  caja.innerHTML = '';
  form().querySelectorAll('[aria-invalid="true"]').forEach(el => el.removeAttribute('aria-invalid'));
}

function mostrarErrores(errores, { enfocarCaja = false } = {}) {
  const caja = $('ia-errores');
  caja.innerHTML = `<i data-lucide="alert-triangle" aria-hidden="true"></i><div>${errores.length === 1
    ? `<p>${esc_html(errores[0].mensaje)}</p>` : `<ul>${errores.map(e => `<li>${esc_html(e.mensaje)}</li>`).join('')}</ul>`}</div>`;
  caja.hidden = false;
  crearIconos(caja);
  errores.forEach(e => $(e.campo)?.setAttribute('aria-invalid', 'true'));
  // El campo de archivo está oculto: el foco va a su botón «Elegir archivos».
  const campo = errores[0] && (errores[0].campo === 'ia-archivo' ? 'ia-elegir' : errores[0].campo);
  const primero = !enfocarCaja && campo && $(campo);
  (primero && !primero.closest('[hidden]') ? primero : caja).focus();
}

async function alEnviar(e) {
  e.preventDefault();
  leer();
  const errores = L.erroresDelPaso(S.paso, S.r, S.archivos);
  if (errores.length) { mostrarErrores(errores); return; }
  if (S.paso < 4) { irAPaso(S.paso + 1); return; }
  await pedirResumen();
}

// ── El material ─────────────────────────────────────────────────────────

let _claves = 0;

function pintarArchivos() {
  const lista = $('ia-archivos');
  if (!lista) return;
  lista.innerHTML = S.archivos.map(a => `<li class="ia-archivo es-${a.estado}">
    <i data-lucide="${a.estado === 'error' ? 'file-x' : a.estado === 'subiendo' ? 'loader' : 'file-check'}" aria-hidden="true"></i>
    <div><strong>${esc_html(a.nombre)}</strong>
      <small>${a.estado === 'subiendo' ? 'Leyendo…' : a.estado === 'error' ? esc_html(a.error) : esc_html(L.textoDeArchivo(a.info))}${a.info?.aviso ? ` · ${esc_html(a.info.aviso)}` : ''}</small></div>
    <button type="button" class="btn btn-ghost btn-sm" data-ia-quitar="${a.clave}" aria-label="Quitar ${esc_html(a.nombre)}"><i data-lucide="x" class="ico-16" aria-hidden="true"></i></button>
  </li>`).join('');
  $('ia-zona').hidden = S.archivos.length >= L.MAX_ARCHIVOS;
  crearIconos(lista);
}

async function agregarArchivos(lista) {
  const libres = L.MAX_ARCHIVOS - S.archivos.length;
  const archivos = [...lista].slice(0, Math.max(0, libres));
  if (lista.length > archivos.length) showToast(`Puedes adjuntar hasta ${L.MAX_ARCHIVOS} archivos.`, 'info');
  await Promise.all(archivos.map(async file => {
    const a = { clave: String(++_claves), nombre: file.name.normalize('NFC'), estado: 'subiendo', info: null, error: '' };
    S.archivos.push(a);
    pintarArchivos();
    const datos = new FormData();
    datos.append('file', file);
    try {
      const res = await subir('/api/asistente/material', datos);
      let json = null;
      try { json = JSON.parse(res.text); } catch (_) { /* respuesta sin JSON */ }
      if (res.status >= 200 && res.status < 300 && json && json.id) Object.assign(a, { estado: 'listo', info: json });
      else Object.assign(a, { estado: 'error', error: detalleDeError(json && json.detail, friendlyHttpError(res.status)) });
    } catch (_) {
      Object.assign(a, { estado: 'error', error: 'No se pudo leer el archivo. Vuelve a intentarlo.' });
    }
    S.resumen = null;
    pintarArchivos();
  }));
}

// ── Pedidos con avance (NDJSON) ─────────────────────────────────────────

function pedirConAvance(url, cuerpo, alEvento) {
  const abort = new AbortController();
  S.abort = abort;
  const lector = L.lectorNdjson();
  // El resultado (o el error) puede llegar en cualquier tanda, también antes de que se cierre la conexión.
  let final = null;
  const procesar = ev => {
    if (!final && (ev.type === 'result' || ev.type === 'error')) final = ev;
    alEvento(ev);
  };
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.setRequestHeader(CABECERA_TOKEN, TOKEN);
    xhr.setRequestHeader('Content-Type', 'application/json');
    xhr.onprogress = () => lector.leer(xhr.responseText).forEach(procesar);
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) {
        let detalle = null;
        try { detalle = JSON.parse(xhr.responseText).detail; } catch (_) { /* sin JSON */ }
        resolve({ type: 'error', status: xhr.status, detail: detalle });
        return;
      }
      [...lector.leer(xhr.responseText), ...lector.terminar()].forEach(procesar);
      resolve(final || { type: 'error', status: 0, detail: 'La conexión se cortó antes de terminar. Vuelve a intentarlo.' });
    };
    xhr.onerror = () => resolve({ type: 'error', status: 0, detail: 'No se pudo conectar con Cátedra. Ciérrala y vuelve a abrirla.' });
    xhr.onabort = () => { const e = new Error('cancelado'); e.name = 'AbortError'; reject(e); };
    abort.signal.addEventListener('abort', () => xhr.abort(), { once: true });
    xhr.send(JSON.stringify(cuerpo));
  }).finally(() => { if (S.abort === abort) S.abort = null; });
}

function trabajando(titulo, estadoTexto, max = null) {
  mostrar('trabajando');
  pintarPasos(5, { navegable: false });
  $('ia-trabajando-titulo').textContent = titulo;
  $('ia-estado').textContent = estadoTexto;
  const barra = $('ia-progreso');
  if (max) { barra.max = max; barra.value = 0; } else barra.removeAttribute('value');
  $('ia-trabajando-titulo').focus({ preventScroll: true });
}

function alAvanzar(ev) {
  if (ev.type === 'stage' && ev.message) $('ia-estado').textContent = ev.message;
  if (ev.type === 'progress' && Number.isInteger(ev.done)) {
    const barra = $('ia-progreso');
    if (ev.expected) barra.max = ev.expected;
    barra.value = Math.min(ev.done, barra.max || ev.done);
    $('ia-estado').textContent = `Llevo ${ev.done} de ${ev.expected || barra.max} preguntas…`;
  }
}

function existentes() {
  try {
    if (!document.querySelector('.editor-card')) return [];
    return collectEditorData({ conImagenes: false }).questions.map(q => q.data.stem || q.data.text || '');
  } catch (_) { return []; }
}

// ── El resumen ──────────────────────────────────────────────────────────

async function pedirResumen() {
  if (!(await pedirClaveSiFalta('ayuda'))) return;
  const materiales = S.archivos.filter(a => a.estado === 'listo').map(a => a.info.id);
  const pedido = L.encargoDe(S.r, { materiales, existentes: existentes() });
  if (S.resumen && L.mismaPeticion(pedido, S.pedido)) { pintarResumen(); return; }
  trabajando('Preparando el resumen', S.r.origen === 'tema' ? 'Cátedra IA está pensando la evaluación…' : 'Cátedra IA está leyendo tu material…');
  let final;
  try {
    final = await pedirConAvance('/api/asistente/resumen', { encargo: pedido }, alAvanzar);
  } catch (err) {
    if (err.name === 'AbortError') { irAPaso(4); return; }
    throw err;
  }
  if (final.type === 'error') {
    irAPaso(4, { enfocar: false });
    mostrarErrores([{ campo: '', mensaje: detalleDeError(final.detail, friendlyHttpError(final.status)) }], { enfocarCaja: true });
    return;
  }
  S.resumen = final.data;
  S.filas = final.data.filas;
  S.pedido = pedido;
  pintarResumen();
}

function pintarResumen({ enfocar = true } = {}) {
  const res = S.resumen;
  const c = L.cifrasDelResumen(S.filas);
  const filaTipo = ([t, n]) => {
    const d = COLOR_TIPO[t];
    return `<li class="ia-barra-fila">
      <span class="ia-barra-nombre"><span class="ia-punto" style="--c:${d.colorVar}"></span>${esc_html(d.label)}</span>
      <span class="ia-barra" aria-hidden="true"><span style="--p:${L.porcentaje(n, c.total)}%;--c:${d.colorVar}"></span></span>
      <span class="ia-ajuste" role="group" aria-label="${esc_html(d.label)}">
        <button type="button" class="ia-ajuste-btn" data-ia-ajustar="${t}" data-delta="-1" aria-label="Una pregunta menos de ${esc_html(d.label)}"><i data-lucide="minus"></i></button>
        <strong class="ia-cant-num">${n}</strong>
        <button type="button" class="ia-ajuste-btn" data-ia-ajustar="${t}" data-delta="1" aria-label="Una pregunta más de ${esc_html(d.label)}"${c.total >= L.MAX_PREGUNTAS ? ' disabled' : ''}><i data-lucide="plus"></i></button>
      </span>
    </li>`;
  };
  const tramos = [['bajo', 'Recordar y comprender'], ['medio', 'Aplicar'], ['alto', 'Analizar y evaluar']];
  const notas = [...(res.cambios_de_tipo || []), ...(res.supuestos || [])];
  $('ia-resumen').innerHTML = `
    <h3 id="ia-resumen-titulo" class="ia-paso-titulo" tabindex="-1">Esto es lo que voy a crear</h3>
    <p class="ia-res-nombre">${esc_html(res.titulo)}</p>
    ${res.advertencia ? `<div class="callout is-warning"><i data-lucide="alert-triangle" aria-hidden="true"></i><p>${esc_html(res.advertencia)}</p></div>` : ''}
    <div class="ia-cifras">
      <div><strong>${c.total}</strong><span>${c.total === 1 ? 'pregunta' : 'preguntas'}</span></div>
      <div><strong>${c.minutos}</strong><span>minutos para contestar, más o menos</span></div>
      <div><strong>${c.temas.length}</strong><span>${c.temas.length === 1 ? 'tema' : 'temas'}</span></div>
    </div>
    <div class="ia-res-grid">
      <section class="ia-res-bloque" aria-labelledby="ia-res-tipos"><h4 id="ia-res-tipos">Por tipo</h4>
        <ul class="ia-barras">${Object.entries(c.tipos).map(filaTipo).join('')}</ul>
        <p class="ia-ayuda">Con − y + cambias cuántas de cada tipo.</p></section>
      <section class="ia-res-bloque" aria-labelledby="ia-res-exigencia"><h4 id="ia-res-exigencia">Qué tan exigente</h4>
        <div class="ia-tramos" aria-hidden="true">${tramos.map(([k]) => c.tramos[k] ? `<span class="ia-tramo-${k}" style="--p:${L.porcentaje(c.tramos[k], c.total)}%"></span>` : '').join('')}</div>
        <ul class="ia-tramos-leyenda">${tramos.map(([k, t]) => `<li><span class="ia-tramo-${k}" aria-hidden="true"></span>${t}: <strong>${c.tramos[k]}</strong></li>`).join('')}</ul></section>
    </div>
    <section class="ia-res-bloque" aria-labelledby="ia-res-temas"><h4 id="ia-res-temas">Temas</h4>
      <ul class="ia-temas">${c.temas.map(t => `<li>${esc_html(t.nombre)} <span>${t.preguntas}</span></li>`).join('')}</ul></section>
    ${res.casos && res.casos.length ? `<section class="ia-res-bloque" aria-labelledby="ia-res-casos"><h4 id="ia-res-casos">Casos para varias preguntas</h4>
      <ul class="ia-casos">${res.casos.map(k => `<li><i data-lucide="text-quote" aria-hidden="true"></i><span>${esc_html(k.descripcion)} <small>(${k.preguntas} preguntas)</small></span></li>`).join('')}</ul></section>` : ''}
    ${notas.length ? `<ul class="ia-notas">${notas.map(n => `<li><i data-lucide="info" aria-hidden="true"></i><span>${esc_html(n)}</span></li>`).join('')}</ul>` : ''}
    ${res.sin_material ? '<p class="ia-sugerencia"><i data-lucide="lightbulb" aria-hidden="true"></i><span>Sin material: revisa bien los datos de cada pregunta.</span></p>' : ''}
    <p class="ia-ayuda">Cada pregunta llega al editor para que la revises. Lo que Cátedra IA no pudo comprobar sale marcado como «Revisar».</p>
    <div class="ia-nav">
      <button type="button" id="ia-cambiar" class="btn btn-ghost"><i data-lucide="arrow-left" class="ico-16" aria-hidden="true"></i> Cambiar algo</button>
      <button type="button" id="ia-crear" class="btn btn-primary"><i data-lucide="sparkles" class="ico-16" aria-hidden="true"></i> Crear la evaluación</button>
    </div>`;
  mostrar('resumen');
  pintarPasos(5);
  crearIconos($('ia-resumen'));
  if (enfocar) $('ia-resumen-titulo').focus({ preventScroll: true });
}

function ajustar(boton) {
  S.filas = L.ajustarTipo(S.filas, boton.dataset.iaAjustar, Number(boton.dataset.delta));
  const tipo = boton.dataset.iaAjustar;
  const delta = boton.dataset.delta;
  const y = $('ia-cuerpo').scrollTop;
  pintarResumen({ enfocar: false });
  $('ia-cuerpo').scrollTop = y;
  // El foco se queda en el mismo botón (o en el otro del par si este desapareció o se apagó).
  const mismo = $('ia-resumen').querySelector(`[data-ia-ajustar="${tipo}"][data-delta="${delta}"]:not([disabled])`)
    || $('ia-resumen').querySelector(`[data-ia-ajustar="${tipo}"]:not([disabled])`) || $('ia-crear');
  mismo.focus();
}

// ── Crear ───────────────────────────────────────────────────────────────

async function crear() {
  if (!(await pedirClaveSiFalta('ayuda'))) return;
  const total = L.cifrasDelResumen(S.filas).total;
  if (!total) { showToast('El resumen no tiene preguntas: agrega alguna con +.', 'error'); return; }
  trabajando('Creando tu evaluación', 'Cátedra IA está escribiendo las preguntas…', total);
  let final;
  try {
    final = await pedirConAvance('/api/asistente/crear', { encargo: S.pedido, resumen: { ...S.resumen, filas: S.filas } }, alAvanzar);
  } catch (err) {
    if (err.name === 'AbortError') { pintarResumen(); return; }
    throw err;
  }
  if (final.type === 'error') {
    pintarResumen();
    showToast(detalleDeError(final.detail, friendlyHttpError(final.status)), 'error');
    return;
  }
  cargarEnEditor(final.data);
}

/** Lleva a la primera pregunta creada SIN seleccionar su texto (ya está escrito: una tecla lo borraría). */
function irAPrimeraCreada(num) {
  requestAnimationFrame(() => {
    const card = document.querySelector(`.editor-card[data-qnum="${num}"]`);
    if (!card) return;
    scrollToEditorCard(card);
    (card.querySelector('.q-stem, textarea') || card).focus({ preventScroll: true });
  });
}

/** Suma las preguntas creadas al final del editor y lleva a la primera. */
function cargarEnEditor(datos) {
  if (document.querySelector('.editor-card')) syncParseResultFromDOM();
  const actual = estado.currentParseResult || { questions: [], answer_key: {} };
  const vacio = !actual.questions.length;
  const r = L.anexar(actual, datos);
  const nuevas = r.questions.filter(q => r.nuevas.includes(q.num));
  const meta = estado.currentUploadMetadata || {};
  if (vacio) {
    if (!meta.reparto_auto) autoDistributePoints(nuevas, meta.total_points, 'byType');
  } else {
    // Como «Agregar pregunta»: el promedio de lo que ya valen las demás (no se tocan las que había).
    const puntos = actual.questions.map(q => Number(q.points) || 0).filter(p => p > 0);
    const promedio = puntos.length ? Math.round((puntos.reduce((a, b) => a + b, 0) / puntos.length) * 100) / 100 : 1;
    nuevas.forEach(q => { q.points = q.type === 'cloze' ? Math.max(1, Math.round(promedio)) : promedio; });
  }
  const resultado = {
    ...actual, questions: r.questions, answer_key: r.answer_key, catedra_ia: { ...datos.catedra_ia, creadas: nuevas.length },
    completeness_notice: datos.completeness_notice || null,
    skipped_questions: [...(actual.skipped_questions || []), ...(datos.skipped_questions || [])],
  };
  cerrarModal(vista());
  S.resumen = null;
  S.pedido = null;
  renderEditor(resultado, { nuevo: vacio });
  irAPrimeraCreada(r.nuevas[0]);
  guardarBorradorAhora();
  const revisar = datos.catedra_ia?.para_revisar || 0;
  showToast(`Cátedra IA creó ${nuevas.length} ${nuevas.length === 1 ? 'pregunta' : 'preguntas'}${revisar ? `; ${revisar} para revisar` : ''}.`);
}

// ── Abrir, cerrar y eventos ─────────────────────────────────────────────

function armar() {
  if (S.armado) return;
  S.armado = true;
  $('ia-contenido').innerHTML = formularioHtml();
  crearIconos($('ia-contenido'));
  const f = form();
  f.addEventListener('submit', alEnviar);
  f.addEventListener('input', e => {
    // Escribir en «Otro» elige «Otro».
    if (e.target.classList.contains('ia-otro')) {
      const radio = f.querySelector(`input[name="${e.target.name.replace(/Otro$/, '')}"][value="otro"]`);
      if (radio) radio.checked = true;
    }
    if (e.target.getAttribute('aria-invalid') === 'true') e.target.removeAttribute('aria-invalid');
    leer(e.target);
    actualizarDependientes();
  });
  f.addEventListener('change', e => { leer(e.target); actualizarDependientes(); });
  // Elegir «Otro» lleva al campo para escribirlo.
  f.addEventListener('click', e => {
    const radio = e.target.closest('input[type="radio"][value="otro"]');
    if (radio) $(`ia-${radio.name}-otro`)?.focus();
  });
  $('ia-atras').addEventListener('click', () => { leer(); irAPaso(Math.max(1, S.paso - 1)); });
  $('ia-elegir').addEventListener('click', () => $('ia-archivo').click());
  $('ia-archivo').addEventListener('change', e => { agregarArchivos(e.target.files); e.target.value = ''; });
  const zona = $('ia-zona');
  zona.addEventListener('dragover', e => { e.preventDefault(); zona.classList.add('es-encima'); });
  zona.addEventListener('dragleave', () => zona.classList.remove('es-encima'));
  zona.addEventListener('drop', e => { e.preventDefault(); zona.classList.remove('es-encima'); agregarArchivos(e.dataTransfer.files); });
  $('ia-contenido').addEventListener('click', e => {
    const quitar = e.target.closest('[data-ia-quitar]');
    if (quitar) {
      S.archivos = S.archivos.filter(a => a.clave !== quitar.dataset.iaQuitar);
      S.resumen = null;
      pintarArchivos();
      $('ia-elegir').focus();
      return;
    }
    const ir = e.target.closest('[data-ir]');
    if (ir) { leer(); irAPaso(Number(ir.dataset.ir)); return; }
    const aj = e.target.closest('[data-ia-ajustar]');
    if (aj) { ajustar(aj); return; }
    if (e.target.closest('#ia-cambiar')) { irAPaso(4); return; }
    if (e.target.closest('#ia-crear')) { crear(); return; }
    if (e.target.closest('#ia-cancelar') && S.abort) S.abort.abort();
  });
  $('btn-ia-cerrar').addEventListener('click', cerrarCatedraIA);
}

/** Abre Cátedra IA (desde la novena tarjeta del editor o «Agregar pregunta»). */
export function abrirCatedraIA() {
  const el = vista();
  if (!el || el.classList.contains('open')) return;
  armar();
  if (!S.r) S.r = L.respuestasIniciales();
  volcar();
  if (S.resumen) pintarResumen({ enfocar: false }); else irAPaso(S.paso || 1, { enfocar: false });
  const foco = S.resumen ? $('ia-resumen-titulo') : $(`ia-p${S.paso || 1}`);
  abrirModal(el, { foco, onClose: () => { if (S.abort) S.abort.abort(); } });
}

export function cerrarCatedraIA() {
  cerrarModal(vista());
}
