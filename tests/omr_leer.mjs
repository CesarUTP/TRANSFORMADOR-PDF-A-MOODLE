// omr_leer.mjs — corre el lector del celular (docs/corregir) sobre fotos simuladas: lo usa tests/test_omr_movil.py.
//   node tests/omr_leer.mjs manifiesto.json   →  JSON con lo que leyó de cada foto
import { readFileSync } from 'node:fs';
import { corregirImagen } from '../docs/corregir/calificar.js';

const casos = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const salida = casos.map((c) => {
  const data = new Uint8Array(readFileSync(c.gris));
  const t0 = performance.now();
  const r = corregirImagen({ data, w: c.w, h: c.h }, c.datos);
  const ms = Math.round(performance.now() - t0);
  if (!r.ok) return { nombre: c.nombre, ok: false, motivo: r.motivo, ms };
  return {
    nombre: c.nombre, ok: true, ms, examen: r.examen, version: r.version, hoja: r.hoja, hojas: r.hojas, puntos: r.puntos, de: r.de, dudosas: r.dudosas, cedula: r.cedula,
    filas: r.filas.map((f) => ({ fila: f.fila, marcadas: f.marcadas, puntos: f.puntos, dudosa: f.dudosa, motivo: f.motivo })),
  };
});
process.stdout.write(JSON.stringify(salida));
