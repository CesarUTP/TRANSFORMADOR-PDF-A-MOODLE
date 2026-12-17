/**
 * barra-tabla.js — la pestaña «Tabla» de la cinta, que solo sale con el cursor en una tabla (3.28): filas,
 * columnas, encabezado, ajuste del ancho (como en Word), bordes, alineación y quitar la tabla.
 */
import { PM, ajustarColumnas, ajustarTabla, alternarEncabezado, columna, fila, tablaActual } from './rico-pm.js';
import { campoActivo } from './campo-rico.js';
import { ANCHO_COLUMNA } from './texto-rico-logica.js';
import { crearIconos } from '../util.js';

const ANCHOS = [['', 'Ajustar al contenido'], ['ventana', 'Ajustar a la ventana'], ['fijo', 'Columna fija']];
const BORDES = [['', 'Todos los bordes'], ['horizontales', 'Solo horizontales'], ['sin', 'Sin bordes']];
const ALINEAR = [['', 'align-left', 'Alinear a la izquierda'], ['centro', 'align-center', 'Centrar'], ['derecha', 'align-right', 'Alinear a la derecha']];

let _barra = null;

const _opciones = lista => lista.map(([v, t]) => `<option value="${v}">${t}</option>`).join('');
// Solo icono donde el dibujo basta; con verbo lo que quita (color con significado) y sin ambigüedad de qué quita.
const _ico = nombre => `<i data-lucide="${nombre}" aria-hidden="true"></i>`;
const _boton = (orden, rotulo, icono, texto = '', clase = '') =>
  `<button type="button" class="tabla-boton${clase}" data-orden="${orden}" title="${rotulo}" aria-label="${rotulo}">${_ico(icono)}${texto ? `<span>${texto}</span>` : ''}</button>`;
const _grupo = (nombre, cuerpo) => `<div class="tabla-grupo" role="group" aria-label="${nombre}">${cuerpo}</div>`;
const _SEP = '<span class="barra-separador" role="separator" aria-orientation="vertical"></span>';

const ORDENES = {
  'fila-despues': fila('despues'), 'fila-antes': fila('antes'), 'fila-quitar': fila('quitar'),
  'col-despues': columna('despues'), 'col-antes': columna('antes'), 'col-quitar': columna('quitar'),
  encabezado: alternarEncabezado,
  'quitar-tabla': (s, d) => PM.deleteTable(s, d),
};

function _usar(orden, volver = true) {
  const view = campoActivo()?.view;
  if (!view) return;
  orden(view.state, view.dispatch.bind(view), view);
  if (volver) view.focus();
}

/** Pone al día los controles; devuelve si el cursor está en una tabla. */
export function actualizarBarraTabla(campo) {
  const t = _barra && campo && tablaActual(campo.view.state);
  if (!t) return false;
  _barra.querySelector('[data-orden="encabezado"]').setAttribute('aria-pressed', String(t.enc));
  _barra.querySelector('[data-ajuste="ancho"]').value = t.ancho || '';
  _barra.querySelector('[data-ajuste="bordes"]').value = t.bordes || '';
  const fijo = _barra.querySelector('.tabla-fijo');
  fijo.hidden = t.ancho !== 'fijo';
  const cm = fijo.querySelector('input');
  if (document.activeElement !== cm) cm.value = String(t.cols?.[t.columna] ?? ANCHO_COLUMNA).replace('.', ',');
  const alin = t.alin?.[t.columna] || '';
  _barra.querySelectorAll('[data-alin]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.alin === alin)));
  return true;
}

export function iniciarBarraTabla(panel) {
  _barra = document.createElement('div');
  _barra.className = 'barra-fila barra-tabla';
  _barra.setAttribute('role', 'toolbar');
  _barra.setAttribute('aria-label', 'Tabla');
  const filas = _boton('fila-antes', 'Agregar una fila arriba', 'between-horizontal-start')
    + _boton('fila-despues', 'Agregar una fila abajo', 'between-horizontal-end');
  const columnas = _boton('col-antes', 'Agregar una columna a la izquierda', 'between-vertical-start')
    + _boton('col-despues', 'Agregar una columna a la derecha', 'between-vertical-end');
  // Los tres «Quitar» en un menú, como en un programa de oficina: así la pestaña cabe en un renglón.
  const quitar = `<button type="button" class="tabla-boton tabla-quita" popovertarget="menu-quitar-tabla" aria-haspopup="true">${_ico('trash-2')}<span>Quitar</span>${_ico('chevron-down')}</button>
    <div id="menu-quitar-tabla" class="menu-quitar" popover role="group" aria-label="Quitar">${
      _boton('fila-quitar', 'Quitar esta fila', 'trash-2', 'Quitar fila', ' tabla-quita')
      + _boton('col-quitar', 'Quitar esta columna', 'trash-2', 'Quitar columna', ' tabla-quita')
      + _boton('quitar-tabla', 'Quitar la tabla', 'trash-2', 'Quitar tabla', ' tabla-quita')}</div>`;
  const ancho = `<select class="tabla-lista" data-ajuste="ancho" aria-label="Ancho de la tabla" title="Ancho de la tabla">${_opciones(ANCHOS)}</select>
    <label class="tabla-fijo" hidden><input type="text" inputmode="decimal" class="tabla-cm" aria-label="Ancho de esta columna en centímetros" title="Ancho de esta columna"> cm</label>
    <select class="tabla-lista" data-ajuste="bordes" aria-label="Bordes de la tabla" title="Bordes de la tabla">${_opciones(BORDES)}</select>`;
  const alinear = ALINEAR.map(([v, i, r]) =>
    `<button type="button" class="tabla-boton" data-alin="${v}" aria-label="${r}" title="${r}" aria-pressed="false">${_ico(i)}</button>`).join('')
    + _boton('encabezado', 'Fila de encabezado', 'panel-top');
  _barra.innerHTML = [
    _grupo('Filas', filas),
    _grupo('Columnas', columnas),
    _grupo('Ancho y bordes', ancho),
    _grupo('Alineación y encabezado', alinear),
    _grupo('Quitar', quitar),
  ].join(_SEP);
  panel.appendChild(_barra);
  crearIconos(_barra);
  // Los botones no quitan el cursor de la celda; las listas y el campo de centímetros sí toman el foco.
  _barra.addEventListener('pointerdown', e => { if (e.target.closest('button')) e.preventDefault(); });
  _barra.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b || b.hasAttribute('popovertarget')) return;
    b.closest('[popover]')?.hidePopover();
    if (b.dataset.alin !== undefined) _usar(ajustarColumnas('alin', b.dataset.alin));
    else _usar(ORDENES[b.dataset.orden]);
  });
  const menu = _barra.querySelector('.menu-quitar');
  menu.addEventListener('toggle', e => {
    if (e.newState !== 'open') return;
    const r = _barra.querySelector('[popovertarget]').getBoundingClientRect();
    menu.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - menu.offsetWidth - 8))}px`;
    menu.style.top = `${r.bottom + 4}px`;
  });
  _barra.addEventListener('change', e => {
    if (e.target.dataset.ajuste) _usar(ajustarTabla({ [e.target.dataset.ajuste]: e.target.value || null }));
    else if (e.target.classList.contains('tabla-cm')) {
      const cm = Number(e.target.value.trim().replace(',', '.'));
      if (cm > 0) _usar(ajustarColumnas('cols', cm), false);
      actualizarBarraTabla(campoActivo());
    }
  });
  _barra.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.classList.contains('tabla-cm')) { e.preventDefault(); e.target.blur(); campoActivo()?.view.focus(); }
    e.stopPropagation();
  });
}
