/**
 * avance-logica.js — la lógica pura de TODAS las pantallas de carga (convertir, generar, Cato).
 *
 * Pedido del usuario (4-dic-2026): la barra de Cato llegaba al final y seguía cargando, sin forma de saber si se
 * había colgado; la de convertir sí tenía cronómetro y tiempo estimado. Ahora todas siguen las mismas reglas:
 *   - la barra NUNCA llega al final antes de terminar: cada etapa ocupa un tramo y, sin datos reales, se acerca a su
 *     borde cada vez más despacio (nunca lo toca), así que siempre se mueve un poco;
 *   - el reloj dice lo transcurrido y lo que falta según lo que tardó ESTE equipo las veces anteriores;
 *   - si se pasa de lo previsto, lo dice («Tarda más de lo habitual…») en vez de quedarse en «~0:01»;
 *   - si tarda muchísimo, sugiere cancelar y volver a intentarlo.
 * Sin DOM: lo prueban pruebas.js (navegador) y tests/test_frontend.mjs (Node).
 */

/** «1:05» a partir de segundos. */
export function mmss(segundos) {
  const s = Math.max(0, Math.round(Number(segundos) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/**
 * Posición de la barra (0-100) dentro del tramo [desde, hasta] tras `t` segundos de una etapa que se espera dure
 * `previsto`. Curva que frena: en `previsto` va por el 80 % del tramo y nunca llega a `hasta`.
 */
export function avanceEnTramo(desde, hasta, t, previsto) {
  const p = Math.max(Number(previsto) || 0, 0.5);
  const x = Math.max(Number(t) || 0, 0);
  // Sin pasar del 99 % del tramo: con tiempos enormes la exponencial daría exactamente el borde.
  return desde + (hasta - desde) * Math.min(1 - Math.exp(-1.6 * x / p), 0.99);
}

/** La barra nunca retrocede ni pasa del 99 % mientras se trabaja. */
export function siguientePosicion(actual, propuesta) {
  return Math.min(Math.max(Number(actual) || 0, Number(propuesta) || 0), 99);
}

/**
 * Cómo se reparte `pos` (0-100) entre las etapas (`hasta`: dónde acaba cada una). Devuelve la etapa en curso y cuánto
 * va llena cada una (0 a 1). Con `indice` manda quien trabaja; sin él, se deduce de la posición. La etapa en curso
 * nunca se ve llena: eso solo pasa cuando empieza la siguiente o cuando todo termina.
 */
export function repartoDeEtapas(etapas, pos, indice = null) {
  const p = Math.min(Math.max(Number(pos) || 0, 0), 100);
  const ultima = etapas.length - 1;
  let actual = etapas.findIndex(e => p < e.hasta);
  if (actual < 0) actual = ultima;
  if (Number.isInteger(indice)) actual = Math.min(Math.max(indice, 0), ultima);
  const llenos = etapas.map((e, i) => {
    if (i !== actual) return i < actual ? 1 : 0;
    const desde = i ? etapas[i - 1].hasta : 0;
    return Math.min(Math.max((p - desde) / (e.hasta - desde), 0), 0.985);
  });
  return { actual, llenos };
}

// Las etapas REALES de cada espera: ninguna muestra pasos que no tenga. `hasta` es dónde acaba cada una y `peso`,
// cuánto ancho ocupa (los pasos muy cortos llevan algo más del que les toca, para que se lean).
export const ETAPAS = {
  convertir: [
    { nombre: 'Leer', icono: 'file-text', hasta: 8, peso: 1 },
    { nombre: 'Ordenar', icono: 'list-checks', hasta: 94, peso: 3.4 },
    { nombre: 'Revisar', icono: 'search-check', hasta: 100, peso: 1 },
  ],
  generar: [{ nombre: 'Generar', icono: 'file-code', hasta: 100, peso: 1 }],
  temas: [{ nombre: 'Leer', icono: 'file-text', hasta: 100, peso: 1 }],
  propuesta: [{ nombre: 'Proponer', icono: 'lightbulb', hasta: 100, peso: 1 }],
  crear: [
    { nombre: 'Escribir', icono: 'pen-line', hasta: 60, peso: 3 },
    { nombre: 'Revisar', icono: 'search-check', hasta: 100, peso: 2 },
  ],
  subir: [
    { nombre: 'Subir', icono: 'upload', hasta: 75, peso: 3 },
    { nombre: 'Revisar', icono: 'search-check', hasta: 100, peso: 1 },
  ],
};

// Pasado este margen sobre lo previsto ya no se muestra un restante: se dice que tarda más de lo habitual.
const HOLGURA = s => Math.max(2, s * 0.08);

/**
 * Lo que dice el reloj. Devuelve { transcurrido, restante, tarde, muyTarde, texto }:
 *   - a tiempo: restante «~0:42» y texto «~0:42 restante estimado»;
 *   - pasado lo previsto: tarde, texto «Tarda más de lo habitual, pero sigue trabajando»;
 *   - muy pasado (3 veces lo previsto y más de 2 minutos): muyTarde, sugiere cancelar.
 */
export function reloj(transcurrido, previsto) {
  const t = Math.max(Number(transcurrido) || 0, 0);
  const p = Math.max(Number(previsto) || 0, 1);
  const falta = p - t;
  const muyTarde = t > Math.max(p * 3, 120);
  const tarde = muyTarde || falta < -HOLGURA(p);
  let texto;
  if (muyTarde) texto = 'Está tardando mucho. Si no avanza, cancela y vuelve a intentarlo';
  else if (tarde) texto = 'Tarda más de lo habitual, pero sigue trabajando';
  else texto = `~${mmss(Math.max(falta, 1))} restante estimado`;
  return { transcurrido: mmss(t), restante: tarde ? '' : `~${mmss(Math.max(falta, 1))}`, tarde, muyTarde, texto };
}

// ── Lo que tarda cada cosa en este equipo (para estimar la próxima vez) ──

export const RECIENTES = 5;

/** Promedio de los números válidos (entre `min` y `max`); `porDefecto` si no hay ninguno. */
export function promedio(lista, porDefecto, min = 0.02, max = 3600) {
  const buenos = (Array.isArray(lista) ? lista : []).filter(v => typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max);
  return buenos.length ? buenos.reduce((a, b) => a + b, 0) / buenos.length : porDefecto;
}

/** La lista con `valor` al final, sin datos dañados y con las `RECIENTES` últimas como mucho. */
export function conMedida(lista, valor, min = 0.02, max = 3600) {
  const buenos = (Array.isArray(lista) ? lista : []).filter(v => typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max);
  if (typeof valor === 'number' && Number.isFinite(valor) && valor >= min && valor <= max) buenos.push(valor);
  return buenos.slice(-RECIENTES);
}

// Cato: medido con Gemini real (23-dic-2026, los 12 casos de tests/cato_casos.py), de 14 a 44 s entre los tres pasos. El
// reparto entre leer los temas, proponer y crear es una estimación: se corrige sola con lo que tarde en cada equipo.
export const CATO_PREDETERMINADO = { temas: 5, propuesta: 8, base: 5, porPregunta: 1.6 };

/** Segundos previstos para crear `n` preguntas con Cato, según las medidas guardadas. */
export function previstoCrear(medidas, n) {
  const porPregunta = promedio(medidas && medidas.porPregunta, CATO_PREDETERMINADO.porPregunta, 0.2, 60);
  return CATO_PREDETERMINADO.base + porPregunta * Math.max(Number(n) || 0, 1);
}

/** Segundos previstos para una espera corta de Cato: `que` es 'temas' o 'propuesta'. */
export function previstoCorto(medidas, que) {
  return promedio(medidas && medidas[que], CATO_PREDETERMINADO[que] || 6, 1, 600);
}

/** Las medidas con una corrida nueva: `que` es 'temas' o 'propuesta' (segundos), o 'crear' (segundos y preguntas). */
export function registrarMedida(medidas, que, segundos, n = 0) {
  const m = medidas && typeof medidas === 'object' && !Array.isArray(medidas) ? { ...medidas } : {};
  if (que === 'temas' || que === 'propuesta') m[que] = conMedida(m[que], segundos, 1, 600);
  else if (que === 'crear' && n > 0) m.porPregunta = conMedida(m.porPregunta, (segundos - CATO_PREDETERMINADO.base) / n, 0.2, 60);
  return m;
}

/**
 * Cato al crear: escribir ocupa la barra hasta el 60 % (según las preguntas que llegan) y la revisión (comprobar,
 * equilibrar, tildes, subir el nivel) el resto, hasta el 97 %. Medido: escribir es algo más de la mitad del tiempo.
 */
export const TRAMOS_CREAR = { escribir: [3, 60], revisar: [60, 97], parteEscribir: 0.55 };
