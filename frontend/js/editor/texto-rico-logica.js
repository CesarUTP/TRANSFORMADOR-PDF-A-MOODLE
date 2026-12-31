/**
 * texto-rico-logica.js — el formato de los textos de una pregunta (3.28). Lógica pura (con pruebas).
 *
 * El texto de cada campo sigue siendo texto simple; el formato va aparte (`data.rico`) y solo vale si su texto
 * simple coincide con el del campo. La MISMA lógica en backend/texto_rico.py, con la misma tabla de casos
 * (tests/casos_texto_rico.json). Los bloques:
 *   {t:'p', c:[tramos]} · {t:'codigo', x} · {t:'lista', num, items:[[tramos]]} · {t:'tabla', enc, filas:[[[tramos]]]}
 * y un tramo es {x, m?} con marcas de MARCAS.
 */
export const MARCAS = ['b', 'i', 'u', 's', 'sup', 'sub', 'code'];
export const MAX_COLUMNAS = 8;
export const MAX_FILAS = 30;

const _SUPER = new Map(Object.entries(pares('0123456789+-=()', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾', { '−': '⁻', '–': '⁻' },
  'abcdefghijklmnoprstuvwxyz', 'ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ')));
const _SUB = new Map(Object.entries(pares('0123456789+-=()', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎', { '−': '₋', '–': '₋' },
  'aehijklmnoprstuvx', 'ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ')));
const _SE_LEEN_BIEN = new Set(['o', 'a', 'º', 'ª', '°', '™', '®']);
// Una fórmula \( … \): el recorrido se detiene donde empieza la siguiente, como en patrones.py.
// La misma regla que backend/patrones.py: «\\(», con una barra más delante, es un salto de línea de LaTeX y no abre nada.
const _FORMULA = /(?<!(?<!\\)\\)\\\((?:(?!(?<!(?<!\\)\\)\\\()[\s\S])+?\\\)/g;
const _BASURA = /[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]|[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g;

function pares(a, b, extra, c, d) {
  const out = {};
  [...a].forEach((ch, i) => { out[ch] = [...b][i]; });
  [...c].forEach((ch, i) => { out[ch] = [...d][i]; });
  return Object.assign(out, extra);
}

/** Lo mismo que extractor.escribir_exponente: un exponente o subíndice escrito de forma que no se pierda. */
export function escribirExponente(texto, arriba) {
  const nucleo = String(texto).trim();
  if (!nucleo) return texto;
  const tabla = arriba ? _SUPER : _SUB;
  let escrito;
  if ([...nucleo].every(c => tabla.has(c) || /\s/.test(c))) escrito = [...nucleo].map(c => tabla.get(c) || c).join('');
  else if (_SE_LEEN_BIEN.has(nucleo)) escrito = nucleo;
  else escrito = `${arriba ? '^' : '_'}(${nucleo})`;
  const inicio = texto.indexOf(nucleo[0]);
  return texto.slice(0, inicio) + escrito + texto.slice(inicio + nucleo.length);
}

function textoDeTramo(t) {
  const m = t.m || [];
  return (m.includes('sup') || m.includes('sub')) ? escribirExponente(t.x, m.includes('sup')) : t.x;
}
const linea = tramos => tramos.map(textoDeTramo).join('');

function lineasDeBloque(b) {
  if (b.t === 'p') return linea(b.c);
  if (b.t === 'codigo') return b.x;
  if (b.t === 'lista') return b.items.map((it, k) => (b.num ? `${k + 1}. ` : '• ') + linea(it)).join('\n');
  if (b.t === 'tabla') return b.filas.map(f => `| ${f.map(c => linea(c).replace(/\n/g, ' ')).join(' | ')} |`).join('\n');
  return '';
}

/** El documento como texto simple: lo que va en el campo de siempre. */
export const plano = doc => doc.map(lineasDeBloque).join('\n');

export const normalizado = texto => String(texto || '').replace(/\r\n?/g, '\n').trim();

export const desdePlano = texto => String(texto || '').replace(/\r\n/g, '\n').split('\n')
  .map(ln => ({ t: 'p', c: ln ? [{ x: ln }] : [] }));

export const coincide = (doc, texto) => normalizado(plano(doc)) === normalizado(texto);

export const tieneFormato = doc => doc.some(b => b.t !== 'p' || b.c.some(t => t.m && t.m.length));

const ordenarMarcas = m => MARCAS.filter(k => (m || []).includes(k));

/** Un texto partido en sus trozos: [{x}] texto suelto y [{f}] fórmulas (el LaTeX, sin \( \)). */
export function partirFormulas(texto) {
  const out = [];
  let pos = 0;
  for (const m of texto.matchAll(_FORMULA)) {
    if (m.index > pos) out.push({ x: texto.slice(pos, m.index) });
    out.push({ f: m[0].slice(2, -2), desde: m.index, hasta: m.index + m[0].length });
    pos = m.index + m[0].length;
  }
  if (pos < texto.length) out.push({ x: texto.slice(pos) });
  return out;
}

/** Junta los tramos seguidos con las mismas marcas y deja cada fórmula \( … \) con UNA sola forma. */
export function unirTramos(tramos) {
  const letras = [];
  let texto = '';
  for (const t of tramos) {
    const m = ordenarMarcas(t.m);
    for (let i = 0; i < t.x.length; i++) letras.push(m);
    texto += t.x;
  }
  for (const f of texto.matchAll(_FORMULA)) {
    const forma = letras[f.index].filter(k => !['code', 'sup', 'sub'].includes(k));
    for (let i = f.index; i < f.index + f[0].length; i++) letras[i] = forma;
  }
  const out = [];
  let previa = null;
  for (let i = 0; i < texto.length; i++) {
    const marcas = letras[i].join();
    if (marcas === previa) out[out.length - 1].x += texto[i];
    else {
      out.push(letras[i].length ? { x: texto[i], m: letras[i].slice() } : { x: texto[i] });
      previa = marcas;
    }
  }
  return out;
}

const limpio = x => String(x ?? '').replace(/\r\n?/g, '\n').replace(_BASURA, '');

export const ANCHO_COLUMNA = 3;          // cm, con «ancho de columna fijo»

const anchoDeColumna = v => (typeof v === 'number' && v > 0 && v < 1000 ? Math.round(Math.min(Math.max(v, 0.5), 25) * 100) / 100 : ANCHO_COLUMNA);

/** Los ajustes de una tabla; lo predeterminado (y lo que no se entienda) no se guarda. */
export function ajustesDeTabla(b, columnas) {
  const out = {};
  if (b.ancho === 'ventana') out.ancho = 'ventana';
  else if (b.ancho === 'fijo') {
    const cols = Array.isArray(b.cols) ? b.cols : [];
    out.ancho = 'fijo';
    out.cols = Array.from({ length: columnas }, (_, i) => anchoDeColumna(cols[i]));
  }
  if (b.bordes === 'horizontales' || b.bordes === 'sin') out.bordes = b.bordes;
  if (Array.isArray(b.alin)) {
    const alin = Array.from({ length: columnas }, (_, i) => (b.alin[i] === 'centro' || b.alin[i] === 'derecha' ? b.alin[i] : ''));
    if (alin.some(Boolean)) out.alin = alin;
  }
  return out;
}

/** El documento con la forma esperada, o null. Se usa con lo que viene guardado (borrador, historial). */
export function validar(crudo) {
  if (!Array.isArray(crudo)) return null;
  let mal = false;
  const tramos = lista => {
    if (!Array.isArray(lista)) { mal = true; return []; }
    return unirTramos(lista.map(t => {
      if (!t || typeof t.x !== 'string' || (t.m && (!Array.isArray(t.m) || t.m.some(k => !MARCAS.includes(k))))) { mal = true; return { x: '' }; }
      return { x: limpio(t.x).replace(/\n/g, ' '), m: t.m };
    }));
  };
  const doc = crudo.map(b => {
    if (b?.t === 'p') return { t: 'p', c: tramos(b.c || []) };
    if (b?.t === 'codigo' && typeof b.x === 'string') return { t: 'codigo', x: limpio(b.x) };
    if (b?.t === 'lista' && Array.isArray(b.items) && b.items.length) return { t: 'lista', num: b.num === true, items: b.items.map(tramos) };
    if (b?.t === 'tabla' && Array.isArray(b.filas) && b.filas.length && b.filas.length <= MAX_FILAS) {
      const ancho = Array.isArray(b.filas[0]) ? b.filas[0].length : 0;
      if (ancho < 1 || ancho > MAX_COLUMNAS || b.filas.some(f => !Array.isArray(f) || f.length !== ancho)) { mal = true; return null; }
      return { t: 'tabla', enc: b.enc === true, filas: b.filas.map(f => f.map(tramos)), ...ajustesDeTabla(b, ancho) };
    }
    mal = true;
    return null;
  });
  return mal ? null : doc;
}

// ── Cortar y unir (el constructor de «Completar» parte el enunciado en fragmentos) ──

function cortarTramos(tramos, desde, hasta) {
  const out = [];
  let pos = 0;
  for (const t of tramos) {
    // Con exponentes, el texto simple puede ser más largo que el del tramo («^(ab)»): un tramo así no se parte.
    const largo = textoDeTramo(t).length;
    const ini = Math.max(desde - pos, 0);
    const fin = Math.min(hasta - pos, largo);
    if (fin > ini) out.push(largo === t.x.length ? { ...t, x: t.x.slice(ini, fin) } : { ...t });
    pos += largo;
  }
  return out;
}

/** El trozo del documento entre dos posiciones de su texto simple (solo párrafos y código). */
export function cortar(doc, desde, hasta) {
  const out = [];
  let pos = 0;
  for (const b of doc) {
    const texto = lineasDeBloque(b);
    const fin = pos + texto.length;
    if (fin >= desde && pos <= hasta) {
      const a = Math.max(desde - pos, 0);
      const z = Math.min(hasta - pos, texto.length);
      if (b.t === 'p') out.push({ t: 'p', c: cortarTramos(b.c, a, z) });
      // Un trozo de código vacío también cuenta: dice que ahí el texto sigue siendo código (o que cambia de renglón).
      else if (b.t === 'codigo') out.push({ t: 'codigo', x: b.x.slice(a, Math.max(a, z)) });
      else if (z > a) out.push(b);
    }
    pos = fin + 1;
  }
  return out.length ? out : desdePlano('');
}

/** Dos documentos seguidos en la misma línea: el último párrafo de uno y el primero del otro son uno solo. */
export function unir(a, b) {
  if (!a.length) return b;
  if (!b.length) return a;
  const ultimo = a[a.length - 1];
  const primero = b[0];
  if (ultimo.t === 'codigo' && primero.t === 'codigo') {
    return [...a.slice(0, -1), { t: 'codigo', x: ultimo.x + primero.x }, ...b.slice(1)];
  }
  if (ultimo.t === 'p' && primero.t === 'p') {
    return [...a.slice(0, -1), { t: 'p', c: unirTramos([...ultimo.c, ...primero.c]) }, ...b.slice(1)];
  }
  return [...a, ...b];
}

// ── Llevar el formato a un texto retocado (las ayudas con IA) ──

const NOMBRES_MARCA = {
  b: 'la negrita', i: 'la cursiva', u: 'el subrayado', s: 'el tachado', sup: 'el superíndice', sub: 'el subíndice',
  code: 'el código en la línea',
};
const NOMBRES_BLOQUE = { codigo: 'el bloque de código', lista: 'la lista', tabla: 'la tabla' };
const _piezas = t => t.match(/\s+|[\p{L}\p{N}_]+|[^\s\p{L}\p{N}_]/gu) || [];

/** Una letra del texto simple de un párrafo: lo que se ve, lo que guarda su tramo y sus marcas. */
function letrasDe(tramos) {
  const out = [];
  for (const t of tramos) {
    const visto = textoDeTramo(t);
    const m = t.m || [];
    // «^(ab)» es más largo que su tramo: todo el tramo va en la primera letra.
    for (let i = 0; i < visto.length; i++) out.push({ c: visto[i], x: visto.length === t.x.length ? t.x[i] : (i ? '' : t.x), m });
  }
  return out;
}

/** Pasos para ir de `a` a `b` (listas de piezas): [['=', i, j] | ['-', i] | ['+', j]]. */
function pasos(a, b) {
  const n = a.length, m = b.length;
  const L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  }
  const out = [];
  for (let i = 0, j = 0; i < n || j < m;) {
    if (i < n && j < m && a[i] === b[j]) out.push(['=', i++, j++]);
    else if (j < m && (i === n || L[i][j + 1] > L[i + 1][j])) out.push(['+', j++]);
    else out.push(['-', i++]);
  }
  return out;
}

/** Las marcas de un trozo de texto suelto, tomadas del mismo lugar del texto viejo. */
function marcarTrozo(viejas, nuevo, perdidas) {
  const antes = _piezas(viejas.map(l => l.c).join('')), despues = _piezas(nuevo);
  if (antes.length * despues.length > 400000) {
    viejas.forEach(l => l.m.forEach(k => perdidas.add(k)));
    return [...nuevo].map(c => ({ c, x: c, m: [] }));
  }
  const inicio = [];
  antes.reduce((p, pieza) => { inicio.push(p); return p + pieza.length; }, 0);
  const letrasViejas = i => viejas.slice(inicio[i], inicio[i] + antes[i].length);
  const out = [];
  let borradas = [], puestas = [];
  const comunes = letras => (letras.length ? MARCAS.filter(k => letras.every(l => l.m.includes(k))) : []);
  const cerrar = siguiente => {
    if (!borradas.length && !puestas.length) return;
    const quitadas = borradas.flatMap(letrasViejas).filter(l => /\S/.test(l.c));
    // Lo cambiado hereda las marcas de lo que reemplaza; lo que se agrega, las que comparten sus dos vecinos.
    let marcas = quitadas.length ? comunes(quitadas) : comunes([out.at(-1), siguiente].filter(Boolean));
    marcas = marcas.filter(k => k !== 'sup' && k !== 'sub');
    const texto = puestas.map(j => despues[j]).join('');
    for (const c of texto.split('')) out.push({ c, x: c, m: marcas });
    quitadas.forEach(l => l.m.forEach(k => { if (!marcas.includes(k) || !/\S/.test(texto)) perdidas.add(k); }));
    borradas = [];
    puestas = [];
  };
  const lista = pasos(antes, despues);
  for (let k = 0; k < lista.length; k++) {
    const [op, i, j] = lista[k];
    if (op === '-') borradas.push(i);
    else if (op === '+') puestas.push(i);
    else if (!/\S/.test(antes[i]) && (borradas.length || puestas.length) && lista[k + 1] && lista[k + 1][0] !== '=') {
      borradas.push(i);          // un espacio entre dos cambios no los separa: se reescribió la frase entera
      puestas.push(j);
    } else {
      const iguales = letrasViejas(i);
      cerrar(iguales[0]);
      out.push(...iguales);
    }
  }
  cerrar(null);
  return out;
}

/**
 * El formato de `doc` llevado a `nuevo`, que es su texto retocado: lo que sigue igual conserva sus marcas; el código,
 * las listas y las tablas se conservan si siguen tal cual. Devuelve {doc, perdido: ['la negrita', …]}.
 */
export function conservarFormato(doc, nuevo) {
  const texto = String(nuevo || '').replace(/\r\n?/g, '\n');
  const perdidas = new Set(), bloquesPerdidos = new Set();
  // Los bloques que no son párrafos deben estar enteros en el texto nuevo, en su orden.
  const partes = [];          // {letras: párrafos viejos antes del bloque, bloque, desde, hasta}
  let sueltas = [], cursor = 0;
  const juntar = b => { if (sueltas.length) sueltas.push({ c: '\n', x: '\n', m: [] }); sueltas.push(...letrasDe(b.c)); };
  for (const b of doc) {
    if (b.t === 'p') { juntar(b); continue; }
    const suyo = lineasDeBloque(b);
    let desde = texto.indexOf(suyo, cursor);
    while (desde >= 0 && !((desde === 0 || texto[desde - 1] === '\n') && (desde + suyo.length === texto.length || texto[desde + suyo.length] === '\n'))) {
      desde = texto.indexOf(suyo, desde + 1);
    }
    if (desde < 0 || !suyo) { bloquesPerdidos.add(b.t); continue; }
    partes.push({ letras: sueltas, bloque: b, desde, hasta: desde + suyo.length });
    cursor = desde + suyo.length;
    sueltas = [];
  }

  const salida = [];
  const parrafos = (letras, trozo) => {
    const marcadas = marcarTrozo(letras, trozo, perdidas);
    let actual = [];
    const cerrar = () => { salida.push({ t: 'p', c: unirTramos(actual).filter(t => t.x) }); actual = []; };
    for (const l of marcadas) {
      if (l.c === '\n') cerrar();
      else actual.push({ x: l.x, m: l.m });
    }
    cerrar();
  };
  let desde = 0;
  for (const p of partes) {
    if (p.desde > desde) parrafos(p.letras, texto.slice(desde, p.desde - 1));
    salida.push(p.bloque);
    desde = p.hasta + 1;
  }
  if (desde <= texto.length && (desde < texto.length || !partes.length)) parrafos(sueltas, texto.slice(desde));

  let resultado = salida;
  if (!coincide(resultado, texto)) {
    resultado = desdePlano(texto);
    if (tieneFormato(doc)) return { doc: resultado, perdido: ['el formato'] };
  }
  const perdido = [...Object.keys(NOMBRES_BLOQUE).filter(k => bloquesPerdidos.has(k)).map(k => NOMBRES_BLOQUE[k]),
    ...MARCAS.filter(k => perdidas.has(k)).map(k => NOMBRES_MARCA[k])];
  return { doc: resultado, perdido };
}

/** «a», «a y b», «a, b y c». */
export const enumerar = l => (l.length < 2 ? l.join('') : `${l.slice(0, -1).join(', ')} y ${l.at(-1)}`);

/**
 * Lo que pasa con el formato cuando la pregunta se reescribe en otro tipo: {rico, perdido}. El enunciado y la
 * retroalimentación conservan el suyo donde el texto sigue igual; el de opciones y columnas no tiene a dónde ir. Lo
 * que la pregunta nueva ya trae con formato (la IA recibe y devuelve tablas, código y negritas) vale tal cual.
 */
export function formatoAlReescribir(vieja = {}, nueva = {}) {
  const de = vieja.rico || {};
  const { contexto: _suyo, ...trae } = nueva.rico || {};
  const rico = de.contexto ? { contexto: de.contexto } : {};
  const perdido = new Set();
  const llevar = (doc, campo, texto) => {
    if (!doc || trae[campo]) return;
    const r = texto ? conservarFormato(doc, texto) : { doc: null, perdido: ['el formato del enunciado'] };
    if (r.doc && tieneFormato(r.doc)) rico[campo] = r.doc;
    r.perdido.forEach(x => perdido.add(x));
  };
  const campoNuevo = typeof nueva.text === 'string' && nueva.text ? 'text' : 'stem';
  llevar(de.stem || de.text, campoNuevo, nueva[campoNuevo]);
  if (de.feedback && nueva.feedback) llevar(de.feedback, 'feedback', nueva.feedback);
  else if (de.feedback) perdido.add('la retroalimentación con formato');
  if (de.info_calificador) llevar(de.info_calificador, 'info_calificador', nueva.info_calificador);
  if (de.options && !trae.options) perdido.add('el formato de las opciones');
  if (de.col_a && !trae.col_a) perdido.add('el formato de la columna A');
  if (de.items && !trae.items) perdido.add('el formato de los elementos');
  Object.assign(rico, trae);
  return { rico: Object.keys(rico).length ? rico : null, perdido: [...perdido] };
}

// ── Buscar y reemplazar ─────────────────────────────────────────────────────

const _patron = (buscar, distinguir) => new RegExp(buscar.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), distinguir ? 'gu' : 'giu');

export function reemplazarEnTexto(texto, buscar, por, distinguir = false) {
  let n = 0;
  if (!buscar) return { texto, n };
  const nuevo = String(texto).replace(_patron(buscar, distinguir), () => { n += 1; return por; });
  return { texto: nuevo, n };
}

/** Los tramos de un renglón: lo reemplazado toma las marcas de la primera letra que sustituye. */
function _reemplazarTramos(tramos, patron, por, cuenta) {
  const texto = tramos.map(t => t.x).join('');
  const marcas = tramos.flatMap(t => Array(t.x.length).fill(t.m));
  const salida = [];
  const poner = (x, m) => { if (x) salida.push(m ? { x, m } : { x }); };
  const copiar = (desde, hasta) => {
    for (let i = desde, j; i < hasta; i = j) {
      for (j = i + 1; j < hasta && marcas[j] === marcas[i]; j += 1);
      poner(texto.slice(i, j), marcas[i]);
    }
  };
  let hecho = 0;
  for (const h of texto.matchAll(patron)) {
    copiar(hecho, h.index);
    poner(por, marcas[h.index]);
    hecho = h.index + h[0].length;
    cuenta.n += 1;
  }
  copiar(hecho, texto.length);
  return salida;
}

/** Como reemplazarEnTexto pero en un documento con formato, sin perder las marcas. Devuelve {doc, n}. */
export function reemplazarEnDoc(doc, buscar, por, distinguir = false) {
  const cuenta = { n: 0 };
  if (!buscar) return { doc, n: 0 };
  const patron = _patron(buscar, distinguir);
  const renglon = tramos => _reemplazarTramos(tramos, patron, por, cuenta);
  const nuevo = doc.map(b => {
    if (b.t === 'p') return { ...b, c: renglon(b.c) };
    if (b.t === 'codigo') return { ...b, x: b.x.replace(patron, () => { cuenta.n += 1; return por; }) };
    if (b.t === 'lista') return { ...b, items: b.items.map(renglon) };
    return { ...b, filas: b.filas.map(f => f.map(renglon)) };
  });
  return { doc: validar(nuevo) || doc, n: cuenta.n };
}
