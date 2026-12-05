/**
 * emparejamiento-logica.js — las filas de una pregunta de emparejamiento y los DISTRACTORES.
 *
 * Un distractor es una opción de la columna B que NO es la pareja de ningún concepto de la
 * columna A (el docente puso más opciones que conceptos para que no se adivine por descarte).
 * En los datos es una letra de `col_b` que ningún valor de `pares` usa. En el editor es una fila
 * con la columna A vacía y marcada como «opción de más».
 *
 * Lógica pura (sin DOM): se prueba en Node (pruebas.js).
 */

/**
 * Filas que dibuja el editor, a partir de las parejas ya resueltas ([{left, right}]) y de los
 * datos de la pregunta: las parejas primero y, después, un distractor por cada opción de la
 * columna B que no es la pareja de nadie.
 *   `colB`:  {a: 'texto', b: …};  `pares`: {'1': 'a', …} (número de concepto → letra de la B).
 *   Sin `pares` (clave sin parejas) son distractores las opciones de B que no están en ninguna fila.
 */
export function filasConDistractores(parejas, colA, colB, pares) {
  const filas = parejas.map(p => ({ left: p.left, right: p.right, distractor: false }));
  const B = colB || {};
  const letras = Object.keys(B).sort();
  const usadas = new Set();
  const hayPares = pares && Object.keys(pares).length > 0;
  if (hayPares) {
    Object.keys(colA || {}).forEach(k => { const l = String(pares[k] || '').toLowerCase(); if (l) usadas.add(l); });
  } else {
    filas.filter(f => String(f.right || '').trim()).forEach(f => {
      const l = letras.find(x => !usadas.has(x) && String(B[x]).trim() === String(f.right).trim());
      if (l) usadas.add(l);
    });
  }
  letras.filter(l => !usadas.has(l) && String(B[l] || '').trim())
    .forEach(l => filas.push({ left: '', right: String(B[l]), distractor: true }));
  return filas;
}

/**
 * Lo contrario: de las filas del editor [{left, right, distractor}] a los datos de la pregunta.
 * Las parejas se numeran seguidas (1, 2, 3…) con la letra de su posición (a, b, c…) y los
 * distractores siguen con las letras que quedan, así que la columna A nunca tiene huecos.
 * Una fila vacía por completo se descarta. Una pareja con solo un lado se conserva (el
 * validador la marca como incompleta); un distractor sin texto se descarta.
 */
export function datosDeFilas(filas) {
  const colA = {}, colB = {}, pares = {}, clave = [];
  let k = 0;
  const distractores = [];
  (filas || []).forEach(f => {
    const left = String(f.left || '').trim(), right = String(f.right || '').trim();
    if (f.distractor) { if (right) distractores.push(right); return; }
    if (!left && !right) return;
    const num = String(k + 1), letra = String.fromCharCode(97 + k);
    colA[num] = left;
    colB[letra] = right;
    pares[num] = letra;
    clave.push(`${num}-${letra}`);
    k++;
  });
  distractores.forEach((texto, d) => { colB[String.fromCharCode(97 + k + d)] = texto; });
  return { colA, colB, pares, clave: clave.join('; '), distractores: distractores.length };
}

/**
 * Las filas del editor con las parejas que propone la IA («Sugerir respuesta»): cada concepto de la
 * columna A lleva el texto de la B que le toca y lo que sobra de la B queda como opción de más.
 * `colA`, `colB` y `pares` son los de la pregunta TAL COMO SE MANDÓ a la IA (la de datosDeFilas):
 * en un emparejamiento sin resolver el lado derecho de cada fila está vacío y los textos de la B son
 * opciones de más, así que se empareja por texto, no por la fila en la que estaba.
 * Devuelve null si la propuesta no cubre todos los conceptos o repite una letra (no se aplica a medias).
 */
export function filasConSugerencia(colA, colB, pares) {
  const A = colA || {}, B = colB || {}, P = pares || {};
  const numeros = Object.keys(A).sort((x, y) => Number(x) - Number(y));
  const letras = numeros.map(n => String(P[n] || '').toLowerCase());
  if (!numeros.length || letras.some(l => !String(B[l] || '').trim()) || new Set(letras).size !== letras.length) return null;
  const filas = numeros.map((n, k) => ({ left: String(A[n] ?? ''), right: String(B[letras[k]]), distractor: false }));
  const usadas = new Set(letras);
  Object.keys(B).sort().filter(l => !usadas.has(l) && String(B[l] || '').trim())
    .forEach(l => filas.push({ left: '', right: String(B[l]), distractor: true }));
  return filas;
}

/** «3 parejas», «2 parejas y 1 opción de más» (resumen de la tarjeta plegada). */
export function resumenDeFilas(parejas, distractores) {
  const base = parejas === 1 ? '1 pareja' : `${parejas} parejas`;
  if (!distractores) return base;
  return `${base} y ${distractores === 1 ? '1 opción de más' : `${distractores} opciones de más`}`;
}
