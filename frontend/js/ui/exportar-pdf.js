/**
 * exportar-pdf.js — «Exportar examen»: la pantalla con los datos de la portada, el formato, las versiones del examen
 * y la vista previa, y la descarga del examen impreso con su clave: un PDF, un Word editable (2.8), un ZIP con los dos
 * o un ZIP con varias versiones. La vista previa es siempre la del PDF: el Word sale del mismo plan y dice lo mismo.
 *
 * Es un documento de apoyo: el PDF y el Word salen de las MISMAS preguntas que se enviaron para el Moodle XML
 * (estado.exportable) o de las de un examen del Historial, y no cambia nada de él. Lo escrito se recuerda
 * para el próximo examen (localStorage, solo en este equipo); los perfiles de encabezado, con nombre,
 * viven en el servidor local (/api/perfiles_pdf).
 */
import { iniciarCalendario, marcarFecha } from './calendario.js';
import { anchoReal } from './densidad.js';
import { apiFetch } from '../api.js';
import { saveFileToUser } from '../resultado.js';
import { estado } from '../estado.js';
import { llenarSelectMateria, materiaPorId, valorDeSelect } from '../materias.js';
import { datosDelDocente } from '../perfil.js';
import { detalleDeError, friendlyHttpError } from '../util.js';
import { confirmar } from './confirmar.js';
import { MENSAJE_LOGO_INVALIDO, logoArchivoValido, reducirLogo } from './logo-imagen.js';
import { abrirModal, cerrarModal } from './modales.js';
import { showToast } from './toast.js';
import { crearPuntosPdf } from './puntos-pdf.js';
import { crearPartesPdf } from './partes-pdf.js';
import { crearPestanas } from './pestanas.js';
import { crearImagenesPapel } from './imagenes-papel.js';
import { crearImprimir } from './imprimir.js';
import { crearVersiones } from './versiones.js';
import { abrirCorregir, iniciarCorregir } from './corregir.js';
import { crearPaginador } from './paginador.js';
import {
  ACTIVIDADES, ESTILOS_PREDEFINIDOS, FUENTES_NOMBRES, MATERIALES, PAPELES_NOMBRES, PIE_CAMPOS, RENGLONES_MAX, RENGLONES_MIN, aplicarEstilo,
  aplicarPerfil, avisosDelPdf, comoContestan, cuerpoPdf, datosDeEstilo, datosDePerfil, documentosDe, enteroEn, estiloPredefinido, fechaLegible,
  nombreDeDescarga, nombrePerfil, paraGuardar, resumenDeDescarga, resumenDePie, segunContestan, tamanoValido, textoDelBoton, valoresIniciales,
} from './exportar-pdf-logica.js';

const CLAVE_GUARDADO = 'conversor.exportar_pdf';
const $ = id => document.getElementById(id);
const modal = $('vista-pdf');
const form = $('pdf-form');
const errorEl = $('pdf-error');
const btnExportar = $('btn-pdf-exportar');
const CAMPOS_TEXTO = ['institucion', 'facultad', 'departamento', 'materia', 'docente', 'actividad', 'grupo', 'instrucciones'];
const LADOS = { logo_izquierdo: 'izq', logo_derecho: 'der' };
/** «¿Cómo contestan?» traducido a lo que se guarda y se envía: { contenido, hoja_corregible }. */
const respuestas = () => segunContestan(form.elements.como_contestan.value);

/** Lo que se exporta ahora: { filename, total_points, questions, answer_key }. */
let examen = null;
/** Los perfiles guardados: [{ nombre, datos }]. */
let perfiles = [];
/** Los estilos de papel guardados (3.17): [{ nombre, datos }]. */
let estilos = [];
/** Los logos elegidos (base64 sin «data:»); '' = sin logo. */
const logos = { logo_izquierdo: '', logo_derecho: '' };
/** La vista previa. Cada documento (preguntas, respuestas, clave) recuerda su página y cuántas tiene. */
const vista = { abierta: false, documento: 'examen', paginaDe: {}, totalDe: {}, url: null, ancho: 0, temporizador: null, controlador: null };
let paginador = null;
/** Las versiones del examen (2.5): su sección, sus pestañas y sus puntos viven en versiones.js. */
const versiones = crearVersiones({
  alCambiar: () => cambioEnFormulario(), enteros: () => form.elements.puntos_enteros.checked,
  ordenPartes: () => partesPdf.leer().orden_partes,
});
/** El orden de las partes y sus textos (3.1). */
const partesPdf = crearPartesPdf({ alCambiar: () => cambioEnFormulario(), alReordenar: () => versiones.repintar() });
/** El tamaño de cada imagen en el papel (3.2). */
const imagenesPapel = crearImagenesPapel({ alCambiar: () => {} });   // el formulario ya avisa del cambio
/** Las pestañas de las opciones (3.2). */
let pestanas = null;
/** La ventana «¿Qué quieres imprimir?» (3.2): un documento cada vez, normal o en modo folleto. */
const imprimir = crearImprimir({ vista: vistaDeImpresion, descargar: descargarDocumento });
/** Los puntos enteros del PDF de un examen sin versiones (2.7): su panel y su copia de los puntos. */
const puntosPdf = crearPuntosPdf({ alCambiar: () => cambioEnFormulario() });

// ── Lo recordado ────────────────────────────────────────────────────────
function leerGuardado() {
  try { return JSON.parse(localStorage.getItem(CLAVE_GUARDADO) || 'null'); } catch (_) { return null; }
}

function guardar(datos) {
  try { localStorage.setItem(CLAVE_GUARDADO, JSON.stringify(paraGuardar(datos))); } catch (_) { /* sin almacenamiento: se pregunta de nuevo la próxima vez */ }
}

// ── El formulario ───────────────────────────────────────────────────────
function llenarExamen(v) {
  ['materia', 'actividad', 'grupo'].forEach(k => { $(`pdf-${k}`).value = v[k]; });
  $('pdf-fecha').value = '';
  marcarFecha($('pdf-fecha'));
  form.elements.formato.value = v.formato;
  form.elements.antes_tiempo.value = '';         // el tiempo es de cada evaluación: no se recuerda
}

/** El diseño del papel (3.17): estilo, disposición, pie, hoja de respuestas y lo que se suma al papel. */
function llenarDiseno(v) {
  const f = form.elements;
  // «Solo el examen» y «Solo la clave» (de antes) ahora se eligen al descargar.
  f.como_contestan.value = comoContestan(v.contenido, v.hoja_corregible);
  f.estilo.value = v.estilo;
  f.densidad.value = v.densidad;
  f.columnas.value = String(v.columnas);
  f.opciones_en_linea.checked = v.opciones_en_linea;
  f.fondo_recuadros.value = v.fondo_recuadros;
  f.hoja_estilo.value = v.hoja_estilo;
  PIE_CAMPOS.forEach(({ id }) => { f[`pie_${id}`].checked = v.pie_campos.includes(id); });
  f.pie_numero.checked = v.pie_numero;
  f.pie_posicion.value = v.pie_posicion;
  f.antes_de_empezar.checked = v.antes_de_empezar;
  f.clave_comentada.checked = v.clave_comentada;
  f.identificacion.value = v.identificacion;
  f.cifras_numero.value = String(v.cifras_numero);
  MATERIALES.forEach(({ id }) => { f[`mat_${id}`].value = v.antes_materiales[id] || ''; });
  f.antes_extra.value = v.antes_extra.join('\n');
}

/** El encabezado y el formato (lo que guarda un perfil). */
function llenarPerfil(v) {
  ['institucion', 'facultad', 'departamento', 'docente', 'instrucciones'].forEach(k => { $(`pdf-${k}`).value = v[k]; });
  const f = form.elements;
  f.papel.value = v.papel;
  f.margenes.value = v.margenes;
  f.rotulo_docente.value = v.rotulo_docente;
  f.fuente_titulos.value = v.fuente_titulos;
  f.fuente_preguntas.value = v.fuente_preguntas;
  f.tam_titulos.value = v.tam_titulos;
  f.tam_preguntas.value = v.tam_preguntas;
  f.renglones_ensayo.value = v.renglones_ensayo;
  f.renglones_procedimiento.value = v.renglones_procedimiento;
  f.procedimiento_numerica.checked = v.procedimiento_numerica;
  f.procedimiento_corta.checked = v.procedimiento_corta;
  f.campos_estudiante.checked = v.campos_estudiante;
  f.cuadro_puntos.checked = v.cuadro_puntos;
  f.partes.checked = v.partes;
  f.mezclar.checked = v.mezclar;
  f.puntos_por_pregunta.checked = v.puntos_por_pregunta;
  f.puntos_enteros.checked = v.puntos_enteros;
  Object.keys(LADOS).forEach(k => mostrarLogo(k, v[k]));
  partesPdf.llenar(v.orden_partes, v.textos_partes, v.saltos_partes);
}

/** Los materiales marcados en «Antes de empezar»: { calculadora: 'si', … } sin los que no se dicen. */
function leerMateriales() {
  const out = {};
  MATERIALES.forEach(({ id }) => {
    const x = form.elements[`mat_${id}`].value;
    if (x === 'si' || x === 'no') out[id] = x;
  });
  return out;
}

/** Lo que hay escrito ahora en el diálogo (la fecha va ya con su nombre de mes). */
function leer() {
  const f = form.elements;
  const datos = { fecha: fechaLegible($('pdf-fecha').value) };
  CAMPOS_TEXTO.forEach(k => { datos[k] = $(`pdf-${k}`).value; });
  Object.assign(datos, {
    ...respuestas(), formato: f.formato.value, papel: f.papel.value, margenes: f.margenes.value, rotulo_docente: f.rotulo_docente.value,
    fuente_titulos: f.fuente_titulos.value, fuente_preguntas: f.fuente_preguntas.value,
    tam_titulos: f.tam_titulos.value, tam_preguntas: f.tam_preguntas.value,   // valoresIniciales() los valida (7–20 pt) al enviar
    renglones_ensayo: f.renglones_ensayo.value, campos_estudiante: f.campos_estudiante.checked, partes: f.partes.checked,
    mezclar: f.mezclar.checked, puntos_por_pregunta: f.puntos_por_pregunta.checked, puntos_enteros: f.puntos_enteros.checked,
    renglones_procedimiento: f.renglones_procedimiento.value, procedimiento_numerica: f.procedimiento_numerica.checked,
    procedimiento_corta: f.procedimiento_corta.checked, cuadro_puntos: f.cuadro_puntos.checked,
    estilo: f.estilo.value || 'clasico', densidad: f.densidad.value, columnas: f.columnas.value, opciones_en_linea: f.opciones_en_linea.checked,
    fondo_recuadros: f.fondo_recuadros.value, hoja_estilo: f.hoja_estilo.value, pie_campos: PIE_CAMPOS.map(({ id }) => id).filter(id => f[`pie_${id}`].checked), pie_numero: f.pie_numero.checked, pie_posicion: f.pie_posicion.value,
    antes_de_empezar: f.antes_de_empezar.checked, antes_tiempo: f.antes_tiempo.value, antes_materiales: leerMateriales(), antes_extra: f.antes_extra.value,
    clave_comentada: f.clave_comentada.checked,
    identificacion: f.identificacion.value || 'cedula', cifras_numero: Number(f.cifras_numero.value) || 8,
  }, partesPdf.leer(), imagenesPapel.leer(), logos);
  return datos;
}

/** El primer dato que no sirve: { mensaje, campo (id del control) }, o null si todo está bien. */
function fallaDe(datos) {
  const letra = 'El tamaño de la letra debe estar entre 7 y 20 puntos.';
  if (tamanoValido(datos.tam_titulos) === null) return { mensaje: letra, campo: 'pdf-tam-titulos' };
  if (tamanoValido(datos.tam_preguntas) === null) return { mensaje: letra, campo: 'pdf-tam-preguntas' };
  for (const [clave, que, campo] of [['renglones_ensayo', 'desarrollo', 'pdf-renglones'], ['renglones_procedimiento', 'procedimiento', 'pdf-renglones-proc']]) {
    if (enteroEn(datos[clave], RENGLONES_MIN, RENGLONES_MAX) === null) {
      return { mensaje: `El alto del recuadro de ${que} debe ser un número entero de ${RENGLONES_MIN} a ${RENGLONES_MAX} renglones.`, campo };
    }
  }
  return null;
}

const problemaDe = datos => fallaDe(datos)?.mensaje || '';

/** Dice qué está mal y lleva al docente a ese control, aunque esté en otra pestaña. */
function señalar(falla) {
  mostrarError(falla.mensaje);
  const campo = $(falla.campo);
  campo.closest('[hidden]:not([role="tabpanel"])')?.removeAttribute('hidden');
  pestanas.mostrarElemento(campo);
  campo.focus();
}

function mostrarError(texto) {
  errorEl.textContent = texto || '';
  errorEl.hidden = !texto;
  form.classList.toggle('has-error', !!texto);
}

/** El cuerpo del PDF de un examen sin versiones: con «Puntos enteros», el examen con la copia entera de los puntos. */
function cuerpoNormal(datos) {
  return cuerpoPdf(datos.puntos_enteros ? puntosPdf.examenParaPdf() : examen, datos);
}

let generando = false;

function ocupado(si) {
  generando = si;
  actualizarPie();
}

/** El botón de exportar y la línea de abajo según el formato y haya o no versiones sorteadas. */
function actualizarPie() {
  const conVersiones = versiones.activa();
  const listas = versiones.listas();
  const formato = form.elements.formato.value || 'pdf';
  $('btn-pdf-exportar-etiqueta').textContent = textoDelBoton({ formato, versiones: conVersiones, listas, cantidad: versiones.cantidad(), generando });
  btnExportar.disabled = generando || (conVersiones && !listas);
  let texto = '';
  if (conVersiones && !generando) {
    if (!versiones.cantidad()) texto = 'Sortea las versiones para poder exportarlas.';
    else if (!listas) texto = 'Cambiaste el plan de versiones: vuelve a sortear para exportar.';
    else texto = resumenDeDescarga({ formato, cantidad: versiones.resumen().n });
  } else if (!generando) {
    texto = formato === 'ambos' ? 'Al exportar eliges qué documento: recibirás un ZIP con su PDF y su Word.'
      : formato === 'word' ? 'Al exportar eliges qué documento descargar.'
        : 'Al exportar eliges qué documento descargar y si va normal o en modo folleto.';
  }
  $('pdf-pie-texto').textContent = texto;
  // La vista previa es la del PDF; el Word dice lo mismo (mismas preguntas, mismo orden de opciones, misma clave).
  $('pdf-vista-nota').hidden = formato === 'pdf';
  $('pdf-word-aviso').hidden = formato === 'pdf';
}

/** Lo que acompaña a cada elección: su explicación y los controles que solo sirven con ella. */
function actualizarOpciones() {
  const f = form.elements;
  form.querySelectorAll('[data-pista]').forEach(p => { p.hidden = f[p.dataset.pista].value !== p.dataset.valor; });
  const como = f.como_contestan.value;
  $('pdf-grupo-hoja-estilo').hidden = como !== 'aparte';        // la hoja que lee el celular es siempre de burbujas
  $('pdf-corregir-cuerpo').hidden = como !== 'celular';
  $('pdf-fila-cifras').hidden = f.identificacion.value !== 'numero';
  $('pdf-antes-cuerpo').hidden = !f.antes_de_empezar.checked;
  // La posición solo sirve si el pie lleva algo.
  const pie = PIE_CAMPOS.map(({ id }) => id).filter(id => f[`pie_${id}`].checked);
  $('pdf-pie-posicion').hidden = !(f.pie_numero.checked || pie.length);
  $('pdf-pie-resumen').textContent = resumenDePie(pie, f.pie_numero.checked, f.pie_posicion.value);
  $('pdf-hoja-letra-resumen').textContent = `${PAPELES_NOMBRES[f.papel.value] || ''} · ${FUENTES_NOMBRES[f.fuente_preguntas.value] || ''} ${f.tam_preguntas.value} pt`;
  const proc = $('pdf-renglones-proc');
  $('pdf-fila-procedimiento').hidden = !(f.procedimiento_numerica.checked || f.procedimiento_corta.checked)
    && enteroEn(proc.value, RENGLONES_MIN, RENGLONES_MAX) !== null;
  partesPdf.activar();
}

// ── Logos ───────────────────────────────────────────────────────────────
function mostrarLogo(clave, b64) {
  const lado = LADOS[clave];
  logos[clave] = b64 || '';
  const img = $(`pdf-logo-${lado}-vista`);
  if (b64) img.src = `data:image/png;base64,${b64}`;
  else img.removeAttribute('src');
  $(`pdf-logo-${lado}-caja`).classList.toggle('con-logo', !!b64);
  $(`pdf-logo-${lado}-quitar`).hidden = !b64;
  $(`pdf-logo-${lado}-archivo`).value = '';
}

async function logoElegido(clave, archivo) {
  if (!archivo) return;
  mostrarError('');
  if (!logoArchivoValido(archivo)) {
    mostrarError(MENSAJE_LOGO_INVALIDO);
    return;
  }
  try {
    mostrarLogo(clave, await reducirLogo(archivo));
    cambioEnFormulario();
  } catch (_) {
    mostrarError('No se pudo leer esa imagen. Prueba con otra.');
  }
}

// ── Perfiles de encabezado ──────────────────────────────────────────────
const opcion = (valor, texto) => Object.assign(document.createElement('option'), { value: valor, textContent: texto });

async function cargarPerfiles(elegir = '') {
  try {
    const res = await apiFetch('/api/perfiles_pdf');
    perfiles = res.ok ? await res.json() : [];
  } catch (_) {
    perfiles = [];
  }
  const sel = $('pdf-perfil');
  sel.replaceChildren(opcion('', 'Sin perfil'), ...perfiles.map(p => opcion(p.nombre, p.nombre)));
  sel.value = perfiles.some(p => p.nombre === elegir) ? elegir : '';
  $('btn-pdf-perfil-borrar').hidden = !sel.value;
}

// ── Materia (de «Mis materias») ─────────────────────────────────────────
/**
 * Elegir una materia pone su nombre y, si los tiene, su perfil de encabezado, su docente y su grupo.
 * «Otra: escribirla» deja el nombre a mano. Lo que se aplica se puede cambiar después en el mismo diálogo.
 */
function elegirMateria(id, { aplicar = true } = {}) {
  const m = materiaPorId(id);
  llenarSelectMateria($('pdf-materia-sel'), { valor: m ? m.id : null, conNueva: false, etiquetaSin: 'Otra: escribirla' });
  $('pdf-materia').hidden = !!m;
  if (!m) return;
  $('pdf-materia').value = m.nombre;
  if (!aplicar) return;
  if (m.perfil && perfiles.some(p => p.nombre === m.perfil)) {
    $('pdf-perfil').value = m.perfil;
    perfilElegido();
  }
  if (m.docente) $('pdf-docente').value = m.docente;
  if (m.grupo) $('pdf-grupo').value = m.grupo;
}

/** Mi nombre y cómo me llamo (de «Mi perfil») mandan sobre lo que traiga un perfil o lo recordado. */
function aplicarDocente() {
  const d = datosDelDocente();
  if (d.nombre) $('pdf-docente').value = d.nombre;
  if (d.nombre || d.rotulo_docente !== 'facilitador') form.elements.rotulo_docente.value = d.rotulo_docente;
}

function perfilElegido() {
  const p = perfiles.find(x => x.nombre === $('pdf-perfil').value);
  $('btn-pdf-perfil-borrar').hidden = !p;
  if (!p) return;
  // El perfil pone el encabezado y el formato; la materia, la actividad, el grupo y la fecha no se tocan.
  llenarPerfil(aplicarPerfil(valoresIniciales(leer()), p.datos));
  aplicarDocente();
  mostrarError('');
  versiones.repintar();          // el perfil puede traer otro orden de partes (repintar avisa del cambio)
}

function abrirNombreDePerfil() {
  $('pdf-perfil-nuevo').hidden = false;
  $('pdf-perfil-nombre').value = $('pdf-perfil').value;
  $('pdf-perfil-nombre').focus();
}

function cerrarNombreDePerfil() {
  $('pdf-perfil-nuevo').hidden = true;
}

async function guardarPerfil() {
  const nombre = nombrePerfil($('pdf-perfil-nombre').value);
  if (!nombre) { mostrarError('Escribe un nombre para el perfil.'); return; }
  const datos = leer();
  const falla = fallaDe(datos);
  if (falla) { señalar(falla); return; }
  mostrarError('');
  try {
    const res = await apiFetch(`/api/perfiles_pdf/${encodeURIComponent(nombre)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(datosDePerfil(datos)),
    });
    if (!res.ok) {
      let msg = friendlyHttpError(res.status);
      try { msg = detalleDeError((await res.json()).detail, msg); } catch (_) { /* se queda el genérico */ }
      mostrarError(typeof msg === 'string' ? msg : 'No se pudo guardar el perfil.');
      return;
    }
    cerrarNombreDePerfil();
    await cargarPerfiles(nombre);
    showToast(`Perfil «${nombre}» guardado`);
  } catch (_) {
    mostrarError('No se pudo guardar el perfil. Inténtalo de nuevo.');
  }
}

async function borrarPerfil() {
  const nombre = $('pdf-perfil').value;
  if (!nombre) return;
  const ok = await confirmar({
    titulo: '¿Borrar este perfil?',
    mensaje: `Se borrará el perfil «${nombre}». Los datos que ya están en el diálogo y los PDF que ya exportaste no cambian.`,
    confirmar: 'Borrar el perfil',
    cancelar: 'Conservarlo',
  });
  if (!ok) return;
  try {
    const res = await apiFetch(`/api/perfiles_pdf/${encodeURIComponent(nombre)}`, { method: 'DELETE' });
    if (!res.ok && res.status !== 404) throw new Error('falló');
    await cargarPerfiles('');
    showToast(`Perfil «${nombre}» borrado`, 'info');
  } catch (_) {
    mostrarError('No se pudo borrar el perfil. Inténtalo de nuevo.');
  }
}

// ── Estilos del papel (3.17): los cuatro de partida y los que guarda el docente ─────────────
/** Pone un diseño (predefinido o guardado) sobre lo que hay: el encabezado, los logos y lo de cada evaluación no se tocan. */
function ponerEstilo(estilo) {
  const aplicado = aplicarEstilo(valoresIniciales(leer()), estilo);
  llenarPerfil(aplicado);
  llenarDiseno(aplicado);
  versiones.repintar();          // la letra y la disposición no cambian los puntos, pero repintar avisa del cambio
}

function llenarTarjetasDeEstilo() {
  ESTILOS_PREDEFINIDOS.forEach(e => { $(`pdf-estilo-descripcion-${e.id}`).textContent = e.descripcion; });
}

async function cargarEstilos(elegir = '') {
  try {
    const res = await apiFetch('/api/estilos_pdf');
    estilos = res.ok ? await res.json() : [];
  } catch (_) {
    estilos = [];
  }
  const sel = $('pdf-estilo-guardado');
  sel.replaceChildren(opcion('', 'Elegir uno guardado'), ...estilos.map(p => opcion(p.nombre, p.nombre)));
  sel.value = estilos.some(p => p.nombre === elegir) ? elegir : '';
  $('btn-pdf-estilo-borrar').hidden = !sel.value;
  $('pdf-estilos').classList.toggle('sin-estilos', !estilos.length);     // sin ninguno guardado, solo el botón de guardar
}

function estiloGuardadoElegido() {
  const e = estilos.find(x => x.nombre === $('pdf-estilo-guardado').value);
  $('btn-pdf-estilo-borrar').hidden = !e;
  if (!e) return;
  ponerEstilo(e.datos);
  mostrarError('');
}

function abrirNombreDeEstilo() {
  $('pdf-estilo-nuevo').hidden = false;
  $('pdf-estilo-nombre').value = $('pdf-estilo-guardado').value;
  $('pdf-estilo-nombre').focus();
}

function cerrarNombreDeEstilo() {
  $('pdf-estilo-nuevo').hidden = true;
}

async function guardarEstilo() {
  const nombre = nombrePerfil($('pdf-estilo-nombre').value);
  if (!nombre) { mostrarError('Escribe un nombre para el estilo.'); return; }
  const datos = leer();
  const falla = fallaDe(datos);
  if (falla) { señalar(falla); return; }
  mostrarError('');
  try {
    const res = await apiFetch(`/api/estilos_pdf/${encodeURIComponent(nombre)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(datosDeEstilo(datos)),
    });
    if (!res.ok) {
      let msg = friendlyHttpError(res.status);
      try { msg = detalleDeError((await res.json()).detail, msg); } catch (_) { /* se queda el genérico */ }
      mostrarError(typeof msg === 'string' ? msg : 'No se pudo guardar el estilo.');
      return;
    }
    cerrarNombreDeEstilo();
    await cargarEstilos(nombre);
    showToast(`Estilo «${nombre}» guardado`);
  } catch (_) {
    mostrarError('No se pudo guardar el estilo. Inténtalo de nuevo.');
  }
}

async function borrarEstilo() {
  const nombre = $('pdf-estilo-guardado').value;
  if (!nombre) return;
  const ok = await confirmar({
    titulo: '¿Borrar este estilo?',
    mensaje: `Se borrará el estilo «${nombre}». Lo que ya está en la pantalla y los archivos que ya exportaste no cambian.`,
    confirmar: 'Borrar el estilo',
    cancelar: 'Conservarlo',
  });
  if (!ok) return;
  try {
    const res = await apiFetch(`/api/estilos_pdf/${encodeURIComponent(nombre)}`, { method: 'DELETE' });
    if (!res.ok && res.status !== 404) throw new Error('falló');
    await cargarEstilos('');
    showToast(`Estilo «${nombre}» borrado`, 'info');
  } catch (_) {
    mostrarError('No se pudo borrar el estilo. Inténtalo de nuevo.');
  }
}

/** Una tarjeta de estilo: aplica el paquete entero (el estilo guardado elegido se suelta). */
function estiloPredefinidoElegido(id) {
  const e = estiloPredefinido(id);
  if (!e) return;
  $('pdf-estilo-guardado').value = '';
  $('btn-pdf-estilo-borrar').hidden = true;
  ponerEstilo(e.campos);
}

// ── Vista previa ────────────────────────────────────────────────────────
function actualizarBarraDeVista() {
  const pagina = vista.paginaDe[vista.documento] || 1;
  paginador.poner(pagina, vista.totalDe[vista.documento] || pagina);
}

/** Los botones «Hoja de preguntas · Hoja de respuestas · Clave», según cómo contesten los estudiantes. */
function pintarDocumentosDeVista() {
  const zona = $('pdf-vista-docs');
  const documentos = documentosDe(respuestas().contenido);
  if (!documentos.some(d => d.id === vista.documento)) vista.documento = documentos[0].id;
  const firma = documentos.map(d => d.id + d.nombre).join();
  if (zona.dataset.firma !== firma) {
    zona.dataset.firma = firma;
    zona.replaceChildren(...documentos.map(d => {
      const etiqueta = document.createElement('label');
      const radio = Object.assign(document.createElement('input'), { type: 'radio', name: 'vista_documento', value: d.id });
      etiqueta.append(radio, Object.assign(document.createElement('span'), { textContent: d.id === 'clave' ? 'Clave' : d.nombre }));
      return etiqueta;
    }));
  }
  zona.querySelectorAll('input').forEach(r => { r.checked = r.value === vista.documento; });
  zona.hidden = documentos.length < 2;
}

function detenerVista() {
  clearTimeout(vista.temporizador);
  if (vista.controlador) vista.controlador.abort();
  vista.controlador = null;
}

function soltarImagenDeVista() {
  if (vista.url) URL.revokeObjectURL(vista.url);
  vista.url = null;
  $('pdf-vista-img').removeAttribute('src');
  $('pdf-vista-img').hidden = true;
}

/** El ancho con que se verá la hoja (componentes.css, .vpdf-previa), en píxeles de esta pantalla: así sale nítida. */
function anchoDeVista() {
  const previa = $('pdf-previa');
  const entera = !previa.classList.contains('ampliada') && window.innerWidth > 900;
  const css = entera ? Math.max(420, window.innerHeight - 268) * 0.8 : 900;     // entera, manda el alto de la ventana
  return anchoReal(Math.min(css, previa.clientWidth || css), window.devicePixelRatio);
}

/** Si la hoja pasó a verse más grande (Ampliar, otra ventana u otro monitor), se pide otra vez con más detalle. */
function afinarVista() {
  if (vista.abierta && vista.url && anchoDeVista() > vista.ancho) refrescarVista();     // si había otra en camino, la corta
}

const MENSAJE_VISTA = {
  sin_sortear: 'Sortea las versiones y aquí verás cada una.',
  desfasada: 'Cambiaste el plan: vuelve a sortear para ver las versiones nuevas.',
};

async function refrescarVista() {
  detenerVista();
  pintarDocumentosDeVista();
  const marco = document.querySelector('#pdf-previa .pdf-vista-marco');
  const estadoEl = $('pdf-vista-estado');
  const img = $('pdf-vista-img');
  const documento = vista.documento;
  const pagina = vista.paginaDe[documento] || 1;
  const datos = { ...leer(), documento };
  const ancho = anchoDeVista();
  const problema = problemaDe(datos);
  if (problema) { estadoEl.textContent = problema; return; }
  const modo = versiones.estadoVista();
  if (MENSAJE_VISTA[modo]) {
    soltarImagenDeVista();
    estadoEl.textContent = MENSAJE_VISTA[modo];
    paginador.poner(1, 1);               // la página que se estaba viendo se recuerda para cuando vuelva
    return;
  }
  const ctl = new AbortController();
  vista.controlador = ctl;
  marco.classList.add('cargando');
  if (img.hidden) estadoEl.textContent = 'Preparando la vista previa…';
  try {
    const res = await apiFetch(`/api/vista_previa_pdf?pagina=${pagina}&ancho=${ancho}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(modo === 'version' ? versiones.cuerpoVista(datos) : cuerpoNormal(datos)),
      signal: ctl.signal,
    });
    if (!res.ok) {
      let msg = friendlyHttpError(res.status);
      try { msg = detalleDeError((await res.json()).detail, msg); } catch (_) { /* se queda el genérico */ }
      soltarImagenDeVista();
      estadoEl.textContent = typeof msg === 'string' ? msg : (msg.errors || []).join(' ');
      return;
    }
    const total = Number(res.headers.get('X-PDF-Paginas')) || 1;
    const url = URL.createObjectURL(await res.blob());
    vista.totalDe[documento] = total;
    vista.paginaDe[documento] = Math.min(pagina, total);
    if (vista.url) URL.revokeObjectURL(vista.url);
    vista.url = url;
    vista.ancho = ancho;
    img.src = url;
    img.hidden = false;
    estadoEl.textContent = '';
    try { partesPdf.sugerir(JSON.parse(res.headers.get('X-PDF-Partes') || '[]')); } catch (_) { /* sin sugerencias */ }
    actualizarBarraDeVista();
  } catch (err) {
    if (err && err.name === 'AbortError') return;
    estadoEl.textContent = 'No se pudo preparar la vista previa. Inténtalo de nuevo.';
  } finally {
    if (vista.controlador === ctl) { marco.classList.remove('cargando'); vista.controlador = null; }
  }
}

/** Lo que valdrá cada pregunta: solo con «Puntos enteros» y sin versiones (las versiones tienen sus propios puntos). */
function actualizarPuntos() {
  const enteros = form.elements.puntos_enteros.checked;
  puntosPdf.pintar(!!examen && enteros && !versiones.activa());
  $('pdf-pts-versiones').hidden = !(enteros && versiones.activa());
}

/** Todo cambio del formulario: actualiza los resúmenes y la línea de abajo, y rehace la vista previa. */
function cambioEnFormulario(evento) {
  // El número de página y los botones de documento solo cambian lo que se mira, no la evaluación.
  if (evento && evento.target.closest('.pdf-vista-barra, .pdf-vista-docs')) return;
  actualizarOpciones();
  actualizarPuntos();
  actualizarPie();
  if (vista.abierta) {
    clearTimeout(vista.temporizador);
    vista.temporizador = setTimeout(() => refrescarVista(), 700);
  }
}

// ── Abrir, cerrar y exportar ────────────────────────────────────────────
/** `origen`: un examen del Historial ({ filename, total_points, questions, answer_key }); sin él, el recién generado. */
export function abrirExportarPdf(origen = null) {
  examen = origen && Array.isArray(origen.questions) ? origen : estado.exportable;
  if (!examen) {
    showToast('Genera primero el XML: el PDF y el Word salen de la misma evaluación.', 'error');
    return;
  }
  const v = valoresIniciales(leerGuardado());
  llenarExamen(v);
  llenarPerfil(v);
  llenarDiseno(v);
  const n = examen.questions.length;
  $('pdf-examen-nombre').textContent = `${n} pregunta${n === 1 ? '' : 's'}. Todo es opcional y se recuerda para la próxima evaluación.`;
  $('pdf-migas-examen').textContent = examen.filename;
  mostrarError('');
  ocupado(false);
  cerrarNombreDePerfil();
  cerrarNombreDeEstilo();
  cargarEstilos('');
  partesPdf.abrir(examen);
  imagenesPapel.abrir(examen);
  versiones.abrir(examen);
  puntosPdf.abrir(examen);
  pestanas.mostrar('pdf-tab-examen');
  ampliar(false);
  vista.abierta = true;
  vista.documento = 'examen';
  vista.paginaDe = {};
  vista.totalDe = {};
  paginador.poner(1, 1);
  soltarImagenDeVista();
  // La materia del examen (si la tiene) manda sobre lo recordado: pone su nombre, su perfil, su docente y su grupo.
  const examenAbierto = examen;
  const idMateria = examen.materia_id != null && materiaPorId(examen.materia_id) ? examen.materia_id : null;
  elegirMateria(idMateria, { aplicar: false });
  if (examen.actividad) $('pdf-actividad').value = examen.actividad;
  actualizarOpciones();
  actualizarPuntos();
  // Orden de prioridad: la materia (su perfil, docente y grupo) > mi perfil predeterminado y mis datos > lo recordado.
  cargarPerfiles('').then(() => {
    if (examen !== examenAbierto) return;
    const pred = datosDelDocente().perfil_predeterminado;
    const materiaElegida = materiaPorId(idMateria);
    if (pred && perfiles.some(x => x.nombre === pred) && !(materiaElegida && materiaElegida.perfil)) {
      $('pdf-perfil').value = pred;
      perfilElegido();
    }
    aplicarDocente();
    if (idMateria != null) elegirMateria(idMateria);
    actualizarOpciones();
    actualizarPuntos();
    actualizarPie();
    refrescarVista();
  });
  abrirModal(modal, { foco: $('pdf-config'), onClose: alCerrar });
  $('pdf-config').scrollTop = 0;
  $('pdf-previa').scrollTop = 0;
}

/** Se cierre como se cierre (botón, Escape…): se corta lo que estaba en marcha y se suelta lo pesado. */
function alCerrar() {
  vista.abierta = false;
  detenerVista();
  soltarImagenDeVista();
  versiones.cerrar();
  puntosPdf.cerrar();
}

function cerrar() {
  cerrarModal(modal);
}

/** El botón «Exportar»: revisa lo escrito y pregunta qué imprimir. */
async function exportar(e) {
  e.preventDefault();
  if (!examen || btnExportar.disabled) return;
  const datos = leer();
  mostrarError('');
  const falla = fallaDe(datos);
  if (falla) { señalar(falla); return; }
  const conVersiones = versiones.activa();
  if (conVersiones) {
    if (!versiones.listas()) { mostrarError('Sortea las versiones antes de exportarlas.'); return; }
    const mal = versiones.desajustes();
    if (mal.length) {
      const meta = versiones.objetivo();
      const ok = await confirmar({
        titulo: 'Algunas versiones no suman el total',
        mensaje: `El total deseado es ${meta} puntos y ${mal.map(m => `la versión ${m.etiqueta} suma ${m.total}`).join(', ')}. ¿Exportar así de todos modos?`,
        confirmar: 'Exportar de todos modos',
        cancelar: 'Volver a ajustar',
      });
      if (!ok) return;
    }
  }
  const recordado = valoresIniciales(leerGuardado());
  imprimir.abrir({
    contenido: datos.contenido, formato: datos.formato, versiones: conVersiones ? versiones.cantidad() : 0,
    plegado: recordado.plegado, letra_plegado: recordado.letra_plegado,
  });
}

async function mensajeDeError(res) {
  let msg = friendlyHttpError(res.status);
  try { msg = detalleDeError((await res.json()).detail, msg); } catch (_) { /* se queda el genérico */ }
  return typeof msg === 'string' ? msg : (msg.errors || []).join(' ');
}

/** La vista previa de un documento tal como se descargaría (con versiones, de la que se está viendo). */
async function vistaDeImpresion(extra, pagina, signal) {
  const datos = { ...leer(), ...extra };
  const cuerpo = versiones.estadoVista() === 'version' ? versiones.cuerpoVista(datos) : cuerpoNormal(datos);
  const ancho = anchoReal($('imp-vista-marco').clientWidth, window.devicePixelRatio);
  const res = await apiFetch(`/api/vista_previa_pdf?pagina=${pagina}&ancho=${ancho}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo), signal,
  });
  if (!res.ok) return { mensaje: await mensajeDeError(res) };
  const paginas = Number(res.headers.get('X-PDF-Paginas')) || 1;
  return { url: URL.createObjectURL(await res.blob()), paginas };
}

/** Genera y guarda UN documento. { guardado } o { mensaje } si no se pudo. */
async function descargarDocumento(extra, documento) {
  const datos = { ...leer(), ...extra };
  const conVersiones = versiones.activa();
  const formato = datos.formato;
  ocupado(true);
  try {
    const res = await apiFetch(conVersiones ? '/api/exportar_versiones' : '/api/exportar_examen', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(conVersiones ? versiones.cuerpoExportar(datos) : cuerpoNormal(datos)),
    });
    if (!res.ok) return { mensaje: await mensajeDeError(res) };
    const avisos = avisosDelPdf(res.headers.get('X-PDF-Info'));
    const nombre = nombreDeDescarga(res.headers.get('Content-Disposition'),
      conVersiones || formato === 'ambos' ? 'evaluacion.zip' : formato === 'word' ? 'evaluacion.docx' : 'evaluacion.pdf');
    const que = conVersiones || formato === 'ambos' ? 'en un ZIP en tu equipo' : 'en tu equipo';
    const guardado = await saveFileToUser(await res.blob(), nombre,
      `${documento.nombre}${extra.plegado ? ' (PDF en modo folleto)' : ''}: guardado ${que}` + (avisos.length ? '. ' + avisos.join(' ') : ''));
    // Si cerró «Guardar como» sin guardar, no se marca como descargado y puede intentarlo otra vez.
    // Descargar un Word no cambia lo recordado del modo folleto (que es del PDF).
    if (guardado) guardar(formato === 'word' ? { ...datos, plegado: valoresIniciales(leerGuardado()).plegado } : datos);
    return { guardado: !!guardado };
  } catch (_) {
    return { mensaje: 'No se pudo generar el archivo. Tu trabajo y el XML no se ven afectados: inténtalo de nuevo.' };
  } finally {
    ocupado(false);
  }
}

/** «Conectar el teléfono»: el enlace (y su código QR) de la evaluación y, si las hay, de sus versiones. */
function abrirCorregirConElCelular() {
  if (!examen) return;
  const datos = { ...leer(), contenido: 'folleto_hoja_clave', hoja_corregible: true };
  // Lo mismo que se revisa al exportar: el código debe corresponder a las hojas que se van a imprimir.
  mostrarError('');
  const falla = fallaDe(datos);
  if (falla) { señalar(falla); return; }
  if (versiones.activa() && !versiones.listas()) { mostrarError('Sortea las versiones antes de generar el código para calificarlas.'); return; }
  const cuerpo = versiones.activa() ? versiones.cuerpoExportar(datos) : cuerpoNormal(datos);
  abrirCorregir(cuerpo, detalleDeError, valorDeSelect($('pdf-materia-sel')));
}

/** La página entera a la vista, o a todo el ancho para leerla de cerca. */
function ampliar(si) {
  $('pdf-previa').classList.toggle('ampliada', si);
  const boton = $('btn-pdf-vista-zoom');
  boton.setAttribute('aria-pressed', String(si));
  boton.textContent = si ? 'Ver la página entera' : 'Ampliar';
  if (si) afinarVista();
}

/** Una fila por material de «Antes de empezar»: «Sin decir» · «Sí» · «No», como los demás segmentos. */
function materialesIniciar() {
  const lista = $('pdf-materiales-lista');
  lista.replaceChildren(...MATERIALES.map(({ id, nombre }) => {
    const fila = document.createElement('div');
    fila.className = 'pdf-material';
    fila.setAttribute('role', 'radiogroup');
    fila.setAttribute('aria-labelledby', `pdf-mat-${id}-nombre`);
    const rotulo = Object.assign(document.createElement('span'), { id: `pdf-mat-${id}-nombre`, className: 'pdf-material-nombre', textContent: nombre });
    const segmentos = document.createElement('div');
    segmentos.className = 'vpdf-segmentos';
    [['', 'Sin decir'], ['si', 'Sí'], ['no', 'No']].forEach(([valor, texto]) => {
      const etiqueta = document.createElement('label');
      const radio = Object.assign(document.createElement('input'), { type: 'radio', name: `mat_${id}`, value: valor });
      etiqueta.append(radio, Object.assign(document.createElement('span'), { textContent: texto }));
      segmentos.append(etiqueta);
    });
    fila.append(rotulo, segmentos);
    return fila;
  }));
}

export function iniciarExportarPdf() {
  pestanas = crearPestanas($('pdf-pestanas'), () => { $('pdf-config').scrollTop = 0; });
  partesPdf.iniciar();
  iniciarCalendario($('pdf-fecha'));
  imagenesPapel.iniciar();
  imprimir.iniciar();
  $('pdf-actividades').replaceChildren(...ACTIVIDADES.map(a => Object.assign(document.createElement('option'), { value: a })));
  form.addEventListener('submit', exportar);
  form.addEventListener('input', cambioEnFormulario);
  form.addEventListener('change', cambioEnFormulario);
  Object.entries(LADOS).forEach(([clave, lado]) => {
    $(`pdf-logo-${lado}-archivo`).addEventListener('change', e => logoElegido(clave, e.target.files[0]));
    $(`pdf-logo-${lado}-quitar`).addEventListener('click', () => { mostrarLogo(clave, ''); cambioEnFormulario(); });
  });
  $('pdf-perfil').addEventListener('change', perfilElegido);
  $('pdf-materia-sel').addEventListener('change', () => { elegirMateria(valorDeSelect($('pdf-materia-sel'))); if ($('pdf-materia-sel').value === '') $('pdf-materia').focus(); cambioEnFormulario(); });
  $('btn-pdf-perfil-guardar').addEventListener('click', abrirNombreDePerfil);
  $('btn-pdf-perfil-ok').addEventListener('click', guardarPerfil);
  $('btn-pdf-perfil-cancelar').addEventListener('click', cerrarNombreDePerfil);
  $('btn-pdf-perfil-borrar').addEventListener('click', borrarPerfil);
  llenarTarjetasDeEstilo();
  materialesIniciar();
  $('pdf-grupo-estilo').addEventListener('change', ev => { if (ev.target.name === 'estilo') estiloPredefinidoElegido(ev.target.value); });
  $('pdf-estilo-guardado').addEventListener('change', estiloGuardadoElegido);
  $('btn-pdf-estilo-guardar').addEventListener('click', abrirNombreDeEstilo);
  $('btn-pdf-estilo-ok').addEventListener('click', guardarEstilo);
  $('btn-pdf-estilo-cancelar').addEventListener('click', cerrarNombreDeEstilo);
  $('btn-pdf-estilo-borrar').addEventListener('click', borrarEstilo);
  $('pdf-estilo-nombre').addEventListener('keydown', ev => {
    if (ev.key === 'Enter') { ev.preventDefault(); guardarEstilo(); }
  });
  // Enter en el nombre del perfil guarda el perfil; no exporta el PDF.
  $('pdf-perfil-nombre').addEventListener('keydown', ev => {
    if (ev.key === 'Enter') { ev.preventDefault(); guardarPerfil(); }
  });
  paginador = crearPaginador({
    anterior: $('btn-pdf-vista-ant'), siguiente: $('btn-pdf-vista-sig'), numero: $('pdf-vista-num'), total: $('pdf-vista-total'),
    aviso: $('pdf-vista-aviso'),
    ir: pagina => { vista.paginaDe[vista.documento] = pagina; refrescarVista(); },
  });
  $('pdf-vista-docs').addEventListener('change', ev => {
    vista.documento = ev.target.value;
    actualizarBarraDeVista();
    refrescarVista();
  });
  let espera = 0;
  window.addEventListener('resize', () => { clearTimeout(espera); espera = setTimeout(afinarVista, 400); });
  $('btn-pdf-vista-zoom').addEventListener('click', () => ampliar($('btn-pdf-vista-zoom').getAttribute('aria-pressed') !== 'true'));
  $('btn-pdf-cerrar').addEventListener('click', cerrar);
  $('btn-pdf-corregir').addEventListener('click', abrirCorregirConElCelular);
  iniciarCorregir();
  versiones.iniciar();
  puntosPdf.iniciar();
  // Activar o apagar «Puntos enteros» cambia los puntos que muestra cada versión.
  form.elements.puntos_enteros.addEventListener('change', () => versiones.repintar());
}
