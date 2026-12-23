/**
 * rico-pm.js — el motor de cada campo con formato (ProseMirror): qué admite, cómo se lee y se escribe el documento
 * de texto-rico-logica.js, y las órdenes propias (listas, bloque de código, tablas).
 *
 * Cada campo tiene un «modo» que limita lo que se puede escribir: lo que Moodle o el papel no muestran no entra.
 */
import * as PM from '../vendor/prosemirror/prosemirror.js';
import { ANCHO_COLUMNA, MAX_COLUMNAS, MAX_FILAS, ajustesDeTabla, partirFormulas, unirTramos } from './texto-rico-logica.js';
import { textoConFormulas } from '../util.js';
import { showToast } from '../ui/toast.js';

export { PM };

// modo → qué bloques admite. 'linea' es de un solo renglón (columna A); 'marcas', solo formato de letra (rúbrica).
// En «Completar» no hay fórmulas dibujadas: sus corchetes se confundirían con un espacio en blanco.
export const MODOS = {
  completo: { codigo: true, lista: true, tabla: true, formula: true, enter: true },
  opcion: { codigo: true, lista: false, tabla: false, formula: true, enter: true },
  cloze: { codigo: true, lista: false, tabla: false, formula: false, enter: true },
  marcas: { codigo: false, lista: false, tabla: false, formula: true, enter: true },
  linea: { codigo: false, lista: false, tabla: false, formula: true, enter: false },
};

/** La fórmula ya dibujada (KaTeX): una pieza del texto que se abre con un clic. */
function dibujarFormula(latex) {
  const el = document.createElement('span');
  el.className = 'cr-formula';
  el.dataset.latex = latex;
  el.title = 'Haz clic para editar la fórmula';
  el.innerHTML = textoConFormulas(`\\(${latex}\\)`);
  return el;
}

const _peso = v => v === 'bold' || v === 'bolder' || /^[6-9]00$/.test(v);
const _deLetraFija = dom => /consolas|courier|monospace|menlo|monaco/i.test(dom.style.fontFamily) && null;

const MARCAS_PM = {
  b: { toDOM: () => ['strong', 0], parseDOM: [{ tag: 'strong' }, { tag: 'b', getAttrs: d => d.style.fontWeight !== 'normal' && null }, { style: 'font-weight', getAttrs: v => _peso(v) && null }] },
  i: { toDOM: () => ['em', 0], parseDOM: [{ tag: 'em' }, { tag: 'i' }, { style: 'font-style=italic' }] },
  u: { toDOM: () => ['u', 0], parseDOM: [{ tag: 'u' }, { style: 'text-decoration', getAttrs: v => /underline/.test(v) && null }] },
  s: { toDOM: () => ['s', 0], parseDOM: [{ tag: 's' }, { tag: 'del' }, { tag: 'strike' }, { style: 'text-decoration', getAttrs: v => /line-through/.test(v) && null }] },
  sup: { excludes: 'sup sub', toDOM: () => ['sup', 0], parseDOM: [{ tag: 'sup' }, { style: 'vertical-align=super' }] },
  sub: { excludes: 'sup sub', toDOM: () => ['sub', 0], parseDOM: [{ tag: 'sub' }, { style: 'vertical-align=sub' }] },
  code: { toDOM: () => ['code', { class: 'cr-codigo-linea' }, 0], parseDOM: [{ tag: 'code' }, { tag: 'tt' }, { tag: 'span', getAttrs: _deLetraFija }] },
};

const _esquemas = new Map();

/** Los ajustes de la tabla se ven en el editor como saldrán: ancho, bordes y alineación de cada columna. */
function dibujarTabla(nodo) {
  const { ancho, cols, bordes, alin } = nodo.attrs;
  const clases = [`cr-tabla-${ancho || 'contenido'}`, `cr-bordes-${bordes || 'todos'}`,
    ...(alin || []).map((a, i) => (a ? `cr-al-${i + 1}-${a}` : '')).filter(Boolean)];
  const attrs = { class: clases.join(' '), 'data-ajustes': JSON.stringify(nodo.attrs) };
  if (ancho !== 'fijo') return ['table', attrs, ['tbody', 0]];
  return ['table', attrs, ['colgroup', ...(cols || []).map(w => ['col', { style: `width:${w}cm` }])], ['tbody', 0]];
}

/** Al copiar y pegar dentro del editor, la tabla llega con sus ajustes. */
function leerAjustes(dom) {
  try {
    const a = JSON.parse(dom.dataset.ajustes || '{}');
    return { ancho: null, cols: null, bordes: null, alin: null, ...ajustesDeTabla(a, Math.max((a.cols || []).length, (a.alin || []).length)) };
  } catch (e) { return null; }
}

export function esquema(modo) {
  if (_esquemas.has(modo)) return _esquemas.get(modo);
  const cfg = MODOS[modo];
  const nodos = {
    doc: { content: modo === 'linea' ? 'paragraph' : 'block+' },
    paragraph: { content: 'inline*', group: 'block', toDOM: () => ['p', 0], parseDOM: [{ tag: 'p' }, { tag: 'div' }] },
    text: { group: 'inline' },
  };
  if (cfg.formula) {
    nodos.formula = {
      group: 'inline', inline: true, atom: true, attrs: { x: { default: '' } },
      leafText: nodo => `\\(${nodo.attrs.x}\\)`,
      toDOM: nodo => dibujarFormula(nodo.attrs.x),
      parseDOM: [{ tag: 'span[data-latex]', getAttrs: d => ({ x: d.dataset.latex }) }],
    };
  }
  if (cfg.codigo) {
    nodos.code_block = {
      content: 'text*', group: 'block', code: true, marks: '', defining: true,
      toDOM: () => ['pre', ['code', 0]],
      parseDOM: [{ tag: 'pre', preserveWhitespace: 'full' }],
    };
  }
  if (cfg.lista) {
    nodos.list_item = { content: 'paragraph', defining: true, toDOM: () => ['li', 0], parseDOM: [{ tag: 'li' }] };
    nodos.bullet_list = { content: 'list_item+', group: 'block', toDOM: () => ['ul', 0], parseDOM: [{ tag: 'ul' }] };
    nodos.ordered_list = { content: 'list_item+', group: 'block', toDOM: () => ['ol', 0], parseDOM: [{ tag: 'ol' }] };
  }
  if (cfg.tabla) {
    Object.assign(nodos, PM.tableNodes({ tableGroup: 'block', cellContent: 'inline*', cellAttributes: {} }));
    nodos.table = { ...nodos.table, attrs: { ancho: { default: null }, cols: { default: null }, bordes: { default: null }, alin: { default: null } },
      toDOM: dibujarTabla, parseDOM: [{ tag: 'table', getAttrs: leerAjustes }] };
  }
  const s = new PM.Schema({ nodes: nodos, marks: MARCAS_PM });
  _esquemas.set(modo, s);
  return s;
}

// ── Documento ↔ ProseMirror ─────────────────────────────────────────────

const enLinea = (s, tramos) => (tramos || []).filter(t => t.x).flatMap(t => {
  const marcas = (t.m || []).map(m => s.marks[m].create());
  if (!s.nodes.formula) return [s.text(t.x, marcas)];
  return partirFormulas(t.x).map(p => (p.f === undefined ? s.text(p.x, marcas) : s.nodes.formula.create({ x: p.f }, null, marcas)));
});

export function aPM(modo, doc) {
  const s = esquema(modo);
  const n = s.nodes;
  const parrafo = tramos => n.paragraph.create(null, enLinea(s, tramos));
  if (modo === 'linea') {
    const tramos = doc.flatMap((b, i) => (b.t === 'p' ? [...(i ? [{ x: ' ' }] : []), ...b.c] : []));
    return n.doc.create(null, [parrafo(tramos)]);
  }
  const bloques = [];
  for (const b of doc) {
    if (b.t === 'codigo' && n.code_block) bloques.push(n.code_block.create(null, b.x ? [s.text(b.x)] : []));
    else if (b.t === 'codigo') b.x.split('\n').forEach(x => bloques.push(parrafo([{ x, m: ['code'] }])));
    else if (b.t === 'lista' && n.bullet_list) {
      bloques.push((b.num ? n.ordered_list : n.bullet_list).create(null, b.items.map(it => n.list_item.create(null, [parrafo(it)]))));
    } else if (b.t === 'lista') b.items.forEach(it => bloques.push(parrafo(it)));
    else if (b.t === 'tabla' && n.table) {
      bloques.push(n.table.create({ ancho: b.ancho || null, cols: b.cols || null, bordes: b.bordes || null, alin: b.alin || null }, b.filas.map((f, k) => n.table_row.create(null,
        f.map(c => (b.enc && k === 0 ? n.table_header : n.table_cell).create(null, enLinea(s, c)))))));
    } else if (b.t === 'tabla') b.filas.forEach(f => bloques.push(parrafo(f.flatMap((c, i) => [...(i ? [{ x: ' | ' }] : []), ...c]))));
    else bloques.push(parrafo(b.c));
  }
  // Tras un bloque siempre queda un párrafo donde seguir escribiendo (no sale si está vacío).
  if (bloques.length && bloques[bloques.length - 1].type !== n.paragraph) bloques.push(n.paragraph.create());
  return n.doc.create(null, bloques.length ? bloques : [n.paragraph.create()]);
}

/** El documento dibujado para leerlo (tablas, código y fórmulas), sin poder escribir en él. */
export function vistaDeDoc(doc) {
  const caja = document.createElement('div');
  caja.className = 'cr-texto cr-vista';
  const nodo = aPM('completo', doc);
  caja.appendChild(PM.DOMSerializer.fromSchema(esquema('completo')).serializeFragment(nodo.content));
  if (doc.at(-1)?.t !== 'p') caja.lastElementChild?.remove();        // el párrafo donde se seguiría escribiendo
  caja.querySelectorAll('.cr-formula').forEach(f => f.removeAttribute('title'));
  return caja;
}

function tramosDe(nodo) {
  const out = [];
  nodo.forEach(h => {
    const x = h.isText ? h.text : h.type.name === 'formula' ? `\\(${h.attrs.x}\\)` : '';
    if (x) out.push({ x, m: h.marks.map(m => m.type.name) });
  });
  return unirTramos(out);
}

export function dePM(nodo) {
  const doc = [];
  nodo.forEach(b => {
    const tipo = b.type.name;
    if (tipo === 'paragraph') doc.push({ t: 'p', c: tramosDe(b) });
    else if (tipo === 'code_block') doc.push({ t: 'codigo', x: b.textContent });
    else if (tipo === 'bullet_list' || tipo === 'ordered_list') {
      const items = [];
      b.forEach(li => items.push(tramosDe(li.firstChild)));
      doc.push({ t: 'lista', num: tipo === 'ordered_list', items });
    } else if (tipo === 'table') {
      const filas = [];
      let enc = false;
      b.forEach((fila, _o, k) => {
        const celdas = [];
        fila.forEach(c => { if (k === 0 && c.type.name === 'table_header') enc = true; celdas.push(tramosDe(c)); });
        filas.push(celdas);
      });
      doc.push({ t: 'tabla', enc, filas, ...ajustesDeTabla(b.attrs, filas[0]?.length || 0) });
    }
  });
  // Los párrafos vacíos junto a un bloque (los que sirven para escribir antes o después) no son parte del texto.
  const vacio = b => b && b.t === 'p' && !b.c.length;
  while (doc.length > 1 && vacio(doc[doc.length - 1]) && doc[doc.length - 2].t !== 'p') doc.pop();
  while (doc.length > 1 && vacio(doc[0]) && doc[1].t !== 'p') doc.shift();
  return doc;
}

// ── Órdenes ─────────────────────────────────────────────────────────────

const _dentroDe = ($pos, nombres) => {
  for (let d = $pos.depth; d >= 0; d--) if (nombres.includes($pos.node(d).type.name)) return d;
  return -1;
};

/** Los párrafos y bloques de primer nivel que toca la selección: {desde, hasta, nodos}. */
function bloquesElegidos(state) {
  const { $from, $to } = state.selection;
  const desde = $from.depth ? $from.before(1) : $from.pos;
  const hasta = $to.depth ? $to.after(1) : $to.pos;
  const nodos = [];
  state.doc.nodesBetween(desde, hasta, (nodo, pos) => {
    if (pos >= desde && pos < hasta) nodos.push(nodo);
    return false;
  });
  return { desde, hasta, nodos };
}

export function enBloque(state, ...nombres) {
  return _dentroDe(state.selection.$from, nombres) >= 0;
}

/** Bloque de código: lo elegido se vuelve código (línea a línea) o el código vuelve a ser texto. */
export function alternarCodigo(state, dispatch) {
  const n = state.schema.nodes;
  if (!n.code_block) return false;
  const { desde, hasta, nodos } = bloquesElegidos(state);
  let nuevos;
  if (nodos.length === 1 && nodos[0].type === n.code_block) {
    nuevos = nodos[0].textContent.split('\n').map(x => n.paragraph.create(null, x ? [state.schema.text(x)] : []));
  } else {
    if (nodos.some(b => b.type !== n.paragraph && b.type !== n.code_block)) return false;
    const texto = nodos.map(b => b.textContent).join('\n');
    nuevos = [n.code_block.create(null, texto ? [state.schema.text(texto)] : [])];
    if (hasta >= state.doc.content.size) nuevos.push(n.paragraph.create());
  }
  if (dispatch) {
    const tr = state.tr.replaceWith(desde, hasta, nuevos);
    tr.setSelection(PM.TextSelection.near(tr.doc.resolve(Math.min(desde + nuevos[0].nodeSize - 1, tr.doc.content.size)), -1));
    dispatch(tr.scrollIntoView());
  }
  return true;
}

/** Lista con viñetas o numerada: pone, cambia de clase o quita. */
export function alternarLista(numerada) {
  return (state, dispatch) => {
    const n = state.schema.nodes;
    if (!n.bullet_list) return false;
    const tipo = numerada ? n.ordered_list : n.bullet_list;
    const { desde, hasta, nodos } = bloquesElegidos(state);
    if (!nodos.length) return false;
    const listas = [n.bullet_list, n.ordered_list];
    let nuevos;
    if (nodos.every(b => listas.includes(b.type))) {
      if (nodos.every(b => b.type === tipo)) {
        nuevos = [];
        nodos.forEach(l => l.forEach(li => nuevos.push(li.firstChild)));
      } else nuevos = nodos.map(l => tipo.create(null, l.content));
    } else {
      if (nodos.some(b => b.type !== n.paragraph)) return false;
      nuevos = [tipo.create(null, nodos.map(p => n.list_item.create(null, [p])))];
    }
    if (dispatch) {
      const tr = state.tr.replaceWith(desde, hasta, nuevos);
      const fin = tr.mapping.map(hasta);
      tr.setSelection(PM.TextSelection.near(tr.doc.resolve(Math.min(fin, tr.doc.content.size)), -1));
      dispatch(tr.scrollIntoView());
    }
    return true;
  };
}

/** Enter en una lista: otra viñeta; en una viñeta vacía, sale de la lista. */
export function enterEnLista(state, dispatch) {
  const { $from } = state.selection;
  const d = _dentroDe($from, ['list_item']);
  if (d < 0) return false;
  if (!$from.parent.content.size) {
    const rango = $from.blockRange($from, x => x.type.name === 'bullet_list' || x.type.name === 'ordered_list');
    const destino = rango && PM.liftTarget(rango);
    if (destino == null) return false;
    if (dispatch) dispatch(state.tr.lift(rango, destino).scrollIntoView());
    return true;
  }
  const tr = state.tr.deleteSelection();
  if (!PM.canSplit(tr.doc, tr.selection.from, 2)) return false;
  if (dispatch) dispatch(tr.split(tr.selection.from, 2).scrollIntoView());
  return true;
}

export function agregarTabla(state, dispatch) {
  const n = state.schema.nodes;
  if (!n.table || enBloque(state, 'table', 'code_block', 'list_item')) return false;
  const fila = (celda, k) => n.table_row.create(null, [0, 1].map(() => celda.create()));
  const tabla = n.table.create(null, [fila(n.table_header), fila(n.table_cell), fila(n.table_cell)]);
  if (dispatch) {
    const { $from } = state.selection;
    const vacio = $from.parent.type === n.paragraph && !$from.parent.content.size;
    const donde = vacio ? $from.before(1) : $from.after(1);
    const tr = state.tr.replaceWith(donde, vacio ? $from.after(1) : donde, [tabla, n.paragraph.create()]);
    tr.setSelection(PM.TextSelection.near(tr.doc.resolve(donde + 1), 1));
    dispatch(tr.scrollIntoView());
  }
  return true;
}

/** Los ajustes de la tabla donde está el cursor: {ancho, cols, bordes, alin, enc, columna, columnas, filas} o null. */
export function tablaActual(state) {
  if (!state.schema.nodes.table || !PM.isInTable(state)) return null;
  const r = PM.selectedRect(state);
  const columnas = r.map.width;
  return {
    ...r.table.attrs, columna: r.left, hastaColumna: r.right, columnas, filas: r.map.height,
    enc: r.table.firstChild.firstChild.type.name === 'table_header',
  };
}

/** Cambia ajustes de la tabla (lo predeterminado se guarda como null). */
function ponerAjustes(tr, inicio, tabla, cambios) {
  const columnas = tabla.firstChild.childCount;
  const nuevos = ajustesDeTabla({ ...tabla.attrs, ...cambios }, columnas);
  return tr.setNodeMarkup(inicio - 1, null, { ancho: null, cols: null, bordes: null, alin: null, ...nuevos });
}

export function ajustarTabla(cambios) {
  return (state, dispatch) => {
    if (!tablaActual(state)) return false;
    const r = PM.selectedRect(state);
    if (dispatch) dispatch(ponerAjustes(state.tr, r.tableStart, r.table, cambios));
    return true;
  };
}

/** Un valor para las columnas elegidas: la alineación ('' , 'centro', 'derecha') o el ancho fijo en cm. */
export function ajustarColumnas(clave, valor) {
  return (state, dispatch) => {
    const t = tablaActual(state);
    if (!t) return false;
    const base = clave === 'alin' ? '' : ANCHO_COLUMNA;
    const lista = Array.from({ length: t.columnas }, (_, i) => (i >= t.columna && i < t.hastaColumna ? valor : t[clave]?.[i] ?? base));
    return ajustarTabla({ [clave]: lista })(state, dispatch);
  };
}

/** Encabezado sí o no: la primera fila son celdas de título o celdas corrientes. */
export function alternarEncabezado(state, dispatch) {
  const t = tablaActual(state);
  if (!t) return false;
  const r = PM.selectedRect(state);
  const tipo = t.enc ? state.schema.nodes.table_cell : state.schema.nodes.table_header;
  const tr = state.tr;
  r.table.firstChild.forEach((celda, pos) => tr.setNodeMarkup(r.tableStart + 1 + pos, tipo, celda.attrs));
  if (dispatch) dispatch(tr);
  return true;
}

/** Agregar o quitar una columna, moviendo con ella su ancho y su alineación. */
export function columna(accion) {
  return (state, dispatch, view) => {
    const t = tablaActual(state);
    if (!t) return false;
    const agregar = accion !== 'quitar';
    if (agregar && t.columnas >= MAX_COLUMNAS) return false;
    const donde = accion === 'antes' ? t.columna : t.hastaColumna;
    const mover = (lista, base) => {
      if (!lista) return null;
      const out = [...lista];
      if (agregar) out.splice(donde, 0, base);
      else out.splice(t.columna, t.hastaColumna - t.columna);
      return out;
    };
    const cambios = { cols: mover(t.cols, ANCHO_COLUMNA), alin: mover(t.alin, '') };
    const orden = accion === 'antes' ? PM.addColumnBefore : accion === 'despues' ? PM.addColumnAfter : PM.deleteColumn;
    if (!orden(state, undefined)) return false;
    if (dispatch) {
      orden(state, tr => {
        const inicio = PM.selectedRect(state).tableStart;
        const tabla = tr.doc.nodeAt(inicio - 1);
        dispatch(tabla?.type.name === 'table' ? ponerAjustes(tr, inicio, tabla, cambios) : tr);
      }, view);
    }
    return true;
  };
}

/** Agregar o quitar una fila (la de encabezado no se duplica). */
export function fila(accion) {
  return (state, dispatch, view) => {
    const t = tablaActual(state);
    if (!t) return false;
    if (accion !== 'quitar' && t.filas >= MAX_FILAS) return false;
    const orden = accion === 'antes' ? PM.addRowBefore : accion === 'despues' ? PM.addRowAfter : PM.deleteRow;
    return orden(state, dispatch, view);
  };
}

/** Tab en la tabla: la celda siguiente; en la última, una fila nueva. */
export function tabEnTabla(sentido) {
  return (state, dispatch, view) => {
    if (!PM.isInTable || !state.schema.nodes.table || !PM.isInTable(state)) return false;
    if (PM.goToNextCell(sentido)(state, dispatch)) return true;
    if (sentido > 0 && dispatch) {
      PM.addRowAfter(state, dispatch);
      PM.goToNextCell(1)(view.state, dispatch);
    }
    return true;
  };
}

export function ordenes(modo) {
  const s = esquema(modo);
  const cfg = MODOS[modo];
  const marca = m => PM.toggleMark(s.marks[m]);
  const enCodigo = state => state.selection.$from.parent.type.spec.code;
  const atajos = {
    'Mod-z': PM.undo, 'Shift-Mod-z': PM.redo, 'Mod-y': PM.redo,
    'Mod-b': marca('b'), 'Mod-i': marca('i'), 'Mod-u': marca('u'),
    'Tab': (state, dispatch, view) => {
      if (enCodigo(state)) { if (dispatch) dispatch(state.tr.insertText('    ')); return true; }
      return tabEnTabla(1)(state, dispatch, view);
    },
    'Shift-Tab': tabEnTabla(-1),
    'Escape': (_s, _d, view) => { view?.dom.blur(); return true; },
  };
  if (cfg.enter) {
    atajos.Enter = PM.chainCommands(PM.newlineInCode, enterEnLista,
      state => (cfg.tabla && PM.isInTable(state)),          // en una celda no hay renglón nuevo
      PM.createParagraphNear, PM.liftEmptyBlock, PM.splitBlock);
    atajos['Mod-Enter'] = PM.exitCode;
    atajos['Shift-Enter'] = atajos.Enter;
  } else {
    atajos.Enter = () => true;
    atajos['Shift-Enter'] = () => true;
  }
  return atajos;
}

/** Una fórmula \( … \) escrita o pegada a mano se vuelve fórmula dibujada. */
const formulasEscritas = () => new PM.Plugin({
  appendTransaction(transacciones, _antes, estado) {
    if (!transacciones.some(t => t.docChanged && !t.getMeta('externo'))) return null;
    const halladas = [];
    estado.doc.descendants((nodo, pos, padre) => {
      if (!nodo.isText || padre.type.spec.code) return;
      for (const p of partirFormulas(nodo.text)) {
        if (p.f !== undefined) halladas.push({ desde: pos + p.desde, hasta: pos + p.hasta, x: p.f, marcas: nodo.marks });
      }
    });
    if (!halladas.length) return null;
    const tr = estado.tr;
    for (const h of halladas.reverse()) {
      const marcas = h.marcas.filter(m => !['code', 'sup', 'sub'].includes(m.type.name));
      tr.replaceWith(h.desde, h.hasta, estado.schema.nodes.formula.create({ x: h.x }, null, marcas));
    }
    return tr;
  },
});

/**
 * Las celdas combinadas (de Word o de una página) se separan al pegarlas: Cátedra no las guarda, y sin esto las
 * filas saldrían corridas en Moodle y en el papel.
 */
export function separarCeldas(html) {
  if (!/(col|row)span/i.test(html)) return html;
  const pegado = new DOMParser().parseFromString(html, 'text/html');
  pegado.querySelectorAll('table').forEach(tabla => {
    for (const [r, fila] of [...tabla.rows].entries()) {
      for (let c = 0; c < fila.cells.length; c++) {
        const celda = fila.cells[c];
        const ancho = Math.min(celda.colSpan, MAX_COLUMNAS + 1);
        const alto = Math.min(celda.rowSpan || 1, tabla.rows.length - r);
        celda.removeAttribute('colspan');
        celda.removeAttribute('rowspan');
        for (let k = 1; k < ancho; k++) fila.insertCell(c + 1);
        for (let f = 1; f < alto; f++) {
          const otra = tabla.rows[r + f];
          for (let k = 0; k < ancho; k++) otra.insertCell(Math.min(c, otra.cells.length));
        }
        c += ancho - 1;
      }
    }
  });
  return pegado.body.innerHTML;
}

const excede = doc => doc.content.content.some(b => b.type.name === 'table'
  && (b.childCount > MAX_FILAS || b.content.content.some(f => f.childCount > MAX_COLUMNAS)));

/** Una tabla más grande que la admitida no entra (pegada, o con Tab en la última celda): el formato se perdería. */
const limiteDeTabla = () => new PM.Plugin({
  filterTransaction(tr) {
    if (!tr.docChanged || tr.getMeta('externo') || !excede(tr.doc)) return true;
    showToast(`Las tablas admiten hasta ${MAX_FILAS} filas y ${MAX_COLUMNAS} columnas.`, 'info');
    return false;
  },
});

export function crearEstado(modo, doc) {
  const plugins = [PM.history(), PM.keymap(ordenes(modo)), PM.keymap(PM.baseKeymap)];
  if (MODOS[modo].formula) plugins.push(formulasEscritas());
  if (MODOS[modo].tabla) plugins.push(limiteDeTabla(), PM.tableEditing());
  return PM.EditorState.create({ doc: aPM(modo, doc), plugins });
}
