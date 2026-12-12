/** corregir-logica.js — los textos de «Corregir con el celular» (sin DOM). */

const pts = (n) => (Math.round(n * 100) / 100).toLocaleString('es', { maximumFractionDigits: 2 });

/** La línea que dice qué califica la cámara y qué queda a mano, a partir de la respuesta de /api/corregir_enlace. */
export function resumenDeEnlace(datos) {
  const vs = datos?.versiones || [];
  if (!vs.length) return '';
  const una = vs.length === 1;
  const v = vs[0];
  const base = `La cámara califica ${v.filas} respuesta${v.filas === 1 ? '' : 's'} (${pts(v.puntos)} pts)`;
  const mano = v.a_mano > 0 ? ` y tú anotas ${pts(v.a_mano)} pts de lo escrito a mano` : '';
  const hojas = v.hojas > 1 ? `, en ${v.hojas} hojas por estudiante` : '';
  const versiones = una ? '' : ` Hay ${vs.length} versiones (${vs.map((x) => x.etiqueta).join(', ')}): el teléfono reconoce cuál es cada hoja.`;
  return `${base}${mano}${hojas}.${versiones}`;
}
