// lote.js — las imágenes que hay dentro de un PDF de escáner, sin librerías: casi todos los escáneres guardan cada
// página como un JPEG. Lo demás (blanco y negro comprimido de otra forma) no se puede leer así. Sin DOM.

const ANCHO_MINIMO = 500;          // menos que eso es un logo, no una página escaneada
export const MAX_PAGINAS = 200;

/** {paginas: los JPEG (Uint8Array) de las primeras MAX_PAGINAS, en el orden en que están guardados; hay: cuántas trae}. */
export function jpegsDePdf(buffer) {
  const bytes = new Uint8Array(buffer);
  const texto = new TextDecoder('latin1').decode(bytes);        // un byte, un carácter: las posiciones coinciden
  const salida = [];
  let desde = 0, hay = 0;
  for (;;) {
    const i = texto.indexOf('stream', desde);
    if (i < 0) break;
    desde = i + 6;
    if (texto.slice(i - 3, i) === 'end') continue;
    const antes = texto.slice(Math.max(0, i - 2000), i);
    const dic = antes.slice(antes.lastIndexOf(' obj') + 1);
    if (!dic.includes('/DCTDecode') || !/\/Subtype\s{0,4}\/Image/.test(dic)) continue;
    const filtros = /\/Filter\s{0,4}\[([^\]]{0,200})\]/.exec(dic)?.[1];
    if (filtros && filtros.trim() !== '/DCTDecode') continue;
    if (Number(/\/Width\s{1,4}(\d{1,6})/.exec(dic)?.[1]) < ANCHO_MINIMO) continue;
    let inicio = i + 6;
    if (bytes[inicio] === 13) inicio++;
    if (bytes[inicio] === 10) inicio++;
    if (bytes[inicio] !== 0xff || bytes[inicio + 1] !== 0xd8) continue;
    const largo = Number(/\/Length\s{1,4}(\d{1,9})(?!\s{0,4}\d)/.exec(dic)?.[1]);
    const fin = largo ? inicio + largo : texto.indexOf('endstream', inicio);
    if (fin <= inicio || fin > bytes.length) continue;
    hay++;
    if (salida.length < MAX_PAGINAS) salida.push(bytes.subarray(inicio, fin));
    desde = fin;
  }
  return { paginas: salida, hay };
}
