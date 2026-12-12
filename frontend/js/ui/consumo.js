/**
 * consumo.js — «Acerca de → Clave de Gemini»: cuánto ha consumido la IA (totales, gráfica por día y detalle).
 * Los datos los lleva el servidor local (backend/consumo.py).
 */
import { apiFetch } from '../api.js';
import { crearIconos, esc_html } from '../util.js';
import { confirmar } from './confirmar.js';
import { showToast } from './toast.js';
import { alturas, costoDeUso, dinero, etiquetaDePunto, fechaDeUso, lecturaDePunto, numero } from './consumo-logica.js';

const $ = id => document.getElementById(id);
const FILAS_DE_ENTRADA = 20;
let _datos = null;
let _todas = false;
let _pedido = 0;

const periodo = () => document.querySelector('input[name="consumo_periodo"]:checked')?.value || 'mes';

function _grafica(serie) {
  const barras = $('consumo-barras');
  const puntos = serie.puntos;
  const altos = alturas(puntos);
  const mayor = Math.max(0, ...puntos.map(p => p.costo));
  $('consumo-pie').textContent = serie.paso === 'mes' ? 'Costo por mes' : 'Costo por día';
  $('consumo-mayor').textContent = mayor > 0 ? dinero(mayor) : '';
  // Una sola parada de tabulador para toda la gráfica: dentro se anda con las flechas.
  const ultimoConUso = puntos.reduce((n, p, i) => (p.usos ? i : n), 0);
  barras.innerHTML = puntos.map((p, i) => `<button type="button" class="consumo-barra" tabindex="${i === ultimoConUso ? 0 : -1}"
    data-i="${i}" aria-label="${esc_html(lecturaDePunto(p))}"><span style="height:${altos[i]}%"></span></button>`).join('');
  $('consumo-desde').textContent = puntos.length ? etiquetaDePunto(puntos[0].fecha) : '';
  $('consumo-hasta').textContent = puntos.length > 1 ? etiquetaDePunto(puntos[puntos.length - 1].fecha) : '';
  _leer(ultimoConUso);
}

function _leer(i) {
  const punto = _datos?.serie.puntos[i];
  $('consumo-lectura').textContent = punto ? lecturaDePunto(punto) : '';
}

function _detalle() {
  const usos = _todas ? _datos.usos : _datos.usos.slice(0, FILAS_DE_ENTRADA);
  $('consumo-filas').innerHTML = usos.map(u => `<tr>
      <td data-titulo="Fecha">${esc_html(fechaDeUso(u.fecha))}</td>
      <th scope="row">${esc_html(u.evaluacion || 'Sin nombre')}</th>
      <td data-titulo="Tokens" class="num">${numero(u.entrada + u.salida)}</td>
      <td data-titulo="Costo" class="num">${esc_html(costoDeUso(u))}</td>
    </tr>`).join('');
  const faltan = _datos.usos.length - usos.length;
  const mas = $('consumo-mas');
  mas.hidden = faltan <= 0;
  mas.textContent = `Ver ${numero(faltan)} más`;
  $('consumo-recorte').hidden = faltan > 0 || !_datos.usos_sin_mostrar;
}

function _pintar() {
  const { total, clave_fin: fin, otras_claves: otras } = _datos;
  $('consumo-clave').textContent = fin ? `Con tu clave actual (termina en ····${fin}).` : 'Con todas las claves usadas.';
  $('consumo-otras').hidden = !otras;
  $('consumo-costo').textContent = total.sin_precio && !total.costo ? 'sin precio' : dinero(total.costo);
  $('consumo-usos').textContent = numero(total.usos);
  $('consumo-tokens').textContent = numero(total.entrada + total.salida);
  $('consumo-reparto').textContent = `${numero(total.entrada)} enviados y ${numero(total.salida)} recibidos`;
  $('consumo-sin-precio').hidden = !total.sin_precio;
  const hay = total.usos > 0;
  $('consumo-vacio').hidden = hay;
  $('consumo-contenido').hidden = !hay;
  // Se puede borrar aunque este periodo (o esta clave) no tenga nada que mostrar.
  $('consumo-borrar').hidden = !_datos.hay_registro;
  $('consumo-mas').hidden = true;
  if (!hay) return;
  _grafica(_datos.serie);
  _detalle();
}

/** Pide el consumo del periodo elegido y lo dibuja. */
export async function cargarConsumo() {
  const mio = ++_pedido;
  _todas = false;
  try {
    const res = await apiFetch(`/api/consumo?periodo=${periodo()}`);
    if (!res.ok) throw new Error(String(res.status));
    const datos = await res.json();
    if (mio !== _pedido) return;   // ya se pidió otro periodo
    _datos = datos;
    $('consumo-fallo').hidden = true;
    _pintar();
  } catch (_) {
    if (mio !== _pedido) return;
    $('consumo-fallo').hidden = false;
    $('consumo-vacio').hidden = true;
    $('consumo-contenido').hidden = true;
    $('consumo-mas').hidden = true;
    $('consumo-borrar').hidden = true;
  }
}

async function _borrar() {
  const si = await confirmar({
    titulo: 'Borrar el registro del consumo',
    mensaje: 'Se borran la gráfica y el detalle guardados en este equipo. No cambia lo que Google te haya cobrado.',
    confirmar: 'Borrar',
  });
  if (!si) return;
  try {
    const res = await apiFetch('/api/consumo', { method: 'DELETE' });
    if (!res.ok) throw new Error(String(res.status));
    await cargarConsumo();
  } catch (_) {
    showToast('No se pudo borrar el registro. Inténtalo de nuevo.', 'error');
  }
}

document.querySelectorAll('input[name="consumo_periodo"]').forEach(r => r.addEventListener('change', cargarConsumo));
$('consumo-mas').addEventListener('click', () => { _todas = true; _detalle(); });
$('consumo-borrar').addEventListener('click', _borrar);

const barras = $('consumo-barras');
for (const evento of ['pointerover', 'focusin']) {
  barras.addEventListener(evento, e => {
    const b = e.target.closest('.consumo-barra');
    if (b) _leer(Number(b.dataset.i));
  });
}
barras.addEventListener('keydown', e => {
  const b = e.target.closest('.consumo-barra');
  const paso = { ArrowLeft: -1, ArrowRight: 1, Home: -Infinity, End: Infinity }[e.key];
  if (!b || paso === undefined) return;
  e.preventDefault();
  const todas = [...barras.children];
  const destino = todas[Math.max(0, Math.min(todas.length - 1, Number(b.dataset.i) + paso))];
  todas.forEach(x => { x.tabIndex = x === destino ? 0 : -1; });
  destino.focus();
});
document.addEventListener('clave-cambiada', cargarConsumo);
crearIconos($('consumo'));
