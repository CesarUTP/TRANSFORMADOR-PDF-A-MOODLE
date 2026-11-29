/**
 * tour.js — los recorridos guiados de cada pantalla, con driver.js (MIT, copiado en js/vendor/driver).
 * Lo empieza el asistente flotante (ui/asistente.js) con iniciarTour(<nombre>) y resalta, paso a paso, las partes
 * de la pantalla y explica para qué sirven. Los pasos están en tour-logica.js.
 */
import { CLAVE_VISTOS, TOURS, leerVistos, marcarVisto, nombreDeTour, pasosVisibles } from './tour-logica.js';

let activo = null;

/** ¿Hay un recorrido en pantalla? (Escape lo cierra a él, no a la ventana de debajo.) */
export function hayTourActivo() { return !!activo; }

function leer() {
  try { return leerVistos(localStorage.getItem(CLAVE_VISTOS)); } catch (_) { return leerVistos(null); }
}

function guardar(estado) {
  try { localStorage.setItem(CLAVE_VISTOS, JSON.stringify(estado)); } catch (_) { /* sin almacenamiento: se vuelve a ofrecer */ }
}

/** Un paso puede estar en una pestaña (`pestana`: el id de su botón): se muestra antes de mirarlo. */
function abrirPestana(id) {
  const boton = id && document.getElementById(id);
  if (boton && boton.getAttribute('aria-selected') !== 'true') boton.click();
}

/** El primero de los elementos que coinciden Y se ve: en el editor, las primeras tarjetas suelen tener partes plegadas. */
function primerVisible(selector) {
  return [...document.querySelectorAll(selector)].find(el => el.getClientRects().length > 0) || null;
}

/**
 * Dentro de una columna con desplazamiento propio (la pantalla de exportar en una ventana angosta), driver.js da por
 * visto un elemento que cae dentro de la ventana aunque su columna lo recorte, y resaltaba otra cosa: se desplaza
 * la columna antes de resaltarlo.
 */
function traerALaVista(el) {
  for (let caja = el && el.parentElement; caja && caja !== document.body; caja = caja.parentElement) {
    if (!/(auto|scroll)/.test(getComputedStyle(caja).overflowY) || caja.scrollHeight <= caja.clientHeight) continue;
    const r = el.getBoundingClientRect(), c = caja.getBoundingClientRect();
    if (r.top < c.top || r.bottom > c.bottom) el.scrollIntoView({ block: r.height > c.height ? 'start' : 'center', behavior: 'instant' });
    return;
  }
}

function enPantalla(selector, paso) {
  abrirPestana(paso && paso.pestana);
  return !!primerVisible(selector);
}

export function iniciarTour(nombre) {
  const driverJs = window.driver && window.driver.js && window.driver.js.driver;
  if (!driverJs) return;   // la biblioteca no cargó: el botón no hace nada en vez de fallar
  const clave = nombreDeTour(nombre, { hayLista: !!document.getElementById('vm-lista') });
  if (!clave) return;
  if (activo) { activo.destroy(); activo = null; }
  // La pestaña que el docente estaba mirando: se vuelve a ella al terminar.
  const pestanaAntes = TOURS[clave].pasos.some(p => p.pestana)
    ? [...new Set(TOURS[clave].pasos.map(p => p.pestana).filter(Boolean))].find(id => document.getElementById(id)?.getAttribute('aria-selected') === 'true')
    : null;
  const pasos = pasosVisibles(TOURS[clave].pasos, enPantalla);
  if (!pasos.length) return;
  abrirPestana(pasos[0].pestana);
  const reducido = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const instancia = driverJs({
    // El elemento se busca al llegar al paso (driver.js lo pide antes de avisar que lo resalta): por eso aquí mismo
    // se abre su pestaña, si la tiene.
    steps: pasos.map(p => ({
      ...(p.el ? { element: () => { abrirPestana(p.pestana); const el = primerVisible(p.el); traerALaVista(el); return el; } } : {}),
      ...(!p.el && p.pestana ? { onHighlightStarted: () => abrirPestana(p.pestana) } : {}),
      popover: { title: p.titulo, description: p.texto, ...(p.el ? { side: p.lado || 'bottom', align: 'start' } : {}) },
    })),
    popoverClass: 'tour-popover',
    nextBtnText: 'Siguiente',
    prevBtnText: 'Anterior',
    doneBtnText: 'Entendido',
    closeBtnLabel: 'Cerrar',        // lo que lee un lector de pantalla en la ✕ (de fábrica, en inglés)
    progressText: '{{current}} de {{total}}',
    showProgress: true,
    allowClose: true,
    animate: !reducido,
    smoothScroll: !reducido,
    overlayColor: '#030712',
    overlayOpacity: 0.68,
    stagePadding: 6,
    stageRadius: 10,
    // Se cierre como se cierre (Entendido, la equis, Escape o un clic fuera) pasa por aquí: onDestroyed de driver.js
    // solo se llama cuando la animación del paso ya terminó, y con la ventana en segundo plano no siempre llega.
    onDestroyStarted: () => {
      instancia.destroy();
      if (activo !== instancia) return;
      activo = null;
      abrirPestana(pestanaAntes);
      guardar(marcarVisto(leer(), clave));
      window.dispatchEvent(new Event('tourfin'));
    },
  });
  activo = instancia;
  instancia.drive();
}

/** Que el asistente no vuelva a ofrecer recorridos con un globo (sigue disponible al hacer clic en él). */
export function silenciarOfertas() {
  guardar({ ...leer(), descartado: true });
}

export function estadoDelTour() { return leer(); }
