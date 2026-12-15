// codigo.js — reconoce un código de Cátedra: el que trae la dirección, el que lee la cámara o un enlace pegado. Sin DOM.

/**
 * Las partes del enlace («d=…» la evaluación, «g=…» una lista de estudiantes, «p=…» un trozo de una evaluación grande)
 * o null si eso no es de Cátedra. Nunca se abre la dirección escaneada: solo se toma lo que va después del «#», y
 * `enlace.js` valida su contenido.
 */
export function partesDeCodigo(texto) {
  const una = String.raw`(?:[dg]=[A-Za-z0-9_=-]+|p=[a-z0-9]{1,12}\.[1-9]\.[1-9]\.[A-Za-z0-9_-]+)`;
  const m = new RegExp(String.raw`(?:#|^\s*)(${una}(?:&${una})*)`).exec(String(texto ?? ''));
  if (!m) return null;
  const partes = m[1].split('&');
  return partes.filter((p) => p[0] !== 'g').length > 1 ? null : partes;
}
