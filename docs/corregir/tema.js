// tema.js — la apariencia elegida (claro, oscuro o la del teléfono), aplicada antes de dibujar para que no haya destello.
// Script clásico en el <head>: sin elección, la aplicación abre en claro.
(() => {
  const LLAVE = 'catedra.corregir.tema';
  const oscuroDelTelefono = matchMedia('(prefers-color-scheme: dark)');
  const leer = () => {
    try { const t = localStorage.getItem(LLAVE); return t === 'oscuro' || t === 'sistema' ? t : 'claro'; } catch { return 'claro'; }
  };
  const aplicar = (tema) => {
    document.documentElement.dataset.tema = tema;
    const oscuro = tema === 'oscuro' || (tema === 'sistema' && oscuroDelTelefono.matches);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = oscuro ? '#090d16' : '#ffffff';
    const esquema = document.querySelector('meta[name="color-scheme"]');     // para que no haya un destello antes de la hoja de estilos
    if (esquema) esquema.content = oscuro ? 'dark' : 'light';
  };
  aplicar(leer());
  oscuroDelTelefono.addEventListener('change', () => aplicar(leer()));
  window.catedraTema = {
    leer,
    elegir(tema) {
      try { if (tema === 'claro') localStorage.removeItem(LLAVE); else localStorage.setItem(LLAVE, tema); } catch { /* modo privado: dura lo que la pestaña */ }
      aplicar(tema);
    },
  };
})();
