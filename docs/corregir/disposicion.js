// disposicion.js — lo FIJO de la hoja de respuestas corregible (milímetros desde la esquina de arriba a la izquierda):
// las marcas (cuatro en las esquinas y dos en los costados) y la tira de código. Es la MISMA cuenta que backend/omr.py: tests/test_omr_movil.py comprueba que
// den lo mismo. Las burbujas NO tienen lugar fijo: la hoja sale con el diseño de siempre y el enlace dice dónde quedó cada fila.

export const INSET = 12.0;
export const MARCA = 8.0;
export const MARCA_LATERAL = 5.0;
export const MARGEN = 22.0;
export const MAX_LETRAS = 26;
export const RADIO_BURBUJA = (6.6 * 25.4) / 72;   // lo que dibuja la hoja (6,6 pt)
export const CELDA = 3.4;
export const CELDA_LADO = 3.0;
export const CELDAS = 30;
export const SINCRONIA = [1, 0, 1];
export const MAX_HOJAS = 8;
export const MAX_ID = 4096;
export const PAPELES_MM = { carta: [215.9, 279.4], legal: [215.9, 355.6], a4: [210.0, 297.0] };
export const TIRA_Y = INSET + MARCA / 2;

export function centrosDeMarcas(ancho, alto) {
  const d = INSET + MARCA / 2;
  return [[d, d], [ancho - d, d], [ancho - d, alto - d], [d, alto - d]];
}

/** Las dos marcas de los costados, a media altura: izquierda y derecha. */
export function centrosLaterales(ancho, alto) {
  const d = INSET + MARCA / 2;
  return [[d, alto / 2], [ancho - d, alto / 2]];
}

export const tiraX0 = (ancho) => (ancho - CELDAS * CELDA) / 2;

/** CRC-8 (polinomio 0x07) de una lista de bits. */
function crc8(bits) {
  let r = 0;
  for (const bit of bits) {
    r ^= bit << 7;
    r = (r & 0x80 ? (r << 1) ^ 0x07 : r << 1) & 0xff;
  }
  return r;
}

const aBits = (valor, n) => Array.from({ length: n }, (_, k) => (valor >> (n - 1 - k)) & 1);

/** Los 30 bits de la tira: sincronía, identificador del papel (12), versión (4), hoja (3) y comprobación (8). */
export function codigo(examen, version, hoja) {
  const datos = [...aBits(examen, 12), ...aBits(version, 4), ...aBits(hoja, 3)];
  return [...SINCRONIA, ...datos, ...aBits(crc8(datos), 8)];
}

/** Lo contrario de `codigo`: {examen, version, hoja} si los 30 bits son válidos, o null. */
export function leerCodigo(bits) {
  if (bits.length !== CELDAS || SINCRONIA.some((b, i) => bits[i] !== b)) return null;
  const num = (desde, n) => bits.slice(desde, desde + n).reduce((a, b) => (a << 1) | b, 0);
  if (num(22, 8) !== crc8(bits.slice(3, 22))) return null;
  return { examen: num(3, 12), version: num(15, 4), hoja: num(19, 3) };
}

/** Dónde está el centro de la burbuja `j` de una fila del enlace, en mm: `fila.pos` = [hoja, x, y, paso] con x e y en
 *  décimas de milímetro (la primera burbuja) y el paso entre burbujas en centésimas. */
export const centroDeBurbuja = (fila, j) => [fila.pos[1] / 10 + (j * fila.pos[3]) / 100, fila.pos[2] / 10];
