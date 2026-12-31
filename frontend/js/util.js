/**
 * util.js — ayudas sin estado: formato, escape de HTML y color.
 */

// Separadores de la forma interna (igual que backend/answer_matching.py): varias
// respuestas correctas van unidas con " | " y las opciones de un hueco Cloze con
// " / ", SIEMPRE con espacios. Sin ellos, "|", "km/h" o "TCP/IP" son texto.
export function splitAnswers(text) {
  return String(text || '').trim().split(/\s+\|\s+/).map(s => s.trim()).filter(Boolean);
}
export function splitOptions(text) {
  return String(text || '').trim().split(/\s+\/\s+/).map(s => s.trim()).filter(Boolean);
}

// Ubica cada espacio "[Letra: opción1 / opción2]" de un Cloze en `text`
// (igual que backend/answer_matching.py:find_cloze_brackets — misma lógica,
// mismo motivo). Un "[" y "]" balanceados DENTRO de una opción (ej. una
// opción de código como "arr[0]") no cierran el espacio a mitad de camino:
// antes se usaba una expresión regular que se detenía en el PRIMER "]" que
// encontrara, así que esa opción se cortaba en dos y sobraba un corchete.
// Devuelve [{start, end, letter, optionsRaw}, ...] — "end" es el índice
// justo después del "]" de cierre; "optionsRaw" aún no está partido por
// " / " (usar splitOptions para eso).
// Con /y (sticky) la expresión se prueba justo en lastIndex, sin copiar el
// texto con slice() en cada "[" (eso también era cuadrático).
const _CLOZE_SLOT_OPEN = /([A-Za-z]):\s*/y;

export function findClozeBrackets(text) {
  text = String(text || '');
  // Una sola pasada con una pila empareja cada "[" con su "]" (antes se
  // buscaba el cierre desde cada "[", y un texto con miles de "[A:" sin
  // cerrar congelaba el editor). Da lo mismo: "Letra:" no tiene corchetes.
  const cierreDe = new Map();
  const pila = [];
  for (let k = 0; k < text.length; k++) {
    if (text[k] === '[') pila.push(k);
    else if (text[k] === ']' && pila.length) cierreDe.set(pila.pop(), k);
  }
  const out = [];
  let i = 0;
  const n = text.length;
  while (i < n) {
    if (text[i] !== '[') { i++; continue; }
    _CLOZE_SLOT_OPEN.lastIndex = i + 1;
    const m = _CLOZE_SLOT_OPEN.exec(text);
    const j = cierreDe.get(i);
    if (!m || j === undefined) { i++; continue; } // sin cierre — no es un espacio válido
    out.push({ start: i, end: j + 1, letter: m[1], optionsRaw: text.slice(_CLOZE_SLOT_OPEN.lastIndex, j) });
    i = j + 1;
  }
  return out;
}

// Dibuja los íconos (Lucide) SOLO dentro de `root`. lucide.createIcons() sin
// argumentos recorre todo el documento, y con 150 tarjetas cada aviso o cada
// re-dibujo parcial lo repetía por gusto. Sin `root`, hace lo de siempre.
export function crearIconos(root) {
  if (!window.lucide) return;
  if (root) window.lucide.createIcons({ root });
  else window.lucide.createIcons();
}

// File Helpers
export function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
}

// Segura para insertar en HTML como TEXTO (innerHTML) y también dentro de un
// atributo entre comillas (title="...", data-x="...", onclick="..." con un
// argumento embebido): el truco textContent→innerHTML ya escapa & < >, pero
// NO las comillas (no hacen falta en un nodo de texto) — sin esto, un valor
// con una comilla doble cierra el atributo a la mitad (ej. un nombre de
// archivo con " en el historial de conversiones).
export function esc_html(s) {
  const div = document.createElement('div');
  div.textContent = s == null ? '' : String(s);
  return div.innerHTML.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// Traduce el motivo técnico que devuelve el validador (pensado para el
// panel de errores estricto, tipo log) a una frase en lenguaje llano
// para el resumen de preguntas omitidas — reconoce los patrones más
// comunes y da una explicación breve; si no reconoce el patrón, al
// menos le quita el prefijo "Error:" para que no se vea tan crudo.
export function humanizeSkipReason(reason) {
  reason = reason || '';
  if (/no pudo transcribir con confianza/.test(reason)) {
    return 'Tiene una imagen que no se pudo leer con claridad.';
  }
  if (/no tiene una respuesta correcta especificada/.test(reason) || /no se encontró la respuesta correcta del espacio/.test(reason)) {
    return 'El documento no marca su respuesta.';
  }
  if (/no es un número válido/.test(reason)) {
    const m = reason.match(/respuesta '([^']*)'/);
    return `La respuesta${m ? ` «${m[1]}»` : ''} no es un número.`;
  }
  if (/no coincide con ninguna de las opciones/.test(reason)) {
    return 'La respuesta marcada no coincide con ninguna opción.';
  }
  if (/inválida.*Verdadero.*Falso/.test(reason)) {
    return 'La respuesta no dice claramente «Verdadero» ni «Falso».';
  }
  if (/falta '(stem)'/.test(reason) || /no se pudo interpretar el enunciado/.test(reason)) {
    return 'No se encontró su enunciado.';
  }
  if (/falta '(options)'/.test(reason) || /opciones marcadas con letras/.test(reason) || /falta opciones válidas/.test(reason)) {
    return 'No se encontraron sus opciones.';
  }
  if (/la opción '.*' de la Pregunta \d+ \(multichoice\) no tiene texto/.test(reason)) {
    return 'Una opción quedó sin texto.';
  }
  if (/no se encontró ningún espacio en blanco/.test(reason) || /no se detectaron espacios/.test(reason) || /etiqueta Moodle vacía/.test(reason) || /espacio \[.*\] está vacío/.test(reason) || /formato inválido en espacio/.test(reason)) {
    return 'Uno de sus espacios para completar está mal formado.';
  }
  // Lo que ya llega en palabras claras desde el importador de XML.
  if (/no se puede editar aquí/.test(reason)) return reason;
  if (/no quedó entre las preguntas convertidas/.test(reason)) return reason;
  if (/no dice el orden de todos los elementos/.test(reason)) return 'El documento no dice cuál es el orden correcto.';
  if (/repite el elemento/.test(reason)) return 'Un elemento está dos veces: cambia uno.';
  if (/\(ordenar\)/.test(reason)) return 'Sus elementos no se leyeron completos: revísalos en el documento.';
  if (/columna|matching|\bpar(es)?\b|elemento/i.test(reason)) {
    return 'Sus parejas no cuadran: revísalas en el documento.';
  }
  if (/no se encontró su enunciado en el documento/.test(reason)) {
    return 'Está en la clave, pero no se encontró su enunciado.';
  }
  // Motivo que no se reconoce: se muestra tal cual, sin el prefijo técnico.
  const detalle = reason.replace(/^Error:\s*/i, '').trim();
  return detalle ? `No pasó la comprobación: ${detalle}` : 'No pasó la comprobación.';
}

// "Reducir movimiento" del sistema: el scroll animado (saltar de la
// pregunta 1 a la 50 recorre miles de px) pasa a ser instantáneo.
export function prefersReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export function scrollBehavior() {
  return prefersReducedMotion() ? 'auto' : 'smooth';
}

// "hace 5 min", "hace 2 h", "ayer"… para el aviso de borrador.
export function timeAgo(ts) {
  const min = Math.round((Date.now() - ts) / 60000);
  if (min < 1) return 'hace un momento';
  if (min < 60) return `hace ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `hace ${h} h`;
  const d = Math.round(h / 24);
  return d === 1 ? 'ayer' : `hace ${d} días`;
}

// Mensaje de respaldo cuando el servidor responde con error pero sin un
// cuerpo JSON legible (.detail) que explique qué pasó — antes se le
// mostraba al usuario un desnudo "Error (500)", que no dice nada
// accionable. Cubre los códigos que de verdad pueden ocurrir en este
// flujo (archivo muy pesado, límite de la API de IA, backend caído).
export function friendlyHttpError(status) {
  const known = {
    401: 'La aplicación perdió su conexión interna segura. Cierra la aplicación y vuelve a abrirla.',
    413: 'El archivo es demasiado pesado para procesarlo. Intenta con un PDF más liviano o divide la evaluación en partes.',
    429: 'El servicio de IA está recibiendo demasiadas solicitudes en este momento. Espera un minuto y vuelve a intentarlo.',
    500: 'Ocurrió un error inesperado en la aplicación al procesar tu evaluación.',
    502: 'La aplicación no pudo completar la solicitud. Vuelve a intentarlo en unos segundos.',
    503: 'El servicio no está disponible en este momento. Vuelve a intentarlo en unos segundos.',
    504: 'La solicitud tardó demasiado en responder. Vuelve a intentarlo — si tu evaluación es muy larga, puede tomar más tiempo del esperado.',
  };
  return known[status] || `La aplicación respondió con un error (código ${status}). Vuelve a intentarlo; si el problema persiste, revisa que el archivo no esté dañado.`;
}

// El campo `detail` de un error del backend puede ser un texto, un objeto
// ({message, errors}: lo dibuja showError) o —en un 422 de FastAPI, cuando la
// petición llega mal formada— una LISTA de {loc, msg, type}. Sin normalizarlo,
// una lista terminaba mostrándose como «[object Object]». Devuelve un texto
// legible en español, o el objeto tal cual si trae `errors` (showError sabe
// dibujarlo), o `respaldo` si no hay nada útil.
export function detalleDeError(detail, respaldo = '') {
  if (typeof detail === 'string') return detail.trim() || respaldo;
  if (Array.isArray(detail)) {
    const partes = detail.map(d => {
      if (typeof d === 'string') return d.trim();
      if (!d || typeof d !== 'object') return '';
      const campo = Array.isArray(d.loc) ? d.loc.filter(x => typeof x === 'string' && !['body', 'query', 'path'].includes(x)).pop() : '';
      const texto = d.type === 'missing' ? 'falta un dato obligatorio' : (typeof d.msg === 'string' ? d.msg.trim() : '');
      return campo && texto ? `«${campo}»: ${texto}` : (texto || (campo ? `«${campo}» no es válido` : ''));
    }).filter(Boolean);
    return partes.length ? `La solicitud no es válida (${partes.join('; ')}).` : respaldo;
  }
  if (detail && typeof detail === 'object') {
    if (Array.isArray(detail.errors)) return detail;
    for (const k of ['message', 'msg', 'detail']) {
      if (typeof detail[k] === 'string' && detail[k].trim()) return detail[k].trim();
    }
  }
  return respaldo;
}

// Textos de aviso que trae X-Question-Stats al generar el XML: los del
// constructor (`avisos`) y, si no se pudo guardar en Mis materias, su motivo
// (primero).
export function avisosDelXml(stats) {
  const s = stats && typeof stats === 'object' ? stats : {};
  const textos = (Array.isArray(s.avisos) ? s.avisos : []).filter(t => typeof t === 'string' && t.trim());
  if (s.historial_guardado === false) {
    const motivo = typeof s.aviso_historial === 'string' && s.aviso_historial.trim()
      ? s.aviso_historial.trim()
      : 'El XML se generó, pero no se pudo guardar en Mis materias. Descárgalo ahora.';
    textos.unshift(motivo);
  }
  return textos;
}

export function formatMMSS(totalSeconds) {
  const s = Math.max(0, Math.round(totalSeconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

// Abre un enlace en el navegador del sistema: la ventana de escritorio no
// abre pestañas nuevas. El launcher solo acepta su lista de sitios
// permitidos; en el navegador (modo desarrollo) se usa window.open.
export async function abrirEnlaceExterno(url) {
  if (window.pywebview?.api?.open_url) {
    try { if (await window.pywebview.api.open_url(url)) return; } catch (_) { /* se intenta abajo */ }
  }
  window.open(url, '_blank', 'noopener');
}

// ── Fórmulas (LaTeX entre \( y \)) ─────────────────────────────────────
// Moodle muestra \(…\) con MathJax; el editor muestra una vista previa con
// KaTeX (incluido en la app). Lo que no es fórmula se escapa como texto; una
// fórmula con errores se muestra en rojo en vez de romper la tarjeta.
// La misma regla que editor/texto-rico-logica.js y backend/patrones.py («\\(» no abre una fórmula).
const _FORMULA = /(?<!(?<!\\)\\)\\\(((?:(?!(?<!(?<!\\)\\)\\\()[\s\S])+?)\\\)/g;

export function tieneFormulas(texto) {
  return String(texto || '').search(_FORMULA) >= 0;
}

export function textoConFormulas(texto) {
  const t = String(texto || '');
  let html = '', pos = 0;
  for (const m of t.matchAll(_FORMULA)) {
    html += esc_html(t.slice(pos, m.index));
    html += window.katex
      ? window.katex.renderToString(m[1], { throwOnError: false, errorColor: '#d31b44', trust: false, strict: 'ignore' })
      : esc_html(m[0]);
    pos = m.index + m[0].length;
  }
  return html + esc_html(t.slice(pos));
}
