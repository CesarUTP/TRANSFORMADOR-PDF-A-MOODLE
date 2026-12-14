// El envío del reporte de notas. No recibe archivos ni texto libre: solo las notas como datos, y los archivos se arman
// aquí con el mismo código del teléfono. Solo envía al correo que demostró tener quien lo pide (un código de 6).
// No guarda nada ni escribe datos en el registro.
import { createHash, createHmac, randomInt, timingSafeEqual } from 'node:crypto';
import { deflateRawSync } from 'node:zlib';
import { crearArchivo, TIPOS } from '../corregir/archivos.js';
import { compactar, InformeNoValido, validarInforme } from '../corregir/informe.js';
import { correoDeCodigo, correoDeReporte } from './_correo.js';
import { LOGO } from './_logo.js';
import { armarMensaje, entregar } from './_smtp.js';

export const ALFABETO = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';      // sin 0/O ni 1/I/L: se copia a mano
const CORREO = /^[a-z0-9._%+-]{1,64}@[a-z0-9.-]{1,185}\.[a-z]{2,24}$/;
const MINUTO = 60000;
const VIDA_CODIGO = 15 * MINUTO;
const VIDA_PERMISO = 180 * 24 * 60 * MINUTO;                     // un semestre
const DIA = 24 * 60 * MINUTO;
export const MAX_LLAVES = 5000;                                  // cuántas direcciones recuerda cada freno

class Rechazo extends Error {
  constructor(estado, mensaje) { super(mensaje); this.estado = estado; }
}
const malo = (mensaje = 'La petición no es válida.') => { throw new Rechazo(400, mensaje); };

export const SITIO = 'https://catedra-edu.vercel.app';
export const MAX_ENLACE = 40000;                                 // más largo y el correo se recorta: van solo los adjuntos

/** El enlace del botón «Descargar reporte»: las notas van en el «#», que el navegador no envía al servidor. */
export function enlaceDeDescarga(informe, columna, sitio = SITIO) {
  const datos = deflateRawSync(Buffer.from(JSON.stringify(compactar(informe, columna))), { level: 9 }).toString('base64url');
  const url = `${sitio}/corregir/reporte.html#r=${datos}`;
  return url.length <= MAX_ENLACE ? url : '';
}

/**
 * Un freno en memoria: cuántas veces se usó cada llave en su ventana. Al llenarse nunca se borra todo (así se
 * saltaban los topes): salen primero las vencidas y después las menos usadas, que es lo que deja una avalancha.
 */
function crearFreno(ahora) {
  const usos = new Map();
  const hacerSitio = (t) => {
    for (const [llave, u] of usos) if (u.hasta <= t) usos.delete(llave);
    const meta = MAX_LLAVES * 0.8;
    for (let n = 1; usos.size > meta; n++) {
      for (const [llave, u] of usos) {
        if (usos.size <= meta) break;
        if (u.cuando.length <= n && llave !== 'dia') usos.delete(llave);
      }
    }
  };
  return (llave, maximo, ventana) => {
    const t = ahora();
    const previos = (usos.get(llave)?.cuando || []).filter((x) => t - x < ventana);
    if (previos.length >= maximo) throw new Rechazo(429, 'Demasiados intentos. Espera unos minutos.');
    previos.push(t);
    usos.set(llave, { cuando: previos, hasta: t + ventana });
    if (usos.size > MAX_LLAVES) hacerSitio(t);
  };
}

export function crearManejador({ env = process.env, enviar = entregar, ahora = Date.now } = {}) {
  // Frenos en memoria: cada copia de la función lleva su cuenta. El tope de Gmail es el freno de fondo.
  // Lo que cuesta un correo y los intentos con un código van aparte: probar códigos es gratis y no debe poder
  // empujar fuera los topes de envío.
  const permitir = crearFreno(ahora);
  const intentar = crearFreno(ahora);

  return async function manejar(cuerpo, ip = '') {
    try {
      const usuario = String(env.CATEDRA_CORREO || '').trim();
      const clave = String(env.CATEDRA_CORREO_CLAVE || '').replace(/\s+/g, '');   // Google la muestra en grupos
      if (!usuario || !clave) throw new Rechazo(503, 'El envío por correo todavía no está activado. Descarga los archivos.');
      // La llave de las firmas sale de la contraseña: al cambiarla, los permisos anteriores dejan de valer.
      const llave = createHash('sha256').update(`catedra-reporte\n${usuario}\n${clave}`).digest();
      const firma = (...partes) => createHmac('sha256', llave).update(partes.join('\n')).digest('base64url');
      const sellado = (vence, ...partes) => `${vence}.${firma(...partes, vence)}`;
      const vale = (sello, ...partes) => {
        const [vence, marca = ''] = String(sello).split('.');
        const esperada = Buffer.from(firma(...partes, Number(vence)));
        const dada = Buffer.from(marca);
        return Number(vence) > ahora() && dada.length === esperada.length && timingSafeEqual(dada, esperada);
      };

      if (!cuerpo || typeof cuerpo !== 'object') malo();
      const sitio = String(env.CATEDRA_SITIO || SITIO);          // otra dirección solo para probar en este equipo
      const correo = String(cuerpo.correo || '').trim().toLowerCase();
      if (!CORREO.test(correo)) malo('Revisa el correo.');
      const mandar = async (asunto, { texto: plano, html }, adjuntos) => {
        permitir('dia', 300, DIA);
        try {
          await enviar({ usuario, clave, para: correo, mensaje: armarMensaje({ de: usuario, para: correo, asunto, texto: plano, html, imagenes: [LOGO], adjuntos, fecha: new Date(ahora()) }) });
        } catch (e) {
          console.error('reporte:', e?.message || 'fallo de envío');     // solo el código del servidor de correo, sin datos
          throw new Rechazo(502, 'No se pudo enviar el correo. Inténtalo más tarde o descarga los archivos.');
        }
      };

      if (cuerpo.accion === 'codigo') {
        permitir(`i ${ip}`, 8, 60 * MINUTO);               // primero quién pide: una IP frenada no deja rastro por correo
        permitir(`c ${correo}`, 3, 10 * MINUTO);
        permitir('dia-codigos', 200, DIA);                 // de los 300 del día, 100 quedan siempre para los reportes
        const codigo = Array.from({ length: 6 }, () => ALFABETO[randomInt(ALFABETO.length)]).join('');
        await mandar(`${codigo} es tu código de Cátedra`, correoDeCodigo(codigo), []);
        return { estado: 200, datos: { ficha: sellado(ahora() + VIDA_CODIGO, 'codigo', correo, codigo) } };
      }
      if (cuerpo.accion === 'verificar') {
        intentar(`v ${correo}`, 8, 15 * MINUTO);
        const codigo = String(cuerpo.codigo || '').trim().toUpperCase();
        if (!vale(cuerpo.ficha, 'codigo', correo, codigo)) malo('El código no coincide o ya venció.');
        return { estado: 200, datos: { permiso: sellado(ahora() + VIDA_PERMISO, 'permiso', correo) } };
      }
      if (cuerpo.accion === 'enviar') {
        if (!vale(cuerpo.permiso, 'permiso', correo)) throw new Rechazo(401, 'Confirma tu correo otra vez.');
        permitir(`e ${correo}`, 20, 60 * MINUTO);
        const informe = validarInforme(cuerpo.informe);
        const elegida = cuerpo.columna ?? '';
        if (typeof elegida !== 'string' || elegida.length > 80) malo();
        const columna = elegida || informe.titulo.slice(0, 80);
        const formatos = [...new Set(Array.isArray(cuerpo.formatos) ? cuerpo.formatos : [])].filter((f) => Object.hasOwn(TIPOS, f));
        if (!formatos.length) malo('Elige qué adjuntar.');
        const adjuntos = formatos.map((f) => crearArchivo(f, informe, columna));
        const enlace = enlaceDeDescarga(informe, columna, sitio);
        await mandar(`Notas: ${informe.titulo}`, correoDeReporte({ informe, adjuntos, enlace }), adjuntos);
        return { estado: 200, datos: { enviado: true } };
      }
      return malo();
    } catch (e) {
      if (e instanceof Rechazo) return { estado: e.estado, datos: { error: e.message } };
      if (e instanceof InformeNoValido) return { estado: 400, datos: { error: e.message } };
      console.error('reporte: error interno', e?.name || '');
      return { estado: 500, datos: { error: 'No se pudo enviar. Descarga los archivos.' } };
    }
  };
}
