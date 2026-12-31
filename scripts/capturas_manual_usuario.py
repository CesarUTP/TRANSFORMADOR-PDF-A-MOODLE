"""
capturas_manual_usuario.py — toma las capturas de pantalla del Manual de usuario de Cátedra.

    # 1) la aplicación de demostración (datos inventados, base temporal, sin Gemini):
    (cd backend && venv/bin/python ../scripts/servidor_demo_manual.py) &
    # 2) las capturas (necesita Playwright; no forma parte del proyecto, se instala aparte y usa tu Chrome):
    python3 -m venv /tmp/pw-venv && /tmp/pw-venv/bin/pip install playwright pillow
    /tmp/pw-venv/bin/python scripts/capturas_manual_usuario.py            # todas
    /tmp/pw-venv/bin/python scripts/capturas_manual_usuario.py editor pdf # solo esos grupos

Deja los PNG en docs/manual-usuario/fuente/capturas/. Cada captura lleva números ámbar sobre los elementos de los que
habla el manual (se dibujan sobre la página, no son parte de la aplicación). Las capturas SE GUARDAN en el repositorio
para que el manual se pueda regenerar sin Playwright (scripts/generar_manual_usuario.py). El último grupo («sinclave»)
borra la clave falsa: antes de otra tanda hay que reiniciar el servidor de demostración.
"""

import io
import os
import re
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

from playwright.sync_api import sync_playwright

try:
    from PIL import Image, ImageDraw
except ImportError:  # sin Pillow se guardan tal cual
    Image = None

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "docs" / "manual-usuario" / "fuente" / "capturas"
# CAPTURAS_LIMPIAS=<carpeta>: las mismas capturas SIN los números ámbar y en otra carpeta (las usan las publicaciones de redes).
if os.environ.get("CAPTURAS_LIMPIAS"):
    SALIDA = Path(os.environ["CAPTURAS_LIMPIAS"]).resolve()
SIN_MARCAS = bool(os.environ.get("CAPTURAS_LIMPIAS"))
URL = "http://127.0.0.1:8794/#t=prueba-local"
VERSION = re.search(r'APP_VERSION: str = "([^"]+)"', (RAIZ / "backend" / "config.py").read_text(encoding="utf-8")).group(1)
ANCHO, ALTO, ESCALA = 1280, 800, 1.5

PDF_MINIMO = (b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
              b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
              b"4 0 obj<</Length 74>>stream\nBT /F1 14 Tf 72 700 Td (Parcial 1 de Geografia: ejemplo) Tj ET\nendstream\nendobj\n"
              b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R/Size 6>>\n%%EOF\n")

# Un «capítulo de libro» inventado: largo y con solo tres preguntas, para el aviso de material de estudio.
_PARRAFO = ("El ciclo del agua describe cómo el agua se mueve entre la superficie y la atmósfera, impulsada por la energía "
            "del Sol, y cómo vuelve a la tierra en forma de lluvia que alimenta los ríos y los acuíferos de cada cuenca. ")
LIBRO = ("Capítulo 4. El agua\n" + _PARRAFO * 90 + "\nPreguntas de repaso\n1. ¿Qué es la evaporación?\n"
         "2. ¿Qué es una cuenca?\n3. ¿Por qué llueve?\n").encode("utf-8")

JS_MARCA = """([sel, n, esquina, dx, dy]) => {
  const el = [...document.querySelectorAll(sel)].find(e => { const r = e.getBoundingClientRect(); return r.width || r.height; });
  if (!el) return false;
  const r = el.getBoundingClientRect();
  const m = document.createElement('div');
  m.className = '__marca';
  m.textContent = String(n);
  const x = esquina === 'der' ? r.right - 4 : esquina === 'centro' ? r.left + r.width / 2 - 13 : r.left - 10;
  const y = esquina === 'abajo' ? r.bottom - 8 : r.top - 10;
  m.style.cssText = `position:fixed;z-index:99999;left:${x + (dx || 0)}px;top:${y + (dy || 0)}px;width:26px;height:26px;border-radius:50%;
    background:#fbbf24;color:#1e3a5f;font:800 14px/26px Outfit,system-ui,sans-serif;text-align:center;border:2px solid #1e3a5f;pointer-events:none;`;
  // Dentro de una ventana modal la marca tiene que ir dentro de ella para quedar en la captura del elemento.
  (el.closest('.modal-box') || document.body).appendChild(m);
  return true;
}"""

avisos = []


def guardar_png(datos: bytes, nombre: str, radio: int = 0) -> None:
    """`radio`: el de las esquinas de una ventana, en píxeles; fuera de ellas queda blanco (si no, se ve el velo oscuro)."""
    SALIDA.mkdir(parents=True, exist_ok=True)
    ruta = SALIDA / nombre
    if Image is not None:
        im = Image.open(io.BytesIO(datos)).convert("RGB")
        if radio:
            dentro = Image.new("L", im.size, 0)
            ImageDraw.Draw(dentro).rounded_rectangle((2, 2, im.width - 3, im.height - 3), radius=radio, fill=255)
            im = Image.composite(im, Image.new("RGB", im.size, (255, 255, 255)), dentro)
        im.save(ruta, "PNG", optimize=True)
    else:
        ruta.write_bytes(datos)
    print("  ", nombre)


class Capturador:
    def __init__(self, page):
        self.p = page

    def esperar(self, ms=450):
        self.p.wait_for_timeout(ms)

    def quitar_marcas(self):
        self.p.evaluate("document.querySelectorAll('.__marca').forEach(m => m.remove())")

    def marcas(self, lista):
        """lista: [(selector, número, esquina='izq', dx=0, dy=0)]. Quita las marcas viejas antes."""
        self.quitar_marcas()
        if SIN_MARCAS:
            return
        for item in lista:
            sel, n = item[0], item[1]
            esquina = item[2] if len(item) > 2 else "izq"
            dx = item[3] if len(item) > 3 else 0
            dy = item[4] if len(item) > 4 else 0
            if not self.p.evaluate(JS_MARCA, [sel, n, esquina, dx, dy]):
                avisos.append(f"no encontré {sel} (marca {n})")

    def foto(self, nombre, marcas=(), elemento=None, clip=None):
        self.marcas(list(marcas))
        self.esperar(250)
        if elemento:
            datos = self.p.locator(elemento).first.screenshot(animations="disabled")
        else:
            datos = self.p.screenshot(clip=clip, animations="disabled")
        guardar_png(datos, nombre, round(29 * ESCALA) if elemento and ".modal-box" in elemento and not SIN_MARCAS else 0)
        self.quitar_marcas()

    def alrededor(self, selector, izq=20, arriba=20, ancho=1000, alto=300):
        """Un recorte (en píxeles de la ventana) con la esquina a `izq`/`arriba` del elemento."""
        bb = self.p.locator(selector).first.bounding_box()
        return {"x": max(0, bb["x"] - izq), "y": max(0, bb["y"] - arriba), "width": ancho, "height": alto}

    def ocultar_robot(self, ocultar=True):
        self.p.evaluate(f"(() => {{ const a = document.getElementById('asistente'); if (a) a.style.display = '{'none' if ocultar else ''}'; }})()")

    def arriba(self):
        self.p.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")

    def sin_avisos_flotantes(self):
        self.p.evaluate("document.querySelectorAll('.toast, #toast-container > *').forEach(t => t.remove())")


def recargar(page, c):
    page.set_viewport_size({"width": ANCHO, "height": ALTO})
    page.goto("about:blank")                    # al salir del editor se guarda un borrador: se borra DESPUÉS de salir
    page.goto(URL)
    page.evaluate("localStorage.clear()")
    page.goto("about:blank")
    page.goto(URL)                              # otra vez con la dirección completa: ahí va la clave de acceso de prueba
    page.wait_for_selector("#inicio-documento")
    c.esperar(1200)
    c.ocultar_robot()


def abrir_materia(page, c, materia):
    page.click("#btn-materias")
    page.wait_for_selector(".vm-tarjetas")
    page.locator(".vm-tarjeta-boton", has_text=materia).first.click()
    page.wait_for_selector("[data-accion='reabrirExamen']")
    c.esperar(700)


def abrir_examen(page, c, materia, archivo):
    """Mis materias → una materia → «Abrir» una evaluación: la deja en el editor."""
    abrir_materia(page, c, materia)
    fila = page.locator("#vm-cuerpo li, #vm-cuerpo article, #vm-cuerpo .vm-fila").filter(has_text=archivo).first
    fila.locator("[data-accion='reabrirExamen']").first.click()
    page.wait_for_selector("#panel-editor", state="visible")
    c.esperar(1800)
    c.ocultar_robot()
    c.sin_avisos_flotantes()
    c.arriba()


def soltar_barras(page):
    """La cabecera y las barras que se quedan fijas taparían el principio de lo que se fotografía entero."""
    page.evaluate("""[...document.querySelectorAll('body *')].filter(e => ['sticky', 'fixed'].includes(getComputedStyle(e).position)
        && !e.closest('.modal-backdrop')).forEach(e => { e.style.position = 'static'; })""")


def tarjeta(page, c, indice):
    """Pone ids tj0, tj1… a las tarjetas, abre la pedida y la deja a la vista."""
    soltar_barras(page)
    page.set_viewport_size({"width": ANCHO, "height": 1100})
    page.evaluate("document.querySelectorAll('.editor-card').forEach((t, i) => { t.id = 'tj' + i; })")
    page.evaluate("(k) => { const t = document.getElementById('tj' + k); if (t.dataset.abierta === undefined) t.querySelector(\"[data-accion='alternarTarjeta']\").click(); }", indice)
    c.esperar(600)
    page.evaluate("(k) => document.getElementById('tj' + k).scrollIntoView({block: 'center', behavior: 'instant'})", indice)
    c.esperar(500)
    return f"#tj{indice}"


# ── Grupos de capturas ────────────────────────────────────────────────

def g_inicio(page, c, ctx):
    recargar(page, c)
    c.foto("00-inicio.png", clip={"x": 100, "y": 0, "width": 1080, "height": 640},
           marcas=[("#inicio-documento", 1, "izq", 6, 6), ("#inicio-cero", 2, "izq", 6, 6), ("#inicio-xml", 3, "izq", 6, 6)])
    page.click("#inicio-cero")
    c.esperar(1200)
    c.ocultar_robot()
    page.fill("#nuevo-nombre", "Quiz 5 de Geografía")
    page.keyboard.press("Tab")
    c.esperar(500)
    c.arriba()
    c.foto("00b-desde-cero.png", clip={"x": 60, "y": 0, "width": 1160, "height": 800},
           marcas=[("#editor-datos", 1), (".editor-vacio .elegir-tipo, .editor-vacio", 2)])


def g_cargar(page, c, ctx):
    recargar(page, c)
    page.click("#inicio-documento")
    c.esperar(900)
    c.ocultar_robot()
    c.arriba()
    c.foto("01-cargar.png", clip={"x": 100, "y": 0, "width": 1080, "height": 800},
           marcas=[("#drop-zone", 1, "izq", 6, 6), ("#category-input", 2), ("#points-input", 3), ("#materia-select", 4), ("#actividad-input", 5)])
    page.set_input_files("#file-input", {"name": "Parcial 1 de Geografía.pdf", "mimeType": "application/pdf", "buffer": PDF_MINIMO})
    c.esperar(900)
    page.evaluate("document.getElementById('btn-convert').scrollIntoView({block: 'center', behavior: 'instant'})")
    c.esperar(300)
    c.foto("02-convertir.png", clip={"x": 100, "y": 40, "width": 1080, "height": 720},
           marcas=[("#file-name", 1, "izq", -4, -2), ("#btn-convert", 2)])
    # Material de estudio: se detiene antes de la IA (el chequeo es local; no se llama a Gemini).
    recargar(page, c)
    page.click("#inicio-documento")
    c.esperar(700)
    page.set_input_files("#file-input", {"name": "Capítulo 4 - El agua.txt", "mimeType": "text/plain", "buffer": LIBRO})
    c.esperar(700)
    page.click("#btn-convert")
    page.wait_for_selector("#modal-confirm.open", timeout=15000)
    c.esperar(900)
    c.foto("02b-material.png", elemento="#modal-confirm .modal-box")
    page.keyboard.press("Escape")
    recargar(page, c)
    page.click("#inicio-xml")
    c.esperar(900)
    c.ocultar_robot()
    c.arriba()
    c.foto("01b-xml.png", clip={"x": 100, "y": 0, "width": 1080, "height": 640})


def g_editor(page, c, ctx):
    recargar(page, c)
    abrir_examen(page, c, "Geografía", "parcial1_geografia.pdf")
    c.esperar(3500)
    c.sin_avisos_flotantes()
    c.arriba()
    page.click("#cinta-tab-evaluacion")                  # ahí están Mostrar, los puntos y la ayuda de Cato (3.28)
    c.esperar(400)
    c.foto("03-revision.png", clip={"x": 60, "y": 0, "width": 1160, "height": 800},
           marcas=[("[data-accion='toggleFilterMenu']", 1), ("[data-accion='togglePointsToolMenu']", 2), ("[data-accion='alternarTodas']", 3),
                   ("#review-rail", 4), ("#btn-generate-xml", 5)])
    page.click("[data-accion='toggleFilterMenu']")
    c.esperar(500)
    c.foto("04-filtro.png", clip=c.alrededor("[data-accion='toggleFilterMenu']", 20, 70, 1000, 260))
    page.click("[data-accion='toggleFilterMenu']")
    page.click("[data-accion='togglePointsToolMenu']")
    c.esperar(500)
    page.fill(".points-type-input[data-type=multichoice]", "3")
    c.esperar(400)
    c.foto("05-puntos.png", [(".points-type-input[data-type=multichoice]", 1), (".points-type-sub[data-type=multichoice]", 2, "der", 0, -6),
                             ("#points-type-total", 3, "izq", -22, 0), ("[data-accion='applyPointsDistribution']", 4)],
           clip=c.alrededor("[data-accion='togglePointsToolMenu']", 400, 70, 890, 520))
    page.click("[data-accion='togglePointsToolMenu']")
    t = tarjeta(page, c, 2)
    c.foto("05f-revisar.png", [(f"{t} .proc-pagina", 1, "der", -8, -8), (f"{t} .card-revisar", 2, "der", -40, 0)], elemento=t)
    t = tarjeta(page, c, 3)
    c.foto("06-sin-respuesta.png", [(f"{t} .card-issues", 1, "izq", 240, -6), (f"{t} [data-accion='sugerirRespuesta']", 2, "izq", 2, -12)], elemento=t)
    page.evaluate("document.querySelector('#editor-questions-container ~ * .elegir-tipo, .elegir-tipo').scrollIntoView({block: 'center', behavior: 'instant'})")
    c.esperar(300)
    page.click("[data-accion='toggleAddQuestionMenu']")
    c.esperar(700)
    c.foto("05e-agregar.png", elemento=".elegir-tipo")

    recargar(page, c)
    abrir_examen(page, c, "Geografía", "quiz4_lectura.pdf")
    c.sin_avisos_flotantes()
    page.evaluate("document.querySelector('.grupo-compartido').scrollIntoView({block: 'start', behavior: 'instant'})")
    c.esperar(700)
    page.set_viewport_size({"width": ANCHO, "height": 1100})
    soltar_barras(page)
    c.esperar(500)
    c.foto("05d-compartido.png", [(".grupo-compartido .cr-campo, .grupo-compartido .cr-texto", 1), (".grupo-compartido .editor-card", 2)], elemento=".grupo-compartido")

    recargar(page, c)
    abrir_examen(page, c, "Geografía", "quiz3_novedades.pdf")
    c.esperar(1500)
    t = tarjeta(page, c, 0)
    c.foto("05b-opciones-de-mas.png", [(f"{t} .matching-distractor-row", 1, "izq", 12, -4), (f"{t} [data-accion='addMatchingDistractorRow']", 2, "der", 0, -4)], elemento=f"{t} .matching-box")
    t = tarjeta(page, c, 2)
    c.foto("05c-avisos.png", [(f"{t} .card-revisar", 1, "der", -40, 0), (f"{t} .q-nu-answer ~ .card-note", 2, "der", -18, -14)], elemento=t)


def g_original(page, c, ctx):
    recargar(page, c)
    page.evaluate("""async (id) => {
      const { apiFetch } = await import('/js/api.js');
      const { abrirEnEditor } = await import('/js/borrador.js');
      const lista = await (await apiFetch('/api/history')).json();
      const f = lista.find(x => x.filename === 'parcial1_geografia.pdf');
      const d = await (await apiFetch(`/api/history/${f.id}/editor`)).json();
      abrirEnEditor({ filename: d.filename, category: d.category, total_points: d.total_points }, { questions: d.questions, answer_key: d.answer_key, original_id: id });
    }""", ctx["id_original"])
    c.esperar(1800)
    c.ocultar_robot()
    t = tarjeta(page, c, 2)
    page.locator(f"{t} button.proc-boton").first.click()
    page.wait_for_selector("#modal-original.open")
    c.esperar(2500)
    c.foto("07-original.png", elemento="#modal-original .modal-box")


def g_original_word(page, c, ctx):
    """La vista del original de un Word (3.26): los párrafos de la pregunta con sus colores, y «Con lo de alrededor»."""
    import json
    datos = json.loads(Path(os.environ.get("ID_WORD_DEMO", "/tmp/catedra_demo_word.json")).read_text(encoding="utf-8"))
    recargar(page, c)
    page.evaluate("""async (d) => {
      const { abrirEnEditor } = await import('/js/borrador.js');
      abrirEnEditor({ filename: 'parcial_ciencias.docx', category: 'mis-preguntas', total_points: 10 },
        { questions: d.questions, answer_key: d.answer_key, original_id: d.id, original_tipo: 'docx' });
    }""", datos)
    c.esperar(1800)
    c.ocultar_robot()
    t = tarjeta(page, c, 0)
    page.locator(f"{t} button.proc-boton").first.click()
    page.wait_for_selector("#modal-original.open")
    c.esperar(1500)
    page.locator("#orig-vista-pagina").click()
    c.esperar(1500)
    c.foto("07b-original-word.png", elemento="#modal-original .modal-box")


def g_final(page, c, ctx):
    recargar(page, c)
    abrir_examen(page, c, "Cálculo", "quiz2_integrales.pdf")
    page.click("#btn-generate-xml")
    page.wait_for_selector("#panel-success", state="visible")
    c.esperar(2500)
    c.ocultar_robot()
    c.sin_avisos_flotantes()
    page.set_viewport_size({"width": ANCHO, "height": 1190})
    c.arriba()
    c.esperar(500)
    c.foto("08-final.png", clip={"x": 100, "y": 0, "width": 1080, "height": 1190},
           marcas=[("#btn-download", 1), ("#btn-exportar-pdf", 2), ("#btn-back-to-review", 3), ("#exito-materia-sel", 4), ("#points-chart-card", 5), ("#final-exigencia", 6)])


def abrir_exportar_desde_materia(page, c, materia, archivo):
    abrir_materia(page, c, materia)
    fila = page.locator("#vm-cuerpo li, #vm-cuerpo article, #vm-cuerpo .vm-fila").filter(has_text=archivo).first
    fila.locator("[data-accion='exportarPdfHistorial']").first.click()
    page.wait_for_selector("#vista-pdf.open")
    c.esperar(3500)
    c.ocultar_robot()
    c.sin_avisos_flotantes()


def g_pdf(page, c, ctx):
    recargar(page, c)
    page.set_viewport_size({"width": 1200, "height": 860})
    abrir_exportar_desde_materia(page, c, "Cálculo", "quiz2_integrales.pdf")
    c.foto("09-pdf.png", [("#pdf-pestanas", 1, "der", 0, -14), ("#pdf-datos-examen", 2, "der", 0, -4), ("#pdf-grupo-formato", 3, "der", 0, -4),
                          ("#pdf-previa .pdf-vista-marco, #pdf-vista-img", 4, "izq", 6, 6), ("#btn-pdf-exportar", 5)])
    page.click("#pdf-tab-respuestas")
    c.esperar(600)
    page.locator("label:has(input[name='como_contestan'][value='aparte'])").click()
    c.esperar(900)
    c.foto("09d-pdf-respuestas.png", [("#pdf-grupo-incluir", 1, "der", -20, -2), ("#pdf-grupo-hoja-estilo", 2, "der", -20, -2)])
    page.click("#pdf-tab-examen")
    c.esperar(400)
    page.click("#pdf-tab-encabezado")
    c.esperar(600)
    c.foto("10-pdf-formato.png", [("#pdf-sec-encabezado", 1, "der", -20, -2), ("#pdf-grupo-logos", 2, "der", -20, -2)])
    page.set_viewport_size({"width": 1200, "height": 1040})       # la pestaña Diseño es larga: se ve entera
    page.click("#pdf-tab-pagina")
    c.esperar(900)
    c.foto("10c-pdf-diseno.png", [("#pdf-grupo-estilo", 1, "der", -20, -2), ("#pdf-grupo-disposicion", 2, "der", -20, -2), ("#pdf-grupo-pie", 3, "der", -20, -2)],
           elemento="#pdf-config")
    page.set_viewport_size({"width": 1200, "height": 960})
    page.click("#pdf-tab-preguntas")
    c.esperar(2500)
    c.foto("10b-pdf-preguntas.png", [("#pdf-grupo-opciones", 1, "der", -20, -2), ("#pdf-sec-partes", 2, "der", -20, -2), ("#pdf-pts-panel", 3, "der", -18, -12)])
    # «¿Qué quieres imprimir?», normal y en modo folleto
    page.click("#pdf-tab-examen")
    c.esperar(500)
    page.click("#btn-pdf-exportar")
    page.wait_for_selector("#modal-imprimir.open")
    c.esperar(3500)
    c.foto("09b-imprimir.png", [("#imp-documentos", 1, "der", -20, -4), ("#imp-modos", 2, "der", -20, -4), ("#imp-vista-marco", 3, "izq", 6, 6)], elemento="#modal-imprimir .modal-box")
    page.locator("#imp-modos label, #imp-modos button").filter(has_text="folleto").first.click()
    c.esperar(4000)
    c.foto("09c-folleto.png", [("#imp-letra", 1, "der", -20, -14), ("#imp-vista-marco", 2, "izq", 6, 6)], elemento="#modal-imprimir .modal-box")


def _burbujas_de_cedula(rejillas, campos, partes):
    """Las burbujas que rellena un estudiante en la cuadrícula de la primera hoja, como (x, y, cobertura) en mm."""
    rejilla = next((r for r in rejillas or [] if r[0] == 0), None)
    if rejilla is None:
        return []
    _hoja, vertical, paso, *p = rejilla
    lineas = [(p[2 * i] / 10, p[2 * i + 1] / 10) for i in range(len(p) // 2)]
    puntos, col = [], 1                                  # la columna 0 es «Letra»
    for cifras, ancho in zip(partes, campos):
        for j, cifra in enumerate(cifras.zfill(ancho)):
            x, y = lineas[col + j]
            d = int(cifra) * paso / 100
            puntos.append((x, y + d, 0.9) if vertical else (x + d, y, 0.9))
        col += ancho
    return puntos


def g_corregir(page, c, ctx):
    """Corregir con el celular, de punta a punta: la casilla, la hoja, el código y el corrector en un «teléfono».
    La foto es simulada (tests/omr_foto.py): la hoja que sale de Cátedra, rellenada y puesta sobre una mesa."""
    import base64
    import random
    import socket
    import time

    sys.path[:0] = [str(RAIZ / "backend"), str(RAIZ / "tests")]
    import omr
    import omr_foto

    recargar(page, c)
    page.set_viewport_size({"width": 1200, "height": 1100})
    abrir_exportar_desde_materia(page, c, "Cálculo", "quiz2_integrales.pdf")
    page.click("#pdf-tab-respuestas")
    c.esperar(500)
    page.locator("#pdf-corregible").click()
    c.esperar(3500)
    page.locator("#btn-pdf-corregir").scroll_into_view_if_needed()
    c.foto("29-corregible.png", [("#pdf-corregible", 1, "der", -30, -4), ("#pdf-corregir-cuerpo .vpdf-segmentos", 2, "der", -20, -8),
                                 ("#btn-pdf-corregir", 3, "der", -34, -8)], elemento="#pdf-panel-respuestas")
    with page.expect_response("**/api/corregir_enlace") as respuesta:
        page.click("#btn-pdf-corregir")
    enlace = respuesta.value.json()["url"]
    cuerpo = respuesta.value.request.post_data_json
    page.wait_for_selector("#corregir-listo", state="visible")
    c.esperar(900)
    c.foto("31-corregir-qr.png", [("#corregir-qr", 1, "izq", 0, 0), ("#btn-corregir-copiar", 2)], elemento="#modal-corregir .modal-box")

    # La hoja de respuestas en PDF (lo mismo que descargaría el docente), rellenada y «fotografiada».
    cuerpo.pop("versiones", None)
    cuerpo["datos"].update(documento="hoja", formato="pdf")
    pdf = base64.b64decode(page.evaluate("""async (cuerpo) => {
      const { apiFetch } = await import('/js/api.js');
      const r = await apiFetch('/api/exportar_examen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
      const bytes = new Uint8Array(await r.arrayBuffer());
      let s = ''; for (const b of bytes) s += String.fromCharCode(b);
      return btoa(s);
    }""", cuerpo))
    version = omr.desempaquetar_enlace(enlace.split("#d=")[1].split("&")[0])["ver"][0]      # tras «&» va la lista del grupo
    filas = version["f"]
    omr_foto.pagina_en_grises(pdf, 0, 5).save(SALIDA / "30-hoja-corregible.png", "PNG", optimize=True)    # la hoja tal cual se imprime
    print("   30-hoja-corregible.png")
    azar = random.Random(7)
    marcas = {}
    for i, f in enumerate(filas):                                   # f = [letras, correctas, pts, etiqueta, múltiple, hoja, x, y, paso]
        letras, correctas = f[0], f[1]
        buenas = [letras.index(x) for x in correctas]
        if i in (2, 6):                                             # dos respuestas equivocadas, como en un examen real
            buenas = [next(j for j in range(len(letras)) if j not in buenas)]
        for j in buenas:
            marcas[(i, j)] = 1.0
    ppm = 8
    hoja = omr_foto.rellenar(omr_foto.pagina_en_grises(pdf, 0, ppm), [{"letras": f[0], "pos": f[5:]} for f in filas], 0, marcas, ppm, azar,
                             sueltas=_burbujas_de_cedula(version.get("c"), omr.CED_CAMPOS, ("8", "900", "1002")))
    foto = omr_foto.poner_en_mesa(hoja, (1500, 2000), azar, 0.45)
    with tempfile.TemporaryDirectory() as tmp:
        archivo = Path(tmp) / "foto.png"
        foto.save(archivo)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            puerto = s.getsockname()[1]
        servidor = subprocess.Popen([sys.executable, "-m", "http.server", str(puerto), "--bind", "127.0.0.1", "--directory", str(RAIZ / "docs")],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1)
            movil = page.context.browser.new_context(viewport={"width": 390, "height": 760}, device_scale_factor=3, is_mobile=True,
                                                     has_touch=True, locale="es-PA", color_scheme="light")
            tel = movil.new_page()
            tel.set_default_timeout(20000)
            tel.goto(f"http://127.0.0.1:{puerto}/corregir/#d=" + enlace.split("#d=")[1])
            tel.wait_for_selector("#vista-evaluacion", state="visible")
            t = Capturador(tel)
            t.esperar(1200)
            t.foto("33-telefono-ficha.png", [("#escanear-hojas", 1, "der", -34, -6), ("#eval-notas", 2, "der", -30, -6), ("#eval-descargar", 3, "der", -30, -6)])
            tel.click("#escanear-hojas")
            tel.wait_for_selector("#vista-camara", state="visible")
            t.esperar(1500)
            tel.set_input_files("#archivo", str(archivo))
            tel.wait_for_selector("#resultado", state="visible")
            t.esperar(1500)
            t.foto("32-corregir-telefono.png", [("#de", 1, "der", -22, -26), ("#toque", 2, "der", -30, -6)])
            movil.close()
        finally:
            servidor.terminate()


def g_cato_editor(page, c, ctx):
    """Las ayudas con IA del editor. La propuesta es un ejemplo inventado (se responde en el navegador, sin IA)."""
    recargar(page, c)
    abrir_examen(page, c, "Geografía", "parcial1_geografia.pdf")
    c.esperar(3000)
    c.sin_avisos_flotantes()
    c.arriba()
    page.click("#cinta-tab-evaluacion")
    c.esperar(400)
    page.click("[data-accion='toggleCatoMenu']")
    c.esperar(600)
    boton = page.locator("[data-accion='toggleCatoMenu']").bounding_box()
    panel = page.locator("#cato-tool-panel").bounding_box()
    c.foto("34-ayuda-cato.png", [("[data-accion='toggleCatoMenu']", 1, "izq", -4, -8), ("#cato-tool-panel", 2, "der", -14, -10)],
           clip={"x": panel["x"] - 14, "y": boton["y"] - 20, "width": panel["width"] + 28, "height": panel["y"] + panel["height"] - boton["y"] + 34})
    page.click("[data-accion='toggleCatoMenu']")
    page.route("**/api/sugerir_respuesta", lambda r: r.fulfill(json={"tipo": "multichoice", "sugerencia": {"letras": ["B"]},
        "motivo": "La segunda idea es la única que describe el tema sin contradecir el enunciado (ejemplo)."}))
    t = tarjeta(page, c, 3)
    page.click(f"{t} [data-accion='sugerirRespuesta']")
    c.esperar(1500)
    c.sin_avisos_flotantes()
    c.foto("35-sugerir.png", [(f"{t} .q-sugerir", 1, "izq", -6, -6), (f"{t} .q-ia-aceptar", 2, "der", 0, -10)], elemento=t)


def g_versiones(page, c, ctx):
    recargar(page, c)
    page.set_viewport_size({"width": 1200, "height": 1000})
    abrir_exportar_desde_materia(page, c, "Geografía", "banco_geografia.docx")
    page.click("#pdf-ver-activar")
    c.esperar(500)
    page.fill("#pdf-ver-n", "4")
    page.locator("input[name=ver_modo][value=por_tipo]").check(force=True)
    c.esperar(600)
    for tipo, cuota in (("multichoice", "5"), ("matching", "5"), ("truefalse", "5")):
        page.fill(f"#pdf-ver-tipos input[data-tipo={tipo}]", cuota)
    c.esperar(600)
    page.evaluate("document.getElementById('pdf-versiones').scrollIntoView({block: 'start', behavior: 'instant'})")
    c.esperar(500)
    c.foto("11-versiones-plan.png", [("#pdf-ver-activar", 1), ("#pdf-ver-n", 2), ("input[name=ver_modo][value=por_tipo]", 3, "izq", -4, -4),
                                     ("#pdf-ver-tipos", 4, "der", 0, -8), ("#pdf-ver-sin-repetir", 5), ("#btn-pdf-ver-sortear", 6)])
    page.click("#btn-pdf-ver-sortear")
    c.esperar(3000)
    page.evaluate("document.querySelector('#btn-pdf-ver-ajustar-todas')?.closest('details')?.setAttribute('open', '')")
    c.esperar(400)
    page.click("#btn-pdf-ver-ajustar-todas")
    c.esperar(3000)
    c.sin_avisos_flotantes()
    page.evaluate("document.getElementById('pdf-previa').scrollTop = 0; const d = document.getElementById('pdf-ver-detalle'); if (d) d.open = true;")
    c.esperar(600)
    c.foto("12-versiones-revision.png", [("#pdf-ver-tabs .ver-tab", 1), ("#pdf-ver-objetivo", 2), ("#btn-pdf-ver-ajustar-todas", 3), ("#pdf-ver-detalle", 4)])


# ── Una evaluación con tablas, fórmulas e imágenes (la usan también las capturas de la landing) ──

XML = """
import json, sys
sys.argv = ['x']; sys.path[:0] = ['tests', 'backend']
import test_cato_grabado as T
g = json.load(open('tests/cato_grabaciones/%s.json', encoding='utf-8'))
_, s = T.reproducir(g)
qs = s['questions']
for q in qs: q['points'] = %s
xml, _ = T.build_xml(qs, {int(k): v for k, v in s['answer_key'].items()}, category=%r)
open(%r, 'w', encoding='utf-8').write(xml)
"""


def crear_xml(caso: str, puntos: float, categoria: str) -> Path:
    destino = Path(tempfile.gettempdir()) / f"{categoria}.xml"
    subprocess.run([str(RAIZ / "backend/venv/bin/python"), "-c", XML % (caso, puntos, categoria, str(destino))], cwd=RAIZ, check=True)
    return destino


def abrir_xml(page, c, ruta: Path) -> None:
    recargar(page, c)
    page.click("#inicio-xml")
    c.esperar(700)
    page.set_input_files("#file-input", str(ruta))
    c.esperar(700)
    page.locator("#btn-convert").click()
    page.wait_for_selector("#panel-editor .editor-card", state="visible", timeout=30000)
    c.esperar(2200)
    c.ocultar_robot()
    c.sin_avisos_flotantes()


FIGURA = """
const c = document.createElement('canvas'); c.width = 1200; c.height = 620;
const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, 1200, 620); x.lineCap = x.lineJoin = 'round';
const linea = (p, col, w, relleno) => { x.beginPath(); p.forEach(([a, b], i) => x[i ? 'lineTo' : 'moveTo'](a, b)); if (relleno) { x.closePath(); x.fillStyle = relleno; x.fill(); } x.strokeStyle = col; x.lineWidth = w; x.stroke(); };
const texto = (t, a, b, col = '#0f172a', f = '600 38px Arial') => { x.font = f; x.fillStyle = col; x.fillText(t, a, b); };
linea([[150, 520], [1050, 520], [1050, 90]], '#1e3a5f', 6, '#e0f2fe');
x.save(); x.translate(620, 296); x.rotate(-Math.atan2(430, 900)); x.fillStyle = '#fbbf24'; x.strokeStyle = '#1e3a5f'; x.lineWidth = 6; x.fillRect(-80, -92, 160, 92); x.strokeRect(-80, -92, 160, 92); x.restore();
linea([[600, 252], [600, 450]], '#c5163f', 7); linea([[582, 422], [600, 452], [618, 422]], '#c5163f', 7); texto('P', 622, 446, '#c5163f');
linea([[580, 206], [500, 40]], '#0369a1', 7); linea([[498, 74], [499, 40], [528, 60]], '#0369a1', 7); texto('N', 446, 66, '#0369a1');
x.beginPath(); x.arc(150, 520, 150, -Math.atan2(430, 900), 0); x.strokeStyle = '#1e3a5f'; x.lineWidth = 4; x.stroke(); texto('25°', 318, 500);
texto('m = 4 kg', 760, 128);
const b = await new Promise((r) => c.toBlob(r)), d = new DataTransfer(); d.items.add(new File([b], 'plano-inclinado.png', { type: 'image/png' }));
const e = new ClipboardEvent('paste', { bubbles: true, cancelable: true }); Object.defineProperty(e, 'clipboardData', { value: d }); document.activeElement.dispatchEvent(e);
"""


def con_imagen(page, c, ancho: int, alto: int, nombre: str, marcas=(), recorte=None) -> None:
    """Una pregunta con su figura y la pestaña «Imagen» de la cinta (3.34)."""
    recargar(page, c)
    page.set_viewport_size({"width": ancho, "height": alto})
    page.click("#inicio-cero")
    c.esperar(900)
    page.evaluate("[...document.querySelectorAll('.tipo-nuevo')].filter(b => b.getClientRects().length && /m[uú]ltiple/i.test(b.textContent))[0].click()")
    c.esperar(900)
    page.locator(".editor-card .cr-campo [contenteditable]").first.click()
    page.keyboard.type("Un bloque de 4 kg descansa sobre un plano inclinado, como en la figura. ¿Cuál es el valor de la fuerza normal?")
    page.evaluate("async () => {" + FIGURA + "}")
    c.esperar(1200)
    page.click("#cinta-panel-imagen [data-tam='mediana']")
    page.click("#cinta-panel-imagen [data-alin='centro']")
    for i, texto in enumerate(("35,5 N", "39,2 N", "16,6 N", "4,0 N")):
        page.locator(".mc-option-row .cr-texto").nth(i).click()
        page.keyboard.type(texto)
    page.locator(".mc-option-letter").first.click()
    page.locator(".q-image img").first.click()
    c.ocultar_robot()
    c.sin_avisos_flotantes()
    c.esperar(900)
    page.evaluate("scrollTo({top: document.querySelector('.editor-card').getBoundingClientRect().top + scrollY - 200, behavior: 'instant'})")
    c.esperar(500)
    Capturador.foto(c, nombre, marcas, clip=recorte)


COMPLETAR = """Pregunta 1:
La evaporación pasa el agua a estado de [A: vapor] y la condensación forma las [B: nubes / rocas / raíces].

RESPUESTAS
Nº Tipo Respuesta correcta
1 completar A. vapor; B. nubes
"""

ORDENAR = """Pregunta 1:
Ordena las etapas de la fecundación de una flor, desde la llegada del polen.

Elementos:
a. El grano de polen cae en el estigma
b. Crece el tubo polínico
c. El gameto masculino llega al óvulo
d. Se forma el cigoto

RESPUESTAS
Nº Tipo Respuesta correcta
1 ordenar a; b; c; d
"""


def _desde_txt(page, c, nombre, texto):
    """Un TXT en el formato de Cátedra se convierte al instante, sin IA: deja su primera pregunta abierta."""
    recargar(page, c)
    page.click("#inicio-documento")
    c.esperar(700)
    page.set_input_files("#file-input", {"name": nombre, "mimeType": "text/plain", "buffer": texto.encode("utf-8")})
    c.esperar(700)
    page.click("#btn-convert")
    page.wait_for_selector("#panel-editor .editor-card", state="visible", timeout=20000)
    c.esperar(1800)
    c.ocultar_robot()
    c.sin_avisos_flotantes()
    return tarjeta(page, c, 0)


def g_formato(page, c, ctx):
    """La cinta del editor: tabla, fórmula, imagen, «Completar» que se escribe y «Más con Cato» (3.28 a 3.34)."""
    xml = crear_xml("fisica-problemas-8", 5, "Parcial 1 de Fisica")
    abrir_xml(page, c, xml)
    page.evaluate("document.querySelectorAll('.editor-card').forEach((t, k) => { t.id = 'tj' + k; })")
    page.set_viewport_size({"width": 1200, "height": 900})
    page.locator("#tj5 td").first.click()
    c.esperar(700)
    page.evaluate("scrollTo({top: document.getElementById('tj5').getBoundingClientRect().top + scrollY - 200, behavior: 'instant'})")
    c.esperar(500)
    caja = page.locator(".cinta").bounding_box()
    c.foto("36-cinta-tabla.png", [(".cinta-pestanas", 1, "izq", 0, 0), (".cinta-pestanas [aria-selected='true']", 2, "der", -12, -2),
                                  ("#tj5 table", 3, "der", 2, 10)],
           clip={"x": caja["x"] - 14, "y": caja["y"] - 14, "width": caja["width"] + 28, "height": 540})
    page.locator("#tj5 [data-accion='abrirMasConCato']").click()
    c.esperar(700)
    c.foto("40-mas-con-cato.png", elemento="#tj5 .q-tipo-ia")
    page.locator("#tj5 .q-tipo-cancelar").first.click()
    page.locator("#tj2 .ProseMirror").first.click()
    c.esperar(400)
    page.locator("#tj2 .ProseMirror .katex").first.click()
    page.wait_for_selector("#modal-formula.open")
    c.esperar(2500)
    c.foto("38-formula.png", elemento="#modal-formula .modal-box")
    page.click("#btn-formula-cancelar")
    con_imagen(page, c, 1200, 900, "37-imagen.png",
               [("#cinta-panel-imagen [data-tam='pequena']", 1), ("#cinta-panel-imagen [data-alin='centro']", 2, "izq", -14, 0),
                (".q-image img", 3, "izq", 24, 24)], {"x": 60, "y": 60, "width": 850, "height": 640})
    # «Completar» con un espacio que se escribe, y «Ordenar» (3.35).
    c.foto("39-completar-escribir.png", elemento=_desde_txt(page, c, "Quiz del agua.txt", COMPLETAR))
    c.foto("41-ordenar.png", [(".orden-asa", 1, "izq", 0, 0), (".orden-subir", 2)], elemento=_desde_txt(page, c, "Quiz de las flores.txt", ORDENAR))


def g_materias(page, c, ctx):
    recargar(page, c)
    page.click("#btn-materias")
    page.wait_for_selector(".vm-tarjetas")
    c.esperar(900)
    c.sin_avisos_flotantes()
    c.foto("13-mis-materias.png", clip={"x": 0, "y": 0, "width": ANCHO, "height": 640},
           marcas=[(".vm-tarjeta-boton", 1, "izq", 6, 6), ("[data-accion='nuevaMateria']", 2), ("[data-accion='abrirAsistente']", 3, "izq", -4, -8)])
    page.locator(".vm-tarjeta-boton", has_text="Geografía").first.click()
    page.wait_for_selector("[data-accion='reabrirExamen']")
    c.esperar(900)
    c.foto("14-materia.png", clip={"x": 0, "y": 0, "width": ANCHO, "height": 640},
           marcas=[(".vm-buscar input", 1), ("#vm-cuerpo [data-accion='alternarElegir'], .vm-casilla", 2), ("[data-accion='reabrirExamen']", 3),
                   ("[data-accion='exportarPdfHistorial']", 4), ("[data-accion='descargarExamen']", 5), ("[data-accion='organizarExamen']", 6),
                   ("[data-accion='nuevoExamenEnMateria']", 7)])
    page.locator("[data-accion='organizarExamen']").nth(1).click()
    c.esperar(700)
    c.foto("15-organizar.png", clip={"x": 0, "y": 0, "width": ANCHO, "height": 720})
    # Los grupos de una materia: su lista oficial y los códigos de asignatura y de hora.
    recargar(page, c)
    abrir_materia(page, c, "Cálculo")
    c.sin_avisos_flotantes()
    c.foto("14b-grupos.png", clip={"x": 0, "y": 0, "width": ANCHO, "height": 500})


def g_perfil(page, c, ctx):
    recargar(page, c)
    page.set_viewport_size({"width": ANCHO, "height": 1060})
    page.click("#btn-perfil")
    page.wait_for_selector("#vista-perfil.open")
    c.esperar(1500)
    c.foto("16-mi-perfil.png", [("#vp-nombre", 1), ("#vp-rotulo", 2), ("[data-accion='nuevoPerfilEnc']", 3), ("#vp-perfiles > *", 4)])
    page.locator("[data-accion='editarPerfilEnc']").first.click()
    c.esperar(2200)
    c.foto("17-perfil-editor.png", elemento="#modal-perfil-enc .modal-box")


def g_ayuda(page, c, ctx):
    # «Buscar actualizaciones» sin salir a internet: la respuesta de una instalación al día.
    page.route("**/api/actualizacion*", lambda r: r.fulfill(json={"estado": "al_dia", "actual": VERSION}))
    recargar(page, c)
    page.click("#btn-help")
    c.esperar(1200)
    c.foto("18-guia.png", elemento="#modal-help .modal-box")
    page.click("#tab-prompt")
    c.esperar(700)
    c.foto("18b-otra-ia.png", [("#otra-ia-modos", 1), ("#btn-copy-prompt", 2, "der", 0, -8)], elemento="#modal-help .modal-box")
    page.keyboard.press("Escape")
    c.esperar(400)
    page.click("#btn-acerca")
    c.esperar(2500)
    c.foto("19-acerca.png", elemento="#modal-acerca .modal-box")


def g_robot(page, c, ctx):
    recargar(page, c)
    c.ocultar_robot(False)
    c.esperar(6500)
    page.mouse.move(60, 740)
    c.esperar(1800)
    c.foto("21-robot.png", clip={"x": 0, "y": 470, "width": 560, "height": 330})
    page.get_by_role("button", name="Sí, enséñame").click()
    c.esperar(2200)
    c.foto("22-recorrido.png", clip={"x": 60, "y": 40, "width": 1160, "height": 620})


def g_cato(page, c, ctx):
    """Crear con Cato, de punta a punta. La demostración reproduce lo que Gemini respondió de verdad en un caso grabado
    (servidor_demo_manual.py): el material «ciclo del agua» y un Quiz de 10 preguntas en 45 minutos."""
    material = RAIZ / "tests" / "cato_grabaciones" / "materiales" / "ciclo-del-agua.txt"

    def elegir(nombre, valor):
        page.locator(f"label:has(input[name='{nombre}'][value='{valor}'])").first.click()
        c.esperar(300)

    def siguiente():
        page.click("#ia-siguiente")
        c.esperar(700)

    recargar(page, c)
    page.click("#inicio-cero")
    c.esperar(1200)
    page.fill("#nuevo-nombre", "Quiz 1 de Ciencias")
    page.keyboard.press("Tab")
    c.esperar(400)
    page.locator("[data-accion='abrirCatedraIA']").first.click()
    page.wait_for_selector("#ia-siguiente", state="visible")
    c.esperar(1200)
    page.set_input_files("#ia-archivo", str(material))
    page.wait_for_selector(".ia-archivo.es-listo", timeout=15000)
    c.ocultar_robot(False)                               # en esta pantalla el robot se sienta junto al título
    c.esperar(3000)
    page.evaluate("(() => { const b = document.getElementById('asistente-burbuja'); if (b) b.style.display = 'none'; })()")
    c.esperar(300)
    elegir("evaluacion", "Quiz")
    if not SIN_MARCAS:                                   # las capturas de la landing ponen su propio tamaño
        page.set_viewport_size({"width": ANCHO, "height": 980})
    page.evaluate("document.querySelectorAll('*').forEach(e => { if (e.scrollTop > 0) e.scrollTop = 0; })")
    c.foto("24-cato-material.png", marcas=[("label:has(input[name='origen'][value='material'])", 1, "izq", 6, 6), ("#ia-archivos", 2),
                                           ("#ia-siguiente", 3)])
    siguiente()                                          # Cato lee el material y propone los temas
    page.wait_for_selector("#ia-temas .ia-tema-nombre", state="visible", timeout=30000)
    c.ocultar_robot()                                    # después del paso 1 el robot vuelve a su esquina
    c.esperar(800)
    c.foto("25-cato-temas.png", marcas=[("#ia-temas", 1, "izq", 6, 6), ("#ia-tema-nuevo", 2)])
    siguiente()
    page.wait_for_selector("#ia-cantidad", state="visible")
    page.fill("#ia-cantidad", "10")
    page.dispatch_event("#ia-cantidad", "input")
    c.esperar(500)
    c.foto("26-cato-como.png", marcas=[("#ia-cantidad", 1), ("#ia-recursos", 2, "izq", -30, 6)])
    if not SIN_MARCAS:
        page.evaluate("document.getElementById('ia-idea-caja').scrollIntoView({block: 'center', behavior: 'instant'})")
        c.foto("26b-cato-toque.png", marcas=[("#ia-idea-caja", 1, "izq", -30, 6)])
    siguiente()                                          # la propuesta, línea por línea
    page.wait_for_selector("#ia-propuesta", state="visible", timeout=30000)
    c.esperar(1200)
    c.foto("27-cato-propuesta.png", marcas=[("#ia-propuesta", 1, "izq", 6, 6), ("#ia-siguiente", 2)])
    page.click("#ia-siguiente")
    page.wait_for_selector("#panel-editor .editor-card", state="visible", timeout=60000)
    c.esperar(2500)
    c.ocultar_robot()
    c.sin_avisos_flotantes()
    c.arriba()
    c.foto("28-cato-editor.png", clip={"x": 60, "y": 0, "width": 1160, "height": 800}, marcas=[(".ia-aviso-editor", 1, "izq", 6, 6)])


def g_sinclave(page, c, ctx):
    recargar(page, c)
    page.evaluate("""async () => { const { apiFetch } = await import('/js/api.js'); await apiFetch('/api/api-key', { method: 'DELETE' }); }""")
    recargar(page, c)
    page.evaluate("""() => { import('/js/ui/clave.js').then(m => m.pedirClaveSiFalta('convertir')); }""")
    page.wait_for_selector("#modal-apikey.open")
    c.esperar(900)
    c.foto("23-clave-pedida.png", elemento="#modal-apikey .modal-box")


GRUPOS = {"inicio": g_inicio, "cargar": g_cargar, "editor": g_editor, "original": g_original, "original_word": g_original_word, "final": g_final, "pdf": g_pdf,
          "versiones": g_versiones, "corregir": g_corregir, "cato_editor": g_cato_editor, "materias": g_materias, "perfil": g_perfil, "ayuda": g_ayuda, "robot": g_robot, "cato": g_cato, "formato": g_formato,
          "sinclave": g_sinclave}


def main() -> int:
    elegidos = sys.argv[1:] or list(GRUPOS)
    ruta_id = Path(os.environ.get("ID_ORIGINAL_DEMO", "/tmp/catedra_demo_original_id.txt"))
    ctx = {"id_original": ruta_id.read_text(encoding="utf-8").strip()}
    fallos = []
    with sync_playwright() as pw:
        navegador = pw.chromium.launch(channel="chrome", headless=True)
        for nombre in elegidos:
            print(nombre)
            contexto = navegador.new_context(viewport={"width": ANCHO, "height": ALTO}, device_scale_factor=ESCALA, locale="es-PA",
                                             color_scheme="light", reduced_motion="reduce" if nombre != "robot" else "no-preference")
            page = contexto.new_page()
            page.set_default_timeout(12000)
            page.on("pageerror", lambda e: print("   ERROR de la página:", e))
            try:
                GRUPOS[nombre](page, Capturador(page), ctx)
            except Exception as exc:  # noqa: BLE001 — se informa y se sigue con los demás grupos
                fallos.append(nombre)
                print(f"   FALLA {nombre}: {str(exc).splitlines()[0]}")
                print("   " + traceback.format_exc().strip().splitlines()[-3])
            contexto.close()
        navegador.close()
    for a in avisos:
        print("  aviso:", a)
    print("TODO OK" if not fallos else f"Fallaron: {', '.join(fallos)}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
