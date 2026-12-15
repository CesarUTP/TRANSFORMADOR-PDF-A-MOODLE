// archivos.js — el PDF, el Excel y el archivo de Moodle de un informe de notas. Sin librerías ni DOM: el mismo código
// corre en el teléfono y en la función que envía el reporte. Todos devuelven bytes (Uint8Array).

import { paraMoodle } from './informe.js';

const utf8 = new TextEncoder();
const cifra = (n) => (n === null || n === undefined ? '' : String(Math.round(n * 100) / 100).replace('.', ','));
const COLUMNAS = ['N.º', 'Cédula', 'Estudiante', 'Burbujas', 'A mano', 'Puntos', 'De', 'Nota', 'Estado'];

/** «Programación · Parcial 1» → «Notas - Programacion - Parcial 1 - 1AB123»: sin signos que un teléfono rechace. */
export function nombreDeArchivo(informe) {
  const limpio = ['Notas', informe.titulo, informe.grupo].filter(Boolean).join(' - ').normalize('NFD').replace(/\p{Diacritic}/gu, '');
  return limpio.replace(/[^A-Za-z0-9 _.-]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 90) || 'Notas';
}

const filaDeTabla = (f, i) => [i + 1, f.cedula, f.nombre || 'Sin nombre', f.burbujas, f.mano, f.total, f.de, f.nota, f.estado];

// ── Moodle: Calificaciones → Importar → Archivo CSV ──────────────────────────
/** `Dirección de correo,<columna>`, con punto decimal (Moodle lo acepta en cualquier idioma). Solo notas aprobadas. */
export function csvDeMoodle(informe, columna) {
  const celda = (x) => (/[",\n\r]/.test(x) ? `"${x.replace(/"/g, '""')}"` : x);
  // Una hoja de cálculo tomaría por fórmula un nombre que empiece por = + - @.
  const nombre = String(columna).replace(/[\r\n\t]+/g, ' ').replace(/^[\s=+\-@]+/, '').trim() || 'Evaluación';
  const filas = [['Dirección de correo', nombre], ...paraMoodle(informe).van.map((f) => [f.correo, String(f.nota)])];
  return utf8.encode(filas.map((f) => f.map((x) => celda(String(x))).join(',')).join('\r\n') + '\r\n');
}

// ── Excel ───────────────────────────────────────────────────────────────────
const CRC = new Uint32Array(256).map((_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});
function crc32(bytes) {
  let c = 0xffffffff;
  for (const b of bytes) c = CRC[(c ^ b) & 255] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function unir(partes) {
  const salida = new Uint8Array(partes.reduce((n, p) => n + p.length, 0));
  let i = 0;
  for (const p of partes) { salida.set(p, i); i += p.length; }
  return salida;
}

/** Un ZIP sin comprimir: lo justo para un .xlsx. */
function zip(archivos) {
  const cabeza = (largo) => { const v = new DataView(new ArrayBuffer(largo)); return { v, u8: new Uint8Array(v.buffer) }; };
  const locales = [], centrales = [];
  let donde = 0;
  for (const [nombre, texto] of archivos) {
    const n = utf8.encode(nombre), datos = utf8.encode(texto), crc = crc32(datos);
    const l = cabeza(30);
    [[0, 0x04034b50, 4], [4, 20, 2], [6, 0x800, 2], [12, 0x21, 2], [14, crc, 4], [18, datos.length, 4], [22, datos.length, 4], [26, n.length, 2]]
      .forEach(([p, x, t]) => (t === 4 ? l.v.setUint32(p, x, true) : l.v.setUint16(p, x, true)));
    const c = cabeza(46);
    [[0, 0x02014b50, 4], [4, 20, 2], [6, 20, 2], [8, 0x800, 2], [14, 0x21, 2], [16, crc, 4], [20, datos.length, 4], [24, datos.length, 4], [28, n.length, 2], [42, donde, 4]]
      .forEach(([p, x, t]) => (t === 4 ? c.v.setUint32(p, x, true) : c.v.setUint16(p, x, true)));
    locales.push(l.u8, n, datos);
    centrales.push(c.u8, n);
    donde += 30 + n.length + datos.length;
  }
  const central = unir(centrales);
  const fin = cabeza(22);
  fin.v.setUint32(0, 0x06054b50, true);
  fin.v.setUint16(8, archivos.length, true);
  fin.v.setUint16(10, archivos.length, true);
  fin.v.setUint32(12, central.length, true);
  fin.v.setUint32(16, donde, true);
  return unir([...locales, central, fin.u8]);
}

const xml = (s) => String(s).replace(/[^\t\n\r\x20-퟿-�\u{10000}-\u{10FFFF}]/gu, '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const letraDe = (i) => String.fromCharCode(65 + i);

/** La libreta: una hoja «Notas» con el título, los encabezados fijos y los números como números. */
export function xlsx(informe) {
  const celda = (ref, v, estilo = 0) => {
    if (v === null || v === undefined || v === '') return estilo ? `<c r="${ref}" s="${estilo}"/>` : '';
    if (typeof v === 'number') return `<c r="${ref}" s="${estilo}"><v>${v}</v></c>`;
    return `<c r="${ref}" s="${estilo}" t="inlineStr"><is><t xml:space="preserve">${xml(v)}</t></is></c>`;
  };
  const renglon = (n, valores, estilo) => `<row r="${n}">${valores.map((v, i) => celda(`${letraDe(i)}${n}`, v, estilo)).join('')}</row>`;
  const titulos = [...COLUMNAS];
  titulos[1] = informe.rotulo || 'Cédula';
  titulos[7] = `Nota sobre ${cifra(informe.sobre)}`;
  const subtitulo = [informe.grupo, informe.fecha].filter(Boolean).join(' · ');
  const filas = [renglon(1, [informe.titulo], 1), renglon(2, [subtitulo], 0), renglon(4, titulos, 2),
    ...informe.filas.map((f, i) => renglon(i + 5, filaDeTabla(f, i), 0))];
  const anchos = [6, 16, 38, 11, 10, 10, 8, 16, 15];
  const NS = 'http://schemas.openxmlformats.org';
  const cabecera = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
  return zip([
    ['[Content_Types].xml', `${cabecera}<Types xmlns="${NS}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>`],
    ['_rels/.rels', `${cabecera}<Relationships xmlns="${NS}/package/2006/relationships"><Relationship Id="rId1" Type="${NS}/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ['xl/workbook.xml', `${cabecera}<workbook xmlns="${NS}/spreadsheetml/2006/main" xmlns:r="${NS}/officeDocument/2006/relationships"><sheets><sheet name="Notas" sheetId="1" r:id="rId1"/></sheets></workbook>`],
    ['xl/_rels/workbook.xml.rels', `${cabecera}<Relationships xmlns="${NS}/package/2006/relationships"><Relationship Id="rId1" Type="${NS}/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="${NS}/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`],
    ['xl/styles.xml', `${cabecera}<styleSheet xmlns="${NS}/spreadsheetml/2006/main"><fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="14"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left/><right/><top/><bottom style="thin"/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="0" fontId="2" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1"/></cellXfs></styleSheet>`],
    ['xl/worksheets/sheet1.xml', `${cabecera}<worksheet xmlns="${NS}/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="4" topLeftCell="A5" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${anchos.map((a, i) => `<col min="${i + 1}" max="${i + 1}" width="${a}" customWidth="1"/>`).join('')}</cols><sheetData>${filas.join('')}</sheetData><pageSetup orientation="landscape" paperSize="1"/></worksheet>`],
  ]);
}

// ── PDF ─────────────────────────────────────────────────────────────────────
// Anchos de Helvetica (milésimas) para los caracteres 32–126; una letra con tilde mide como sin ella.
const ANCHOS = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556,
  278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667,
  944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
  278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584];

const ancho = (texto, puntos, negrita) => [...texto].reduce((n, c) => {
  const base = c.normalize('NFD').charCodeAt(0);
  return n + (ANCHOS[base - 32] ?? 556);
}, 0) * (negrita ? 1.06 : 1) * puntos / 1000;

function recortar(texto, maximo, puntos, negrita) {
  if (ancho(texto, puntos, negrita) <= maximo) return texto;
  let t = texto;
  while (t && ancho(`${t}...`, puntos, negrita) > maximo) t = t.slice(0, -1);
  return `${t.trimEnd()}...`;
}

// Los signos tipográficos que WinAnsi guarda fuera de Latin-1.
const WINANSI = { '€': 128, '‚': 130, '„': 132, '…': 133, '‘': 145, '’': 146, '“': 147, '”': 148, '•': 149, '–': 150, '—': 151 };

/** Una cadena de PDF en WinAnsi: las tildes y la eñe están; lo demás sale como «?». */
function cadena(texto) {
  let s = '';
  for (const c of String(texto)) {
    const n = c.charCodeAt(0);
    if (c === '(' || c === ')' || c === '\\') s += `\\${c}`;
    else if (n >= 32 && n < 127) s += c;
    else if (n >= 160 && n <= 255 && c.length === 1) s += `\\${n.toString(8)}`;
    else s += WINANSI[c] ? `\\${WINANSI[c].toString(8)}` : '?';
  }
  return `(${s})`;
}

const PAGINA = { ancho: 792, alto: 612, margen: 40 };        // carta apaisada
const CAMPOS = [['N.º', 28, 1], ['Cédula', 90, 0], ['Estudiante', 250, 0], ['Burbujas', 56, 1], ['A mano', 50, 1], ['Puntos', 48, 1], ['De', 40, 1], ['Nota', 60, 1], ['Estado', 90, 0]];

/** La lista para archivar: una tabla en carta apaisada, con los encabezados repetidos en cada página. */
export function pdf(informe) {
  const { margen } = PAGINA;
  const total = CAMPOS.reduce((n, c) => n + c[1], 0);
  const paginas = [];
  let ops = [], y = 0;
  const texto = (x, alto, s, puntos, negrita = false) => ops.push(`BT /${negrita ? 'F2' : 'F1'} ${puntos} Tf ${x.toFixed(1)} ${alto.toFixed(1)} Td ${cadena(s)} Tj ET`);
  const linea = (alto, gris) => ops.push(`${gris} G 0.6 w ${margen} ${alto} m ${margen + total} ${alto} l S`);
  const celdas = (valores, negrita) => {
    let x = margen;
    CAMPOS.forEach(([, w, derecha], i) => {
      const s = recortar(String(valores[i]), w - 8, 9, negrita);
      texto(derecha ? x + w - 4 - ancho(s, 9, negrita) : x + 4, y, s, 9, negrita);
      x += w;
    });
  };
  const nueva = () => {
    ops = [];
    paginas.push(ops);
    y = PAGINA.alto - margen - 14;
    texto(margen, y, recortar(informe.titulo, total, 14, true), 14, true);
    y -= 16;
    const aprobadas = informe.filas.filter((f) => f.estado === 'aprobada').length;
    texto(margen, y, recortar([informe.grupo, informe.fecha, `${aprobadas} de ${informe.filas.length} con nota`, `Nota sobre ${cifra(informe.sobre)}`].filter(Boolean).join('   ·   '), total, 9), 9);
    y -= 24;
    celdas(CAMPOS.map((c, i) => (i === 1 ? informe.rotulo || c[0] : c[0])), true);
    linea(y - 5, 0);
    y -= 18;
  };
  nueva();
  informe.filas.forEach((f, i) => {
    if (y < margen + 20) nueva();
    celdas([i + 1, f.cedula, f.nombre || 'Sin nombre', cifra(f.burbujas), cifra(f.mano), cifra(f.total), cifra(f.de), cifra(f.nota), f.estado], false);
    linea(y - 5, 0.82);
    y -= 17;
  });
  paginas.forEach((pagina, i) => {
    ops = pagina;
    const s = `Página ${i + 1} de ${paginas.length}`;
    texto(PAGINA.ancho - margen - ancho(s, 8), margen - 18, s, 8);
  });

  const objetos = ['<< /Type /Catalog /Pages 2 0 R >>', `<< /Type /Pages /Count ${paginas.length} /Kids [${paginas.map((_, i) => `${5 + i * 2} 0 R`).join(' ')}] >>`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>', '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>'];
  paginas.forEach((pagina, i) => {
    const flujo = pagina.join('\n');
    objetos.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${PAGINA.ancho} ${PAGINA.alto}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${6 + i * 2} 0 R >>`,
      `<< /Length ${flujo.length} >>\nstream\n${flujo}\nendstream`);
  });
  // Todo es ASCII (las tildes van escapadas): el largo del texto es el número de bytes.
  let salida = '%PDF-1.4\n';
  const donde = objetos.map((o, i) => { const p = salida.length; salida += `${i + 1} 0 obj\n${o}\nendobj\n`; return p; });
  const tabla = salida.length;
  salida += `xref\n0 ${objetos.length + 1}\n0000000000 65535 f \n${donde.map((p) => `${String(p).padStart(10, '0')} 00000 n \n`).join('')}trailer\n<< /Size ${objetos.length + 1} /Root 1 0 R >>\nstartxref\n${tabla}\n%%EOF\n`;
  return utf8.encode(salida);
}

export const TIPOS = {
  pdf: { extension: 'pdf', mime: 'application/pdf' },
  xlsx: { extension: 'xlsx', mime: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' },
  moodle: { extension: 'csv', mime: 'text/csv' },
};

/** El archivo pedido: {nombre, mime, bytes}. */
export function crearArchivo(tipo, informe, columna) {
  const { extension, mime } = TIPOS[tipo];
  const bytes = tipo === 'pdf' ? pdf(informe) : tipo === 'xlsx' ? xlsx(informe) : csvDeMoodle(informe, columna);
  return { nombre: `${nombreDeArchivo(informe)}${tipo === 'moodle' ? ' - Moodle' : ''}.${extension}`, mime, bytes };
}
