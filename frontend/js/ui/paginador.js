/**
 * paginador.js — «‹ Página [5] de 11 ›» de una vista previa: las flechas y el número, que se puede escribir para
 * saltar. El número cambia en cuanto se pide la página (no cuando llega su imagen): así dos clics avanzan dos.
 */

/** `ir(pagina)` se llama solo cuando el docente pide OTRA página. `aviso` (opcional) la anuncia al lector de pantalla. */
export function crearPaginador({ anterior, siguiente, numero, total, aviso = null, rotulo = null, ir }) {
  let pagina = 1;
  let paginas = 1;
  let escrito = '1';                                  // lo último que puso el programa en la caja

  function pintar() {
    // Si está escribiendo un número, una respuesta que llega no se lo pisa.
    if (document.activeElement !== numero || numero.value === escrito) numero.value = String(pagina);
    escrito = String(pagina);
    total.textContent = String(paginas);
    numero.disabled = paginas <= 1;
    anterior.disabled = pagina <= 1;
    siguiente.disabled = pagina >= paginas;
  }

  const acotar = n => Math.min(Math.max(n, 1), paginas);

  function pedir(n) {
    const nueva = acotar(n);
    const cambia = nueva !== pagina;
    pagina = nueva;
    numero.value = escrito = String(pagina);
    pintar();
    if (!cambia) return;
    if (aviso) aviso.textContent = `${rotulo ? rotulo.textContent : 'Página'} ${pagina} de ${paginas}`;
    ir(pagina);
  }

  function saltar() {
    const texto = numero.value.trim();
    if (/^\d+$/.test(texto)) pedir(Number(texto));
    else numero.value = String(pagina);
  }

  anterior.addEventListener('click', () => pedir(pagina - 1));
  siguiente.addEventListener('click', () => pedir(pagina + 1));
  numero.addEventListener('click', () => numero.select());
  numero.addEventListener('focus', () => numero.select());
  numero.addEventListener('change', saltar);
  numero.addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    e.preventDefault();                               // dentro de un formulario, Enter lo enviaría
    saltar();
    numero.select();
  });

  return {
    /** Lo que se está viendo: la página y cuántas hay. No llama a `ir`. */
    poner(p, n) {
      paginas = Math.max(1, n);
      pagina = acotar(p);
      pintar();
    },
  };
}
