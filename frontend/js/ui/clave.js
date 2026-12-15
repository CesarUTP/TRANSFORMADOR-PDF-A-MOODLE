/**
 * clave.js — la clave de la API de Gemini de cada docente.
 *
 * No se pide al abrir: «Crear desde cero» y «Editar un Moodle XML» no usan IA. Se pide la primera vez
 * que algo la necesita (pedirClaveSiFalta: convertir un documento o una ayuda con IA) y, guardada, esa acción
 * sigue sola. El mismo modal se abre desde «Acerca de → Clave de Gemini» para cambiarla o quitarla; allí se
 * explica cómo obtenerla gratis, se abre Google AI Studio y se comprueba con Google antes de guardarla.
 *
 * La clave nunca vuelve al navegador: el backend solo informa si hay una
 * y sus 4 últimos caracteres.
 */
import { apiFetch } from '../api.js';
import { abrirModal, cerrarModal } from './modales.js';
import { confirmar } from './confirmar.js';
import { showToast } from './toast.js';
import { abrirEnlaceExterno, crearIconos } from '../util.js';

const modal = document.getElementById('modal-apikey');
const titleText = document.getElementById('apikey-title-text');
const closeBtn = document.getElementById('btn-close-apikey');
const current = document.getElementById('apikey-current');
const currentDetail = document.getElementById('apikey-current-detail');
const form = document.getElementById('apikey-form');
const input = document.getElementById('apikey-input');
const inputLabel = document.getElementById('apikey-input-label');
const errorEl = document.getElementById('apikey-error');
const saveBtn = document.getElementById('btn-apikey-save');
const saveLabel = document.getElementById('btn-apikey-save-label');
const revealBtn = document.getElementById('btn-apikey-reveal');

let _estado = { configurada: false };
let _motivo = '';                 // qué acción está esperando la clave ('' = abierto desde «Acerca de»)
let _alResolver = null;           // la promesa de pedirClaveSiFalta
let _comprobando = false;         // hay una pedirClaveSiFalta preguntando si hay clave

// Lo que se lee arriba del modal, según por qué se abrió (textos fijos, sin datos de nadie).
const INTRO = {
  '': 'Cátedra usa la IA de Google (Gemini) para convertir documentos y en sus ayudas. Necesita tu propia <strong>clave de Gemini</strong>, que se consigue <strong>gratis</strong> en un par de minutos.',
  convertir: 'Para convertir tu documento, Cátedra usa la IA de Google (Gemini) con tu propia <strong>clave</strong>: es <strong>gratis</strong> y se consigue en un par de minutos.',
  ayuda: 'Esta ayuda usa la IA de Google (Gemini) con tu propia <strong>clave</strong>: es <strong>gratis</strong> y se consigue en un par de minutos.',
};

// En el inicio se dice antes de empezar que convertir necesita la clave.
function _pintarAviso() {
  const nota = document.getElementById('inicio-clave-nota');
  if (nota) nota.hidden = !!_estado.configurada;
}

async function _pedirEstado() {
  const res = await apiFetch('/api/api-key');
  if (!res.ok) throw new Error('estado');
  _estado = await res.json();
  _pintarAviso();
  return _estado;
}

function _mostrarError(msg) {
  errorEl.textContent = msg;
  errorEl.hidden = !msg;
  form.classList.toggle('has-error', !!msg);
  input.setAttribute('aria-invalid', msg ? 'true' : 'false');
}

function _ocupado(si) {
  saveBtn.disabled = si;
  input.readOnly = si;
  if (si) {
    saveBtn.setAttribute('aria-busy', 'true');
    saveLabel.innerHTML = '<i data-lucide="loader-2" style="width:16px;height:16px;vertical-align:-3px;margin-right:6px;animation:spinSlow 0.8s linear infinite;"></i>Comprobando con Google…';
    crearIconos(saveLabel);
  } else {
    saveBtn.removeAttribute('aria-busy');
    saveLabel.textContent = _motivo ? 'Guardar y continuar' : _estado.configurada ? 'Guardar la nueva clave' : 'Guardar la clave';
  }
}

function _ocultarClave() {
  input.type = 'password';
  revealBtn.setAttribute('aria-pressed', 'false');
  revealBtn.setAttribute('aria-label', 'Mostrar la clave');
  revealBtn.title = 'Mostrar la clave';
  document.getElementById('apikey-eye').style.display = '';
  document.getElementById('apikey-eye-off').style.display = 'none';
}

// Responde (una sola vez) a quien está esperando la clave.
function _resolver(hayClave) {
  const f = _alResolver;
  _alResolver = null;
  _motivo = '';
  if (f) f(hayClave);
}

function _abrir() {
  titleText.textContent = _motivo ? 'Conecta tu clave de Gemini' : 'Clave de Gemini';
  document.getElementById('apikey-intro').innerHTML = INTRO[_motivo];
  current.hidden = !_estado.configurada;
  if (_estado.configurada) {
    currentDetail.textContent = _estado.origen === 'entorno'
      ? `Termina en ····${_estado.final}. Viene de un archivo .env (modo desarrollo).`
      : `Termina en ····${_estado.final}. Para cambiarla, pega una nueva abajo.`;
  }
  // Los pasos para conseguirla, abiertos solo si todavía no hay ninguna.
  document.getElementById('apikey-pasos').open = !_estado.configurada;
  inputLabel.textContent = _estado.configurada ? 'Pega aquí la nueva clave' : 'Pega aquí tu clave';
  input.value = '';
  _ocultarClave();
  _mostrarError('');
  _ocupado(false);
  modal.querySelector('.modal-body').scrollTop = 0;
  abrirModal(modal, { foco: input, onClose: () => _resolver(false) });
}

/** Al arrancar: solo se mira si hay clave, para avisarlo en el inicio. No se abre nada. */
export async function revisarClaveAlIniciar() {
  try { await _pedirEstado(); } catch (_) { /* la conversión avisará si falta */ }
}

/**
 * Antes de una acción con IA (`motivo`: "convertir" o "ayuda"). Si hay clave responde que sí; si no, abre el
 * modal y responde cuando se guarda (true) o se cierra (false). Si no se puede saber, deja pasar: el servidor
 * dirá qué falta.
 */
export async function pedirClaveSiFalta(motivo) {
  // Un doble clic mientras se comprueba no arranca la acción dos veces (gastaría la cuota dos veces).
  if (_comprobando) return false;
  _comprobando = true;
  try { await _pedirEstado(); } catch (_) { return true; } finally { _comprobando = false; }
  if (_estado.configurada) return true;
  _resolver(false);
  return new Promise(resolve => {
    _alResolver = resolve;
    _motivo = motivo;
    _abrir();
  });
}

/** Desde «Acerca de → Clave de Gemini». */
export async function abrirAjustesClave() {
  try { await _pedirEstado(); } catch (_) { /* se abre con el último estado conocido */ }
  _motivo = '';
  _abrir();
}

export function cerrarAjustesClave() {
  cerrarModal(modal);
}

// ── Eventos ─────────────────────────────────────────────────────────────
closeBtn.addEventListener('click', cerrarAjustesClave);
modal.addEventListener('click', e => { if (e.target === modal) cerrarAjustesClave(); });

// Los enlaces se abren en el navegador del sistema (ver abrirEnlaceExterno).
modal.querySelectorAll('[data-url]').forEach(btn => {
  btn.addEventListener('click', () => abrirEnlaceExterno(btn.dataset.url));
});

revealBtn.addEventListener('click', () => {
  const ver = input.type === 'password';
  input.type = ver ? 'text' : 'password';
  revealBtn.setAttribute('aria-pressed', ver ? 'true' : 'false');
  const label = ver ? 'Ocultar la clave' : 'Mostrar la clave';
  revealBtn.setAttribute('aria-label', label);
  revealBtn.title = label;
  document.getElementById('apikey-eye').style.display = ver ? 'none' : '';
  document.getElementById('apikey-eye-off').style.display = ver ? '' : 'none';
  input.focus();
});

input.addEventListener('input', () => { if (!errorEl.hidden) _mostrarError(''); });

form.addEventListener('submit', async e => {
  e.preventDefault();
  if (saveBtn.disabled) return;
  const clave = input.value.replace(/\s+/g, '');
  if (!clave) {
    _mostrarError('Pega tu clave en el cuadro de texto.');
    input.focus();
    return;
  }
  const eraPrimeraVez = !_estado.configurada;
  _mostrarError('');
  _ocupado(true);
  try {
    const res = await apiFetch('/api/api-key', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ clave }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      _ocupado(false);
      _mostrarError(typeof data.detail === 'string' ? data.detail : 'No se pudo guardar la clave. Inténtalo otra vez.');
      input.focus();
      input.select();
      return;
    }
    _estado = data;
    input.value = '';
    _pintarAviso();
    document.dispatchEvent(new CustomEvent('clave-cambiada'));
    showToast(eraPrimeraVez ? 'Clave guardada' : 'Clave actualizada', 'success');
    _resolver(true);          // antes de cerrar: cerrar sin guardar respondería «no»
    cerrarModal(modal);
  } catch (_) {
    _ocupado(false);
    _mostrarError('No se pudo conectar con la aplicación. Ciérrala y vuelve a abrirla.');
  }
});

document.getElementById('btn-apikey-delete').addEventListener('click', async () => {
  const ok = await confirmar({
    titulo: '¿Quitar la clave de Gemini?',
    mensaje: 'Se borrará de este equipo. Para volver a convertir evaluaciones tendrás que pegar una clave otra vez.',
    confirmar: 'Quitar clave',
    cancelar: 'Cancelar',
  });
  if (!ok) return;
  try {
    const res = await apiFetch('/api/api-key', { method: 'DELETE' });
    if (!res.ok) throw new Error('delete');
    _estado = await res.json();
    showToast('Clave quitada de este equipo', 'info');
    _pintarAviso();
    document.dispatchEvent(new CustomEvent('clave-cambiada'));
    _abrir();
  } catch (_) {
    showToast('No se pudo quitar la clave', 'error');
  }
});
