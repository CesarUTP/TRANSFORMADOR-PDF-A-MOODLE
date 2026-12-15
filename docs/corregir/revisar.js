// revisar.js — dos pantallas para corregir lo leído: las respuestas de una hoja (botones grandes, sin apuntar a la foto)
// y las preguntas de la evaluación (cómo contestaron, y anular o aceptar otra respuesta).

import { filasDe, valorDeFila } from './calificar.js';
import { analisisDe, conRespuesta } from './registro.js';

const $ = (id) => document.getElementById(id);
const formato = (n) => (Math.round(n * 100) / 100).toLocaleString('es', { maximumFractionDigits: 2 });

/** La ventana «Respuestas» de una hoja. `abrir(reg, {version, ajustes, alCambiar, fila})`; `alCambiar(reg)` recibe el
 *  registro con la respuesta nueva. */
export function iniciarRespuestas({ crear, boton }) {
  let actual = null;        // {reg, version, ajustes, alCambiar, revisar: Set de «hoja/fila»}

  function renglon(hoja, i, letras) {
    const fila = filasDe(actual.version)[i];
    const ajuste = actual.ajustes[fila.q];
    const vale = ajuste?.anulada ? [] : ajuste?.valen || fila.correctas;
    const puntos = valorDeFila(fila, [...letras], ajuste);
    const botones = fila.letras.map((letra) => {
      const marcada = letras.includes(letra);
      const b = boton(letra, `letra ${marcada ? (ajuste?.anulada ? '' : vale.includes(letra) ? 'bien' : 'mal') : vale.includes(letra) ? 'era' : ''}`, () => {
        const nuevas = marcada ? [...letras].filter((x) => x !== letra) : fila.multiple ? [...letras, letra] : [letra];
        actual.reg = conRespuesta(actual.reg, hoja, i, fila.letras.filter((l) => nuevas.includes(l)).join(''));
        actual.alCambiar(actual.reg);
        pintar();
        $(`resp-${hoja}-${i}`)?.querySelector(`[data-letra="${letra}"]`)?.focus({ preventScroll: true });
      });
      b.dataset.letra = letra;
      b.setAttribute('aria-pressed', String(marcada));
      return b;
    });
    const nota = ajuste?.anulada ? 'anulada' : puntos >= fila.pts ? 'bien' : puntos > 0 ? 'en parte' : letras ? 'mal' : 'sin marcar';
    const li = crear('li', actual.revisar.has(`${hoja}/${i}`) ? 'dudosa' : '', '', [
      crear('span', 'respuesta-numero', fila.etiqueta), crear('span', 'letras', '', botones), crear('span', 'ayuda', nota)]);
    li.id = `resp-${hoja}-${i}`;
    return li;
  }

  function pintar() {
    const solo = $('respuestas-solo').checked;
    const items = Object.entries(actual.reg.paginas).sort(([a], [b]) => a - b).flatMap(([hoja, p]) => (p.marcas || [])
      .filter(([i]) => !solo || actual.revisar.has(`${hoja}/${i}`)).map(([i, letras]) => renglon(Number(hoja), i, letras)));
    $('respuestas-lista').replaceChildren(...items);
    $('respuestas-vacio').hidden = !!items.length;
  }

  $('respuestas-solo').addEventListener('change', () => actual && pintar());
  $('respuestas').addEventListener('close', () => { actual = null; });

  return function abrir(reg, { version, ajustes, alCambiar, fila = null }) {
    const revisar = new Set(Object.entries(reg.paginas).flatMap(([hoja, p]) => (p.marcas || [])
      .filter(([i, letras]) => !letras || p.dudas?.includes(i)).map(([i]) => `${hoja}/${i}`)));
    actual = { reg, version, ajustes, alCambiar, revisar };
    $('respuestas-nombre').textContent = reg.nombre || 'Sin nombre';
    $('respuestas-solo').checked = fila === null && revisar.size > 0;
    pintar();
    $('respuestas').showModal();
    if (fila !== null) $(`resp-${fila.hoja}-${fila.i}`)?.scrollIntoView({ block: 'center' });
  };
}

/** La pantalla «Preguntas». `evaluacion()` da la abierta; `alCambiar()` guarda. */
export function iniciarPreguntas({ crear, boton, evaluacion, alCambiar }) {
  let abiertas = new Set();

  function ajustar(q, ajuste) {
    const e = evaluacion();
    if (ajuste) e.ajustes[q] = ajuste; else delete e.ajustes[q];
    alCambiar();
    pintar();
  }

  function detalle(p, e) {
    const ajuste = e.ajustes[p.q];
    const vale = ajuste?.anulada ? [] : ajuste?.valen || p.correctas;
    const barra = (nombre, n, clase) => crear('li', clase, '', [crear('span', 'barra-nombre', nombre),
      Object.assign(crear('progress'), { max: Math.max(1, p.n), value: n, ariaHidden: 'true' }), crear('span', 'barra-cifra', String(n))]);
    const barras = crear('ul', 'barras', '', [...p.letras.map((l) => barra(l, p.porLetra[l], vale.includes(l) ? 'bien' : '')),
      barra('En blanco', p.blancos, '')]);
    const letras = crear('div', 'letras', '', p.letras.map((l) => {
      const b = boton(l, `letra ${vale.includes(l) ? 'bien' : ''}`, () => {
        const nuevas = p.letras.filter((x) => (x === l ? !vale.includes(x) : vale.includes(x)));
        if (!nuevas.length) return;                                // para que no valga ninguna está «Anular»
        const igual = nuevas.join('') === p.letras.filter((x) => p.correctas.includes(x)).join('');
        ajustar(p.q, igual ? null : { valen: nuevas });
      });
      b.setAttribute('aria-pressed', String(vale.includes(l)));
      b.disabled = !!ajuste?.anulada;
      return b;
    }));
    const anular = boton(ajuste?.anulada ? 'Quitar la anulación' : 'Anular la pregunta', 'boton', () => ajustar(p.q, ajuste?.anulada ? null : { anulada: true }));
    const explica = ajuste?.anulada ? `Anulada: todos reciben sus ${formato(p.pts)} puntos.`
      : ajuste?.valen ? 'Marcar cualquiera de las respuestas que valen da los puntos completos.' : '';
    return [barras, crear('p', 'ayuda', 'Respuestas que valen'), letras, crear('p', 'ayuda', explica), anular];
  }

  function pintar() {
    const e = evaluacion();
    if (!e) return;
    const todas = analisisDe(e.registros, e.datos, e.ajustes);
    const acierto = (p) => (p.n ? p.aciertos / p.n : 1);
    if ($('preguntas-orden').checked) todas.sort((a, b) => acierto(a) - acierto(b));
    const hojas = e.registros.length;
    $('preguntas-resumen').textContent = hojas ? `${todas.length} preguntas de burbujas · ${hojas} ${hojas === 1 ? 'estudiante' : 'estudiantes'} con hojas leídas.`
      : 'Todavía no hay hojas leídas. Puedes anular o aceptar respuestas desde ya.';
    $('preguntas-lista').replaceChildren(...todas.map((p) => {
      const ajuste = e.ajustes[p.q];
      const numero = p.etiquetas.length > 1 ? p.etiquetas.map(([v, n]) => `${n} (${v})`).join(' · ') : p.etiquetas[0][1];
      const estado = [p.n ? `${Math.round(100 * acierto(p))} % de acierto` : '', ajuste?.anulada ? 'anulada' : ajuste?.valen ? `vale ${ajuste.valen.join(', ')}` : '']
        .filter(Boolean).join(' · ');
      const d = crear('details', 'pregunta', '', [crear('summary', '', '', [crear('strong', '', `Pregunta ${numero}`), crear('span', 'ayuda', estado)]), ...detalle(p, e)]);
      d.open = abiertas.has(p.q);
      d.addEventListener('toggle', () => (d.open ? abiertas.add(p.q) : abiertas.delete(p.q)));
      return crear('li', '', '', [d]);
    }));
  }

  $('preguntas-orden').addEventListener('change', pintar);
  return { pintar, olvidar: () => { abiertas = new Set(); } };
}
