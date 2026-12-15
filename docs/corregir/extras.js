// extras.js — lo que ayuda al escanear una pila de hojas: un sonido al leer, la pantalla encendida y la linterna.
// Todo es opcional: si el teléfono no lo tiene, no pasa nada.

let sonido = null;

/** El navegador solo deja sonar si el audio se preparó en un toque: llamar desde el botón que abre la cámara. */
export function prepararSonido() {
  try {
    sonido ||= new (window.AudioContext || window.webkitAudioContext)();
    if (sonido.state === 'suspended') sonido.resume();
  } catch { sonido = null; }
}

export function pitido() {
  if (!sonido || sonido.state !== 'running') return;
  const tono = sonido.createOscillator(), volumen = sonido.createGain(), t = sonido.currentTime;
  tono.frequency.value = 880;
  volumen.gain.setValueAtTime(0.15, t);
  volumen.gain.exponentialRampToValueAtTime(0.001, t + 0.13);
  tono.connect(volumen).connect(sonido.destination);
  tono.start(t);
  tono.stop(t + 0.14);
}

let cerrojo = null, queremos = false;

/** La pantalla no se apaga mientras se escanea. */
export async function mantenerDespierta(si) {
  queremos = si;
  if (!si) { cerrojo?.release().catch(() => {}); cerrojo = null; return; }
  if (cerrojo) return;
  try {
    const nuevo = await navigator.wakeLock?.request('screen');
    if (!nuevo) return;
    if (!queremos) { nuevo.release().catch(() => {}); return; }
    cerrojo = nuevo;
    nuevo.addEventListener('release', () => { if (cerrojo === nuevo) cerrojo = null; });
  } catch { /* con poca batería el teléfono no lo concede */ }
}

/** Muestra el botón de la linterna si la cámara abierta (`flujo`, o null) la tiene. */
export function prepararLinterna(boton, flujo) {
  const pista = flujo?.getVideoTracks?.()[0];
  boton.hidden = !pista?.getCapabilities?.().torch;
  boton.setAttribute('aria-pressed', 'false');
  boton.onclick = boton.hidden ? null : async () => {
    const encender = boton.getAttribute('aria-pressed') !== 'true';
    try {
      await pista.applyConstraints({ advanced: [{ torch: encender }] });
      boton.setAttribute('aria-pressed', String(encender));
    } catch { boton.hidden = true; }
  };
}
