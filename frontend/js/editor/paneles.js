/**
 * paneles.js — los paneles plegables de la revisión (Filtrar, Distribuir
 * puntos, Añadir pregunta).
 *
 * Arrancan PLEGADOS y son mutuamente excluyentes: abrir uno cierra el
 * otro. Antes arrancaban los tres abiertos (más un aviso y la lista de
 * omitidas), y la primera pregunta quedaba 1-2 pantallas más abajo; la
 * tarea principal es revisar, estas herramientas son ocasionales.
 */

const COLLAPSIBLE_PANEL_IDS = ['add-question-types', 'filter-chips-bar', 'points-tool-panel', 'cato-tool-panel', 'buscar-tool-panel'];

function _setExpanded(id, open) {
  document.querySelectorAll(`[aria-controls="${id}"]`).forEach(b => b.setAttribute('aria-expanded', open ? 'true' : 'false'));
}

// Forzar un reflow (leer offsetHeight) entre fijar el display y agregar
// la clase garantiza que el navegador "vio" el estado inicial oculto y la
// transición se ve (más fiable que requestAnimationFrame en segundo plano).
export function _openCollapsiblePanel(el, displayValue = 'flex') {
  el.style.display = displayValue;
  void el.offsetHeight;
  el.classList.add('panel-open');
  _setExpanded(el.id, true);
}

export function _closeCollapsiblePanel(el) {
  el.classList.remove('panel-open');
  _setExpanded(el.id, false);
  setTimeout(() => { if (!el.classList.contains('panel-open')) el.style.display = 'none'; }, 150);
}

function _closeOthers(exceptId) {
  COLLAPSIBLE_PANEL_IDS.forEach(id => {
    if (id === exceptId) return;
    const el = document.getElementById(id);
    if (el && el.classList.contains('panel-open')) _closeCollapsiblePanel(el);
  });
}

/** Abre o cierra un panel; al abrirlo cierra los demás. Devuelve si quedó abierto. */
export function togglePanel(id, displayValue = 'flex') {
  const el = document.getElementById(id);
  if (!el) return false;
  if (el.classList.contains('panel-open')) {
    _closeCollapsiblePanel(el);
    return false;
  }
  _closeOthers(id);
  _openCollapsiblePanel(el, displayValue);
  return true;
}

// Los menús de la cinta empujan las preguntas, así que se quedan abiertos mientras se trabaja: se cierran con su
// botón, con Escape (y el foco vuelve a él) o al cambiar de pestaña. Cerrarlos con un clic fuera movería la
// pregunta justo bajo el puntero.
const DE_LA_CINTA = ['filter-chips-bar', 'points-tool-panel', 'cato-tool-panel', 'buscar-tool-panel'];
const _abierto = () => DE_LA_CINTA.map(id => document.getElementById(id)).find(el => el?.classList.contains('panel-open'));

export function iniciarPanelesDeLaCinta() {
  // Lo que ocupan las barras fijas (la cabecera, la cinta con su menú abierto y la barra de abajo), para que nada
  // de lo que recibe el foco quede debajo de ellas (scroll-padding, en base.css). En una ventana baja la cabecera
  // no es fija y no cuenta.
  const cabecera = document.querySelector('.app-header');
  const cinta = document.querySelector('.cinta');
  const barra = document.getElementById('review-rail');
  const raiz = document.documentElement.style;
  const medir = () => {
    if (cabecera) raiz.setProperty('--header-h', `${getComputedStyle(cabecera).position === 'sticky' ? cabecera.offsetHeight : 0}px`);
    if (cinta?.offsetHeight) raiz.setProperty('--cinta-h', `${cinta.offsetHeight}px`);
    if (barra?.offsetHeight) raiz.setProperty('--barra-h', `${barra.offsetHeight}px`);
  };
  medir();
  window.addEventListener('resize', medir);
  if (window.ResizeObserver) {
    const o = new ResizeObserver(medir);
    [cabecera, cinta, barra].forEach(el => el && o.observe(el));
  }
  document.addEventListener('keydown', e => {
    const el = e.key === 'Escape' && !e.defaultPrevented && _abierto();
    if (!el || e.target.closest?.('[role="dialog"]')) return;
    _closeCollapsiblePanel(el);
    document.querySelector(`[aria-controls="${el.id}"]`)?.focus();
  });
}

export function toggleAddQuestionMenu() {
  togglePanel('add-question-types', 'grid');
}
