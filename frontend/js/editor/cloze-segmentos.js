/**
 * cloze-segmentos.js — del texto "[A: opt1 / opt2]" de una pregunta de
 * completar (más la respuesta guardada en la clave) a la lista de segmentos
 * que dibuja el constructor visual, y de vuelta (texto + clave + huecos).
 * Lógica pura, sin DOM: se prueba sola (ver frontend/pruebas.html).
 *
 * Una opción cuyo propio texto lleva " / " ("10 / 2") o " | " ("x | y") no se
 * puede recuperar del texto unido. Por eso la clave guarda además la
 * estructura de cada hueco (answer_key[n].huecos, ver backend/modelo.py):
 *   [{ letra: 'A', options: ['10 / 2', '5'], correct_idx: [1] }]
 * con las opciones como LISTA y las correctas por posición (base 0). Se usa
 * solo si concuerda con el texto del enunciado y con la clave; si falta (un
 * historial o un borrador viejo) se parte el texto como siempre.
 *
 * Un espacio con una sola opción, la correcta, no se elige: el estudiante
 * ESCRIBE la respuesta (segmento con `escribir: true`; en Moodle,
 * SHORTANSWER). Si el docente está armando una lista y todavía tiene menos de
 * dos opciones, el hueco lleva `elegir: true` para no confundirse con uno así.
 */
import { findClozeBrackets, splitAnswers, splitOptions } from '../util.js';
import { cortar, desdePlano, plano, tieneFormato, unir } from './texto-rico-logica.js';

const colapsar = (t) => String(t || '').split(/\s+/).filter(Boolean).join(' ');

/** Índices sin repetir, o null si no sirven (no es lista, vacía, o fuera de 0..n-1). */
export function indicesUtilizables(indices, n) {
  if (!Array.isArray(indices) || !indices.length) return null;
  const out = [];
  for (const i of indices) {
    if (!Number.isInteger(i) || i < 0 || i >= n) return null;
    if (!out.includes(i)) out.push(i);
  }
  return out;
}

/**
 * Lo que la estructura `huecos` de la clave dice del hueco `letra` cuyo texto
 * entre corchetes es `optionsRaw`: { options, indices } (indices = null si no
 * valen o la clave no los respalda), o null si no hay estructura utilizable
 * para ese hueco. Misma regla que backend/modelo.py:_hueco_de_estructura.
 */
export function huecoDeEstructura(huecos, letra, optionsRaw, keyAnswer) {
  if (!Array.isArray(huecos)) return null;
  const h = huecos.find(x => x && typeof x.letra === 'string' && x.letra.toUpperCase() === String(letra).toUpperCase()
    && Array.isArray(x.options) && x.options.every(o => typeof o === 'string'));
  if (!h) return null;
  if (String(optionsRaw || '').trim() !== h.options.join(' / ')) return null;
  let indices = indicesUtilizables(h.correct_idx, h.options.length);
  if (indices && !colapsar(keyAnswer).includes(colapsar(`${h.letra.toUpperCase()}. ${indices.map(i => h.options[i]).join(' | ')}`))) {
    indices = null;
  }
  return { options: h.options.slice(), indices, ...(h.elegir === true && { elegir: true }) };
}

// Convierte el texto crudo "[A: opt1 / opt2]" (+ la respuesta guardada
// en la clave) en una lista ordenada de segmentos {type:'text', value}
// y {type:'blank', options, correctIndices, multi}. Un espacio "multi"
// permite marcar más de una opción como correcta (Moodle MULTIRESPONSE_S,
// casillas) en vez de una sola (MULTICHOICE_S, opción única).
// Si la clave no trae la respuesta de un espacio, `correctIndices` queda
// VACÍO: nunca se marca una opción por su cuenta (sin marca en el documento
// no se inventa respuesta). El docente tiene que elegirla; mientras tanto
// el espacio se ve como incompleto (ver questionIssues).
export function parseClozeSegments(text, keyAnswer, huecos = null, rico = null) {
  // El formato solo se reparte entre los fragmentos si su texto es EXACTAMENTE el de la pregunta.
  const doc = rico && plano(rico) === text ? rico : null;
  const fragmento = (desde, hasta) => ({ type: 'text', value: text.slice(desde, hasta), ...(doc && { rico: cortar(doc, desde, hasta) }) });
  const keyMap = {}; // letra -> [respuestas correctas...]
  if (keyAnswer) {
    const keySlotRegex = /([A-Za-z])[\.:]\s*([^;\n]+)/g;
    let km;
    while ((km = keySlotRegex.exec(keyAnswer)) !== null) {
      const parts = splitAnswers(km[2]);
      if (parts.length) keyMap[km[1].toUpperCase()] = parts;
    }
  }

  const brackets = findClozeBrackets(text);
  // Clave de un solo espacio sin letra ("vegetal" a secas): vale para ese
  // espacio, igual que hace el backend (validator.py).
  if (!Object.keys(keyMap).length && brackets.length === 1 && (keyAnswer || '').trim()) {
    const solo = splitAnswers(keyAnswer);
    if (solo.length) keyMap[brackets[0].letter.toUpperCase()] = solo;
  }

  const segments = [];
  let last = 0;
  brackets.forEach(({ start, end, letter: rawLetter, optionsRaw }) => {
    // Si el texto empieza por un espacio que está dentro de un bloque de código, un fragmento vacío lo recuerda.
    if (start > last || (start === 0 && doc && doc[0].t === 'codigo')) segments.push(fragmento(last, start));
    const letter = rawLetter.toUpperCase();
    const propio = huecoDeEstructura(huecos, letter, optionsRaw, keyAnswer);
    const options = propio ? propio.options : splitOptions(optionsRaw);
    const elegir = !!(propio && propio.elegir);
    if (options.length === 0) options.push(...(elegir ? ['', ''] : ['']));

    const wantedList = keyMap[letter] || [];
    let correctIndices = [];
    // Sin opciones, o con una sola que es la respuesta: el estudiante la escribe.
    const conModo = (seg) => {
      const una = seg.options.length === 1 && (!seg.options[0].trim() || seg.correctIndices.includes(0));
      return !elegir && una ? { ...seg, escribir: true } : seg;
    };
    if (propio && propio.indices) {
      // La clave trae las correctas por posición: no hay texto que partir.
      segments.push(conModo({ type: 'blank', options, correctIndices: propio.indices.slice(), multi: propio.indices.length > 1 }));
      last = end;
      return;
    }
    wantedList.forEach(wanted => {
      const idx = options.findIndex(o => o.toLowerCase() === wanted.toLowerCase());
      if (idx >= 0 && !correctIndices.includes(idx)) correctIndices.push(idx);
    });
    segments.push(conModo({ type: 'blank', options, correctIndices, multi: correctIndices.length > 1 }));
    last = end;
  });
  if (last < (text || '').length || segments.length === 0) {
    segments.push(fragmento(last, (text || '').length));
  }
  return segments;
}

/**
 * El camino de vuelta: de los segmentos del constructor (los mismos de
 * parseClozeSegments) al texto "[A: x / y]", la clave "A. x; B. y | z" y la
 * estructura de cada hueco ({ letra, options, correct_idx }) que viaja en
 * answer_key[n].huecos. Las opciones vacías (filas agregadas y nunca
 * completadas) se omiten; un hueco sin opción marcada no lleva respuesta en
 * la clave (no se elige una por el docente) pero sí su estructura, con
 * correct_idx vacío, para no perder sus opciones.
 */
export function construirClozeDesdeSegmentos(segments) {
  let text = '';
  let letterCode = 65; // 'A'
  const answerParts = [];
  const huecos = [];
  // Con formato en algún fragmento, además del texto se arma el documento entero (el texto sale de él).
  const conFormato = segments.some(s => s.rico);
  let doc = [];
  segments.forEach(seg => {
    if (seg.type === 'text') {
      text += seg.value;
      if (conFormato) doc = unir(doc, seg.rico || desdePlano(seg.value));
      return;
    }
    const letter = String.fromCharCode(letterCode++);
    const rawOpts = seg.options.map(o => o.trim());
    const opts = [];
    const nuevoIndice = new Map(); // posición en rawOpts -> posición en opts
    rawOpts.forEach((o, i) => { if (o.length > 0) { nuevoIndice.set(i, opts.length); opts.push(o); } });
    const correctIdx = [];
    seg.correctIndices.forEach(i => {
      if (nuevoIndice.has(i) && !correctIdx.includes(nuevoIndice.get(i))) correctIdx.push(nuevoIndice.get(i));
    });
    const hueco = `[${letter}: ${opts.join(' / ')}]`;
    text += hueco;
    // Un espacio dentro de un bloque de código es parte del código: no abre un renglón aparte.
    if (conFormato) doc = unir(doc, [doc.at(-1)?.t === 'codigo' ? { t: 'codigo', x: hueco } : { t: 'p', c: [{ x: hueco }] }]);
    if (correctIdx.length) answerParts.push(`${letter}. ${correctIdx.map(i => opts[i]).join(' | ')}`);
    huecos.push({ letra: letter, options: opts, correct_idx: correctIdx, ...(!seg.escribir && opts.length < 2 && { elegir: true }) });
  });
  const salida = { text, answer: answerParts.join('; '), huecos };
  if (conFormato && tieneFormato(doc)) Object.assign(salida, { text: plano(doc), rico: doc });
  return salida;
}
