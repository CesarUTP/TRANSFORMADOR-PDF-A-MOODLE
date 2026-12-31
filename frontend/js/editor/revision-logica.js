/**
 * revision-logica.js — la parte de «Ayuda de Cato» que no toca el DOM (se prueba en Node). La interfaz vive en
 * cato-editor.js y en resultado.js (tiempo y exigencia de la pantalla final).
 *
 *   · huellaRevision: lo que tenía la pregunta cuando Cato revisó su clave. Si el docente cambia el enunciado, las
 *     opciones o la respuesta, la revisión ya no vale y sus frases de «Revisar» desaparecen solas.
 *   · minutosDePregunta / minutosDeEvaluacion: cuánto suele tomar contestar (las mismas cifras que usa Cato al crear,
 *     backend/asistente_ia.py MINUTOS_POR_TIPO; completar y emparejamiento según sus espacios y parejas).
 *   · repartoDeNiveles: cuántas preguntas piden recordar o comprender (bajo), aplicar (medio) o más (alto).
 *   · vistaDePregunta: la pregunta que propone «Reescribir en otro tipo», lista para mostrarla antes de aceptarla.
 */

import { findClozeBrackets } from '../util.js';
import { filasDe } from './ordenar-logica.js';

// MISMAS cifras que backend/asistente_ia.py (MINUTOS_POR_TIPO y minutos_por_pregunta).
export const MINUTOS_POR_TIPO = { multichoice: 1.5, truefalse: 0.75, matching: 3, cloze: 2, shortanswer: 1.5, numerical: 4, essay: 10, ordering: 2.5 };
export const TRAMO_DE_NIVEL = { recordar: 'bajo', comprender: 'bajo', aplicar: 'medio', analizar: 'alto', evaluar: 'alto', crear: 'alto' };

const contar = (o) => (o && typeof o === 'object' ? Object.values(o).filter(v => String(v ?? '').trim()).length : 0);

/** Un número corto que identifica el texto (djb2): la huella no guarda el examen entero en el borrador. */
function hash(texto) {
  let h = 5381;
  for (let i = 0; i < texto.length; i++) h = ((h * 33) ^ texto.charCodeAt(i)) >>> 0;
  return h.toString(36);
}

/** La huella de lo que Cato revisó: enunciado, opciones y respuesta (no los puntos ni la retroalimentación). */
export function huellaRevision(q, clave) {
  const d = (q && q.data) || {};
  const k = clave || {};
  return hash(JSON.stringify([q && q.type, d.stem || '', d.text || '', d.contexto || '', d.options || {},
    k.answer ?? '', k.correct_idx || [], ...(d.items ? [d.items] : []), ...(d.col_a ? [d.col_a, d.col_b, k.pairs || {}] : []), ...(k.huecos ? [k.huecos] : [])]));
}

/** Las frases de la revisión que siguen valiendo para la pregunta tal como está ahora. */
export function frasesVigentes(revision, huella) {
  if (!revision || typeof revision !== 'object' || revision.huella !== huella || !Array.isArray(revision.frases)) return [];
  return revision.frases.filter(f => typeof f === 'string' && f);
}

/** Minutos que suele tomar UNA pregunta. `espacios`, `parejas` y `elementos` cuentan los de esa pregunta. */
export function minutosDePregunta(tipo, { espacios = 0, parejas = 0, elementos = 0 } = {}) {
  if (tipo === 'cloze' && espacios > 0) return 0.5 + 0.6 * espacios;
  if (tipo === 'matching' && parejas > 0) return 0.5 + 0.5 * parejas;
  if (tipo === 'ordering' && elementos > 0) return 0.5 + 0.4 * elementos;
  return MINUTOS_POR_TIPO[tipo] ?? 1.5;
}

/** Espacios de un «Completar» ({A: …} o el texto con [A: …]) y parejas de un emparejamiento. */
export function tamanoDe(q, contarEspacios = () => 0) {
  const d = (q && q.data) || {};
  if (q && q.type === 'cloze') return { espacios: contarEspacios(d.text || '') };
  if (q && q.type === 'matching') return { parejas: contar(d.col_a) };
  if (q && q.type === 'ordering') return { elementos: contar(d.items) };
  return {};
}

/** Los minutos de toda la evaluación, redondeados a 5 como en Cato (mínimo 5). */
export function minutosDeEvaluacion(preguntas, contarEspacios = () => 0) {
  const total = (preguntas || []).reduce((s, q) => s + minutosDePregunta(q && q.type, tamanoDe(q, contarEspacios)), 0);
  if (!total) return 0;
  return Math.max(5, Math.round(total / 5) * 5);
}

/** «unos 45 minutos», «unas 2 horas», «1 hora y 15 minutos». */
export function textoDeMinutos(minutos) {
  const m = Math.round(Number(minutos) || 0);
  if (m <= 0) return '';
  if (m < 60) return `unos ${m} minutos`;
  const h = Math.floor(m / 60), r = m % 60;
  const horas = h === 1 ? '1 hora' : `${h} horas`;
  if (!r) return h === 1 ? 'una hora' : `unas ${horas}`;
  return `${horas} y ${r} minutos`;
}

/** {bajo, medio, alto, sin} con los niveles de Cato ({num: nivel}) de las preguntas `nums`. */
export function repartoDeNiveles(niveles, nums) {
  const r = { bajo: 0, medio: 0, alto: 0, sin: 0 };
  (nums || []).forEach(n => {
    const tramo = TRAMO_DE_NIVEL[(niveles || {})[String(n)]];
    r[tramo || 'sin']++;
  });
  return r;
}

/** La frase que resume la exigencia: «La mitad pide aplicar o más (6 de 12)». */
export function fraseDeExigencia(reparto) {
  const clasificadas = reparto.bajo + reparto.medio + reparto.alto;
  if (!clasificadas) return '';
  const altas = reparto.medio + reparto.alto;
  const pct = Math.round((100 * altas) / clasificadas);
  return `${pct} % pide aplicar, analizar o evaluar (${altas} de ${clasificadas})`;
}

/** Lo que Cato comprobó al crear: «Cato resolvió las 30 aparte: 29 confirmadas y 1 sin marcar, para que decidas.» */
export function fraseDeComprobadas(c) {
  const n = (x) => (Number.isInteger(x) && x > 0 ? x : 0);
  const total = n(c && c.total), confirmadas = n(c && c.confirmadas), sinMarcar = n(c && c.sin_marcar), cambiadas = n(c && c.cambiadas);
  if (!total) return '';
  const resto = Math.max(0, total - confirmadas - sinMarcar);
  const dichas = [
    confirmadas && `${confirmadas} ${confirmadas === 1 ? 'confirmada' : 'confirmadas'}`,
    resto && `${resto} para revisar`,
    sinMarcar && `${sinMarcar} sin marcar, para que decidas`,
  ].filter(Boolean);
  const frase = confirmadas === total
    ? (total === 1 ? 'La resolvió otra vez aparte y confirmó su respuesta.' : `Resolvió otra vez las ${total} aparte y confirmó todas las respuestas.`)
    : `Resolvió otra vez ${total === 1 ? 'la pregunta' : `las ${total}`} aparte: ${dichas.length > 1 ? `${dichas.slice(0, -1).join(', ')} y ${dichas.at(-1)}` : dichas[0]}.`;
  return frase + (cambiadas ? ` Escribió de nuevo ${cambiadas} que no pudo confirmar.` : '');
}

/** Cuántas preguntas quedaron en cada estado después de «Revisar la clave». */
export function resumenDeRevision(resultados) {
  const r = { coincide: 0, otra: 0, defendible: 0, ambigua: 0, sin_clave: 0, sin_comprobar: 0 };
  (resultados || []).forEach(x => { if (x && x.estado in r) r[x.estado]++; });
  r.revisar = r.otra + r.defendible + r.ambigua;
  r.comprobadas = r.coincide + r.revisar;
  return r;
}

/** El texto del resumen de la revisión (para el panel y el aviso). */
export function textoDeRevision(r, otrosTipos = 0) {
  const pl = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
  const partes = [];
  if (r.comprobadas) {
    partes.push(r.revisar
      ? `Cato contestó ${pl(r.comprobadas, 'pregunta', 'preguntas')} por su cuenta: ${pl(r.revisar, 'quedó para revisar', 'quedaron para revisar')}.`
      : `Cato contestó ${pl(r.comprobadas, 'pregunta', 'preguntas')} por su cuenta y ${r.comprobadas === 1 ? 'coincide' : 'todas coinciden'}.`);
  }
  if (r.sin_clave) partes.push(`${pl(r.sin_clave, 'no tiene', 'no tienen')} respuesta: usa «Sugerir respuesta».`);
  if (r.sin_comprobar) partes.push(`${pl(r.sin_comprobar, 'no se pudo', 'no se pudieron')} comprobar: vuelve a intentarlo.`);
  if (otrosTipos) partes.push(`${otrosTipos === 1 ? 'La de desarrollo la califica' : `Las ${otrosTipos} de desarrollo las califica`} una persona: no se comprueba${otrosTipos === 1 ? '' : 'n'}.`);
  return partes.join(' ');
}

/**
 * Lo que se muestra de una pregunta propuesta por Cato (forma del editor: {type, data} y su clave):
 * {enunciado, items: [{etiqueta, texto, correcta}], respuesta, rubrica}.
 */
export function vistaDePregunta(p, clave) {
  const d = (p && p.data) || {};
  const k = clave || {};
  const tipo = p && p.type;
  const vista = { enunciado: String(d.stem || ''), items: [], respuesta: '', rubrica: '' };
  if (tipo === 'multichoice') {
    const letras = Object.keys(d.options || {}).sort();
    const idx = Array.isArray(k.correct_idx) ? k.correct_idx : null;
    const partes = String(k.answer || '').split(' | ').map(t => t.trim()).filter(Boolean);
    vista.items = letras.map((L, i) => ({ etiqueta: L, texto: String(d.options[L] ?? ''),
      correcta: idx ? idx.includes(i) : partes.includes(String(d.options[L] ?? '').trim()) }));
  } else if (tipo === 'matching') {
    const A = d.col_a || {}, B = d.col_b || {}, P = k.pairs || {};
    const usadas = new Set();
    Object.keys(A).sort((x, y) => Number(x) - Number(y)).forEach(n => {
      const L = String(P[n] || '').toLowerCase();
      usadas.add(L);
      vista.items.push({ etiqueta: n, texto: `${A[n]} → ${B[L] ?? '(sin pareja)'}`, correcta: false });
    });
    Object.keys(B).sort().filter(L => !usadas.has(L) && String(B[L] || '').trim())
      .forEach(L => vista.items.push({ etiqueta: '+', texto: `Opción de más: ${B[L]}`, correcta: false }));
  } else if (tipo === 'cloze') {
    const texto = String(d.text || '');
    let limpio = '', desde = 0;
    findClozeBrackets(texto).forEach(b => { limpio += texto.slice(desde, b.start) + `[${b.letter}]`; desde = b.end; });
    vista.enunciado = limpio + texto.slice(desde);
    (Array.isArray(k.huecos) ? k.huecos : []).forEach(h => {
      const ok = Array.isArray(h.correct_idx) ? h.correct_idx : [];
      (h.options || []).forEach((o, i) => vista.items.push({ etiqueta: String(h.letra || ''), texto: String(o), correcta: ok.includes(i) }));
    });
  } else if (tipo === 'ordering') {
    // En su orden correcto, numerados; sin orden, como están.
    const { filas, fijado } = filasDe(d.items || {}, k);
    vista.items = filas.map((f, i) => ({ etiqueta: fijado ? String(i + 1) : '–', texto: f.texto, correcta: false, letra: f.letra }));
  } else if (tipo === 'essay') {
    vista.rubrica = String(d.info_calificador || '');
  } else {
    vista.respuesta = String(k.answer || '');
  }
  return vista;
}

/** Lo marcado en «Dame otra» ([[grupo, valor], …]) y lo escrito, como lo espera el servidor. */
export function pedidoDeOtra(marcadas, texto = '') {
  const m = Object.fromEntries(marcadas || []);
  const p = {};
  if (m.recurso) p.recurso = m.recurso;
  if (m.cambio) p.cambio = m.cambio;
  if (m.corta) p.corta = true;
  const t = String(texto || '').replace(/\s+/g, ' ').trim();
  if (t) p.texto = t.slice(0, 240);
  return p;
}
