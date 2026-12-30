/**
 * subida.js — enviar el archivo al conversor informando cuánto se subió.
 *
 * fetch() no dice cuánto del archivo ya se envió; XMLHttpRequest sí
 * (xhr.upload.onprogress). Con un PDF de varios MB eso permite mostrar
 * una barra real ("12,3 de 24,0 MB") en vez de una pantalla quieta.
 * También va entregando la respuesta a medida que llega (onTexto), que
 * es lo que usa la lectura del avance en vivo (NDJSON).
 */
import { CABECERA_TOKEN, TOKEN } from './api.js';
import { cierre, crearBarra } from './avance.js';
import { ETAPAS, avanceEnTramo } from './avance-logica.js';
import { formatBytes } from './util.js';

/**
 * Envía `formData` por POST a `url`.
 *   onSubida(enviados, total)  — avance de la subida del archivo
 *   onSubido()                 — el archivo terminó de subir (el servidor ya trabaja)
 *   onTexto(textoAcumulado)    — la respuesta, a medida que llega
 *   signal                     — AbortController.signal para cancelar
 * Resuelve con { status, text }. Si se cancela, rechaza con un error
 * cuyo name es 'AbortError' (igual que fetch).
 */
export function subir(url, formData, { onSubida, onSubido, onTexto, signal } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.setRequestHeader(CABECERA_TOKEN, TOKEN);
    if (onSubida) xhr.upload.onprogress = e => { if (e.lengthComputable) onSubida(e.loaded, e.total); };
    if (onSubido) xhr.upload.onload = () => onSubido();
    if (onTexto) xhr.onprogress = () => onTexto(xhr.responseText);
    xhr.onload = () => resolve({ status: xhr.status, text: xhr.responseText });
    xhr.onerror = () => { const e = new Error('sin conexión'); e.sinConexion = true; reject(e); };
    xhr.onabort = () => { const e = new Error('cancelado'); e.name = 'AbortError'; reject(e); };
    if (signal) {
      if (signal.aborted) { xhr.abort(); return; }
      signal.addEventListener('abort', () => xhr.abort(), { once: true });
    }
    xhr.send(formData);
  });
}

// ── Barra de subida bajo el nombre del archivo (paso 1) ─────────────────
// Solo aparece si la operación dura más de 300 ms (con archivos chicos
// todo termina antes y no hay parpadeo). Es la barra por etapas de todas las
// esperas (avance.js), en pequeño: «Subir» muestra el avance real y «Revisar»
// avanza frenando mientras Cátedra lee el archivo ya recibido.
export function barraDeSubida(archivo) {
  const bar = document.getElementById('upload-bar');
  const que = bar.querySelector('.upload-que');
  const cuanto = bar.querySelector('.upload-cuanto');
  const [SUBIR, REVISAR] = [0, 1]; // ETAPAS.subir
  const [finSubir, finRevisar] = ETAPAS.subir.map(e => e.hasta);
  const barra = crearBarra(bar);
  barra.montar(ETAPAS.subir);
  barra.pintar(0, SUBIR);
  let visible = false;
  let reloj = null;
  const timer = setTimeout(() => { visible = true; bar.hidden = false; }, 300);
  const decir = (texto, dato) => { que.textContent = texto; cuanto.textContent = dato; };
  decir('Preparando el archivo…', '');

  return {
    progreso(enviados, total) {
      const f = total ? Math.min(enviados / total, 1) : 0;
      barra.pintar(finSubir * f, SUBIR);
      decir(`Subiendo ${formatBytes(enviados)} de ${formatBytes(total || archivo.size)}`, `${Math.round(f * 100)} %`);
    },
    revisando() {
      const desde = Date.now();
      const tic = () => {
        const seg = (Date.now() - desde) / 1000;
        barra.pintar(avanceEnTramo(finSubir, finRevisar, seg, 6), REVISAR);
        decir('Archivo recibido · revisando su contenido…', seg < 1 ? '' : `${Math.round(seg)} s`);
      };
      clearInterval(reloj);
      tic();
      reloj = setInterval(tic, 500);
    },
    /** Salió bien: si la barra llegó a verse, se cierra en verde (medio segundo). */
    async cerrar() {
      clearTimeout(timer);
      clearInterval(reloj);
      if (!visible) return;
      barra.cerrar();
      decir('Archivo listo', '');
      await cierre();
    },
    fin() {
      clearTimeout(timer);
      clearInterval(reloj);
      bar.hidden = true;
      decir('', '');
    },
  };
}
