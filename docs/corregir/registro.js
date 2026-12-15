// registro.js — la nota de cada estudiante en el teléfono: sus hojas, lo anotado a mano y su estado. Sin DOM.
// De cada hoja se guarda qué marcó (no solo la nota): si en Cátedra se corrige la clave, se vuelve a calcular.

import { filasDe, valorDeFila } from './calificar.js';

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
  const dudas = lectura.filas.filter((f) => f.dudosa).map((f) => f.fila);
  const pagina = { dudosas: dudas.length, dudas, marcas: lectura.filas.map((f) => [f.fila, f.marcadas.join('')]) };
  return { ...reg, paginas: { ...reg.paginas, [lectura.hoja]: pagina }, hora: Date.now() };
}

/** El registro con otra respuesta en la fila `fila` de la hoja `hoja`: la puso el docente, así que deja de estar en duda. */
export function conRespuesta(reg, hoja, fila, letras) {
  const antes = reg.paginas[hoja];
  if (!antes?.marcas) return reg;
  const dudas = (antes.dudas || []).filter((i) => i !== fila);
  const pagina = { ...antes, dudas, dudosas: antes.dudas ? dudas.length : antes.dudosas,
    marcas: antes.marcas.map(([i, x]) => [i, i === fila ? letras : x]) };
  return { ...reg, paginas: { ...reg.paginas, [hoja]: pagina }, hora: Date.now() };
}

/** La nota con la clave de `ver` y los ajustes de la evaluación ({pregunta: {anulada} | {valen}}):
 *  {puntos, de, burbujas, mano, dudosas, sinMarcar: [etiqueta], faltanPaginas: [hoja], faltanMano: [etiqueta]}. */
export function notaDe(reg, ver, ajustes = {}) {
  const filas = filasDe(ver);
  let burbujas = 0, dudosas = 0;
  const sinMarcar = [];
  for (const p of Object.values(reg.paginas)) {
    dudosas += p.dudosas || 0;
    for (const [i, letras] of p.marcas || []) {
      const f = filas[i];
      if (!f) continue;
      burbujas += valorDeFila(f, [...letras], ajustes[f.q]);
      if (!letras && !ajustes[f.q]?.anulada) sinMarcar.push(f.etiqueta);
    }
    if (!p.marcas) burbujas += p.puntos || 0;                  // guardado con la versión anterior del corrector
  }
  const escritas = escritasDe(ver);
  const puestas = escritas.filter((e) => Number.isFinite(reg.manual[e.etiqueta]));
  const mano = puestas.reduce((a, e) => a + Math.min(e.de, Math.max(0, reg.manual[e.etiqueta])), 0);
  return {
    burbujas: redondo(burbujas), mano: redondo(mano), puntos: redondo(burbujas + mano),
    de: redondo(filas.reduce((a, f) => a + f.pts, 0) + escritas.reduce((a, e) => a + e.de, 0)),
    dudosas, sinMarcar, faltanPaginas: paginasDe(ver).filter((p) => !reg.paginas[p]),
    faltanMano: escritas.filter((e) => !Number.isFinite(reg.manual[e.etiqueta])).map((e) => e.etiqueta),
  };
}

/** Cómo contestaron cada pregunta, juntando las versiones: [{q, etiquetas: [[versión, número]], letras, correctas,
 *  multiple, pts, n, aciertos, blancos, porLetra: {A: cuántos}}], en el orden de la primera versión que la lleva. */
export function analisisDe(registros, datos, ajustes = {}) {
  const preguntas = new Map();
  const porVersion = datos.ver.map((ver) => filasDe(ver));
  porVersion.forEach((filas, v) => {
    for (const f of filas) {
      let p = preguntas.get(f.q);
      if (!p) {
        preguntas.set(f.q, p = { q: f.q, etiquetas: [], letras: f.letras, correctas: f.correctas, multiple: f.multiple, pts: f.pts,
          n: 0, aciertos: 0, blancos: 0, porLetra: Object.fromEntries(f.letras.map((l) => [l, 0])) });
      }
      p.etiquetas.push([datos.ver[v].e, f.etiqueta]);
    }
  });
  for (const reg of registros) {
    for (const pagina of Object.values(reg.paginas)) {
      for (const [i, letras] of pagina.marcas || []) {
        const f = porVersion[reg.version]?.[i];
        if (!f) continue;
        const p = preguntas.get(f.q);
        p.n++;
        if (!letras) p.blancos++;
        for (const l of letras) if (l in p.porLetra) p.porLetra[l]++;
        if (valorDeFila(f, [...letras], ajustes[f.q]) >= f.pts) p.aciertos++;
      }
    }
  }
  return [...preguntas.values()];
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
