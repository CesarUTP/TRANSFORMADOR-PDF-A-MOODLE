// correo.js — «Enviar por correo» en la pantalla de descargas. La primera vez confirma la dirección con un código;
// después el permiso queda en el teléfono. Los archivos los arma el servidor (docs/api) a partir de las notas.

const $ = (id) => document.getElementById(id);
const CORREO = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

/**
 * `cuenta()` devuelve lo guardado ({correo, permiso} o null) y `recordar` lo cambia; `pedido()` devuelve
 * {informe, columna, hayCorreos} de lo que está elegido en la pantalla, o null si algo está mal escrito.
 */
export function iniciarCorreo({ cuenta, recordar, pedido }) {
  let ficha = '', destino = '';
  const decir = (mensaje, bien = false) => {
    $('correo-estado').textContent = mensaje;
    $('correo-estado').classList.toggle('bien', bien);
  };

  function pintar() {
    const guardada = cuenta();
    const paso = guardada ? 'enviar' : ficha ? 'codigo' : 'direccion';
    if (paso === 'codigo') $('correo-caja').open = true;      // esperando el código: que no quede plegado
    for (const p of ['direccion', 'codigo', 'enviar']) $(`correo-paso-${p}`).hidden = p !== paso;
    $('correo-destino').textContent = destino;
    $('correo-confirmado').textContent = guardada?.correo || '';
    decir(navigator.onLine ? '' : 'Sin internet: descarga los archivos o envíalos cuando haya conexión.');
    const moodle = !!pedido()?.hayCorreos;
    $('correo-con-moodle').hidden = !moodle;
    if (!moodle) $('correo-con-moodle').querySelector('input').checked = false;
    return paso;
  }

  async function llamar(cuerpo) {
    let respuesta;
    try {
      respuesta = await fetch('/api/reporte', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo), signal: AbortSignal.timeout?.(45000) });
    } catch { throw new Error('No se pudo conectar. Revisa tu internet.'); }
    const datos = await respuesta.json().catch(() => null);
    if (!respuesta.ok || !datos) {
      const error = new Error(datos?.error || 'El envío por correo no está disponible aquí. Descarga los archivos.');
      error.estado = respuesta.status;
      throw error;
    }
    return datos;
  }

  async function pedirCodigo() {
    const correo = $('correo').value.trim().toLowerCase();
    if (!CORREO.test(correo)) {
      $('correo').setAttribute('aria-invalid', 'true');
      $('correo').focus();
      return decir('Revisa el correo.');
    }
    decir('Enviando el código…');
    const d = await llamar({ accion: 'codigo', correo });
    ficha = d.ficha;
    destino = correo;
    pintar();
    $('codigo').value = '';
    $('codigo').focus();
    decir('Te enviamos el código. Si no aparece, mira en la carpeta de no deseados.', true);
  }

  async function confirmar() {
    const codigo = $('codigo').value.trim();
    if (codigo.length !== 6) { $('codigo').focus(); return decir('El código tiene 6 letras y números.'); }
    decir('Comprobando…');
    const d = await llamar({ accion: 'verificar', correo: destino, codigo, ficha });
    recordar({ correo: destino, permiso: d.permiso });
    ficha = '';
    pintar();
    decir('Correo confirmado.', true);
  }

  async function enviar() {
    const formatos = [...$('correo-form').querySelectorAll('input[name="formato"]:checked')].map((c) => c.value);
    if (!formatos.length) return decir('Elige qué adjuntar.');
    const p = pedido();
    if (!p) return;
    if (!p.informe.filas.length) return decir('Todavía no hay notas que enviar.');
    const { correo, permiso } = cuenta();
    decir('Enviando…');
    await llamar({ accion: 'enviar', correo, permiso, formatos, informe: p.informe, columna: p.columna });
    decir(`Enviado a ${correo}.`, true);
  }

  $('correo-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const botones = [...$('correo-form').querySelectorAll('button')];
    const paso = cuenta() ? enviar : ficha ? confirmar : pedirCodigo;
    botones.forEach((b) => { b.disabled = true; });            // que un doble toque no envíe dos veces
    try {
      await paso();
    } catch (e) {
      if (e.estado === 401) { recordar(null); pintar(); }
      decir(e.message);
    } finally {
      botones.forEach((b) => { b.disabled = false; });
    }
  });
  $('correo').addEventListener('input', () => $('correo').removeAttribute('aria-invalid'));
  $('correo-otro').addEventListener('click', () => { ficha = ''; pintar(); $('correo').focus(); });
  $('correo-cambiar').addEventListener('click', () => { recordar(null); ficha = ''; pintar(); $('correo').focus(); });

  return { pintar };
}
