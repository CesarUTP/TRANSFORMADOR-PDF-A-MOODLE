// El cuerpo de los correos: versión de texto y versión con diseño. Los correos no leen hojas de estilo aparte ni
// variables de CSS: todo va en tablas con estilos en línea, con los colores de Cátedra.
import { LOGO_CID } from './_logo.js';

const MARINO = '#1e3a5f', PRIMARIO = '#0369a1', FONDO = '#f1f5f9', BORDE = '#cbd5e1', TINTA = '#0f172a', SUAVE = '#475569';
const FUENTE = "'Hanken Grotesk','Segoe UI',Roboto,Helvetica,Arial,sans-serif";
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const parrafo = (contenido, tam = 15, color = SUAVE, margen = '0 0 16px') => `<p style="margin:${margen};font-family:${FUENTE};font-size:${tam}px;line-height:1.55;color:${color};">${contenido}</p>`;

function marco({ avance, cuerpo, pie }) {
  return `<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>Cátedra</title>
<style>@media (max-width:480px){.lado{padding-left:20px!important;padding-right:20px!important}.boton{width:100%!important}.boton a{display:block!important;padding-left:0!important;padding-right:0!important}.cifra{font-size:20px!important}}</style>
</head>
<body style="margin:0;padding:0;background-color:${FONDO};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">${esc(avance)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="${FONDO}"><tr><td align="center" style="padding:24px 12px;">
<!--[if mso]><table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0"><tr><td><![endif]-->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;background-color:#ffffff;border:1px solid ${BORDE};border-radius:14px;border-collapse:separate;overflow:hidden;">
<tr><td class="lado" bgcolor="${MARINO}" style="padding:18px 32px;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
<td style="padding-right:12px;"><img src="cid:${LOGO_CID}" width="40" height="40" alt="" style="display:block;border:0;"></td>
<td style="font-family:${FUENTE};font-size:19px;font-weight:700;color:#ffffff;">Cátedra</td>
</tr></table>
</td></tr>
<tr><td class="lado" style="padding:32px 32px 28px;">
${cuerpo}
</td></tr>
<tr><td class="lado" bgcolor="#f8fafc" style="padding:18px 32px;border-top:1px solid ${BORDE};">
${parrafo(pie, 12, SUAVE, '0')}
</td></tr>
</table>
<!--[if mso]></td></tr></table><![endif]-->
</td></tr></table>
</body>
</html>`;
}

const titulo = (t) => `<h1 style="margin:0 0 6px;font-family:${FUENTE};font-size:24px;line-height:1.25;font-weight:700;color:${TINTA};">${t}</h1>`;

const boton = (url, rotulo) => `<table role="presentation" class="boton" align="center" cellpadding="0" cellspacing="0" border="0" style="margin:0 auto 20px;"><tr>
<td align="center" bgcolor="${PRIMARIO}" style="border-radius:8px;">
<a href="${esc(url)}" style="display:inline-block;padding:14px 34px;font-family:${FUENTE};font-size:16px;line-height:20px;font-weight:700;color:#ffffff;text-decoration:none;border-radius:8px;">${rotulo}</a>
</td></tr></table>`;

const cifra = (valor, rotulo) => `<td width="33%" align="center" valign="top" style="padding:14px 6px;">
<div class="cifra" style="font-family:${FUENTE};font-size:24px;line-height:1.2;font-weight:700;color:${MARINO};">${valor}</div>
<div style="margin-top:3px;font-family:${FUENTE};font-size:12px;line-height:1.35;color:${SUAVE};">${rotulo}</div></td>`;

export function correoDeReporte({ informe, adjuntos, enlace }) {
  const conNota = informe.filas.filter((f) => f.estado === 'aprobada' && f.nota !== null);
  const total = informe.filas.length;
  const sinNota = total - conNota.length;
  const promedio = conNota.length ? Math.round((conNota.reduce((s, f) => s + f.nota, 0) / conNota.length) * 10) / 10 : '—';
  const detalle = [informe.grupo, informe.fecha].filter(Boolean).join(' · ');
  const nombres = adjuntos.map((a) => a.nombre);
  const sinBoton = 'Son demasiados estudiantes para descargar desde un botón: los archivos van adjuntos.';

  const texto = [
    `Reporte de notas de «${informe.titulo}»${detalle ? ` (${detalle})` : ''}.`,
    `${conNota.length} de ${total} con nota aprobada. Promedio: ${promedio} sobre ${informe.sobre}.`,
    enlace ? `Descargar reporte:\n${enlace}` : sinBoton,
    `Adjuntos: ${nombres.join(', ')}`,
    'Enviado desde «Calificar hojas» de Cátedra a pedido de quien confirmó este correo.',
  ].join('\n\n');

  const html = marco({
    avance: `${conNota.length} de ${total} con nota · promedio ${promedio} sobre ${informe.sobre}`,
    cuerpo: [
      parrafo('REPORTE DE NOTAS', 12, PRIMARIO, '0 0 6px;font-weight:700;letter-spacing:1px'),
      titulo(esc(informe.titulo)),
      detalle ? parrafo(esc(detalle), 14) : '',
      `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:6px 0 24px;border:1px solid ${BORDE};border-radius:8px;border-collapse:separate;"><tr>
${cifra(`${conNota.length} de ${total}`, 'con nota')}
${cifra(promedio, `promedio sobre ${informe.sobre}`)}
${cifra(sinNota, 'sin nota todavía')}
</tr></table>`,
      enlace ? boton(enlace, 'Descargar reporte') : parrafo(sinBoton),
      parrafo(`También van adjuntos:<br>${nombres.map((n) => esc(n)).join('<br>')}`, 13, SUAVE, '0'),
    ].join('\n'),
    pie: `Recibes este correo porque pediste el reporte desde «Calificar hojas» de Cátedra. El servidor no las guarda; queda una copia de este mensaje en la cuenta de Cátedra que lo envía. ${enlace ? 'El botón y los adjuntos las llevan: reenvía este correo solo a quien deba verlas.' : 'Los adjuntos las llevan: reenvía este correo solo a quien deba verlas.'}`,
  });
  return { texto, html };
}

export function correoDeCodigo(codigo) {
  const texto = `Tu código para recibir las notas es: ${codigo}\n\nVale 15 minutos. Si no lo pediste, ignora este mensaje.`;
  const html = marco({
    avance: 'Vale 15 minutos.',
    cuerpo: [
      titulo('Confirma tu correo'),
      parrafo('Escribe este código en «Calificar hojas» para recibir las notas.'),
      `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 16px;"><tr><td align="center" bgcolor="${FONDO}" style="padding:18px 8px;border-radius:8px;font-family:'SFMono-Regular',Consolas,Menlo,monospace;font-size:30px;font-weight:700;letter-spacing:6px;color:${MARINO};">${esc(codigo)}</td></tr></table>`,
      parrafo('Vale 15 minutos.', 13, SUAVE, '0'),
    ].join('\n'),
    pie: 'Si no pediste este código, ignora este mensaje: sin él no se envía nada.',
  });
  return { texto, html };
}
