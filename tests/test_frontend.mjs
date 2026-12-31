// Pruebas del frontend sin navegador (para la terminal y el CI).
//
//   node tests/test_frontend.mjs
//
// 1. Corre EXACTAMENTE las mismas pruebas de lógica pura que frontend/pruebas.html
//    (están en frontend/js/pruebas.js; aquí solo se prepara un DOM falso mínimo).
// 2. Comprueba que todo frontend/js/**/*.js (salvo vendor/) no tiene errores de
//    sintaxis y que sus importaciones relativas apuntan a archivos que existen.
//
// Sin dependencias: solo Node >= 20. No toca la red, la clave ni los datos.
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, readdirSync, readFileSync, rmSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const RAIZ = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const JS = join(RAIZ, 'frontend', 'js');
let fallas = 0;
const ok = (t) => console.log(`  ok   ${t}`);
const falla = (t, d = '') => { fallas++; console.log(`  FALLA ${t}${d ? ' — ' + d : ''}`); };

// ── DOM falso mínimo ─────────────────────────────────────────────────
// Solo lo que tocan los módulos que importa pruebas.js: getElementById,
// createElement('div') con textContent/innerHTML/style/remove, body.append y
// localStorage. Los módulos no se modifican: se les da este entorno antes del import.
class Elemento {
  constructor() { this.id = ''; this.textContent = ''; this.style = {}; this.offsetWidth = 0; this._padre = null; this.hijos = []; }
  get innerHTML() { return String(this.textContent).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  append(...nodos) { for (const n of nodos) { n._padre = this; this.hijos.push(n); } }
  remove() { if (this._padre) this._padre.hijos = this._padre.hijos.filter(h => h !== this); this._padre = null; }
  buscar(id) {
    for (const h of this.hijos) { if (h.id === id) return h; const r = h.buscar(id); if (r) return r; }
    return null;
  }
}
const body = new Elemento();
const almacen = new Map();
const localStorageFalso = {
  getItem: (k) => (almacen.has(k) ? almacen.get(k) : null),
  setItem: (k, v) => { almacen.set(k, String(v)); },
  removeItem: (k) => { almacen.delete(k); },
};
const poner = (nombre, valor) => Object.defineProperty(globalThis, nombre, { value: valor, configurable: true, writable: true });
poner('document', { body, createElement: () => new Elemento(), getElementById: (id) => body.buscar(id) });
poner('window', {});
poner('localStorage', localStorageFalso); // Node 22+ trae un localStorage propio: se reemplaza

// ── 1. Pruebas de lógica ─────────────────────────────────────────────
console.log('Pruebas de lógica del frontend (las mismas de pruebas.html):');
const { ejecutarPruebas } = await import(pathToFileURL(join(JS, 'pruebas.js')).href);
const resultados = ejecutarPruebas();
for (const { nombre, error } of resultados) {
  if (error === null) ok(nombre); else falla(nombre, error);
}
console.log(`  (${resultados.length} pruebas de lógica)`);

// ── 2. Sintaxis e importaciones de todo frontend/js ──────────────────
console.log('Sintaxis e importaciones de frontend/js/**/*.js:');
function archivosJs(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const ruta = join(dir, e.name);
    if (e.isDirectory()) return e.name === 'vendor' ? [] : archivosJs(ruta);
    return e.name.endsWith('.js') ? [ruta] : [];
  });
}
// También el corrector del celular (docs/corregir): lo publica Vercel tal cual, sin pasos de compilación.
const archivos = [...archivosJs(JS), ...archivosJs(join(RAIZ, 'docs', 'corregir'))].sort();
// `node --check` trata un .js como CommonJS si no hay "type": "module", así que
// cada archivo se copia con extensión .mjs a una carpeta temporal para comprobar
// su sintaxis como módulo ES (igual que lo carga el navegador).
const tmp = mkdtempSync(join(tmpdir(), 'conv-front-'));
try {
  for (const [i, f] of archivos.entries()) {
    const rel = relative(RAIZ, f).split(sep).join('/');
    const copia = join(tmp, `${i}.mjs`);
    copyFileSync(f, copia);
    let bien = true;
    try {
      execFileSync(process.execPath, ['--check', copia], { stdio: 'pipe' });
    } catch (e) {
      bien = false;
      const msg = String(e.stderr || e.message).split('\n').filter(Boolean).slice(0, 4).join(' | ');
      falla(`${rel}: error de sintaxis`, msg.replace(/\S*conv-front-\S*\.mjs/g, rel));
    }
    const codigo = readFileSync(f, 'utf8');
    for (const m of codigo.matchAll(/(?:^|\n)\s*(?:import|export)\s[^'"`;]*?from\s*['"](\.{1,2}\/[^'"]+)['"]|(?:^|\n)\s*import\s*['"](\.{1,2}\/[^'"]+)['"]/g)) {
      const dest = resolve(dirname(f), m[1] || m[2]);
      if (!existsSync(dest)) { bien = false; falla(`${rel}: la importación «${m[1] || m[2]}» no existe`); }
    }
    if (bien) ok(rel);
  }
} finally {
  rmSync(tmp, { recursive: true, force: true });
}

// ── 3. Los recorridos guiados apuntan a elementos que existen ─────────
// Un paso cuyo elemento se renombró dejaría de mostrarse sin avisar (tour.js salta lo que no encuentra).
// Aquí se comprueba que cada #id, .clase y [atributo] de un paso aparece en index.html o en los módulos.
console.log('Recorridos guiados (frontend/js/ui/tour-logica.js):');
{
  const { TOURS } = await import(pathToFileURL(join(JS, 'ui', 'tour-logica.js')).href);
  const fuentes = [readFileSync(join(RAIZ, 'frontend', 'index.html'), 'utf8'), ...archivos.map((f) => readFileSync(f, 'utf8'))].join('\n');
  const hay = (token) => fuentes.includes(token);
  for (const [nombre, t] of Object.entries(TOURS)) {
    let bien = true;
    for (const [i, p] of t.pasos.entries()) {
      if (!p.titulo || !p.texto) { bien = false; falla(`${nombre} paso ${i + 1}: sin título o sin texto`); }
      // El elemento que se resalta y las condiciones del paso (`si` / `sin`).
      for (const selector of [p.el, p.si, p.sin].filter(Boolean)) {
        for (const m of String(selector).matchAll(/#([\w-]+)|\.([\w-]+)|\[data-accion="([\w]+)"\]/g)) {
          const token = m[1] ? `id="${m[1]}"` : m[2] ? m[2] : `data-accion="${m[3]}"`;
          if (!hay(token)) { bien = false; falla(`${nombre} paso ${i + 1}: «${selector}» no existe (falta ${token})`); }
        }
      }
    }
    if (bien) ok(`${nombre}: ${t.pasos.length} pasos`);
  }
}

// ── 4. Las acciones que usan el botón pulsado lo reciben (data-este) ─────
// app.js llama ACCIONES[nombre] con el elemento solo si lleva data-este. Una función cuyo primer parámetro es el
// botón (btn, boton) y un botón sin data-este = un clic que no hace nada (pasó con «Revisar la clave» en la 3.15).
console.log('\nAcciones que reciben el botón (data-este):');
{
  const fuentes = [readFileSync(join(RAIZ, 'frontend', 'index.html'), 'utf8'), ...archivos.map((f) => readFileSync(f, 'utf8'))].join('\n');
  const conBoton = new Set();
  for (const m of fuentes.matchAll(/export (?:async )?function (\w+)\((?:btn|boton)\b/g)) conBoton.add(m[1]);
  let revisadas = 0;
  for (const nombre of conBoton) {
    for (const m of fuentes.matchAll(new RegExp(`data-accion="${nombre}"`, 'g'))) {
      const desde = fuentes.lastIndexOf('<', m.index);
      const hasta = fuentes.indexOf('>', m.index);
      const etiqueta = fuentes.slice(desde, hasta);
      // Solo etiquetas de verdad: «<button … data-accion=» en el mismo renglón (no un selector dentro del código).
      if (!/^<(button|a|div|span|li|label|input|select)\b[^<\n'`]*$/.test(fuentes.slice(desde, m.index))) continue;
      revisadas++;
      if (!/\bdata-este\b|\bdata-arg(-n)?=/.test(etiqueta)) falla(`data-accion="${nombre}" sin data-este: su función no recibe el botón`, etiqueta.slice(0, 120));
    }
  }
  if (fallas === 0) ok(`${revisadas} botones de ${conBoton.size} acciones`);
}

// ── 5. El corrector del celular: la lista del grupo y las notas ─────────
console.log('\nCorrector del celular (lista y notas):');
{
  const corregir = (n) => import(pathToFileURL(join(RAIZ, 'docs', 'corregir', n)).href);
  const G = await corregir('grupo.js');
  const R = await corregir('registro.js');
  const escritorio = await import(pathToFileURL(join(JS, 'ui', 'corregir-logica.js')).href);
  const igual = (real, esperado, t) => (JSON.stringify(real) === JSON.stringify(esperado) ? ok(t) : falla(t, `salió ${JSON.stringify(real)}`));

  const parte = (i, e) => ({ v: 1, g: '1AB', m: 'Materia', k: 'abc', i, n: 2, d: ['u.example'], e });
  let grupos = G.ponerParte({}, G.validarGrupo(parte(2, [['-4-222-1111', 'DOS, BETO', '', -1]])));
  igual(G.partesQueFaltan(grupos.abc), [1], 'una lista en dos códigos dice cuál falta');
  grupos = G.ponerParte(grupos, G.validarGrupo(parte(1, [['-8-123-456', 'UNO, ANA', 'ana', 0]])));
  const lista = G.estudiantesDe(grupos, ['abc', 'no-existe']);
  igual([G.partesQueFaltan(grupos.abc), lista.length, lista[0].correo], [[], 2, 'ana@u.example'], 'las dos partes se juntan, con el correo armado');
  // Un código ajeno no puede reemplazar una lista guardada sin que se pregunte (ver app.js, recibir).
  const uno = G.validarGrupo(parte(1, [['-8-123-456', 'UNO, ANA', 'ana', 0]]));
  igual([G.cambiaLista({}, uno), G.cambiaLista(grupos, uno), G.cambiaLista({ abc: { ...grupos.abc, partes: { 2: grupos.abc.partes[2] } } }, uno),
    G.cambiaLista(grupos, G.validarGrupo(parte(1, [['-8-123-456', 'OTRA, PERSONA', 'x', 0]]))), G.cambiaLista(grupos, { ...uno, n: 1 })],
    [false, false, false, true, true], 'solo cambia una lista lo que de verdad la reemplaza');
  const { codigosDelGrupo } = await import('../frontend/js/grupos-logica.js');
  igual([codigosDelGrupo({ codigo_materia: '0756', horario: '2686' }), codigosDelGrupo({ horario: '2686' }), codigosDelGrupo({})],
    ['cód. de asignatura 0756 · cód. de hora 2686', 'cód. de hora 2686', ''], 'los códigos de asignatura y de hora del grupo');
  let rechazos = 0;
  for (const mala of [null, {}, parte(3, []), parte(1, [['1', 2, 3, 0]]), { ...parte(1, []), k: '' }]) {
    try { G.validarGrupo(mala); } catch { rechazos++; }
  }
  igual(rechazos, 5, 'un código de lista mal formado se rechaza');

  igual(G.claveDeLectura({ completa: true, letra: '', provincia: '8', tomo: '0123', asiento: '00456' }), '-8-123-456', 'la cédula leída, sin ceros de relleno');
  igual(G.claveDeTexto('pe 12 345'), 'PE--12-345', 'la cédula escrita a mano (PE)');
  igual(G.claveDeTexto('20-14-6063'), '-20-14-6063', 'la cédula provisional de la universidad');
  const { casos: cedulas } = JSON.parse(readFileSync(new URL('./casos_cedula.json', import.meta.url), 'utf8'));
  igual(cedulas.filter(([t, k]) => G.claveDeTexto(t) !== k), [], `la misma clave que en la computadora (${cedulas.length} cédulas)`);

  // Guía → «Con otra IA»: dos instrucciones con un solo formato; la de convertir nunca resuelve y la de crear no lleva esa prohibición.
  const { instrucciones, PALABRAS, MODOS } = await import(pathToFileURL(join(RAIZ, 'frontend', 'js', 'ui', 'otra-ia-logica.js')));
  const [deConvertir, deCrear] = MODOS.map(instrucciones);
  igual([deConvertir, deCrear].map(t => PALABRAS.filter((p, i) => !t.includes(`\n${i + 1}   ${p}`) || !t.includes(`TIPO ${i + 1} –`))), [[], []], 'las dos enseñan los ocho tipos y sus palabras de RESPUESTAS');
  igual([/SIN_RESPUESTA/.test(deConvertir), /TRANSCRIPTOR/.test(deConvertir), /SIN_RESPUESTA|TRANSCRIPTOR|original/.test(deCrear), /undefined|\$\{/.test(deConvertir + deCrear)], [true, true, false, false],
    'convertir no resuelve; crear no habla de un original');
  igual([/DATOS DE LA EVALUACIÓN/.test(deCrear), /DATOS DE LA EVALUACIÓN/.test(deConvertir)], [true, false], 'solo la de crear pide datos');

  // El asistente lee el código él mismo (cámara, foto o enlace pegado): solo acepta lo que va tras el «#».
  const { partesDeCodigo } = await corregir('codigo.js');
  igual([partesDeCodigo('https://catedra-edu.vercel.app/corregir/#d=Ab_-1&g=Zz'), partesDeCodigo('  g=Qk0  '), partesDeCodigo('https://otro.example/corregir/#d=Ab')],
    [['d=Ab_-1', 'g=Zz'], ['g=Qk0'], ['d=Ab']], 'del enlace escaneado o pegado solo salen sus partes');
  igual([partesDeCodigo('https://ejemplo.com/otra-cosa'), partesDeCodigo('https://ejemplo.com/?d=Ab'), partesDeCodigo('#d=A&d=B'), partesDeCodigo(''), partesDeCodigo(null)],
    [null, null, null, null, null], 'un código ajeno, dos evaluaciones a la vez o nada: no es de Cátedra');
  igual([G.claveDeTexto('beto'), G.claveDeTexto('8 123 456')], [null, '-8-123-456'], 'un nombre no es una cédula; con espacios sí');
  igual([G.formatoCedula('-8-123-456'), G.formatoCedula('PE--12-345'), G.formatoCedula('AV-8-12-345')], ['8-123-456', 'PE-12-345', '8-AV-12-345'], 'como se escribe en la cédula');
  igual(G.buscarEstudiante(lista, '-8-123-456').tipo, 'exacta', 'cédula de la lista');
  igual(G.buscarEstudiante(lista, '-4-222-1112').tipo, 'cercana', 'una cifra distinta: se propone, pero hay que confirmar');
  igual(G.buscarEstudiante(lista, '-9-999-999').tipo, 'ninguna', 'no está en la lista');
  igual(G.buscarEstudiante([{ cedula: '-1-1-11' }, { cedula: '-1-1-12' }], '-1-1-13').tipo, 'ninguna', 'con dos parecidas no se adivina');
  igual([G.terminaEn('-8-123-456', '0456'), G.terminaEn('-8-123-456', '0465')], [true, false], 'las 4 últimas cifras de la segunda hoja');

  const ver = { f: [['ABCD', 'B', 100, '1', false, 0, 1, 1, 1], ['ABCD', 'AC', 200, '2', true, 0, 1, 2, 1], ['VF', 'V', 100, '3', false, 1, 1, 3, 1]], w: [['4', 500]] };
  const lectura = (hoja, marcas) => ({ hoja, filas: marcas.map(([fila, m, dudosa]) => ({ fila, marcadas: m.split(''), dudosa: !!dudosa })) });
  let reg = R.nuevoRegistro('r1', 0, { cedula: '-8-123-456', nombre: 'UNO, ANA' });
  reg = R.ponerPagina(reg, lectura(0, [[0, 'B'], [1, 'A', true]]));
  let n = R.notaDe(reg, ver);
  igual([n.burbujas, n.de, n.dudosas, n.faltanPaginas, n.faltanMano], [2, 9, 1, [1], ['4']], 'una hoja de dos: media respuesta en la de varias y lo que falta');
  reg = R.ponerPagina(reg, lectura(1, [[2, 'F']]));
  reg = { ...reg, manual: { 4: 4.5 } };
  n = R.notaDe(reg, ver);
  igual([n.puntos, n.mano, n.faltanPaginas, n.faltanMano], [6.5, 4.5, [], []], 'las dos hojas y lo escrito suman');
  igual(R.notaDe(reg, { ...ver, f: [ver.f[0], ver.f[1], ['VF', 'F', 100, '3', false, 1, 1, 3, 1]] }).puntos, 7.5, 'con la clave corregida, la nota se recalcula sin volver a escanear');
  const vieja = R.desdeHojaVieja({ version: 0, puntos: 3, de: 9, marcas: [[0, 'B'], [1, 'AC']], dudosas: 0, hora: 1 }, [ver]);
  igual([vieja.estado, R.notaDe(vieja, ver).burbujas], ['aprobado', 3], 'lo que guardaba el corrector anterior se conserva');

  // borrar un grupo al terminar el semestre: quien está además en otra materia conserva aquellas notas
  const doble = { cedula: '-8-123-456', grupo: '' };
  const almacen = {
    grupos: { g1: { n: 1, partes: { 1: [['-8-123-456', 'UNO, ANA', ''], ['-4-222-1111', 'DOS, BETO', '']] } }, g2: { n: 1, partes: { 1: [['-8-123-456', 'UNO, ANA', '']] } } },
    evaluaciones: {
      progra: { grupos: ['g1'], registros: [{ ...doble, grupo: 'g1' }, { cedula: '-4-222-1111', grupo: 'g1' }, { cedula: '', grupo: '' }] },
      redes: { grupos: ['g2'], registros: [{ ...doble, grupo: 'g2' }] },
      ambas: { grupos: ['g1', 'g2'], registros: [doble, { cedula: '-4-222-1111', grupo: '' }] },
      sinLista: { grupos: [], registros: [{ cedula: '-4-222-1111', grupo: '' }] },
    },
  };
  G.quitarGrupo(almacen, 'g1');
  igual(Object.values(almacen.evaluaciones).map((e) => e.registros.map((r) => r.cedula)), [[''], ['-8-123-456'], ['-8-123-456'], []],
    'borrar un grupo quita las notas de sus estudiantes, no las de otra materia');
  igual([Object.keys(almacen.grupos), almacen.evaluaciones.ambas.grupos], [['g2'], ['g2']], 'y su lista');

  const todos = [{ id: 1, materia_id: 2, materia: 'A', nombre: '1AB', horario: '10', estudiantes: 1 }, { id: 2, materia_id: 3, materia: 'B', nombre: '1CD', horario: '', estudiantes: 30 }];
  igual(escritorio.gruposDeEntrada(todos, 3).map((g) => [g.id, g.marcado, g.rotulo]),
    [[2, true, 'B — 1CD — 30 estudiantes'], [1, false, 'A — 1AB · cód. de hora 10 — 1 estudiante']], 'primero y marcados, los grupos de la materia');
  igual([escritorio.rotuloDeCodigo([{ clave: true }], 0), escritorio.rotuloDeCodigo([{ clave: true }, { clave: false }], 1)],
    ['', 'Código 2 de 2: lista de estudiantes'], 'cada código dice qué lleva');

  // las descargas: lo que va al PDF, al Excel y a Moodle
  const I = await corregir('informe.js');
  const A = await corregir('archivos.js');
  const datos = { t: 'Programación · Parcial “1”', ver: [ver] };
  const aprobada = { ...reg, estado: 'aprobado' };
  const fuera = { ...R.nuevoRegistro('r9', 0, { cedula: '-3-1-1' }), estado: 'pendiente' };
  const gente = [{ cedula: '-8-123-456', nombre: 'UNO, ANA', correo: 'ana@u.example', grupo: 'abc' }, { cedula: '-4-222-1111', nombre: 'DOS, BETO', correo: '', grupo: 'abc' }];
  const informe = I.armarInforme({ datos, registros: [aprobada, fuera] }, gente, { sobre: 20, formato: G.formatoCedula });
  igual(informe.filas.map((f) => [f.cedula, f.estado, f.nota]),
    [['4-222-1111', 'sin escanear', null], ['8-123-456', 'aprobada', 14.44], ['3-1-1', 'pendiente', null]], 'toda la lista y quien no está en ella, con la nota en la escala pedida');
  igual(I.armarInforme({ datos, registros: [aprobada, fuera] }, gente, { grupo: 'abc' }).filas.length, 2, 'un solo grupo deja fuera a quien no está en su lista');
  const largo = I.armarInforme({ datos: { ...datos, t: 'T'.repeat(200) }, registros: [] }, gente, { nombreDeGrupo: '1AB123 · 4567, '.repeat(20) });
  igual([largo.titulo.length, largo.grupo.length], [160, 200], 'con muchos grupos el informe no pasa de lo que admite el envío');
  const texto = (b) => new TextDecoder().decode(b);
  igual(texto(A.csvDeMoodle(informe, '=Parcial, "1"')), 'Dirección de correo,"Parcial, ""1"""\r\nana@u.example,14.44\r\n', 'Moodle: solo notas aprobadas con correo, sin fórmulas en el encabezado');
  igual(texto(A.csvDeMoodle(informe, ' = =1+1')).split('\r\n')[0], 'Dirección de correo,1+1', 'ni con espacios entre los signos');
  igual([I.paraMoodle(informe).van.length, I.paraMoodle(informe).sinCorreo.length, I.paraMoodle(informe).sinNota.length], [1, 0, 2], 'quién entra en el archivo de Moodle');
  const libro = A.xlsx(informe);
  const vista = new DataView(libro.buffer);
  const fin = libro.length - 22;
  igual([vista.getUint32(0, true), vista.getUint32(fin, true), vista.getUint16(fin + 10, true)], [0x04034b50, 0x06054b50, 6], 'el Excel es un ZIP con sus seis partes');
  igual([texto(libro).includes('<c r="H6" s="0"><v>14.44</v></c>'), texto(libro).includes('Parcial “1”')], [true, true], 'las notas van como números y el título se conserva');
  const hoja = texto(A.pdf(I.armarInforme({ datos, registros: [] }, Array.from({ length: 60 }, (_, i) => ({ cedula: `-8-1-${i}`, nombre: `ÑÚ (${i})`, correo: '' })), {})));
  const tabla = Number(/startxref\n(\d+)/.exec(hoja)[1]);
  const posiciones = [...hoja.slice(tabla).matchAll(/^(\d{10}) 00000 n/gm)].map((m) => Number(m[1]));
  igual([hoja.startsWith('%PDF-1.4'), hoja.includes('/Count 3'), posiciones.every((x, i) => hoja.startsWith(`${i + 1} 0 obj`, x)), /[^\x00-\x7f]/.test(hoja)],
    [true, true, true, false], 'el PDF pagina solo, con su índice correcto y las tildes escapadas');
  igual(A.crearArchivo('moodle', informe, 'Parcial').nombre, 'Notas - Programacion Parcial 1 - Moodle.csv', 'nombre de archivo sin signos raros');

  // Lo guardado en el teléfono: ni se dice «guardada» sin serlo ni se escribe encima de lo que no se pudo leer (3.29)
  const U = await corregir('guardado.js');
  const deposito = (inicial = {}, tope = Infinity) => {
    const metodos = {
      getItem(k) { return Object.hasOwn(this, k) ? this[k] : null; },
      setItem(k, v) {
        const otras = Object.keys(this).filter((x) => x !== k).reduce((s, x) => s + x.length + this[x].length, 0);
        if (otras + k.length + v.length > tope) throw new DOMException('lleno', 'QuotaExceededError');
        this[k] = v;
      },
      removeItem(k) { delete this[k]; },
    };
    return Object.assign(Object.create(metodos), inicial);
  };
  const LL = 'catedra.corregir.v1';
  const lleno = deposito({}, 60);
  const vacio = U.abrirAlmacen(lleno, LL);
  igual([U.escribirAlmacen(lleno, LL, vacio), U.escribirAlmacen(null, LL, vacio), U.escribirAlmacen(deposito(), LL, vacio)], [false, false, true],
    'guardar dice si de verdad quedó guardado (sin espacio, sin permiso)');
  for (const [que, crudo] of [['a medias', '{"evaluaciones":{"a":{"registros":[{"id":"r1"'], ['que no es un almacén', '[1,2]'], ['justo del tamaño que cabe', `{"x":"${'n'.repeat(500)}`]]) {
    const d = deposito({ [LL]: crudo, otra: '1' }, crudo.length + LL.length + 6);
    const a = U.abrirAlmacen(d, LL);
    igual([Object.keys(a.evaluaciones), d[LL], U.danados(d).map(([, x]) => x)], [[], undefined, [crudo]], `lo guardado ${que}: se aparta entero en vez de perderse`);
  }
  const sano = deposito();
  U.escribirAlmacen(sano, LL, { ...vacio, ultima: 'x', ilegibles: { vieja: { datos: 5 } } });
  igual([U.abrirAlmacen(sano, LL).ultima, U.abrirAlmacen(sano, LL).ilegibles, U.danados(sano)], ['x', { vieja: { datos: 5 } }, []], 'lo sano se lee igual y no se aparta nada');

  // Un escáner con más páginas de las que se leen de una vez: se dice cuántas quedaron fuera
  const L = await corregir('lote.js');
  const deEscaner = (n) => new TextEncoder().encode(`%PDF-1.4\n${Array.from({ length: n }, (_, i) => `${i + 1} 0 obj\n<</Type/XObject/Subtype /Image/Width 1200/Height 1600/Filter /DCTDecode/Length 4>>\nstream\nJPEG\nendstream\nendobj\n`).join('')}`);
  const conJpeg = (n) => { const b = deEscaner(n); for (let i = 0; i < b.length - 4; i++) if (b[i] === 74 && b[i + 1] === 80 && b[i + 2] === 69 && b[i + 3] === 71) { b[i] = 0xff; b[i + 1] = 0xd8; } return b.buffer; };
  igual([3, 200, 260].map((n) => { const r = L.jpegsDePdf(conJpeg(n)); return [r.paginas.length, r.hay]; }), [[3, 3], [200, 200], [200, 260]], 'un PDF de 260 páginas: se leen 200 y se sabe que había 260');

  // «Cómo se sube a Moodle»: la casilla se crea antes (con la que crea el importador, Moodle puede rechazar las notas)
  const pagina = readFileSync(join(RAIZ, 'docs', 'corregir', 'index.html'), 'utf8');
  const pasos = [...((/Cómo se sube a Moodle<\/summary>([\s\S]*?)<\/details>/.exec(pagina) || [])[1] || '').matchAll(/<li>([\s\S]*?)<\/li>/g)].map((m) => m[1]);
  const crear = pasos.findIndex((x) => x.includes('Configuración Calificaciones') && x.includes('Añadir ítem de calificación') && x.includes('100'));
  const importar = pasos.findIndex((x) => x.includes('Importar'));
  igual([crear, importar > crear, /casilla que creaste/.test(pasos.at(-1) || ''), pasos.some((x) => /va a «Nuevo ítem/.test(x))], [0, true, true, false], 'para Moodle: primero la casilla, después importar y asignarla');
  const guardada = Number((/const VERSION = 'corregir-(\d+)'/.exec(readFileSync(join(RAIZ, 'docs', 'corregir', 'sw.js'), 'utf8')) || [])[1]);
  igual(guardada >= 12, true, 'los teléfonos que ya la tienen guardada reciben esos pasos');

  // Sin internet o con una red que no contesta: la página abre con lo guardado
  const { runInNewContext } = await import('node:vm');
  const red = { modo: 'bien', pedidos: 0 };
  const cajon = new Map([['/corregir/', 'página guardada'], ['/corregir/app.js', 'código guardado']]);
  const oyentes = {};
  const resp = (cuerpo, ok_ = true) => ({ ok: ok_, type: 'basic', cuerpo, clone() { return this; } });
  runInNewContext(readFileSync(join(RAIZ, 'docs', 'corregir', 'sw.js'), 'utf8').replace('ESPERA_PAGINA = 3000, ESPERA_ARCHIVO = 8000', 'ESPERA_PAGINA = 40, ESPERA_ARCHIVO = 60'), {
    self: { addEventListener: (n, f) => { oyentes[n] = f; }, location: { origin: 'https://x.example' } }, URL, AbortController, setTimeout, clearTimeout, Date,
    caches: { open: async () => ({ match: async (r) => { const g = cajon.get(new URL(r.url).pathname); return g && resp(g); }, put: async () => {} }) },
    fetch: (r, { signal } = {}) => {
      red.pedidos++;
      if (red.modo === 'bien') return Promise.resolve(resp('de la red'));
      if (red.modo === 'error') return Promise.resolve(resp('fallo del servidor', false));
      if (red.modo === 'sin') return Promise.reject(new TypeError('sin red'));
      return new Promise((_, no) => signal?.addEventListener('abort', () => no(new Error('cortado'))));
    },
  });
  const pedir = async (ruta, mode = 'no-cors') => {
    let r;
    oyentes.fetch({ request: { method: 'GET', url: `https://x.example${ruta}`, mode }, respondWith: (p) => { r = p; } });
    return (await r).cuerpo;
  };
  igual([await pedir('/corregir/', 'navigate'), await pedir('/corregir/app.js')], ['de la red', 'de la red'], 'con red: siempre lo último');
  for (const modo of ['sin', 'error']) { red.modo = modo; igual(await pedir('/corregir/', 'navigate'), 'página guardada', `red ${modo === 'sin' ? 'sin conexión' : 'con el servidor caído'}: lo guardado`); }
  red.modo = 'bien'; await pedir('/corregir/', 'navigate');
  red.modo = 'muda';
  igual(await pedir('/corregir/', 'navigate'), 'página guardada', 'una red que no contesta: lo guardado, sin quedarse esperando');
  red.pedidos = 0;
  igual([await pedir('/corregir/app.js'), red.pedidos], ['código guardado', 0], 'y sus archivos salen de lo guardado también (no se mezclan versiones)');
}

// ── 5a. Los altos de los campos: medir todo y después escribir todo ─────
console.log('\nRapidez del editor (cuántas veces se acomoda la página):');
{
  const { autoGrowTextareas } = await import('../frontend/js/editor/altos.js');
  // Un navegador de mentira: leer una medida después de escribir obliga a acomodar la página entera.
  let sucia = true, acomodos = 0;
  const leer = (v) => { if (sucia) { acomodos++; sucia = false; } return v; };
  const campo = (oculto, clases = []) => {
    const oyentes = {};
    let alto = '';
    return { dataset: {}, oyentes, classList: { contains: (c) => (c === 'cr-oculto' ? oculto : clases.includes(c)) }, addEventListener: (n, f) => { (oyentes[n] = oyentes[n] || []).push(f); },
      getClientRects: () => leer(oculto ? [] : [1]), get scrollHeight() { return leer(40); }, style: { get height() { return alto; }, set height(v) { alto = v; sucia = true; } } };
  };
  const campos = Array.from({ length: 1500 }, (_, i) => campo(i % 3 === 0, i % 2 ? ['single-line'] : []));
  autoGrowTextareas(campos);
  if (acomodos <= 2) ok(`1 500 campos: la página se acomoda ${acomodos} veces (antes, una por campo)`); else falla('medir los campos acomoda la página demasiadas veces', String(acomodos));
  const bien = campos.every((c, i) => c.style.height === (i % 3 === 0 ? '' : '42px')) && campos[1].oyentes.keydown?.length === 1 && !campos[2].oyentes.keydown;
  autoGrowTextareas(campos);
  if (bien && campos[1].oyentes.input.length === 1) ok('cada campo queda con su alto, los ocultos no se tocan y los oyentes no se repiten'); else falla('alto u oyentes de los campos');
  const sueltos = archivos.filter((f) => /\.forEach\(\s*(?:\w+\s*=>\s*)?autoGrowTextarea\b(?!s)/.test(readFileSync(f, 'utf8')));
  if (!sueltos.length) ok('nadie los mide de uno en uno dentro de un bucle'); else falla('se mide de uno en uno', sueltos.join(', '));
}

// ── 5a bis. El borrador guardado: retomarlo o decir que no se puede ─────
console.log('\nBorrador dañado:');
{
  const { leerBorrador } = await import('../frontend/js/borrador-logica.js');
  const igual = (a, b, m) => (JSON.stringify(a) === JSON.stringify(b) ? ok(m) : falla(m, JSON.stringify(a)));
  const q = (n) => ({ num: n, type: 'multichoice', data: { stem: `P${n}`, options: { A: 'a' } } });
  const bueno = { savedAt: 1, meta: { filename: 'x.pdf' }, parse: { questions: [q(1), q(2)], answer_key: { 1: { answer: 'a' } } }, firmaImg: '' };
  igual(leerBorrador(null), null, 'sin borrador: nada que ofrecer');
  const r = leerBorrador(JSON.stringify(bueno));
  igual([r.perdidas, r.borrador.parse.questions.length, r.borrador.parse.answer_key[1].answer, r.lugares], [0, 2, 'a', [0, 1]], 'uno sano vuelve entero');
  igual(leerBorrador(JSON.stringify({ ...bueno, parse: { questions: [], answer_key: {} } })).borrador.parse.questions, [], 'uno sin preguntas todavía (desde cero) es válido');
  for (const [texto, que] of [['{"savedAt":1,"meta', 'cortado a la mitad'], ['[]', 'una lista'], ['5', 'un número'], ['{}', 'vacío por dentro'],
    [JSON.stringify({ ...bueno, meta: null }), 'sin datos'], [JSON.stringify({ ...bueno, parse: { questions: 'x' } }), 'sin lista de preguntas'],
    [JSON.stringify({ ...bueno, parse: { questions: [null, 3, {}] } }), 'con todas las preguntas ilegibles']]) igual(leerBorrador(texto), { danado: true }, `dañado: ${que}`);
  const p = leerBorrador(JSON.stringify({ ...bueno, parse: { questions: [q(1), null, { type: 'cloze' }, q(4)] } }));
  igual([p.perdidas, p.borrador.parse.questions.map((x) => x.num), p.lugares], [2, [1, 4], [0, 3]], 'se rescatan las sanas, se cuentan las perdidas y cada una conserva el lugar de sus imágenes');
}

// ── 5b. «Deshacer» un reemplazo después de mover o borrar preguntas ─────
console.log('\nBuscar y reemplazar: Deshacer tras redibujar:');
{
  const B = await import('../frontend/js/editor/buscar-logica.js');
  const caja = (...t) => { const campos = t.map((x, i) => ({ sel: i ? '.q-opt' : '.q-stem', texto: x })); return { campos, huella: B.huellaDeCampos(campos) }; };
  const a = caja('RAM', 'uno', 'dos'), b = caja('ROM', 'uno'), c = caja('RAM', 'uno', 'dos');
  const previa = (x) => ({ caja: x, huella: x.huella });
  const ubica = (previas, ahora) => JSON.stringify(B.ubicarCajas(previas, ahora));
  for (const [t, sale, espera] of [
    ['cambiaron de orden', ubica([previa(a), previa(b)], [caja('ROM', 'uno'), caja('RAM', 'uno', 'dos')]), '[1,0]'],
    ['dos campos de la misma pregunta van a la misma', ubica([previa(a), previa(a), previa(b)], [caja('RAM', 'uno', 'dos'), caja('ROM', 'uno')]), '[0,0,1]'],
    ['dos preguntas iguales no van a la misma', ubica([previa(a), previa(c)], [caja('RAM', 'uno', 'dos'), caja('RAM', 'uno', 'dos')]), '[0,1]'],
    ['borrada o editada: no se adivina', ubica([previa(a), previa(b)], [caja('RAM', 'uno', 'DOS')]), '[-1,-1]'],
    ['los espacios de los bordes y los campos vacíos no cuentan', ubica([previa(a)], [caja(' RAM ', '', 'uno', 'dos\n')]), '[0]'],
    ['el lugar de un campo no cuenta los vacíos', String(B.lugarDe([{ texto: 'a' }, { texto: ' ' }, { texto: 'b' }], 2)), '1'],
  ]) { if (sale === espera) ok(t); else falla(t, sale); }
}

// ── 6. El envío del reporte (docs/api): sin correo real ─────────────────
console.log('\nEnvío del reporte por correo:');
{
  const api = (n) => import(pathToFileURL(join(RAIZ, 'docs', 'api', n)).href);
  const { crearManejador, ALFABETO } = await api('_reporte.js');
  const { armarMensaje, entregar, palabra } = await api('_smtp.js');
  const igual = (real, esperado, t) => (JSON.stringify(real) === JSON.stringify(esperado) ? ok(t) : falla(t, `salió ${JSON.stringify(real)}`));
  const env = { CATEDRA_CORREO: 'catedra@prueba.example', CATEDRA_CORREO_CLAVE: 'abcd efgh ijkl mnop' };
  const enviados = [];
  let reloj = 1_000_000;
  const manejar = crearManejador({ env, ahora: () => reloj, enviar: async (m) => { enviados.push(m); } });
  const cuerpoDe = (mensaje, tipo = 'text/plain') => Buffer.from(mensaje.split(`Content-Type: ${tipo};`)[1].split('\r\n\r\n')[1].split('\r\n--')[0].replace(/\r\n/g, ''), 'base64').toString();
  const informe = { titulo: 'Parcial 1\r\nBcc: otro@mal.example', grupo: '1AB', fecha: 'hoy', sobre: 100, filas: [{ cedula: '8-1-1', nombre: 'UNO, ANA', correo: 'ana@u.example', burbujas: 3, mano: 0, total: 3, de: 4, nota: 75, estado: 'aprobada' }] };

  igual((await crearManejador({ env: {} })({ accion: 'codigo', correo: 'a@b.example' })).estado, 503, 'sin la cuenta de correo configurada, lo dice');
  for (const correo of ['', 'sin-arroba', 'a@b.example\r\nRCPT TO:<x@y.example>', 'a@b.example, c@d.example']) {
    igual((await manejar({ accion: 'codigo', correo }, '1')).estado, 400, `dirección rechazada: ${JSON.stringify(correo)}`);
  }
  const pedido = await manejar({ accion: 'codigo', correo: ' Profe@Prueba.Example ' }, '1');
  const codigo = cuerpoDe(enviados[0].mensaje).match(new RegExp(`[${ALFABETO}]{6}`))[0];
  igual([pedido.estado, enviados[0].para, typeof pedido.datos.ficha, JSON.stringify(pedido.datos).includes(codigo)], [200, 'profe@prueba.example', 'string', false], 'el código va por correo y no en la respuesta');
  const verificar = (c, ficha = pedido.datos.ficha, correo = 'profe@prueba.example') => manejar({ accion: 'verificar', correo, codigo: c, ficha }, '1');
  igual((await verificar('AAAAAA')).estado, 400, 'un código equivocado no vale');
  igual((await verificar(codigo, pedido.datos.ficha, 'otro@prueba.example')).estado, 400, 'ni el de otra dirección');
  reloj += 16 * 60000;
  igual((await verificar(codigo)).estado, 400, 'ni después de 15 minutos');
  reloj -= 16 * 60000;
  const bueno = await verificar(codigo.toLowerCase());
  const permiso = bueno.datos.permiso;
  igual([bueno.estado, typeof permiso], [200, 'string'], 'el código correcto da el permiso');
  const mandar = (extra) => manejar({ accion: 'enviar', correo: 'profe@prueba.example', permiso, formatos: ['pdf', 'xlsx', 'moodle'], informe, columna: 'P1', ...extra }, '1');
  igual((await mandar({ permiso: `${permiso}x` })).estado, 401, 'un permiso tocado no vale');
  igual((await mandar({ correo: 'tercero@prueba.example' })).estado, 401, 'el permiso solo sirve para su dirección');
  igual((await mandar({ informe: { ...informe, filas: [] } })).estado, 400, 'sin notas no se envía');
  igual((await mandar({ informe: { ...informe, filas: [{ ...informe.filas[0], estado: 'otra' }] } })).estado, 400, 'una fila inventada se rechaza');
  igual((await mandar({ formatos: ['exe'] })).estado, 400, 'solo PDF, Excel o Moodle');
  const muchas = await mandar({ informe: { ...informe, filas: Array(1501).fill(informe.filas[0]) } });
  igual([muchas.estado, muchas.datos.error.includes('por grupos')], [400, true], 'demasiados estudiantes: dice qué hacer');
  const antes = enviados.length;
  igual((await mandar({ archivos: [{ nombre: 'x.exe' }] })).estado, 200, 'se envía el reporte');
  const m = enviados[antes].mensaje;
  const cabeceras = m.split('\r\n\r\n')[0];
  igual([(m.match(/Content-Disposition: attachment/g) || []).length, m.includes('x.exe'), /\r\nBcc:/i.test(cabeceras), enviados[antes].para],
    [3, false, false, 'profe@prueba.example'], 'tres adjuntos armados aquí, sin lo que venga de más y sin encabezados colados');
  // El cuerpo con diseño y su botón: las notas van en el «#» del enlace.
  const html = cuerpoDe(m, 'text/html');
  const enlace = html.match(/href="([^"]+)"[^>]*>Descargar reporte</)?.[1] || '';
  igual([m.includes('multipart/alternative'), enlace.startsWith('https://catedra-edu.vercel.app/corregir/reporte.html#r='), cuerpoDe(m).includes(enlace)], [true, true, true],
    'el correo lleva diseño, el botón «Descargar reporte» y el mismo enlace en el texto');
  const corregir = (n) => import(pathToFileURL(join(RAIZ, 'docs', 'corregir', n)).href);
  const { descomprimir } = await corregir('enlace.js');
  const { expandir, InformeNoValido, validarInforme } = await corregir('informe.js');
  const abierto = expandir(await descomprimir(enlace.split('#r=')[1], 60000, 1500000));
  igual([abierto.informe, abierto.columna], [validarInforme(informe), 'P1'], 'la página del botón recibe las mismas notas');
  for (const [que, dato] of [['nada', null], ['otra versión', { v: 2, x: [] }], ['una fila corta', { v: 1, t: '', g: '', f: '', s: 100, c: '', x: [['8']] }],
    ['un estado que no existe', { v: 1, t: '', g: '', f: '', s: 100, c: '', x: [['1', 'A', '', 9, 0, 0, 0, 0, 0]] }]]) {
    let rechazado = false;
    try { expandir(dato); } catch (e) { rechazado = e instanceof InformeNoValido; }
    igual(rechazado, true, `un enlace con ${que} se rechaza`);
  }
  await mandar({ informe: { ...informe, titulo: '<img src=x onerror=alert(1)>', grupo: '"><a href="https://mal.example">' } });
  const hostil = cuerpoDe(enviados.at(-1).mensaje, 'text/html');
  igual([hostil.includes('<img src=x'), hostil.includes('href="https://mal.example'), hostil.includes('&#60;img src=x')], [false, false, true], 'el título y el grupo no se leen como HTML');
  const grande = Array.from({ length: 1500 }, (_, i) => ({ ...informe.filas[0], cedula: `8-${i}-${(i * 7919) % 9973}`, nombre: `${Math.sin(i).toString(36).slice(2, 14)} ${i}`, correo: `${Math.cos(i).toString(36).slice(2, 12)}@u.example` }));
  await mandar({ informe: { ...informe, filas: grande } });
  const sinBoton = cuerpoDe(enviados.at(-1).mensaje, 'text/html');
  igual([sinBoton.includes('Descargar reporte</a>'), sinBoton.includes('van adjuntos')], [false, true], 'si el enlace sale demasiado largo, van solo los adjuntos');
  igual(cuerpoDe(enviados[0].mensaje, 'text/html').includes(codigo), true, 'el correo del código también tiene diseño');
  // Lo que hacía que la universidad no lo dejara entrar (un identificador sin dominio) y el logo que Outlook bloqueaba.
  for (const [cual, envio] of [['código', enviados[0]], ['reporte', enviados[antes]]]) {
    const texto_ = envio.mensaje;
    const cid = texto_.match(/Content-ID: <([^>]+)>/)?.[1];
    const dentro = cuerpoDe(texto_, 'text/html');
    igual([/^(Message-ID|Auto-Submitted):/mi.test(texto_), texto_.includes('multipart/related'), !!cid && dentro.includes(`src="cid:${cid}"`), /<img[^>]+src="https?:/.test(dentro)],
      [false, true, true, false], `correo del ${cual}: sin encabezados propios raros y con el logo dentro`);
  }
  let estados = [];
  for (let i = 0; i < 5; i++) estados.push((await manejar({ accion: 'codigo', correo: 'lluvia@prueba.example' }, '9')).estado);
  igual(estados, [200, 200, 200, 429, 429], 'no se puede pedir códigos sin fin a una dirección');
  // Una avalancha de intentos o de direcciones inventadas no borra los topes (antes vaciaba todas las cuentas).
  const { MAX_LLAVES } = await api('_reporte.js');
  for (let i = 0; i < MAX_LLAVES + 10; i++) await manejar({ accion: 'verificar', correo: `inventado${i}@prueba.example`, codigo: 'AAAAAA' }, '9');
  igual((await manejar({ accion: 'codigo', correo: 'lluvia@prueba.example' }, '10')).estado, 429, 'miles de intentos de código no reabren los envíos');
  for (let i = 0; i < 6; i++) await verificar('AAAAAA');
  for (let i = 0; i < MAX_LLAVES + 10; i++) await manejar({ accion: 'verificar', correo: `otro${i}@prueba.example`, codigo: 'AAAAAA' }, '9');
  let frenado = 0;
  for (let i = 0; i < 3 && !frenado; i++) if ((await verificar('AAAAAA')).estado === 429) frenado = 1;
  igual(frenado, 1, 'ni dejan probar más códigos de una dirección ya frenada');
  const nuevos = [];
  const tope = crearManejador({ env, ahora: () => reloj, enviar: async (m) => { nuevos.push(m); } });
  for (let i = 0; i < 230; i++) await tope({ accion: 'codigo', correo: `d${i}@prueba.example` }, `ip${i}`);
  igual(nuevos.length, 200, 'los códigos tienen su propio tope diario y dejan sitio a los reportes');
  const falla502 = crearManejador({ env, enviar: async () => { throw new Error('smtp: 535 en el paso 2'); } });
  const avisos = console.error;
  console.error = () => {};
  igual((await falla502({ accion: 'codigo', correo: 'a@b.example' }, '1')).estado, 502, 'si Gmail no acepta, se dice sin detalles');
  console.error = avisos;

  igual([palabra('Notas'), palabra('Cátedra\r\nBcc: x').includes('\r\nBcc')], ['Notas', false], 'un encabezado con tildes se codifica y no abre renglones');
  // La conversación SMTP contra un servidor falso.
  const red = await import('node:net');
  const conversar = async (respuestas) => {
    const oido = [];
    const servidor = red.createServer((s) => {
      let i = 0, enDatos = false, pendiente = '';
      s.setEncoding('utf8');
      s.write('220 falso\r\n');
      s.on('data', (t) => {
        pendiente += t;
        let fin;
        while ((fin = pendiente.indexOf('\r\n')) >= 0) {
          const renglon = pendiente.slice(0, fin);
          pendiente = pendiente.slice(fin + 2);
          oido.push(renglon);
          if (enDatos && renglon !== '.') continue;
          enDatos = renglon === 'DATA';
          s.write(`${respuestas[i++]}\r\n`);
        }
      });
      s.on('error', () => {});
    });
    await new Promise((z) => servidor.listen(0, '127.0.0.1', z));
    let error = '';
    try {
      await entregar({ usuario: 'u@x.example', clave: 'c', para: 'p@x.example', mensaje: 'Subject: a\r\n\r\n.punto\r\nfin' },
        () => red.connect(servidor.address().port, '127.0.0.1'));
    } catch (e) { error = e.message; }
    servidor.close();
    return { oido, error };
  };
  const bien = await conversar(['250-hola\r\n250 AUTH', '235 ok', '250 ok', '250 ok', '354 venga', '250 recibido', '221 adiós']);
  igual([bien.error, bien.oido.filter((r) => /^(EHLO|AUTH|MAIL|RCPT|DATA)/.test(r)).map((r) => r.split(/[ :]/)[0]), bien.oido.includes('..punto')],
    ['', ['EHLO', 'AUTH', 'MAIL', 'RCPT', 'DATA'], true], 'la conversación completa, con el punto inicial escapado');
  const mal = await conversar(['250 hola', '535 clave mala']);
  igual(mal.error, 'smtp: 535 en el paso 2', 'una clave mala se reconoce y no se sigue');
  igual(armarMensaje({ de: 'a@b.example', para: 'c@d.example', asunto: 'x', texto: 'y'.repeat(500) }).split('\r\n').every((r) => r.length <= 998), true, 'ningún renglón pasa del tope del correo');
}

{
  const { sacariaDeLaApp } = await import('../frontend/js/editor/arrastre-logica.js');
  const real = JSON.stringify([sacariaDeLaApp(['Files'], true), sacariaDeLaApp(['text/uri-list', 'text/plain'], false),
    sacariaDeLaApp(['text/uri-list'], true), sacariaDeLaApp(['text/plain'], false), sacariaDeLaApp(undefined, false)]);
  const t = 'un archivo o un enlace soltado no saca la ventana de Cátedra';
  if (real === JSON.stringify([true, true, false, false, false])) ok(t); else falla(t, `salió ${real}`);
}

{
  // Qué opciones hablan de las demás y no se mezclan: igual que en el servidor (test_xml_validador.py).
  const { DEPENDE_DEL_ORDEN: regla, detectarProblemas } = await import('../frontend/js/editor/calidad.js');
  const c = JSON.parse(readFileSync(join(RAIZ, 'tests', 'casos_posicionales.json'), 'utf-8'));
  const mal = [...c.si.filter(t => !regla.test(t)), ...c.no.filter(t => regla.test(t))];
  const t = `opciones que hablan de las demás: ${c.si.length} sí y ${c.no.length} no, como en el servidor`;
  if (mal.length) falla(t, mal.join(' | ')); else ok(t);
  // Un enunciado que nombra una opción por su letra, y uno que solo se le parece.
  const cita = stem => detectarProblemas([{ num: 1, type: 'multichoice', data: { stem, options: { A: 'Uno', B: 'Dos' } } }], { 1: { correct_idx: [0] } })[0].some(a => a.includes('por su letra'));
  const si = ['¿Por qué la opción B es mejor?', 'Compare la respuesta A con las otras.', 'Según el inciso a), ¿qué falta?'].filter(x => !cita(x));
  const no = ['¿Cuál es la respuesta a la pregunta del cliente?', 'Elija la opción a largo plazo.', '¿Qué respuesta e impacto tuvo?', 'Una respuesta a tiempo evita daños.'].filter(x => cita(x));
  if (si.length || no.length) falla('enunciados que citan una opción por su letra', [...si, ...no].join(' | ')); else ok('enunciados que citan una opción por su letra');
}

{
  // ¿Dos opciones dicen lo mismo?: igual que en el servidor (test_cato_textos.py).
  const { normalizarOpcion: n } = await import('../frontend/js/editor/calidad.js');
  const c = JSON.parse(readFileSync(join(RAIZ, 'tests', 'casos_opciones.json'), 'utf-8'));
  const mal = [...c.iguales.filter(([a, b]) => n(a) !== n(b)), ...c.distintas.filter(([a, b]) => n(a) === n(b))];
  const t = `opciones repetidas: ${c.iguales.length} iguales y ${c.distintas.length} distintas, como en el servidor`;
  if (mal.length) falla(t, JSON.stringify(mal.slice(0, 3))); else ok(t);
}

{
  // Las imágenes miden lo mismo en la vista previa que en el XML (test_imagenes_moodle.py).
  const { anchoEnMoodle, medidasDe } = await import('../frontend/js/editor/imagen-logica.js');
  const c = JSON.parse(readFileSync(join(RAIZ, 'tests', 'casos_imagenes.json'), 'utf-8'));
  const mal = [...c.casos.filter(([a, h, t, sale]) => anchoEnMoodle(a, h, t) !== sale),
    ...c.cabeceras.filter(([, b64, a, h]) => { const m = medidasDe(b64); return a ? m?.ancho !== a || m?.alto !== h : m !== null; }).map(x => x[0])];
  const t = `imágenes: ${c.casos.length} medidas y ${c.cabeceras.length} cabeceras, como en el servidor`;
  if (mal.length) falla(t, JSON.stringify(mal.slice(0, 3))); else ok(t);
}

{
  // Cato cuenta igual en la pantalla que en el servidor (mismos casos que test_cato_motor.py).
  const ia = await import('../frontend/js/ui/catedra-ia-logica.js');
  const c = JSON.parse(readFileSync(join(RAIZ, 'tests', 'casos_cato.json'), 'utf-8'));
  const orden = o => JSON.stringify(Object.entries(o).sort());
  const cruce = {
    mezcla: ([n, que, sale]) => orden(ia.repartoMezcla(n, que)) === orden(sale),
    complementar: ([n, previas, que, sale]) => orden(ia.repartoComplementario(n, previas, que)) === orden(sale),
    minutos: ([por, forma, sale]) => ia.minutosDe(por, forma) === sale,
    nivel_vecino: ([tipo, nivel, cambio, sale]) => ia.nivelVecino(tipo, nivel, cambio) === sale,
    no_cabe: ([minutos, duracion, sale]) => ia.noCabe(minutos, duracion) === sale,
  };
  for (const [k, vale] of Object.entries(cruce)) {
    const malos = c[k].filter(x => !vale(x));
    const t = `Cato: los ${c[k].length} casos de «${k}» dan lo mismo que en Python`;
    if (c[k].length && !malos.length) ok(t); else falla(t, JSON.stringify(malos.slice(0, 3)));
  }
}

{
  // El conversor de texto con formato del navegador da lo mismo que el de Python (mismos casos que test_texto_rico.py).
  const tr = await import('../frontend/js/editor/texto-rico-logica.js');
  const casos = JSON.parse(readFileSync(join(RAIZ, 'tests', 'casos_texto_rico.json'), 'utf-8'));
  const igual = (a, b) => JSON.stringify(a, (k, v) => (v && typeof v === 'object' && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort()) : v))
    === JSON.stringify(b, (k, v) => (v && typeof v === 'object' && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort()) : v));
  {
    const d = [{ t: 'p', c: [{ x: 'La RAM y la ' }, { x: 'ram', m: ['b'] }, { x: ' (ram).' }] }, { t: 'codigo', x: 'ram = 1' },
      { t: 'tabla', enc: true, filas: [[[{ x: 'ram', m: ['code'] }], []]] }];
    const r = tr.reemplazarEnDoc(d, 'ram', '$& memoria');
    ok(r.n === 5 && r.doc[0].c.some((t) => t.m?.[0] === 'b' && t.x === '$& memoria') && r.doc[1].x === '$& memoria = 1'
      && r.doc[2].filas[0][0][0].m[0] === 'code', 'buscar y reemplazar conserva el formato y no interpreta «$&»');
    ok(tr.reemplazarEnTexto('Ram y ram', 'ram', 'x', true).texto === 'Ram y x' && tr.reemplazarEnTexto('a.b a+b', 'a+b', 'c').texto === 'a.b c',
      'buscar: mayúsculas si se piden, y los signos son letras como otras');
  }
  const malos = casos.filter((c) => { const d = tr.validar(c.doc); return !d || tr.plano(d) !== c.plano || tr.tieneFormato(d) !== c.formato || (c.valido && !igual(d, c.valido)); });
  const t = `texto con formato: los ${casos.length} casos dan lo mismo que en Python`;
  if (!malos.length) ok(t); else falla(t, malos.map((c) => c.nombre).join(', '));
}

{
  // «Completar» con espacios dentro de un bloque de código: el constructor no parte el bloque.
  const tr = await import('../frontend/js/editor/texto-rico-logica.js');
  const { parseClozeSegments, construirClozeDesdeSegmentos } = await import('../frontend/js/editor/cloze-segmentos.js');
  const C = (x) => ({ t: 'codigo', x });
  const P = (x) => ({ t: 'p', c: [{ x }] });
  const casos = [[C('for i in [A: range / len](10):\n    print(i)')], [C('[A: def / fun] f():\n    return [B: 1 / 2][C: 3 / 4]')],
    [P('Completa:'), C('x = [A: 1 / 2]'), P('Fin [B: a / b]')], [C('a = 1'), P('[A: x / y]'), C('b = 2')]];
  const malos = casos.filter((doc) => {
    const segs = parseClozeSegments(tr.plano(doc), '', null, doc);
    segs.forEach((s) => { if (s.rico && !tr.tieneFormato(s.rico)) delete s.rico; });      // como llega de la pantalla
    const sale = construirClozeDesdeSegmentos(segs);
    return sale.text !== tr.plano(doc) || JSON.stringify(sale.rico) !== JSON.stringify(doc);
  });
  const t = 'completar: un espacio dentro de un bloque de código no lo parte';
  if (!malos.length) ok(t); else falla(t, JSON.stringify(malos));
}

{
  // Las ayudas con IA devuelven texto simple: el formato se lleva a lo que no cambió y se dice lo que se perdería.
  const tr = await import('../frontend/js/editor/texto-rico-logica.js');
  const P = (...c) => ({ t: 'p', c });
  const r = (x, ...m) => (m.length ? { x, m } : { x });
  const casos = [
    ['una tilde corregida conserva la negrita', [P(r('¿Que '), r('imprime', 'b'), r(' el codigo?'))], '¿Qué imprime el código?', ''],
    ['una palabra cambiada hereda sus marcas', [P(r('La '), r('respuesta correcta', 'b'), r(' es'))], 'La respuesta acertada es', ''],
    ['borrar lo resaltado se avisa', [P(r('Diga cual '), r('NO', 'u', 'b'), r(' es'))], 'Diga cuál es', 'la negrita, el subrayado'],
    ['la marca de una palabra borrada no salta a la palabra vecina', [P(r('¿Cuál de estas opciones '), r('NO', 'b'), r(' es un bucle?'))], '¿Qué opción es un bucle?', 'la negrita'],
    ['exponentes y subíndices', [P(r('H'), r('2', 'sub'), r('O y x'), r('2', 'sup'))], 'H₂O y x².', ''],
    ['un código que no cambia sigue', [P(r('Mire')), { t: 'codigo', x: 'print(1)' }], 'Mira\nprint(1)', ''],
    ['un código retocado se avisa', [{ t: 'codigo', x: 'print(1)' }], 'print( 1 )', 'el bloque de código'],
    ['una lista igual sigue', [P(r('Datos:')), { t: 'lista', num: false, items: [[r('uno', 'b')]] }], 'Los datos:\n• uno', ''],
  ];
  for (const [nombre, doc, nuevo, perdido] of casos) {
    const res = tr.conservarFormato(doc, nuevo);
    const t2 = `formato tras la IA: ${nombre}`;
    if (tr.coincide(res.doc, nuevo) && res.perdido.join(', ') === perdido) ok(t2); else falla(t2, `${JSON.stringify(tr.plano(res.doc))} · ${res.perdido.join(', ')}`);
  }
  const al = tr.formatoAlReescribir({ rico: { stem: [P(r('El '), r('sol', 'b'), r(' brilla'))], options: { A: [P(r('a', 'b'))] } } },
    { stem: 'El sol brilla. ¿Verdadero?' });
  const t3 = 'formato al reescribir en otro tipo: el enunciado lo conserva y las opciones se avisan';
  if (al.rico?.stem && al.perdido.join() === 'el formato de las opciones') ok(t3); else falla(t3, JSON.stringify(al));
}

{
  // Fallos que solo se ven en WebKit (la app de macOS) y que una revisión en Chrome no encuentra (3.31).
  const estilos = join(RAIZ, 'frontend', 'css');
  const css = readdirSync(estilos).filter((f) => f.endsWith('.css')).map((f) => readFileSync(join(estilos, f), 'utf8')).join('\n').replace(/\/\*[\s\S]*?\*\//g, '');
  const reglas = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => [m[1].trim(), m[2]]);
  const t1 = 'webkit: lo sombreado no cambia el color de la letra (en una tabla quedaba blanca sobre blanco)';
  const sel = reglas.filter(([s, c]) => /::selection/.test(s) && /(^|;)\s*color\s*:/.test(c));
  if (!sel.length) ok(t1); else falla(t1, sel.map(([s]) => s).join(' | '));

  // En una columna la leyenda solo pierde el espacio (se le pone margen); en una fila o rejilla queda descolocada.
  const t2 = 'webkit: ningún <fieldset> con <legend> es rejilla ni fila flex (la leyenda queda fuera)';
  const fuentes = [join(RAIZ, 'frontend', 'index.html'), ...archivosJs(JS)];
  const clases = new Set();
  for (const f of fuentes) for (const m of readFileSync(f, 'utf8').matchAll(/<fieldset[^>]*\bclass="([^"$]+)"/g)) m[1].trim().split(/\s+/).forEach((c) => clases.add(c));
  const rotas = reglas.filter(([s, c]) => /display\s*:\s*(inline-)?(grid|flex)/.test(c) && !/flex-direction\s*:\s*column/.test(c)
    && s.split(',').some((uno) => { const fin = uno.trim().split(/[\s>+~]+/).pop(); return /^fieldset/.test(fin) || [...clases].some((k) => new RegExp(`\\.${k}(?![\\w-])`).test(fin)); }));
  if (clases.size && !rotas.length) ok(t2); else falla(t2, rotas.map(([s]) => s).join(' | ') || 'no se encontró ningún fieldset');

  const t3 = 'webkit: las comillas « » no salen de Hanken Grotesk (en negrita se montan sobre la letra)';
  if (/unicode-range:\s*U\+AB,\s*U\+BB/.test(css)) ok(t3); else falla(t3, 'falta la regla en fuentes.css');

  // Espacios: gap, margin y padding salen de la escala --esp-*; a mano solo 1px, los negativos y lo que reserva sitio (más de 40px).
  const t4 = 'css: relleno, margen y separación salen de la escala --esp-*';
  const sinParentesis = (v) => { let antes; do { antes = v; v = v.replace(/[\w-]*\([^()]*\)/g, ''); } while (v !== antes); return v; };
  const sueltos = reglas.flatMap(([s, c]) => [...c.matchAll(/(?:^|[;\s])((?:(?:row-|column-)?gap|margin(?:-[a-z-]+)?|padding(?:-[a-z-]+)?)\s*:\s*([^;]+))/g)]
    .filter((m) => [...sinParentesis(m[2]).matchAll(/(?<![\w.-])(\d+(?:\.\d+)?)px/g)].some((n) => +n[1] > 1 && +n[1] <= 40)).map((m) => `${s.split('\n').pop()} { ${m[1]} }`));
  if (!sueltos.length) ok(t4); else falla(t4, sueltos.slice(0, 8).join(' | '));

  const t5 = 'css: el ejemplo de dentro de un campo se lee (::placeholder con su color y sin transparencia)';
  const ph = reglas.filter(([s]) => s === '::placeholder').map(([, c]) => c).join(';');
  if (/color:\s*var\(--color-text-muted\)/.test(ph) && /opacity:\s*1/.test(ph)) ok(t5); else falla(t5, ph || 'falta la regla');

  const t6 = 'css: las barras fijas no tapan lo que recibe el foco (scroll-padding en base.css)';
  if (/scroll-padding-top:[^;]*--header-h/.test(css) && /scroll-padding-top:[^;]*--cinta-h/.test(css) && /scroll-padding-bottom:[^;]*--barra-h/.test(css)) ok(t6); else falla(t6, 'falta alguna medida');
}

console.log(fallas === 0 ? '\nTODO OK' : `\n${fallas} FALLA(S)`);
process.exit(fallas === 0 ? 0 : 1);
