/**
 * avance.js — la barra de carga común: convertir, generar el XML, las esperas de Cato y la subida de un archivo son la
 * MISMA pieza (marcado `.avance-*` en componentes.css) con las mismas reglas (avance-logica.js): una barra partida en
 * las etapas que esa espera TIENE de verdad (con una sola etapa va entera), que nunca llega al final antes de terminar;
 * el reloj, el restante estimado y el aviso si tarda más de lo habitual.
 *
 * Diseño «Por etapas», elegido por el usuario (29-dic-2026): solo se mueve la etapa en curso; el ícono se dibuja al
 * empezar cada una y se queda quieto; al terminar, los cortes se cierran en una sola línea verde (ver `cierre`).
 */
import { avanceEnTramo, reloj, repartoDeEtapas, siguientePosicion } from './avance-logica.js';
import { crearIconos } from './util.js';

const nodo = x => (typeof x === 'string' ? document.getElementById(x) : x);

/** Lo que se espera al terminar bien para que se vea el cierre de la barra (pedido del usuario: medio segundo). */
export const PAUSA_CIERRE = 550;
export const cierre = () => new Promise(sigue => setTimeout(sigue, PAUSA_CIERRE));

/** Escribe `texto` en la línea de estado; si cambió, entra con un fundido corto. */
export function decirEstado(elemento, texto) {
  const el = nodo(elemento);
  if (!el || el.textContent === texto) return;
  el.textContent = texto;
  if (!el.classList) return;
  el.classList.remove('cambia');
  void el.offsetWidth;
  el.classList.add('cambia');
}

const crear = (etiqueta, clase, ...hijos) => {
  const e = document.createElement(etiqueta);
  if (clase) e.className = clase;
  e.append(...hijos);
  return e;
};
const icono = nombre => { const i = document.createElement('i'); i.setAttribute('data-lucide', nombre); return i; };

/**
 * Dibuja la barra dentro de `raiz` (id o nodo con `.avance-barra`, `.avance-nombres` y, si lo lleva, `.avance-icono`).
 * Cada etapa: { nombre, icono, hasta (dónde acaba, de 0 a 100), peso (cuánto ancho ocupa) }.
 */
export function crearBarra(raiz) {
  let etapas = [];
  let partes = null;
  let ultimo = '';

  return {
    montar(lista) {
      etapas = lista;
      ultimo = '';
      const r = nodo(raiz);
      const barra = r && r.querySelector('.avance-barra');
      if (!barra) { partes = null; return; }
      r.classList.remove('hecho');
      r.classList.toggle('una-etapa', etapas.length < 2);
      const tramos = etapas.map(e => {
        const t = crear('span', 'avance-etapa', crear('i', '', crear('b')));
        t.style.setProperty('--peso', e.peso);
        return t;
      });
      barra.replaceChildren(...tramos);
      const cuentas = etapas.map(() => crear('span', 'avance-cuenta'));
      const nombres = etapas.map((e, i) => {
        const n = crear('span', 'avance-nombre', icono('check'), e.nombre, cuentas[i]);
        n.style.setProperty('--peso', e.peso);
        return n;
      });
      const filaNombres = r.querySelector('.avance-nombres');
      filaNombres.replaceChildren(...nombres);
      crearIconos(filaNombres);
      const cajaIcono = r.querySelector('.avance-icono');
      if (cajaIcono) {
        cajaIcono.replaceChildren(...etapas.map(e => icono(e.icono)), icono('check'));
        crearIconos(cajaIcono);
      }
      // Cada trazo mide 1: así todos los dibujos se escriben al mismo ritmo, del primero al último.
      for (const svg of r.querySelectorAll('.avance-icono svg, .avance-nombres svg')) {
        [...svg.children].forEach((trazo, i) => { trazo.setAttribute('pathLength', '1'); trazo.style.setProperty('--i', i); });
      }
      partes = { r, barra, tramos, nombres, cuentas, iconos: cajaIcono ? [...cajaIcono.children] : [] };
    },
    /** Lleva la barra a `pos` (0-100). `indice`: la etapa en curso; null = la que toque por la posición. */
    pintar(pos, indice = null) {
      if (!partes) return;
      const { barra, tramos, nombres, cuentas, iconos } = partes;
      const { actual, llenos } = repartoDeEtapas(etapas, pos, indice);
      tramos.forEach((t, i) => {
        t.style.setProperty('--e', llenos[i]);
        t.classList.toggle('va', i === actual);
      });
      nombres.forEach((n, i) => { n.classList.toggle('va', i === actual); n.classList.toggle('si', i < actual); });
      iconos.forEach((s, i) => s.classList.toggle('va', i === actual));
      cuentas.forEach((c, i) => { if (i !== actual) c.textContent = ''; });
      barra.setAttribute('aria-valuenow', String(Math.round(pos)));
      const cuenta = cuentas[actual].textContent;
      const donde = etapas.length > 1 ? `${etapas[actual].nombre}, etapa ${actual + 1} de ${etapas.length}` : `${Math.round(pos)} %`;
      const texto = cuenta ? `${donde}: ${cuenta}` : donde;
      if (texto !== ultimo) { ultimo = texto; barra.setAttribute('aria-valuetext', texto); }
    },
    /** La cuenta junto al nombre de su etapa («11 de ~20 preguntas»). */
    contar(indice, texto) {
      if (partes && partes.cuentas[indice]) partes.cuentas[indice].textContent = texto;
    },
    /** Terminó bien: todas con su marca, la línea verde y el visto. */
    cerrar() {
      if (!partes) return;
      const { r, barra, nombres, cuentas, iconos } = partes;
      cuentas.forEach(c => { c.textContent = ''; });
      nombres.forEach(n => { n.classList.remove('va'); n.classList.add('si'); });
      iconos.forEach((s, i) => s.classList.toggle('va', i === iconos.length - 1));
      r.classList.add('hecho');
      barra.setAttribute('aria-valuenow', '100');
      barra.setAttribute('aria-valuetext', 'Terminado');
    },
  };
}

/**
 * La barra con su reloj. Elementos (por id o nodo): pieza (el `.avance`), estado, transcurrido, restante y `fila`, la
 * línea del reloj, que lleva la clase `tarde` cuando se pasa de lo previsto.
 */
export function crearAvance(ids) {
  const el = k => nodo(ids[k]);
  const barra = crearBarra(ids.pieza);
  let intervalo = null;
  let inicio = 0;
  let previsto = 10;
  let pos = 0;
  let etapa = null;      // la que dijo quien trabaja; null = se deduce de la posición
  let tramo = null;
  let congelado = false; // mientras otra cosa maneja la barra (la subida de un archivo)

  function pintar(p) {
    pos = siguientePosicion(pos, p);
    barra.pintar(pos, etapa);
  }

  function sinRetraso() {
    const fila = el('fila');
    if (fila && fila.classList) { fila.classList.remove('tarde'); fila.classList.remove('muy-tarde'); }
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
    /** Empieza desde cero con `segundos` previstos en total y sus `etapas` (ver crearBarra). */
    iniciar(segundos, etapas) {
      clearInterval(intervalo);
      inicio = Date.now();
      previsto = Math.max(Number(segundos) || 0, 1);
      tramo = null;
      congelado = false;
      etapa = null;
      pos = 0;
      barra.montar(etapas);  // piezas nuevas: la barra no «retrocede» desde la corrida anterior
      pintar(0);
      tic();
      intervalo = setInterval(tic, 500);
    },
    /** La etapa en curso, dicha por quien trabaja (nunca vuelve a una anterior). */
    etapa(i) {
      etapa = Math.max(etapa ?? 0, i);
      barra.pintar(pos, etapa);
    },
    /** La cuenta de la etapa `i` («11 de ~20 preguntas»). */
    contar(i, texto) {
      barra.contar(i, texto);
      barra.pintar(pos, etapa);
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
    get previsto() { return previsto; },
    set previsto(s) { if (Number.isFinite(s) && s > 0) previsto = s; },
    get transcurrido() { return inicio ? (Date.now() - inicio) / 1000 : 0; },
    get posicion() { return pos; },
    /** Termina: con éxito la barra se cierra en verde (esperar `cierre()` antes de cambiar de pantalla). Devuelve los segundos que duró. */
    terminar(ok) {
      clearInterval(intervalo);
      intervalo = null;
      tramo = null;
      const segundos = inicio ? (Date.now() - inicio) / 1000 : 0;
      if (ok) {
        barra.cerrar();
        const t = el('transcurrido');
        if (t && inicio) t.textContent = reloj(segundos, previsto).transcurrido;
        const resto = el('restante');
        if (resto) resto.textContent = '';
        sinRetraso();
        decirEstado(el('estado'), 'Listo');
      }
      return segundos;
    },
  };
}
