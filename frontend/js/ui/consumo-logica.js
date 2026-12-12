/**
 * consumo-logica.js — cómo se escriben las cifras del consumo de la IA (lógica pura; ver ui/consumo.js).
 */

const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

const conDecimales = (n, d) => n.toLocaleString('es', { minimumFractionDigits: d, maximumFractionDigits: d });

/** Dólares. Cada uso vale centésimas de centavo: por debajo de $1 se escriben cuatro decimales. */
export function dinero(valor) {
  const n = Number(valor) || 0;
  if (n <= 0) return '$0';
  if (n < 0.0001) return 'menos de $0,0001';
  return '$' + conDecimales(n, n < 1 ? 4 : 2);
}

/** El costo de un uso: «sin precio» si Google contestó con un modelo cuyo precio no se conoce. */
export function costoDeUso({ costo, sin_precio: sinPrecio }) {
  if (sinPrecio && !(Number(costo) > 0)) return 'sin precio';
  return dinero(costo) + (sinPrecio ? ' o más' : '');
}

export function numero(n) {
  return (Number(n) || 0).toLocaleString('es');
}

/** «12 dic» para un día («2026-12-12») y «dic 2026» para un mes («2026-12»). Sin pasar por Date: nada de husos. */
export function etiquetaDePunto(fecha) {
  const [anio, mes, dia] = String(fecha).split('-').map(Number);
  if (!MESES[mes - 1]) return String(fecha);
  return dia ? `${dia} ${MESES[mes - 1]}` : `${MESES[mes - 1]} ${anio}`;
}

/** «12 dic, 17:56» a partir de «2026-12-12T17:56». */
export function fechaDeUso(iso) {
  const [fecha, hora = ''] = String(iso).split('T');
  return hora ? `${etiquetaDePunto(fecha)}, ${hora.slice(0, 5)}` : etiquetaDePunto(fecha);
}

export function textoDeUsos(n) {
  return n === 1 ? '1 uso' : `${numero(n)} usos`;
}

/** Lo que se lee al pasar por una barra. */
export function lecturaDePunto(punto) {
  if (!punto.usos) return `${etiquetaDePunto(punto.fecha)}: sin uso`;
  return `${etiquetaDePunto(punto.fecha)}: ${dinero(punto.costo)} en ${textoDeUsos(punto.usos)}`;
}

/** Alto de cada barra en % del mayor. Un día con algo nunca queda invisible; uno sin nada no tiene barra. */
export function alturas(puntos) {
  const mayor = Math.max(0, ...puntos.map(p => p.costo));
  return puntos.map(p => {
    if (!p.usos) return 0;
    return mayor > 0 ? Math.max(2, Math.round((p.costo / mayor) * 1000) / 10) : 2;
  });
}
