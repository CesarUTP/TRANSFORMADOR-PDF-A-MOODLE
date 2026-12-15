// lector.js — pide la lectura de una imagen al hilo de trabajo y, si el navegador no lo tiene o falla, la hace aquí.
import { corregirImagen, filasDe, versionImpresa } from './calificar.js';
import { centroDeBurbuja } from './disposicion.js';

const PLAZO_MS = 6000;

export function crearLector() {
  let obrero = null, pedidos = 0;
  const esperan = new Map();
  const rendirse = () => {
    obrero?.terminate();
    obrero = null;
    for (const listo of esperan.values()) listo(null);
    esperan.clear();
  };
  try {
    obrero = new Worker('lector-trabajo.js', { type: 'module' });
    obrero.onmessage = ({ data }) => { esperan.get(data.id)?.(data.r); esperan.delete(data.id); };
    obrero.onerror = rendirse;
  } catch { obrero = null; }

  const aqui = (img, datos) => {
    try { return corregirImagen(img, datos); } catch { return { ok: false, motivo: 'marcas' }; }
  };

  /** `img` = {data: grises, w, h}. */
  return async function leer(img, datos) {
    if (!obrero) return aqui(img, datos);
    const id = ++pedidos;
    const copia = img.data.slice().buffer;
    const r = await new Promise((listo) => {
      const plazo = setTimeout(rendirse, PLAZO_MS);
      esperan.set(id, (x) => { clearTimeout(plazo); listo(x); });
      obrero.postMessage({ id, gris: copia, w: img.w, h: img.h, datos }, [copia]);
    });
    if (!r) return aqui(img, datos);
    if (r.ok) {
      const filas = filasDe(versionImpresa(datos.ver[r.version], r.examen));
      r.lugar = (fila, j) => centroDeBurbuja(filas[fila], j);
    }
    return r;
  };
}
