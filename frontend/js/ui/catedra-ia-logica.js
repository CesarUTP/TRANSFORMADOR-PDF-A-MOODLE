/**
 * catedra-ia-logica.js — lógica pura de Cátedra IA (3.6): las respuestas del asistente, sus comprobaciones, el
 * pedido que va al servidor (backend/asistente_ia.py), el resumen que aprueba el docente y cómo se suman las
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

export const OPCIONES = {
  evaluacion: ['Quiz', 'Parcial', 'Examen final', 'Diagnóstica', 'Repaso o práctica'],
  nivel: ['Secundaria', 'Primeros años de universidad', 'Últimos años de universidad', 'Posgrado'],
  cantidad: ['5', '10', '20', '30'],
  exigencia: [['equilibrada', 'Equilibrada', 'Recomendada: al menos 6 de cada 10 piden aplicar, analizar o evaluar'],
    ['comprension', 'Más de comprensión', 'Sobre todo recordar y comprender'],
    ['analisis', 'Más de casos y análisis', 'Sobre todo aplicar, analizar y evaluar']],
  dificultad: [['facil', 'Fácil'], ['media', 'Media'], ['dificil', 'Difícil'], ['mezclada', 'Mezclada']],
  extras: [['casos_reales', 'Casos de la vida real o de la profesión'], ['calculos', 'Cálculos'], ['codigo', 'Código'],
    ['formulas', 'Fórmulas'], ['retroalimentacion', 'Retroalimentación para el estudiante']],
};

// Cuántas preguntas se proponen según la evaluación (mientras el docente no elija otra cantidad).
export const TOTAL_SUGERIDO = { Quiz: '10', Parcial: '20', 'Examen final': '30', 'Diagnóstica': '10', 'Repaso o práctica': '10' };

// Minutos que suele tomar contestar cada tipo (los mismos de asistente_ia.MINUTOS_POR_TIPO).
const MINUTOS_POR_TIPO = { multichoice: 1.5, truefalse: 0.75, matching: 3, cloze: 2, shortanswer: 1.5, numerical: 4, essay: 10 };
const TRAMO = { recordar: 'bajo', comprender: 'bajo', aplicar: 'medio', analizar: 'alto', evaluar: 'alto', crear: 'alto' };

export const PASOS = ['Material', 'Evaluación', 'Preguntas', 'Exigencia', 'Resumen'];

export function respuestasIniciales({ materia = '' } = {}) {
  return {
    origen: 'material', texto: '',
    evaluacion: 'Quiz', evaluacionOtro: '', tema: '', nivel: OPCIONES.nivel[1], nivelOtro: '', materia,
    cantidad: '10', cantidadOtro: '', cantidadElegida: false,
    modoTipos: 'mezcla', cantidades: Object.fromEntries(TIPOS.map(([t]) => [t, 0])), casos: false,
    exigencia: 'equilibrada', exigenciaOtro: '', dificultad: 'media', extras: [], objetivos: '', indicaciones: '',
  };
}

/** El valor de un grupo con «Otro»: lo escrito si se eligió «otro», si no la opción. */
export function elegido(valor, otro) {
  return valor === 'otro' ? String(otro || '').trim() : valor;
}

/** Un entero de un texto («10», « 25 »), o null. */
export function entero(texto) {
  const t = String(texto ?? '').trim();
  return /^\d{1,4}$/.test(t) ? Number(t) : null;
}

export function totalDe(r) {
  return entero(elegido(r.cantidad, r.cantidadOtro));
}

export function sumaCantidades(cantidades) {
  return Object.values(cantidades || {}).reduce((a, n) => a + (Number.isInteger(n) && n > 0 ? n : 0), 0);
}

export function palabras(texto) {
  return String(texto || '').split(/\s+/).filter(Boolean).length;
}

/**
 * Lo que falta o está mal en un paso (1 a 4): [{campo, mensaje}], con `campo` el id del control que recibe el
 * foco. `archivos` = [{estado: 'listo'|'subiendo'|'error'}].
 */
export function erroresDelPaso(paso, r, archivos = []) {
  const e = [];
  if (paso === 1) {
    if (r.origen === 'material') {
      if (archivos.some(a => a.estado === 'subiendo')) e.push({ campo: 'ia-archivo', mensaje: 'Espera a que termine de leerse tu material.' });
      else if (!archivos.some(a => a.estado === 'listo')) e.push({ campo: 'ia-archivo', mensaje: 'Adjunta tu material o elige otra opción.' });
    } else if (r.origen === 'texto' && palabras(r.texto) < PALABRAS_MIN_TEXTO) {
      e.push({ campo: 'ia-texto', mensaje: `Pega un texto de al menos ${PALABRAS_MIN_TEXTO} palabras o elige otra opción.` });
    }
  } else if (paso === 2) {
    if (r.evaluacion === 'otro' && !r.evaluacionOtro.trim()) e.push({ campo: 'ia-evaluacion-otro', mensaje: 'Escribe qué evaluación es.' });
    if (r.origen === 'tema' && !r.tema.trim()) e.push({ campo: 'ia-tema', mensaje: 'Escribe el tema: sin material, es lo único que tiene Cátedra IA.' });
    if (r.nivel === 'otro' && !r.nivelOtro.trim()) e.push({ campo: 'ia-nivel-otro', mensaje: 'Escribe para quién es la evaluación.' });
  } else if (paso === 3) {
    const total = totalDe(r);
    if (total === null || total < 1 || total > MAX_PREGUNTAS) {
      e.push({ campo: 'ia-cantidad-otro', mensaje: `Escribe un número de preguntas entre 1 y ${MAX_PREGUNTAS}.` });
    } else if (r.modoTipos === 'personalizado' && sumaCantidades(r.cantidades) !== total) {
      e.push({ campo: 'ia-cant-multichoice', mensaje: `Las cantidades por tipo suman ${sumaCantidades(r.cantidades)} y pediste ${total}.` });
    }
  } else if (paso === 4) {
    if (r.exigencia === 'otro' && !r.exigenciaOtro.trim()) e.push({ campo: 'ia-exigencia-otro', mensaje: 'Escribe qué tan exigente la quieres.' });
  }
  return e;
}

/** El pedido para /api/asistente/resumen y /crear. `materiales`: ids de los archivos ya leídos. */
export function encargoDe(r, { materiales = [], existentes = [] } = {}) {
  return {
    origen: r.origen,
    materiales: r.origen === 'material' ? materiales.slice(0, MAX_ARCHIVOS) : [],
    texto: r.origen === 'texto' ? r.texto : '',
    evaluacion: elegido(r.evaluacion, r.evaluacionOtro),
    tema: r.tema.trim(), nivel_estudiantes: elegido(r.nivel, r.nivelOtro), materia: r.materia.trim(),
    total: totalDe(r),
    tipos: r.modoTipos === 'personalizado' ? { modo: 'personalizado', cantidades: { ...r.cantidades } } : { modo: r.modoTipos },
    casos: !!r.casos,
    exigencia: elegido(r.exigencia, r.exigenciaOtro), dificultad: r.dificultad,
    extras: [...r.extras], objetivos: r.objetivos.trim(), indicaciones: r.indicaciones.trim(),
    existentes: existentes.map(s => String(s || '').slice(0, 300)).filter(Boolean).slice(0, 200),
  };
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
export function cifrasDelResumen(filas) {
  const tipos = porTipo(filas);
  const total = Object.values(tipos).reduce((a, n) => a + n, 0);
  const tramos = { bajo: 0, medio: 0, alto: 0 };
  const temas = new Map();
  for (const f of filas || []) {
    tramos[TRAMO[f.nivel] || 'medio'] += f.cantidad;
    temas.set(f.tema, (temas.get(f.tema) || 0) + f.cantidad);
  }
  const minutos = Object.entries(tipos).reduce((a, [t, n]) => a + (MINUTOS_POR_TIPO[t] || 1.5) * n, 0);
  return {
    total, tipos, tramos,
    temas: [...temas].map(([nombre, preguntas]) => ({ nombre, preguntas })),
    minutos: total ? Math.max(5, Math.round(minutos / 5) * 5) : 0,
  };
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

/** «Calidad.pdf · 12 páginas · 4 300 palabras» de un archivo ya leído. */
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
