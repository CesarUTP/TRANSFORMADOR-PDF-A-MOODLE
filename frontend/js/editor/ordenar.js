/**
 * ordenar.js — la lista de una pregunta de «Ordenar» en su tarjeta: subir, bajar, arrastrar, agregar y quitar.
 *
 * La lista ES la respuesta: se lee de arriba abajo. Si el documento no decía el orden, sale sin números y no cuenta hasta
 * que el docente pulse «Este es el orden correcto» (data-fijado). Arrastrar es un extra: todo se hace con los botones.
 */
import { LETRAS, MAX_ELEMENTOS, MIN_ELEMENTOS, destinoDe, filasDe, renglonesPegados } from './ordenar-logica.js';
import { atributoRico } from './campo-rico.js';
import { autoGrowTextareas } from './altos.js';
import { notificar } from '../estado.js';
import { showToast } from '../ui/toast.js';
import { crearIconos, esc_html, prefersReducedMotion } from '../util.js';

const _filas = lista => [...lista.querySelectorAll('.orden-fila')];
const _icono = n => `<i data-lucide="${n}" aria-hidden="true"></i>`;

function _filaHtml({ letra, texto }, rico) {
  return `<li class="orden-fila" data-letra="${esc_html(letra)}">
    <span class="orden-asa" title="Arrastra para moverlo" aria-hidden="true"><i data-lucide="grip-vertical"></i></span>
    <span class="orden-num" aria-hidden="true"></span>
    <textarea class="orden-texto form-input single-line" rows="1" placeholder="Escribe el elemento"${atributoRico(rico)}>\n${esc_html(texto)}</textarea>
    <span class="orden-botones">
      <button type="button" class="btn btn-icon orden-subir" data-accion="subirElemento" data-este title="Subir">${_icono('arrow-up')}</button>
      <button type="button" class="btn btn-icon orden-bajar" data-accion="bajarElemento" data-este title="Bajar">${_icono('arrow-down')}</button>
      <button type="button" class="btn btn-icon btn-danger-text orden-quitar" data-accion="quitarElemento" data-este title="Quitar el elemento">${_icono('trash-2')}</button>
    </span>
  </li>`;
}

export function ordenarHtml(q, i, keyInfo) {
  const { filas, fijado } = filasDe(q.data.items || {}, keyInfo);
  return `<div class="sec orden-caja" role="group" aria-labelledby="orden-rotulo-${i}">
    <p class="field-label" id="orden-rotulo-${i}">Elementos <span class="sec-ayuda"></span></p>
    <ol class="orden-lista"${fijado ? ' data-fijado="1"' : ''}>${filas.map(f => _filaHtml(f, q.data.rico?.items?.[f.letra])).join('')}</ol>
    <div class="orden-fijar">
      <p>${_icono('info')} El orden correcto está sin confirmar. Pon cada elemento en su lugar y confírmalo.</p>
      <button type="button" class="btn btn-primary btn-sm" data-accion="fijarOrden" data-este>${_icono('check')} Este es el orden correcto</button>
    </div>
    <button type="button" class="btn btn-ghost btn-sm orden-agregar" data-accion="agregarElemento" data-este>${_icono('plus')} Agregar elemento</button>
    <p class="card-note">El estudiante los ve mezclados. Moodle da puntos por cada elemento que quede en su lugar.</p>
  </div>`;
}

/** Números, letras seguidas, nombres para el lector de pantalla y botones apagados, según cómo quedó la lista. */
function _poner(lista) {
  const filas = _filas(lista), n = filas.length;
  const fijado = lista.dataset.fijado === '1';
  [...filas].sort((a, b) => (a.dataset.letra < b.dataset.letra ? -1 : 1)).forEach((f, k) => { f.dataset.letra = LETRAS[k]; });
  filas.forEach((f, k) => {
    f.querySelector('.orden-num').textContent = fijado ? k + 1 : '';
    f.querySelector('.orden-texto').setAttribute('aria-label', `Elemento ${k + 1} de ${n}`);
    const boton = (sel, texto, activo) => {
      const b = f.querySelector(sel);
      b.disabled = !activo;
      b.setAttribute('aria-label', `${texto} el elemento ${k + 1}`);
    };
    boton('.orden-subir', 'Subir', k > 0);
    boton('.orden-bajar', 'Bajar', k < n - 1);
    boton('.orden-quitar', 'Quitar', n > MIN_ELEMENTOS);
  });
  const caja = lista.closest('.orden-caja');
  caja.querySelector('.sec-ayuda').textContent = fijado ? 'en su orden correcto, de arriba abajo' : 'ponlos en su orden, de arriba abajo';
  caja.querySelector('.orden-fijar').hidden = fijado;
  caja.querySelector('.orden-agregar').hidden = n >= MAX_ELEMENTOS;
}

/** Deja listas las de un editor recién dibujado. */
export function prepararOrdenar(raiz) { raiz.querySelectorAll('.orden-lista').forEach(_poner); }

const _cambio = lista => { _poner(lista); notificar('orden de los elementos'); };

// ── Decirlo al lector de pantalla ─────────────────────────────────────────
let _anuncio = null, _turno = 0;
function _anunciar(texto) {
  if (!_anuncio) {
    _anuncio = document.createElement('p');
    _anuncio.className = 'sr-only';
    _anuncio.setAttribute('role', 'status');
    document.body.appendChild(_anuncio);
  }
  _anuncio.textContent = '';
  clearTimeout(_turno);
  // Con retraso: el foco vuelve al botón y, si se dijera a la vez, VoiceOver se saltaría el aviso.
  _turno = setTimeout(() => { _anuncio.textContent = texto; }, 500);
}
const _nombre = fila => fila.querySelector('.orden-texto').value.trim().slice(0, 60) || 'Elemento sin texto';

// ── Mover ─────────────────────────────────────────────────────────────────
/** Pone la fila antes de `destino` (null = al final); las demás se deslizan a su sitio. */
function _mover(fila, destino) {
  const lista = fila.parentElement;
  if (destino === fila || destino === fila.nextElementSibling) return false;
  const filas = _filas(lista);
  const pagina = window.scrollY;
  const antes = new Map(filas.map(f => [f, f.getBoundingClientRect().top]));
  lista.insertBefore(fila, destino);
  fila.scrollIntoView({ block: 'nearest', behavior: 'auto' });
  const corrida = window.scrollY - pagina;
  if (!prefersReducedMotion()) {
    filas.forEach(f => {
      const d = antes.get(f) - corrida - f.getBoundingClientRect().top;
      if (Math.abs(d) > 1) f.animate({ translate: [`0 ${d}px`, '0 0'] }, { duration: 180, easing: 'cubic-bezier(0.23, 1, 0.32, 1)' });
    });
  }
  _cambio(lista);
  const todas = _filas(lista);
  _anunciar(`${_nombre(fila)}: lugar ${todas.indexOf(fila) + 1} de ${todas.length}`);
  return true;
}

function _paso(boton, dir) {
  const fila = boton.closest('.orden-fila');
  if (!_mover(fila, dir < 0 ? fila.previousElementSibling : fila.nextElementSibling?.nextElementSibling ?? null)) return;
  // En un extremo el botón se apaga: el foco pasa a su pareja.
  (boton.disabled ? fila.querySelector(dir < 0 ? '.orden-bajar' : '.orden-subir') : boton).focus({ preventScroll: true });
}
export const subirElemento = boton => _paso(boton, -1);
export const bajarElemento = boton => _paso(boton, 1);

export function fijarOrden(boton) {
  const lista = boton.closest('.orden-caja').querySelector('.orden-lista');
  lista.dataset.fijado = '1';
  _cambio(lista);
  lista.querySelector('.cr-texto, .orden-texto')?.focus({ preventScroll: true });
  showToast('Orden correcto guardado', 'success', {
    accion: { texto: 'Deshacer', alPulsar: () => { if (lista.isConnected) { delete lista.dataset.fijado; _cambio(lista); } return null; } },
  });
}

// ── Agregar y quitar ──────────────────────────────────────────────────────
function _agregar(lista, textos, despuesDe = null) {
  const caben = textos.slice(0, MAX_ELEMENTOS - _filas(lista).length);
  let ultima = despuesDe || lista.lastElementChild, k = _filas(lista).length;
  const nuevas = caben.map(texto => {
    ultima.insertAdjacentHTML('afterend', _filaHtml({ letra: LETRAS[k++], texto }));
    ultima = ultima.nextElementSibling;
    return ultima;
  });
  nuevas.forEach(f => crearIconos(f));
  autoGrowTextareas(nuevas.map(f => f.querySelector('textarea')));
  _cambio(lista);
  if (caben.length < textos.length) showToast(`Una pregunta admite ${MAX_ELEMENTOS} elementos: ${textos.length - caben.length} no se agregaron`, 'info');
  return nuevas;
}

export function agregarElemento(boton) {
  const [fila] = _agregar(boton.closest('.orden-caja').querySelector('.orden-lista'), ['']);
  fila?.querySelector('.orden-texto').focus();
}

export function quitarElemento(boton) {
  const fila = boton.closest('.orden-fila'), lista = fila.parentElement;
  const vecina = fila.nextElementSibling || fila.previousElementSibling;
  fila.remove();
  _cambio(lista);
  vecina?.querySelector('.orden-quitar:not(:disabled), .orden-subir:not(:disabled), .orden-bajar:not(:disabled)')?.focus({ preventScroll: true });
}

// ── Para «Sugerir respuesta» ──────────────────────────────────────────────
export const estadoDeOrden = card => {
  const lista = card.querySelector('.orden-lista');
  return { fijado: lista.dataset.fijado === '1', orden: _filas(lista).map(f => f.dataset.letra) };
};

/** Pone los elementos en `orden` (letras). Devuelve false si no están todos. */
export function ponerOrden(card, orden, fijado = true) {
  const lista = card.querySelector('.orden-lista');
  const filas = new Map(_filas(lista).map(f => [f.dataset.letra, f]));
  if (orden.length !== filas.size || new Set(orden).size !== orden.length || !orden.every(l => filas.has(l))) return false;
  orden.forEach(l => lista.appendChild(filas.get(l)));
  if (fijado) lista.dataset.fijado = '1'; else delete lista.dataset.fijado;
  _poner(lista);
  return true;
}

// ── Arrastrar por el asa, Intro y pegar una lista ─────────────────────────
function _arrastrar(asa, e) {
  const fila = asa.closest('.orden-fila'), lista = fila.parentElement;
  const y0 = e.clientY + window.scrollY;
  let y = e.clientY, destino = _filas(lista).indexOf(fila), cuadro = 0, antes = performance.now();
  asa.setPointerCapture(e.pointerId);
  document.documentElement.classList.add('orden-arrastrando');
  fila.classList.add('orden-en-mano');
  const pintar = ahora => {
    // Cerca del borde de la ventana, la página acompaña.
    const borde = 90, sobra = y < borde ? y - borde : y > innerHeight - borde ? y - (innerHeight - borde) : 0;
    if (sobra) window.scrollBy({ top: Math.max(-1, Math.min(1, sobra / borde)) * (ahora - antes), behavior: 'auto' });
    antes = ahora;
    fila.style.translate = `0 ${y + window.scrollY - y0}px`;
    const filas = _filas(lista), propia = filas.indexOf(fila), marco = lista.getBoundingClientRect();
    const centros = filas.map(f => (f === fila ? marco.top + fila.offsetTop + fila.offsetHeight / 2 : marco.top + f.offsetTop + f.offsetHeight / 2));
    destino = destinoDe(centros, y);
    const enSuSitio = destino === propia || destino === propia + 1;
    lista.toggleAttribute('data-soltar', !enSuSitio);
    if (!enSuSitio) {
      const previa = filas[destino - 1], proxima = filas[destino];
      const linea = previa && proxima ? (previa.offsetTop + previa.offsetHeight + proxima.offsetTop) / 2
        : proxima ? proxima.offsetTop - 4 : previa.offsetTop + previa.offsetHeight + 4;
      lista.style.setProperty('--orden-linea', `${linea}px`);
    }
    cuadro = requestAnimationFrame(pintar);
  };
  const mover = ev => { if (ev.pointerId === e.pointerId) y = ev.clientY; };
  const fin = soltar => {
    cancelAnimationFrame(cuadro);
    ['pointermove', 'pointerup', 'pointercancel'].forEach(t => asa.removeEventListener(t, oyentes[t]));
    document.removeEventListener('keydown', tecla, true);
    if (asa.hasPointerCapture(e.pointerId)) asa.releasePointerCapture(e.pointerId);
    document.documentElement.classList.remove('orden-arrastrando');
    lista.removeAttribute('data-soltar');
    const referencia = _filas(lista)[destino] ?? null;
    const suelta = fila.getBoundingClientRect().top;
    fila.style.translate = '';
    fila.classList.remove('orden-en-mano');
    if (!soltar || !lista.isConnected) return;
    if (_mover(fila, referencia) && !prefersReducedMotion()) {
      fila.getAnimations().forEach(a => a.cancel());
      const d = suelta - fila.getBoundingClientRect().top;
      fila.animate({ translate: [`0 ${d}px`, '0 0'] }, { duration: 150, easing: 'cubic-bezier(0.23, 1, 0.32, 1)' });
    }
  };
  const tecla = ev => { if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); fin(false); _anunciar(`${_nombre(fila)}: se quedó en su lugar`); } };
  const oyentes = { pointermove: mover, pointerup: ev => { if (ev.pointerId === e.pointerId) { y = ev.clientY; fin(true); } }, pointercancel: () => fin(false) };
  Object.entries(oyentes).forEach(([t, fn]) => asa.addEventListener(t, fn));
  document.addEventListener('keydown', tecla, true);
  cuadro = requestAnimationFrame(pintar);
}

export function registrarOrdenar(contenedor) {
  contenedor.addEventListener('pointerdown', e => {
    const asa = e.target.closest('.orden-asa');
    if (!asa || e.button !== 0 || !e.isPrimary) return;
    e.preventDefault();
    _arrastrar(asa, e);
  });
  // En captura: el campo con formato, si no, juntaría los renglones en uno solo.
  contenedor.addEventListener('paste', e => {
    const fila = e.target.closest?.('.orden-fila');
    const textos = fila && renglonesPegados(e.clipboardData?.getData('text/plain'));
    if (!textos) return;
    e.preventDefault();
    e.stopPropagation();
    const campo = fila.querySelector('.orden-texto');
    let resto = textos;
    if (!campo.value.trim()) {
      campo.value = textos[0];
      campo.dispatchEvent(new Event('input', { bubbles: true }));
      resto = textos.slice(1);
    }
    // Las filas vacías que siguen se llenan antes de agregar otras.
    let ultima = fila;
    while (resto.length && ultima.nextElementSibling && !ultima.nextElementSibling.querySelector('.orden-texto').value.trim()) {
      ultima = ultima.nextElementSibling;
      const otro = ultima.querySelector('.orden-texto');
      otro.value = resto[0];
      otro.dispatchEvent(new Event('input', { bubbles: true }));
      resto = resto.slice(1);
    }
    const nuevas = _agregar(fila.parentElement, resto, ultima);
    (nuevas.at(-1) || ultima).querySelector('.orden-texto').focus();
  }, true);
  // Intro pasa al siguiente elemento; en el último, agrega otro.
  contenedor.addEventListener('keydown', e => {
    const fila = e.target.closest?.('.orden-fila');
    if (e.key !== 'Enter' || e.isComposing || e.shiftKey || !fila || e.target.closest('button') || fila.querySelector('.ProseMirror-selectednode')) return;
    e.preventDefault();
    e.stopPropagation();
    const lista = fila.parentElement;
    let siguiente = fila.nextElementSibling;
    if (!siguiente && fila.querySelector('.orden-texto').value.trim() && _filas(lista).length < MAX_ELEMENTOS) [siguiente] = _agregar(lista, ['']);
    siguiente?.querySelector('.orden-texto').focus();
  }, true);
}
