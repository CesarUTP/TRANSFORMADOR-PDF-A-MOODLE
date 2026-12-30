/**
 * carga.js — subir el examen y pedir la conversión al backend
 * (incluye la lectura del progreso en vivo, que llega por NDJSON).
 */
import { apiFetch } from './api.js';
import { guardarBorradorAhora } from './borrador.js';
import { btnConvert, categoryInput, dropZone, fileIconEl, fileInput, fileNameEl, filePreview, fileSizeEl } from './dom.js';
import { reiniciarPanelPuntos } from './editor/puntos-ui.js';
import { renderEditor } from './editor/tarjetas.js';
import { estado } from './estado.js';
import { pedirClaveSiFalta } from './ui/clave.js';
import { showPanel } from './navegacion.js';
import { cierre } from './avance.js';
import { onProgressCount, onProgressQueue, onProgressStage, onUploadDone, onUploadProgress, startProgress, stopProgress } from './progreso.js';
import { autoDistributePoints } from './puntos.js';
import { leerPaso1 } from './materias.js';
import { subir } from './subida.js';
import { crearIconos, detalleDeError, formatBytes, friendlyHttpError } from './util.js';

// Los dos usos de la pantalla de carga (3.2): convertir un documento o editar un Moodle XML.
const MODOS = {
  documento: {
    titulo: 'Convierte tu documento', sub: 'Cátedra ordena las preguntas y después tú las revisas.', accept: '.pdf,.docx,.txt',
    zona: 'Arrastra tu evaluación aquí', aria: 'Elegir la evaluación: arrastra un archivo PDF, Word o TXT, o haz clic para buscarlo',
    boton: 'Procesar y convertir evaluación', icono: 'zap', pista: 'Primero elige un archivo PDF, Word o TXT.',
  },
  xml: {
    titulo: 'Edita un Moodle XML', sub: 'Se abre en el editor tal como está.', accept: '.xml',
    zona: 'Arrastra tu XML aquí', aria: 'Elegir el Moodle XML: arrastra un archivo .xml o haz clic para buscarlo',
    boton: 'Abrir en el editor', icono: 'file-code-2', pista: 'Primero elige un archivo .xml de Moodle.',
  },
};

/** Pone la pantalla de carga en «documento» o en «xml» (textos, formatos admitidos y datos que se piden). */
export function ponerModoCarga(modo) {
  estado.modoCarga = Object.hasOwn(MODOS, modo) ? modo : 'documento';
  const m = MODOS[estado.modoCarga];
  document.getElementById('upload-heading').textContent = m.titulo;
  document.getElementById('upload-sub').textContent = m.sub;
  document.getElementById('convert-hint').textContent = m.pista;
  fileInput.accept = m.accept;
  btnConvert.innerHTML = `<i data-lucide="${m.icono}" style="width:20px;height:20px;"></i> <span id="btn-convert-texto">${m.boton}</span>`;
  crearIconos(btnConvert);
  document.querySelectorAll('#panel-upload [data-modo-de]').forEach(el => { el.hidden = el.dataset.modoDe !== estado.modoCarga; });
  _marcarZona(estado.selectedFile);
}

// El aviso bajo el botón explica por qué está deshabilitado.
function _setConvertEnabled(enabled) {
  btnConvert.disabled = !enabled;
  const hint = document.getElementById('convert-hint');
  if (hint) hint.style.display = enabled ? 'none' : 'block';
}

function _dropError(msg) {
  const el = document.getElementById('drop-error');
  if (!el) return;
  el.textContent = msg || '';
  el.style.display = msg ? 'block' : 'none';
  dropZone.classList.toggle('has-error', !!msg);
}

export function showFilePreview(file) {
  _dropError('');
  estado.selectedFile = file;
  estado.disclaimerAcknowledgedFor = null;
  fileNameEl.textContent = file.name;
  fileSizeEl.textContent = formatBytes(file.size);
  const nombre = file.name.toLowerCase();
  fileIconEl.setAttribute('data-lucide', nombre.endsWith('.pdf') || nombre.endsWith('.docx') ? 'file-text' : nombre.endsWith('.xml') ? 'file-code-2' : 'file');
  crearIconos(filePreview);
  filePreview.style.display = 'flex';
  _setConvertEnabled(true);
  _marcarZona(file);
}

// La zona de carga se pinta de verde con el archivo elegido y cambia su
// texto; al quitarlo vuelve a su estado de "arrastra tu examen aquí".
function _marcarZona(file) {
  const m = MODOS[estado.modoCarga] || MODOS.documento;
  dropZone.classList.toggle('has-file', !!file);
  document.getElementById('drop-title').textContent = file ? 'Archivo listo' : m.zona;
  document.getElementById('drop-sub').textContent = file
    ? 'Arrastra otro o haz clic si quieres cambiarlo'
    : 'o haz clic para buscarlo en tu equipo';
  dropZone.setAttribute('aria-label', file
    ? `Archivo elegido: ${file.name}. Haz clic para elegir otro`
    : m.aria);
}

export function clearFile() {
  estado.selectedFile = null;
  _dropError('');
  fileInput.value = '';
  filePreview.style.display = 'none';
  _setConvertEnabled(false);
  _marcarZona(null);
}

// Envía el resultado ya parseado (de /api/parse o /api/normalize_with_ai
// — misma forma de respuesta) directo al editor, guardando los metadatos
// de la subida para el paso de generar el XML más adelante.
function goToEditorWithParsedData(parsedData, ptsVal) {
  const importado = !!parsedData.importado;
  // La categoría de un XML importado viene en el propio XML.
  if (importado && parsedData.categoria) categoryInput.value = parsedData.categoria;
  estado.currentUploadMetadata = {
    // macOS entrega los nombres en forma descompuesta (NFD): "Panamá" como
    // "Panama" + tilde suelta. Se normaliza para guardarlo y mostrarlo igual.
    filename: estado.selectedFile.name.normalize('NFC'),
    category: categoryInput.value.trim() || 'mis-preguntas',
    total_points: importado && parsedData.puntos_total ? parsedData.puntos_total : ptsVal,
    // Mis materias: dónde se guarda el examen (se elige en el paso 1; se puede cambiar al terminar).
    ...leerPaso1(),
  };
  // Puntaje inicial por pregunta: mismo reparto por peso de tipo que
  // usaba el backend hasta ahora, pero ya visible y editable en el
  // editor — el docente que no toque nada obtiene el mismo resultado
  // de siempre, sin pasos extra.
  // El PDF de esta sesión (el servidor lo conserva en memoria): habilita «Revisión con el original».
  estado.originalId = parsedData.original_id || null;
  estado.originalTipo = parsedData.original_id && parsedData.original_tipo === 'docx' ? 'docx' : null;
  // Un XML importado trae sus puntos (también los de 0) y se respetan: repartirlos de nuevo cambiaba todas las notas.
  if (!importado) autoDistributePoints(parsedData.questions, ptsVal, 'byType');
  reiniciarPanelPuntos();
  showPanel('editor', { enfocar: false });
  renderEditor(parsedData, { nuevo: true });
  document.getElementById('editor-title')?.focus({ preventScroll: true });
  // Desde este momento la revisión ya se puede retomar si algo se cierra.
  guardarBorradorAhora();
}

// La respuesta de /api/*_stream es una línea JSON por evento (etapa,
// avance, resultado o error). Este lector recibe el texto ACUMULADO de
// la respuesta cada vez que llega algo, procesa solo las líneas nuevas y
// actualiza la pantalla de carga. Devuelve el evento final, si ya llegó.
function lectorDeAvance() {
  let consumido = 0;
  let buffer = '';
  let final = null;
  const procesar = linea => {
    const line = linea.trim();
    if (!line || final) return;
    let ev;
    try { ev = JSON.parse(line); } catch (_) { return; }
    if (ev.type === 'stage') onProgressStage(ev);
    else if (ev.type === 'progress') onProgressCount(ev);
    // «En cola» (otra conversión ocupa el turno): el formato exacto lo decide
    // el backend, así que se acepta más de un nombre y, si no llega, no pasa nada.
    else if (['queued', 'queue', 'en_cola', 'waiting'].includes(ev.type)) onProgressQueue(ev);
    else if (ev.type === 'result' || ev.type === 'error') final = ev;
  };
  return {
    leer(texto) {
      buffer += texto.slice(consumido);
      consumido = texto.length;
      let nl;
      while ((nl = buffer.indexOf('\n')) >= 0) {
        procesar(buffer.slice(0, nl));
        buffer = buffer.slice(nl + 1);
      }
    },
    terminar() {
      procesar(buffer);
      buffer = '';
      return final || { type: 'error', status: 0, detail: 'La conexión con la aplicación se cortó antes de terminar. Intenta de nuevo.' };
    },
  };
}

// Un TXT en el formato de Cátedra se convierte sin IA: su clave se pide solo si el servidor dice que hace falta.
export function convierteSinClavePrevia(archivo) {
  return /\.txt$/i.test((archivo && archivo.name) || '');
}

async function runStreamingConversion(endpoint, kind, ptsVal, reintento = false) {
  // Toda conversión con IA pide antes la clave, por cualquier camino que se llegue (un TXT, después: ver arriba).
  const esTxt = convierteSinClavePrevia(estado.selectedFile);
  if (!esTxt && !(await pedirClaveSiFalta('convertir'))) return;
  showPanel('progress');
  startProgress(kind);

  const formData = new FormData();
  formData.append('file', estado.selectedFile);
  const abort = new AbortController();
  estado.conversionAbort = abort;
  const lector = lectorDeAvance();
  let datos = null;

  try {
    // Con XMLHttpRequest (no fetch) para mostrar el avance real de la
    // subida de archivos grandes antes de que empiece el procesamiento.
    const res = await subir(endpoint, formData, {
      signal: abort.signal,
      onSubida: (enviados, total) => onUploadProgress(enviados, total),
      onSubido: onUploadDone,
      onTexto: texto => { if (texto) lector.leer(texto); },
    });
    if (res.status < 200 || res.status >= 300) {
      stopProgress(false);
      let errMsg = friendlyHttpError(res.status);
      try { const json = JSON.parse(res.text); errMsg = detalleDeError(json.detail, errMsg); } catch (_) {}
      showError(errMsg);
      return;
    }
    lector.leer(res.text);
    const final = lector.terminar();
    if (final.type === 'error') {
      stopProgress(false);
      // El TXT no venía en el formato de Cátedra y no hay clave: se pide ahora y, guardada, sigue sola (una vez).
      if (esTxt && !reintento && final.status === 503) {
        const elegido = estado.selectedFile;
        if (await pedirClaveSiFalta('convertir')) {
          if (estado.selectedFile === elegido) await runStreamingConversion(endpoint, kind, ptsVal, true);
        } else {
          showPanel('upload');
        }
        return;
      }
      showError(detalleDeError(final.detail, friendlyHttpError(final.status)));
      return;
    }
    stopProgress(true);
    await cierre();                      // que se alcance a ver el cierre de la barra
    if (abort.signal.aborted) return;    // se fue a otra pantalla en ese medio segundo
    datos = final.data;
  } catch (err) {
    stopProgress(false);
    if (err.name === 'AbortError') return; // cancelado a propósito
    const detalle = err.sinConexion ? '' : ` (Detalle: ${err.message})`;
    showError(`No se pudo conectar con la aplicación. Ciérrala y vuelve a abrirla; si sigue igual, reinicia el equipo.${detalle}`, 'upload', 'Sin conexión con la aplicación');
    return;
  } finally {
    if (estado.conversionAbort === abort) estado.conversionAbort = null;
  }

  // La lectura ya salió bien. Dibujar la revisión es un paso APARTE: si esto
  // falla no es un problema de conexión (antes compartía el try de la red y
  // se mostraba como «No se pudo conectar…»).
  try {
    goToEditorWithParsedData(datos, ptsVal);
  } catch (err) {
    showError(`Se leyó la evaluación pero no se pudo abrir el editor (${err && err.message ? err.message : 'error desconocido'}). Vuelve a intentarlo; si sigue igual, cierra y abre la aplicación.`, 'upload', 'No se pudo abrir el editor');
  }
}

// "Cancelar y volver" en la pantalla de progreso: corta la espera y deja
// al docente en el paso 1 con el mismo archivo ya elegido.
export function cancelConversion() {
  if (estado.conversionAbort) estado.conversionAbort.abort();
  estado.conversionAbort = null;
  stopProgress(false);
  showPanel('upload');
}

// Conversion Step 1: Parse
export function runConversion(ptsVal, kind = 'text') {
  return runStreamingConversion('/api/parse_stream', kind, ptsVal);
}

// Importar un Moodle XML existente (2.0): sin IA, sin cuota y casi instantáneo, así que no usa
// la pantalla de progreso. El resultado entra al editor como cualquier conversión.
export async function runImportXml(ptsVal) {
  const formData = new FormData();
  formData.append('file', estado.selectedFile);
  let datos = null;
  try {
    const res = await apiFetch('/api/importar_xml', { method: 'POST', body: formData });
    const json = await res.json().catch(() => ({}));
    if (!res.ok) {
      showError(detalleDeError(json.detail, friendlyHttpError(res.status)), 'upload', 'No se pudo abrir el XML');
      return;
    }
    datos = json;
  } catch (err) {
    showError('No se pudo conectar con la aplicación. Ciérrala y vuelve a abrirla; si sigue igual, reinicia el equipo.', 'upload', 'Sin conexión con la aplicación');
    return;
  }
  try {
    goToEditorWithParsedData(datos, ptsVal);
  } catch (err) {
    showError(`Se leyó el XML pero no se pudo abrir el editor (${err && err.message ? err.message : 'error desconocido'}).`, 'upload', 'No se pudo abrir el editor');
  }
}

// Alternativa in-app al flujo externo de "copia este prompt y pégalo en
// tu IA": renderiza el documento completo y deja que Gemini lo lea
// visualmente (ver /api/normalize_with_ai) — tarda más que una
// conversión normal porque manda todas las páginas, no solo las que
// tienen imágenes detectadas.
export function runNormalizeWithAI(ptsVal) {
  return runStreamingConversion('/api/normalize_with_ai_stream', 'normalize', ptsVal);
}

export function handleFileSelected(file) {
  const ext = file.name.split('.').pop().toLowerCase();
  if (!['pdf', 'docx', 'txt', 'xml'].includes(ext)) {
    // Aviso en la misma zona de carga, sin sacar al docente del paso 1.
    fileInput.value = '';
    // Un .doc (Word antiguo) no es un .docx: se explica cómo convertirlo.
    _dropError(ext === 'doc'
      ? `“${file.name}” es de una versión antigua de Word. Ábrelo en Word y guárdalo como .docx.`
      : `“${file.name}” no es un PDF, Word, TXT ni Moodle XML. Elige un archivo ${estado.modoCarga === 'xml' ? '.xml' : '.pdf, .docx o .txt'}.`);
    return;
  }
  // Si el archivo es del otro camino (un XML al convertir, o un documento al editar un XML), se pasa a ese.
  const modo = ext === 'xml' ? 'xml' : 'documento';
  if (modo !== estado.modoCarga) ponerModoCarga(modo);
  showFilePreview(file);
}

// Error Handler. El título dice QUÉ falló (antes siempre era "Error en el
// Procesamiento") y el botón, a dónde vuelve.
export function showError(msg, returnTo = 'upload', title = null) {
  estado.errorReturnPanel = returnTo;
  document.getElementById('error-title').textContent = title
    || (returnTo === 'editor' ? 'No se pudo generar el XML' : 'No se pudo leer la evaluación');
  document.getElementById('btn-reset-error-label').textContent = returnTo === 'editor'
    ? 'Volver al editor'
    : 'Volver e intentar de nuevo';
  showPanel('error');
  const errorMessage = document.getElementById('error-message');
  const ocrHint = document.getElementById('error-ocr-hint');
  errorMessage.innerHTML = '';

  let textContent = '';
  if (typeof msg === 'object' && msg !== null && msg.errors) {
    const p = document.createElement('p');
    p.style.fontWeight = '700';
    p.textContent = msg.message || 'Se detectaron errores en la estructura de la evaluación:';
    errorMessage.appendChild(p);
    const ul = document.createElement('ul');
    ul.style.paddingLeft = '18px';
    ul.style.marginTop = '6px';
    msg.errors.forEach(err => {
      const li = document.createElement('li');
      li.textContent = err;
      ul.appendChild(li);
      textContent += ' ' + err;
    });
    errorMessage.appendChild(ul);
  } else {
    errorMessage.textContent = String(msg);
    textContent = String(msg);
  }

  // «Leer con IA» solo existe para PDF (un Word o TXT ya es texto).
  const esPdf = /\.pdf$/i.test(estado.selectedFile?.name || '');
  const isOcr = esPdf && /escaneado|texto legible|sin texto|ocr/i.test(textContent);
  ocrHint.style.display = isOcr ? 'block' : 'none';
  if (isOcr) crearIconos(ocrHint);
}
