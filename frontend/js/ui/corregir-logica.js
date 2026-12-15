/** corregir-logica.js — los textos de «Calificar con el celular» (sin DOM). */

import { codigosDelGrupo } from '../grupos-logica.js';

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

/** Las casillas de grupos: [{id, rotulo, marcado}], primero los de la materia de la evaluación, que salen marcados. */
export function gruposDeEntrada(todos, materiaId) {
  const suyos = (g) => materiaId != null && g.materia_id === Number(materiaId);
  return [...(todos || [])].sort((a, b) => suyos(b) - suyos(a)).map((g) => ({
    id: g.id, marcado: suyos(g),
    rotulo: [g.materia, [g.nombre, codigosDelGrupo(g)].filter(Boolean).join(' · '), `${g.estudiantes} estudiante${g.estudiantes === 1 ? '' : 's'}`].filter(Boolean).join(' — '),
  }));
}

/** «Código 2 de 3: lista de estudiantes», cuando no todo cabe en uno. */
export function rotuloDeCodigo(codigos, i) {
  if (!codigos || codigos.length < 2) return '';
  const partes = codigos.filter((c) => c.parte).length;
  const que = codigos[i].parte ? `la evaluación, parte ${i + 1} de ${partes}` : codigos[i].clave ? 'la evaluación' : 'lista de estudiantes';
  return `Código ${i + 1} de ${codigos.length}: ${que}`;
}
