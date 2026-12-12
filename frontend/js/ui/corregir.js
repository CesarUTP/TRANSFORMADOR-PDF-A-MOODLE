/**
 * corregir.js — «Corregir con el celular»: pide el enlace al servidor y lo muestra como código QR.
 *
 * El servidor arma el enlace con las claves de la evaluación (/api/corregir_enlace); aquí solo se dibuja el QR y se ofrece
 * copiar el enlace. Nada se guarda: cada vez que se abre se vuelve a pedir, así siempre refleja lo que hay en el editor.
 */
import { apiFetch } from '../api.js';
import { abrirModal, cerrarModal } from './modales.js';
import { aSvg, codificar } from './qr-logica.js';
import { resumenDeEnlace } from './corregir-logica.js';
import { crearIconos } from '../util.js';

const $ = (id) => document.getElementById(id);
let enlace = '';
let aborto = null;

function mostrarError(texto) {
  $('corregir-cargando').hidden = true;
  $('corregir-listo').hidden = true;
  const e = $('corregir-error');
  e.hidden = !texto;
  e.textContent = texto || '';
}

/** Abre la ventana y pide el enlace de `cuerpo` (el mismo cuerpo que se enviaría a exportar). */
export async function abrirCorregir(cuerpo, detalleDeError) {
  enlace = '';
  aborto?.abort();
  aborto = new AbortController();
  $('btn-corregir-copiar').disabled = true;
  $('btn-corregir-copiar').textContent = 'Copiar enlace';
  mostrarError('');
  $('corregir-cargando').hidden = false;
  $('corregir-listo').hidden = true;
  abrirModal($('modal-corregir'), { foco: $('btn-corregir-ok') });
  crearIconos();
  try {
    const res = await apiFetch('/api/corregir_enlace', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo), signal: aborto.signal,
    });
    if (!res.ok) {
      let msg = 'No se pudo preparar el código. Inténtalo de nuevo.';
      try { msg = detalleDeError((await res.json()).detail, msg); } catch (_) { /* se queda el genérico */ }
      return mostrarError(typeof msg === 'string' ? msg : (msg.errors || []).join(' '));
    }
    pintar(await res.json());
  } catch (error) {
    if (error?.name !== 'AbortError') mostrarError('No se pudo preparar el código. Tu trabajo sigue intacto: inténtalo de nuevo.');
  }
}

function pintar(datos) {
  enlace = datos.url;
  $('corregir-cargando').hidden = true;
  $('corregir-listo').hidden = false;
  const qr = datos.cabe_en_qr ? codificar(enlace) : { error: true };
  $('corregir-qr').hidden = !!qr.error;
  $('corregir-largo').hidden = !qr.error;
  $('corregir-qr').innerHTML = qr.error ? '' : aSvg(qr);
  $('corregir-resumen').textContent = resumenDeEnlace(datos);
  const ul = $('corregir-avisos');
  ul.replaceChildren(...(datos.avisos || []).map((a) => { const li = document.createElement('li'); li.textContent = a; return li; }));
  $('btn-corregir-copiar').disabled = false;
}

async function copiar() {
  const b = $('btn-corregir-copiar');
  try { await navigator.clipboard.writeText(enlace); b.textContent = 'Enlace copiado'; } catch (_) { b.textContent = 'No se pudo copiar'; }
  setTimeout(() => { b.textContent = 'Copiar enlace'; }, 1800);
}

export function iniciarCorregir() {
  $('btn-corregir-copiar').addEventListener('click', copiar);
  for (const id of ['btn-corregir-cerrar', 'btn-corregir-ok']) $(id).addEventListener('click', () => { aborto?.abort(); cerrarModal($('modal-corregir')); });
}
