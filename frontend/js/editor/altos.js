/**
 * altos.js — el alto de los campos de texto del editor, que crecen con lo que llevan.
 */

// Hace crecer un <textarea> verticalmente para mostrar todo su contenido
// sin barra de scroll interna ni redimensionado manual. Los campos de una
// sola línea lógica (parejas, fragmentos de completar) no aceptan Enter:
// en el XML serían un salto de línea que el docente no quiso escribir.
//
// Recibe TODOS los de una vez: se mide todo y después se escribe todo. De uno en uno, cada medida obligaba al navegador a
// acomodar la página entera otra vez, y con 100 preguntas agregar o borrar una tardaba segundos.
export function autoGrowTextareas(campos) {
  const lista = [...campos];
  for (const el of lista) {
    if (el.dataset.autoGrowBound) continue;
    el.addEventListener('input', () => _ajustarAltos([el]));
    if (el.classList.contains('single-line')) {
      el.addEventListener('keydown', e => { if (e.key === 'Enter') e.preventDefault(); });
    }
    el.dataset.autoGrowBound = '1';
  }
  _ajustarAltos(lista);
}
export const autoGrowTextarea = el => autoGrowTextareas([el]);

function _ajustarAltos(lista) {
  // Los que tapa el editor con formato no se ven nunca; una tarjeta plegada u oculta por el filtro no tiene medidas: se
  // recalcula al volver a mostrarse (ver filterQuestionsByType y abrirTarjeta).
  const visibles = lista.filter(el => !el.classList.contains('cr-oculto') && el.getClientRects().length);
  visibles.forEach(el => { el.style.height = 'auto'; });
  const altos = visibles.map(el => el.scrollHeight);
  visibles.forEach((el, i) => { el.style.height = `${altos[i] + 2}px`; });
}
