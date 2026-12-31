/**
 * sugerencias-logica.js — la parte de «Sugerir respuesta» que no toca el DOM (se prueba en Node).
 * La interfaz vive en sugerencias.js.
 *
 * Formas (las mismas que devuelve el servidor, backend/ayuda_ia.py):
 *   selección múltiple  {letras: ['B']}
 *   V/F, corta, numérica {respuesta: 'Verdadero' | 'texto' | '3.5'}
 *   emparejamiento      {pares: {'1': 'c', …}}   (número de la columna A → letra de la B)
 *   completar           {huecos: {A: 1, …}}      (posición desde 0; en la respuesta ACTUAL puede ser una lista
 *                                                 si el espacio tiene varias correctas)
 *   ordenar             {orden: ['b', 'a', …]}     (las letras de los elementos en su orden; null si no está confirmado)
 *   desarrollo          {respuesta: 'Respuesta esperada: …'} (va a la rúbrica, no es una clave)
 */

import { enFila } from './ordenar-logica.js';

const norm = (t) => String(t ?? '').normalize('NFC').replace(/\s+/g, ' ').trim().toLowerCase();

/** El texto de cada pareja (para comparar por texto: en un emparejamiento sin resolver la letra no dice nada). */
function textoDePareja(d, letra) {
  return String((d.col_b || {})[letra] ?? '').trim();
}

function comoLista(v) {
  if (Array.isArray(v)) return v.map(Number).filter(Number.isInteger).sort((a, b) => a - b);
  return Number.isInteger(v) ? [v] : [];
}

/**
 * Texto que se le muestra al docente. `extra.opcionesCloze` = {A: ['uno', 'dos'], …} (los textos de cada
 * espacio, leídos del editor) para decir la opción por su texto y no por su número.
 */
export function describirSugerencia(tipo, sug, pregunta, extra = {}) {
  const d = (pregunta && pregunta.data) || {};
  if (!sug) return '';
  if (tipo === 'multichoice') {
    return (sug.letras || []).map(L => `${L}. ${(d.options || {})[L] ?? ''}`.trim()).join('  ·  ');
  }
  if (tipo === 'matching') {
    const colA = d.col_a || {};
    const numeros = Object.keys(colA).length ? Object.keys(colA) : Object.keys(sug.pares || {});
    return numeros.sort((a, b) => Number(a) - Number(b)).map(n => {
      const der = textoDePareja(d, (sug.pares || {})[n]);
      return `${colA[n] ?? n} → ${der || '(sin pareja)'}`;
    }).join('\n');
  }
  if (tipo === 'ordering') return sug.orden ? enFila(d.items, sug.orden) : '(sin confirmar)';
  if (tipo === 'cloze') {
    const opciones = extra.opcionesCloze || {};
    return Object.keys(sug.huecos || {}).sort().map(letra => {
      const elegidas = comoLista(sug.huecos[letra]);
      const textos = elegidas.map(i => (typeof i === 'string' ? i : (opciones[letra] || [])[i] || `opción ${i + 1}`));
      return `Espacio ${letra}: ${textos.length ? textos.join(' + ') : '(sin marcar)'}`;
    }).join('\n');
  }
  return String(sug.respuesta ?? '');
}

/** ¿La pregunta no tiene todavía ninguna respuesta? (la propuesta la MARCA al aceptarla). */
export function respuestaVacia(tipo, actual) {
  if (!actual) return true;
  if (tipo === 'multichoice') return !(actual.letras || []).length;
  if (tipo === 'matching') return !Object.values(actual.pares || {}).some(Boolean);
  if (tipo === 'ordering') return !actual.orden;
  if (tipo === 'cloze') return !Object.values(actual.huecos || {}).some(v => comoLista(v).length);
  return !String(actual.respuesta ?? '').trim();
}

/** ¿La propuesta dice lo mismo que la respuesta que ya tiene la tarjeta? */
export function mismaRespuesta(tipo, actual, sug, pregunta) {
  if (!actual || !sug) return false;
  const d = (pregunta && pregunta.data) || {};
  if (tipo === 'multichoice') {
    const a = [...(actual.letras || [])].sort().join(), b = [...(sug.letras || [])].sort().join();
    return a === b;
  }
  if (tipo === 'numerical') {
    const n = (t) => Number(String(t ?? '').replace(/\s/g, '').replace('−', '-').replace(',', '.'));
    const a = n(actual.respuesta), b = n(sug.respuesta);
    return String(actual.respuesta ?? '').trim() !== '' && Number.isFinite(a) && a === b;
  }
  if (tipo === 'matching') {
    const numeros = Object.keys({ ...(d.col_a || {}), ...(sug.pares || {}) });
    return numeros.length > 0 && numeros.every(n =>
      norm(textoDePareja(d, (actual.pares || {})[n])) === norm(textoDePareja(d, (sug.pares || {})[n]))
      && norm(textoDePareja(d, (sug.pares || {})[n])) !== '');
  }
  if (tipo === 'ordering') return (actual.orden || []).join() === (sug.orden || []).join();
  if (tipo === 'cloze') {
    const letras = new Set([...Object.keys(actual.huecos || {}), ...Object.keys(sug.huecos || {})]);
    return letras.size > 0 && [...letras].every(L =>
      norm(comoLista((actual.huecos || {})[L]).join()) === norm(comoLista((sug.huecos || {})[L]).join()));
  }
  // V/F, respuesta corta y desarrollo: el mismo texto (Moodle no distingue mayúsculas en la corta).
  return norm(actual.respuesta) !== '' && norm(actual.respuesta) === norm(sug.respuesta);
}

/**
 * En qué caso está la propuesta frente a lo que hay: 'vacia' (la pregunta no tenía respuesta: aceptar la
 * marca), 'igual' (coincide: no hay nada que cambiar) o 'distinta' (aceptar REEMPLAZA la del docente).
 */
export function casoDePropuesta(tipo, actual, sug, pregunta) {
  if (respuestaVacia(tipo, actual)) return 'vacia';
  return mismaRespuesta(tipo, actual, sug, pregunta) ? 'igual' : 'distinta';
}
