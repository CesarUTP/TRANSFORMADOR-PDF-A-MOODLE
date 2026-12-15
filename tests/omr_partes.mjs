// omr_partes.mjs — junta los códigos de una evaluación grande como lo hace el teléfono: lo usa tests/test_omr_movil.py.
//   node tests/omr_partes.mjs direcciones.json   →  {texto: 'd=…', faltaban: n}
import { readFileSync } from 'node:fs';
import { partesDeCodigo } from '../docs/corregir/codigo.js';
import { sumarParte } from '../docs/corregir/partes.js';

let guardadas = {}, texto = null, faltaban = 0;
for (const url of JSON.parse(readFileSync(process.argv[2], 'utf8'))) {
  const parte = partesDeCodigo(url).find((p) => p.startsWith('p='));
  const r = sumarParte(guardadas, parte);
  guardadas = r.guardadas;
  if (r.texto) texto = r.texto; else faltaban += 1;
}
process.stdout.write(JSON.stringify({ texto, faltaban }));
