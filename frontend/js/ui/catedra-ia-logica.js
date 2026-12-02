/**
 * catedra-ia-logica.js — lógica pura de Cato: las preguntas que hace el asistente (una a la vez), sus
 * comprobaciones, la cantidad que se sugiere según la duración, la forma de cada tipo (opciones, parejas, espacios),
 * el pedido que va al servidor (backend/asistente_ia.py), el resumen que aprueba el docente y cómo se suman las
 * preguntas nuevas a las del editor. Sin DOM: lo prueban pruebas.js en Node y en el navegador.
 */

export const MAX_PREGUNTAS = 60;
export const MAX_ARCHIVOS = 5;
export const PALABRAS_MIN_TEXTO = 30;

// Los mismos tipos y en el mismo orden que el servidor (asistente_ia.TIPOS).
export const TIPOS = [
  ['multichoice', 'Selección múltiple'], ['truefalse', 'Verdadero o falso'], ['matching', 'Emparejamiento'],
  ['cloze', 'Completar'], ['shortanswer', 'Respuesta corta'], ['numerical', 'Numérica'], ['essay', 'Desarrollo'],
];
export const NOMBRE_TIPO = Object.fromEntries(TIPOS);

// La forma de cada pregunta (los mismos valores y límites que asistente_ia.DETALLES_PREDETERMINADOS y LIMITES_DETALLE).
export const FORMA = {
  mc_opciones: { tipo: 'multichoice', inicial: 4, min: 3, max: 6, unidad: ['opción', 'opciones'], texto: 'opciones en cada pregunta' },
  matching_parejas: { tipo: 'matching', inicial: 5, min: 2, max: 10, unidad: ['pareja', 'parejas'], texto: 'parejas en cada pregunta' },
  cloze_espacios: { tipo: 'cloze', inicial: 3, min: 1, max: 20, unidad: ['espacio', 'espacios'], texto: 'espacios en cada pregunta' },
};

// Las preguntas del asistente, en orden. Cada una es una pantalla.
export const PREGUNTAS = [
  { id: 'origen', titulo: '¿De dónde salen las preguntas?' },
  { id: 'evaluacion', titulo: '¿Qué evaluación es?' },
  { id: 'tema', titulo: '¿Sobre qué tema?' },
  { id: 'nivel', titulo: '¿Para quién es?' },
  { id: 'duracion', titulo: '¿Cuánto dura?' },
  { id: 'cantidad', titulo: '¿Cuántas preguntas?' },
  { id: 'tipos', titulo: '¿De qué tipos?' },
  { id: 'casos', titulo: '¿Con casos para varias preguntas?' },
  { id: 'exigencia', titulo: '¿Qué tan exigente?' },
  { id: 'extras', titulo: '¿Algo más?' },
];

export const OPCIONES = {
  origen: [['material', 'De mi material', 'PDF, Word o TXT. Recomendado: la evaluación va con lo que viste en clase.'],
    ['texto', 'De un texto que pego', 'Apuntes, una lectura o un resumen.'],
    ['tema', 'Solo del tema', 'Sin material: usa conocimiento general y conviene revisar cada dato.']],
  evaluacion: [['Quiz', 'Quiz'], ['Parcial', 'Parcial'], ['Examen final', 'Examen final'], ['Diagnóstica', 'Diagnóstica'],
    ['Repaso o práctica', 'Repaso o práctica']],
  nivel: [['Secundaria', 'Secundaria'], ['Primeros años de universidad', 'Primeros años de universidad'],
    ['Últimos años de universidad', 'Últimos años de universidad'], ['Posgrado', 'Posgrado']],
  duracion: [['45', '45 minutos'], ['90', '90 minutos'], ['135', '135 minutos'], ['sin', 'Sin tiempo fijo', 'Una tarea o un repaso para la casa.']],
  tipos: [['mezcla', 'Una mezcla', 'De todo un poco: sobre todo selección múltiple, y un desarrollo si pasan de 10.'],
    ['solo_mc', 'Solo selección múltiple'], ['personalizado', 'Elijo cuántas de cada tipo']],
  casos: [['no', 'No', 'Cada pregunta trae todo lo que necesita.'],
    ['si', 'Sí', 'Un caso, texto o tabla del que salen de 2 a 4 preguntas seguidas (enunciado compartido).']],
  exigencia: [['sencilla', 'Más sencilla', 'Sobre todo recordar y comprender.'],
    ['equilibrada', 'Equilibrada', 'Recomendada: al menos 6 de cada 10 preguntas piden aplicar, analizar o evaluar.'],
    ['exigente', 'Más exigente', 'Sobre todo casos y análisis.']],
  extras: [['casos_reales', 'Casos prácticos', 'Situaciones reales en las que se aplica lo de la asignatura.'],
    ['calculos', 'Cálculos'], ['codigo', 'Código'], ['formulas', 'Fórmulas'],
    ['retroalimentacion', 'Retroalimentación para el estudiante', 'Por qué la respuesta es la correcta.']],
};

// «Más sencilla / Equilibrada / Más exigente» es lo único que se pregunta; el servidor recibe las dos cosas.
const EXIGENCIA_A_SERVIDOR = {
  sencilla: { exigencia: 'comprension', dificultad: 'facil' },
  equilibrada: { exigencia: 'equilibrada', dificultad: 'media' },
  exigente: { exigencia: 'analisis', dificultad: 'dificil' },
};

export const CANTIDADES_BASE = [10, 20, 30, 40];

// Minutos que suele tomar contestar cada tipo (los mismos de asistente_ia.minutos_por_pregunta).
const MINUTOS_POR_TIPO = { multichoice: 1.5, truefalse: 0.75, shortanswer: 1.5, numerical: 4, essay: 10 };
const TRAMO = { recordar: 'bajo', comprender: 'bajo', aplicar: 'medio', analizar: 'alto', evaluar: 'alto', crear: 'alto' };

export function respuestasIniciales({ asignatura = '' } = {}) {
  return {
    origen: 'material', texto: '',
    evaluacion: 'Parcial', evaluacionOtro: '', tema: '', asignatura,
    nivel: 'Primeros años de universidad', nivelOtro: '',
    duracion: '90', duracionOtro: '',
    cantidad: null, cantidadOtro: '',                    // null: la sugerida según la duración
    tipos: 'mezcla', cantidades: Object.fromEntries(TIPOS.map(([t]) => [t, 0])),
    forma: Object.fromEntries(Object.entries(FORMA).map(([k, f]) => [k, f.inicial])),
    casos: 'no', exigencia: 'equilibrada', exigenciaOtro: '',
    extras: [], contextoCasos: '', objetivos: '', indicaciones: '',
  };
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

/** Cuántas preguntas caben en `duracion` minutos con una mezcla (de 5 en 5); null sin tiempo fijo. */
export function sugerirCantidad(duracion, { calculos = false, forma = {} } = {}) {
  if (!duracion) return null;
  let mejor = 5;
  for (let n = 5; n <= MAX_PREGUNTAS; n += 5) {
    if (minutosDe(repartoMezcla(n, calculos), forma) <= duracion) mejor = n;
  }
  return mejor;
}

/** Las cantidades que se ofrecen: 10, 20, 30, 40 y la sugerida, ordenadas y sin repetir. */
export function cantidadesOfrecidas(sugerida) {
  return [...new Set([...CANTIDADES_BASE, ...(sugerida ? [sugerida] : [])])].sort((a, b) => a - b);
}

/** El número de preguntas elegido (o el sugerido si todavía no eligió). */
export function totalDe(r) {
  if (r.cantidad === 'otro') return entero(r.cantidadOtro);
  if (r.cantidad !== null && r.cantidad !== undefined) return entero(r.cantidad);
  return sugerirCantidad(duracionDe(r), { calculos: r.extras.includes('calculos'), forma: r.forma }) ?? 20;
}

/** {tipo: n} de lo que se va a pedir, según el modo elegido. */
export function repartoDe(r) {
  const total = totalDe(r) || 0;
  if (r.tipos === 'solo_mc') return total ? { multichoice: total } : {};
  if (r.tipos === 'personalizado') return Object.fromEntries(TIPOS.map(([t]) => [t, r.cantidades[t] || 0]).filter(([, n]) => n > 0));
  return repartoMezcla(total, r.extras.includes('calculos'));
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
  } else if (id === 'cantidad') {
    const total = totalDe(r);
    if (total === null || total < 1 || total > MAX_PREGUNTAS) e.push({ campo: 'ia-cantidad-otro', mensaje: `Escribe un número de preguntas entre 1 y ${MAX_PREGUNTAS}.` });
  } else if (id === 'tipos') {
    const total = totalDe(r);
    if (r.tipos === 'personalizado' && sumaCantidades(r.cantidades) !== total) {
      e.push({ campo: 'ia-cant-multichoice', mensaje: `Las cantidades por tipo suman ${sumaCantidades(r.cantidades)} y pediste ${total}.` });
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
    tipos: r.tipos === 'personalizado' ? { modo: 'personalizado', cantidades: { ...r.cantidades } } : { modo: r.tipos },
    detalles: Object.fromEntries(formas.map(k => [k, r.forma[k]])),
    casos: r.casos === 'si',
    ...exigencia,
    extras: [...r.extras],
    contexto_casos: r.extras.includes('casos_reales') ? r.contextoCasos.trim() : '',
    objetivos: r.objetivos.trim(), indicaciones: r.indicaciones.trim(),
    existentes: existentes.map(s => String(s || '').slice(0, 300)).filter(Boolean).slice(0, 200),
  };
}

/** Cada respuesta en pocas palabras, para «Tus respuestas» del resumen (con «Cambiar»). */
export function respuestasEnBreve(r, archivos = []) {
  const listos = archivos.filter(a => a.estado === 'listo');
  const nombre = (lista, v) => (lista.find(o => o[0] === v) || [, v])[1];
  const d = duracionDe(r);
  const reparto = repartoDe(r);
  const formas = formasQueAplican(r).map(k => `${NOMBRE_TIPO[FORMA[k].tipo].toLowerCase()} con ${r.forma[k]} ${FORMA[k].unidad[r.forma[k] === 1 ? 0 : 1]}`);
  return [
    ['origen', 'Material', r.origen === 'material' ? (listos.map(a => a.nombre).join(', ') || 'Ninguno') : nombre(OPCIONES.origen, r.origen)],
    ['evaluacion', 'Evaluación', elegido(r.evaluacion, r.evaluacionOtro)],
    ['tema', 'Tema', [r.tema.trim() || 'Todo el material', r.asignatura.trim()].filter(Boolean).join(' · ')],
    ['nivel', 'Para', elegido(r.nivel, r.nivelOtro)],
    ['duracion', 'Duración', d ? `${d} minutos` : 'Sin tiempo fijo'],
    ['cantidad', 'Preguntas', String(totalDe(r))],
    ['tipos', 'Tipos', [r.tipos === 'personalizado' ? Object.entries(reparto).map(([t, n]) => `${n} de ${NOMBRE_TIPO[t].toLowerCase()}`).join(', ')
      : nombre(OPCIONES.tipos, r.tipos), ...formas].join('; ')],
    ['casos', 'Casos para varias preguntas', r.casos === 'si' ? 'Sí' : 'No'],
    ['exigencia', 'Exigencia', r.exigencia === 'otro' ? r.exigenciaOtro.trim() : nombre(OPCIONES.exigencia, r.exigencia)],
    ['extras', 'Algo más', [...r.extras.map(x => nombre(OPCIONES.extras, x) + (x === 'casos_reales' && r.contextoCasos.trim() ? ` (${r.contextoCasos.trim()})` : '')),
      r.objetivos.trim() && 'objetivos', r.indicaciones.trim() && 'indicaciones'].filter(Boolean).join(', ') || 'Nada'],
  ];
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
export function cifrasDelResumen(filas, forma = {}) {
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
    minutos: minutosDe(tipos, forma),
  };
}

/** La frase que encabeza el resumen: «Un parcial de 40 preguntas sobre la gestión del riesgo». */
export function fraseDelResumen({ evaluacion, total, tema }) {
  const ev = String(evaluacion || 'Evaluación').trim();
  const femenino = /^(evaluación|prueba|tarea|práctica|guía|diagnóstica|actividad)/i.test(ev);
  const articulo = femenino ? 'Una' : 'Un';
  const nombre = ev.charAt(0).toLowerCase() + ev.slice(1);
  return `${articulo} ${nombre} de ${total} ${total === 1 ? 'pregunta' : 'preguntas'}${tema ? ` sobre ${tema}` : ''}`;
}

/** Porcentaje entero de `n` sobre `total` (para el ancho de las barras). */
export function porcentaje(n, total) {
  return total > 0 ? Math.round((100 * n) / total) : 0;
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
