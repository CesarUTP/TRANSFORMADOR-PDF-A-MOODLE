/**
 * corregir.js — «Calificar con el celular»: pide el enlace al servidor y lo muestra como código QR.
 *
 * El servidor arma el enlace con las claves de la evaluación (/api/corregir_enlace) y, si se eligen, las listas de los
 * grupos; aquí solo se dibuja el QR (o varios, si no cabe en uno) y se ofrece copiar el enlace. Nada se guarda: cada vez
 * que se abre se vuelve a pedir, así siempre refleja lo que hay en el editor.
 */
import { apiFetch } from '../api.js';
import { abrirModal, cerrarModal } from './modales.js';
import { aSvg, codificar } from './qr-logica.js';
import { gruposDeEntrada, resumenDeEnlace, rotuloDeCodigo } from './corregir-logica.js';
import { crearIconos } from '../util.js';

const $ = (id) => document.getElementById(id);
let codigos = [];        // los códigos QR de esta vez: [{url, clave, lista, parte}]
let entero = '';         // el enlace completo, para copiarlo cuando la evaluación va en partes
let cual = 0;            // el que se está mostrando
let aborto = null;
let pedido = null;       // {cuerpo, detalleDeError}

/** Lo que no conviene proyectar: las respuestas y, si va, la lista de estudiantes. */
function avisarQueEsSecreto() {
  const conLista = !!$('corregir-grupos-lista').querySelector('input:checked');
  $('corregir-secreto').textContent = `No proyectes este código: contiene las respuestas${conLista ? ' y la lista de estudiantes' : ''}.`;
}

function mostrarError(texto) {
  $('corregir-cargando').hidden = true;
  $('corregir-listo').hidden = true;
  const e = $('corregir-error');
  e.hidden = !texto;
  e.textContent = texto || '';
}

/** Abre la ventana y pide el enlace de `cuerpo` (el mismo cuerpo que se enviaría a exportar). `materiaId` marca de
 *  entrada las listas de sus grupos. */
export async function abrirCorregir(cuerpo, detalleDeError, materiaId = null) {
  pedido = { cuerpo, detalleDeError };
  $('corregir-grupos').hidden = true;
  $('corregir-grupos-lista').replaceChildren();
  abrirModal($('modal-corregir'), { foco: $('btn-corregir-ok') });
  crearIconos();
  mostrarCargando();
  await listarGrupos(materiaId);
  await pedirEnlace();
}

function mostrarCargando() {
  codigos = [];
  $('btn-corregir-copiar').disabled = true;
  $('btn-corregir-copiar').textContent = 'Copiar enlace';
  mostrarError('');
  $('corregir-cargando').hidden = false;
  $('corregir-listo').hidden = true;
}

async function listarGrupos(materiaId) {
  let todos = [];
  try {
    const res = await apiFetch('/api/grupos');
    if (res.ok) todos = await res.json();
  } catch (_) { /* sin grupos: la evaluación igual se puede corregir */ }
  const grupos = gruposDeEntrada(todos, materiaId);
  $('corregir-grupos-lista').replaceChildren(...grupos.map((g) => {
    const casilla = Object.assign(document.createElement('input'), { type: 'checkbox', value: String(g.id), checked: g.marcado });
    casilla.addEventListener('change', () => { mostrarCargandoDeCodigo(); pedirEnlace(); });
    const rotulo = document.createElement('label');
    rotulo.className = 'corregir-grupo';
    rotulo.append(casilla, Object.assign(document.createElement('span'), { textContent: g.rotulo }));
    return rotulo;
  }));
  $('corregir-grupos').hidden = !grupos.length;
}

/** Se cambió la lista elegida: el código de antes ya no vale, pero las casillas siguen a la vista. */
function mostrarCargandoDeCodigo() {
  codigos = [];
  $('btn-corregir-copiar').disabled = true;
  $('corregir-qr').innerHTML = '';
  $('corregir-pasador').hidden = true;
}

async function pedirEnlace() {
  const { cuerpo, detalleDeError } = pedido;
  aborto?.abort();
  aborto = new AbortController();
  const grupos = [...$('corregir-grupos-lista').querySelectorAll('input:checked')].map((c) => Number(c.value));
  try {
    const res = await apiFetch('/api/corregir_enlace', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...cuerpo, grupos }), signal: aborto.signal,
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

function pintarCodigo() {
  const c = codigos[cual];
  const qr = c.url.split('#')[1].length <= 2000 ? codificar(c.url) : { error: true };
  $('corregir-qr').hidden = !!qr.error;
  $('corregir-largo').hidden = !qr.error;
  $('corregir-qr').innerHTML = qr.error ? '' : aSvg(qr);
  $('corregir-pasador').hidden = codigos.length < 2;
  $('corregir-cual').textContent = rotuloDeCodigo(codigos, cual);
  $('btn-corregir-antes').disabled = cual === 0;
  $('btn-corregir-despues').disabled = cual === codigos.length - 1;
  $('btn-corregir-copiar').textContent = 'Copiar enlace';
  $('btn-corregir-copiar').disabled = false;
}

function pintar(datos) {
  codigos = datos.codigos;
  entero = datos.url;
  cual = 0;
  avisarQueEsSecreto();
  $('corregir-cargando').hidden = true;
  $('corregir-listo').hidden = false;
  pintarCodigo();
  $('corregir-resumen').textContent = resumenDeEnlace(datos);
  const ul = $('corregir-avisos');
  ul.replaceChildren(...(datos.avisos || []).map((a) => { const li = document.createElement('li'); li.textContent = a; return li; }));
}

async function copiar() {
  const b = $('btn-corregir-copiar');
  const c = codigos[cual];
  try { await navigator.clipboard.writeText((c?.parte ? entero : c?.url) || ''); b.textContent = 'Enlace copiado'; } catch (_) { b.textContent = 'No se pudo copiar'; }
  setTimeout(() => { b.textContent = 'Copiar enlace'; }, 1800);
}

export function iniciarCorregir() {
  $('btn-corregir-copiar').addEventListener('click', copiar);
  $('btn-corregir-antes').addEventListener('click', () => { cual = Math.max(0, cual - 1); pintarCodigo(); });
  $('btn-corregir-despues').addEventListener('click', () => { cual = Math.min(codigos.length - 1, cual + 1); pintarCodigo(); });
  for (const id of ['btn-corregir-cerrar', 'btn-corregir-ok']) $(id).addEventListener('click', () => { aborto?.abort(); cerrarModal($('modal-corregir')); });
}
