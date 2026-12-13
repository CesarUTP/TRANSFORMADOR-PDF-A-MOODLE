// /api/reporte en Vercel: envía las notas al correo de quien corrige. La lógica y sus reglas están en _reporte.js.
import { crearManejador } from './_reporte.js';

const manejar = crearManejador();
const MAX_CUERPO = 600 * 1024;

async function leerCuerpo(req) {
  if (req.body !== undefined) return typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
  let todo = '';
  for await (const trozo of req) {
    todo += trozo;
    if (todo.length > MAX_CUERPO) throw new Error('demasiado grande');
  }
  return JSON.parse(todo);
}

export default async function handler(req, res) {
  const responder = (estado, datos) => {
    res.statusCode = estado;
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    res.end(JSON.stringify(datos));
  };
  if (req.method !== 'POST') return responder(405, { error: 'Método no permitido.' });
  // Solo la propia página: otro sitio no puede usar este envío desde el navegador de alguien.
  let origen = '';
  try { origen = new URL(req.headers.origin).host; } catch { /* sin Origin */ }
  if (!origen || origen !== req.headers.host) return responder(403, { error: 'Petición de otro sitio.' });
  let cuerpo;
  try { cuerpo = await leerCuerpo(req); } catch { return responder(400, { error: 'La petición no es válida.' }); }
  const ip = String(req.headers['x-forwarded-for'] || req.socket?.remoteAddress || '').split(',')[0].trim();
  const { estado, datos } = await manejar(cuerpo, ip);
  responder(estado, datos);
}
