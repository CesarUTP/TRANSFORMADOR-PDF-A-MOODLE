/**
 * barra-imagen.js — la pestaña «Imagen» de la cinta (3.34), que solo sale con una imagen elegida, igual que «Tabla»:
 * tamaño, posición, si va antes o después del enunciado, moverla a otra pregunta, quitarla y las medidas con que se
 * verá en Moodle.
 */
import { crearIconos } from '../util.js';
import { LUGARES, POSICIONES, TAMANOS, notaDeMedidas } from './imagen-logica.js';
import { ajustarImagen, imagenElegidaAhora, llenarDestinos, moverElegida, quitarElegida } from './imagenes.js';

let _barra = null;

const _boton = (que, valor, rotulo, dentro, nombre = '') =>
  `<button type="button" class="barra-boton${nombre ? ' barra-boton-valor' : ''}" data-${que}="${valor}" title="${rotulo}" aria-label="${nombre || rotulo}" aria-pressed="false">${dentro}</button>`;
const _grupo = (nombre, cuerpo) => `<div class="tabla-grupo" role="group" aria-label="${nombre}">${cuerpo}</div>`;
const _conTexto = (que, lista) => lista.map(([v, t, pista]) => _boton(que, v, pista, `<span class="barra-valor">${t}</span>`, t)).join('');
const _SEP = '<span class="barra-separador" role="separator" aria-orientation="vertical"></span>';

/** Pone al día los controles; devuelve si hay una imagen elegida. */
export function actualizarBarraImagen() {
  const im = _barra && imagenElegidaAhora();
  if (!im) return false;
  for (const que of ['tam', 'alin', 'lugar']) {
    _barra.querySelectorAll(`[data-${que}]`).forEach(b => b.setAttribute('aria-pressed', String(b.dataset[que] === im[que])));
  }
  // La de un enunciado compartido es de todas sus preguntas; y con una sola pregunta no hay a dónde.
  _barra.querySelector('.imagen-mover').hidden = im.delEnunciado || im.unica;
  const nota = im.medidas ? notaDeMedidas(im.medidas.ancho, im.medidas.alto, im.tam) : '';
  const p = _barra.querySelector('.imagen-nota');
  if (p.textContent !== nota) p.textContent = nota;
  return true;
}

export function iniciarBarraImagen(panel) {
  _barra = document.createElement('div');
  _barra.className = 'barra-imagen';
  _barra.innerHTML = `<div class="barra-fila" role="toolbar" aria-label="Imagen">${[
    _grupo('Tamaño', _conTexto('tam', TAMANOS)),
    _grupo('Posición', POSICIONES.map(([v, t, icono]) => _boton('alin', v, t, `<i data-lucide="${icono}" aria-hidden="true"></i>`)).join('')),
    _grupo('Respecto del enunciado', _conTexto('lugar', LUGARES)),
    _grupo('Mover o quitar', `<select class="tabla-lista imagen-mover" aria-label="Mover la imagen a otra pregunta" title="Mover a otra pregunta"><option value="">Mover a…</option></select>
      <button type="button" class="barra-boton barra-boton-valor barra-quita" data-quitar title="Quitar la imagen"><i data-lucide="trash-2" aria-hidden="true"></i><span class="barra-valor">Quitar</span></button>`),
  ].join(_SEP)}</div>
    <p class="imagen-nota" role="status"></p>`;
  panel.appendChild(_barra);
  crearIconos(_barra);
  _barra.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.quitar !== undefined) { quitarElegida(); return; }
    const que = ['tam', 'alin', 'lugar'].find(k => b.dataset[k] !== undefined);
    ajustarImagen(que, b.dataset[que]);
  });
  const mover = _barra.querySelector('.imagen-mover');
  ['pointerdown', 'focusin'].forEach(ev => mover.addEventListener(ev, () => llenarDestinos(mover)));
  mover.addEventListener('change', () => {
    const n = mover.value;
    mover.value = '';
    if (n !== '') moverElegida(Number(n));
  });
  return _barra.querySelector('.barra-fila');
}
