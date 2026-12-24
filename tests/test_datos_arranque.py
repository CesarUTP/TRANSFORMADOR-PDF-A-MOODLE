"""
test_datos_arranque.py — versión 1.8: base del historial robusta (base
dañada, tabla ausente, poda a 300), arranque del launcher (hilo muerto, sin
proxy, carpeta de datos) y clave guardada (caché, archivos ilegibles).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_datos_arranque.py

No usa red externa ni Gemini. TODO va a una carpeta temporal (con acentos y
espacios a propósito): HOME se cambia ANTES de importar nada de la app para
que ni el historial ni la clave ni el .env reales se toquen, y
database.get_db_path se reemplaza antes de usar la base. Solo claves falsas.
"""

import atexit
import http.server
import contextlib
import json
import os
import shutil
import sqlite3
import subprocess
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))  # launcher.py vive en la raíz

# ── Aislamiento: todo en una carpeta temporal con acentos y espacios ────────
TMP = Path(tempfile.mkdtemp(prefix="conv v18 ñandú "))
atexit.register(shutil.rmtree, TMP, True)
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("XDG_DATA_HOME", None)

import database  # noqa: E402

DB_DIR = TMP / "datos ñ" / "data"
DB_DIR.mkdir(parents=True)
DB_FILE = DB_DIR / "exams_history.db"
database.get_db_path = lambda: DB_FILE  # ANTES de cualquier uso de la base

import credenciales  # noqa: E402

os.environ.pop("GEMINI_API_KEY", None)  # por si config cargó un .env de desarrollo

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


def _limpiar_db():
    for f in DB_DIR.glob("*"):
        f.unlink()


# ═══════════════════════════ 1. database ═══════════════════════════
print("\n== database: base nueva y ciclo básico ==")
_limpiar_db()
ok(database.init_db() is True, "init_db() en carpeta con acentos y espacios devuelve True")
rid = database.save_conversion("a.xml", "Cat", 10.0, "<xml>A</xml>", '{"q":1}')
ok(isinstance(rid, int) and rid > 0, "save_conversion devuelve un id")
ok(database.get_xml_content(rid)["xml_content"] == "<xml>A</xml>", "get_xml_content devuelve lo guardado")
ok(database.get_editor_data(rid)["editor_json"] == '{"q":1}', "get_editor_data devuelve lo guardado")
lista = database.get_history_list()
ok(len(lista) == 1 and lista[0]["has_editor"] is True, "get_history_list lista la fila con has_editor")
ok(database.delete_history_item(rid) is True and database.get_history_list() == [], "delete_history_item borra")
ok(database.get_xml_content(99999) is None, "id inexistente devuelve None")

print("\n== database: tabla ausente (base vacía / tabla borrada) ==")
_limpiar_db()
sqlite3.connect(DB_FILE).close()  # archivo SQLite válido pero sin tablas
ok(database.get_history_list() == [], "get_history_list sin tabla devuelve [] (la crea)")
_limpiar_db()
sqlite3.connect(DB_FILE).close()
ok(database.get_xml_content(1) is None, "get_xml_content sin tabla devuelve None")
_limpiar_db()
sqlite3.connect(DB_FILE).close()
ok(database.get_editor_data(1) is None, "get_editor_data sin tabla devuelve None")
_limpiar_db()
sqlite3.connect(DB_FILE).close()
ok(database.delete_history_item(1) is False, "delete_history_item sin tabla devuelve False")
_limpiar_db()
sqlite3.connect(DB_FILE).close()
rid = database.save_conversion("b.xml", "Cat", 5.0, "<xml>B</xml>")
ok(rid == 1 and database.get_xml_content(rid)["xml_content"] == "<xml>B</xml>",
   "save_conversion sin tabla la crea y reintenta una vez")
# Tabla borrada con la app corriendo
with contextlib.closing(sqlite3.connect(DB_FILE)) as c:  # `with conn` no cierra: en Windows bloquea el archivo
    c.execute("DROP TABLE history")
rid = database.save_conversion("c.xml", "Cat", 5.0, "<xml>C</xml>")
ok(len(database.get_history_list()) == 1, "tabla borrada a mitad de sesión: se recrea al guardar")

print("\n== database: otros errores se propagan ==")
_orig_connection = database._connection


class _Falla:
    def __enter__(self):
        raise sqlite3.OperationalError("database or disk is full")

    def __exit__(self, *a):
        return False


database._connection = lambda: _Falla()
try:
    database.save_conversion("d.xml", "Cat", 1.0, "<x/>")
    ok(False, "disco lleno se propaga desde save_conversion")
except sqlite3.OperationalError as exc:
    ok("full" in str(exc), "disco lleno se propaga desde save_conversion (main.py lo captura)")
database._connection = _orig_connection

print("\n== database: base dañada ==")
_limpiar_db()
DB_FILE.write_bytes(b"esto no es una base de datos sqlite " * 100)
ok(database.init_db() is True, "init_db con archivo corrupto no lanza y devuelve True")
baks = sorted(DB_DIR.glob("*.bak"))
ok(len(baks) == 1 and baks[0].read_bytes().startswith(b"esto no es"), "la base dañada quedó como .bak con su contenido")
ok(database.get_history_list() == [] and database.save_conversion("e.xml", "C", 1.0, "<x/>") > 0,
   "la base nueva funciona")
# Segunda corrupción: no pisa el backup anterior
DB_FILE.write_bytes(b"otra corrupcion " * 100)
time.sleep(0.01)
database.init_db()
baks2 = sorted(DB_DIR.glob("*.bak"))
ok(len(baks2) == 2 and baks[0] in baks2, "segundo daño: dos .bak, el anterior intacto")
# Corrupción interna (encabezado válido, páginas rotas): quick_check
_limpiar_db()
database.init_db()
for i in range(20):
    database.save_conversion(f"f{i}.xml", "C", 1.0, "<x>" + "z" * 5000 + "</x>")
data = bytearray(DB_FILE.read_bytes())
for pos in range(4096, len(data), 4096):  # se destrozan páginas de datos, no el encabezado
    data[pos:pos + 64] = b"\xff" * 64
DB_FILE.write_bytes(bytes(data))
res = database.init_db()
ok(res is True and len(list(DB_DIR.glob("*.bak"))) == 1 and database.get_history_list() == [],
   "páginas internas rotas se detectan (quick_check) y se recrea la base")

print("\n== database: errores que NO son daño no renombran la base ==")
_limpiar_db()
database.init_db()
database.save_conversion("g.xml", "C", 1.0, "<x/>")
_orig_crear = database._crear_o_migrar


def _bloqueada():
    raise sqlite3.OperationalError("database is locked")


database._crear_o_migrar = _bloqueada
ok(database.init_db() is False, "base bloqueada: init_db devuelve False sin lanzar")
database._crear_o_migrar = _orig_crear
ok(not list(DB_DIR.glob("*.bak")) and len(database.get_history_list()) == 1, "la base no se renombró ni perdió datos")


def _sin_permiso():
    raise PermissionError(13, "Permission denied")


database._crear_o_migrar = _sin_permiso
ok(database.init_db() is False, "carpeta sin permisos: init_db devuelve False sin lanzar")
database._crear_o_migrar = _orig_crear

print("\n== database: poda a MAX_HISTORIAL ==")
_limpiar_db()
database.init_db()
ok(database.MAX_HISTORIAL == 300, "el tope es 300 (el mismo que ya listaba la app; constante única)")
ids = [database.save_conversion(f"p{i}.xml", "C", 1.0, f"<x>{i}</x>", f'{{"i":{i}}}') for i in range(database.MAX_HISTORIAL + 15)]
lista = database.get_history_list()
ok(len(lista) == database.MAX_HISTORIAL, f"quedan {database.MAX_HISTORIAL} filas (hay {len(lista)})")
ok(lista[0]["id"] == ids[-1] and lista[-1]["id"] == ids[15], "se borraron las 15 más antiguas y quedan las más recientes")
ok(database.get_xml_content(ids[0]) is None and database.get_xml_content(ids[-1])["xml_content"] == f"<x>{len(ids) - 1}</x>",
   "las borradas ya no se descargan; las recientes sí")
ok(database.get_editor_data(ids[-1])["editor_json"] == f'{{"i":{len(ids) - 1}}}', "reabrir (editor_json) sigue funcionando")
with contextlib.closing(sqlite3.connect(DB_FILE)) as c:  # `with conn` no cierra: en Windows bloquea el archivo
    modo = c.execute("PRAGMA auto_vacuum").fetchone()[0]
ok(modo == 2, "la base nueva usa auto_vacuum incremental (el espacio se devuelve sin VACUUM completo)")

print("\n== database: poda por tamaño total ==")
_limpiar_db()
database.init_db()
tope0 = database.MAX_HISTORIAL_BYTES
database.MAX_HISTORIAL_BYTES = 100_000
grande = "y" * 30_000
ids = [database.save_conversion(f"t{i}.xml", "C", 1.0, grande) for i in range(6)]
lista = database.get_history_list()
ok(len(lista) < 6 and lista[0]["id"] == ids[-1], f"el tope de tamaño borra antiguas y conserva la última ({len(lista)} filas)")
database.MAX_HISTORIAL_BYTES = 10  # una sola fila ya lo excede: nunca se borra la recién guardada
nueva = database.save_conversion("u.xml", "C", 1.0, grande)
ok(database.get_xml_content(nueva) is not None, "la fila recién guardada nunca se poda")
database.MAX_HISTORIAL_BYTES = tope0

print("\n== database: fallo al podar no invalida el guardado ==")
_orig_podar = database._podar
database._podar = lambda conn: (_ for _ in ()).throw(sqlite3.OperationalError("boom"))
rid = database.save_conversion("v.xml", "C", 1.0, "<x/>")
ok(database.get_xml_content(rid) is not None, "si la poda falla, la conversión queda guardada")
database._podar = _orig_podar

# ═══════════════════════════ 2. launcher ═══════════════════════════
print("\n== database: una base anterior sin auto_vacuum devuelve el espacio desde el próximo arranque ==")
_limpiar_db()
_viejo = sqlite3.connect(DB_FILE)
_viejo.execute("PRAGMA auto_vacuum = NONE")
_viejo.execute(database._ESQUEMA)
_viejo.executemany("INSERT INTO history (filename, category, total_points, xml_content) VALUES (?, ?, ?, ?)",
                   [(f"e{i}.xml", "Cat", 10.0, "x" * 200_000) for i in range(30)])
_viejo.commit()
_viejo.execute("DELETE FROM history WHERE id > 5")
_viejo.commit()
ok(_viejo.execute("PRAGMA auto_vacuum").fetchone()[0] == 0, "la base de partida es de las anteriores (auto_vacuum = 0)")
_viejo.close()
_tam_antes = DB_FILE.stat().st_size
ok(database.init_db() is True, "arranca con una base anterior")
with contextlib.closing(sqlite3.connect(DB_FILE)) as _c:
    ok(_c.execute("PRAGMA auto_vacuum").fetchone()[0] == 2, "auto_vacuum quedó en incremental")
    ok(_c.execute("SELECT count(*) FROM history").fetchone()[0] == 5, "los 5 exámenes que quedaban siguen ahí")
    ok(_c.execute("SELECT length(xml_content) FROM history WHERE id = 1").fetchone()[0] == 200_000, "…con su contenido intacto")
ok(DB_FILE.stat().st_size < _tam_antes // 2, f"el archivo se encogió ({_tam_antes // 1024} KB → {DB_FILE.stat().st_size // 1024} KB)")
_tam = DB_FILE.stat().st_size
ok(database.init_db() is True and DB_FILE.stat().st_size == _tam, "un segundo arranque no vuelve a reescribirla")
# Si no cabe (demasiado grande o sin espacio), la app arranca igual y la base queda como estaba.
_limpiar_db()
_v2 = sqlite3.connect(DB_FILE); _v2.execute("PRAGMA auto_vacuum = NONE"); _v2.execute(database._ESQUEMA)
_v2.execute("INSERT INTO history (filename, category, total_points, xml_content) VALUES ('a', 'c', 1, 'x')"); _v2.commit(); _v2.close()
_tope, database._MAX_BYTES_VACUUM = database._MAX_BYTES_VACUUM, 1
try:
    ok(database.init_db() is True, "base por encima del tope: arranca igual")
finally:
    database._MAX_BYTES_VACUUM = _tope
with contextlib.closing(sqlite3.connect(DB_FILE)) as _c:
    ok(_c.execute("PRAGMA auto_vacuum").fetchone()[0] == 0 and _c.execute("SELECT count(*) FROM history").fetchone()[0] == 1,
       "…y no se toca (sigue con sus datos)")

print("\n== launcher ==")
import launcher  # noqa: E402

LOG = TMP / "log ñ" / "launcher_error.log"
LOG.parent.mkdir()
launcher.LOG_PATH = str(LOG)

# carpeta de datos inaccesible: no revienta
_orig_makedirs = os.makedirs


def _makedirs_falla(*a, **k):
    raise PermissionError(13, "denegado")


os.makedirs = _makedirs_falla
try:
    launcher._FALLO_CARPETA_DATOS.clear()
    ruta = launcher._app_data_dir()
    ok(os.path.isdir(ruta) and launcher._FALLO_CARPETA_DATOS, "carpeta de datos inaccesible: no lanza y usa la temporal")
finally:
    os.makedirs = _orig_makedirs
ruta_ok = launcher._app_data_dir()
ok(os.path.isdir(ruta_ok) and str(TMP) in ruta_ok, "con HOME con acentos y espacios crea la carpeta normal")

# 3.13: la app instalada usa siempre el mismo puerto (el navegador guarda los datos de la página por puerto)
ok(launcher._PUERTO_GUARDADO == 0, "en desarrollo (sin congelar) no se lee un puerto guardado")
ok(launcher._puerto_guardado() == 0, "sin preferencias, ningún puerto guardado")
ok(launcher._guardar_preferencia("puerto", 50123) and launcher.guardar_tema("oscuro")
   and launcher._puerto_guardado() == 50123 and launcher.leer_tema() == "oscuro",
   "guardar el tema conserva el puerto (y al revés)")
for raro in (80, 70000, "50123", True, None, 50123.0):
    launcher._guardar_preferencia("puerto", raro)
    ok(launcher._puerto_guardado() == 0, f"un puerto guardado no válido ({raro!r}) se ignora")
_libre = launcher._abrir_socket()
_p = _libre.getsockname()[1]
_libre.close()
_s = launcher._abrir_socket(_p)
ok(_s.getsockname()[1] == _p, "si el puerto de siempre está libre, se usa")
_espera, launcher._ESPERA_PUERTO = launcher._ESPERA_PUERTO, 0.5
_t0 = time.monotonic()
_otro = launcher._abrir_socket(_p)
ok(_otro.getsockname()[1] not in (0, _p) and 0.4 < time.monotonic() - _t0 < 5, "si está ocupado, insiste un momento y usa otro libre sin fallar")
launcher._ESPERA_PUERTO = 5
threading.Timer(0.6, _s.close).start()
_otro.close()
_otro = launcher._abrir_socket(_p)
ok(_otro.getsockname()[1] == _p, "si la app anterior termina de cerrarse mientras tanto, se recupera el de siempre")
launcher._ESPERA_PUERTO = _espera
_otro.close()

# Reabrir enseguida: la app atendió peticiones y se cerró; el sistema retiene el puerto unos 30 s (3.29).
_s = launcher._abrir_socket(_p)
_s.listen(4)
_clientes = [socket.create_connection(("127.0.0.1", _p)) for _ in range(3)]
for _c in _clientes:
    _a, _ = _s.accept()
    _a.sendall(b"hola")
    _a.close()                 # el servidor cierra primero: la conexión queda en TIME_WAIT
    _c.recv(10)
    _c.close()
_s.close()
if sys.platform != "linux":    # en Linux no hay versión instalada, y allí no se pide SO_REUSEADDR a propósito
    _t0 = time.monotonic()
    _s = launcher._abrir_socket(_p)
    ok(_s.getsockname()[1] == _p and time.monotonic() - _t0 < 3, "cerrar y reabrir de inmediato: el mismo puerto (y con él, el borrador)")
    _s.close()

# Si lo tiene otra ventana de Cátedra, no se espera y se sabe que es Cátedra.
import seguridad  # noqa: E402


class _OtraCatedra(http.server.BaseHTTPRequestHandler):
    firma = seguridad.firma_salud("otra")

    def do_GET(self):
        cuerpo = json.dumps({"firma": self.firma}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


_catedra = http.server.HTTPServer(("127.0.0.1", 0), _OtraCatedra)
threading.Thread(target=_catedra.serve_forever, daemon=True).start()
_pc = _catedra.server_address[1]
ok(launcher._responde_catedra(_pc) and not launcher._responde_catedra(_p), "se distingue otra Cátedra abierta de un puerto cualquiera")
_t0 = time.monotonic()
_otro = launcher._abrir_socket(_pc)
ok(_otro.getsockname()[1] != _pc and time.monotonic() - _t0 < 1.5, "con otra Cátedra abierta, se usa otro puerto sin esperar")
_otro.close()
_OtraCatedra.firma = "x"
ok(not launcher._responde_catedra(_pc), "otro programa que responde en ese puerto no se toma por Cátedra")
_catedra.shutdown()
_catedra.server_close()
# pywebview llama a guardar_tema desde varios hilos: escrituras simultáneas sin pisarse ni dejar temporales
_errores = []


def _golpe(i):
    try:
        for j in range(30):
            launcher.guardar_tema("oscuro" if (i + j) % 2 else "claro")
            launcher._guardar_preferencia("puerto", 50000 + i)
    except Exception as exc:  # noqa: BLE001
        _errores.append(exc)


_hilos = [threading.Thread(target=_golpe, args=(i,)) for i in range(8)]
for _h in _hilos:
    _h.start()
for _h in _hilos:
    _h.join()
ok(not _errores and launcher.leer_tema() in ("claro", "oscuro") and 50000 <= launcher._puerto_guardado() < 50008
   and not [f for f in os.listdir(launcher._app_data_dir()) if f.endswith(".tmp")],
   "8 hilos guardando a la vez: sin errores, el archivo legible y sin temporales")

# el opener de salud ignora el proxy
proxies = [h for h in launcher._SIN_PROXY.handlers if isinstance(h, launcher.urllib.request.ProxyHandler)]
ok(not any(hasattr(h, "http_open") for h in proxies), "la comprobación de salud usa un opener sin proxy")


class _H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        cuerpo = json.dumps({"firma": "x"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), _H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["http_proxy"] = os.environ["HTTP_PROXY"] = "http://127.0.0.1:1"  # proxy que rechaza todo
try:
    with launcher._SIN_PROXY.open(f"http://127.0.0.1:{srv.server_address[1]}/", timeout=2) as r:
        ok(r.status == 200, "con un proxy roto en el entorno, el opener sin proxy llega a 127.0.0.1")
finally:
    os.environ.pop("http_proxy", None)
    os.environ.pop("HTTP_PROXY", None)
    srv.shutdown()

# hilo del servidor muerto: no se espera el plazo completo
launcher.URL = "http://127.0.0.1:9"  # puerto cerrado
muerto = threading.Thread(target=lambda: None)
muerto.start()
muerto.join()
launcher._SERVIDOR_HILO = muerto
launcher._SERVIDOR_CAUSA = "RuntimeError: prueba"
t0 = time.time()
res = launcher._wait_for_server(timeout=30)
dt = time.time() - t0
ok(res is False and dt < 3, f"hilo del servidor muerto: falla de inmediato ({dt:.2f} s, no 30 s)")
texto = LOG.read_text(encoding="utf-8") if LOG.exists() else ""
ok("terminó antes de responder" in texto and "RuntimeError: prueba" in texto, "la causa queda en launcher_error.log")
ok("RuntimeError: prueba" in launcher._error_html(launcher.LOG_PATH, launcher._SERVIDOR_CAUSA),
   "la pantalla de error muestra el detalle técnico")
ok("Detalle" not in launcher._error_html(launcher.LOG_PATH), "sin causa, la pantalla de error queda como antes")

# los errores de uvicorn van al registro
launcher._enganchar_errores_uvicorn()
import logging  # noqa: E402

logging.getLogger("uvicorn.error").error("fallo de arranque de prueba")
ok("fallo de arranque de prueba" in LOG.read_text(encoding="utf-8"), "los errores de uvicorn se escriben en el registro del launcher")

# ═══════════════════════════ 3. credenciales ═══════════════════════════
ok(launcher._wait_for_server.__defaults__ == (90,), "el plazo de arranque por defecto es de 90 s (no 30)")

# El .exe de Windows no tiene consola: sys.stdout y sys.stderr son None y el servidor no llegaba a arrancar.
sin_consola = TMP / "sin consola.txt"
codigo = ("import sys; sys.stdout = sys.stderr = None; destino = sys.argv[1]\n"
          "try:\n    import launcher, uvicorn; uvicorn.Config('main:app', log_level='critical'); r = 'arranca'\n"
          "except BaseException as e:\n    r = repr(e)\n"
          "open(destino, 'w', encoding='utf-8').write(r)\n")
subprocess.run([sys.executable, "-c", codigo, str(sin_consola)], cwd=ROOT, timeout=60,
               env={**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "backend")])})
r_ = sin_consola.read_text(encoding="utf-8") if sin_consola.exists() else "no terminó"
ok(r_ == "arranca", f"sin consola (como el .exe de Windows) el servidor se configura ({r_[:120]})")

print("\n== credenciales ==")
CDIR = TMP / "Clave ñ con espacios"
CDIR.mkdir()
credenciales.ARCHIVO = CDIR / "clave.dat"
credenciales.ENV_PATH = CDIR / ".env"
FALSA = "CLAVE-FALSA-DE-PRUEBA-1234"


def _reset():
    credenciales._cache = None
    credenciales._origen = None
    credenciales._firma_cache = None
    credenciales._aviso = None


_reset()
ok(credenciales.estado() == {"configurada": False, "origen": None, "final": None}, "sin clave: estado vacío")
credenciales.guardar(FALSA)
e = credenciales.estado()
ok(e == {"configurada": True, "origen": "archivo", "final": FALSA[-4:]} and FALSA not in json.dumps(e),
   "guardar → estado muestra solo los 4 últimos")

# caché: estado()/get_api_key() no vuelven a descifrar ni a derivar
llamadas = {"fernet": 0}
_orig_fernet = credenciales._fernet


def _fernet_contado(sal):
    llamadas["fernet"] += 1
    return _orig_fernet(sal)


credenciales._fernet = _fernet_contado
for _ in range(5):
    credenciales.estado()
    credenciales.get_api_key()
ok(llamadas["fernet"] == 0, "estado()/get_api_key() repetidos no descifran clave.dat")
_reset()
credenciales.estado()
credenciales.estado()
ok(llamadas["fernet"] == 1, "tras un arranque en frío se descifra una sola vez")

# id del equipo cacheado
credenciales._id_del_equipo.cache_clear()
for _ in range(3):
    credenciales._id_del_equipo()
ok(credenciales._id_del_equipo.cache_info().hits >= 2 and credenciales._id_del_equipo.cache_info().misses == 1,
   "_id_del_equipo se calcula una vez (caché)")

# cambio externo del archivo invalida la caché
credenciales._fernet = _orig_fernet
credenciales._escribir_archivo("OTRA-CLAVE-FALSA-9999")
ok(credenciales.get_api_key() == "OTRA-CLAVE-FALSA-9999", "si clave.dat cambia por fuera, se relee")
credenciales.ARCHIVO.unlink()
ok(credenciales.get_api_key() == "" and credenciales.estado()["configurada"] is False, "si clave.dat desaparece, se invalida")
credenciales.guardar(FALSA)

# archivos ilegibles / con otra forma → «sin clave», sin excepción ni 500
for nombre, contenido in [("lista", "[1,2,3]"), ("nulo", "null"), ("texto", '"hola"'), ("basura", "\x00\xff{{{"),
                          ("sin sal", '{"clave": "x"}'), ("tipos", '{"sal": 5, "clave": 7}'), ("vacío", "")]:
    _reset()
    credenciales.ARCHIVO.write_bytes(contenido.encode("latin-1", "replace"))
    try:
        clave = credenciales.get_api_key()
        e = credenciales.estado()
        ok(clave == "" and e["configurada"] is False and "aviso" in e, f"clave.dat «{nombre}» se trata como sin clave, con aviso")
    except Exception as exc:  # noqa: BLE001
        ok(False, f"clave.dat «{nombre}» lanzó {type(exc).__name__}")
ok("CLAVE" not in json.dumps(credenciales.estado()), "el aviso no expone contenido")

# OSError (antivirus/permisos)
if hasattr(os, "geteuid") and os.geteuid() != 0:
    credenciales.guardar(FALSA)
    _reset()
    os.chmod(credenciales.ARCHIVO, 0)
    try:
        ok(credenciales.get_api_key() == "" and "aviso" in credenciales.estado(), "archivo sin permiso de lectura: sin clave, sin excepción")
    finally:
        os.chmod(credenciales.ARCHIVO, 0o600)
else:
    print("  (omitida la prueba de permisos: se ejecuta como root o sin geteuid)")

# guardar tras un archivo dañado repone todo
credenciales.guardar(FALSA)
ok(credenciales.get_api_key() == FALSA and credenciales.estado()["origen"] == "archivo", "guardar tras un archivo dañado lo repone")
credenciales.borrar()
ok(credenciales.estado()["configurada"] is False and not credenciales.ARCHIVO.exists(), "borrar deja la app sin clave")

# Lo que se le dice al docente al guardar una clave (sin llamar a Google). Una recién creada tarda en reconocerse.
import rutas_clave  # noqa: E402


def _al_guardar(error):
    def validar(_clave):
        raise error
    antes, credenciales.validar = credenciales.validar, validar
    try:
        rutas_clave.api_key_save(rutas_clave.ApiKeyBody(clave=FALSA + "-de-prueba-0123456789"))
    except rutas_clave.HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        credenciales.validar = antes
    return 200, ""


estado_, dice = _al_guardar(credenciales.ClaveInvalida(400))
ok(estado_ == 422 and "copiaste completa" in dice and "acabas de crear" in dice and "minutos" in dice,
   f"clave que Google no acepta: copiarla completa o, si es nueva, esperar un poco ({dice!r})")
estado_, dice = _al_guardar(credenciales.SinConexion("Timeout"))
ok(estado_ == 503 and "conexión" in dice and "acabas de crear" not in dice, "sin conexión: el mensaje sigue siendo el de la conexión")
ok(credenciales.estado()["configurada"] is False, "ninguna de las dos se guarda")

# entorno
os.environ["GEMINI_API_KEY"] = "ENTORNO-FALSA-0000"
_reset()
e = credenciales.estado()
ok(e["origen"] == "entorno" and e["final"] == "0000", "clave del entorno: origen «entorno»")
os.environ.pop("GEMINI_API_KEY", None)
_reset()

# .env ilegible no rompe la lectura
credenciales.ENV_PATH.write_bytes(b"\xff\xfe\x00GEMINI_API_KEY=\xff")
ok(credenciales._clave_en_env_de_datos() == "" and credenciales.get_api_key() == "", ".env con bytes inválidos se ignora")

print("\n== launcher: guardar encima no deja el archivo a medias ==")
_carpeta = TMP / "guardar"
_carpeta.mkdir()
_arch = _carpeta / "evaluación.pdf"
_arch.write_bytes(b"lo de antes")
launcher._escribir_entero(str(_arch), b"lo nuevo")
ok(_arch.read_bytes() == b"lo nuevo" and os.listdir(_carpeta) == [_arch.name], "reemplaza el archivo y no deja temporales")
_fsync = os.fsync
try:
    def _lleno(_fd):
        raise OSError(28, "No space left on device")
    os.fsync = _lleno
    try:
        launcher._escribir_entero(str(_arch), b"x" * 5000)
        ok(False, "disco lleno: debería fallar")
    except OSError:
        ok(_arch.read_bytes() == b"lo nuevo" and os.listdir(_carpeta) == [_arch.name], "disco lleno: avisa y lo que había sigue intacto")
    try:
        launcher._escribir_entero(str(_carpeta / "nuevo.xml"), b"x" * 5000)
        ok(False, "disco lleno con un archivo nuevo: debería fallar")
    except OSError:
        ok(os.listdir(_carpeta) == [_arch.name], "disco lleno con un archivo nuevo: no queda uno a medias")
finally:
    os.fsync = _fsync

print()
if fallas:
    print(f"HAY {fallas} FALLA(S)")
    sys.exit(1)
print("TODO OK")
