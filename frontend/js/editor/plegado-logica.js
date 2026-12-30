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

/**
 * El enunciado en un renglón, para listas y resúmenes: una tabla se dice «[tabla]» y una fórmula se lee si es sencilla
 * («x^2») o se dice «[fórmula]»; ni barras ni LaTeX sueltos. Solo para mostrar: el campo no cambia.
 */
export function enUnaLinea(texto) {
  const lineas = String(texto ?? '').split('\n');
  const esFila = l => /^\|.*\|$/.test(l.trim());
  const salida = [];
  for (let i = 0; i < lineas.length; i++) {
    if (!esFila(lineas[i]) || !esFila(lineas[i + 1] ?? '')) { salida.push(lineas[i]); continue; }
    while (esFila(lineas[i + 1] ?? '')) i++;
    salida.push('[tabla]');
  }
  const formula = (_, dentro) => (/[\\{}]/.test(dentro) || dentro.trim().length > 40 ? '[fórmula]' : dentro.trim());
  return salida.join(' ')
    .replace(/\\\(((?:(?!\\[()])[\s\S]){0,2000})\\\)/g, formula)
    .replace(/\\\[((?:(?!\\[[\]])[\s\S]){0,2000})\\\]/g, formula)
    .replace(/\s+/g, ' ').trim();
}

/** El enunciado de una pregunta en un renglón. «Completar» lo guarda en `text`, con sus espacios entre corchetes. */
export function enunciadoDe(data) {
  if (data?.stem) return enUnaLinea(data.stem);
  return enUnaLinea(String(data?.text ?? '').replace(/\[[^\]]{0,2000}\]/g, '____'));
}

/** Texto corto de una sola línea, con «…» si se corta. */
export function recortar(texto, max = LARGO_ENUNCIADO) {
  const t = enUnaLinea(texto);
  return t.length > max ? `${t.slice(0, max - 1).trimEnd()}…` : t;
}

