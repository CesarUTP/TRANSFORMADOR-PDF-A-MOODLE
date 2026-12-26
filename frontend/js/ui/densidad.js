/**
 * densidad.js — cuántos píxeles reales hacen falta para que una imagen o un dibujo se vea nítido en cada pantalla (se
 * prueba en Node; sin DOM).
 *
 * La «densidad» es `devicePixelRatio`: 1 en un monitor corriente, 2 en una pantalla Retina, y más cuando la ventana
 * agranda la interfaz (launcher.py). Una página dibujada siempre al mismo tamaño salía borrosa en las dos últimas.
 */
export const ANCHO_MIN = 900;
export const ANCHO_MAX = 2400;      // el mismo tope del servidor (rutas_pdf.py, originales.py)

/** Ancho con que pedir al servidor una página que ocupará `css` píxeles, de cien en cien. */
export function anchoReal(css, densidad = 1) {
  const real = (Number(css) || 0) * (Number(densidad) || 1);
  return Math.min(ANCHO_MAX, Math.max(ANCHO_MIN, Math.ceil(real / 100) * 100));
}

/** Muestras por píxel de un lienzo 3D: en un monitor corriente se dibuja al doble y se reduce (bordes sin dientes). */
export function muestrasDeLienzo(densidad = 1) {
  const d = Number(densidad) || 1;
  return d < 2 ? d * 2 : Math.min(d, 4);
}
