/**
 * app.js — punto de entrada: conecta los eventos de la página.
 * 
 * Los botones que se dibujan como HTML no llevan onclick="…" (la política
 * de seguridad de la página prohíbe el JS en línea): llevan
 * data-accion="nombre" y un solo oyente, aquí, llama a la función.
 */

// Primero: lee el token de la URL antes de que nada la toque (ver api.js).
import './api.js';
import { borrarBorrador, confirmarReemplazo, guardarBorrador, guardarBorradorAhora, mostrarAvisoBorrador, retomarBorrador } from './borrador.js';
import { cancelConversion, clearFile, convierteSinClavePrevia, handleFileSelected, runConversion, runImportXml, runNormalizeWithAI } from './carga.js';
import { aiPromptText, btnConvert, btnCopyPrompt, btnRemoveFile, copyIcon, copyLabel, dropZone, fileInput, modalDisclaimer, modalHelp, modalTabs, pointsError, pointsInput } from './dom.js';
import { clozeAddOption, clozeDarOpciones, clozeEscribir, clozeInsertBlank, clozeRemoveBlank, clozeRemoveOption, clozeToggleMulti } from './editor/cloze.js';
import { refreshFilterChips, selectFilter, toggleFilterMenu } from './editor/filtros.js';
import { sugerirRespuesta } from './editor/sugerencias.js';
import { abrirMasConCato, escribirRetroalimentaciones, mejorarOpciones, revisarClave, toggleCatoMenu } from './editor/cato-editor.js';
import { alternarTarjeta, alternarTodas, registrarPlegado } from './editor/plegado.js';
import { registrarCamposRicos } from './editor/campo-rico.js';
import { agregarElemento, bajarElemento, fijarOrden, quitarElemento, registrarOrdenar, subirElemento } from './editor/ordenar.js';
import { iniciarBarraFormato } from './editor/barra-formato.js';
import { buildReviewRail, closeRailGrid, jumpRelative, jumpToNextFlagged, scheduleIssuesRefresh, toggleRailGrid } from './editor/panel.js';
import { iniciarPanelesDeLaCinta, toggleAddQuestionMenu } from './editor/paneles.js';
import { registrarBuscar, reemplazarTodo, toggleBuscar, verSiguienteCoincidencia } from './editor/buscar.js';
import { applyPointsDistribution, setPointsToolMode, togglePointsToolMenu, updatePointsAssignedLabel, actualizarVistaPorTipo } from './editor/puntos-ui.js';
import { agregarImagen, iniciarArrastreImagenes, imagenElegida } from './editor/imagenes.js';
import { addMatchingPairRow, addMatchingDistractorRow, agregarOpcion, notaVariasCorrectas, addNewQuestion, changeQuestionType, deleteQuestionCard, generarRetroalimentacion, mejorarEnunciado, quitarOpcion, recoverSkippedQuestion, removeMatchingPairRow, renderEditor, syncParseResultFromDOM } from './editor/tarjetas.js';
import { alternarDatos, iniciarDatosExamen } from './editor/datos-examen.js';
import { iniciarOtraIA } from './ui/otra-ia.js';
import { empezarConDocumento, empezarConXml, empezarDesdeCero, iniciarInicio, salirDelEditor, volverAlInicio } from './inicio.js';
import { estado, suscribir } from './estado.js';
import { registrarActividad } from './api.js';
import { NOMBRE_SIN_TITULO } from './editor/nuevo-logica.js';
import { abrirCatedraIA } from './ui/catedra-ia.js';
import { activarCompartido, agregarEnCompartido, cambiarRangoCompartido, nuevoCompartido, plegarCompartido, quitarCompartido, quitarCompartidoPendiente, registrarCompartidos, terminarCompartido, usarCompartidoEn } from './editor/compartido.js';
import { bajarGrupo, bajarPregunta, duplicarTarjeta, subirGrupo, subirPregunta } from './editor/orden.js';
import { abrirAsistente, abrirBiblioteca, abrirMateria, abrirSinMateria, abrirTodos, bibliotecaRaiz, borrarElegidos, borrarExamenDeLista, descargarExamen, editarMateria, elegirTodos, escapeEnBiblioteca, guardarOrganizar, iniciarBiblioteca, marcarExamen, moverElegidos, nuevaMateria, nuevoExamenEnMateria, organizarExamen, quitarSeleccion, reabrirExamen } from './biblioteca.js';
import { exportarPdfHistorial } from './historial.js';
import { iniciarMaterias } from './materias.js';
import { borrarGrupos, iniciarGrupos, marcarGrupo, quitarMoodle, subirLista, subirMoodle, verGrupo } from './grupos.js';
import { iniciarAsistente } from './ui/asistente.js';
import { hayTourActivo, iniciarTour } from './ui/tour.js';
import { borrarPerfilEnc, duplicarPerfilEnc, editarPerfilEnc, iniciarPerfil, nuevoPerfilEnc, predeterminadoPerfilEnc } from './perfil.js';
import { confirmDiscardReview, resetAll, showPanel } from './navegacion.js';
import { calcularExigencia, generateXml, saveFileToUser } from './resultado.js';
import { abrirAcerca } from './ui/acerca.js';
import { abrirExportarPdf, iniciarExportarPdf } from './ui/exportar-pdf.js';
import { iniciarOriginal, verOriginal } from './ui/original.js';
import { avisarSiHayVersionNueva } from './ui/actualizacion.js';
import { pedirClaveSiFalta, revisarClaveAlIniciar } from './ui/clave.js';
import { confirmar, cerrarConfirmacion } from './ui/confirmar.js';
import { cerrarModal, closeDisclaimer, closeHelp, fileFingerprint, modalActivo, onTabKeydown, openDisclaimer, openHelp, switchTab } from './ui/modales.js';
import { applyTheme, temaInicial } from './ui/tema.js';
import { barraDeSubida, subir } from './subida.js';
import { showToast } from './ui/toast.js';
import { crearIconos } from './util.js';
import { leerPuntos } from './puntos.js';

// ── Vistas que se actualizan solas cuando cambia el examen ──────────────
// Añadir, borrar o repartir puntos solo tiene que llamar a notificar():
// desde aquí se redibujan los chips de filtro (que a su vez refrescan el
// mapa de preguntas) y el contador "X / Y pts".
suscribir(() => {
  refreshFilterChips();
  updatePointsAssignedLabel();
  actualizarVistaPorTipo();
  guardarBorrador();
});

// ── Acciones de los botones dibujados como HTML ──────────────────────────
// data-accion="nombre" (clic) o data-accion-cambio="nombre" (change) llama a
// ACCIONES[nombre] con: data-arg (texto), data-arg-n (número), data-este (el
// propio elemento) o nada. Solo las funciones de esta lista: un atributo
// inyectado no puede llamar a otra cosa.
const ACCIONES = { alternarDatos, reemplazarTodo, toggleBuscar, verSiguienteCoincidencia, borrarGrupos, marcarGrupo, quitarMoodle, subirLista, subirMoodle, verGrupo, abrirCatedraIA, abrirMasConCato, calcularExigencia, escribirRetroalimentaciones, mejorarOpciones, revisarClave, toggleCatoMenu, agregarOpcion, quitarOpcion, empezarConDocumento, empezarConXml, empezarDesdeCero, volverAlInicio, salirDelEditor, bajarGrupo, bajarPregunta, duplicarTarjeta, subirGrupo, subirPregunta, cambiarRangoCompartido, activarCompartido, agregarEnCompartido, nuevoCompartido, plegarCompartido, quitarCompartido, quitarCompartidoPendiente, terminarCompartido, usarCompartidoEn, iniciarTour, borrarPerfilEnc, duplicarPerfilEnc, editarPerfilEnc, nuevoPerfilEnc, predeterminadoPerfilEnc, borrarElegidos, elegirTodos, abrirAsistente, abrirBiblioteca, abrirMateria, abrirSinMateria, abrirTodos, bibliotecaRaiz, borrarExamenDeLista, descargarExamen, editarMateria, guardarOrganizar, marcarExamen, moverElegidos, nuevaMateria, nuevoExamenEnMateria, organizarExamen, quitarSeleccion, reabrirExamen, abrirExportarPdf, exportarPdfHistorial, sugerirRespuesta, verOriginal, alternarTarjeta, alternarTodas, addMatchingPairRow, addMatchingDistractorRow, agregarElemento, quitarElemento, subirElemento, bajarElemento, fijarOrden, notaVariasCorrectas, agregarImagen, imagenElegida, mejorarEnunciado, addNewQuestion, applyPointsDistribution, changeQuestionType, clozeAddOption, clozeDarOpciones, clozeEscribir, clozeInsertBlank, clozeRemoveBlank, clozeRemoveOption, clozeToggleMulti, confirmDiscardReview, deleteQuestionCard, generarRetroalimentacion, generateXml, jumpToNextFlagged, openHelp, recoverSkippedQuestion, removeMatchingPairRow, resetAll, selectFilter, setPointsToolMode, toggleAddQuestionMenu, toggleFilterMenu, togglePointsToolMenu, toggleRailGrid };

function _ejecutarAccion(el, nombre) {
  if (!Object.hasOwn(ACCIONES, nombre)) return;
  const d = el.dataset;
  const args = d.arg !== undefined ? [d.arg]
    : d.argN !== undefined ? [Number(d.argN)]
    : d.este !== undefined ? [el]
    : [];
  ACCIONES[nombre](...args);
}

document.addEventListener('click', e => {
  const el = e.target.closest('[data-accion]');
  if (el && !el.disabled) _ejecutarAccion(el, el.dataset.accion);
});
document.addEventListener('change', e => {
  const el = e.target.closest('[data-accion-cambio]');
  if (el) _ejecutarAccion(el, el.dataset.accionCambio);
});

// Init Lucide Icons
lucide.createIcons();

// La app abre en el modo con que se cerró (claro la primera vez), el mismo de la pantalla de arranque. No sigue el
// tema del sistema. El botón lo cambia y lo recuerda.
applyTheme(temaInicial() === 'oscuro', { guardar: false });

// ¿Quedó una revisión a medias la última vez? Se ofrece retomarla.
mostrarAvisoBorrador();

// La clave de Gemini no se pide al abrir, sino cuando algo la necesita; aquí solo se mira para avisarlo en el inicio.
revisarClaveAlIniciar();
// Unos segundos después, sin estorbar el arranque: ¿hay versión nueva?
setTimeout(avisarSiHayVersionNueva, 4000);
document.getElementById('btn-acerca').addEventListener('click', abrirAcerca);
// Para el consumo de la IA: el mismo nombre con que se convirtió y se guarda; sin nombre todavía, su tipo de actividad.
registrarActividad(() => {
  const m = estado.currentUploadMetadata;
  return (m?.filename === NOMBRE_SIN_TITULO ? m.actividad : m?.filename) || '';
});
document.getElementById('btn-draft-resume').addEventListener('click', retomarBorrador);
document.getElementById('btn-draft-discard').addEventListener('click', () => {
  borrarBorrador();
  showToast('Evaluación sin terminar descartada', 'info');
  document.getElementById('inicio-documento').focus();
});

document.getElementById('theme-toggle-btn').addEventListener('click', () => {
  applyTheme(document.documentElement.getAttribute('data-theme') !== 'dark');
});

document.getElementById('btn-help').addEventListener('click', () => openHelp('about'));

document.getElementById('btn-close-modal').addEventListener('click', closeHelp);

modalHelp.addEventListener('click', e => { if (e.target === modalHelp) closeHelp(); });

// Escape cierra el modal de más arriba (el que tiene el foco), sea cual
// sea: Guía, Mis materias, aviso de imágenes o confirmación.
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (hayTourActivo()) return;   // Escape cierra el recorrido (lo hace driver.js), no la ventana de debajo
  const activo = modalActivo();
  if (!activo) return;
  e.preventDefault();
  if (activo.id === 'modal-confirm') cerrarConfirmacion();
  else if (activo.id === 'vista-materias') escapeEnBiblioteca();   // dentro de una materia sube un nivel
  else cerrarModal(activo);
});

modalTabs.forEach(tab => {
  tab.addEventListener('click', () => switchTab(tab.dataset.tab));
  tab.addEventListener('keydown', onTabKeydown);
});

iniciarOtraIA();
btnCopyPrompt.addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(aiPromptText.textContent);
    copyLabel.textContent = 'Copiado';
    copyIcon.setAttribute('data-lucide', 'check');
    crearIconos(btnCopyPrompt);
    setTimeout(() => {
      copyLabel.textContent = 'Copiar instrucciones';
      copyIcon.setAttribute('data-lucide', 'copy');
      crearIconos(btnCopyPrompt);
    }, 2500);
  } catch (_) {
    showToast('No se pudo copiar: selecciona el texto y cópialo a mano', 'error');
  }
});

// Cada edición en el editor revisa las preguntas incompletas y guarda
// el borrador (ambos con un pequeño retraso). Un clic solo cuenta si cae en
// un botón o control (agregar/quitar una opción, una pareja…: cambian las
// tarjetas sin disparar «input»); hacer clic en un texto para ponerle el
// cursor no cambia nada y no debe recalcular.
['input', 'change', 'click'].forEach(evt => {
  document.addEventListener(evt, e => {
    const t = e.target;
    if (!t || !t.closest || !t.closest('#editor-questions-container, #cinta-paneles')) return;
    if (evt === 'click' && !t.closest('button, [data-accion], label, summary')) return;
    scheduleIssuesRefresh();
    if (evt !== 'click') guardarBorrador();
  }, true);
});

// La altura del header cambia con el ancho: al redimensionar se
// recoloca el panel de revisión (con un cuadro de retraso).
let _resizeRaf = 0;
window.addEventListener('resize', () => {
  if (!document.body.classList.contains('editor-active')) return;
  cancelAnimationFrame(_resizeRaf);
  _resizeRaf = requestAnimationFrame(buildReviewRail);
});

// En pantallas angostas la grilla abierta se cierra con Escape o con un
// clic fuera del panel, como cualquier menú desplegable.
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape' || modalActivo()) return;
  closeRailGrid();
});

document.addEventListener('click', e => {
  const rail = document.getElementById('review-rail');
  if (rail?.classList.contains('grid-open') && !rail.contains(e.target)) closeRailGrid();
});

// Atajos del editor (la lista está en la Guía → Revisión, «¿Cómo reviso?»):
// J / K siguiente / anterior, I siguiente incompleta, R siguiente para
// revisar, ? abre la Guía en esa pestaña. Solo cuando no se está
// escribiendo en un campo ni hay un modal abierto, y se pueden apagar en la
// Guía (WCAG 2.1.4: quien dicta con la voz los activa sin querer).
const CLAVE_ATAJOS = 'conversor.atajos';
const casillaAtajos = document.getElementById('atajos-activos');
try { casillaAtajos.checked = localStorage.getItem(CLAVE_ATAJOS) !== 'no'; } catch (_) { /* sin almacenamiento: encendidos */ }
casillaAtajos.addEventListener('change', () => {
  try { localStorage.setItem(CLAVE_ATAJOS, casillaAtajos.checked ? 'si' : 'no'); } catch (_) { /* vale hasta cerrar */ }
});

document.addEventListener('keydown', e => {
  if (!casillaAtajos.checked) return;
  if (!document.body.classList.contains('editor-active') || modalActivo() || hayTourActivo()) return;
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const t = e.target;
  if (t.closest && t.closest('input, textarea, select, [contenteditable="true"]')) return;
  if (e.key === '?') { e.preventDefault(); openHelp('review'); return; }
  const k = e.key.toLowerCase();
  if (k === 'j') { e.preventDefault(); jumpRelative(1); }
  else if (k === 'k') { e.preventDefault(); jumpRelative(-1); }
  else if (k === 'i') { e.preventDefault(); jumpToNextFlagged('incomplete'); }
  else if (k === 'r') { e.preventDefault(); jumpToNextFlagged('review'); }
});

// Si se cierra o recarga la ventana a mitad de la revisión, el borrador
// se guarda al instante (sin esperar el retraso).
window.addEventListener('pagehide', () => {
  if (document.body.classList.contains('editor-active')) guardarBorradorAhora();
});

iniciarArrastreImagenes(document.getElementById('editor-questions-container'));
registrarCompartidos(document.getElementById('editor-questions-container'));
registrarPlegado(document.getElementById('editor-questions-container'));
registrarBuscar(document.getElementById('cinta-paneles'));
iniciarPanelesDeLaCinta();
registrarOrdenar(document.getElementById('editor-questions-container'));
registrarCamposRicos(document.getElementById('editor-questions-container'));
iniciarBarraFormato();
iniciarOriginal();
iniciarExportarPdf();

document.getElementById('editor-questions-container').addEventListener('input', e => {
  if (e.target.classList.contains('q-points')) {
    // Un punto escrito a mano manda: ya no se reparten solos.
    if (estado.currentUploadMetadata) estado.currentUploadMetadata.reparto_auto = false;
    updatePointsAssignedLabel();
  }
});
document.getElementById('cinta-paneles').addEventListener('input', e => {
  if (e.target.classList.contains('points-type-input')) {
    e.target.dataset.escrito = '1';
    actualizarVistaPorTipo();
  }
});

document.getElementById('btn-close-disclaimer').addEventListener('click', closeDisclaimer);

document.getElementById('btn-disclaimer-cancel').addEventListener('click', closeDisclaimer);

modalDisclaimer.addEventListener('click', e => { if (e.target === modalDisclaimer) closeDisclaimer(); });

document.getElementById('btn-disclaimer-continue').addEventListener('click', () => {
  estado.disclaimerAcknowledgedFor = fileFingerprint(estado.selectedFile);
  closeDisclaimer();
  runConversion(estado.pendingConversionPoints, 'images');
});

document.getElementById('btn-error-normalize').addEventListener('click', () => {
  const ptsVal = leerPuntos(pointsInput.value) || 100;
  runNormalizeWithAI(ptsVal);
});

// El puntaje se comprueba al salir del campo (no mientras se escribe) y otra vez al convertir. El aviso se quita en
// cuanto lo escrito vale.
function puntajeValido() {
  const pts = leerPuntos(pointsInput.value) ?? NaN;
  const vale = pts > 0;
  pointsError.style.display = vale ? 'none' : 'block';
  if (vale) pointsInput.removeAttribute('aria-invalid'); else pointsInput.setAttribute('aria-invalid', 'true');
  return vale;
}
pointsInput.addEventListener('change', puntajeValido);
pointsInput.addEventListener('input', () => { if (pointsInput.hasAttribute('aria-invalid') && leerPuntos(pointsInput.value) > 0) puntajeValido(); });

btnConvert.addEventListener('click', async () => {
  if (!estado.selectedFile) return;
  const elegido = estado.selectedFile;
  if (!(await confirmarReemplazo())) return;
  if (estado.selectedFile !== elegido) return;
  // Un XML de Moodle se abre tal cual (sin IA ni aviso de imágenes); sus puntos vienen en el XML.
  if (/\.xml$/i.test(estado.selectedFile.name)) {
    btnConvert.disabled = true;
    try { await runImportXml(leerPuntos(pointsInput.value) || 100); } finally { btnConvert.disabled = !estado.selectedFile; }
    return;
  }
  if (!puntajeValido()) { pointsInput.focus(); return; }
  const ptsVal = leerPuntos(pointsInput.value);
  // Sin clave de Gemini se pide ahora, antes de subir nada; al guardarla la conversión sigue sola. Un TXT puede no
  // necesitarla (formato de Cátedra): se pide después, si hace falta (carga.js).
  if (!convierteSinClavePrevia(estado.selectedFile)
      && (!(await pedirClaveSiFalta('convertir')) || estado.selectedFile !== elegido)) return;

  // Aviso previo de "caso especial" (imágenes incrustadas: código en
  // captura, marcas de respuesta solo por color) — solo para PDF, y
  // solo si el usuario no lo confirmó ya para este mismo archivo. Se
  // muestra ANTES de arrancar el procesamiento pesado para que el
  // usuario decida si prefiere normalizar el documento con el Prompt IA
  // de la guía antes de continuar.
  const fp = fileFingerprint(estado.selectedFile);
  if (/\.(pdf|docx|txt)$/i.test(estado.selectedFile.name) && estado.disclaimerAcknowledgedFor !== fp) {
    // Este chequeo sube el PDF entero: con archivos grandes tarda, así
    // que el botón se bloquea (sin doble clic) y bajo el nombre del
    // archivo aparece una barra con el avance real de la subida.
    const archivo = estado.selectedFile;
    // Si mientras se revisa el docente cambia de archivo o se va a otra pantalla, no se convierte nada.
    const sigueIgual = () => estado.selectedFile === archivo && estado.panel === 'upload';
    const barra = barraDeSubida(estado.selectedFile);
    const labelOriginal = btnConvert.innerHTML;
    btnConvert.disabled = true;
    btnConvert.setAttribute('aria-busy', 'true');
    btnConvert.innerHTML = '<i data-lucide="loader-2" style="width:20px;height:20px;animation:spinSlow 0.8s linear infinite;"></i> Revisando el archivo…';
    crearIconos(btnConvert);
    try {
      const checkForm = new FormData();
      checkForm.append('file', estado.selectedFile);
      const checkRes = await subir('/api/check_special_cases', checkForm, {
        onSubida: (enviados, total) => barra.progreso(enviados, total),
        onSubido: () => barra.revisando(),
      });
      if (checkRes.status === 200) {
        const checkData = JSON.parse(checkRes.text);
        await barra.cerrar();
        // Un libro o material de estudio no es una evaluación: se detiene y decide el docente (sin gastar la clave).
        if (checkData.material && sigueIgual()) {
          barra.fin();      // el archivo ya se revisó: detrás de la pregunta no sigue contando
          const seguir = await confirmar({
            titulo: 'Esto no parece una evaluación',
            mensaje: `${checkData.material} Cátedra convierte evaluaciones; de un material de estudio saldrían preguntas que no pensabas poner.`,
            confirmar: 'Convertir de todos modos',
            cancelar: 'Elegir otro archivo',
          });
          if (!sigueIgual()) return;
          if (!seguir) { clearFile(); dropZone.focus(); return; }
        }
        if (checkData.has_special_images && sigueIgual()) {
          estado.pendingConversionPoints = ptsVal;
          openDisclaimer();
          return;
        }
      }
    } catch (_) {
      // Si el chequeo previo falla (p. ej. sin conexión momentánea), no
      // bloqueamos la conversión por esto: se omite el aviso y se
      // procede directo, igual que antes de que existiera este chequeo.
    } finally {
      barra.fin();
      btnConvert.innerHTML = labelOriginal;
      btnConvert.removeAttribute('aria-busy');
      btnConvert.disabled = !estado.selectedFile;
      crearIconos(btnConvert);
    }
    if (!sigueIgual()) return;
  }

  await runConversion(ptsVal);
});

// Las dos formas de empezar sin convertir nada: soltar un archivo en el inicio y los datos de un examen nuevo.
iniciarInicio();
iniciarDatosExamen({
  alCambiarTotal: () => {
    syncParseResultFromDOM();
    renderEditor(estado.currentParseResult);
  },
});

// Mis materias (la biblioteca) y el selector de materia del paso 1.
iniciarMaterias();
iniciarBiblioteca();
iniciarGrupos();
// Mi perfil: tus datos y tus perfiles de encabezado (el ícono de la cabecera).
iniciarPerfil();
// El profe de la esquina: ofrece el recorrido guiado de cada pantalla (ui/asistente.js).
iniciarAsistente();

// El launcher avisa con «?otra=1»: otra ventana de Cátedra tiene el puerto de siempre, y ahí están el borrador y los ajustes.
if (new URLSearchParams(location.search).has('otra')) {
  showToast('Cátedra ya está abierta en otra ventana. Tu borrador y tus ajustes están en aquella.', 'info',
    { accion: { texto: 'Entendido', alPulsar: () => null } });
}

document.getElementById('btn-cancel-progress').addEventListener('click', cancelConversion);

// Dropzone Events
dropZone.addEventListener('click', () => fileInput.click());

dropZone.addEventListener('keydown', e => {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); }
});

dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('drag-over'); });

dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));

dropZone.addEventListener('drop', e => {
  e.preventDefault();
  dropZone.classList.remove('drag-over');
  if (e.dataTransfer.files[0]) handleFileSelected(e.dataTransfer.files[0]);
});

fileInput.addEventListener('change', () => { if (fileInput.files[0]) handleFileSelected(fileInput.files[0]); });

btnRemoveFile.addEventListener('click', e => { e.stopPropagation(); clearFile(); dropZone.focus(); });

document.getElementById('btn-download').addEventListener('click', async () => {
  if (!estado.downloadBlob) return;
  const saved = await saveFileToUser(estado.downloadBlob, estado.downloadFilename, 'XML guardado en tu equipo');
  if (saved) document.getElementById('btn-download-label').textContent = 'Descargar otra vez';
});

// Volver a la revisión desde la pantalla final: el editor sigue intacto
// (solo estaba oculto), así que se puede corregir y generar de nuevo.
document.getElementById('btn-back-to-review').addEventListener('click', () => {
  showPanel('editor');
  buildReviewRail();
});

// Reset Handlers
document.getElementById('btn-reset-success').addEventListener('click', () => {
  resetAll();
  mostrarAvisoBorrador();
});

document.getElementById('btn-reset-error').addEventListener('click', () => {
  if (estado.errorReturnPanel === 'editor') {
    // El error vino de generar el XML: el trabajo del docente sigue
    // intacto en el editor, así que se vuelve ahí.
    showPanel('editor');
    buildReviewRail();
  } else {
    // Error leyendo el archivo: se vuelve al paso 1 CONSERVANDO el
    // archivo elegido (antes había que buscarlo de nuevo).
    showPanel('upload');
  }
});
