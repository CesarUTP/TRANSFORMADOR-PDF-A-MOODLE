// lector-trabajo.js — lee cada cuadro en segundo plano, para que la cámara y los botones no se traben.
import { corregirImagen } from './calificar.js';

self.onmessage = ({ data: { id, gris, w, h, datos } }) => {
  let r;
  try {
    r = corregirImagen({ data: new Uint8Array(gris), w, h }, datos);
    delete r.lugar;                                              // una función no viaja: la rearma quien lo pidió
  } catch { r = { ok: false, motivo: 'marcas' }; }               // un cuadro raro no detiene la cámara
  self.postMessage({ id, r });
};
