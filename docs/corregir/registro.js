// registro.js — la nota de cada estudiante en el teléfono: sus hojas, lo anotado a mano y su estado. Sin DOM.
// De cada hoja se guarda qué marcó (no solo la nota): si en Cátedra se corrige la clave, se vuelve a calcular.

import { filasDe, puntajeDeFila } from './calificar.js';

export const ESTADOS = ['curso', 'pendiente', 'aprobado'];     // faltan hojas o confirmar · por terminar · con nota

const redondo = (n) => Math.round(n * 100) / 100;

export function nuevoRegistro(id, version, quien = {}) {
  return { id, version, cedula: quien.cedula || '', nombre: quien.nombre || '', correo: quien.correo || '', grupo: quien.grupo || '',
    paginas: {}, manual: {}, estado: 'curso', hora: Date.now() };
}

/** Las páginas con burbujas de una versión (las que hay que escanear). */
export const paginasDe = (ver) => [...new Set(ver.f.map((f) => f[5]))].sort((a, b) => a - b);

/** Lo que se califica a mano: [{etiqueta, de}]. Un código de antes solo dice cuánto suma. */
export function escritasDe(ver) {
  if (ver.w) return ver.w.map(([etiqueta, cent]) => ({ etiqueta, de: cent / 100 }));
  return ver.m ? [{ etiqueta: '', de: ver.m / 100 }] : [];
}

/** El registro con la lectura de una hoja (o la misma hoja vuelta a leer). */
export function ponerPagina(reg, lectura) {
  const pagina = { dudosas: lectura.filas.filter((f) => f.dudosa).length, marcas: lectura.filas.map((f) => [f.fila, f.marcadas.join('')]) };
  return { ...reg, paginas: { ...reg.paginas, [lectura.hoja]: pagina }, hora: Date.now() };
}

/** La nota con la clave de `ver`: {puntos, de, burbujas, mano, dudosas, faltanPaginas: [hoja], faltanMano: [etiqueta]}. */
export function notaDe(reg, ver) {
  const filas = filasDe(ver);
  let burbujas = 0, dudosas = 0;
  for (const p of Object.values(reg.paginas)) {
    dudosas += p.dudosas || 0;
    for (const [i, letras] of p.marcas || []) if (filas[i]) burbujas += puntajeDeFila(filas[i].correctas, [...letras], filas[i].pts);
    if (!p.marcas) burbujas += p.puntos || 0;                  // guardado con la versión anterior del corrector
  }
  const escritas = escritasDe(ver);
  const puestas = escritas.filter((e) => Number.isFinite(reg.manual[e.etiqueta]));
  const mano = puestas.reduce((a, e) => a + Math.min(e.de, Math.max(0, reg.manual[e.etiqueta])), 0);
  return {
    burbujas: redondo(burbujas), mano: redondo(mano), puntos: redondo(burbujas + mano),
    de: redondo(filas.reduce((a, f) => a + f.pts, 0) + escritas.reduce((a, e) => a + e.de, 0)),
    dudosas, faltanPaginas: paginasDe(ver).filter((p) => !reg.paginas[p]),
    faltanMano: escritas.filter((e) => !Number.isFinite(reg.manual[e.etiqueta])).map((e) => e.etiqueta),
  };
}

/** Lo que se guardaba antes (una «hoja» suelta con su puntaje), como registro sin estudiante. */
export function desdeHojaVieja(h, versiones) {
  const version = Math.max(0, versiones.findIndex((v) => v.e === h.version));
  const reg = nuevoRegistro(`h${h.n}`, version);
  reg.estado = h.incompleta ? 'curso' : 'aprobado';
  reg.paginas = { 0: { puntos: Number(h.puntos) || 0, dudosas: Number(h.dudosas) || 0 } };
  reg.hora = Number(h.hora) || 0;
  return reg;
}
