// instalar.js — guardar el asistente en el teléfono como aplicación. Android lo ofrece con un botón del navegador; en
// iPhone solo se puede desde «Compartir», así que se explica.

export function iniciarInstalacion({ alCambiar, explicar }) {
  let oferta = null;
  const instalada = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const esApple = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); oferta = e; alCambiar(); });
  addEventListener('appinstalled', () => { oferta = null; alCambiar(); });
  return {
    instalada,
    esApple,
    async pedir() {
      if (!oferta) return explicar(esApple() ? 'apple' : 'otro');
      const esta = oferta;
      oferta = null;                // cada oferta del navegador sirve una sola vez
      await esta.prompt();
      alCambiar();
    },
  };
}
