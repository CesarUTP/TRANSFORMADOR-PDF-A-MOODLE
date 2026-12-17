/**
 * formulas.js — agregar y editar fórmulas (plantillas y editor visual MathLive) y agregar símbolos (3.28).
 *
 * La fórmula se guarda como siempre, en LaTeX entre \( y \): es lo que entienden Moodle y el papel. MathLive se
 * carga solo la primera vez que se abre.
 */
import { alTocarFormula } from './campo-rico.js';
import { PM } from './rico-pm.js';
import { abrirModal, cerrarModal } from '../ui/modales.js';
import { textoConFormulas } from '../util.js';

/** [nombre, lo que se ve en el botón, lo que se escribe]. #@ es lo elegido y #? un hueco por llenar. */
const PLANTILLAS = [
  ['Fracción', '\\frac{a}{b}', '\\frac{#@}{#?}'],
  ['Raíz cuadrada', '\\sqrt{x}', '\\sqrt{#0}'],
  ['Raíz de otro índice', '\\sqrt[n]{x}', '\\sqrt[#?]{#0}'],
  ['Potencia', 'x^{n}', '#@^{#?}'],
  ['Subíndice', 'x_{i}', '#@_{#?}'],
  ['Sumatoria', '\\sum_{i=1}^{n}', '\\sum_{#?}^{#?}#?'],
  ['Integral', '\\int_{a}^{b}', '\\int_{#?}^{#?}#?\\,dx'],
  ['Límite', '\\lim_{x\\to a}', '\\lim_{x\\to#?}#?'],
  ['Derivada', '\\frac{d}{dx}', '\\frac{d}{dx}#0'],
  ['Matriz', '\\begin{pmatrix}a&b\\\\c&d\\end{pmatrix}', '\\begin{pmatrix}#?&#?\\\\#?&#?\\end{pmatrix}'],
  ['Sistema de ecuaciones', '\\begin{cases}x\\\\y\\end{cases}', '\\begin{cases}#?\\\\#?\\end{cases}'],
  ['Paréntesis grandes', '\\left(x\\right)', '\\left(#0\\right)'],
  ['Valor absoluto', '\\left|x\\right|', '\\left|#0\\right|'],
  ['Promedio', '\\bar{x}', '\\bar{#0}'],
  ['Vector', '\\vec{v}', '\\vec{#0}'],
  ['Combinaciones', '\\binom{n}{k}', '\\binom{#?}{#?}'],
];

const SIMBOLOS = [
  ['Operaciones', '± × ÷ · − √ ∑ ∏ ∫ ∂ ∞ % ‰ °'],
  ['Comparación', '= ≠ ≈ ≡ < > ≤ ≥ ∝'],
  ['Flechas y lógica', '→ ← ↔ ⇒ ⇔ ↑ ↓ ¬ ∧ ∨ ∀ ∃ ∴'],
  ['Conjuntos', '∈ ∉ ⊂ ⊆ ∪ ∩ ∅ ℕ ℤ ℚ ℝ'],
  ['Griegas', 'α β γ δ ε θ λ μ π ρ σ τ φ ω Δ Σ Ω'],
  ['Exponentes y fracciones', '² ³ ⁻¹ ₁ ₂ ₃ ½ ⅓ ¼ ¾'],
  ['Otros', '€ £ ¥ © ® ™ … « » — •'],
];

const $ = id => document.getElementById(id);
let _mathlive = null;       // promesa del módulo
let _mf = null;             // el campo visual
let _destino = null;        // {campo, pos}: pos null = fórmula nueva

/** Lo que MathLive escribe de más, traducido a LaTeX que entienden Moodle y el papel. */
export function latexLimpio(latex) {
  return String(latex || '')
    .replace(/\\placeholder(\[[^\]]{0,40}\])?\{[^{}]{0,200}\}/g, '')
    .replace(/\\mleft/g, '\\left').replace(/\\mright/g, '\\right')
    .replace(/\\differentialD ?/g, 'd').replace(/\\exponentialE ?/g, 'e').replace(/\\imaginary[IJ] ?/g, 'i')
    .replace(/\\\(|\\\)|\\\[|\\\]/g, '')
    .replace(/\s*\n\s*/g, ' ')
    .trim();
}

async function _cargar() {
  _mathlive = _mathlive || import('../vendor/mathlive/mathlive.js');
  const ml = await _mathlive.catch(e => { _mathlive = null; throw e; });      // la próxima vez se reintenta
  if (!_mf) {
    ml.MathfieldElement.fontsDirectory = '/static/js/vendor/katex/fonts';
    ml.MathfieldElement.soundsDirectory = null;
    ml.MathfieldElement.computeEngine = null;
    _mf = new ml.MathfieldElement();
    _mf.mathVirtualKeyboardPolicy = 'manual';
    _mf.setAttribute('aria-label', 'Fórmula');
    _mf.addEventListener('input', () => { $('formula-latex').value = latexLimpio(_mf.getValue('latex-expanded')); _estado(); });
    _mf.addEventListener('keydown', e => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); _aceptar(); }
    }, { capture: true });
    $('formula-campo').appendChild(_mf);
    _mf.menuItems = [];
  }
  return _mf;
}

function _estado() {
  $('btn-formula-poner').disabled = !latexLimpio($('formula-latex').value);
}

function _cerrar() {
  cerrarModal($('modal-formula'));
}

function _volver(campo) {
  // El foco vuelve al texto, no al botón que abrió la ventana.
  requestAnimationFrame(() => campo.view?.focus());
}

function _aceptar() {
  const latex = latexLimpio($('formula-latex').value);
  if (!latex || !_destino) return;
  const { campo, pos } = _destino;
  const { view } = campo;
  if (!view) return _cerrar();
  const nodo = view.state.schema.nodes.formula;
  if (pos === null) view.dispatch(view.state.tr.replaceSelectionWith(nodo.create({ x: latex })).scrollIntoView());
  else if (view.state.doc.nodeAt(pos)?.type === nodo) {
    const tr = view.state.tr.setNodeMarkup(pos, null, { x: latex }, view.state.doc.nodeAt(pos).marks);
    view.dispatch(tr.setSelection(PM.TextSelection.create(tr.doc, pos + 1)));      // se sigue escribiendo detrás
  }
  _cerrar();
  _volver(campo);
}

function _quitar() {
  const { campo, pos } = _destino || {};
  const view = campo?.view;
  if (view && pos !== null && view.state.doc.nodeAt(pos)?.type.name === 'formula') view.dispatch(view.state.tr.delete(pos, pos + 1));
  _cerrar();
  if (campo) _volver(campo);
}

/** Abre el editor: sobre la fórmula en `pos`, sobre la elegida, o para agregar una nueva. */
export async function abrirFormula(campo, pos = null) {
  const view = campo?.view;
  if (!view) return;
  const elegida = view.state.selection.node;
  if (pos === null && elegida?.type.name === 'formula') pos = view.state.selection.from;
  const latex = pos === null ? '' : view.state.doc.nodeAt(pos)?.attrs.x || '';
  _destino = { campo, pos };
  _prepararVentana();
  $('formula-titulo-texto').textContent = pos === null ? 'Agregar fórmula' : 'Editar fórmula';
  $('btn-formula-poner').textContent = pos === null ? 'Agregar' : 'Guardar';
  $('btn-formula-quitar').hidden = pos === null;
  $('formula-latex').value = latex;
  $('formula-cargando').hidden = !!_mf;
  _estado();
  abrirModal($('modal-formula'), { foco: $('btn-formula-cerrar') });
  try {
    const mf = await _cargar();
    mf.setValue($('formula-latex').value, { silenceNotifications: true });
    requestAnimationFrame(() => mf.focus());
  } catch (e) {
    console.error(e);                        // queda el LaTeX a mano
    $('formula-latex-caja').open = true;
  }
  $('formula-cargando').hidden = true;
}

let _lista = false;
function _prepararVentana() {
  if (_lista) return;
  _lista = true;
  const caja = $('formula-plantillas');
  for (const [nombre, muestra, escribe] of PLANTILLAS) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'formula-plantilla';
    b.title = nombre;
    b.setAttribute('aria-label', nombre);
    b.innerHTML = textoConFormulas(`\\(${muestra}\\)`);
    b.addEventListener('click', async () => {
      const mf = await _cargar();
      mf.insert(escribe, { focus: true, selectionMode: 'placeholder' });
      $('formula-latex').value = latexLimpio(mf.getValue('latex-expanded'));
      _estado();
    });
    caja.appendChild(b);
  }
  $('formula-latex').addEventListener('input', () => {
    _mf?.setValue($('formula-latex').value, { silenceNotifications: true });
    _estado();
  });
  $('btn-formula-poner').addEventListener('click', _aceptar);
  $('btn-formula-quitar').addEventListener('click', _quitar);
  $('btn-formula-cancelar').addEventListener('click', () => { const c = _destino?.campo; _cerrar(); if (c) _volver(c); });
  $('btn-formula-cerrar').addEventListener('click', () => { const c = _destino?.campo; _cerrar(); if (c) _volver(c); });
  $('modal-formula').addEventListener('click', e => { if (e.target === $('modal-formula')) _cerrar(); });
}

// ── Símbolos ────────────────────────────────────────────────────────────

let _panel = null;

function _crearPanel() {
  const panel = document.createElement('div');
  panel.id = 'panel-simbolos';
  panel.setAttribute('popover', 'auto');
  panel.setAttribute('role', 'group');
  panel.setAttribute('aria-label', 'Símbolos');
  panel.innerHTML = SIMBOLOS.map(([nombre, lista]) => `<p class="simbolos-titulo">${nombre}</p><div class="simbolos-fila">${
    lista.split(' ').map(s => `<button type="button" class="simbolo">${s.replace('<', '&lt;').replace('>', '&gt;')}</button>`).join('')}</div>`).join('');
  panel.addEventListener('pointerdown', e => e.preventDefault());      // el texto no pierde su cursor
  panel.addEventListener('click', e => {
    const b = e.target.closest('.simbolo');
    const view = _destinoSimbolo?.view;
    if (!b || !view) return;
    view.dispatch(view.state.tr.insertText(b.textContent).scrollIntoView());
    panel.hidePopover();
    view.focus();
  });
  panel.addEventListener('toggle', e => _botonSimbolos?.setAttribute('aria-expanded', String(e.newState === 'open')));
  document.body.appendChild(panel);
  return panel;
}

let _destinoSimbolo = null;
let _botonSimbolos = null;

export function abrirSimbolos(campo, boton) {
  _panel = _panel || _crearPanel();
  const estaba = boton.dataset.estabaAbierto === 'true';
  delete boton.dataset.estabaAbierto;
  if (_panel.matches(':popover-open')) { _panel.hidePopover(); return; }
  if (estaba) return;          // lo acaba de cerrar este mismo toque
  _destinoSimbolo = campo;
  _botonSimbolos = boton;
  _panel.showPopover({ source: boton });
  const r = boton.getBoundingClientRect();
  const ancho = _panel.offsetWidth;
  _panel.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - ancho / 2, window.innerWidth - ancho - 8))}px`;
  const abajo = window.innerHeight - r.bottom - 16;
  _panel.style.maxHeight = `${Math.max(160, Math.min(abajo, 420))}px`;
  _panel.style.top = `${r.bottom + 6}px`;
}

alTocarFormula((campo, pos) => abrirFormula(campo, pos));
