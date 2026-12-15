// cedula.js — de la cuadrícula de la hoja a la cédula del estudiante. Sin DOM: lo usan la página y las pruebas.
// La primera hoja trae la cédula entera (una columna de letras y las de provincia, tomo y asiento, de arriba abajo);
// las siguientes, sus 4 últimas cifras (una fila por cifra). Las mismas medidas que backend/omr.py.

import { AJUSTES, clasificar, medirBurbujas } from './omr.js';

export const LETRAS_CEDULA = ['PE', 'E', 'N', 'AV', 'PI'];
export const CAMPOS_CEDULA = [2, 4, 6];            // cifras de provincia, tomo y asiento
export const ULTIMAS = 4;
const CIFRAS = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9'];

/** Las burbujas de una rejilla del enlace, como las «filas» que ya sabe medir el lector. */
export function lineasDe(rejilla) {
  const [hoja, vertical, paso, ...puntos] = rejilla;
  return puntos.length % 2 ? [] : Array.from({ length: puntos.length / 2 }, (_, i) => ({
    letras: vertical === 1 && i === 0 ? LETRAS_CEDULA : CIFRAS,
    vertical: !!vertical,
    pos: [hoja, puntos[2 * i], puntos[2 * i + 1], paso],
  }));
}

export const centroEnLinea = (linea, j) => (linea.vertical
  ? [linea.pos[1] / 10, linea.pos[2] / 10 + (j * linea.pos[3]) / 100]
  : [linea.pos[1] / 10 + (j * linea.pos[3]) / 100, linea.pos[2] / 10]);

/** Lo marcado en cada columna (o fila) de la rejilla de `hoja`, o null si esa hoja no lleva cuadrícula.
 *  {completa: true, letra, provincia, tomo, asiento, dudosa, vacia} o {completa: false, ultimas, dudosa, vacia}. */
export function leerCedula(img, hallazgo, rejillas, hoja, ajustes = AJUSTES) {
  const rejilla = (rejillas || []).find((r) => r[0] === hoja);
  if (!rejilla) return null;
  const lineas = lineasDe(rejilla);
  const lectura = clasificar(medirBurbujas(img, hallazgo, lineas, hoja, ajustes, centroEnLinea), lineas, ajustes, false);
  return deMarcas(rejilla[1], lectura);
}

/** De lo que se marcó en cada línea a la identificación (`modo` como en la rejilla: 1 cédula, 2 número de estudiante,
 *  0 las 4 últimas cifras). Dos marcas en una columna, una marca floja o una burbuja fuera de la foto dejan la lectura
 *  en duda: la cifra que no se sabe sale como «?». */
export function deMarcas(modo, lineas) {
  const cifra = (l) => (l.marcadas.length > 1 ? '?' : l.marcadas[0] || '');
  const texto = (desde, n) => lineas.slice(desde, desde + n).map(cifra).join('');
  const dudosa = lineas.some((l) => l.dudosa || l.marcadas.length > 1);
  const vacia = lineas.every((l) => !l.marcadas.length);
  if (!Number(modo)) return { completa: false, ultimas: texto(0, ULTIMAS), dudosa, vacia };
  if (Number(modo) === 2) return { completa: true, numero: texto(0, lineas.length), dudosa, vacia };
  const [p, t, a] = CAMPOS_CEDULA;
  return { completa: true, letra: cifra(lineas[0]), provincia: texto(1, p), tomo: texto(1 + p, t), asiento: texto(1 + p + t, a), dudosa, vacia };
}

/** ¿Los estudiantes de esta evaluación se identifican con un número (y no con la cédula)? */
export const porNumero = (datos) => datos.ver.some((v) => v.c?.some((r) => r[1] === 2));
