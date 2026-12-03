/**
 * plegado-logica.js — la parte de plegado.js que no toca el DOM (se prueba en Node).
 */

const LARGO_ENUNCIADO = 140;

/**
 * Qué tarjetas se abren al dibujar un examen NUEVO: TODAS (pedido del docente, 3.9: la primera vez quiere ver cada
 * pregunta completa; plegar queda a su elección con «Plegar todas» o la flecha de cada una). `estados` trae una
 * entrada por tarjeta. Devuelve un arreglo de booleanos. Pura: se prueba en Node.
 */
export function abiertasPorDefecto(estados) {
  return (Array.isArray(estados) ? estados : []).map(() => true);
}

/** Texto corto de una sola línea (espacios y saltos colapsados), con «…» si se corta. */
export function recortar(texto, max = LARGO_ENUNCIADO) {
  const t = String(texto ?? '').replace(/\s+/g, ' ').trim();
  return t.length > max ? `${t.slice(0, max - 1).trimEnd()}…` : t;
}

