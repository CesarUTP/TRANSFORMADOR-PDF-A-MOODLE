/**
 * grupos-logica.js — los textos de la sección «Grupos» (3.20). Puro: sin DOM (lo prueba test_frontend.mjs).
 */
const uno = (n, singular, plural) => `${n} ${n === 1 ? singular : plural}`;

/** «31 estudiantes · 2 retiros · 31 con correo de Moodle». */
export function textoDelGrupo(g) {
  const partes = [uno(g.estudiantes, 'estudiante', 'estudiantes')];
  if (g.retirados) partes.push(uno(g.retirados, 'retiro', 'retiros'));
  partes.push(g.con_correo ? `${g.con_correo} con correo de Moodle` : 'sin correos de Moodle');
  return partes.join(' · ');
}

/** El resumen de cruzar la exportación de Moodle con la lista. */
export function textoDelCruce({ cruzados, total }) {
  if (cruzados === total) return total === 1 ? 'Encontré el correo del único estudiante de la lista.' : `Encontré el correo de los ${total} estudiantes de la lista.`;
  return `Encontré el correo de ${cruzados} de ${total} estudiantes de la lista.`;
}
