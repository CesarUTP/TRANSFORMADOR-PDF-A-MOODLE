// omr_cruce.mjs — saca de docs/corregir (JavaScript) lo que tests/test_omr_movil.py compara con backend/omr.py.
//   node tests/omr_cruce.mjs entrada.json  →  JSON
// entrada: { centros: [[pos, j]], codigos: [[examen, version, hoja]], puntajes: [[correctas, marcadas, pts]], enlaces: [texto] }
import { readFileSync } from 'node:fs';
import { codigo, centrosDeMarcas, centrosLaterales, centroDeBurbuja, leerCodigo, PAPELES_MM, RADIO_BURBUJA } from '../docs/corregir/disposicion.js';
import { puntajeDeFila } from '../docs/corregir/calificar.js';
import { decodificar } from '../docs/corregir/enlace.js';

const e = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const salida = {
  centros: e.centros.map(([pos, j]) => centroDeBurbuja({ pos }, j)),
  radio: RADIO_BURBUJA,
  marcas: Object.fromEntries(Object.keys(PAPELES_MM).map((p) => [p, [...centrosDeMarcas(...PAPELES_MM[p]), ...centrosLaterales(...PAPELES_MM[p])]])),
  codigos: e.codigos.map(([a, b, c]) => { const bits = codigo(a, b, c); return { bits, leido: leerCodigo(bits) }; }),
  puntajes: e.puntajes.map(([c, m, p]) => puntajeDeFila(c, m, p)),
};
salida.enlaces = [];
for (const t of e.enlaces) salida.enlaces.push(await decodificar(t));
// enlaces que no deben abrirse: { nombre: 'ok' | 'rechazado' }
salida.malos = {};
for (const [nombre, t] of Object.entries(e.malos || {})) {
  try { await decodificar(t); salida.malos[nombre] = 'ok'; } catch { salida.malos[nombre] = 'rechazado'; }
}
process.stdout.write(JSON.stringify(salida));
