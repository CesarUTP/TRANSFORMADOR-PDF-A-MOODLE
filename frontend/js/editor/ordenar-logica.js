/**
 * ordenar-logica.js — las preguntas de «Ordenar» sin tocar el DOM (se prueba en Node). Misma forma que backend/ordenar.py:
 *   data        { items: {a: 'Telofase', b: 'Profase', …} }          los elementos, como están en el documento
 *   answer_key  { answer: 'b; d; a; c', orden: ['b', 'd', 'a', 'c'] }  vacía si el documento no dice el orden
 * En el editor se ven en su orden correcto y cada fila recuerda su letra.
 */
export const LETRAS = 'abcdefghijklmnopqrstuvwxyz';
export const MAX_ELEMENTOS = LETRAS.length;
export const MIN_ELEMENTOS = 2;

const letrasDe = items => Object.keys(items || {}).sort();

/** Las letras en su orden correcto, o null si no se sabe (o la clave no trae cada una una sola vez). */
export function ordenGuardado(items, clave) {
  const letras = letrasDe(items);
  const vale = o => Array.isArray(o) && o.length === letras.length && letras.length > 0 && new Set(o).size === o.length && o.every(l => letras.includes(l));
  const escrito = String((clave && clave.answer) || '').split(/[;,]/).map(x => x.trim().toLowerCase());
  return [clave && clave.orden, escrito].find(vale)?.slice() || null;
}

/** Lo que dibuja la tarjeta: { filas: [{letra, texto}], fijado }. Sin orden conocido, como están en el documento. */
export function filasDe(items, clave) {
  const orden = ordenGuardado(items, clave);
  return { filas: (orden || letrasDe(items)).map(letra => ({ letra, texto: String(items[letra] ?? '') })), fijado: Boolean(orden) };
}

/** Lo contrario: de las filas de la pantalla a los datos. */
export function datosDeFilas(filas, fijado) {
  const porLetra = [...filas].sort((a, b) => (a.letra < b.letra ? -1 : 1));
  const nueva = new Map(porLetra.map((f, i) => [f, LETRAS[i]]));
  const items = Object.fromEntries(porLetra.map(f => [nueva.get(f), String(f.texto ?? '').trim()]));
  const orden = filas.map(f => nueva.get(f));
  return { items, clave: fijado && orden.length ? { answer: orden.join('; '), orden } : { answer: '' } };
}

const plano = t => String(t ?? '').split(/\s+/).filter(Boolean).join(' ').toLowerCase();

/** El primer texto que está más de una vez (Moodle no sabría cuál de los dos va antes), o ''. */
export function repetido(items) {
  const vistos = new Set();
  return Object.values(items || {}).find(t => { const n = plano(t); const ya = n && vistos.has(n); vistos.add(n); return ya; }) || '';
}

const RENGLON = [/^\d{1,2}\s?[.)\-–]\s+(?=\S)/, /^[a-zA-Z]\s?[.)]\s+(?=\S)/, /^[-•*–▪◦]\s+(?=\S)/];

/** Lo pegado, si son varios renglones: un elemento por renglón, sin su número, letra o viñeta. Si no, null. */
export function renglonesPegados(texto) {
  const renglones = String(texto ?? '').split(/\r\n?|\n/).map(r => r.trim()).filter(Boolean);
  if (renglones.length < 2) return null;
  const rotulo = RENGLON.find(r => renglones.every(x => r.test(x)));
  return rotulo ? renglones.map(x => x.replace(rotulo, '')) : renglones;
}

/** Entre qué filas cae el puntero: 0 = antes de la primera. `centros`: la mitad de cada fila, de arriba abajo. */
export function destinoDe(centros, y) {
  const i = centros.findIndex(c => y < c);
  return i < 0 ? centros.length : i;
}

/** «Profase → Metafase → Anafase» con los que se piden; «(sin texto)» donde falte. */
export const enFila = (items, orden) => (orden || []).map(l => String((items || {})[l] ?? '').trim() || '(sin texto)').join(' → ');
