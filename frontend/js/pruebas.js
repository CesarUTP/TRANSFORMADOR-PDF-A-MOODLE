/**
 * pruebas.js — pruebas de la lógica pura del editor.
 * Un solo juego de pruebas para dos entornos: pruebas.html las muestra en el
 * navegador y tests/test_frontend.mjs las corre en Node (CI) con un DOM falso.
 * Este módulo solo REGISTRA las pruebas y exporta `ejecutarPruebas()`; el
 * «cómo se muestra» va al final y solo actúa si la página trae su lista.
 * En archivo aparte y no dentro del HTML: la política de seguridad de las
 * páginas (backend/seguridad.py) no deja correr scripts en línea.
 */
import { autoDistributePoints, aplicarPuntosPorTipo, fmtPoints, puntajeComunDe, puntajeValido, puntosPorTipo, sumaDePuntos, DEFAULT_TYPE_WEIGHTS, leerPuntos } from './puntos.js';
import { alternativasDeTotal, esEntero, examenConPuntos, notasDePuntos, puntosParaPdf, repartirEnteros } from './puntos-pdf.js';
import { questionIssues } from './validacion.js';
import { construirClozeDesdeSegmentos, huecoDeEstructura, indicesUtilizables, parseClozeSegments } from './editor/cloze-segmentos.js';
import { claveDeOpcionMultiple, letrasCorrectasPorIndice } from './editor/respuesta-indices.js';
import * as proc from './editor/procedencia.js';
import { abiertasPorDefecto, enUnaLinea, enunciadoDe, recortar } from './editor/plegado-logica.js';
import { DEPENDE_DEL_ORDEN, detectarProblemas, normalizar, similitud } from './editor/calidad.js';
import { duplicarPregunta, moverGrupo, moverPregunta, movimientosDe, reordenar } from './editor/orden-logica.js';
import { cambiarRango, contextoDe, empezarCompartido, heredarContexto, imagenesPropias, imagenesQueTendria, limitesDeTramo, marcarImagenesComunes, posicionEnCompartido, posicionesLibres, quitarTramo, rotuloDeTramo, tramoEn, tramosCompartidos, usarEnPregunta } from './editor/compartido-logica.js';
import { datosDeFilas, filasConDistractores, filasConSugerencia, resumenDeFilas } from './editor/emparejamiento-logica.js';
import * as ord from './editor/ordenar-logica.js';
import { avisoDeMilesAmbiguo, milesAmbiguo, sinSeparadorDeMiles } from './numero-logica.js';
import { faltaRespuesta } from './validacion.js';
import { casoDePropuesta, describirSugerencia, mismaRespuesta, respuestaVacia } from './editor/sugerencias-logica.js';
import { aSvg, capacidad, codificar, versionPara } from './ui/qr-logica.js';
import { resumenDeEnlace } from './ui/corregir-logica.js';
import { alturas, costoDeUso, dinero, etiquetaDePunto, fechaDeUso, lecturaDePunto } from './ui/consumo-logica.js';
import { DIAS, MESES, hoyIso, isoDe, moverConTecla, nombreLargo, partesDe, semanasDe, sumarDias, sumarMeses, tituloDe } from './ui/calendario-logica.js';
import { claveDeImagen, elegidosEnPapel, paraRecordar, ESTILO_CAMPOS, ESTILOS_PREDEFINIDOS, MATERIALES, PIE_CAMPOS, MAX_EXTRA, LIMITE_EXTRA, lineasExtraValidas, pieCamposValidos, aplicarEstilo, datosDeEstilo, estiloPredefinido, materialesValidos, LIMITE_CAMPO, PERFIL_CAMPOS, aplicarPerfil, datosDePerfil, enteroEn, nombrePerfil, tamanoValido, avisosDelPdf, cuerpoPdf, datosParaEnviar, fechaLegible, limpiarCampo, limpiarTexto, logoValido, medidasReducidas, nombreDeDescarga, paraGuardar, resumenDeDescarga, textoDelBoton, valoresIniciales, moverParte, ordenDePartesValido, textosDePartesValidos, tiposEnOrden, admiteFolleto, huellaDeImagen, imagenesDelExamen, tamanosDeImagenValidos, tamanosParaEnviar, comoContestan, documentosDe, pasosDePlegado, resumenDePie, segunContestan, resumenDePapel, textoDeDescarga, posicionesParaEnviar, rotuloDeImagen } from './ui/exportar-pdf-logica.js';
import { ajustesDe, imagenesPegadas, medidasEnMoodle, notaDeMedidas } from './editor/imagen-logica.js';
import { COLORES, activas, archivadas, avisoDeLimite, examenesDe, existeNombre, fechaCorta, filtrarExamenes, formatoBytes, nombreSugerido, normalizar as normalizarMateria, ordenarMaterias, planDelAsistente, sugerirMaterias, textoUso, variableDeColor } from './materias-logica.js';
import { pestanaTrasTecla } from './ui/pestanas.js';
import { CLAVE_VISTOS, TOURS, contextoDeAyuda, debeOfrecer, leerVistos, marcarVisto, nombreDeTour, pasosVisibles } from './ui/tour-logica.js';
import { NOMBRE_SIN_TITULO, conOpcionNueva, metaDesdeCero, nombreDeExamen, preguntaEnBlanco, sinOpcion } from './editor/nuevo-logica.js';
import { ejemploExamen, iniciales, materiasQueUsan, nombreCopia, nombreOcupado, ordenarPerfiles, resumenEncabezado, resumenFormato } from './perfil-logica.js';
import { ANCHO_MAX, ANCHO_MIN, anchoReal, muestrasDeLienzo } from './ui/densidad.js';
import { ZOOMS, bloquesDe, paginaDe, recuadroValido, urlDocumento, urlOriginal, vecino, zoomVecino } from './ui/original-logica.js';
import { duracionValida, estimarDuracion, onProgressQueue, onProgressStage, stopProgress } from './progreso.js';
import { CLAVE_VERSIONES, MAX_GUARDADOS, MAX_VERSIONES, composicion, conGuardado, huellaDeExamen, leerAlmacen, leerVersionesGuardadas, paraGuardarVersiones, crearAzar, cuadra, cuotasProporcionales, etiquetaDe, examenDeVersion, numsEnOrden, planInicial, preguntasPorVersion, preguntasRepetidas, puntosDeVersion, repartirVersion, resumenPorTipo, revisarPlan, sortear, totalDeVersion, versionesParaEnviar } from './versiones-logica.js';
import * as ia from './ui/catedra-ia-logica.js';
import * as av from './avance-logica.js';
import * as rev from './editor/revision-logica.js';
import { hayQueEsperar, loQueNoSeMueve, sinMover } from './editor/quieto.js';
import * as tr from './editor/texto-rico-logica.js';
import { crearPaginador } from './ui/paginador.js';
import { avisosDelXml, crearIconos, detalleDeError, esc_html, findClozeBrackets, humanizeSkipReason, splitAnswers, splitOptions } from './util.js';

const casos = [];
function prueba(nombre, fn) { casos.push({ nombre, fn }); }
function igual(a, b, msg = '') {
  const x = JSON.stringify(a), y = JSON.stringify(b);
  if (x !== y) throw new Error(`${msg} esperado ${y}, obtenido ${x}`);
}

/** Corre todas las pruebas registradas. Devuelve [{ nombre, error }] (error es null si pasó). */
export function ejecutarPruebas() {
  return casos.map(({ nombre, fn }) => {
    try { fn(); return { nombre, error: null }; }
    catch (e) { return { nombre, error: e.message }; }
  });
}

const preguntas = (tipos) => tipos.map((t, i) => ({ num: i + 1, type: t }));
const suma = (qs) => Math.round(qs.reduce((a, q) => a + q.points, 0) * 100) / 100;

// ── Separadores de respuestas y opciones ────────────────────────────
prueba('consumo de la IA: montos pequeños, fechas sin husos y barras que se ven', () => {
  igual(dinero(0), '$0');
  igual(dinero(0.00001), 'menos de $0,0001');
  igual(dinero(0.0205), '$0,0205');
  igual(dinero(12.5), '$12,50');
  igual(costoDeUso({ costo: 0, sin_precio: true }), 'sin precio');
  igual(costoDeUso({ costo: 0.01, sin_precio: true }), '$0,0100 o más');
  igual(etiquetaDePunto('2026-12-01'), '1 dic');
  igual(etiquetaDePunto('2026-11'), 'nov 2026');
  igual(fechaDeUso('2026-12-12T17:56'), '12 dic, 17:56');
  igual(lecturaDePunto({ fecha: '2026-12-12', usos: 0, costo: 0 }), '12 dic: sin uso');
  igual(lecturaDePunto({ fecha: '2026-12-12', usos: 1, costo: 0.002 }), '12 dic: $0,0020 en 1 uso');
  igual(JSON.stringify(alturas([{ usos: 0, costo: 0 }, { usos: 1, costo: 0.00001 }, { usos: 2, costo: 1 }, { usos: 1, costo: 0.5 }])), '[0,2,100,50]');
  igual(JSON.stringify(alturas([{ usos: 1, costo: 0 }])), '[2]', 'un uso sin precio también se ve');
});

prueba('varias respuestas se separan por " | "', () => {
  igual(splitAnswers('Opción B | Opción D'), ['Opción B', 'Opción D']);
});
prueba('la opción "|" sola es texto, no separador', () => {
  igual(splitAnswers('|'), ['|']);
  igual(splitAnswers('| | &'), ['|', '&']);
});
prueba('"km/h" y "TCP/IP" no se parten como opciones Cloze', () => {
  igual(splitOptions('km/h / m/s² / kg/m'), ['km/h', 'm/s²', 'kg/m']);
  igual(splitOptions('TCP/IP / UDP'), ['TCP/IP', 'UDP']);
});
prueba('findClozeBrackets no corta un hueco con código como "arr[0]"', () => {
  const bs = findClozeBrackets('[A: opción1 / arr[0] / arr[1]] y otro [B: uno / dos]');
  igual(bs.map(b => b.letter), ['A', 'B']);
  igual(splitOptions(bs[0].optionsRaw), ['opción1', 'arr[0]', 'arr[1]']);
});
prueba('esc_html también escapa comillas (seguro dentro de un atributo)', () => {
  const out = esc_html('a" onmouseover="alert(1)<b>x</b>');
  igual(out.includes('"'), false);
  igual(out.includes('<b>'), false);
});
prueba('questionIssues no confunde un hueco Cloze con código', () => {
  const q = { type: 'cloze', data: { text: '¿Qué imprime arr[0] si arr = [A: [10, 20, 30] / 10 / arr[1]]?' } };
  igual(questionIssues(q, { answer: 'A. 10' }), []);
});

// ── Reparto de puntos ───────────────────────────────────────────────
prueba('equitativo: la suma cuadra exacto', () => {
  const qs = preguntas(['multichoice', 'truefalse', 'cloze']);
  autoDistributePoints(qs, 100, 'equal');
  igual(suma(qs), 100);
});

prueba('equitativo con decimales feos (7 preguntas, 20 pts)', () => {
  const qs = preguntas(Array(7).fill('multichoice'));
  autoDistributePoints(qs, 20, 'equal');
  igual(suma(qs), 20);
});

prueba('por tipo: peso 2 vale el doble que peso 1', () => {
  const qs = preguntas(['multichoice', 'truefalse']);   // pesos 2 y 1
  autoDistributePoints(qs, 30, 'byType');
  igual([qs[0].points, qs[1].points], [20, 10]);
});

prueba('por tipo: la suma cuadra con pesos personalizados', () => {
  const qs = preguntas(['multichoice', 'matching', 'essay', 'truefalse', 'cloze']);
  autoDistributePoints(qs, 17.5, 'byType', { multichoice: 4, matching: 1, essay: 1, truefalse: 1, cloze: 1 });
  igual(suma(qs), 17.5);
});

prueba('peso 0 se respeta (no se convierte en 1)', () => {
  const qs = preguntas(['multichoice', 'truefalse']);
  autoDistributePoints(qs, 10, 'byType', { multichoice: 1, truefalse: 0 });
  igual([qs[0].points, qs[1].points], [10, 0]);
});

prueba('todos los pesos en 0 cae a reparto equitativo', () => {
  const qs = preguntas(['multichoice', 'truefalse']);
  autoDistributePoints(qs, 10, 'byType', { multichoice: 0, truefalse: 0 });
  igual([qs[0].points, qs[1].points], [5, 5]);
});

prueba('dos preguntas del mismo tipo difieren como mucho en 0.01', () => {
  const qs = preguntas(Array(3).fill('multichoice'));
  autoDistributePoints(qs, 10, 'byType');
  const p = qs.map(q => q.points);
  igual(Math.max(...p) - Math.min(...p) <= 0.01, true);
});

// «Completar»: Moodle le da la suma de los pesos ENTEROS de sus huecos (mínimo 1 por hueco).
// El editor le reparte puntos enteros y las demás absorben la diferencia: el total no cambia.
const completar = (huecos) => ({ type: 'cloze', data: { text: Array.from({ length: huecos }, (_, j) => `[${String.fromCharCode(65 + j)}: x / y]`).join(' ') } });
const mezcla = () => [...Array(6).fill(0).map(() => ({ type: 'multichoice' })), completar(3), { type: 'matching' }, { type: 'truefalse' }, { type: 'essay' }];

prueba('«Completar» recibe puntos enteros y el total sigue siendo el del docente', () => {
  for (const modo of ['byType', 'equal']) for (const total of [100, 20, 10.5, 37]) {
    const qs = mezcla();
    autoDistributePoints(qs, total, modo);
    igual(Number.isInteger(qs[6].points), true, `${modo} ${total}: ${qs[6].points} no es entero`);
    igual(Math.round(suma(qs) * 100) / 100, total, `${modo} ${total}: la suma no cuadra`);
  }
});

prueba('«Completar» vale al menos un punto por hueco', () => {
  const qs = [completar(5), { type: 'multichoice' }, { type: 'truefalse' }];
  autoDistributePoints(qs, 6, 'equal');   // exacto: 2 cada una; mínimo: 5
  igual(qs[0].points, 5);
  igual(Math.round(suma(qs) * 100) / 100, 6);
});

prueba('solo «Completar»: se reparten enteros (34, 33, 33) y suman el total', () => {
  const qs = [completar(2), completar(2), completar(2)];
  autoDistributePoints(qs, 100, 'byType');
  igual(qs.map(q => q.points), [34, 33, 33]);
});

prueba('si los mínimos de «Completar» no caben en el total, se deja el reparto exacto', () => {
  const qs = [completar(8), { type: 'multichoice' }];
  autoDistributePoints(qs, 5, 'equal');
  igual(Math.round(suma(qs) * 100) / 100, 5);
});

prueba('sin el texto de la pregunta (versiones) no se toca el reparto', () => {
  const qs = [{ type: 'cloze' }, { type: 'multichoice' }];
  autoDistributePoints(qs, 10.5, 'byType');
  igual(qs[0].points, 6.3);
});

prueba('puntos: lo que el XML no escribiría tal cual deja la pregunta incompleta (vacío, negativo, «Completar»)', () => {
  const vf = puntos => questionIssues({ num: 1, type: 'truefalse', points: puntos, data: { stem: 'x' } }, { answer: 'Falso' });
  igual([vf(0), vf(1.5), vf(undefined)], [[], [], []]);
  igual(vf(null), ['Escribe cuántos puntos vale (0 o más)']);
  igual(vf(-2), ['Los puntos no pueden ser negativos']);
  const c = puntos => questionIssues({ num: 1, type: 'cloze', points: puntos, data: completar(3).data }, { answer: 'A. a; B. a; C. a' })
    .filter(x => x.startsWith('«Completar»'));
  igual([c(6), c(3)], [[], []]);
  igual(c(2.5), ['«Completar» vale puntos enteros, mínimo 3 (uno por espacio): Moodle le daría 3']);
  igual([c(0).length, c(1).length, c(5.71).length], [1, 1, 1]);
});
prueba('puntos: el campo se lee con coma o punto; vacío o con letras no es un 0', () => {
  igual(['1,5', '1.5', ' 2 ', '0', '.5', '3.', '−1'].map(leerPuntos), [1.5, 1.5, 2, 0, 0.5, 3, -1]);
  igual(['', '  ', 'abc', '1,5,0', '1 5', undefined].map(leerPuntos), [null, null, null, null, null, null]);
});

// ── Emparejamiento: opciones de más (distractores) ─────────────────
prueba('distractores: las letras de B que nadie usa se dibujan como filas sin concepto', () => {
  const parejas = [{ left: 'ADN', right: 'Núcleo' }, { left: 'ATP', right: 'Mitocondria' }];
  const filas = filasConDistractores(parejas, { 1: 'ADN', 2: 'ATP' }, { a: 'Núcleo', b: 'Mitocondria', c: 'Pared celular', d: 'Vacuola' }, { 1: 'a', 2: 'b' });
  igual(filas.map(f => [f.left, f.right, f.distractor]), [['ADN', 'Núcleo', false], ['ATP', 'Mitocondria', false], ['', 'Pared celular', true], ['', 'Vacuola', true]]);
});

prueba('distractores: con la pareja en otro orden, el sobrante es el que ningún concepto usa', () => {
  const parejas = [{ left: 'ADN', right: 'Núcleo' }, { left: 'ATP', right: 'Mitocondria' }];
  const filas = filasConDistractores(parejas, { 1: 'ADN', 2: 'ATP' }, { a: 'Pared', b: 'Mitocondria', c: 'Núcleo' }, { 1: 'c', 2: 'b' });
  igual(filas.filter(f => f.distractor).map(f => f.right), ['Pared']);
});

prueba('distractores: sin clave de parejas sobran las letras después de emparejar en orden', () => {
  const filas = filasConDistractores([{ left: 'x', right: 'A' }], { 1: 'x' }, { a: 'A', b: 'B' }, {});
  igual(filas.filter(f => f.distractor).map(f => f.right), ['B']);
  igual(filasConDistractores([{ left: 'x', right: 'A' }], { 1: 'x' }, { a: 'A' }, { 1: 'a' }).length, 1);
});

prueba('distractores: sin clave no se da ninguna pareja por buena', () => {
  const filas = filasConDistractores([{ left: 'x', right: '' }, { left: 'y', right: '' }], { 1: 'x', 2: 'y' }, { a: 'A', b: 'B' }, {});
  igual(filas.filter(f => f.distractor).map(f => f.right), ['A', 'B']);
  igual(datosDeFilas(filas).pares, { 1: 'a', 2: 'b' });
  igual(datosDeFilas(filas).colB, { a: '', b: '', c: 'A', d: 'B' });
});

prueba('distractores: guardar conserva la opción de más y la columna A no tiene huecos', () => {
  const d = datosDeFilas([
    { left: 'ADN', right: 'Núcleo', distractor: false },
    { left: '', right: 'Pared celular', distractor: true },
    { left: '', right: '', distractor: false },            // fila vacía: se descarta
    { left: 'ATP', right: 'Mitocondria', distractor: false },
    { left: '', right: '  ', distractor: true },           // distractor sin texto: se descarta
  ]);
  igual(d.colA, { 1: 'ADN', 2: 'ATP' });
  igual(d.colB, { a: 'Núcleo', b: 'Mitocondria', c: 'Pared celular' });
  igual(d.pares, { 1: 'a', 2: 'b' });
  igual(d.clave, '1-a; 2-b');
  igual(d.distractores, 1);
});

prueba('distractores: dibujar y guardar no pierde nada (ida y vuelta)', () => {
  const colA = { 1: 'Perú', 2: 'Chile' }, colB = { a: 'Lima', b: 'Santiago', c: 'Quito', d: 'Bogotá' }, pares = { 1: 'a', 2: 'b' };
  const filas = filasConDistractores([{ left: 'Perú', right: 'Lima' }, { left: 'Chile', right: 'Santiago' }], colA, colB, pares);
  const d = datosDeFilas(filas);
  igual([d.colA, d.colB, d.pares], [colA, colB, pares]);
  // y otra vez: es estable
  const d2 = datosDeFilas(filasConDistractores([{ left: 'Perú', right: 'Lima' }, { left: 'Chile', right: 'Santiago' }], d.colA, d.colB, d.pares));
  igual([d2.colA, d2.colB, d2.pares], [colA, colB, pares]);
});

prueba('distractores: una pareja con un solo lado se conserva (el validador la marca)', () => {
  const d = datosDeFilas([{ left: 'ADN', right: '', distractor: false }, { left: 'ATP', right: 'Mitocondria', distractor: false }]);
  igual([d.colA, d.colB], [{ 1: 'ADN', 2: 'ATP' }, { a: '', b: 'Mitocondria' }]);
});

prueba('distractores: el resumen de la tarjeta', () => {
  igual(resumenDeFilas(1, 0), '1 pareja');
  igual(resumenDeFilas(3, 0), '3 parejas');
  igual(resumenDeFilas(3, 1), '3 parejas y 1 opción de más');
  igual(resumenDeFilas(2, 2), '2 parejas y 2 opciones de más');
});

// ── Numéricas: el separador de miles (la MISMA tabla que tests/test_xml_validador.py) ──
prueba('numérica: «1,000» y «1.000» son ambiguos (mil o uno con tres decimales)', () => {
  const casos = [['1,000', ['1.000', '1000']], ['1.000', ['1.000', '1000']], ['12,345', ['12.345', '12345']], ['-3.141', ['-3.141', '-3141']],
    ['999,999', ['999.999', '999999']], ['+1,500', ['+1.500', '+1500']],
    ['0,500', null], ['0.001', null], ['3,5', null], ['3.14', null], ['1000', null], ['1234,567', null], ['1,00', null], ['9.8', null], ['', null], ['abc', null]];
  for (const [txt, esperado] of casos) {
    const a = milesAmbiguo(txt);
    igual(a ? [a.leido, a.alterno] : null, esperado, `milesAmbiguo(${JSON.stringify(txt)})`);
  }
});

prueba('numérica: un número con separadores de miles de verdad se explica sin ellos', () => {
  const casos = [['1,234.5', '1234.5'], ['1.234,5', '1234.5'], ['1,234,567', '1234567'], ['12.345.678', '12345678'], ['1.234.567,89', '1234567.89'],
    ['1,000', null], ['3,5', null], ['1234', null], ['1,2345', null], ['abc', null]];
  for (const [txt, esperado] of casos) igual(sinSeparadorDeMiles(txt), esperado, `sinSeparadorDeMiles(${JSON.stringify(txt)})`);
});

prueba('numérica: el signo menos de un PDF («−3») es un número, como en el servidor', () => {
  igual(questionIssues({ num: 1, type: 'numerical', data: { stem: 'x' } }, { answer: '\u22123,5' }), []);
  igual(avisoDeMilesAmbiguo('\u22121,000').includes('puede ser -1000 o -1.000'), true);
});
prueba('numérica: el aviso en vivo y el mensaje del validador', () => {
  igual(avisoDeMilesAmbiguo('3,5'), '');
  igual(avisoDeMilesAmbiguo('1,000').includes('puede ser 1000 o 1.000') && avisoDeMilesAmbiguo('1,000').includes('sin separador de miles'), true);
  igual(detectarProblemas([{ num: 1, type: 'numerical', data: {} }], { 1: { answer: '1,000' } })[0].length, 1);
  igual(detectarProblemas([{ num: 1, type: 'numerical', data: {} }], { 1: { answer: '3,5' } }), [[]]);
  igual(questionIssues({ num: 1, type: 'numerical', data: { stem: 'x' } }, { answer: '1,234.5' }), ['La respuesta debe ser un número: escríbelo sin separador de miles (1234.5)']);
  igual(questionIssues({ num: 1, type: 'numerical', data: { stem: 'x' } }, { answer: 'abc' }), ['La respuesta debe ser un número']);
  igual(questionIssues({ num: 1, type: 'numerical', data: { stem: 'x' } }, { answer: '3,5' }), []);
});

prueba('calidad: una sola opción con formato puede delatar la respuesta', () => {
  const negrita = x => [{ t: 'p', c: [{ x, m: ['b'] }] }];
  const q = (rico) => [{ num: 1, type: 'multichoice', data: { stem: 'x', options: { A: 'uno', B: 'dos', C: 'tres' }, rico: { options: rico } } }];
  const aviso = rico => detectarProblemas(q(rico), { 1: { correct_idx: [0] } })[0].filter(a => a.includes('delatar'));
  igual(aviso({ B: negrita('dos') }), ['Solo la opción B lleva formato: puede delatar la respuesta']);
  igual(aviso({ A: negrita('uno'), B: negrita('dos') }), ['Solo la opción C no lleva formato: puede delatar la respuesta']);
  igual(aviso({}), []);
});

// ── «Según el tipo»: cuántos puntos vale CADA pregunta de un tipo; el total es la suma ──
const sinHuecos = (type, n) => Array.from({ length: n }, () => ({ type }));

prueba('por tipo: 10 de opción múltiple a 2 pts y 5 de completar a 5 pts valen 20 + 25 = 45', () => {
  const qs = [...sinHuecos('multichoice', 10), ...Array.from({ length: 5 }, () => completar(2))];
  const total = aplicarPuntosPorTipo(qs, { multichoice: 2, cloze: 5 });
  igual(total, 45);
  igual(qs.slice(0, 10).every(q => q.points === 2), true);
  igual(qs.slice(10).every(q => q.points === 5), true);
});

prueba('por tipo: acepta decimales en los tipos que no son «Completar» y suma en centésimas exactas', () => {
  const qs = [...sinHuecos('truefalse', 3), ...sinHuecos('essay', 2)];
  igual(aplicarPuntosPorTipo(qs, { truefalse: 0.5, essay: 7.25 }), 16);
  igual(qs.map(q => q.points), [0.5, 0.5, 0.5, 7.25, 7.25]);
  igual(sumaDePuntos([0.1, 0.2, 0.3]), 0.6);
});

prueba('por tipo: «Completar» vale puntos enteros y al menos uno por espacio', () => {
  const qs = [completar(2), completar(7), completar(1)];
  aplicarPuntosPorTipo(qs, { cloze: 5 });
  igual(qs.map(q => q.points), [5, 7, 5]);
  const r = [completar(3)]; aplicarPuntosPorTipo(r, { cloze: 2.5 });
  igual(r[0].points, 3);
  const s2 = [completar(2)]; aplicarPuntosPorTipo(s2, { cloze: 0 });
  igual(s2[0].points, 0);
});

prueba('por tipo: un tipo sin valor válido no se toca', () => {
  const qs = [{ type: 'multichoice', points: 4 }, { type: 'truefalse', points: 1.5 }];
  const total = aplicarPuntosPorTipo(qs, { multichoice: 3, truefalse: null });
  igual(qs.map(q => q.points), [3, 1.5]);
  igual(total, 4.5);
  igual(puntosPorTipo([{ type: 'essay', actual: 6 }], { essay: -1 }), [6]);
  igual(puntosPorTipo([{ type: 'essay', actual: 6 }], { essay: NaN }), [6]);
  igual(puntosPorTipo([{ type: 'essay', actual: 6 }], {}), [6]);
});

prueba('por tipo: qué se acepta como puntaje', () => {
  igual([0, 1, 2.5].every(puntajeValido), true);
  igual([-1, NaN, Infinity, '3', null, undefined].some(puntajeValido), false);
});

prueba('por tipo: se precarga el valor común; si las preguntas valen distinto, nada (null) y ese tipo no se toca', () => {
  igual(puntajeComunDe([2, 2, 2]), 2);
  igual(puntajeComunDe([3.57, 3.57, 3.56]), 3.57);
  igual(puntajeComunDe([2, 2, 7, 2, 2]), null);
  igual(puntajeComunDe([2, 4]), null);
  igual(puntajeComunDe([]), null);
});

prueba('total inválido no toca los puntos', () => {
  const qs = preguntas(['multichoice']);
  qs[0].points = 7;
  autoDistributePoints(qs, 0, 'equal');
  autoDistributePoints(qs, NaN, 'equal');
  igual(qs[0].points, 7);
});

prueba('fmtPoints deja los números legibles', () => {
  igual([fmtPoints(2), fmtPoints(2.5), fmtPoints(1.333)], ['2', '2.5', '1.33']);
});

prueba('los pesos por defecto cubren los 8 tipos', () => {
  igual(Object.keys(DEFAULT_TYPE_WEIGHTS).sort(),
    ['cloze', 'essay', 'matching', 'multichoice', 'numerical', 'ordering', 'shortanswer', 'truefalse']);
});

// ── Preguntas incompletas ───────────────────────────────────────────
const mc = (extra = {}, key = 'Dos') => [
  { num: 1, type: 'multichoice', data: { stem: '¿Pregunta?', options: { A: 'Uno', B: 'Dos' }, ...extra } },
  { type: 'multichoice', answer: key },
];

prueba('pregunta completa no tiene problemas', () => {
  igual(questionIssues(...mc()), []);
});

prueba('falta el enunciado', () => {
  igual(questionIssues(...mc({ stem: '   ' })), ['Falta el enunciado']);
});

prueba('falta marcar la respuesta correcta', () => {
  igual(questionIssues(...mc({}, '')), ['Falta marcar la respuesta correcta']);
});

prueba('menos de dos opciones', () => {
  igual(questionIssues(...mc({ options: { A: 'Uno' } })), ['Faltan opciones (mínimo 2)']);
});

prueba('una opción vacía entre varias', () => {
  igual(questionIssues(...mc({ options: { A: 'Uno', B: 'Dos', C: '' } })), ['Hay una opción vacía']);
});

prueba('verdadero/falso sin elegir', () => {
  igual(questionIssues({ num: 1, type: 'truefalse', data: { stem: 'Afirmación.' } },
    { type: 'truefalse', answer: '' }), ['Falta elegir Verdadero o Falso']);
  igual(questionIssues({ num: 1, type: 'truefalse', data: { stem: 'Afirmación.' } },
    { type: 'truefalse', answer: 'Falso' }), []);
});

prueba('emparejamiento: pareja a medias y mínimo de 2', () => {
  const q = { num: 1, type: 'matching', data: { stem: 'Une', col_a: { 1: 'Perú', 2: 'Chile' }, col_b: { a: 'Lima', b: '' } } };
  igual(questionIssues(q, { type: 'matching', answer: '1-a' }),
    ['Hay una pareja incompleta', 'Faltan parejas (mínimo 2)']);
});

prueba('completar: sin espacios y con un espacio vacío', () => {
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: 'Sin espacios' } }, { answer: '' }),
    ['Faltan los espacios para completar']);
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: 'La capital es [A: ]' } }, { answer: '' }),
    ['Falta la respuesta del espacio 1']);
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: 'La capital es [A: Lima / Quito]' } }, { answer: 'A. Lima' }), []);
});

prueba('completar: un espacio con una sola opción, la correcta, lo escribe el estudiante', () => {
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: 'La capital es [A: Lima]' } }, { answer: 'A. Lima' }), []);
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: '[A: uno / dos] y [B: tres]' } }, { answer: 'A. uno; B. tres' }), []);
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: '[A: ] y [B: ]' } }, { answer: '' }), ['Falta la respuesta de los espacios 1, 2']);
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: 'La capital es [A: Lima]' } }, { answer: '' }), ['Falta marcar la respuesta correcta del espacio 1']);
});

prueba('completar: una lista a medio hacer no pasa por un espacio de escribir', () => {
  const h = [{ letra: 'A', options: ['Lima'], correct_idx: [0], elegir: true }];
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: 'La capital es [A: Lima]' } }, { answer: 'A. Lima', huecos: h }),
    ['Un espacio para elegir tiene una sola opción (mínimo 2)']);
});

prueba('completar: ida y vuelta de los dos modos de un espacio', () => {
  const partes = [{ type: 'text', value: 'La capital es ' }, { type: 'blank', options: ['Lima'], correctIndices: [0], escribir: true },
    { type: 'text', value: ' y ' }, { type: 'blank', options: ['Quito', ''], correctIndices: [0], multi: false },
    { type: 'text', value: ' y ' }, { type: 'blank', options: [''], correctIndices: [], escribir: true }];
  const r = construirClozeDesdeSegmentos(partes);
  igual(r.huecos.map(x => x.elegir === true), [false, true, false]);
  const vuelta = parseClozeSegments(r.text, r.answer, r.huecos).filter(x => x.type === 'blank');
  igual(vuelta.map(x => x.escribir === true), [true, false, true]);
  igual(vuelta[0].options, ['Lima']);
  igual(vuelta[0].correctIndices, [0]);
});

// «Completar»: sin marca en el documento no se inventa respuesta.
prueba('completar sin clave: el espacio queda sin marcar (no se elige la 1.ª opción)', () => {
  const [, hueco] = parseClozeSegments('La capital es [A: Lima / Quito].', '');
  igual(hueco.correctIndices, []);
  igual(hueco.multi, false);
  igual(parseClozeSegments('Es [A: uno / dos]', 'B. otra')[1].correctIndices, []);
});

prueba('completar con clave: se marca la opción que dice la clave', () => {
  igual(parseClozeSegments('La capital es [A: Lima / Quito].', 'A. Quito')[1].correctIndices, [1]);
  igual(parseClozeSegments('[A: x / y] y [B: 1 / 2]', 'A. y; B. 1 | 2').filter(s => s.type === 'blank').map(s => s.correctIndices), [[1], [0, 1]]);
});

prueba('completar: clave sin letra para un único espacio se respeta', () => {
  igual(parseClozeSegments('Es un [A: vegetal / mineral]', 'vegetal')[1].correctIndices, [0]);
  igual(parseClozeSegments('Es un [A: vegetal / mineral]', 'mineral')[1].correctIndices, [1]);
});

prueba('completar: la clave que no coincide con ninguna opción deja el espacio sin marcar', () => {
  igual(parseClozeSegments('Es [A: uno / dos]', 'A. tres')[1].correctIndices, []);
});

prueba('completar sin respuesta en la clave es una pregunta incompleta', () => {
  const q = { num: 1, type: 'cloze', data: { text: 'La capital es [A: Lima / Quito].' } };
  igual(questionIssues(q, { answer: '' }), ['Falta marcar la respuesta correcta del espacio 1']);
  igual(questionIssues(q, undefined), ['Falta marcar la respuesta correcta del espacio 1']);
  igual(questionIssues(q, { answer: 'A. Lima' }), []);
});

prueba('completar: avisa qué espacios faltan por marcar', () => {
  const q = { num: 1, type: 'cloze', data: { text: '[A: a / b] uno [B: c / d] dos [C: e / f]' } };
  igual(questionIssues(q, { answer: 'B. c' }), ['Falta marcar la respuesta correcta de los espacios 1, 3']);
  igual(questionIssues(q, { answer: 'A. a; B. c; C. f' }), []);
  igual(questionIssues(q, { answer: 'A. a; B. SIN_RESPUESTA; C. f' }), ['Falta marcar la respuesta correcta del espacio 2']);
});

prueba('completar: la clave de un solo espacio sin letra vale (como en el backend)', () => {
  const q = { num: 1, type: 'cloze', data: { text: 'Es un [A: vegetal / mineral]' } };
  igual(questionIssues(q, { answer: 'vegetal' }), []);
});

prueba('completar: un espacio para elegir sin opciones no repite el aviso de falta de marca', () => {
  igual(questionIssues({ num: 1, type: 'cloze', data: { text: 'La capital es [A: ]' } },
    { answer: '', huecos: [{ letra: 'A', options: [], correct_idx: [], elegir: true }] }), ['Un espacio no tiene opciones']);
});

prueba('respuesta corta y numérica', () => {
  igual(questionIssues({ num: 1, type: 'shortanswer', data: { stem: '¿Capital?' } }, { answer: '' }),
    ['Falta la respuesta']);
  igual(questionIssues({ num: 1, type: 'numerical', data: { stem: '2+2' } }, { answer: 'cuatro' }),
    ['La respuesta debe ser un número']);
  igual(questionIssues({ num: 1, type: 'numerical', data: { stem: '2+2' } }, { answer: '4,5' }), []);
});

prueba('ensayo solo necesita enunciado', () => {
  igual(questionIssues({ num: 1, type: 'essay', data: { stem: 'Explica…' } }, { answer: '' }), []);
});

// La versión anterior (cuadrática), como referencia: la nueva debe dar
// exactamente lo mismo en cualquier texto.
function _clozeAnterior(text) {
  const out = []; let i = 0; const n = text.length;
  while (i < n) {
    if (text[i] !== '[') { i++; continue; }
    const m = /^([A-Za-z]):\s*/.exec(text.slice(i + 1));
    if (!m) { i++; continue; }
    const b = i + 1 + m[0].length; let d = 1, j = b;
    while (j < n && d) { if (text[j] === '[') d++; else if (text[j] === ']') d--; j++; }
    if (d) { i++; continue; }
    out.push({ start: i, end: j, letter: m[1], optionsRaw: text.slice(b, j - 1) }); i = j;
  }
  return out;
}

prueba('findClozeBrackets da lo mismo que la versión anterior en 3 000 textos al azar', () => {
  let semilla = 7;
  const azar = () => (semilla = (semilla * 1103515245 + 12345) % 2147483648) / 2147483648;
  for (let k = 0; k < 3000; k++) {
    const t = Array.from({ length: Math.floor(azar() * 60) }, () => '[]A: x/b'[Math.floor(azar() * 8)]).join('');
    igual(findClozeBrackets(t), _clozeAnterior(t), `texto «${t}»`);
  }
});

prueba('findClozeBrackets con 100 000 «[A:» no es cuadrático (menos de 2 s)', () => {
  // Una versión cuadrática tardaría decenas de segundos; el margen amplio evita falsos fallos en equipos lentos (el CI de Windows tardó 437 ms).
  const t0 = performance.now();
  findClozeBrackets('[A:'.repeat(100000));
  const ms = performance.now() - t0;
  if (ms > 2000) throw new Error(`tardó ${Math.round(ms)} ms`);
});

// ── Duración estimada de la conversión ──────────────────────────────
prueba('duracionValida descarta lo que no es una conversión real', () => {
  igual([0, 0.2, 5, 90, 3600, 3601, 1.7e9, -4, NaN, Infinity, null, undefined, '12'].map(duracionValida),
    [false, false, true, true, true, false, false, false, false, false, false, false, false]);
});

prueba('estimarDuracion promedia solo las duraciones válidas', () => {
  igual(estimarDuracion([10, 20, 30], 'text'), 20);
  igual(estimarDuracion([10, 1.7e9, 30, NaN, -5], 'text'), 20);
});

prueba('estimarDuracion sin datos válidos cae al valor por defecto del tipo', () => {
  igual(estimarDuracion([], 'text'), 12);
  igual(estimarDuracion(undefined, 'images'), 40);
  igual(estimarDuracion([1.7e9, 1.7e9], 'normalize'), 90);
  igual(estimarDuracion('basura', 'inventado'), 12);
});

prueba('avance: la barra frena dentro de su tramo y nunca llega al borde', () => {
  igual(av.avanceEnTramo(10, 90, 0, 20), 10);
  const enPrevisto = av.avanceEnTramo(10, 90, 20, 20);
  if (enPrevisto < 70 || enPrevisto > 80) throw new Error(`en lo previsto va por ${enPrevisto}`);
  if (!(av.avanceEnTramo(10, 90, 10000, 20) < 90)) throw new Error('llegó al borde del tramo');
  if (!(av.avanceEnTramo(10, 90, 30, 20) > av.avanceEnTramo(10, 90, 20, 20))) throw new Error('no siguió avanzando');
  igual(av.siguientePosicion(50, 40), 50, 'no retrocede:');
  igual(av.siguientePosicion(50, 120), 99, 'no se llena antes de terminar:');
});

prueba('avance: el reloj dice el restante y, pasado lo previsto, que tarda más (nunca «~0:01» eterno)', () => {
  const a = av.reloj(10, 40);
  igual([a.transcurrido, a.restante, a.tarde], ['0:10', '~0:30', false]);
  igual(av.reloj(40, 40).restante, '~0:01');
  const b = av.reloj(50, 40);
  igual([b.tarde, b.muyTarde, b.texto], [true, false, 'Tarda más de lo habitual, pero sigue trabajando']);
  igual(av.reloj(130, 40).muyTarde, true);
  igual(av.reloj(100, 40).muyTarde, false, 'menos de 2 minutos no es «mucho»:');
  igual(av.mmss(65), '1:05');
});

prueba('avance: la barra por etapas reparte la posición y nunca muestra llena la etapa en curso', () => {
  const C = av.ETAPAS.convertir;
  igual(av.repartoDeEtapas(C, 0), { actual: 0, llenos: [0, 0, 0] });
  igual(av.repartoDeEtapas(C, 4), { actual: 0, llenos: [0.5, 0, 0] });
  igual(av.repartoDeEtapas(C, 51), { actual: 1, llenos: [1, 0.5, 0] });
  // Manda quien trabaja: con la barra ya en 94 la IA puede seguir, y «Ordenar» ni se marca ni se llena.
  igual(av.repartoDeEtapas(C, 94, 1), { actual: 1, llenos: [1, 0.985, 0] });
  igual(av.repartoDeEtapas(C, 94, 2), { actual: 2, llenos: [1, 1, 0] });
  igual(av.repartoDeEtapas(av.ETAPAS.generar, 99).llenos, [0.985]);
  igual([av.repartoDeEtapas(C, 'x').actual, av.repartoDeEtapas(C, 500).actual, av.repartoDeEtapas(C, 10, 9).actual], [0, 2, 2]);
  for (const [k, etapas] of Object.entries(av.ETAPAS)) {
    igual(etapas.at(-1).hasta, 100, `${k} acaba en 100:`);
    igual(etapas.every((e, i) => e.nombre && e.icono && e.peso > 0 && e.hasta > (i ? etapas[i - 1].hasta : 0)), true, `${k}:`);
  }
  igual(av.ETAPAS.crear[0].hasta, av.TRAMOS_CREAR.escribir[1], 'Cato cambia de etapa donde cambia de tramo:');
});

prueba('avance: Cato estima con lo medido en este equipo y descarta datos dañados', () => {
  igual([av.previstoCorto({}, 'temas'), av.previstoCorto({}, 'propuesta')], [5, 8]);
  igual(av.previstoCrear({}, 10), 5 + 1.6 * 10);
  let m = av.registrarMedida({}, 'crear', 25, 10);
  igual(m.porPregunta, [2]);
  igual(av.previstoCrear(m, 10), 25);
  m = av.registrarMedida(m, 'temas', 6);
  m = av.registrarMedida(m, 'temas', 1.7e9);
  igual(m.temas, [6]);
  igual(av.previstoCorto({ propuesta: ['x', NaN, -3] }, 'propuesta'), 8);
  for (let i = 0; i < 9; i++) m = av.registrarMedida(m, 'propuesta', 5);
  igual(m.propuesta.length, av.RECIENTES);
});

prueba('stopProgress(true) sin startProgress no guarda ninguna duración', () => {
  const CLAVE = 'moodle_conversion_timings_v1';
  const respaldo = localStorage.getItem(CLAVE);
  const nodos = ['progress-elapsed', 'progress-eta'].map(id => {
    const el = document.createElement('div'); el.id = id; document.body.append(el); return el;
  });
  try {
    localStorage.setItem(CLAVE, '{}');
    stopProgress(true); // como hace generateXml: nunca se llamó a startProgress
    igual(JSON.parse(localStorage.getItem(CLAVE)), {});
  } finally {
    nodos.forEach(n => n.remove());
    if (respaldo === null) localStorage.removeItem(CLAVE); else localStorage.setItem(CLAVE, respaldo);
  }
});

// ── Textos de error ─────────────────────────────────────────────────
prueba('detalleDeError: un texto se deja tal cual', () => {
  igual(detalleDeError('El archivo está vacío.', 'x'), 'El archivo está vacío.');
  igual(detalleDeError('   ', 'respaldo'), 'respaldo');
});

prueba('detalleDeError: una lista 422 de FastAPI no se vuelve «[object Object]»', () => {
  const t = detalleDeError([{ loc: ['body', 'file'], msg: 'Field required', type: 'missing' }], 'x');
  igual(typeof t, 'string');
  igual(t.includes('object'), false);
  igual(t.includes('«file»'), true);
  igual(detalleDeError([{ loc: ['body', 'points'], msg: 'Input should be a valid number', type: 'float_parsing' }], 'x').includes('valid number'), true);
  igual(detalleDeError([], 'respaldo'), 'respaldo');
});

prueba('detalleDeError: un objeto con errors se conserva y uno con message da el texto', () => {
  const o = { message: 'Errores', errors: ['a', 'b'] };
  igual(detalleDeError(o, 'x'), o);
  igual(detalleDeError({ message: 'Algo pasó' }, 'x'), 'Algo pasó');
  igual(detalleDeError({}, 'respaldo'), 'respaldo');
  igual(detalleDeError(null, 'respaldo'), 'respaldo');
});

prueba('humanizeSkipReason: frases cortas; un motivo desconocido va tal cual, sin el prefijo técnico', () => {
  igual(humanizeSkipReason('Error: algo raro con la Pregunta 3 (zzz).'), 'No pasó la comprobación: algo raro con la Pregunta 3 (zzz).');
  igual(humanizeSkipReason(''), 'No pasó la comprobación.');
  igual(humanizeSkipReason('no tiene una respuesta correcta especificada'), 'El documento no marca su respuesta.');
  igual(humanizeSkipReason('Es arrastrar y soltar: no se puede editar aquí.'), 'Es arrastrar y soltar: no se puede editar aquí.');
  const falta = 'Está en tu documento y no quedó entre las preguntas convertidas. Agrégala y revísala.';
  igual(humanizeSkipReason(falta), falta);
});

prueba('crearIconos no falla sin la biblioteca de íconos ni sin root', () => {
  const previo = window.lucide;
  try {
    window.lucide = undefined;
    crearIconos(); crearIconos(document.body);
    const llamadas = [];
    window.lucide = { createIcons: (o) => llamadas.push(o) };
    crearIconos(document.body); crearIconos();
    igual(llamadas[0].root === document.body, true);
    igual(llamadas[1], undefined);
  } finally { window.lucide = previo; }
});

// ── «En cola» y avisos al generar el XML ────────────────────────────
prueba('etapa «queue»: muestra el aviso sin cambiar el subtítulo y la siguiente etapa lo quita', () => {
  const nodos = ['progress-subtitle', 'progress-detail'].map(id => {
    const el = document.createElement('div'); el.id = id; document.body.append(el); return el;
  });
  try {
    nodos[0].textContent = 'Leyendo el texto del examen…';
    onProgressStage({ type: 'stage', key: 'queue', message: 'Hay otras conversiones en curso…' });
    igual(nodos[1].textContent, 'Hay otras conversiones en curso…');
    igual(nodos[0].textContent, 'Leyendo el texto del examen…');
    onProgressStage({ type: 'stage', key: 'extract', message: 'Extrayendo…' });
    igual(nodos[1].textContent, '');
    igual(nodos[0].textContent, 'Extrayendo…');
    onProgressQueue({}); // sin mensaje: texto por defecto
    igual(nodos[1].textContent, 'En cola: esperando otra conversión…');
  } finally { nodos.forEach(n => n.remove()); }
});

prueba('avisosDelXml: el motivo del Historial va primero y lo raro se ignora', () => {
  igual(avisosDelXml({}), []);
  igual(avisosDelXml(null), []);
  igual(avisosDelXml({ avisos: ['a', '', 3, null, 'b'] }), ['a', 'b']);
  igual(avisosDelXml({ historial_guardado: true, aviso_historial: 'x' }), []);
  igual(avisosDelXml({ historial_guardado: false, aviso_historial: 'No se guardó', avisos: ['a'] }), ['No se guardó', 'a']);
  igual(avisosDelXml({ historial_guardado: false }).length, 1);
});

// ── De dónde sale la respuesta y si conviene revisarla (editor/procedencia.js) ──
const motivos = (d, tipo = 'multichoice') => proc.motivosDeRevision(d, tipo);
const DEDUCIDA = 'La IA dedujo la respuesta: confírmala con tu documento';

prueba('revisar: lo normal no lleva ninguna marca (clave o marca del documento, sin campos, o confianza media suya)', () => {
  igual([motivos({}), motivos(null), motivos({ origen_respuesta: 'documento', confianza: 'alta' }),
    motivos({ origen_respuesta: 'marca', confianza: 'alta', answer_from_marks: true }), motivos({ origen_respuesta: 'documento', confianza: 'media' })],
  [[], [], [], [], []]);
  igual(proc.revisionHtml([]), '');
});
prueba('revisar: una pregunta de la IA tiene UN motivo, no «origen» y «confianza» por separado', () => {
  igual(motivos({ origen_respuesta: 'ia', confianza: 'media' }), [DEDUCIDA]);
  igual(motivos({ origen_respuesta: 'ia', confianza: 'baja' }), ['La IA dedujo la respuesta con poca seguridad: compárala con tu documento']);
  igual(motivos({ origen_respuesta: 'sugerida', confianza: 'baja' }), ['Aceptaste una respuesta sugerida por la IA: verifícala']);
  igual(motivos({ origen_respuesta: 'documento', confianza: 'baja' }), ['La respuesta es dudosa: compárala con tu documento']);
});
prueba('revisar: las señales concretas dicen qué mirar y no se repiten con «poca seguridad»', () => {
  igual(motivos({ origen_respuesta: 'ia', confianza: 'baja', color_review_hint: true }), [DEDUCIDA, 'La marca de la respuesta no se leyó con certeza']);
  igual(motivos({ origen_respuesta: 'documento', confianza: 'baja', low_confidence: true }), ['Una imagen o parte del texto se leyó con dificultad']);
  igual(motivos({ low_confidence: true }), ['Una imagen o parte del texto se leyó con dificultad']);
  igual(motivos({ from_table: true }, 'matching'), ['Se armó a partir de un cuadro del documento']);
  igual(motivos({ rescatada: true }), ['La IA la había omitido: comprueba el enunciado, el tipo y la respuesta']);
});
prueba('revisar: lo que el docente corrigió queda revisado; un ensayo no habla de su respuesta', () => {
  igual(motivos({ origen_respuesta: 'docente', confianza: 'baja', color_review_hint: true, from_table: true }), []);
  igual(motivos({ origen_respuesta: 'ia', confianza: 'baja' }, 'essay'), []);
  igual(motivos({ low_confidence: true }, 'essay'), ['Una imagen o parte del texto se leyó con dificultad']);
});
prueba('revisar: la marca lleva ícono y texto, admite varios motivos y no inyecta HTML', () => {
  const una = proc.revisionHtml([DEDUCIDA]);
  igual(una.includes('data-lucide="eye"') && una.includes('<strong>Revisar:</strong>') && !una.includes('<ul>'), true);
  igual(proc.revisionHtml([DEDUCIDA, 'Parece repetida con la pregunta 2']).split('<li>').length - 1, 2);
  igual(proc.revisionHtml(['<img onerror=x>']).includes('<img'), false);
});
prueba('página: solo con un número válido; botón únicamente si hay original en esta sesión', () => {
  igual([proc.paginaHtml({ page: 0 }), proc.paginaHtml({ page: 2.5 }), proc.paginaHtml({ page: '<img>' }), proc.paginaHtml(null)], ['', '', '', '']);
  const sin = proc.paginaHtml({ page: 3 });
  const con = proc.paginaHtml({ page: 3 }, { original: true });
  igual(sin.includes('Pág. 3') && !sin.includes('<button'), true);
  igual(con.includes('data-accion="verOriginal"') && con.includes('ver esta pregunta en el documento original'), true);
});
prueba('Word: el botón «Ver original» solo con original en esta sesión y bloques válidos', () => {
  const dato = { bloques: [3, 6] };
  igual(proc.paginaHtml(dato, { tipo: 'docx' }), '');
  const con = proc.paginaHtml(dato, { original: true, tipo: 'docx' });
  igual(con.includes('data-accion="verOriginal"') && con.includes('Ver original') && !con.includes('Pág.'), true);
  igual([null, {}, { bloques: [1] }, { bloques: [5, 2] }, { bloques: [-1, 2] }, { bloques: ['a', 'b'] }, { bloques: [1.5, 2] }]
    .map(d => proc.paginaHtml(d, { original: true, tipo: 'docx' })), ['', '', '', '', '', '', '']);
  // sin tipo (un PDF) todo sigue igual: una página con su número
  igual(proc.paginaHtml({ page: 3, bloques: [1, 2] }, { original: true }).includes('Pág. 3'), true);
  igual(proc.paginaHtml({ page: 3 }, { original: true, tipo: 'docx' }), '');
});
prueba('Word: dirección de los párrafos y bloques válidos', () => {
  igual(bloquesDe({ bloques: [2, 5] }), [2, 5]);
  igual([null, {}, { bloques: [5, 2] }, { bloques: [-1, 2] }, { bloques: [1] }].map(bloquesDe), [null, null, null, null, null]);
  igual(urlDocumento('abc', [2, 5]), '/api/original/abc/documento?desde=2&hasta=5');
  igual(urlDocumento('a b', [2, 5], 12), '/api/original/a%20b/documento?desde=2&hasta=5&contexto=12');
});
prueba('original: dice de dónde salió la respuesta (también lo normal); un ensayo o un valor raro, nada', () => {
  const o = (v, tipo = 'multichoice') => proc.origenHtml({ origen_respuesta: v }, tipo).replace(/<[^>]+>/g, '');
  igual([o('documento'), o('marca'), o('ia'), o('sugerida'), o('docente')],
    ['De la clave del documento', 'De una marca del documento', 'Deducida por la IA', 'Sugerida por la IA', 'Editada por ti']);
  igual([o('"><b>'), o('ia', 'essay')], ['', '']);
});

prueba('respuesta cambiada: sin cambio (foco, clic) no cuenta; sin referencia tampoco', () => {
  const f = proc.firmaRespuesta('multichoice', { letras: ['B'], respuesta: 'Java' });
  igual(proc.respuestaCambio(f, proc.firmaRespuesta('multichoice', { letras: ['B'], respuesta: 'Java' })), false);
  igual(proc.respuestaCambio(undefined, f), false);
  igual(proc.respuestaCambio(f, undefined), false);
});
prueba('respuesta cambiada: otra opción, V/F, huecos, parejas, texto o número sí cuentan', () => {
  const cambia = (tipo, antes, despues) => proc.respuestaCambio(proc.firmaRespuesta(tipo, antes), proc.firmaRespuesta(tipo, despues));
  igual(cambia('multichoice', { letras: ['B'] }, { letras: ['B', 'D'] }), true);
  igual(cambia('truefalse', { respuesta: 'Verdadero' }, { respuesta: 'Falso' }), true);
  igual(cambia('cloze', { respuesta: 'A. 10', huecos: ['A:10 / 20'] }, { respuesta: 'A. 20', huecos: ['A:10 / 20'] }), true);
  igual(cambia('cloze', { respuesta: 'A. 10', huecos: ['A:10 / 20'] }, { respuesta: 'A. 10', huecos: ['A:10 / 20 / 30'] }), true);
  const par = (b) => ({ colA: { 1: 'Sol' }, colB: { a: b }, pares: { 1: 'a' } });
  igual(cambia('matching', par('Estrella'), par('Planeta')), true);
  igual(cambia('shortanswer', { respuesta: 'ATP' }, { respuesta: 'ADN' }), true);
  igual(cambia('numerical', { respuesta: '3' }, { respuesta: '4' }), true);
});
prueba('respuesta cambiada: corregir el texto de una opción errónea no cambia la respuesta', () => {
  const a = proc.firmaRespuesta('multichoice', { letras: ['A'], respuesta: 'Python' });
  const b = proc.firmaRespuesta('multichoice', { letras: ['A'], respuesta: 'Python' });
  igual(proc.respuestaCambio(a, b), false);
  igual(proc.respuestaCambio(proc.firmaRespuesta('truefalse', { respuesta: 'verdadero ' }), proc.firmaRespuesta('truefalse', { respuesta: 'Verdadero' })), false);
});
prueba('marcarSiCambio: pone «docente» solo si cambió y deja confianza, page y recuadro idénticos', () => {
  const base = () => ({ stem: 'x', origen_respuesta: 'ia', confianza: 'baja', page: 4, recuadro: [0.1, 0.2, 0.9, 0.5] });
  const sin = proc.marcarSiCambio(base(), false);
  igual(sin, base());
  const con = proc.marcarSiCambio(base(), true);
  igual(con, { ...base(), origen_respuesta: 'docente' });
  igual(proc.marcarSiCambio(null, true), null);
  igual(proc.marcarSiCambio({}, true), { origen_respuesta: 'docente' });
});

prueba('filtro «Para revisar» reutiliza el filtro por tipo: todas, un tipo o las marcadas', () => {
  const preg = [
    { type: 'multichoice', data: { origen_respuesta: 'ia' } },
    { type: 'truefalse', data: { origen_respuesta: 'documento', confianza: 'baja' } },
    { type: 'truefalse', data: { origen_respuesta: 'documento', confianza: 'alta' } },
    { type: 'essay', data: {} },
    { type: 'cloze', data: { origen_respuesta: 'docente', confianza: 'baja' } },
  ];
  const ver = (f) => preg.filter(q => proc.coincideConFiltro(f, { tipo: q.type, revisar: proc.requiereRevision(q.data, q.type) })).length;
  igual([ver('all'), ver('truefalse'), ver(proc.FILTRO_REVISAR), ver('cloze')], [5, 2, 2, 1]);
  igual(proc.contarRevisarPrimero(preg), 2);
  igual(proc.contarRevisarPrimero(null), 0);
});

prueba('conservación: los 4 campos salen idénticos al copiar la pregunta, sin las imágenes', () => {
  const q = {
    num: 7, type: 'multichoice', points: 2.5,
    data: { stem: 'x', options: { A: 'a', B: 'b' }, images: [{ mime: 'image/png', b64: 'AAAA' }],
      origen_respuesta: 'marca', confianza: 'media', page: 12, recuadro: [0.05, 0.1, 0.95, 0.4] },
  };
  const c = proc.copiaSinImagenes(q);
  for (const campo of ['origen_respuesta', 'confianza', 'page', 'recuadro']) igual(c.data[campo], q.data[campo], campo);
  igual('images' in c.data, false);
  igual(c.num, 7);
  c.data.recuadro[0] = 9;                       // es una copia: no toca la original
  igual(q.data.recuadro[0], 0.05);
});
prueba('conservación: borrador, reabrir del Historial, borrar y deshacer, cambiar tipo y repartir puntos no pierden los campos', () => {
  const campos = (d) => ({ o: d.origen_respuesta, c: d.confianza, p: d.page, r: d.recuadro });
  const q0 = { num: 3, type: 'truefalse', points: 1,
    data: { stem: 'x', origen_respuesta: 'ia', confianza: 'baja', page: 5, recuadro: [0.1, 0.25, 0.9, 0.6] } };
  const esperado = campos(q0.data);
  // borrador (localStorage) y editor_json del Historial: ida y vuelta por JSON
  const vuelta = JSON.parse(JSON.stringify({ questions: [q0], answer_key: { 3: { type: 'truefalse', answer: 'Verdadero' } } }));
  igual(campos(vuelta.questions[0].data), esperado);
  // collectEditorData en cada recorrido: se copia con copiaSinImagenes
  let q = proc.copiaSinImagenes(vuelta.questions[0]);
  // borrar y deshacer: el objeto borrado se guarda tal cual y se reinserta
  const borrada = q; const res = { questions: [] }; res.questions.splice(0, 0, borrada);
  q = proc.copiaSinImagenes(res.questions[0]);
  igual(campos(q.data), esperado);
  // cambiar de tipo (V/F → respuesta corta) y repartir puntos: solo cambia el origen
  q.type = 'shortanswer'; proc.marcarSiCambio(q.data, true);
  autoDistributePoints([q], 10, 'byType');
  igual(campos(q.data), { ...esperado, o: 'docente' });
  q = proc.copiaSinImagenes(q);
  igual(campos(q.data), { ...esperado, o: 'docente' });
});

// ── Respuestas por índice (opciones con « | » o « / » dentro) ─────────
prueba('indicesUtilizables: enteros dentro de rango, sin repetir; si no, null', () => {
  igual(indicesUtilizables([1, 0, 1], 3), [1, 0]);
  igual(indicesUtilizables([], 3), null);
  igual(indicesUtilizables(undefined, 3), null);
  igual(indicesUtilizables([3], 3), null);
  igual(indicesUtilizables([-1], 3), null);
  igual(indicesUtilizables(['1'], 3), null);
  igual(indicesUtilizables([1.5], 3), null);
});

prueba('opción múltiple: una opción "x | y" marcada viaja como posición y no se parte', () => {
  const op = { A: 'a || b', B: 'x | y', C: 'x & y', D: 'ninguna' };
  const clave = claveDeOpcionMultiple(op, ['B']);
  igual(clave, { answer: 'x | y', correct_idx: [1] });
  igual(letrasCorrectasPorIndice(op, clave), ['B']);
  // varias correctas, una de ellas con " | " dentro
  const varias = claveDeOpcionMultiple(op, ['A', 'B']);
  igual(varias, { answer: 'a || b | x | y', correct_idx: [0, 1] });
  igual(letrasCorrectasPorIndice(op, varias), ['A', 'B']);
  igual(splitAnswers(varias.answer), ['a || b', 'x', 'y']); // el texto solo no alcanza
});

prueba('opción múltiple: sin posiciones, o con texto distinto, se vuelve al texto de siempre', () => {
  const op = { A: 'x | y', B: 'z' };
  igual(letrasCorrectasPorIndice(op, { answer: 'z' }), null);                       // clave vieja
  igual(letrasCorrectasPorIndice(op, { answer: 'z', correct_idx: [0] }), null);      // texto editado aparte
  igual(letrasCorrectasPorIndice(op, { answer: 'x | y', correct_idx: [5] }), null); // fuera de rango
  igual(letrasCorrectasPorIndice(op, null), null);
  igual(claveDeOpcionMultiple(op, []), { answer: '' });                             // nada marcado: sin correct_idx
  igual(claveDeOpcionMultiple({ A: '', B: 'z' }, ['A']), { answer: '' });            // opción vacía no cuenta
});

prueba('completar: una opción "10 / 2" se conserva entera con la estructura de huecos', () => {
  const texto = 'Resultado: [A: 10 / 2 / 5 / 3]';
  const huecos = [{ letra: 'A', options: ['10 / 2', '5', '3'], correct_idx: [0] }];
  // el texto solo se parte mal...
  igual(parseClozeSegments(texto, 'A. 10 / 2')[1].options, ['10', '2', '5', '3']);
  // ...con la estructura no
  const [, hueco] = parseClozeSegments('Resultado: [A: 10 / 2 / 5 / 3]', 'A. 10 / 2', huecos);
  igual(hueco.options, ['10 / 2', '5', '3']);
  igual(hueco.correctIndices, [0]);
});

prueba('completar: una correcta "x | y" y varias correctas con la estructura', () => {
  const huecos = [
    { letra: 'A', options: ['x | y', 'z'], correct_idx: [0] },
    { letra: 'B', options: ['a', 'b | c', 'd'], correct_idx: [1, 2] },
  ];
  const texto = '[A: x | y / z] y [B: a / b | c / d]';
  const clave = 'A. x | y; B. b | c | d';
  const bs = parseClozeSegments(texto, clave, huecos).filter(s => s.type === 'blank');
  igual(bs.map(b => b.options), [['x | y', 'z'], ['a', 'b | c', 'd']]);
  igual(bs.map(b => b.correctIndices), [[0], [1, 2]]);
  igual(bs.map(b => b.multi), [false, true]);
});

prueba('completar: ida y vuelta del constructor (texto, clave y huecos) sin perder nada', () => {
  const segs = [
    { type: 'text', value: 'Calcula ' },
    { type: 'blank', options: ['10 / 2', ' ', '5', 'x | y'], correctIndices: [0, 3], multi: true },
    { type: 'text', value: ' y ' },
    { type: 'blank', options: ['uno', 'dos'], correctIndices: [], multi: false },
  ];
  const r = construirClozeDesdeSegmentos(segs);
  igual(r.text, 'Calcula [A: 10 / 2 / 5 / x | y] y [B: uno / dos]');
  igual(r.answer, 'A. 10 / 2 | x | y');
  igual(r.huecos, [
    { letra: 'A', options: ['10 / 2', '5', 'x | y'], correct_idx: [0, 2] },
    { letra: 'B', options: ['uno', 'dos'], correct_idx: [] },
  ]);
  const vuelta = parseClozeSegments(r.text, r.answer, r.huecos);
  igual(vuelta.filter(s => s.type === 'blank').map(b => [b.options, b.correctIndices]),
    [[['10 / 2', '5', 'x | y'], [0, 2]], [['uno', 'dos'], []]]);
});

prueba('completar: estado viejo (sin huecos) o que ya no concuerda se reconstruye como antes', () => {
  igual(parseClozeSegments('Es [A: uno / dos]', 'A. dos')[1].correctIndices, [1]);
  igual(parseClozeSegments('Es [A: uno / dos]', 'A. dos', undefined)[1].correctIndices, [1]);
  igual(parseClozeSegments('Es [A: uno / dos]', 'A. dos', [])[1].correctIndices, [1]);
  // enunciado editado por otro lado: la estructura vieja se ignora
  const vieja = [{ letra: 'A', options: ['uno', 'tres'], correct_idx: [1] }];
  igual(parseClozeSegments('Es [A: uno / dos]', 'A. tres', vieja)[1].options, ['uno', 'dos']);
  igual(huecoDeEstructura(vieja, 'A', 'uno / dos', 'A. tres'), null);
  // clave editada aparte: se conservan las opciones pero las posiciones no valen
  const h = huecoDeEstructura([{ letra: 'A', options: ['uno', 'dos'], correct_idx: [0] }], 'A', 'uno / dos', 'A. dos');
  igual(h, { options: ['uno', 'dos'], indices: null });
  igual(parseClozeSegments('Es [A: uno / dos]', 'A. dos', [{ letra: 'A', options: ['uno', 'dos'], correct_idx: [0] }])[1].correctIndices, [1]);
});

// ── Tarjetas plegables (editor/plegado-logica.js) ───────────────────────────
prueba('plegado: la primera vez se abren TODAS las preguntas (con o sin avisos)', () => {
  // En un renglón no salen barras ni LaTeX (3.31)
  igual(enUnaLinea('Observa:\n| Mes | Piezas |\n| Enero | 45 |\n¿Cuál?'), 'Observa: [tabla] ¿Cuál?');
  igual(enUnaLinea('Sea \\(x^2 + 1\\) y \\(\\frac{a}{b}\\).'), 'Sea x^2 + 1 y [fórmula].');
  igual(enUnaLinea('\\[\\int_0^1 x\\,dx\\] vale'), '[fórmula] vale');
  igual(enUnaLinea('El valor |x| y a | b | c'), 'El valor |x| y a | b | c', 'una barra suelta no es una tabla');
  igual(enUnaLinea('| sola |'), '| sola |');
  igual(enUnaLinea('\\( sin cerrar'), '\\( sin cerrar');
  igual(enUnaLinea(null), '');
  igual(enunciadoDe({ stem: 'Hola\nmundo' }), 'Hola mundo');
  igual(enunciadoDe({ text: 'El agua es [C: H2O / H3O] y hierve a [C: 100 / 50].' }), 'El agua es ____ y hierve a ____.', '«Completar» no salía en las listas de Exportar');
  igual(enunciadoDe(null), '');
  igual(abiertasPorDefecto([{}, {}, {}]), [true, true, true]);
  igual(abiertasPorDefecto([{}, { revisar: true }, {}, { incompleta: true }]), [true, true, true, true]);
  igual(abiertasPorDefecto(Array.from({ length: 40 }, () => ({}))).every(Boolean), true, 'también en una evaluación larga');
});
prueba('plegado: listas vacías o inválidas no rompen', () => {
  igual(abiertasPorDefecto([]), []);
  igual(abiertasPorDefecto(null), []);
});
prueba('plegado: el resumen se recorta a una línea con «…» y colapsa espacios y saltos', () => {
  igual(recortar('  Hola\n\n  mundo  '), 'Hola mundo');
  igual(recortar(null), '');
  const largo = recortar('palabra '.repeat(50), 40);
  igual(largo.length <= 40 && largo.endsWith('…'), true);
  igual(recortar('corto', 10), 'corto');
});
// ── Revisión con el original (ui/original-logica.js) ─────────────────────────
prueba('original: la dirección de la imagen lleva página, vista, recuadro y zoom', () => {
  const rec = [0.1, 0.2, 0.6, 0.3];
  igual(urlOriginal('abc', 3, { vista: 'recorte', recuadro: rec, zoom: 1 }), '/api/original/abc/pagina/3?vista=recorte&recuadro=0.1%2C0.2%2C0.6%2C0.3');
  igual(urlOriginal('abc', 3, { vista: 'pagina', recuadro: rec, zoom: 2 }), '/api/original/abc/pagina/3?vista=pagina&recuadro=0.1%2C0.2%2C0.6%2C0.3&zoom=2');
  // sin recuadro válido solo hay página completa, aunque se pida el recorte
  igual(urlOriginal('abc', 3, { vista: 'pagina', ancho: 1800 }), '/api/original/abc/pagina/3?vista=pagina&ancho=1800');
  igual(urlOriginal('abc', 1, { vista: 'recorte', recuadro: null }), '/api/original/abc/pagina/1?vista=pagina');
  igual(urlOriginal('abc', 1, { vista: 'recorte', recuadro: [0.5, 0.5, 0.5, 0.5] }), '/api/original/abc/pagina/1?vista=pagina');
});
prueba('original: el id se escapa en la dirección', () => {
  igual(urlOriginal('a/b?c', 1).startsWith('/api/original/a%2Fb%3Fc/pagina/1'), true);
});
prueba('original: recuadro y página válidos', () => {
  igual(recuadroValido([0, 0, 1, 1]), true);
  igual([null, [], [0, 0, 1], [0, 0, 2, 1], [0.6, 0, 0.1, 1], ['a', 0, 1, 1]].map(recuadroValido), [false, false, false, false, false, false]);
  igual([paginaDe({ page: 4 }), paginaDe({ page: 0 }), paginaDe({ page: 2.5 }), paginaDe({}), paginaDe(null)], [4, null, null, null, null]);
});
prueba('densidad: las páginas se piden con los píxeles que ocupan en cada pantalla', () => {
  igual([anchoReal(880, 1), anchoReal(880, 1.33), anchoReal(880, 2)], [900, 1200, 1800], 'monitor corriente, agrandado y Retina');
  igual([anchoReal(300, 1), anchoReal(880, 5), anchoReal(0, 0), anchoReal(NaN, NaN), anchoReal(undefined, undefined)],
    [ANCHO_MIN, ANCHO_MAX, ANCHO_MIN, ANCHO_MIN, ANCHO_MIN], 'con topes, y sin medidas el mínimo');
  igual([1, 1.25, 1.33, 2, 2.66, 8, undefined].map(muestrasDeLienzo), [2, 2.5, 2.66, 2, 2.66, 4, 2], 'el robot, al doble si la pantalla no es densa');
});

prueba('original: zoom entre los niveles, sin salirse', () => {
  igual(ZOOMS, [1, 1.5, 2, 3]);
  igual([zoomVecino(1, 1), zoomVecino(1, -1), zoomVecino(3, 1), zoomVecino(2, -1), zoomVecino(7, 1)], [1.5, 1, 3, 1.5, 1.5]);
});
prueba('original: pasar a la contigua y a la siguiente «para revisar»', () => {
  const marcas = [false, true, false, false, true, false];
  igual([vecino(marcas, 0, 1), vecino(marcas, 5, 1), vecino(marcas, 0, -1)], [1, -1, -1]);
  igual([vecino(marcas, 0, 1, true), vecino(marcas, 1, 1, true), vecino(marcas, 4, 1, true), vecino(marcas, 4, -1, true), vecino(marcas, 5, -1, true), vecino(marcas, 1, -1, true)], [1, 4, -1, 1, 4, -1]);
  igual(vecino([], 0, 1), -1);
});
// ── Enunciado compartido (editor/compartido-logica.js) ─────────────────────
const conCtx = (...textos) => textos.map((c, i) => ({ num: i + 1, type: 'truefalse', data: c === null ? { stem: `P${i + 1}` } : { stem: `P${i + 1}`, contexto: c } }));
const contextos = qs => qs.map(q => contextoDe(q));

prueba('compartido: las preguntas seguidas con el mismo texto forman un grupo', () => {
  const qs = conCtx('caso', 'caso', null, 'caso', 'otro');
  igual(tramosCompartidos(qs), [{ desde: 0, hasta: 1, texto: 'caso' }, { desde: 3, hasta: 3, texto: 'caso' }, { desde: 4, hasta: 4, texto: 'otro' }]);
  igual([rotuloDeTramo({ desde: 0, hasta: 4 }), rotuloDeTramo({ desde: 0, hasta: 1 }), rotuloDeTramo({ desde: 2, hasta: 2 })],
    ['Preguntas 1 a 5', 'Preguntas 1 y 2', 'Pregunta 3']);
});
prueba('compartido: cambiar el rango sin pisar otro grupo y quitar', () => {
  const qs = conCtx('', '', null, 'b', null);
  const t = tramoEn(qs, 0);
  igual(limitesDeTramo(qs, t), { minimo: 0, maximo: 2 });
  cambiarRango(qs, t, 0, 4);
  igual(contextos(qs), ['', '', '', 'b', null]);
  cambiarRango(qs, tramoEn(qs, 0), 1, 1);
  igual(contextos(qs), [null, '', null, 'b', null]);
  quitarTramo(qs, tramoEn(qs, 3));
  igual(contextos(qs), [null, '', null, null, null]);
});
prueba('compartido: las imágenes del enunciado viajan en cada pregunta del grupo', () => {
  const img = (b64, compartida) => ({ mime: 'image/png', b64, ...(compartida ? { compartida: true } : {}) });
  const ims = q => (q.data.images || []).map(i => `${i.b64}${i.compartida ? '*' : ''}`);
  const qs = conCtx('caso', 'caso', null);
  qs[0].data.images = [img('A'), img('B')];
  qs[1].data.images = [img('B'), img('C')];
  marcarImagenesComunes(qs);
  igual(qs.map(ims), [['B*', 'A'], ['B*', 'C'], []], 'al abrir, la que llevan todas es del enunciado');
  qs[2].data.images = [img('D'), img('B')];
  cambiarRango(qs, tramoEn(qs, 0), 1, 2);
  igual(qs.map(ims), [['A'], ['B*', 'C'], ['B*', 'D']], 'quien sale la pierde; quien entra la recibe, sin repetirla');
  quitarTramo(qs, tramoEn(qs, 1));
  igual(qs.map(ims), [['A'], ['B', 'C'], ['B', 'D']], 'sin enunciado, la imagen se queda como propia');
  const dos = conCtx('x', 'x');
  dos[0].data.images = [img('A', true)];
  dos[1].data.images = [img('B', true)];
  igual(tramosCompartidos(dos).length, 2, 'el mismo texto con otra imagen es otro enunciado');
  igual([imagenesQueTendria(dos[0], [img('Z'), img('Y')]), imagenesPropias(dos[0])], [2, []]);
  const medio = conCtx('caso', null, 'caso');
  medio[0].data.images = [img('A', true)];
  medio[2].data.images = [img('A', true)];
  heredarContexto(medio, 1);
  igual([ims(medio[1]), tramosCompartidos(medio).length], [['A*'], 1]);
  const res = { questions: conCtx(null), compartido_pendiente: { texto: '', images: [img('F')] } };
  usarEnPregunta(res, 0);
  igual(ims(res.questions[0]), ['F*']);
  igual(empezarCompartido(res), 'pendiente', 'un grupo en blanco con imagen no se reutiliza');
});
prueba('compartido: empieza sin preguntas y solo hay uno en blanco a la vez', () => {
  const res = { questions: conCtx(null, 'caso') };
  igual([empezarCompartido(res), res.compartido_pendiente], ['pendiente', { texto: '' }]);
  res.compartido_pendiente.texto = 'otro';
  igual([empezarCompartido(res), res.compartido_pendiente], ['pendiente', { texto: 'otro' }], 'no se pierde lo escrito');
  const blanco = { questions: conCtx(null, '') };
  igual([empezarCompartido(blanco), blanco.compartido_pendiente], [{ desde: 1, hasta: 1, texto: '' }, undefined], 'el grupo en blanco del final se reutiliza');
  igual(empezarCompartido({ questions: [] }), 'pendiente');
});
prueba('compartido: dónde entra cada pregunta y cómo pasarlo a preguntas que ya existen', () => {
  const qs = conCtx('caso', 'caso', null, 'otro', null);
  igual([posicionEnCompartido(qs, tramoEn(qs, 0)), posicionEnCompartido(qs, null)], [2, 5]);
  igual(posicionesLibres(qs), [2, 4]);
  const res = { questions: qs, compartido_pendiente: { texto: 'nuevo' } };
  igual([usarEnPregunta(res, 0), res.compartido_pendiente], [null, { texto: 'nuevo' }], 'una pregunta que ya está en un grupo no se toca');
  igual(usarEnPregunta(res, 4), { desde: 4, hasta: 4, texto: 'nuevo' });
  igual([contextos(qs), res.compartido_pendiente], [['caso', 'caso', null, 'otro', 'nuevo'], undefined]);
});
prueba('compartido: una pregunta insertada en medio del grupo pasa a ser parte de él', () => {
  const qs = conCtx('caso', null, 'caso');
  igual(heredarContexto(qs, 1), true);
  igual(contextos(qs), ['caso', 'caso', 'caso']);
  const borde = conCtx('caso', null, 'otro');
  igual(heredarContexto(borde, 1), false);
});
prueba('versiones: un grupo con enunciado compartido se mueve junto y en su orden', () => {
  const qs = conCtx(null, 'caso', 'caso', 'caso', null, null, null, null);
  const nums = qs.map(q => q.num);
  for (let semilla = 1; semilla <= 40; semilla++) {
    for (const partes of [true, false]) {
      const orden = numsEnOrden({ nums, semilla }, qs, { partes });
      const i = orden.indexOf(2);
      igual(orden.slice(i, i + 3), [2, 3, 4]);
      igual([...orden].sort((a, b) => a - b), nums);
    }
  }
  const parte = numsEnOrden({ nums: [2, 4, 6], semilla: 7 }, qs, { partes: false });
  igual(parte.indexOf(4), parte.indexOf(2) + 1);
});
prueba('calidad: la misma pregunta sobre dos enunciados compartidos distintos no es repetida', () => {
  const qs = conCtx('caso uno', 'caso dos').map(q => ({ ...q, data: { ...q.data, stem: 'El proyecto es rentable según el caso' } }));
  igual(detectarProblemas(qs, {}), [[], []]);
});

// ── ¿Qué imprimir? (modo folleto) ──────────────────────────────────────────
prueba('versiones: un enunciado compartido de varios tipos (o solo imagen) sale entero y seguido', () => {
  const q = (num, type, extra = {}) => ({ num, type, points: 1, data: { stem: `p${num}`, ...extra } });
  const img = [{ name: 'a.png', mime: 'image/png', b64: 'AAAA', compartida: true }];
  const qs = [q(1, 'multichoice', { contexto: 'Caso' }), q(2, 'truefalse', { contexto: 'Caso' }), q(3, 'multichoice'), q(4, 'truefalse'),
    q(5, 'essay', { contexto: '', images: img }), q(6, 'essay', { contexto: '', images: img }), q(7, 'essay'), q(8, 'essay')];
  const juntas = (orden, a, b) => Math.abs(orden.indexOf(a) - orden.indexOf(b)) === 1;
  for (let semilla = 1; semilla <= 60; semilla++) {
    for (const opciones of [{ partes: true }, { partes: false }, { partes: true, ordenPartes: ['essay', 'truefalse'] }]) {
      const orden = numsEnOrden({ nums: [1, 2, 3, 4, 5, 6, 7, 8], semilla, puntos: {} }, qs, opciones);
      igual([orden.length, juntas(orden, 1, 2), juntas(orden, 5, 6)], [8, true, true]);
    }
  }
});

prueba('imprimir: los documentos dependen de cómo contestan los estudiantes', () => {
  igual(documentosDe('examen_y_clave').map(d => `${d.id}:${d.nombre}`), ['examen:Evaluación', 'clave:Clave de respuestas']);
  igual(documentosDe('folleto_hoja_clave').map(d => d.id), ['examen', 'hoja', 'clave']);
  igual(documentosDe('folleto_hoja_clave')[0].nombre, 'Hoja de preguntas');
});
prueba('imprimir: papel que se gasta, botón y pasos del folleto', () => {
  igual(resumenDePapel({ paginas: 4, plegado: true }), '2 hojas de papel, por ambas caras.');
  igual(resumenDePapel({ paginas: 2, plegado: true }), '1 hoja de papel, por ambas caras.');
  igual(resumenDePapel({ paginas: 1 }), '1 página: 1 hoja.');
  igual(resumenDePapel({ paginas: 7 }), '7 páginas: 4 hojas a doble cara (7 a una cara).');
  igual(textoDeDescarga({ formato: 'pdf' }), 'Descargar PDF');
  igual(textoDeDescarga({ formato: 'ambos' }), 'Descargar PDF y Word (ZIP)');
  igual(textoDeDescarga({ formato: 'word', versiones: 3 }), 'Descargar Word de las 3 versiones (ZIP)');
  igual(textoDeDescarga({ ocupada: true }), 'Generando…');
  igual([admiteFolleto('pdf'), admiteFolleto('ambos'), admiteFolleto('word')], [true, true, false]);
  igual([pasosDePlegado('pdf').length, pasosDePlegado('ambos').length, pasosDePlegado('ambos')[0].includes('solo del PDF')], [3, 4, true]);
});
prueba('imprimir: documento, modo y letra viajan al servidor; el documento no se recuerda', () => {
  const examen = { filename: 'a', total_points: 1, questions: [], answer_key: {} };
  const c = cuerpoPdf(examen, { documento: 'hoja', plegado: true, letra_plegado: '7.5' });
  igual([c.datos.documento, c.datos.plegado, c.datos.letra_plegado], ['hoja', true, 7.5]);
  const mal = cuerpoPdf(examen, { documento: 'otro', plegado: 'si', letra_plegado: 30 });
  igual([mal.datos.documento, mal.datos.plegado, mal.datos.letra_plegado], ['', false, 8.5]);
  const g = paraGuardar({ documento: 'clave', plegado: true, letra_plegado: 8 });
  igual([g.documento, g.plegado, g.letra_plegado], [undefined, true, 8]);
});

// ── Partes del examen y recuadro de procedimiento ──────────────────────────
const deTipos = (...tipos) => tipos.map((type, i) => ({ num: i + 1, type, data: { stem: `P${i + 1}` } }));

prueba('partes: orden y textos solo de tipos conocidos, y lo vacío no se guarda', () => {
  igual(ordenDePartesValido(['essay', 'nada', 'essay', 'cloze']), ['essay', 'cloze']);
  igual(ordenDePartesValido('essay'), []);
  igual(textosDePartesValidos({ essay: { nombre: '  Ensayo   libre ', indicacion: '' }, cloze: { nombre: ' ', indicacion: ' ' }, otra: { nombre: 'x' } }),
    { essay: { nombre: 'Ensayo libre', indicacion: '' } });
  igual(textosDePartesValidos(null), {});
  const v = valoresIniciales({ orden_partes: ['essay'], textos_partes: { essay: { indicacion: 'a\nb' } }, procedimiento_numerica: true, renglones_procedimiento: '8' });
  igual([v.orden_partes, v.textos_partes.essay.indicacion, v.procedimiento_numerica, v.procedimiento_corta, v.renglones_procedimiento], [['essay'], 'a b', true, false, 8]);
  igual(valoresIniciales({ renglones_procedimiento: 99 }).renglones_procedimiento, 4);
});
prueba('partes: el orden impreso y mover una parte', () => {
  const qs = deTipos('multichoice', 'essay', 'multichoice', 'truefalse');
  igual(tiposEnOrden(qs), ['multichoice', 'essay', 'truefalse']);
  igual(tiposEnOrden(qs, ['truefalse', 'cloze']), ['truefalse', 'multichoice', 'essay']);
  igual(moverParte(['multichoice', 'essay', 'truefalse'], ['cloze'], 'essay', -1), ['essay', 'multichoice', 'truefalse', 'cloze']);
  igual(moverParte(['multichoice', 'essay'], [], 'multichoice', -1), []);
});
prueba('partes: un perfil de antes no borra el procedimiento ni los textos que haya puestos', () => {
  const actuales = valoresIniciales({ procedimiento_numerica: true, orden_partes: ['essay'], textos_partes: { essay: { nombre: 'X' } } });
  const viejo = aplicarPerfil(actuales, { institucion: 'U' });
  igual([viejo.institucion, viejo.procedimiento_numerica, viejo.orden_partes, viejo.textos_partes.essay.nombre], ['U', true, ['essay'], 'X']);
  const nuevo = aplicarPerfil(actuales, { procedimiento_numerica: false, orden_partes: ['cloze'], textos_partes: {} });
  igual([nuevo.procedimiento_numerica, nuevo.orden_partes, nuevo.textos_partes.essay.nombre], [false, ['cloze'], 'X']);
});
prueba('papel: el cuadro de puntos y las hojas nuevas se recuerdan y van en los perfiles', () => {
  const v = valoresIniciales({ cuadro_puntos: true, saltos_partes: ['essay', 'nada', 'essay'] });
  igual([v.cuadro_puntos, v.saltos_partes], [true, ['essay']]);
  igual([valoresIniciales({}).cuadro_puntos, valoresIniciales({ cuadro_puntos: 'si' }).cuadro_puntos, valoresIniciales(null).saltos_partes], [false, false, []]);
  igual([paraGuardar(v).cuadro_puntos, paraGuardar(v).saltos_partes], [true, ['essay']]);
  igual([datosDePerfil(v).cuadro_puntos, datosDePerfil(v).saltos_partes], [true, ['essay']]);
  // Un perfil de antes no borra lo que haya puesto.
  const viejo = aplicarPerfil(v, { institucion: 'U' });
  igual([viejo.cuadro_puntos, viejo.saltos_partes], [true, ['essay']]);
  const nuevo = aplicarPerfil(v, { cuadro_puntos: false, saltos_partes: [] });
  igual([nuevo.cuadro_puntos, nuevo.saltos_partes], [false, []]);
});
prueba('papel 3.17: lo nuevo se valida, se recuerda y por defecto no cambia nada', () => {
  const v0 = valoresIniciales({});
  igual([v0.estilo, v0.densidad, v0.columnas, v0.opciones_en_linea, v0.fondo_recuadros, v0.hoja_estilo, v0.pie_campos, v0.pie_numero, v0.antes_de_empezar, v0.antes_extra, v0.clave_comentada],
    ['clasico', 'normal', 1, false, 'blanco', 'burbujas', [], true, false, [], false]);
  const v = valoresIniciales({ estilo: 'moderno', densidad: 'comoda', columnas: '2', opciones_en_linea: true, fondo_recuadros: 'punteado', hoja_estilo: 'rayas',
    pie_campos: ['fecha', 'inventado', 'materia', 'materia'], antes_extra: '  Apague el celular.\n\n  Sin hablar  \n', pie_numero: false, antes_de_empezar: true, antes_tiempo: '90 minutos', clave_comentada: true,
    antes_materiales: { calculadora: 'si', celular: 'no', robot: 'si', apuntes: 'tal vez' } });
  igual([v.estilo, v.densidad, v.columnas, v.fondo_recuadros, v.hoja_estilo, v.pie_campos, v.pie_numero], ['moderno', 'comoda', 2, 'punteado', 'rayas', ['materia', 'fecha'], false]);
  igual(v.antes_extra, ['Apague el celular.', 'Sin hablar']);
  igual(v.antes_materiales, { calculadora: 'si', celular: 'no' });
  // Lo inventado cae a lo de siempre.
  const mal = valoresIniciales({ estilo: 'barroco', densidad: 'enorme', columnas: 3, fondo_recuadros: 'rayado', hoja_estilo: 'tabla', pie_numero: 'si', pie_campos: 'materia', antes_extra: Array(20).fill('x'.repeat(500)) });
  igual([mal.estilo, mal.densidad, mal.columnas, mal.fondo_recuadros, mal.hoja_estilo, mal.pie_numero, mal.pie_campos, mal.antes_extra.length, mal.antes_extra[0].length], ['clasico', 'normal', 1, 'blanco', 'burbujas', true, [], MAX_EXTRA, LIMITE_EXTRA]);
  // Se recuerda todo menos el tiempo (es de cada evaluación).
  const g = paraGuardar(v);
  igual([v0.pie_posicion, valoresIniciales({ pie_posicion: 'centro' }).pie_posicion, valoresIniciales({ pie_posicion: 'arriba' }).pie_posicion, g.pie_posicion, ESTILO_CAMPOS.includes('pie_posicion')], ['derecha', 'centro', 'derecha', 'derecha', true]);
  igual([g.estilo, g.columnas, g.antes_de_empezar, g.antes_materiales, g.clave_comentada, 'antes_tiempo' in g], ['moderno', 2, true, { calculadora: 'si', celular: 'no' }, true, false]);
  // Se envía al servidor con el tiempo.
  const cuerpo = cuerpoPdf({ filename: 'x', total_points: 10, questions: [], answer_key: {} }, v);
  igual([cuerpo.datos.antes_tiempo, cuerpo.datos.columnas, cuerpo.datos.estilo], ['90 minutos', 2, 'moderno']);
  igual(materialesValidos(null), {});
  igual(PIE_CAMPOS.map(c => c.id), ['institucion', 'materia', 'actividad', 'docente', 'grupo', 'fecha', 'version']);
  igual([pieCamposValidos(['version', 'materia']), pieCamposValidos(null), lineasExtraValidas(null), lineasExtraValidas(['a', ' ', 'b'])], [['materia', 'version'], [], [], ['a', 'b']]);
  // Lo del pie y las líneas propias se recuerda y se envía; el servidor recibe las listas.
  igual([g.pie_campos, g.antes_extra, cuerpo.datos.pie_campos, cuerpo.datos.antes_extra], [['materia', 'fecha'], ['Apague el celular.', 'Sin hablar'], ['materia', 'fecha'], ['Apague el celular.', 'Sin hablar']]);
  igual(MATERIALES.map(m => m.id), ['calculadora', 'apuntes', 'formulario', 'celular']);
});
prueba('calendario: fechas reales, semanas y movimientos por teclado', () => {
  igual([partesDe('2026-12-11'), partesDe('2026-02-30'), partesDe('2026-13-01'), partesDe('11/12/2026'), partesDe(''), partesDe(null)],
    [{ anio: 2026, mes: 11, dia: 11 }, null, null, null, null, null]);
  igual([isoDe(2026, 0, 5), isoDe(2026, 11, 31)], ['2026-01-05', '2026-12-31']);
  igual([sumarDias('2026-12-31', 1), sumarDias('2026-03-01', -1), sumarDias('2024-02-28', 2), sumarDias('basura', 1)], ['2027-01-01', '2026-02-28', '2024-03-01', null]);
  // Un mes más con el día recortado, también en año bisiesto, y de diciembre a enero.
  igual([sumarMeses('2026-01-31', 1), sumarMeses('2024-01-31', 1), sumarMeses('2026-12-15', 1), sumarMeses('2026-01-15', -1), sumarMeses('2026-05-31', -1), sumarMeses('2026-06-10', 12)],
    ['2026-02-28', '2024-02-29', '2027-01-15', '2025-12-15', '2026-04-30', '2027-06-10']);
  // Diciembre de 2026: empieza en martes; seis semanas, domingo a sábado, con los días de los meses vecinos.
  const dic = semanasDe(2026, 11);
  igual([dic.length, dic.every(s => s.length === 7), dic[0][0].iso, dic[0][2].iso, dic[0][2].dia, dic[0][2].delMes, dic[0][1].delMes, dic[5][6].iso],
    [6, true, '2026-11-29', '2026-12-01', 1, true, false, '2027-01-09']);
  igual(dic.flat().filter(d => d.delMes).length, 31);
  igual([semanasDe(2026, 1).flat().filter(d => d.delMes).length, semanasDe(2024, 1).flat().filter(d => d.delMes).length], [28, 29]);
  igual([tituloDe(2026, 11), nombreLargo('2026-12-11'), nombreLargo('x'), MESES.length, DIAS.length, DIAS[0].largo], ['diciembre de 2026', 'viernes 11 de diciembre de 2026', '', 12, 7, 'domingo']);
  // 11 de diciembre de 2026 es viernes.
  igual(['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'PageUp', 'PageDown', 'Enter'].map(k => moverConTecla('2026-12-11', k)),
    ['2026-12-10', '2026-12-12', '2026-12-04', '2026-12-18', '2026-12-06', '2026-12-12', '2026-11-11', '2027-01-11', null]);
  igual([moverConTecla('2026-12-11', 'PageDown', { mayus: true }), moverConTecla('2026-12-11', 'PageUp', { mayus: true }), moverConTecla('malo', 'ArrowLeft')], ['2027-12-11', '2025-12-11', null]);
  // «Hoy» es el día del equipo, no el de UTC (a las 8 p. m. de Panamá, UTC ya va un día adelante).
  igual(hoyIso(new Date(2026, 11, 11, 20, 30)), '2026-12-11');
});
prueba('papel 3.17: los estilos de partida y los guardados', () => {
  igual(ESTILOS_PREDEFINIDOS.map(e => e.id), ['clasico', 'moderno', 'institucional', 'compacto']);
  // Cada paquete solo habla de campos de un estilo y de valores válidos.
  for (const e of ESTILOS_PREDEFINIDOS) {
    igual(Object.keys(e.campos).every(k => ESTILO_CAMPOS.includes(k)), true);
    const v = valoresIniciales(e.campos);
    igual([v.estilo, v.densidad, v.columnas, v.fondo_recuadros, v.hoja_estilo], [e.campos.estilo, e.campos.densidad, e.campos.columnas, e.campos.fondo_recuadros, e.campos.hoja_estilo]);
    igual([v.fuente_titulos, v.tam_titulos, v.fuente_preguntas, v.tam_preguntas], [e.campos.fuente_titulos, e.campos.tam_titulos, e.campos.fuente_preguntas, e.campos.tam_preguntas]);
  }
  igual(estiloPredefinido('compacto').campos.columnas, 2);
  igual(estiloPredefinido('inventado'), null);
  // «Clásico» es lo de siempre.
  const clasico = aplicarEstilo(valoresIniciales({ estilo: 'compacto', columnas: 2, tam_preguntas: 9 }), estiloPredefinido('clasico').campos);
  igual([clasico.estilo, clasico.columnas, clasico.tam_preguntas, clasico.densidad], ['clasico', 1, 10, 'normal']);
  // Un estilo solo cambia lo suyo: el encabezado, la materia y los logos quedan.
  const antes = valoresIniciales({ institucion: 'Mi universidad', materia: 'Álgebra', rotulo_docente: 'profesor', mezclar: false });
  const despues = aplicarEstilo(antes, estiloPredefinido('compacto').campos);
  igual([despues.institucion, despues.materia, despues.rotulo_docente, despues.mezclar, despues.estilo, despues.opciones_en_linea], ['Mi universidad', 'Álgebra', 'profesor', false, 'compacto', true]);
  // Un estilo a medias (guardado en otra versión) deja lo que no dice.
  const medio = aplicarEstilo(valoresIniciales({ papel: 'a4', densidad: 'comoda' }), { estilo: 'moderno' });
  igual([medio.estilo, medio.papel, medio.densidad], ['moderno', 'a4', 'comoda']);
  // Lo inventado en un estilo guardado se descarta.
  const raro = aplicarEstilo(valoresIniciales({}), { estilo: 'barroco', columnas: 9, tam_preguntas: 500, institucion: 'No debería entrar' });
  igual([raro.estilo, raro.columnas, raro.tam_preguntas, raro.institucion], ['clasico', 1, 10, '']);
  // Lo que guarda un estilo no lleva el encabezado ni lo de cada evaluación.
  const d = datosDeEstilo(valoresIniciales({ institucion: 'U', materia: 'M', estilo: 'moderno', antes_tiempo: '1 h', logo_izquierdo: 'AAAA' }));
  igual(Object.keys(d).sort(), [...ESTILO_CAMPOS].sort());
  igual([d.estilo, 'institucion' in d, 'materia' in d, 'antes_tiempo' in d, 'logo_izquierdo' in d], ['moderno', false, false, false, false]);
  // Un perfil de encabezado no habla del diseño nuevo ni lo borra.
  igual(PERFIL_CAMPOS.some(k => ['estilo', 'densidad', 'columnas', 'pie_texto', 'hoja_estilo'].includes(k)), false);
  const conEstilo = valoresIniciales({ estilo: 'institucional', columnas: 2 });
  const trasPerfil = aplicarPerfil(conEstilo, { institucion: 'U' });
  igual([trasPerfil.estilo, trasPerfil.columnas, trasPerfil.institucion], ['institucional', 2, 'U']);
});
prueba('papel: los tamaños de las imágenes', () => {
  igual(tamanosDeImagenValidos({ '1:0': 'grande', '2:1': 'enorme', 'x:0': 'grande', '3:0': 'pequena' }), { '1:0': 'grande', '3:0': 'pequena' });
  igual(tamanosDeImagenValidos(null), {});
  const qs = [{ num: 1, data: { images: [{ b64: 'AAA', mime: 'image/png' }] } }, { num: 2, data: {} },
    { num: 3, data: { images: [{ b64: 'BBB', mime: 'texto/"x' }, { b64: 'AAA' }] } }];
  const imagenes = imagenesDelExamen(qs).map(im => ({ ...im, huella: huellaDeImagen(im.b64) }));
  igual(imagenes.map(im => [im.b64, im.mime, im.usos, im.preguntas]), [['AAA', 'image/png', ['1:0', '3:1'], [1, 3]], ['BBB', 'image/png', ['3:0'], [3]]]);
  igual(huellaDeImagen('AAA') === huellaDeImagen('AAA') && huellaDeImagen('AAA') !== huellaDeImagen('AAB'), true);
  igual(tamanosParaEnviar(imagenes, { [huellaDeImagen('AAA')]: 'grande', otra: 'pequena' }), { '1:0': 'grande', '3:1': 'grande' });
  // Se envían al servidor, pero no se guardan para el próximo examen ni en un perfil.
  igual(posicionesParaEnviar([{ huella: 'a', usos: ['1:0', '2:0'] }, { huella: 'b', usos: ['3:0'] }], { a: 'centro', b: 'arriba' }),
    { '1:0': 'centro', '2:0': 'centro' }, 'solo posiciones conocidas');
  igual(tamanosParaEnviar([{ huella: 'a', usos: ['1:0'] }], { a: 'completo' }), { '1:0': 'completo' });
  igual(datosParaEnviar({ alin_imagenes: { '1:0': 'derecha', x: 'centro' } }).alin_imagenes, { '1:0': 'derecha' });
  igual([rotuloDeImagen({ preguntas: [1, 2, 3, 4, 5], compartida: true }), rotuloDeImagen({ preguntas: [3] }),
    rotuloDeImagen({ preguntas: [1, 2] }), rotuloDeImagen({ preguntas: [4, 1, 3] })],
  ['Enunciado compartido · preguntas 1 a 5', 'Pregunta 3', 'Preguntas 1 y 2', 'Preguntas 1, 3 y 4']);
  const d = datosParaEnviar({ tam_imagenes: { '1:0': 'grande' } });
  igual([d.tam_imagenes, paraGuardar(d).tam_imagenes, datosDePerfil(d).tam_imagenes], [{ '1:0': 'grande' }, undefined, undefined]);
});
prueba('papel: empieza con el tamaño y la posición que la imagen tiene en el editor', () => {
  const ims = imagenesDelExamen([{ num: 1, data: { images: [{ b64: 'A', tam: 'pequena', alin: 'centro' }, { b64: 'B', tam: 'completa' }, { b64: 'C', tam: 'mediana', alin: 'x' }, { b64: 'D' }] } }])
    .map(im => ({ ...im, huella: im.b64 }));
  igual([elegidosEnPapel(ims, {}, 'tam'), elegidosEnPapel(ims, {}, 'pos')], [{ A: 'pequena', B: 'grande' }, { A: 'centro' }]);
  // Lo cambiado en Exportar manda, también al volver a lo de siempre; si coincide con el editor, no se recuerda nada.
  igual([paraRecordar(ims[0], 'tam', ''), paraRecordar(ims[0], 'pos', ''), paraRecordar(ims[0], 'tam', 'pequena'), paraRecordar(ims[3], 'tam', ''), paraRecordar(ims[3], 'tam', 'grande')],
    ['mediana', 'izquierda', '', '', 'grande']);
  igual([elegidosEnPapel(ims, { A: 'mediana', D: 'completo' }, 'tam'), elegidosEnPapel(ims, { A: 'izquierda' }, 'pos')], [{ B: 'grande', D: 'completo' }, {}]);
  // La misma imagen con ajustes distintos en dos preguntas: cada una con los suyos.
  const dos = imagenesDelExamen([{ num: 1, data: { images: [{ b64: 'A', tam: 'pequena' }] } }, { num: 2, data: { images: [{ b64: 'A' }] } }, { num: 3, data: { images: [{ b64: 'A' }] } }]);
  igual(dos.map(im => [im.usos, im.tam]), [[['1:0'], 'pequena'], [['2:0', '3:0'], '']]);
  igual([claveDeImagen(dos[1]) === huellaDeImagen('A'), claveDeImagen(dos[0]) === huellaDeImagen('A')], [true, false]);
});
prueba('imágenes: ajustes, medidas y lo que se pega', () => {
  igual([ajustesDe({ tam: 'pequena', alin: 'derecha' }), ajustesDe({ tam: 'enorme', alin: '' }), ajustesDe(null), ajustesDe({ lugar: 'antes' }), ajustesDe({ lugar: 'despues' })],
    [{ tam: 'pequena', alin: 'derecha' }, {}, {}, { lugar: 'antes' }, {}]);
  igual([medidasEnMoodle(1000, 560), medidasEnMoodle(1000, 560, 'completa'), medidasEnMoodle(600, 1000)],
    [{ ancho: 600, alto: 336 }, { ancho: 623, alto: 349 }, { ancho: 270, alto: 450 }]);
  igual([notaDeMedidas(1000, 560, 'pequena'), notaDeMedidas(180, 120, 'mediana')], ['En Moodle: 300 × 168 px', 'En Moodle: 180 × 120 px, su tamaño real']);
  const pegar = (texto, ...tipos) => imagenesPegadas({ getData: () => texto, files: tipos.map(type => ({ type })) }).length;
  // Word y Excel mandan una foto del texto copiado: manda el texto.
  igual([pegar('', 'image/png'), pegar(' \n', 'image/png', 'text/html'), pegar('Un texto', 'image/png'), pegar('', 'application/pdf'), imagenesPegadas(null).length], [1, 1, 0, 0, 0]);
});
prueba('pestañas: flechas, Inicio y Fin', () => {
  igual(['ArrowRight', 'ArrowLeft', 'Home', 'End', 'Enter'].map(t => pestanaTrasTecla(t, 3, 4)), [0, 2, 0, 3, null]);
});
prueba('versiones: el orden de las partes manda, sin cambiar el orden dentro de cada una', () => {
  const qs = deTipos('multichoice', 'essay', 'multichoice', 'essay', 'multichoice');
  const v = { nums: [1, 2, 3, 4, 5], semilla: 11 };
  const antes = numsEnOrden(v, qs, { partes: true });
  const despues = numsEnOrden(v, qs, { partes: true, ordenPartes: ['essay'] });
  const de = (orden, tipo) => orden.filter(n => qs[n - 1].type === tipo);
  igual(despues.slice(0, 2).every(n => qs[n - 1].type === 'essay'), true);
  igual([de(antes, 'essay'), de(antes, 'multichoice')], [de(despues, 'essay'), de(despues, 'multichoice')]);
  igual(numsEnOrden(v, qs, { partes: true, barajarPreguntas: false, ordenPartes: ['essay'] }), [2, 4, 1, 3, 5]);
  igual(numsEnOrden(v, qs, { partes: true, barajarPreguntas: false }), [1, 3, 5, 2, 4], 'el mismo orden en que se imprime');
  igual(numsEnOrden(v, qs, { partes: false, barajarPreguntas: false, ordenPartes: ['essay'] }), [1, 2, 3, 4, 5]);
});

// ── Mover y duplicar preguntas (editor/orden-logica.js) ────────────────────
const stems = qs => qs.map(q => q.data.stem).join(' ');
const resDe = (...textos) => { const questions = conCtx(...textos); return { questions, answer_key: Object.fromEntries(questions.map(q => [q.num, { de: q.data.stem }])), skipped_questions: [] }; };

prueba('orden: una pregunta suelta se intercambia con su vecina y salta un grupo entero', () => {
  const qs = conCtx(null, 'g', 'g', null);
  igual(stems(moverPregunta(qs, 0, 1).orden), 'P2 P3 P1 P4');
  igual(moverPregunta(qs, 0, 1).nueva, 2);
  igual(stems(moverPregunta(qs, 3, -1).orden), 'P1 P4 P2 P3');
  igual(moverPregunta(qs, 0, -1), null);
  igual(moverPregunta(qs, 3, 1), null);
});
prueba('orden: dentro de un grupo se mueve sin salir de él, y el grupo se mueve completo', () => {
  const qs = conCtx(null, 'g', 'g', null);
  igual(movimientosDe(qs, 1), { subir: false, bajar: true, enGrupo: true });
  igual(stems(moverPregunta(qs, 1, 1).orden), 'P1 P3 P2 P4');
  igual(moverPregunta(qs, 1, -1), null);
  igual([stems(moverGrupo(qs, 1, -1).orden), moverGrupo(qs, 1, -1).nueva], ['P2 P3 P1 P4', 0]);
  igual(stems(moverGrupo(qs, 1, 1).orden), 'P1 P4 P2 P3');
  const dos = conCtx('a', 'a', 'b', 'b');
  igual(stems(moverGrupo(dos, 2, -1).orden), 'P3 P4 P1 P2');
  igual(moverGrupo(dos, 0, -1), null);
});
prueba('orden: al reordenar, cada clave va con su pregunta y las no incluidas siguen a la suya', () => {
  const res = resDe(null, null, null);
  res.skipped_questions = [{ despues_de: 1 }, { despues_de: 0 }, {}];
  reordenar(res, moverPregunta(res.questions, 0, 1).orden);
  igual(res.questions.map(q => `${q.num}:${q.data.stem}`), ['1:P2', '2:P1', '3:P3']);
  igual([res.answer_key[1].de, res.answer_key[2].de, res.answer_key[3].de], ['P2', 'P1', 'P3']);
  igual(res.skipped_questions.map(s => s.despues_de), [2, 0, undefined]);
});
prueba('orden: duplicar copia la pregunta, su clave y su enunciado compartido, justo después', () => {
  const res = resDe('g', 'g', null);
  res.skipped_questions = [{ despues_de: 2 }];
  igual(duplicarPregunta(res, 0), 1);
  igual(stems(res.questions), 'P1 P1 P2 P3');
  igual(res.questions.map(q => q.num), [1, 2, 3, 4]);
  igual(tramosCompartidos(res.questions), [{ desde: 0, hasta: 2, texto: 'g' }]);
  igual([res.answer_key[2].de, res.answer_key[3].de], ['P1', 'P2']);
  res.questions[1].data.stem = 'copia';
  res.answer_key[2].de = 'otra';
  igual([res.questions[0].data.stem, res.answer_key[1].de, res.skipped_questions[0].despues_de], ['P1', 'P1', 3]);
});

prueba('Opciones que dependen del orden: la misma tabla que tests/test_xml_validador.py', () => {
  // «Ambos» o «anteriores» en una frase no cuentan (caso real: «…casi horizontal en ambos extremos»).
  for (const t of ["A y B", "B, C", "A e I", "C o D", "A,B", "la opción C", "Todas las anteriores", "Ambas", "Ambas son correctas", "Ambos.", "Ninguna de las anteriores", "Ninguno de los anteriores", "Las dos anteriores", "Solo la anterior", "Ambas opciones son válidas", "Todas las opciones", "Los dos están bien", "inciso b", "Las tres son verdaderas", "Ambos son correctos"]) igual(DEPENDE_DEL_ORDEN.test(t), true, `«${t}» depende del orden`);
  for (const t of ["def", "bed", "bee", "dye", "age", "Python", "H2O", "La pendiente de la curva es casi horizontal en ambos extremos.", "Los dos métodos convergen igual", "Comparado con las etapas anteriores", "Es mayor que el anterior valor", "Ninguna de las fases termina", "Ambos países firmaron el tratado", "Los dos son ágiles, porque ambos aceptan estudiar un pedido a mitad del trabajo", "Ambas son formas de planificar", "Las dos están en la misma fase"]) igual(DEPENDE_DEL_ORDEN.test(t), false, `«${t}» no depende del orden`);
});

// ── IA asistida: avisos de calidad sin IA (editor/calidad.js) y sugerencias ────
const pmc = (num, stem, opciones, correct) => ({ num, type: 'multichoice', data: { stem, options: Object.fromEntries(opciones.map((o, i) => [String.fromCharCode(65 + i), o])) }, _c: correct });
const clavesDe = (qs) => Object.fromEntries(qs.map(q => [q.num, { type: q.type, correct_idx: q._c || [] }]));

prueba('calidad: normalizar y similitud ignoran tildes, mayúsculas y signos', () => {
  igual(normalizar('¿Cuál es el RÍO más largo?'), 'cual es el rio mas largo');
  igual(similitud('El río Amazonas', 'el rio amazonas!'), 1);
  igual(similitud('uno dos', 'tres cuatro'), 0);
});
prueba('calidad: dos preguntas casi iguales se avisan en las dos, con el número de la otra', () => {
  const qs = [
    pmc(1, '¿Cuál es el planeta más grande del sistema solar?', ['Marte', 'Júpiter', 'Venus'], [1]),
    pmc(2, '¿Qué gas respiramos?', ['Oxígeno', 'Helio'], [0]),
    pmc(3, 'Cual es el planeta mas grande del sistema solar', ['Júpiter', 'Marte', 'Venus'], [0]),
  ];
  const r = detectarProblemas(qs, clavesDe(qs));
  igual(r[0], ['Parece repetida con la pregunta 3']);
  igual(r[2], ['Parece repetida con la pregunta 1']);
  igual(r[1], []);
});
prueba('calidad: preguntas distintas o de otro tipo no se marcan como repetidas', () => {
  const a = pmc(1, '¿Cuánto es 2 + 2?', ['3', '4'], [1]);
  const b = { num: 2, type: 'truefalse', data: { stem: '¿Cuánto es 2 + 2?' } };
  const c = pmc(3, '¿Cuánto es 3 + 3?', ['5', '6'], [1]);
  igual(detectarProblemas([a, b, c], clavesDe([a, b, c])), [[], [], []]);
});
prueba('calidad: enunciados cortos y genéricos se comparan también por sus opciones', () => {
  const a = pmc(1, 'Elige la correcta', ['rojo', 'azul'], [0]);
  const b = pmc(2, 'Elige la correcta', ['perro', 'gato'], [0]);
  igual(detectarProblemas([a, b], clavesDe([a, b])), [[], []]);
  const c = pmc(3, 'Elige la correcta', ['rojo', 'azul'], [1]);
  igual(detectarProblemas([a, c], clavesDe([a, c])).map(x => x.length), [1, 1]);
});
prueba('calidad: los operadores y signos distinguen opciones y preguntas (programación y matemáticas)', () => {
  const ops = pmc(1, '¿Qué operador hace una O bit a bit?', ['x | y', 'x || y', 'x & y'], [0]);
  igual(detectarProblemas([ops], clavesDe([ops]))[0], []);
  const sim = pmc(2, '¿Qué desigualdad describe «x es mayor o igual que 5»?', ['x ≠ 5', 'x ≤ 5', 'x ≥ 5'], [2]);
  igual(detectarProblemas([sim], clavesDe([sim]))[0], []);
  const comillas = pmc(3, '¿Cuál va entre comillas?', ['"Hola"', "'Hola'", '«Hola»'], [2]);
  igual(detectarProblemas([comillas], clavesDe([comillas]))[0], []);
  const a = pmc(4, 'Elige la salida del programa', ['x | y', 'z'], [0]);
  const b = pmc(5, 'Elige la salida del programa', ['x || y', 'z'], [0]);
  igual(detectarProblemas([a, b], clavesDe([a, b])), [[], []]);
});
prueba('calidad: mismo enunciado y distintas opciones NO son duplicadas; con imagen tampoco se comparan', () => {
  const a = pmc(1, 'Observa el siguiente programa. ¿Cuál es su resultado?', ['Error', 'None', 'False', 'True'], [0]);
  const b = pmc(2, 'Observa el siguiente programa. ¿Cuál es su resultado?', ['16', '10', '12', '24'], [0]);
  igual(detectarProblemas([a, b], clavesDe([a, b])), [[], []]);
  const c = pmc(3, 'Observa el siguiente programa. ¿Cuál es su resultado?', ['Error', 'None', 'False', 'True'], [1]);
  igual(detectarProblemas([a, c], clavesDe([a, c])).map(x => x.length), [1, 1]);
  igual(detectarProblemas([a, c], clavesDe([a, c]), { conImagen: [true, false] }), [[], []]);
});
prueba('calidad: opciones repetidas, opción correcta repetida como incorrecta y todas marcadas', () => {
  const rep = pmc(1, '¿Cuál?', ['Sí', 'No', 'sí'], [0]);
  const r = detectarProblemas([rep], clavesDe([rep]))[0];
  igual(r.some(t => t.startsWith('Las opciones A y C dicen lo mismo')), true);
  igual(r.some(t => t.includes('es correcta pero C dice lo mismo')), true);
  const todas = pmc(2, '¿Cuáles?', ['uno', 'dos'], [0, 1]);
  igual(detectarProblemas([todas], clavesDe([todas]))[0], ['Todas las opciones están marcadas como correctas']);
});
prueba('calidad: «todas las anteriores» y «A y B» dependen del orden: se avisa de que no se mezclan', () => {
  const t = pmc(1, '¿Cuáles son frutas?', ['Manzana', 'Pera', 'Todas las anteriores'], [2]);
  igual(detectarProblemas([t], clavesDe([t]))[0].length, 1);
  igual(detectarProblemas([t], clavesDe([t]))[0][0].includes('no se mezclarán'), true);
  // La misma regla que el servidor: «incisos A» cuenta y «Canadá o Brasil» no.
  const inc = pmc(9, '¿Cuál?', ['uno', 'dos', 'Solo los incisos A'], [0]);
  igual(detectarProblemas([inc], clavesDe([inc]))[0].length, 1);
  const pais = pmc(10, '¿Cuál?', ['Canadá o Brasil', 'Perú'], [0]);
  igual(detectarProblemas([pais], clavesDe([pais])), [[]]);
  const l = pmc(2, '¿Cuáles?', ['uno', 'dos', 'A y B'], [2]);
  igual(detectarProblemas([l], clavesDe([l]))[0].length, 1);
  const e = pmc(3, 'Según la opción B, ¿qué pasa?', ['x', 'y', 'z'], [0]);
  igual(detectarProblemas([e], clavesDe([e]))[0][0].includes('letra'), true);
  const ok1 = pmc(4, '¿Cuál es el planeta rojo?', ['Marte', 'Venus'], [0]);
  igual(detectarProblemas([ok1], clavesDe([ok1])), [[]]);
});
prueba('calidad: emparejamiento y completar con elementos repetidos', () => {
  const m = { num: 1, type: 'matching', data: { stem: 'x', col_a: { 1: 'uno', 2: 'dos' }, col_b: { a: 'igual', b: 'Igual' } } };
  igual(detectarProblemas([m], {})[0].length, 1);
  const c = { num: 1, type: 'cloze', data: { text: 'Es [A: x / x]' } };
  igual(detectarProblemas([c], { 1: { huecos: [{ options: ['x', 'x'] }] } })[0], ['El espacio 1 tiene opciones repetidas']);
  igual(detectarProblemas([], {}), []);
  igual(detectarProblemas(null), []);
});
prueba('IA asistida: reconoce cuándo FALTA la respuesta (resalta «Sugerir respuesta»)', () => {
  igual(faltaRespuesta(['Falta marcar la respuesta correcta']), true);
  igual(faltaRespuesta(['Falta la respuesta']), true);
  igual(faltaRespuesta(['Falta elegir Verdadero o Falso']), true);
  igual(faltaRespuesta(['Falta marcar la respuesta correcta del espacio 2']), true);
  igual(faltaRespuesta(['Falta el enunciado', 'Hay una opción vacía']), false);
  igual(faltaRespuesta(['La respuesta debe ser un número']), false);
  igual(faltaRespuesta([]), false);
  igual(faltaRespuesta(null), false);
});
prueba('IA asistida: lo aceptado queda «sugerida» y con confianza baja; lo editado, «docente»', () => {
  const d1 = { confianza: 'media', page: 2 };
  proc.marcarSiCambio(d1, true, true);
  igual([d1.origen_respuesta, d1.confianza, d1.page], ['sugerida', 'baja', 2]);
  const d2 = { confianza: 'alta' };
  proc.marcarSiCambio(d2, true, false);
  igual([d2.origen_respuesta, d2.confianza], ['docente', 'alta']);
  const d3 = { confianza: 'alta' };
  proc.marcarSiCambio(d3, false, true);
  igual(d3.origen_respuesta, undefined);
});
prueba('IA asistida: lo aceptado queda marcado «Revisar» y se quita si el docente lo cambia', () => {
  igual(proc.motivosDeRevision({ origen_respuesta: 'sugerida', confianza: 'baja' }, 'multichoice'), ['Aceptaste una respuesta sugerida por la IA: verifícala']);
  igual(proc.requiereRevision({ origen_respuesta: 'docente', confianza: 'baja' }, 'multichoice'), false);
});
prueba('IA asistida: la propuesta se lee en palabras', () => {
  const q = { data: { options: { A: 'Marte', B: 'Júpiter' }, col_a: { 1: 'Perú' }, col_b: { a: 'Lima' } } };
  igual(describirSugerencia('multichoice', { letras: ['B'] }, q), 'B. Júpiter');
  igual(describirSugerencia('matching', { pares: { 1: 'a' } }, q), 'Perú → Lima');
  igual(describirSugerencia('cloze', { huecos: { A: 1 } }, q), 'Espacio A: opción 2');
  igual(describirSugerencia('truefalse', { respuesta: 'Falso' }, q), 'Falso');
  // 3.15: «Completar» con los textos de sus opciones; el emparejamiento dice qué concepto quedó sin pareja.
  igual(describirSugerencia('cloze', { huecos: { A: 1, B: [0, 2] } }, q, { opcionesCloze: { A: ['uno', 'dos'], B: ['x', 'y', 'z'] } }), 'Espacio A: dos\nEspacio B: x + z');
  const q2 = { data: { col_a: { 1: 'Perú', 2: 'Chile' }, col_b: { a: 'Lima', b: '' } } };
  igual(describirSugerencia('matching', { pares: { 1: 'a' } }, q2), 'Perú → Lima\nChile → (sin pareja)');
});
prueba('Sugerir respuesta (3.15): vacía, igual o distinta, en cada tipo', () => {
  const mc = { data: { options: { A: 'Marte', B: 'Júpiter' } } };
  igual(casoDePropuesta('multichoice', { letras: [] }, { letras: ['B'] }, mc), 'vacia');
  igual(casoDePropuesta('multichoice', { letras: ['B'] }, { letras: ['B'] }, mc), 'igual');
  igual(casoDePropuesta('multichoice', { letras: ['A'] }, { letras: ['B'] }, mc), 'distinta');
  igual(casoDePropuesta('multichoice', { letras: ['C', 'A'] }, { letras: ['A', 'C'] }, mc), 'igual');
  igual(casoDePropuesta('truefalse', { respuesta: '' }, { respuesta: 'Falso' }, {}), 'vacia');
  igual(casoDePropuesta('truefalse', { respuesta: 'Verdadero' }, { respuesta: 'Falso' }, {}), 'distinta');
  igual(casoDePropuesta('shortanswer', { respuesta: '  Fotosíntesis ' }, { respuesta: 'fotosíntesis' }, {}), 'igual');
  igual(casoDePropuesta('numerical', { respuesta: '3,5' }, { respuesta: '3.5' }, {}), 'igual');
  igual(casoDePropuesta('numerical', { respuesta: '3,50' }, { respuesta: '3.6' }, {}), 'distinta');
  igual(mismaRespuesta('numerical', { respuesta: '' }, { respuesta: '0' }, {}), false);
  // Emparejamiento: se compara por TEXTO (sin resolver, el lado derecho de cada fila está vacío).
  const mt = { data: { col_a: { 1: 'Perú', 2: 'Chile' }, col_b: { a: '', b: '', c: 'Santiago', d: 'Lima' } } };
  igual(casoDePropuesta('matching', { pares: {} }, { pares: { 1: 'd', 2: 'c' } }, mt), 'vacia');
  const mt2 = { data: { col_a: { 1: 'Perú', 2: 'Chile' }, col_b: { a: 'Lima', b: 'Santiago', c: 'Quito' } } };
  igual(casoDePropuesta('matching', { pares: { 1: 'a', 2: 'b' } }, { pares: { 1: 'a', 2: 'b' } }, mt2), 'igual');
  igual(casoDePropuesta('matching', { pares: { 1: 'a', 2: 'b' } }, { pares: { 1: 'a', 2: 'c' } }, mt2), 'distinta');
  igual(casoDePropuesta('matching', { pares: { 1: 'a' } }, { pares: { 1: 'a', 2: 'b' } }, mt2), 'distinta');  // a medias: se muestra al lado
  // Completar: posiciones; un espacio con varias correctas solo es igual si son exactamente las mismas.
  igual(casoDePropuesta('cloze', { huecos: { A: [], B: [] } }, { huecos: { A: 0, B: 1 } }, {}), 'vacia');
  igual(casoDePropuesta('cloze', { huecos: { A: [0], B: [1] } }, { huecos: { A: 0, B: 1 } }, {}), 'igual');
  igual(casoDePropuesta('cloze', { huecos: { A: [0, 1], B: [1] } }, { huecos: { A: 0, B: 1 } }, {}), 'distinta');
  igual(respuestaVacia('cloze', { huecos: { A: [0], B: [] } }), false);
});
prueba('Sugerir respuesta (3.15): el emparejamiento se rearma ENTERO con la propuesta', () => {
  // Sin resolver: cada fila sin pareja y los textos de la B como opciones de más (así lo manda el editor).
  const colA = { 1: 'Perú', 2: 'Chile' }, colB = { a: '', b: '', c: 'Santiago', d: 'Lima', e: 'Quito' };
  igual(filasConSugerencia(colA, colB, { 1: 'd', 2: 'c' }), [
    { left: 'Perú', right: 'Lima', distractor: false },
    { left: 'Chile', right: 'Santiago', distractor: false },
    { left: '', right: 'Quito', distractor: true },
  ]);
  // Lo que vuelve a leer el editor: dos parejas y una opción de más, sin letras vacías.
  const d = datosDeFilas(filasConSugerencia(colA, colB, { 1: 'd', 2: 'c' }));
  igual([d.colB, d.pares, d.distractores], [{ a: 'Lima', b: 'Santiago', c: 'Quito' }, { 1: 'a', 2: 'b' }, 1]);
  // Una propuesta a medias, repetida o con una letra vacía no se aplica.
  igual(filasConSugerencia(colA, colB, { 1: 'd' }), null);
  igual(filasConSugerencia(colA, colB, { 1: 'd', 2: 'd' }), null);
  igual(filasConSugerencia(colA, colB, { 1: 'a', 2: 'c' }), null);
  igual(filasConSugerencia({}, colB, {}), null);
});

prueba('Exportar PDF: lo guardado se valida campo por campo', () => {
  const v = valoresIniciales({ docente: '  Ana   Pérez ', papel: 'folio', contenido: 'solo_clave', campos_estudiante: 'sí', materia: 5, institucion: 'x'.repeat(500) });
  igual(v.docente, 'Ana Pérez');
  igual(v.papel, 'carta');                       // desconocido: el de siempre
  igual(valoresIniciales(null).margenes, 'moderados');
  igual(valoresIniciales({ margenes: 'anchos' }).margenes, 'anchos');
  igual(valoresIniciales({ margenes: 'enormes' }).margenes, 'moderados');
  igual(v.contenido, 'solo_clave');
  igual(valoresIniciales({ contenido: 'folleto_hoja_clave' }).contenido, 'folleto_hoja_clave');
  igual(v.campos_estudiante, true);              // no es booleano: el de siempre
  igual(v.materia, '');                          // no es texto
  igual(v.institucion.length, LIMITE_CAMPO);
  igual(valoresIniciales(null).contenido, 'examen_y_clave');
  igual(valoresIniciales(null).partes, true);
  igual(valoresIniciales(null).mezclar, true);
  igual(valoresIniciales({ mezclar: false }).mezclar, false);
  igual(valoresIniciales({ mezclar: 'no' }).mezclar, true);
  igual(valoresIniciales({ partes: false }).partes, false);
  igual(valoresIniciales({ partes: 'no' }).partes, true);
  igual(valoresIniciales('basura').papel, 'carta');
});
prueba('Exportar: el formato del archivo (PDF, Word o ambos) se valida y se recuerda', () => {
  igual(valoresIniciales(null).formato, 'pdf');                      // lo de siempre
  igual(valoresIniciales({ formato: 'word' }).formato, 'word');
  igual(valoresIniciales({ formato: 'ambos' }).formato, 'ambos');
  igual(valoresIniciales({ formato: 'excel' }).formato, 'pdf');      // desconocido: el de siempre
  igual(paraGuardar({ formato: 'word' }).formato, 'word');
  igual(cuerpoPdf({ filename: 'a.docx', total_points: 10, questions: [], answer_key: {} }, { formato: 'ambos' }).datos.formato, 'ambos');
  igual(datosDePerfil({ formato: 'word', institucion: 'UTP' }).formato, undefined);   // el formato es de cada exportación, no de un perfil
});
prueba('Exportar: el botón y la línea de abajo dicen qué archivo sale', () => {
  igual(textoDelBoton({ formato: 'pdf' }), 'Exportar PDF');
  igual(textoDelBoton({ formato: 'word' }), 'Exportar Word');
  igual(textoDelBoton({ formato: 'ambos' }), 'Exportar PDF y Word (ZIP)');
  igual(textoDelBoton({ formato: 'word', generando: true }), 'Generando el Word…');
  igual(textoDelBoton({ formato: 'ambos', generando: true }), 'Generando los archivos…');
  igual(textoDelBoton({ formato: 'pdf', versiones: true, listas: false }), 'Exportar versiones');
  igual(textoDelBoton({ formato: 'word', versiones: true, listas: true, cantidad: 3 }), 'Exportar 3 versiones (ZIP)');
  igual(textoDelBoton({ formato: 'pdf', versiones: true, generando: true }), 'Generando las versiones…');
  igual(textoDelBoton(), 'Exportar PDF');
  igual(resumenDeDescarga({ formato: 'pdf', cantidad: 3 }), 'De cada documento que elijas recibirás un ZIP con 3 PDF, uno por versión. El Moodle XML no cambia.');
  igual(resumenDeDescarga({ formato: 'word', cantidad: 2 }), 'De cada documento que elijas recibirás un ZIP con 2 Word, uno por versión. El Moodle XML no cambia.');
  igual(resumenDeDescarga({ formato: 'ambos', cantidad: 2 }), 'De cada documento que elijas recibirás un ZIP con 2 PDF y 2 Word, uno de cada por versión. El Moodle XML no cambia.');
});
prueba('Exportar PDF: no se recuerda la fecha y sí lo demás', () => {
  const g = paraGuardar({ docente: 'Ana', fecha: '12 de octubre de 2026', papel: 'a4', instrucciones: 'Sin calculadora.' });
  igual('fecha' in g, false);
  igual([g.docente, g.papel, g.instrucciones], ['Ana', 'a4', 'Sin calculadora.']);
});
prueba('Exportar PDF: fecha legible y textos limpios', () => {
  igual(fechaLegible('2026-10-12'), '12 de octubre de 2026');
  igual(fechaLegible('2026-02-03'), '3 de febrero de 2026');
  igual(fechaLegible(''), '');
  igual(fechaLegible('12/10/2026'), '');
  igual(fechaLegible('2026-13-01'), '');
  igual(limpiarCampo('  a \n  b\t c '), 'a b c');
  igual(limpiarTexto('uno\r\n\n\n\ndos  tres'), 'uno\n\ndos tres');
});
prueba('Exportar PDF: el cuerpo lleva el mismo examen del XML y los datos limpios', () => {
  const examen = { filename: 'a.docx', total_points: 20, questions: [{ num: 1 }], answer_key: { 1: { answer: 'A' } } };
  const c = cuerpoPdf(examen, { docente: ' Ana ', fecha: '12 de octubre de 2026', contenido: 'solo_examen' });
  igual([c.filename, c.total_points, c.questions, c.answer_key], ['a.docx', 20, [{ num: 1 }], { 1: { answer: 'A' } }]);
  igual([c.datos.docente, c.datos.fecha, c.datos.contenido, c.datos.papel], ['Ana', '12 de octubre de 2026', 'solo_examen', 'carta']);
});
prueba('Exportar PDF: nombre del archivo y avisos de la respuesta', () => {
  igual(nombreDeDescarga("attachment; filename=\"examen.pdf\"; filename*=UTF-8''Ex%C3%A1men.pdf", 'x.pdf'), 'Exámen.pdf');
  igual(nombreDeDescarga('attachment; filename="a.pdf"', 'x.pdf'), 'a.pdf');
  igual(nombreDeDescarga(null, 'x.pdf'), 'x.pdf');
  igual(avisosDelPdf('{"paginas":3,"avisos":["Uno.","  "]}'), ['Uno.']);
  igual(avisosDelPdf('no es json'), []);
  igual(avisosDelPdf(null), []);
});

prueba('Exportar PDF: logos y encabezado de la institución', () => {
  igual(logoValido('iVBORw0KGgo='), true);
  igual(logoValido(''), false);
  igual(logoValido('data:image/png;base64,AAAA'), false);   // se guarda sin el «data:» delante
  igual(logoValido(5), false);
  igual(medidasReducidas(1600, 800), { ancho: 320, alto: 160 });
  igual(medidasReducidas(100, 50), { ancho: 100, alto: 50 });   // no se agranda
  igual(medidasReducidas(0, 50), null);
  const v = valoresIniciales({ facultad: ' Ingeniería ', rotulo_docente: 'jefe', logo_derecho: 'AAAA', logo_izquierdo: '<script>' });
  igual([v.facultad, v.rotulo_docente, v.logo_derecho, v.logo_izquierdo], ['Ingeniería', 'facilitador', 'AAAA', '']);
  igual(paraGuardar({ logo_izquierdo: 'AAAA', fecha: 'x' }).logo_izquierdo, 'AAAA');
});

prueba('Exportar PDF: tipo de letra y tamaños', () => {
  igual(tamanoValido('12'), 12);
  igual(tamanoValido('12,5'), 12.5);
  igual(tamanoValido(10.3), 10.5);          // medios puntos
  igual(tamanoValido('6'), null);
  igual(tamanoValido(21), null);
  igual(tamanoValido(''), null);
  igual(tamanoValido('abc'), null);
  igual(tamanoValido(NaN), null);
  const v = valoresIniciales({ fuente_titulos: 'times', tam_titulos: '12', fuente_preguntas: 'comic', tam_preguntas: 99 });
  igual([v.fuente_titulos, v.tam_titulos, v.fuente_preguntas, v.tam_preguntas], ['times', 12, 'dejavu', 10]);
  const d = valoresIniciales(null);
  igual([d.fuente_titulos, d.tam_titulos, d.fuente_preguntas, d.tam_preguntas], ['dejavu', 11, 'dejavu', 10]);
  igual(datosParaEnviar({ tam_titulos: '12', tam_preguntas: '10' }).tam_titulos, 12);
});

prueba('Exportar PDF: puntos por pregunta y renglones del ensayo', () => {
  const d = valoresIniciales(null);
  igual([d.puntos_por_pregunta, d.renglones_ensayo], [true, 6]);
  igual(valoresIniciales({ puntos_por_pregunta: false, renglones_ensayo: '10' }).renglones_ensayo, 10);
  igual(valoresIniciales({ puntos_por_pregunta: false }).puntos_por_pregunta, false);
  igual(valoresIniciales({ renglones_ensayo: 99 }).renglones_ensayo, 6);
  igual(valoresIniciales({ renglones_ensayo: 3.5 }).renglones_ensayo, 6);
  igual(enteroEn('8', 2, 24), 8);
  igual(enteroEn('', 2, 24), null);
  igual(enteroEn(1, 2, 24), null);
});
prueba('Exportar PDF: perfiles de encabezado', () => {
  igual(nombrePerfil('  UTP   Panamá '), 'UTP Panamá');
  igual(nombrePerfil('a/b\\c'), 'a-b-c');
  igual(nombrePerfil('x'.repeat(100)).length, 60);
  igual(nombrePerfil(null), '');
  igual(nombrePerfil('   '), '');
  const p = datosDePerfil({ institucion: ' UTP ', margenes: 'anchos', materia: 'NO', fecha: 'NO', contenido: 'solo_clave', logo_izquierdo: 'AAAA' });
  igual(Object.keys(p), PERFIL_CAMPOS);
  igual([p.institucion, p.margenes, p.logo_izquierdo, 'materia' in p, 'contenido' in p], ['UTP', 'anchos', 'AAAA', false, false]);
  const actuales = { ...valoresIniciales(null), materia: 'Física', actividad: 'Parcial 1', grupo: '3A', fecha: '12 de octubre de 2026', contenido: 'solo_clave', institucion: 'Otra' };
  const m = aplicarPerfil(actuales, { institucion: 'UTP', papel: 'legal' });
  igual([m.institucion, m.papel, m.materia, m.actividad, m.grupo, m.fecha, m.contenido], ['UTP', 'legal', 'Física', 'Parcial 1', '3A', '12 de octubre de 2026', 'solo_clave']);
});

// ── Mis materias (2.3) ─────────────────────────────────────────────────────
prueba('Mis materias: nombres sin mayúsculas ni tildes y sin repetir', () => {
  igual(normalizarMateria('  Cálculo   II '), 'calculo ii');
  const ms = [{ id: 1, nombre: 'Cálculo' }, { id: 2, nombre: 'Física' }];
  igual(existeNombre(ms, 'CALCULO'), true);
  igual(existeNombre(ms, 'calculo', 1), false, 'la que se edita no cuenta');
  igual(existeNombre(ms, '   '), false);
  igual(existeNombre(ms, 'Historia'), false);
});

prueba('Mis materias: colores y orden', () => {
  igual(variableDeColor('rosa'), '--color-es');
  igual(variableDeColor('no-existe'), COLORES[0].variable);
  const ms = [{ id: 1, nombre: 'Zoología', archivada: false }, { id: 2, nombre: 'Álgebra', archivada: true }, { id: 3, nombre: 'Ética', archivada: false }, { id: 4, nombre: 'Biología', archivada: false }];
  igual(ordenarMaterias(ms).map(m => m.nombre), ['Biología', 'Ética', 'Zoología', 'Álgebra'], 'las archivadas al final; con tildes en su sitio');
  igual(activas(ms).length, 3);
  igual(archivadas(ms).map(m => m.id), [2]);
});

prueba('Mis materias: exámenes de una materia, sin materia y todos; búsqueda', () => {
  const ex = [
    { id: 1, filename: 'a.pdf', category: 'Hist', materia_id: 7, actividad: 'Parcial 1', fecha: '3 oct 2026' },
    { id: 2, filename: 'b.pdf', category: 'Cálculo', materia_id: null },
    { id: 3, filename: 'c.docx', category: 'x', materia_id: 7, actividad: 'Quiz' },
  ];
  igual(examenesDe(ex, 7).map(e => e.id), [1, 3]);
  igual(examenesDe(ex, null).map(e => e.id), [2]);
  igual(examenesDe(ex, 'todos').length, 3);
  igual(filtrarExamenes(ex, 'calculo').map(e => e.id), [2], 'sin tildes');
  igual(filtrarExamenes(ex, 'parcial').map(e => e.id), [1], 'por actividad');
  igual(filtrarExamenes(ex, 'oct 2026').map(e => e.id), [1], 'por fecha');
  igual(filtrarExamenes(ex, 'historia', id => (id === 7 ? 'Historia' : '')).map(e => e.id), [1, 3], 'por nombre de la materia');
  igual(filtrarExamenes(ex, '').length, 3);
});

prueba('Mis materias: tamaños y fechas', () => {
  igual(formatoBytes(500), '500 B');
  igual(formatoBytes(2048), '2 KB');
  igual(formatoBytes(5 * 1024 * 1024), '5.0 MB');
  igual(formatoBytes(120 * 1024 * 1024), '120 MB');
  const ahora = Date.parse('2026-10-10T12:00:00Z');
  igual(fechaCorta('2026-10-10 08:00:00', ahora), 'hoy');
  igual(fechaCorta('2026-10-09 08:00:00', ahora), 'ayer');
  igual(fechaCorta('2026-10-01 08:00:00', ahora), 'hace 9 días');
  igual(fechaCorta('2026-07-01 08:00:00', ahora), 'hace 3 meses');
  igual(fechaCorta('2024-07-01 08:00:00', ahora), 'hace 2 años');
  igual(fechaCorta('basura', ahora), '');
  igual(fechaCorta('', ahora), '');
});

prueba('Mis materias: el aviso de que el espacio se llena', () => {
  igual(avisoDeLimite(null), null);
  igual(avisoDeLimite({ cerca_del_limite: false }), null);
  const base = { cerca_del_limite: true, examenes: 270, bytes: 50 * 1024 * 1024, maximo_examenes: 300, porcentaje: 90, sin_materia: 40 };
  const a = avisoDeLimite(base);
  igual(a.nivel, 'aviso');
  igual(a.titulo, 'El espacio se está llenando');
  igual(a.texto.includes('sin materia (hoy 40)'), true, 'dice cuántas son las primeras que se borran');
  const lleno = avisoDeLimite({ ...base, examenes: 300, porcentaje: 100, sin_materia: 0 });
  igual(lleno.nivel, 'lleno');
  igual(lleno.texto.includes('Todas tus evaluaciones tienen materia'), true, 'si no hay sin materia, lo dice');
  igual(textoUso({ examenes: 1, bytes: 2048, porcentaje: 0.3 }), '1 evaluación · 2 KB · 0 % del espacio');
});

prueba('Mis materias: la materia que sugiere la categoría o el archivo', () => {
  const sug = (category, filename = 'x.pdf') => nombreSugerido({ category, filename });
  igual(sug('Parcial-Historia-2026'), 'Historia');
  igual(sug('Quiz 2 - Cálculo II - 2026-1'), 'Cálculo II');
  igual(sug('PARCIAL DE FÍSICA'), 'Física', 'todo en mayúsculas se escribe normal');
  igual(sug('historia de panamá'), 'Historia de Panamá', 'las palabras de relleno quedan en minúscula');
  igual(sug('mis-preguntas', 'Examen Final Programación Web.docx'), 'Programación Web', 'sin categoría útil, usa el archivo');
  igual(sug('Parcial-1', 'Redes_Quiz3.pdf'), 'Redes', 'si la categoría solo dice qué es, usa el archivo');
  igual(sug('mis-preguntas', 'examen.pdf'), null, 'sin pista');
  igual(sug('', 'parcial 2.pdf'), null);
  igual(sug('Ab'), null, 'demasiado corto para ser una materia');
});

prueba('Mis materias: el asistente agrupa por materia y reconoce las que ya existen', () => {
  const ms = [{ id: 10, nombre: 'Historia de Panamá' }, { id: 11, nombre: 'Cálculo' }];
  const sin = [
    { id: 1, category: 'Parcial-Historia-2026', filename: 'a.pdf' },
    { id: 2, category: 'Quiz Historia', filename: 'b.pdf' },
    { id: 3, category: 'Examen Calculo 1', filename: 'c.pdf' },
    { id: 4, category: 'Parcial Redes', filename: 'd.pdf' },
    { id: 5, category: 'mis-preguntas', filename: 'examen.pdf' },
  ];
  const { grupos, sinPista } = sugerirMaterias(sin, ms);
  igual(sinPista, [5]);
  igual(grupos.map(g => [g.nombre, g.materiaId, g.ids]), [['Historia de Panamá', 10, [1, 2]], ['Cálculo', 11, [3]], ['Redes', null, [4]]], '«Historia» es la existente «Historia de Panamá»; «Calculo» es «Cálculo»; Redes es nueva');
  const marcados = [{ marcado: true, nombre: 'Historia de Panamá' }, { marcado: false, nombre: 'Cálculo' }, { marcado: true, nombre: 'Redes y Comunicaciones' }];
  igual(planDelAsistente(grupos, marcados), [
    { nombre: 'Historia de Panamá', materiaId: 10, ids: [1, 2] },
    { nombre: 'Redes y Comunicaciones', materiaId: null, ids: [4] },
  ], 'lo desmarcado no se mueve; un nombre cambiado a mano es otra materia');
  const cambiado = planDelAsistente(grupos, [{ marcado: true, nombre: 'Panamá' }, { marcado: false, nombre: 'x' }, { marcado: false, nombre: 'y' }]);
  igual(cambiado, [{ nombre: 'Panamá', materiaId: null, ids: [1, 2] }]);
  igual(sugerirMaterias([], ms), { grupos: [], sinPista: [] });
});

// ── Mi perfil (2.3) ────────────────────────────────────────────────────────
prueba('Mi perfil: las iniciales del avatar ignoran los tratamientos', () => {
  igual(iniciales('Ing. Ana Pérez'), 'AP');
  igual(iniciales('Dra. María de los Ángeles Ruiz'), 'MD');
  igual(iniciales('ana'), 'A');
  igual(iniciales('  Prof.  '), '', 'solo un tratamiento: sin iniciales');
  igual(iniciales(''), '');
  igual(iniciales(null), '');
  igual(iniciales('Álvaro Ñúñez'), 'ÁÑ', 'con tildes y eñes');
  igual(iniciales('123 456'), '');
});

prueba('Mi perfil: resúmenes de un perfil', () => {
  igual(resumenEncabezado({ institucion: 'UTP', facultad: ' ', departamento: 'Software' }), 'UTP · Software');
  igual(resumenEncabezado({}), 'Sin institución');
  igual(resumenFormato({ papel: 'legal', margenes: 'anchos', fuente_preguntas: 'times', tam_preguntas: 12 }), 'Legal · márgenes anchos · Times New Roman 12 pt');
  igual(resumenFormato({}), 'Carta · márgenes moderados · DejaVu Sans 10 pt');
});

prueba('Mi perfil: orden, copias y nombres repetidos', () => {
  const ps = [{ nombre: 'Zeta' }, { nombre: 'Álamo' }, { nombre: 'Medio' }];
  igual(ordenarPerfiles(ps, 'Medio').map(p => p.nombre), ['Medio', 'Álamo', 'Zeta'], 'el predeterminado primero');
  igual(ordenarPerfiles(ps, null).map(p => p.nombre), ['Álamo', 'Medio', 'Zeta']);
  igual(nombreCopia('UTP', ['UTP']), 'UTP (copia)');
  igual(nombreCopia('UTP', ['UTP', 'utp (copia)']), 'UTP (copia 2)');
  igual(nombreCopia('x'.repeat(60), ['x'.repeat(60)]).length <= 60, true, 'cabe en 60 caracteres');
  igual(nombreOcupado('utp', ['UTP', 'Otro']), true);
  igual(nombreOcupado('UTP', ['UTP'], 'UTP'), false, 'el que se edita no cuenta');
  igual(nombreOcupado('', ['UTP']), false);
  igual(materiasQueUsan([{ id: 1, perfil: 'UTP' }, { id: 2, perfil: null }, { id: 3, perfil: 'UTP' }], 'UTP').map(m => m.id), [1, 3]);
});

prueba('Mi perfil: el examen de ejemplo es un examen válido', () => {
  const e = ejemploExamen();
  igual(e.questions.length, 2);
  igual(Object.keys(e.answer_key).length, e.questions.length);
  igual(e.questions.every(q => q.points > 0 && q.data.stem), true);
  igual(e.questions.reduce((a, q) => a + q.points, 0), e.total_points);
});

// ── Recorridos guiados ─────────────────────────────────────────────────────
prueba('Recorridos: cada uno tiene pasos completos y lados válidos', () => {
  igual(Object.keys(TOURS).sort(), ['biblioteca', 'bibliotecaLista', 'cargar', 'catedraIa', 'final', 'inicio', 'pdf', 'perfil', 'revision']);
  for (const [nombre, t] of Object.entries(TOURS)) {
    igual(t.pasos.length >= 4, true, `${nombre}: muy corto`);
    for (const p of t.pasos) {
      igual(!!p.titulo && !!p.texto, true, `${nombre}: paso sin título o texto`);
      igual([undefined, 'top', 'bottom', 'left', 'right'].includes(p.lado), true, `${nombre}: lado inválido`);
      igual(p.el === null || typeof p.el === 'string', true, `${nombre}: elemento inválido`);
    }
  }
});

prueba('Recorridos: se saltan los pasos cuyo elemento no está en pantalla', () => {
  const pasos = [{ el: null }, { el: '#a' }, { el: '#b' }, { el: '.c' }];
  igual(pasosVisibles(pasos, s => s === '#b').map(p => p.el), [null, '#b']);
  igual(pasosVisibles(pasos, () => false).length, 1, 'el de presentación siempre queda');
  igual(pasosVisibles([], () => true), []);
});

prueba('Recorridos: `si` y `sin` eligen cómo se explica el mismo lugar', () => {
  const pasos = [{ el: '#a', si: '#x', titulo: 'con' }, { el: '#a', sin: '#x', titulo: 'sin' }];
  igual(pasosVisibles(pasos, s => s === '#a' || s === '#x').map(p => p.titulo), ['con']);
  igual(pasosVisibles(pasos, s => s === '#a').map(p => p.titulo), ['sin']);
  igual(pasosVisibles(pasos, s => s === '#x'), [], 'sin su elemento no sale aunque cumpla la condición');
});

prueba('Recorridos: «Mis materias» elige el de la raíz o el de una lista', () => {
  igual(nombreDeTour('biblioteca', { hayLista: false }), 'biblioteca');
  igual(nombreDeTour('biblioteca', { hayLista: true }), 'bibliotecaLista');
  igual(nombreDeTour('revision', { hayLista: true }), 'revision');
  igual(nombreDeTour('no-existe'), null);
  igual(nombreDeTour('__proto__'), null);
});

prueba('Recorridos: lo visto se recuerda y la bienvenida se ofrece una sola vez', () => {
  igual(CLAVE_VISTOS, 'conversor.tours');
  const vacio = leerVistos(null);
  igual(vacio, { vistos: [], descartado: false });
  igual(debeOfrecer(vacio), true);
  const visto = marcarVisto(vacio, 'inicio');
  igual(visto.vistos, ['inicio']);
  igual(debeOfrecer(visto), false);
  igual(marcarVisto(visto, 'inicio').vistos, ['inicio'], 'no se repite');
  igual(debeOfrecer({ vistos: [], descartado: true }), false, 'descartada');
  igual(debeOfrecer(marcarVisto(vacio, 'pdf')), true, 'otro recorrido no cuenta como la bienvenida');
  igual(leerVistos('basura'), vacio);
  igual(leerVistos('[1,2]'), vacio);
  igual(leerVistos('{"vistos":["a",3,"b"],"descartado":"si"}'), { vistos: ['a', 'b'], descartado: false });
});

// ── Escribir un examen desde cero (3.2) ────────────────────────────────────
prueba('desde cero: el nombre sirve de nombre de archivo, sin extensión', () => {
  igual(['  Parcial   1 ', 'Parcial 2.1', 'a/b:c*d?', '...oculto', 'tarea.xml', 'x.pdf.DOCX', '', null].map(nombreDeExamen),
    ['Parcial 1', 'Parcial 2.1', 'a-b-c-d-', 'oculto', 'tarea', 'x', NOMBRE_SIN_TITULO, NOMBRE_SIN_TITULO]);
  igual(nombreDeExamen('n'.repeat(300)).length, 120);
  igual(['Quiz: tema', 'Parcial : unidad 2', 'Guía 3:1', 'a: '].map(nombreDeExamen), ['Quiz · tema', 'Parcial · unidad 2', 'Guía 3-1', 'a-']);
});
prueba('desde cero: empieza vacío y con los puntos repartiéndose solos', () => {
  const m = metaDesdeCero({ materia_id: 7 });
  igual([m.filename, m.nombre, m.category, m.total_points, m.materia_id, m.actividad, m.desde_cero, m.reparto_auto],
    [NOMBRE_SIN_TITULO, '', 'mis-preguntas', 100, 7, null, true, true]);
});
prueba('desde cero: ninguna pregunta nueva trae texto ni respuesta, y todas piden completarse', () => {
  for (const t of ['multichoice', 'truefalse', 'matching', 'cloze', 'essay', 'shortanswer', 'numerical']) {
    const { pregunta, clave } = preguntaEnBlanco(t, 3);
    igual([pregunta.num, pregunta.type, clave], [3, t, { type: t, answer: '' }]);
    const textos = JSON.stringify(pregunta.data).match(/"[^"]*"/g).map(s => s.slice(1, -1)).filter(s => !['stem', 'options', 'col_a', 'col_b', 'text', 'A', 'B', 'C', 'D', '1', '2', 'a', 'b'].includes(s));
    igual(textos.filter(Boolean), [], `${t}: sin texto puesto por la app`);
    igual(questionIssues(pregunta, clave).length > 0, true, `${t}: queda como incompleta`);
  }
  igual(preguntaEnBlanco('otra', 1), null);
});
prueba('opciones de selección múltiple: agregar y quitar sin mover las marcadas', () => {
  igual(conOpcionNueva({ A: 'x', B: 'y' }), { A: 'x', B: 'y', C: '' });
  igual(conOpcionNueva(Object.fromEntries([...'ABCDEFGHIJ'].map(l => [l, l]))), null);
  igual(sinOpcion({ A: 'uno', B: 'dos', C: 'tres', D: 'cuatro' }, ['B', 'D'], 'C'),
    { options: { A: 'uno', B: 'dos', C: 'cuatro' }, marcadas: ['B', 'C'] });
  igual(sinOpcion({ A: 'uno', B: 'dos', C: 'tres' }, ['A'], 'A'), { options: { A: 'dos', B: 'tres' }, marcadas: [] });
  igual([sinOpcion({ A: 'x', B: 'y' }, [], 'A'), sinOpcion({ A: 'x', B: 'y', C: 'z' }, [], 'Z')], [null, null]);
});
prueba('el asistente: la pantalla de inicio tiene su propio recorrido', () => {
  igual([contextoDeAyuda({ panel: 'inicio' }), contextoDeAyuda({ panel: 'upload' }), contextoDeAyuda({ panel: 'progress' })], ['inicio', 'cargar', null]);
});

// ── Versiones de un examen (2.5) ───────────────────────────────────────────
// Un examen de 100 preguntas: 50 de opción múltiple, 30 de emparejamiento y 20 de verdadero/falso.
const banco100 = Array.from({ length: 100 }, (_, i) => ({ num: i + 1, type: i < 50 ? 'multichoice' : i < 80 ? 'matching' : 'truefalse', points: 1 }));
const claveBanco = Object.fromEntries(banco100.map(q => [q.num, { type: q.type, answer: `R${q.num}` }]));
const conPlan = (extra) => ({ versiones: 4, modo: 'aleatorio', total: 25, cuotas: {}, sinRepetir: true, ...extra });
const todasLasNums = (vs) => vs.flatMap(v => v.nums);

prueba('versiones: el resumen por tipo sigue el orden del examen', () => {
  igual(resumenPorTipo(banco100).map(t => [t.tipo, t.cantidad]), [['multichoice', 50], ['matching', 30], ['truefalse', 20]]);
  igual(resumenPorTipo(banco100)[0].nombre, 'Selección múltiple');
  igual(['A', 'B', 'Z', 'AA', 'AB'].join(), [0, 1, 25, 26, 27].map(etiquetaDe).join());
});
prueba('versiones: 4 de 25 sobre 100 no repiten ninguna pregunta', () => {
  const vs = sortear(banco100, conPlan({}), 7);
  igual(vs.map(v => v.nums.length), [25, 25, 25, 25]);
  igual(new Set(todasLasNums(vs)).size, 100, 'las 100 se usan una sola vez');
  igual(preguntasRepetidas(vs), 0);
  igual(vs.map(v => v.etiqueta), ['A', 'B', 'C', 'D']);
});
prueba('versiones: la misma semilla da el mismo sorteo y otra semilla otro', () => {
  const a = sortear(banco100, conPlan({}), 11), b = sortear(banco100, conPlan({}), 11), c = sortear(banco100, conPlan({}), 12);
  igual(a, b);
  igual(JSON.stringify(a) === JSON.stringify(c), false);
});
prueba('versiones: por tipo respeta cada cuota exacta en cada versión', () => {
  const plan = conPlan({ versiones: 3, modo: 'por_tipo', cuotas: { multichoice: 10, matching: 5, truefalse: 20 } });
  const vs = sortear(banco100, plan, 3);
  for (const v of vs) {
    igual(composicion(v, banco100).map(c => [c.tipo, c.cantidad]), [['multichoice', 10], ['matching', 5], ['truefalse', 20]]);
  }
  // 20 de 20 de verdadero/falso: «queda igual» (todas) en cada versión, así que esas SÍ se repiten entre versiones.
  igual(preguntasRepetidas(vs), 20);
  // Las de opción múltiple (3 × 10 de 50) y las de emparejamiento (3 × 5 de 30) no se repiten.
  const mc = vs.flatMap(v => v.nums.filter(n => n <= 50));
  igual(new Set(mc).size, 30);
});
prueba('versiones: si no alcanza para no repetir, se repite lo mínimo y se avisa', () => {
  const plan = conPlan({ versiones: 4, modo: 'por_tipo', cuotas: { multichoice: 25, matching: 0, truefalse: 0 } });
  const rev = revisarPlan(plan, banco100);
  igual(rev.errores, []);
  igual(rev.repiten, 50);
  igual(rev.avisos.length, 1);
  const vs = sortear(banco100, plan, 5);
  igual(vs.map(v => v.nums.length), [25, 25, 25, 25]);
  igual(vs.every(v => new Set(v.nums).size === 25), true, 'dentro de una versión nunca se repite');
  igual(new Set(todasLasNums(vs)).size, 50, 'se usaron las 50, ni una de más');
  igual(preguntasRepetidas(vs), 50);
});
prueba('versiones: sin «no repetir» cada versión es un sorteo aparte (sin repetir dentro de la versión)', () => {
  const vs = sortear(banco100, conPlan({ versiones: 6, total: 60, sinRepetir: false }), 9);
  igual(vs.every(v => new Set(v.nums).size === 60), true);
  igual(preguntasRepetidas(vs) > 0, true);
  igual(revisarPlan(conPlan({ versiones: 6, total: 60, sinRepetir: false }), banco100).avisos, []);
});
prueba('versiones: el plan se revisa antes de sortear', () => {
  igual(revisarPlan(conPlan({ versiones: 0 }), banco100).errores.length, 1);
  igual(revisarPlan(conPlan({ versiones: MAX_VERSIONES + 1 }), banco100).errores.length, 1);
  igual(revisarPlan(conPlan({ total: 101 }), banco100).errores.length, 1);
  igual(revisarPlan(conPlan({ total: 2.5 }), banco100).errores.length, 1);
  igual(revisarPlan(conPlan({ modo: 'por_tipo', cuotas: { multichoice: 51, matching: 0, truefalse: 0 } }), banco100).errores.length, 1);
  igual(revisarPlan(conPlan({ modo: 'por_tipo', cuotas: { multichoice: 0, matching: 0, truefalse: 0 } }), banco100).errores.length, 1);
  let fallo = false;
  try { sortear(banco100, conPlan({ total: 0 }), 1); } catch (_) { fallo = true; }
  igual(fallo, true, 'un plan que no sirve no sortea');
  igual(preguntasPorVersion(conPlan({ modo: 'por_tipo', cuotas: { multichoice: 10, matching: 5, truefalse: 2 } }), resumenPorTipo(banco100)), 17);
});
prueba('versiones: las cuotas proporcionales suman lo pedido', () => {
  const tipos = resumenPorTipo(banco100);
  igual(cuotasProporcionales(tipos, 25), { multichoice: 13, matching: 7, truefalse: 5 });
  igual(Object.values(cuotasProporcionales(tipos, 100)).reduce((a, b) => a + b, 0), 100);
  igual(Object.values(cuotasProporcionales(tipos, 1)).reduce((a, b) => a + b, 0), 1);
  igual(planInicial(banco100), { versiones: 2, modo: 'aleatorio', total: 50, cuotas: { multichoice: 25, matching: 15, truefalse: 10 }, sinRepetir: true });
});
prueba('versiones: el orden impreso es el mismo siempre y respeta las partes', () => {
  const v = sortear(banco100, conPlan({}), 21)[0];
  const a = numsEnOrden(v, banco100, { partes: true }), b = numsEnOrden(v, banco100, { partes: true });
  igual(a, b);
  igual([...a].sort((x, y) => x - y), v.nums, 'son las mismas preguntas');
  const tipos = a.map(n => banco100[n - 1].type);
  const cambios = tipos.filter((t, i) => i > 0 && t !== tipos[i - 1]).length;
  igual(cambios <= 2, true, 'cada tipo queda junto (una parte) y en el orden del examen');
  igual(numsEnOrden(v, banco100, { barajarPreguntas: false }), v.nums, 'sin barajar, el orden del examen');
  igual(numsEnOrden(v, banco100, { partes: false }).length, v.nums.length);
});
prueba('versiones: cada pregunta de una versión lleva SU clave', () => {
  const ex = { filename: 'b.docx', total_points: 100, questions: banco100, answer_key: claveBanco };
  const v = sortear(banco100, conPlan({}), 2)[1];
  const e = examenDeVersion(ex, v);
  igual(e.questions.map(q => q.num), numsEnOrden(v, banco100));
  igual(Object.keys(e.answer_key).map(Number).sort((a, b) => a - b), v.nums);
  igual(e.questions.every(q => e.answer_key[q.num].answer === `R${q.num}` && e.answer_key[q.num] === claveBanco[q.num]), true);
  igual(e.total_points, 25);
  igual(banco100[0].points, 1, 'el examen original no cambia');
});
prueba('versiones: los puntos se pueden repartir de nuevo y la suma cuadra', () => {
  const v = sortear(banco100, conPlan({}), 4)[0];
  igual(totalDeVersion(v, banco100), 25);
  igual(cuadra(v, banco100, 25), true);
  igual(cuadra(v, banco100, 100), false);
  igual(cuadra(v, banco100, ''), true, 'sin objetivo no se compara');
  v.puntos = repartirVersion(v, banco100, 100, 'equal');
  igual(totalDeVersion(v, banco100), 100);
  igual(cuadra(v, banco100, 100), true);
  v.puntos = repartirVersion(v, banco100, 50, 'byType');
  igual(totalDeVersion(v, banco100), 50);
  const uno = { ...v, puntos: { ...v.puntos, [v.nums[0]]: 7 } };
  igual(puntosDeVersion(uno, banco100)[v.nums[0]], 7, 'un valor editado a mano manda');
  igual(totalDeVersion({ nums: [1, 2], puntos: { 1: 0.1, 2: 0.2 } }, banco100), 0.3, 'sin errores de coma flotante');
});
// ── Puntos enteros para el PDF (2.7) ────────────────────────────────────────
/** Un examen con `cuentas` = { tipo: cuántas } y sus puntos repartidos por tipo, como lo deja el editor. */
const examenPorTipo = (cuentas, total) => {
  const qs = [];
  for (const [tipo, n] of Object.entries(cuentas)) for (let i = 0; i < n; i++) qs.push({ num: qs.length + 1, type: tipo, points: 0, data: { stem: `P${qs.length + 1}` } });
  autoDistributePoints(qs, total, 'byType');
  return { filename: 'e.docx', total_points: total, questions: qs, answer_key: {} };
};
const valoresPorTipo = (ex, r) => Object.fromEntries([...new Set(ex.questions.map(q => q.type))].map(t => [t, [...new Set(ex.questions.filter(q => q.type === t).map(q => r.porNum[q.num]))]]));

prueba('puntos enteros: 5 + 5 + 5 preguntas y 100 puntos dan 7, 3 y 10 (iguales por tipo, suma exacta)', () => {
  const ex = examenPorTipo({ multichoice: 5, truefalse: 5, matching: 5 }, 100);
  const r = puntosParaPdf(ex);
  igual(valoresPorTipo(ex, r), { multichoice: [7], truefalse: [3], matching: [10] });
  igual([r.total, r.uniforme, r.ceros, r.alternativas.length], [100, true, 0, 0]);
});
prueba('puntos enteros: 15 de un tipo y 100 puntos = 10 de 7 y 5 de 6 (las primeras valen más) y ofrece 105 y 90', () => {
  const ex = examenPorTipo({ multichoice: 15 }, 100);
  const r = puntosParaPdf(ex);
  const lista = ex.questions.map(q => r.porNum[q.num]);
  igual([lista.filter(x => x === 7).length, lista.filter(x => x === 6).length, r.total, r.uniforme], [10, 5, 100, false]);
  igual(lista.slice(0, 10), Array(10).fill(7), 'las primeras llevan el punto de más');
  igual(r.alternativas.map(a => a.total), [105, 90]);
});
prueba('puntos enteros: cambiar el total a una alternativa deja todas las preguntas del tipo iguales', () => {
  const ex = examenPorTipo({ multichoice: 15 }, 100);
  const r = puntosParaPdf(ex, { total: 105 });
  igual([...new Set(ex.questions.map(q => r.porNum[q.num]))], [7]);
  igual([r.total, r.uniforme], [105, true]);
});
prueba('puntos enteros: la suma siempre es el total entero y ningún valor tiene decimales', () => {
  for (const [cuentas, total] of [[{ multichoice: 7, truefalse: 3 }, 20], [{ multichoice: 11, cloze: 4, essay: 2 }, 100], [{ matching: 3 }, 50], [{ truefalse: 40, shortanswer: 20 }, 100]]) {
    const ex = examenPorTipo(cuentas, total);
    const r = puntosParaPdf(ex);
    igual(r.total, total, JSON.stringify(cuentas));
    igual(ex.questions.every(q => esEntero(r.porNum[q.num])), true, JSON.stringify(cuentas));
    igual(ex.questions.reduce((a, q) => a + r.porNum[q.num], 0), total, JSON.stringify(cuentas));
  }
});
prueba('puntos enteros: un total con decimales (17,5) se lleva al entero más cercano y se nota en el total', () => {
  const ex = examenPorTipo({ multichoice: 5, truefalse: 2 }, 17.5);
  const r = puntosParaPdf(ex);
  igual([r.total, r.totalEditor], [18, 17.5]);
});
prueba('puntos enteros: valores propios dentro de un tipo se respetan (solo se afinan los decimales)', () => {
  const ex = { filename: 'e', total_points: 10, questions: [{ num: 1, type: 'multichoice', points: 5 }, { num: 2, type: 'multichoice', points: 3 }, { num: 3, type: 'multichoice', points: 2 }], answer_key: {} };
  igual(puntosParaPdf(ex).porNum, { 1: 5, 2: 3, 3: 2 });
});
prueba('puntos enteros: las ediciones a mano mandan y cambian el total del PDF, no el de Moodle', () => {
  const ex = examenPorTipo({ multichoice: 20 }, 100);
  const r = puntosParaPdf(ex, { ediciones: { 1: 9 } });
  igual([r.porNum[1], r.porNum[2], r.total, r.totalEditor], [9, 5, 104, 100]);
  igual(r.diferencias.map(d => d.num), [1]);
  igual(ex.questions[0].points, 5, 'el examen original no se toca');
});
prueba('puntos enteros: más preguntas que puntos deja preguntas en 0 y lo dice', () => {
  const ex = examenPorTipo({ multichoice: 8 }, 5);
  const r = puntosParaPdf(ex);
  igual([r.total, r.ceros], [5, 3]);
});
prueba('puntos enteros: el examen para el PDF es una copia con el total entero', () => {
  const ex = examenPorTipo({ multichoice: 15 }, 100);
  const copia = examenConPuntos(ex, puntosParaPdf(ex));
  igual(copia.total_points, 100);
  igual(copia.questions.every(q => Number.isInteger(q.points)), true);
  igual(ex.questions.every(q => !Number.isInteger(q.points)), true, 'el original sigue con decimales');
  igual(copia.questions[0].data, ex.questions[0].data);
});
prueba('puntos enteros: sin puntos de partida se reparte en partes iguales con el total del examen', () => {
  const ex = { filename: 'e', total_points: 10, questions: [{ num: 1, type: 'multichoice' }, { num: 2, type: 'truefalse' }], answer_key: {} };
  igual(puntosParaPdf(ex).porNum, { 1: 5, 2: 5 });
});
prueba('puntos enteros: repartirEnteros y alternativas por separado', () => {
  igual(repartirEnteros([6.67, 6.67, 6.66], ['a', 'a', 'a']).puntos, [7, 7, 6]);
  igual(repartirEnteros([], []).total, 0);
  igual(repartirEnteros([1, -3, NaN], ['a', 'a', 'a'], 4).puntos.reduce((x, y) => x + y, 0), 4, 'lo no válido cuenta como 0');
  igual(alternativasDeTotal(Array(15).fill(100 / 15), Array(15).fill('a'), 100).map(a => a.total), [105, 90]);
});
prueba('puntos enteros: las versiones muestran y envían enteros sin tocar los del examen', () => {
  const ex = { filename: 'b.docx', total_points: 100, questions: banco100.map(q => ({ ...q, points: 1.67 })), answer_key: claveBanco };
  const v = { etiqueta: 'A', nums: banco100.slice(0, 15).map(q => q.num), puntos: {} };
  const dec = totalDeVersion(v, ex.questions);
  igual(dec, 25.05);
  const ent = totalDeVersion(v, ex.questions, true);
  igual(ent, 25);
  igual(Object.values(puntosDeVersion(v, ex.questions, true)).every(esEntero), true);
  igual(cuadra(v, ex.questions, 25, true), true);
  v.puntos = repartirVersion(v, ex.questions, 100, 'byType', true);
  igual(Object.values(v.puntos).every(esEntero) && totalDeVersion(v, ex.questions, true) === 100, true);
  const enviado = versionesParaEnviar(ex, [{ etiqueta: 'B', nums: [1, 2, 3], puntos: {} }], { enteros: true })[0];
  igual(Object.values(enviado.puntos).every(esEntero), true);
  igual(enviado.total_points, 5);
  igual(examenDeVersion(ex, { nums: [1, 2, 3], puntos: {} }, { enteros: true }).questions.every(q => Number.isInteger(q.points)), true);
  igual(ex.questions[0].points, 1.67);
});
prueba('puntos enteros: la opción se recuerda, viaja en el perfil y viene activada de fábrica', () => {
  igual(valoresIniciales(null).puntos_enteros, true);
  igual(valoresIniciales({ puntos_enteros: false }).puntos_enteros, false);
  igual(valoresIniciales({ puntos_enteros: 'no' }).puntos_enteros, true, 'un valor raro cae al de siempre');
  igual(datosDePerfil({ puntos_enteros: false }).puntos_enteros, false);
  igual(PERFIL_CAMPOS.includes('puntos_enteros'), true);
  igual(paraGuardar({ puntos_enteros: false }).puntos_enteros, false);
  igual(datosParaEnviar({}).puntos_enteros, true);
});

prueba('versiones: lo que se envía al servidor lleva el orden, los puntos y el total de cada versión', () => {
  const ex = { filename: 'b.docx', total_points: 100, questions: banco100, answer_key: claveBanco };
  const vs = sortear(banco100, conPlan({ versiones: 2 }), 8);
  vs[0].puntos = repartirVersion(vs[0], banco100, 100, 'equal');
  const env = versionesParaEnviar(ex, vs, { partes: true });
  igual(env.map(e => e.etiqueta), ['A', 'B']);
  igual(env[0].nums, numsEnOrden(vs[0], banco100, { partes: true }));
  igual(env[0].total_points, 100);
  igual(env[1].total_points, 25);
  igual(Object.keys(env[1].puntos), []);
  igual(typeof Object.keys(env[0].puntos)[0], 'string');
});
prueba('exportar PDF: el nombre de la versión viaja con los datos y se limita', () => {
  igual(datosParaEnviar({ version: 'A' }).version, 'A');
  igual(datosParaEnviar({ version: 'x'.repeat(50) }).version.length, 20);
  igual(datosParaEnviar({}).version, '');
  igual(paraGuardar({ version: 'B' }).version, undefined, 'la versión no se recuerda para el próximo examen');
});
prueba('versiones: el azar con semilla es repetible y estaría entre 0 y 1', () => {
  const a = crearAzar(5), b = crearAzar(5);
  const xs = Array.from({ length: 20 }, () => a()), ys = Array.from({ length: 20 }, () => b());
  igual(xs, ys);
  igual(xs.every(x => x >= 0 && x < 1), true);
});

// ── Cato (3.6): el asistente que crea una evaluación en cuatro pasos (3.30) ───────────
prueba('Cato: «Otro» usa lo escrito y los números se leen sin trampas', () => {
  igual(ia.elegido('Quiz', 'x'), 'Quiz');
  igual(ia.elegido('otro', '  Taller práctico '), 'Taller práctico');
  igual([ia.entero('25'), ia.entero(' 7 '), ia.entero('2,5'), ia.entero('-3'), ia.entero('diez'), ia.entero(''), ia.entero('²')], [25, 7, null, null, null, null, null]);
});
prueba('Cato: la mezcla es la misma del servidor (asistente_ia.reparto_por_tipo)', () => {
  igual(ia.repartoMezcla(5), { multichoice: 3, truefalse: 1, shortanswer: 1 });
  igual(ia.repartoMezcla(20), { multichoice: 9, truefalse: 4, matching: 2, cloze: 2, shortanswer: 2, essay: 1 });
  igual(ia.repartoMezcla(40), { multichoice: 18, truefalse: 7, matching: 5, cloze: 4, shortanswer: 4, essay: 2 });
  igual(ia.repartoMezcla(20, { calculos: true }), { multichoice: 7, truefalse: 3, matching: 2, cloze: 2, shortanswer: 2, numerical: 3, essay: 1 });
  igual([5, 10, 20, 25, 40, 60].map(n => ia.minutosDe(ia.repartoMezcla(n))), [5, 15, 40, 50, 80, 115], 'los mismos minutos que el servidor');
});
prueba('Cato: la cantidad sugerida cabe en la duración', () => {
  igual([ia.sugerirCantidad(45), ia.sugerirCantidad(90), ia.sugerirCantidad(135), ia.sugerirCantidad(null)], [20, 45, 70, null]);
  const r = ia.respuestasIniciales();
  igual(ia.totalDe({ ...r, duracion: '45' }), 20, 'sin elegir, se usa la sugerida');
  igual(ia.totalDe({ ...r, evaluacion: 'Quiz' }), 10, 'sin duración, lo habitual de esa evaluación');
  igual(ia.totalDe({ ...r, cantidad: '35' }), 35, 'lo que se elige con el contador');
  igual(ia.minutosPorPregunta('cloze', { cloze_espacios: 20 }) > ia.minutosPorPregunta('cloze', { cloze_espacios: 2 }) * 5, true, 'un completar de 20 espacios toma más');
});
prueba('Cato: cada paso dice qué falta y dónde', () => {
  const r = ia.respuestasIniciales();
  const como = mas => ia.erroresDe('como', { ...r, ...mas });
  igual(ia.PASOS.map(p => p.id), ['material', 'temas', 'como', 'propuesta']);
  igual(ia.erroresDe('material', r, []).map(e => e.campo), ['ia-elegir'], 'material sin archivos');
  igual(ia.erroresDe('material', r, [{ estado: 'subiendo' }])[0].mensaje.startsWith('Espera'), true);
  igual(ia.erroresDe('material', r, [{ estado: 'error' }, { estado: 'listo' }]), [], 'con uno listo basta');
  igual(ia.erroresDe('material', { ...r, origen: 'texto', texto: 'corto' })[0].campo, 'ia-texto');
  igual(ia.erroresDe('material', { ...r, origen: 'tema' })[0].campo, 'ia-tema', 'sin material, el tema es obligatorio');
  igual(ia.erroresDe('material', { ...r, origen: 'tema', tema: 'Agua', evaluacion: 'otro', nivel: 'otro' }).map(e => e.campo), ['ia-evaluacion-otro', 'ia-nivel-otro']);
  const tema = (nombre, peso) => ({ nombre, idea: '', trae: [], peso });
  igual(ia.erroresDe('temas', { ...r, temas: [tema('A', 'no')] })[0].campo, 'ia-tema-nuevo', 'todos los temas fuera');
  igual(ia.erroresDe('temas', { ...r, temas: [tema('A', 'no'), tema('B', 'mas')] }), []);
  igual(como({}), [], 'lo de fábrica ya sirve');
  igual(como({ duracion: '2' })[0].campo, 'ia-duracion');
  igual(como({ duracion: 'una hora' })[0].campo, 'ia-duracion', 'lo que no es un número se dice, no se ignora');
  igual(como({ cantidad: '76' })[0].campo, 'ia-cantidad', 'más de 75 preguntas');
  const cant = r.cantidades;
  const pers = { cantidad: '10', tipos: 'personalizado', cantidades: { ...cant, multichoice: 4, essay: 1 } };
  igual(como(pers), [], 'con «Elijo cuántas» el total ES la suma: 5, aunque el contador dijera 10');
  igual(como({ ...pers, cantidades: { ...cant } })[0].mensaje, 'Elige cuántas preguntas quieres de al menos un tipo.');
  igual(como({ ...pers, cantidades: { ...cant, multichoice: 76 } })[0].campo, 'ia-cant-multichoice');
  igual(como({ ...pers, cantidades: { ...cant, multichoice: 9, cloze: 1 }, forma: { ...r.forma, cloze_espacios: 25 } })[0].campo, 'ia-forma-cloze_espacios', 'espacios fuera de rango');
  igual(como({ ...pers, cantidades: { ...cant, multichoice: 9, essay: 1 }, forma: { ...r.forma, cloze_espacios: 25 } }), [], 'la forma de un tipo que no se pide no importa');
  igual(como({ ideas: [{ ...ia.ideaNueva('a', 'x'), estado: 'pensando' }] })[0].campo, 'ia-idea');
  igual(como({ ideas: [{ ...ia.ideaNueva('a', 'difíciles'), estado: 'vaga' }] })[0].campo, 'ia-idea-a', 'una idea vaga se resuelve antes de seguir');
  igual(como({ ideas: [{ ...ia.ideaNueva('a', 'dibujos'), estado: 'no_se_puede' }, { ...ia.ideaNueva('b', 'z'), estado: 'ajena' }] }), [], 'lo que no se usa no detiene');
  igual(como({ ideas: [{ ...ia.ideaNueva('b', 'z'), estado: 'error' }] })[0].campo, 'ia-idea-b', 'una idea que no se pudo leer no se pierde sin decirlo');
  igual(ia.encargoDe({ ...r, previas: { cloze: 2 }, forma: { ...r.forma, cloze_espacios: 9 } }).detalles.cloze_espacios, 9, 'la forma de lo que ya tiene cuenta para la duración');
});
prueba('Cato: la forma solo se pregunta de los tipos que se piden', () => {
  const r = ia.respuestasIniciales();
  igual(ia.formasQueAplican({ ...r, cantidad: '20' }), ['mc_opciones', 'matching_parejas', 'matching_distractores', 'cloze_espacios']);
  igual(ia.formasQueAplican({ ...r, cantidad: '5' }), ['mc_opciones'], 'una mezcla de 5 no trae emparejamiento ni completar');
  igual(ia.formasQueAplican({ ...r, tipos: 'personalizado', cantidades: { ...r.cantidades, cloze: 1 } }), ['cloze_espacios'], '1 completar de N espacios');
});
prueba('Cato: el pedido lleva lo elegido, lo escrito en «Otro» y nada de más', () => {
  const ini = ia.respuestasIniciales({ asignatura: 'Gerencia de proyectos' });
  const r = { ...ini, evaluacion: 'otro', evaluacionOtro: 'Taller', duracion: '50', exigencia: 'analisis', enfoque: ['casos', 'problemas'], texto: 'no va',
    tipos: 'personalizado', cantidades: { ...ini.cantidades, multichoice: 10, matching: 2 }, recursos: { tabla: 'algunas', formula: 'muchas', codigo: 'ninguna' },
    temas: [{ nombre: 'Costos', idea: 'i', trae: ['tabla'], peso: 'mas' }, { nombre: 'Riesgos', idea: '', trae: [], peso: 'no' }],
    ideas: [{ ...ia.ideaNueva('a', 'x'), estado: 'clara', regla: ' con cifras ', alcance: ['tipo:multichoice', 'tipo:essay'] },
      { ...ia.ideaNueva('b', 'y'), estado: 'clara', regla: 'sobre riesgos', alcance: ['tema:Riesgos'] }, { ...ia.ideaNueva('c', 'z'), estado: 'choca', regla: 'no' }] };
  const p = ia.encargoDe(r, { materiales: ['a', 'b', 'c', 'd', 'e', 'f'], existentes: ['¿Qué es?', '', 'x'.repeat(400)] });
  igual([p.evaluacion, p.total, p.duracion, p.materia, p.casos, p.texto, p.exigencia], ['Taller', 12, 50, 'Gerencia de proyectos', true, '', 'analisis']);
  igual(p.detalles, { mc_opciones: 4, matching_parejas: 5, matching_distractores: 1 }, 'solo la forma de los tipos que se piden');
  igual([p.materiales.length, p.existentes.length, p.existentes[1].length], [5, 2, 300]);
  igual(p.temas, [{ nombre: 'Costos', idea: 'i', peso: 'mas', trae: ['tabla'] }], 'solo los temas que entran');
  igual(p.recursos, { tabla: 'algunas', formula: 'ninguna', codigo: 'ninguna' }, 'no se piden fórmulas donde el tema no las trae');
  igual(ia.encargoDe({ ...r, recursosLibres: true }).recursos.formula, 'muchas', 'salvo con «Ofrecerlos igual»');
  igual(p.reglas, [{ regla: 'con cifras', alcance: ['tipo:multichoice'] }], 'solo ideas claras y con a qué aplicarse');
  igual(ia.ideasSinUso(r).map(i => i.clave), ['b'], 'la que no se aplica se dice en la propuesta');
  igual(ia.encargoDe({ ...r, casos: false }).casos, false, 'el docente puede quitar los casos compartidos');
  const q = { ...p, total: 5, exigencia: 'comprension' };
  igual([ia.mismaPeticion(ia.pedidoDeLectura(p), ia.pedidoDeLectura(q)), ia.mismaPeticion(p, q)], [true, false], 'cambiar la exigencia no vuelve a leer el material');
});
prueba('Cato: los temas conservan lo que decidió el docente al volver a leer', () => {
  const uno = ia.conTemas([], [{ nombre: 'Evaporación', idea: 'x', trae: ['tabla'] }, { nombre: 'Lluvia', trae: null }]);
  igual(uno.map(t => [t.peso, t.trae]), [['normal', ['tabla']], ['normal', []]]);
  const { temas } = ia.agregarTema(uno, '  Balance   hídrico ');
  igual([temas[2].nombre, temas[2].trae], ['Balance hídrico', null]);
  igual(ia.agregarTema(temas, 'EVAPORACION').error.includes('ya está'), true, 'sin repetir por mayúsculas o tildes');
  igual(ia.agregarTema(temas, ' ').error, 'Escribe el tema.');
  temas[0].peso = 'no';
  igual(ia.conTemas(temas, [{ nombre: 'evaporacion', trae: [] }, { nombre: 'Nubes', trae: [] }]).map(t => `${t.nombre}:${t.peso}`),
    ['evaporacion:no', 'Nubes:normal', 'Balance hídrico:normal']);
  igual(ia.loQueTrae({ trae: ['codigo', 'tabla'] }), 'Trae tablas y código');
  const r = { ...ia.respuestasIniciales(), temas: [{ nombre: 'A', trae: ['tabla'], peso: 'normal' }, { nombre: 'B', trae: ['codigo'], peso: 'no' }] };
  igual(ia.recursosOfrecidos(r), ['tabla'], 'un tema que no entra no ofrece sus recursos');
  igual(ia.recursosOfrecidos({ ...r, recursosLibres: true }).length, 3);
});
prueba('Cato: a qué se aplica cada idea de «Tu toque»', () => {
  const r = { ...ia.respuestasIniciales(), tipos: 'solo_mc', cantidad: '5', temas: [{ nombre: 'todas', trae: [], peso: 'normal' }] };
  igual(ia.alcancesDe(r).map(([k]) => k), ['todas', 'algunas', 'problemas', 'tipo:multichoice', 'tema:todas'], 'un tema llamado «todas» no se confunde');
  igual(ia.cambiarAlcance(['todas'], 'problemas', true), ['problemas']);
  igual(ia.cambiarAlcance(['problemas'], 'problemas', false), ['todas'], 'sin ninguna marcada, todas');
  igual(ia.cambiarAlcance(['problemas', 'tema:A'], 'todas', true), ['todas']);
  const idea = { alcance: ['tipo:essay'] };
  igual(ia.alcanceEnTexto(idea, r), 'ninguna: esta vez no hay preguntas así');
  igual(ia.alcanceEnTexto({ alcance: ['problemas', 'tema:todas'] }, r), 'los problemas y el tema «todas»');
  igual(ia.alcanceEnTexto({ alcance: ['algunas'] }, r), 'solo algunas preguntas');
  igual(ia.alcanceEnTexto({ alcance: ['algunas', 'problemas'] }, r), 'solo algunas de los problemas');
  igual(ia.alcanceVigente({ alcance: ['algunas', 'tipo:essay'] }, r), [], '«algunas» de un tipo que ya no hay no pasa a otras');
  igual(ia.cambiarAlcance(['todas'], 'algunas', true), ['algunas']);
});
prueba('Cato: el avance llega por líneas aunque se corten a la mitad', () => {
  const l = ia.lectorNdjson();
  igual(l.leer('{"type":"stage"}\n{"type":"prog'), [{ type: 'stage' }]);
  igual(l.leer('{"type":"stage"}\n{"type":"progress","done":3}\n{"ty'), [{ type: 'progress', done: 3 }]);
  igual(l.terminar(), []);
  igual(ia.lectorNdjson().leer('basura\n{"type":"ping"}\n'), [{ type: 'ping' }], 'una línea dañada no rompe las demás');
});
prueba('Cato: la propuesta se cambia línea por línea sin perder el caso', () => {
  const ln = (tipo, nivel, caso = 0, situacion = '') => ({ tipo, nivel, tema: 'A', recurso: 'ninguno', caso, situacion, idea: 'x', reglas: ['r'] });
  const l = ia.conClaves([ln('multichoice', 'comprender'), ln('multichoice', 'aplicar', 1, 'Una fábrica'), ln('numerical', 'analizar', 1), ln('essay', 'evaluar', 1)]);
  igual(l.map(x => x.clave), ['l1', 'l2', 'l3', 'l4']);
  const sin = ia.quitarLinea(l, 'l2');
  igual(sin.map(x => [x.orden, x.clave, x.caso, x.situacion]), [[1, 'l1', 0, ''], [2, 'l3', 1, 'Una fábrica'], [3, 'l4', 1, '']], 'la situación pasa a la siguiente');
  igual(ia.quitarLinea(sin, 'l3')[1], { ...sin[2], orden: 2, caso: 0, situacion: '' }, 'un caso de una sola pregunta deja de ser caso');
  igual([l.length, l[1].situacion], [4, 'Una fábrica'], 'no toca las de entrada');
  const otra = ia.cambiarLinea(l, 'l2', { idea: 'nueva', orden: 9, caso: 7, situacion: '', clave: 'z', nivel: 'analizar' })[1];
  igual([otra.idea, otra.nivel, otra.orden, otra.caso, otra.situacion, otra.clave], ['nueva', 'analizar', 2, 1, 'Una fábrica', 'l2']);
  igual(Object.keys(ia.lineasParaEnviar(l)[0]).some(k => k === 'clave' || k === 'reglas'), false);
  const c = ia.cifrasDeLaPropuesta(l);
  igual([c.total, c.tramos, c.tipos], [4, { bajo: 1, medio: 1, alto: 2 }, { multichoice: 2, numerical: 1, essay: 1 }]);
  igual(ia.cifrasDeLaPropuesta([ln('cloze', 'aplicar')], { cloze_espacios: 20 }).minutos, 15, 'los minutos usan la forma');
  igual([ia.quitarLinea([], 'x'), ia.cifrasDeLaPropuesta([]).minutos], [[], 0]);
});
prueba('Cato: «Como la última vez» repite lo elegido en esa materia y desconfía de lo guardado', () => {
  const ini = ia.respuestasIniciales();
  const r = { ...ini, evaluacion: 'Quiz', exigencia: 'analisis', enfoque: ['casos'], cantidad: '12', duracion: '45', objetivos: 'secreto', texto: 'material', temas: [{ nombre: 'T' }],
    recursos: { ...ini.recursos, tabla: 'algunas' }, ideas: [{ ...ia.ideaNueva('a', 'cifras'), estado: 'clara', regla: 'con cifras' }, { ...ia.ideaNueva('b', 'q'), estado: 'vaga' }] };
  const g = JSON.parse(JSON.stringify(ia.paraRecordar(r)));
  igual(/secreto|material"?:|"temas"|"origen"/.test(JSON.stringify(g)), false, 'ni el material, ni los temas, ni los objetivos');
  const n = ia.respuestasIniciales();
  igual(ia.aplicarRecordado(n, g), true);
  igual([n.evaluacion, n.exigencia, n.enfoque, n.cantidad, n.duracion, n.recursos.tabla, n.ideas.map(i => i.regla)], ['Quiz', 'analisis', ['casos'], '12', '45', 'algunas', ['con cifras']]);
  igual(ia.resumenDeRecordado(n), '12 preguntas · Una mezcla · Más exigente · Casos de estudio · con tablas · 1 idea tuya');
  const conTema = ia.respuestasIniciales();
  ia.aplicarRecordado(conTema, { ...g, origen: 'tema' });
  igual(conTema.origen, 'material', 'siempre abre donde se adjunta el material, aunque la última vez fuera solo un tema');
  const agr = ia.respuestasIniciales({ previas: { essay: 2 } });
  ia.aplicarRecordado(agr, g);
  igual([agr.cantidad, agr.tipos, agr.evaluacion], [null, 'complementar', 'Evaluación'], 'al agregar no hereda la cantidad de crear');
  for (const malo of [null, 7, 'x', [], {}, { origen: 9, forma: 3, modos: 4, ideas: 'x', enfoque: 1, recursos: null, duracion: '9999' }, { modos: { nueva: { cantidad: 1e9, tipos: 'x', cantidades: { multichoice: -4 } } }, ideas: [null, {}, { regla: 5 }] }]) {
    const m = ia.respuestasIniciales();
    ia.aplicarRecordado(m, malo);
    igual([ia.erroresDe('como', m), m.ideas.length, m.duracion], [[], 0, ''], `dañado: ${JSON.stringify(malo)}`);
  }
  let a = {};
  for (let i = 0; i < ia.MAX_MATERIAS_RECORDADAS + 3; i++) a = ia.guardarEnAlmacen(a, ia.claveDeMateria(`m${i}`), { i });
  igual([Object.keys(a).length, 'm0' in a], [ia.MAX_MATERIAS_RECORDADAS, false]);
  igual([ia.claveDeMateria(null), ia.claveDeMateria(3)], ['sin-materia', '3']);
});
prueba('Cato: cantidad y tipos en un paso, contando ítems (pedido del docente)', () => {
  const r = { ...ia.respuestasIniciales(), tipos: 'personalizado', cantidad: '30',
    cantidades: { ...ia.respuestasIniciales().cantidades, multichoice: 20, matching: 1 }, forma: { ...ia.respuestasIniciales().forma, matching_parejas: 10 } };
  igual(ia.totalDe(r), 21, 'el total es la suma de cada tipo, no un número aparte');
  igual(ia.erroresDe('como', r), [], 'ya no hay «suman 21 de 30»');
  igual(ia.itemsDe(ia.repartoDe(r), r.forma), 30, '20 de selección múltiple + 1 emparejamiento de 10 parejas = 30 ítems');
  igual(ia.cuentaEnTexto(ia.repartoDe(r), r.forma), '21 preguntas · 30 ítems');
  igual(ia.cuentaEnTexto({ multichoice: 20 }), '20 preguntas', 'sin ítems aparte cuando coinciden');
  igual(ia.itemsDe({ cloze: 2 }, { cloze_espacios: 10 }), 20, 'cada espacio de un completar es un ítem');
  igual(ia.encargoDe(r).total, 21, 'el servidor recibe las preguntas (Moodle cuenta preguntas, no ítems)');
});
prueba('Cato: selección múltiple con una o varias respuestas correctas (pedido del docente)', () => {
  // La misma tabla que tests/test_asistente_ia.py (TABLA_VARIAS): el servidor y la pantalla cuentan igual.
  for (const [modo, cuantas, n, esperado] of [['unica', 0, 10, 0], ['varias', 0, 10, 10], ['mixta', 0, 10, 5], ['mixta', 0, 5, 2],
    ['mixta', 0, 1, 0], ['cuantas', 3, 10, 3], ['cuantas', 8, 5, 5], ['varias', 0, 0, 0]]) {
    igual(ia.mcConVarias({ mc_correctas: modo, mc_varias: cuantas }, n), esperado, `${modo} ${cuantas} de ${n}`);
  }
  const r0 = ia.respuestasIniciales();
  igual([r0.forma.mc_correctas, r0.forma.mc_varias], ['unica', 2], 'por defecto, una correcta en cada una');
  const r = { ...r0, tipos: 'personalizado', cantidades: { ...r0.cantidades, multichoice: 6, truefalse: 2 } };
  igual(ia.encargoDe(r).mc_correctas, { modo: 'unica', cuantas: 2 }, 'el servidor recibe el modo');
  igual(ia.encargoDe({ ...r, cantidades: { ...r0.cantidades, truefalse: 2 } }).mc_correctas, undefined, 'sin selección múltiple no va');
  igual(ia.formaEnTexto('multichoice', { mc_correctas: 'varias' }), '4 opciones, varias correctas');
  igual(ia.formaEnTexto('multichoice', { mc_correctas: 'mixta' }), '4 opciones, unas con una correcta y otras con varias');
  igual(ia.formaEnTexto('multichoice', { mc_correctas: 'cuantas', mc_varias: 9 }, 6), '4 opciones, 6 con varias correctas',
    'no pasa de las que hay');
  const c = { ...r, forma: { ...r.forma, mc_correctas: 'cuantas', mc_varias: 7 } };
  igual(ia.erroresDe('como', c)[0], { campo: 'ia-mc-varias', mensaje: 'De selección múltiple: entre 1 y 6 con varias correctas.' });
  igual(ia.erroresDe('como', { ...c, forma: { ...c.forma, mc_varias: 3 } }), [], '3 de 6: bien');
  igual(ia.erroresDe('como', { ...c, cantidades: { ...r0.cantidades, multichoice: 1 } })[0].mensaje,
    'Con una sola de selección múltiple, elige «Una» o «Varias».');
  igual(ia.erroresDe('como', { ...c, forma: { ...c.forma, mc_correctas: 'mixta' } }), [], 'el número solo importa con «Elijo cuántas»');
  // El panel «Cómo es cada pregunta» explica lo elegido con las cifras reales.
  igual(ia.notaCorrectas({ mc_correctas: 'unica' }, 20), 'Cada pregunta tiene una sola respuesta correcta.');
  igual(ia.notaCorrectas({ mc_correctas: 'mixta' }, 20).startsWith('Unas 10 de las 20 llevan varias correctas y las demás, una.'), true);
  igual(ia.notaCorrectas({ mc_correctas: 'mixta' }, 1), 'Con una sola pregunta de selección múltiple no hay mezcla: llevará una correcta.');
  igual(ia.notaCorrectas({ mc_correctas: 'varias' }, 6).includes('casillas'), true, 'con varias se dice cómo se marcan y que restan');
  igual(ia.notaCorrectas({ mc_correctas: 'cuantas' }, 6).startsWith('Las demás llevan una.'), true);
  igual(ia.textoCuantas(20), 'de las 20 llevan varias correctas', 'va junto al contador: «[2] de las 20 llevan varias correctas»');
  igual(Object.values(ia.FORMA).every(f => f.etiqueta), true, 'cada ajuste tiene su etiqueta escrita junto al contador');
  igual(ia.MC_CORRECTAS.length, 4, 'cuatro opciones a la vista (segmentos), no en un menú');
});
prueba('Cato: el panel plegado dice en una línea cómo es cada pregunta', () => {
  const r0 = ia.respuestasIniciales();
  const r = { ...r0, tipos: 'personalizado', cantidades: { ...r0.cantidades, multichoice: 4, matching: 1, cloze: 1 } };
  igual(ia.resumenDeForma(r), '4 opciones, una correcta · 5 parejas y 1 opción de más · 3 espacios');
  igual(ia.resumenDeForma({ ...r, cantidades: { ...r0.cantidades, essay: 2 } }), '', 'el desarrollo no tiene forma que elegir');
});
prueba('Cato: avisa antes de la propuesta si el material es corto', () => {
  const r0 = ia.respuestasIniciales();
  const r = { ...r0, tipos: 'solo_mc', cantidad: '20' };
  const de = palabras => [{ estado: 'listo', info: { palabras } }];
  igual(ia.materialCorto(r, de(800)), null, '40 palabras por pregunta: alcanza');
  igual(ia.materialCorto(r, de(410)), { palabras: 410, total: 20, caben: 10 });
  igual(ia.materialCorto(r, [...de(100), ...de(100)]).caben, 5, 'suma los archivos');
  igual(ia.materialCorto(r, [{ estado: 'listo', info: { palabras: 0, escaneado: true } }]), null, 'escaneado: no se sabe cuánto trae');
  igual(ia.materialCorto({ ...r, origen: 'tema' }, []), null, 'sin material no hay nada que medir');
  igual(ia.materialCorto({ ...r, origen: 'texto', texto: 'palabra '.repeat(40) }, []).caben, 1);
});
prueba('Cato: la forma de cada tipo en pocas palabras (con las opciones de más del emparejamiento)', () => {
  igual(ia.formaEnTexto('multichoice', { mc_opciones: 5 }), '5 opciones, una correcta');
  igual(ia.formaEnTexto('matching', {}), '5 parejas y 1 opción de más', 'por defecto, una opción de más (como el servidor)');
  igual(ia.formaEnTexto('matching', { matching_parejas: 6, matching_distractores: 2 }), '6 parejas y 2 opciones de más');
  igual(ia.formaEnTexto('matching', { matching_distractores: 0 }), '5 parejas, sin opciones de más');
  igual(ia.formaEnTexto('cloze', { cloze_espacios: 1 }), '1 espacio');
  igual(ia.formaEnTexto('essay', {}), '');
  const r = { ...ia.respuestasIniciales(), tipos: 'personalizado', cantidades: { ...ia.respuestasIniciales().cantidades, matching: 2 }, cantidad: '2' };
  igual(ia.formasQueAplican(r), ['matching_parejas', 'matching_distractores']);
  igual(ia.erroresDe('como', { ...r, forma: { ...r.forma, matching_distractores: 6 } })[0].mensaje, 'De emparejamiento: entre 0 y 5 opciones de más.');
  igual(ia.erroresDe('como', { ...r, forma: { ...r.forma, matching_distractores: 0 } }), [], 'ninguna opción de más vale');
  igual(ia.encargoDe({ ...r, forma: { ...r.forma, matching_distractores: 0 } }).detalles, { matching_parejas: 5, matching_distractores: 0 });
});
prueba('Cato: al agregar a una evaluación que ya tiene preguntas', () => {
  const previas = ia.contarPorTipo([{ type: 'multichoice' }, { type: 'multichoice' }, { type: 'truefalse' }, { type: 'description' }]);
  igual(previas, { multichoice: 2, truefalse: 1 }, 'cuenta las del editor por tipo (sin tipos que Cato no crea)');
  const r = ia.respuestasIniciales({ actividad: 'Quiz 3', previas: { multichoice: 12, truefalse: 3 } });
  igual([ia.esAgregar(r), r.evaluacion, r.tipos], [true, 'Quiz 3', 'complementar'], 'usa su tipo de actividad y «Lo que le falta»');
  igual(ia.opcionesDeTipos(r)[0][0], 'complementar');
  igual(ia.opcionesDeTipos(ia.respuestasIniciales()).some(o => o[0] === 'complementar'), false);
  // El mismo reparto del servidor (asistente_ia.reparto_complementario).
  igual(ia.repartoComplementario(8, { multichoice: 12, truefalse: 3 }), { truefalse: 1, matching: 2, cloze: 2, shortanswer: 2, essay: 1 });
  igual(ia.repartoComplementario(10, { multichoice: 20 }, { calculos: true }), { truefalse: 2, matching: 2, cloze: 2, shortanswer: 1, numerical: 2, essay: 1 });
  igual(ia.repartoComplementario(5, { essay: 1, multichoice: 4 }), { multichoice: 1, truefalse: 1, matching: 1, cloze: 1, shortanswer: 1 });
  igual(ia.repartoDe({ ...r, cantidad: '8' }), { truefalse: 1, matching: 2, cloze: 2, shortanswer: 2, essay: 1 });
  // La duración es de la evaluación entera: la sugerida descuenta lo que ya tiene.
  igual(ia.minutosPrevios(r), 20, '12 de selección múltiple y 3 de verdadero o falso: unos 20 minutos');
  igual(ia.sugeridaDe({ ...r, duracion: '45' }) < ia.sugerirCantidad(45), true, 'caben menos que en una evaluación vacía');
  const lleno = ia.respuestasIniciales({ previas: { multichoice: 40 } });
  igual(ia.sugeridaDe({ ...lleno, duracion: '45' }), 1, 'si ya no cabe nada, sugiere una (la propuesta avisa)');
  // El pedido lleva las previas; sin previas, nunca «complementar».
  const p = ia.encargoDe({ ...r, cantidad: '8' });
  igual([p.previas, p.tipos, p.evaluacion], [{ multichoice: 12, truefalse: 3 }, { modo: 'complementar' }, 'Quiz 3']);
  igual('previas' in ia.encargoDe(ia.respuestasIniciales()), false);
  igual(ia.encargoDe({ ...ia.respuestasIniciales(), tipos: 'complementar' }).tipos, { modo: 'mezcla' });
  // Cambiar de modo entre aperturas: la cantidad vuelve a la sugerida y los tipos a lo recomendado.
  const m = { ...ia.respuestasIniciales(), cantidad: '30' };
  igual([ia.adaptarAlModo(m, { previas: { essay: 2 }, actividad: '' }), m.cantidad, m.tipos, m.evaluacion], [true, null, 'complementar', 'Evaluación']);
  igual(ia.adaptarAlModo(m, { previas: { essay: 3 } }), false, 'mismo modo: no cambia nada más');
  igual([ia.adaptarAlModo(m, { previas: {} }), m.tipos, m.evaluacion], [true, 'mezcla', 'Parcial']);
  // La propuesta cuenta los minutos de toda la evaluación.
  const c = ia.cifrasDeLaPropuesta(Array(10).fill({ tipo: 'multichoice', nivel: 'aplicar' }), {}, { multichoice: 20 });
  igual([c.minutos, c.minutosTotal], [15, 45]);
});
prueba('Cato: las preguntas creadas van al final del editor, renumeradas y con su clave', () => {
  const actual = { questions: [{ num: 1, type: 'essay', data: {} }], answer_key: { 1: { type: 'essay', answer: '' } } };
  const nuevo = { questions: [{ num: 1, type: 'truefalse', data: {} }, { num: 2, type: 'shortanswer', data: {} }],
    answer_key: { 1: { type: 'truefalse', answer: 'Verdadero' }, 2: { type: 'shortanswer', answer: 'x' } } };
  const r = ia.anexar(actual, nuevo);
  igual([r.questions.map(q => q.num), r.nuevas, r.answer_key[2].answer], [[1, 2, 3], [2, 3], 'Verdadero']);
  igual(ia.anexar(null, { questions: nuevo.questions, answer_key: { '2': { answer: 'y' } } }).answer_key[2].answer, 'y', 'clave con números como texto (JSON)');
});
prueba('Cato: el archivo se describe en una línea', () => {
  igual(ia.textoDeArchivo({ paginas: 12, palabras: 4300 }), '12 páginas · 4 300 palabras');
});
prueba('Cato: el robot ayudante tiene su recorrido sobre su pantalla', () => {
  igual(contextoDeAyuda({ ventana: 'vista-ia', panel: 'editor' }), 'catedraIa');
  igual(TOURS.revision.pasos.some(p => p.el.includes('abrirCatedraIA')), true, 'el recorrido del editor muestra la tarjeta');
});
prueba('Cato: sus avisos salen como motivos de «Revisar» y se van al corregir la respuesta', () => {
  igual(proc.motivosDeRevision({ creada_ia: true, avisos_ia: ['Comprueba el cálculo y el resultado'] }, 'numerical'), ['Comprueba el cálculo y el resultado']);
  igual(proc.motivosDeRevision({ creada_ia: true, avisos_ia: ['x', 3, ''] }, 'essay'), ['x'], 'solo frases');
  igual(proc.motivosDeRevision({ origen_respuesta: 'docente', avisos_ia: ['x'] }, 'multichoice'), [], 'el docente la corrigió');
});

prueba('Ayuda de Cato: la revisión de la clave vale mientras la pregunta no cambie', () => {
  const q = { type: 'multichoice', data: { stem: '¿Cuál?', options: { A: 'Uno', B: 'Dos' }, feedback: 'x' } };
  const clave = { answer: 'Uno', correct_idx: [0] };
  const h = rev.huellaRevision(q, clave);
  igual(rev.huellaRevision({ ...q, data: { ...q.data, feedback: 'otra', images: [1] } }, clave), h, 'la retroalimentación y las imágenes no cuentan');
  igual(rev.huellaRevision({ ...q, data: { ...q.data, stem: '¿Cuál es?' } }, clave) !== h, true, 'cambiar el enunciado sí');
  igual(rev.huellaRevision(q, { answer: 'Dos', correct_idx: [1] }) !== h, true, 'cambiar la respuesta sí');
  igual(rev.huellaRevision({ ...q, data: { ...q.data, options: { A: 'Uno', B: 'Tres' } } }, clave) !== h, true, 'cambiar una opción sí');
  igual(rev.frasesVigentes({ huella: h, frases: ['a', '', 3, 'b'] }, h), ['a', 'b']);
  igual(rev.frasesVigentes({ huella: 'otra', frases: ['a'] }, h), [], 'de otra versión de la pregunta: nada');
  igual(rev.frasesVigentes(null, h), []);
  igual(proc.motivosDeRevision({ origen_respuesta: 'docente', revision_ia: { frases: ['Cato contestó «B. Dos»: revisa la clave'] } }, 'multichoice'),
    ['Cato contestó «B. Dos»: revisa la clave'], 'la revisión de Cato se ve aunque el docente ya corrigiera la respuesta');
  igual(proc.motivosDeRevision({ avisos_ia: ['x'], revision_ia: { frases: ['x', 'y'] } }, 'multichoice'), ['x', 'y'], 'sin repetir frases');
});

prueba('conversión: «Tiene palabras que no están así…» se va cuando el docente corrige ese punto', () => {
  const frase = (...p) => `Tiene palabras que no están así en tu documento (${p.map(w => `«${w}»`).join(', ')}): compárala con el original`;
  const vale = (avisos, antes, ahora) => proc.avisosVigentes(avisos, proc.textosDe(antes), proc.textosDe(ahora));
  const antes = { stem: '¿Qué imprime este código in Python?\nElige una.', options: { A: 'El número', B: 'Nada in particular' } };
  const con = (stem, options = antes.options) => ({ ...antes, stem, options });
  igual(vale([frase('in')], antes, antes), [frase('in')], 'sin cambios sigue');
  igual(vale([frase('in')], antes, con('¿Qué imprime este código en Python?\nElige una.')), [], 'la palabra se cambió');
  igual(vale([frase('in')], antes, con('¿Qué imprime este código in   Python?\nElige una sola opción.')), [frase('in')], 'cambiar otra parte del texto no lo quita');
  igual(vale([frase('in')], antes, con('¿Qué imprime este programa in un equipo?')), [], 'cambió lo que la rodea');
  igual(vale([frase('in')], antes, con(antes.stem, { A: 'El número', B: 'Nada en particular' })), [], 'también en una opción');
  igual(vale([frase('imprime', 'python')], antes, con('¿Qué imprime este código in Pascal?\nElige una.')), [frase('imprime')], 'solo quedan las que siguen igual');
  igual(vale(['Le falta una opción de tu documento: «in»', frase('in')], antes, con('Otro')), ['Le falta una opción de tu documento: «in»'], 'las demás frases no se tocan');
  igual(vale([frase('ambito')], { text: 'El Ámbito [A: local / global]' }, { text: 'El ámbito [A: local / global]' }), [frase('ambito')], 'tildes y mayúsculas no cuentan: así compara el servidor');
  igual(vale([frase('roma')], { col_a: { 1: 'Italia' }, col_b: { a: 'Roma' } }, { col_a: { 1: 'Italia' }, col_b: { a: 'París' } }), [], 'emparejamiento');
  igual(vale([frase('caso')], { stem: 'x', contexto: 'Lee el caso clínico' }, { stem: 'x', contexto: 'Lee el texto clínico' }), [], 'enunciado compartido');
  igual(vale([frase('nada_asi')], antes, antes), [frase('nada_asi')], 'si no se encuentra, se queda mientras el texto no cambie');
  igual(vale([frase('nada_asi')], antes, con('Otro')), []);
  igual(vale(undefined, antes, antes), []);
  igual(vale([3, null, frase('in')], undefined, antes), [frase('in')], 'sin el texto de antes no se puede saber: se queda');
});

prueba('Ayuda de Cato: el resumen de la revisión de la clave', () => {
  const r = rev.resumenDeRevision([{ estado: 'coincide' }, { estado: 'otra' }, { estado: 'defendible' }, { estado: 'sin_clave' }, { estado: 'raro' }]);
  igual([r.comprobadas, r.revisar, r.sin_clave], [3, 2, 1]);
  igual(rev.textoDeRevision(r, 2), 'Cato contestó 3 preguntas por su cuenta: 2 quedaron para revisar. 1 no tiene respuesta: usa «Sugerir respuesta». Las 2 de desarrollo las califica una persona: no se comprueban.');
  igual(rev.textoDeRevision(rev.resumenDeRevision([{ estado: 'coincide' }])), 'Cato contestó 1 pregunta por su cuenta y coincide.');
  igual(rev.textoDeRevision(rev.resumenDeRevision([{ estado: 'coincide' }, { estado: 'coincide' }, { estado: 'sin_comprobar' }])),
    'Cato contestó 2 preguntas por su cuenta y todas coinciden. 1 no se pudo comprobar: vuelve a intentarlo.');
});

prueba('Cato, al crear: qué respuestas comprobó', () => {
  const f = (total, confirmadas, sin_marcar = 0, cambiadas = 0) => rev.fraseDeComprobadas({ total, confirmadas, sin_marcar, cambiadas });
  igual(f(30, 29, 1), 'Resolvió otra vez las 30 aparte: 29 confirmadas y 1 sin marcar, para que decidas.');
  igual(f(30, 30, 0, 2), 'Resolvió otra vez las 30 aparte y confirmó todas las respuestas. Escribió de nuevo 2 que no pudo confirmar.');
  igual(f(12, 9, 1), 'Resolvió otra vez las 12 aparte: 9 confirmadas, 2 para revisar y 1 sin marcar, para que decidas.');
  igual(f(1, 1), 'La resolvió otra vez aparte y confirmó su respuesta.');
  igual(f(1, 0, 1), 'Resolvió otra vez la pregunta aparte: 1 sin marcar, para que decidas.');
  [undefined, null, {}, { total: 'x' }, { total: -1 }].forEach(x => igual(rev.fraseDeComprobadas(x), ''));
});

prueba('La revisión de la clave deja de valer si cambia una pareja o un espacio', () => {
  const par = (l) => rev.huellaRevision({ type: 'matching', data: { col_a: { 1: 'x' }, col_b: { a: 'y', b: 'z' } } }, { pairs: { 1: l } });
  const hueco = (i) => rev.huellaRevision({ type: 'cloze', data: { text: '[A: x / y]' } }, { huecos: [{ letra: 'A', options: ['x', 'y'], correct_idx: [i] }] });
  if (par('a') === par('b') || hueco(0) === hueco(1)) throw new Error('la huella no mira la respuesta');
});

prueba('Tiempo para contestar: las mismas cifras que Cato (y completar o emparejamiento según su tamaño)', () => {
  igual(rev.minutosDePregunta('multichoice'), 1.5);
  igual(rev.minutosDePregunta('essay'), 10);
  igual(rev.minutosDePregunta('cloze', { espacios: 5 }), 3.5);
  igual(rev.minutosDePregunta('matching', { parejas: 4 }), 2.5);
  igual(rev.minutosDePregunta('cloze'), 2, 'sin espacios contados: lo típico');
  const espacios = (t) => findClozeBrackets(t).length;
  const qs = [...Array(10)].map(() => ({ type: 'multichoice', data: {} }))
    .concat([{ type: 'essay', data: {} }, { type: 'cloze', data: { text: 'Es [A: x / y] y [B: z / w].' } },
      { type: 'matching', data: { col_a: { 1: 'a', 2: 'b', 3: '' } } }]);
  igual(rev.minutosDeEvaluacion(qs, espacios), 30, '15 + 10 + 1,7 + 1,5 = 28,2 → 30');
  igual(rev.minutosDeEvaluacion([{ type: 'truefalse', data: {} }]), 5, 'mínimo 5');
  igual(rev.minutosDeEvaluacion([]), 0);
  igual([rev.textoDeMinutos(45), rev.textoDeMinutos(60), rev.textoDeMinutos(75), rev.textoDeMinutos(120), rev.textoDeMinutos(0)],
    ['unos 45 minutos', 'una hora', '1 hora y 15 minutos', 'unas 2 horas', '']);
});

prueba('Exigencia: cuántas piden recordar, aplicar o analizar', () => {
  const r = rev.repartoDeNiveles({ 1: 'recordar', 2: 'aplicar', 3: 'analizar', 4: 'comprender', 5: 'inventado' }, [1, 2, 3, 4, 5, 6]);
  igual(r, { bajo: 2, medio: 1, alto: 1, sin: 2 });
  igual(rev.fraseDeExigencia(r), '50 % pide aplicar, analizar o evaluar (2 de 4)');
  igual(rev.fraseDeExigencia({ bajo: 0, medio: 0, alto: 0, sin: 3 }), '');
});

prueba('Más con Cato: lo que se pide de la otra pregunta y de dónde salió', () => {
  igual(rev.pedidoDeOtra([]), {});
  igual(rev.pedidoDeOtra([['recurso', 'tabla'], ['cambio', 'mas'], ['corta', 'si']], '  que use\n decimales '), { recurso: 'tabla', cambio: 'mas', corta: true, texto: 'que use decimales' });
  igual(rev.pedidoDeOtra(null, 'x'.repeat(500)).texto.length, 240);
  igual(ia.baseParaOtra({ origen: 'material', materiales: ['a'], total: 9, reglas: [1], materia: 'Redes' }), { origen: 'material', materiales: ['a'], materia: 'Redes' });
  igual(ia.baseParaOtra(null), {});
});

prueba('El formato que trae la propuesta vale tal cual; el de antes se lleva solo a lo que no lo trae', () => {
  const t = (x, m) => (m ? { x, m } : { x });
  const nuevo = [{ t: 'p', c: [t('usa '), t('print', ['codigo'])] }];
  const vieja = { stem: 'hola mundo', feedback: 'muy bien', rico: { stem: [{ t: 'p', c: [t('hola '), t('mundo', ['b'])] }], feedback: [{ t: 'p', c: [t('muy '), t('bien', ['b'])] }] } };
  let r = tr.formatoAlReescribir(vieja, { stem: 'usa print', feedback: 'muy bien', rico: { stem: nuevo } });
  igual(r.rico.stem, nuevo);
  igual(!!r.rico.feedback, true, 'la retroalimentación conserva la suya');
  igual(r.perdido, []);
  r = tr.formatoAlReescribir(vieja, { stem: 'otra cosa', feedback: 'muy bien' });
  igual(r.perdido.length, 1, 'sin formato nuevo, lo que se pierde se dice');
  igual(tr.formatoAlReescribir({ stem: 'a' }, { stem: 'b' }), { rico: null, perdido: [] });
});

prueba('Reescribir en otro tipo: la vista previa de la pregunta propuesta', () => {
  let v = rev.vistaDePregunta({ type: 'multichoice', data: { stem: '¿Cuál?', options: { A: 'Dos', B: 'Uno' } } }, { answer: 'Uno', correct_idx: [1] });
  igual(v.items, [{ etiqueta: 'A', texto: 'Dos', correcta: false }, { etiqueta: 'B', texto: 'Uno', correcta: true }]);
  v = rev.vistaDePregunta({ type: 'multichoice', data: { stem: '¿Cuál?', options: { A: 'Dos', B: 'Uno' } } }, { answer: 'Uno' });
  igual(v.items.map(i => i.correcta), [false, true], 'sin posiciones: por el texto');
  v = rev.vistaDePregunta({ type: 'matching', data: { stem: 'Relaciona', col_a: { 1: 'A1', 2: 'A2' }, col_b: { a: 'B1', b: 'B3', c: 'B2' } } },
    { pairs: { 1: 'a', 2: 'c' } });
  igual(v.items.map(i => i.texto), ['A1 → B1', 'A2 → B2', 'Opción de más: B3']);
  v = rev.vistaDePregunta({ type: 'cloze', data: { text: 'Es [A: y / x] y [B: z / w].' } },
    { huecos: [{ letra: 'A', options: ['y', 'x'], correct_idx: [1] }, { letra: 'B', options: ['z', 'w'], correct_idx: [1] }] });
  igual(v.enunciado, 'Es [A] y [B].');
  igual(v.items.filter(i => i.correcta).map(i => `${i.etiqueta}:${i.texto}`), ['A:x', 'B:w']);
  igual(rev.vistaDePregunta({ type: 'truefalse', data: { stem: 'Afirma' } }, { answer: 'Falso' }).respuesta, 'Falso');
  igual(rev.vistaDePregunta({ type: 'essay', data: { stem: 'Explica', info_calificador: 'Contenido: x' } }, {}).rubrica, 'Contenido: x');
});

// ── Cómo se muestra (solo en pruebas.html; en Node no hay lista y no hace nada) ──
const lista = document.getElementById('lista');
if (lista) {
  const resultados = ejecutarPruebas();
  let ok = 0, mal = 0;
  for (const { nombre, error } of resultados) {
    if (error === null) {
      ok++;
      lista.insertAdjacentHTML('beforeend', `<li>✅ ${nombre}</li>`);
    } else {
      mal++;
      lista.insertAdjacentHTML('beforeend', `<li class="mal">❌ ${nombre} — ${error}</li>`);
    }
  }
  const resumen = document.getElementById('resumen');
  resumen.textContent = mal === 0 ? `✅ ${ok} pruebas, todas pasan` : `❌ ${mal} fallan de ${ok + mal}`;
  resumen.className = mal === 0 ? 'ok' : 'fail';
  window.__resultado = { ok, mal };
}

prueba('código QR propio: capacidades, patrones fijos, formato y resultados fijados', () => {
  // Capacidad en bytes (modo byte, nivel L) según el estándar ISO/IEC 18004.
  igual([1, 2, 10, 40].map(capacidad), [17, 32, 271, 2953]);
  igual([versionPara(1), versionPara(17), versionPara(18), versionPara(271), versionPara(272), versionPara(2953), versionPara(2954)], [1, 1, 2, 10, 11, 40, 0]);
  const hash = (qr) => { let h = 0; for (const f of qr.modulos) for (const x of f) h = (Math.imul(h, 31) + (x ? 1 : 0)) >>> 0; return h; };
  const qr = codificar('HOLA');
  igual([qr.version, qr.tam, qr.modulos.length, qr.modulos.every(f => f.length === 21)], [1, 21, 21, true]);
  // Los tres buscadores (7×7 con anillo claro y centro 3×3), la línea de sincronía y el módulo oscuro fijo.
  const ring = (r0, c0) => { for (let r = 0; r < 7; r++) for (let c = 0; c < 7; c++) { const borde = r === 0 || r === 6 || c === 0 || c === 6, centro = r >= 2 && r <= 4 && c >= 2 && c <= 4; if (qr.modulos[r0 + r][c0 + c] !== (borde || centro)) return false; } return true; };
  igual([ring(0, 0), ring(0, 14), ring(14, 0)], [true, true, true]);
  igual([8, 10, 12].map(i => qr.modulos[6][i]).concat([9, 11].map(i => qr.modulos[6][i])), [true, true, true, false, false]);
  igual(qr.modulos[13][8], true);
  // El formato (nivel L + máscara) está dos veces en la matriz y es una de las ocho palabras válidas.
  const t = qr.tam, m = qr.modulos;
  let a = 0, b = 0;
  for (let i = 0; i < 15; i++) {
    a |= (i < 6 ? m[i][8] : i < 8 ? m[i + 1][8] : m[t - 15 + i][8] ? 1 : 0) << i;
    b |= (i < 8 ? m[8][t - 1 - i] : i < 9 ? m[8][7] : m[8][14 - i] ? 1 : 0) << i;
  }
  const PALABRAS_L = [0x77c4, 0x72f3, 0x7daa, 0x789d, 0x662f, 0x6318, 0x6c41, 0x6976];
  igual([a === b, PALABRAS_L.includes(a)], [true, true]);
  // Resultados fijados (cada uno se leyó con el lector de códigos del navegador antes de fijarlos).
  igual([codificar('HOLA'), codificar('https://catedra-edu.vercel.app/corregir/#d=bdG9DoIwFAXg'), codificar('ñandú €'), codificar('x'.repeat(271)), codificar('x'.repeat(272))]
    .map(q => [q.version, q.tam, hash(q)]), [[1, 21, 2442087664], [4, 33, 657489575], [1, 21, 1414662604], [10, 57, 1056785852], [11, 61, 1555287098]]);
  igual(codificar('x'.repeat(2954)).error !== undefined, true);
  // Los acentos y el euro ocupan más de un byte: «ñandú €» son 11 (ñ y ú, 2 cada una; €, 3).
  igual(new TextEncoder().encode('ñandú €').length, 11);
  const svg = aSvg(qr);
  igual([svg.startsWith('<svg'), svg.includes('viewBox="0 0 116 116"'), svg.includes('fill="#fff"'), svg.includes('aria-hidden="true"')], [true, true, true, true]);
});
prueba('vista previa: el número de página se escribe, se acota y no se pisa mientras se escribe', () => {
  const control = () => ({ value: '', textContent: '', disabled: false, hace: {}, select() {}, addEventListener(t, f) { this.hace[t] = f; } });
  const anterior = control(), siguiente = control(), numero = control(), total = control(), pedidas = [];
  const paginador = crearPaginador({ anterior, siguiente, numero, total, ir: p => pedidas.push(p) });
  paginador.poner(1, 8);
  igual([numero.value, total.textContent, anterior.disabled, siguiente.disabled], ['1', '8', true, false]);
  for (const texto of ['5', '99', '0', 'abc', '', '1']) { numero.value = texto; numero.hace.change(); }
  igual([pedidas, numero.value], [[5, 8, 1], '1']);             // lo que no es un número o ya se ve no pide nada
  siguiente.hace.click(); siguiente.hace.click(); siguiente.hace.click();
  igual([pedidas.slice(-3), numero.value], [[2, 3, 4], '4']);   // sin esperar a la imagen
  Object.defineProperty(globalThis.document, 'activeElement', { value: numero, configurable: true });
  try {
    numero.value = '7'; paginador.poner(4, 8);
    igual(numero.value, '7');
  } finally {
    delete globalThis.document.activeElement;        // vuelve el del navegador (o ninguno, en Node)
  }
});
prueba('exportar: «¿Cómo contestan?» es una pregunta con tres respuestas y guarda lo de siempre', () => {
  igual([comoContestan('examen_y_clave', false), comoContestan('folleto_hoja_clave', false), comoContestan('folleto_hoja_clave', true)], ['misma', 'aparte', 'celular']);
  igual([comoContestan('examen_y_clave', true), comoContestan('solo_clave', false), comoContestan(undefined, undefined)], ['misma', 'misma', 'misma']);
  igual(['misma', 'aparte', 'celular'].map(c => Object.values(segunContestan(c))),
    [['examen_y_clave', false], ['folleto_hoja_clave', false], ['folleto_hoja_clave', true]]);
  igual(['misma', 'aparte', 'celular'].map(c => { const r = segunContestan(c); return comoContestan(r.contenido, r.hoja_corregible); }), ['misma', 'aparte', 'celular']);
});

prueba('exportar: el pie plegado dice qué lleva y dónde va', () => {
  igual(resumenDePie([], true, 'derecha'), 'Número de página · derecha');
  igual(resumenDePie(['fecha', 'materia'], false, 'centro'), 'Materia, Fecha · centro');
  igual(resumenDePie([], false, 'izquierda'), 'Sin pie');
});

prueba('puntos enteros: la primera línea compara el papel con Moodle sin alarmar', () => {
  const base = { total: 100, totalEditor: 100, diferencias: [], ceros: 0, uniforme: true };
  igual(notasDePuntos(base).map(n => n.texto), ['Cada pregunta vale lo mismo que en Moodle: 100 puntos en total.']);
  const difiere = { ...base, diferencias: [{ num: 1, moodle: 10.5, pdf: 10 }] };
  igual(notasDePuntos(difiere)[0].texto, 'En el papel, la pregunta 1 vale 10; en Moodle, 10,5. El total no cambia: 100 puntos.');
  igual(notasDePuntos({ ...difiere, total: 105 })[0].texto, 'En el papel, la pregunta 1 vale 10; en Moodle, 10,5. El papel suma 105 puntos y Moodle 100.');
  igual(notasDePuntos({ ...difiere, ceros: 2 }, 1).map(n => n.clase), ['pts-principal', '', 'pts-alerta']);
});

prueba('corregir con el celular: lo que dice la ventana sobre lo que califica la cámara', () => {
  igual(resumenDeEnlace(null), '');
  igual(resumenDeEnlace({ versiones: [] }), '');
  igual(resumenDeEnlace({ versiones: [{ etiqueta: '', filas: 14, puntos: 55, a_mano: 15, hojas: 1 }] }), 'La cámara califica 14 respuestas (55 pts) y tú anotas 15 pts de lo escrito a mano.');
  igual(resumenDeEnlace({ versiones: [{ etiqueta: 'A', filas: 1, puntos: 2.5, a_mano: 0, hojas: 2 }, { etiqueta: 'B', filas: 1, puntos: 2.5, a_mano: 0, hojas: 2 }] }),
    'La cámara califica 1 respuesta (2,5 pts), en 2 hojas por estudiante. Hay 2 versiones (A, B): el teléfono reconoce cuál es cada hoja.');
});

// ── Versiones recordadas (3.26) ────────────────────────────────────────────
function examenDeCinco() {
  return Array.from({ length: 6 }, (_, i) => ({ num: i + 1, type: i < 4 ? 'multichoice' : 'truefalse', data: { stem: `Pregunta ${i + 1}`, options: i < 4 ? { A: 'uno', B: 'dos' } : {} } }));
}
prueba('versiones guardadas: ida y vuelta, y la huella ignora la clave y los puntos pero no el texto', () => {
  const qs = examenDeCinco();
  const plan = planInicial(qs);
  const versiones = sortear(qs, plan, 12345);
  versiones[0].puntos[versiones[0].nums[0]] = 7.5;
  const guardado = JSON.parse(JSON.stringify(paraGuardarVersiones({ plan, versiones, actual: 1, activa: true, barajar: false, objetivo: 100, reparto: 'equal', desfasado: true })));
  const leido = leerVersionesGuardadas(guardado, qs);
  igual(leido.versiones, versiones);
  igual([leido.actual, leido.activa, leido.barajar, leido.objetivo, leido.reparto, leido.desfasado], [1, true, false, 100, 'equal', true]);
  igual([leido.plan.versiones, leido.plan.modo, leido.plan.sinRepetir], [2, 'aleatorio', true]);
  const h = huellaDeExamen(qs);
  igual(huellaDeExamen(qs.map(q => ({ ...q, points: 9, answer: 'X' }))), h, 'los puntos y la clave no cambian la huella');
  const otro = qs.map(q => q.num === 3 ? { ...q, data: { ...q.data, stem: 'Otra cosa' } } : q);
  igual(huellaDeExamen(otro) !== h, true, 'cambiar un enunciado sí la cambia');
  igual(huellaDeExamen(qs.slice(0, 5)) !== h, true, 'quitar una pregunta también');
});
prueba('versiones guardadas: lo dañado o editado a mano se descarta entero', () => {
  const qs = examenDeCinco();
  const bueno = JSON.parse(JSON.stringify(paraGuardarVersiones({ plan: planInicial(qs), versiones: sortear(qs, planInicial(qs), 7), actual: 0, activa: true, barajar: true, objetivo: 50, reparto: 'byType', desfasado: false })));
  igual(leerVersionesGuardadas(bueno, qs) !== null, true);
  const malos = [
    null, 'texto', [], {}, { ...bueno, versiones: [] }, { ...bueno, plan: null }, { ...bueno, plan: { ...bueno.plan, modo: 'otro' } },
    { ...bueno, versiones: Array.from({ length: MAX_VERSIONES + 1 }, () => bueno.versiones[0]) },
    { ...bueno, versiones: [{ ...bueno.versiones[0], etiqueta: 'Z' }, bueno.versiones[1]] },
    { ...bueno, versiones: [{ ...bueno.versiones[0], nums: [1, 1] }, bueno.versiones[1]] },
    { ...bueno, versiones: [{ ...bueno.versiones[0], nums: [1, 99] }, bueno.versiones[1]] },
    { ...bueno, versiones: [{ ...bueno.versiones[0], nums: [] }, bueno.versiones[1]] },
    { ...bueno, versiones: [{ ...bueno.versiones[0], semilla: 'x' }, bueno.versiones[1]] },
    { ...bueno, versiones: [{ ...bueno.versiones[0], puntos: { 1: 'mucho' } }, bueno.versiones[1]] },
    { ...bueno, versiones: [{ ...bueno.versiones[0], puntos: { 999: 3 } }, bueno.versiones[1]] },
    { ...bueno, versiones: [{ ...bueno.versiones[0], nums: '1,2' }, bueno.versiones[1]] },
  ];
  for (const m of malos) igual(leerVersionesGuardadas(m, qs), null, JSON.stringify(m).slice(0, 80));
  const raro = leerVersionesGuardadas({ ...bueno, actual: 99, objetivo: -5, reparto: 'x', barajar: 'sí', plan: { ...bueno.plan, total: 'abc', cuotas: { multichoice: 2, inventado: 3, truefalse: -1 } } }, qs);
  igual([raro.actual, raro.objetivo, raro.reparto, raro.barajar, raro.plan.total], [0, null, 'byType', true, bueno.versiones[0].nums.length]);
  igual(raro.plan.cuotas, { multichoice: 2 });
});
prueba('versiones guardadas: el almacén se queda con las más recientes y aguanta texto roto', () => {
  igual(leerAlmacen('no es json'), {});
  igual(leerAlmacen('[1,2]'), {});
  igual(leerAlmacen(null), {});
  let a = {};
  for (let i = 0; i < MAX_GUARDADOS + 3; i++) a = conGuardado(a, `h${i}`, { activa: true }, 1000 + i);
  igual(Object.keys(a).length, MAX_GUARDADOS);
  igual('h0' in a, false);
  igual(`h${MAX_GUARDADOS + 2}` in a, true);
  igual('h5' in conGuardado(a, 'h5', null, 5000), false, 'null quita la de esa evaluación');
  igual(CLAVE_VERSIONES, 'conversor.versiones.v1');
});

// ── Cato lee también las imágenes (3.26) ───────────────────────────────────
prueba('Cato: la casilla de imágenes sale de lo que trae el material y viaja solo si se marcó', () => {
  const listo = (figuras, total) => ({ estado: 'listo', info: { figuras, figuras_total: total } });
  igual(ia.imagenesDelMaterial([]).n, 0);
  igual(ia.imagenesDelMaterial([listo(0, 0)]).texto, '', 'sin imágenes no hay casilla');
  igual(ia.imagenesDelMaterial([listo(0, 4)]).n, 0, 'imágenes que no se pueden leer no ofrecen la casilla');
  igual(ia.imagenesDelMaterial([{ estado: 'subiendo', info: null }, { estado: 'error', info: { figuras: 3 } }]).n, 0, 'solo cuentan los archivos ya leídos');
  const dos = ia.imagenesDelMaterial([listo(5, 5), listo(7, 9)]);
  igual([dos.n, dos.total], [12, 14]);
  igual(dos.texto.includes('14 imágenes') && dos.texto.includes('leo las primeras 12'), true, dos.texto);
  const tope = ia.imagenesDelMaterial([listo(20, 20), listo(20, 20)]);
  igual([tope.n, tope.total], [ia.MAX_IMAGENES, 40], 'el servidor lee 20 como mucho entre todos');
  igual(ia.imagenesDelMaterial([listo(1, 1)]).texto.startsWith('Tu material trae 1 imagen '), true, 'singular');
  igual(ia.imagenesDelMaterial([listo(3, 3)]).texto.includes('Google'), true, 'se dice que van a Google');
  const r = ia.respuestasIniciales();
  igual(ia.encargoDe(r).leer_imagenes, undefined, 'por defecto no se piden');
  igual(ia.encargoDe({ ...r, leerImagenes: true }).leer_imagenes, true);
  igual(ia.encargoDe({ ...r, leerImagenes: true, origen: 'tema' }).leer_imagenes, undefined, 'sin material no aplica');
  igual(ia.encargoDe({ ...r, leerImagenes: 'sí' }).leer_imagenes, undefined, 'solo un verdadero de verdad');
});

// ── Un aviso que sale o se va no mueve lo que se está tocando (3.31) ───────
prueba('editor: lo que está bajo el puntero no se mueve cuando aparece o se va un aviso', () => {
  const el = (dentroDe, top = 0) => ({ isConnected: true, top, getBoundingClientRect() { return { top: this.top }; },
    closest: sel => (sel.split(', ').some(x => dentroDe.includes(x)) ? {} : null), matches: sel => dentroDe[0] === sel });
  const boton = el(['button', '.editor-card'], 500), campo = el(['textarea', '.editor-card'], 300);
  igual(loQueNoSeMueve(boton, campo) === boton, true, 'manda lo que hay bajo el puntero');
  igual(loQueNoSeMueve(null, campo) === campo, true, 'sin puntero, el campo en uso');
  igual(loQueNoSeMueve(el(['.review-rail']), campo) === campo, true, 'el puntero fuera de las preguntas no cuenta');
  igual(loQueNoSeMueve(el(['span', '.card-issues', '.editor-card']), campo) === campo, true, 'el propio aviso no sirve: es lo que cambia');
  igual(loQueNoSeMueve(el(['.editor-card']), null), null, 'la tarjeta entera tampoco: su borde de arriba no se mueve');
  igual(loQueNoSeMueve(null, null), null);
  const pasos = [];
  igual(sinMover(boton, () => { boton.top -= 28; }, d => pasos.push(d)), -28, 'se va el aviso: la página se desplaza lo mismo');
  igual(sinMover(boton, () => { boton.top += 28; }, d => pasos.push(d)), 28, 'aparece: igual, al revés');
  igual(sinMover(boton, () => {}, d => pasos.push(d)), 0, 'si nada se movió, no se toca');
  igual(sinMover(boton, () => { boton.isConnected = false; boton.top = 0; }, d => pasos.push(d)), 0, 'un elemento que ya no está no guía a nadie');
  let hecho = false;
  igual(sinMover(null, () => { hecho = true; }, d => pasos.push(d)), 0);
  igual([hecho, pasos], [true, [-28, 28]], 'sin guía, el cambio se hace igual');
});

prueba('editor: la revisión espera a que se suelte el botón del ratón, pero no para siempre', () => {
  igual(hayQueEsperar(null, 0), false);
  igual(hayQueEsperar({ presionado: true, cuando: 0 }, 0), true);
  igual(hayQueEsperar({ presionado: true, cuando: 0 }, 8), false, 'hay un tope');
  igual(hayQueEsperar({ presionado: false, cuando: 1000 }, 0, { ahora: 1100 }), false, 'con margen para desplazar no hace falta esperar');
  igual(hayQueEsperar({ presionado: false, cuando: 1000 }, 0, { sinMargen: true, ahora: 1100 }), true, 'arriba del todo, espera a que el puntero se detenga');
  igual(hayQueEsperar({ presionado: false, cuando: 1000 }, 0, { sinMargen: true, ahora: 1500 }), false);
});

// ── Ordenar (3.35) ─────────────────────────────────────────────────────────
const _MITOSIS = { a: 'Telofase', b: 'Profase', c: 'Anafase', d: 'Metafase' };
const _ORDEN = { answer: 'b; d; c; a', orden: ['b', 'd', 'c', 'a'] };

prueba('ordenar: la tarjeta muestra los elementos en su orden y los devuelve con sus letras', () => {
  const { filas, fijado } = ord.filasDe(_MITOSIS, _ORDEN);
  igual([filas.map(f => f.texto), fijado], [['Profase', 'Metafase', 'Anafase', 'Telofase'], true]);
  igual(ord.datosDeFilas(filas, fijado), { items: _MITOSIS, clave: _ORDEN }, 'ida y vuelta');
  igual(ord.filasDe(_MITOSIS, { answer: 'b; d; c; a' }).fijado, true, 'de un historial sin la lista, se lee la escrita');
  // Al quitar uno, las letras vuelven a ir seguidas y el orden no cambia.
  igual(ord.datosDeFilas(filas.filter(f => f.letra !== 'b'), true),
    { items: { a: 'Telofase', b: 'Anafase', c: 'Metafase' }, clave: { answer: 'c; b; a', orden: ['c', 'b', 'a'] } });
});

prueba('ordenar: sin orden en el documento no se da ninguno por bueno', () => {
  for (const clave of [undefined, {}, { answer: '' }, { answer: 'SIN_RESPUESTA' }, { orden: ['a', 'b'] }, { orden: ['a', 'a', 'b', 'c'] }, { orden: ['a', 'b', 'c', 'z'] }]) {
    const { filas, fijado } = ord.filasDe(_MITOSIS, clave);
    igual([filas.map(f => f.letra).join(''), fijado], ['abcd', false], JSON.stringify(clave));
    igual(ord.datosDeFilas(filas, fijado).clave, { answer: '' });
  }
  const q = { num: 1, type: 'ordering', data: { stem: 'Ordena', items: _MITOSIS } };
  igual(questionIssues(q, { answer: '' }), ['Falta confirmar el orden correcto']);
  igual(faltaRespuesta(['Falta confirmar el orden correcto']), true);
  igual(questionIssues(q, _ORDEN), []);
});

prueba('ordenar: elementos que faltan, vacíos o repetidos', () => {
  const con = items => questionIssues({ num: 1, type: 'ordering', data: { stem: 'Ordena', items } }, { orden: Object.keys(items) });
  igual(con({ a: 'Uno', b: '' }), ['Faltan elementos (mínimo 2)']);
  igual(con({ a: 'Uno', b: 'Dos', c: ' ' }), ['Hay un elemento vacío']);
  igual(con({ a: 'Hervir el agua', b: 'Servir', c: 'hervir  el agua' }), ['El elemento «hervir  el agua» está dos veces: cambia uno']);
  igual(con({ a: 'x²', b: 'x2' }), [], 'distintos aunque se parezcan');
});

prueba('ordenar: una pregunta nueva ya trae su orden (el que se escribe) y queda incompleta hasta llenarla', () => {
  const { pregunta, clave } = preguntaEnBlanco('ordering', 4);
  igual([pregunta.data.items, clave], [{ a: '', b: '', c: '' }, { type: 'ordering', answer: 'a; b; c', orden: ['a', 'b', 'c'] }]);
  igual(questionIssues(pregunta, clave), ['Falta el enunciado', 'Faltan elementos (mínimo 2)']);
});

prueba('ordenar: pegar una lista reparte un elemento por renglón, sin su número o viñeta', () => {
  igual(ord.renglonesPegados('Profase\r\n\r\n  Metafase '), ['Profase', 'Metafase']);
  igual(ord.renglonesPegados('1. Profase\n2) Metafase'), ['Profase', 'Metafase']);
  igual(ord.renglonesPegados('a) Uno\nb) Dos'), ['Uno', 'Dos']);
  igual(ord.renglonesPegados('• Uno\n- Dos'), ['Uno', 'Dos']);
  igual(ord.renglonesPegados('1810 Primera junta\n1821 Independencia'), ['1810 Primera junta', '1821 Independencia'], 'un año no es un número de lista');
  igual(ord.renglonesPegados('A. Einstein\nIsaac Newton'), ['A. Einstein', 'Isaac Newton'], 'solo si lo llevan todos');
  igual([ord.renglonesPegados('Una sola línea'), ord.renglonesPegados(''), ord.renglonesPegados(null)], [null, null, null]);
});

prueba('ordenar: dónde cae lo que se arrastra', () => {
  igual([-50, 10, 45, 80, 999].map(y => ord.destinoDe([20, 60, 100], y)), [0, 0, 1, 2, 3]);
});

prueba('ordenar: la propuesta de la IA, los avisos y el tiempo', () => {
  const q = { num: 1, type: 'ordering', data: { stem: 'Ordena', items: _MITOSIS } };
  igual(describirSugerencia('ordering', { orden: _ORDEN.orden }, q), 'Profase → Metafase → Anafase → Telofase');
  igual(casoDePropuesta('ordering', { orden: null }, { orden: _ORDEN.orden }, q), 'vacia');
  igual(casoDePropuesta('ordering', { orden: _ORDEN.orden }, { orden: _ORDEN.orden }, q), 'igual');
  igual(casoDePropuesta('ordering', { orden: ['a', 'b', 'c', 'd'] }, { orden: _ORDEN.orden }, q), 'distinta');
  igual(rev.minutosDeEvaluacion([q, q]), 5);
  igual(rev.minutosDePregunta('ordering', rev.tamanoDe(q)), 2.1);
  igual(rev.vistaDePregunta(q, _ORDEN).items.map(x => `${x.etiqueta} ${x.texto}`), ['1 Profase', '2 Metafase', '3 Anafase', '4 Telofase']);
  const avisos = items => detectarProblemas([{ num: 1, type: 'ordering', data: { stem: 'Ordena', items } }], {})[0];
  igual(avisos(_MITOSIS), []);
  igual(avisos({ a: 'Uno', b: 'Dos' }), ['Con dos elementos, la mitad acierta sin saber: agrega otro']);
  igual(avisos({ a: 'Se seca', b: 'Primero, se lava', c: 'Se guarda' }), ['Un elemento empieza con «Primero»: delata su lugar']);
  igual(avisos({ a: 'Primero de Mayo', b: 'Navidad', c: 'Año Nuevo' }), []);
});

prueba('ordenar: mover un elemento cambia la respuesta; corregir su texto no', () => {
  igual(proc.firmaRespuesta('ordering', { orden: ['b', 'a'] }) === proc.firmaRespuesta('ordering', { orden: ['a', 'b'] }), false);
  igual(proc.firmaRespuesta('ordering', { orden: null }) === proc.firmaRespuesta('ordering', { orden: ['a', 'b'] }), false, 'confirmar el orden también');
});
