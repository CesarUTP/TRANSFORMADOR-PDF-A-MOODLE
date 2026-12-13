// calificar.js — de lo que se leyó en la foto a los puntos. Sin DOM: lo usan la página y las pruebas.

import { clasificar, encontrarHoja, medirBurbujas, AJUSTES } from './omr.js';
import { centroDeBurbuja } from './disposicion.js';
import { leerCedula } from './cedula.js';

/** Una correcta: todo o nada (dos marcas = 0). Varias: cada marca de más y cada correcta que falta restan una de las
 *  `k` partes; no baja de 0. Es la misma regla que backend/omr.py `puntaje_de_fila`. */
export function puntajeDeFila(correctas, marcadas, pts) {
  const c = new Set(correctas), m = new Set(marcadas);
  if (!c.size) return 0;
  if (c.size === 1) return m.size === c.size && [...c].every((x) => m.has(x)) ? pts : 0;
  let fallos = 0;
  for (const x of m) if (!c.has(x)) fallos++;
  for (const x of c) if (!m.has(x)) fallos++;
  return Math.round(pts * Math.max(0, (c.size - fallos) / c.size) * 10000) / 10000;
}

/** Las filas del enlace como objetos: [{letras: ['A','B'], correctas: ['B'], pts, etiqueta, multiple, pos: [hoja, x, y, paso]}]. */
export function filasDe(version) {
  return version.f.map(([letras, correctas, cent, etiqueta, multiple, ...pos]) => ({
    letras: [...letras], correctas: [...correctas], pts: cent / 100, etiqueta, multiple: !!multiple, pos,
  }));
}

/** Corrige una imagen en grises con los datos del enlace.
 *  Devuelve {ok:false, motivo} o {ok:true, examen, version, hoja, hojas, paginas, filas:[{fila, etiqueta, marcadas, correctas, estados, dudosa, puntos, de}], puntos, de, dudosas, otraEvaluacion}. */
export function corregirImagen(img, datos, ajustes = AJUSTES) {
  // Solo el papel con el que se generó la hoja: las burbujas están en milímetros de ESE papel, y suponer otro (carta por
  // legal, con las mismas marcas a lo ancho) las leería corridas sin que nada lo delate.
  const hallazgo = encontrarHoja(img, [datos.pp], ajustes);
  if (hallazgo.motivo) return { ok: false, motivo: hallazgo.motivo };
  const { examen, version, hoja } = hallazgo.codigo;
  // El identificador de cada versión incluye dónde quedaron las burbujas al imprimir: una hoja impresa con otro diseño
  // (o de otra evaluación) no coincide, y es mejor decirlo que leer donde ya no están.
  const ver = datos.ver[version];
  if (!ver || ver.i !== examen) return { ok: false, motivo: 'otra', examen };
  const filasDatos = filasDe(ver);
  // Las páginas que llevan burbujas: una página con solo respuestas escritas no se corrige (ni se espera).
  const paginas = [...new Set(filasDatos.map((f) => f.pos[0]))].sort((a, b) => a - b);
  const hojas = paginas[paginas.length - 1] + 1;
  if (!paginas.includes(hoja)) return { ok: false, motivo: 'sinburbujas', hoja };
  const lectura = clasificar(medirBurbujas(img, hallazgo, filasDatos, hoja, ajustes), filasDatos, ajustes);
  const filas = lectura.map((l) => {
    const f = filasDatos[l.fila];
    const puntos = puntajeDeFila(f.correctas, l.marcadas, f.pts);
    const doble = !f.multiple && l.marcadas.length > 1;
    return { fila: l.fila, etiqueta: f.etiqueta, letras: f.letras, marcadas: l.marcadas, correctas: f.correctas, estados: l.estados,
      d: l.d, puntos, de: f.pts, multiple: f.multiple, dudosa: l.dudosa || doble || (!l.marcadas.length && l.estados.includes('debil')),
      motivo: doble ? 'doble' : l.marcadas.length ? (l.dudosa ? 'debil' : '') : (l.dudosa ? 'debil' : 'vacia') };
  });
  const suma = (k) => Math.round(filas.reduce((a, f) => a + f[k], 0) * 100) / 100;
  const cedula = leerCedula(img, hallazgo, ver.c, hoja, ajustes);
  return { ok: true, examen, version, hoja, hojas, paginas, hallazgo, cedula, lugar: (fila, j) => centroDeBurbuja(filasDatos[fila], j), filas, puntos: suma('puntos'), de: suma('de'),
    dudosas: filas.filter((f) => f.dudosa).length, sinMarca: filas.filter((f) => !f.marcadas.length).length };
}

/** Recalcula una fila después de que el docente cambió una burbuja a mano. */
export function conCambio(fila, letra) {
  const marcadas = fila.marcadas.includes(letra) ? fila.marcadas.filter((x) => x !== letra)
    : fila.multiple ? [...fila.marcadas, letra] : [letra];
  const puntos = puntajeDeFila(fila.correctas, marcadas, fila.de);
  return { ...fila, marcadas, puntos, dudosa: false, motivo: '', manual: true,
    estados: fila.letras.map((l) => (marcadas.includes(l) ? 'marcada' : 'vacia')) };
}

/** Suma de las filas de un resultado (después de cambiar alguna a mano). */
export function totales(filas) {
  const suma = (k) => Math.round(filas.reduce((a, f) => a + f[k], 0) * 100) / 100;
  return { puntos: suma('puntos'), de: suma('de'), dudosas: filas.filter((f) => f.dudosa).length, sinMarca: filas.filter((f) => !f.marcadas.length).length };
}
