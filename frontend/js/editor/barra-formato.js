/**
 * barra-formato.js — la cinta del editor (3.28), por pestañas como la de un programa de oficina: se ve una fila de
 * herramientas cada vez y «Tabla» sale sola al entrar en una tabla, e «Imagen» al elegir una imagen. Deshacer, rehacer, buscar y plegar quedan
 * siempre a la vista. Los botones de formato actúan sobre el campo en el que se escribe y se apagan en los que no
 * admiten lo que hacen; los de la evaluación abren su panel justo debajo.
 */
import { PM, MODOS, agregarTabla, alternarCodigo, alternarLista, enBloque } from './rico-pm.js';
import { iniciarBarraTabla, actualizarBarraTabla } from './barra-tabla.js';
import { iniciarBarraImagen, actualizarBarraImagen } from './barra-imagen.js';
import { agregarImagenDesde, alElegirImagen, soltarImagen } from './imagenes.js';
import { alCambiarCampo, campoActivo } from './campo-rico.js';
import { abrirFormula, abrirSimbolos } from './formulas.js';
import { crearPestanas } from '../ui/pestanas.js';
import { _closeCollapsiblePanel } from './paneles.js';
import { crearIconos } from '../util.js';

const _marca = (nombre, icono, rotulo, atajo = '') => ({
  id: nombre, icono, rotulo, atajo,
  admite: () => true,
  activo: s => {
    const tipo = s.schema.marks[nombre];
    const { from, to, empty, $from } = s.selection;
    return empty ? !!tipo.isInSet(s.storedMarks || $from.marks()) : s.doc.rangeHasMark(from, to, tipo);
  },
  puede: s => !s.selection.$from.parent.type.spec.code,
  orden: () => (s, d) => PM.toggleMark(s.schema.marks[nombre])(s, d),
});

// Una pestaña por familia; el texto, solo donde el icono no basta.
const PESTANAS = [
  ['Letra', 'letra', [
    _marca('b', 'bold', 'Negrita', '⌘B'),
    _marca('i', 'italic', 'Cursiva', '⌘I'),
    _marca('u', 'underline', 'Subrayado', '⌘U'),
    _marca('s', 'strikethrough', 'Tachado'),
    _marca('sup', 'superscript', 'Superíndice'),
    _marca('sub', 'subscript', 'Subíndice'),
  ]],
  ['Párrafo', 'parrafo', [
    { id: 'ul', icono: 'list', rotulo: 'Lista con viñetas',
      admite: cfg => cfg.lista, activo: s => enBloque(s, 'bullet_list'), puede: s => !enBloque(s, 'table', 'code_block'), orden: () => alternarLista(false) },
    { id: 'ol', icono: 'list-ordered', rotulo: 'Lista numerada',
      admite: cfg => cfg.lista, activo: s => enBloque(s, 'ordered_list'), puede: s => !enBloque(s, 'table', 'code_block'), orden: () => alternarLista(true) },
    _marca('code', 'code', 'Código dentro de la línea'),
    { id: 'bloque', icono: 'square-code', rotulo: 'Bloque de código',
      admite: cfg => cfg.codigo, activo: s => enBloque(s, 'code_block'), puede: s => !enBloque(s, 'table', 'list_item'), orden: () => alternarCodigo },
  ]],
  ['Insertar', 'insertar', [
    { id: 'tabla', icono: 'table', rotulo: 'Tabla', valor: '<span>Tabla</span>',
      admite: cfg => cfg.tabla, puede: s => !enBloque(s, 'table', 'code_block', 'list_item'), orden: () => agregarTabla },
    { id: 'imagen', icono: 'image-plus', rotulo: 'Imagen (también puedes pegarla)', valor: '<span>Imagen</span>',
      admite: () => true, puede: () => true, abrir: campo => agregarImagenDesde(campo.caja) },
    { id: 'formula', icono: 'sigma', rotulo: 'Fórmula', valor: '<span>Fórmula</span>',
      admite: cfg => cfg.formula, puede: s => !enBloque(s, 'code_block'), abrir: campo => abrirFormula(campo) },
    { id: 'simbolo', icono: 'omega', rotulo: 'Símbolo', emergente: true, valor: '<span>Símbolo</span>',
      admite: () => true, puede: () => true, abrir: (campo, boton) => abrirSimbolos(campo, boton) },
  ]],
  ['Evaluación', 'evaluacion', [
    { id: 'mostrar', icono: 'filter', rotulo: 'Mostrar', valor: '<span class="sr-only">Mostrar: </span><strong id="filter-current-label">Todas</strong>',
      html: '<button type="button" data-accion="toggleFilterMenu" aria-controls="filter-chips-bar"></button>' },
    { id: 'puntos', icono: 'calculator', rotulo: 'Puntos', valor: '<span class="sr-only">Puntos: </span><strong id="points-assigned-label">0 / 0 pts</strong>',
      html: '<button type="button" data-accion="togglePointsToolMenu" aria-controls="points-tool-panel"></button>' },
    { id: 'cato', icono: 'sparkles', rotulo: 'Ayuda de Cato', valor: '<strong>Ayuda de Cato</strong>',
      html: '<button type="button" data-accion="toggleCatoMenu" aria-controls="cato-tool-panel"></button>' },
  ]],
];

// Siempre a la vista, al lado de las pestañas.
const RAPIDOS = [
    { id: 'undo', icono: 'undo-2', rotulo: 'Deshacer', atajo: '⌘Z', admite: () => true, puede: s => PM.undoDepth(s) > 0, orden: () => PM.undo },
    { id: 'redo', icono: 'redo-2', rotulo: 'Rehacer', atajo: '⇧⌘Z', admite: () => true, puede: s => PM.redoDepth(s) > 0, orden: () => PM.redo },
    { id: 'buscar', icono: 'search', rotulo: 'Buscar y reemplazar', deEvaluacion: true,
      html: '<button type="button" data-accion="toggleBuscar" aria-controls="buscar-tool-panel"></button>' },
    { id: 'plegar', icono: 'unfold-vertical', rotulo: 'Abrir todas las preguntas', deEvaluacion: true,
      html: '<button type="button" id="btn-plegar-todas" data-accion="alternarTodas"></button>' },
];

const _botones = new Map();   // id → {def, boton}

/** En Windows y Linux el modificador es Ctrl. */
const _atajo = a => (/Mac|iPhone|iPad/.test(navigator.platform) ? a : a.replace('⇧⌘', 'Ctrl+Mayús+').replace('⌘', 'Ctrl+'));

function _actualizar(campo) {
  for (const { def, boton } of _botones.values()) {
    const s = campo?.view.state;
    const admite = !!campo && def.admite(MODOS[campo.modo]);
    const puede = admite && def.puede(s);
    boton.setAttribute('aria-disabled', String(!puede));
    if (def.activo) boton.setAttribute('aria-pressed', String(puede && def.activo(s)));
  }
}

function _usar(def) {
  const campo = campoActivo();
  const boton = _botones.get(def.id).boton;
  if (!campo || boton.getAttribute('aria-disabled') === 'true') return;
  if (def.abrir) { def.abrir(campo, boton); return; }
  const { view } = campo;
  def.orden()(view.state, view.dispatch.bind(view), view);
  view.focus();
}

/** Una sola parada del tabulador; dentro, las flechas (WAI-ARIA, barra de herramientas). */
function _teclado(barra) {
  const todos = () => [...barra.querySelectorAll('.barra-boton')].filter(b => !b.closest('[hidden]'));
  barra.addEventListener('focusin', e => {
    if (e.target.classList.contains('barra-boton')) todos().forEach(b => { b.tabIndex = b === e.target ? 0 : -1; });
  });
  barra.addEventListener('keydown', e => {
    const b = todos();
    const i = b.indexOf(e.target);
    const a = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: b.length - 1 }[e.key];
    if (a === undefined || i < 0) return;
    e.preventDefault();
    b[(a + b.length) % b.length].focus();
  });
}

/** Un botón de la cinta: de formato (actúa sobre el texto) o de la evaluación (abre su panel o hace su acción). */
function _boton(def, primero) {
  const molde = document.createElement('template');
  molde.innerHTML = def.html || '<button type="button"></button>';
  const b = molde.content.firstElementChild;
  b.className = `barra-boton${def.valor ? ' barra-boton-valor' : ''}`;
  b.tabIndex = primero ? 0 : -1;
  b.title = def.atajo ? `${def.rotulo} (${_atajo(def.atajo)})` : def.rotulo;
  const despliega = !!def.valor && b.hasAttribute('aria-controls');
  b.innerHTML = `<i data-lucide="${def.icono}" aria-hidden="true"></i>${def.valor
    ? `<span class="barra-valor">${def.valor}${despliega ? '<i data-lucide="chevron-down" class="chev" aria-hidden="true"></i>' : ''}</span>` : ''}`;
  if (!def.valor) b.setAttribute('aria-label', def.rotulo);
  if (b.hasAttribute('aria-controls')) b.setAttribute('aria-expanded', 'false');
  if (def.html) return b;
  b.dataset.formato = def.id;
  b.setAttribute('aria-disabled', 'true');
  if (def.activo) b.setAttribute('aria-pressed', 'false');
  if (def.emergente) { b.setAttribute('aria-haspopup', 'true'); b.setAttribute('aria-expanded', 'false'); }
  // Sin quitar el foco del texto: si no, se perdería lo elegido.
  b.addEventListener('pointerdown', e => {
    e.preventDefault();
    // Su panel se cierra solo al pulsar fuera, antes de que llegue el clic: se anota que estaba abierto.
    if (def.emergente) b.dataset.estabaAbierto = b.getAttribute('aria-expanded');
  });
  b.addEventListener('click', () => _usar(def));
  _botones.set(def.id, { def, boton: b });
  return b;
}

let _pestanas = null;
const _contexto = { tabla: false, imagen: false };   // las que salen solas, según lo que se toca
let _anterior = 'cinta-tab-letra';
const _pestana = id => document.getElementById(`cinta-tab-${id}`);
const PANELES_DE_EVALUACION = ['filter-chips-bar', 'points-tool-panel', 'cato-tool-panel'];
const _esDeContexto = id => Object.keys(_contexto).some(k => _pestana(k).id === id);

/** Al entrar en una tabla o elegir una imagen se muestra su pestaña; al salir, se vuelve a la que estaba. */
function _seguir(cual, dentro) {
  const tab = _pestana(cual);
  const entra = dentro && !_contexto[cual];
  _contexto[cual] = dentro;
  tab.hidden = !dentro;
  // Con un menú abierto no se cambia sola: cerrarlo movería la celda bajo el puntero.
  const menu = PANELES_DE_EVALUACION.some(p => document.getElementById(p)?.classList.contains('panel-open'));
  if (entra && !menu) {
    if (!_esDeContexto(_pestanas.actual())) _anterior = _pestanas.actual();
    _pestanas.mostrar(tab.id);
  } else if (!dentro && _pestanas.actual() === tab.id) {
    const otra = Object.keys(_contexto).find(k => _contexto[k]);
    _pestanas.mostrar(otra ? _pestana(otra).id : _anterior);
  }
}

/** Lo de la evaluación entera (su pestaña, buscar y plegar) solo sale si hay preguntas. Cada dibujo del editor
 *  rehace los campos y los paneles, así que la tabla se suelta y los botones vuelven a «cerrado». */
export function prepararCinta(hayPreguntas) {
  const barra = document.getElementById('barra-formato');
  if (!barra || !_pestanas) return;
  _seguir('tabla', false);
  _seguir('imagen', false);
  barra.querySelectorAll('[data-de-evaluacion]').forEach(el => { el.hidden = !hayPreguntas; });
  if (!hayPreguntas && _pestanas.actual() === 'cinta-tab-evaluacion') _pestanas.mostrar('cinta-tab-letra');
  barra.querySelectorAll('.barra-boton[aria-controls]').forEach(b => b.setAttribute('aria-expanded', 'false'));
}

/** Una fila de botones con una sola parada del tabulador. */
function _fila(nombre, clase, defs) {
  const fila = document.createElement('div');
  fila.className = clase;
  fila.setAttribute('role', 'toolbar');
  fila.setAttribute('aria-label', nombre);
  defs.forEach((def, i) => {
    const b = _boton(def, i === 0);
    if (def.deEvaluacion) b.dataset.deEvaluacion = '';
    fila.appendChild(b);
  });
  _teclado(fila);
  return fila;
}

export function iniciarBarraFormato() {
  const barra = document.getElementById('barra-formato');
  if (!barra || _botones.size) return;
  const tabs = [...PESTANAS.map(([nombre, id]) => [nombre, id]), ['Tabla', 'tabla'], ['Imagen', 'imagen']];
  barra.innerHTML = `<div class="cinta-cab"><div class="cinta-pestanas" role="tablist" aria-label="Herramientas del editor">${
    tabs.map(([nombre, id]) => `<button type="button" class="cinta-tab" role="tab" id="cinta-tab-${id}" aria-controls="cinta-panel-${id}"${
      id === 'evaluacion' ? ' data-de-evaluacion' : ''}${id in _contexto ? ' hidden' : ''}>${nombre}</button>`).join('')}</div></div>${
    tabs.map(([, id]) => `<div role="tabpanel" id="cinta-panel-${id}" aria-labelledby="cinta-tab-${id}" hidden></div>`).join('')}`;
  barra.querySelector('.cinta-cab').appendChild(_fila('Edición', 'cinta-rapidas', RAPIDOS));
  for (const [nombre, id, defs] of PESTANAS) {
    barra.querySelector(`#cinta-panel-${id}`).appendChild(_fila(nombre, 'barra-fila', defs));
  }
  iniciarBarraTabla(barra.querySelector('#cinta-panel-tabla'));
  _teclado(iniciarBarraImagen(barra.querySelector('#cinta-panel-imagen')));
  crearIconos(barra);
  const lista = barra.querySelector('.cinta-pestanas');
  // Cambiar de pestaña no quita el cursor del texto.
  lista.addEventListener('pointerdown', e => e.preventDefault());
  _pestanas = crearPestanas(lista, id => {
    if (id === 'cinta-tab-evaluacion') return;
    PANELES_DE_EVALUACION.forEach(p => {
      const el = document.getElementById(p);
      if (el?.classList.contains('panel-open')) _closeCollapsiblePanel(el);
    });
  });
  _pestanas.mostrar('cinta-tab-letra');
  alCambiarCampo(campo => {
    _actualizar(campo);
    if (campo) soltarImagen();
    _seguir('tabla', actualizarBarraTabla(campo));
  });
  alElegirImagen(() => _seguir('imagen', actualizarBarraImagen()));
}
