/** borrador-logica.js — ¿se puede retomar lo guardado? Sin DOM ni almacenamiento (se prueba en Node). */

const esObjeto = v => !!v && typeof v === 'object' && !Array.isArray(v);
const preguntaSana = q => esObjeto(q) && typeof q.type === 'string' && !!q.type && esObjeto(q.data);

/**
 * Lee el texto guardado del borrador:
 *   null                    no hay nada guardado
 *   { danado: true }        hay algo, pero no se puede leer
 *   { borrador, perdidas }  se puede retomar; `perdidas` = preguntas ilegibles que se quitaron
 */
export function leerBorrador(texto) {
  if (texto === null || texto === undefined || texto === '') return null;
  let d;
  try { d = JSON.parse(texto); } catch (_) { return { danado: true }; }
  if (!esObjeto(d) || !esObjeto(d.meta) || !esObjeto(d.parse) || !Array.isArray(d.parse.questions)) return { danado: true };
  const sanas = d.parse.questions.filter(preguntaSana);
  const perdidas = d.parse.questions.length - sanas.length;
  if (perdidas && !sanas.length) return { danado: true };
  const compartido = esObjeto(d.parse.compartido_pendiente) ? d.parse.compartido_pendiente : undefined;
  return {
    borrador: {
      ...d,
      meta: { ...d.meta, filename: typeof d.meta.filename === 'string' && d.meta.filename ? d.meta.filename : 'evaluación' },
      parse: { ...d.parse, questions: sanas, answer_key: esObjeto(d.parse.answer_key) ? d.parse.answer_key : {}, compartido_pendiente: compartido },
    },
    perdidas,
    // De qué lugar venía cada una: las imágenes se guardan aparte, por posición.
    lugares: d.parse.questions.map((q, i) => (preguntaSana(q) ? i : -1)).filter(i => i >= 0),
  };
}
