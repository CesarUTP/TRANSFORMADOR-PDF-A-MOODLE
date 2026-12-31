/**
 * procedencia.js — de dónde sale la respuesta de cada pregunta y si conviene revisarla.
 *
 * Lógica pura (sin DOM, salvo el HTML que arma como texto): las pruebas de
 * pruebas.js la corren en Node y en el navegador. El backend escribe, dentro
 * del `data` de cada pregunta, campos OPCIONALES:
 *
 *   origen_respuesta  "documento" | "marca" | "ia" | "docente" | "sugerida"
 *   confianza         "alta" | "media" | "baja"
 *   page              página del original (entero, desde 1)
 *   recuadro          [x0, y0, x1, y1] de la pregunta en esa página (para la 2.0:
 *                     aquí no se dibuja, solo se conserva intacto)
 *   bloques           [primero, último] de los párrafos del Word donde está la
 *                     pregunta (3.26; un Word no tiene páginas)
 *
 * En pantalla hay UNA sola marca, «Revisar», con el motivo escrito: antes cada
 * señal tenía su etiqueta (origen, confianza, «revisar marca», «rescatada»…) y
 * una pregunta llegaba a mostrar cuatro que decían casi lo mismo. El origen y la
 * confianza se siguen guardando: de ellos salen los motivos. «docente» lo pone
 * ESTE módulo cuando el docente cambia la respuesta correcta (ver
 * respuestaCambio): lo que el docente corrige queda revisado.
 */
import { esc_html } from '../util.js';

export const ORIGENES = ['documento', 'marca', 'ia', 'docente', 'sugerida'];

/** Nombre del filtro «Para revisar» (se suma a los tipos de pregunta). */
export const FILTRO_REVISAR = 'revisar';

// De dónde salió la respuesta, en palabras: solo lo muestra la «Revisión con el original».
const ORIGEN = {
  documento: { texto: 'De la clave del documento', icono: 'file-check' },
  marca: { texto: 'De una marca del documento', icono: 'highlighter' },
  ia: { texto: 'Deducida por la IA', icono: 'sparkles' },
  sugerida: { texto: 'Sugerida por la IA', icono: 'wand-sparkles' },
  docente: { texto: 'Editada por ti', icono: 'user-pen' },
};

export const origenValido = (v) => ORIGENES.includes(v);
export const paginaValida = (v) => Number.isInteger(v) && v > 0;

/**
 * Por qué conviene revisar una pregunta antes de generar el XML: lista de frases
 * (vacía = nada que revisar). Lo más importante va primero. Un ensayo no tiene
 * respuesta que confirmar, y lo que el docente ya corrigió está revisado.
 */
export function motivosDeRevision(data, tipo) {
  const d = data && typeof data === 'object' ? data : {};
  // «Revisar la clave» (Cato en el editor, 3.15): vale también si el docente ya había corregido la respuesta, y
  // desaparece cuando cambia la pregunta (collectEditorData quita la revisión vieja, ver revision-logica.js).
  const revision = d.revision_ia && Array.isArray(d.revision_ia.frases)
    ? d.revision_ia.frases.filter(m => typeof m === 'string' && m) : [];
  if (d.origen_respuesta === 'docente') return revision;
  const conRespuesta = tipo !== 'essay';
  const baja = conRespuesta && d.confianza === 'baja';
  const precisos = [
    d.rescatada && 'La IA la había omitido: comprueba el enunciado, el tipo y la respuesta',
    d.color_review_hint && 'La marca de la respuesta no se leyó con certeza',
    d.low_confidence && 'Una imagen o parte del texto se leyó con dificultad',
    d.from_table && 'Se armó a partir de un cuadro del documento',
    // Cato (3.6): lo que no cuadró al crearla (cita que no está en el material, otra lectura, cálculo…). En una
    // conversión: las palabras que no están así en el documento (fidelidad.py).
    ...(Array.isArray(d.avisos_ia) ? d.avisos_ia.filter(m => typeof m === 'string' && m) : []),
  ].filter(Boolean);
  let principal = '';
  if (conRespuesta && d.origen_respuesta === 'sugerida') principal = 'Aceptaste una respuesta sugerida por la IA: verifícala';
  else if (conRespuesta && d.origen_respuesta === 'ia') {
    principal = baja && !precisos.length ? 'La IA dedujo la respuesta con poca seguridad: compárala con tu documento'
      : 'La IA dedujo la respuesta: confírmala con tu documento';
  } else if (baja && !precisos.length) principal = 'La respuesta es dudosa: compárala con tu documento';
  const todos = principal ? [principal, ...precisos] : precisos;
  return [...todos, ...revision.filter(m => !todos.includes(m))];
}

// ── ¿El docente ya corrigió las palabras señaladas? ─────────────────────
// La frase es la de backend/fidelidad.py (AVISO): lleva entre «» las palabras que no están así en el documento.
const _PALABRAS_AJENAS = /^(Tiene palabras que no están así en tu documento) \(([^()]*)\)/;

/** Lo que el estudiante lee de una pregunta (los mismos textos que compara fidelidad.py). */
export function textosDe(data) {
  const d = data && typeof data === 'object' ? data : {};
  return [d.stem, d.text, d.contexto, ...[d.options, d.col_a, d.col_b, d.items].flatMap(o => (o && typeof o === 'object' ? Object.values(o) : []))]
    .filter(t => typeof t === 'string' && t);
}

/** {palabra: [«anterior siguiente», …]} de unos textos, sin tildes, mayúsculas ni signos (como fidelidad._norm). */
function _entorno(textos) {
  const sitios = new Map();
  textos.forEach(t => {
    const ps = t.toLowerCase().normalize('NFKD').replace(/\p{M}+/gu, '').split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    ps.forEach((w, k) => sitios.set(w, [...(sitios.get(w) || []), `${ps[k - 1] || ''} ${ps[k + 1] || ''}`]));
  });
  return sitios;
}

/**
 * Las frases que siguen diciendo la verdad. Una palabra señalada deja de estarlo cuando el docente cambia ese punto
 * del texto (la palabra o las de sus lados); si corrige unas y otras no, la frase nombra solo las que faltan.
 * Cambiar otra parte de la pregunta no la quita, y las demás frases no se tocan.
 */
export function avisosVigentes(avisos, antes, ahora) {
  const frases = (Array.isArray(avisos) ? avisos : []).filter(a => typeof a === 'string' && a);
  if (!antes || !antes.length || !frases.some(a => _PALABRAS_AJENAS.test(a)) || antes.join('\n') === ahora.join('\n')) return frases;
  const viejo = _entorno(antes), nuevo = _entorno(ahora);
  const sigue = w => {
    if (!viejo.has(w)) return false;
    const quedan = [...(nuevo.get(w) || [])];
    return viejo.get(w).every(s => { const k = quedan.indexOf(s); if (k >= 0) quedan.splice(k, 1); return k >= 0; });
  };
  return frases.map(a => {
    const m = _PALABRAS_AJENAS.exec(a);
    if (!m) return a;
    const faltan = [...m[2].matchAll(/«([^«»]*)»/g)].map(x => x[1]).filter(sigue);
    return faltan.length ? `${m[1]} (${faltan.map(w => `«${w}»`).join(', ')})${a.slice(m[0].length)}` : '';
  }).filter(Boolean);
}

/** ¿La pregunta lleva la marca «Revisar» por cómo se leyó? (los avisos de calidad los suma panel.js). */
export function requiereRevision(data, tipo) {
  return motivosDeRevision(data, tipo).length > 0;
}

/** Cuántas preguntas conviene revisar. */
export function contarRevisarPrimero(preguntas) {
  return (preguntas || []).filter(q => q && requiereRevision(q.data, q.type)).length;
}

/**
 * La página del original ('' si la pregunta no la tiene). Con `original` (hay un PDF
 * en esta sesión) es un BOTÓN que abre la «Revisión con el original»; sin él
 * (Historial, Word, TXT) solo informa.
 */
export function paginaHtml(data, { original = false, tipo = null } = {}) {
  // Un Word no tiene páginas: con su original en esta sesión, el botón dice «Ver original».
  if (tipo === 'docx') return _verOriginalWordHtml(data, original);
  const pagina = data && data.page;
  if (!paginaValida(pagina)) return '';
  const texto = `Pág. ${pagina}`;
  const dentro = `<i data-lucide="file-text" aria-hidden="true"></i><span aria-hidden="true">${texto}</span>`;
  if (original) {
    return `<button type="button" class="proc-chip proc-pagina proc-boton" data-accion="verOriginal" data-este`
      + ` title="Ver esta pregunta en el documento original" aria-label="${texto}: ver esta pregunta en el documento original">${dentro}</button>`;
  }
  return `<span class="proc-chip proc-pagina" role="img" title="Página del documento original" aria-label="${texto}, página del documento original">${dentro}</span>`;
}

/** [primero, último] de los párrafos de un Word: dos enteros ≥ 0 con primero ≤ último. */
export const bloquesValidos = (b) => Array.isArray(b) && b.length === 2
  && b.every(v => Number.isInteger(v) && v >= 0) && b[0] <= b[1];

function _verOriginalWordHtml(data, original) {
  if (!original || !bloquesValidos(data && data.bloques)) return '';
  const texto = 'Ver original';
  return `<button type="button" class="proc-chip proc-pagina proc-boton" data-accion="verOriginal" data-este`
    + ` title="Ver esta pregunta en el documento original" aria-label="${texto}: ver esta pregunta en el documento de Word original">`
    + `<i data-lucide="file-text" aria-hidden="true"></i><span aria-hidden="true">${texto}</span></button>`;
}

/** La marca «Revisar» con sus motivos ('' si no hay ninguno). Ícono y texto, nunca solo el color. */
export function revisionHtml(motivos) {
  if (!motivos || !motivos.length) return '';
  const cuerpo = motivos.length === 1
    ? `<p><strong>Revisar:</strong> ${esc_html(motivos[0])}</p>`
    : `<p><strong>Revisar:</strong></p><ul>${motivos.map(m => `<li>${esc_html(m)}</li>`).join('')}</ul>`;
  return `<div class="card-revisar" role="note"><i data-lucide="eye" aria-hidden="true"></i><div>${cuerpo}</div></div>`;
}

/** De dónde salió la respuesta ('' si no se sabe o es un ensayo). */
export function origenHtml(data, tipo) {
  const o = data && tipo !== 'essay' && origenValido(data.origen_respuesta) ? ORIGEN[data.origen_respuesta] : null;
  return o ? `<span class="proc-chip proc-origen"><i data-lucide="${o.icono}" aria-hidden="true"></i><span>${o.texto}</span></span>` : '';
}

/**
 * Copia de una pregunta para armar lo que se envía al generar el XML, sin sus
 * imágenes (se leen de la tarjeta). Es la que conserva `origen_respuesta`,
 * `confianza`, `page` y `recuadro`: viajan dentro de `data`, que se copia entero.
 */
export function copiaSinImagenes(original) {
  const { images: _imagenes, ...datos } = (original && original.data) || {};
  return JSON.parse(JSON.stringify({ ...original, data: datos }));
}

// ── ¿La respuesta correcta cambió? ──────────────────────────────────────
/**
 * Resumen estable de la respuesta correcta de UNA tarjeta, para compararla con
 * la que tenía al dibujarse. Solo cuenta lo que cambia la respuesta: las letras
 * marcadas (no el texto de las opciones erróneas), V/F, los huecos de
 * «Completar» y su opción correcta, las parejas, el texto de respuesta corta o
 * el número. `p` trae lo que lee collectEditorData de la tarjeta.
 */
export function firmaRespuesta(tipo, p = {}) {
  const t = String(p.respuesta ?? '').trim();
  switch (tipo) {
    case 'multichoice': return `mc:${(p.letras || []).join(',')}`;
    case 'truefalse': return `tf:${t.toLowerCase()}`;
    case 'cloze': return `cl:${t}|${(p.huecos || []).join('¦')}`;
    case 'matching': return `mt:${JSON.stringify([p.colA || {}, p.colB || {}, p.pares || {}])}`;
    case 'ordering': return `or:${(p.orden || ['?']).join(',')}`;
    case 'essay': return 'es:';
    default: return `${tipo}:${t}`;
  }
}

/** ¿Cambió la respuesta desde que se dibujó la tarjeta? Sin referencia, nunca. */
export function respuestaCambio(firmaInicial, firmaActual) {
  if (typeof firmaInicial !== 'string' || typeof firmaActual !== 'string') return false;
  return firmaInicial !== firmaActual;
}

/**
 * Pone el origen «docente» en `data` si la respuesta cambió; si no, no toca nada
 * (un simple foco o clic nunca marca). Devuelve `data` (se modifica en su sitio).
 * `confianza`, `page` y `recuadro` se dejan EXACTAMENTE como estaban, salvo cuando la
 * respuesta es la que propuso la IA y el docente aceptó (`sugerida`): origen «sugerida»
 * y confianza baja.
 */
export function marcarSiCambio(data, cambio, sugerida = false) {
  if (cambio && data && typeof data === 'object') {
    if (sugerida) {
      // La respuesta es exactamente la que propuso la IA y el docente aceptó: queda dicho
      // (y con confianza baja: la IA no la leyó del documento, la propuso).
      data.origen_respuesta = 'sugerida';
      data.confianza = 'baja';
    } else {
      data.origen_respuesta = 'docente';
    }
  }
  return data;
}

/** ¿Una tarjeta entra en el filtro activo? (`all`, un tipo, o «revisar»). */
export function coincideConFiltro(filtro, { tipo, revisar }) {
  if (filtro === 'all') return true;
  if (filtro === FILTRO_REVISAR) return !!revisar;
  return tipo === filtro;
}
