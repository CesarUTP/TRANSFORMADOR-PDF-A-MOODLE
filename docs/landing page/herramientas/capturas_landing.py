"""
capturas_landing.py — las capturas de la landing con una evaluación REAL creada con Cato (reproducida, sin llamar a la IA).

    # 1) la demostración (datos inventados, base temporal, sin Gemini) en el puerto 8794: scripts/servidor_demo_manual.py
    # 2) las capturas (Playwright y pypdfium2 en un entorno aparte, como scripts/capturas_manual_usuario.py):
    <venv>/bin/python "docs/landing page/herramientas/capturas_landing.py" <carpeta de salida>

Con «--cato», «--imagen», «--telefono» o «--telefono-editor» toma solo esa parte. Las de teléfono son la aplicación con la
ventana en su ancho mínimo (500 px), para que en una pantalla pequeña la letra se lea.

La evaluación es el caso grabado «fisica-problemas-8» (tests/cato_grabaciones): tablas, fórmulas y ocho preguntas. Se abre
como Moodle XML en el editor y se exporta como lo haría un docente. Deja PNG; se pasan a WebP al elegirlas.
"""

import base64
import io
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "scripts"))
SALIDA = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path("capturas-landing").resolve()
SALIDA.mkdir(parents=True, exist_ok=True)

import capturas_manual_usuario as M  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

M.SALIDA, M.SIN_MARCAS = SALIDA, True

class DesdeArriba(M.Capturador):
    """El recorrido de Cato del manual, con cada paso visto desde arriba."""
    def foto(self, nombre, marcas=(), elemento=None, clip=None):
        self.p.evaluate("document.querySelectorAll('*').forEach(e => { if (e.scrollTop > 0) e.scrollTop = 0; })")
        self.esperar(300)
        super().foto(nombre, marcas, elemento, clip)


class Estrecha(DesdeArriba):
    """Las mismas pantallas con la ventana en su ancho mínimo: en un teléfono la letra se lee (unos 10 px en vez de 4).
    Se recorta la barra superior para que empiece en lo que explica el texto."""
    def foto(self, nombre, marcas=(), elemento=None, clip=None):
        super().foto("tel-" + nombre, marcas, elemento, {"x": 0, "y": 68, "width": 500, "height": 620} if not elemento else None)


def main() -> None:
    xml = M.crear_xml("fisica-problemas-8", 5, "Parcial 1 de Fisica")
    with sync_playwright() as pw:
        nav = pw.chromium.launch(channel="chrome", headless=True)
        ctx = nav.new_context(viewport={"width": 1200, "height": 800}, device_scale_factor=2, locale="es-PA", color_scheme="light", reduced_motion="reduce")
        page = ctx.new_page()
        page.set_default_timeout(12000)
        c = M.Capturador(page)
        if "--cato" in sys.argv:
            M.ANCHO, M.ALTO = 1200, 800
            M.g_cato(page, DesdeArriba(page), {})
            nav.close()
            return
        if "--imagen" in sys.argv:
            M.con_imagen(page, c, 1200, 900, "imagen.png")
            M.con_imagen(page, c, 500, 760, "tel-imagen.png")
            nav.close()
            return
        if "--telefono" in sys.argv:
            M.ANCHO, M.ALTO = 500, 688
            M.g_cato(page, Estrecha(page), {})
            M.g_materias(page, Estrecha(page), {})
            M.g_original_word(page, Estrecha(page), {})
            nav.close()
            return
        if "--telefono-editor" in sys.argv:
            M.ANCHO, M.ALTO = 500, 688
            M.abrir_xml(page, c, xml)
            page.set_viewport_size({"width": 500, "height": 720})
            for i in (2, 5):
                page.evaluate("document.querySelectorAll('.editor-card').forEach((t, k) => { t.id = 'tj' + k; })")
                page.evaluate("(i) => { const t = document.getElementById('tj' + i); scrollTo({top: t.getBoundingClientRect().top + scrollY - 150, behavior: 'instant'}); }", i)
                c.esperar(500)
                c.foto(f"tel-editor-p{i + 1}.png")
            nav.close()
            return
        M.abrir_xml(page, c, xml)
        page.set_viewport_size({"width": 1200, "height": 800})
        c.arriba()
        c.foto("editor-inicio.png")
        for i in (2, 5):                                     # la de la fórmula y la de la tabla
            page.evaluate("document.querySelectorAll('.editor-card').forEach((t, k) => { t.id = 'tj' + k; })")
            page.evaluate("(i) => { const t = document.getElementById('tj' + i); scrollTo({top: t.getBoundingClientRect().top + scrollY - 150, behavior: 'instant'}); }", i)
            c.esperar(600)
            c.foto(f"editor-p{i + 1}.png")
        celda = page.locator("#tj5 td").first
        celda.click()
        c.esperar(700)
        page.evaluate("scrollTo({top: document.getElementById('tj5').getBoundingClientRect().top + scrollY - 170, behavior: 'instant'})")
        c.esperar(500)
        page.set_viewport_size({"width": 1200, "height": 960})          # más alta: en la página ocupa dos filas
        page.evaluate("scrollTo({top: document.getElementById('tj5').getBoundingClientRect().top + scrollY - 170, behavior: 'instant'})")
        c.esperar(400)
        c.foto("editor-tabla.png")
        page.locator("#tj5 [data-accion='abrirMasConCato']").click()
        c.esperar(700)
        page.set_viewport_size({"width": 640, "height": 900})          # en una pantalla estrecha: así se lee en la página
        c.esperar(500)
        c.foto("mas-con-cato.png", elemento="#tj5 .q-tipo-ia")
        page.set_viewport_size({"width": 1200, "height": 800})
        c.esperar(300)
        page.locator("#tj5 .q-tipo-cancelar").first.click()
        page.locator("#tj2 .ProseMirror").first.click()
        c.esperar(400)
        page.locator("#tj2 .ProseMirror .katex").first.click()          # un clic en la fórmula abre su editor
        c.esperar(2500)
        if page.locator("#modal-formula").is_visible():
            c.foto("formula.png", elemento="#modal-formula .modal-box")
            page.click("#btn-formula-cancelar")
            c.esperar(500)
        else:
            print("aviso: no abrió el editor de fórmulas")
        if "--editor" in sys.argv:
            nav.close()
            return
        # La exportación y el papel de verdad.
        page.click("#btn-generate-xml")
        page.wait_for_selector("#panel-success", state="visible")
        c.esperar(1500)
        page.click("#btn-exportar-pdf")
        page.wait_for_selector("#vista-pdf.open")
        c.esperar(3500)
        c.ocultar_robot()
        c.sin_avisos_flotantes()
        page.click("#pdf-tab-respuestas")
        c.esperar(500)
        with page.expect_response(lambda r: "previa" in r.url, timeout=20000) as previa:
            page.locator("label:has(input[name='como_contestan'][value='aparte'])").click()
        c.esperar(2500)
        c.foto("exportar.png")
        cuerpo = previa.value.request.post_data_json
        print("cuerpo:", list(cuerpo), {k: v for k, v in cuerpo.get("datos", {}).items() if k in ("contenido", "documento", "formato", "letra")})
        import pypdfium2
        for doc in ("examen", "hoja", "clave"):
            pedido = {**cuerpo, "datos": {**cuerpo["datos"], "documento": doc, "formato": "pdf"}}
            for k in ("pagina", "ancho"):
                pedido.pop(k, None)
            datos = page.evaluate("""async (cuerpo) => {
              const { apiFetch } = await import('/js/api.js');
              const r = await apiFetch('/api/exportar_examen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
              if (!r.ok) return 'ERROR ' + r.status + ' ' + (await r.text()).slice(0, 300);
              const b = new Uint8Array(await r.arrayBuffer()); let s = ''; for (const x of b) s += String.fromCharCode(x); return btoa(s);
            }""", pedido)
            if datos.startswith("ERROR"):
                print(doc, datos)
                continue
            pdf = pypdfium2.PdfDocument(io.BytesIO(base64.b64decode(datos)))
            for n in range(min(2, len(pdf))):
                pdf[n].render(scale=2.2).to_pil().save(SALIDA / f"papel-{doc}-{n + 1}.png")
                print("  ", f"papel-{doc}-{n + 1}.png")
        nav.close()
    for a in M.avisos:
        print("aviso:", a)


if __name__ == "__main__":
    main()
