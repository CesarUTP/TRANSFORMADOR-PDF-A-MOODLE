/**
 * imagen-logica.js — con qué tamaño y en qué sitio se ve una imagen en Moodle (3.34). Sin DOM.
 *
 * La misma cuenta que backend/medidas_imagen.py (las dos leen tests/casos_imagenes.json): cada tamaño es una caja en la
 * que la imagen cabe entera, y nunca se agranda. Medido en Moodle 4.5: 623 px de ancho útil en una computadora.
 */
export const ANCHO_MOODLE = 623;
const CAJAS = { pequena: [300, 225], mediana: [450, 338], '': [600, 450] };
export const COMPLETA = 'completa';
// En el orden de la barra. '' es lo predeterminado.
export const TAMANOS = [
  ['pequena', 'Pequeña', 'Pequeña: hasta 300 × 225 px'],
  ['mediana', 'Mediana', 'Mediana: hasta 450 × 338 px'],
  ['', 'Grande', 'Grande: hasta 600 × 450 px, lo más grande que se ve bien en una pregunta de Moodle'],
  [COMPLETA, 'Completa', 'Completa: sin límite de alto, para una imagen con letra pequeña'],
];
export const POSICIONES = [
  ['', 'Alinear a la izquierda', 'align-left'], ['centro', 'Centrar', 'align-center'], ['derecha', 'Alinear a la derecha', 'align-right'],
];

// Respecto del enunciado (o del enunciado compartido, si la imagen es suya).
export const ANTES = 'antes';
export const LUGARES = [[ANTES, 'Antes', 'Antes del enunciado'], ['', 'Después', 'Después del enunciado']];

const _uno = (lista, v) => (lista.some(([x]) => x === v) ? v : '');
/** {tam, alin, lugar} con solo lo que se conoce y no es lo predeterminado. */
export function ajustesDe(im) {
  const tam = _uno(TAMANOS, im?.tam), alin = _uno(POSICIONES, im?.alin), lugar = _uno(LUGARES, im?.lugar);
  return { ...(tam ? { tam } : {}), ...(alin ? { alin } : {}), ...(lugar ? { lugar } : {}) };
}

/** Los píxeles de ancho con que se muestra en Moodle una imagen de `ancho` × `alto`. */
export function anchoEnMoodle(ancho, alto, tam = '') {
  if (tam === COMPLETA) return ancho;
  const [cajaAncho, cajaAlto] = CAJAS[_uno(TAMANOS, tam)];
  return Math.max(1, Math.min(ancho, cajaAncho, Math.floor((2 * cajaAlto * ancho + alto) / (2 * alto))));
}

/** {ancho, alto} con que se verá en una computadora: también una «Completa» se ajusta al ancho de la pregunta. */
export function medidasEnMoodle(ancho, alto, tam = '') {
  const a = Math.min(ANCHO_MOODLE, anchoEnMoodle(ancho, alto, tam));
  return { ancho: a, alto: Math.max(1, Math.round((a * alto) / ancho)) };
}

/** Lo que dice la barra de la imagen elegida. */
export function notaDeMedidas(ancho, alto, tam = '') {
  const m = medidasEnMoodle(ancho, alto, tam);
  const medida = `En Moodle: ${m.ancho} × ${m.alto} px`;
  if (anchoEnMoodle(ancho, alto) >= ancho && m.ancho === ancho) return `${medida}, su tamaño real`;
  return medida;
}

const _bytes = (b64, desde, hasta) => atob(b64.slice(Math.floor(desde / 3) * 4, Math.ceil(hasta / 3) * 4));

/** {ancho, alto} de un PNG o JPEG en base64 leyendo solo su cabecera; null si no se reconoce. */
export function medidasDe(b64) {
  try {
    const inicio = _bytes(b64, 0, 30);
    const c = i => inicio.charCodeAt(i);
    if (inicio.startsWith('\x89PNG')) {
      const n = i => c(i) * 0x1000000 + ((c(i + 1) << 16) | (c(i + 2) << 8) | c(i + 3));
      return n(16) > 0 && n(20) > 0 ? { ancho: n(16), alto: n(20) } : null;
    }
    if (c(0) !== 0xff || c(1) !== 0xd8) return null;
    // JPEG: de segmento en segmento hasta el que trae las medidas (SOF), sin decodificar el resto.
    for (let p = 2, vueltas = 0; vueltas < 500; vueltas++) {
      const base = Math.floor(p / 3) * 3;
      const s = _bytes(b64, p, p + 12);
      const d = i => s.charCodeAt(p - base + i);
      if (d(0) !== 0xff) return null;
      const marca = d(1);
      if (marca === 0xff) { p += 1; continue; }
      if (marca >= 0xc0 && marca <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marca)) {
        const alto = (d(5) << 8) | d(6), ancho = (d(7) << 8) | d(8);
        return ancho > 0 && alto > 0 ? { ancho, alto } : null;
      }
      const largo = (d(2) << 8) | d(3);
      if (!(largo >= 2)) return null;
      p += 2 + largo;
    }
  } catch (_) { /* base64 dañado o cortado */ }
  return null;
}

/** Los archivos de imagen de un portapapeles si lo copiado ES una imagen. Word y Excel mandan también una foto del
 *  texto copiado: si hay texto, manda el texto. */
export function imagenesPegadas(datos) {
  if (!datos || (datos.getData('text/plain') || '').trim()) return [];
  return Array.from(datos.files || []).filter(f => /^image\//.test(f.type));
}
