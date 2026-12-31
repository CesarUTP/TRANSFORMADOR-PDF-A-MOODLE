/**
 * calidad.js — avisos de calidad de las preguntas (IA asistida, 2.0), SIN IA.
 *
 * Detecta, con reglas fijas y sin llamar a nadie:
 *   · preguntas duplicadas o casi duplicadas (mismo enunciado y opciones);
 *   · opciones repetidas, o una opción correcta que también aparece como incorrecta;
 *   · opciones que dependen de su posición («todas las anteriores», «A y B»): se avisa de que
 *     esa pregunta no se mezclará;
 *   · emparejamientos con elementos repetidos; huecos de «Completar» con opciones iguales;
 *   · preguntas de opción múltiple con TODAS las opciones marcadas como correctas.
 *
 * Son avisos, no errores: nunca bloquean nada ni cambian una respuesta. Lógica
 * pura (sin DOM): se prueba en Node (pruebas.js).
 */

import { avisoDeMilesAmbiguo } from '../numero-logica.js';
import { tieneFormato } from './texto-rico-logica.js';

const sinTildes = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '');

/**
 * Texto comparable de un ENUNCIADO: minúsculas, sin tildes, sin los signos de puntuación del
 * español, espacios colapsados. Los OPERADORES se conservan («x | y» ≠ «x || y», «≤» ≠ «≥»):
 * en un examen de programación o de matemáticas son lo que distingue una pregunta de otra.
 */
export function normalizar(t) {
  return sinTildes(t).toLowerCase().replace(/[¿?¡!.,;:"“”«»'()]/g, ' ').replace(/\s+/g, ' ').trim();
}

/** Texto de una OPCIÓN para ver si dos dicen lo mismo: solo minúsculas y espacios (con tildes y signos). */
// ¿Dos opciones dicen lo mismo? Iguales si solo cambian los espacios, el punto final, la mayúscula inicial o la forma de
// escribir un producto. «True» y «true», o «el martes» y «el Martes», son opciones distintas. La misma regla que
// comparar_respuestas.huella_opcion (Python); las dos se prueban con tests/casos_opciones.json.
const _PALABRA = '\\p{L}\\p{N}_';
export function normalizarOpcion(texto) {
  const bruto = String(texto ?? '').normalize('NFC').replace(/\u2212/g, '-').replace(/\\[()]|[`$]/g, '');
  const limpio = bruto.replace(/\\(?:cdot|times|left|right|quad|text|mathrm|displaystyle|[,;!: ])|(?<!\*)\*(?!\*)|[{}·×]/g, ' ').split(/\s+/).filter(Boolean).join(' ')
    || bruto.split(/\s+/).filter(Boolean).join(' ');
  const t = limpio.replace(new RegExp(` (?=[^${_PALABRA}\\s])|(?<=[^${_PALABRA}\\s]) `, 'gu'), '').replace(/(?<=[^.;])[.;]$/, '');
  return ['true', 'false', 'none', 'null'].includes(t.toLowerCase()) ? t : t.slice(0, 1).toLowerCase() + t.slice(1);
}

const palabras = (t) => new Set(normalizar(t).split(' ').filter(Boolean));

function parecido(A, B) {
  if (!A.size || !B.size) return 0;
  let comunes = 0;
  A.forEach(p => { if (B.has(p)) comunes++; });
  return comunes / (A.size + B.size - comunes);
}

/** Parecido entre dos textos (0 a 1): palabras en común sobre palabras en total. */
export function similitud(a, b) {
  return parecido(palabras(a), palabras(b));
}

/** Cuánto se parecen el enunciado y las opciones de dos preguntas para llamarlas duplicadas. */
export const UMBRAL_DUPLICADA = 0.85;

function firma(q) {
  const d = q.data || {};
  const base = q.type === 'cloze' ? String(d.text || '').replace(/\[[A-Za-z]:[^\]]*\]/g, ' ') : String(d.stem || '');
  const opciones = q.type === 'multichoice' ? Object.values(d.options || {}).map(normalizar).sort().join(' ')
    : q.type === 'matching' ? Object.values(d.col_a || {}).map(normalizar).sort().join(' ')
      : q.type === 'ordering' ? Object.values(d.items || {}).map(normalizar).sort().join(' ') : '';
  // Preguntas de enunciados compartidos DISTINTOS no son repetidas aunque pregunten lo mismo de cada uno.
  return { base, opciones, contexto: normalizar(d.contexto) };
}

// La MISMA regla con la que el XML y el papel deciden no mezclar (OPCION_POSICIONAL, backend/answer_matching.py, donde
// se explica): solo cuentan las opciones que hablan de las demás («Todas las anteriores», «A y B»), no las que traen
// esas palabras («los puntos A y B», «una opción a considerar»). Las dos se prueban con tests/casos_posicionales.json.
const _LAS_OPCIONES = 'opciones|opci[oó]n|respuestas|respuesta|alternativas|alternativa|afirmaciones|afirmaci[oó]n|incisos|inciso|literales|literal';
const _JUICIO = '(?:in)?correct[ao]s?|verdader[ao]s?|fals[ao]s?|(?:in)?v[aá]lid[ao]s?|ciert[ao]s?|acertad[ao]s?|bien|mal|correct|incorrect|true|false|right|wrong';
const _FIN = `(?=\\s*(?:$|[.,;:()]|(?:no\\s+)?(?:son|es|est[aá]n|est[aá]|are|is)\\s+(?:${_JUICIO})(?![\\p{L}\\p{N}_])|(?:menos|excepto|salvo|except)(?![\\p{L}\\p{N}_])))`;
const _CUANTAS = '(?:todas|todos|ninguna|ninguno|cualquiera|algunas?|algunos?|ambas|ambos|solo|s[oó]lo|solamente|[uú]nicamente|(?:m[aá]s\\s+de\\s+)?un[ao]|dos|tres)';
const _LETRA = '\\(?[A-J]\\)?(?![\\p{L}\\p{N}_])';
const _ENTRE_LETRAS = '(?:\\s*,\\s*(?:(?:y|e|o|and|or)\\s+)?|\\s+(?:y|e|o|u|ni|como|and|or)\\s+)';
export const DEPENDE_DEL_ORDEN = new RegExp(
  // «Todas las anteriores», «Ninguna de las opciones anteriores», «Las dos anteriores», «La anterior», «Todas las demás»
  `^\\s*(?:${_CUANTAS}\\s+)?(?:de\\s+)?(?:(?:las|los|la|el)\\s+)?(?:(?:dos|tres|cuatro)\\s+)?(?:(?:${_LAS_OPCIONES})\\s+)?(?:anteriores|anterior|de\\s+arriba|dem[aá]s)${_FIN}`
  // …también al final de una frase: «No es ninguna de las anteriores», «La combinación de las dos anteriores»
  + `|(?<![\\p{L}\\p{N}_])(?:todas|todos|ninguna|ninguno|cualquiera|dos|tres)\\s+(?:de\\s+)?(?:(?:las|los)\\s+)?anteriores\\s*\\.?\\s*$`
  // «Todas las opciones», «Ambas respuestas son correctas», «Ambas», «Las dos», «Las dos primeras»
  + `|^\\s*(?:todas|todos|ninguna|ninguno|ambas|ambos)\\s+(?:de\\s+)?(?:(?:las|los)\\s+)?(?:(?:dos|tres|cuatro)\\s+)?(?:${_LAS_OPCIONES})${_FIN}`
  + `|^\\s*(?:ambas|ambos|(?:las|los)\\s+(?:dos|tres)(?:\\s+(?:primeras|primeros|[uú]ltimas|[uú]ltimos))?)${_FIN}`
  // «A y B», «A, B y C», «Solo la A», «Las opciones A y C son correctas», «Ni A ni B», «Todas menos la C»
  + `|^\\s*(?:(?:tanto|ni|both|only|either|neither)\\s+)?${_LETRA}(?:${_ENTRE_LETRAS}${_LETRA})+${_FIN}`
  + `|^\\s*(?:solo|s[oó]lo|solamente|[uú]nicamente|only)\\s+(?:(?:las|los|la|el)\\s+)?(?:(?:${_LAS_OPCIONES})\\s+)?${_LETRA}(?:${_ENTRE_LETRAS}${_LETRA})*${_FIN}`
  + `|^\\s*(?:todas|todos)\\s+(?:menos|excepto|salvo)\\s+(?:(?:la|el|las|los)\\s+)?${_LETRA}`
  // «la opción C», «los incisos a y c»: nombradas así, en cualquier parte (pero no «una opción a considerar»)
  + `|(?<![\\p{L}\\p{N}_])(?:opciones|opci[oó]n|incisos|inciso|literales|literal|alternativas|alternativa|respuestas|respuesta)\\s+${_LETRA}(?:${_ENTRE_LETRAS}${_LETRA})+`
  + `|(?<![\\p{L}\\p{N}_])(?:opci[oó]n|incisos|inciso|literal|alternativa|respuesta)\\s+${_LETRA}${_FIN}`
  // En inglés
  + `|^\\s*(?:all|none|both|any|neither)\\s+of\\s+(?:the\\s+)?(?:above|previous|(?:other\\s+|above\\s+)?(?:options|answers|choices))${_FIN}(?!-)`
  + `|^\\s*(?:both|neither)${_FIN}`, 'iu');
// Un enunciado que cita una opción por su letra: «la opción B», «el inciso a)»; no «la respuesta a la pregunta».
const POSICION = /(?<![\p{L}\p{N}_])(?:[Oo]pci[oó]n|[Rr]espuesta|[Aa]lternativa|[Ii]nciso|[Ll]iteral)\s+(?:[A-J](?![\p{L}\p{N}_+#])|[a-j]\)|[b-df-j](?![\p{L}\p{N}_])|[ae](?=\s*(?:$|[.,;:?])))/u;

// «Primero, se lava…», «Paso 2: …»: el propio elemento dice en qué lugar va.
const DELATA_EL_ORDEN = /^(primero|segundo|tercero|luego|después|finalmente|por último|paso \d{1,2})\s*[,:.]/i;

function opcionesRepetidas(opciones) {
  const vistas = new Map();
  const dobles = [];
  Object.entries(opciones || {}).forEach(([letra, texto]) => {
    const n = normalizarOpcion(texto);
    if (!n) return;
    if (vistas.has(n)) dobles.push([vistas.get(n), letra]);
    else vistas.set(n, letra);
  });
  return dobles;
}

/**
 * `questions` y `answerKey` como los entrega collectEditorData(). `conImagen[i]` dice si la
 * pregunta i tiene imágenes: dos preguntas con enunciados genéricos («Observa el programa…»)
 * que se distinguen por su imagen NO se comparan. Devuelve un arreglo (una entrada por
 * pregunta, en orden) con la lista de avisos de cada una.
 */
export function detectarProblemas(questions, answerKey = {}, { conImagen = [] } = {}) {
  const qs = Array.isArray(questions) ? questions : [];
  const avisos = qs.map(() => []);

  qs.forEach((q, i) => {
    const d = (q && q.data) || {};
    if (q.type === 'multichoice') {
      const opciones = d.options || {};
      const dobles = opcionesRepetidas(opciones);
      if (dobles.length) {
        const [a, b] = dobles[0];
        avisos[i].push(`Las opciones ${a} y ${b} dicen lo mismo`);
      }
      // Si solo una opción se ve distinta (negrita, código…), el estudiante la elige sin saber la respuesta.
      const letrasDeOpcion = Object.keys(opciones);
      const conFormato = letrasDeOpcion.filter(l => d.rico?.options?.[l] && tieneFormato(d.rico.options[l]));
      if (conFormato.length === 1 && letrasDeOpcion.length > 1) {
        avisos[i].push(`Solo la opción ${conFormato[0]} lleva formato: puede delatar la respuesta`);
      } else if (conFormato.length === letrasDeOpcion.length - 1 && letrasDeOpcion.length > 2) {
        avisos[i].push(`Solo la opción ${letrasDeOpcion.find(l => !conFormato.includes(l))} no lleva formato: puede delatar la respuesta`);
      }
      const posicionales = Object.entries(opciones).filter(([, t]) => DEPENDE_DEL_ORDEN.test(String(t)));
      if (posicionales.length) {
        avisos[i].push(`La opción ${posicionales[0][0]} habla de las demás: las opciones de esta pregunta no se mezclarán`);
      } else if (POSICION.test(String(d.stem || ''))) {
        avisos[i].push('El enunciado cita una opción por su letra, y Moodle las mezcla');
      }
      const clave = (answerKey || {})[q.num] || {};
      const marcadas = Array.isArray(clave.correct_idx) ? clave.correct_idx : [];
      const total = Object.keys(opciones).length;
      if (total >= 2 && marcadas.length === total) avisos[i].push('Todas las opciones están marcadas como correctas');
      // Una opción marcada correcta que otra, sin marcar, repite
      const letras = Object.keys(opciones).sort();
      const correctas = new Set(marcadas.map(k => letras[k]).filter(Boolean));
      dobles.forEach(([a, b]) => {
        if (correctas.has(a) !== correctas.has(b)) avisos[i].push(`La opción ${correctas.has(a) ? a : b} es correcta pero ${correctas.has(a) ? b : a} dice lo mismo y no lo es`);
      });
    } else if (q.type === 'matching') {
      const dobleB = opcionesRepetidas(d.col_b);
      if (dobleB.length) avisos[i].push(`La columna B repite un elemento (${dobleB[0][0]} y ${dobleB[0][1]})`);
      const dobleA = opcionesRepetidas(d.col_a);
      if (dobleA.length) avisos[i].push(`La columna A repite un elemento (${dobleA[0][0]} y ${dobleA[0][1]})`);
    } else if (q.type === 'ordering') {
      const textos = Object.values(d.items || {}).map(t => String(t ?? '').trim()).filter(Boolean);
      if (textos.length === 2) avisos[i].push('Con dos elementos, la mitad acierta sin saber: agrega otro');
      const delata = textos.map(t => DELATA_EL_ORDEN.exec(t)).find(Boolean);
      if (delata) avisos[i].push(`Un elemento empieza con «${delata[1]}»: delata su lugar`);
    } else if (q.type === 'numerical') {
      const aviso = avisoDeMilesAmbiguo(((answerKey || {})[q.num] || {}).answer);
      if (aviso) avisos[i].push(aviso);
    } else if (q.type === 'cloze') {
      const huecos = ((answerKey || {})[q.num] || {}).huecos;
      if (Array.isArray(huecos)) {
        huecos.forEach((h, k) => {
          const rep = opcionesRepetidas(Object.fromEntries((h.options || []).map((o, j) => [String(j + 1), o])));
          if (rep.length) avisos[i].push(`El espacio ${k + 1} tiene opciones repetidas`);
        });
      }
    }
  });

  // Duplicadas: cada pareja se avisa en las DOS preguntas, con el número de la otra.
  // Los conjuntos de palabras se arman UNA vez por pregunta: esto corre tras cada pausa al
  // escribir y con 150 preguntas son ~11 000 parejas.
  // Son duplicadas si el enunciado Y las opciones se parecen (con el mismo enunciado y
  // opciones distintas, o con distinto enunciado, son preguntas diferentes).
  const firmas = qs.map(firma);
  const base = firmas.map(f => palabras(f.base));
  const opciones = firmas.map(f => palabras(f.opciones));
  for (let i = 0; i < qs.length; i++) {
    for (let j = i + 1; j < qs.length; j++) {
      if (qs[i].type !== qs[j].type || conImagen[i] || conImagen[j] || firmas[i].contexto !== firmas[j].contexto) continue;
      if (base[i].size < 2 || parecido(base[i], base[j]) < UMBRAL_DUPLICADA) continue;
      if ((opciones[i].size || opciones[j].size) && parecido(opciones[i], opciones[j]) < UMBRAL_DUPLICADA) continue;
      avisos[i].push(`Parece repetida con la pregunta ${qs[j].num}`);
      avisos[j].push(`Parece repetida con la pregunta ${qs[i].num}`);
    }
  }
  return avisos;
}
