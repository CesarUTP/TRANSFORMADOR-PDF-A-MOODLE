/**
 * grupos.js — los grupos de una materia dentro de «Mis materias» (3.20): subir la lista oficial, cargar los
 * correos desde la exportación de Moodle, ver los estudiantes y borrar los grupos al terminar el semestre.
 * La lectura de los archivos la hace el servidor (backend/listas.py): aquí solo se suben y se muestran.
 */
import { apiFetch } from './api.js';
import { llamar } from './materias.js';
import { codigosDelGrupo, textoDelCruce, textoDelGrupo } from './grupos-logica.js';
import { confirmar } from './ui/confirmar.js';
import { abrirModal, cerrarModal } from './ui/modales.js';
import { showToast } from './ui/toast.js';
import { crearIconos, detalleDeError, esc_html, friendlyHttpError } from './util.js';
import { plural } from './materias-logica.js';

const $ = id => document.getElementById(id);

/** La materia que se está viendo y sus grupos. */
let materiaId = null;
let lista = [];
const marcados = new Set();
/** Qué hará el archivo que se elija: {tipo: 'lista'} o {tipo: 'moodle', grupoId}. */
let pedido = null;
/** La vista previa abierta en la ventana: {archivo, pedido}. */
let pendiente = null;

async function enviarArchivo(url, archivo, campos) {
  const datos = new FormData();
  datos.append('file', archivo);
  for (const [k, v] of Object.entries(campos)) datos.append(k, v);
  try {
    const res = await apiFetch(url, { method: 'POST', body: datos });
    const cuerpo = await res.json().catch(() => ({}));
    if (!res.ok) return { ok: false, mensaje: detalleDeError(cuerpo.detail, friendlyHttpError(res.status)) };
    return { ok: true, datos: cuerpo };
  } catch (_) {
    return { ok: false, mensaje: 'No se pudo conectar con la aplicación. Inténtalo de nuevo.' };
  }
}

/** La sección «Grupos» de una materia; `cargarGrupos` la llena. */
export function seccionDeGrupos(id) {
  return `<section class="gr" id="vm-grupos" data-materia="${id}" aria-labelledby="gr-titulo"></section>`;
}

export async function cargarGrupos(id) {
  if (materiaId !== id) marcados.clear();
  materiaId = id;
  lista = [];
  pintar(false);
  const r = await llamar(`/api/materias/${id}/grupos`, 'GET');
  if (materiaId !== id) return;
  lista = r.ok ? r.datos : [];
  marcados.forEach(g => { if (!lista.some(x => x.id === g)) marcados.delete(g); });
  pintar(true, r.ok ? '' : r.mensaje);
}

function fila(g) {
  const conCorreo = g.con_correo > 0;
  return `<li class="gr-fila">
    <label class="gr-marca"><input type="checkbox" class="gr-casilla" data-accion-cambio="marcarGrupo" data-este data-grupo="${g.id}"${marcados.has(g.id) ? ' checked' : ''} aria-label="Elegir el grupo ${esc_html(g.nombre)}"></label>
    <div class="gr-datos">
      <p class="gr-nombre">Grupo ${esc_html(g.nombre)}${codigosDelGrupo(g) ? ` <span>· ${esc_html(codigosDelGrupo(g))}</span>` : ''}</p>
      <p class="gr-detalle">${esc_html(textoDelGrupo(g))}</p>
    </div>
    <div class="gr-acciones">
      <button type="button" class="btn btn-ghost btn-sm" data-accion="verGrupo" data-arg-n="${g.id}"><i data-lucide="users" class="ico-14"></i> Ver la lista</button>
      <button type="button" class="btn btn-ghost btn-sm" data-accion="subirMoodle" data-arg-n="${g.id}" title="Sube la exportación de calificaciones de Moodle para tomar los correos"><i data-lucide="at-sign" class="ico-14"></i> ${conCorreo ? 'Actualizar correos' : 'Cargar correos de Moodle'}</button>
    </div>
  </li>`;
}

function pintar(listo, error = '') {
  const el = $('vm-grupos');
  if (!el) return;
  const n = marcados.size;
  el.innerHTML = `
    <div class="gr-cab">
      <h3 id="gr-titulo" class="gr-titulo">Grupos</h3>
      <button type="button" class="btn btn-ghost btn-sm" data-accion="subirLista"><i data-lucide="upload" class="ico-14"></i> Subir lista de un grupo</button>
    </div>
    ${error ? `<p class="gr-vacio" role="alert">${esc_html(error)}</p>`
    : !listo ? '<p class="gr-vacio">Cargando…</p>'
    : !lista.length ? '<p class="gr-vacio">Sube la lista oficial de un grupo (Excel) para que, al calificar con el celular, cada hoja salga con el nombre de su estudiante.</p>'
    : `<ul class="gr-lista">${lista.map(fila).join('')}</ul>
      <div class="gr-pie"${n ? '' : ' hidden'}>
        <button type="button" class="btn btn-danger-soft btn-sm" data-accion="borrarGrupos"><i data-lucide="trash-2" class="ico-14"></i> <span id="gr-borrar-texto">Borrar ${n === 1 ? 'el grupo elegido' : `los ${n} grupos elegidos`}</span></button>
      </div>`}`;
  crearIconos(el);
}

export function marcarGrupo(casilla) {
  const id = Number(casilla.dataset.grupo);
  if (casilla.checked) marcados.add(id); else marcados.delete(id);
  const el = $('vm-grupos');
  const pie = el && el.querySelector('.gr-pie');
  if (!pie) return;
  pie.hidden = !marcados.size;
  $('gr-borrar-texto').textContent = `Borrar ${marcados.size === 1 ? 'el grupo elegido' : `los ${marcados.size} grupos elegidos`}`;
}

export async function borrarGrupos() {
  const elegidos = lista.filter(g => marcados.has(g.id));
  if (!elegidos.length) return;
  const uno = elegidos.length === 1;
  const ok = await confirmar({
    titulo: uno ? `¿Borrar el grupo ${elegidos[0].nombre}?` : `¿Borrar ${elegidos.length} grupos?`,
    mensaje: `Se borran ${uno ? 'su lista' : 'sus listas'} y los correos tomados de Moodle. `
      + 'La materia y sus evaluaciones se quedan. Esta acción no se puede deshacer.',
    confirmar: uno ? 'Borrar el grupo' : 'Borrar los grupos',
    cancelar: 'Conservar',
  });
  if (!ok) return;
  const r = await llamar(`/api/materias/${materiaId}/grupos/borrar`, 'POST', { ids: elegidos.map(g => g.id) });
  if (!r.ok) { showToast(r.mensaje, 'error'); return; }
  marcados.clear();
  showToast(plural(r.datos.borrados, 'grupo borrado', 'grupos borrados'), 'info');
  await cargarGrupos(materiaId);
}

// ── Subir archivos ──────────────────────────────────────────────────────
function elegirArchivo(nuevoPedido) {
  pedido = nuevoPedido;
  const entrada = $('grupo-archivo');
  entrada.value = '';
  entrada.click();
}

export function subirLista() { elegirArchivo({ tipo: 'lista', materiaId }); }
export function subirMoodle(grupoId) { elegirArchivo({ tipo: 'moodle', grupoId }); }

async function alElegirArchivo() {
  const archivo = $('grupo-archivo').files[0];
  const de = pedido;
  if (!archivo || !de) return;
  const url = de.tipo === 'lista' ? `/api/materias/${de.materiaId}/grupos/lista` : `/api/grupos/${de.grupoId}/moodle`;
  const r = await enviarArchivo(url, archivo, {});
  if (!r.ok) { showToast(r.mensaje, 'error'); return; }
  pendiente = { archivo, pedido: de, url };
  if (de.tipo === 'lista') mostrarLista(r.datos);
  else mostrarCruce(r.datos);
}

function abrirVentana(titulo, cuerpo, botonOk) {
  $('gr-modal-titulo').textContent = titulo;
  $('gr-modal-cuerpo').innerHTML = cuerpo;
  const ok = $('btn-gr-guardar');
  ok.hidden = !botonOk;
  ok.disabled = false;
  ok.textContent = botonOk || '';
  $('btn-gr-cancelar').textContent = botonOk ? 'Cancelar' : 'Cerrar';
  abrirModal($('modal-grupo'), { foco: botonOk ? ok : $('btn-gr-cancelar'), onClose: () => { pendiente = null; } });
}

function mostrarLista(d) {
  abrirVentana(d.actualiza ? 'Actualizar la lista' : 'Lista del grupo', `
    <div class="form-group">
      <label class="field-label" for="gr-nombre">Nombre del grupo</label>
      <input type="text" id="gr-nombre" class="form-input" maxlength="40" autocomplete="off" value="${esc_html(d.grupo)}">
    </div>
    ${d.materia || codigosDelGrupo(d) ? `<p class="gr-nota">${esc_html([d.materia, codigosDelGrupo(d), d.periodo].filter(Boolean).join(' · '))}</p>` : ''}
    <p class="gr-cifra"><strong>${d.estudiantes}</strong> ${d.estudiantes === 1 ? 'estudiante matriculado' : 'estudiantes matriculados'}${d.retirados ? ` y ${plural(d.retirados, 'retiro', 'retiros')}` : ''}</p>
    <ul class="gr-nombres">${d.nombres.map(n => `<li>${esc_html(n)}</li>`).join('')}${d.estudiantes > d.nombres.length ? '<li>…</li>' : ''}</ul>
    ${d.actualiza ? '<p class="gr-nota">Ya tienes este grupo: se cambia su lista y se conservan los correos.</p>' : ''}
  `, d.actualiza ? 'Actualizar la lista' : 'Guardar el grupo');
}

function mostrarCruce(d) {
  const bloque = (titulo, filas) => filas.length
    ? `<p class="gr-nota"><strong>${esc_html(titulo)}</strong></p><ul class="gr-nombres">${filas.map(f => `<li>${esc_html(f)}</li>`).join('')}</ul>` : '';
  abrirVentana('Correos de Moodle', `
    <p class="gr-cifra">${esc_html(textoDelCruce(d))}</p>
    ${bloque('Sin correo (no aparecen en la exportación)', d.sin_correo)}
    ${bloque('La cédula de Moodle no coincide con la de la lista (se usa la de la lista)', d.cedulas_distintas.map(c => `${c.nombre}: lista ${c.lista} · Moodle ${c.moodle}`))}
    ${bloque('En Moodle pero no en la lista (se ignoran)', d.sobran)}
    <p class="gr-nota">Se guardan solo los correos. Las notas que trae el archivo no se guardan.</p>
  `, 'Guardar los correos');
}

async function guardar() {
  if (!pendiente) return;
  const { archivo, pedido: de, url } = pendiente;
  const campos = { confirmar: '1' };
  if (de.tipo === 'lista') campos.nombre = $('gr-nombre').value;
  $('btn-gr-guardar').disabled = true;
  const r = await enviarArchivo(url, archivo, campos);
  if (!r.ok) { $('btn-gr-guardar').disabled = false; showToast(r.mensaje, 'error'); return; }
  cerrarModal($('modal-grupo'));
  showToast(de.tipo === 'lista' ? `Grupo ${r.datos.nombre} guardado` : 'Correos guardados');
  await cargarGrupos(materiaId);
}

// ── Ver la lista ────────────────────────────────────────────────────────
export async function verGrupo(grupoId) {
  const r = await llamar(`/api/grupos/${grupoId}`, 'GET');
  if (!r.ok) { showToast(r.mensaje, 'error'); return; }
  const g = r.datos;
  abrirVentana(`Grupo ${g.nombre}`, `
    <p class="gr-nota">${esc_html(textoDelGrupo(g))}</p>
    <div class="gr-tabla-marco" tabindex="0" role="region" aria-label="Estudiantes del grupo ${esc_html(g.nombre)}">
      <table class="gr-tabla">
        <thead><tr><th scope="col">Estudiante</th><th scope="col">Cédula</th><th scope="col">Correo</th></tr></thead>
        <tbody>${g.lista.map(e => `<tr${e.retirado ? ' class="gr-retirado"' : ''}>
          <th scope="row">${esc_html([e.apellidos, e.nombres].filter(Boolean).join(', '))}${e.retirado ? ' <span>(retiro)</span>' : ''}</th>
          <td>${esc_html(e.cedula)}</td><td>${e.correo ? esc_html(e.correo) : '—'}</td></tr>`).join('')}</tbody>
      </table>
    </div>
    ${g.con_correo ? `<button type="button" class="btn btn-quiet btn-danger-text btn-sm" data-accion="quitarMoodle" data-arg-n="${g.id}"><i data-lucide="trash-2" class="ico-14"></i> Borrar los correos de Moodle</button>` : ''}
  `, null);
}

export async function quitarMoodle(grupoId) {
  cerrarModal($('modal-grupo'));
  const ok = await confirmar({
    titulo: '¿Borrar los correos de este grupo?',
    mensaje: 'Se borran los correos que vinieron de la exportación de Moodle. La lista se queda; puedes volver a cargarlos cuando quieras.',
    confirmar: 'Borrar los correos',
    cancelar: 'Conservarlos',
  });
  if (!ok) return;
  const r = await llamar(`/api/grupos/${grupoId}/moodle`, 'DELETE');
  if (!r.ok) { showToast(r.mensaje, 'error'); return; }
  showToast('Correos borrados', 'info');
  await cargarGrupos(materiaId);
}

export function iniciarGrupos() {
  $('grupo-archivo').addEventListener('change', alElegirArchivo);
  $('btn-gr-guardar').addEventListener('click', guardar);
  $('btn-gr-cerrar').addEventListener('click', () => cerrarModal($('modal-grupo')));
  $('btn-gr-cancelar').addEventListener('click', () => cerrarModal($('modal-grupo')));
  $('modal-grupo').addEventListener('click', e => { if (e.target === $('modal-grupo')) cerrarModal($('modal-grupo')); });
}
