// omr.js — lee una foto de la hoja de respuestas corregible. Sin dependencias y sin red: todo ocurre en el aparato.
//
//   1. pasa la imagen a grises y busca los cuadrados negros (las marcas de las cuatro esquinas);
//   2. con ellas calcula cómo se ve la hoja en la foto (homografía) y lee la tira de código (evaluación, versión, hoja);
//   3. mide cuánta tinta hay dentro de cada burbuja, comparada con el papel y el negro de la propia foto.
//
// Trabaja con {data: Uint8Array de grises, w, h}; `desdeRGBA` convierte lo que da un canvas o el video.

import {
  CELDA, CELDAS, MARCA, MARCA_LATERAL, PAPELES_MM, TIRA_Y, centroDeBurbuja, centrosDeMarcas, centrosLaterales, leerCodigo, tiraX0,
} from './disposicion.js';

export const AJUSTES = {
  anchoMaximo: 1000,          // la búsqueda de marcas se hace con la imagen reducida a este ancho
  ventanaUmbral: 12,          // la ventana del umbral local mide ancho/ventanaUmbral
  contraste: 20,              // cuánto más oscuro que su alrededor debe ser un punto para contar como tinta
  marcada: 0.35,              // tinta sobre lo normal de la hoja desde la que una burbuja cuenta como marcada
  debil: 0.15,                // … y desde la que es una marca dudosa
  // Una X, un gancho o un relleno a medias dejan menos tinta que eso. Cuentan (y salen para revisar) si destacan a la vez
  // sobre las demás burbujas de su fila y sobre las de su misma letra en la hoja: así la letra impresa o una foto mala
  // no se toman por marcas. No se usa en la cédula, donde un error cambiaría de estudiante.
  tenue: 0.07,                // tinta sobre lo normal de la hoja
  sobreFila: 0.075,           // … y sobre las demás de la fila
  sobreLetra: 0.07,           // … y sobre las demás con la misma letra
  muestrasPorLetra: 6,        // con menos burbujas de una letra se compara con lo normal de la hoja
  radioMuestra: 1.7,          // mm dentro de la burbuja que se miden
  radioPapel: 3.3,            // mm: el anillo alrededor de la burbuja donde se mide el papel (cae en el hueco entre burbujas)
  vaciaMaxima: 0.15,          // lo más que puede tener de tinta una burbuja sin rellenar (solo lleva su letra impresa)
};

export function desdeRGBA(rgba, w, h) {
  const data = new Uint8Array(w * h);
  for (let i = 0, j = 0; i < data.length; i++, j += 4) data[i] = (rgba[j] * 77 + rgba[j + 1] * 150 + rgba[j + 2] * 29) >> 8;
  return { data, w, h };
}

/** Promedia bloques de f×f (reduce el costo de buscar las marcas). */
export function reducir(img, f) {
  if (f <= 1) return { ...img, f: 1 };
  const w = Math.floor(img.w / f), h = Math.floor(img.h / f), data = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let s = 0;
      for (let dy = 0; dy < f; dy++) for (let dx = 0; dx < f; dx++) s += img.data[(y * f + dy) * img.w + x * f + dx];
      data[y * w + x] = (s / (f * f)) | 0;
    }
  }
  return { data, w, h, f };
}

/** 1 = tinta: más oscuro que el promedio de su alrededor (ventana cuadrada, con imagen integral). */
function binarizar(img, ventana, contraste) {
  const { data, w, h } = img;
  const W = w + 1, integral = new Float64Array(W * (h + 1));
  for (let y = 0; y < h; y++) {
    let fila = 0;
    for (let x = 0; x < w; x++) {
      fila += data[y * w + x];
      integral[(y + 1) * W + x + 1] = integral[y * W + x + 1] + fila;
    }
  }
  const r = ventana >> 1, out = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) {
    const y0 = Math.max(0, y - r), y1 = Math.min(h, y + r + 1);
    for (let x = 0; x < w; x++) {
      const x0 = Math.max(0, x - r), x1 = Math.min(w, x + r + 1);
      const suma = integral[y1 * W + x1] - integral[y0 * W + x1] - integral[y1 * W + x0] + integral[y0 * W + x0];
      if (data[y * w + x] < suma / ((x1 - x0) * (y1 - y0)) - contraste) out[y * w + x] = 1;
    }
  }
  return out;
}

/** Manchas de tinta conectadas (4 vecinos): [{area, cx, cy, l1, l2, ...}] con momentos de segundo orden. */
function manchas(bin, w, h) {
  const etiqueta = new Int32Array(w * h), padre = [0];
  const raiz = (a) => { while (padre[a] !== a) { padre[a] = padre[padre[a]]; a = padre[a]; } return a; };
  let n = 0;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      if (!bin[i]) continue;
      const izq = x > 0 ? etiqueta[i - 1] : 0, arr = y > 0 ? etiqueta[i - w] : 0;
      if (!izq && !arr) { padre.push(++n); etiqueta[i] = n; }
      else if (izq && arr) {
        const a = raiz(izq), b = raiz(arr);
        if (a !== b) padre[Math.max(a, b)] = Math.min(a, b);
        etiqueta[i] = Math.min(a, b);
      } else etiqueta[i] = izq || arr;
    }
  }
  const acum = new Map();
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const e = etiqueta[y * w + x];
      if (!e) continue;
      const r = raiz(e);
      let m = acum.get(r);
      if (!m) acum.set(r, m = { area: 0, sx: 0, sy: 0, sxx: 0, syy: 0, sxy: 0, x0: x, x1: x, y0: y, y1: y });
      m.area++; m.sx += x; m.sy += y; m.sxx += x * x; m.syy += y * y; m.sxy += x * y;
      if (x < m.x0) m.x0 = x; if (x > m.x1) m.x1 = x; if (y < m.y0) m.y0 = y; if (y > m.y1) m.y1 = y;
    }
  }
  const salida = [];
  for (const m of acum.values()) {
    const cx = m.sx / m.area, cy = m.sy / m.area;
    const a = m.sxx / m.area - cx * cx + 1 / 12, c = m.syy / m.area - cy * cy + 1 / 12, b = m.sxy / m.area - cx * cy;
    const t = (a + c) / 2, d = Math.sqrt(Math.max(0, ((a - c) / 2) ** 2 + b * b));
    salida.push({ area: m.area, cx, cy, l1: t + d, l2: Math.max(1e-9, t - d), ancho: m.x1 - m.x0 + 1, alto: m.y1 - m.y0 + 1 });
  }
  return salida;
}

/** Los candidatos a marca: cuadrados llenos de un tamaño razonable. */
function candidatos(ms, w) {
  const minLado = Math.max(5, w * 0.012), maxLado = w * 0.12;
  return ms.filter((m) => {
    const lado = Math.sqrt(m.area);
    if (lado < minLado || lado > maxLado) return false;
    if (m.l2 / m.l1 < 0.55) return false;                      // alargado: no es un cuadrado
    const s2 = 12 * Math.sqrt(m.l1 * m.l2);                     // lado² que tendría un cuadrado con esos momentos
    return m.area / s2 > 0.8 && m.area / s2 < 1.25;             // y lleno (sin hueco)
  });
}

function areaCuadrilatero(p) {
  let s = 0;
  for (let i = 0; i < 4; i++) { const a = p[i], b = p[(i + 1) % 4]; s += a.cx * b.cy - b.cx * a.cy; }
  return Math.abs(s) / 2;
}

/** Ordena cuatro puntos en el sentido de las manecillas (en la imagen, con y hacia abajo). */
function ordenar(p) {
  const cx = p.reduce((s, q) => s + q.cx, 0) / 4, cy = p.reduce((s, q) => s + q.cy, 0) / 4;
  return p.slice().sort((a, b) => Math.atan2(a.cy - cy, a.cx - cx) - Math.atan2(b.cy - cy, b.cx - cx));
}

function esConvexo(p) {
  let signo = 0;
  for (let i = 0; i < 4; i++) {
    const a = p[i], b = p[(i + 1) % 4], c = p[(i + 2) % 4];
    const z = (b.cx - a.cx) * (c.cy - b.cy) - (b.cy - a.cy) * (c.cx - b.cx);
    if (Math.abs(z) < 1e-6) return false;
    if (signo && Math.sign(z) !== signo) return false;
    signo = Math.sign(z);
  }
  return true;
}

/** Los mejores cuartetos de candidatos (los mayores y de tamaño parecido), del mejor al peor. */
export function cuartetos(cands, maximo = 160) {
  // con logos, fotos o cosas oscuras en la mesa, las marcas no son las manchas más grandes: se miran más
  const top = cands.slice().sort((a, b) => b.area - a.area).slice(0, 20);
  const lista = [];
  for (let a = 0; a < top.length; a++) for (let b = a + 1; b < top.length; b++) for (let c = b + 1; c < top.length; c++) for (let d = c + 1; d < top.length; d++) {
    const q = [top[a], top[b], top[c], top[d]];
    const areas = q.map((m) => m.area);
    if (Math.max(...areas) / Math.min(...areas) > 2.2) continue;
    const o = ordenar(q);
    if (!esConvexo(o)) continue;
    lista.push({ puntos: o, valor: areaCuadrilatero(o) });
  }
  return lista.sort((x, y) => y.valor - x.valor).slice(0, maximo).map((x) => x.puntos);
}

/** Homografía que lleva los puntos `origen` [[x,y]×4] a `destino` [[X,Y]×4]: 9 números (h33 = 1). */
export function homografia(origen, destino) {
  const A = [], b = [];
  for (let i = 0; i < 4; i++) {
    const [x, y] = origen[i], [X, Y] = destino[i];
    A.push([x, y, 1, 0, 0, 0, -x * X, -y * X]); b.push(X);
    A.push([0, 0, 0, x, y, 1, -x * Y, -y * Y]); b.push(Y);
  }
  for (let c = 0; c < 8; c++) {
    let p = c;
    for (let r = c + 1; r < 8; r++) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r;
    if (Math.abs(A[p][c]) < 1e-12) return null;
    [A[c], A[p]] = [A[p], A[c]]; [b[c], b[p]] = [b[p], b[c]];
    for (let r = 0; r < 8; r++) {
      if (r === c) continue;
      const f = A[r][c] / A[c][c];
      for (let k = c; k < 8; k++) A[r][k] -= f * A[c][k];
      b[r] -= f * b[c];
    }
  }
  return [...b.map((v, i) => v / A[i][i]), 1];
}

export const proyectar = (H, x, y) => {
  const w = H[6] * x + H[7] * y + H[8];
  return [(H[0] * x + H[1] * y + H[2]) / w, (H[3] * x + H[4] * y + H[5]) / w];
};

/** Gris de la imagen en un punto con decimales (interpolación bilineal); fuera de la imagen = null. */
export function muestra(img, x, y) {
  if (x < 0 || y < 0 || x > img.w - 1 || y > img.h - 1) return null;
  const x0 = x | 0, y0 = y | 0, x1 = Math.min(img.w - 1, x0 + 1), y1 = Math.min(img.h - 1, y0 + 1), fx = x - x0, fy = y - y0, d = img.data, w = img.w;
  return (d[y0 * w + x0] * (1 - fx) + d[y0 * w + x1] * fx) * (1 - fy) + (d[y1 * w + x0] * (1 - fx) + d[y1 * w + x1] * fx) * fy;
}

/** Promedio de la imagen en varios puntos (en mm de la hoja, pasados por H); null si alguno cae fuera. */
function promedioEn(img, H, puntos) {
  let s = 0;
  for (const [x, y] of puntos) {
    const [X, Y] = proyectar(H, x, y);
    const v = muestra(img, X, Y);
    if (v === null) return null;
    s += v;
  }
  return s / puntos.length;
}

const disco = (cx, cy, radio) => {
  const p = [[cx, cy]];
  for (const [k, r] of [[6, radio * 0.5], [12, radio]]) for (let i = 0; i < k; i++) p.push([cx + r * Math.cos(2 * Math.PI * i / k), cy + r * Math.sin(2 * Math.PI * i / k)]);
  return p;
};
const anillo = (cx, cy, radio, n) => Array.from({ length: n }, (_, i) => [cx + radio * Math.cos(2 * Math.PI * i / n), cy + radio * Math.sin(2 * Math.PI * i / n)]);

const REJILLA = [-3, -1.5, 0, 1.5, 3].flatMap((dx) => [-3, -1.5, 0, 1.5, 3].map((dy) => [dx, dy]));
const MARCO = [-5.4, -2.7, 0, 2.7, 5.4].flatMap((a) => [[a, -5.4], [a, 5.4], [-5.4, a], [5.4, a]]);

/**
 * ¿Las cuatro manchas son de verdad las cuatro marcas? Vista con esta homografía, cada una debe medir lo que mide un
 * cuadrado de 8 mm, estar llena de tinta y rodeada de papel. Sin esto, una cosa oscura de la mesa podía tomarse por una
 * esquina: el código de arriba se seguía leyendo y las filas de abajo salían corridas sin ningún aviso.
 * Devuelve cuánto se aparta de lo ideal (0 = perfecto) o null si no sirve.
 */
function ajusteDeMarcas(img, H, destino, areas) {
  let error = 0;
  const m = MARCA / 2;
  for (let i = 0; i < 4; i++) {
    const [x, y] = destino[i];
    const esquinas = [[-m, -m], [m, -m], [m, m], [-m, m]].map(([dx, dy]) => { const [X, Y] = proyectar(H, x + dx, y + dy); return { cx: X, cy: Y }; });
    const razon = areas[i] / Math.max(1, areaCuadrilatero(esquinas));
    if (razon < 0.65 || razon > 1.5) return null;
    const en = (puntos) => puntos.map(([dx, dy]) => { const [X, Y] = proyectar(H, x + dx, y + dy); return muestra(img, X, Y); });
    const dentro = en(REJILLA), fuera = en(MARCO).filter((v) => v !== null);
    if (dentro.some((v) => v === null) || fuera.length < 14) return null;
    const papel = fuera.slice().sort((a, b) => a - b)[Math.floor(fuera.length * 0.75)];
    const tinta = dentro.slice().sort((a, b) => a - b)[Math.floor(dentro.length / 2)];
    if (papel - tinta < 40) return null;
    const corte = (papel + tinta) / 2;
    const llena = dentro.filter((v) => v < corte).length / dentro.length;
    const rodeada = fuera.filter((v) => v > corte).length / fuera.length;
    if (llena < 0.88 || rodeada < 0.8) return null;
    error += Math.abs(Math.log(razon)) + (1 - llena) + (1 - rodeada);
  }
  return error;
}

/**
 * Busca una marca de costado donde la homografía de las esquinas dice que está (con 3,5 mm de holgura: una hoja algo
 * curvada o el lente la corren). Devuelve {punto: [X, Y] en la foto, dx, dy, corrida (mm)} o null si ahí no hay esa marca.
 */
function buscarLateral(img, H, x, y) {
  const PASO = 0.5, ALCANCE = 9;                                 // muestras cada 0,5 mm hasta 4,5 mm del centro
  const lado = MARCA_LATERAL / 2;
  const puntos = [];
  for (let i = -ALCANCE; i <= ALCANCE; i++) {
    for (let j = -ALCANCE; j <= ALCANCE; j++) {
      const [X, Y] = proyectar(H, x + i * PASO, y + j * PASO);
      const v = muestra(img, X, Y);
      if (v !== null) puntos.push([i * PASO, j * PASO, v]);
    }
  }
  if (puntos.length < 300) return null;
  const orden = puntos.map((p) => p[2]).sort((a, b) => a - b);
  const tinta = orden[Math.floor(orden.length * 0.05)], papel = orden[Math.floor(orden.length * 0.8)];
  if (papel - tinta < 40) return null;
  const corte = (tinta + papel) / 2;
  const negros = puntos.filter((p) => p[2] < corte);
  const area = negros.length * PASO * PASO;
  if (area < 0.55 * MARCA_LATERAL ** 2 || area > 1.5 * MARCA_LATERAL ** 2) return null;
  const cx = negros.reduce((s, p) => s + p[0], 0) / negros.length, cy = negros.reduce((s, p) => s + p[1], 0) / negros.length;
  const corrida = Math.hypot(cx, cy);
  if (corrida > 3.5) return null;
  // tiene que ser un cuadrado lleno: casi todo lo negro dentro de su lado, y su lado casi todo negro
  const dentro = puntos.filter((p) => Math.abs(p[0] - cx) <= lado * 0.7 && Math.abs(p[1] - cy) <= lado * 0.7);
  if (dentro.filter((p) => p[2] < corte).length < 0.85 * dentro.length) return null;
  if (negros.filter((p) => Math.abs(p[0] - cx) <= lado + 0.9 && Math.abs(p[1] - cy) <= lado + 0.9).length < 0.9 * negros.length) return null;
  return { punto: proyectar(H, x + cx, y + cy), dx: cx, dy: cy, corrida };
}

/** La homografía que vale a la altura `y` (mm): la de la mitad de arriba o la de la mitad de abajo de la hoja. */
export const homografiaEn = (hallazgo, y) => (y < hallazgo.alto / 2 ? hallazgo.arriba : hallazgo.abajo) || hallazgo.H;

/** Lee la tira de código con una homografía dada: {examen, version, hoja} o null. */
function leerTira(img, H, ancho, negro, papel) {
  const bits = [];
  const tinta = negro / Math.max(1, papel);          // cuánto queda del gris del papel donde hay negro impreso
  for (let k = 0; k < CELDAS; k++) {
    const x = tiraX0(ancho) + k * CELDA + CELDA / 2;
    const v = promedioEn(img, H, disco(x, TIRA_Y, 0.8));
    if (v === null) return null;
    // el papel se mide justo debajo de cada celda (en blanco): una sombra sobre la tira no la vuelve ilegible
    const local = promedioEn(img, H, disco(x, TIRA_Y + 3.6, 0.6)) ?? papel;
    bits.push(v < (local * (1 + tinta)) / 2 ? 1 : 0);
  }
  return leerCodigo(bits);
}

/** Busca la hoja: devuelve {H, ancho, alto, codigo, marcas, negro, papeles} o {motivo}. */
export function encontrarHoja(img, papeles, ajustes = AJUSTES) {
  const f = Math.max(1, Math.round(img.w / ajustes.anchoMaximo));
  const chica = reducir(img, f);
  const bin = binarizar(chica, Math.max(15, Math.round(chica.w / ajustes.ventanaUmbral) | 1), ajustes.contraste);
  const cands = candidatos(manchas(bin, chica.w, chica.h), chica.w);
  if (cands.length < 4) return { motivo: 'marcas', candidatas: cands.length };
  let mejor = null, sinCostados = false;
  for (const cuarteto of cuartetos(cands)) {
    if (mejor && mejor.error < 0.6) break;                       // ya se tiene una que calza: no hace falta seguir
    const pts = cuarteto.map((m) => [m.cx * f + (f - 1) / 2, m.cy * f + (f - 1) / 2]);
    for (const papel of papeles) {
      const [ancho, alto] = PAPELES_MM[papel] || PAPELES_MM.carta;
      const destino = centrosDeMarcas(ancho, alto);
      for (let r = 0; r < 4; r++) {
        const origen = [0, 1, 2, 3].map((i) => destino[i]);
        const imagen = [0, 1, 2, 3].map((i) => pts[(i + r) % 4]);
        const H = homografia(origen, imagen);
        if (!H) continue;
        const negro = promedioEn(img, H, destino.flatMap(([x, y]) => disco(x, y, 1.5)));
        const papelNivel = destino.map(([x, y]) => promedioEn(img, H, anillo(x, y, 6.5, 10)));
        if (negro === null || papelNivel.some((v) => v === null)) continue;
        const clar = papelNivel.reduce((a, b) => a + b, 0) / 4;
        if (clar - negro < 40) continue;                         // sin contraste suficiente no se puede leer
        const codigoHoja = leerTira(img, H, ancho, negro, clar);
        if (!codigoHoja) continue;
        let error = ajusteDeMarcas(img, H, destino, [0, 1, 2, 3].map((i) => cuarteto[(i + r) % 4].area * f * f));
        if (error === null) continue;
        // Las dos marcas de los costados son la prueba de que las cuatro son las esquinas: con una mal tomada no calzan.
        const costados = centrosLaterales(ancho, alto);
        const hallados = costados.map(([x, y]) => buscarLateral(img, H, x, y));
        // Una hoja curvada o el lente corren los dos costados de forma pareja (en espejo o hacia el mismo lado); una
        // esquina mal tomada corre uno solo.
        const [a, b] = hallados;
        if (!a || !b || Math.hypot(a.dx + b.dx, a.dy - b.dy) > 2) { sinCostados = true; continue; }
        error += (hallados[0].corrida + hallados[1].corrida) / 5;
        if (mejor && error >= mejor.error) continue;
        // Con las seis marcas, cada mitad de la hoja se endereza por su cuenta: aguanta una hoja algo curvada.
        const [izq, der] = hallados.map((h) => h.punto);
        const arriba = homografia([destino[0], destino[1], costados[1], costados[0]], [imagen[0], imagen[1], der, izq]);
        const abajo = homografia([costados[0], costados[1], destino[2], destino[3]], [izq, der, imagen[2], imagen[3]]);
        mejor = { error, H, arriba, abajo, ancho, alto, papel, codigo: codigoHoja, negro, papeles: papelNivel, marcas: imagen };
      }
    }
  }
  return mejor || { motivo: sinCostados ? 'costados' : 'codigo' };
}

/** El blanco del papel junto a una burbuja. Se mide ahí y no solo en las cuatro esquinas: la sombra del propio teléfono
 *  cae en el medio de la hoja y haría parecer marcadas las burbujas vacías. Se toma el cuartil claro del anillo, para que
 *  un relleno que se sale de su burbuja no lo oscurezca; `respaldo` (lo que dicen las esquinas) pone el piso. */
function papelCercano(img, H, x, y, radio, respaldo) {
  const v = [];
  for (const [px, py] of anillo(x, y, radio, 16)) {
    const [X, Y] = proyectar(H, px, py);
    const s = muestra(img, X, Y);
    if (s !== null) v.push(s);
  }
  if (v.length < 8) return respaldo;
  v.sort((a, b) => a - b);
  return Math.max(v[Math.floor(v.length * 0.75)], respaldo * 0.35);
}

/** Cuánta tinta hay en cada burbuja de la hoja `hoja` (0 papel, 1 negro): [{fila, d: [de cada letra]}]. Las posiciones
 *  salen de las filas del enlace (`fila.pos`), no de una cuenta: la hoja tiene el diseño que el docente eligió. */
export function medirBurbujas(img, hallazgo, filasDatos, hoja, ajustes = AJUSTES, centro = centroDeBurbuja) {
  const { negro, papeles, ancho, alto } = hallazgo;
  const filas = [];
  filasDatos.forEach((f, i) => {
    if (f.pos[0] !== hoja) return;
    const fila = [];
    for (let j = 0; j < f.letras.length; j++) {
      const [x, y] = centro(f, j);                 // en mm; la cuadrícula de la cédula va de arriba abajo (cedula.js)
      const H = homografiaEn(hallazgo, y);
      const v = promedioEn(img, H, disco(x, y, ajustes.radioMuestra));
      // la luz de las esquinas, interpolada: de ella sale cuánto más oscuro que el papel es el negro impreso
      const u = x / ancho, t = y / alto;
      const esquinas = (papeles[0] * (1 - u) + papeles[1] * u) * (1 - t) + (papeles[3] * (1 - u) + papeles[2] * u) * t;
      const papel = papelCercano(img, H, x, y, ajustes.radioPapel, esquinas);
      const tintaLlena = papel * Math.max(0.2, 1 - negro / Math.max(1, esquinas));     // lo que baja el gris con la burbuja negra
      fila.push(v === null ? null : Math.min(1, Math.max(0, (papel - v) / Math.max(1, tintaLlena))));
    }
    filas.push({ fila: i, d: fila });
  });
  return filas;
}

const cuartil = (v) => v[Math.floor((v.length - 1) * 0.25)];
const mediana = (v) => (v.length % 2 ? v[v.length >> 1] : (v[v.length / 2 - 1] + v[v.length / 2]) / 2);

/** Lo que suelen medir las burbujas sin marcar de cada letra en esta foto («W» lleva más tinta impresa que «I»). */
function basePorLetra(medidas, filasDatos, ajustes) {
  const deLetra = new Map();
  for (const m of medidas) {
    m.d.forEach((v, j) => {
      if (v === null) return;
      const letra = filasDatos[m.fila].letras[j];
      if (!deLetra.has(letra)) deLetra.set(letra, []);
      deLetra.get(letra).push(v);
    });
  }
  const bases = new Map();
  for (const [letra, v] of deLetra) {
    if (v.length >= ajustes.muestrasPorLetra) bases.set(letra, Math.min(ajustes.vaciaMaxima + ajustes.tenue, cuartil(v.sort((a, b) => a - b))));
  }
  return bases;
}

/** ¿Una tinta poca pero que destaca de las demás de su fila y de las de su letra? */
function destaca(d, j, base, deLetra, ajustes) {
  const v = d[j];
  if (v - base < ajustes.tenue || v - deLetra < ajustes.sobreLetra) return false;
  const otras = d.filter((x, k) => k !== j && x !== null).sort((a, b) => a - b);
  if (!otras.length) return true;
  const resto = otras.length >= 3 ? mediana(otras) : Math.min(mediana(otras), otras[0] + 0.03);
  return v - resto >= ajustes.sobreFila;
}

/** De la tinta de cada burbuja a lo que marcó el estudiante: estados 'marcada' | 'debil' | 'vacia' y las letras.
 *  `tolerante` (las respuestas, no la cédula) cuenta también las marcas tenues que destacan. */
export function clasificar(medidas, filasDatos, ajustes = AJUSTES, tolerante = true) {
  const todas = medidas.flatMap((m) => m.d).filter((v) => v !== null).sort((a, b) => a - b);
  // Lo que tiene una burbuja vacía EN ESTA foto. Sale de las más claras y con un tope: en una hoja de verdadero y falso
  // la mitad están rellenas (y con varias correctas puede que casi todas), y la del medio ya no es una vacía.
  const base = todas.length ? Math.min(ajustes.vaciaMaxima, cuartil(todas)) : 0;
  const porLetra = tolerante ? basePorLetra(medidas, filasDatos, ajustes) : null;
  return medidas.map((m) => {
    const { letras } = filasDatos[m.fila];
    const estados = m.d.map((v, j) => {
      if (v === null) return 'fuera';
      if (v - base >= ajustes.marcada) return 'marcada';
      if (v - base >= ajustes.debil) return 'debil';
      return tolerante && destaca(m.d, j, base, porLetra.get(letras[j]) ?? base, ajustes) ? 'debil' : 'vacia';
    });
    let marcadas = letras.filter((_, j) => estados[j] === 'marcada');
    // una sola marca floja (lápiz claro) y ninguna otra: casi seguro es la respuesta, pero se avisa para que el docente la confirme
    const flojas = letras.filter((_, j) => estados[j] === 'debil');
    if (!marcadas.length && flojas.length === 1) marcadas = flojas;
    return { fila: m.fila, d: m.d, base, estados, marcadas, dudosa: flojas.length > 0 || estados.includes('fuera') };
  });
}
