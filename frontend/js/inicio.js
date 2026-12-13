/**
 * inicio.js — la pantalla «¿Cómo quieres empezar?» (3.2): convertir un documento, escribir un examen desde cero
 * o abrir un Moodle XML. Soltar un archivo sobre ella lleva directo a su camino.
 */
import { abrirEnEditor, confirmarReemplazo, guardarBorradorAhora, mostrarAvisoBorrador } from './borrador.js';
import { confirmar } from './ui/confirmar.js';
import { clearFile, handleFileSelected, ponerModoCarga } from './carga.js';
import { metaDesdeCero } from './editor/nuevo-logica.js';
import { estado } from './estado.js';
import { leerPaso1 } from './materias.js';
import { showPanel, resetAll } from './navegacion.js';

function irACarga(modo) {
  clearFile();
  ponerModoCarga(modo);
  showPanel('upload');
}

export const empezarConDocumento = () => irACarga('documento');
export const empezarConXml = () => irACarga('xml');

export function volverAlInicio() {
  clearFile();
  showPanel('inicio');
}

/** «Volver» desde el editor: pregunta siempre, y dice qué pasa con el trabajo (queda guardado, o no hay qué guardar). */
export async function salirDelEditor() {
  const preguntas = document.querySelectorAll('#editor-questions-container .editor-card').length;
  const guardado = guardarBorradorAhora();
  const mensaje = guardado === 'todo'
    ? 'Tu trabajo queda guardado en este equipo: en el inicio podrás seguir donde lo dejaste.'
    : guardado === 'sin-imagenes'
      ? 'Las preguntas quedan guardadas en este equipo, pero sin sus imágenes: no caben.'
      : preguntas
        ? 'No se pudo guardar en este equipo: si sales, se pierde lo que no hayas convertido a XML.'
        : 'Todavía no hay preguntas: lo que hayas escrito en los datos de la evaluación se pierde.';
  const ok = await confirmar({
    titulo: '¿Salir del editor?', mensaje, confirmar: 'Salir', cancelar: 'Seguir editando',
    peligro: guardado !== 'todo' && preguntas > 0,
  });
  if (!ok) return;
  resetAll();
  mostrarAvisoBorrador();
}

/** Directo al editor, con un examen vacío. Si hay una revisión a medias, se pregunta antes de reemplazarla. */
export async function empezarDesdeCero() {
  if (!(await confirmarReemplazo('en cuanto agregues la primera pregunta de la evaluación nueva'))) return;
  clearFile();
  estado.downloadBlob = null;
  estado.downloadFilename = '';
  estado.exportable = null;
  estado.historialId = null;
  // La materia que estuviera elegida (por ejemplo, al llegar desde «Mis materias») acompaña al examen nuevo.
  abrirEnEditor(metaDesdeCero({ materia_id: leerPaso1().materia_id }), { questions: [], answer_key: {} });
}

export function iniciarInicio() {
  const panel = document.getElementById('panel-inicio');
  const conArchivos = e => [...(e.dataTransfer?.types || [])].includes('Files');
  panel.addEventListener('dragover', e => {
    if (!conArchivos(e)) return;
    e.preventDefault();
    panel.classList.add('arrastrando');
  });
  panel.addEventListener('dragleave', e => {
    if (!panel.contains(e.relatedTarget)) panel.classList.remove('arrastrando');
  });
  panel.addEventListener('drop', e => {
    if (!conArchivos(e)) return;
    e.preventDefault();
    panel.classList.remove('arrastrando');
    const archivo = e.dataTransfer.files[0];
    if (!archivo) return;
    irACarga(/\.xml$/i.test(archivo.name) ? 'xml' : 'documento');
    handleFileSelected(archivo);
  });
}
