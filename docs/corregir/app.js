// app.js — el asistente para calificar en el teléfono: las pantallas, la cámara en vivo, la lectura de cada hoja y las notas.
// La cámara y la lectura ocurren en este aparato: las imágenes no salen de él (y solo se guardan si el docente activa las
// fotos en Ajustes). Lo único que se envía son
// las notas, y solo si el docente pide el reporte por correo (ver correo.js y la CSP: nada fuera de esta misma página).

import { decodificar } from './enlace.js';
import { huellaDeLectura, loQueCalifica, mismaHoja, mismaImpresion, totales, valorDeFila } from './calificar.js';
import { desdeRGBA, proyectar, homografiaEn } from './omr.js';
import { RADIO_BURBUJA } from './disposicion.js';
import { buscarEstudiante, cambiaLista, claveDeLectura, claveDeNumero, claveDeTexto, decodificarGrupo, estudiantesDe, formatoCedula, partesQueFaltan, ponerParte, quitarGrupo, terminaEn } from './grupo.js';
import { escritasDe, notaDe, nuevoRegistro, ponerPagina } from './registro.js';
import { armarInforme, paraMoodle } from './informe.js';
import { crearArchivo } from './archivos.js';
import { iniciarCorreo } from './correo.js';
import { partesDeCodigo } from './codigo.js';
import { crearEscaner } from './escaner.js';
import { iniciarInstalacion } from './instalar.js';
import { porNumero } from './cedula.js';
import { abrirAlmacen, copiaDe, danados, escribirAlmacen, restaurar } from './guardado.js';
import { borrarFotos, borrarTodasLasFotos, guardarFoto, leerFotos, moverFotos } from './fotos.js';
import { jpegsDePdf, MAX_PAGINAS } from './lote.js';
import { crearLector } from './lector.js';
import { sumarParte } from './partes.js';
import { iniciarPreguntas, iniciarRespuestas } from './revisar.js';
import { mantenerDespierta, pitido, prepararLinterna, prepararSonido } from './extras.js';

const $ = (id) => document.getElementById(id);
const ALMACEN = 'catedra.corregir.v1';
const PARTES = 'catedra.corregir.partes';   // los trozos de una evaluación que llega en varios códigos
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
let deposito = null;
try { deposito = window.localStorage; } catch { /* el navegador no deja guardar: se avisa al primer intento */ }
const leer = () => abrirAlmacen(deposito, ALMACEN);
/** Guarda y devuelve si quedó guardado. Si no, el aviso se queda a la vista hasta que se pueda: las notas siguen en la
 *  pantalla, pero se pierden al cerrarla. */
function guardar() {
  const bien = escribirAlmacen(deposito, ALMACEN, almacen);
  $('sin-guardar').hidden = bien;
  return bien;
}
let almacen = leer();
let clave = null;                 // la llave de la evaluación abierta (almacen.evaluaciones[clave])

const evaluacion = () => (clave ? almacen.evaluaciones[clave] : null);
const versionDe = (reg) => evaluacion().datos.ver[reg.version];
const notaActual = (reg) => notaDe(reg, versionDe(reg), evaluacion().ajustes);
/** Con qué se identifica un estudiante en esta evaluación: su cédula o un número. */
const identificacion = (e = evaluacion()) => (porNumero(e.datos)
  ? { nombre: 'número', Nombre: 'Número', el: 'el número', El: 'El número', este: 'Este número' }
  : { nombre: 'cédula', Nombre: 'Cédula', el: 'la cédula', El: 'La cédula', este: 'Esta cédula' });
/** Los de la lista, con su número como lo da la hoja (sin ceros delante); `escrito` es como venía. */
const estudiantes = () => {
  const lista = estudiantesDe(almacen.grupos, evaluacion()?.grupos);
  if (!evaluacion() || !porNumero(evaluacion().datos)) return lista;
  return lista.map((x) => ({ ...x, cedula: claveDeNumero(x.cedula) ?? x.cedula, escrito: x.cedula }));
};
const escrita = (cedula) => estudiantes().find((x) => x.cedula === cedula)?.escrito || formatoCedula(cedula);
// El mismo papel impreso y el mismo título: la misma evaluación (aunque después se corrija la clave).
const llaveDe = (datos) => `${datos.ver.map((v) => v.i).join('.')}:${datos.t}`;
const nombreDe = (reg) => reg.nombre || (reg.cedula ? escrita(reg.cedula) : 'Sin nombre');

let persistencia = false;
/** Guarda (o reemplaza) el registro de un estudiante: hay uno solo por cédula. `sustituye` son registros que este
 *  reemplaza (una hoja que estaba sin nombre o mal asignada). */
function guardarRegistro(reg, estado) {
  const e = evaluacion();
  const { sustituye = [], ...limpio } = reg;
  const copia = { ...limpio, estado, hora: Date.now() };
  const i = e.registros.findIndex((r) => r.id === copia.id);
  if (i >= 0) e.registros[i] = copia; else { e.registros.push(copia); e.siguiente++; }
  const sobran = e.registros.filter((r) => r.id !== copia.id && (sustituye.includes(r.id) || (copia.cedula && r.cedula === copia.cedula)));
  e.registros = e.registros.filter((r) => !sobran.includes(r));
  // las fotos siguen a la nota; las de otra versión de la evaluación eran de otra hoja
  for (const r of sobran) if (r.version === copia.version) moverFotos(clave, r.id, copia.id); else borrarFotos(`${clave}|${r.id}|`);
  const guardado = guardar();
  actualizarContador();
  if (!persistencia) { persistencia = true; navigator.storage?.persist?.().catch(() => {}); }    // que el navegador no lo borre
  return guardado;
}
const idNuevo = () => `r${evaluacion().siguiente}-${Math.random().toString(36).slice(2, 8)}`;

// ── Pantallas ─────────────────────────────────────────────────────────────────
// Cada una queda en el historial del navegador: el «atrás» del teléfono vuelve a la anterior.
const VISTAS = ['inicio', 'escanear', 'guardadas', 'evaluacion', 'camara', 'lista', 'preguntas', 'descargar', 'ajustes'];
const DE_UNA_EVALUACION = ['evaluacion', 'camara', 'lista', 'preguntas', 'descargar'];
let vista = '';

function mostrar(nombre) {
  const cambia = nombre !== vista;
  vista = nombre;
  for (const v of VISTAS) $(`vista-${v}`).hidden = v !== nombre;
  if (nombre === 'camara') iniciarCamara(); else detenerCamara();
  if (nombre === 'escanear') escaner.iniciar(); else escaner.detener();
  PINTAR[nombre]?.();
  $('partes').hidden = !DE_UNA_EVALUACION.includes(nombre) || nombre === 'camara';
  for (const b of $('partes').children) if (b.dataset.parte === nombre) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
  if (!cambia) return;
  scrollTo(0, 0);
  const pantalla = $(`vista-${nombre}`);                 // el lector de pantalla empieza por el título de la nueva
  (pantalla.querySelector('h1[tabindex]') || pantalla.querySelector('.cabecera-texto'))?.focus({ preventScroll: true });
}

const profundidad = () => history.state?.n || 0;
function ir(nombre) {
  $('inicio-error').hidden = true;
  if (nombre !== 'lista') resultadoDeLote = '';
  history.pushState({ vista: nombre, clave, n: profundidad() + 1, desde: vista }, '');
  mostrar(nombre);
}
function reemplazar(nombre) {
  history.replaceState({ vista: nombre, clave, n: profundidad(), desde: history.state?.desde }, '');
  mostrar(nombre);
}
/** De una parte de la evaluación a otra. El «atrás» vuelve siempre al resumen, no por cada parte visitada. */
function irAParte(nombre) {
  if (nombre === vista) return;
  if (nombre === 'preguntas') preguntas.olvidar();
  if (vista === 'evaluacion') ir(nombre);
  else if (nombre === 'evaluacion' && history.state?.desde === 'evaluacion') history.back();
  else reemplazar(nombre);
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

const porFecha = () => Object.keys(almacen.evaluaciones).sort((a, b) => almacen.evaluaciones[b].guardada - almacen.evaluaciones[a].guardada);

function pintarInicio() {
  const claves = porFecha();
  const n = claves.length;
  // Lo más frecuente al volver: seguir con la última. Las guardadas aparecen cuando hay más de una.
  const ultima = claves.includes(almacen.ultima) ? almacen.ultima : claves[0];
  $('seguir').hidden = !n;
  if (n) {
    const e = almacen.evaluaciones[ultima], a = avanceDe(e);
    $('seguir-titulo').textContent = `Seguir con ${e.datos.t || 'la última evaluación'}`;
    $('seguir-detalle').textContent = [nombresDeGrupos(e), a.total ? `${a.hechas} de ${a.total} con nota` : `${a.hechas} con nota`].filter(Boolean).join(' · ');
    $('seguir').onclick = () => abrirEvaluacion(ultima);
  }
  $('nueva').classList.toggle('camino-principal', !n);
  $('ir-guardadas').hidden = n < 2;
  $('inicio-guardadas').textContent = n ? `${plural(n, 'evaluación', 'evaluaciones')} en este teléfono.` : 'Todavía no hay ninguna.';
  $('como').hidden = !!n;
  // Safari puede borrar lo guardado de una página que no se abre en varios días.
  $('inicio-respaldo').hidden = !(instalacion.esApple() && !instalacion.instalada() && Object.values(almacen.evaluaciones).some((e) => e.registros.length));
  pintarInstalacion();
}

function pintarGuardadas() {
  const claves = porFecha();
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
  const claves = Object.keys(almacen.grupos);
  $('grupos-de-esta').hidden = !claves.length;
  $('grupos-opciones').replaceChildren(...claves.map((k) => {
    const casilla = crear('input');
    casilla.type = 'checkbox';
    casilla.checked = e.grupos.includes(k);
    casilla.addEventListener('change', () => {
      e.grupos = casilla.checked ? [...e.grupos, k] : e.grupos.filter((x) => x !== k);
      guardar(); pintarCabecera(); pintarEvaluacion();
    });
    const sin = partesQueFaltan(almacen.grupos[k]);
    return crear('label', 'casilla', '', [casilla, crear('span', '', `${almacen.grupos[k].g} · ${almacen.grupos[k].m}${sin.length ? ' (incompleta: falta un código)' : ''}`)]);
  }));
  $('eval-aviso').hidden = !!suyos.length && !incompletas.length;
  $('eval-aviso-texto').textContent = incompletas.join(' ')
    || `Sin lista de estudiantes: las notas se guardan por ${identificacion().nombre}. Si Cátedra muestra más de un código, lee también el de la lista.`;
}

function pintarAjustes() {
  const tema = window.catedraTema.leer();
  for (const radio of document.querySelectorAll('input[name="tema"]')) radio.checked = radio.value === tema;
  $('ajuste-sonido').checked = almacen.sonido;
  $('ajuste-fotos').checked = almacen.fotos;
  $('copia-estado').textContent = '';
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
  const antes = Object.entries(almacen.evaluaciones).flatMap(([ev, e]) => e.registros.map((r) => [ev, r.id]));
  quitarGrupo(almacen, k);
  for (const [ev, id] of antes) if (!almacen.evaluaciones[ev].registros.some((r) => r.id === id)) borrarFotos(`${ev}|${id}|`);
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
  if (almacen.sonido) prepararSonido();
  actual = null;
  recien = null;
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
    : 'En la computadora abre Exportar → Respuestas → Conectar el teléfono y apunta al código de la pantalla.');
  ir('escanear');
}

/** Guarda lo que trae un código. Devuelve {k: la evaluación a la que fue, nuevos: listas recibidas}, {cancelado: true}
 *  si no se quiso reemplazar lo que ya estaba, o null si no se pudo leer. El código puede venir de cualquiera (un
 *  enlace enviado por otra persona): cambiar la clave o una lista guardada se pregunta. */
async function recibir(partes, destino) {
  let datos = null, trozo = null;
  const listas = [];
  try {
    for (let p of partes) {
      if (p[0] === 'p') {                                  // un trozo: se junta con los que ya llegaron
        const suma = sumarParte(leerPartes(), p);
        if (!suma) return null;
        try { localStorage.setItem(PARTES, JSON.stringify(suma.guardadas)); } catch { return null; }
        if (!suma.texto) {
          if (suma.faltan.length) trozo = suma; else return null;
          continue;
        }
        p = suma.texto;
      }
      if (p[0] === 'd') datos = await decodificar(p.slice(2));
      else listas.push(await decodificarGrupo(p.slice(2)));
    }
  } catch { return null; }
  if (trozo && !listas.length) return { trozo };
  almacen = leer();
  const conocida = datos && Object.keys(almacen.evaluaciones).find((x) => mismaImpresion(almacen.evaluaciones[x].datos, datos));
  const anterior = conocida && almacen.evaluaciones[conocida];
  if (anterior && loQueCalifica(anterior.datos) !== loQueCalifica(datos)) {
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
    k = conocida || llaveDe(datos);
    const previo = almacen.evaluaciones[k];
    almacen.evaluaciones[k] = { datos, registros: previo?.registros || [], grupos: previo?.grupos || [], siguiente: previo?.siguiente || 1, guardada: Date.now(),
      sobre: previo?.sobre || 100, columna: previo?.columna || '', ajustes: previo?.ajustes || {} };
  }
  const e = almacen.evaluaciones[k];
  const todas = [...new Set([...listasSueltas, ...nuevos])];
  if (e) e.grupos = [...new Set([...e.grupos, ...todas])];
  listasSueltas = e ? [] : todas;
  guardar();
  return { k: e ? k : null, nuevos, conEvaluacion: !!datos };
}

function leerPartes() {
  try { return JSON.parse(localStorage.getItem(PARTES)) || {}; } catch { return {}; }
}

const avisoDeTrozo = (t) => `Parte ${t.parte} de ${t.de} recibida. Falta ${t.faltan.length === 1 ? 'la parte' : 'las partes'} ${t.faltan.join(' y ')}: en la computadora toca «Siguiente» y apunta.`;

/** Un código leído con la cámara, de una foto o pegado. true si ya no hace falta seguir leyendo. */
async function abrirCodigo(texto, decir) {
  const partes = partesDeCodigo(texto);
  if (!partes) { decir('Ese código no es de Cátedra. Usa el que sale al conectar el teléfono (Exportar → Respuestas).', 'mal'); return false; }
  const r = await recibir(partes, paraEvaluacion);
  if (!r) { decir('No se pudo leer ese código. Vuelve a generarlo en Cátedra.', 'mal'); return false; }
  if (r.cancelado) { decir('No se cambió nada: sigue lo que ya tenías.', 'mal'); return false; }
  if (r.trozo) { decir(avisoDeTrozo(r.trozo), 'bien'); return false; }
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
  lista: () => pintarLista(), preguntas: () => preguntas.pintar(), descargar: () => pintarDescarga(), ajustes: pintarAjustes };
const preguntas = iniciarPreguntas({ crear, boton, evaluacion, alCambiar: () => guardar() });
let resultadoDeLote = '';

// ── Cámara ────────────────────────────────────────────────────────────────────
let flujo = null, temporizador = 0, trabajo = null, previa = null, estables = 0, congelado = null;
let abriendo = false, turnoCamara = 0, avisoHasta = 0;
let leyendo = false, tanda = 0, enLote = false;
let recien = null, vacios = 0;    // la última hoja guardada: mientras siga delante de la cámara no se vuelve a leer
const lector = crearLector();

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
  if (!navigator.mediaDevices?.getUserMedia) return estado('Este navegador no deja usar la cámara: usa «Fotos o PDF».');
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
    prepararLinterna($('linterna'), flujo);
    mantenerDespierta(true);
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
      ? 'No diste permiso para usar la cámara. Actívalo en los ajustes del navegador o usa «Fotos o PDF».'
      : 'No se pudo abrir la cámara. Puedes usar «Fotos o PDF».');
  } finally {
    $('video').classList.remove('asentando');
    abriendo = false;
    // pidieron volver a la cámara mientras esta apertura se descartaba
    if (!flujo && turno !== turnoCamara && !$('vista-camara').hidden && !document.hidden) iniciarCamara();
  }
}

function detenerCamara() {
  turnoCamara++;
  tanda++;
  prepararLinterna($('linterna'), null);
  mantenerDespierta(false);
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

/** La imagen reducida. Una foto subida usa su propio lienzo: el de la cámara se pisa en el siguiente cuadro. */
function cuadro(fuente, ancho, alto, lienzo = (trabajo ||= document.createElement('canvas'))) {
  const escala = Math.min(1, MAX_LADO / Math.max(ancho, alto));
  const w = Math.round(ancho * escala), h = Math.round(alto * escala);
  if (lienzo.width !== w || lienzo.height !== h) { lienzo.width = w; lienzo.height = h; }
  const ctx = lienzo.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(fuente, 0, 0, w, h);
  return { ctx, w, h };
}

async function bucle() {
  clearTimeout(temporizador);
  if (!flujo || congelado || leyendo || enLote) return;
  const v = $('video');
  if (v.videoWidth) {
    const mia = tanda;
    const { ctx, w, h } = cuadro(v, v.videoWidth, v.videoHeight);
    leyendo = true;
    const r = await lector(desdeRGBA(ctx.getImageData(0, 0, w, h).data, w, h), evaluacion().datos);
    leyendo = false;
    if (mia === tanda && flujo && !congelado && atender(r, ctx, w, h)) return;
  }
  if (flujo && !congelado) temporizador = setTimeout(bucle, PERIODO_MS);
}

/** Lo que se hace con la lectura de un cuadro. true si la hoja quedó congelada. */
function atender(r, ctx, w, h) {
  const sinEspera = Date.now() >= avisoHasta;                  // un aviso recién dado se deja leer
  if (!r.ok) {
    estables = 0; previa = null;
    if (recien && ++vacios >= 2) recien = null;                // la guardada ya no está delante
    $('escena').classList.remove('leyendo');
    if (sinEspera) estado(MOTIVOS[r.motivo] || MOTIVOS.marcas);
    return false;
  }
  vacios = 0;
  if (recien) {
    if (mismaHoja(recien, huellaDeLectura(r))) {
      $('escena').classList.remove('leyendo');
      if (sinEspera) estado('Esta hoja ya quedó guardada. Apunta a la siguiente.', true);
      return false;
    }
    recien = null;
  }
  $('escena').classList.add('leyendo');
  const firma = `${r.version}/${r.hoja}/${r.filas.map((f) => f.marcadas.join('')).join('|')}`;
  estables = firma === previa ? estables + 1 : 1;
  previa = firma;
  estado(`Hoja ${r.hoja + 1} de ${r.hojas}: leyendo… mantén firme el teléfono.`, true);
  if (estables < ESTABLE) return false;
  congelar(r, ctx, w, h);
  return true;
}

/** Lo anulado o lo que se aceptó de más cambia los puntos de lo leído. */
function conAjustes(r) {
  const { ajustes } = evaluacion();
  r.filas = r.filas.map((f) => ({ ...f, puntos: valorDeFila(f, f.marcadas, ajustes[f.q]) }));
  return r;
}

const MOTIVOS = {
  marcas: 'Encuadra la hoja completa: que se vean todas las marcas negras (esquinas y costados), con buena luz y la hoja plana.',
  codigo: 'Veo la hoja pero no leo su código: destapa las cuatro esquinas, acércate un poco y evita las sombras.',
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
  foto.getContext('2d').drawImage(ctx.canvas, 0, 0);
  congelado = { r: conAjustes(r), w, h, base: foto.getContext('2d').getImageData(0, 0, w, h), foto: almacen.fotos ? miniatura(ctx.canvas) : null };
  $('video').hidden = true; foto.hidden = false; $('guia').hidden = true;
  $('acciones-vivo').hidden = true; $('resultado').hidden = false;
  if (navigator.userActivation?.hasBeenActive) navigator.vibrate?.(40);      // sin un toque previo el navegador lo bloquea
  if (almacen.sonido) pitido();
  const { quien, aviso } = identificar(r);
  actual = { reg: borradorDe(quien, r), aviso };
  pintarResultado();
  if (!notaActual(actual.reg).faltanPaginas.length) abrirNota(actual.reg, true);
}

/** La foto pequeña que se guarda si el docente la pide. */
function miniatura(lienzo) {
  const escala = Math.min(1, 1000 / Math.max(lienzo.width, lienzo.height));
  const chico = document.createElement('canvas');
  chico.width = Math.round(lienzo.width * escala); chico.height = Math.round(lienzo.height * escala);
  chico.getContext('2d').drawImage(lienzo, 0, 0, chico.width, chico.height);
  return new Promise((listo) => chico.toBlob(listo, 'image/jpeg', 0.6));
}

/** La foto de la hoja que se está viendo pasa al registro que se acaba de guardar. */
function archivarFoto(id) {
  if (!congelado?.foto) return;
  const hoja = congelado.r.hoja, deQuien = clave;
  congelado.foto.then((blob) => blob && guardarFoto(deQuien, id, hoja, blob));
}

/** De quién es la hoja: por la cédula de la primera, por las 4 últimas cifras de las siguientes. */
function identificar(r) {
  const lista = estudiantes();
  const id = identificacion();
  const aMedias = evaluacion().registros.filter((x) => x.estado === 'curso' && x.version === r.version && !x.paginas[r.hoja]);
  const c = r.cedula;
  if (c?.completa) {
    const leida = claveDeLectura(c);
    if (c.vacia) return { quien: null, aviso: `${id.El} está en blanco: elige quién es.` };
    const m = buscarEstudiante(lista, leida);
    if (m.tipo === 'exacta') return { quien: m.estudiante, aviso: c.dudosa ? `${id.El} se leyó con dudas: confirma que es.` : '' };
    if (m.tipo === 'cercana') return { quien: m.estudiante, aviso: `En la hoja se lee ${formatoCedula(leida)}: confirma que es.` };
    if (leida && !leida.includes('?')) {
      return { quien: { cedula: leida }, aviso: lista.length ? `${id.este} no está en la lista.` : c.dudosa ? `Revisa ${id.el}: se leyó con dudas.` : '' };
    }
    return { quien: null, aviso: `No se pudo leer ${id.el}: elige quién es.` };
  }
  if (c && !c.vacia) {
    let candidatos = aMedias.filter((x) => terminaEn(x.cedula, c.ultimas));
    if (!candidatos.length) candidatos = lista.filter((x) => terminaEn(x.cedula, c.ultimas));
    if (candidatos.length === 1) return { quien: candidatos[0], aviso: c.dudosa ? 'Las 4 cifras se leyeron con dudas: confirma que es.' : '' };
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
  let base = previo && previo.version === r.version
    ? { ...previo, nombre: quien.nombre || previo.nombre, correo: quien.correo || previo.correo, grupo: quien.grupo || previo.grupo }
    : { ...nuevoRegistro(previo?.id || idNuevo(), r.version, quien || previo || {}) };
  // Una hoja siguiente que se leyó antes que la primera quedó sin nombre: al saber quién es, se junta.
  if (quien?.cedula) {
    const sueltas = e.registros.filter((x) => x.id !== base.id && !x.cedula && x.estado === 'curso' && x.version === r.version
      && !x.paginas[r.hoja] && x.ultimas && terminaEn(quien.cedula, x.ultimas));
    if (sueltas.length === 1) {
      base = { ...base, paginas: { ...sueltas[0].paginas, ...base.paginas }, manual: { ...sueltas[0].manual, ...base.manual }, sustituye: [sueltas[0].id] };
    }
  }
  if (!base.cedula && r.cedula?.ultimas) base.ultimas = r.cedula.ultimas;
  return ponerPagina(base, r);
}

/** Vuelve a la cámara en vivo (después de guardar una hoja o de «Volver a leer»). */
function reanudar() {
  descongelar();
  iniciarCamara();
}

function descongelar() {
  congelado = null;
  tanda++;
  estables = 0; previa = null; avisoHasta = 0; vacios = 0;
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
    const ajuste = evaluacion().ajustes[f.q];
    for (let j = 0; j < f.letras.length; j++) {
      const letra = f.letras[j], marcada = f.marcadas.includes(letra);
      const esCorrecta = ajuste?.anulada ? marcada : (ajuste?.valen || f.correctas).includes(letra);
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
  const faltan = notaActual(actual.reg).faltanPaginas;
  $('quien-nombre').textContent = nombreDe(actual.reg);
  $('quien-detalle').textContent = [r.hojas > 1 ? `Hoja ${r.hoja + 1} de ${r.hojas}` : '', actual.reg.nombre && actual.reg.cedula ? escrita(actual.reg.cedula) : '',
    evaluacion().datos.ver.length > 1 ? `Versión ${ver.e}` : ''].filter(Boolean).join(' · ');
  $('quien-aviso').textContent = actual.aviso;
  $('quien-aviso').hidden = !actual.aviso;
  const dudosas = t.dudosas ? `${plural(t.dudosas, 'respuesta', 'respuestas')} para revisar (en amarillo)` : '';
  $('detalle').textContent = [dudosas, sinMarcarEn(r.filas.filter((f) => !f.marcadas.length).map((f) => f.etiqueta))].filter(Boolean).join(' · ');
  $('siguiente').textContent = faltan.length ? 'Siguiente hoja' : 'Ver calificación';
  estado(t.dudosas ? 'Revisa las respuestas en amarillo.' : faltan.length ? `${faltan.length === 1 ? 'Falta' : 'Faltan'} ${plural(faltan.length, 'hoja', 'hojas')} de este estudiante.` : 'Listo.', !t.dudosas);
}

const sinMarcarEn = (numeros) => (!numeros.length ? ''
  : `Sin marcar: ${numeros.slice(0, 8).join(', ')}${numeros.length > 8 ? ` y ${numeros.length - 8} más` : ''}`);

// ── Corregir las respuestas leídas ───────────────────────────────────────────
const abrirRespuestas = iniciarRespuestas({ crear, boton });

/** El cuadro congelado, con las respuestas que el docente puso en el registro. */
function alDia(reg) {
  const { r } = congelado;
  const pagina = reg.paginas[r.hoja];
  const marcas = new Map(pagina.marcas);
  r.filas = r.filas.map((f) => {
    const letras = marcas.get(f.fila) ?? '';
    const dudosa = !!pagina.dudas?.includes(f.fila);
    if (letras === f.marcadas.join('')) return { ...f, dudosa };
    return { ...f, marcadas: [...letras], dudosa, manual: true };
  });
  conAjustes(r);
}

/** Las respuestas de la hoja que se está escaneando (`fila` = {hoja, i} para llegar a una). */
function respuestasDelCuadro(fila = null) {
  abrirRespuestas(actual.reg, { version: versionDe(actual.reg), ajustes: evaluacion().ajustes, fila, alCambiar: (reg) => {
    actual.reg = reg;
    alDia(reg);
    pintarResultado();
  } });
}

// Tocar la foto abre las respuestas en la fila más cercana: en la pantalla las burbujas son muy chicas para el dedo.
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
      if (d < c.radio * 4 && (!mejor || d < mejor.d)) mejor = { d, f };
    }
  }
  respuestasDelCuadro(mejor ? { hoja: congelado.r.hoja, i: mejor.f.fila } : null);
});
$('ver-respuestas').addEventListener('click', () => respuestasDelCuadro());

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
  const n = notaActual(reg);
  const id = identificacion();
  $('nota-titulo').textContent = reg.nombre || 'Sin nombre';
  $('nota-cedula').textContent = reg.cedula ? `${id.Nombre} ${escrita(reg.cedula)}` : `Sin ${id.nombre}`;
  $('nota-puntos').textContent = formato(n.puntos);
  $('nota-de').textContent = formato(n.de);
  $('nota-desglose').textContent = [escritasDe(ver).length ? `Burbujas ${formato(n.burbujas)} · a mano ${formato(n.mano)}` : '',
    evaluacion().datos.ver.length > 1 ? `Versión ${ver.e}` : ''].filter(Boolean).join(' · ');
  const avisos = [];
  if (escaneando && actual?.aviso) avisos.push(actual.aviso);
  // al escanear, también la propia; desde la lista, solo la de OTRO registro con esa cédula
  const previo = evaluacion().registros.find((x) => x.estado === 'aprobado'
    && ((escaneando && x.id === reg.id) || (reg.cedula && x.id !== reg.id && x.cedula === reg.cedula)));
  if (previo) avisos.push(`Ya tenía ${formato(notaActual(previo).puntos)} aprobada: al guardar, se reemplaza.`);
  if (n.faltanPaginas.length) avisos.push(`Falta escanear ${n.faltanPaginas.map((p) => `la hoja ${p + 1}`).join(' y ')}.`);
  if (n.dudosas) avisos.push(`${plural(n.dudosas, 'respuesta dudosa', 'respuestas dudosas')}: míralas en «Respuestas».`);
  if (n.sinMarcar.length) avisos.push(`${sinMarcarEn(n.sinMarcar)}.`);
  if (n.faltanMano.length) avisos.push(`Falta anotar ${plural(n.faltanMano.length, 'puntaje', 'puntajes')} a mano.`);
  $('nota-avisos').replaceChildren(...avisos.map((a) => crear('li', '', a)));
  // Mientras falte algo, lo principal es seguir después (al escanear); «Aprobar» lleva a lo que falta.
  const falta = !!(n.faltanMano.length || n.faltanPaginas.length);
  $('nota-aprobar').classList.toggle('boton-principal', !falta);
  $('nota-pendiente').classList.toggle('boton-principal', falta && escaneando);
  $('nota-repetir').hidden = !escaneando;
  $('nota-borrar').hidden = escaneando;
  $('nota-pendiente').textContent = n.faltanPaginas.length && escaneando ? 'Seguir después' : 'Dejar pendiente';
  if (todo) { pintarEscritas(ver); pintarFotos(reg); }
}

let urlsDeFotos = [];
async function pintarFotos(reg) {
  for (const u of urlsDeFotos) URL.revokeObjectURL(u);
  urlsDeFotos = [];
  $('nota-fotos').hidden = true;
  $('nota-fotos').open = false;
  const fotos = await leerFotos(clave, reg.id);
  if (enVentana?.reg.id !== reg.id || !fotos.length) return;
  $('nota-fotos-lista').replaceChildren(...fotos.sort((a, b) => a.hoja - b.hoja).map((f) => {
    const url = URL.createObjectURL(f.blob);
    urlsDeFotos.push(url);
    return Object.assign(crear('img'), { src: url, alt: `Hoja ${f.hoja + 1} de ${nombreDe(reg)}`, loading: 'lazy' });
  }));
  $('nota-fotos').hidden = false;
}

$('nota-respuestas').addEventListener('click', () => {
  const { escaneando } = enVentana;
  abrirRespuestas(enVentana.reg, { version: versionDe(enVentana.reg), ajustes: evaluacion().ajustes, alCambiar: (reg) => {
    enVentana.reg = { ...reg, manual: enVentana.reg.manual };
    if (escaneando) {
      actual.reg = enVentana.reg;
      alDia(actual.reg);
      pintarResultado();
    } else {                                      // de una ya guardada, el cambio queda de una vez
      const guardado = evaluacion().registros.find((x) => x.id === reg.id);
      if (guardado) { guardado.paginas = reg.paginas; guardado.hora = Date.now(); guardar(); pintarLista(); }
    }
    pintarNota(false);
  } });
});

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
  const falta = notaActual(reg).faltanPaginas.length;
  const limpio = estadoNuevo === 'aprobado' ? { ...reg, revisar: false } : reg;
  const guardado = guardarRegistro(limpio, falta && estadoNuevo === 'pendiente' && escaneando ? 'curso' : estadoNuevo);
  const quien = nombreDe(reg);
  cerrarNota();
  if (escaneando) {
    archivarFoto(reg.id);
    recien = huellaDeLectura(congelado.r);
    actual = null;
    reanudar();
    if (!guardado) avisar(`La nota de ${quien} no quedó guardada en el teléfono. Descarga una copia antes de seguir.`);
    else avisar(estadoNuevo === 'aprobado' ? `Guardada la nota de ${quien}. Apunta a la siguiente.` : `${quien} quedó pendiente. Apunta a la siguiente.`, true);
  } else pintarLista();
}

$('nota-aprobar').addEventListener('click', () => {
  const n = notaActual(enVentana.reg);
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
  borrarFotos(`${clave}|${reg.id}|`);
  guardar(); actualizarContador(); cerrarNota(); pintarLista();
});
$('nota-cerrar').addEventListener('click', cerrarNota);
$('nota').addEventListener('close', () => { if (!$('nota').open) enVentana = null; });

// ── Elegir a mano quién es ────────────────────────────────────────────────────
let alElegir = null;

function elegirEstudiante(hecho) {
  alElegir = hecho;
  $('buscar').value = '';
  $('buscar-ayuda').textContent = `Busca por nombre o ${identificacion().nombre}, o escribe ${identificacion().el}`;
  pintarEleccion();
  $('elegir').showModal();
}

function pintarEleccion() {
  const texto = $('buscar').value.trim();
  const llano = (s) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();
  const buscado = llano(texto).split(/\s+/).filter(Boolean);
  const conNota = new Set(evaluacion().registros.filter((r) => r.estado === 'aprobado').map((r) => r.cedula));
  const hallados = estudiantes().filter((e) => {
    const donde = `${llano(e.nombre)} ${(e.escrito || formatoCedula(e.cedula)).toLowerCase()}`;
    return buscado.every((p) => donde.includes(p));
  }).sort((a, b) => conNota.has(a.cedula) - conNota.has(b.cedula)).slice(0, 60);
  const items = hallados.map((e) => boton('', 'opcion', () => elegido(e)));
  items.forEach((b, i) => b.append(crear('strong', '', hallados[i].nombre),
    crear('span', 'ayuda', `${hallados[i].escrito || formatoCedula(hallados[i].cedula)}${conNota.has(hallados[i].cedula) ? ' · ya tiene nota' : ''}`)));
  const tecleada = porNumero(evaluacion().datos) ? claveDeNumero(texto) : claveDeTexto(texto);
  if (tecleada && !hallados.some((e) => e.cedula === tecleada)) items.push(boton(`Usar ${identificacion().el} ${formatoCedula(tecleada)}`, 'opcion', () => elegido({ cedula: tecleada })));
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
    const juntar = otro && otro.version === reg.version;
    const base = juntar ? { ...otro, paginas: { ...otro.paginas, ...reg.paginas }, manual: { ...otro.manual, ...reg.manual } } : { ...reg };
    const nuevo = { ...base, cedula: quien.cedula || '', nombre: quien.nombre || '', correo: quien.correo || '', grupo: quien.grupo || '', revisar: false };
    // el registro que se había abierto queda dentro del otro: no debe seguir como una hoja «Sin nombre» aparte
    if (juntar) nuevo.sustituye = [...new Set([...(reg.sustituye || []), reg.id])];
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
  const faltan = notaActual(actual.reg).faltanPaginas;
  if (!faltan.length) return abrirNota(actual.reg, true);
  const guardado = guardarRegistro(actual.reg, 'curso');
  archivarFoto(actual.reg.id);
  recien = huellaDeLectura(congelado.r);
  const quien = nombreDe(actual.reg);
  actual = null;
  reanudar();
  if (!guardado) avisar(`La hoja de ${quien} no quedó guardada en el teléfono. Descarga una copia antes de seguir.`);
  else avisar(`${faltan.length === 1 ? 'Falta' : 'Faltan'} ${plural(faltan.length, 'hoja', 'hojas')} de ${quien}: apunta a la siguiente.`, true);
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
  $('lote-resultado').textContent = resultadoDeLote;
  $('lote-resultado').hidden = !resultadoDeLote;
  $('lista-resumen').textContent = [plural(calificadas.length, 'con nota', 'con nota'),
    registros.length - calificadas.length ? `${registros.length - calificadas.length} por terminar` : '', lista.length ? `faltan ${faltan.length}` : ''].filter(Boolean).join(' · ');
  $('lista-vacia').hidden = !!registros.length;
  $('lista-hojas').replaceChildren(...registros.map((r) => {
    const n = notaActual(r);
    const nota = [r.nombre && r.cedula ? escrita(r.cedula) : '', ETIQUETA_ESTADO[r.estado], e.datos.ver.length > 1 ? `versión ${versionDe(r).e}` : '',
      n.dudosas ? plural(n.dudosas, 'dudosa', 'dudosas') : ''].filter(Boolean).join(' · ');
    const b = boton('', `fila ${r.estado === 'aprobado' ? '' : 'sin-terminar'}`, () => abrirNota(r, false));
    b.append(crear('span', '', '', [crear('span', 'nombre', nombreDe(r)), crear('span', 'nota', nota || 'aprobada')]), crear('span', 'cifra', `${formato(n.puntos)} / ${formato(n.de)}`));
    return crear('li', '', '', [b]);
  }));
  $('faltan').hidden = !faltan.length;
  $('faltan-titulo').textContent = `Faltan ${faltan.length} por escanear`;
  $('faltan-lista').replaceChildren(...faltan.map((x) => crear('li', '', `${x.nombre} · ${x.escrito || formatoCedula(x.cedula)}`)));
  const listas = sinDudas();
  $('aprobar-todas').hidden = !listas.length;
  $('aprobar-todas').textContent = listas.length === 1 ? 'Aprobar la que no tiene dudas' : `Aprobar las ${listas.length} sin dudas`;
  $('sin-lista').textContent = `Sin lista de estudiantes, las hojas se guardan por ${identificacion().nombre}. Para ver los nombres, en Cátedra marca el grupo al conectar el teléfono y lee el código.`;
  const claves = Object.keys(almacen.grupos);
  $('sin-lista').hidden = !!claves.length;
}

/** Las pendientes que no tienen nada que mirar: identificadas, completas y sin respuestas dudosas. */
function sinDudas() {
  const enLista = new Set(estudiantes().map((x) => x.cedula));
  return evaluacion().registros.filter((r) => {
    if (r.estado !== 'pendiente' || r.revisar || !r.cedula || (enLista.size && !enLista.has(r.cedula))) return false;
    const n = notaActual(r);
    return !n.dudosas && !n.faltanPaginas.length && !n.faltanMano.length;
  });
}

$('aprobar-todas').addEventListener('click', () => {
  const listas = sinDudas();
  if (!confirm(`¿Aprobar ${plural(listas.length, 'nota', 'notas')} sin dudas?`)) return;
  for (const r of listas) r.estado = 'aprobado';
  guardar();
  pintarLista();
});

async function copiarTabla() {
  const filas = [[identificacion().Nombre, 'Nombre', 'Burbujas', 'A mano', 'Total', 'De', 'Estado'], ...ordenados().map((r) => {
    const n = notaActual(r);
    return [r.cedula ? escrita(r.cedula) : '', r.nombre, n.burbujas, n.mano, n.puntos, n.de, ETIQUETA_ESTADO[r.estado] || 'aprobada'];
  })];
  // una hoja de cálculo tomaría por fórmula lo que empiece por = + - @
  const celda = (x) => (typeof x === 'string' ? x.replace(/[\t\r\n]/g, ' ').replace(/^(?=\s*[=+\-@])/, "'") : String(x));
  const texto = filas.map((f) => f.map(celda).join('\t')).join('\n');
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
    grupo, sobre: escala() || e.sobre || 100, formato: escrita,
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
$('ir-descargar').addEventListener('click', () => irAParte('descargar'));

// ── Fotos o un PDF del escáner, en vez de la cámara en vivo ──────────────────
/** Las imágenes de lo elegido: cada foto, y cada página de un PDF. */
async function imagenesDe(archivos) {
  const imagenes = [], sinPaginas = [];
  let total = 0;
  for (const a of archivos) {
    if (a.type !== 'application/pdf' && !/\.pdf$/i.test(a.name)) { imagenes.push(a); total++; continue; }
    const { paginas, hay } = jpegsDePdf(await a.arrayBuffer());
    if (!hay) sinPaginas.push(a.name);
    total += hay;
    imagenes.push(...paginas.map((bytes) => new Blob([bytes], { type: 'image/jpeg' })));
  }
  return { imagenes: imagenes.slice(0, MAX_PAGINAS), sinPaginas, total };
}

async function leerImagen(blob) {
  const bmp = await createImageBitmap(blob);
  const { ctx, w, h } = cuadro(bmp, bmp.width, bmp.height, document.createElement('canvas'));
  bmp.close?.();
  const r = await lector(desdeRGBA(ctx.getImageData(0, 0, w, h).data, w, h), evaluacion().datos);
  return { r, ctx, w, h };
}

const AYUDA_PDF = 'no trae sus páginas como fotos (JPEG). Escanéalo en color o en grises, o usa fotos.';

$('archivo').addEventListener('change', async (ev) => {
  const elegidos = [...(ev.target.files || [])];
  ev.target.value = '';
  if (!elegidos.length || !evaluacion() || enLote) return;
  // mientras se leen, la cámara espera: si no, podría dejar congelado un cuadro suyo en medio
  enLote = true;
  tanda++;
  clearTimeout(temporizador);
  $('archivo').disabled = true;
  try {
    await leerElegidos(elegidos, clave);
  } finally {
    enLote = false;
    $('archivo').disabled = false;
    if (vista === 'camara' && !congelado) bucle();
  }
});

async function leerElegidos(elegidos, donde) {
  let imagenes, sinPaginas, total;
  try { ({ imagenes, sinPaginas, total } = await imagenesDe(elegidos)); } catch { return avisar('No se pudo leer ese archivo.'); }
  if (!imagenes.length) return avisar(sinPaginas.length ? `«${sinPaginas[0]}» ${AYUDA_PDF}` : 'No hay imágenes que leer.');
  if (imagenes.length > 1 || sinPaginas.length) return leerLote(imagenes, sinPaginas, donde, total);
  try {
    const { r, ctx, w, h } = await leerImagen(imagenes[0]);
    if (clave !== donde || vista !== 'camara') return;
    if (!r.ok) return avisar(MOTIVOS[r.motivo] || MOTIVOS.marcas);
    recien = null;
    congelar(r, ctx, w, h);
  } catch { avisar('No se pudo leer esa foto.'); }
}

/** Muchas hojas de una vez: cada una queda pendiente, para que el docente las apruebe. */
async function leerLote(imagenes, sinPaginas, donde, total) {
  let leidas = 0;
  const fallos = [];
  for (let i = 0; i < imagenes.length && clave === donde && vista === 'camara'; i++) {
    avisar(`Leyendo ${i + 1} de ${imagenes.length}… no salgas de esta pantalla.`, true);
    try {
      const { r, ctx } = await leerImagen(imagenes[i]);
      if (clave !== donde) break;
      if (!r.ok) { if (r.motivo !== 'sinburbujas') fallos.push(i + 1); continue; }
      conAjustes(r);
      const { quien, aviso } = identificar(r);
      const antes = quien?.cedula ? evaluacion().registros.find((x) => x.cedula === quien.cedula) : null;
      const reg = borradorDe(quien, r);
      const igual = antes?.estado === 'aprobado' && JSON.stringify(antes.paginas[r.hoja]?.marcas) === JSON.stringify(reg.paginas[r.hoja].marcas);
      reg.revisar = !igual && (reg.revisar || !!aviso);
      guardarRegistro(reg, notaActual(reg).faltanPaginas.length ? 'curso' : igual ? 'aprobado' : 'pendiente');
      if (almacen.fotos) {
        const blob = await miniatura(ctx.canvas);
        if (blob) await guardarFoto(donde, reg.id, r.hoja, blob);
      }
      leidas++;
    } catch { fallos.push(i + 1); }
  }
  if (clave !== donde || vista !== 'camara') return;
  resultadoDeLote = [`Leídas ${leidas} de ${plural(imagenes.length, 'hoja', 'hojas')}.`,
    total > imagenes.length ? `Solo se miraron las primeras ${imagenes.length} de ${total} páginas: sube el resto en otro archivo.` : '',
    fallos.length ? `Sin leer: ${fallos.length === 1 ? 'la imagen' : 'las imágenes'} ${fallos.slice(0, 10).join(', ')}${fallos.length > 10 ? '…' : ''}. Vuelve a tomarlas.` : '',
    sinPaginas.length ? `«${sinPaginas[0]}» ${AYUDA_PDF}` : ''].filter(Boolean).join(' ');
  estado('');
  avisoHasta = 0;
  ir('lista');
}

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
for (const b of $('partes').children) b.addEventListener('click', () => irAParte(b.dataset.parte));
$('eval-leer-lista').addEventListener('click', () => pedirCodigo(clave));
$('eval-lista').addEventListener('click', () => pedirCodigo(clave));
$('ir-lista').addEventListener('click', () => ir('lista'));
$('ajuste-sonido').addEventListener('change', () => { almacen.sonido = $('ajuste-sonido').checked; guardar(); });
$('ajuste-fotos').addEventListener('change', () => {
  almacen.fotos = $('ajuste-fotos').checked;
  guardar();
  if (!almacen.fotos && confirm('¿Borrar también las fotos que ya estaban guardadas en este teléfono?')) borrarTodasLasFotos();
});
const hoy = () => new Date().toLocaleDateString('sv');                    // 2026-12-31
const guardarCopia = () => guardarArchivo({ nombre: `catedra-copia-${hoy()}.json`, mime: 'application/json', bytes: JSON.stringify(copiaDe(almacen)) });
$('sin-guardar-copia').addEventListener('click', guardarCopia);
$('danado-descargar').addEventListener('click', () => {
  guardarArchivo({ nombre: `catedra-notas-danadas-${hoy()}.txt`, mime: 'text/plain', bytes: danados(deposito).map(([, t]) => t).join('\n\n') });
});
$('danado-borrar').addEventListener('click', () => {
  if (!confirm('¿Borrar de este teléfono las notas que no se pudieron leer? Descárgalas antes si las necesitas.')) return;
  for (const [k] of danados(deposito)) deposito.removeItem(k);
  $('inicio-danado').hidden = true;
});
$('inicio-danado').hidden = !danados(deposito).length;
$('copia-guardar').addEventListener('click', () => {
  guardarCopia();
  $('copia-estado').textContent = 'Copia guardada. Ponla en un lugar seguro: lleva nombres y notas.';
});
$('copia-archivo').addEventListener('change', async (ev) => {
  const archivo = ev.target.files?.[0];
  ev.target.value = '';
  if (!archivo) return;
  try {
    if (archivo.size > 20e6) throw new Error('demasiado grande');
    const copia = JSON.parse(await archivo.text());
    if (!confirm('¿Sumar a este teléfono las evaluaciones y notas de la copia? Acepta solo si la guardaste tú.')) return;
    const { evaluaciones: n, notas } = restaurar(almacen, copia);
    guardar();
    pintarAjustes();
    $('copia-estado').textContent = `Se sumaron ${plural(n, 'evaluación', 'evaluaciones')} y ${plural(notas, 'nota', 'notas')}.`;
  } catch { $('copia-estado').textContent = 'Ese archivo no es una copia de Cátedra.'; }
});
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
  for (const r of evaluacion().registros) borrarFotos(`${clave}|${r.id}|`);
  evaluacion().registros = [];
  guardar(); actualizarContador(); pintarLista();
});
$('olvidar').addEventListener('click', () => {
  if (!confirm('¿Quitar esta evaluación y sus notas de este teléfono? Para volver a calificar tendrás que escanear su código QR otra vez.')) return;
  borrarFotos(`${clave}|`);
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

function avisoEnInicio(texto) {
  const e = $('inicio-error');
  e.hidden = false;
  e.className = 'aviso aviso-dudoso';
  e.textContent = `${texto} Toca «Una evaluación nueva» para leer los demás.`;
}

// ── Arranque: ¿viene un código en la dirección (leído con la cámara del teléfono)? ──
function errorDeEnlace() {
  const e = $('inicio-error');
  e.hidden = false;
  e.className = 'aviso aviso-mal';
  e.textContent = typeof DecompressionStream === 'undefined'
    ? 'El navegador de este teléfono es muy antiguo para abrir el código. Actualiza el teléfono o usa otro.'
    : 'Ese código no se pudo leer. Vuelve a generarlo en Cátedra (Exportar → Respuestas → Conectar el teléfono).';
}

async function arrancar() {
  const conCodigo = /^#[dgp]=/.test(location.hash);
  const partes = conCodigo ? partesDeCodigo(location.hash) : null;
  history.replaceState({ vista: 'inicio', n: 0 }, '', location.pathname);      // las claves y la lista no se quedan en la barra de direcciones
  mostrar('inicio');
  if (!conCodigo) return;
  // Un código que solo trae listas, abierto desde la cámara del teléfono, es el segundo de la última evaluación.
  const r = partes && await recibir(partes, almacen.ultima);
  if (!r) return errorDeEnlace();
  if (r.trozo) return avisoEnInicio(avisoDeTrozo(r.trozo));
  if (r.cancelado || !r.k) return;
  abrirEvaluacion(r.k);
}

// Un segundo código puede abrirse en esta misma pestaña: solo cambia lo que va tras el «#» y la página no se recarga.
window.addEventListener('hashchange', () => { if (/^#[dgp]=/.test(location.hash)) { cerrarVentanas(); arrancar(); } });
if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
arrancar();
