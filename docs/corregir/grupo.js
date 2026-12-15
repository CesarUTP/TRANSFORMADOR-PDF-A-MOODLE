// grupo.js — la lista de un grupo en el teléfono y el cruce con la cédula leída en la hoja. Sin DOM.
// La lista llega en el mismo código QR (o en otro) como «&g=…»: ver backend/omr.py `empaquetar_grupo`.

import { descomprimir } from './enlace.js';

const esTexto = (x, max) => typeof x === 'string' && x.length <= max;
const entero = (x, min, max) => Number.isInteger(x) && x >= min && x <= max;

/** La forma exacta que se espera: el enlace puede venir de cualquiera. */
export function validarGrupo(d) {
  const malo = () => { throw new Error('enlace no válido: lista'); };
  if (!d || typeof d !== 'object' || d.v !== 1) malo();
  if (!esTexto(d.g, 80) || !esTexto(d.m, 80) || !esTexto(d.k, 20) || !/^[a-z0-9]+$/.test(d.k)) malo();
  if (!entero(d.n, 1, 40) || !entero(d.i, 1, d.n)) malo();
  if (!Array.isArray(d.d) || d.d.length > 50 || d.d.some((x) => !esTexto(x, 120))) malo();
  if (!Array.isArray(d.e) || d.e.length > 300) malo();
  for (const f of d.e) {
    if (!Array.isArray(f) || f.length !== 4 || !esTexto(f[0], 40) || !esTexto(f[1], 120) || !esTexto(f[2], 80) || !entero(f[3], -1, d.d.length - 1)) malo();
  }
  return d;
}

export const decodificarGrupo = async (texto) => validarGrupo(await descomprimir(texto));

/** Suma una parte de una lista a lo guardado: {clave: {g, m, n, partes: {i: [[cedula, nombre, correo]]}}}.
 *  Si la lista cambió de número de partes, las de antes ya no valen. */
export function ponerParte(grupos, d) {
  const antes = grupos[d.k];
  const partes = antes && antes.n === d.n ? { ...antes.partes } : {};
  partes[d.i] = d.e.map(([cedula, nombre, usuario, dom]) => [cedula, nombre, dom >= 0 ? `${usuario}@${d.d[dom]}` : '']);
  return { ...grupos, [d.k]: { g: d.g, m: d.m, n: d.n, partes } };
}

/** ¿Esta parte cambia una lista que ya estaba guardada? Recibir una parte que faltaba, o la misma otra vez, no. */
export function cambiaLista(grupos, d) {
  const antes = grupos[d.k];
  if (!antes) return false;
  const nueva = ponerParte(grupos, d)[d.k];
  return antes.n !== d.n || (!!antes.partes[d.i] && JSON.stringify(antes.partes[d.i]) !== JSON.stringify(nueva.partes[d.i]));
}

export const partesQueFaltan = (grupo) => Array.from({ length: grupo.n }, (_, i) => i + 1).filter((i) => !grupo.partes[i]);

/** Los estudiantes de los grupos `claves`, con su grupo. */
export function estudiantesDe(grupos, claves) {
  return (claves || []).filter((k) => grupos[k]).flatMap((k) => Object.keys(grupos[k].partes).sort((a, b) => a - b)
    .flatMap((i) => grupos[k].partes[i].map(([cedula, nombre, correo]) => ({ cedula, nombre, correo, grupo: k }))));
}

/** Quita de lo guardado la lista `k` y las notas de sus estudiantes. Alguien que está en dos listas (otra materia)
 *  conserva sus notas en las evaluaciones que usan la otra. */
export function quitarGrupo(almacen, k) {
  const cedulas = new Set(estudiantesDe(almacen.grupos, [k]).map((e) => e.cedula).filter(Boolean));
  for (const e of Object.values(almacen.evaluaciones)) {
    const otras = e.grupos.filter((x) => x !== k);
    // sus evaluaciones: las que usan esa lista, y las que no tienen ninguna
    const suya = e.grupos.includes(k) || !e.grupos.length;
    const enOtra = new Set(estudiantesDe(almacen.grupos, otras).map((x) => x.cedula));
    e.registros = e.registros.filter((r) => r.grupo !== k && !(suya && cedulas.has(r.cedula) && !enOtra.has(r.cedula)));
    e.grupos = otras;
  }
  delete almacen.grupos[k];
}

// ── Cédulas ──────────────────────────────────────────────────────────────────
// La forma canónica es la de backend/listas.py `clave_cedula`: «letras-provincia-tomo-asiento», sin ceros delante.
const sinCeros = (s) => String(s).replace(/^0+/, '');
const armar = (letra, provincia, tomo, asiento) => `${letra}-${sinCeros(provincia)}-${sinCeros(tomo) || '0'}-${sinCeros(asiento) || '0'}`;

/** La clave de lo leído en la primera hoja (con «?» donde no se supo), o null si no rellenó tomo o asiento. */
export function claveDeLectura(c) {
  if (c?.numero !== undefined) return c.numero && !c.numero.includes('?') ? sinCeros(c.numero) || '0' : c.numero || null;
  if (!c || !c.completa || !c.tomo || !c.asiento || c.letra === '?') return null;
  return armar(c.letra, c.provincia, c.tomo, c.asiento);
}

/** El número de estudiante de una lista o escrito a mano, como lo da la hoja: sin ceros delante. */
export const claveDeNumero = (texto) => (/^\s*\d{1,14}\s*$/.test(String(texto)) ? sinCeros(String(texto).trim()) || '0' : null);

/** La clave de una cédula escrita a mano («8-123-456», «PE 12 345»: separada por guiones o espacios), o null. */
export function claveDeTexto(texto) {
  let t = String(texto).toUpperCase().replace(/[–—]/g, '-').trim();
  if (!t.includes('-')) t = t.replace(/[\s.]+/g, '-');
  let partes = t.replace(/[^0-9A-Z-]/g, '').split('-').filter(Boolean);
  if (partes.length === 4) partes = [partes[0] + partes[1], partes[2], partes[3]];
  if (partes.length !== 3 || !/^\d{1,4}$/.test(partes[1]) || !/^\d{1,6}$/.test(partes[2])) return null;
  const letra = partes[0].replace(/[^A-Z]/g, '');
  const provincia = partes[0].replace(/\D/g, '');
  if (!['', 'PE', 'E', 'N', 'AV', 'PI'].includes(letra) || provincia.length > 2 || (!letra && !sinCeros(provincia))) return null;
  return armar(letra, provincia, partes[1], partes[2]);
}

/** Como se escribe: «8-123-456», «PE-12-345», «8-AV-12-345». */
export function formatoCedula(clave) {
  const [letra, provincia, tomo, asiento] = String(clave).split('-');
  if (asiento === undefined) return String(clave);
  const primero = letra === 'AV' || letra === 'PI' ? [provincia, letra] : [`${provincia}${letra}`];
  return [...primero.filter(Boolean), tomo, asiento].join('-');
}

/** ¿Se diferencian en una sola cosa? (una cifra cambiada, de más o de menos) */
function aUnPaso(a, b) {
  if (Math.abs(a.length - b.length) > 1) return false;
  let i = 0;
  while (i < a.length && a[i] === b[i]) i++;
  let j = 0;
  while (j < a.length - i && j < b.length - i && a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
  return Math.max(a.length, b.length) - i - j <= 1;
}

/** El estudiante de la lista para una cédula: exacta, «cercana» (a una cifra de UNO solo: hay que confirmarlo) o ninguna. */
export function buscarEstudiante(estudiantes, clave) {
  if (!clave) return { tipo: 'ninguna' };
  const exacta = estudiantes.filter((e) => e.cedula === clave);
  if (exacta.length) return { tipo: 'exacta', estudiante: exacta[0] };
  const cerca = estudiantes.filter((e) => e.cedula && aUnPaso(e.cedula, clave));
  return cerca.length === 1 ? { tipo: 'cercana', estudiante: cerca[0] } : { tipo: 'ninguna' };
}

/** ¿El asiento de esa cédula termina en las 4 cifras de las hojas siguientes? */
export function terminaEn(clave, ultimas) {
  const partes = String(clave).split('-');
  const asiento = partes.length === 1 ? partes[0] : partes[3];       // un número de estudiante es de una sola parte
  return /^\d{4}$/.test(ultimas) && asiento !== undefined && /^\d+$/.test(asiento) && Number(asiento) % 10000 === Number(ultimas);
}
