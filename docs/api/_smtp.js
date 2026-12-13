// El envío por Gmail (SMTP con TLS), sin librerías. Las rutas que empiezan por «_» no son páginas en Vercel.
import { randomBytes } from 'node:crypto';
import tls from 'node:tls';

const base64 = (b) => Buffer.from(b).toString('base64').replace(/.{76}(?=.)/g, '$&\r\n');

/** Un encabezado con tildes (RFC 2047), partido en trozos que caben en un renglón. */
export function palabra(texto) {
  const limpio = String(texto).replace(/[\r\n\t\0]+/g, ' ');
  if (/^[\x20-\x7e]{0,60}$/.test(limpio)) return limpio;
  const trozos = [''];
  for (const c of limpio) {
    if (Buffer.byteLength(trozos.at(-1) + c) > 42) trozos.push('');
    trozos[trozos.length - 1] += c;
  }
  return trozos.map((t) => `=?UTF-8?B?${Buffer.from(t).toString('base64')}?=`).join('\r\n ');
}

const enPartes = (tipo, partes) => {
  const limite = `catedra-${randomBytes(12).toString('hex')}`;
  return [`Content-Type: multipart/${tipo}; boundary="${limite}"`, '', ...partes.map((p) => `--${limite}\r\n${p}`), `--${limite}--`].join('\r\n');
};
const cuerpo = (tipo, contenido) => `Content-Type: ${tipo}; charset=utf-8\r\nContent-Transfer-Encoding: base64\r\n\r\n${base64(contenido)}`;

/** El mensaje completo: texto, su versión con diseño (`html`) y adjuntos [{nombre (ASCII), mime, bytes}]. */
export function armarMensaje({ de, para, asunto, texto, html = '', adjuntos = [], fecha = new Date() }) {
  const partes = [
    // Primero el texto plano y después el diseño: el correo muestra la última que sepa leer.
    html ? enPartes('alternative', [cuerpo('text/plain', texto), cuerpo('text/html', html)]) : cuerpo('text/plain', texto),
    ...adjuntos.map((a) => `Content-Type: ${a.mime}; name="${a.nombre}"\r\nContent-Disposition: attachment; filename="${a.nombre}"\r\nContent-Transfer-Encoding: base64\r\n\r\n${base64(a.bytes)}`),
  ];
  return [
    `From: ${palabra('Cátedra')} <${de}>`, `To: <${para}>`, `Subject: ${palabra(asunto)}`, `Date: ${fecha.toUTCString().replace('GMT', '+0000')}`,
    `Message-ID: <${randomBytes(16).toString('hex')}@catedra>`, 'MIME-Version: 1.0', 'Auto-Submitted: auto-generated',
    enPartes('mixed', partes),
  ].join('\r\n');
}

/** Entrega un mensaje por Gmail. `conectar` se cambia en las pruebas por un servidor falso. */
export function entregar({ usuario, clave, para, mensaje }, conectar = () => tls.connect({ port: 465, host: 'smtp.gmail.com', servername: 'smtp.gmail.com' })) {
  // Lo que se espera de cada respuesta y lo que se contesta a continuación.
  const pasos = [
    [['220'], 'EHLO catedra'],
    [['250'], `AUTH PLAIN ${Buffer.from(`\0${usuario}\0${clave}`).toString('base64')}`],
    [['235'], `MAIL FROM:<${usuario}>`],
    [['250'], `RCPT TO:<${para}>`],
    [['250', '251'], 'DATA'],
    [['354'], `${mensaje.replace(/(^|\r\n)\./g, '$1..')}\r\n.`],
    [['250'], 'QUIT'],
  ];
  return new Promise((listo, fallo) => {
    const s = conectar();
    let pendiente = '', paso = 0, hecho = false;
    const terminar = (error) => {
      if (hecho) return;
      hecho = true;
      s.end();
      if (error) { s.destroy(); fallo(error); } else listo();
    };
    s.setEncoding('utf8');
    s.setTimeout(20000, () => terminar(new Error('smtp: sin respuesta')));
    s.on('error', () => terminar(new Error('smtp: sin conexión')));
    s.on('close', () => terminar(new Error('smtp: conexión cerrada')));
    s.on('data', (trozo) => {
      pendiente += trozo;
      let fin;
      while (!hecho && (fin = pendiente.indexOf('\n')) >= 0) {
        const renglon = pendiente.slice(0, fin);
        pendiente = pendiente.slice(fin + 1);
        if (renglon[3] === '-') continue;                        // respuesta de varios renglones
        const codigo = renglon.slice(0, 3);
        if (!pasos[paso][0].includes(codigo)) return terminar(new Error(`smtp: ${codigo} en el paso ${paso}`));
        s.write(`${pasos[paso][1]}\r\n`);
        if (++paso === pasos.length) terminar();
      }
    });
  });
}
