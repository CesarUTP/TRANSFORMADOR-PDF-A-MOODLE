// partes.js — una evaluación grande llega repartida en varios códigos («p=id.parte.de.trozo»): se van juntando en este
// teléfono hasta tener todas. Sin DOM.

const FORMA = /^p=([a-z0-9]{1,12})\.([1-9])\.([1-9])\.([A-Za-z0-9_-]+)$/;
const MAX_PENDIENTES = 3;          // evaluaciones a medio recibir que se recuerdan
const MAX_TOTAL = 30000;

/**
 * Suma una parte a lo que había (`guardadas`, que puede venir de cualquier lado). Devuelve
 * {guardadas, texto: 'd=…' si ya están todas | null, faltan: [números], de, parte}, o null si la parte no es válida.
 */
export function sumarParte(guardadas, parte, ahora = Date.now()) {
  const m = FORMA.exec(String(parte));
  if (!m) return null;
  const [, id, i, n, trozo] = m;
  const num = Number(i), de = Number(n);
  if (num > de || de < 2 || trozo.length > 4000) return null;
  const antes = Object.entries(guardadas && typeof guardadas === 'object' ? guardadas : {})
    .filter(([k, v]) => /^[a-z0-9]{1,12}$/.test(k) && v && Number.isInteger(v.n) && v.p && typeof v.p === 'object');
  const actual = antes.find(([k, v]) => k === id && v.n === de)?.[1] || { n: de, p: {} };
  const p = { ...actual.p, [num]: trozo };
  const faltan = Array.from({ length: de }, (_, j) => j + 1).filter((j) => typeof p[j] !== 'string');
  const otras = antes.filter(([k]) => k !== id).sort(([, a], [, b]) => b.hora - a.hora).slice(0, MAX_PENDIENTES - 1);
  if (!faltan.length) {
    const junto = Array.from({ length: de }, (_, j) => p[j + 1]).join('');
    return { guardadas: Object.fromEntries(otras), texto: junto.length <= MAX_TOTAL ? `d=${junto}` : null, faltan, de, parte: num };
  }
  return { guardadas: Object.fromEntries([[id, { n: de, p, hora: ahora }], ...otras]), texto: null, faltan, de, parte: num };
}
