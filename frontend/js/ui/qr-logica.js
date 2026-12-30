/**
 * qr-logica.js — codificador de códigos QR (sin dependencias ni DOM): texto → matriz de módulos.
 *
 * Modo «byte» (UTF-8), corrección de errores L (7 %), versiones 1 a 40 y la máscara de menor penalización.
 * Lo usa «Corregir con el celular» para mostrar el enlace de la evaluación; se comprueba contra el lector de códigos del
 * navegador (BarcodeDetector) en tests y a mano. La tabla de bloques es la del estándar ISO/IEC 18004: por versión,
 * [palabras de corrección por bloque, bloques del grupo 1, datos por bloque, bloques del grupo 2, datos por bloque].
 */

const BLOQUES_L = [[7,1,19,0,0],[10,1,34,0,0],[15,1,55,0,0],[20,1,80,0,0],[26,1,108,0,0],[18,2,68,0,0],[20,2,78,0,0],[24,2,97,0,0],[30,2,116,0,0],[18,2,68,2,69],[20,4,81,0,0],[24,2,92,2,93],[26,4,107,0,0],[30,3,115,1,116],[22,5,87,1,88],[24,5,98,1,99],[28,1,107,5,108],[30,5,120,1,121],[28,3,113,4,114],[28,3,107,5,108],[28,4,116,4,117],[28,2,111,7,112],[30,4,121,5,122],[30,6,117,4,118],[26,8,106,4,107],[28,10,114,2,115],[30,8,122,4,123],[30,3,117,10,118],[30,7,116,7,117],[30,5,115,10,116],[30,13,115,3,116],[30,17,115,0,0],[30,17,115,1,116],[30,13,115,6,116],[30,12,121,7,122],[30,6,121,14,122],[30,17,122,4,123],[30,4,122,18,123],[30,20,117,4,118],[30,19,118,6,119]];
const RESTO_BITS = [0, 7, 7, 7, 7, 7, 0, 0, 0, 0, 0, 0, 0, 3, 3, 3, 3, 3, 3, 3, 4, 4, 4, 4, 4, 4, 4, 3, 3, 3, 3, 3, 3, 3, 0, 0, 0, 0, 0, 0];

/** Cuántos bytes de texto caben en la versión v (modo byte, nivel L). */
export function capacidad(v) {
  const [, n1, d1, n2, d2] = BLOQUES_L[v - 1];
  return n1 * d1 + n2 * d2 - 2 - (v >= 10 ? 1 : 0);          // menos 4 + 8 (o 16) bits de cabecera, en bytes enteros
}

/** La versión más chica que aloja `bytes` bytes, o 0 si ni la 40 alcanza. */
export function versionPara(bytes) {
  for (let v = 1; v <= 40; v++) if (bytes <= capacidad(v)) return v;
  return 0;
}

// ── Reed-Solomon sobre GF(256) (polinomio 0x11d) ──────────────────────────────
const EXP = new Uint8Array(512), LOG = new Uint8Array(256);
for (let i = 0, x = 1; i < 255; i++) { EXP[i] = x; LOG[x] = i; x <<= 1; if (x & 256) x ^= 0x11d; }
for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
const mul = (a, b) => (a && b ? EXP[LOG[a] + LOG[b]] : 0);

function generador(grado) {
  let g = [1];
  for (let i = 0; i < grado; i++) {
    const n = new Array(g.length + 1).fill(0);
    for (let j = 0; j < g.length; j++) { n[j] ^= g[j]; n[j + 1] ^= mul(g[j], EXP[i]); }
    g = n;
  }
  return g;
}

function correccion(datos, grado) {
  const g = generador(grado), r = new Array(grado).fill(0);
  for (const d of datos) {
    const f = d ^ r[0];
    r.shift(); r.push(0);
    if (f) for (let i = 0; i < grado; i++) r[i] ^= mul(g[i + 1], f);
  }
  return r;
}

// ── Mensaje: bits → palabras → bloques con su corrección, entrelazados ────────
function palabras(bytes, v) {
  const [ec, n1, d1, n2, d2] = BLOQUES_L[v - 1];
  const total = n1 * d1 + n2 * d2;
  const bits = [];
  const poner = (valor, n) => { for (let i = n - 1; i >= 0; i--) bits.push((valor >> i) & 1); };
  poner(0b0100, 4);
  poner(bytes.length, v >= 10 ? 16 : 8);
  for (const b of bytes) poner(b, 8);
  poner(0, Math.min(4, total * 8 - bits.length));
  while (bits.length % 8) bits.push(0);
  const datos = [];
  for (let i = 0; i < bits.length; i += 8) datos.push(parseInt(bits.slice(i, i + 8).join(''), 2));
  for (let relleno = 0xec; datos.length < total; relleno ^= 0xec ^ 0x11) datos.push(relleno);

  const bloques = [];
  let p = 0;
  for (let b = 0; b < n1 + n2; b++) {
    const largo = b < n1 ? d1 : d2;
    const d = datos.slice(p, p + largo); p += largo;
    bloques.push({ d, e: correccion(d, ec) });
  }
  const salida = [];
  for (let i = 0; i < Math.max(d1, d2); i++) for (const b of bloques) if (i < b.d.length) salida.push(b.d[i]);
  for (let i = 0; i < ec; i++) for (const b of bloques) salida.push(b.e[i]);
  return salida;
}

// ── La matriz ─────────────────────────────────────────────────────────────────
function centrosDeAlineacion(v) {
  if (v === 1) return [];
  const n = Math.floor(v / 7) + 2, tam = v * 4 + 17;
  const paso = v === 32 ? 26 : Math.ceil((tam - 13) / (n - 1) / 2) * 2;
  const c = [6];
  for (let i = n - 2; i >= 0; i--) c.push(tam - 7 - i * paso);
  return c;
}

function bitsDeFormato(mascara) {                        // nivel L = 01
  const d = (0b01 << 3) | mascara;
  let r = d << 10;
  for (let i = 4; i >= 0; i--) if ((r >> (i + 10)) & 1) r ^= 0x537 << i;
  return ((d << 10) | r) ^ 0x5412;
}

function bitsDeVersion(v) {
  let r = v << 12;
  for (let i = 5; i >= 0; i--) if ((r >> (i + 12)) & 1) r ^= 0x1f25 << i;
  return (v << 12) | r;
}

const MASCARAS = [
  (r, c) => (r + c) % 2 === 0, (r) => r % 2 === 0, (r, c) => c % 3 === 0, (r, c) => (r + c) % 3 === 0,
  (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0, (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
  (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0, (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0,
];

function penalizacion(m) {
  const n = m.length;
  let p = 0;
  for (let t = 0; t < 2; t++) {                         // filas y columnas
    for (let i = 0; i < n; i++) {
      let corrida = 1;
      for (let j = 1; j < n; j++) {
        const a = t ? m[j][i] : m[i][j], b = t ? m[j - 1][i] : m[i][j - 1];
        if (a === b) { corrida++; if (corrida === 5) p += 3; else if (corrida > 5) p++; } else corrida = 1;
      }
      for (let j = 0; j + 10 < n + 0; j++) {            // 1011101 con 4 claros de un lado
        const f = (k) => (t ? m[j + k][i] : m[i][j + k]);
        const a = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0], b = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1];
        let ia = true, ib = true;
        for (let k = 0; k < 11; k++) { const x = f(k) ? 1 : 0; if (x !== a[k]) ia = false; if (x !== b[k]) ib = false; }
        if (ia) p += 40;
        if (ib) p += 40;
      }
    }
  }
  for (let i = 0; i < n - 1; i++) for (let j = 0; j < n - 1; j++) if (m[i][j] === m[i][j + 1] && m[i][j] === m[i + 1][j] && m[i][j] === m[i + 1][j + 1]) p += 3;
  let oscuros = 0;
  for (const f of m) for (const x of f) if (x) oscuros++;
  p += Math.floor(Math.abs((oscuros * 100) / (n * n) - 50) / 5) * 10;
  return p;
}

/**
 * Codifica un texto. Devuelve { version, tam, modulos } (modulos[fila][columna] = true si es oscuro) o
 * { error } si no cabe (más de ~2 950 bytes) .
 */
export function codificar(texto) {
  const bytes = new TextEncoder().encode(texto);
  const v = versionPara(bytes.length);
  if (!v) return { error: 'El texto es demasiado largo para un código QR.' };
  const tam = v * 4 + 17;
  const m = Array.from({ length: tam }, () => new Array(tam).fill(false));
  const fijo = Array.from({ length: tam }, () => new Array(tam).fill(false));
  const poner = (r, c, x) => { m[r][c] = x; fijo[r][c] = true; };

  const buscador = (r0, c0) => {
    for (let dr = -1; dr <= 7; dr++) for (let dc = -1; dc <= 7; dc++) {
      const r = r0 + dr, c = c0 + dc;
      if (r < 0 || c < 0 || r >= tam || c >= tam) continue;
      const borde = dr === -1 || dr === 7 || dc === -1 || dc === 7;
      const fuera = dr === 0 || dr === 6 || dc === 0 || dc === 6;
      const dentro = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
      poner(r, c, !borde && (fuera || dentro));
    }
  };
  buscador(0, 0); buscador(0, tam - 7); buscador(tam - 7, 0);
  const centros = centrosDeAlineacion(v);
  for (const r of centros) for (const c of centros) {
    if ((r === 6 && c === 6) || (r === 6 && c === tam - 7) || (r === tam - 7 && c === 6)) continue;
    for (let dr = -2; dr <= 2; dr++) for (let dc = -2; dc <= 2; dc++) poner(r + dr, c + dc, Math.max(Math.abs(dr), Math.abs(dc)) !== 1);
  }
  for (let i = 8; i < tam - 8; i++) { poner(6, i, i % 2 === 0); poner(i, 6, i % 2 === 0); }
  poner(tam - 8, 8, true);                               // módulo oscuro
  for (let i = 0; i < 9; i++) { fijo[8][i] = true; fijo[i][8] = true; }          // lugar del formato (se llena después)
  for (let i = 0; i < 8; i++) { fijo[8][tam - 1 - i] = true; fijo[tam - 1 - i][8] = true; }
  if (v >= 7) {
    const bv = bitsDeVersion(v);
    for (let i = 0; i < 18; i++) { const x = ((bv >> i) & 1) === 1, a = Math.floor(i / 3), b = (i % 3) + tam - 11; poner(a, b, x); poner(b, a, x); }
  }

  // datos en zigzag desde abajo a la derecha
  const msg = palabras(bytes, v);
  const bits = [];
  for (const w of msg) for (let i = 7; i >= 0; i--) bits.push((w >> i) & 1);
  for (let i = 0; i < RESTO_BITS[v - 1]; i++) bits.push(0);
  let k = 0;
  for (let c = tam - 1, arriba = true; c > 0; c -= 2, arriba = !arriba) {
    if (c === 6) c--;
    for (let f = 0; f < tam; f++) {
      const r = arriba ? tam - 1 - f : f;
      for (let dc = 0; dc < 2; dc++) {
        const cc = c - dc;
        if (!fijo[r][cc]) { m[r][cc] = k < bits.length ? bits[k] === 1 : false; k++; }
      }
    }
  }

  const conMascara = (mk) => {
    const x = m.map((f) => f.slice());
    for (let r = 0; r < tam; r++) for (let c = 0; c < tam; c++) if (!fijo[r][c] && MASCARAS[mk](r, c)) x[r][c] = !x[r][c];
    const fmt = bitsDeFormato(mk);
    for (let i = 0; i < 15; i++) {
      const bit = ((fmt >> i) & 1) === 1;
      if (i < 6) x[i][8] = bit; else if (i < 8) x[i + 1][8] = bit; else x[tam - 15 + i][8] = bit;
      if (i < 8) x[8][tam - 1 - i] = bit; else if (i < 9) x[8][15 - i] = bit; else x[8][15 - i - 1] = bit;
    }
    return x;
  };
  let mejor = null, menor = Infinity;
  for (let mk = 0; mk < 8; mk++) { const x = conMascara(mk); const p = penalizacion(x); if (p < menor) { menor = p; mejor = x; } }
  return { version: v, tam, modulos: mejor };
}

/** El código como un <svg> (texto): módulos oscuros sobre fondo blanco con su zona de silencio de 4 módulos.
 *  Sin nombre propio: lo lleva el recuadro que lo contiene (index.html, #corregir-qr). */
export function aSvg(qr, { modulo = 4, silencio = 4, color = '#000' } = {}) {
  const lado = (qr.tam + silencio * 2) * modulo;
  let d = '';
  for (let r = 0; r < qr.tam; r++) {
    let c = 0;
    while (c < qr.tam) {
      if (!qr.modulos[r][c]) { c++; continue; }
      let e = c;
      while (e < qr.tam && qr.modulos[r][e]) e++;
      d += `M${(c + silencio) * modulo} ${(r + silencio) * modulo}h${(e - c) * modulo}v${modulo}h-${(e - c) * modulo}z`;
      c = e;
    }
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${lado} ${lado}" width="${lado}" height="${lado}" shape-rendering="crispEdges" aria-hidden="true"><rect width="${lado}" height="${lado}" fill="#fff"/><path d="${d}" fill="${color}"/></svg>`;
}
