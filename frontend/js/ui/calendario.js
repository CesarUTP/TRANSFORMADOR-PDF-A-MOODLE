/**
 * calendario.js — el calendario de Cátedra para un <input type="date">.
 *
 * El selector que trae el navegador lo dibuja el sistema (en oscuro sobre una pantalla clara, con otra letra) y no se
 * puede estilizar con CSS. Este lo reemplaza SOLO el botón de abrirlo: el campo sigue siendo un <input type="date">
 * (se puede escribir y el valor sigue siendo «AAAA-MM-DD»). Es un popover (capa superior: no lo recorta el panel que
 * se desplaza), con teclado completo y lector de pantalla. Sin soporte de `popover` se deja el del navegador.
 */

import { DIAS, hoyIso, isoDe, moverConTecla, nombreLargo, partesDe, semanasDe, sumarMeses, tituloDe } from './calendario-logica.js';

const ICONO = {
  calendario: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>',
  anterior: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m15 18-6-6 6-6"/></svg>',
  siguiente: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m9 18 6-6-6-6"/></svg>',
};

export const calendarioDisponible = () => typeof HTMLElement !== 'undefined' && 'popover' in HTMLElement.prototype;

function boton(clase, etiqueta, contenido) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = clase;
  if (etiqueta) b.setAttribute('aria-label', etiqueta);
  if (contenido.startsWith('<')) b.innerHTML = contenido; else b.textContent = contenido;
  return b;
}

let contador = 0;

/** Dice con una clase si el campo está vacío. Hay que llamarla al cambiar `value` desde el código (no lanza eventos). */
export function marcarFecha(input) {
  input.closest('.fecha-campo')?.classList.toggle('sin-fecha', !input.value);
}

/** Le pone el calendario propio a `input` (un <input type="date">). Devuelve { abrir, cerrar } o null si no hay soporte. */
export function iniciarCalendario(input) {
  if (!input || !calendarioDisponible() || input.dataset.calendario) return null;
  input.dataset.calendario = '1';
  const id = `calendario-${++contador}`;

  // El campo y su botón van juntos; el botón queda sobre el borde derecho (donde estaba el ícono del navegador).
  const envoltorio = document.createElement('div');
  envoltorio.className = 'fecha-campo';
  input.replaceWith(envoltorio);
  envoltorio.append(input);
  const abrirBtn = boton('fecha-boton', 'Abrir el calendario', ICONO.calendario);
  abrirBtn.setAttribute('aria-haspopup', 'dialog');
  abrirBtn.setAttribute('aria-expanded', 'false');
  abrirBtn.setAttribute('aria-controls', id);
  envoltorio.append(abrirBtn);
  const panel = document.createElement('div');
  abrirBtn.popoverTargetElement = panel;        // el navegador abre y cierra con el botón (y no lo toma por un clic «afuera»)
  abrirBtn.popoverTargetAction = 'toggle';

  panel.id = id;
  panel.className = 'calendario';
  panel.setAttribute('popover', 'auto');
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', 'Elegir una fecha');

  const cab = document.createElement('div');
  cab.className = 'calendario-cab';
  const anterior = boton('calendario-nav', 'Mes anterior', ICONO.anterior);
  const titulo = document.createElement('div');
  titulo.className = 'calendario-titulo';
  titulo.setAttribute('aria-live', 'polite');
  const siguiente = boton('calendario-nav', 'Mes siguiente', ICONO.siguiente);
  cab.append(anterior, titulo, siguiente);

  const rejilla = document.createElement('table');
  rejilla.className = 'calendario-rejilla';
  rejilla.setAttribute('role', 'grid');
  const encabezado = document.createElement('thead');
  const filaDias = document.createElement('tr');
  DIAS.forEach(d => {
    const th = document.createElement('th');
    th.scope = 'col';
    th.setAttribute('abbr', d.largo);
    th.title = d.largo;
    th.textContent = d.corto;
    filaDias.append(th);
  });
  encabezado.append(filaDias);
  const cuerpo = document.createElement('tbody');
  rejilla.append(encabezado, cuerpo);

  const pie = document.createElement('div');
  pie.className = 'calendario-pie';
  const borrar = boton('calendario-texto', '', 'Borrar');
  const hoy = boton('calendario-texto', '', 'Hoy');
  pie.append(borrar, hoy);

  panel.append(cab, rejilla, pie);
  envoltorio.append(panel);

  let mostrado = { anio: 0, mes: 0 };   // el mes que se ve
  let foco = '';                        // el día con el foco (siempre dentro del mes que se ve)

  function pintar() {
    const elegido = input.value;
    const hoyActual = hoyIso();
    titulo.textContent = tituloDe(mostrado.anio, mostrado.mes);
    cuerpo.replaceChildren(...semanasDe(mostrado.anio, mostrado.mes).map(semana => {
      const tr = document.createElement('tr');
      semana.forEach(d => {
        const td = document.createElement('td');
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'calendario-dia' + (d.delMes ? '' : ' fuera') + (d.iso === hoyActual ? ' hoy' : '');
        b.dataset.fecha = d.iso;
        b.textContent = String(d.dia);
        b.setAttribute('aria-label', nombreLargo(d.iso));
        b.tabIndex = d.iso === foco ? 0 : -1;
        if (d.iso === elegido) b.setAttribute('aria-pressed', 'true');
        if (d.iso === hoyActual) b.setAttribute('aria-current', 'date');
        td.append(b);
        tr.append(td);
      });
      return tr;
    }));
  }

  function irA(iso, { enfocar = true } = {}) {
    const p = partesDe(iso);
    if (!p) return;
    foco = iso;
    mostrado = { anio: p.anio, mes: p.mes };
    pintar();
    if (enfocar) cuerpo.querySelector(`[data-fecha="${iso}"]`)?.focus();
  }

  function ponerPosicion() {
    const r = envoltorio.getBoundingClientRect();
    const ancho = panel.offsetWidth, alto = panel.offsetHeight;
    const izquierda = Math.max(8, Math.min(r.left, window.innerWidth - ancho - 8));
    let arriba = r.bottom + 6;
    if (arriba + alto > window.innerHeight - 8 && r.top - alto - 6 > 8) arriba = r.top - alto - 6;   // si abajo no cabe, va arriba
    panel.style.left = `${izquierda}px`;
    panel.style.top = `${Math.max(8, arriba)}px`;
  }

  /** Lo primero al abrir: el mes de la fecha del campo (o el de hoy), pintado antes de mostrarse. */
  function prepararApertura() {
    const inicial = partesDe(input.value) ? input.value : hoyIso();
    foco = inicial;
    const p = partesDe(inicial);
    mostrado = { anio: p.anio, mes: p.mes };
    pintar();
  }

  function abrir() {
    if (!panel.matches(':popover-open')) panel.showPopover();
  }

  function cerrar({ devolverFoco = true } = {}) {
    if (panel.matches(':popover-open')) panel.hidePopover();
    if (devolverFoco) abrirBtn.focus();
  }

  function elegir(iso) {
    input.value = iso;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    cerrar();
  }

  anterior.addEventListener('click', () => irA(sumarMeses(foco || isoDe(mostrado.anio, mostrado.mes, 1), -1), { enfocar: false }));
  siguiente.addEventListener('click', () => irA(sumarMeses(foco || isoDe(mostrado.anio, mostrado.mes, 1), 1), { enfocar: false }));
  borrar.addEventListener('click', () => {
    input.value = '';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    cerrar();
  });
  hoy.addEventListener('click', () => elegir(hoyIso()));
  cuerpo.addEventListener('click', ev => {
    const b = ev.target.closest('[data-fecha]');
    if (b) elegir(b.dataset.fecha);
  });
  panel.addEventListener('keydown', ev => {
    if (ev.key === 'Escape') {            // cierra solo el calendario, no la ventana de debajo
      ev.preventDefault();
      ev.stopPropagation();
      cerrar();
      return;
    }
    const dia = ev.target.closest?.('[data-fecha]');
    if (!dia) return;
    const destino = moverConTecla(dia.dataset.fecha, ev.key, { mayus: ev.shiftKey });
    if (destino) { ev.preventDefault(); irA(destino); }
  });
  panel.addEventListener('beforetoggle', ev => { if (ev.newState === 'open') prepararApertura(); });
  panel.addEventListener('toggle', ev => {
    const abierto = ev.newState === 'open';
    abrirBtn.setAttribute('aria-expanded', String(abierto));
    if (abierto) {
      ponerPosicion();
      cuerpo.querySelector(`[data-fecha="${foco}"]`)?.focus();
    }
  });
  window.addEventListener('resize', () => { if (panel.matches(':popover-open')) ponerPosicion(); });

  envoltorio.classList.add('con-calendario');
  input.addEventListener('input', () => marcarFecha(input));
  marcarFecha(input);
  return { abrir, cerrar };
}
