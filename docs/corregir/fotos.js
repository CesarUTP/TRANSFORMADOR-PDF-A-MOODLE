// fotos.js — la foto pequeña de cada hoja, si el docente la pide (ante un reclamo). Van en IndexedDB, solo en este
// teléfono. Si el navegador no deja, no pasa nada: la nota se guarda igual.

const BASE = 'catedra.corregir.fotos';
const TABLA = 'fotos';

let abierta = null;
function abrir() {
  abierta ||= new Promise((listo, fallo) => {
    const p = indexedDB.open(BASE, 1);
    p.onupgradeneeded = () => p.result.createObjectStore(TABLA);
    p.onsuccess = () => listo(p.result);
    p.onerror = () => { abierta = null; fallo(p.error); };
  });
  return abierta;
}

async function operar(modo, hacer) {
  try {
    const t = (await abrir()).transaction(TABLA, modo);
    const pedido = hacer(t.objectStore(TABLA));
    await new Promise((listo, fallo) => { t.oncomplete = listo; t.onerror = () => fallo(t.error); t.onabort = () => fallo(t.error); });
    return pedido?.result;
  } catch { return undefined; }
}

const rango = (prefijo) => IDBKeyRange.bound(prefijo, `${prefijo}￿`);
const llave = (clave, id, hoja) => `${clave}|${id}|${hoja}`;

export const guardarFoto = (clave, id, hoja, blob) => operar('readwrite', (t) => t.put(blob, llave(clave, id, hoja)));

/** Las fotos de un registro: [{hoja, blob}]. */
export async function leerFotos(clave, id) {
  const prefijo = `${clave}|${id}|`;
  const llaves = await operar('readonly', (t) => t.getAllKeys(rango(prefijo)));
  const blobs = await operar('readonly', (t) => t.getAll(rango(prefijo)));
  return (llaves || []).map((k, i) => ({ hoja: Number(k.slice(prefijo.length)), blob: blobs?.[i] })).filter((f) => f.blob);
}

export const borrarFotos = (prefijo) => operar('readwrite', (t) => t.delete(rango(prefijo)));
export const borrarTodasLasFotos = () => operar('readwrite', (t) => t.clear());

/** Cuando dos registros se juntan, las fotos pasan al que queda. */
export async function moverFotos(clave, de, a) {
  for (const f of await leerFotos(clave, de)) await guardarFoto(clave, a, f.hoja, f.blob);
  await borrarFotos(`${clave}|${de}|`);
}
