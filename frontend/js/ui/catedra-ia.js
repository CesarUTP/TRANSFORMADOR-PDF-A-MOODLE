/**
 * catedra-ia.js — la pantalla de Cato: una conversación de diez preguntas, UNA a la vez (lo que se pregunta
 * y en qué orden está en catedra-ia-logica.js), un resumen escrito como frase que el docente aprueba y la creación
 * con avance. Al terminar, las preguntas se suman al final del editor, que es donde se revisan.
 *
 * Si el editor ya tiene preguntas, Cato las AGREGA (modo «agregar», `L.esAgregar`): nueve preguntas (no pregunta qué
 * evaluación es), la duración es la de toda la evaluación, «¿Cuántas agrego?» y «Lo que le falta» como tipos. Se
 * decide al abrir, con lo que haya en el editor en ese momento.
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
import { crearAvance } from '../avance.js';
import * as AV from '../avance-logica.js';

const $ = id => document.getElementById(id);
const vista = () => $('vista-ia');
const preguntas = () => L.preguntasDe(S.r);          // cambian según el modo (crear o agregar)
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
function contador(id, nombre, etiqueta, valor, min, max, describe = '') {
  return `<span class="ia-contador" data-min="${min}" data-max="${max}">
      <button type="button" class="ia-contador-btn" data-contar="${id}" data-delta="-1" aria-label="${esc_html(etiqueta)}: uno menos"><i data-lucide="minus"></i></button>
      <input type="text" id="${id}" name="${nombre}" class="form-input" inputmode="numeric" maxlength="2" autocomplete="off" value="${valor}" aria-label="${esc_html(etiqueta)}"${describe ? ` aria-describedby="${describe}"` : ''}>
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

/**
 * «Cómo es cada pregunta»: un grupo por tipo (fieldset con su nombre), cada ajuste con su etiqueta escrita junto al
 * contador y, en selección múltiple, las respuestas correctas como segmentos con una nota que explica lo elegido.
 * Antes los contadores iban al borde derecho con la unidad detrás («− 1 + opciones de más») y las respuestas correctas
 * en un menú: había que cruzar la pantalla para saber qué número era qué, y las opciones no se veían.
 */
function grupoDeForma(t) {
  const ajustes = Object.entries(L.FORMA).filter(([, f]) => f.tipo === t).map(([k, f]) => `<div class="ia-forma-fila">
      <label for="ia-forma-${k}">${esc_html(f.etiqueta)}</label>
      ${contador(`ia-forma-${k}`, `forma-${k}`, f.etiqueta, f.inicial, f.min, f.max, f.nota ? `ia-forma-${k}-nota` : '')}
      ${f.nota ? `<p id="ia-forma-${k}-nota" class="ia-forma-nota">${esc_html(f.nota)}</p>` : ''}
    </div>`).join('');
  const correctas = t !== 'multichoice' ? '' : `<fieldset class="ia-forma-correctas">
      <legend>Respuestas correctas</legend>
      <div class="vpdf-segmentos ia-segmentos">
        ${L.MC_CORRECTAS.map(([v, texto]) => `<label><input type="radio" name="mc_correctas" value="${v}" aria-describedby="ia-mc-nota"><span>${esc_html(texto)}</span></label>`).join('')}
      </div>
      <div id="ia-mc-varias-caja" class="ia-forma-cuantas" hidden>
        ${contador('ia-mc-varias', 'mc_varias', 'Cuántas llevan varias correctas', L.MC_VARIAS_INICIAL, 1, L.MAX_PREGUNTAS, 'ia-mc-varias-texto')}
        <span id="ia-mc-varias-texto"></span>
      </div>
      <p id="ia-mc-nota" class="ia-forma-nota"></p>
    </fieldset>`;
  return `<fieldset class="ia-forma-tipo" data-forma-tipo="${t}">
      <legend><span class="ia-punto" style="--c:${COLOR_TIPO[t].colorVar}"></span>${esc_html(L.NOMBRE_TIPO[t])}</legend>
      ${ajustes}${correctas}
    </fieldset>`;
}

/**
 * «¿Algo más?»: una opción por fila, cada una con lo que cambia en la evaluación y, al marcarla, su campo justo
 * debajo (proximidad). Antes solo «Casos prácticos» y «Retroalimentación» decían algo, y solo los casos tenían campo:
 * el docente no sabía qué cambiaba al marcar «Código» ni podía decir el lenguaje.
 */
function extrasHtml() {
  return `<div class="ia-extras">${L.OPCIONES.extras.map(([valor, titulo, efecto]) => {
    const d = L.DETALLE_EXTRA[valor];
    const id = valor === 'casos_reales' ? 'ia-contexto' : `ia-extra-${valor}`;
    const nombre = valor === 'casos_reales' ? 'contextoCasos' : `extra-${valor}`;
    return `<div class="ia-extra">
        <label class="ia-fila"><input type="checkbox" name="extras" value="${valor}" aria-controls="${id}-caja">
          <span class="ia-fila-texto"><strong>${esc_html(titulo)}</strong><small>${esc_html(efecto)}</small></span></label>
        <div class="ia-extra-detalle" id="${id}-caja" hidden>
          <label class="field-label" for="${id}">${esc_html(d.etiqueta)} <span class="opcional">(opcional)</span></label>
          <input type="text" id="${id}" name="${nombre}" class="form-input" maxlength="200" autocomplete="off" placeholder="${esc_html(d.ejemplo)}" aria-describedby="${id}-ayuda">
          <p id="${id}-ayuda" class="ia-ayuda">${esc_html(d.ayuda)}</p>
        </div>
      </div>`;
  }).join('')}</div>`;
}

function formularioHtml() {
  const cantidades = L.TIPOS.map(([t, nombre]) => `<div class="ia-tipo-fila">
      <span class="ia-tipo-nombre"><span class="ia-punto" style="--c:${COLOR_TIPO[t].colorVar}"></span>${nombre}</span>
      ${contador(`ia-cant-${t}`, `cant-${t}`, nombre, 0, 0, L.MAX_PREGUNTAS)}
    </div>`).join('');
  const formas = [...new Set(Object.values(L.FORMA).map(f => f.tipo))].map(grupoDeForma).join('');

  return `<div class="ia-avance">
      <div class="ia-avance-barra">
        <label for="ia-avance" class="sr-only">Avance de las preguntas</label>
        <progress id="ia-avance" max="${L.PREGUNTAS.length}" value="1"></progress>
        <span id="ia-avance-texto" class="ia-avance-texto">1 de ${L.PREGUNTAS.length}</span>
      </div>
    </div>
  <form id="ia-form" class="ia-form" novalidate aria-labelledby="ia-tarea">
    <div id="ia-errores" class="callout is-warning ia-errores" role="alert" tabindex="-1" hidden></div>

    ${pregunta('origen', `<fieldset class="ia-grupo"><legend class="sr-only">De dónde salen las preguntas</legend>
        ${opciones('origen', L.OPCIONES.origen)}</fieldset>
      <p id="ia-origen-nota" class="ia-ayuda ia-origen-nota" hidden></p>
      <div class="ia-origen" data-origen="material">
        <div id="ia-zona" class="ia-zona">
          <i data-lucide="upload" aria-hidden="true"></i>
          <p><button type="button" id="ia-elegir" class="btn btn-ghost btn-sm" aria-describedby="ia-archivo-ayuda">Elegir archivos</button> o arrástralos aquí</p>
          <p id="ia-archivo-ayuda" class="ia-ayuda">PDF, Word (.docx), PowerPoint (.pptx) o TXT, hasta ${L.MAX_ARCHIVOS}. Se leen en tu equipo y no se guardan.</p>
          <input type="file" id="ia-archivo" multiple accept=".pdf,.docx,.pptx,.txt" hidden>
        </div>
        <ul id="ia-archivos" class="ia-archivos" aria-live="polite"></ul>
        <label id="ia-imagenes-caja" class="ia-fila ia-imagenes" hidden><input type="checkbox" id="ia-imagenes" name="leer_imagenes">
          <span class="ia-fila-texto"><strong>Leer también las imágenes y los diagramas</strong><small id="ia-imagenes-texto"></small></span></label>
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
        <label class="sr-only" for="ia-tema">Tema <span id="ia-tema-nota"></span></label>
        <input type="text" id="ia-tema" name="tema" class="form-input" maxlength="300" autocomplete="off" placeholder="Ej.: Unidad 2" aria-describedby="ia-tema-ayuda">
        <p id="ia-tema-ayuda" class="ia-ayuda"></p>
      </div>
      <div class="form-group ia-grupo">
        <label class="field-label" for="ia-asignatura">Asignatura <span class="opcional">(opcional)</span></label>
        <input type="text" id="ia-asignatura" name="asignatura" class="form-input" maxlength="120" autocomplete="off" aria-describedby="ia-asignatura-ayuda">
        <p id="ia-asignatura-ayuda" class="ia-ayuda">Para usar su vocabulario y sus ejemplos. No cambia dónde se guarda la evaluación.</p>
      </div>`)}

    ${pregunta('nivel', `<fieldset class="ia-grupo"><legend class="sr-only">Para quién es</legend>
        ${opciones('nivel', L.OPCIONES.nivel, { otro: { etiqueta: 'Para quién es la evaluación', ejemplo: 'Ej.: Técnico superior, segundo año' } })}</fieldset>`)}

    ${pregunta('duracion', `<fieldset class="ia-grupo"><legend class="sr-only">Cuánto dura</legend>
        ${opciones('duracion', L.OPCIONES.duracion, { pastillas: true, otro: { etiqueta: 'Minutos que dura', ejemplo: 'Ej.: 60', numero: true, unidad: 'minutos' } })}</fieldset>`,
      'Con la duración te sugiero cuántas preguntas caben.')}

    ${pregunta('tipos', `<fieldset class="ia-grupo"><legend class="sr-only">Cuántas preguntas y de qué tipos</legend>
        ${opciones('tipos', [L.OPCION_COMPLEMENTAR, ...L.OPCIONES.tipos])}</fieldset>
      <p id="ia-cuenta" class="ia-cuenta" role="status"></p>
      <div id="ia-material-corto" class="callout is-warning ia-material-corto" hidden>
        <i data-lucide="alert-triangle" aria-hidden="true"></i>
        <div><p id="ia-material-corto-texto"></p>
          <button type="button" id="ia-material-usar" class="btn btn-ghost btn-sm"></button></div>
      </div>
      <div id="ia-total-caja" class="ia-tabla">
        <div class="ia-tipo-fila">
          <span class="ia-tipo-nombre"><span><strong>Preguntas</strong><small id="ia-total-ayuda" class="ia-tipo-nota"></small></span></span>
          ${contador('ia-cantidad', 'cantidad', 'Número de preguntas', 20, 1, L.MAX_PREGUNTAS)}
        </div>
        <p id="ia-mezcla" class="ia-mezcla"></p>
      </div>
      <div id="ia-cantidades" class="ia-tabla" hidden>
        ${cantidades}
      </div>
      <details id="ia-formas" class="ia-tabla ia-formas">
        <summary><span class="ia-formas-texto"><span class="ia-tabla-titulo">Cómo es cada pregunta</span><small id="ia-formas-resumen"></small></span>
          <span class="ia-formas-accion" aria-hidden="true"></span></summary>
        ${formas}
      </details>`, 'Cada pareja de un emparejamiento y cada espacio de un completar cuentan como un ítem.')}

    ${pregunta('casos', `<fieldset class="ia-grupo"><legend class="sr-only">Si algunas preguntas comparten un caso</legend>
        ${opciones('casos', L.OPCIONES.casos)}</fieldset>`)}

    ${pregunta('exigencia', `<fieldset class="ia-grupo"><legend class="sr-only">Qué tan exigente</legend>
        ${opciones('exigencia', L.OPCIONES.exigencia, { otro: { etiqueta: 'Qué tan exigente la quieres', ejemplo: 'Ej.: que razonen con casos, no que memoricen' } })}</fieldset>`)}

    ${pregunta('extras', `<fieldset class="ia-grupo"><legend class="sr-only">Qué incluir</legend>
        ${extrasHtml()}</fieldset>
      <details class="ia-mas">
        <summary>Objetivos o indicaciones <span class="opcional">(opcional)</span></summary>
        <div class="form-group ia-grupo">
          <label class="field-label" for="ia-objetivos">Objetivos o competencias que debe medir</label>
          <textarea id="ia-objetivos" name="objetivos" class="form-input" rows="3" maxlength="3000" placeholder="Ej.: Aplicar los conceptos de la unidad a casos nuevos"></textarea>
        </div>
        <div class="form-group ia-grupo">
          <label class="field-label" for="ia-indicaciones">Otras indicaciones</label>
          <textarea id="ia-indicaciones" name="indicaciones" class="form-input" rows="3" maxlength="2000" placeholder="Ej.: Sin preguntas sobre el capítulo 3"></textarea>
        </div>
      </details>`, 'Todo es opcional. Cada opción dice qué cambia en tu evaluación; al marcarla, puedes darme un detalle.')}

    <div class="ia-nav">
      <button type="button" id="ia-atras" class="btn btn-ghost"><i data-lucide="arrow-left" class="ico-16" aria-hidden="true"></i> Atrás</button>
      <button type="submit" id="ia-siguiente" class="btn btn-primary"><span>Siguiente</span> <i data-lucide="arrow-right" class="ico-16" aria-hidden="true"></i></button>
    </div>
  </form>

  <section id="ia-resumen" class="ia-resumen" aria-labelledby="ia-resumen-titulo" hidden></section>

  <section id="ia-trabajando" class="ia-trabajando" aria-labelledby="ia-trabajando-titulo" hidden>
    <div class="avance">
      <div class="avance-icono" aria-hidden="true"><i data-lucide="loader-2"></i></div>
      <h3 id="ia-trabajando-titulo" class="ia-q avance-titulo" tabindex="-1"></h3>
      <p id="ia-estado" class="avance-estado" role="status"></p>
      <p id="ia-detalle" class="avance-detalle"></p>
      <div id="ia-progreso" class="avance-barra" role="progressbar" aria-label="Avance" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">
        <div id="ia-progreso-relleno" class="avance-relleno"></div>
      </div>
      <p id="ia-reloj" class="avance-reloj">
        <span><i data-lucide="clock" aria-hidden="true"></i> <span id="ia-transcurrido">0:00</span> transcurrido</span>
        <span class="avance-sep" aria-hidden="true">·</span>
        <span id="ia-restante" class="avance-restante"></span>
      </p>
      <button type="button" id="ia-cancelar" class="btn btn-ghost btn-sm avance-cancelar"><i data-lucide="x" class="ico-14" aria-hidden="true"></i> Cancelar</button>
    </div>
  </section>`;
}

// ── El formulario ↔ las respuestas ─────────────────────────────────────

const form = () => $('ia-form');
const RADIOS = ['origen', 'evaluacion', 'nivel', 'duracion', 'tipos', 'casos', 'exigencia'];
const TEXTOS = ['texto', 'evaluacionOtro', 'tema', 'asignatura', 'nivelOtro', 'duracionOtro', 'exigenciaOtro', 'contextoCasos', 'objetivos', 'indicaciones'];

/** Al agregar, la evaluación ya tiene su tipo de actividad: su grupo no se lee ni se escribe (está oculto). */
const radiosDelModo = () => (L.esAgregar(S.r) ? RADIOS.filter(n => n !== 'evaluacion') : RADIOS);

/** Pone en el formulario lo que dicen las respuestas (al abrir y al volver). */
function volcar() {
  const f = form();
  const r = S.r;
  for (const nombre of radiosDelModo()) {
    const conocido = [...f.querySelectorAll(`input[name="${nombre}"]`)].some(x => x.value === r[nombre]);
    f.querySelectorAll(`input[name="${nombre}"]`).forEach(x => { x.checked = x.value === (conocido ? r[nombre] : 'otro'); });
  }
  for (const nombre of TEXTOS) {
    const el = f.elements[nombre];
    if (el && !(el instanceof RadioNodeList)) el.value = r[nombre] || '';
  }
  $('ia-imagenes').checked = r.leerImagenes === true;
  f.querySelectorAll('input[name="extras"]').forEach(x => { x.checked = r.extras.includes(x.value); });
  L.OPCIONES.extras.forEach(([v]) => { if (v !== 'casos_reales') $(`ia-extra-${v}`).value = (r.detallesExtras || {})[v] || ''; });
  L.TIPOS.forEach(([t]) => { $(`ia-cant-${t}`).value = String(r.cantidades[t] || 0); });
  if (r.cantidad !== null) $('ia-cantidad').value = String(r.cantidad);
  Object.keys(L.FORMA).forEach(k => { $(`ia-forma-${k}`).value = String(r.forma[k]); });
  f.querySelectorAll('input[name="mc_correctas"]').forEach(x => { x.checked = x.value === (r.forma.mc_correctas || 'unica'); });
  $('ia-mc-varias').value = String(r.forma.mc_varias ?? L.MC_VARIAS_INICIAL);
  actualizar();
  pintarArchivos();
}

/** Lee el formulario a las respuestas. */
function leer() {
  const f = form();
  const r = S.r;
  for (const nombre of radiosDelModo()) r[nombre] = f.querySelector(`input[name="${nombre}"]:checked`)?.value ?? r[nombre];
  for (const nombre of TEXTOS) {
    const el = f.elements[nombre];
    if (el && !(el instanceof RadioNodeList)) r[nombre] = el.value;
  }
  r.leerImagenes = $('ia-imagenes').checked;
  r.extras = [...f.querySelectorAll('input[name="extras"]:checked')].map(x => x.value);
  r.detallesExtras = Object.fromEntries(L.OPCIONES.extras.filter(([v]) => v !== 'casos_reales').map(([v]) => [v, $(`ia-extra-${v}`).value]));
  L.TIPOS.forEach(([t]) => { r.cantidades[t] = L.entero($(`ia-cant-${t}`).value) ?? 0; });
  Object.keys(L.FORMA).forEach(k => { r.forma[k] = L.entero($(`ia-forma-${k}`).value) ?? r.forma[k]; });
  r.forma.mc_correctas = f.querySelector('input[name="mc_correctas"]:checked')?.value || 'unica';
  r.forma.mc_varias = L.entero($('ia-mc-varias').value);
}

/** Lo que depende de otras respuestas: el campo de cada «Otro», el material o el texto, la tabla de tipos… */
function actualizar() {
  const f = form();
  const r = S.r;
  for (const nombre of ['evaluacion', 'nivel', 'duracion', 'exigencia']) {
    const caja = $(`ia-${nombre}-otro-caja`);
    if (caja) caja.hidden = f.querySelector(`input[name="${nombre}"]:checked`)?.value !== 'otro';
  }
  f.querySelectorAll('.ia-origen').forEach(el => { el.hidden = el.dataset.origen !== r.origen; });
  const sinMaterial = r.origen === 'tema';
  $('ia-tema-nota').textContent = sinMaterial ? '' : '(opcional)';
  $('ia-tema').required = sinMaterial;
  $('ia-tema').placeholder = sinMaterial ? 'Ej.: El tema: sus subtemas, separados por comas' : 'Ej.: Unidad 2';
  $('ia-tema-ayuda').textContent = sinMaterial ? 'Sin material, el tema es lo único que tengo: escríbelo con sus subtemas.'
    : 'Si lo dejas vacío, uso todo tu material.';
  L.OPCIONES.extras.forEach(([v]) => { $(`${v === 'casos_reales' ? 'ia-contexto' : `ia-extra-${v}`}-caja`).hidden = !r.extras.includes(v); });

  // Al agregar: lo que ya tiene la evaluación se dice donde importa (material, duración, tipos).
  const agregar = L.esAgregar(r);
  const enLista = reparto => Object.entries(reparto).map(([t, n]) => `${n} de ${L.NOMBRE_TIPO[t].toLowerCase()}`).join(', ');
  $('ia-origen-nota').hidden = !agregar;
  $('ia-origen-nota').textContent = agregar
    ? 'Las preguntas que ya tiene tu evaluación no las uso como material: solo las leo para no repetirlas.' : '';
  const ayudaDuracion = $('ia-q-duracion-ayuda');
  if (ayudaDuracion) {
    ayudaDuracion.textContent = agregar
      ? `Cuento lo que ya tiene (unos ${L.minutosPrevios(r)} minutos) y, con el tiempo que queda, te sugiero cuántas agregar.`
      : 'Con la duración te sugiero cuántas preguntas caben.';
  }
  const complementar = f.querySelector('input[name="tipos"][value="complementar"]')?.closest('.ia-fila');
  if (complementar) complementar.hidden = !agregar;

  // ¿Cuántas y de qué tipos? Con «Elijo cuántas de cada tipo» el total es su suma; si no, el contador (que muestra la
  // sugerida mientras no se toque). Debajo, en vivo: preguntas, ítems y minutos.
  const personalizado = r.tipos === 'personalizado';
  const reparto = L.repartoDe(r);
  const duracion = L.duracionDe(r);
  $('ia-cantidades').hidden = !personalizado;
  $('ia-total-caja').hidden = personalizado;
  if (!personalizado && r.cantidad === null) $('ia-cantidad').value = String(L.totalDe(r) ?? '');
  $('ia-total-ayuda').textContent = textoSugerida(r, duracion);
  $('ia-mezcla').hidden = r.tipos === 'solo_mc';
  $('ia-mezcla').textContent = r.tipos === 'complementar' && agregar ? `Ya tiene ${enLista(r.previas)}. Le agrego ${enLista(reparto)}.`
    : `Reparto: ${enLista(reparto)}.`;
  const minutos = L.minutosDe(reparto, r.forma);
  const conPrevias = agregar ? L.minutosDe(L.sumarTipos(r.previas, reparto), r.forma) : minutos;
  const noCabe = duracion && conPrevias > Math.max(duracion * 1.1, duracion + 5);
  let tiempo = '';
  if (minutos && duracion) tiempo = agregar ? ` · unos ${minutos} minutos más (${conPrevias} de ${duracion})` : ` · unos ${minutos} minutos de ${duracion}`;
  else if (minutos) tiempo = ` · unos ${minutos} minutos`;
  $('ia-cuenta').textContent = Object.keys(reparto).length ? `${L.cuentaEnTexto(reparto, r.forma)}${tiempo}${noCabe ? '. No cabe en la duración.' : ''}` : '';
  $('ia-cuenta').classList.toggle('ia-no-cabe', Boolean(noCabe));
  const aplican = L.formasQueAplican(r);
  f.querySelectorAll('[data-forma-tipo]').forEach(el => { el.hidden = !aplican.some(k => L.FORMA[k].tipo === el.dataset.formaTipo); });
  $('ia-formas').hidden = !aplican.length;
  $('ia-formas-resumen').textContent = L.resumenDeForma(r);
  const corto = L.materialCorto(r, S.archivos);
  $('ia-material-corto').hidden = !corto;
  if (corto) {
    $('ia-material-corto-texto').textContent = `Tu material es corto para ${corto.total} preguntas (trae unas ${corto.palabras} palabras): tendré que completar con mi conocimiento. Con lo que trae caben unas ${corto.caben}.`;
    const usar = $('ia-material-usar');
    usar.hidden = personalizado;
    usar.textContent = `Usar ${corto.caben}`;
  }
  const nMc = reparto.multichoice || 0;
  $('ia-mc-varias-caja').hidden = r.forma.mc_correctas !== 'cuantas';
  $('ia-mc-varias-texto').textContent = L.textoCuantas(nMc);
  $('ia-mc-nota').textContent = L.notaCorrectas(r.forma, nMc);
  pintarArchivos();
}

/** La ayuda del contador: cuántas caben en la duración (al agregar, contando lo que ya tiene). */
function textoSugerida(r, duracion) {
  const sugerida = L.sugeridaDe(r);
  if (!sugerida) return 'Sin tiempo fijo: elige las que quieras.';
  if (!L.esAgregar(r)) return `Para ${duracion} minutos te sugiero ${sugerida}.`;
  const previos = L.minutosPrevios(r);
  return previos >= duracion ? `Lo que ya tiene toma unos ${previos} de los ${duracion} minutos: casi no queda tiempo.`
    : `Lo que ya tiene toma unos ${previos} de los ${duracion} minutos: te sugiero agregar ${sugerida}.`;
}

// ── Las preguntas, una a la vez ─────────────────────────────────────────

function mostrar(que) {
  // El saludo («Hola, soy Cato» y cómo funciona) solo en el primer paso: después sobra y empuja el contenido hacia
  // abajo (pedido del docente). Fuera de él, Cato vuelve a su esquina, desde donde sigue abriendo su recorrido.
  const bienvenida = que === 'pasos' && S.i === 0;
  vista().querySelector('.vm-cab').hidden = !bienvenida;
  if (bienvenida) sentarCato(); else devolverCato();
  form().hidden = que !== 'pasos';
  document.querySelector('.ia-avance').hidden = que !== 'pasos';
  $('ia-resumen').hidden = que !== 'resumen';
  $('ia-trabajando').hidden = que !== 'trabajando';
}

function irA(i, { enfocar = true } = {}) {
  const lista = preguntas();
  const n = lista.length;
  S.i = Math.max(0, Math.min(n - 1, i));
  const { id, titulo } = lista[S.i];
  mostrar('pasos');
  // Las preguntas que este modo no hace quedan ocultas (fuera del orden del tabulador y del árbol de accesibilidad).
  form().querySelectorAll('.ia-pregunta').forEach(s => { s.hidden = s.dataset.pregunta !== id; });
  $(`ia-q-${id}`).textContent = titulo;
  $('ia-atras').hidden = S.i === 0 && !S.volverAlResumen;
  $('ia-avance').max = n;
  $('ia-avance').value = S.i + 1;
  $('ia-avance-texto').textContent = `${S.i + 1} de ${n}`;
  $('ia-siguiente').querySelector('span').textContent = S.volverAlResumen ? 'Volver al resumen' : S.i === n - 1 ? 'Ver el resumen' : 'Siguiente';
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
  errores.forEach(e => e.campo && $(e.campo)?.closest('details')?.setAttribute('open', ''));
  const primero = !enfocarCaja && errores[0]?.campo && $(errores[0].campo);
  (primero && !primero.closest('[hidden]') ? primero : caja).focus();
}

async function alEnviar(e) {
  e.preventDefault();
  leer();
  const lista = preguntas();
  const errores = L.erroresDe(lista[S.i].id, S.r, S.archivos);
  if (errores.length) { mostrarErrores(errores); return; }
  // Al pasar «¿Cuántas preguntas y de qué tipos?» la cantidad queda fija: la forma de los tipos (20 espacios…) cambia los
  // con ellos la sugerida, y el total no debe moverse solo mientras el docente reparte por tipo.
  if (lista[S.i].id === 'tipos' && S.r.tipos !== 'personalizado' && S.r.cantidad === null) S.r.cantidad = String(L.totalDe(S.r));
  if (S.volverAlResumen || S.i === lista.length - 1) {
    // Antes del resumen se revisan TODAS las respuestas: un cambio en una (la duración, la cantidad) puede dejar mal
    // otra (el reparto por tipo). Se lleva al docente a la primera que no cuadra.
    const mal = lista.findIndex(p => L.erroresDe(p.id, S.r, S.archivos).length);
    if (mal >= 0) {
      irA(mal, { enfocar: false });
      mostrarErrores(L.erroresDe(lista[mal].id, S.r, S.archivos));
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
      <small>${a.estado === 'subiendo' ? 'Leyendo…' : a.estado === 'error' ? esc_html(a.error) : esc_html(L.textoDeArchivo(a.info))}${a.info?.aviso ? ` · ${esc_html(a.info.aviso)}` : ''}${notaDeImagenes(a)}</small></div>
    <button type="button" class="btn btn-icon btn-danger-text" data-ia-quitar="${a.clave}" aria-label="Quitar ${esc_html(a.nombre)}"><i data-lucide="x" class="ico-16" aria-hidden="true"></i></button>
  </li>`).join('');
  $('ia-zona').hidden = S.archivos.length >= L.MAX_ARCHIVOS;
  const imagenes = L.imagenesDelMaterial(S.archivos);
  $('ia-imagenes-caja').hidden = imagenes.n === 0;
  $('ia-imagenes-texto').textContent = imagenes.texto;
  crearIconos(lista);
}

/** Lo que se dice de las imágenes de un archivo: qué no se leyó o, con la casilla marcada, que sí. */
function notaDeImagenes(a) {
  if (a.estado !== 'listo' || !a.info) return '';
  const leo = S.r && S.r.leerImagenes === true && (Number(a.info.figuras) || 0) > 0;
  if (leo) return ` · leo ${a.info.figuras} ${a.info.figuras === 1 ? 'imagen' : 'imágenes'}`;
  return a.info.aviso_imagenes ? ` · ${esc_html(a.info.aviso_imagenes)}` : '';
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

// ── La espera: la MISMA pieza que la de convertir (avance.js), con lo que tardó Cato en este equipo ──

const CLAVE_TIEMPOS = 'conversor.tiempos-cato.v1';

function medidas() {
  try {
    const d = JSON.parse(localStorage.getItem(CLAVE_TIEMPOS));
    return d && typeof d === 'object' && !Array.isArray(d) ? d : {};
  } catch (_) { return {}; }
}

function guardarMedida(que, segundos, n = 0) {
  try { localStorage.setItem(CLAVE_TIEMPOS, JSON.stringify(AV.registrarMedida(medidas(), que, segundos, n))); } catch (_) { /* sin localStorage: no se aprende */ }
}

let avanceCato = null;
const barra = () => (avanceCato ||= crearAvance({
  relleno: 'ia-progreso-relleno', barra: 'ia-progreso', transcurrido: 'ia-transcurrido', restante: 'ia-restante', fila: 'ia-reloj',
}));
// Qué se espera ahora: 'resumen' o 'crear' (con cuántas preguntas).
let espera = { que: 'resumen', n: 0 };

function trabajando(titulo, estadoTexto, que, n = 0) {
  mostrar('trabajando');
  $('ia-trabajando-titulo').textContent = titulo;
  $('ia-estado').textContent = estadoTexto;
  espera = { que, n };
  const previsto = que === 'crear' ? AV.previstoCrear(medidas(), n) : AV.previstoResumen(medidas());
  barra().iniciar(previsto);
  if (que === 'crear') {
    const [desde, hasta] = AV.TRAMOS_CREAR.escribir;
    barra().tramo(desde, hasta, previsto * AV.TRAMOS_CREAR.parteEscribir);
    $('ia-detalle').textContent = `0 de ${n} ${n === 1 ? 'pregunta escrita' : 'preguntas escritas'}`;
  } else {
    barra().tramo(0, 95, previsto);
    $('ia-detalle').textContent = '';
  }
  crearIconos($('ia-trabajando'));
  $('ia-trabajando-titulo').focus({ preventScroll: true });
}

/** Termina la espera; con éxito guarda lo que tardó para estimar mejor la próxima vez. */
function finEspera(ok) {
  const segundos = barra().terminar(ok);
  if (ok) guardarMedida(espera.que, segundos, espera.n);
}

function alAvanzar(ev) {
  const b = barra();
  if (ev.type === 'stage') {
    if (ev.message) $('ia-estado').textContent = ev.message;
    if (ev.key === 'retry') {
      // Google saturado: el servidor espera y repite; el reloj lo cuenta.
      const espe = Number((/(\d+)\s*s/.exec(ev.message || '') || [])[1] || 10);
      b.previsto = Math.max(b.previsto, b.transcurrido + espe + 5);
    } else if (ev.key === 'review' && espera.que === 'crear') {
      // Ya están escritas: la revisión (comprobar, equilibrar, tildes…) llena el resto de la barra, sin llegar al final.
      const [desde, hasta] = AV.TRAMOS_CREAR.revisar;
      const falta = Math.max(b.previsto - b.transcurrido, 4);
      b.tramo(Math.max(b.posicion, desde), hasta, falta);
      const n = espera.escritas || espera.n;
      $('ia-detalle').textContent = `${n} ${n === 1 ? 'pregunta escrita' : 'preguntas escritas'} · revisándolas`;
    }
  }
  if (ev.type === 'progress' && Number.isInteger(ev.done) && espera.que === 'crear') {
    const total = ev.expected || espera.n;
    espera.escritas = ev.done;
    const [desde, hasta] = AV.TRAMOS_CREAR.escribir;
    b.fijar(desde + (hasta - desde) * Math.min(ev.done / Math.max(total, 1), 1));
    // Con un par de preguntas ya se conoce el ritmo REAL de esta corrida: se corrige lo que falta.
    if (ev.done >= 2) {
      const escribir = b.transcurrido / ev.done * total;
      b.previsto = Math.max(escribir / AV.TRAMOS_CREAR.parteEscribir, b.transcurrido + 2);
    }
    b.tramo(b.posicion, hasta, Math.max((b.previsto * AV.TRAMOS_CREAR.parteEscribir) - b.transcurrido, 1));
    $('ia-detalle').textContent = `${ev.done} de ${total} ${total === 1 ? 'pregunta escrita' : 'preguntas escritas'}`;
  }
}

/** Las preguntas que ya tiene el editor (sin imágenes), o [] si está vacío. */
function delEditor() {
  try {
    if (!document.querySelector('.editor-card')) return [];
    return collectEditorData({ conImagenes: false }).questions;
  } catch (_) { return []; }
}

function existentes() {
  return delEditor().map(q => q.data.stem || q.data.text || '');
}

// ── El resumen ──────────────────────────────────────────────────────────

async function pedirResumen() {
  if (!(await pedirClaveSiFalta('ayuda'))) return;
  const materiales = S.archivos.filter(a => a.estado === 'listo').map(a => a.info.id);
  const pedido = L.encargoDe(S.r, { materiales, existentes: existentes() });
  if (S.resumen && L.mismaPeticion(pedido, S.pedido)) { pintarResumen(); return; }
  trabajando('Preparando el resumen', S.r.origen === 'tema' ? 'Estoy pensando la evaluación…' : 'Estoy leyendo tu material…', 'resumen');
  let final;
  try {
    final = await pedirConAvance('/api/asistente/resumen', { encargo: pedido }, alAvanzar);
  } catch (err) {
    if (err.name === 'AbortError') { finEspera(false); irA(preguntas().length - 1); return; }
    final = falloInesperado(err);
  }
  finEspera(final.type === 'result');
  if (final.type === 'error') {
    irA(preguntas().length - 1, { enfocar: false });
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
  const forma = { ...r.forma, ...(res.detalles || {}) };
  const c = L.cifrasDelResumen(S.filas, forma, r.previas);
  const yaTiene = L.sumaCantidades(r.previas);
  const duracion = L.duracionDe(r);
  const filaTipo = ([t, n]) => {
    const d = COLOR_TIPO[t];
    const detalle = L.formaEnTexto(t, forma, n);
    return `<li class="ia-res-tipo">
      <span class="ia-punto" style="--c:${d.colorVar}"></span>
      <span class="ia-res-tipo-nombre">${esc_html(d.label)}${detalle ? ` <small>${esc_html(detalle)}</small>` : ''}</span>
      <span class="ia-contador ia-contador-res" role="group" aria-label="${esc_html(d.label)}">
        <button type="button" class="ia-contador-btn" data-ia-ajustar="${t}" data-delta="-1" aria-label="Una pregunta menos de ${esc_html(d.label)}"><i data-lucide="minus"></i></button>
        <strong class="ia-res-n">${n}</strong>
        <button type="button" class="ia-contador-btn" data-ia-ajustar="${t}" data-delta="1" aria-label="Una pregunta más de ${esc_html(d.label)}"${c.total >= L.MAX_PREGUNTAS ? ' disabled' : ''}><i data-lucide="plus"></i></button>
      </span>
    </li>`;
  };
  const tramos = [['bajo', 'Recordar y comprender'], ['medio', 'Aplicar'], ['alto', 'Analizar y evaluar']];
  const notas = [...(res.cambios_de_tipo || []), ...(res.supuestos || [])];
  // Al agregar, la duración es de toda la evaluación: cuenta lo que ya tiene (como asistente_ia.no_cabe).
  const noCabe = duracion && c.minutosTotal > Math.max(duracion * 1.1, duracion + 5);
  // El aviso de duración se dice SOLO aquí y se recalcula con cada − y + (el servidor ya no lo repite arriba).
  let tiempo = `Unos ${c.minutos} minutos`;
  let tiempoDetalle = 'Sin tiempo fijo.';
  if (yaTiene) {
    tiempo += ' más';
    tiempoDetalle = `Con lo que ya tiene, unos ${c.minutosTotal}${duracion ? ` de ${duracion}` : ''}.`;
  } else if (duracion) {
    tiempoDetalle = `La evaluación dura ${duracion}.`;
  }
  if (noCabe) tiempoDetalle += ' No cabe: quita preguntas con − o dale más tiempo.';
  // «21 preguntas · 30 ítems» (al agregar, «21 preguntas nuevas · 30 ítems»).
  const nuevas = c.total === 1 ? ' nueva' : ' nuevas';
  const cuenta = yaTiene ? L.cuentaEnTexto(c.tipos, forma).replace(/^(\d+ preguntas?)/, `$1${nuevas}`) : L.cuentaEnTexto(c.tipos, forma);
  const breve = L.respuestasEnBreve(r, S.archivos);
  // Lo que eligió el docente está en «Tus respuestas» (desplegable): arriba no se repite, solo lo que resulta.
  $('ia-resumen').innerHTML = `
    <header class="ia-res-cab">
      <h3 id="ia-resumen-titulo" class="ia-resumen-titulo" tabindex="-1">Resumen de tus decisiones</h3>
      <p class="ia-resumen-meta">${yaTiene ? `Las nuevas se suman a las ${yaTiene} ${yaTiene === 1 ? 'pregunta' : 'preguntas'} que ya tiene tu evaluación.`
    : `Se llamará «${esc_html(nombreDeExamen(res.titulo))}».`}</p>
    </header>
    ${res.advertencia ? `<div class="callout is-warning"><i data-lucide="alert-triangle" aria-hidden="true"></i><p>${esc_html(res.advertencia)}</p></div>` : ''}
    <div class="ia-res-grid">
      <section aria-labelledby="ia-res-tipos">
        <h4 id="ia-res-tipos" class="ia-res-h">Por tipo <span class="ia-res-total">${esc_html(cuenta)}</span></h4>
        <ul class="ia-res-tipos">${Object.entries(c.tipos).map(filaTipo).join('')}</ul>
      </section>
      <div class="ia-res-lado">
        <section aria-labelledby="ia-res-exigencia">
          <h4 id="ia-res-exigencia" class="ia-res-h">Qué piden</h4>
          <ul class="ia-res-filas">${tramos.map(([k, t]) => `<li><span>${t}</span><strong>${c.tramos[k]}</strong></li>`).join('')}</ul>
        </section>
        <section aria-labelledby="ia-res-tiempo">
          <h4 id="ia-res-tiempo" class="ia-res-h">Tiempo para contestar</h4>
          <p class="ia-res-tiempo${noCabe ? ' ia-no-cabe' : ''}"><strong>${esc_html(tiempo)}</strong><span>${esc_html(tiempoDetalle)}</span></p>
        </section>
      </div>
    </div>
    ${c.temas.length ? `<section aria-labelledby="ia-res-temas"><h4 id="ia-res-temas" class="ia-res-h">Temas</h4>
      <ul class="ia-temas">${c.temas.map(t => `<li>${esc_html(t.nombre)} <span>${t.preguntas}</span></li>`).join('')}</ul></section>` : ''}
    ${res.casos && res.casos.length ? `<section aria-labelledby="ia-res-casos"><h4 id="ia-res-casos" class="ia-res-h">Casos que comparten varias preguntas</h4>
      <ul class="ia-notas">${res.casos.map(k => `<li><i data-lucide="text-quote" aria-hidden="true"></i><span>${esc_html(k.descripcion)} <small>(${k.preguntas} preguntas)</small></span></li>`).join('')}</ul></section>` : ''}
    ${notas.length ? `<ul class="ia-notas">${notas.map(n => `<li><i data-lucide="info" aria-hidden="true"></i><span>${esc_html(n)}</span></li>`).join('')}</ul>` : ''}
    <details class="ia-respuestas">
      <summary>Tus respuestas</summary>
      <dl>${breve.map(([id, etiqueta, valor]) => `<div><dt>${esc_html(etiqueta)}</dt><dd>${esc_html(valor)}</dd>
        <button type="button" class="btn btn-ghost btn-sm" data-cambiar="${id}" aria-label="Cambiar: ${esc_html(etiqueta)}">Cambiar</button></div>`).join('')}</dl>
    </details>
    <p class="ia-ayuda">Las preguntas llegan al final del editor para que las revises. Lo que no pude comprobar sale marcado como «Revisar», con el motivo.</p>
    <div class="ia-nav">
      <button type="button" id="ia-res-atras" class="btn btn-ghost"><i data-lucide="arrow-left" class="ico-16" aria-hidden="true"></i> Atrás</button>
      <button type="button" id="ia-crear" class="btn btn-primary"><i data-lucide="sparkles" class="ico-16" aria-hidden="true"></i> ${yaTiene ? 'Agregar las preguntas' : 'Crear la evaluación'}</button>
    </div>`;
  // La cascada de entrada solo cuando el resumen llega (no al ajustar con − y +, que lo vuelve a dibujar).
  $('ia-resumen').classList.toggle('ia-llega', enfocar);
  mostrar('resumen');
  crearIconos($('ia-resumen'));
  if (enfocar) $('ia-resumen-titulo').focus({ preventScroll: true });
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
  trabajando(L.esAgregar(S.r) ? 'Agregando las preguntas nuevas' : 'Creando tu evaluación', 'Estoy escribiendo las preguntas…', 'crear', total);
  let final;
  try {
    final = await pedirConAvance('/api/asistente/crear', { encargo: S.pedido, resumen: { ...S.resumen, filas: S.filas } }, alAvanzar);
  } catch (err) {
    if (err.name === 'AbortError') { finEspera(false); pintarResumen(); return; }
    final = falloInesperado(err);
  }
  finEspera(final.type === 'result');
  if (final.type === 'error') {
    pintarResumen();
    showToast(detalleDeError(final.detail, friendlyHttpError(final.status)), 'error');
    return;
  }
  try {
    cargarEnEditor(final.data);
  } catch (err) {
    // Sin esto, la pantalla se quedaría en «Creando tu evaluación» y «Cancelar» ya no haría nada.
    console.error('Cato: no se pudieron cargar las preguntas en el editor', err);
    if (vista().classList.contains('open')) pintarResumen();
    showToast('No pude llevar las preguntas al editor. Vuelve a intentarlo.', 'error');
  }
}

/** Un error que no es de red ni del servidor: se trata como un pedido fallido (la pantalla no se queda esperando). */
function falloInesperado(err) {
  console.error('Cato: error inesperado', err);
  return { type: 'error', status: 0, detail: 'Algo falló de mi lado. Vuelve a intentarlo.' };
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
      meta.nombre = nombreDeExamen(datos.filename);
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
    if (e.target.id === 'ia-cantidad') S.r.cantidad = e.target.value;   // tocar el contador deja de usar la sugerida
    leer();
    actualizar();
  });
  f.addEventListener('change', e => {
    leer();
    // «Elijo cuántas de cada tipo» empieza con lo recomendado (la mezcla o, al agregar, lo que le falta), no en cero.
    if (e.target.name === 'tipos' && e.target.value === 'personalizado' && !L.sumaCantidades(S.r.cantidades)) {
      const mezcla = L.repartoDe({ ...S.r, tipos: L.esAgregar(S.r) ? 'complementar' : 'mezcla' });
      L.TIPOS.forEach(([t]) => { S.r.cantidades[t] = mezcla[t] || 0; $(`ia-cant-${t}`).value = String(S.r.cantidades[t]); });
    }
    actualizar();
    if (e.target.id === 'ia-imagenes') pintarArchivos();
    // Elegir «Otro» lleva al campo para escribirlo.
    if (e.target.type === 'radio' && e.target.value === 'otro') $(`ia-${e.target.name}-otro`)?.focus();
    // Marcar una opción de «¿Algo más?» lleva a su campo (para decir el contexto, el lenguaje…).
    if (e.target.name === 'extras' && e.target.checked) $(e.target.value === 'casos_reales' ? 'ia-contexto' : `ia-extra-${e.target.value}`)?.focus();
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
    if (cambiar) { S.volverAlResumen = true; irA(preguntas().findIndex(p => p.id === cambiar.dataset.cambiar)); return; }
    if (e.target.closest('#ia-crear')) { crear(); return; }
    if (e.target.closest('#ia-res-atras')) { S.volverAlResumen = false; irA(preguntas().length - 1); return; }
    if (e.target.closest('#ia-material-usar')) {
      const corto = L.materialCorto(S.r, S.archivos);
      if (corto) {
        S.r.cantidad = String(corto.caben);
        $('ia-cantidad').value = S.r.cantidad;
        actualizar();
        $('ia-cantidad').focus();
      }
      return;
    }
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

/** El título y la presentación dicen si Cato crea la evaluación o le agrega preguntas. */
function pintarCabecera() {
  const yaTiene = L.sumaCantidades(S.r.previas);
  // La barra dice la tarea, el título quién habla (Cato, sentado al lado) y el subtítulo cómo: nada se repite.
  $('ia-tarea').textContent = yaTiene ? 'Agregar preguntas' : 'Crear evaluación';
  $('ia-tarea-icono').innerHTML = `<i data-lucide="${yaTiene ? 'list-plus' : 'file-plus'}" class="ico-16"></i>`;
  crearIconos($('ia-tarea-icono'));
  $('ia-sub').textContent = yaTiene
    ? `Tu evaluación ya tiene ${yaTiene} ${yaTiene === 1 ? 'pregunta' : 'preguntas'}. Te pregunto unas cosas, una a la vez, y te muestro un resumen. Si te gusta, le agrego las nuevas al final del editor para que las revises.`
    : 'Te pregunto unas cosas, una a la vez, y te muestro un resumen. Si te gusta, armo la evaluación y la dejo en el editor para que la revises.';
}

/** Abre Cato (desde la novena tarjeta del editor o «Agregar pregunta»). */
export function abrirCatedraIA() {
  const el = vista();
  if (!el || el.classList.contains('open')) return;
  armar();
  // La asignatura sale de la materia de la evaluación (si la tiene); el docente puede cambiarla.
  const meta = estado.currentUploadMetadata || {};
  const asignatura = nombreDeMateria(meta.materia_id);
  // ¿Crear o agregar? Lo decide lo que tiene el editor ahora (el docente pudo agregar o borrar desde la última vez).
  const previas = L.contarPorTipo(delEditor());
  const actividad = meta.actividad || '';
  if (!S.r) S.r = L.respuestasIniciales({ asignatura, actividad, previas });
  else {
    if (!S.r.asignatura.trim() && asignatura) S.r.asignatura = asignatura;
    const antes = JSON.stringify(S.r.previas);
    if (L.adaptarAlModo(S.r, { previas, actividad })) S.i = 0;
    // Si el editor cambió (por ejemplo, Cato ya agregó una tanda), es otra vuelta: el resumen era para otra evaluación,
    // queda menos tiempo y la cantidad vuelve a la sugerida. Las demás respuestas se conservan.
    if (JSON.stringify(S.r.previas) !== antes) {
      S.resumen = null;
      S.i = 0;
      S.r.cantidad = null;
    }
  }
  pintarCabecera();
  S.volverAlResumen = false;
  volcar();
  if (S.resumen) pintarResumen({ enfocar: false }); else irA(S.i || 0, { enfocar: false });
  const foco = S.resumen ? $('ia-resumen-titulo') : $(`ia-q-${preguntas()[S.i].id}`);
  abrirModal(el, { foco, onClose: () => { if (S.abort) S.abort.abort(); devolverCato(); } });
}

export function cerrarCatedraIA() {
  cerrarModal(vista());
}
