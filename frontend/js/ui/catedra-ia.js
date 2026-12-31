/**
 * catedra-ia.js — la pantalla de Cato (3.30): cuatro pasos —Material, Temas, Cómo la quieres y la propuesta, una línea
 * por pregunta— y la creación con avance. Al terminar, las preguntas se suman al final del editor, donde se revisan.
 * Qué se pregunta, qué falta y qué se envía está en catedra-ia-logica.js (sin DOM y con pruebas).
 *
 * Lo que se elige es cerrado (radios, casillas, contadores): así el pedido a la IA siempre es coherente. Lo que hace
 * propia la evaluación va en «Tu toque»: el docente escribe una idea, Cato dice cómo la entendió y él la confirma.
 *
 * Si el editor ya tiene preguntas, Cato las AGREGA (`L.esAgregar`). «Como la última vez» repite lo que se eligió en la
 * misma materia y va directo a la propuesta (se guarda en este equipo; nunca el material).
 *
 * Se abre desde la tarjeta «Cato» del editor (data-accion="abrirCatedraIA"). El servidor: backend/cato_plan.py y
 * cato_crear.py. Formulario según Modern Web Guidance («forms»): <form>, fieldset y legend, la etiqueta al lado, los
 * pasos que no se ven con `hidden` (fuera del tabulador), errores al avanzar con el foco en el campo.
 */
import { CABECERA_TOKEN, TOKEN, apiFetch } from '../api.js';
import { guardarBorradorAhora } from '../borrador.js';
import { estado } from '../estado.js';
import { nombreDeMateria } from '../materias.js';
import { autoDistributePoints } from '../puntos.js';
import { subir } from '../subida.js';
import { crearIconos, detalleDeError, esc_html, friendlyHttpError } from '../util.js';
import { NOMBRE_SIN_TITULO, nombreDeExamen } from '../editor/nuevo-logica.js';
import { scrollToEditorCard } from '../editor/panel.js';
import { QUESTION_TYPE_DEFS, collectEditorData, iconoDeTipo, renderEditor, syncParseResultFromDOM } from '../editor/tarjetas.js';
import { pedirClaveSiFalta } from './clave.js';
import { abrirModal, cerrarModal } from './modales.js';
import { showToast } from './toast.js';
import * as L from './catedra-ia-logica.js';
import { cierre, crearAvance, decirEstado } from '../avance.js';
import * as AV from '../avance-logica.js';

const $ = id => document.getElementById(id);
const vista = () => $('vista-ia');
const COLOR_TIPO = Object.fromEntries(QUESTION_TYPE_DEFS.map(d => [d.key, d]));
const PASO = Object.fromEntries(L.PASOS.map((p, i) => [p.id, i]));

// El estado vive mientras la app está abierta: si el docente cierra y vuelve, sus respuestas siguen ahí.
// `lectura`/`pedido`: con qué se pidieron los temas y la propuesta (si no cambió, no se vuelve a pedir).
const S = { r: null, paso: 0, archivos: [], titulo: '', advertencia: '', lectura: null, lineas: null, avisos: [], pedido: null,
  abort: null, armado: false, materia: null, tocoRecursos: false };

// ── Plantillas ──────────────────────────────────────────────────────────

/** Una lista de opciones (radio o casilla) con la etiqueta y su explicación al lado. */
function filas(nombre, lista, tipo = 'radio') {
  return `<div class="ia-opciones">${lista.map(([valor, texto, ayuda]) => `<label class="ia-fila"><input type="${tipo}" name="${nombre}" value="${esc_html(valor)}">
      <span class="ia-fila-texto"><strong>${esc_html(texto)}</strong>${ayuda ? `<small>${esc_html(ayuda)}</small>` : ''}</span></label>`).join('')}</div>`;
}

/** Opciones cortas en una línea, con «Otro» y su campo (que sale solo al elegirlo). */
function pastillas(nombre, lista, otro) {
  return `<div class="ia-chips">${[...lista, ['otro', 'Otro']].map(([valor, texto]) => `<label class="ia-chip"><input type="radio" name="${nombre}" value="${esc_html(valor)}"${
    valor === 'otro' ? ` aria-controls="ia-${nombre}-otro-caja"` : ''}><span>${esc_html(texto)}</span></label>`).join('')}</div>
    <div class="ia-otro" id="ia-${nombre}-otro-caja" hidden>
      <label class="sr-only" for="ia-${nombre}-otro">${esc_html(otro.etiqueta)}</label>
      <input type="text" id="ia-${nombre}-otro" name="${nombre}Otro" class="form-input" autocomplete="off" maxlength="120" placeholder="${esc_html(otro.ejemplo)}">
    </div>`;
}

/** Dos a cuatro opciones excluyentes, a la vista (el mismo control de Exportar). */
function segmentos(nombre, lista, elegida, extra = '') {
  return `<div class="vpdf-segmentos ia-segmentos">${lista.map(([v, texto]) =>
    `<label><input type="radio" name="${esc_html(nombre)}" value="${v}"${v === elegida ? ' checked' : ''}${extra}><span>${esc_html(texto)}</span></label>`).join('')}</div>`;
}

/** Un contador «− n +» para un número entre min y max. */
function contador(id, nombre, etiqueta, valor, min, max, describe = '') {
  return `<span class="ia-contador" data-min="${min}" data-max="${max}">
      <button type="button" class="ia-contador-btn" data-contar="${id}" data-delta="-1" aria-label="${esc_html(etiqueta)}: uno menos"><i data-lucide="minus"></i></button>
      <input type="text" id="${id}" name="${nombre}" class="form-input" inputmode="numeric" maxlength="2" autocomplete="off" value="${valor}" aria-label="${esc_html(etiqueta)}"${describe ? ` aria-describedby="${describe}"` : ''}>
      <button type="button" class="ia-contador-btn" data-contar="${id}" data-delta="1" aria-label="${esc_html(etiqueta)}: uno más"><i data-lucide="plus"></i></button>
    </span>`;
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
  const correctas = t !== 'multichoice' ? '' : `<div class="ia-forma-correctas" role="radiogroup" aria-labelledby="ia-mc-titulo">
      <span id="ia-mc-titulo" class="ia-forma-correctas-titulo">Respuestas correctas</span>
      <div class="vpdf-segmentos ia-segmentos">
        ${L.MC_CORRECTAS.map(([v, texto]) => `<label><input type="radio" name="mc_correctas" value="${v}" aria-describedby="ia-mc-nota"><span>${esc_html(texto)}</span></label>`).join('')}
      </div>
      <div id="ia-mc-varias-caja" class="ia-forma-cuantas" hidden>
        ${contador('ia-mc-varias', 'mc_varias', 'Cuántas llevan varias correctas', L.MC_VARIAS_INICIAL, 1, L.MAX_PREGUNTAS, 'ia-mc-varias-texto')}
        <span id="ia-mc-varias-texto"></span>
      </div>
      <p id="ia-mc-nota" class="ia-forma-nota"></p>
    </div>`;
  return `<div class="ia-forma-tipo" role="group" aria-labelledby="ia-forma-titulo-${t}" data-forma-tipo="${t}">
      <span id="ia-forma-titulo-${t}" class="ia-forma-titulo"><span class="ia-punto" style="--c:${COLOR_TIPO[t].colorVar}"></span>${esc_html(L.NOMBRE_TIPO[t])}</span>
      ${ajustes}${correctas}
    </div>`;
}

function paso(id, contenido, ayuda = '') {
  const p = L.PASOS[PASO[id]];
  return `<section class="ia-pregunta" data-paso="${id}" aria-labelledby="ia-q-${id}" hidden>
      <div class="ia-q-cab"><h3 id="ia-q-${id}" class="ia-q" tabindex="-1">${esc_html(p.titulo)}</h3>
      ${ayuda ? `<p class="ia-q-ayuda" id="ia-q-${id}-ayuda">${ayuda}</p>` : ''}</div>
      ${contenido}
    </section>`;
}

/**
 * Una parte de un paso: su nombre y su control. Es un `div` con `role="group"` y NO un <fieldset>: el motor de la app en
 * macOS (WebKit) deja el <legend> fuera de la rejilla o la columna flexible, y su nombre quedaba pegado o descolocado.
 */
let _partes = 0;
function parte(titulo, contenido, { ayuda = '', id = '', clase = '' } = {}) {
  const nombre = `ia-parte-n${++_partes}`;
  return `<div class="ia-parte ${clase}"${id ? ` id="${id}"` : ''} role="group" aria-labelledby="${nombre}"><span id="${nombre}" class="ia-parte-titulo">${titulo}</span>${
    ayuda ? `<p class="ia-ayuda">${ayuda}</p>` : ''}${contenido}</div>`;
}

const pasoMaterial = () => paso('material', `
    ${parte('<span class="sr-only">De dónde salen las preguntas</span>', filas('origen', L.OPCIONES.origen), { clase: 'ia-parte-sin-titulo' })}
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
    <div class="ia-origen form-group" data-origen="tema" hidden>
      <label class="field-label" for="ia-tema">Tu tema</label>
      <input type="text" id="ia-tema" name="tema" class="form-input" maxlength="300" autocomplete="off" aria-describedby="ia-tema-ayuda">
      <p id="ia-tema-ayuda" class="ia-ayuda">Con sus subtemas si los tienes claros; si no, te los propongo en el paso siguiente.</p>
    </div>
    ${parte('Qué evaluación es', pastillas('evaluacion', L.OPCIONES.evaluacion, { etiqueta: 'Qué evaluación es', ejemplo: 'Ej.: Taller práctico' }), { id: 'ia-parte-evaluacion' })}
    ${parte('Para quién es', pastillas('nivel', L.OPCIONES.nivel, { etiqueta: 'Para quién es la evaluación', ejemplo: 'Ej.: Técnico superior, segundo año' }))}
    <div class="form-group ia-asignatura">
      <label class="field-label" for="ia-asignatura">Asignatura <span class="opcional">(opcional)</span></label>
      <input type="text" id="ia-asignatura" name="asignatura" class="form-input" maxlength="120" autocomplete="off" aria-describedby="ia-asignatura-ayuda">
      <p id="ia-asignatura-ayuda" class="ia-ayuda">Para usar su vocabulario. No cambia dónde se guarda la evaluación.</p>
    </div>
    <div id="ia-ultima" class="ia-ultima" hidden>
      <div><strong id="ia-ultima-titulo"></strong><p id="ia-ultima-texto" class="ia-ayuda"></p></div>
      <button type="button" id="ia-ultima-usar" class="btn btn-ghost" aria-describedby="ia-ultima-texto"><i data-lucide="history" class="ico-16" aria-hidden="true"></i> Como la última vez</button>
    </div>
    <p class="ia-privacidad">Con la clave gratuita de Gemini, Google puede usar lo que se envía para mejorar sus productos. Usa material tuyo o de uso permitido.</p>`);

const pasoTemas = () => paso('temas', `
    <div id="ia-temas-aviso" class="callout is-warning" hidden><i data-lucide="alert-triangle" aria-hidden="true"></i><p></p></div>
    <ul id="ia-temas" class="ia-temas-lista"></ul>
    <div class="ia-agregar">
      <label class="field-label" for="ia-tema-nuevo">¿Falta alguno?</label>
      <div class="ia-agregar-fila"><input type="text" id="ia-tema-nuevo" class="form-input" maxlength="80" autocomplete="off" placeholder="Escribe el tema">
        <button type="button" id="ia-tema-agregar" class="btn btn-ghost"><i data-lucide="plus" class="ico-16" aria-hidden="true"></i> Agregar tema</button></div>
    </div>`, 'Deja fuera lo que no viste en clase y dale más peso a lo que más te importa.');

const pasoComo = () => paso('como', `
    ${parte('<span id="ia-cuantas-titulo">Cuántas y de qué tipos</span>', `${filas('tipos', [L.OPCION_COMPLEMENTAR, ...L.OPCIONES.tipos])}
      <div id="ia-total-caja" class="ia-total">
        <label for="ia-cantidad">Preguntas</label>
        ${contador('ia-cantidad', 'cantidad', 'Número de preguntas', 20, 1, L.MAX_PREGUNTAS, 'ia-cuenta')}
      </div>
      <div id="ia-cantidades" class="ia-tabla" hidden>${L.TIPOS.map(([t, nombre]) => `<div class="ia-tipo-fila">
        <span class="ia-tipo-nombre"><span class="ia-punto" style="--c:${COLOR_TIPO[t].colorVar}"></span>${nombre}</span>
        ${contador(`ia-cant-${t}`, `cant-${t}`, nombre, 0, 0, L.MAX_PREGUNTAS)}</div>`).join('')}</div>
      <p id="ia-cuenta" class="ia-cuenta" role="status"></p>
      <p id="ia-mezcla" class="ia-mezcla"></p>
      <div id="ia-material-corto" class="callout is-warning ia-material-corto" hidden>
        <i data-lucide="alert-triangle" aria-hidden="true"></i>
        <div><p id="ia-material-corto-texto"></p><button type="button" id="ia-material-usar" class="btn btn-ghost btn-sm"></button></div>
      </div>`)}
    ${parte('Exigencia', `${segmentos('exigencia', L.OPCIONES.exigencia, '', ' aria-describedby="ia-exigencia-nota"')}<p id="ia-exigencia-nota" class="ia-ayuda"></p>`)}
    ${parte('Enfoque', filas('enfoque', L.OPCIONES.enfoque, 'checkbox'), { ayuda: 'Marca los que quieras. Sin marcar ninguno, van de todo un poco.' })}
    ${parte('Lo que se ve en las preguntas', `<div id="ia-recursos" class="ia-recursos">${L.RECURSOS.map(([k, nombre]) => `<div class="ia-recurso" role="radiogroup" aria-labelledby="ia-recurso-${k}" data-recurso="${k}">
        <span id="ia-recurso-${k}" class="ia-recurso-nombre">${nombre}</span>${segmentos(`recurso-${k}`, L.OPCIONES.cantidadRecurso, 'ninguna')}</div>`).join('')}</div>
      <p id="ia-recursos-nota" class="ia-ayuda">${L.NOTA_RECURSOS}</p>
      <p id="ia-recursos-faltan" class="ia-ayuda" hidden><span></span> <button type="button" id="ia-recursos-igual" class="ia-enlace">Ofrecerlos igual</button></p>`)}
    ${parte('Tu toque <span class="opcional">(opcional)</span>', `
      <ul id="ia-ideas" class="ia-ideas"></ul>
      <div class="ia-agregar" id="ia-idea-caja">
        <label class="field-label" for="ia-idea">Tu idea</label>
        <div class="ia-agregar-fila"><input type="text" id="ia-idea" class="form-input" maxlength="${L.LARGO_IDEA}" autocomplete="off" placeholder="Ej.: que en los problemas se vea la fórmula" aria-describedby="ia-idea-ayuda">
          <button type="button" id="ia-idea-agregar" class="btn btn-ghost"><i data-lucide="plus" class="ico-16" aria-hidden="true"></i> Agregar idea</button></div>
        <p id="ia-idea-ayuda" class="ia-ayuda">Una idea a la vez, hasta ${L.MAX_IDEAS}. Te digo cómo la entendí antes de usarla.</p>
      </div>`, { ayuda: '¿Cómo te gusta preguntar? Escríbelo con tus palabras y lo cumplo en cada pregunta que toque.' })}
    <details id="ia-formas" class="ia-tabla ia-formas">
      <summary><span class="ia-formas-texto"><span class="ia-tabla-titulo">Ajustar detalles</span><small id="ia-formas-resumen"></small></span>
        <span class="ia-formas-accion" aria-hidden="true"></span></summary>
      ${[...new Set(Object.values(L.FORMA).map(f => f.tipo))].map(grupoDeForma).join('')}
      <div class="ia-detalles">
        <label class="ia-casilla"><input type="checkbox" id="ia-casos"><span>Varias preguntas sobre un mismo caso<small>Una situación que se lee una vez y sirve para 2 o 3 preguntas seguidas.</small></span></label>
        <label class="ia-casilla"><input type="checkbox" id="ia-retro"><span>Escribir la retroalimentación<small>Explica cada respuesta; en Moodle se ve al revisar el intento.</small></span></label>
        <div class="ia-forma-fila ia-duracion"><label for="ia-duracion" id="ia-duracion-etiqueta">Duración en minutos</label>
          <input type="text" id="ia-duracion" name="duracion" class="form-input" inputmode="numeric" maxlength="3" autocomplete="off" aria-describedby="ia-duracion-nota">
          <p id="ia-duracion-nota" class="ia-forma-nota"></p></div>
        <div class="form-group"><label class="field-label" for="ia-objetivos">Objetivos o competencias que debe medir</label>
          <textarea id="ia-objetivos" name="objetivos" class="form-input" rows="3" maxlength="3000"></textarea></div>
      </div>
    </details>`);

function formularioHtml() {
  return `<nav class="ia-avance" aria-label="Pasos"><ol id="ia-avance" class="ia-pasos">${L.PASOS.map((p, i) => `<li>
      <button type="button" class="ia-paso" data-ir="${i}"><span class="ia-paso-n" aria-hidden="true">${i + 1}</span><span class="ia-paso-nombre">${esc_html(p.nombre)}</span></button></li>`).join('')}</ol></nav>
  <p id="ia-anuncio" class="sr-only" role="status"></p>
  <form id="ia-form" class="ia-form" novalidate aria-labelledby="ia-tarea">
    ${pasoMaterial()}
    ${pasoTemas()}
    ${pasoComo()}
    ${paso('propuesta', '<div id="ia-propuesta" class="ia-propuesta"></div>')}
    <div class="ia-nav">
      <div id="ia-errores" class="callout is-warning ia-errores" role="alert" tabindex="-1" hidden></div>
      <button type="button" id="ia-atras" class="btn btn-ghost"><i data-lucide="arrow-left" class="ico-16" aria-hidden="true"></i> Atrás</button>
      <button type="submit" id="ia-siguiente" class="btn btn-primary"><span></span> <i data-lucide="arrow-right" class="ico-16" aria-hidden="true"></i></button>
    </div>
  </form>

  <section id="ia-trabajando" class="ia-trabajando" aria-labelledby="ia-trabajando-titulo" hidden>
    <div id="ia-pieza" class="avance">
      <div class="avance-icono" aria-hidden="true"></div>
      <h3 id="ia-trabajando-titulo" class="ia-q avance-titulo" tabindex="-1"></h3>
      <p id="ia-estado" class="avance-estado" role="status"></p>
      <div id="ia-progreso" class="avance-barra" role="progressbar" aria-label="Avance" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"></div>
      <div class="avance-nombres" aria-hidden="true"></div>
      <p id="ia-reloj" class="avance-reloj">
        <span><span id="ia-transcurrido">0:00</span> transcurrido</span>
        <span id="ia-restante" class="avance-restante"></span>
      </p>
      <button type="button" id="ia-cancelar" class="btn btn-ghost btn-sm avance-cancelar"><i data-lucide="x" class="ico-14" aria-hidden="true"></i> Cancelar</button>
    </div>
  </section>`;
}

// ── El formulario ↔ las respuestas ─────────────────────────────────────

const form = () => $('ia-form');
const TEXTOS = ['texto', 'evaluacionOtro', 'tema', 'asignatura', 'nivelOtro', 'duracion', 'objetivos'];
const RADIOS = ['origen', 'evaluacion', 'nivel', 'tipos', 'exigencia'];
/** Al agregar, la evaluación ya tiene su tipo de actividad: su grupo no se lee ni se escribe (está oculto). */
const radiosDelModo = () => (L.esAgregar(S.r) ? RADIOS.filter(n => n !== 'evaluacion') : RADIOS);

/** Pone en el formulario lo que dicen las respuestas (al abrir y al repetir lo de la última vez). */
function volcar() {
  const f = form();
  const r = S.r;
  for (const nombre of radiosDelModo()) f.querySelectorAll(`input[name="${nombre}"]`).forEach(x => { x.checked = x.value === r[nombre]; });
  for (const nombre of TEXTOS) f.elements[nombre].value = r[nombre] || '';
  f.querySelectorAll('input[name="enfoque"]').forEach(x => { x.checked = r.enfoque.includes(x.value); });
  L.RECURSOS.forEach(([k]) => f.querySelectorAll(`input[name="recurso-${k}"]`).forEach(x => { x.checked = x.value === r.recursos[k]; }));
  $('ia-imagenes').checked = r.leerImagenes === true;
  $('ia-retro').checked = r.retroalimentacion;
  L.TIPOS.forEach(([t]) => { $(`ia-cant-${t}`).value = String(r.cantidades[t] || 0); });
  if (r.cantidad !== null) $('ia-cantidad').value = String(r.cantidad);
  Object.keys(L.FORMA).forEach(k => { $(`ia-forma-${k}`).value = String(r.forma[k]); });
  f.querySelectorAll('input[name="mc_correctas"]').forEach(x => { x.checked = x.value === (r.forma.mc_correctas || 'unica'); });
  $('ia-mc-varias').value = String(r.forma.mc_varias ?? L.MC_VARIAS_INICIAL);
  pintarTemas();
  pintarIdeas();
  actualizar();
}

/** Lee el formulario a las respuestas (los temas y las ideas se guardan al tocarlos). */
function leer() {
  const f = form();
  const r = S.r;
  for (const nombre of radiosDelModo()) r[nombre] = f.querySelector(`input[name="${nombre}"]:checked`)?.value ?? r[nombre];
  for (const nombre of TEXTOS) r[nombre] = f.elements[nombre].value;
  r.enfoque = [...f.querySelectorAll('input[name="enfoque"]:checked')].map(x => x.value);
  L.RECURSOS.forEach(([k]) => { r.recursos[k] = f.querySelector(`input[name="recurso-${k}"]:checked`)?.value || 'ninguna'; });
  r.leerImagenes = $('ia-imagenes').checked;
  r.retroalimentacion = $('ia-retro').checked;
  L.TIPOS.forEach(([t]) => { r.cantidades[t] = L.entero($(`ia-cant-${t}`).value) ?? 0; });
  Object.keys(L.FORMA).forEach(k => { r.forma[k] = L.entero($(`ia-forma-${k}`).value) ?? NaN; });
  r.forma.mc_correctas = f.querySelector('input[name="mc_correctas"]:checked')?.value || 'unica';
  r.forma.mc_varias = L.entero($('ia-mc-varias').value);
}

const enTipos = reparto => L.enLista(Object.entries(reparto).map(([t, n]) => `${n} de ${L.NOMBRE_TIPO[t].toLowerCase()}`));

/** Lo que depende de otras respuestas: el campo de «Otro», el material o el texto, la cuenta en vivo, los recursos… */
function actualizar() {
  const f = form();
  const r = S.r;
  const agregar = L.esAgregar(r);
  // Paso 1
  for (const nombre of ['evaluacion', 'nivel']) $(`ia-${nombre}-otro-caja`).hidden = f.querySelector(`input[name="${nombre}"]:checked`)?.value !== 'otro';
  $('ia-parte-evaluacion').hidden = agregar;
  f.querySelectorAll('.ia-origen').forEach(el => { el.hidden = el.dataset.origen !== r.origen; });
  $('ia-origen-nota').hidden = !agregar;
  $('ia-origen-nota').textContent = agregar ? 'Las preguntas que ya tiene tu evaluación no las uso como material: solo las leo para no repetirlas.' : '';
  pintarArchivos();
  pintarUltima();

  // Paso 3: cuántas y de qué tipos, con la cuenta en vivo.
  f.querySelector('input[name="tipos"][value="complementar"]').closest('.ia-fila').hidden = !agregar;
  $('ia-cuantas-titulo').textContent = agregar ? 'Cuántas agrego y de qué tipos' : 'Cuántas y de qué tipos';
  const personalizado = r.tipos === 'personalizado';
  const reparto = L.repartoDe(r);
  const duracion = L.duracionDe(r);
  $('ia-cantidades').hidden = !personalizado;
  $('ia-total-caja').hidden = personalizado;
  if (!personalizado && r.cantidad === null) $('ia-cantidad').value = String(L.totalDe(r) ?? '');
  $('ia-mezcla').hidden = personalizado || r.tipos === 'solo_mc' || !L.sumaCantidades(reparto);
  $('ia-mezcla').textContent = r.tipos === 'complementar' && agregar ? `Ya tiene ${enTipos(r.previas)}. Le agrego ${enTipos(reparto)}.` : `Reparto: ${enTipos(reparto)}.`;
  const minutos = L.minutosDe(reparto, r.forma);
  const conPrevias = agregar ? L.minutosDe(L.sumarTipos(r.previas, reparto), r.forma) : minutos;
  const noCabe = L.noCabe(conPrevias, duracion);
  let tiempo = minutos ? ` · unos ${minutos} minutos` : '';
  if (minutos && duracion) tiempo = agregar ? ` · unos ${minutos} minutos más (${conPrevias} de ${duracion})` : ` · unos ${minutos} de ${duracion} minutos`;
  $('ia-cuenta').textContent = Object.keys(reparto).length ? `${L.cuentaEnTexto(reparto, r.forma)}${tiempo}${noCabe ? '. No cabe en la duración.' : ''}` : '';
  $('ia-cuenta').classList.toggle('ia-no-cabe', noCabe);
  const corto = L.materialCorto(r, S.archivos);
  $('ia-material-corto').hidden = !corto;
  if (corto) {
    $('ia-material-corto-texto').textContent = `Tu material es corto para ${corto.total} preguntas (trae unas ${corto.palabras} palabras): tendré que completar con mi conocimiento. Con lo que trae caben unas ${corto.caben}.`;
    $('ia-material-usar').hidden = personalizado;
    $('ia-material-usar').textContent = `Usar ${corto.caben}`;
  }
  $('ia-exigencia-nota').textContent = L.OPCIONES.exigencia.find(([v]) => v === r.exigencia)?.[2] || '';
  // Solo los recursos que los temas elegidos admiten; los demás, en una línea y se pueden pedir igual.
  const ofrecidos = L.recursosOfrecidos(r);
  f.querySelectorAll('[data-recurso]').forEach(el => { el.hidden = !ofrecidos.includes(el.dataset.recurso); });
  const faltan = L.RECURSOS.filter(([k]) => !ofrecidos.includes(k)).map(([, , t]) => t);
  $('ia-recursos-nota').hidden = !ofrecidos.length;
  $('ia-recursos-faltan').hidden = !faltan.length;
  $('ia-recursos-faltan').querySelector('span').textContent = `No vi ${faltan.length > 1 ? `${faltan.slice(0, -1).join(', ')} ni ${faltan.at(-1)}` : faltan.join('')} en tus temas.`;
  f.querySelectorAll('.ia-idea-alcance').forEach(el => pintarAlcance(el));
  // Los detalles, plegados con su resumen.
  const aplican = L.formasQueAplican(r);
  f.querySelectorAll('[data-forma-tipo]').forEach(el => { el.hidden = !aplican.some(k => L.FORMA[k].tipo === el.dataset.formaTipo); });
  $('ia-casos').checked = L.comparteCasos(r);
  $('ia-formas-resumen').textContent = [L.resumenDeForma(r), L.comparteCasos(r) && 'preguntas con un caso en común', r.retroalimentacion && 'con retroalimentación',
    duracion && `${duracion} minutos`, r.objetivos.trim() && 'con tus objetivos'].filter(Boolean).join(' · ') || 'Duración, retroalimentación y objetivos';
  $('ia-duracion-etiqueta').textContent = agregar ? 'Duración de toda la evaluación, en minutos' : 'Duración en minutos';
  const sugerida = duracion ? L.sugeridaDe(r) : null;
  $('ia-duracion-nota').textContent = !duracion ? 'Vacía, sin tiempo fijo.'
    : agregar ? `Lo que ya tiene toma unos ${L.minutosPrevios(r)}: caben unas ${sugerida} más.` : `En ${duracion} minutos caben unas ${sugerida}.`;
  const nMc = reparto.multichoice || 0;
  $('ia-mc-varias-caja').hidden = r.forma.mc_correctas !== 'cuantas';
  $('ia-mc-varias-texto').textContent = L.textoCuantas(nMc);
  $('ia-mc-nota').textContent = L.notaCorrectas(r.forma, nMc);
}

// ── Los pasos ───────────────────────────────────────────────────────────

function mostrar(que) {
  // El saludo («Hola, soy Cato») solo en el primer paso: después sobra y empuja el contenido hacia abajo (pedido del
  // docente). Fuera de él, Cato vuelve a su esquina, desde donde sigue abriendo su recorrido.
  const bienvenida = que === 'pasos' && S.paso === 0;
  vista().querySelector('.vm-cab').hidden = !bienvenida;
  if (bienvenida) sentarCato(); else devolverCato();
  form().hidden = que !== 'pasos';
  document.querySelector('.ia-avance').hidden = que !== 'pasos';
  $('ia-trabajando').hidden = que !== 'trabajando';
}

/** El texto del botón que avanza: dice lo que va a pasar. */
function textoDelBoton() {
  if (S.paso === PASO.material) return S.r.origen === 'tema' ? 'Proponer los temas' : S.r.origen === 'texto' ? 'Leer mi texto' : 'Leer mi material';
  if (S.paso === PASO.temas) return 'Siguiente';
  if (S.paso === PASO.como) return 'Ver la propuesta';
  return L.esAgregar(S.r) ? 'Agregar las preguntas' : 'Crear la evaluación';
}

function pintarBoton() {
  const boton = $('ia-siguiente');
  boton.querySelector('span').textContent = textoDelBoton();
  // Solo en la propuesta puede no haber nada que crear (sin preguntas, o con una que Cato está pensando). En los demás
  // pasos siempre avanza: si no, al volver atrás quedaba apagado y no se podía pedir otra propuesta.
  boton.disabled = S.paso === PASO.propuesta && (!(S.lineas || []).length || S.lineas.some(ln => ln.ocupada));
}

function irA(i, { enfocar = true } = {}) {
  S.paso = Math.max(0, Math.min(L.PASOS.length - 1, i));
  const { id } = L.PASOS[S.paso];
  mostrar('pasos');
  // Los pasos que no se ven quedan fuera del tabulador y del árbol de accesibilidad.
  form().querySelectorAll('.ia-pregunta').forEach(s => { s.hidden = s.dataset.paso !== id; });
  form().classList.toggle('es-propuesta', id === 'propuesta');
  $('ia-atras').hidden = S.paso === 0;
  document.querySelectorAll('.ia-paso').forEach((b, k) => {
    b.disabled = k >= S.paso;                          // con clic se vuelve; para avanzar está el botón
    b.classList.toggle('es-hecho', k < S.paso);
    if (k === S.paso) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current');
  });
  pintarBoton();
  limpiarErrores();
  actualizar();
  if (id === 'propuesta') pintarPropuesta();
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

/** Lleva al primer paso con algo mal (de los que ya se llenaron) y lo dice. Devuelve true si había algo. */
function hayErrores(hasta) {
  for (let i = 0; i <= hasta; i += 1) {
    const errores = L.erroresDe(L.PASOS[i].id, S.r, S.archivos);
    if (errores.length) {
      if (i !== S.paso) irA(i, { enfocar: false });
      mostrarErrores(errores);
      return true;
    }
  }
  return false;
}

async function alEnviar(e) {
  e.preventDefault();
  if (S.paso === PASO.propuesta) { await crear(); return; }
  leer();
  limpiarErrores();
  if (hayErrores(S.paso)) return;
  if (S.paso === PASO.material) { if (await pedirTemas()) irA(PASO.temas); return; }
  if (S.paso === PASO.temas) {
    // Un tema escrito y sin «Agregar» se agrega: quien lo escribió lo quiere en la evaluación.
    if ($('ia-tema-nuevo').value.trim() && !agregarTema()) return;
    irA(PASO.como);
    return;
  }
  if ($('ia-idea').value.trim() && !$('ia-idea-caja').hidden) {
    mostrarErrores([{ campo: 'ia-idea', mensaje: 'Tu idea está escrita pero sin agregar. Haz clic en «Agregar idea» para que la lea, o borra el texto.' }]);
    return;
  }
  if (await pedirPropuesta()) irA(PASO.propuesta);
}

/** «Como la última vez»: lee el material, repite lo elegido en esta materia y va directo a la propuesta. */
async function comoLaUltimaVez() {
  leer();
  limpiarErrores();
  if (hayErrores(PASO.material)) return;
  // Lo de este paso es de esta evaluación: se queda como está. Lo demás, como la última vez.
  const { evaluacion, evaluacionOtro, nivel, nivelOtro, leerImagenes } = S.r;
  L.aplicarRecordado(S.r, almacen()[S.materia]);
  Object.assign(S.r, { evaluacion, evaluacionOtro, nivel, nivelOtro, leerImagenes });
  if (!(await pedirTemas())) { volcar(); return; }
  volcar();
  if (hayErrores(PASO.como)) return;
  if (await pedirPropuesta()) irA(PASO.propuesta); else if (S.paso === PASO.material) irA(PASO.como);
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
    pintarArchivos();
  }));
}

// ── Los temas ───────────────────────────────────────────────────────────

function pintarTemas() {
  const lista = $('ia-temas');
  lista.innerHTML = S.r.temas.map((t, i) => {
    const detalle = [t.idea, t.trae === null ? 'Lo agregaste tú.' : L.loQueTrae(t) && `${L.loQueTrae(t)}.`].filter(Boolean).join(' ');
    return `<li class="ia-tema es-${t.peso}"><div class="ia-tema-fila" role="radiogroup" aria-labelledby="ia-tema-n${i}">
      <span id="ia-tema-n${i}" class="ia-tema-nombre">${esc_html(t.nombre)}</span>
      ${detalle ? `<p class="ia-ayuda">${esc_html(detalle)}</p>` : ''}
      <div class="ia-tema-peso">${segmentos(`peso-${i}`, L.OPCIONES.peso, t.peso, ` data-tema="${i}"`)}
        ${t.trae === null ? `<button type="button" class="btn btn-icon btn-danger-text" data-tema-quitar="${i}" aria-label="Quitar el tema ${esc_html(t.nombre)}"><i data-lucide="x" class="ico-16" aria-hidden="true"></i></button>` : ''}</div>
    </div></li>`;
  }).join('');
  const aviso = $('ia-temas-aviso');
  aviso.hidden = !S.advertencia;
  aviso.querySelector('p').textContent = S.advertencia;
  crearIconos(lista);
}

function agregarTema() {
  const campo = $('ia-tema-nuevo');
  const { temas, error } = L.agregarTema(S.r.temas, campo.value);
  if (error) { mostrarErrores([{ campo: 'ia-tema-nuevo', mensaje: error }]); return false; }
  limpiarErrores();
  S.r.temas = temas;
  campo.value = '';
  pintarTemas();
  actualizar();
  anunciar(`Agregué el tema ${temas.at(-1).nombre}.`);
  campo.focus();
  return true;
}

function anunciar(texto) { $('ia-anuncio').textContent = texto; }

// ── Los pedidos a Cato ──────────────────────────────────────────────────

const encargo = () => L.encargoDe(S.r, { materiales: S.archivos.filter(a => a.estado === 'listo').map(a => a.info.id), existentes: existentes() });

// La lista que trae cada respuesta.
const LISTA_DE = { temas: 'temas', propuesta: 'lineas', crear: 'questions' };

const abierta = () => vista().classList.contains('open');

/** Pide algo con avance. Devuelve los datos, o null (se canceló o falló: queda dicho en el paso donde estaba). */
async function esperar(url, cuerpo, que, titulo, estadoTexto, n = 0) {
  if (!abierta()) return null;                       // la cerró mientras se comprobaba la clave: no se pide nada
  const volverA = S.paso;
  trabajando(titulo, estadoTexto, que, n);
  let final;
  try {
    final = await pedirConAvance(url, cuerpo, alAvanzar);
  } catch (err) {
    if (err.name === 'AbortError') {
      finEspera(false);
      // Al cerrar la pantalla también se cancela: ahí no se vuelve al paso (el robot se quedaría dentro de una pantalla cerrada).
      if (abierta()) irA(volverA);
      return null;
    }
    final = falloInesperado(err);
  }
  // Una respuesta sin su lista no sirve: sin esto, la pantalla se quedaría esperando.
  if (final.type === 'result' && !(Array.isArray(final.data?.[LISTA_DE[que]]) && (que !== 'crear' || final.data.questions.length))) final = falloInesperado(new Error(`respuesta sin ${LISTA_DE[que]}`));
  finEspera(final.type === 'result');
  if (final.type !== 'error') {
    // Medio segundo para que se vea el cierre de la barra. Si en ese rato se cancela o se cierra, vale como cancelar.
    const pausa = new AbortController();
    S.abort = pausa;
    await cierre();
    if (S.abort === pausa) S.abort = null;
    if (!pausa.signal.aborted) return final.data;
    if (abierta()) irA(volverA);
    return null;
  }
  irA(volverA, { enfocar: false });
  mostrarErrores([{ campo: '', mensaje: detalleDeError(final.detail, friendlyHttpError(final.status)) }], { enfocarCaja: true });
  return null;
}

/** Lee el material (o piensa el tema) y trae los temas. Si nada de eso cambió, valen los que ya están. */
async function pedirTemas() {
  const pedido = encargo();
  const lectura = L.pedidoDeLectura(pedido);
  if (S.r.temas.length && L.mismaPeticion(lectura, S.lectura)) return true;
  if (!(await pedirClaveSiFalta('ayuda'))) return false;
  const datos = await esperar('/api/asistente/temas', { encargo: { ...pedido, temas: [] } }, 'temas',
    S.r.origen === 'tema' ? 'Pensando los temas' : 'Leyendo tu material', S.r.origen === 'tema' ? 'Estoy pensando en el tema…' : 'Estoy leyendo tu material…');
  if (!datos) return false;
  S.lectura = lectura;
  S.titulo = datos.titulo || '';
  S.advertencia = datos.advertencia || '';
  S.r.temas = L.conTemas(S.r.temas, datos.temas);
  pintarTemas();
  return true;
}

async function pedirPropuesta() {
  const pedido = encargo();
  if (S.lineas && S.lineas.length && L.mismaPeticion(pedido, S.pedido)) return true;
  if (!(await pedirClaveSiFalta('ayuda'))) return false;
  const datos = await esperar('/api/asistente/propuesta', { encargo: pedido }, 'propuesta', 'Preparando la propuesta', 'Estoy pensando qué preguntar…');
  if (!datos) return false;
  S.pedido = pedido;
  S.lineas = L.conClaves(datos.lineas);
  S.avisos = [...(datos.avisos || []), ...L.ideasSinUso(S.r).map(i => `Tu idea «${L.recorte(i.texto, 80)}» no la usé: esta vez no hay preguntas así.`)];
  return true;
}

// ── «Tu toque» ──────────────────────────────────────────────────────────

let _nIdea = 0;
const MOTIVO = { choca: 'No la puedo cumplir con lo que ya elegiste.', decision: 'Eso se elige más arriba, en su control.', no_se_puede: 'Eso no lo puedo hacer.', ajena: 'Eso no trata de cómo son las preguntas.' };

function ideaHtml(i) {
  const quitar = `<button type="button" class="btn btn-icon btn-danger-text" data-idea-quitar="${i.clave}" aria-label="Quitar la idea: ${esc_html(L.recorte(i.texto, 60))}"><i data-lucide="x" class="ico-16" aria-hidden="true"></i></button>`;
  let cuerpo;
  if (i.estado === 'pensando') cuerpo = '<p class="ia-ayuda ia-idea-leyendo"><i data-lucide="loader-2" class="ico-14" aria-hidden="true"></i> La estoy leyendo…</p>';
  else if (i.estado === 'error') cuerpo = `<p class="ia-ayuda">${esc_html(i.mensaje)}</p><button type="button" class="btn btn-ghost btn-sm" data-idea-reintentar="${i.clave}">Volver a intentarlo</button>`;
  else if (i.estado === 'clara') {
    cuerpo = `<label class="field-label" for="ia-regla-${i.clave}">Así la entendí</label>
      <input type="text" id="ia-regla-${i.clave}" class="form-input" data-regla="${i.clave}" maxlength="240" autocomplete="off" value="${esc_html(i.regla)}">
      <details class="ia-idea-alcance" data-alcance="${i.clave}"><summary></summary><div class="ia-chips" role="group" aria-label="A qué preguntas se aplica"></div></details>`;
  } else if (i.estado === 'vaga' && i.opciones.length) {
    cuerpo = `<p class="ia-ayuda">Se puede entender de varias formas. ¿Cuál quieres?</p>
      <div class="ia-idea-opciones">${i.opciones.map((o, k) => `<button type="button" class="btn btn-ghost btn-sm" data-idea-opcion="${i.clave}" data-k="${k}">${esc_html(o)}</button>`).join('')}</div>`;
  } else cuerpo = `<p class="ia-ayuda">${esc_html(i.mensaje || MOTIVO[i.estado] || 'Escríbela con más detalle: qué se ve en la pregunta.')} No la uso.</p>`;
  return `<li class="ia-idea es-${i.estado}" id="ia-idea-${i.clave}" tabindex="-1"><div class="ia-idea-cab"><p>«${esc_html(i.texto)}»</p>${quitar}</div>${cuerpo}</li>`;
}

function pintarIdeas() {
  const lista = $('ia-ideas');
  lista.innerHTML = S.r.ideas.map(ideaHtml).join('');
  lista.querySelectorAll('.ia-idea-alcance').forEach(el => pintarAlcance(el));
  $('ia-idea-caja').hidden = S.r.ideas.length >= L.MAX_IDEAS;
  crearIconos(lista);
}

/** A qué preguntas se aplica una idea: casillas con lo que de verdad hay (cambian si cambian los tipos o los temas). */
function pintarAlcance(el) {
  const idea = S.r.ideas.find(i => i.clave === el.dataset.alcance);
  if (!idea) return;
  const vigente = L.alcanceVigente(idea, S.r);
  el.querySelector('summary').textContent = `Se aplica a: ${L.alcanceEnTexto(idea, S.r)}`;
  const posibles = L.alcancesDe(S.r);
  const firma = JSON.stringify([posibles, vigente]);
  if (el.dataset.firma === firma) return;            // no se redibuja lo que el docente está tocando
  const enfocada = el.contains(document.activeElement) ? document.activeElement.value : null;
  el.dataset.firma = firma;
  el.querySelector('.ia-chips').innerHTML = posibles.map(([k, nombre]) => `<label class="ia-chip"><input type="checkbox" value="${esc_html(k)}" data-alcance-de="${idea.clave}"${vigente.includes(k) ? ' checked' : ''}><span>${esc_html(nombre)}</span></label>`).join('');
  if (enfocada !== null) [...el.querySelectorAll('input')].find(x => x.value === enfocada)?.focus({ preventScroll: true });
}

async function agregarIdea() {
  const campo = $('ia-idea');
  const idea = L.ideaNueva(`n${_nIdea += 1}`, campo.value);
  if (!idea.texto) { mostrarErrores([{ campo: 'ia-idea', mensaje: 'Escribe tu idea.' }]); return; }
  if (S.r.ideas.length >= L.MAX_IDEAS) return;
  limpiarErrores();
  if (!(await pedirClaveSiFalta('ayuda'))) return;
  campo.value = '';
  S.r.ideas.push(idea);
  await leerIdea(idea);
}

async function leerIdea(idea) {
  Object.assign(idea, { estado: 'pensando', mensaje: '' });
  pintarIdeas();
  try {
    const d = await pedirJson('/api/asistente/toque', { encargo: encargo(), ideas: [idea.texto] });
    const x = (d.ideas || [])[0] || {};
    Object.assign(idea, { estado: x.estado || 'vaga', regla: x.regla || '', alcance: Array.isArray(x.alcance) && x.alcance.length ? x.alcance : ['todas'],
      opciones: x.opciones || [], mensaje: x.mensaje || '' });
  } catch (err) {
    Object.assign(idea, { estado: 'error', mensaje: err.message });
  }
  if (!S.r.ideas.includes(idea)) return;               // la quitó mientras la leía
  pintarIdeas();
  anunciar(idea.estado === 'clara' ? `Entendí tu idea: ${idea.regla}` : 'Mira lo que digo de tu idea.');
  if (!$('ia-idea-caja').hidden && document.activeElement === document.body) $('ia-idea').focus({ preventScroll: true });
}

/** Una petición corta (sin avance). Lanza un error con el mensaje para el docente. */
async function pedirJson(url, cuerpo) {
  let res;
  try {
    res = await apiFetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  } catch (_) {
    throw new Error('No se pudo conectar con Cátedra. Ciérrala y vuelve a abrirla.');
  }
  let datos = null;
  try { datos = await res.json(); } catch (_) { /* sin JSON */ }
  if (!res.ok || !datos) throw new Error(detalleDeError(datos && datos.detail, friendlyHttpError(res.status)));
  return datos;
}

// ── La propuesta ────────────────────────────────────────────────────────

const formaPedida = () => ({ ...S.r.forma, ...((S.pedido && S.pedido.detalles) || {}) });

function lineaHtml(ln, i, lineas) {
  const primeraDelCaso = ln.caso && (i === 0 || lineas[i - 1].caso !== ln.caso);
  const nCaso = ln.caso ? lineas.filter(x => x.caso === ln.caso).length : 0;
  const datos = [L.NOMBRE_TIPO[ln.tipo], `pide ${ln.nivel}`, ln.tema, L.NOMBRE_RECURSO[ln.recurso], ln.varias && 'varias correctas'].filter(Boolean);
  const detalle = [['Para contestarla', ln.razonamiento], ['Lo que la hace pensar', ln.giro], ['Error común', ln.error_comun],
    ['Cumple', (ln.reglas || []).join('; ')]].filter(([, t]) => t);
  const accion = (que, icono, texto, extra = '') => `<button type="button" class="ia-linea-accion${que === 'quitar' ? ' es-quitar' : ''}" data-linea="${ln.clave}" data-que="${que}"${extra}><i data-lucide="${icono}" aria-hidden="true"></i> ${texto}<span class="sr-only">: pregunta ${i + 1}</span></button>`;
  const cambio = (que, icono, texto) => accion(que, icono, texto, ln.ocupada ? ' disabled' : L.nivelVecino(ln.tipo, ln.nivel, que) ? '' : ` disabled title="${esc_html(`${L.NOMBRE_TIPO[ln.tipo]}: no da para ${que === 'mas' ? 'más' : 'menos'}`)}"`);
  return `<li class="ia-linea${ln.caso ? ' es-de-caso' : ''}${ln.ocupada ? ' es-ocupada' : ''}" id="ia-linea-${ln.clave}" tabindex="-1"${ln.ocupada ? ' aria-busy="true"' : ''}>
    ${primeraDelCaso ? `<p class="ia-linea-caso"><strong>Un caso para ${nCaso} preguntas.</strong> ${esc_html(ln.situacion)}</p>` : ''}
    <div class="ia-linea-fila">
      <span class="ia-linea-n">${i + 1}</span>${iconoDeTipo(ln.tipo, 'q-tipo-icono')}
      <div class="ia-linea-texto">
        <p class="ia-linea-idea">${esc_html(ln.idea)}</p>
        ${ln.datos ? `<p class="ia-linea-supuesto"><strong>Con estos datos:</strong> ${esc_html(ln.datos)}</p>` : ''}
        <p class="ia-linea-datos">${datos.map(esc_html).join(' · ')}</p>
        ${ln.error ? `<p class="ia-linea-error" role="alert">${esc_html(ln.error)}</p>` : ''}
        <div class="ia-linea-acciones">${ln.ocupada ? '<span class="ia-ayuda ia-idea-leyendo"><i data-lucide="loader-2" class="ico-14" aria-hidden="true"></i> Pensando otra…</span>' : `
          ${accion('otra', 'refresh-cw', 'Otra idea')}${cambio('mas', 'chevrons-up', 'Más exigente')}${cambio('menos', 'chevrons-down', 'Más sencilla')}${accion('quitar', 'x', 'Quitar')}`}</div>
        ${detalle.length ? `<details class="ia-linea-detalle"><summary>Cómo la pienso</summary><dl>${detalle.map(([t, d]) => `<div><dt>${t}</dt><dd>${esc_html(d)}</dd></div>`).join('')}</dl></details>` : ''}
      </div>
    </div>
  </li>`;
}

function pintarPropuesta() {
  const r = S.r;
  const lineas = S.lineas || [];
  const c = L.cifrasDeLaPropuesta(lineas, formaPedida(), r.previas);
  const yaTiene = L.sumaCantidades(r.previas);
  const duracion = L.duracionDe(r);
  const pasa = L.noCabe(c.minutosTotal, duracion);
  const abiertos = new Set([...$('ia-propuesta').querySelectorAll('.ia-linea-detalle[open]')].map(d => d.closest('.ia-linea').id));
  const nombre = nombreDeExamen(S.titulo);
  const tiempo = `${yaTiene ? `unos ${c.minutos} minutos más` : `unos ${c.minutos} minutos`}${duracion ? ` (${yaTiene ? `${c.minutosTotal} en total, ` : ''}dura ${duracion})` : ''}`;
  $('ia-propuesta').innerHTML = `
    <p class="ia-q-ayuda">${yaTiene ? `Se suman a las ${yaTiene} que ya tiene tu evaluación. ` : nombre ? `Se llamará «${esc_html(nombre)}». ` : ''}Una línea por pregunta: cambia o quita las que no te gusten antes de que las escriba.</p>
    <p class="ia-propuesta-cifras"><strong>${esc_html(L.cuentaEnTexto(c.tipos, formaPedida()))}</strong> · <span class="${pasa ? 'ia-no-cabe' : ''}">${esc_html(tiempo)}${pasa ? '. No cabe: quita alguna' : ''}</span> · ${c.tramos.medio + c.tramos.alto} de ${c.total} piden aplicar o más</p>
    ${S.avisos.map(a => `<div class="callout is-warning"><i data-lucide="alert-triangle" aria-hidden="true"></i><p>${esc_html(a)}</p></div>`).join('')}
    <ol class="ia-lineas">${lineas.map(lineaHtml).join('')}</ol>
    ${lineas.length ? '' : '<p class="ia-ayuda">No queda ninguna pregunta. Con «Atrás» puedes pedir otra propuesta.</p>'}
    <p class="ia-ayuda">Las preguntas llegan al final del editor para que las revises. Resuelvo cada una aparte para comprobar su respuesta; si no la puedo confirmar, te la dejo sin marcar y con el motivo.</p>`;
  abiertos.forEach(id => $(id)?.querySelector('.ia-linea-detalle')?.setAttribute('open', ''));
  pintarBoton();
  crearIconos($('ia-propuesta'));
}

async function cambiarLinea(clave, que) {
  const ln = S.lineas.find(x => x.clave === clave);
  if (!ln || ln.ocupada) return;
  if (que === 'quitar') {
    const i = S.lineas.indexOf(ln);
    S.lineas = L.quitarLinea(S.lineas, clave);
    pintarPropuesta();
    anunciar(`Quité la pregunta ${i + 1}. Quedan ${S.lineas.length}.`);
    const vecina = S.lineas[Math.min(i, S.lineas.length - 1)];
    (vecina ? $(`ia-linea-${vecina.clave}`) : $('ia-q-propuesta')).focus({ preventScroll: true });
    return;
  }
  if (!(await pedirClaveSiFalta('ayuda'))) return;
  const { pedido } = S;
  ponerEnLinea(clave, { ocupada: true, error: '' });
  let cambio;
  try {
    const { linea } = await pedirJson('/api/asistente/otra_idea', { encargo: pedido, lineas: L.lineasParaEnviar(S.lineas), orden: S.lineas.findIndex(x => x.clave === clave) + 1, cambio: que });
    if (!linea || typeof linea.idea !== 'string' || !linea.idea.trim()) throw new Error('No me salió otra idea. Vuelve a intentarlo.');
    cambio = linea;
  } catch (err) {
    cambio = { error: err.message };
  }
  // Mientras tanto pudo quitarla o pedir otra propuesta: entonces la respuesta ya no va a ninguna parte.
  if (S.pedido !== pedido || !S.lineas || !S.lineas.some(x => x.clave === clave)) return;
  ponerEnLinea(clave, { error: '', ...cambio, ocupada: false });
  anunciar(cambio.error || `Nueva idea: ${cambio.idea}`);
}

function ponerEnLinea(clave, cambio) {
  S.lineas = L.cambiarLinea(S.lineas, clave, cambio);
  const enfocada = document.activeElement?.closest?.('.ia-linea')?.id;
  if (S.paso !== PASO.propuesta || form().hidden) return;
  const y = $('ia-cuerpo').scrollTop;
  pintarPropuesta();
  $('ia-cuerpo').scrollTop = y;
  if (enfocada) $(enfocada)?.focus({ preventScroll: true });
}

// ── Pedidos con avance (NDJSON) ─────────────────────────────────────────

function pedirConAvance(url, cuerpo, alEvento) {
  const abort = new AbortController();
  S.abort = abort;
  const lector = L.lectorNdjson();
  // El resultado (o el error) puede llegar en cualquier tanda, también antes de que se cierre la conexión.
  let final = null;
  const procesar = ev => {
    if (!ev || typeof ev !== 'object') return;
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
      try { [...lector.leer(xhr.responseText), ...lector.terminar()].forEach(procesar); } catch (err) { reject(err); return; }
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
  pieza: 'ia-pieza', estado: 'ia-estado', transcurrido: 'ia-transcurrido', restante: 'ia-restante', fila: 'ia-reloj',
}));
const [ESCRIBIR, REVISAR] = [0, 1]; // AV.ETAPAS.crear
// Qué se espera ahora: 'temas', 'propuesta' o 'crear' (con cuántas preguntas).
let espera = { que: 'temas', n: 0 };

function trabajando(titulo, estadoTexto, que, n = 0) {
  mostrar('trabajando');
  $('ia-trabajando-titulo').textContent = titulo;
  decirEstado('ia-estado', estadoTexto);
  espera = { que, n };
  const previsto = que === 'crear' ? AV.previstoCrear(medidas(), n) : AV.previstoCorto(medidas(), que);
  barra().iniciar(previsto, que === 'temas' && S.r.origen === 'tema' ? AV.ETAPAS.propuesta : AV.ETAPAS[que]);
  if (que === 'crear') {
    const [desde, hasta] = AV.TRAMOS_CREAR.escribir;
    barra().etapa(ESCRIBIR);
    barra().tramo(desde, hasta, previsto * AV.TRAMOS_CREAR.parteEscribir);
    barra().contar(ESCRIBIR, `0 de ${n} ${n === 1 ? 'pregunta' : 'preguntas'}`);
  } else {
    barra().tramo(0, 95, previsto);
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
    if (ev.message) decirEstado('ia-estado', ev.message);
    if (ev.key === 'retry') {
      // Google saturado: el servidor espera y repite; el reloj lo cuenta.
      const espe = Number((/(\d+)\s*s/.exec(ev.message || '') || [])[1] || 10);
      b.previsto = Math.max(b.previsto, b.transcurrido + espe + 5);
    } else if (ev.key === 'review' && espera.que === 'crear') {
      // Ya están escritas: la revisión (comprobar, equilibrar, tildes…) llena el resto de la barra, sin llegar al final.
      const [desde, hasta] = AV.TRAMOS_CREAR.revisar;
      const falta = Math.max(b.previsto - b.transcurrido, 4);
      b.etapa(REVISAR);
      b.tramo(Math.max(b.posicion, desde), hasta, falta);
    }
  }
  if (ev.type === 'progress' && Number.isInteger(ev.done) && espera.que === 'crear') {
    const total = ev.expected || espera.n;
    const [desde, hasta] = AV.TRAMOS_CREAR.escribir;
    b.fijar(desde + (hasta - desde) * Math.min(ev.done / Math.max(total, 1), 1));
    // Con un par de preguntas ya se conoce el ritmo REAL de esta corrida: se corrige lo que falta.
    if (ev.done >= 2) {
      const escribir = b.transcurrido / ev.done * total;
      b.previsto = Math.max(escribir / AV.TRAMOS_CREAR.parteEscribir, b.transcurrido + 2);
    }
    b.tramo(b.posicion, hasta, Math.max((b.previsto * AV.TRAMOS_CREAR.parteEscribir) - b.transcurrido, 1));
    b.contar(ESCRIBIR, `${ev.done} de ${total} ${total === 1 ? 'pregunta' : 'preguntas'}`);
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

// ── Crear ───────────────────────────────────────────────────────────────

async function crear() {
  if (!S.lineas || !S.lineas.length) { showToast('La propuesta se quedó sin preguntas. Vuelve atrás y pide otra.', 'error'); return; }
  if (S.lineas.some(ln => ln.ocupada)) return;
  if (!(await pedirClaveSiFalta('ayuda'))) return;
  const datos = await esperar('/api/asistente/crear', { encargo: S.pedido, lineas: L.lineasParaEnviar(S.lineas), titulo: S.titulo, advertencia: S.advertencia },
    'crear', L.esAgregar(S.r) ? 'Agregando las preguntas nuevas' : 'Creando tu evaluación', 'Estoy escribiendo las preguntas…', S.lineas.length);
  if (!datos) return;
  try {
    cargarEnEditor(datos);
  } catch (err) {
    // Sin esto, la pantalla se quedaría en «Creando tu evaluación» y «Cancelar» ya no haría nada.
    console.error('Cato: no se pudieron cargar las preguntas en el editor', err);
    if (abierta() && S.lineas) irA(PASO.propuesta);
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
  // «Dame otra» escribe con el mismo material mientras Cátedra siga abierta (solo en memoria: no va en el borrador).
  const lote = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  nuevas.forEach(q => { q.data.lote_ia = lote; });
  estado.catoBases = { ...estado.catoBases, [lote]: L.baseParaOtra(S.pedido) };
  S.lineas = null;
  S.pedido = null;
  S.paso = 0;
  recordarParaLaProxima();
  cerrarModal(vista());
  renderEditor(resultado, { nuevo: vacio });
  irAPrimeraCreada(r.nuevas[0]);
  guardarBorradorAhora();
  const revisar = datos.catedra_ia?.para_revisar || 0;
  showToast(`Cato creó ${nuevas.length} ${nuevas.length === 1 ? 'pregunta' : 'preguntas'}${revisar ? `; ${revisar} para revisar` : ''}.`);
}

// ── «Como la última vez»: lo que se recuerda de cada materia ────────────

const CLAVE_ULTIMA = 'conversor.cato-ultima.v1';

function almacen() {
  try {
    const d = JSON.parse(localStorage.getItem(CLAVE_ULTIMA));
    return d && typeof d === 'object' && !Array.isArray(d) ? d : {};
  } catch (_) { return {}; }
}

function recordarParaLaProxima() {
  try {
    const todo = almacen();
    localStorage.setItem(CLAVE_ULTIMA, JSON.stringify(L.guardarEnAlmacen(todo, S.materia, L.paraRecordar(S.r, todo[S.materia]))));
  } catch (_) { /* sin localStorage: no se recuerda */ }
}

/** La franja del paso 1: qué se va a repetir y el botón. Solo si ya se creó algo en esta materia. */
function pintarUltima() {
  const guardado = almacen()[S.materia];
  const r = L.respuestasIniciales({ actividad: S.r.evaluacion, previas: S.r.previas });
  const hay = L.aplicarRecordado(r, guardado);
  $('ia-ultima').hidden = !hay;
  if (!hay) return;
  const materia = S.materia === L.claveDeMateria(null) ? '' : nombreDeMateria(S.materia);
  $('ia-ultima-titulo').textContent = materia ? `La última vez, en ${materia}` : 'La última vez';
  $('ia-ultima-texto').textContent = `${L.resumenDeRecordado(r)}. Lo repito con ${S.r.origen === 'tema' ? 'este tema' : 'este material'} y te muestro la propuesta.`;
}

// ── Abrir, cerrar y eventos ─────────────────────────────────────────────

/** Los botones de la pantalla (un solo oyente: las listas se redibujan). */
function alClic(e) {
  const con = sel => e.target.closest(sel);
  let b;
  if ((b = con('[data-ia-quitar]'))) {
    S.archivos = S.archivos.filter(a => a.clave !== b.dataset.iaQuitar);
    actualizar();
    $('ia-elegir').focus();
  } else if ((b = con('[data-contar]'))) contar(b);
  else if ((b = con('[data-ir]'))) { leer(); irA(Number(b.dataset.ir)); }
  else if (con('#ia-tema-agregar')) agregarTema();
  else if ((b = con('[data-tema-quitar]'))) {
    S.r.temas.splice(Number(b.dataset.temaQuitar), 1);
    pintarTemas();
    actualizar();
    $('ia-tema-nuevo').focus();
  } else if (con('#ia-idea-agregar')) agregarIdea();
  else if ((b = con('[data-idea-quitar]'))) {
    S.r.ideas = S.r.ideas.filter(i => i.clave !== b.dataset.ideaQuitar);
    limpiarErrores();
    pintarIdeas();
    $('ia-idea').focus();
  } else if ((b = con('[data-idea-reintentar]'))) {
    limpiarErrores();
    leerIdea(S.r.ideas.find(i => i.clave === b.dataset.ideaReintentar));
  }
  else if ((b = con('[data-idea-opcion]'))) {
    const idea = S.r.ideas.find(i => i.clave === b.dataset.ideaOpcion);
    Object.assign(idea, { estado: 'clara', regla: idea.opciones[Number(b.dataset.k)] });
    limpiarErrores();
    pintarIdeas();
    $(`ia-regla-${idea.clave}`).focus();
  } else if (con('#ia-recursos-igual')) {
    S.r.recursosLibres = true;
    actualizar();
    form().querySelector('[data-recurso]:not([hidden]) input:checked')?.focus();
  } else if ((b = con('[data-linea]'))) cambiarLinea(b.dataset.linea, b.dataset.que);
  else if (con('#ia-ultima-usar')) comoLaUltimaVez();
  else if (con('#ia-material-usar')) {
    const corto = L.materialCorto(S.r, S.archivos);
    if (!corto) return;
    S.r.cantidad = String(corto.caben);
    $('ia-cantidad').value = S.r.cantidad;
    actualizar();
    $('ia-cantidad').focus();
  } else if (con('#ia-cancelar') && S.abort) S.abort.abort();
}

function alCambiar(e) {
  const t = e.target;
  if (t.dataset.tema !== undefined) {
    S.r.temas[Number(t.dataset.tema)].peso = t.value;
    t.closest('.ia-tema').className = `ia-tema es-${t.value}`;
  } else if (t.dataset.alcanceDe) {
    const idea = S.r.ideas.find(i => i.clave === t.dataset.alcanceDe);
    idea.alcance = L.cambiarAlcance(L.alcanceVigente(idea, S.r), t.value, t.checked);
  } else if (t.id === 'ia-casos') S.r.casos = t.checked;
  else if (t.name.startsWith('recurso-')) S.tocoRecursos = true;
  leer();
  // «Elijo cuántas de cada tipo» empieza con lo recomendado (la mezcla o, al agregar, lo que le falta), no en cero.
  if (t.name === 'tipos' && t.value === 'personalizado' && !L.sumaCantidades(S.r.cantidades)) {
    const mezcla = L.repartoDe({ ...S.r, tipos: L.esAgregar(S.r) ? 'complementar' : 'mezcla' });
    L.TIPOS.forEach(([k]) => { S.r.cantidades[k] = mezcla[k] || 0; $(`ia-cant-${k}`).value = String(S.r.cantidades[k]); });
  }
  // Problemas en un tema con fórmulas: lo normal es verlas. Se propone «Algunas», justo debajo, si no lo ha decidido él.
  if (t.name === 'enfoque' && t.value === 'problemas' && t.checked && !S.tocoRecursos && S.r.recursos.formula === 'ninguna' && L.recursosOfrecidos(S.r).includes('formula')) {
    S.r.recursos.formula = 'algunas';
    form().querySelectorAll('input[name="recurso-formula"]').forEach(x => { x.checked = x.value === 'algunas'; });
  }
  actualizar();
  pintarBoton();
  // Elegir «Otro» lleva al campo para escribirlo.
  if (t.type === 'radio' && t.value === 'otro') $(`ia-${t.name}-otro`)?.focus();
}

function armar() {
  if (S.armado) return;
  S.armado = true;
  $('ia-contenido').innerHTML = formularioHtml();
  crearIconos($('ia-contenido'));
  const f = form();
  f.addEventListener('submit', alEnviar);
  f.addEventListener('input', e => {
    const t = e.target;
    if (t.getAttribute('aria-invalid') === 'true') t.removeAttribute('aria-invalid');
    if (t.dataset.regla) { S.r.ideas.find(i => i.clave === t.dataset.regla).regla = t.value; return; }
    if (t.id === 'ia-cantidad') S.r.cantidad = t.value;   // tocar el contador deja de usar la sugerida
    if (t.type === 'radio' || t.type === 'checkbox') return;   // esos, en «change»
    leer();
    actualizar();
  });
  f.addEventListener('change', alCambiar);
  // En los campos de «agregar», Intro agrega (no avanza de paso).
  f.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing) return;
    if (e.target.id === 'ia-tema-nuevo') { e.preventDefault(); agregarTema(); }
    else if (e.target.id === 'ia-idea') { e.preventDefault(); agregarIdea(); }
    else if (e.target.dataset.regla) e.preventDefault();
  });
  $('ia-atras').addEventListener('click', () => { leer(); irA(S.paso - 1); });
  $('ia-elegir').addEventListener('click', () => $('ia-archivo').click());
  $('ia-archivo').addEventListener('change', e => { agregarArchivos(e.target.files); e.target.value = ''; });
  const zona = $('ia-zona');
  zona.addEventListener('dragover', e => { e.preventDefault(); zona.classList.add('es-encima'); });
  zona.addEventListener('dragleave', () => zona.classList.remove('es-encima'));
  zona.addEventListener('drop', e => { e.preventDefault(); zona.classList.remove('es-encima'); agregarArchivos(e.dataTransfer.files); });
  $('ia-contenido').addEventListener('click', alClic);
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
  $('ia-sub').textContent = `${yaTiene ? `Tu evaluación ya tiene ${yaTiene} ${yaTiene === 1 ? 'pregunta' : 'preguntas'}. ` : ''}Leo tu material, eliges los temas y cómo la quieres, y te muestro qué voy a preguntar antes de escribir nada.`;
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
  const materia = L.claveDeMateria(meta.materia_id);
  if (!S.r || S.materia !== materia) {
    // Primera vez, u otra materia: lo que se eligió la última vez en ESA materia.
    S.r = L.respuestasIniciales({ asignatura, actividad, previas });
    L.aplicarRecordado(S.r, almacen()[materia]);
    Object.assign(S, { materia, paso: 0, lineas: null, pedido: null, lectura: null, titulo: '', advertencia: '', tocoRecursos: false });
  } else {
    if (!S.r.asignatura.trim() && asignatura) S.r.asignatura = asignatura;
    const antes = JSON.stringify(S.r.previas);
    L.adaptarAlModo(S.r, { previas, actividad });
    // Si el editor cambió (por ejemplo, Cato ya agregó una tanda), es otra vuelta: la propuesta era para otra evaluación.
    if (JSON.stringify(S.r.previas) !== antes) {
      Object.assign(S, { lineas: null, pedido: null, paso: 0 });
      S.r.cantidad = null;
    }
  }
  if (S.paso === PASO.propuesta && !S.lineas) S.paso = PASO.como;
  pintarCabecera();
  volcar();
  irA(S.paso, { enfocar: false });
  abrirModal(el, { foco: $(`ia-q-${L.PASOS[S.paso].id}`), onClose: () => { if (S.abort) S.abort.abort(); devolverCato(); } });
}

export function cerrarCatedraIA() {
  cerrarModal(vista());
}
