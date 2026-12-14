// arrastre-logica.js — qué se puede soltar en el editor sin que la ventana deje Cátedra.

/** ¿Soltarlo haría que la ventana abra otra cosa? Un archivo, o un enlace fuera de un campo de texto.
 *  `tipos`: los del arrastre; `enCampo`: si cae en un campo donde escribir. */
export function sacariaDeLaApp(tipos, enCampo) {
  const t = Array.from(tipos || []);
  if (t.includes('Files')) return true;
  return t.includes('text/uri-list') && !enCampo;
}
