// guardado.js — la forma de lo que se guarda en el teléfono, y la copia de seguridad. Sin DOM: lo usan la página y las
// pruebas. Lo leído puede venir de una versión anterior o de un archivo que alguien eligió: se revisa campo por campo.

import { validar } from './enlace.js';
import { validarGrupo } from './grupo.js';
import { desdeHojaVieja } from './registro.js';

const PROHIBIDAS = ['__proto__', 'constructor', 'prototype'];
const entradas = (x) => Object.entries(x && typeof x === 'object' ? x : {}).filter(([k]) => !PROHIBIDAS.includes(k));
const lista = (x) => (Array.isArray(x) ? x : []);
const texto = (x, max) => (typeof x === 'string' ? x.slice(0, max) : '');
const entero = (x, max) => (Number.isInteger(x) && x >= 0 && x <= max ? x : 0);

function paginaLimpia(p) {
  if (!p || typeof p !== 'object') return null;
  const pagina = { dudosas: entero(p.dudosas, 650) };
  if (Array.isArray(p.marcas)) {
    pagina.marcas = p.marcas.filter((m) => Array.isArray(m) && Number.isInteger(m[0]) && typeof m[1] === 'string').map(([i, x]) => [i, x.slice(0, 26)]);
    if (Array.isArray(p.dudas)) pagina.dudas = p.dudas.filter(Number.isInteger);
  } else pagina.puntos = Number(p.puntos) || 0;               // de una versión muy anterior del corrector
  return pagina;
}

export function registroLimpio(r, versiones) {
  if (!r || typeof r !== 'object' || !r.paginas || !r.manual || !Number.isInteger(r.version) || !versiones[r.version] || typeof r.id !== 'string') return null;
  const paginas = {};
  for (const [k, p] of entradas(r.paginas)) {
    const pagina = /^[0-7]$/.test(k) && paginaLimpia(p);
    if (pagina) paginas[k] = pagina;
  }
  const manual = Object.fromEntries(entradas(r.manual).filter(([, v]) => Number.isFinite(v) && v >= 0));
  return { id: r.id.slice(0, 40), version: r.version, cedula: texto(r.cedula, 40), nombre: texto(r.nombre, 160), correo: texto(r.correo, 210),
    grupo: texto(r.grupo, 20), paginas, manual, estado: ['curso', 'pendiente', 'aprobado'].includes(r.estado) ? r.estado : 'pendiente',
    hora: Number(r.hora) || 0, ...(/^\d{4}$/.test(r.ultimas) ? { ultimas: r.ultimas } : {}), ...(r.revisar === true ? { revisar: true } : {}) };
}

/** {pregunta: {anulada: true} | {valen: [letras]}}: lo que el docente decidió en el teléfono. */
function ajustesLimpios(a) {
  const salida = {};
  for (const [q, v] of entradas(a)) {
    if (v?.anulada === true) salida[q.slice(0, 20)] = { anulada: true };
    else if (Array.isArray(v?.valen) && v.valen.length) salida[q.slice(0, 20)] = { valen: v.valen.filter((l) => typeof l === 'string' && l.length === 1).slice(0, 26) };
  }
  return salida;
}

function evaluacionLimpia(e) {
  const datos = validar(e.datos);
  const registros = Array.isArray(e.registros) ? e.registros.map((r) => registroLimpio(r, datos.ver)).filter(Boolean)
    : lista(e.hojas).filter((h) => h && typeof h === 'object').map((h) => desdeHojaVieja(h, datos.ver));
  return { datos, registros, grupos: lista(e.grupos).map(String), siguiente: Number(e.siguiente) || registros.length + 1,
    guardada: Number(e.guardada) || 0, sobre: Number(e.sobre) > 0 ? Number(e.sobre) : 100, columna: texto(e.columna, 80),
    ajustes: ajustesLimpios(e.ajustes) };
}

/** La lista de un grupo como la deja `ponerParte`, o null. */
function grupoLimpio(g) {
  try {
    const partes = {};
    for (const [i, filas] of entradas(g.partes)) {
      validarGrupo({ v: 1, g: g.g, m: g.m, k: 'x', n: g.n, i: Number(i), d: [], e: [] });
      partes[i] = lista(filas).slice(0, 300).map((f) => [texto(f?.[0], 40), texto(f?.[1], 120), texto(f?.[2], 210)]);
    }
    return { g: texto(g.g, 80), m: texto(g.m, 80), n: g.n, partes };
  } catch { return null; }
}

/** Lo leído de `localStorage` (o null) como el almacén de la página. Una evaluación que esta versión no sepa leer no se
 *  borra: queda en `ilegibles` y se vuelve a guardar tal cual. */
export function limpiar(guardado) {
  const almacen = { evaluaciones: {}, ilegibles: {}, grupos: {}, ultima: '', correo: null, fotos: false, sonido: true };
  if (!guardado || typeof guardado !== 'object') return almacen;
  for (const [k, e] of entradas(guardado.evaluaciones)) {
    try { almacen.evaluaciones[k] = evaluacionLimpia(e); } catch { almacen.ilegibles[k] = e; }
  }
  for (const [k, g] of entradas(guardado.grupos)) {
    const limpio = grupoLimpio(g);
    if (limpio) almacen.grupos[k] = limpio;
  }
  almacen.ultima = texto(guardado.ultima, 400);
  if (typeof guardado.correo?.correo === 'string' && typeof guardado.correo?.permiso === 'string') almacen.correo = guardado.correo;
  almacen.fotos = guardado.fotos === true;
  almacen.sonido = guardado.sonido !== false;
  return almacen;
}

export function paraGuardar(almacen) {
  const { ilegibles, evaluaciones, ...resto } = almacen;
  return { ...resto, evaluaciones: { ...ilegibles, ...evaluaciones } };
}

const DANADO = 'catedra.mal.';        // más corta que la del almacén: así lo apartado siempre cabe donde cabía

/** Lo guardado con esa llave. Si no se puede leer (quedó a medias o dañado), NO se pierde: pasa a otra llave antes de que
 *  se escriba nada encima. `deposito` es localStorage. */
export function abrirAlmacen(deposito, llave) {
  let crudo = null;
  try { crudo = deposito.getItem(llave); } catch { return limpiar(null); }
  if (!crudo) return limpiar(null);
  try {
    const leido = JSON.parse(crudo);
    if (leido && typeof leido === 'object' && !Array.isArray(leido)) return limpiar(leido);
  } catch { /* dañado: se aparta */ }
  const aparte = DANADO + Math.floor(Date.now() / 1000).toString(36);
  // Se quita primero: dos copias juntas podrían no caber.
  try {
    deposito.removeItem(llave);
    try { deposito.setItem(aparte, crudo); } catch { deposito.setItem(llave, crudo); }
  } catch { /* sin espacio ni para lo mismo: no hay nada más que hacer */ }
  return limpiar(null);
}

/** Lo que se apartó por estar dañado: [[llave, texto]]. */
export function danados(deposito) {
  try {
    return Object.keys(deposito).filter((k) => k.startsWith(DANADO)).map((k) => [k, deposito.getItem(k) || '']);
  } catch { return []; }
}

/** Guarda y dice si de verdad quedó guardado. */
export function escribirAlmacen(deposito, llave, almacen) {
  try { deposito.setItem(llave, JSON.stringify(paraGuardar(almacen))); return true; } catch { return false; }
}

/** La copia de seguridad: evaluaciones, notas y listas. El permiso de correo de este teléfono no va. */
export function copiaDe(almacen) {
  const { evaluaciones, grupos } = paraGuardar(almacen);
  return { app: 'catedra-corregir', v: 1, evaluaciones, grupos };
}

/** Suma una copia a lo que hay, sin borrar nada: de cada estudiante queda la nota más reciente. Devuelve cuántas
 *  evaluaciones y cuántas notas entraron, o lanza si el archivo no es una copia. */
export function restaurar(almacen, copia) {
  if (copia?.app !== 'catedra-corregir' || copia.v !== 1) throw new Error('no es una copia de Cátedra');
  const traido = limpiar(copia);
  let evaluaciones = 0, notas = 0;
  for (const [k, e] of Object.entries(traido.evaluaciones)) {
    const mia = almacen.evaluaciones[k];
    if (!mia) { almacen.evaluaciones[k] = e; evaluaciones++; notas += e.registros.length; continue; }
    for (const r of e.registros) {
      const i = mia.registros.findIndex((x) => x.id === r.id || (r.cedula && x.cedula === r.cedula));
      if (i < 0) { mia.registros.push(r); notas++; } else if (r.hora > mia.registros[i].hora) { mia.registros[i] = r; notas++; }
    }
    mia.siguiente = Math.max(mia.siguiente, e.siguiente);
    mia.grupos = [...new Set([...mia.grupos, ...e.grupos])];
    mia.ajustes = { ...e.ajustes, ...mia.ajustes };
  }
  for (const [k, g] of Object.entries(traido.grupos)) {
    const mio = almacen.grupos[k];
    almacen.grupos[k] = mio && mio.n === g.n ? { ...mio, partes: { ...g.partes, ...mio.partes } } : mio || g;
  }
  return { evaluaciones, notas };
}
