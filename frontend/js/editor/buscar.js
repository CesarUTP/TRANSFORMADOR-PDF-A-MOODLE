/**
 * buscar.js — «Buscar y reemplazar» en toda la evaluación (3.28): enunciados, opciones, parejas, espacios,
 * retroalimentaciones y enunciados compartidos. El formato se conserva y todo se puede deshacer de una vez.
 */
import { togglePanel } from './paneles.js';
import { abrirTarjeta } from './plegado.js';
import { ponerRico, ricoDe } from './campo-rico.js';
import { plano, reemplazarEnDoc, reemplazarEnTexto } from './texto-rico-logica.js';
import { huellaDeCampos, lugarDe, ubicarCajas } from './buscar-logica.js';
import { showToast } from '../ui/toast.js';

const TIPOS = ['.q-stem', '.compartido-texto', '.q-feedback', '.q-rubrica', '.q-opt', '.pair-left', '.pair-right', '.orden-texto',
  '.cloze-text-input', '.cloze-option-input', '.q-sa-answer'];
const CAMPOS = TIPOS.join(',');

let _ultimo = -1;          // el último campo al que llevó «Ver la siguiente»

const _el = id => document.getElementById(id);
const _datos = () => ({ buscar: _el('buscar-texto')?.value || '', por: _el('reemplazar-texto')?.value || '',
  distinguir: Boolean(_el('buscar-mayusculas')?.checked) });
const _campos = () => [...document.querySelectorAll('#editor-questions-container :is(' + CAMPOS + ')')].filter(c => !c.disabled);

/** El cambio de un campo sin aplicarlo: {valor, rico, n}. */
function _cambio(campo, { buscar, por, distinguir }) {
  const rico = campo.tagName === 'TEXTAREA' ? ricoDe(campo) : null;
  if (rico) {
    const { doc, n } = reemplazarEnDoc(rico, buscar, por, distinguir);
    return { valor: plano(doc), rico: doc, n };
  }
  const { texto, n } = reemplazarEnTexto(campo.value, buscar, por, distinguir);
  return { valor: texto, rico: null, n };
}

function _poner(campo, valor, rico) {
  campo.value = valor;
  if (rico) ponerRico(campo, rico);
  campo.dispatchEvent(new Event('input', { bubbles: true }));
  campo.dispatchEvent(new Event('change', { bubbles: true }));
}

function _coincidencias() {
  const datos = _datos();
  return _campos().map(campo => ({ campo, ..._cambio(campo, datos) })).filter(c => c.n);
}

function _contar() {
  const hallados = _coincidencias();
  const total = hallados.reduce((s, c) => s + c.n, 0);
  const cuenta = _el('buscar-cuenta');
  if (cuenta) {
    cuenta.textContent = !_datos().buscar ? '' : !total ? 'No está en la evaluación.'
      : `${total} ${total === 1 ? 'coincidencia' : 'coincidencias'}`;
  }
  for (const id of ['btn-reemplazar', 'btn-buscar-siguiente']) _el(id)?.setAttribute('aria-disabled', String(!total));
  return hallados;
}

export function toggleBuscar() {
  if (togglePanel('buscar-tool-panel', 'flex')) { _el('buscar-texto')?.focus(); _contar(); }
}

export function verSiguienteCoincidencia() {
  const hallados = _coincidencias();
  if (!hallados.length) return;
  _ultimo = (_ultimo + 1) % hallados.length;
  const { campo } = hallados[_ultimo];
  const tarjeta = campo.closest('.editor-card');
  if (tarjeta) abrirTarjeta(tarjeta);
  campo.closest('details')?.setAttribute('open', '');
  campo.focus({ preventScroll: true });
  (campo.closest('.editor-card, .grupo-compartido') || campo).scrollIntoView({ block: 'start', behavior: 'auto' });
}

/** Los campos agrupados por su pregunta (o por el enunciado que comparten): [{caja, campos, huella}]. */
function _cajas() {
  const cajas = new Map();
  for (const campo of _campos()) {
    const caja = campo.closest('.editor-card, .grupo-compartido');
    if (!cajas.has(caja)) cajas.set(caja, []);
    cajas.get(caja).push({ campo, sel: TIPOS.find(t => campo.matches(t)), texto: campo.value });
  }
  return [...cajas].map(([caja, campos]) => ({ caja, campos, huella: huellaDeCampos(campos) }));
}

/** Devuelve los campos a como estaban. Los que se editaron después no se tocan: dice cuántos fueron. */
function _deshacer(antes) {
  const cajas = _cajas();
  const donde = ubicarCajas(antes, cajas);
  const destinos = antes.map((a, i) => {
    if (a.campo.isConnected) return a.campo.value === a.puesto ? a.campo : null;
    return cajas[donde[i]]?.campos.filter(c => c.texto.trim())[a.lugar]?.campo || null;
  });
  destinos.forEach((campo, i) => { if (campo) _poner(campo, antes[i].valor, antes[i].rico); });
  const faltan = destinos.filter(d => !d).length;
  if (faltan) {
    showToast(faltan === antes.length ? 'No se pudo deshacer: esas preguntas cambiaron después.'
      : `${faltan} ${faltan === 1 ? 'texto cambió' : 'textos cambiaron'} después del reemplazo y no se ${faltan === 1 ? 'deshizo' : 'deshicieron'}.`, 'info');
  }
}

export function reemplazarTodo() {
  const hallados = _coincidencias();
  if (!hallados.length) return;
  const previos = new Map(hallados.map(({ campo }) => [campo, { valor: campo.value, rico: ricoDe(campo) }]));
  const total = hallados.reduce((s, c) => s + c.n, 0);
  hallados.forEach(({ campo, valor, rico }) => _poner(campo, valor, rico));
  const antes = _cajas().flatMap(({ caja, campos, huella }) => campos.flatMap((c, i) => (previos.has(c.campo)
    ? [{ ...previos.get(c.campo), campo: c.campo, puesto: c.campo.value, caja, huella, lugar: lugarDe(campos, i) }] : [])));
  _contar();
  showToast(`${total} ${total === 1 ? 'cambio hecho' : 'cambios hechos'}.`, 'success', {
    accion: { texto: 'Deshacer', alPulsar: () => {
      _deshacer(antes);
      _contar();
      return _el('buscar-texto');
    } },
  });
}

/** El panel se vuelve a crear con cada dibujo del editor: los eventos van en su caja, una sola vez. */
export function registrarBuscar(contenedor) {
  contenedor.addEventListener('input', e => { if (e.target.closest('#buscar-tool-panel')) { _ultimo = -1; _contar(); } });
  contenedor.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.id === 'buscar-texto') { e.preventDefault(); verSiguienteCoincidencia(); }
  });
}

export const panelDeBuscar = `
    <div id="buscar-tool-panel" class="collapsible-panel buscar-panel">
      <div class="buscar-campo">
        <label class="field-label" for="buscar-texto">Buscar</label>
        <input type="text" id="buscar-texto" class="form-input" autocomplete="off" spellcheck="false">
      </div>
      <div class="buscar-campo">
        <label class="field-label" for="reemplazar-texto">Reemplazar con</label>
        <input type="text" id="reemplazar-texto" class="form-input" autocomplete="off">
      </div>
      <div class="buscar-pie">
        <label class="buscar-mayusculas"><input type="checkbox" id="buscar-mayusculas"> Distinguir mayúsculas</label>
        <p id="buscar-cuenta" role="status"></p>
        <button type="button" id="btn-buscar-siguiente" class="btn btn-ghost btn-sm" data-accion="verSiguienteCoincidencia" aria-disabled="true">Ver la siguiente</button>
        <button type="button" id="btn-reemplazar" class="btn btn-primary btn-sm" data-accion="reemplazarTodo" aria-disabled="true">Reemplazar todo</button>
      </div>
    </div>`;
