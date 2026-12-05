/**
 * tema.js — tema claro/oscuro.
 *
 * La app abre en el modo con que se cerró (pedido del usuario, 4-dic-2026; antes abría siempre en claro). En la app de
 * escritorio el launcher lo guarda en su carpeta de datos (guardar_tema) y lo manda en la dirección (?tema=), porque
 * la ventana no conserva el localStorage entre aperturas; en un navegador queda en localStorage.
 */

const CLAVE = 'conversor.tema';

/** Lo que dice la dirección (?tema=claro|oscuro) o lo guardado; claro si no hay nada. Quita el parámetro. */
export function temaInicial() {
  let tema = null;
  try {
    const params = new URLSearchParams(location.search);
    tema = params.get('tema');
    if (params.has('tema')) {
      params.delete('tema');
      const resto = params.toString();
      history.replaceState(null, '', location.pathname + (resto ? `?${resto}` : '') + location.hash);
    }
  } catch (_) { /* sin dirección legible: se mira lo guardado */ }
  if (tema !== 'claro' && tema !== 'oscuro') {
    try { tema = localStorage.getItem(CLAVE); } catch (_) { tema = null; }
  }
  return tema === 'oscuro' ? 'oscuro' : 'claro';
}

function recordar(dark) {
  const tema = dark ? 'oscuro' : 'claro';
  try { localStorage.setItem(CLAVE, tema); } catch (_) { /* sin almacenamiento */ }
  try {
    const guardar = window.pywebview?.api?.guardar_tema;
    if (guardar) Promise.resolve(guardar(tema)).catch(() => {});
  } catch (_) { /* fuera de la app de escritorio */ }
}

// El botón muestra la ACCIÓN (a qué tema cambia), no el estado actual:
// en oscuro se ve el sol ("pasar a claro"), en claro la luna.
// `guardar` = false al abrir (no hace falta volver a escribir lo que se acaba de leer).
export function applyTheme(dark, { guardar = true } = {}) {
  document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
  document.getElementById('icon-sun').style.display  = dark ? 'block' : 'none';
  document.getElementById('icon-moon').style.display = dark ? 'none'  : 'block';
  const btn = document.getElementById('theme-toggle-btn');
  const label = dark ? 'Cambiar a tema claro' : 'Cambiar a tema oscuro';
  btn.setAttribute('aria-label', label);
  btn.title = label;
  if (guardar) recordar(dark);
  window.dispatchEvent(new Event('themechange'));
}
