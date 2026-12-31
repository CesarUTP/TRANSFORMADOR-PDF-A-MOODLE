/**
 * catedra-ia-logica.js — lógica pura de Cato (3.30): los cuatro pasos (Material · Temas · Cómo la quieres · Esto voy a
 * preguntar), lo que falta en cada uno, el reparto por tipo (el MISMO de backend/asistente_ia.py), «Tu toque», la
 * propuesta línea por línea, lo que se recuerda de cada materia («Como la última vez») y cómo se suman las preguntas
 * nuevas a las del editor. Sin DOM: lo prueban pruebas.js en Node y en el navegador.
 *
 * La idea de fondo (decidida con el docente el 22-dic-2026): lo que se puede elegir se pregunta CERRADO, para que el
 * pedido a la IA sea siempre coherente, y lo que hace propia la evaluación de cada docente va en «Tu toque»: hasta cinco
 * ideas escritas con sus palabras, que Cato devuelve como reglas claras para que él las confirme.
 *
 * Dos modos (se decide al abrir): «nueva» con el editor vacío, y «agregar» cuando la evaluación ya tiene preguntas
 * (`r.previas` = {tipo: n}). Al agregar no se pregunta qué evaluación es, la duración es la de la evaluación ENTERA y
 * los tipos ofrecen «Lo que le falta» (asistente_ia.reparto_complementario).
 */

export const MAX_PREGUNTAS = 75; // 3.13 (antes 60)
export const MAX_ARCHIVOS = 5;
export const PALABRAS_MIN_TEXTO = 30;
export const MAX_TEMAS = 12;       // los mismos topes que asistente_ia
export const MAX_IDEAS = 5;
export const LARGO_IDEA = 300;

// Los mismos tipos y en el mismo orden que el servidor (asistente_ia.TIPOS).
export const TIPOS = [
  ['multichoice', 'Selección múltiple'], ['truefalse', 'Verdadero o falso'], ['matching', 'Emparejamiento'],
  ['cloze', 'Completar'], ['shortanswer', 'Respuesta corta'], ['numerical', 'Numérica'], ['essay', 'Desarrollo'],
  ['ordering', 'Ordenar'],
];
export const NOMBRE_TIPO = Object.fromEntries(TIPOS);

// La forma de cada pregunta (los mismos valores y límites que asistente_ia.DETALLES_PREDETERMINADOS y LIMITES_DETALLE).
// «Opciones de más» del emparejamiento: respuestas de la derecha que no son pareja de ningún concepto (0 = ninguna).
// `etiqueta`: lo que dice el panel «Cómo es cada pregunta» junto a su contador; `nota`, la explicación debajo.
export const FORMA = {
  mc_opciones: { tipo: 'multichoice', inicial: 4, min: 3, max: 6, unidad: ['opción', 'opciones'], etiqueta: 'Opciones en cada pregunta' },
  matching_parejas: { tipo: 'matching', inicial: 5, min: 2, max: 10, unidad: ['pareja', 'parejas'], etiqueta: 'Parejas en cada pregunta' },
  matching_distractores: { tipo: 'matching', inicial: 1, min: 0, max: 5, unidad: ['opción de más', 'opciones de más'], etiqueta: 'Opciones de más',
    nota: 'Respuestas de la derecha que no son pareja de ningún concepto: así la última no sale por descarte.' },
  cloze_espacios: { tipo: 'cloze', inicial: 3, min: 1, max: 20, unidad: ['espacio', 'espacios'], etiqueta: 'Espacios en cada pregunta' },
  ordering_elementos: { tipo: 'ordering', inicial: 5, min: 3, max: 8, unidad: ['elemento', 'elementos'], etiqueta: 'Elementos, como máximo',
    nota: 'Cato busca una secuencia con un solo orden posible. Si tiene menos elementos, pone menos: no inventa para completar.' },
};

// Respuestas correctas de la selección múltiple (asistente_ia.MODOS_MC_CORRECTAS). Van en `forma` junto a las demás
// (mc_correctas y mc_varias), aunque no son contadores de FORMA.
// Cuatro opciones visibles, como segmentos (Modern Web Guidance «forms»: de 2 a 5 opciones excluyentes, a la vista).
export const MC_CORRECTAS = [
  ['unica', 'Una'],
  ['varias', 'Varias'],
  ['mixta', 'Mezcladas'],
  ['cuantas', 'Elijo cuántas'],
];
export const MC_VARIAS_INICIAL = 2;

/** De `n` preguntas de selección múltiple, cuántas llevan varias correctas (lo mismo que asistente_ia.mc_con_varias). */
export function mcConVarias(forma = {}, n = 0) {
  const modo = forma.mc_correctas || 'unica';
  if (!(n > 0) || modo === 'unica') return 0;
  if (modo === 'varias') return n;
  if (modo === 'mixta') return Math.floor(n / 2);
  return Math.min(entero(forma.mc_varias) ?? 0, n);
}

/**
 * La explicación bajo «Respuestas correctas», con las cifras de lo que se va a pedir (`n` de selección múltiple). Con
 * «Elijo cuántas» el contador va delante: «[2] de las 20 llevan varias correctas; las demás, una».
 */
export function notaCorrectas(forma = {}, n = 0) {
  const modo = forma.mc_correctas || 'unica';
  const casillas = 'Las de varias se marcan con casillas y cada opción de más que marquen resta.';
  if (modo === 'unica') return 'Cada pregunta tiene una sola respuesta correcta.';
  if (modo === 'varias') return `Cada pregunta tiene 2 o más correctas, nunca todas. ${casillas}`;
  if (modo === 'mixta') {
    return n >= 2 ? `Unas ${mcConVarias(forma, n)} de las ${n} llevan varias correctas y las demás, una. ${casillas}`
      : 'Con una sola pregunta de selección múltiple no hay mezcla: llevará una correcta.';
  }
  return `Las demás llevan una. ${casillas}`;
}

/** Lo que va junto al contador de «Elijo cuántas»: «de las 20 llevan varias correctas». */
export function textoCuantas(n = 0) {
  return `de las ${n} llevan varias correctas`;
}

/** «4 opciones», «5 parejas y 1 opción de más», «5 parejas, sin opciones de más», «10 espacios»: la forma de un tipo.
 * En selección múltiple también cuántas correctas; con `n` (cuántas hay) dice cuántas llevan varias. */
export function formaEnTexto(tipo, forma = {}, n = null) {
  const valor = k => forma[k] ?? FORMA[k].inicial;
  const con = k => `${valor(k)} ${FORMA[k].unidad[valor(k) === 1 ? 0 : 1]}`;
  if (tipo === 'multichoice') {
    const modo = forma.mc_correctas || 'unica';
    if (modo === 'unica') return `${con('mc_opciones')}, una correcta`;
    if (modo === 'varias') return `${con('mc_opciones')}, varias correctas`;
    if (modo === 'mixta') return `${con('mc_opciones')}, unas con una correcta y otras con varias`;
    const k = n === null ? (entero(forma.mc_varias) ?? 0) : mcConVarias(forma, n);
    return `${con('mc_opciones')}, ${k} con varias correctas`;
  }
  if (tipo === 'cloze') return con('cloze_espacios');
  if (tipo === 'ordering') return `hasta ${con('ordering_elementos')}`;
  if (tipo === 'matching') {
    return valor('matching_distractores') ? `${con('matching_parejas')} y ${con('matching_distractores')}` : `${con('matching_parejas')}, sin opciones de más`;
  }
  return '';
}

// Los cuatro pasos. `boton`: lo que dice el botón que lleva al siguiente.
export const PASOS = [
  { id: 'material', nombre: 'Material', titulo: '¿De dónde salen las preguntas?' },
  { id: 'temas', nombre: 'Temas', titulo: '¿Qué temas entran?' },
  { id: 'como', nombre: 'Cómo la quieres', titulo: '¿Cómo la quieres?' },
  { id: 'propuesta', nombre: 'Propuesta', titulo: 'Esto voy a preguntar' },
];

export const OPCIONES = {
  origen: [['material', 'De mi material', 'Adjunta tu PDF, Word, PowerPoint o TXT. Recomendado: la evaluación va con lo que viste en clase.'],
    ['texto', 'De un texto que pego', 'Apuntes, una lectura o un resumen.'],
    ['tema', 'Solo del tema', 'Sin material: uso mi conocimiento y conviene revisar cada dato.']],
  evaluacion: [['Quiz', 'Quiz'], ['Parcial', 'Parcial'], ['Examen final', 'Examen final'], ['Diagnóstica', 'Diagnóstica'],
    ['Repaso o práctica', 'Repaso o práctica']],
  nivel: [['Secundaria', 'Secundaria'], ['Primeros años de universidad', 'Primeros años de universidad'],
    ['Últimos años de universidad', 'Últimos años de universidad'], ['Posgrado', 'Posgrado']],
  tipos: [['mezcla', 'Una mezcla', 'Recomendada: de todo un poco, sobre todo selección múltiple.'],
    ['solo_mc', 'Solo selección múltiple', 'Todas del mismo tipo: rápidas de contestar y de calificar.'],
    ['personalizado', 'Elijo cuántas de cada tipo', 'Empiezas con lo recomendado y ajustas cada tipo.']],
  exigencia: [['comprension', 'Más sencilla', 'Sobre todo recordar y comprender: 6 de cada 10.'],
    ['equilibrada', 'Equilibrada', 'Al menos 6 de cada 10 piden aplicar, analizar o evaluar.'],
    ['analisis', 'Más exigente', '8 de cada 10 piden aplicar, analizar o evaluar.']],
  // Los mismos de asistente_ia.ENFOQUES. Se marcan los que se quieran; ninguno = de todo un poco.
  enfoque: [['teoria', 'Teoría y conceptos', 'Explicar, distinguir y relacionar ideas.'],
    ['problemas', 'Problemas para resolver', 'Con datos y varios pasos hasta un resultado.'],
    ['casos', 'Casos de estudio', 'Decidir en una situación concreta; varias preguntas pueden salir del mismo caso.'],
    ['opinion', 'Opinión razonada', 'Comparar, valorar y sostener una postura. Agrega preguntas de desarrollo.']],
  peso: [['no', 'No entra'], ['normal', 'Normal'], ['mas', 'Más peso']],
  cantidadRecurso: [['ninguna', 'Ninguna'], ['algunas', 'Algunas'], ['muchas', 'Muchas']],
};
export const OPCION_COMPLEMENTAR = ['complementar', 'Lo que le falta', 'Recomendado: sobre todo los tipos que tu evaluación tiene pocos o no tiene.'];

// Lo que se ve en la pregunta (asistente_ia.RECURSOS). «Algunas»: una de cada cuatro; «Muchas»: la mitad.
export const RECURSOS = [
  ['tabla', 'Tablas', 'tablas', 'las que llevan una tabla'],
  ['formula', 'Fórmulas', 'fórmulas', 'las que llevan una fórmula'],
  ['codigo', 'Código', 'código', 'las que llevan código'],
];
export const NOTA_RECURSOS = 'Algunas: más o menos una de cada cuatro preguntas. Muchas: la mitad.';

// Cuántas se sugieren según la evaluación (sin duración). Al agregar, cinco.
const CANTIDAD_DE = { Quiz: 10, Parcial: 20, 'Examen final': 30, 'Diagnóstica': 15, 'Repaso o práctica': 15 };

// Minutos que suele tomar contestar cada tipo (los mismos de asistente_ia.minutos_por_pregunta).
const MINUTOS_POR_TIPO = { multichoice: 1.5, truefalse: 0.75, shortanswer: 1.5, numerical: 4, essay: 10 };
const TRAMO = { recordar: 'bajo', comprender: 'bajo', aplicar: 'medio', analizar: 'alto', evaluar: 'alto', crear: 'alto' };

export function respuestasIniciales({ asignatura = '', actividad = '', previas = {} } = {}) {
  const r = {
    origen: 'material', texto: '', tema: '', asignatura,
    evaluacion: 'Parcial', evaluacionOtro: '',
    nivel: 'Primeros años de universidad', nivelOtro: '',
    leerImagenes: false,                                 // 3.26: también las imágenes y los diagramas del material
    temas: [],                                           // [{nombre, idea, trae: [recursos] o null si lo escribió él, peso: no|normal|mas}]
    cantidad: null,                                      // null: la sugerida (no con «Elijo cuántas»)
    tipos: 'mezcla', cantidades: Object.fromEntries(TIPOS.map(([t]) => [t, 0])),
    forma: { ...Object.fromEntries(Object.entries(FORMA).map(([k, f]) => [k, f.inicial])), mc_correctas: 'unica', mc_varias: MC_VARIAS_INICIAL },
    exigencia: 'equilibrada', enfoque: [],
    recursos: Object.fromEntries(RECURSOS.map(([k]) => [k, 'ninguna'])), recursosLibres: false,
    ideas: [],                                           // «Tu toque»: ver ideaNueva
    casos: null,                                         // null: según el enfoque
    duracion: '', retroalimentacion: false, objetivos: '',
    previas: {},
  };
  adaptarAlModo(r, { previas, actividad });
  return r;
}

/** ¿La evaluación ya tiene preguntas? (Cato las agrega a las que hay). */
export function esAgregar(r) {
  return sumaCantidades(r.previas) > 0;
}

/** {tipo: n} de las preguntas del editor (solo los tipos de Cato). */
export function contarPorTipo(questions) {
  const cuenta = {};
  for (const q of questions || []) if (NOMBRE_TIPO[q.type]) cuenta[q.type] = (cuenta[q.type] || 0) + 1;
  return Object.fromEntries(TIPOS.map(([t]) => [t, cuenta[t] || 0]).filter(([, n]) => n > 0));
}

/**
 * Pone las respuestas al día con lo que tiene la evaluación al abrir Cato. Devuelve true si cambió el modo (de crear a
 * agregar o al revés): entonces la cantidad vuelve a la sugerida y los tipos a la opción recomendada de ese modo.
 */
export function adaptarAlModo(r, { previas = {}, actividad = '' } = {}) {
  const antes = esAgregar(r);
  r.previas = Object.fromEntries(Object.entries(previas || {}).filter(([t, n]) => NOMBRE_TIPO[t] && Number.isInteger(n) && n > 0));
  const ahora = esAgregar(r);
  if (ahora) {
    r.evaluacion = String(actividad || '').trim() || 'Evaluación';
    r.evaluacionOtro = '';
  }
  if (antes === ahora) return false;
  r.cantidad = null;
  if (ahora && r.tipos === 'mezcla') r.tipos = 'complementar';
  if (!ahora && r.tipos === 'complementar') r.tipos = 'mezcla';
  if (!ahora) r.evaluacion = 'Parcial';
  return true;
}

/** Las opciones de «¿De qué tipos?» en este modo. */
export function opcionesDeTipos(r) {
  return esAgregar(r) ? [OPCION_COMPLEMENTAR, ...OPCIONES.tipos] : OPCIONES.tipos;
}

/** El valor de un grupo con «Otro»: lo escrito si se eligió «otro», si no la opción. */
export function elegido(valor, otro) {
  return valor === 'otro' ? String(otro || '').trim() : valor;
}

/** Un entero de un texto («10», « 25 »), o null. Solo dígitos ASCII. */
export function entero(texto) {
  const t = String(texto ?? '').trim();
  return /^[0-9]{1,4}$/.test(t) ? Number(t) : null;
}

export function palabras(texto) {
  return String(texto || '').split(/\s+/).filter(Boolean).length;
}

/** Minutos de la evaluación, o null si no se escribió (o no es un número). */
export function duracionDe(r) {
  return entero(r.duracion);
}

// ── El reparto por tipo: el mismo de asistente_ia (tests/casos_cato.json los compara) ─────────

function mayorResto(total, pesos) {
  const tipos = TIPOS.map(([t]) => t).filter(t => (pesos[t] || 0) > 0);
  const suma = tipos.reduce((a, t) => a + pesos[t], 0);
  if (total <= 0 || suma <= 0) return {};
  const cuotas = Object.fromEntries(tipos.map(t => [t, (total * pesos[t]) / suma]));
  const base = Object.fromEntries(tipos.map(t => [t, Math.floor(cuotas[t])]));
  const faltan = total - Object.values(base).reduce((a, n) => a + n, 0);
  [...tipos].sort((a, b) => (cuotas[b] - base[b]) - (cuotas[a] - base[a]) || TIPOS.findIndex(x => x[0] === a) - TIPOS.findIndex(x => x[0] === b))
    .slice(0, faltan).forEach(t => { base[t] += 1; });
  return Object.fromEntries(Object.entries(base).filter(([, n]) => n > 0));
}

/** asistente_ia._mezcla. `que` = {calculos, opinion, aplicado}. */
export function repartoMezcla(total, { calculos = false, opinion = false, aplicado = false } = {}) {
  let desarrollo = total <= 10 ? 0 : total < 30 ? 1 : 2;
  if (opinion && total >= 4) desarrollo = Math.max(desarrollo, total < 12 ? 1 : 2);
  const resto = total - desarrollo;
  let pesos;
  if (resto <= 5) pesos = { multichoice: 0.6, truefalse: 0.2, shortanswer: 0.2, numerical: calculos ? 0.2 : 0 };
  else if (aplicado) pesos = { multichoice: 0.55, truefalse: 0.12, matching: 0.04, cloze: 0.04, shortanswer: 0.1, numerical: calculos ? 0.25 : 0 };
  else pesos = { multichoice: 0.4, truefalse: 0.15, matching: 0.1, cloze: 0.1, shortanswer: 0.1, numerical: calculos ? 0.15 : 0 };
  const r = mayorResto(resto, pesos);
  if (desarrollo) r.essay = desarrollo;
  return Object.fromEntries(TIPOS.map(([t]) => [t, r[t] || 0]).filter(([, n]) => n > 0));
}

/**
 * «Lo que le falta» (asistente_ia.reparto_complementario): la mezcla para la evaluación ENTERA, menos lo que ya tiene de
 * cada tipo; las nuevas se reparten según ese faltante. Si no le falta nada, la mezcla de siempre.
 */
export function repartoComplementario(total, previas = {}, que = {}) {
  const ideal = repartoMezcla(total + sumaCantidades(previas), que);
  const faltante = Object.fromEntries(TIPOS.map(([t]) => [t, (ideal[t] || 0) - (previas[t] || 0)]).filter(([, n]) => n > 0));
  if (!Object.keys(faltante).length) return repartoMezcla(total, que);
  const r = mayorResto(total, faltante);
  return Object.fromEntries(TIPOS.map(([t]) => [t, r[t] || 0]).filter(([, n]) => n > 0));
}

/** Lo que el enfoque cambia en la mezcla: numéricas solo si hay problemas con fórmulas, más desarrollo con opinión… */
export function mezclaQuePide(r) {
  const e = r.enfoque || [];
  return {
    calculos: e.includes('problemas') && recursosDe(r).formula !== 'ninguna',
    opinion: e.includes('opinion'),
    aplicado: e.length > 0 && !e.includes('teoria'),
  };
}

/** La suma por tipo de dos repartos. */
export function sumarTipos(a = {}, b = {}) {
  return Object.fromEntries(TIPOS.map(([t]) => [t, (a[t] || 0) + (b[t] || 0)]).filter(([, n]) => n > 0));
}

export function minutosPorPregunta(tipo, forma = {}) {
  const f = { ...Object.fromEntries(Object.entries(FORMA).map(([k, v]) => [k, v.inicial])), ...forma };
  if (tipo === 'cloze') return 0.5 + 0.6 * f.cloze_espacios;
  if (tipo === 'matching') return 0.5 + 0.5 * f.matching_parejas;
  if (tipo === 'ordering') return 0.5 + 0.4 * f.ordering_elementos;
  return MINUTOS_POR_TIPO[tipo] ?? 1.5;
}

export function minutosDe(porTipo, forma = {}) {
  const total = Object.values(porTipo || {}).reduce((a, n) => a + n, 0);
  if (!total) return 0;
  const m = Object.entries(porTipo).reduce((a, [t, n]) => a + minutosPorPregunta(t, forma) * n, 0);
  return Math.max(5, Math.round(m / 5) * 5);
}

/**
 * Cuántas preguntas caben en `duracion` minutos (de 5 en 5; si no cabe ni 5, de 4 a 1); null sin tiempo fijo. Con
 * `previas` (al agregar), la duración es de la evaluación entera: cuenta lo que ya tiene y reparte «lo que le falta».
 */
export function sugerirCantidad(duracion, { que = {}, forma = {}, previas = {} } = {}) {
  if (!duracion) return null;
  const agregar = sumaCantidades(previas) > 0;
  const cabe = n => minutosDe(sumarTipos(previas, agregar ? repartoComplementario(n, previas, que) : repartoMezcla(n, que)), forma) <= duracion;
  let mejor = null;
  for (let n = 5; n <= MAX_PREGUNTAS; n += 5) if (cabe(n)) mejor = n;
  for (let n = 4; mejor === null && n >= 1; n -= 1) if (cabe(n)) mejor = n;
  return mejor ?? 1;
}

/** Minutos que ya toma contestar lo que tiene la evaluación (0 si está vacía). */
export function minutosPrevios(r) {
  return esAgregar(r) ? minutosDe(r.previas, r.forma) : 0;
}

/** La cantidad sugerida: la que cabe en la duración si la escribió; si no, la habitual de esa evaluación. */
export function sugeridaDe(r) {
  const d = duracionDe(r);
  if (d) return sugerirCantidad(d, { que: mezclaQuePide(r), forma: r.forma, previas: r.previas || {} });
  return esAgregar(r) ? 5 : CANTIDAD_DE[r.evaluacion] || 15;
}

/**
 * El número de preguntas. Con «Elijo cuántas de cada tipo» es la suma de cada tipo (no hay otro número que pueda
 * contradecirla); si no, el elegido con el contador o, mientras no lo toque, el sugerido.
 */
export function totalDe(r) {
  if (r.tipos === 'personalizado') return sumaCantidades(r.cantidades);
  if (r.cantidad !== null && r.cantidad !== undefined) return entero(r.cantidad);
  return sugeridaDe(r);
}

/** Ítems de un reparto {tipo: n}: cada pareja y cada espacio cuenta como uno; las demás preguntas, uno cada una. */
export function itemsDe(reparto, forma = {}) {
  const valor = k => forma[k] ?? FORMA[k].inicial;
  const porPregunta = { matching: valor('matching_parejas'), cloze: valor('cloze_espacios') };
  return Object.entries(reparto || {}).reduce((a, [t, n]) => a + n * (porPregunta[t] ?? 1), 0);
}

/** «21 preguntas · 30 ítems» (sin ítems cuando coinciden con las preguntas: «20 preguntas»). */
export function cuentaEnTexto(reparto, forma = {}) {
  const preguntas = Object.values(reparto || {}).reduce((a, n) => a + n, 0);
  const items = itemsDe(reparto, forma);
  const p = `${preguntas} ${preguntas === 1 ? 'pregunta' : 'preguntas'}`;
  return items === preguntas ? p : `${p} · ${items} ítems`;
}

/** {tipo: n} de lo que se va a pedir, según el modo elegido. */
export function repartoDe(r) {
  const total = totalDe(r) || 0;
  if (!total) return {};
  if (r.tipos === 'solo_mc') return { multichoice: total };
  if (r.tipos === 'personalizado') return Object.fromEntries(TIPOS.map(([t]) => [t, r.cantidades[t] || 0]).filter(([, n]) => n > 0));
  if (r.tipos === 'complementar' && esAgregar(r)) return repartoComplementario(total, r.previas, mezclaQuePide(r));
  return repartoMezcla(total, mezclaQuePide(r));
}

/** ¿Lo pedido (con lo que ya tiene) se pasa de la duración escrita? (asistente_ia.no_cabe). */
export function noCabe(minutos, duracion) {
  return Boolean(duracion) && minutos > Math.max(duracion * 1.1, duracion + 5);
}

/** La línea de «Cómo es cada pregunta» plegado: «4 opciones, una correcta · 5 parejas y 1 opción de más · 3 espacios». */
export function resumenDeForma(r) {
  const reparto = repartoDe(r);
  return [...new Set(formasQueAplican(r).map(k => FORMA[k].tipo))].map(t => formaEnTexto(t, r.forma, reparto[t])).join(' · ');
}

/** El mismo mínimo que asistente_ia.PALABRAS_POR_PREGUNTA_MIN: con menos, Cato completa con su conocimiento. */
export const PALABRAS_POR_PREGUNTA_MIN = 40;

/**
 * ¿El material alcanza para las preguntas pedidas? Se avisa antes del resumen: {palabras, total, caben} o null. Con un
 * PDF escaneado no se sabe cuánto trae, y sin material (solo el tema) no hay nada que medir.
 */
export function materialCorto(r, archivos = []) {
  let n;
  if (r.origen === 'texto') n = palabras(r.texto);
  else if (r.origen === 'material') {
    const listos = archivos.filter(a => a.estado === 'listo');
    if (!listos.length || listos.some(a => a.info?.escaneado)) return null;
    n = listos.reduce((s, a) => s + (a.info?.palabras || 0), 0);
  } else return null;
  const total = Object.values(repartoDe(r)).reduce((a, x) => a + x, 0);
  if (!total || n >= PALABRAS_POR_PREGUNTA_MIN * total) return null;
  return { palabras: n, total, caben: Math.max(1, Math.floor(n / PALABRAS_POR_PREGUNTA_MIN)) };
}

/** Las formas que aplican a lo que se va a pedir (solo de los tipos que tienen alguna pregunta). */
export function formasQueAplican(r) {
  const reparto = repartoDe(r);
  return Object.entries(FORMA).filter(([, f]) => reparto[f.tipo]).map(([k]) => k);
}

export function sumaCantidades(cantidades) {
  return Object.values(cantidades || {}).reduce((a, n) => a + (Number.isInteger(n) && n > 0 ? n : 0), 0);
}

// ── Los temas ───────────────────────────────────────────────────────────

const llano = t => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/\s+/g, ' ').trim();

/**
 * Los temas que leyó Cato, para mostrarlos. Si se vuelve a leer (otro archivo, otra evaluación), los que ya estaban
 * conservan el peso que les dio el docente y se quedan los que él escribió.
 */
export function conTemas(antes, leidos) {
  const peso = new Map((antes || []).map(t => [llano(t.nombre), t.peso]));
  const nuevos = (leidos || []).map(t => ({ nombre: t.nombre, idea: t.idea || '', trae: Array.isArray(t.trae) ? t.trae : [],
    peso: peso.get(llano(t.nombre)) || 'normal' }));
  const vistos = new Set(nuevos.map(t => llano(t.nombre)));
  return [...nuevos, ...(antes || []).filter(t => t.trae === null && !vistos.has(llano(t.nombre)))].slice(0, MAX_TEMAS);
}

/** Agrega un tema escrito por el docente. Devuelve {temas} o {error}. */
export function agregarTema(temas, nombre) {
  const n = String(nombre || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  if (!n) return { error: 'Escribe el tema.' };
  if (temas.some(t => llano(t.nombre) === llano(n))) return { error: `«${n}» ya está en la lista.` };
  if (temas.length >= MAX_TEMAS) return { error: `Puedo manejar hasta ${MAX_TEMAS} temas: quita alguno antes.` };
  return { temas: [...temas, { nombre: n, idea: '', trae: null, peso: 'normal' }] };
}

export const temasQueEntran = r => (r.temas || []).filter(t => t.peso !== 'no');

/** «Trae tablas y fórmulas», o '' (de los escritos por el docente no se sabe). */
export function loQueTrae(tema) {
  const n = RECURSOS.filter(([k]) => (tema.trae || []).includes(k)).map(([, , enMinuscula]) => enMinuscula);
  return n.length ? `Trae ${enLista(n)}` : '';
}

/** «a, b y c». */
export function enLista(textos) {
  return textos.length < 2 ? textos.join('') : `${textos.slice(0, -1).join(', ')} y ${textos.at(-1)}`;
}

/**
 * Los recursos que los temas elegidos admiten. Un tema que escribió el docente los admite todos (no se sabe qué trae);
 * con «Ofrecerlos igual» también. Pedir fórmulas donde el tema no las tiene hacía que la IA las inventara.
 */
export function recursosOfrecidos(r) {
  const temas = temasQueEntran(r);
  if (r.recursosLibres || !temas.length) return RECURSOS.map(([k]) => k);
  return RECURSOS.map(([k]) => k).filter(k => temas.some(t => t.trae === null || t.trae.includes(k)));
}

/** Lo que se pide de cada recurso, sin los que los temas no admiten. */
export function recursosDe(r) {
  const si = recursosOfrecidos(r);
  return Object.fromEntries(RECURSOS.map(([k]) => [k, si.includes(k) ? (r.recursos || {})[k] || 'ninguna' : 'ninguna']));
}

/** ¿Varias preguntas salen de un mismo caso? Con «Casos de estudio», sí, salvo que el docente lo quite. */
export function comparteCasos(r) {
  return r.casos === null || r.casos === undefined ? (r.enfoque || []).includes('casos') : r.casos === true;
}

// ── «Tu toque» ──────────────────────────────────────────────────────────

/**
 * Una idea del docente: {clave, texto, estado, regla, alcance, opciones, mensaje}. `estado`: «pensando», «error» o el
 * que devuelve /api/asistente/toque (clara, vaga, choca, decision, no_se_puede, ajena). Solo las claras se usan.
 */
export function ideaNueva(clave, texto) {
  return { clave, texto: String(texto || '').replace(/\s+/g, ' ').trim().slice(0, LARGO_IDEA), estado: 'pensando', regla: '', alcance: ['todas'], opciones: [], mensaje: '' };
}

/** Las preguntas a las que se puede aplicar una idea: [[clave, nombre]] (las mismas claves que cato_plan.alcances). */
export function alcancesDe(r) {
  const reparto = repartoDe(r);
  const rec = recursosDe(r);
  return [['todas', 'Todas'], ['algunas', 'Solo algunas'],
    ...(['multichoice', 'numerical', 'essay'].some(t => reparto[t]) ? [['problemas', 'Los problemas']] : []),
    ...Object.keys(reparto).map(t => [`tipo:${t}`, NOMBRE_TIPO[t]]),
    ...RECURSOS.filter(([k]) => rec[k] !== 'ninguna').map(([k, , , las]) => [`recurso:${k}`, las[0].toUpperCase() + las.slice(1)]),
    ...temasQueEntran(r).map(t => [`tema:${t.nombre}`, `Tema: ${t.nombre}`])];
}

/** El alcance con una casilla marcada o quitada: «Todas» y las demás se excluyen; sin ninguna, todas. */
export function cambiarAlcance(alcance, clave, marcada) {
  if (clave === 'todas') return ['todas'];
  const otras = alcance.filter(a => a !== 'todas' && a !== clave);
  const nuevo = marcada ? [...otras, clave] : otras;
  return nuevo.length ? nuevo : ['todas'];
}

/** Lo que queda del alcance de una idea con las respuestas de ahora ([]: hoy no hay ninguna pregunta así). */
export function alcanceVigente(idea, r) {
  const hay = new Set(alcancesDe(r).map(([k]) => k));
  const pedido = idea.alcance || ['todas'];
  const v = pedido.filter(a => hay.has(a));
  return v.length === 1 && v[0] === 'algunas' && pedido.length > 1 ? [] : v;    // «algunas» de un tipo que ya no hay
}

/** «Se aplica a: Selección múltiple y Los problemas» (en minúscula, para seguir la frase). */
export function alcanceEnTexto(idea, r) {
  const nombres = Object.fromEntries(alcancesDe(r));
  const vigente = alcanceVigente(idea, r);
  const algunas = vigente.includes('algunas');
  const v = vigente.filter(a => a !== 'algunas').map(a => (a.startsWith('tema:') ? `el tema «${a.slice(5)}»` : nombres[a][0].toLowerCase() + nombres[a].slice(1)));
  if (algunas) return v.length ? `solo algunas de ${enLista(v)}` : 'solo algunas preguntas';
  return v.length ? enLista(v) : 'ninguna: esta vez no hay preguntas así';
}

/** Las reglas que van en el pedido: las ideas claras que hoy tienen a qué aplicarse. */
export function reglasDe(r) {
  return (r.ideas || []).filter(i => i.estado === 'clara' && i.regla.trim())
    .map(i => ({ regla: i.regla.trim(), alcance: alcanceVigente(i, r) })).filter(x => x.alcance.length).slice(0, MAX_IDEAS);
}

/** Las ideas claras que esta vez no se aplican a nada (se dice en la propuesta, para que no parezca que se olvidaron). */
export function ideasSinUso(r) {
  return (r.ideas || []).filter(i => i.estado === 'clara' && !alcanceVigente(i, r).length);
}

// ── Lo que falta en cada paso ───────────────────────────────────────────

/**
 * Lo que falta o está mal en un paso: [{campo, mensaje}], con `campo` el id del control que recibe el foco.
 * `archivos` = [{estado: 'listo'|'subiendo'|'error'}].
 */
export function erroresDe(id, r, archivos = []) {
  const e = [];
  const falta = (campo, mensaje) => e.push({ campo, mensaje });
  if (id === 'material') {
    if (r.origen === 'material') {
      if (archivos.some(a => a.estado === 'subiendo')) falta('ia-elegir', 'Espera a que termine de leerse tu material.');
      else if (!archivos.some(a => a.estado === 'listo')) falta('ia-elegir', 'Adjunta tu material o elige otra opción.');
    } else if (r.origen === 'texto' && palabras(r.texto) < PALABRAS_MIN_TEXTO) {
      falta('ia-texto', `Pega un texto de al menos ${PALABRAS_MIN_TEXTO} palabras o elige otra opción.`);
    } else if (r.origen === 'tema' && !r.tema.trim()) falta('ia-tema', 'Escribe el tema: sin material, es lo único que tengo.');
    if (r.evaluacion === 'otro' && !r.evaluacionOtro.trim()) falta('ia-evaluacion-otro', 'Escribe qué evaluación es.');
    if (r.nivel === 'otro' && !r.nivelOtro.trim()) falta('ia-nivel-otro', 'Escribe para quién es la evaluación.');
  } else if (id === 'temas') {
    if (!temasQueEntran(r).length) falta('ia-tema-nuevo', 'Deja al menos un tema en «Normal» o agrega uno.');
  } else if (id === 'como') {
    const total = totalDe(r);
    if (r.tipos === 'personalizado') {
      if (!total) falta('ia-cant-multichoice', 'Elige cuántas preguntas quieres de al menos un tipo.');
      else if (total > MAX_PREGUNTAS) falta('ia-cant-multichoice', `Entre todos los tipos, como mucho ${MAX_PREGUNTAS} preguntas (ahora suman ${total}).`);
    } else if (total === null || total < 1 || total > MAX_PREGUNTAS) falta('ia-cantidad', `Elige entre 1 y ${MAX_PREGUNTAS} preguntas.`);
    if ((r.ideas || []).some(i => i.estado === 'pensando')) falta('ia-idea', 'Espera a que termine de leer tu idea.');
    const sinLeer = (r.ideas || []).find(i => i.estado === 'error');
    if (sinLeer) falta(`ia-idea-${sinLeer.clave}`, `No pude leer tu idea «${recorte(sinLeer.texto, 60)}»: vuelve a intentarlo o quítala.`);
    const vaga = (r.ideas || []).find(i => i.estado === 'vaga');
    if (vaga) falta(`ia-idea-${vaga.clave}`, `«${recorte(vaga.texto, 60)}» se puede entender de varias formas: elige una o quítala.`);
    const d = String(r.duracion || '').trim();
    const min = duracionDe(r);
    if (d && (min === null || min < 5 || min > 600)) falta('ia-duracion', 'Escribe los minutos, entre 5 y 600, o deja la duración vacía.');
    const nMc = repartoDe(r).multichoice || 0;
    if (nMc && r.forma.mc_correctas === 'cuantas') {
      const k = entero(r.forma.mc_varias);
      if (k === null || k < 1 || k > nMc) {
        falta('ia-mc-varias', nMc === 1 ? 'Con una sola de selección múltiple, elige «Una» o «Varias».'
          : `De selección múltiple: entre 1 y ${nMc} con varias correctas.`);
      }
    }
    for (const k of formasQueAplican(r)) {
      const f = FORMA[k];
      const n = r.forma[k];
      if (!Number.isInteger(n) || n < f.min || n > f.max) falta(`ia-forma-${k}`, `De ${NOMBRE_TIPO[f.tipo].toLowerCase()}: entre ${f.min} y ${f.max} ${f.unidad[1]}.`);
    }
  }
  return e;
}

export function recorte(texto, n) {
  const t = String(texto || '');
  return t.length > n ? `${t.slice(0, n - 1).trimEnd()}…` : t;
}

/** El pedido para /api/asistente/{temas,toque,propuesta,otra_idea,crear}. `materiales`: ids de los archivos ya leídos. */
export function encargoDe(r, { materiales = [], existentes = [] } = {}) {
  const formas = formasQueAplican(r);
  return {
    origen: r.origen,
    materiales: r.origen === 'material' ? materiales.slice(0, MAX_ARCHIVOS) : [],
    texto: r.origen === 'texto' ? r.texto : '',
    tema: r.origen === 'tema' ? r.tema.trim() : '',
    evaluacion: elegido(r.evaluacion, r.evaluacionOtro),
    materia: r.asignatura.trim(), nivel_estudiantes: elegido(r.nivel, r.nivelOtro),
    ...(r.origen === 'material' && r.leerImagenes === true ? { leer_imagenes: true } : {}),
    temas: temasQueEntran(r).map(t => ({ nombre: t.nombre, idea: t.idea, peso: t.peso, trae: r.recursosLibres ? null : t.trae })),
    total: totalDe(r),
    tipos: r.tipos === 'personalizado' ? { modo: 'personalizado', cantidades: { ...r.cantidades } }
      : { modo: r.tipos === 'complementar' && !esAgregar(r) ? 'mezcla' : r.tipos },
    exigencia: r.exigencia, enfoque: [...(r.enfoque || [])], recursos: recursosDe(r), reglas: reglasDe(r),
    casos: comparteCasos(r),
    // También los de las preguntas que ya tiene: con ellos se calcula cuánto toma contestar la evaluación entera.
    detalles: Object.fromEntries(Object.keys(FORMA).filter(k => formas.includes(k) || (r.previas[FORMA[k].tipo] && Number.isInteger(r.forma[k]))).map(k => [k, r.forma[k]])),
    ...(formas.includes('mc_opciones') ? { mc_correctas: { modo: r.forma.mc_correctas || 'unica', cuantas: entero(r.forma.mc_varias) ?? 0 } } : {}),
    duracion: duracionDe(r), retroalimentacion: r.retroalimentacion === true, objetivos: r.objetivos.trim(),
    existentes: existentes.map(s => String(s || '').slice(0, 300)).filter(Boolean).slice(0, 200),
    ...(esAgregar(r) ? { previas: { ...r.previas } } : {}),
  };
}

/** La parte del pedido de la que dependen los temas: si no cambió, no se vuelve a leer el material. */
export function pedidoDeLectura(encargo) {
  const { origen, materiales, texto, tema, evaluacion, materia, nivel_estudiantes, leer_imagenes } = encargo;
  return { origen, materiales, texto, tema, evaluacion, materia, nivel_estudiantes, leer_imagenes: leer_imagenes === true };
}

/** Lo ya pedido sigue valiendo si las respuestas no cambiaron. */
export function mismaPeticion(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

// ── La propuesta: una línea por pregunta ────────────────────────────────

export const NOMBRE_RECURSO = { tabla: 'con una tabla', formula: 'con una fórmula', codigo: 'con código' };
const ESCALERA = ['recordar', 'comprender', 'aplicar', 'analizar', 'evaluar'];

/** cato_plan.nivel_vecino: el nivel siguiente («mas») o el anterior («menos»), o null si ese tipo no da para más. */
export function nivelVecino(tipo, nivel, cambio) {
  const i = ESCALERA.includes(nivel) ? ESCALERA.indexOf(nivel) : ESCALERA.length - 1;
  const tope = { matching: 2, cloze: 2, shortanswer: 2, ordering: 2, truefalse: 3 }[tipo] ?? 4;
  const piso = { numerical: 2, essay: 1 }[tipo] ?? 0;
  const j = i + (cambio === 'mas' ? 1 : -1);
  return j >= piso && j <= tope ? ESCALERA[j] : null;
}

/** Las líneas con su orden (1..N) y una clave que no cambia al quitar otras. */
export function conClaves(lineas, desde = 0) {
  return (lineas || []).map((ln, i) => ({ ...ln, orden: i + 1, clave: ln.clave || `l${desde + i + 1}` }));
}

/**
 * Quita una línea. La situación de un caso la lleva su primera pregunta: si se quita esa, pasa a la siguiente; si del
 * caso queda una sola, deja de ser caso (como cato_plan.lineas_validas).
 */
export function quitarLinea(lineas, clave) {
  const fuera = lineas.find(ln => ln.clave === clave);
  const quedan = lineas.filter(ln => ln.clave !== clave).map(ln => ({ ...ln }));
  if (fuera?.caso) {
    const suyas = quedan.filter(ln => ln.caso === fuera.caso);
    if (suyas.length && !suyas[0].situacion) suyas[0].situacion = fuera.situacion;
    if (suyas.length === 1) Object.assign(suyas[0], { caso: 0, situacion: '' });
  }
  return conClaves(quedan);
}

/** Pone la línea nueva en su sitio, sin mover su orden, su caso ni su situación. */
export function cambiarLinea(lineas, clave, nueva) {
  return lineas.map(ln => (ln.clave === clave ? { ...ln, ...nueva, clave, orden: ln.orden, caso: ln.caso, situacion: ln.situacion } : ln));
}

/** Las líneas como las espera el servidor (sin lo que solo usa la pantalla). */
export function lineasParaEnviar(lineas) {
  return lineas.map(({ clave: _c, reglas: _r, ...ln }, i) => ({ ...ln, orden: i + 1 }));
}

/** Lo que resume la propuesta: cuántas de cada tipo, qué piden y cuánto toma. */
export function cifrasDeLaPropuesta(lineas, forma = {}, previas = {}) {
  const cuenta = {};
  const tramos = { bajo: 0, medio: 0, alto: 0 };
  for (const ln of lineas || []) {
    cuenta[ln.tipo] = (cuenta[ln.tipo] || 0) + 1;
    tramos[TRAMO[ln.nivel] || 'medio'] += 1;
  }
  const tipos = Object.fromEntries(TIPOS.map(([t]) => [t, cuenta[t] || 0]).filter(([, n]) => n > 0));
  return {
    total: (lineas || []).length, tipos, tramos, minutos: minutosDe(tipos, forma),
    // Al agregar, la duración es de la evaluación entera: lo que ya tiene más lo nuevo.
    minutosTotal: sumaCantidades(previas) ? minutosDe(sumarTipos(previas, tipos), forma) : minutosDe(tipos, forma),
  };
}

// ── «Como la última vez»: lo que se recuerda de cada materia ────────────

export const MAX_MATERIAS_RECORDADAS = 30;
const MODO = r => (esAgregar(r) ? 'agregar' : 'nueva');

export const claveDeMateria = id => (id === null || id === undefined || id === '' ? 'sin-materia' : String(id));

/** Lo que se guarda al terminar: las elecciones, nunca el material, los temas ni los objetivos de esa evaluación. Tampoco de
 * dónde salieron las preguntas: si Cato abre en «Solo del tema», parece que ya no se puede adjuntar un archivo. */
export function paraRecordar(r, antes = null) {
  const copia = {
    nivel: r.nivel, nivelOtro: r.nivelOtro, leerImagenes: r.leerImagenes === true,
    forma: { ...r.forma }, exigencia: r.exigencia, enfoque: [...r.enfoque], recursos: { ...r.recursos },
    casos: r.casos, duracion: r.duracion, retroalimentacion: r.retroalimentacion === true,
    ideas: r.ideas.filter(i => i.estado === 'clara').map(({ texto, regla, alcance }) => ({ texto, regla, alcance: [...alcance] })),
    modos: { ...((antes && antes.modos) || {}), [MODO(r)]: { cantidad: r.tipos === 'personalizado' ? null : totalDe(r), tipos: r.tipos, cantidades: { ...r.cantidades } } },
  };
  return esAgregar(r) ? { ...copia, evaluacion: (antes && antes.evaluacion) || 'Parcial', evaluacionOtro: (antes && antes.evaluacionOtro) || '' }
    : { ...copia, evaluacion: r.evaluacion, evaluacionOtro: r.evaluacionOtro };
}

/** Agrega lo de una materia al almacén {clave: datos}; la más antigua sale cuando hay demasiadas. */
export function guardarEnAlmacen(almacen, materia, datos) {
  const limpio = almacen && typeof almacen === 'object' && !Array.isArray(almacen) ? { ...almacen } : {};
  delete limpio[materia];
  return Object.fromEntries([...Object.entries(limpio), [materia, datos]].slice(-MAX_MATERIAS_RECORDADAS));
}

const uno = (valor, lista, porDefecto) => (lista.includes(valor) ? valor : porDefecto);
const texto = (v, n) => (typeof v === 'string' ? v.slice(0, n) : '');

/**
 * Pone en `r` lo recordado de su materia. Lo guardado se valida como si viniera de cualquiera (pudo escribirlo otra
 * versión): lo que no vale se queda en lo recomendado. Devuelve true si había algo que poner.
 */
export function aplicarRecordado(r, u) {
  if (!u || typeof u !== 'object' || Array.isArray(u)) return false;
  const claves = lista => lista.map(([v]) => v);
  r.nivel = uno(u.nivel, [...claves(OPCIONES.nivel), 'otro'], r.nivel);
  r.nivelOtro = texto(u.nivelOtro, 120);
  if (r.nivel === 'otro' && !r.nivelOtro.trim()) r.nivel = 'Primeros años de universidad';
  if (!esAgregar(r)) {
    r.evaluacion = uno(u.evaluacion, [...claves(OPCIONES.evaluacion), 'otro'], r.evaluacion);
    r.evaluacionOtro = texto(u.evaluacionOtro, 120);
    if (r.evaluacion === 'otro' && !r.evaluacionOtro.trim()) r.evaluacion = 'Parcial';
  }
  r.leerImagenes = u.leerImagenes === true;
  r.exigencia = uno(u.exigencia, claves(OPCIONES.exigencia), r.exigencia);
  r.enfoque = claves(OPCIONES.enfoque).filter(k => Array.isArray(u.enfoque) && u.enfoque.includes(k));
  r.recursos = Object.fromEntries(RECURSOS.map(([k]) => [k, uno((u.recursos || {})[k], claves(OPCIONES.cantidadRecurso), 'ninguna')]));
  r.casos = typeof u.casos === 'boolean' ? u.casos : null;
  r.retroalimentacion = u.retroalimentacion === true;
  const d = entero(u.duracion);
  r.duracion = d !== null && d >= 5 && d <= 600 ? String(d) : '';
  const forma = u.forma && typeof u.forma === 'object' ? u.forma : {};
  for (const [k, f] of Object.entries(FORMA)) if (Number.isInteger(forma[k]) && forma[k] >= f.min && forma[k] <= f.max) r.forma[k] = forma[k];
  r.forma.mc_correctas = uno(forma.mc_correctas, claves(MC_CORRECTAS), 'unica');
  const varias = entero(forma.mc_varias);
  r.forma.mc_varias = varias && varias <= MAX_PREGUNTAS ? varias : MC_VARIAS_INICIAL;
  r.ideas = (Array.isArray(u.ideas) ? u.ideas : []).filter(i => i && texto(i.regla, 240).trim()).slice(0, MAX_IDEAS).map((i, k) => ({
    ...ideaNueva(`r${k + 1}`, texto(i.texto, LARGO_IDEA) || i.regla), estado: 'clara', regla: texto(i.regla, 240),
    alcance: Array.isArray(i.alcance) && i.alcance.some(a => typeof a === 'string') ? i.alcance.filter(a => typeof a === 'string').slice(0, 20) : ['todas'],
  }));
  const m = ((u.modos && typeof u.modos === 'object') ? u.modos : {})[MODO(r)];
  if (m && typeof m === 'object') {
    r.tipos = uno(m.tipos, claves(opcionesDeTipos(r)), r.tipos);
    r.cantidades = Object.fromEntries(TIPOS.map(([t]) => [t, Math.min(entero((m.cantidades || {})[t]) ?? 0, MAX_PREGUNTAS)]));
    if (r.tipos === 'personalizado' && (!sumaCantidades(r.cantidades) || sumaCantidades(r.cantidades) > MAX_PREGUNTAS)) r.tipos = esAgregar(r) ? 'complementar' : 'mezcla';
    const n = entero(m.cantidad);
    r.cantidad = n && n <= MAX_PREGUNTAS ? String(n) : null;
  }
  return true;
}

/** «20 preguntas · Una mezcla · Más exigente · Casos de estudio · 2 ideas tuyas»: lo que se va a repetir. */
export function resumenDeRecordado(r) {
  const nombre = (lista, v) => (lista.find(o => o[0] === v) || [, v])[1];
  const n = totalDe(r);
  const pide = RECURSOS.filter(([k]) => r.recursos[k] !== 'ninguna').map(([, , t]) => t);
  const ideas = r.ideas.filter(i => i.estado === 'clara').length;
  return [`${n} ${n === 1 ? 'pregunta' : 'preguntas'}`, nombre(opcionesDeTipos(r), r.tipos), nombre(OPCIONES.exigencia, r.exigencia),
    enLista(r.enfoque.map((e, i) => (i ? nombre(OPCIONES.enfoque, e).toLowerCase() : nombre(OPCIONES.enfoque, e)))), pide.length ? `con ${enLista(pide)}` : '',
    ideas ? `${ideas} ${ideas === 1 ? 'idea tuya' : 'ideas tuyas'}` : ''].filter(Boolean).join(' · ');
}

// ── Lo que llega del servidor ───────────────────────────────────────────

/**
 * Lee una respuesta NDJSON a medida que llega (el texto ACUMULADO cada vez): devuelve los eventos nuevos
 * completos. `terminar()` procesa lo que quedó sin salto de línea.
 */
export function lectorNdjson() {
  let consumido = 0;
  let resto = '';
  const leerLineas = lineas => lineas.map(l => l.trim()).filter(Boolean).flatMap(l => {
    try { return [JSON.parse(l)]; } catch (_) { return []; }
  });
  return {
    leer(texto) {
      resto += String(texto || '').slice(consumido);
      consumido = String(texto || '').length;
      const partes = resto.split('\n');
      resto = partes.pop();
      return leerLineas(partes);
    },
    terminar() {
      const ultimo = leerLineas([resto]);
      resto = '';
      return ultimo;
    },
  };
}

/**
 * Suma las preguntas creadas a las que ya tiene el editor: las nuevas van al final, renumeradas después de las
 * existentes, con su clave. Devuelve {questions, answer_key, nuevas: [números]} (no toca las de entrada).
 */
export function anexar(actual, nuevo) {
  const previas = (actual && actual.questions) || [];
  const clavePrevia = (actual && actual.answer_key) || {};
  const desde = previas.length;
  const questions = [...previas];
  const answer_key = { ...clavePrevia };
  const nuevas = [];
  (nuevo.questions || []).forEach((q, k) => {
    const num = desde + k + 1;
    questions.push({ ...q, num });
    answer_key[num] = (nuevo.answer_key || {})[q.num] || (nuevo.answer_key || {})[String(q.num)] || { type: q.type, answer: '' };
    nuevas.push(num);
  });
  return { questions, answer_key, nuevas };
}

export const MAX_IMAGENES = 20;      // las mismas que lee el servidor (material_figuras.MAX_FIGURAS)

/** Las imágenes que Cato puede leer del material ya subido: `n` (las que irían), `total` (las que trae) y el texto de la casilla. */
export function imagenesDelMaterial(archivos = []) {
  const listos = archivos.filter(a => a && a.estado === 'listo' && a.info);
  const n = Math.min(MAX_IMAGENES, listos.reduce((s, a) => s + (Number(a.info.figuras) || 0), 0));
  const total = listos.reduce((s, a) => s + (Number(a.info.figuras_total) || 0), 0);
  if (!n) return { n: 0, total, texto: '' };
  const trae = total === 1 ? 'Tu material trae 1 imagen' : `Tu material trae ${total} imágenes`;
  const lee = total > n ? `; leo las primeras ${n}` : '';
  return { n, total, texto: `${trae} (esquemas, gráficos, diagramas)${lee}. Tarda un poco más, esas imágenes también se envían a Google y lo que salga de ellas queda en «Revisar».` };
}

/** «12 páginas · 4 300 palabras» de un archivo ya leído. */
export function textoDeArchivo(info) {
  const partes = [];
  if (info.escaneado) partes.push('escaneado');
  if (info.paginas) partes.push(`${info.paginas} ${info.paginas === 1 ? 'página' : 'páginas'}`);
  if (info.palabras) partes.push(`${String(info.palabras).replace(/\B(?=(\d{3})+(?!\d))/g, ' ')} palabras`);
  return partes.join(' · ');
}

/** Del encargo, lo que «Dame otra» necesita más tarde: de dónde salió la pregunta y para quién. */
export function baseParaOtra(encargo) {
  const e = encargo || {};
  return Object.fromEntries(['origen', 'materiales', 'texto', 'tema', 'evaluacion', 'materia', 'nivel_estudiantes', 'idioma', 'leer_imagenes']
    .filter(k => e[k] !== undefined).map(k => [k, e[k]]));
}
