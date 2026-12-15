// informe.js — las notas de una evaluación como datos: lo que llevan el PDF, el Excel, el archivo de Moodle y el correo.
// Sin DOM: lo usan el teléfono, la función que envía el reporte y la página del botón «Descargar reporte».

import { notaDe } from './registro.js';
import { porNumero } from './cedula.js';

export const ESTADOS_INFORME = ['aprobada', 'pendiente', 'faltan hojas', 'sin escanear'];
const DE_REGISTRO = { aprobado: 'aprobada', pendiente: 'pendiente', curso: 'faltan hojas' };
const redondear = (n) => Math.round(n * 100) / 100;

export const MAX_FILAS = 1500;                                   // caben en el cuerpo que admite api/reporte.js

/** El informe no tiene la forma esperada; `message` se le puede mostrar a la persona. */
export class InformeNoValido extends Error {}
const malo = (mensaje = 'El reporte no es válido.') => { throw new InformeNoValido(mensaje); };
const texto = (x, max) => (typeof x === 'string' && x.length <= max ? x : malo());
const numero = (x, min, max) => (x === null || (typeof x === 'number' && Number.isFinite(x) && x >= min && x <= max) ? x : malo());

/** El informe, copiado campo por campo: nada de lo que venga de más llega a los archivos. */
export function validarInforme(d) {
  if (!d || typeof d !== 'object' || !Array.isArray(d.filas) || !d.filas.length) malo('No hay notas que enviar.');
  if (d.filas.length > MAX_FILAS) malo(`Son más de ${MAX_FILAS} estudiantes: envíalo por grupos o descarga los archivos.`);
  if (!(typeof d.sobre === 'number' && d.sobre > 0 && d.sobre <= 1000)) malo();
  return {
    titulo: texto(d.titulo, 160), grupo: texto(d.grupo, 200), fecha: texto(d.fecha, 60), sobre: d.sobre,
    ...(d.rotulo === 'Número' ? { rotulo: 'Número' } : {}),     // con qué se identifican: si no, la cédula
    filas: d.filas.map((f) => {
      if (!f || typeof f !== 'object' || !ESTADOS_INFORME.includes(f.estado)) malo();
      return { cedula: texto(f.cedula, 40), nombre: texto(f.nombre, 160), correo: texto(f.correo, 210), estado: f.estado,
        burbujas: numero(f.burbujas, 0, 10000), mano: numero(f.mano, 0, 10000), total: numero(f.total, 0, 10000),
        de: numero(f.de, 0, 10000), nota: numero(f.nota, 0, 1000) };
    }),
  };
}

// El informe dentro de un enlace (el botón del correo): una lista por fila, para que sea corto.
const CAMPOS = ['cedula', 'nombre', 'correo', 'estado', 'burbujas', 'mano', 'total', 'de', 'nota'];

export function compactar(informe, columna = '') {
  return { v: 1, t: informe.titulo, g: informe.grupo, f: informe.fecha, s: informe.sobre, c: columna, ...(informe.rotulo === 'Número' ? { n: 1 } : {}),
    x: informe.filas.map((f) => CAMPOS.map((k) => (k === 'estado' ? ESTADOS_INFORME.indexOf(f.estado) : f[k]))) };
}

/** Lo contrario de `compactar`, validando todo (el enlace lo puede escribir cualquiera): {informe, columna}. */
export function expandir(d) {
  if (!d || d.v !== 1 || !Array.isArray(d.x) || d.x.length > MAX_FILAS) malo();
  const filas = d.x.map((x) => {
    if (!Array.isArray(x) || x.length !== CAMPOS.length) malo();
    return Object.fromEntries(CAMPOS.map((k, i) => [k, k === 'estado' ? ESTADOS_INFORME[x[i]] : x[i]]));
  });
  return { informe: validarInforme({ titulo: d.t, grupo: d.g, fecha: d.f, sobre: d.s, filas, rotulo: d.n ? 'Número' : '' }), columna: texto(d.c, 80) };
}

/**
 * Las filas del informe: un renglón por estudiante de la lista (tenga nota o no) y por cada hoja de alguien que no está
 * en ella. `grupo` (la clave de una lista) deja solo ese grupo; `sobre` es la escala de la nota (100, 20…).
 * Devuelve {titulo, grupo, sobre, fecha, filas: [{cedula, nombre, correo, burbujas, mano, total, de, nota, estado}]};
 * `cedula` ya va escrita como en el documento de identidad (la da `formato`).
 */
export function armarInforme({ datos, registros, ajustes }, estudiantes, { grupo = '', nombreDeGrupo = '', sobre = 100, fecha = '', formato = (c) => c } = {}) {
  const deGrupo = estudiantes.filter((e) => !grupo || e.grupo === grupo);
  const porCedula = new Map(registros.filter((r) => r.cedula).map((r) => [r.cedula, r]));
  const listados = new Set(estudiantes.map((e) => e.cedula).filter(Boolean));
  const fila = (cedula, nombre, correo, reg) => {
    const base = { cedula: cedula ? formato(cedula) : '', nombre: nombre || '', correo: correo || '' };
    if (!reg) return { ...base, burbujas: null, mano: null, total: null, de: null, nota: null, estado: 'sin escanear' };
    const n = notaDe(reg, datos.ver[reg.version], ajustes);
    const estado = DE_REGISTRO[reg.estado];
    return { ...base, burbujas: n.burbujas, mano: n.mano, total: n.puntos, de: n.de,
      nota: estado === 'aprobada' && n.de > 0 ? redondear((n.puntos / n.de) * sobre) : null, estado };
  };
  const filas = deGrupo.map((e) => fila(e.cedula, e.nombre, e.correo, e.cedula ? porCedula.get(e.cedula) : null));
  if (!grupo) filas.push(...registros.filter((r) => !r.cedula || !listados.has(r.cedula)).map((r) => fila(r.cedula, r.nombre, r.correo, r)));
  // Por nombre; las hojas sin nombre, al final.
  filas.sort((a, b) => !a.nombre - !b.nombre || a.nombre.localeCompare(b.nombre, 'es') || a.cedula.localeCompare(b.cedula, 'es'));
  // cortados a lo que admite el envío por correo: con muchos grupos la lista de nombres sale larga
  const corto = (s, n) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
  return { titulo: corto(datos.t || 'Evaluación', 160), grupo: corto(nombreDeGrupo, 200), sobre, fecha, filas,
    ...(porNumero(datos) ? { rotulo: 'Número' } : {}) };
}

const CORREO = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

/** Lo que va al libro de calificaciones: quién entra en el archivo y quién no (y por qué). */
export function paraMoodle(informe) {
  const aprobadas = informe.filas.filter((f) => f.estado === 'aprobada' && f.nota !== null);
  return {
    van: aprobadas.filter((f) => CORREO.test(f.correo)),
    sinCorreo: aprobadas.filter((f) => !CORREO.test(f.correo)),
    sinNota: informe.filas.filter((f) => f.estado !== 'aprobada'),
  };
}
