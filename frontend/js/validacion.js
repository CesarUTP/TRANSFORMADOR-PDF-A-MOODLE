/**
 * validacion.js — qué le falta a una pregunta para poder generar el XML.
 *
 * Son las MISMAS reglas que backend/validator.py, aplicadas mientras el
 * docente edita: lo que aquí sale como problema es lo que haría fallar
 * "Generar XML". La validación que manda sigue siendo la del backend.
 *
 * Lógica pura: no toca el DOM ni el estado global, así se puede probar
 * sola (ver frontend/pruebas.html).
 */
import { findClozeBrackets, splitAnswers, splitOptions } from './util.js';
import { conMenosNormal, sinSeparadorDeMiles } from './numero-logica.js';
import { puntosEnMoodle } from './puntos.js';
import { ordenGuardado, repetido } from './editor/ordenar-logica.js';

/**
 * Puntos que el XML no escribiría tal cual: vacíos, negativos o, en «Completar», decimales o menos que sus espacios
 * (Moodle suma pesos enteros, mínimo uno por espacio). Antes se sustituían al generar y la pantalla decía otra cosa.
 * `undefined` = quien llama no trae puntos.
 */
function problemasDePuntos(q) {
  if (!q || q.points === undefined) return [];
  if (q.points === null || !Number.isFinite(Number(q.points))) return ['Escribe cuántos puntos vale (0 o más)'];
  const puntos = Number(q.points);
  if (puntos < 0) return ['Los puntos no pueden ser negativos'];
  if (q.type === 'cloze' && typeof q.data?.text === 'string') {
    const { huecos, enMoodle } = puntosEnMoodle(q.data.text, puntos);
    if (Math.abs(enMoodle - puntos) > 1e-9) return [`«Completar» vale puntos enteros, mínimo ${huecos} (uno por espacio): Moodle le daría ${enMoodle}`];
  }
  return [];
}

// ── Preguntas incompletas (revisión en vivo) ───────────────────────────
// Mismas reglas que el validador del backend (validator.py): lo que
// aquí se marca como incompleto es lo que haría fallar "Generar XML". Se
// revisa mientras el docente edita, no recién al generar el XML.
export function questionIssues(q, key) {
  const issues = [];
  const d = q.data || {};
  const ans = ((key && key.answer) || '').trim();
  if (q.type !== 'cloze' && !(d.stem || '').trim()) issues.push('Falta el enunciado');
  if (q.type === 'multichoice') {
    const opts = Object.values(d.options || {});
    const filled = opts.filter(o => (o || '').trim());
    if (filled.length < 2) issues.push('Faltan opciones (mínimo 2)');
    else if (filled.length < opts.length) issues.push('Hay una opción vacía');
    if (!ans) issues.push('Falta marcar la respuesta correcta');
  } else if (q.type === 'truefalse') {
    if (!/^(verdadero|falso)$/i.test(ans)) issues.push('Falta elegir Verdadero o Falso');
  } else if (q.type === 'matching') {
    const a = d.col_a || {}, b = d.col_b || {};
    const keys = Object.keys(a);
    const complete = keys.filter(k => (a[k] || '').trim() && (b[String.fromCharCode(96 + Number(k))] || '').trim());
    if (complete.length < keys.length) issues.push('Hay una pareja incompleta');
    if (complete.length < 2) issues.push('Faltan parejas (mínimo 2)');
  } else if (q.type === 'ordering') {
    const textos = Object.values(d.items || {}).map(t => String(t ?? '').trim());
    const llenos = textos.filter(Boolean).length;
    if (llenos < 2) issues.push('Faltan elementos (mínimo 2)');
    else if (llenos < textos.length) issues.push('Hay un elemento vacío');
    const doble = repetido(d.items);
    if (doble) issues.push(`El elemento «${doble.length > 40 ? `${doble.slice(0, 39)}…` : doble}» está dos veces: cambia uno`);
    if (!ordenGuardado(d.items, key)) issues.push('Falta confirmar el orden correcto');
  } else if (q.type === 'cloze') {
    // findClozeBrackets balancea los corchetes internos (una opción de
    // código como "arr[0]") — la regex manual que había antes se
    // detenía en el PRIMER "]" y desincronizaba este aviso en vivo del
    // resultado real que calcula el backend (ver RESULTADOS.md).
    const text = d.text || '';
    const blanks = findClozeBrackets(text);
    if (!blanks.length) issues.push('Faltan los espacios para completar');
    // Un espacio con una sola opción es de escribir, salvo que el docente esté armando una lista (`elegir`).
    const enLista = new Set(((key && key.huecos) || []).filter(h => h && h.elegir).map(h => h.letra));
    const cortos = blanks.filter(({ letter }) => enLista.has(letter.toUpperCase()));
    if (cortos.some(({ optionsRaw }) => splitOptions(optionsRaw).length === 0)) issues.push('Un espacio no tiene opciones');
    else if (cortos.length) issues.push('Un espacio para elegir tiene una sola opción (mínimo 2)');
    let cursor = 0, rest = '';
    blanks.forEach(({ start, end }) => { rest += text.slice(cursor, start); cursor = end; });
    rest += text.slice(cursor);
    if (!rest.trim()) issues.push('Falta el texto de la pregunta');
    // Un espacio sin respuesta en la clave: el documento no la traía y el
    // docente aún no la eligió (no se marca ninguna por su cuenta). Mismas
    // reglas que validator.py: la clave lleva "A. respuesta; B. respuesta".
    if (blanks.length) {
      const clave = {};
      for (const m of ans.matchAll(/([A-Za-z])[.:]\s*([^;\n]+)/g)) {
        const partes = splitAnswers(m[2]).filter(p => p.toUpperCase() !== 'SIN_RESPUESTA');
        if (partes.length) clave[m[1].toUpperCase()] = partes;
      }
      if (!Object.keys(clave).length && blanks.length === 1 && ans) {
        const solo = splitAnswers(ans);
        if (solo.length) clave[blanks[0].letter.toUpperCase()] = solo;
      }
      const sinMarca = [], sinEscribir = [];
      blanks.forEach(({ letter, optionsRaw }, i) => {
        const vacio = splitOptions(optionsRaw).filter(o => o.toUpperCase() !== 'SIN_RESPUESTA').length === 0;
        if (vacio && enLista.has(letter.toUpperCase())) return; // ya se avisó: sin opciones
        if (vacio) sinEscribir.push(i + 1);
        else if (!clave[letter.toUpperCase()]) sinMarca.push(i + 1);
      });
      if (sinEscribir.length) {
        issues.push(sinEscribir.length === 1
          ? `Falta la respuesta del espacio ${sinEscribir[0]}`
          : `Falta la respuesta de los espacios ${sinEscribir.join(', ')}`);
      }
      if (sinMarca.length) {
        issues.push(sinMarca.length === 1
          ? `Falta marcar la respuesta correcta del espacio ${sinMarca[0]}`
          : `Falta marcar la respuesta correcta de los espacios ${sinMarca.join(', ')}`);
      }
    }
  } else if (q.type === 'shortanswer') {
    if (!ans) issues.push('Falta la respuesta');
  } else if (q.type === 'numerical') {
    if (!ans) issues.push('Falta la respuesta');
    else if (isNaN(Number(conMenosNormal(ans).replace(',', '.')))) {
      const sin = sinSeparadorDeMiles(ans);
      issues.push(sin ? `La respuesta debe ser un número: escríbelo sin separador de miles (${sin})` : 'La respuesta debe ser un número');
    }
  }
  problemasDePuntos(q).forEach(x => issues.push(x));
  return issues;
}

/**
 * ¿Entre lo que le falta a la pregunta está LA RESPUESTA (no el enunciado ni las
 * opciones)? Es cuando la clave del documento no la traía: ahí se ofrece
 * «Sugerir respuesta con IA». Una respuesta que existe pero no es un número no cuenta.
 */
export function faltaRespuesta(issues) {
  return (issues || []).some(m => /^Falta (?:marcar la respuesta|elegir Verdadero|la respuesta|confirmar el orden)/.test(m));
}
