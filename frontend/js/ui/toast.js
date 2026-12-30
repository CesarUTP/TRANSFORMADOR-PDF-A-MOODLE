/**
 * toast.js — el aviso flotante de abajo.
 *
 * Puede llevar una acción (p. ej. "Deshacer"): en ese caso dura más
 * (6 s) y no se va mientras el mouse o el foco del teclado estén encima,
 * para que dé tiempo a usarla. El texto se inserta como texto, nunca
 * como HTML (puede traer mensajes de error del servidor).
 *
 * Un aviso de error no se va solo: se queda hasta cerrarlo (o hasta que salga
 * otro), para que dé tiempo a leerlo. Ningún aviso tapa el campo en el que se
 * está escribiendo: si le caería encima, sale arriba.
 *
 * Teclado: el aviso está al final de la página, así que llegar a su botón
 * con Tab era impráctico. Mientras se ve, Ctrl/⌘+Z lo pulsa (salvo que se
 * esté escribiendo en OTRO campo: ahí Ctrl+Z deshace lo escrito, como
 * siempre). Si alPulsar devuelve un elemento, el foco vuelve a él: sin
 * esto quedaba en <body> y el usuario de teclado perdía su lugar.
 */
import { toastEl } from '../dom.js';
import { crearIconos } from '../util.js';

const TOAST_ICONS = { success: 'check-circle', error: 'alert-circle', info: 'info' };

let toastTimer;
let toastSwapTimer;
let restante = 0;
let inicio = 0;

function _programarCierre(ms) {
  clearTimeout(toastTimer);
  restante = ms;
  inicio = Date.now();
  if (ms === Infinity) return;      // un error: hasta que se cierre
  toastTimer = setTimeout(hideToast, ms);
}

function _pausar() {
  if (!toastEl.classList.contains('show')) return;
  clearTimeout(toastTimer);
  restante = Math.max(restante - (Date.now() - inicio), 1500);
}

function _reanudar() {
  if (!toastEl.classList.contains('show')) return;
  // Si el foco sigue dentro (p. ej. en "Deshacer"), no se reanuda.
  if (toastEl.matches(':hover') || toastEl.contains(document.activeElement)) return;
  _programarCierre(restante);
}

toastEl.addEventListener('pointerenter', _pausar);
toastEl.addEventListener('pointerleave', _reanudar);
toastEl.addEventListener('focusin', _pausar);
toastEl.addEventListener('focusout', () => setTimeout(_reanudar, 0));

let _accionActual = null;
const _MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

// Dónde sale: abajo, salvo que tape el campo con el foco; entonces, bajo las barras de arriba (si ahí no tapa también).
const CAMPO = 'input:not([type="checkbox"]):not([type="radio"]):not([type="button"]), textarea, select, [contenteditable="true"]';
function _colocar() {
  toastEl.classList.remove('arriba');
  toastEl.style.top = '';
  const campo = document.activeElement?.matches?.(CAMPO) ? document.activeElement.getBoundingClientRect() : null;
  const tapa = () => {
    const r = toastEl.getBoundingClientRect();
    return r.top < campo.bottom + 8 && r.bottom > campo.top - 8 && r.left < campo.right && r.right > campo.left;
  };
  if (!campo || !tapa()) return;
  // Las barras pegadas arriba, una tras otra. La cinta solo cuenta si ya está fija: más abajo es parte de la página.
  const vista = document.querySelector('.vista-materias.open .vm-barra');
  let abajo = 0;
  for (const barra of vista ? [vista] : document.querySelectorAll('.app-header, .cinta')) {
    const r = barra.getBoundingClientRect();
    if (r.height && r.top <= abajo + 1) abajo = Math.max(abajo, r.bottom);
  }
  toastEl.classList.add('arriba');
  toastEl.style.top = `${abajo + 12}px`;
  if (!tapa()) return;
  // El campo llena la ventana y taparía algo de él en los dos sitios: queda en el lado donde no está el cursor.
  const sel = getSelection();
  const cursor = sel.rangeCount && document.activeElement.contains(sel.anchorNode) ? sel.getRangeAt(0).getBoundingClientRect() : null;
  if (!cursor?.height || cursor.top < innerHeight / 2) { toastEl.classList.remove('arriba'); toastEl.style.top = ''; }
}
document.addEventListener('focusin', e => { if (toastEl.classList.contains('show') && !toastEl.contains(e.target)) _colocar(); });

// Al cerrar un error con el teclado, el foco vuelve a donde estaba.
let _antes = null;
toastEl.addEventListener('focusin', e => { if (e.relatedTarget && !toastEl.contains(e.relatedTarget)) _antes = e.relatedTarget; });
function _cerrar() {
  const dentro = toastEl.contains(document.activeElement);
  hideToast();
  if (dentro && _antes?.isConnected) _antes.focus({ preventScroll: true });
}

function _ejecutar(accion) {
  _accionActual = null;
  hideToast();
  const destino = accion.alPulsar();
  if (destino && typeof destino.focus === 'function' && destino.isConnected) {
    destino.focus({ preventScroll: true });
  }
}

document.addEventListener('keydown', e => {
  if (!_accionActual || !toastEl.classList.contains('show')) return;
  if (e.key.toLowerCase() !== 'z' || e.shiftKey || e.altKey || !(e.metaKey || e.ctrlKey)) return;
  const t = e.target;
  const escribiendo = t.closest && t.closest('input:not([type="checkbox"]):not([type="radio"]), textarea, [contenteditable="true"]');
  if (escribiendo && !(_accionActual.campo && t === _accionActual.campo)) return;
  e.preventDefault();
  _ejecutar(_accionActual);
});

export function hideToast() {
  clearTimeout(toastTimer);
  _accionActual = null;
  toastEl.classList.remove('show');
}

/**
 * showToast(mensaje, tipo, { accion: { texto, alPulsar, campo? } })
 * tipo: 'success' | 'error' | 'info'
 * alPulsar puede devolver el elemento que recibe el foco después.
 * campo: el campo de texto que la acción restaura (ahí Ctrl/⌘+Z sí la usa).
 */
export function showToast(msg, type = 'success', { accion = null } = {}) {
  const paint = () => {
    toastEl.replaceChildren();
    const icon = document.createElement('i');
    icon.setAttribute('data-lucide', TOAST_ICONS[type] || 'check-circle');
    icon.style.cssText = 'width:16px;height:16px;';
    const span = document.createElement('span');
    span.className = 'toast-msg';
    span.textContent = msg;
    toastEl.append(icon, span);
    if (accion) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'toast-action';
      btn.textContent = accion.texto;
      if (accion.texto === 'Deshacer') {
        const atajo = document.createElement('kbd');
        atajo.className = 'toast-atajo';
        atajo.textContent = _MAC ? '⌘Z' : 'Ctrl+Z';
        btn.append(' ', atajo);
        btn.setAttribute('aria-keyshortcuts', _MAC ? 'Meta+Z' : 'Control+Z');
      }
      btn.addEventListener('click', () => _ejecutar(accion));
      toastEl.append(btn);
    }
    if (type === 'error') {
      const x = document.createElement('button');
      x.type = 'button';
      x.className = 'toast-cerrar';
      x.setAttribute('aria-label', 'Cerrar el aviso');
      x.innerHTML = '<i data-lucide="x" aria-hidden="true"></i>';
      x.addEventListener('click', _cerrar);
      toastEl.append(x);
    }
    // Solo «Deshacer» responde a Ctrl/⌘+Z (no, p. ej., «Descargar»).
    _accionActual = accion && accion.texto === 'Deshacer' ? accion : null;
    toastEl.className = 'toast' + (type === 'error' ? ' error' : type === 'info' ? ' info' : '');
    crearIconos(toastEl);
    _colocar();
    void toastEl.offsetWidth;
    toastEl.classList.add('show');
    _programarCierre(type === 'error' ? Infinity : accion ? 6000 : 3500);
  };

  clearTimeout(toastSwapTimer);
  if (toastEl.classList.contains('show')) {
    // Ya hay un aviso visible: se desvanece brevemente antes de mostrar
    // el nuevo, en vez de reemplazar el texto de golpe.
    toastEl.classList.remove('show');
    clearTimeout(toastTimer);
    _accionActual = null;
    toastSwapTimer = setTimeout(paint, 150);
  } else {
    paint();
  }
}
