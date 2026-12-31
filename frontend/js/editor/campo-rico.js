/**
 * campo-rico.js — los textos del editor con formato a la vista (3.28).
 *
 * Cada <textarea> del editor SIGUE siendo el campo de verdad: guarda el texto simple en `.value` y, si tiene
 * formato, el documento en `data-rico`. Encima se dibuja su versión con formato, y al entrar en ella se monta el
 * editor. Así todo lo que ya leía o escribía esos campos (validaciones, borrador, IA, «Deshacer») sigue igual:
 *  - escribir en el editor actualiza `.value` y `data-rico` y lanza `input` en el textarea;
 *  - asignar `textarea.value` desde el código repinta; el formato se quita solo si el texto cambió, y vuelve si
 *    se restaura el texto de antes (así «Deshacer» recupera los dos);
 *  - `textarea.focus()`, `.scrollIntoView()` y `.selectionStart` apuntan al campo visible.
 */
import { PM, MODOS, aPM, dePM, crearEstado, esquema, separarCeldas } from './rico-pm.js';
import { coincide, desdePlano, plano, tieneFormato, validar } from './texto-rico-logica.js';
import { esc_html } from '../util.js';

// Clase del textarea → qué se puede escribir en él. La columna B, las respuestas y las opciones de los espacios
// no llevan formato: Moodle las muestra como texto simple.
const CLASES = {
  'q-stem': 'completo', 'compartido-texto': 'completo', 'q-feedback': 'completo', 'q-rubrica': 'marcas',
  'q-opt': 'opcion', 'pair-left': 'linea', 'orden-texto': 'linea', 'cloze-text-input': 'cloze',
};
const SELECTOR = Object.keys(CLASES).map(c => `textarea.${c}`).join(',');
const _nativo = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value');

const _campos = new WeakMap();     // textarea → CampoRico
let _abrirFormula = null;          // lo registra formulas.js
const _montados = new Set();
const _oyentes = new Set();
let _activo = null;

/** El campo en el que está escribiendo el docente (o el último, mientras usa la barra), o null. */
export function campoActivo() {
  return _activo && _activo.view && _activo.caja.isConnected ? _activo : null;
}
/** `fn` se llama cuando cambia el campo activo o su selección (lo usa la barra de formato). */
export function alCambiarCampo(fn) { _oyentes.add(fn); }
const _avisar = () => _oyentes.forEach(fn => fn(campoActivo()));

/** `fn(campo, pos)` abre el editor de la fórmula que está en `pos`. */
export function alTocarFormula(fn) { _abrirFormula = fn; }

/** El documento guardado en un textarea, si sigue correspondiendo a su texto. */
export function ricoDe(ta) {
  if (!ta?.dataset.rico) return null;
  let doc = null;
  try { doc = validar(JSON.parse(ta.dataset.rico)); } catch (e) { return null; }
  return doc && tieneFormato(doc) && coincide(doc, ta.value) ? doc : null;
}

/** Guarda en un textarea su texto y su formato de una vez (lo usan las pantallas que rearman campos). */
export function ponerRico(ta, doc) {
  if (doc && tieneFormato(doc)) ta.dataset.rico = JSON.stringify(doc);
  else delete ta.dataset.rico;
  _campos.get(ta)?.repintar();
}

class CampoRico {
  constructor(ta) {
    this.ta = ta;
    this.modo = CLASES[[...ta.classList].find(c => CLASES[c])];
    this.view = null;
    this.antes = [];            // [texto, rico] de lo que se reemplazó desde fuera, para «Deshacer»
    this.caja = document.createElement('div');
    ta.before(this.caja);
    this.copiarEstado();
    ta.classList.add('cr-oculto');

    Object.defineProperty(ta, 'value', {
      configurable: true,
      get: () => _nativo.get.call(ta),
      set: v => {
        const previo = _nativo.get.call(ta);
        _nativo.set.call(ta, v);
        if (_nativo.get.call(ta) !== previo) this.cambioDeFuera(previo);
      },
    });
    Object.defineProperty(ta, 'selectionStart', { configurable: true, get: () => this.posicion() });
    ta.focus = opciones => this.enfocar(opciones);
    ta.scrollIntoView = opciones => this.caja.scrollIntoView(opciones);

    this.observador = new MutationObserver(() => this.copiarEstado());
    this.observador.observe(ta, { attributes: true, attributeFilter: ['class', 'placeholder', 'aria-label', 'aria-invalid'] });
    this.repintar();
  }

  /** La caja lleva las clases de estado del textarea (respuesta correcta, error) y «cr-de-…» según qué es. */
  copiarEstado() {
    const clases = [...this.ta.classList].filter(c => c !== 'cr-oculto' && c !== 'form-input' && c !== 'single-line');
    const nuevas = ['cr-campo', `cr-modo-${this.modo}`, ...clases.map(c => (CLASES[c] ? `cr-de-${c}` : c))].join(' ');
    if (this.caja.className.replace(/ cr-vacio/, '') !== nuevas) {
      const vacio = this.caja.classList.contains('cr-vacio');
      this.caja.className = nuevas + (vacio ? ' cr-vacio' : '');
    }
  }

  nombre() {
    return this.ta.getAttribute('aria-label')
      || (this.ta.id && this.ta.ownerDocument.querySelector(`label[for="${this.ta.id}"]`)?.textContent.trim()) || 'Texto';
  }

  doc() { return ricoDe(this.ta) || desdePlano(this.ta.value); }

  atributos() {
    const a = { class: 'cr-texto', role: 'textbox', 'aria-label': this.nombre(), 'data-pista': this.ta.getAttribute('placeholder') || '' };
    if (MODOS[this.modo].enter) a['aria-multiline'] = 'true';
    return a;
  }

  repintar() {
    this.caja.classList.toggle('cr-vacio', !this.ta.value);
    this.caja.style.setProperty('--cr-renglones', this.ta.getAttribute('rows') || '1');
    if (this.view) {
      const nuevo = aPM(this.modo, this.doc());
      if (!nuevo.eq(this.view.state.doc)) {
        this.view.dispatch(this.view.state.tr.replaceWith(0, this.view.state.doc.content.size, nuevo.content).setMeta('externo', true));
      }
      return;
    }
    // Sin editor montado: el mismo marcado que dibujaría, para que al entrar no salte nada.
    const vista = document.createElement('div');
    Object.entries(this.atributos()).forEach(([k, v]) => vista.setAttribute(k, v));
    vista.classList.add('ProseMirror');
    vista.tabIndex = 0;
    const serial = PM.DOMSerializer.fromSchema(esquema(this.modo));
    vista.appendChild(serial.serializeFragment(aPM(this.modo, this.doc()).content));
    vista.querySelectorAll('p:empty, code:empty, td:empty, th:empty').forEach(el => el.appendChild(document.createElement('br')));
    vista.addEventListener('pointerdown', e => {
      if (e.button !== 0) return;
      e.preventDefault();
      // Un clic en una fórmula la abre ya la primera vez, sin tener que entrar antes al campo.
      const formula = e.target.closest('.cr-formula');
      const cual = formula ? [...vista.querySelectorAll('.cr-formula')].indexOf(formula) : -1;
      this.montar({ left: e.clientX, top: e.clientY });
      if (cual >= 0) this.abrirFormula(cual);
    });
    // Con Tab: al montar, el editor recibe el foco sin mover la página y el campo podía quedar fuera de la vista.
    vista.addEventListener('focus', () => { this.montar(); this.caja.scrollIntoView({ block: 'nearest' }); });
    // Con ratón, el editor se monta al pasar por encima, ANTES del clic: si se montaba con el clic, ese primer gesto se
    // perdía y arrastrar para sombrear (o un doble clic en una palabra) no hacía nada hasta el segundo intento.
    vista.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse' && !e.buttons) this.preparar(); });
    this.caja.replaceChildren(vista);
  }

  /** Abre el editor de la fórmula número `n` del campo. */
  abrirFormula(n) {
    let i = 0, donde = null;
    this.view.state.doc.descendants((nodo, pos) => {
      if (donde === null && nodo.type.name === 'formula' && i++ === n) donde = pos;
    });
    if (donde !== null) _abrirFormula?.(this, donde);
  }

  /** Crea el editor del campo sin tomar el foco. */
  preparar() {
    if (this.view) return;
    const estadoInicial = crearEstado(this.modo, this.doc());
    this.caja.replaceChildren();
    this.view = new PM.EditorView(this.caja, {
      state: estadoInicial,
      attributes: () => this.atributos(),
      dispatchTransaction: tr => {
        this.view.updateState(this.view.state.apply(tr));
        if (tr.docChanged && !tr.getMeta('externo')) this.escribir();
        if (_activo === this) _avisar();
      },
      handleClickOn: (_view, _pos, nodo, nodoPos, _e, directo) => {
        if (nodo.type.name !== 'formula' || !directo) return false;
        _abrirFormula?.(this, nodoPos);
        return true;
      },
      handleKeyDown: (view, e) => {
        const { node, from } = view.state.selection;
        if (e.key !== 'Enter' || node?.type.name !== 'formula') return false;
        e.preventDefault();
        _abrirFormula?.(this, from);
        return true;
      },
      transformPastedHTML: separarCeldas,
      transformPastedText: texto => (this.modo === 'linea' ? texto.replace(/\s*[\r\n]+\s*/g, ' ') : texto),
      handlePaste: (view, e) => {
        if (this.modo !== 'linea') return false;
        const texto = e.clipboardData?.getData('text/plain');
        if (!texto) return false;
        view.dispatch(view.state.tr.insertText(texto.replace(/\s*[\r\n]+\s*/g, ' ')).scrollIntoView());
        return true;
      },
      handleDOMEvents: {
        focus: () => { _activo = this; this.alEntrar = this.ta.value; _avisar(); return false; },
        blur: () => {
          if (this.alEntrar !== this.ta.value) this.ta.dispatchEvent(new Event('change', { bubbles: true }));
          this.alEntrar = this.ta.value;
          return false;
        },
      },
    });
    _montados.add(this);
    this.view.dispatch(this.view.state.tr.setSelection(PM.Selection.atEnd(this.view.state.doc)));
  }

  montar(donde) {
    if (this.view) { this.view.focus(); return; }
    this.preparar();
    const pos = donde && this.view.posAtCoords(donde);
    if (pos) this.view.dispatch(this.view.state.tr.setSelection(PM.TextSelection.near(this.view.state.doc.resolve(pos.pos))));
    this.view.focus();
  }

  enfocar(opciones) {
    if (!this.caja.isConnected) return;
    if (!opciones?.preventScroll) this.caja.scrollIntoView({ block: 'nearest' });
    this.montar();
  }

  /** El cursor como posición del texto simple (lo usa «Insertar espacio» de Completar). */
  posicion() {
    if (!this.view) return this.ta.value.length;
    const { from } = this.view.state.selection;
    return plano(dePM(this.view.state.doc.cut(0, from))).length;
  }

  escribir() {
    const doc = dePM(this.view.state.doc);
    const texto = plano(doc);
    _nativo.set.call(this.ta, texto);
    if (tieneFormato(doc)) this.ta.dataset.rico = JSON.stringify(doc);
    else delete this.ta.dataset.rico;
    this.caja.classList.toggle('cr-vacio', !texto);
    this.ta.dispatchEvent(new Event('input', { bubbles: true }));
  }

  cambioDeFuera(textoPrevio) {
    const previo = this.ta.dataset.rico;
    if (previo) {
      this.antes.push([textoPrevio, previo]);
      if (this.antes.length > 8) this.antes.shift();
    }
    if (!ricoDe(this.ta)) {
      const guardado = this.antes.findLast(([t]) => t.trim() === this.ta.value.trim());
      if (guardado) this.ta.dataset.rico = guardado[1];
      else delete this.ta.dataset.rico;
    }
    this.repintar();
  }

  soltar() {
    this.view?.destroy();
    this.view = null;
    this.observador.disconnect();
    _montados.delete(this);
    if (_activo === this) _activo = null;
  }
}

/** El atributo `data-rico` para el HTML de una tarjeta; vacío si el documento no sirve o no dice nada. */
export function atributoRico(doc) {
  const d = doc ? validar(doc) : null;
  return d && tieneFormato(d) ? ` data-rico="${esc_html(JSON.stringify(d))}"` : '';
}

/** Pone la vista con formato a cada texto del editor que aún no la tenga. */
export function prepararCamposRicos(raiz) {
  for (const c of _montados) if (!c.caja.isConnected) c.soltar();
  raiz.querySelectorAll(SELECTOR).forEach(ta => {
    if (ta.disabled || _campos.has(ta)) return;
    const tenia = document.activeElement === ta;
    const campo = new CampoRico(ta);
    _campos.set(ta, campo);
    if (tenia) campo.montar();
  });
  _avisar();
}

/** Los campos que aparezcan después (otra opción, otro espacio, otra pareja) se preparan solos. */
export function registrarCamposRicos(contenedor) {
  new MutationObserver(cambios => {
    if (cambios.some(c => [...c.addedNodes].some(n => n.nodeType === 1 && (n.matches(SELECTOR) || n.querySelector(SELECTOR))))) {
      prepararCamposRicos(contenedor);
    }
  }).observe(contenedor, { childList: true, subtree: true });
  // Un clic en el rótulo («Enunciado») entra al campo.
  contenedor.addEventListener('click', e => {
    const rotulo = e.target.closest('label[for]');
    const campo = rotulo && _campos.get(document.getElementById(rotulo.htmlFor));
    if (campo) { e.preventDefault(); campo.enfocar(); }
  });
  // Al pasar a otra cosa que no sea la barra de formato, ya no hay campo activo.
  document.addEventListener('focusin', e => {
    if (_activo && !_activo.caja.contains(e.target) && !e.target.closest?.('.barra-formato, #modal-formula, [popover]')) { _activo = null; _avisar(); }
  });
}
