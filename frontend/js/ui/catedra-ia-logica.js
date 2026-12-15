/**
 * catedra-ia-logica.js — lógica pura de Cato: las preguntas que hace el asistente (una a la vez), sus
 * comprobaciones, la cantidad que se sugiere según la duración, la forma de cada tipo (opciones, parejas, espacios),
 * el pedido que va al servidor (backend/asistente_ia.py), el resumen que aprueba el docente y cómo se suman las
 * preguntas nuevas a las del editor. Sin DOM: lo prueban pruebas.js en Node y en el navegador.
 *
 * Dos modos (se decide al abrir): «nueva» con el editor vacío, y «agregar» cuando la evaluación ya tiene preguntas
 * (`r.previas` = {tipo: n}). Al agregar no se pregunta qué evaluación es (ya lo dice su tipo de actividad), la duración
 * es la de la evaluación ENTERA (se descuenta lo que ya tiene), el paso de cantidad y tipos es «¿Cuántas agrego y de qué
 * tipos?» y ofrece «Lo que le falta», el mismo reparto de asistente_ia.reparto_complementario.
 *
 * Cantidad y tipos son UN paso (pedido del docente): con «Elijo cuántas de cada tipo» el total ES la suma de cada tipo
 * (antes se pedían por separado y podían contradecirse: «suman 21 de 30»). Además de las preguntas se cuentan los
 * ítems: cada pareja de un emparejamiento y cada espacio de un completar es un ítem (20 de selección múltiple
 * y 1 emparejamiento de 10 parejas = 21 preguntas, 30 ítems).
 */

export const MAX_PREGUNTAS = 75; // 3.13 (antes 60)
export const MAX_ARCHIVOS = 5;
export const PALABRAS_MIN_TEXTO = 30;

// Los mismos tipos y en el mismo orden que el servidor (asistente_ia.TIPOS).
export const TIPOS = [
  ['multichoice', 'Selección múltiple'], ['truefalse', 'Verdadero o falso'], ['matching', 'Emparejamiento'],
  ['cloze', 'Completar'], ['shortanswer', 'Respuesta corta'], ['numerical', 'Numérica'], ['essay', 'Desarrollo'],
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
  if (tipo === 'matching') {
    return valor('matching_distractores') ? `${con('matching_parejas')} y ${con('matching_distractores')}` : `${con('matching_parejas')}, sin opciones de más`;
  }
  return '';
}

// Las preguntas del asistente, en orden. Cada una es una pantalla.
export const PREGUNTAS = [
  { id: 'origen', titulo: '¿De dónde salen las preguntas?' },
  { id: 'evaluacion', titulo: '¿Qué evaluación es?' },
  { id: 'tema', titulo: '¿Sobre qué tema?' },
  { id: 'nivel', titulo: '¿Para quién es?' },
  { id: 'duracion', titulo: '¿Cuánto dura?' },
  { id: 'tipos', titulo: '¿Cuántas preguntas y de qué tipos?' },
  { id: 'casos', titulo: '¿Algunas preguntas comparten un caso?' },
  { id: 'exigencia', titulo: '¿Qué tan exigente?' },
  { id: 'extras', titulo: '¿Algo más?' },
];

export const OPCIONES = {
  origen: [['material', 'De mi material', 'PDF, Word, PowerPoint o TXT. Recomendado: la evaluación va con lo que viste en clase.'],
    ['texto', 'De un texto que pego', 'Apuntes, una lectura o un resumen.'],
    ['tema', 'Solo del tema', 'Sin material: Cato usa su conocimiento y conviene revisar cada dato.']],
  evaluacion: [['Quiz', 'Quiz'], ['Parcial', 'Parcial'], ['Examen final', 'Examen final'], ['Diagnóstica', 'Diagnóstica'],
    ['Repaso o práctica', 'Repaso o práctica']],
  nivel: [['Secundaria', 'Secundaria'], ['Primeros años de universidad', 'Primeros años de universidad'],
    ['Últimos años de universidad', 'Últimos años de universidad'], ['Posgrado', 'Posgrado']],
  duracion: [['45', '45 minutos'], ['90', '90 minutos'], ['135', '135 minutos'], ['sin', 'Sin tiempo fijo', 'Una tarea o un repaso para la casa.']],
  tipos: [['mezcla', 'Una mezcla', 'Recomendada: de todo un poco, sobre todo selección múltiple, y un desarrollo si pasan de 10.'],
    ['solo_mc', 'Solo selección múltiple', 'Todas del mismo tipo: rápidas de contestar y de calificar.'],
    ['personalizado', 'Elijo cuántas de cada tipo', 'Empiezas con lo recomendado y ajustas cada tipo con − y +. El total es la suma.']],
  casos: [['no', 'No', 'Cada pregunta trae todo lo que necesita.'],
    ['si', 'Sí', 'Una situación o un texto que se lee una vez y sirve para 2 a 4 preguntas seguidas (enunciado compartido).']],
  exigencia: [['sencilla', 'Más sencilla', 'Sobre todo recordar y comprender.'],
    ['equilibrada', 'Equilibrada', 'Recomendada: al menos 6 de cada 10 preguntas piden aplicar, analizar o evaluar.'],
    ['exigente', 'Más exigente', 'Sobre todo casos y análisis.']],
  // El tercer texto dice qué cambia en la evaluación al marcarla (lo mismo que pide asistente_ia._EXTRA_EN_ENCARGO).
  extras: [['casos_reales', 'Casos prácticos', 'Situaciones reales en vez de pedir definiciones.'],
    ['calculos', 'Cálculos', 'Una de cada cuatro pide calcular; llega marcada para revisar.'],
    ['codigo', 'Código', 'Una de cada cuatro trae un fragmento de código para analizar.'],
    ['formulas', 'Fórmulas', 'Una de cada cuatro usa o reconoce las fórmulas del tema.'],
    ['retroalimentacion', 'Retroalimentación', 'Explica cada respuesta; en Moodle se ve al revisar el intento.']],
};

// El campo que se abre al marcar cada opción de «¿Algo más?» (todos opcionales). Los casos usan `contextoCasos`.
export const DETALLE_EXTRA = {
  casos_reales: { etiqueta: '¿En qué contexto?', ejemplo: 'Ej.: situaciones de su futuro trabajo', ayuda: 'Si lo dejas vacío, los casos salen de la asignatura y del tema.' },
  calculos: { etiqueta: '¿Qué cálculos?', ejemplo: 'Ej.: porcentajes y promedios', ayuda: 'Si lo dejas vacío, los del tema. Puedes decir cuántas: «la mitad con cálculos».' },
  codigo: { etiqueta: '¿En qué lenguaje?', ejemplo: 'Ej.: Python', ayuda: 'Si lo dejas vacío, el de tu material o la asignatura.' },
  formulas: { etiqueta: '¿Qué fórmulas?', ejemplo: 'Ej.: las de la unidad 2', ayuda: 'Si lo dejas vacío, las del tema.' },
  retroalimentacion: { etiqueta: '¿Algo que deba decir?', ejemplo: 'Ej.: dónde repasar el tema', ayuda: 'Después la puedes editar en cada pregunta.' },
};

/** Lo escrito en el campo de una opción de «¿Algo más?» (los casos, en contextoCasos). */
export function detalleExtra(r, extra) {
  return String((extra === 'casos_reales' ? r.contextoCasos : (r.detallesExtras || {})[extra]) || '').trim();
}

// «Más sencilla / Equilibrada / Más exigente» es lo único que se pregunta; el servidor recibe las dos cosas.
const EXIGENCIA_A_SERVIDOR = {
  sencilla: { exigencia: 'comprension', dificultad: 'facil' },
  equilibrada: { exigencia: 'equilibrada', dificultad: 'media' },
  exigente: { exigencia: 'analisis', dificultad: 'dificil' },
};

// Al agregar: la evaluación ya existe, así que no se pregunta cuál es, y otras dos preguntas cambian de título.
const TITULO_AL_AGREGAR = { duracion: '¿Cuánto dura toda la evaluación?', tipos: '¿Cuántas agrego y de qué tipos?' };
export const OPCION_COMPLEMENTAR = ['complementar', 'Lo que le falta', 'Recomendado: sobre todo los tipos que tu evaluación tiene pocos o no tiene.'];

// Minutos que suele tomar contestar cada tipo (los mismos de asistente_ia.minutos_por_pregunta).
const MINUTOS_POR_TIPO = { multichoice: 1.5, truefalse: 0.75, shortanswer: 1.5, numerical: 4, essay: 10 };
const TRAMO = { recordar: 'bajo', comprender: 'bajo', aplicar: 'medio', analizar: 'alto', evaluar: 'alto', crear: 'alto' };

export function respuestasIniciales({ asignatura = '', actividad = '', previas = {} } = {}) {
  const r = {
    origen: 'material', texto: '',
    evaluacion: 'Parcial', evaluacionOtro: '', tema: '', asignatura,
    nivel: 'Primeros años de universidad', nivelOtro: '',
    duracion: '90', duracionOtro: '',
    cantidad: null,                                      // null: la sugerida según la duración (no con «Elijo cuántas»)
    tipos: 'mezcla', cantidades: Object.fromEntries(TIPOS.map(([t]) => [t, 0])),
    forma: { ...Object.fromEntries(Object.entries(FORMA).map(([k, f]) => [k, f.inicial])), mc_correctas: 'unica', mc_varias: MC_VARIAS_INICIAL },
    casos: 'no', exigencia: 'equilibrada', exigenciaOtro: '',
    extras: [], contextoCasos: '', detallesExtras: {}, objetivos: '', indicaciones: '',
    previas: {},
    leerImagenes: false,                                 // 3.26: también las imágenes y los diagramas del material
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
    const act = String(actividad || '').trim();
    r.evaluacion = act || 'Evaluación';
    r.evaluacionOtro = '';
  }
  if (antes === ahora) return false;
  r.cantidad = null;
  if (ahora && r.tipos === 'mezcla') r.tipos = 'complementar';
  if (!ahora && r.tipos === 'complementar') r.tipos = 'mezcla';
  if (!ahora) r.evaluacion = 'Parcial';
  return true;
}

/** Las preguntas que se hacen, en orden, con el título que llevan en este modo. */
export function preguntasDe(r) {
  if (!esAgregar(r)) return PREGUNTAS;
  return PREGUNTAS.filter(p => p.id !== 'evaluacion').map(p => ({ ...p, titulo: TITULO_AL_AGREGAR[p.id] || p.titulo }));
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

/** Minutos de la evaluación, o null si no tiene tiempo fijo (o lo escrito no es un número). */
export function duracionDe(r) {
  if (r.duracion === 'sin') return null;
  return entero(elegido(r.duracion, r.duracionOtro));
}

// ── El reparto «Una mezcla»: el mismo de asistente_ia.reparto_por_tipo ──────────────────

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

export function repartoMezcla(total, calculos = false) {
  const desarrollo = total <= 10 ? 0 : total < 30 ? 1 : 2;
  const resto = total - desarrollo;
  const pesos = resto <= 5
    ? { multichoice: 0.6, truefalse: 0.2, shortanswer: 0.2, numerical: calculos ? 0.2 : 0 }
    : { multichoice: 0.4, truefalse: 0.15, matching: 0.1, cloze: 0.1, shortanswer: 0.1, numerical: calculos ? 0.15 : 0 };
  const r = mayorResto(resto, pesos);
  if (desarrollo) r.essay = desarrollo;
  return Object.fromEntries(TIPOS.map(([t]) => [t, r[t] || 0]).filter(([, n]) => n > 0));
}

/**
 * «Lo que le falta» (el mismo de asistente_ia.reparto_complementario): la mezcla para la evaluación ENTERA, menos lo
 * que ya tiene de cada tipo; las nuevas se reparten según ese faltante. Si no le falta nada, la mezcla de siempre.
 */
export function repartoComplementario(total, previas = {}, calculos = false) {
  const yaTiene = sumaCantidades(previas);
  const ideal = repartoMezcla(total + yaTiene, calculos);
  const faltante = Object.fromEntries(TIPOS.map(([t]) => [t, (ideal[t] || 0) - (previas[t] || 0)]).filter(([, n]) => n > 0));
  if (!Object.keys(faltante).length) return repartoMezcla(total, calculos);
  const r = mayorResto(total, faltante);
  return Object.fromEntries(TIPOS.map(([t]) => [t, r[t] || 0]).filter(([, n]) => n > 0));
}

/** La suma por tipo de dos repartos. */
export function sumarTipos(a = {}, b = {}) {
  return Object.fromEntries(TIPOS.map(([t]) => [t, (a[t] || 0) + (b[t] || 0)]).filter(([, n]) => n > 0));
}

export function minutosPorPregunta(tipo, forma = {}) {
  const f = { ...Object.fromEntries(Object.entries(FORMA).map(([k, v]) => [k, v.inicial])), ...forma };
  if (tipo === 'cloze') return 0.5 + 0.6 * f.cloze_espacios;
  if (tipo === 'matching') return 0.5 + 0.5 * f.matching_parejas;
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
export function sugerirCantidad(duracion, { calculos = false, forma = {}, previas = {} } = {}) {
  if (!duracion) return null;
  const agregar = sumaCantidades(previas) > 0;
  const cabe = n => minutosDe(sumarTipos(previas, agregar ? repartoComplementario(n, previas, calculos) : repartoMezcla(n, calculos)), forma) <= duracion;
  let mejor = null;
  for (let n = 5; n <= MAX_PREGUNTAS; n += 5) if (cabe(n)) mejor = n;
  for (let n = 4; mejor === null && n >= 1; n -= 1) if (cabe(n)) mejor = n;
  return mejor ?? 5;
}

/** Minutos que ya toma contestar lo que tiene la evaluación (0 si está vacía). */
export function minutosPrevios(r) {
  return esAgregar(r) ? minutosDe(r.previas, r.forma) : 0;
}

/** La cantidad sugerida con las respuestas de ahora. */
export function sugeridaDe(r) {
  return sugerirCantidad(duracionDe(r), { calculos: r.extras.includes('calculos'), forma: r.forma, previas: r.previas || {} });
}

/**
 * El número de preguntas. Con «Elijo cuántas de cada tipo» es la suma de cada tipo (no hay otro número que pueda
 * contradecirla); si no, el elegido con el contador o, mientras no lo toque, el sugerido para la duración.
 */
export function totalDe(r) {
  if (r.tipos === 'personalizado') return sumaCantidades(r.cantidades);
  if (r.cantidad !== null && r.cantidad !== undefined) return entero(r.cantidad);
  return sugeridaDe(r) ?? (esAgregar(r) ? 10 : 20);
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
  if (r.tipos === 'solo_mc') return total ? { multichoice: total } : {};
  if (r.tipos === 'personalizado') return Object.fromEntries(TIPOS.map(([t]) => [t, r.cantidades[t] || 0]).filter(([, n]) => n > 0));
  if (r.tipos === 'complementar' && esAgregar(r)) return repartoComplementario(total, r.previas, r.extras.includes('calculos'));
  return repartoMezcla(total, r.extras.includes('calculos'));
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

/**
 * Lo que falta o está mal en una pregunta del asistente: [{campo, mensaje}], con `campo` el id del control que
 * recibe el foco. `archivos` = [{estado: 'listo'|'subiendo'|'error'}].
 */
export function erroresDe(id, r, archivos = []) {
  const e = [];
  if (id === 'origen') {
    if (r.origen === 'material') {
      if (archivos.some(a => a.estado === 'subiendo')) e.push({ campo: 'ia-elegir', mensaje: 'Espera a que termine de leerse tu material.' });
      else if (!archivos.some(a => a.estado === 'listo')) e.push({ campo: 'ia-elegir', mensaje: 'Adjunta tu material o elige otra opción.' });
    } else if (r.origen === 'texto' && palabras(r.texto) < PALABRAS_MIN_TEXTO) {
      e.push({ campo: 'ia-texto', mensaje: `Pega un texto de al menos ${PALABRAS_MIN_TEXTO} palabras o elige otra opción.` });
    }
  } else if (id === 'evaluacion') {
    if (r.evaluacion === 'otro' && !r.evaluacionOtro.trim()) e.push({ campo: 'ia-evaluacion-otro', mensaje: 'Escribe qué evaluación es.' });
  } else if (id === 'tema') {
    if (r.origen === 'tema' && !r.tema.trim()) e.push({ campo: 'ia-tema', mensaje: 'Escribe el tema: sin material, es lo único que tengo.' });
  } else if (id === 'nivel') {
    if (r.nivel === 'otro' && !r.nivelOtro.trim()) e.push({ campo: 'ia-nivel-otro', mensaje: 'Escribe para quién es la evaluación.' });
  } else if (id === 'duracion') {
    const d = duracionDe(r);
    if (r.duracion === 'otro' && (d === null || d < 5 || d > 600)) e.push({ campo: 'ia-duracion-otro', mensaje: 'Escribe los minutos, entre 5 y 600.' });
  } else if (id === 'tipos') {
    const total = totalDe(r);
    if (r.tipos === 'personalizado') {
      if (!total) e.push({ campo: 'ia-cant-multichoice', mensaje: 'Elige cuántas preguntas quieres de al menos un tipo.' });
      else if (total > MAX_PREGUNTAS) e.push({ campo: 'ia-cant-multichoice', mensaje: `Entre todos los tipos, como mucho ${MAX_PREGUNTAS} preguntas (ahora suman ${total}).` });
    } else if (total === null || total < 1 || total > MAX_PREGUNTAS) {
      e.push({ campo: 'ia-cantidad', mensaje: `Elige entre 1 y ${MAX_PREGUNTAS} preguntas.` });
    }
    const nMc = repartoDe(r).multichoice || 0;
    if (nMc && r.forma.mc_correctas === 'cuantas') {
      const k = entero(r.forma.mc_varias);
      if (k === null || k < 1 || k > nMc) {
        e.push({ campo: 'ia-mc-varias', mensaje: nMc === 1 ? 'Con una sola de selección múltiple, elige «Varias en cada pregunta».'
          : `De selección múltiple: entre 1 y ${nMc} con varias correctas.` });
      }
    }
    for (const k of formasQueAplican(r)) {
      const f = FORMA[k];
      const n = r.forma[k];
      if (!Number.isInteger(n) || n < f.min || n > f.max) e.push({ campo: `ia-forma-${k}`, mensaje: `De ${NOMBRE_TIPO[f.tipo].toLowerCase()}: entre ${f.min} y ${f.max} ${f.unidad[1]}.` });
    }
  } else if (id === 'exigencia') {
    if (r.exigencia === 'otro' && !r.exigenciaOtro.trim()) e.push({ campo: 'ia-exigencia-otro', mensaje: 'Escribe qué tan exigente la quieres.' });
  }
  return e;
}

/** El pedido para /api/asistente/resumen y /crear. `materiales`: ids de los archivos ya leídos. */
export function encargoDe(r, { materiales = [], existentes = [] } = {}) {
  const exigencia = r.exigencia === 'otro'
    ? { exigencia: r.exigenciaOtro.trim(), dificultad: 'mezclada' } : (EXIGENCIA_A_SERVIDOR[r.exigencia] || EXIGENCIA_A_SERVIDOR.equilibrada);
  const formas = formasQueAplican(r);
  return {
    origen: r.origen,
    materiales: r.origen === 'material' ? materiales.slice(0, MAX_ARCHIVOS) : [],
    texto: r.origen === 'texto' ? r.texto : '',
    evaluacion: elegido(r.evaluacion, r.evaluacionOtro),
    tema: r.tema.trim(), materia: r.asignatura.trim(), nivel_estudiantes: elegido(r.nivel, r.nivelOtro),
    duracion: duracionDe(r),
    total: totalDe(r),
    tipos: r.tipos === 'personalizado' ? { modo: 'personalizado', cantidades: { ...r.cantidades } }
      : { modo: r.tipos === 'complementar' && !esAgregar(r) ? 'mezcla' : r.tipos },
    detalles: Object.fromEntries(formas.map(k => [k, r.forma[k]])),
    ...(formas.includes('mc_opciones') ? { mc_correctas: { modo: r.forma.mc_correctas || 'unica', cuantas: entero(r.forma.mc_varias) ?? 0 } } : {}),
    casos: r.casos === 'si',
    ...exigencia,
    extras: [...r.extras],
    contexto_casos: r.extras.includes('casos_reales') ? r.contextoCasos.trim() : '',
    detalles_extras: Object.fromEntries(r.extras.filter(x => x !== 'casos_reales').map(x => [x, detalleExtra(r, x)]).filter(([, v]) => v)),
    objetivos: r.objetivos.trim(), indicaciones: r.indicaciones.trim(),
    ...(r.origen === 'material' && r.leerImagenes === true ? { leer_imagenes: true } : {}),
    existentes: existentes.map(s => String(s || '').slice(0, 300)).filter(Boolean).slice(0, 200),
    ...(esAgregar(r) ? { previas: { ...r.previas } } : {}),
  };
}

/** Cada respuesta en pocas palabras, para «Tus respuestas» del resumen (con «Cambiar»). */
export function respuestasEnBreve(r, archivos = []) {
  const listos = archivos.filter(a => a.estado === 'listo');
  const nombre = (lista, v) => (lista.find(o => o[0] === v) || [, v])[1];
  const d = duracionDe(r);
  const reparto = repartoDe(r);
  const formas = [...new Set(formasQueAplican(r).map(k => FORMA[k].tipo))]
    .map(t => `${NOMBRE_TIPO[t].toLowerCase()} con ${formaEnTexto(t, r.forma, reparto[t])}`);
  const agregar = esAgregar(r);
  const filas = [
    ['origen', 'Material', r.origen === 'material' ? ((listos.map(a => a.nombre).join(', ') || 'Ninguno') + (r.leerImagenes && imagenesDelMaterial(archivos).n ? ', con sus imágenes' : '')) : nombre(OPCIONES.origen, r.origen)],
    ['evaluacion', 'Evaluación', elegido(r.evaluacion, r.evaluacionOtro)],
    ['tema', 'Tema', [r.tema.trim() || 'Todo el material', r.asignatura.trim()].filter(Boolean).join(' · ')],
    ['nivel', 'Para', elegido(r.nivel, r.nivelOtro)],
    ['duracion', agregar ? 'Duración de toda la evaluación' : 'Duración', d ? `${d} minutos` : 'Sin tiempo fijo'],
    ['tipos', agregar ? 'Preguntas nuevas' : 'Preguntas y tipos', [
      `${cuentaEnTexto(reparto, r.forma)}: ${Object.entries(reparto).map(([t, n]) => `${n} de ${NOMBRE_TIPO[t].toLowerCase()}`).join(', ')}`,
      ...formas].join('; ')],
    ['casos', 'Preguntas con un caso en común', r.casos === 'si' ? 'Sí' : 'No'],
    ['exigencia', 'Exigencia', r.exigencia === 'otro' ? r.exigenciaOtro.trim() : nombre(OPCIONES.exigencia, r.exigencia)],
    ['extras', 'Algo más', [...r.extras.map(x => nombre(OPCIONES.extras, x) + (detalleExtra(r, x) ? ` (${detalleExtra(r, x)})` : '')),
      r.objetivos.trim() && 'objetivos', r.indicaciones.trim() && 'indicaciones'].filter(Boolean).join(', ') || 'Nada'],
  ];
  // Al agregar no se pregunta qué evaluación es: tampoco se ofrece cambiarlo.
  return agregar ? filas.filter(([id]) => id !== 'evaluacion') : filas;
}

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

/** {tipo: n} de las filas del resumen, en el orden de TIPOS y solo los que tienen alguna. */
export function porTipo(filas) {
  const cuenta = {};
  for (const f of filas || []) cuenta[f.tipo] = (cuenta[f.tipo] || 0) + (f.cantidad || 0);
  return Object.fromEntries(TIPOS.map(([t]) => [t, cuenta[t] || 0]).filter(([, n]) => n > 0));
}

/**
 * Suma o resta `delta` preguntas de un tipo en el resumen: a la fila más grande de ese tipo (o se quitan de ella).
 * No baja de 0 ni pasa de MAX_PREGUNTAS en total. Devuelve filas NUEVAS (no toca las de entrada).
 */
export function ajustarTipo(filas, tipo, delta) {
  const copia = (filas || []).map(f => ({ ...f }));
  const total = copia.reduce((a, f) => a + f.cantidad, 0);
  const delTipo = copia.filter(f => f.tipo === tipo).sort((a, b) => b.cantidad - a.cantidad);
  if (!delTipo.length || !delta) return copia;
  if (delta > 0) {
    delTipo[0].cantidad += Math.min(delta, MAX_PREGUNTAS - total);
    return copia;
  }
  let quitar = Math.min(-delta, delTipo.reduce((a, f) => a + f.cantidad, 0));
  for (const f of delTipo) {
    const q = Math.min(quitar, f.cantidad);
    f.cantidad -= q;
    quitar -= q;
  }
  return copia.filter(f => f.cantidad > 0);
}

/** Lo que muestra el resumen, calculado de sus filas (cambian si el docente ajusta las cantidades). */
export function cifrasDelResumen(filas, forma = {}, previas = {}) {
  const tipos = porTipo(filas);
  const total = Object.values(tipos).reduce((a, n) => a + n, 0);
  const tramos = { bajo: 0, medio: 0, alto: 0 };
  const temas = new Map();
  for (const f of filas || []) {
    tramos[TRAMO[f.nivel] || 'medio'] += f.cantidad;
    temas.set(f.tema, (temas.get(f.tema) || 0) + f.cantidad);
  }
  return {
    total, tipos, tramos,
    temas: [...temas].map(([nombre, preguntas]) => ({ nombre, preguntas })),
    items: itemsDe(tipos, forma),
    minutos: minutosDe(tipos, forma),
    // Al agregar, la duración es de la evaluación entera: lo que ya tiene más lo nuevo.
    minutosTotal: sumaCantidades(previas) ? minutosDe(sumarTipos(previas, tipos), forma) : minutosDe(tipos, forma),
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

/** El encargo de un resumen ya mostrado sigue valiendo si las respuestas no cambiaron. */
export function mismaPeticion(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}
