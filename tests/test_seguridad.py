"""
test_seguridad.py — pruebas de la seguridad del servidor local y el launcher.

    backend/venv/bin/python tests/test_seguridad.py

Se copia a sí misma, con backend/, frontend/ y launcher.py, a una carpeta
temporal y corre ahí con un entorno vacío (HOME falso): nunca lee el .env
real, la clave guardada (clave.dat) ni el historial, y nunca llama a Gemini.
scripts/verificar.py la corre, igual que el CI.

Cubre: token por arranque, Host/Origin (DNS rebinding), sin CORS, CSP,
tamaño máximo, XSS por type/num, puerto propio y firma de /api/salud,
impostor en el puerto, enlaces externos, puente de pywebview, aviso de
actualización, límites de PDF y los algoritmos que eran cuadráticos.
"""

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARCA = "_CONVERSOR_PRUEBA_AISLADA"


def _lanzar_aislada() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="conversor-prueba-"))
    try:
        ignorar = shutil.ignore_patterns("venv", "build_venv", "__pycache__", ".env*", "*.db",
                                         "clave.dat", "*.log", "C:*")
        for carpeta in ("backend", "frontend"):
            shutil.copytree(ROOT / carpeta, tmp / carpeta, ignore=ignorar)
        shutil.copy2(ROOT / "launcher.py", tmp / "launcher.py")
        shutil.copy2(__file__, tmp / "test_seguridad.py")
        (tmp / "home").mkdir()
        env = {"HOME": str(tmp / "home"), "LOCALAPPDATA": str(tmp / "home"),
               "USERPROFILE": str(tmp / "home"), "PATH": os.defpath, MARCA: "1",
               "PYTHONUTF8": "1"}  # la salida lleva tildes y símbolos (Windows)
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
        return subprocess.run([sys.executable, str(tmp / "test_seguridad.py")], env=env, cwd=tmp).returncode
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if os.environ.get(MARCA) != "1":
    sys.exit(_lanzar_aislada())


# ── Desde aquí: dentro de la copia aislada ──────────────────────────────────
import json  # noqa: E402
import random  # noqa: E402
import re  # noqa: E402
import socket  # noqa: E402
import threading  # noqa: E402
import http.server  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI / "backend"))
sys.path.insert(0, str(AQUI))

fallas = 0


def ok(cond: bool, msg: str) -> None:
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402
import seguridad  # noqa: E402

main.init_db()
c = TestClient(main.app, base_url="http://127.0.0.1:8000")
H = {"X-Conversor-Token": seguridad.TOKEN}

print("Servidor local")
r = c.get("/")
ok(r.status_code == 200 and "script-src 'self'" in r.headers.get("content-security-policy", ""), "/ se sirve con CSP")
ok("unpkg" not in r.text and "googleapis" not in r.text and "onclick=" not in r.text, "index.html sin scripts/fuentes externos ni onclick")
ok(c.get("/js/vendor/lucide.min.js").status_code == 200, "Lucide servido desde la app")
ok(c.get("/fonts/outfit-latin-wght-normal.woff2").status_code == 200, "fuentes servidas desde la app")
ok(c.get("/api/history").status_code == 401, "historial sin token -> 401")
ok(c.get("/api/history", headers={"X-Conversor-Token": "x" * 43}).status_code == 401, "historial con token falso -> 401")
ok(c.post("/api/retroalimentacion", json={"pregunta": {"type": "essay", "data": {"stem": "x"}}}).status_code == 401,
   "«Escribir con IA» sin token -> 401 (otra página no gasta tu cuota de Gemini)")
ok(c.post("/api/mejorar_enunciado", json={"pregunta": {"type": "essay", "data": {"stem": "x"}}}).status_code == 401,
   "«Mejorar redacción» sin token -> 401")
r = c.get("/api/history", headers=H)
ok(r.status_code == 200 and "access-control-allow-origin" not in r.headers, "historial con token -> 200, sin CORS")
ok(c.get("/api/history", headers={**H, "Origin": "https://malo.example"}).status_code == 403, "Origin ajeno -> 403")
ok(c.get("/api/history", headers={**H, "Host": "malo.example:8000"}).status_code == 400, "Host ajeno (DNS rebinding) -> 400")
ok(c.get("/api/history", headers={**H, "Host": "localhost:8000"}).status_code == 200, "Host localhost -> 200")
r = c.options("/api/history", headers={"Origin": "https://malo.example", "Access-Control-Request-Method": "DELETE"})
ok("access-control-allow-origin" not in r.headers, "preflight ajeno sin permiso CORS")
r = c.get("/api/salud?n=abc")
ok(r.status_code == 200 and r.json()["firma"] == seguridad.firma_salud("abc"), "/api/salud firma sin pedir token")
r = c.post("/api/check_special_cases", headers={**H, "Content-Length": str(seguridad.MAX_CUERPO_BYTES + 1)}, content=b"x")
ok(r.status_code == 413, "cuerpo más grande que el máximo -> 413")
r = c.post("/api/parse", headers=H, files={"file": ("a.txt", b"1. hola?\nA) x\n" * 20, "text/plain")})
ok(r.status_code == 503, "sin clave de la API no se procesa el documento -> 503")

print("XSS por type / num")
base = {"filename": "x.pdf", "category": "c", "total_points": 10,
        "answer_key": {"1": {"type": "essay", "answer": ""}}}
malo = {**base, "questions": [{"num": 1, "type": '"><img src=x onerror=alert(1)>', "data": {"stem": "a"}}]}
ok(c.post("/api/generate_xml", json=malo, headers=H).status_code == 422, "type desconocido -> 422 (no se guarda)")
malo = {**base, "questions": [{"num": '1"><b>', "type": "essay", "data": {"stem": "a"}}]}
ok(c.post("/api/generate_xml", json=malo, headers=H).status_code == 422, "num no entero -> 422")
bueno = {**base, "questions": [{"num": 1, "type": "essay", "data": {"stem": "Explica algo"}}]}
ok(c.post("/api/generate_xml", json=bueno, headers=H).status_code == 200, "pregunta válida -> 200")

print("Algoritmos (tiempo lineal)")
from answer_matching import find_cloze_brackets  # noqa: E402
from validator import estimate_expected_questions, estimate_question_count  # noqa: E402

_ABRE = re.compile(r"([A-Za-z]):\s*")


def _cloze_anterior(text):
    out, i, n = [], 0, len(text)
    while i < n:
        if text[i] != "[":
            i += 1
            continue
        m = _ABRE.match(text, i + 1)
        if not m:
            i += 1
            continue
        d, j = 1, m.end()
        while j < n and d:
            d += {"[": 1, "]": -1}.get(text[j], 0)
            j += 1
        if d:
            i += 1
            continue
        out.append((i, j, m.group(1), text[m.end():j - 1]))
        i = j
    return out


random.seed(1)
textos = ("".join(random.choice("[]A: x/b") for _ in range(random.randint(0, 60))) for _ in range(5000))
ok(all(_cloze_anterior(t) == find_cloze_brackets(t) for t in textos), "corchetes Cloze: mismo resultado que la versión anterior")
t0 = time.time(); find_cloze_brackets("[A:" * 100000)
ok(time.time() - t0 < 1, "corchetes Cloze: 100 000 '[A:' en menos de 1 s")
t0 = time.time(); estimate_question_count("\n" * 1_000_000); estimate_expected_questions("\n" * 1_000_000)
ok(time.time() - t0 < 1, "estimadores: 1 000 000 de saltos de línea en menos de 1 s")
txt = "1. uno?\n2) dos?\n  3. tres?\nPregunta 4 cuatro?\n"
ok((estimate_question_count(txt), estimate_expected_questions(txt)) == (3, 4), "estimadores: mismos conteos")

print("Aviso de actualización (respuestas simuladas, sin internet)")
import io  # noqa: E402
import actualizaciones  # noqa: E402


class _Resp:
    def __init__(self, status, cuerpo):
        self.status_code, self.raw = status, io.BytesIO(cuerpo)
        self.raw.read = (lambda f: lambda n, decode_content=True: f(n))(self.raw.read)

    def close(self):
        pass


def _con(status, cuerpo):
    actualizaciones.requests.get = lambda *a, **k: _Resp(status, cuerpo)
    return actualizaciones._consultar()


pref = actualizaciones.PREFIJO_DESCARGAS
ok(_con(200, json.dumps({"version": "99.0", "url": pref + "releases"}).encode())["hay"], "versión mayor -> hay aviso")
ok(not _con(200, json.dumps({"version": actualizaciones.APP_VERSION, "url": pref}).encode())["hay"], "misma versión -> sin aviso")
ok(not _con(200, json.dumps({"version": "99.0", "url": "https://malo.example/x.exe"}).encode())["hay"], "enlace fuera del repositorio -> sin aviso")
ok(not _con(200, json.dumps({"version": "<b>9</b>", "url": pref}).encode())["hay"], "versión con formato raro -> sin aviso")
ok(not _con(200, b"x" * 20000)["hay"], "respuesta demasiado grande -> sin aviso")
ok(not _con(404, b"")["hay"], "404 (repositorio privado) -> sin aviso")
ok(len(_con(200, json.dumps({"version": "99.0", "url": pref, "notas": "n" * 5000}).encode())["notas"]) <= 300, "notas recortadas")
ok(_con(200, json.dumps({"version": "99.0", "url": pref}).encode())["estado"] == "nueva", "estado «nueva»")
ok(_con(200, json.dumps({"version": actualizaciones.APP_VERSION, "url": pref}).encode())["estado"] == "al_dia", "estado «al_dia» solo si de verdad se consultó")
ok(_con(404, b"") == {"estado": "error", "hay": False, "actual": actualizaciones.APP_VERSION, "motivo": "servidor"}, "404 -> estado «error» (servidor), no «al día»")
ok(_con(200, b"no es json")["motivo"] == "respuesta", "respuesta inválida -> estado «error» (respuesta)")


def _sin_internet(*a, **k):
    raise actualizaciones.requests.ConnectionError("sin red")


actualizaciones.requests.get = _sin_internet
ok(actualizaciones._consultar()["motivo"] == "conexion", "sin internet -> estado «error» (conexion)")
actualizaciones._cache = None
actualizaciones.comprobar()
ok(actualizaciones._cache is None, "un error no se guarda: la próxima vez se vuelve a consultar")
actualizaciones._cache = {"estado": "al_dia", "hay": False, "actual": actualizaciones.APP_VERSION}
ok(c.get("/api/actualizacion").status_code == 401 and c.get("/api/actualizacion", headers=H).status_code == 200, "/api/actualizacion pide token")

print("Acerca de")
ok(c.get("/api/acerca").status_code == 401, "/api/acerca pide token")
r = c.get("/api/acerca", headers=H).json()
ok(r["version"] == actualizaciones.APP_VERSION and r["clave"].endswith("clave.dat"), "/api/acerca: versión y rutas")
r = c.get("/legal/avisos-terceros.txt")
ok(r.status_code == 200 and "AVISOS DE TERCEROS" in r.text and "Lucide" in r.text, "avisos de terceros servidos desde la app")
llamadas = []
actualizaciones.requests.get = lambda *a, **k: llamadas.append(1) or _Resp(404, b"")
c.get("/api/actualizacion", headers=H); c.get("/api/actualizacion?forzar=true", headers=H)
ok(len(llamadas) == 1, "«Buscar actualizaciones» vuelve a consultar; al arrancar se usa la respuesta guardada")

print("Límites de PDF")
import extractor  # noqa: E402


def _pdf(n, w=612, h=792):
    objs, kids = ["<< /Type /Catalog /Pages 2 0 R >>", None], []
    for _ in range(n):
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Contents {len(objs) + 2} 0 R >>")
        kids.append(len(objs))
        objs.append("<< /Length 34 >>stream\nBT /F1 12 Tf 72 72 Td (Hola) Tj ET\nendstream")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {n} >>"
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()


try:
    extractor.comprobar_paginas(_pdf(extractor.MAX_PAGINAS + 1))
    ok(False, "PDF con demasiadas páginas rechazado")
except extractor.DocumentoDemasiadoGrande:
    ok(True, "PDF con demasiadas páginas rechazado")
w, h = extractor.render_all_pages_as_images(_pdf(1, 14400, 14400))[0].size
ok(w * h <= extractor.MAX_PIXELES_RENDER, f"página gigante renderizada con tope ({w}x{h})")

print("Rutas (main.py + rutas_*.py): el middleware cubre TODAS")
# Contrato de la 1.8: main.py se partió en rutas_*.py sin cambiar ninguna ruta.
# Si agregas un endpoint, súmalo aquí A PROPÓSITO (y la prueba de abajo exige
# que también rechace sin token y con Host/Origin ajeno).
RUTAS_ESPERADAS = {
    ("GET", "/"),   # sin /docs, /redoc ni /openapi.json (1.10): ya no existen
    ("GET", "/api/salud"), ("GET", "/api/actualizacion"), ("GET", "/api/acerca"),
    ("POST", "/api/check_special_cases"), ("POST", "/api/parse"), ("POST", "/api/normalize_with_ai"),
    ("POST", "/api/parse_stream"), ("POST", "/api/normalize_with_ai_stream"), ("POST", "/api/importar_xml"),
    ("POST", "/api/generate_xml"), ("POST", "/api/exportar_pdf"), ("POST", "/api/exportar_examen"), ("POST", "/api/exportar_versiones"), ("POST", "/api/corregir_enlace"), ("POST", "/api/vista_previa_pdf"),
    ("GET", "/api/perfiles_pdf"), ("PUT", "/api/perfiles_pdf/{nombre}"), ("DELETE", "/api/perfiles_pdf/{nombre}"),
    ("GET", "/api/estilos_pdf"), ("PUT", "/api/estilos_pdf/{nombre}"), ("DELETE", "/api/estilos_pdf/{nombre}"),
    ("GET", "/api/history"), ("GET", "/api/history/{record_id}/download"),
    ("GET", "/api/history/{record_id}/editor"), ("DELETE", "/api/history/{record_id}"),
    ("PATCH", "/api/history/{record_id}"), ("POST", "/api/history/mover"), ("POST", "/api/history/borrar"), ("GET", "/api/history/uso"),
    ("GET", "/api/yo"), ("PUT", "/api/yo"), ("POST", "/api/perfiles_pdf/{nombre}/renombrar"), ("GET", "/api/materias"), ("POST", "/api/materias"), ("PATCH", "/api/materias/{materia_id}"), ("DELETE", "/api/materias/{materia_id}"),
    ("POST", "/api/retroalimentacion"), ("POST", "/api/mejorar_enunciado"), ("POST", "/api/sugerir_respuesta"),
    ("POST", "/api/mejorar_opciones"), ("POST", "/api/cambiar_tipo"), ("POST", "/api/otra_pregunta"), ("POST", "/api/agregar_formato"), ("POST", "/api/revisar_clave"),
    ("POST", "/api/retroalimentaciones"), ("POST", "/api/niveles"),
    ("POST", "/api/asistente/material"), ("POST", "/api/asistente/temas"), ("POST", "/api/asistente/toque"),
    ("POST", "/api/asistente/propuesta"), ("POST", "/api/asistente/otra_idea"), ("POST", "/api/asistente/crear"),
    ("GET", "/api/original/{original_id}/pagina/{pagina}"),
    ("GET", "/api/original/{original_id}/documento"),
    ("GET", "/api/api-key"), ("POST", "/api/api-key"), ("DELETE", "/api/api-key"),
    ("GET", "/api/consumo"), ("DELETE", "/api/consumo"),
    ("GET", "/api/grupos"), ("GET", "/api/materias/{materia_id}/grupos"), ("POST", "/api/materias/{materia_id}/grupos/lista"),
    ("POST", "/api/materias/{materia_id}/grupos/borrar"), ("GET", "/api/grupos/{grupo_id}"),
    ("POST", "/api/grupos/{grupo_id}/moodle"), ("DELETE", "/api/grupos/{grupo_id}/moodle"),
}
MONTAJES_ESPERADOS = {"/static", "/css", "/js", "/img", "/fonts", "/legal"}

def _todas_las_rutas(rutas, prefijo=""):
    """(ruta completa, objeto) de cada ruta. Desde FastAPI 0.16x los routers incluidos (include_router) van
    envueltos en un «_IncludedRouter» en vez de aplanarse en app.routes: hay que entrar en ellos."""
    for r in rutas:
        if hasattr(r, "original_router"):
            yield from _todas_las_rutas(r.original_router.routes, prefijo + (getattr(r.include_context, "prefix", "") or ""))
        else:
            yield prefijo + r.path, r

_rutas = set()
_montajes = set()
for _path, _r in _todas_las_rutas(main.app.routes):
    _metodos = getattr(_r, "methods", None)
    if _metodos is None:
        _montajes.add(_path)
    else:
        _rutas |= {(m, _path) for m in _metodos if m != "HEAD"}
ok(_rutas == RUTAS_ESPERADAS,
   "el conjunto de rutas (método + ruta) es exactamente el de antes de partir main.py"
   + ("" if _rutas == RUTAS_ESPERADAS else f" — sobran {sorted(_rutas - RUTAS_ESPERADAS)}, faltan {sorted(RUTAS_ESPERADAS - _rutas)}"))
ok(_montajes == MONTAJES_ESPERADOS, "los montajes estáticos son los mismos")

_CON_TOKEN_SIN_PELIGRO = {"/api/acerca"}  # los demás GET/DELETE harían red o borrarían datos
for _metodo, _ruta in sorted(_rutas):
    _url = _ruta.replace("{record_id}", "1").replace("{materia_id}", "1").replace("{grupo_id}", "1").replace("{original_id}", "a" * 32).replace("{pagina}", "1").replace("{nombre}", "x")
    _x = f"{_metodo} {_ruta}"
    _pide = lambda **kw: c.request(_metodo, _url, content=b"" if _metodo in ("POST", "DELETE") else None, **kw)  # noqa: E731
    # Host ajeno y Origin ajeno: se rechazan en TODA ruta (con o sin token).
    ok(_pide(headers={**H, "Host": "malo.example:8000"}).status_code == 400, f"{_x}: Host ajeno -> 400")
    ok(_pide(headers={**H, "Origin": "https://malo.example"}).status_code == 403, f"{_x}: Origin ajeno -> 403")
    if _ruta.startswith("/api/") and _ruta != seguridad.RUTA_SALUD:
        ok(_pide().status_code == 401, f"{_x}: sin token -> 401")
        ok(_pide(headers={"X-Conversor-Token": "x" * 43}).status_code == 401, f"{_x}: token falso -> 401")
        ok(_pide(headers={"Host": "malo.example:8000"}).status_code == 400, f"{_x}: sin token y Host ajeno -> 400")
        # Con token las rutas con cuerpo obligatorio responden 422 (sin tocar nada) y llevan CSP.
        if _metodo == "POST":
            _resp = _pide(headers=H)
            ok(_resp.status_code == 422 and "script-src 'self'" in _resp.headers.get("content-security-policy", ""),
               f"{_x}: con token llega a la ruta (422 sin cuerpo) y lleva CSP")
        elif _ruta in _CON_TOKEN_SIN_PELIGRO:
            _resp = _pide(headers=H)
            ok(_resp.status_code == 200 and "script-src 'self'" in _resp.headers.get("content-security-policy", ""),
               f"{_x}: con token -> 200 y lleva CSP")
for _m in sorted(MONTAJES_ESPERADOS):
    ok(c.get(_m + "/x", headers={"Host": "malo.example:8000"}).status_code == 400, f"{_m}: Host ajeno -> 400")
    ok(c.get(_m + "/x", headers={"Origin": "https://malo.example"}).status_code == 403, f"{_m}: Origin ajeno -> 403")
ok(c.get("/api/salud?n=abc").json().get("firma") == seguridad.firma_salud("abc"),
   "/api/salud responde la firma sin token (así lo exige el launcher)")

print("Launcher")
import launcher  # noqa: E402

ok(launcher._SOCK.getsockname()[1] == launcher.PORT and launcher.PORT != 8000, "puerto propio, elegido al azar")
otro = socket.socket()
try:
    otro.bind(("127.0.0.1", launcher.PORT))
    ok(False, "otro socket no puede enlazar el puerto de la app")
except OSError:
    ok(True, "otro socket no puede enlazar el puerto de la app")
finally:
    otro.close()
threading.Thread(target=launcher._run_server, daemon=True).start()
ok(launcher._wait_for_server(20), "el launcher reconoce su servidor por la firma")
try:
    # 15 s: con el equipo ocupado (otra batería o una compilación a la vez) 3 s no alcanzaban y la batería se
    # cortaba con una excepción en vez de decir qué falló (falla intermitente vista el 3-dic-2026).
    urllib.request.urlopen(launcher.URL + "/api/history", timeout=15)
    ok(False, "servidor real sin token -> 401")
except urllib.error.HTTPError as e:
    ok(e.code == 401, "servidor real sin token -> 401")
except (urllib.error.URLError, OSError) as e:
    ok(False, f"servidor real sin token -> 401 (no respondió: {type(e).__name__})")


class _Impostor(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"firma": "0" * 64}).encode())

    def log_message(self, *a):
        pass


falso = http.server.HTTPServer(("127.0.0.1", 0), _Impostor)
threading.Thread(target=falso.serve_forever, daemon=True).start()
url_real, launcher.URL = launcher.URL, f"http://127.0.0.1:{falso.server_address[1]}"
ok(launcher._wait_for_server(3) is False, "un impostor en el puerto es rechazado")
launcher.URL = url_real

abiertos = []
launcher._abrir_en_navegador = lambda url, *a: abiertos.append(url) or True
import webbrowser  # noqa: E402

ok(webbrowser.open("file:///C:/Windows/System32/calc.exe") is False, "window.open no abre file://")
ok(webbrowser.open("https://malo.example/") is False, "window.open no abre un sitio ajeno")
ok(launcher.open_url("https://aistudio.google.com.malo.example/") is False, "open_url rechaza un dominio parecido")
ok(webbrowser.open("https://aistudio.google.com/apikey") is True, "AI Studio sí se abre")

import webview  # noqa: E402

ventana = webview.create_window("prueba", html="<p>x</p>")
ventana.expose(launcher.save_xml_file, launcher.open_url)


def _resolver(nombre):  # misma lógica que webview.util.js_bridge_call
    f = ventana._functions.get(nombre)
    if f is not None:
        return f
    obj = ventana._js_api
    for parte in nombre.split("."):
        obj = getattr(obj, parte, None)
        if obj is None:
            return None
    return obj


ok(ventana._js_api is None, "la ventana no expone un objeto js_api")
ok(all(_resolver(n) is None for n in ("_window.gui.os.system", "save_xml_file.__globals__", "open_url.__globals__.clear")),
   "el puente no alcanza la ventana ni os.system")
ok(_resolver("save_xml_file") is launcher.save_xml_file, "el puente sí llega a save_xml_file")

# Ninguna ruta se registra dos veces (rutas_materias se montaba dos veces en main.py).
_rutas_lista = [(tuple(sorted(r.methods or [])), ruta) for ruta, r in _todas_las_rutas(main.app.routes) if hasattr(r, "methods")]
_dobles = sorted({x for x in _rutas_lista if _rutas_lista.count(x) > 1})
ok(len(_rutas_lista) >= 40, f"se recorrieron las rutas de todos los routers ({len(_rutas_lista)})")
ok(not _dobles, f"ninguna ruta de la API está registrada dos veces {_dobles[:2]}")

# Guardar: el tipo del archivo sale de la extensión del nombre (el .docx de la 2.8 se guardaba como .docx.xml).
import base64 as _b64, tempfile as _tmp  # noqa: E402
class _VentanaFalsa:
    def __init__(self, carpeta): self.carpeta, self.pedido = carpeta, None
    def create_file_dialog(self, tipo, directory="", save_filename="", file_types=()):
        self.pedido = (save_filename, file_types)
        return os.path.join(self.carpeta, os.path.splitext(save_filename)[0])    # el diálogo devuelve el nombre SIN extensión
with _tmp.TemporaryDirectory() as _carpeta:
    _real, launcher._VENTANA = launcher._VENTANA, _VentanaFalsa(_carpeta)
    try:
        for _nombre, _ext in (("examen.docx", "docx"), ("EXAMEN.DOCX", "docx"), ("examen.pdf", "pdf"), ("versiones.zip", "zip"), ("moodle.xml", "xml"), ("sin-extension", "xml")):
            _r = launcher.save_xml_file(_nombre, _b64.b64encode(b"contenido").decode())
            _destino = os.path.join(_carpeta, os.path.splitext(_nombre)[0] + "." + _ext)
            ok(_r.get("saved") is True and _r.get("path") == _destino and os.path.isfile(_destino),
               f"guardar «{_nombre}» deja un .{_ext} (no «.{_ext}.xml»): {os.path.basename(_r.get('path', ''))}")
            ok(f"*.{_ext}" in launcher._VENTANA.pedido[1][0], f"el filtro del diálogo para «{_nombre}» es *.{_ext}")
            if os.path.isfile(_destino):
                os.remove(_destino)     # «examen» y «EXAMEN» son el mismo archivo en macOS y Windows
    finally:
        launcher._VENTANA = _real

# ── 3.24: direcciones con «..», guardar sin pisar, la ventana no sale de la app, imágenes enormes y borrado seguro ──
import base64 as _b64b, io as _io  # noqa: E402
from PIL import Image as _PIL  # noqa: E402
import database as _db, importar_xml as _ix, plan_impreso as _plan  # noqa: E402

_REL = "https://github.com/CesarUTP/TRANSFORMADOR-PDF-A-MOODLE/releases/tag/v9.9"
ok(launcher.open_url(_REL) is True, "la página de descargas sí se abre")
for _mala in ("/../../otro/repo", "/%2e%2e/%2E%2E/otro", "/releases/..%2f..%2f..%2fotro", "/x\\..\\y", "/con espacio", "/con\nsalto"):
    _url = "https://github.com/CesarUTP/TRANSFORMADOR-PDF-A-MOODLE" + _mala
    ok(launcher.open_url(_url) is False and webbrowser.open(_url) is False, f"no se abre {_mala!r} bajo la dirección permitida")

with _tmp.TemporaryDirectory() as _carpeta:
    _viejo = os.path.join(_carpeta, "examen.pdf")
    with open(_viejo, "wb") as _f:
        _f.write(b"lo de antes")
    _real, launcher._VENTANA = launcher._VENTANA, _VentanaFalsa(_carpeta)     # el diálogo devuelve el nombre sin extensión
    try:
        _r = launcher.save_xml_file("examen.pdf", _b64b.b64encode(b"lo nuevo").decode())
    finally:
        launcher._VENTANA = _real
    with open(_viejo, "rb") as _f:
        ok(_f.read() == b"lo de antes" and _r.get("path") == os.path.join(_carpeta, "examen (2).pdf"),
           f"al añadir la extensión no se pisa un archivo sin preguntar: {os.path.basename(_r.get('path', ''))}")


class _VentanaQueSeFue:
    def __init__(self, actual): self.actual, self.cargada = actual, None
    def get_current_url(self): return self.actual
    def load_url(self, url): self.cargada = url


for _donde, _vuelve in ((None, False), ("about:blank", False), (launcher.URL + "/?tema=claro#t=x", False),
                        ("https://malo.example/", True), ("file:///tmp/x.html", True), (launcher.URL + ".malo.example/", True)):
    _v = _VentanaQueSeFue(_donde)
    launcher._volver_si_salio(_v, "INICIO")
    ok((_v.cargada == "INICIO") is _vuelve, f"la ventana {'vuelve a la app' if _vuelve else 'se queda'} en {_donde}")

_grande = _io.BytesIO()
_PIL.new("1", (6000, 5000)).save(_grande, "PNG")     # 30 MP en pocos KB
_grande = _b64b.b64encode(_grande.getvalue()).decode()
ok(_plan.imagen_desde_b64(_grande, "image/png", 400, 400) is None, "al exportar no se decodifica una imagen de 30 megapíxeles")
_xml = ('<?xml version="1.0"?><quiz><question type="essay"><name><text>p</text></name><questiontext format="html">'
        '<text><![CDATA[<p>Mira</p><img src="@@PLUGINFILE@@/g.png">]]></text>'
        f'<file name="g.png" encoding="base64">{_grande}</file></questiontext></question></quiz>').encode()
_imp = _ix.importar_xml(_xml)
ok("demasiado grande" in json.dumps(_imp, ensure_ascii=False) and _grande[:60] not in json.dumps(_imp),
   "al abrir un XML, una imagen enorme no entra y se dice")

with _tmp.TemporaryDirectory() as _carpeta:
    _ruta_real, _db.get_db_path = _db.get_db_path, lambda: pathlib.Path(_carpeta) / "base.db"
    try:
        with _db._connection() as _c:
            ok(_c.execute("PRAGMA secure_delete").fetchone()[0] == 1, "la base sobrescribe lo que se borra")
    finally:
        _db.get_db_path = _ruta_real

print("\n== Datos imposibles: nunca un error interno ==")
_h = {"X-Conversor-Token": seguridad.TOKEN, "Content-Type": "application/json"}
_c5 = TestClient(main.app, base_url="http://127.0.0.1:8000", raise_server_exceptions=False)
_enorme = 2 ** 63 + 5
for _met, _url, _cuerpo in [
        ("GET", f"/api/history/{_enorme}/download", None), ("GET", f"/api/history/{_enorme}/editor", None), ("DELETE", f"/api/history/{_enorme}", None),
        ("GET", f"/api/materias/{_enorme}/grupos", None), ("DELETE", f"/api/materias/{_enorme}", None), ("GET", f"/api/grupos/{_enorme}", None),
        ("DELETE", f"/api/grupos/{_enorme}/moodle", None), ("PATCH", f"/api/materias/{_enorme}", {"nombre": "x"}),
        ("POST", "/api/history/mover", {"ids": [_enorme], "materia_id": None}), ("POST", "/api/history/mover", {"ids": [1], "materia_id": _enorme}),
        ("POST", "/api/history/borrar", {"ids": [_enorme]})]:
    _r = _c5.request(_met, _url, headers=_h, content=json.dumps(_cuerpo).encode() if _cuerpo else None)
    ok(400 <= _r.status_code < 500 and isinstance(_r.json()["detail"], (str, list)), f"número enorme en {_met} {_url.split('?')[0][:40]}: {_r.status_code}")
_medio = "\ud83d"
_r = _c5.post("/api/materias", headers=_h, content=json.dumps({"nombre": f"Física{_medio}", "docente": _medio, "grupo": f"A{_medio}1"}).encode())
ok(_r.status_code == 201 and (_r.json()["nombre"], _r.json()["grupo"]) == ("Física", "A1"), f"medio emoji en una materia: se quita y se guarda ({_r.status_code})")
_id = _r.json().get("id")
ok(_c5.post("/api/materias", headers=_h, content=json.dumps({"nombre": _medio}).encode()).status_code == 422, "un nombre que era solo medio emoji: falta el nombre")
for _met, _url, _cuerpo in [("PATCH", f"/api/materias/{_id}", {"docente": _medio}), ("PUT", "/api/yo", {"nombre": _medio}), ("PUT", "/api/yo", {"perfil_predeterminado": _medio}),
                            ("PUT", "/api/perfiles_pdf/uno", {"institucion": _medio}), ("POST", "/api/perfiles_pdf/uno/renombrar", {"nombre": f"dos{_medio}"})]:
    _r = _c5.request(_met, _url, headers=_h, content=json.dumps(_cuerpo).encode())
    ok(_r.status_code < 500, f"medio emoji en {_met} {_url}: {_r.status_code}")
for _raro in (None, 0, 3.5, True, [], [[]], {"a": 1}, 10 ** 25):
    _malas = [{"num": 1, "type": "multichoice", "points": 1, "data": {"stem": "¿Cuál?", "options": {"A": "uno", "B": _raro}}},
              {"num": 1, "type": "matching", "points": 1, "data": {"stem": "Une", "col_a": {"1": "x", "2": _raro}, "col_b": {"a": "y", "b": "z"}}},
              {"num": 1, "type": _raro, "points": 1, "data": {"stem": "¿Cuál?", "options": {"A": "uno", "B": "dos"}}}]
    _sts = [_c5.post(_u, headers=_h, content=json.dumps({"filename": "x", "category": "c", "total_points": 1, "questions": [_q], "answer_key": {"1": {"type": "multichoice", "answer": "uno"}}}).encode()).status_code
            for _q in _malas for _u in ("/api/generate_xml", "/api/exportar_examen")]
    ok(set(_sts) == {422}, f"una opción, una pareja o un tipo que es {str(_raro)[:12]}: 422 y no un error interno {_sts if set(_sts) != {422} else ''}")
_limpio = seguridad._sin_medio_emoji
_entero = '{"a": "\\ud83d\\ude00 ñ", "b": "C:\\\\udir"}'.encode()
ok(json.loads(_limpio(_entero)) == {"a": "😀 ñ", "b": "C:\\udir"}, "un emoji entero y una ruta con «\\ud» quedan igual")
ok(_limpio(b'{"a": 1}') == b'{"a": 1}' and _limpio(b'{"a": "\\ud83d"') == b'{"a": "\\ud83d"', "sin medios emojis, o mal escrito: tal cual")


async def _por_trozos():
    trozos = [{"type": "http.request", "body": b, "more_body": m} for b, m in ((b'{"a": "x\\ud', True), (b"83", True), (b'd"}', False))] + [{"type": "http.disconnect"}]

    async def recibir():
        return trozos.pop(0)
    limpio = seguridad._receptor_limpio(recibir)
    return await limpio(), await limpio()

import asyncio  # noqa: E402
_m1, _m2 = asyncio.run(_por_trozos())
ok(json.loads(_m1["body"]) == {"a": "x"} and not _m1["more_body"] and _m2["type"] == "http.disconnect", "un cuerpo que llega en trozos se junta antes de limpiarlo")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
