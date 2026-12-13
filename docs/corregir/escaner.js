// escaner.js — la cámara que lee el código QR que muestra Cátedra. Usa el lector del navegador si lo trae (Android) y, si
// no (iPhone), jsQR, que va dentro de la aplicación. Ninguna imagen se guarda ni sale del teléfono.

const PERIODO_MS = 160;
const LADO_MAXIMO = 1080;           // el recorte central que se analiza
const FOTO_MAXIMA = 1800;
const PACIENCIA = 25;               // cuadros sin ver nada (unos segundos) antes de probar también el lector incluido

function cargarJsQR() {
  if (self.jsQR) return Promise.resolve();
  return new Promise((listo, fallo) => {
    const s = document.createElement('script');
    s.src = 'vendor/jsQR.js';
    s.onload = () => listo();
    s.onerror = () => { s.remove(); fallo(new Error('no se pudo cargar el lector')); };
    document.head.append(s);
  });
}

async function lectorIncluido() {
  await cargarJsQR();
  return async (lienzo) => {
    const { data, width, height } = lienzo.getContext('2d', { willReadFrequently: true }).getImageData(0, 0, lienzo.width, lienzo.height);
    return self.jsQR(data, width, height, { inversionAttempts: 'dontInvert' })?.data || null;
  };
}

/**
 * Lee un código de un lienzo. Con el lector del navegador, el incluido queda de respaldo: entra si el primero falla, si
 * lleva un rato sin ver nada o si `insistir` (una foto, que solo tiene una oportunidad).
 */
async function crearLector() {
  if ('BarcodeDetector' in window) {
    try {
      if ((await window.BarcodeDetector.getSupportedFormats()).includes('qr_code')) {
        const detector = new window.BarcodeDetector({ formats: ['qr_code'] });
        let respaldo = null, sinVer = 0;
        return async (lienzo, insistir = false) => {
          let texto = null, fallo = false;
          try { texto = (await detector.detect(lienzo))[0]?.rawValue || null; } catch { fallo = true; }
          if (texto) { sinVer = 0; return texto; }
          if (!fallo && !insistir && ++sinVer < PACIENCIA) return null;
          respaldo ||= await lectorIncluido();
          return respaldo(lienzo);
        };
      }
    } catch { /* el navegador lo anuncia pero no lo tiene: se usa el incluido */ }
  }
  return lectorIncluido();
}

/**
 * `alLeer(texto)` devuelve (o promete) true si ese código sirve: la cámara se apaga. Si no, sigue leyendo.
 * `decir(mensaje, bien)` muestra lo que pasa.
 */
export function crearEscaner({ video, alLeer, decir }) {
  const lienzo = document.createElement('canvas');
  let flujo = null, temporizador = 0, turno = 0, lector = null, rechazado = '';

  const dibujar = (fuente, sx, sy, ancho, alto, maximo) => {
    const escala = Math.min(1, maximo / Math.max(ancho, alto));
    lienzo.width = Math.round(ancho * escala);
    lienzo.height = Math.round(alto * escala);
    lienzo.getContext('2d', { willReadFrequently: true }).drawImage(fuente, sx, sy, ancho, alto, 0, 0, lienzo.width, lienzo.height);
  };

  async function probar(texto) {
    if (!texto || texto === rechazado) return false;
    navigator.vibrate?.(40);
    if (await alLeer(texto)) return true;
    rechazado = texto;              // el mismo código ajeno no se repite a cada cuadro
    return false;
  }

  async function mirar(mio) {
    if (mio !== turno || !flujo) return;
    if (video.videoWidth) {
      const lado = Math.min(video.videoWidth, video.videoHeight);
      dibujar(video, (video.videoWidth - lado) / 2, (video.videoHeight - lado) / 2, lado, lado, LADO_MAXIMO);
      try {
        const texto = await lector(lienzo);
        if (mio !== turno) return;
        if (await probar(texto)) return detener();
      } catch { /* un cuadro raro no detiene la cámara */ }
    }
    if (mio === turno) temporizador = setTimeout(() => mirar(mio), PERIODO_MS);
  }

  function detener() {
    turno++;
    clearTimeout(temporizador);
    for (const pista of flujo?.getTracks() || []) pista.stop();
    flujo = null;
    video.srcObject = null;
  }

  async function iniciar() {
    detener();
    const mio = turno;
    rechazado = '';
    if (!navigator.mediaDevices?.getUserMedia) return decir('Este navegador no deja usar la cámara: usa «Usar una foto» o «Pegar enlace».');
    video.classList.add('asentando');
    try {
      lector ||= await crearLector();
      if (mio !== turno) return;          // ya se salió de la pantalla: no se pide la cámara
      const s = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } } });
      if (mio !== turno) { for (const p of s.getTracks()) p.stop(); return; }
      flujo = s;
      video.srcObject = s;
      await video.play();
      mirar(mio);
    } catch (error) {
      if (mio !== turno) return;
      decir(error?.name === 'NotAllowedError'
        ? 'No diste permiso para usar la cámara. Actívalo en los ajustes del navegador, o usa «Usar una foto».'
        : 'No se pudo abrir la cámara. Usa «Usar una foto» o «Pegar enlace».');
    } finally {
      video.classList.remove('asentando');
    }
  }

  /** El código en una foto ya tomada. */
  async function leerFoto(archivo) {
    try {
      lector ||= await crearLector();
      const bmp = await createImageBitmap(archivo);
      dibujar(bmp, 0, 0, bmp.width, bmp.height, FOTO_MAXIMA);
      bmp.close?.();
      const texto = await lector(lienzo, true);
      if (!texto) return decir('No encontré un código en esa foto. Tómala de frente, con el código completo.');
      rechazado = '';
      if (await probar(texto)) detener();
    } catch { decir('No se pudo leer esa foto.'); }
  }

  return { iniciar, detener, leerFoto };
}
