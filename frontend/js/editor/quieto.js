/**
 * quieto.js — que un aviso que aparece o desaparece no mueva lo que se está tocando.
 *
 * El editor revisa las preguntas un momento después de cada cambio. Si entonces sale o se va el renglón de
 * «Incompleta» (o el de «Revisar»), todo lo de abajo sube o baja unos píxeles: un clic que ya iba en camino caería
 * al lado de su botón. Aquí no hay página: se reciben los elementos, y así también se prueba en Node.
 */

const _AVISOS = '.card-issues, .card-procedencia';

/** ¿Sirve este elemento para saber si el contenido se movió? Dentro de una tarjeta, y no los avisos que cambian. */
const _sirve = el => !!el && !!el.closest && !!el.closest('.editor-card') && !el.matches('.editor-card') && !el.closest(_AVISOS);

/** Lo que tiene que quedarse en su sitio: lo que hay bajo el puntero o, si no está sobre una pregunta, el campo en uso. */
export function loQueNoSeMueve(bajoElPuntero, enUso) {
  return [bajoElPuntero, enUso].find(_sirve) || null;
}

/**
 * Hace `cambio()` y, si con eso `ref` se movió, desplaza la página lo mismo.
 * Devuelve cuánto hubo que desplazar (0 si nada).
 */
export function sinMover(ref, cambio, desplazar) {
  if (!ref) { cambio(); return 0; }
  const antes = ref.getBoundingClientRect().top;
  cambio();
  if (!ref.isConnected) return 0;
  const d = ref.getBoundingClientRect().top - antes;
  if (Math.abs(d) < 1) return 0;
  desplazar(d);
  return d;
}

// Un clic es bajar y subir en el MISMO sitio: con el botón presionado se espera a que lo suelte. Y sin margen para
// desplazar (la página está arriba del todo), a que el puntero se detenga: quien lo mueve va hacia algo. Hay un tope
// porque un menú del sistema puede quedarse con el aviso de que el botón se soltó.
const _MAX_ESPERAS = 8, _QUIETO_MS = 400;
export function hayQueEsperar(puntero, veces, { sinMargen = false, ahora = 0 } = {}) {
  if (!puntero || veces >= _MAX_ESPERAS) return false;
  return puntero.presionado || (sinMargen && ahora - puntero.cuando < _QUIETO_MS);
}
