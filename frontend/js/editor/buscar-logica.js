/**
 * buscar-logica.js — a qué campo de la pantalla corresponde uno de antes, para «Deshacer» un reemplazo aunque entre
 * medias se hayan movido, agregado o borrado preguntas (el editor se vuelve a dibujar y los campos son otros). Sin DOM.
 *
 * Un campo es {sel, texto, caja}: su tipo, lo que dice y todos los textos de su pregunta. Una pregunta se reconoce por
 * lo que dice entera: si cambió, no se adivina.
 */
const limpio = t => String(t ?? '').trim();

/** Los campos con texto de una pregunta y la huella de todos ellos. `campos`: [{sel, texto}]. */
export function huellaDeCampos(campos) {
  return JSON.stringify(campos.filter(c => limpio(c.texto)).map(c => [c.sel, limpio(c.texto)]));
}

/** El lugar de `campos[i]` entre los que tienen texto (los vacíos no vuelven a dibujarse siempre). */
export const lugarDe = (campos, i) => campos.slice(0, i).filter(c => limpio(c.texto)).length;

/**
 * `previas`: [{huella, lugar}]. `actuales`: [{huella}], las cajas de ahora. Devuelve, para cada previa, la posición de
 * su caja en `actuales` o -1. Dos preguntas idénticas se reparten en orden.
 */
export function ubicarCajas(previas, actuales) {
  const libres = new Map();
  actuales.forEach((a, i) => libres.set(a.huella, [...(libres.get(a.huella) || []), i]));
  const dadas = new Map();                                  // caja de antes → caja de ahora
  return previas.map(p => {
    if (!dadas.has(p.caja)) dadas.set(p.caja, libres.get(p.huella)?.shift() ?? -1);
    return dadas.get(p.caja);
  });
}
