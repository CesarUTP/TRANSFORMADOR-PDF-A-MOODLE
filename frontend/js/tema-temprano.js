/**
 * tema-temprano.js — pone el tema ANTES de dibujar la página (script clásico, sin módulos, en el <head>).
 *
 * app.js aplica el tema cuando ya cargó todo; hasta entonces la página salía en claro y, con el tema oscuro, al
 * pasar de la apertura a la app se veía un destello blanco. Misma regla que ui/tema.js `temaInicial()`: la dirección
 * (?tema=) y, si no, lo guardado. No quita el parámetro: eso lo hace temaInicial() después.
 */
(function () {
  try {
    var tema = new URLSearchParams(location.search).get('tema');
    if (tema !== 'claro' && tema !== 'oscuro') tema = localStorage.getItem('conversor.tema');
    if (tema !== 'oscuro') return;
    document.documentElement.setAttribute('data-theme', 'dark');
    var meta = document.querySelector('meta[name="color-scheme"]');
    if (meta) meta.setAttribute('content', 'dark');
  } catch (e) { /* sin dirección ni almacenamiento: queda en claro */ }
})();
