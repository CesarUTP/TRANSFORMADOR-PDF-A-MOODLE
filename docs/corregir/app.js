// app.js — el asistente para calificar en el teléfono: las pantallas, la cámara en vivo, la lectura de cada hoja y las notas.
// La cámara y la lectura ocurren en este aparato: las imágenes no se guardan ni salen de él. Lo único que se envía son
// las notas, y solo si el docente pide el reporte por correo (ver correo.js y la CSP: nada fuera de esta misma página).

import { decodificar, validar } from './enlace.js';
import { conCambio, corregirImagen, totales } from './calificar.js';
import { desdeRGBA, proyectar, homografiaEn } from './omr.js';
import { RADIO_BURBUJA } from './disposicion.js';
import { buscarEstudiante, cambiaLista, claveDeLectura, claveDeTexto, decodificarGrupo, estudiantesDe, formatoCedula, partesQueFaltan, ponerParte, quitarGrupo, terminaEn } from './grupo.js';
import { desdeHojaVieja, escritasDe, notaDe, nuevoRegistro, ponerPagina } from './registro.js';
import { armarInforme, paraMoodle } from './informe.js';
import { crearArchivo } from './archivos.js';
import { iniciarCorreo } from './correo.js';
import { partesDeCodigo } from './codigo.js';
import { crearEscaner } from './escaner.js';
import { iniciarInstalacion } from './instalar.js';

const $ = (id) => document.getElementById(id);
const ALMACEN = 'catedra.corregir.v1';
const MAX_LADO = 1600;            // la imagen que se analiza (el video puede ser más grande)
const PERIODO_MS = 260;           // cada cuánto se mira un cuadro del video
const ESTABLE = 3;                // cuántas lecturas iguales seguidas hacen falta para dar la hoja por leída

const formato = (n) => (Math.round(n * 100) / 100).toLocaleString('es', { maximumFractionDigits: 2 });
const plural = (n, una, varias) => `${n} ${n === 1 ? una : varias}`;
/** Un elemento con su clase, su texto y sus hijos (nunca se arma HTML con datos de la lista). */
function crear(etiqueta, clase, texto, hijos = []) {
  const e = document.createElement(etiqueta);
  if (clase) e.className = clase;
  if (texto !== undefined && texto !== '') e.textContent = texto;
  e.append(...hijos);
  return e;
}
function boton(texto, clase, alPulsar) {
  const b = crear('button', clase, texto);
  b.type = 'button';
  b.addEventListener('click', alPulsar);
  return b;
}

// ── Lo guardado en este teléfono ──────────────────────────────────────────────
function leer() {
  const vacio = { evaluaciones: {}, grupos: {}, ultima: '', correo: null };
  try {
    const guardado = JSON.parse(localStorage.getItem(ALMACEN));
    if (!guardado || typeof guardado.evaluaciones !== 'object') return vacio;
    const buenas = {};
    for (const [k, e] of Object.entries(guardado.evaluaciones)) {
      try {
        const datos = validar(e.datos);
        const objetos = (x) => (Array.isArray(x) ? x : []).filter((r) => r && typeof r === 'object');
        const registros = Array.isArray(e.registros) ? objetos(e.registros).filter((r) => r.paginas && r.manual && datos.ver[r.version])
          : objetos(e.hojas).map((hoja) => desdeHojaVieja(hoja, datos.ver));       // lo guardado por el corrector de antes
        buenas[k] = { datos, registros, grupos: (Array.isArray(e.grupos) ? e.grupos : []).map(String),
          siguiente: Number(e.siguiente) || registros.length + 1, guardada: e.guardada || 0,
          sobre: Number(e.sobre) > 0 ? Number(e.sobre) : 100, columna: typeof e.columna === 'string' ? e.columna.slice(0, 80) : '' };
      } catch { /* una evaluación dañada se descarta sola */ }
    }
    const grupos = guardado.grupos && typeof guardado.grupos === 'object' ? guardado.grupos : {};
    const correo = typeof guardado.correo?.correo === 'string' && typeof guardado.correo?.permiso === 'string' ? guardado.correo : null;
    return { evaluaciones: buenas, grupos, ultima: String(guardado.ultima || ''), correo };
  } catch { return vacio; }
}
function guardar() {
  try { localStorage.setItem(ALMACEN, JSON.stringify(almacen)); } catch { avisar('No se pudo guardar en este teléfono (¿sin espacio o en modo privado?).'); }
}
let almacen = leer();
let clave = null;                 // la llave de la evaluación abierta (almacen.evaluaciones[clave])

const evaluacion = () => (clave ? almacen.evaluaciones[clave] : null);
const versionDe = (reg) => evaluacion().datos.ver[reg.version];
const estudiantes = () => estudiantesDe(almacen.grupos, evaluacion()?.grupos);
// El mismo papel impreso y el mismo título: la misma evaluación (aunque después se corrija la clave).
const llaveDe = (datos) => `${datos.ver.map((v) => v.i).join('.')}:${datos.t}`;
const nombreDe = (reg) => reg.nombre || (reg.cedula ? formatoCedula(reg.cedula) : 'Sin nombre');

/** Guarda (o reemplaza) el registro de un estudiante: hay uno solo por cédula. */
function guardarRegistro(reg, estado) {
  const e = evaluacion();
  const copia = { ...reg, estado, hora: Date.now() };
  const i = e.registros.findIndex((r) => r.id === copia.id);
  if (i >= 0) e.registros[i] = copia; else { e.registros.push(copia); e.siguiente++; }
  if (copia.cedula) e.registros = e.registros.filter((r) => r.id === copia.id || r.cedula !== copia.cedula);
  guardar();
  actualizarContador();
}
const idNuevo = () => `r${evaluacion().siguiente}-${Date.now().toString(36)}`;

// ── Pantallas ─────────────────────────────────────────────────────────────────
// Cada una queda en el historial del navegador: el «atrás» del teléfono vuelve a la anterior.
const VISTAS = ['inicio', 'escanear', 'guardadas', 'evaluacion', 'camara', 'lista', 'descargar', 'ajustes'];
const DE_UNA_EVALUACION = ['evaluacion', 'camara', 'lista', 'descargar'];
let vista = '';

function mostrar(nombre) {
  const cambia = nombre !== vista;
  vista = nombre;
  for (const v of VISTAS) $(`vista-${v}`).hidden = v !== nombre;
  if (nombre === 'camara') iniciarCamara(); else detenerCamara();
  if (nombre === 'escanear') escaner.iniciar(); else escaner.detener();
  PINTAR[nombre]?.();
  if (!cambia) return;
  scrollTo(0, 0);
  const pantalla = $(`vista-${nombre}`);                 // el lector de pantalla empieza por el título de la nueva
  (pantalla.querySelector('h1[tabindex]') || pantalla.querySelector('.cabecera-texto'))?.focus({ preventScroll: true });
}

const profundidad = () => history.state?.n || 0;
function ir(nombre) {
  $('inicio-error').hidden = true;
  history.pushState({ vista: nombre, clave, n: profundidad() + 1 }, '');
  mostrar(nombre);
}
function reemplazar(nombre) {
  history.replaceState({ vista: nombre, clave, n: profundidad() }, '');
  mostrar(nombre);
}
function volver() { if (profundidad() > 0) history.back(); else reemplazar('inicio'); }

addEventListener('popstate', (ev) => {
  if (!ev.state) return;                  // un enlace nuevo en esta pestaña: lo atiende «hashchange»
  cerrarVentanas();
  if (ev.state.clave && almacen.evaluaciones[ev.state.clave]) clave = ev.state.clave;
  mostrar(DE_UNA_EVALUACION.includes(ev.state.vista) && !evaluacion() ? 'inicio' : ev.state.vista);
});

function cerrarVentanas() {
  for (const d of document.querySelectorAll('dialog[open]')) d.close();
  enVentana = null;
}

/** Un ícono del juego de la página. */
function icono(nombre) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('class', 'ico');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(ns, 'use');
  use.setAttribute('href', `#i-${nombre}`);
  svg.append(use);
  return svg;
}

const nombresDeGrupos = (e) => e.grupos.filter((k) => almacen.grupos[k]).map((k) => almacen.grupos[k].g).join(', ');

/** Cuánto va una evaluación: con nota, a medias y, si hay lista, cuántos faltan. */
function avanceDe(e) {
  const lista = estudiantesDe(almacen.grupos, e.grupos);
  const enLista = new Set(lista.map((x) => x.cedula));
  const aprobadas = e.registros.filter((r) => r.estado === 'aprobado');
  const conRegistro = new Set(e.registros.map((r) => r.cedula).filter(Boolean));
  return {
    total: lista.length,
    hechas: lista.length ? aprobadas.filter((r) => enLista.has(r.cedula)).length : aprobadas.length,
    fuera: lista.length ? aprobadas.filter((r) => !enLista.has(r.cedula)).length : 0,
    porTerminar: e.registros.length - aprobadas.length,
    faltan: lista.filter((x) => !conRegistro.has(x.cedula)).length,
  };
}

function pintarInicio() {
  const n = Object.keys(almacen.evaluaciones).length;
  $('inicio-guardadas').textContent = n ? `${plural(n, 'evaluación', 'evaluaciones')} en este teléfono.` : 'Todavía no hay ninguna.';
  $('como').hidden = !!n;
  pintarInstalacion();
}

function pintarGuardadas() {
  const claves = Object.keys(almacen.evaluaciones).sort((a, b) => almacen.evaluaciones[b].guardada - almacen.evaluaciones[a].guardada);
  $('guardadas-vacio').hidden = !!claves.length;
  $('guardadas-lista').replaceChildren(...claves.map((k) => {
    const e = almacen.evaluaciones[k];
    const a = avanceDe(e);
    const fecha = e.guardada ? new Date(e.guardada).toLocaleDateString('es', { day: 'numeric', month: 'short' }) : '';
    const b = boton('', 'ficha', () => abrirEvaluacion(k));
    b.append(crear('strong', '', e.datos.t || 'Evaluación'), icono('entrar'),
      crear('span', 'ayuda', [nombresDeGrupos(e), a.total ? `${a.hechas} de ${a.total} con nota` : `${a.hechas} con nota`, fecha].filter(Boolean).join(' · ')));
    if (a.total) b.append(Object.assign(crear('progress'), { max: a.total, value: a.hechas, ariaHidden: 'true' }));
    return crear('li', '', '', [b]);
  }));
}

function pintarEvaluacion() {
  const e = evaluacion();
  const a = avanceDe(e);
  $('eval-titulo').textContent = e.datos.t || 'Evaluación';
  $('eval-detalle').textContent = [nombresDeGrupos(e), e.datos.ver.length > 1 ? `${e.datos.ver.length} versiones` : ''].filter(Boolean).join(' · ');
  $('eval-hechas').textContent = String(a.hechas);
  $('eval-total').textContent = a.total ? `de ${a.total} con nota` : 'con nota';
  $('eval-barra').hidden = !a.total;
  $('eval-barra').max = a.total || 1;
  $('eval-barra').value = a.hechas;
  $('eval-resto').textContent = [a.porTerminar ? `${a.porTerminar} por terminar` : '', a.faltan ? `${a.faltan} sin escanear` : '',
    a.fuera ? `${a.fuera} fuera de la lista` : ''].filter(Boolean).join(' · ');
  const suyos = e.grupos.filter((k) => almacen.grupos[k]);
  const incompletas = suyos.filter((k) => partesQueFaltan(almacen.grupos[k]).length)
    .map((k) => `La lista de ${almacen.grupos[k].g} está incompleta: falta el código ${partesQueFaltan(almacen.grupos[k]).join(' y ')}.`);
  $('eval-aviso').hidden = !!suyos.length && !incompletas.length;
  $('eval-aviso-texto').textContent = incompletas.join(' ')
    || 'Sin lista de estudiantes: las notas se guardan por cédula. Si Cátedra muestra más de un código, lee también el de la lista.';
}

function pintarAjustes() {
  const tema = window.catedraTema.leer();
  for (const radio of document.querySelectorAll('input[name="tema"]')) radio.checked = radio.value === tema;
  const claves = Object.keys(almacen.grupos);
  $('grupos-vacio').hidden = !!claves.length;
  $('grupos-lista').replaceChildren(...claves.map((k) => {
    const g = almacen.grupos[k];
    const n = estudiantesDe(almacen.grupos, [k]).length;
    const quitar = boton('Borrar', 'boton boton-peligro', () => borrarGrupo(k));
    quitar.setAttribute('aria-label', `Borrar la lista y las notas del grupo ${g.g}`);
    return crear('li', '', '', [crear('div', 'ficha', '', [crear('strong', '', g.g), crear('span', 'ayuda', `${g.m} · ${plural(n, 'estudiante', 'estudiantes')}`), quitar])]);
  }));
  pintarInstalacion();
}

/** Quita la lista de un grupo y las notas de sus estudiantes en todas las evaluaciones de este teléfono. */
function borrarGrupo(k) {
  const g = almacen.grupos[k];
  if (!g || !confirm(`¿Borrar de este teléfono la lista y las notas del grupo ${g.g}? Si todavía no descargaste las notas, hazlo antes: no se pueden recuperar.`)) return;
  quitarGrupo(almacen, k);
  guardar();
  pintarAjustes();
}

function abrirEvaluacion(k, poner = ir) {
  clave = k;
  almacen.ultima = k;
  guardar();
  actual = null;
  descongelar();
  poner('evaluacion');
}

/** De la evaluación a la cámara de hojas. */
function abrirCamara() {
  actual = null;
  descongelar();
  pintarCabecera();
  actualizarContador();
  ir('camara');
  const aMedias = evaluacion().registros.filter((r) => r.estado === 'curso');
  if (aMedias.length) avisar(`Quedó a medias: ${aMedias.map(nombreDe).slice(0, 3).join(', ')}. Apunta a la hoja que falta o revisa las notas.`, true);
}

function pintarCabecera() {
  const e = evaluacion();
  $('evaluacion-titulo').textContent = e.datos.t || 'Evaluación';
  $('evaluacion-detalle').textContent = nombresDeGrupos(e) || 'Sin lista de estudiantes';
}

// ── Leer el código que muestra Cátedra ────────────────────────────────────────
let paraEvaluacion = null;        // al pedir la lista desde una evaluación: a cuál se le pone
let listasSueltas = [];           // listas leídas antes que el código de su evaluación

function decirQr(texto, tono = '') {
  const e = $('estado-qr');
  e.textContent = texto;
  e.className = `estado ${tono}`;
}

const escaner = crearEscaner({ video: $('video-qr'), decir: (t) => decirQr(t, 'mal'), alLeer: (texto) => abrirCodigo(texto, decirQr) });

function pedirCodigo(deEvaluacion = null) {
  paraEvaluacion = deEvaluacion;
  listasSueltas = [];
  $('qr-listo').hidden = true;
  decirQr(deEvaluacion ? 'Apunta al código de la lista. Si no se ve, toca «Siguiente» en la computadora.'
    : 'En la computadora abre Exportar → Corregir con el celular y apunta al código de la pantalla.');
  ir('escanear');
}

/** Guarda lo que trae un código. Devuelve {k: la evaluación a la que fue, nuevos: listas recibidas}, {cancelado: true}
 *  si no se quiso reemplazar lo que ya estaba, o null si no se pudo leer. El código puede venir de cualquiera (un
 *  enlace enviado por otra persona): cambiar la clave o una lista guardada se pregunta. */
async function recibir(partes, destino) {
  let datos = null;
  const listas = [];
  try {
    for (const p of partes) {
      if (p[0] === 'd') datos = await decodificar(p.slice(2));
      else listas.push(await decodificarGrupo(p.slice(2)));
    }
  } catch { return null; }
  almacen = leer();
  const anterior = datos && almacen.evaluaciones[llaveDe(datos)];
  if (anterior && JSON.stringify(anterior.datos) !== JSON.stringify(datos)) {
    const n = anterior.registros.length;
    const calificadas = n === 1 ? ' Ya tiene 1 hoja calificada.' : n ? ` Ya tiene ${n} hojas calificadas.` : '';
    if (!confirm(`Este código cambia la clave o los puntos de «${datos.t}».${calificadas} ¿Usar los del código? Acepta solo si lo generaste tú.`)) return { cancelado: true };
  }
  const cambiadas = listas.filter((d) => cambiaLista(almacen.grupos, d)).map((d) => d.g);
  let conservar = [];                                  // las partes que no se quiso reemplazar
  if (cambiadas.length && !confirm(`Este código cambia la lista guardada del grupo ${[...new Set(cambiadas)].join(', ')}. ¿Reemplazarla? Acepta solo si lo generaste tú.`)) {
    if (!datos) return { cancelado: true };
    conservar = listas.filter((d) => cambiaLista(almacen.grupos, d));   // la evaluación se guarda con la lista de antes
  }
  for (const d of listas) if (!conservar.includes(d)) almacen.grupos = ponerParte(almacen.grupos, d);
  const nuevos = [...new Set(listas.map((d) => d.k))];
  let k = destino;
  if (datos) {
    k = llaveDe(datos);
    const previo = almacen.evaluaciones[k];
    almacen.evaluaciones[k] = { datos, registros: previo?.registros || [], grupos: previo?.grupos || [], siguiente: previo?.siguiente || 1, guardada: Date.now(),
      sobre: previo?.sobre || 100, columna: previo?.columna || '' };
  }
  const e = almacen.evaluaciones[k];
  const todas = [...new Set([...listasSueltas, ...nuevos])];
  if (e) e.grupos = [...new Set([...e.grupos, ...todas])];
  listasSueltas = e ? [] : todas;
  guardar();
  return { k: e ? k : null, nuevos, conEvaluacion: !!datos };
}

/** Un código leído con la cámara, de una foto o pegado. true si ya no hace falta seguir leyendo. */
async function abrirCodigo(texto, decir) {
  const partes = partesDeCodigo(texto);
  if (!partes) { decir('Ese código no es de Cátedra. Usa el que sale en «Corregir con el celular».', 'mal'); return false; }
  const r = await recibir(partes, paraEvaluacion);
  if (!r) { decir('No se pudo leer ese código. Vuelve a generarlo en Cátedra.', 'mal'); return false; }
  if (r.cancelado) { decir('No se cambió nada: sigue lo que ya tenías.', 'mal'); return false; }
  const recibidas = r.nuevos.map((g) => almacen.grupos[g].g).join(', ');
  if (r.conEvaluacion) {
    cerrarVentanas();
    if (r.k === paraEvaluacion) volver(); else abrirEvaluacion(r.k, vista === 'escanear' ? reemplazar : ir);
    return true;
  }
  const faltan = r.nuevos.flatMap((g) => partesQueFaltan(almacen.grupos[g]));
  if (!paraEvaluacion) { decir(`Lista recibida (${recibidas}). Ahora lee el código de la evaluación: es el número 1.`, 'bien'); return false; }
  decir(faltan.length ? `Lista recibida en parte: falta el código ${faltan.join(' y ')}. Toca «Siguiente» en la computadora y apunta.`
    : `Lista recibida: ${recibidas}. Si Cátedra muestra más códigos, apunta al siguiente.`, 'bien');
  $('qr-listo').hidden = false;
  return false;
}

// ── Instalarlo en el teléfono ─────────────────────────────────────────────────
const instalacion = iniciarInstalacion({
  alCambiar: () => pintarInstalacion(),
  explicar: (cual) => {
    const ventana = $('instalar-ventana');
    for (const e of ventana.querySelectorAll('[data-para]')) e.hidden = e.dataset.para !== cual;
    $('instalar-datos').hidden = cual !== 'apple' || !Object.values(almacen.evaluaciones).some((e) => e.registros.length);
    ventana.showModal();
  },
});

function pintarInstalacion() {
  for (const b of document.querySelectorAll('[data-bloque-instalar]')) b.hidden = instalacion.instalada();
}

const PINTAR = { inicio: pintarInicio, guardadas: pintarGuardadas, evaluacion: pintarEvaluacion, camara: () => pintarCabecera(),
  lista: () => pintarLista(), descargar: () => pintarDescarga(), ajustes: pintarAjustes };

// ── Cámara ────────────────────────────────────────────────────────────────────
let flujo = null, temporizador = 0, trabajo = null, previa = null, estables = 0, congelado = null;
let abriendo = false, turnoCamara = 0, avisoHasta = 0;

const apagar = (s) => { for (const pista of s.getTracks()) pista.stop(); };

/** El teléfono suele entregar los primeros cuadros acostados (o en otra medida) y corregirse al instante: el video se
 *  muestra cuando su tamaño dejó de cambiar, para que no salga en un recuadro pequeño y salte a grande. */
function videoAsentado(v, turno) {
  return new Promise((listo) => {
    const inicio = performance.now();
    let medida = '', desde = inicio;
    const mirar = () => {
      const ahora = performance.now(), nueva = `${v.videoWidth}x${v.videoHeight}`;
      if (nueva !== medida) { medida = nueva; desde = ahora; }
      const derecho = (innerHeight >= innerWidth) === (v.videoHeight >= v.videoWidth);
      // una cámara que de verdad es apaisada (la de una computadora) se muestra al cumplirse el plazo
      if (turno !== turnoCamara || (v.videoWidth && derecho && ahora - desde >= 250) || ahora - inicio >= 1500) return listo();
      setTimeout(mirar, 50);
    };
    mirar();
  });
}

async function iniciarCamara() {
  if (flujo) { if (!congelado) bucle(); return; }
  if (abriendo) return;
  if (!navigator.mediaDevices?.getUserMedia) return estado('Este navegador no deja usar la cámara: usa «Usar una foto».');
  abriendo = true;
  const turno = turnoCamara;
  if (!congelado && Date.now() >= avisoHasta) estado('Abriendo la cámara…');
  $('video').classList.add('asentando');
  try {
    const s = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } } });
    // se salió de la cámara (o se guardó el teléfono) mientras el navegador la abría: se apaga
    if (turno !== turnoCamara) { apagar(s); return; }
    flujo = s;
    $('video').srcObject = flujo;
    await $('video').play();
    await videoAsentado($('video'), turno);
    if (turno !== turnoCamara) return;
    if (!congelado && Date.now() >= avisoHasta) estado('Encuadra la hoja completa: que se vean todas las marcas negras (esquinas y costados).');
    bucle();
  } catch (error) {
    if (turno !== turnoCamara) return;
    // se apaga sin contar un turno nuevo: si no, el «finally» volvería a pedir la cámara sin parar
    if (flujo) apagar(flujo);
    flujo = null;
    $('video').srcObject = null;
    if (!congelado && Date.now() >= avisoHasta) estado(error?.name === 'NotAllowedError'
      ? 'No diste permiso para usar la cámara. Actívalo en los ajustes del navegador o usa «Usar una foto».'
      : 'No se pudo abrir la cámara. Puedes usar «Usar una foto».');
  } finally {
    $('video').classList.remove('asentando');
    abriendo = false;
    // pidieron volver a la cámara mientras esta apertura se descartaba
    if (!flujo && turno !== turnoCamara && !$('vista-camara').hidden && !document.hidden) iniciarCamara();
  }
}

function detenerCamara() {
  turnoCamara++;
  clearTimeout(temporizador);
  if (flujo) apagar(flujo);
  flujo = null;
  $('video').srcObject = null;
}

function estado(texto, bien = false) {
  const e = $('estado');
  if (e.textContent !== texto) e.textContent = texto;
  e.classList.toggle('bien', bien);
}

function cuadro(fuente, ancho, alto) {
  const escala = Math.min(1, MAX_LADO / Math.max(ancho, alto));
  const w = Math.round(ancho * escala), h = Math.round(alto * escala);
  trabajo ||= document.createElement('canvas');
  if (trabajo.width !== w || trabajo.height !== h) { trabajo.width = w; trabajo.height = h; }
  const ctx = trabajo.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(fuente, 0, 0, w, h);
  return { ctx, w, h };
}

function bucle() {
  clearTimeout(temporizador);
  if (!flujo || congelado) return;
  const v = $('video');
  if (v.videoWidth) {
    const { ctx, w, h } = cuadro(v, v.videoWidth, v.videoHeight);
    let r;
    try {
      r = corregirImagen(desdeRGBA(ctx.getImageData(0, 0, w, h).data, w, h), evaluacion().datos);
    } catch {
      r = { ok: false, motivo: 'marcas' };                      // un cuadro raro no detiene la cámara: se sigue con el próximo
    }
    if (!r.ok) {
      estables = 0; previa = null;
      $('escena').classList.remove('leyendo');
      if (Date.now() >= avisoHasta) estado(MOTIVOS[r.motivo] || MOTIVOS.marcas);      // un aviso recién dado se deja leer
    } else {
      $('escena').classList.add('leyendo');
      const firma = `${r.version}/${r.hoja}/${r.filas.map((f) => f.marcadas.join('')).join('|')}`;
      estables = firma === previa ? estables + 1 : 1;
      previa = firma;
      estado(`Hoja ${r.hoja + 1} de ${r.hojas}: leyendo… mantén firme el teléfono.`, true);
      if (estables >= ESTABLE) return congelar(r, ctx, w, h);
    }
  }
  temporizador = setTimeout(bucle, PERIODO_MS);
}

const MOTIVOS = {
  marcas: 'Encuadra la hoja completa: que se vean todas las marcas negras (esquinas y costados), con buena luz y la hoja plana.',
  codigo: 'Veo la hoja pero no leo su código: acércate un poco y evita las sombras.',
  costados: 'Veo la hoja, pero las marcas no calzan: ponla plana y que se vean todas las marcas negras (esquinas y costados).',
  otra: 'Esta hoja no coincide con el código que escaneaste: es de otra evaluación, o cambió algo de lo impreso. Escanea el código QR que le corresponde.',
  sinburbujas: 'Esta página no tiene burbujas: su puntaje se anota a mano. Apunta a la siguiente.',
};

// ── Resultado congelado ───────────────────────────────────────────────────────
let actual = null;                // la hoja recién leída: {reg, aviso}

function congelar(r, ctx, w, h) {
  clearTimeout(temporizador);
  const foto = $('foto');
  foto.width = w; foto.height = h;
  foto.getContext('2d').drawImage(trabajo, 0, 0);
  congelado = { r, w, h, base: foto.getContext('2d').getImageData(0, 0, w, h) };
  $('video').hidden = true; foto.hidden = false; $('guia').hidden = true;
  $('acciones-vivo').hidden = true; $('resultado').hidden = false;
  if (navigator.userActivation?.hasBeenActive) navigator.vibrate?.(40);      // sin un toque previo el navegador lo bloquea
  const { quien, aviso } = identificar(r);
  actual = { reg: borradorDe(quien, r), aviso };
  pintarResultado();
  if (!notaDe(actual.reg, versionDe(actual.reg)).faltanPaginas.length) abrirNota(actual.reg, true);
}

/** De quién es la hoja: por la cédula de la primera, por las 4 últimas cifras de las siguientes. */
function identificar(r) {
  const lista = estudiantes();
  const aMedias = evaluacion().registros.filter((x) => x.estado === 'curso' && x.version === r.version && !x.paginas[r.hoja]);
  const c = r.cedula;
  if (c?.completa) {
    const leida = claveDeLectura(c);
    if (c.vacia) return { quien: null, aviso: 'La cédula está en blanco: elige quién es.' };
    const m = buscarEstudiante(lista, leida);
    if (m.tipo === 'exacta') return { quien: m.estudiante, aviso: c.dudosa ? 'La cédula se leyó con dudas: confirma que es.' : '' };
    if (m.tipo === 'cercana') return { quien: m.estudiante, aviso: `En la hoja se lee ${formatoCedula(leida)}: confirma que es.` };
    if (leida && !leida.includes('?')) {
      return { quien: { cedula: leida }, aviso: lista.length ? 'Esta cédula no está en la lista.' : c.dudosa ? 'Revisa la cédula: se leyó con dudas.' : '' };
    }
    return { quien: null, aviso: 'No se pudo leer la cédula: elige quién es.' };
  }
  if (c && !c.vacia) {
    let candidatos = aMedias.filter((x) => terminaEn(x.cedula, c.ultimas));
    if (!candidatos.length) candidatos = lista.filter((x) => terminaEn(x.cedula, c.ultimas));
    if (candidatos.length === 1) return { quien: candidatos[0], aviso: '' };
    return { quien: null, aviso: candidatos.length ? 'Varios estudiantes terminan así: elige quién es.' : 'No encuentro a quién pertenecen esas cifras: elige quién es.' };
  }
  // sin cuadrícula (o en blanco): la única que está a medias
  if (aMedias.length === 1 && r.hoja > 0) return { quien: aMedias[0], aviso: c ? 'No rellenó las 4 cifras: confirma que es del mismo estudiante.' : '' };
  return { quien: null, aviso: c ? 'No rellenó las 4 cifras: elige quién es.' : '' };
}

/** El registro que queda si se acepta esta hoja: el que ya había de ese estudiante, con ella puesta. */
function borradorDe(quien, r) {
  const e = evaluacion();
  const previo = quien?.id ? e.registros.find((x) => x.id === quien.id)
    : quien?.cedula ? e.registros.find((x) => x.cedula === quien.cedula) : null;
  const base = previo && previo.version === r.version
    ? { ...previo, nombre: quien.nombre || previo.nombre, correo: quien.correo || previo.correo, grupo: quien.grupo || previo.grupo }
    : { ...nuevoRegistro(previo?.id || idNuevo(), r.version, quien || previo || {}) };
  return ponerPagina(base, r);
}

/** Vuelve a la cámara en vivo (después de guardar una hoja o de «Volver a leer»). */
function reanudar() {
  descongelar();
  iniciarCamara();
}

function descongelar() {
  congelado = null;
  estables = 0; previa = null; avisoHasta = 0;
  $('video').hidden = false; $('foto').hidden = true; $('guia').hidden = false;
  $('acciones-vivo').hidden = false; $('resultado').hidden = true;
  $('escena').classList.remove('leyendo');
}

function centro(r, fila, j) {
  const [x, y] = r.lugar(fila, j);
  const H = homografiaEn(r.hallazgo, y);
  const [X, Y] = proyectar(H, x, y);
  const [X2, Y2] = proyectar(H, x + RADIO_BURBUJA, y);
  return { X, Y, radio: Math.hypot(X2 - X, Y2 - Y) };
}

function pintarResultado() {
  const { r, w, base } = congelado;
  const ctx = $('foto').getContext('2d');
  ctx.putImageData(base, 0, 0);
  ctx.lineCap = 'round';
  const ancho = Math.max(2, w / 360);
  for (const f of r.filas) {
    for (let j = 0; j < f.letras.length; j++) {
      const letra = f.letras[j], marcada = f.marcadas.includes(letra), esCorrecta = f.correctas.includes(letra);
      const { X, Y, radio } = centro(r, f.fila, j);
      if (marcada) {
        ctx.fillStyle = f.dudosa && !f.manual ? 'rgba(245,158,11,.55)' : esCorrecta ? 'rgba(16,185,129,.55)' : 'rgba(244,63,94,.6)';
        ctx.beginPath(); ctx.arc(X, Y, radio * 1.25, 0, 7); ctx.fill();
      } else if (esCorrecta && f.puntos < f.de) {                 // la que debía marcar
        ctx.strokeStyle = '#10b981'; ctx.lineWidth = ancho * 1.4; ctx.setLineDash([ancho * 2, ancho * 1.5]);
        ctx.beginPath(); ctx.arc(X, Y, radio * 1.35, 0, 7); ctx.stroke(); ctx.setLineDash([]);
      }
    }
  }
  const t = totales(r.filas);
  r.puntos = t.puntos;
  $('puntos').textContent = formato(t.puntos);
  $('de').textContent = formato(t.de);
  const ver = versionDe(actual.reg);
  const faltan = notaDe(actual.reg, ver).faltanPaginas;
  $('quien-nombre').textContent = nombreDe(actual.reg);
  $('quien-detalle').textContent = [r.hojas > 1 ? `Hoja ${r.hoja + 1} de ${r.hojas}` : '', actual.reg.nombre && actual.reg.cedula ? formatoCedula(actual.reg.cedula) : '',
    evaluacion().datos.ver.length > 1 ? `Versión ${ver.e}` : ''].filter(Boolean).join(' · ');
  $('quien-aviso').textContent = actual.aviso;
  $('quien-aviso').hidden = !actual.aviso;
  const dudosas = t.dudosas ? `${plural(t.dudosas, 'burbuja', 'burbujas')} para revisar (en amarillo)` : '';
  $('detalle').textContent = [dudosas, t.sinMarca ? `${t.sinMarca} sin marcar` : ''].filter(Boolean).join(' · ');
  $('siguiente').textContent = faltan.length ? 'Siguiente hoja' : 'Ver calificación';
  estado(t.dudosas ? 'Revisa las burbujas en amarillo.' : faltan.length ? `Falta ${plural(faltan.length, 'hoja', 'hojas')} de este estudiante.` : 'Listo.', !t.dudosas);
}

$('foto').addEventListener('click', (ev) => {
  if (!congelado) return;
  const lienzo = $('foto'), caja = lienzo.getBoundingClientRect();
  // el canvas se muestra con object-fit: contain: se deshace la escala y el margen
  const escala = Math.min(caja.width / lienzo.width, caja.height / lienzo.height);
  const x = (ev.clientX - caja.left - (caja.width - lienzo.width * escala) / 2) / escala;
  const y = (ev.clientY - caja.top - (caja.height - lienzo.height * escala) / 2) / escala;
  let mejor = null;
  for (const f of congelado.r.filas) {
    for (let j = 0; j < f.letras.length; j++) {
      const c = centro(congelado.r, f.fila, j);
      const d = Math.hypot(c.X - x, c.Y - y);
      if (d < c.radio * 1.6 && (!mejor || d < mejor.d)) mejor = { d, f, letra: f.letras[j] };
    }
  }
  if (!mejor) return;
  const i = congelado.r.filas.indexOf(mejor.f);
  congelado.r.filas[i] = conCambio(mejor.f, mejor.letra);
  actual.reg = ponerPagina(actual.reg, congelado.r);
  pintarResultado();
});

// ── La ventana de la calificación ─────────────────────────────────────────────
let enVentana = null;             // {reg, escaneando}

/** Abre la calificación de un estudiante: recién escaneada (`escaneando`) o desde la lista. */
function abrirNota(reg, escaneando) {
  enVentana = { reg: { ...reg, manual: { ...reg.manual } }, escaneando };
  pintarNota(true);
  if (!$('nota').open) $('nota').showModal();
}

function pintarNota(todo) {
  const { reg, escaneando } = enVentana;
  const ver = versionDe(reg);
  const n = notaDe(reg, ver);
  $('nota-titulo').textContent = reg.nombre || 'Sin nombre';
  $('nota-cedula').textContent = reg.cedula ? `Cédula ${formatoCedula(reg.cedula)}` : 'Sin cédula';
  $('nota-puntos').textContent = formato(n.puntos);
  $('nota-de').textContent = formato(n.de);
  $('nota-desglose').textContent = [escritasDe(ver).length ? `Burbujas ${formato(n.burbujas)} · a mano ${formato(n.mano)}` : '',
    evaluacion().datos.ver.length > 1 ? `Versión ${ver.e}` : ''].filter(Boolean).join(' · ');
  const avisos = [];
  if (escaneando && actual?.aviso) avisos.push(actual.aviso);
  // al escanear, también la propia; desde la lista, solo la de OTRO registro con esa cédula
  const previo = evaluacion().registros.find((x) => x.estado === 'aprobado'
    && ((escaneando && x.id === reg.id) || (reg.cedula && x.id !== reg.id && x.cedula === reg.cedula)));
  if (previo) avisos.push(`Ya tenía ${formato(notaDe(previo, versionDe(previo)).puntos)} aprobada: al guardar, se reemplaza.`);
  if (n.faltanPaginas.length) avisos.push(`Falta escanear ${n.faltanPaginas.map((p) => `la hoja ${p + 1}`).join(' y ')}.`);
  if (n.dudosas) avisos.push(`${plural(n.dudosas, 'burbuja dudosa', 'burbujas dudosas')}: revísalas en la foto.`);
  if (n.faltanMano.length) avisos.push(`Falta anotar ${plural(n.faltanMano.length, 'puntaje', 'puntajes')} a mano.`);
  $('nota-avisos').replaceChildren(...avisos.map((a) => crear('li', '', a)));
  $('nota-aprobar').classList.toggle('falta', !!(n.faltanMano.length || n.faltanPaginas.length));
  $('nota-repetir').hidden = !escaneando;
  $('nota-borrar').hidden = escaneando;
  $('nota-pendiente').textContent = n.faltanPaginas.length && escaneando ? 'Seguir después' : 'Dejar pendiente';
  if (todo) pintarEscritas(ver);
}

/** Una fila por pregunta escrita: 0, la mitad, completo, o el valor exacto. */
function pintarEscritas(ver) {
  const escritas = escritasDe(ver);
  $('nota-mano').hidden = !escritas.length;
  $('nota-escritas').replaceChildren(...escritas.map(({ etiqueta, de }, i) => {
    const campo = crear('input', 'campo');
    Object.assign(campo, { type: 'text', inputMode: 'decimal', autocomplete: 'off', id: `mano-${i}`, size: 5 });
    const valor = enVentana.reg.manual[etiqueta];
    if (Number.isFinite(valor)) campo.value = formato(valor);
    const rapidos = crear('div', 'rapidos', '', [0, de / 2, de].map((v) => boton(formato(v), 'boton boton-rapido', () => {
      campo.value = formato(v);
      poner(v);
    })));
    const marcar = () => [...rapidos.children].forEach((b, j) => b.setAttribute('aria-pressed', String(enVentana.reg.manual[etiqueta] === [0, de / 2, de][j])));
    const poner = (v) => {
      if (v === null) delete enVentana.reg.manual[etiqueta]; else enVentana.reg.manual[etiqueta] = v;
      marcar();
      pintarNota(false);
    };
    const escrito = () => {
      const texto = campo.value.trim().replace(',', '.');
      const v = /^\d+(\.\d{1,2})?$|^\.\d{1,2}$/.test(texto) ? Number(texto) : null;
      return { texto, v: v !== null && v <= de ? v : null };
    };
    campo.addEventListener('input', () => {
      const { texto, v } = escrito();
      if (v !== null || !texto) campo.removeAttribute('aria-invalid');
      poner(v);
    });
    campo.addEventListener('blur', () => {
      const { texto, v } = escrito();
      campo.toggleAttribute('aria-invalid', !!texto && v === null);
      if (campo.hasAttribute('aria-invalid')) campo.setAttribute('aria-invalid', 'true');
    });
    const rotulo = crear('label', '', etiqueta ? `Pregunta ${etiqueta}` : 'Parte escrita', [crear('span', 'ayuda', ` de ${formato(de)}`)]);
    rotulo.htmlFor = campo.id;
    marcar();
    return crear('li', '', '', [rotulo, rapidos, campo]);
  }));
}

function cerrarNota() {
  if ($('nota').open) $('nota').close();
  enVentana = null;
}

function decidir(estadoNuevo) {
  const { reg, escaneando } = enVentana;
  const falta = notaDe(reg, versionDe(reg)).faltanPaginas.length;
  guardarRegistro(reg, falta && estadoNuevo === 'pendiente' && escaneando ? 'curso' : estadoNuevo);
  const quien = nombreDe(reg);
  cerrarNota();
  if (escaneando) {
    actual = null;
    reanudar();
    avisar(estadoNuevo === 'aprobado' ? `Guardada la nota de ${quien}. Apunta a la siguiente.` : `${quien} quedó pendiente. Apunta a la siguiente.`, true);
  } else pintarLista();
}

$('nota-aprobar').addEventListener('click', () => {
  const n = notaDe(enVentana.reg, versionDe(enVentana.reg));
  if (!n.faltanMano.length && !n.faltanPaginas.length) return decidir('aprobado');
  // Falta algo: se lleva la vista a lo primero que falta.
  const campo = [...$('nota-escritas').querySelectorAll('input')].find((c) => !c.value.trim() || c.getAttribute('aria-invalid') === 'true');
  if (campo) campo.focus(); else $('nota-avisos').scrollIntoView({ block: 'nearest' });
});
$('nota-pendiente').addEventListener('click', () => decidir('pendiente'));
$('nota-repetir').addEventListener('click', () => { cerrarNota(); actual = null; reanudar(); });
$('nota-borrar').addEventListener('click', () => {
  const { reg } = enVentana;
  if (!confirm(`¿Borrar la calificación de ${nombreDe(reg)} de este teléfono?`)) return;
  evaluacion().registros = evaluacion().registros.filter((x) => x.id !== reg.id);
  guardar(); actualizarContador(); cerrarNota(); pintarLista();
});
$('nota-cerrar').addEventListener('click', cerrarNota);
$('nota').addEventListener('close', () => { if (!$('nota').open) enVentana = null; });

// ── Elegir a mano quién es ────────────────────────────────────────────────────
let alElegir = null;

function elegirEstudiante(hecho) {
  alElegir = hecho;
  $('buscar').value = '';
  pintarEleccion();
  $('elegir').showModal();
}

function pintarEleccion() {
  const texto = $('buscar').value.trim();
  const llano = (s) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();
  const buscado = llano(texto).split(/\s+/).filter(Boolean);
  const conNota = new Set(evaluacion().registros.filter((r) => r.estado === 'aprobado').map((r) => r.cedula));
  const hallados = estudiantes().filter((e) => {
    const donde = `${llano(e.nombre)} ${formatoCedula(e.cedula).toLowerCase()}`;
    return buscado.every((p) => donde.includes(p));
  }).sort((a, b) => conNota.has(a.cedula) - conNota.has(b.cedula)).slice(0, 60);
  const items = hallados.map((e) => boton('', 'opcion', () => elegido(e)));
  items.forEach((b, i) => b.append(crear('strong', '', hallados[i].nombre),
    crear('span', 'ayuda', `${formatoCedula(hallados[i].cedula)}${conNota.has(hallados[i].cedula) ? ' · ya tiene nota' : ''}`)));
  const escrita = claveDeTexto(texto);
  if (escrita && !hallados.some((e) => e.cedula === escrita)) items.push(boton(`Usar la cédula ${formatoCedula(escrita)}`, 'opcion', () => elegido({ cedula: escrita })));
  items.push(boton('Dejar sin nombre', 'opcion', () => elegido({})));
  $('elegir-lista').replaceChildren(...items.map((b) => crear('li', '', '', [b])));
}

function elegido(quien) {
  $('elegir').close();
  alElegir?.(quien);
}

/** Cambia de quién es la hoja que se está viendo (o el registro abierto en la ventana). */
function cambiarEstudiante() {
  const desdeVentana = !!enVentana;
  elegirEstudiante((quien) => {
    const reg = desdeVentana ? enVentana.reg : actual.reg;
    const otro = quien.cedula ? evaluacion().registros.find((x) => x.cedula === quien.cedula && x.id !== reg.id) : null;
    // si ese estudiante ya tenía hojas (de la misma versión), se juntan; lo recién leído manda
    const base = otro && otro.version === reg.version ? { ...otro, paginas: { ...otro.paginas, ...reg.paginas }, manual: { ...otro.manual, ...reg.manual } } : { ...reg };
    const nuevo = { ...base, cedula: quien.cedula || '', nombre: quien.nombre || '', correo: quien.correo || '', grupo: quien.grupo || '' };
    if (desdeVentana) {
      const escaneando = enVentana.escaneando;
      if (escaneando) { actual = { reg: nuevo, aviso: '' }; pintarResultado(); }
      abrirNota(nuevo, escaneando);
    } else {
      actual = { reg: nuevo, aviso: '' };
      pintarResultado();
    }
  });
}

$('no-es').addEventListener('click', cambiarEstudiante);
$('nota-cambiar').addEventListener('click', cambiarEstudiante);
$('buscar').addEventListener('input', pintarEleccion);
$('elegir-cerrar').addEventListener('click', () => $('elegir').close());

// ── Seguir con la siguiente ───────────────────────────────────────────────────
function siguiente() {
  if (!congelado || !actual) return;
  const faltan = notaDe(actual.reg, versionDe(actual.reg)).faltanPaginas;
  if (!faltan.length) return abrirNota(actual.reg, true);
  guardarRegistro(actual.reg, 'curso');
  const quien = nombreDe(actual.reg);
  actual = null;
  reanudar();
  avisar(`Falta ${plural(faltan.length, 'hoja', 'hojas')} de ${quien}: apunta a la siguiente.`, true);
}

function actualizarContador() {
  const n = evaluacion()?.registros.length || 0;
  $('contador').hidden = !n;
  $('contador').textContent = String(n);
}

// ── Lista ─────────────────────────────────────────────────────────────────────
const ETIQUETA_ESTADO = { curso: 'faltan hojas', pendiente: 'pendiente', aprobado: '' };

function ordenados() {
  return [...evaluacion().registros].sort((a, b) => !a.nombre - !b.nombre || nombreDe(a).localeCompare(nombreDe(b), 'es'));
}

function pintarLista() {
  const e = evaluacion();
  const registros = ordenados();
  const lista = estudiantes();
  const calificadas = registros.filter((r) => r.estado === 'aprobado');
  const conRegistro = new Set(registros.map((r) => r.cedula).filter(Boolean));
  const faltan = lista.filter((x) => !conRegistro.has(x.cedula)).sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'));
  $('lista-detalle').textContent = e.datos.t || '';
  $('lista-resumen').textContent = [plural(calificadas.length, 'con nota', 'con nota'),
    registros.length - calificadas.length ? `${registros.length - calificadas.length} por terminar` : '', lista.length ? `faltan ${faltan.length}` : ''].filter(Boolean).join(' · ');
  $('lista-vacia').hidden = !!registros.length;
  $('lista-hojas').replaceChildren(...registros.map((r) => {
    const n = notaDe(r, versionDe(r));
    const nota = [r.nombre && r.cedula ? formatoCedula(r.cedula) : '', ETIQUETA_ESTADO[r.estado], e.datos.ver.length > 1 ? `versión ${versionDe(r).e}` : '',
      n.dudosas ? plural(n.dudosas, 'dudosa', 'dudosas') : ''].filter(Boolean).join(' · ');
    const b = boton('', `fila ${r.estado === 'aprobado' ? '' : 'sin-terminar'}`, () => abrirNota(r, false));
    b.append(crear('span', '', '', [crear('span', 'nombre', nombreDe(r)), crear('span', 'nota', nota || 'aprobada')]), crear('span', 'cifra', `${formato(n.puntos)} / ${formato(n.de)}`));
    return crear('li', '', '', [b]);
  }));
  $('faltan').hidden = !faltan.length;
  $('faltan-titulo').textContent = `Faltan ${faltan.length} por escanear`;
  $('faltan-lista').replaceChildren(...faltan.map((x) => crear('li', '', `${x.nombre} · ${formatoCedula(x.cedula)}`)));
  const claves = Object.keys(almacen.grupos);
  $('grupos-de-esta').hidden = !claves.length;
  $('grupos-opciones').replaceChildren(...claves.map((k) => {
    const casilla = crear('input');
    casilla.type = 'checkbox';
    casilla.checked = e.grupos.includes(k);
    casilla.addEventListener('change', () => {
      e.grupos = casilla.checked ? [...e.grupos, k] : e.grupos.filter((x) => x !== k);
      guardar(); pintarCabecera(); pintarLista();
    });
    const sin = partesQueFaltan(almacen.grupos[k]);
    return crear('label', 'casilla', '', [casilla, crear('span', '', `${almacen.grupos[k].g} · ${almacen.grupos[k].m}${sin.length ? ' (incompleta: falta un código)' : ''}`)]);
  }));
  $('sin-lista').hidden = !!claves.length;
}

async function copiarTabla() {
  const filas = [['Cédula', 'Nombre', 'Burbujas', 'A mano', 'Total', 'De', 'Estado'], ...ordenados().map((r) => {
    const n = notaDe(r, versionDe(r));
    return [r.cedula ? formatoCedula(r.cedula) : '', r.nombre, n.burbujas, n.mano, n.puntos, n.de, ETIQUETA_ESTADO[r.estado] || 'aprobada'];
  })];
  const texto = filas.map((f) => f.map((x) => String(x).replace(/[\t\r\n]/g, ' ')).join('\t')).join('\n');
  try { await navigator.clipboard.writeText(texto); $('copiar').textContent = 'Copiado'; } catch { $('copiar').textContent = 'No se pudo copiar'; }
  setTimeout(() => { $('copiar').textContent = 'Copiar tabla'; }, 1800);
}

// ── Descargar las notas ───────────────────────────────────────────────────────
let ultimoArchivo = null;         // el File recién descargado, para «Compartir»

const escala = () => {
  const texto = $('sobre').value.trim().replace(',', '.');
  const n = /^\d+(\.\d{1,2})?$/.test(texto) ? Number(texto) : 0;
  return n > 0 && n <= 1000 ? n : null;
};
const grupoElegido = () => new FormData($('descarga')).get('grupo') || '';

function informeElegido() {
  const e = evaluacion();
  const grupo = grupoElegido();
  return armarInforme(e, estudiantes(), {
    grupo, sobre: escala() || e.sobre || 100, formato: formatoCedula,
    nombreDeGrupo: (grupo ? [grupo] : e.grupos).filter((k) => almacen.grupos[k]).map((k) => almacen.grupos[k].g).join(', '),
    fecha: new Date().toLocaleDateString('es', { day: 'numeric', month: 'long', year: 'numeric' }),
  });
}

function pintarDescarga() {
  const e = evaluacion();
  $('descargar-detalle').textContent = e.datos.t || '';
  $('sobre').value = formato(e.sobre || 100);
  $('sobre').removeAttribute('aria-invalid');
  $('columna').value = e.columna || e.datos.t || 'Evaluación';
  $('descarga-estado').textContent = '';
  $('compartir').hidden = true;
  const claves = e.grupos.filter((k) => almacen.grupos[k]);
  $('descarga-grupos').hidden = claves.length < 2;
  $('descarga-grupos-opciones').replaceChildren(...['', ...(claves.length > 1 ? claves : [])].map((k) => {
    const radio = crear('input');
    Object.assign(radio, { type: 'radio', name: 'grupo', value: k, checked: !k });
    return crear('label', 'casilla', '', [radio, crear('span', '', k ? almacen.grupos[k].g : 'Todas')]);
  }));
  resumirDescarga();
  correo.pintar();
}

const correo = iniciarCorreo({
  cuenta: () => almacen.correo,
  recordar: (c) => { almacen.correo = c; guardar(); },
  pedido: () => {
    if (!evaluacion()) return null;
    if (!escala()) { $('sobre').setAttribute('aria-invalid', 'true'); $('sobre').focus(); return null; }
    const informe = informeElegido();
    return { informe, columna: $('columna').value.trim(), hayCorreos: paraMoodle(informe).van.length > 0 };
  },
});

function resumirDescarga() {
  const informe = informeElegido();
  const cuenta = (estado) => informe.filas.filter((f) => f.estado === estado).length;
  $('descarga-resumen').textContent = [`${cuenta('aprobada')} con nota`, cuenta('pendiente') ? `${cuenta('pendiente')} pendientes` : '',
    cuenta('faltan hojas') ? `${cuenta('faltan hojas')} con hojas sin escanear` : '', cuenta('sin escanear') ? `${cuenta('sin escanear')} sin escanear` : ''].filter(Boolean).join(' · ');
  const m = paraMoodle(informe);
  const sin = m.sinCorreo.length;
  $('moodle-quienes').textContent = !estudiantes().some((x) => x.correo)
    ? 'Para Moodle hacen falta los correos: en Cátedra, carga en el grupo la exportación de calificaciones del curso y escanea el código de nuevo.'
    : [m.van.length === 1 ? 'Va 1 estudiante con nota aprobada.' : `Van ${m.van.length} estudiantes con nota aprobada.`,
      sin ? `Sin correo, fuera del archivo (${sin}): ${m.sinCorreo.slice(0, 5).map((f) => f.nombre || f.cedula || 'sin nombre').join('; ')}${sin > 5 ? '…' : ''}.` : '',
      m.sinNota.length ? `Los que no tienen nota aprobada quedan fuera.` : ''].filter(Boolean).join(' ');
  $('moodle-opciones').hidden = !m.van.length;
}

function guardarArchivo({ nombre, mime, bytes }) {
  const archivo = new File([bytes], nombre, { type: mime });
  const url = URL.createObjectURL(archivo);
  const enlace = Object.assign(crear('a'), { href: url, download: nombre });
  document.body.append(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  ultimoArchivo = archivo;
  $('compartir').hidden = !navigator.canShare?.({ files: [archivo] });
  $('descarga-estado').textContent = `Se descargó «${nombre}».`;
}

$('descarga').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const tipo = ev.submitter?.value;
  if (!tipo) return;
  if (!escala()) {
    $('sobre').setAttribute('aria-invalid', 'true');
    $('sobre').focus();
    $('descarga-estado').textContent = '';
    return;
  }
  const e = evaluacion();
  e.sobre = escala();
  e.columna = $('columna').value.trim();
  guardar();
  guardarArchivo(crearArchivo(tipo, informeElegido(), e.columna || e.datos.t));
});
$('descarga').addEventListener('change', resumirDescarga);
$('sobre').addEventListener('input', () => { if (escala()) { $('sobre').removeAttribute('aria-invalid'); resumirDescarga(); } });
$('sobre').addEventListener('blur', () => $('sobre').toggleAttribute('aria-invalid', !escala()));
$('compartir').addEventListener('click', async () => {
  try { await navigator.share({ files: [ultimoArchivo] }); } catch { /* el docente cerró el menú de compartir */ }
});
$('ir-descargar').addEventListener('click', () => ir('descargar'));

// ── Una foto en vez de la cámara en vivo ──────────────────────────────────────
$('archivo').addEventListener('change', async (ev) => {
  const archivo = ev.target.files?.[0];
  ev.target.value = '';
  if (!archivo || !evaluacion()) return;
  try {
    const bmp = await createImageBitmap(archivo);
    const { ctx, w, h } = cuadro(bmp, bmp.width, bmp.height);
    bmp.close?.();
    const r = corregirImagen(desdeRGBA(ctx.getImageData(0, 0, w, h).data, w, h), evaluacion().datos);
    if (!r.ok) return avisar(MOTIVOS[r.motivo] || MOTIVOS.marcas);
    congelar(r, ctx, w, h);
  } catch { avisar('No se pudo leer esa foto.'); }
});

/** Un aviso que la cámara en vivo no pisa enseguida. */
function avisar(texto, bien = false) {
  avisoHasta = Date.now() + 5000;
  estado(texto, bien);
}

// ── Eventos ───────────────────────────────────────────────────────────────────
$('siguiente').addEventListener('click', siguiente);
$('repetir').addEventListener('click', () => { actual = null; reanudar(); });
for (const b of document.querySelectorAll('[data-volver]')) b.addEventListener('click', volver);
for (const b of document.querySelectorAll('[data-nueva]')) b.addEventListener('click', () => pedirCodigo());
for (const b of document.querySelectorAll('[data-instalar]')) b.addEventListener('click', () => instalacion.pedir());
for (const b of document.querySelectorAll('[data-cerrar]')) b.addEventListener('click', () => b.closest('dialog').close());
for (const r of document.querySelectorAll('input[name="tema"]')) r.addEventListener('change', () => window.catedraTema.elegir(r.value));
$('ir-ajustes').addEventListener('click', () => ir('ajustes'));
$('ir-guardadas').addEventListener('click', () => ir('guardadas'));
$('escanear-hojas').addEventListener('click', abrirCamara);
$('eval-notas').addEventListener('click', () => ir('lista'));
$('eval-descargar').addEventListener('click', () => ir('descargar'));
$('eval-leer-lista').addEventListener('click', () => pedirCodigo(clave));
$('eval-lista').addEventListener('click', () => pedirCodigo(clave));
$('ir-lista').addEventListener('click', () => ir('lista'));
$('qr-listo').addEventListener('click', volver);
$('archivo-qr').addEventListener('change', (ev) => {
  const foto = ev.target.files?.[0];
  ev.target.value = '';
  if (foto) escaner.leerFoto(foto);
});
$('pegar').addEventListener('click', () => {
  $('pegado').value = '';
  $('pegar-estado').textContent = '';
  $('pegar-ventana').showModal();
});
$('pegar-forma').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const decir = (texto, tono) => { $('pegar-estado').textContent = texto; $('pegar-estado').className = `estado ${tono}`; decirQr(texto, tono); };
  if (await abrirCodigo($('pegado').value, decir)) return;
  if (!$('pegar-estado').classList.contains('mal')) $('pegar-ventana').close();
});
$('copiar').addEventListener('click', copiarTabla);
$('borrar').addEventListener('click', () => {
  if (!confirm('¿Borrar todas las calificaciones de esta evaluación en este teléfono? Si todavía no las descargaste, no se pueden recuperar.')) return;
  evaluacion().registros = [];
  guardar(); actualizarContador(); pintarLista();
});
$('olvidar').addEventListener('click', () => {
  if (!confirm('¿Quitar esta evaluación y sus notas de este teléfono? Para volver a corregir tendrás que escanear su código QR otra vez.')) return;
  delete almacen.evaluaciones[clave]; guardar(); clave = null; volver();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { detenerCamara(); escaner.detener(); }
  else if (vista === 'camara') iniciarCamara();
  else if (vista === 'escanear') escaner.iniciar();
});
// El segundo código QR puede abrirse en otra pestaña: esta vuelve a leer lo guardado para no pisarlo.
window.addEventListener('storage', (ev) => {
  if (ev.key !== ALMACEN) return;
  almacen = leer();
  if (clave && !evaluacion()) { clave = null; if (DE_UNA_EVALUACION.includes(vista)) return reemplazar('inicio'); }
  if (clave) actualizarContador();
  if (vista !== 'camara' && vista !== 'descargar') PINTAR[vista]?.();
});

// ── Arranque: ¿viene un código en la dirección (leído con la cámara del teléfono)? ──
function errorDeEnlace() {
  const e = $('inicio-error');
  e.hidden = false;
  e.textContent = typeof DecompressionStream === 'undefined'
    ? 'El navegador de este teléfono es muy antiguo para abrir el código. Actualiza el teléfono o usa otro.'
    : 'Ese código no se pudo leer. Vuelve a generarlo en Cátedra (Exportar → Corregir con el celular).';
}

async function arrancar() {
  const conCodigo = /^#[dg]=/.test(location.hash);
  const partes = conCodigo ? partesDeCodigo(location.hash) : null;
  history.replaceState({ vista: 'inicio', n: 0 }, '', location.pathname);      // las claves y la lista no se quedan en la barra de direcciones
  mostrar('inicio');
  if (!conCodigo) return;
  // Un código que solo trae listas, abierto desde la cámara del teléfono, es el segundo de la última evaluación.
  const r = partes && await recibir(partes, almacen.ultima);
  if (!r) return errorDeEnlace();
  if (r.cancelado || !r.k) return;
  abrirEvaluacion(r.k);
}

// Un segundo código puede abrirse en esta misma pestaña: solo cambia lo que va tras el «#» y la página no se recarga.
window.addEventListener('hashchange', () => { if (/^#[dg]=/.test(location.hash)) { cerrarVentanas(); arrancar(); } });
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
arrancar();
