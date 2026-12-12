/**
 * calendario-logica.js — la parte pura del calendario propio (sin DOM): meses, semanas y movimientos por teclado.
 *
 * Las fechas viajan como «AAAA-MM-DD» (lo mismo que da y recibe <input type="date">). Todo se calcula en UTC para que
 * un cambio de hora no corra un día.
 */

export const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
/** La semana empieza en domingo (como el selector que traía el navegador). */
export const DIAS = [
  { corto: 'D', largo: 'domingo' }, { corto: 'L', largo: 'lunes' }, { corto: 'M', largo: 'martes' }, { corto: 'M', largo: 'miércoles' },
  { corto: 'J', largo: 'jueves' }, { corto: 'V', largo: 'viernes' }, { corto: 'S', largo: 'sábado' },
];

const dosDigitos = n => String(n).padStart(2, '0');

/** «2026-12-11» desde año, mes (0–11) y día. */
export function isoDe(anio, mes, dia) {
  return `${String(anio).padStart(4, '0')}-${dosDigitos(mes + 1)}-${dosDigitos(dia)}`;
}

/** { anio, mes (0–11), dia } de un «AAAA-MM-DD» real; null si no lo es (también «2026-02-30»). */
export function partesDe(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso == null ? '' : iso));
  if (!m) return null;
  const anio = Number(m[1]), mes = Number(m[2]) - 1, dia = Number(m[3]);
  const f = new Date(Date.UTC(anio, mes, dia));
  if (anio < 1 || f.getUTCFullYear() !== anio || f.getUTCMonth() !== mes || f.getUTCDate() !== dia) return null;
  return { anio, mes, dia };
}

function desdeFecha(f) {
  return isoDe(f.getUTCFullYear(), f.getUTCMonth(), f.getUTCDate());
}

/** La fecha `n` días después (o antes, con n negativo). */
export function sumarDias(iso, n) {
  const p = partesDe(iso);
  if (!p) return null;
  return desdeFecha(new Date(Date.UTC(p.anio, p.mes, p.dia + n)));
}

/** La fecha `n` meses después, con el día recortado al último del mes (31 de enero + 1 mes = 28 o 29 de febrero). */
export function sumarMeses(iso, n) {
  const p = partesDe(iso);
  if (!p) return null;
  const destino = new Date(Date.UTC(p.anio, p.mes + n, 1));
  const ultimo = new Date(Date.UTC(destino.getUTCFullYear(), destino.getUTCMonth() + 1, 0)).getUTCDate();
  return isoDe(destino.getUTCFullYear(), destino.getUTCMonth(), Math.min(p.dia, ultimo));
}

/** Seis semanas (de domingo a sábado) que cubren el mes: [[{ iso, dia, delMes }]]. Seis siempre, para que el alto no salte. */
export function semanasDe(anio, mes) {
  const primero = new Date(Date.UTC(anio, mes, 1));
  const inicio = 1 - primero.getUTCDay();
  const semanas = [];
  for (let s = 0; s < 6; s++) {
    const fila = [];
    for (let d = 0; d < 7; d++) {
      const f = new Date(Date.UTC(anio, mes, inicio + s * 7 + d));
      fila.push({ iso: desdeFecha(f), dia: f.getUTCDate(), delMes: f.getUTCMonth() === mes });
    }
    semanas.push(fila);
  }
  return semanas;
}

/** «diciembre de 2026». */
export function tituloDe(anio, mes) {
  return `${MESES[mes]} de ${anio}`;
}

/** «viernes 11 de diciembre de 2026» (lo que lee un lector de pantalla al llegar a un día). */
export function nombreLargo(iso) {
  const p = partesDe(iso);
  if (!p) return '';
  const dia = new Date(Date.UTC(p.anio, p.mes, p.dia)).getUTCDay();
  return `${DIAS[dia].largo} ${p.dia} de ${MESES[p.mes]} de ${p.anio}`;
}

/**
 * Dónde cae el foco con una tecla de movimiento, o null si la tecla no mueve.
 * Flechas: día y semana · Inicio y Fin: domingo y sábado de la semana · RePág y AvPág: mes (con Mayús, año).
 */
export function moverConTecla(iso, tecla, { mayus = false } = {}) {
  const p = partesDe(iso);
  if (!p) return null;
  const dia = new Date(Date.UTC(p.anio, p.mes, p.dia)).getUTCDay();
  switch (tecla) {
    case 'ArrowLeft': return sumarDias(iso, -1);
    case 'ArrowRight': return sumarDias(iso, 1);
    case 'ArrowUp': return sumarDias(iso, -7);
    case 'ArrowDown': return sumarDias(iso, 7);
    case 'Home': return sumarDias(iso, -dia);
    case 'End': return sumarDias(iso, 6 - dia);
    case 'PageUp': return sumarMeses(iso, mayus ? -12 : -1);
    case 'PageDown': return sumarMeses(iso, mayus ? 12 : 1);
    default: return null;
  }
}

/** Hoy como «AAAA-MM-DD» en la hora del equipo (no en UTC: a las 8 p. m. de Panamá ya es «mañana» en UTC). */
export function hoyIso(ahora = new Date()) {
  return isoDe(ahora.getFullYear(), ahora.getMonth(), ahora.getDate());
}
