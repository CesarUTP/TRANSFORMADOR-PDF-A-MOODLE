"""
autoprueba.py — la aplicación YA COMPILADA se comprueba a sí misma (3.3).

Las pruebas de tests/ corren el código del repositorio; esto corre DENTRO del instalador, donde fallan otras cosas:
un módulo, una fuente o una biblioteca que no quedó empaquetada (en la 3.2, Windows no arrancaba y solo se vio por
casualidad). Con la variable CATEDRA_AUTOPRUEBA=<ruta del informe>, el launcher compilado arranca el servidor sin
abrir la ventana, llama a `correr` y termina. La usa scripts/probar_app_compilada.py (CI y publicación).

Trabaja SIEMPRE en una carpeta de datos temporal (la prepara el launcher) y se niega a seguir si no es así: no toca
los datos ni la clave del docente. No usa Gemini ni internet.
"""

import base64
import importlib
import json
import struct
import sys
import traceback
import urllib.request
import uuid
import zipfile
import zlib
import io
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

_SIN_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _png() -> str:
    """Un PNG de 2×2 píxeles, en base64."""
    def trozo(tipo: bytes, datos: bytes) -> bytes:
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))
    filas = (b"\x00" + b"\x20\x60\xa0" * 2) * 2
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
                            + trozo(b"IDAT", zlib.compress(filas)) + trozo(b"IEND", b"")).decode("ascii")


XML = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?><quiz>"
       "<question type=\"multichoice\"><name><text>P1</text></name><questiontext format=\"html\"><text>"
       "<![CDATA[<p>Resuelva \\(\\int_0^1 x^2\\,dx\\) y 10<sup>6</sup></p>]]></text></questiontext>"
       "<defaultgrade>2</defaultgrade><single>true</single>"
       "<answer fraction=\"100\" format=\"html\"><text><![CDATA[<p>Un tercio</p>]]></text></answer>"
       "<answer fraction=\"0\" format=\"html\"><text><![CDATA[<p>Un medio</p>]]></text></answer></question>"
       "<question type=\"truefalse\"><name><text>P2</text></name><questiontext format=\"html\"><text>"
       "<![CDATA[<p>Panamá está en América.</p>]]></text></questiontext><defaultgrade>1</defaultgrade>"
       "<answer fraction=\"100\"><text>true</text></answer><answer fraction=\"0\"><text>false</text></answer>"
       "</question></quiz>")


class _Cliente:
    def __init__(self, url: str, token: str):
        self.url, self.token = url, token

    def pedir(self, ruta: str, *, json_=None, archivo=None, con_token: bool = True) -> bytes:
        cabeceras: Dict[str, str] = {}
        cuerpo: Optional[bytes] = None
        if con_token:
            cabeceras["X-Conversor-Token"] = self.token
        if json_ is not None:
            cuerpo = json.dumps(json_).encode("utf-8")
            cabeceras["Content-Type"] = "application/json"
        if archivo is not None:
            nombre, datos = archivo
            borde = "catedra" + uuid.uuid4().hex
            cuerpo = (f"--{borde}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{nombre}\"\r\n"
                      "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8") + datos + f"\r\n--{borde}--\r\n".encode()
            cabeceras["Content-Type"] = f"multipart/form-data; boundary={borde}"
        peticion = urllib.request.Request(self.url + ruta, data=cuerpo, headers=cabeceras)
        with _SIN_PROXY.open(peticion, timeout=90) as r:
            return r.read()


def _exigir(condicion: bool, que: str) -> None:
    if not condicion:
        raise AssertionError(que)


def correr(url: str, token: str, carpeta_temporal: str, version: str) -> Dict[str, Any]:
    """El informe {ok, version, pruebas: [{nombre, ok, detalle}]}. Corre todo aunque algo falle."""
    pruebas: List[Dict[str, Any]] = []
    cliente = _Cliente(url, token)
    compartido: Dict[str, Any] = {}

    def prueba(nombre: str, funcion: Callable[[], Any]) -> None:
        try:
            funcion()
            pruebas.append({"nombre": nombre, "ok": True, "detalle": ""})
        except BaseException as exc:  # noqa: BLE001 — cada fallo se informa; las demás siguen
            detalle = f"{type(exc).__name__}: {exc}"
            cuerpo = getattr(exc, "read", None)
            if cuerpo:
                try:
                    detalle += " | " + cuerpo().decode("utf-8", "replace")[:400]
                except Exception:  # noqa: BLE001
                    pass
            pruebas.append({"nombre": nombre, "ok": False, "detalle": detalle + "\n" + traceback.format_exc()[-1500:]})

    import database
    ruta_datos = Path(database.get_db_path()).resolve()
    if Path(carpeta_temporal).resolve() not in ruta_datos.parents:
        return {"ok": False, "version": version, "pruebas": [{
            "nombre": "Carpeta de datos temporal", "ok": False,
            "detalle": "La base de datos no está en la carpeta temporal: no se sigue para no tocar tus datos."}]}

    def modulos() -> None:
        carpeta = Path(__file__).resolve().parent
        nombres = sorted(p.stem for p in carpeta.glob("*.py"))
        _exigir(len(nombres) > 20, f"solo hay {len(nombres)} módulos en {carpeta}")
        mal = []
        for nombre in nombres:
            try:
                importlib.import_module(nombre)
            except Exception as exc:  # noqa: BLE001
                mal.append(f"{nombre}: {type(exc).__name__}: {exc}")
        _exigir(not mal, "; ".join(mal))

    def bibliotecas() -> None:
        import certifi
        importlib.import_module("cryptography.fernet")
        importlib.import_module("webview")
        if sys.platform == "darwin":
            importlib.import_module("webview.platforms.cocoa")
        elif sys.platform == "win32":
            importlib.import_module("webview.platforms.winforms")
        _exigir(Path(certifi.where()).is_file(), "faltan los certificados HTTPS")

    def interfaz() -> None:
        import re
        pagina = cliente.pedir("/", con_token=False).decode("utf-8")
        _exigir("Cátedra" in pagina, "la página principal no es la de Cátedra")
        refs = [r for r in re.findall(r'(?:src|href)="((?:css|js|img|fonts)/[^"#?]+)"', pagina)]
        _exigir(len(refs) > 3, "la página no referencia sus archivos")
        # También lo que la página no nombra: los módulos que se importan entre sí (el robot y los recorridos) y el
        # logo de la pantalla de arranque, que el launcher lee del disco y sustituye en silencio si no está.
        otros = ["js/editor/tarjetas.js", "legal/avisos-terceros.txt", "img/logo-claro-grande.svg", "img/logo-oscuro-grande.svg",
                 "js/ui/profe-3d.js", "js/vendor/three/three-profe.js", "js/ui/tour.js", "js/vendor/driver/driver.js.iife.js",
                 "js/ui/catedra-ia.js", "js/ui/catedra-ia-logica.js", "js/vendor/prosemirror/prosemirror.js",
                 "js/vendor/mathlive/mathlive.js"]
        for r in refs + otros:
            _exigir(len(cliente.pedir("/" + r, con_token=False)) > 0, f"{r} está vacío")

    def importar() -> None:
        datos = json.loads(cliente.pedir("/api/importar_xml", archivo=("autoprueba.xml", XML.encode("utf-8"))))
        _exigir(len(datos["questions"]) == 2, f"se importaron {len(datos['questions'])} preguntas de 2")
        datos["questions"][1]["data"]["images"] = [{"name": "p.png", "mime": "image/png", "b64": _png()}]
        compartido["examen"] = {"filename": "autoprueba.xml", "total_points": 3, "questions": datos["questions"],
                                "answer_key": datos["answer_key"]}

    def generar_xml() -> None:
        xml = cliente.pedir("/api/generate_xml", json_={**compartido["examen"], "category": "autoprueba"})
        _exigir(b"<quiz>" in xml and b"10\xe2\x81\xb6" in xml, "el XML no salió completo")
        _exigir(json.loads(cliente.pedir("/api/history")), "no quedó guardado en Mis materias")

    def formato_del_editor() -> None:
        # 3.28: una pregunta con negrita, código y tabla sale con su formato en el XML, el PDF y el Word.
        import texto_rico
        doc = texto_rico.validar([{"t": "p", "c": [{"x": "Observe "}, {"x": "esto", "m": ["b"]}]},
                                  {"t": "codigo", "x": "print(1)"},
                                  {"t": "tabla", "enc": True, "filas": [[[{"x": "Proceso"}]], [[{"x": "P1"}]]]}])
        q = {"num": 1, "type": "essay", "data": {"stem": texto_rico.plano(doc), "rico": {"stem": doc}}}
        examen = {"filename": "formato.xml", "total_points": 1, "questions": [q],
                  "answer_key": {"1": {"type": "essay", "answer": ""}}}
        xml = cliente.pedir("/api/generate_xml", json_={**examen, "category": "autoprueba"})
        _exigir(b"<strong>esto</strong>" in xml and b"<pre><code>print(1)" in xml and b"<table" in xml,
                "el XML perdió el formato")
        cliente.pedir("/api/exportar_examen", json_={**examen, "datos": {"formato": "ambos"}})

    def exportar() -> None:
        datos = {"formato": "ambos", "fuente_preguntas": "arial", "fuente_titulos": "times"}
        paquete = cliente.pedir("/api/exportar_examen", json_={**compartido["examen"], "datos": datos})
        with zipfile.ZipFile(io.BytesIO(paquete)) as z:
            for nombre in z.namelist():
                compartido[nombre.rsplit(".", 1)[-1]] = z.read(nombre)
        _exigir(compartido.get("pdf", b"")[:5] == b"%PDF-", "no salió el PDF")
        _exigir(compartido.get("docx", b"")[:2] == b"PK", "no salió el Word")

    def vista_previa() -> None:
        png = cliente.pedir("/api/vista_previa_pdf?pagina=1", json_=compartido["examen"])
        _exigir(png[:8] == b"\x89PNG\r\n\x1a\n", "la vista previa no es una imagen")

    def formulas() -> None:
        import formulas as dibujo
        f = dibujo.dibujar(r"\int_{0}^{1} \frac{x^2}{2}\,dx", 11.0, 400.0)
        _exigir(f is not None and f.png[:8] == b"\x89PNG\r\n\x1a\n", "no se dibujan las fórmulas")

    def leer_documentos() -> None:
        import extractor
        import extractor_docx
        for extension in ("pdf", "docx"):
            cliente.pedir("/api/check_special_cases", archivo=(f"autoprueba.{extension}", compartido[extension]))
        _exigir("Panamá" in extractor.extract_text_from_pdf(compartido["pdf"]), "no se lee un PDF")
        _exigir("Panamá" in extractor_docx.leer_docx(compartido["docx"]).texto_plano, "no se lee un Word")

    def material_catedra_ia() -> None:
        # Cato (3.6): la app instalada lee el material del docente (sin IA ni clave) y lo guarda en memoria.
        datos = json.loads(cliente.pedir("/api/asistente/material", archivo=("autoprueba.docx", compartido["docx"])))
        _exigir(len(datos.get("id", "")) == 32 and datos.get("palabras", 0) > 3, f"no se leyó el material: {datos}")
        # 3.13: también una presentación de PowerPoint (extractor_pptx tiene que ir dentro del instalador).
        p = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
        a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        r = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("ppt/presentation.xml", f'<p:presentation {p} {r}><p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>')
            z.writestr("ppt/_rels/presentation.xml.rels",
                       '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                       'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/></Relationships>')
            z.writestr("ppt/slides/slide1.xml", f'<p:sld {p} {a}><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r>'
                       '<a:t>El ciclo del agua: evaporación, condensación y precipitación.</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
        datos = json.loads(cliente.pedir("/api/asistente/material", archivo=("autoprueba.pptx", buf.getvalue())))
        _exigir(len(datos.get("id", "")) == 32 and datos.get("palabras", 0) > 5, f"no se leyó la presentación: {datos}")

    def en_zip_de_versiones() -> None:
        ex = compartido["examen"]
        nums = [q["num"] for q in ex["questions"]]
        paquete = cliente.pedir("/api/exportar_versiones", json_={
            **ex, "versiones": [{"etiqueta": e, "nums": nums, "total_points": 3} for e in ("A", "B")]})
        with zipfile.ZipFile(io.BytesIO(paquete)) as z:
            _exigir(len(z.namelist()) >= 2, "el ZIP de versiones salió incompleto")

    prueba("Todos los módulos de Cátedra cargan", modulos)
    prueba("Bibliotecas de la ventana, el cifrado y las conexiones", bibliotecas)
    prueba("La interfaz se sirve completa", interfaz)
    prueba("Importar un Moodle XML", importar)
    prueba("Generar el Moodle XML y guardarlo", generar_xml)
    prueba("Dibujar fórmulas", formulas)
    prueba("Exportar en PDF y Word", exportar)
    prueba("Vista previa del PDF", vista_previa)
    prueba("Formato, código y tablas del editor", formato_del_editor)
    prueba("Leer un PDF y un Word", leer_documentos)
    prueba("Exportar versiones", en_zip_de_versiones)
    prueba("Leer el material de Cato", material_catedra_ia)
    return {"ok": all(p["ok"] for p in pruebas), "version": version, "pruebas": pruebas}
