// reporte.js — la página del botón «Descargar reporte» del correo. Las notas vienen en el «#» del enlace (el navegador
// no lo envía a ningún servidor) y aquí se arman los archivos con el mismo código del teléfono.
import { crearArchivo } from './archivos.js';
import { descomprimir } from './enlace.js';
import { expandir, paraMoodle } from './informe.js';

const $ = (id) => document.getElementById(id);
let reporte = null;

function descargar({ nombre, mime, bytes }) {
  const url = URL.createObjectURL(new File([bytes], nombre, { type: mime }));
  const enlace = Object.assign(document.createElement('a'), { href: url, download: nombre });
  document.body.append(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  $('estado').textContent = `Se descargó «${nombre}».`;
}

async function abrir() {
  $('reporte').hidden = true;
  reporte = null;
  try {
    const dato = /^#r=(.+)$/.exec(location.hash)?.[1];
    reporte = expandir(await descomprimir(dato || '', 60000, 1500000));
  } catch {
    $('estado').textContent = 'Este enlace está incompleto o no es un reporte. Usa los archivos adjuntos del correo.';
    return;
  }
  const { informe } = reporte;
  const conNota = informe.filas.filter((f) => f.estado === 'aprobada').length;
  $('titulo').textContent = informe.titulo;
  $('detalle').textContent = [informe.grupo, informe.fecha].filter(Boolean).join(' · ');
  $('resumen').textContent = `${conNota} de ${informe.filas.length} con nota, sobre ${informe.sobre}.`;
  $('para-moodle').hidden = $('como-moodle').hidden = !paraMoodle(informe).van.length;
  $('estado').textContent = '';
  $('reporte').hidden = false;
}

document.addEventListener('click', (ev) => {
  const tipo = ev.target.closest('[data-tipo]')?.dataset.tipo;
  if (tipo && reporte) descargar(crearArchivo(tipo, reporte.informe, reporte.columna || reporte.informe.titulo));
});
window.addEventListener('hashchange', abrir);
abrir();
