// enlace.js — lo que el código QR lleva en el «#» de la dirección: JSON con deflate y base64 (ver backend/omr.py).
// El enlace puede venir de cualquiera: se valida toda su forma y se limita lo que se descomprime.

const MAX_TEXTO = 30000;            // caracteres del «#», ya juntadas las partes si venía en varios códigos
const MAX_DESCOMPRIMIDO = 600000;   // bytes de JSON (una evaluación de 600 filas ocupa ~40 000)
const PAPELES = ['carta', 'legal', 'a4'];

const esTexto = (x, max) => typeof x === 'string' && x.length <= max;
const entero = (x, max) => Number.isInteger(x) && x >= 0 && x <= max;
const esNumero = (x, max) => typeof x === 'number' && Number.isFinite(x) && x >= 0 && x <= max;

/** La forma exacta que espera el corrector; lanza si algo no es lo que `backend/omr.py` produce. */
export function validar(datos) {
  const malo = (que) => { throw new Error(`enlace no válido: ${que}`); };
  if (!datos || typeof datos !== 'object' || datos.v !== 3) malo('versión');
  if (!esTexto(datos.t, 200)) malo('título');
  if (!PAPELES.includes(datos.pp)) malo('papel');
  if (!Array.isArray(datos.ver) || datos.ver.length < 1 || datos.ver.length > 12) malo('versiones');
  for (const v of datos.ver) {
    if (!v || !esTexto(v.e, 20) || !esNumero(v.m, 1e8) || !entero(v.i, 4095) || !Array.isArray(v.f) || v.f.length < 1 || v.f.length > 650) malo('versión');
    if (v.c !== undefined) validarRejillas(v.c, malo);
    if (v.a !== undefined && (!Array.isArray(v.a) || v.a.length > 4 || v.a.some((x) => !entero(x, 4095)))) malo('versión');
    if (v.alt !== undefined) {
      const { a, f, c } = v.alt || {};
      if (!Array.isArray(a) || a.length > 4 || a.some((x) => !entero(x, 4095))) malo('disposición');
      if (!Array.isArray(f) || f.length !== v.f.length || f.some((p) => !Array.isArray(p) || p.length !== 4 || p.some((x) => !entero(x, 4000)))) malo('disposición');
      if (c !== undefined) validarRejillas(c, malo);
    }
    if (v.q !== undefined && (!Array.isArray(v.q) || v.q.length !== v.f.length || v.q.some((x) => !esTexto(x, 20)))) malo('preguntas');
    if (v.w !== undefined && (!Array.isArray(v.w) || v.w.length > 300
      || v.w.some((x) => !Array.isArray(x) || !esTexto(x[0], 8) || !esNumero(x[1], 1e8)))) malo('escritas');
    for (const f of v.f) {
      if (!Array.isArray(f) || f.length !== 9) malo('fila');
      const [letras, correctas, cent, etiqueta, multiple, hoja, x, y, paso] = f;
      if (!esTexto(letras, 26) || !letras.length || new Set(letras).size !== letras.length) malo('letras');
      if (!esTexto(correctas, 26) || [...correctas].some((c) => !letras.includes(c))) malo('correctas');
      if (!esNumero(cent, 1e8) || !esTexto(etiqueta, 20) || (multiple !== 0 && multiple !== 1)) malo('fila');
      // dónde quedó la fila al imprimir: hoja (0–7), x e y en décimas de mm (hasta 400 mm) y paso en centésimas (hasta 15 mm)
      if (!entero(hoja, 7) || !entero(x, 4000) || !entero(y, 4000) || !entero(paso, 1500) || paso < 1) malo('lugar');
    }
  }
  return datos;
}

/** La cuadrícula de la identificación: por hoja, [hoja, modo, paso, x1, y1, …]. Modo 1: la cédula (13 columnas en la
 *  primera hoja); modo 2: el número de estudiante (una columna por cifra, de 4 a 12); modo 0: las 4 últimas cifras. */
function validarRejillas(c, malo) {
  if (!Array.isArray(c) || c.length > 8) malo('cédula');
  for (const r of c) {
    if (!Array.isArray(r) || ![0, 1, 2].includes(r[1])) malo('cédula');
    const n = (r.length - 3) / 2;
    if (r[1] === 2 ? !(Number.isInteger(n) && n >= 4 && n <= 12) : n !== (r[1] ? 13 : 4)) malo('cédula');
    if (!entero(r[0], 7) || !entero(r[2], 1500) || r[2] < 1 || r.slice(3).some((x) => !entero(x, 4000))) malo('cédula');
  }
}

export const decodificar = async (texto) => validar(await descomprimir(String(texto).replace(/^#?(d=)?/, '')));

/** El JSON que va comprimido en una parte del enlace, sin validar su forma. */
export async function descomprimir(limpio, maxTexto = MAX_TEXTO, maxBytes = MAX_DESCOMPRIMIDO) {
  if (!limpio || limpio.length > maxTexto || /[^A-Za-z0-9_=-]/.test(limpio)) throw new Error('enlace no válido: texto');
  const b64 = limpio.replace(/-/g, '+').replace(/_/g, '/');
  const bin = atob(b64 + '='.repeat((4 - (b64.length % 4)) % 4));
  const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
  const lector = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
  const trozos = [];
  let total = 0;
  for (;;) {
    const { done, value } = await lector.read();
    if (done) break;
    total += value.length;
    if (total > maxBytes) { await lector.cancel(); throw new Error('enlace no válido: demasiado grande'); }
    trozos.push(value);
  }
  const todo = new Uint8Array(total);
  let pos = 0;
  for (const t of trozos) { todo.set(t, pos); pos += t.length; }
  return JSON.parse(new TextDecoder().decode(todo));
}
