/**
 * catedra-ia.js — la pantalla de Cato: una conversación de diez preguntas, UNA a la vez (lo que se pregunta
 * y en qué orden está en catedra-ia-logica.js), un resumen escrito como frase que el docente aprueba y la creación
 * con avance. Al terminar, las preguntas se suman al final del editor, que es donde se revisan.
 *
 * Se abre desde la tarjeta «Cato» del editor (data-accion="abrirCatedraIA"). El servidor está en
 * backend/asistente_ia.py. Formulario según Modern Web Guidance («forms», «progress»): <form> con fieldset y legend,
 * radios con la etiqueta al lado, el campo de «Otro» solo cuando se elige «Otro», foco al título de cada pregunta,
 * errores al pulsar «Siguiente» con el foco en el campo, y <progress> nativo con un estado anunciado.
 */
import { CABECERA_TOKEN, TOKEN } from '../api.js';
import { guardarBorradorAhora } from '../borrador.js';
import { estado } from '../estado.js';
import { nombreDeMateria } from '../materias.js';
import { autoDistributePoints } from '../puntos.js';
import { subir } from '../subida.js';
import { crearIconos, detalleDeError, esc_html, friendlyHttpError } from '../util.js';
import { NOMBRE_SIN_TITULO, nombreDeExamen } from '../editor/nuevo-logica.js';
import { scrollToEditorCard } from '../editor/panel.js';
import { QUESTION_TYPE_DEFS, collectEditorData, renderEditor, syncParseResultFromDOM } from '../editor/tarjetas.js';
import { pedirClaveSiFalta } from './clave.js';
import { abrirModal, cerrarModal } from './modales.js';
import { showToast } from './toast.js';
import * as L from './catedra-ia-logica.js';

const $ = id => document.getElementById(id);
const vista = () => $('vista-ia');
const N = L.PREGUNTAS.length;
const COLOR_TIPO = Object.fromEntries(QUESTION_TYPE_DEFS.map(d => [d.key, d]));

// El estado vive mientras la app está abierta: si el docente cierra y vuelve, sus respuestas siguen ahí.
const S = { r: null, i: 0, archivos: [], resumen: null, filas: null, pedido: null, abort: null, armado: false, volverAlResumen: false };

// ── Plantillas ──────────────────────────────────────────────────────────

/** Una lista de opciones (radio o casilla) con la etiqueta al lado. Con `otro`, una fila «Otro» y su campo, oculto
 * hasta que se elige. `pastillas`: opciones cortas en una fila (números, minutos). */
function opciones(nombre, lista, { tipo = 'radio', otro = null, pastillas = false } = {}) {
  const filas = lista.map(([valor, texto, ayuda]) => `<label class="ia-fila"><input type="${tipo}" name="${nombre}" value="${esc_html(valor)}">
      <span class="ia-fila-texto"><strong>${esc_html(texto)}</strong>${ayuda ? `<small>${esc_html(ayuda)}</small>` : ''}</span></label>`).join('');
  const conOtro = otro ? `<label class="ia-fila ia-fila-otro"><input type="radio" name="${nombre}" value="otro" aria-controls="ia-${nombre}-otro-caja">
      <span class="ia-fila-texto"><strong>Otro</strong></span></label>` : '';
  const campo = otro ? `<div class="ia-otro" id="ia-${nombre}-otro-caja" hidden>
      <label class="sr-only" for="ia-${nombre}-otro">${esc_html(otro.etiqueta)}</label>
      <input type="text" id="ia-${nombre}-otro" name="${nombre}Otro" class="form-input" autocomplete="off"
        ${otro.numero ? 'inputmode="numeric" maxlength="3"' : 'maxlength="120"'} placeholder="${esc_html(otro.ejemplo)}">
      ${otro.unidad ? `<span class="ia-otro-unidad" aria-hidden="true">${esc_html(otro.unidad)}</span>` : ''}
    </div>` : '';
  return `<div class="ia-opciones${pastillas ? ' ia-pastillas' : ''}">${filas}${conOtro}</div>${campo}`;
}

/** Un contador «− n +» para un número entre min y max. */
function contador(id, nombre, etiqueta, valor, min, max) {
  return `<span class="ia-contador" data-min="${min}" data-max="${max}">
      <button type="button" class="ia-contador-btn" data-contar="${id}" data-delta="-1" aria-label="${esc_html(etiqueta)}: uno menos"><i data-lucide="minus"></i></button>
      <input type="text" id="${id}" name="${nombre}" class="form-input" inputmode="numeric" maxlength="2" autocomplete="off" value="${valor}" aria-label="${esc_html(etiqueta)}">
      <button type="button" class="ia-contador-btn" data-contar="${id}" data-delta="1" aria-label="${esc_html(etiqueta)}: uno más"><i data-lucide="plus"></i></button>
    </span>`;
}

function pregunta(id, contenido, ayuda = '') {
  const p = L.PREGUNTAS.find(x => x.id === id);
  return `<section class="ia-pregunta" data-pregunta="${id}" aria-labelledby="ia-q-${id}" hidden>
      <h3 id="ia-q-${id}" class="ia-q" tabindex="-1">${esc_html(p.titulo)}</h3>
      ${ayuda ? `<p class="ia-q-ayuda" id="ia-q-${id}-ayuda">${ayuda}</p>` : ''}
      ${contenido}
    </section>`;
}

function formularioHtml() {
  const cantidades = L.TIPOS.map(([t, nombre]) => `<div class="ia-tipo-fila">
      <span class="ia-tipo-nombre"><span class="ia-punto" style="--c:${COLOR_TIPO[t].colorVar}"></span>${nombre}</span>
      ${contador(`ia-cant-${t}`, `cant-${t}`, nombre, 0, 0, L.MAX_PREGUNTAS)}
    </div>`).join('');
  const formas = Object.entries(L.FORMA).map(([k, f]) => `<div class="ia-tipo-fila" data-forma="${k}">
      <span class="ia-tipo-nombre"><span class="ia-punto" style="--c:${COLOR_TIPO[f.tipo].colorVar}"></span>${L.NOMBRE_TIPO[f.tipo]}</span>
      <span class="ia-forma-control">${contador(`ia-forma-${k}`, `forma-${k}`, `${L.NOMBRE_TIPO[f.tipo]}: ${f.texto}`, f.inicial, f.min, f.max)}
        <span class="ia-forma-unidad">${f.texto}</span></span>
    </div>`).join('');

  return `<div class="ia-avance">
      <button type="button" id="ia-atras" class="btn btn-ghost btn-sm"><i data-lucide="arrow-left" class="ico-16" aria-hidden="true"></i> Atrás</button>
      <div class="ia-avance-barra">
        <label for="ia-avance" class="sr-only">Avance de las preguntas</label>
        <progress id="ia-avance" max="${N}" value="1"></progress>
        <span id="ia-avance-texto" class="ia-avance-texto">1 de ${N}</span>
      </div>
    </div>
  <form id="ia-form" class="ia-form" novalidate aria-labelledby="ia-titulo">
    <div id="ia-errores" class="callout is-warning ia-errores" role="alert" tabindex="-1" hidden></div>

    ${pregunta('origen', `<fieldset class="ia-grupo"><legend class="sr-only">De dónde salen las preguntas</legend>
        ${opciones('origen', L.OPCIONES.origen)}</fieldset>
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
        <label class="field-label" for="ia-texto">Tu texto</label>
        <textarea id="ia-texto" name="texto" class="form-input" rows="7" aria-describedby="ia-texto-ayuda"></textarea>
        <p id="ia-texto-ayuda" class="ia-ayuda">Al menos ${L.PALABRAS_MIN_TEXTO} palabras.</p>
      </div>
      <p class="ia-privacidad">Con la clave gratuita de Gemini, Google puede usar lo que se envía para mejorar sus productos. Usa material tuyo o de uso permitido.</p>`)}

    ${pregunta('evaluacion', `<fieldset class="ia-grupo"><legend class="sr-only">Qué evaluación es</legend>
        ${opciones('evaluacion', L.OPCIONES.evaluacion, { otro: { etiqueta: 'Qué evaluación es', ejemplo: 'Ej.: Taller práctico' } })}</fieldset>`,
      'Así la nombro y ajusto su alcance.')}

    ${pregunta('tema', `<div class="form-group ia-grupo">
        <label class="field-label" for="ia-tema">Tema <span class="opcional" id="ia-tema-nota"></span></label>
        <input type="text" id="ia-tema" name="tema" class="form-input" maxlength="300" autocomplete="off" placeholder="Ej.: Gestión del riesgo en proyectos de TI" aria-describedby="ia-tema-ayuda">
        <p id="ia-tema-ayuda" class="ia-ayuda"></p>
      </div>
      <div class="form-group ia-grupo">
        <label class="field-label" for="ia-asignatura">Asignatura <span class="opcional">(opcional)</span></label>
        <input type="text" id="ia-asignatura" name="asignatura" class="form-input" maxlength="120" autocomplete="off" placeholder="Ej.: Gerencia de proyectos de TI" aria-describedby="ia-asignatura-ayuda">
        <p id="ia-asignatura-ayuda" class="ia-ayuda">Para usar su vocabulario y sus ejemplos. No cambia dónde se guarda la evaluación.</p>
      </div>`)}

    ${pregunta('nivel', `<fieldset class="ia-grupo"><legend class="sr-only">Para quién es</legend>
        ${opciones('nivel', L.OPCIONES.nivel, { otro: { etiqueta: 'Para quién es la evaluación', ejemplo: 'Ej.: Técnico superior en enfermería' } })}</fieldset>`)}

    ${pregunta('duracion', `<fieldset class="ia-grupo"><legend class="sr-only">Cuánto dura</legend>
        ${opciones('duracion', L.OPCIONES.duracion, { pastillas: true, otro: { etiqueta: 'Minutos que dura', ejemplo: 'Ej.: 60', numero: true, unidad: 'minutos' } })}</fieldset>`,
      'Con la duración te sugiero cuántas preguntas caben.')}

    ${pregunta('cantidad', `<fieldset class="ia-grupo"><legend class="sr-only">Cuántas preguntas</legend>
        <div id="ia-cantidades-opciones"></div></fieldset>`, '<span id="ia-cantidad-ayuda"></span>')}

    ${pregunta('tipos', `<fieldset class="ia-grupo"><legend class="sr-only">De qué tipos</legend>
        ${opciones('tipos', L.OPCIONES.tipos)}</fieldset>
      <p id="ia-mezcla" class="ia-mezcla"></p>
      <div id="ia-cantidades" class="ia-tabla" hidden>
        ${cantidades}
        <p id="ia-suma" class="ia-suma" role="status"></p>
      </div>
      <div id="ia-formas" class="ia-tabla">
        <p class="ia-tabla-titulo">Cómo es cada pregunta</p>
        ${formas}
      </div>`)}

    ${pregunta('casos', `<fieldset class="ia-grupo"><legend class="sr-only">Con casos para varias preguntas</legend>
        ${opciones('casos', L.OPCIONES.casos)}</fieldset>`)}

    ${pregunta('exigencia', `<fieldset class="ia-grupo"><legend class="sr-only">Qué tan exigente</legend>
        ${opciones('exigencia', L.OPCIONES.exigencia, { otro: { etiqueta: 'Qué tan exigente la quieres', ejemplo: 'Ej.: que razonen con casos clínicos' } })}</fieldset>`)}

    ${pregunta('extras', `<fieldset class="ia-grupo"><legend class="sr-only">Qué incluir</legend>
        ${opciones('extras', L.OPCIONES.extras, { tipo: 'checkbox' })}</fieldset>
      <div class="form-group ia-grupo" id="ia-contexto-caja" hidden>
        <label class="field-label" for="ia-contexto">¿En qué contexto? <span class="opcional">(opcional)</span></label>
        <input type="text" id="ia-contexto" name="contextoCasos" class="form-input" maxlength="200" autocomplete="off" placeholder="Ej.: proyectos de software en empresas de Panamá" aria-describedby="ia-contexto-ayuda">
        <p id="ia-contexto-ayuda" class="ia-ayuda">Si lo dejas vacío, los casos salen de la asignatura y del tema.</p>
      </div>
      <details class="ia-mas">
        <summary>Objetivos o indicaciones <span class="opcional">(opcional)</span></summary>
        <div class="form-group ia-grupo">
          <label class="field-label" for="ia-objetivos">Objetivos o competencias que debe medir</label>
          <textarea id="ia-objetivos" name="objetivos" class="form-input" rows="3" maxlength="3000" placeholder="Ej.: Identificar y priorizar los riesgos de un proyecto"></textarea>
        </div>
        <div class="form-group ia-grupo">
          <label class="field-label" for="ia-indicaciones">Otras indicaciones</label>
          <textarea id="ia-indicaciones" name="indicaciones" class="form-input" rows="3" maxlength="2000" placeholder="Ej.: Sin preguntas sobre el capítulo 3"></textarea>
        </div>
      </details>`, 'Todo es opcional.')}

    <div class="ia-nav">
      <button type="submit" id="ia-siguiente" class="btn btn-primary"><span>Siguiente</span> <i data-lucide="arrow-right" class="ico-16" aria-hidden="true"></i></button>
    </div>
  </form>

  <section id="ia-resumen" class="ia-resumen" aria-labelledby="ia-resumen-frase" hidden></section>

  <section id="ia-trabajando" class="ia-trabajando" aria-labelledby="ia-trabajando-titulo" hidden>
    <h3 id="ia-trabajando-titulo" class="ia-q" tabindex="-1"></h3>
    <label for="ia-progreso" class="sr-only">Avance</label>
    <progress id="ia-progreso" class="ia-progreso"></progress>
    <p id="ia-estado" class="ia-estado" role="status"></p>
    <button type="button" id="ia-cancelar" class="btn btn-ghost">Cancelar</button>
  </section>`;
}

// ── El formulario ↔ las respuestas ─────────────────────────────────────

const form = () => $('ia-form');
const RADIOS = ['origen', 'evaluacion', 'nivel', 'duracion', 'tipos', 'casos', 'exigencia'];
const TEXTOS = ['texto', 'evaluacionOtro', 'tema', 'asignatura', 'nivelOtro', 'duracionOtro', 'cantidadOtro', 'exigenciaOtro', 'contextoCasos', 'objetivos', 'indicaciones'];

/** Pone en el formulario lo que dicen las respuestas (al abrir y al volver). */
function volcar() {
  const f = form();
  const r = S.r;
  for (const nombre of RADIOS) {
    const conocido = [...f.querySelectorAll(`input[name="${nombre}"]`)].some(x => x.value === r[nombre]);
    f.querySelectorAll(`input[name="${nombre}"]`).forEach(x => { x.checked = x.value === (conocido ? r[nombre] : 'otro'); });
  }
  for (const nombre of TEXTOS) {
    const el = f.elements[nombre];
    if (el && !(el instanceof RadioNodeList)) el.value = r[nombre] || '';
  }
  f.querySelectorAll('input[name="extras"]').forEach(x => { x.checked = r.extras.includes(x.value); });
  L.TIPOS.forEach(([t]) => { $(`ia-cant-${t}`).value = String(r.cantidades[t] || 0); });
  Object.keys(L.FORMA).forEach(k => { $(`ia-forma-${k}`).value = String(r.forma[k]); });
  pintarCantidades();
  actualizar();
}

/** Lee el formulario a las respuestas. */
function leer() {
  const f = form();
  const r = S.r;
  for (const nombre of RADIOS) r[nombre] = f.querySelector(`input[name="${nombre}"]:checked`)?.value ?? r[nombre];
  for (const nombre of TEXTOS) {
    const el = f.elements[nombre];
    if (el && !(el instanceof RadioNodeList)) r[nombre] = el.value;
  }
  const cantidad = f.querySelector('input[name="cantidad"]:checked');
  if (cantidad) r.cantidad = cantidad.dataset.sugerida === '1' && r.cantidad === null ? null : cantidad.value;
  r.extras = [...f.querySelectorAll('input[name="extras"]:checked')].map(x => x.value);
  L.TIPOS.forEach(([t]) => { r.cantidades[t] = L.entero($(`ia-cant-${t}`).value) ?? 0; });
  Object.keys(L.FORMA).forEach(k => { r.forma[k] = L.entero($(`ia-forma-${k}`).value) ?? r.forma[k]; });
}

/** Lo que depende de otras respuestas: el campo de cada «Otro», el material o el texto, la tabla de tipos… */
function actualizar() {
  const f = form();
  const r = S.r;
  for (const nombre of ['evaluacion', 'nivel', 'duracion', 'cantidad', 'exigencia']) {
    const caja = $(`ia-${nombre}-otro-caja`);
    if (caja) caja.hidden = f.querySelector(`input[name="${nombre}"]:checked`)?.value !== 'otro';
  }
  f.querySelectorAll('.ia-origen').forEach(el => { el.hidden = el.dataset.origen !== r.origen; });
  const sinMaterial = r.origen === 'tema';
  $('ia-tema-nota').textContent = sinMaterial ? '' : '(opcional)';
  $('ia-tema').required = sinMaterial;
  $('ia-tema-ayuda').textContent = sinMaterial ? 'Sin material, el tema es lo único que tengo: escríbelo con detalle.'
    : 'Si lo dejas vacío, uso todo tu material.';
  $('ia-contexto-caja').hidden = !r.extras.includes('casos_reales');

  // ¿De qué tipos?
  const total = L.totalDe(r) || 0;
  const reparto = L.repartoDe(r);
  $('ia-cantidades').hidden = r.tipos !== 'personalizado';
  $('ia-mezcla').hidden = r.tipos === 'personalizado';
  $('ia-mezcla').textContent = r.tipos === 'personalizado' ? '' : `Para ${total} preguntas: `
    + Object.entries(reparto).map(([t, n]) => `${n} de ${L.NOMBRE_TIPO[t].toLowerCase()}`).join(', ') + '.';
  const suma = L.sumaCantidades(r.cantidades);
  $('ia-suma').textContent = `Suman ${suma} de ${total}.`;
  $('ia-suma').classList.toggle('ia-suma-mal', suma !== total);
  const aplican = L.formasQueAplican(r);
  f.querySelectorAll('[data-forma]').forEach(el => { el.hidden = !aplican.includes(el.dataset.forma); });
  $('ia-formas').hidden = !aplican.length;
  pintarArchivos();
}

/** Las cantidades que se ofrecen dependen de la duración: la sugerida va marcada. */
function pintarCantidades() {
  const r = S.r;
  const duracion = L.duracionDe(r);
  const sugerida = L.sugerirCantidad(duracion, { calculos: r.extras.includes('calculos'), forma: r.forma });
  const lista = L.cantidadesOfrecidas(sugerida).map(n => [String(n), String(n), n === sugerida ? 'sugerida' : '']);
  $('ia-cantidades-opciones').innerHTML = opciones('cantidad', lista, { pastillas: true,
    otro: { etiqueta: `Otro número de preguntas, de 1 a ${L.MAX_PREGUNTAS}`, ejemplo: 'Ej.: 15', numero: true, unidad: 'preguntas' } });
  const elegida = r.cantidad === null ? String(sugerida ?? 20) : r.cantidad;
  form().querySelectorAll('input[name="cantidad"]').forEach(x => {
    if (x.value === String(sugerida)) x.dataset.sugerida = '1';
    x.checked = x.value === elegida;
  });
  if (r.cantidad === 'otro' || (r.cantidad && !lista.some(([v]) => v === r.cantidad))) {
    form().querySelector('input[name="cantidad"][value="otro"]').checked = true;
    $('ia-cantidad-otro').value = r.cantidad === 'otro' ? r.cantidadOtro : r.cantidad;
  }
  $('ia-cantidad-ayuda').textContent = sugerida
    ? `Para ${duracion} minutos te sugiero ${sugerida}: contestarlas toma unos ${L.minutosDe(L.repartoMezcla(sugerida, r.extras.includes('calculos')), r.forma)} minutos.`
    : 'Sin tiempo fijo: elige las que quieras.';
}

// ── Las preguntas, una a la vez ─────────────────────────────────────────

function mostrar(que) {
  form().hidden = que !== 'pasos';
  document.querySelector('.ia-avance').hidden = que !== 'pasos';
  $('ia-resumen').hidden = que !== 'resumen';
  $('ia-trabajando').hidden = que !== 'trabajando';
}

function irA(i, { enfocar = true } = {}) {
  S.i = Math.max(0, Math.min(N - 1, i));
  const id = L.PREGUNTAS[S.i].id;
  mostrar('pasos');
  if (id === 'cantidad') pintarCantidades();
  form().querySelectorAll('.ia-pregunta').forEach(s => { s.hidden = s.dataset.pregunta !== id; });
  $('ia-atras').hidden = S.i === 0 && !S.volverAlResumen;
  $('ia-avance').value = S.i + 1;
  $('ia-avance-texto').textContent = `${S.i + 1} de ${N}`;
  $('ia-siguiente').querySelector('span').textContent = S.volverAlResumen ? 'Volver al resumen' : S.i === N - 1 ? 'Ver el resumen' : 'Siguiente';
  limpiarErrores();
  actualizar();
  $('ia-cuerpo').scrollTop = 0;
  if (enfocar) $(`ia-q-${id}`)?.focus({ preventScroll: true });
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
  errores.forEach(e => e.campo && $(e.campo)?.setAttribute('aria-invalid', 'true'));
  const primero = !enfocarCaja && errores[0]?.campo && $(errores[0].campo);
  (primero && !primero.closest('[hidden]') ? primero : caja).focus();
}

async function alEnviar(e) {
  e.preventDefault();
  leer();
  const errores = L.erroresDe(L.PREGUNTAS[S.i].id, S.r, S.archivos);
  if (errores.length) { mostrarErrores(errores); return; }
  // Al pasar «¿Cuántas preguntas?» la cantidad queda fija: la forma de los tipos (20 espacios…) cambia los minutos y
  // con ellos la sugerida, y el total no debe moverse solo mientras el docente reparte por tipo.
  if (L.PREGUNTAS[S.i].id === 'cantidad' && S.r.cantidad === null) S.r.cantidad = String(L.totalDe(S.r));
  if (S.volverAlResumen || S.i === N - 1) {
    // Antes del resumen se revisan TODAS las respuestas: un cambio en una (la duración, la cantidad) puede dejar mal
    // otra (el reparto por tipo). Se lleva al docente a la primera que no cuadra.
    const mal = L.PREGUNTAS.findIndex(p => L.erroresDe(p.id, S.r, S.archivos).length);
    if (mal >= 0) {
      irA(mal, { enfocar: false });
      mostrarErrores(L.erroresDe(L.PREGUNTAS[mal].id, S.r, S.archivos));
      return;
    }
    S.volverAlResumen = false;
    await pedirResumen();
    return;
  }
  irA(S.i + 1);
}

function contar(boton) {
  const input = $(boton.dataset.contar);
  const caja = boton.closest('.ia-contador');
  const min = Number(caja.dataset.min);
  const max = Number(caja.dataset.max);
  const n = Math.max(min, Math.min(max, (L.entero(input.value) ?? min) + Number(boton.dataset.delta)));
  input.value = String(n);
  input.dispatchEvent(new Event('input', { bubbles: true }));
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
  trabajando('Preparando el resumen', S.r.origen === 'tema' ? 'Estoy pensando la evaluación…' : 'Estoy leyendo tu material…');
  let final;
  try {
    final = await pedirConAvance('/api/asistente/resumen', { encargo: pedido }, alAvanzar);
  } catch (err) {
    if (err.name === 'AbortError') { irA(N - 1); return; }
    throw err;
  }
  if (final.type === 'error') {
    irA(N - 1, { enfocar: false });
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
  const r = S.r;
  const forma = res.detalles || r.forma;
  const c = L.cifrasDelResumen(S.filas, forma);
  const duracion = L.duracionDe(r);
  const tema = r.tema.trim();
  const formaDe = t => {
    const k = Object.keys(L.FORMA).find(x => L.FORMA[x].tipo === t);
    return k && forma[k] ? `${forma[k]} ${L.FORMA[k].unidad[forma[k] === 1 ? 0 : 1]} en cada pregunta` : '';
  };
  const filaTipo = ([t, n]) => {
    const d = COLOR_TIPO[t];
    return `<li class="ia-res-tipo">
      <span class="ia-punto" style="--c:${d.colorVar}"></span>
      <span class="ia-res-tipo-nombre">${esc_html(d.label)}${formaDe(t) ? ` <small>${esc_html(formaDe(t))}</small>` : ''}</span>
      <span class="ia-contador ia-contador-res" role="group" aria-label="${esc_html(d.label)}">
        <button type="button" class="ia-contador-btn" data-ia-ajustar="${t}" data-delta="-1" aria-label="Una pregunta menos de ${esc_html(d.label)}"><i data-lucide="minus"></i></button>
        <strong class="ia-res-n">${n}</strong>
        <button type="button" class="ia-contador-btn" data-ia-ajustar="${t}" data-delta="1" aria-label="Una pregunta más de ${esc_html(d.label)}"${c.total >= L.MAX_PREGUNTAS ? ' disabled' : ''}><i data-lucide="plus"></i></button>
      </span>
    </li>`;
  };
  const tramos = [['bajo', 'Recordar y comprender'], ['medio', 'Aplicar'], ['alto', 'Analizar y evaluar']];
  const notas = [...(res.cambios_de_tipo || []), ...(res.supuestos || [])];
  const noCabe = duracion && c.minutos > Math.max(duracion * 1.1, duracion + 5);
  const tiempo = duracion ? `unos ${c.minutos} minutos para contestar, de ${duracion}` : `unos ${c.minutos} minutos para contestar`;
  const breve = L.respuestasEnBreve(r, S.archivos);
  $('ia-resumen').innerHTML = `
    <h3 id="ia-resumen-frase" class="ia-resumen-frase" tabindex="-1">${esc_html(L.fraseDelResumen({ evaluacion: L.elegido(r.evaluacion, r.evaluacionOtro), total: c.total, tema }))}.</h3>
    <p class="ia-resumen-meta">Para ${esc_html(L.elegido(r.nivel, r.nivelOtro).toLowerCase())} · <span class="${noCabe ? 'ia-no-cabe' : ''}">${esc_html(tiempo)}</span>
      · se llamará «${esc_html(res.titulo)}»</p>
    ${res.advertencia ? `<div class="callout is-warning"><i data-lucide="alert-triangle" aria-hidden="true"></i><p>${esc_html(res.advertencia)}</p></div>` : ''}
    <div class="ia-barra-total" aria-hidden="true">${Object.entries(c.tipos).map(([t, n]) => `<span style="--p:${L.porcentaje(n, c.total)}%;--c:${COLOR_TIPO[t].colorVar}"></span>`).join('')}</div>
    <div class="ia-res-grid">
      <section aria-labelledby="ia-res-tipos"><h4 id="ia-res-tipos" class="ia-res-h">Por tipo</h4>
        <ul class="ia-res-tipos">${Object.entries(c.tipos).map(filaTipo).join('')}</ul></section>
      <section aria-labelledby="ia-res-exigencia"><h4 id="ia-res-exigencia" class="ia-res-h">Qué piden</h4>
        <div class="ia-tramos" aria-hidden="true">${tramos.map(([k]) => c.tramos[k] ? `<span class="ia-tramo-${k}" style="--p:${L.porcentaje(c.tramos[k], c.total)}%"></span>` : '').join('')}</div>
        <ul class="ia-tramos-leyenda">${tramos.map(([k, t]) => `<li><span class="ia-tramo-${k}" aria-hidden="true"></span>${t}<strong>${c.tramos[k]}</strong></li>`).join('')}</ul>
        <h4 class="ia-res-h">Temas</h4>
        <ul class="ia-temas">${c.temas.map(t => `<li>${esc_html(t.nombre)} <span>${t.preguntas}</span></li>`).join('')}</ul></section>
    </div>
    ${res.casos && res.casos.length ? `<section aria-labelledby="ia-res-casos"><h4 id="ia-res-casos" class="ia-res-h">Casos para varias preguntas</h4>
      <ul class="ia-notas">${res.casos.map(k => `<li><i data-lucide="text-quote" aria-hidden="true"></i><span>${esc_html(k.descripcion)} <small>(${k.preguntas} preguntas)</small></span></li>`).join('')}</ul></section>` : ''}
    ${notas.length ? `<ul class="ia-notas">${notas.map(n => `<li><i data-lucide="info" aria-hidden="true"></i><span>${esc_html(n)}</span></li>`).join('')}</ul>` : ''}
    <details class="ia-respuestas">
      <summary>Tus respuestas</summary>
      <dl>${breve.map(([id, etiqueta, valor]) => `<div><dt>${esc_html(etiqueta)}</dt><dd>${esc_html(valor)}</dd>
        <button type="button" class="btn btn-ghost btn-sm" data-cambiar="${id}" aria-label="Cambiar: ${esc_html(etiqueta)}">Cambiar</button></div>`).join('')}</dl>
    </details>
    <p class="ia-ayuda">Las preguntas llegan al final del editor para que las revises. Lo que no pude comprobar sale marcado como «Revisar», con el motivo.</p>
    <div class="ia-nav">
      <button type="button" id="ia-crear" class="btn btn-primary"><i data-lucide="sparkles" class="ico-16" aria-hidden="true"></i> Crear la evaluación</button>
    </div>`;
  mostrar('resumen');
  crearIconos($('ia-resumen'));
  if (enfocar) $('ia-resumen-frase').focus({ preventScroll: true });
}

function ajustar(boton) {
  S.filas = L.ajustarTipo(S.filas, boton.dataset.iaAjustar, Number(boton.dataset.delta));
  const tipo = boton.dataset.iaAjustar;
  const delta = boton.dataset.delta;
  const abiertas = $('ia-resumen').querySelector('.ia-respuestas')?.open;
  const y = $('ia-cuerpo').scrollTop;
  pintarResumen({ enfocar: false });
  if (abiertas) $('ia-resumen').querySelector('.ia-respuestas').open = true;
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
  trabajando('Creando tu evaluación', 'Estoy escribiendo las preguntas…', total);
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
  // Una evaluación escrita desde cero y sin nombre toma el que propuso Cato, y el tipo de actividad elegido.
  if (meta.desde_cero) {
    if (!String(meta.nombre || '').trim() && datos.filename) {
      meta.nombre = datos.filename;
      meta.filename = nombreDeExamen(datos.filename) || NOMBRE_SIN_TITULO;
    }
    if (!String(meta.actividad || '').trim()) meta.actividad = L.elegido(S.r.evaluacion, S.r.evaluacionOtro) || null;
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
  showToast(`Cato creó ${nuevas.length} ${nuevas.length === 1 ? 'pregunta' : 'preguntas'}${revisar ? `; ${revisar} para revisar` : ''}.`);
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
    if (e.target.getAttribute('aria-invalid') === 'true') e.target.removeAttribute('aria-invalid');
    leer();
    actualizar();
  });
  f.addEventListener('change', e => {
    if (e.target.name === 'cantidad') S.r.cantidad = e.target.value;      // elegir una cantidad deja de usar la sugerida
    leer();
    // «Elijo cuántas de cada tipo» empieza con la mezcla, no en cero.
    if (e.target.name === 'tipos' && e.target.value === 'personalizado' && !L.sumaCantidades(S.r.cantidades)) {
      const mezcla = L.repartoMezcla(L.totalDe(S.r) || 0, S.r.extras.includes('calculos'));
      L.TIPOS.forEach(([t]) => { S.r.cantidades[t] = mezcla[t] || 0; $(`ia-cant-${t}`).value = String(S.r.cantidades[t]); });
    }
    actualizar();
    // Elegir «Otro» lleva al campo para escribirlo.
    if (e.target.type === 'radio' && e.target.value === 'otro') $(`ia-${e.target.name}-otro`)?.focus();
    if (e.target.name === 'extras' && e.target.value === 'casos_reales' && e.target.checked) $('ia-contexto').focus();
  });
  $('ia-atras').addEventListener('click', () => {
    leer();
    if (S.volverAlResumen) { S.volverAlResumen = false; pintarResumen(); return; }
    irA(S.i - 1);
  });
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
    const mas = e.target.closest('[data-contar]');
    if (mas) { contar(mas); return; }
    const aj = e.target.closest('[data-ia-ajustar]');
    if (aj) { ajustar(aj); return; }
    const cambiar = e.target.closest('[data-cambiar]');
    if (cambiar) { S.volverAlResumen = true; irA(L.PREGUNTAS.findIndex(p => p.id === cambiar.dataset.cambiar)); return; }
    if (e.target.closest('#ia-crear')) { crear(); return; }
    if (e.target.closest('#ia-cancelar') && S.abort) S.abort.abort();
  });
  $('btn-ia-cerrar').addEventListener('click', cerrarCatedraIA);
}

// ── Cato junto al título ────────────────────────────────────────────────
// En esta pantalla habla Cato: el mismo robot 3D de la esquina se sienta junto al título (no un ícono aparte) y sigue
// abriendo su recorrido al hacer clic. Al cerrar, vuelve a su esquina.
let _casaDeCato = null;

function sentarCato() {
  const cato = $('asistente');
  if (!cato || cato.closest('#ia-cato')) return;
  _casaDeCato = { padre: cato.parentNode, siguiente: cato.nextSibling };
  cato.classList.add('asistente-anclado');
  $('ia-cato').append(cato);
  window.dispatchEvent(new Event('resize'));          // el lienzo 3D se ajusta a su nuevo tamaño
}

function devolverCato() {
  const cato = $('asistente');
  if (!cato || !_casaDeCato) return;
  cato.classList.remove('asistente-anclado');
  _casaDeCato.padre.insertBefore(cato, _casaDeCato.siguiente);
  _casaDeCato = null;
  window.dispatchEvent(new Event('resize'));
}

/** Abre Cato (desde la novena tarjeta del editor o «Agregar pregunta»). */
export function abrirCatedraIA() {
  const el = vista();
  if (!el || el.classList.contains('open')) return;
  armar();
  // La asignatura sale de la materia de la evaluación (si la tiene); el docente puede cambiarla.
  const asignatura = nombreDeMateria(estado.currentUploadMetadata?.materia_id);
  if (!S.r) S.r = L.respuestasIniciales({ asignatura });
  else if (!S.r.asignatura.trim() && asignatura) S.r.asignatura = asignatura;
  S.volverAlResumen = false;
  volcar();
  if (S.resumen) pintarResumen({ enfocar: false }); else irA(S.i || 0, { enfocar: false });
  const foco = S.resumen ? $('ia-resumen-frase') : $(`ia-q-${L.PREGUNTAS[S.i].id}`);
  sentarCato();
  abrirModal(el, { foco, onClose: () => { if (S.abort) S.abort.abort(); devolverCato(); } });
}

export function cerrarCatedraIA() {
  cerrarModal(vista());
}
