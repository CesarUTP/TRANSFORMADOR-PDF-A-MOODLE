/**
 * profe-3d.js — el personaje 3D del asistente flotante (ui/asistente.js): el robot «insignia».
 *
 * Es el ícono de Cátedra hecho robot, armado entero con código (three.js): ningún modelo ni imagen descargados.
 * Cabeza blanca de cantos redondos con una pantalla azul marino donde se dibujan dos ojos felices y una sonrisa
 * (arcos celestes), una oreja ámbar a cada lado, antena con una bolita ámbar, cuerpo azul marino con la «C» ámbar
 * del logo en el pecho y dos manos sueltas: la derecha de la pantalla saluda y la izquierda descansa.
 * Respira, parpadea, sigue el puntero con la mirada y la cámara (paralaje) y SACA LA MANO para saludar, pero NO todo
 * el rato: solo unos segundos al aparecer o saludar, y mientras lo señalan con el cursor o el teclado. Después vuelve
 * a su postura y se queda quieto (un movimiento automático que no se puede parar distrae; WCAG 2.2.2: 5 segundos).
 * Formas simples y un solo color por pieza (la paleta de Cátedra: azul marino, ámbar y celeste): no añadir detalles
 * sin que el usuario lo pida. El nombre del archivo y de crearProfe() se conservan de cuando era un profe de carne y hueso.
 * Si el equipo no tiene WebGL, crearProfe() devuelve null y el asistente muestra un ícono en su lugar.
 */
import { muestrasDeLienzo } from './densidad.js';
import {
  BufferGeometry, Color, CylinderGeometry, DirectionalLight, DoubleSide, Float32BufferAttribute, Group,
  HemisphereLight, MathUtils, Mesh, MeshBasicMaterial, MeshStandardMaterial, PerspectiveCamera, Scene, SphereGeometry,
  SRGBColorSpace, TorusGeometry, WebGLRenderer,
} from '../vendor/three/three-profe.js';

const COLOR = {
  blanco: '#f8fafc', marino: '#1e3a5f', metal: '#94a3b8', ambar: '#fbbf24', celeste: '#7dd3fc',
};

/** Material mate de un solo color. */
const mate = (color, rugosidad = 0.45, metal = 0.04) => new MeshStandardMaterial({
  color: new Color(color), roughness: rugosidad, metalness: metal, side: DoubleSide,
});

function malla(geometria, material, pos = [0, 0, 0], escala = [1, 1, 1], giro = [0, 0, 0]) {
  const m = new Mesh(geometria, material);
  m.position.set(...pos);
  m.scale.set(...escala);
  m.rotation.set(...giro);
  return m;
}

/**
 * Una caja de cantos redondos (superelipsoide) de semiejes a, b y c. `eV` y `eH` dicen cuán cuadrada se ve de perfil
 * y de frente: cuanto menores, más cuadrada (1 sería un elipsoide).
 */
function cajaRedonda(a, b, c, eV, eH, columnas = 64, filas = 40) {
  const potencia = (w, e) => Math.sign(w) * Math.pow(Math.abs(w), e);
  const pos = [], idx = [];
  for (let j = 0; j <= filas; j++) {
    const v = -Math.PI / 2 + (Math.PI * j) / filas;
    for (let i = 0; i <= columnas; i++) {
      const u = -Math.PI + (2 * Math.PI * i) / columnas;
      const radio = potencia(Math.cos(v), eV);
      pos.push(a * radio * potencia(Math.sin(u), eH), b * potencia(Math.sin(v), eV), c * radio * potencia(Math.cos(u), eH));
    }
  }
  for (let j = 0; j < filas; j++) {
    for (let i = 0; i < columnas; i++) {
      const p = j * (columnas + 1) + i, q = p + columnas + 1;
      idx.push(p, p + 1, q, p + 1, q + 1, q);
    }
  }
  const g = new BufferGeometry();
  g.setAttribute('position', new Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

/** Un arco de luz sobre la pantalla, centrado: hacia arriba (ojo feliz) o hacia abajo (sonrisa). */
function arcoDeLuz(radio, grosor, apertura, haciaAbajo = false) {
  const giro = (haciaAbajo ? -Math.PI / 2 : Math.PI / 2) - apertura / 2;
  return malla(new TorusGeometry(radio, grosor, 14, 40, apertura), new MeshBasicMaterial({ color: COLOR.celeste }),
    [0, 0, 0], [1, 1, 0.6], [0, 0, giro]);
}

// ── El personaje ────────────────────────────────────────────────────────
const REPOSO = { derecha: [1.12, -1.2, 0.3], izquierda: [-1.12, -1.2, 0.3] };
const SALUDO = [1.46, -0.22, 0.42];            // la mano derecha, levantada junto a la cabeza

function armarPersonaje() {
  const raiz = new Group();

  // Cabeza: la caja blanca con la pantalla, la cara, las orejas y la antena.
  const cabeza = new Group();
  cabeza.position.set(0, 0.42, 0);
  cabeza.add(malla(cajaRedonda(1.22, 0.98, 0.82, 0.38, 0.34), mate(COLOR.blanco, 0.38)));
  cabeza.add(malla(cajaRedonda(0.98, 0.66, 0.2, 0.42, 0.36), mate(COLOR.marino, 0.22, 0.25), [0, -0.04, 0.72]));

  // Ojos felices («^ ^»): cada uno en su grupo para que, al parpadear, se aplaste en su sitio.
  const ojos = [-1, 1].map(lado => {
    const ojo = new Group();
    ojo.position.set(lado * 0.38, 0.02, 0.94);
    const arco = arcoDeLuz(0.19, 0.055, 2.2);
    arco.position.y = -0.03;
    ojo.add(arco);
    cabeza.add(ojo);
    return ojo;
  });
  const sonrisa = new Group();
  sonrisa.position.set(0, -0.14, 0.94);
  sonrisa.add(arcoDeLuz(0.15, 0.035, 1.9, true));
  cabeza.add(sonrisa);

  for (const lado of [-1, 1]) {
    cabeza.add(malla(new CylinderGeometry(0.27, 0.27, 0.2, 32), mate(COLOR.ambar, 0.35), [lado * 1.25, -0.02, 0], [1, 1, 1], [0, 0, Math.PI / 2]));
  }

  const antena = new Group();
  antena.position.set(0, 0.96, 0);
  antena.add(malla(new CylinderGeometry(0.04, 0.04, 0.32, 12), mate(COLOR.metal, 0.35, 0.3), [0, 0.14, 0]));
  antena.add(malla(new SphereGeometry(0.12, 20, 16), mate(COLOR.ambar, 0.3), [0, 0.36, 0]));
  cabeza.add(antena);
  raiz.add(cabeza);

  // Cuerpo azul marino con la «C» del logo: tres cuartos de aro, abierta hacia la derecha.
  const cuerpo = new Group();
  cuerpo.position.set(0, -1.08, 0);
  cuerpo.add(malla(cajaRedonda(0.86, 0.62, 0.56, 0.5, 0.55), mate(COLOR.marino, 0.4)));
  cuerpo.add(malla(new TorusGeometry(0.25, 0.085, 16, 48, Math.PI * 1.5), mate(COLOR.ambar, 0.35), [0, 0.08, 0.56], [1, 1, 0.55], [0, 0, Math.PI / 4]));
  raiz.add(cuerpo);

  const mano = (radio, pos) => malla(new SphereGeometry(radio, 24, 18), mate(COLOR.blanco), pos);
  const derecha = mano(0.26, REPOSO.derecha);
  const izquierda = mano(0.23, REPOSO.izquierda);
  raiz.add(derecha, izquierda);

  return { raiz, cabeza, cuerpo, derecha, izquierda, ojos, sonrisa, antena };
}

/**
 * Crea el personaje dentro de `lienzo` (un <canvas>). Devuelve { saludar, despertar, sostener, mirar, parar, reanudar,
 * destruir } o null si no hay WebGL. `animado: false` dibuja un solo cuadro (para quien pide menos movimiento).
 */
export function crearProfe(lienzo, { animado = true } = {}) {
  let renderer;
  try {
    renderer = new WebGLRenderer({ canvas: lienzo, alpha: true, antialias: true, powerPreference: 'low-power' });
  } catch (_) {
    return null;
  }
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.setClearColor(0x000000, 0);
  const ajustar = () => {
    const l = Math.max(1, Math.round(lienzo.clientWidth || 100));
    renderer.setPixelRatio(muestrasDeLienzo(window.devicePixelRatio));
    renderer.setSize(l, l, false);
  };
  ajustar();

  const escena = new Scene();
  // Luz sencilla: cielo suave, una luz principal y un contraluz para el volumen.
  escena.add(new HemisphereLight(0xffffff, 0xbfd0ea, 1.6));
  const principal = new DirectionalLight(0xffffff, 1.7);
  principal.position.set(2.5, 3.5, 5.5);
  escena.add(principal);
  const contraluz = new DirectionalLight(0xdbeaff, 0.8);
  contraluz.position.set(-3, 2, -3);
  escena.add(contraluz);

  const camara = new PerspectiveCamera(30, 1, 0.1, 60);
  const CAM = { x: 0, y: -0.12, z: 8.1, mira: -0.12 };
  camara.position.set(CAM.x, CAM.y, CAM.z);
  camara.lookAt(0, CAM.mira, 0);

  const p = armarPersonaje();
  escena.add(p.raiz);

  // Estado de la animación.
  let t = 0, saludo = 0, alza = 0, parpadeo = 0, proximoParpadeo = 2.4;
  let objetivoX = 0, objetivoY = 0, miraX = 0, miraY = 0;
  let quedan = 0, sostenido = false, vida = 0;      // segundos despierto, señalado, y cuánto se mueve (0 a 1)
  let corriendo = false, raf = 0, previo = 0, destruido = false;

  const activo = () => sostenido || quedan > 0 || saludo > 0;
  const enReposo = () => !activo() && vida < 0.01 && alza < 0.01 && parpadeo <= 0 && Math.abs(miraX) < 0.01 && Math.abs(miraY) < 0.01;

  function cuadro(dt) {
    t += dt;
    const k = Math.min(1, dt * 6);
    if (saludo > 0) saludo -= dt;
    if (quedan > 0) quedan -= dt;
    const vivo = activo();
    vida += ((vivo ? 1 : 0) - vida) * Math.min(1, dt * 5);          // se detiene y arranca sin saltos
    alza += ((saludo > 0 ? 1 : 0) - alza) * Math.min(1, dt * 4.5);
    const e = alza * alza * (3 - 2 * alza);                                              // suavizado

    // Respiración y balanceo suave.
    const resp = Math.sin(t * 1.7) * vida;
    p.raiz.position.y = resp * 0.025;
    p.raiz.rotation.y = -0.12 + miraX * 0.06;
    miraX += ((vivo ? objetivoX : 0) - miraX) * k;                  // antes de detenerse vuelve a mirar al frente
    miraY += ((vivo ? objetivoY : 0) - miraY) * k;
    p.cabeza.rotation.y = miraX * 0.45;
    p.cabeza.rotation.x = -miraY * 0.25 + Math.sin(t * 6) * 0.035 * e;
    p.cabeza.rotation.z = Math.sin(t * 0.8) * 0.018 * vida - miraX * 0.05 + Math.sin(t * 5) * 0.025 * e;
    p.cuerpo.rotation.y = miraX * 0.16;
    // La antena se bambolea un poco (más al saludar).
    p.antena.rotation.z = Math.sin(t * 2.3) * 0.05 * vida + Math.sin(t * 9) * 0.1 * e;
    p.antena.rotation.x = Math.sin(t * 1.9) * 0.04 * vida;
    // Paralaje: la cámara se mueve un poco con el puntero, así se nota el volumen.
    camara.position.x = CAM.x + miraX * 0.5;
    camara.position.y = CAM.y - miraY * 0.25;
    camara.lookAt(0, CAM.mira, 0);

    // La mano derecha: de su sitio sube junto a la cabeza y se mueve de lado a lado.
    const ola = Math.sin(t * 10) * e;
    p.derecha.position.set(
      MathUtils.lerp(REPOSO.derecha[0], SALUDO[0], e) + ola * 0.17,
      MathUtils.lerp(REPOSO.derecha[1] + resp * 0.04, SALUDO[1], e) + Math.abs(ola) * -0.06,
      MathUtils.lerp(REPOSO.derecha[2], SALUDO[2], e),
    );
    // La otra descansa y flota apenas, a destiempo de la respiración.
    p.izquierda.position.y = REPOSO.izquierda[1] + Math.sin(t * 1.7 + 1.2) * 0.045 * vida;

    // Cara: parpadeo (solo mientras está despierto) y una sonrisa que se agranda al saludar.
    if (vivo) proximoParpadeo -= dt;
    if (proximoParpadeo <= 0) { parpadeo = 0.15; proximoParpadeo = 2.6 + Math.random() * 3.2; }
    if (parpadeo > 0) parpadeo -= dt;
    p.ojos.forEach(ojo => { ojo.scale.y = parpadeo > 0 ? 0.12 : 1; });
    p.sonrisa.scale.setScalar(1 + 0.35 * e);
    renderer.render(escena, camara);
  }

  function bucle(ahora) {
    if (!corriendo) return;
    raf = requestAnimationFrame(bucle);
    const dt = Math.min(0.1, (ahora - previo) / 1000 || 0);
    if (dt < 1 / 34) return;          // unos 30 cuadros por segundo bastan para un ícono
    previo = ahora;
    cuadro(dt);
    if (enReposo()) {                 // quieto, en su postura exacta, y sin gastar nada hasta que lo despierten
      vida = alza = miraX = miraY = 0;
      cuadro(0);
      parar();
    }
  }

  function arrancar() {
    if (destruido || corriendo || !animado) return;
    corriendo = true;
    previo = performance.now();
    raf = requestAnimationFrame(bucle);
  }

  /** Vuelve a dibujarlo (tras estar escondido) y sigue moviéndose solo si se había quedado a medias. */
  function reanudar() {
    if (destruido || corriendo) return;
    cuadro(0);
    if (!enReposo()) arrancar();
  }

  function parar() {
    corriendo = false;
    cancelAnimationFrame(raf);
  }

  const alRedimensionar = () => { ajustar(); if (!corriendo) cuadro(0); };
  window.addEventListener('resize', alRedimensionar);
  cuadro(0.016);

  return {
    /** El robot saca la mano y saluda durante unos segundos. */
    saludar(segundos = 2.6) {
      saludo = segundos;
      if (!animado) { alza = 1; cuadro(0.016); return; }
      arrancar();
    },
    /** Se mueve unos segundos (al aparecer en una pantalla) y vuelve a quedarse quieto. */
    despertar(segundos) { quedan = Math.max(quedan, segundos); arrancar(); },
    /** Mientras lo señalan (cursor o teclado) sigue moviéndose; al soltarlo se detiene enseguida. */
    sostener(si) {
      sostenido = !!si;
      if (sostenido) arrancar(); else quedan = 0;
    },
    /** Hacia dónde mira: x e y entre -1 y 1 (0 = al frente). */
    mirar(x, y) { objetivoX = MathUtils.clamp(x, -1, 1); objetivoY = MathUtils.clamp(y, -1, 1); if (!animado) cuadro(0.016); },
    parar,
    reanudar,
    destruir() {
      destruido = true;
      parar();
      window.removeEventListener('resize', alRedimensionar);
      renderer.dispose();
    },
  };
}
