/**
 * avance.js — la barra de carga común: la de convertir y la de Cato son la MISMA pieza (marcado `.avance-*` en
 * componentes.css) con las mismas reglas (avance-logica.js): reloj, restante estimado, aviso si tarda más de lo
 * habitual y una barra que nunca llega al final antes de terminar.
 *
 * Elementos (por id o nodo): relleno, barra (role="progressbar"), transcurrido y restante; `fila` es la línea del
 * reloj, que lleva la clase `tarde` cuando se pasa de lo previsto.
 */
import { avanceEnTramo, reloj, siguientePosicion } from './avance-logica.js';

const nodo = x => (typeof x === 'string' ? document.getElementById(x) : x);

export function crearAvance(ids) {
  const el = k => nodo(ids[k]);
  let intervalo = null;
  let inicio = 0;
  let previsto = 10;
  let pos = 0;
  let tramo = null;
  let congelado = false; // mientras otra cosa maneja la barra (la subida de un archivo)

  function pintar(p, { exacta = false } = {}) {
    pos = exacta ? Math.min(Math.max(p, 0), 100) : siguientePosicion(pos, p);
    const relleno = el('relleno');
    if (relleno) relleno.style.transform = `scaleX(${pos / 100})`;
    const barra = el('barra');
    if (barra && barra.setAttribute) barra.setAttribute('aria-valuenow', String(Math.round(pos)));
  }

  function tic() {
    const ahora = Date.now();
    if (tramo && !congelado) pintar(avanceEnTramo(tramo.desde, tramo.hasta, (ahora - tramo.inicio) / 1000, tramo.previsto));
    const r = reloj((ahora - inicio) / 1000, previsto);
    const t = el('transcurrido');
    if (t) t.textContent = r.transcurrido;
    const resto = el('restante');
    if (resto) resto.textContent = r.texto;
    const fila = el('fila');
    if (fila && fila.classList) {
      fila.classList.toggle('tarde', r.tarde);
      fila.classList.toggle('muy-tarde', r.muyTarde);
    }
  }

  return {
    /** Empieza desde cero con `segundos` previstos en total. */
    iniciar(segundos) {
      clearInterval(intervalo);
      inicio = Date.now();
      previsto = Math.max(Number(segundos) || 0, 1);
      tramo = null;
      congelado = false;
      const relleno = el('relleno');
      if (relleno) {
        // A cero sin animación: si no, la barra «retrocedería» desde la corrida anterior.
        const antes = relleno.style.transition;
        relleno.style.transition = 'none';
        pintar(0, { exacta: true });
        void relleno.offsetWidth;
        relleno.style.transition = antes;
      }
      tic();
      intervalo = setInterval(tic, 500);
    },
    /** Una etapa sin datos de avance: la barra va de `desde` hacia `hasta` frenando, sin llegar. */
    tramo(desde, hasta, segundos) {
      tramo = { desde, hasta, previsto: Math.max(Number(segundos) || 0, 0.5), inicio: Date.now() };
      pintar(desde);
    },
    /** Avance real (p. ej. preguntas listas): mueve la barra y el tramo sigue desde ahí. */
    fijar(p) {
      pintar(p);
      if (tramo) tramo = { ...tramo, desde: pos, inicio: Date.now() };
    },
    /** Otra cosa maneja la barra (subida): el reloj sigue, el tramo espera. */
    congelar(si) { congelado = !!si; },
    /** Vuelve a poner la barra en `p` aunque sea menos (al pasar de la subida al trabajo). */
    reiniciarBarra(p = 0) {
      const relleno = el('relleno');
      if (relleno) relleno.style.transition = 'none';
      pintar(p, { exacta: true });
      if (relleno) { void relleno.offsetWidth; relleno.style.transition = ''; }
      if (tramo) tramo = { ...tramo, inicio: Date.now() };
    },
    get previsto() { return previsto; },
    set previsto(s) { if (Number.isFinite(s) && s > 0) previsto = s; },
    get transcurrido() { return inicio ? (Date.now() - inicio) / 1000 : 0; },
    get posicion() { return pos; },
    /** Termina: con éxito la barra se llena. Devuelve los segundos que duró. */
    terminar(ok) {
      clearInterval(intervalo);
      intervalo = null;
      tramo = null;
      const segundos = inicio ? (Date.now() - inicio) / 1000 : 0;
      if (ok) {
        pintar(100, { exacta: true });
        const t = el('transcurrido');
        if (t && inicio) t.textContent = reloj(segundos, previsto).transcurrido;
        const resto = el('restante');
        if (resto) resto.textContent = 'Listo';
        const fila = el('fila');
        if (fila && fila.classList) { fila.classList.remove('tarde'); fila.classList.remove('muy-tarde'); }
      }
      return segundos;
    },
  };
}
