"""
launcher.py — Punto de entrada silencioso del ejecutable.

Estrategia:
  1. Abrir la ventana de inmediato con una splash screen HTML (sin servidor).
  2. Arrancar uvicorn en segundo plano.
  3. Cuando el servidor responde, transicionar a la app principal.
  4. Exponer API Python para el dialogo nativo "Guardar como".
"""

import sys
import os
import base64
import contextlib
import json
import re
import logging
import secrets
import shutil
import socket
import threading
import time
import traceback
import urllib.request
import webbrowser

# El .exe de Windows (sin consola) arranca con sys.stdout y sys.stderr vacíos (None). uvicorn les pregunta si son una
# terminal al configurar su registro y fallaba («Unable to configure formatter 'default'»): la app no arrancaba. Con
# un destino que descarta todo, esa y cualquier otra biblioteca que escriba en ellos funcionan.
for _flujo in ("stdout", "stderr"):
    if getattr(sys, _flujo) is None:
        setattr(sys, _flujo, open(os.devnull, "w", encoding="utf-8"))

# ── Autoprueba (3.3): la app compilada se comprueba sola, sin ventana (ver backend/autoprueba.py) ──
# Con CATEDRA_AUTOPRUEBA=<ruta del informe> TODO lo que escribe va a una carpeta temporal: nunca a los datos ni a la
# clave del usuario. Solo en la app compilada (desde el código, la base de datos es la del repositorio). Tiene que
# decidirse aquí, antes de importar cualquier módulo que calcule rutas.
_INFORME_AUTOPRUEBA = os.environ.get("CATEDRA_AUTOPRUEBA", "") if getattr(sys, "frozen", False) else ""
_CARPETA_AUTOPRUEBA = ""
if _INFORME_AUTOPRUEBA:
    import tempfile
    _CARPETA_AUTOPRUEBA = tempfile.mkdtemp(prefix="catedra-autoprueba-")
    os.environ["HOME"] = os.environ["LOCALAPPDATA"] = os.environ["XDG_DATA_HOME"] = _CARPETA_AUTOPRUEBA

# ── Log de arranque (para depurar fallos silenciosos del backend) ──────────
# Se llena si no se pudo crear la carpeta de datos (ver _app_data_dir).
_FALLO_CARPETA_DATOS: list = []


def _app_data_dir() -> str:
    """
    Carpeta de datos de la app para el ejecutable empaquetado — SIEMPRE
    escribible por el usuario actual. La carpeta del propio ejecutable
    (ej. "C:\\Program Files\\..." en Windows tras instalarlo) normalmente
    NO lo es para un usuario sin privilegios de administrador: escribir el
    log de errores (o la base de datos) ahí fallaba en silencio, dejando
    al usuario sin ninguna pista real de por qué la app no arrancaba.
    """
    app_name = "ConversorMoodleXML"
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    path = os.path.join(base, app_name)
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        # Sin esto la app se cerraba al importar, sin ventana ni registro. Se
        # sigue: _log ya tolera no poder escribir, y el aviso llega por la
        # ventana de error (ver main). Último recurso para el registro: la
        # carpeta temporal del sistema.
        import tempfile
        path = tempfile.gettempdir()
        _FALLO_CARPETA_DATOS.append(base)
    return path


if getattr(sys, "frozen", False):
    LOG_PATH = os.path.join(_app_data_dir(), "launcher_error.log")
else:
    LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "launcher_error.log")


def _log(msg: str) -> None:
    try:
        # Tope de 1 MB: al pasarlo, el registro anterior queda como .1 y se
        # empieza uno nuevo.
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1_000_000:
            os.replace(LOG_PATH, LOG_PATH + ".1")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass

if _FALLO_CARPETA_DATOS:
    _log(f"No se pudo crear la carpeta de datos en {_FALLO_CARPETA_DATOS[0]!r}; "
         f"el registro se escribe en {LOG_PATH!r}.")

# ── Preferencias de la ventana (preferencias.json en la carpeta de datos) ─────
# Lo poco que la ventana necesita ANTES de cargar la app: el tema con que se cerró y el puerto del servidor local.
def _ruta_preferencias() -> str:
    return os.path.join(_app_data_dir(), "preferencias.json")


def _leer_preferencias() -> dict:
    try:
        with open(_ruta_preferencias(), encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


# pywebview atiende cada llamada del JS en su propio hilo: dos cambios de tema seguidos no deben pisarse.
_CERROJO_PREFERENCIAS = threading.Lock()


def _guardar_preferencia(clave: str, valor) -> bool:
    """Cambia UNA preferencia y conserva las demás (leer, cambiar y escribir bajo cerrojo; escritura atómica)."""
    with _CERROJO_PREFERENCIAS:
        datos = _leer_preferencias()
        datos[clave] = valor
        ruta = _ruta_preferencias()
        temporal = f"{ruta}.{os.getpid()}.tmp"
        try:
            with open(temporal, "w", encoding="utf-8") as f:
                json.dump(datos, f)
            os.replace(temporal, ruta)
            return True
        except (OSError, TypeError, ValueError):
            try:
                os.remove(temporal)
            except OSError:
                pass
            return False


# ── Rutas del bundle ────────────────────────────────────────────────────────
if getattr(sys, "frozen", False):
    BUNDLE_DIR = sys._MEIPASS
else:
    BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))

BACKEND_DIR = os.path.join(BUNDLE_DIR, "backend")
# ── Importar configuración centralizada ─────────────────────────────────────
# Aseguramos que el backend esté en sys.path antes de importar config
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from config import APP_VERSION, PREFIJO_DESCARGAS, SERVER_HOST, direccion_permitida
import seguridad

HOST = SERVER_HOST


# Sin proxy: en redes de colegios o empresas se mandaría 127.0.0.1 al proxy del sistema.
_SIN_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_ESPERA_PUERTO = 3.0         # segundos que se insiste con el puerto de siempre antes de usar otro


def _abrir_socket(preferido: int = 0) -> socket.socket:
    """
    El launcher reserva el puerto ANTES de arrancar el servidor y se lo
    entrega a uvicorn. Antes se usaba siempre el 8000: si otro programa lo
    ocupaba primero, la ventana cargaba SU página (con el puente nativo
    disponible) sin avisar. Como el socket ya es nuestro, nadie más puede
    escuchar en él.

    `preferido` (3.13): el puerto de las aperturas anteriores. El navegador
    guarda los datos de la página (borrador, ajustes de Exportar, recorridos
    vistos…) por dirección CON puerto: con uno distinto en cada arranque, la
    app de escritorio lo olvidaba todo al cerrarse. Si está ocupado, uno libre
    cualquiera (esa vez no se ve lo guardado, pero nada se rompe).

    Al cerrar la app, macOS retiene el puerto unos 30 s por las conexiones que
    acaban de terminar: reabrir enseguida usaba otro y el borrador «se perdía».
    SO_REUSEADDR lo permite en macOS sin dejar que otro programa lo comparta (en
    Linux sí se podría compartir, y en Windows significa otra cosa: allí se pide
    exclusividad y se reintenta un momento, por si la app anterior está cerrando).
    """
    limite = time.monotonic() + _ESPERA_PUERTO
    puerto = preferido
    while True:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32":
            # En Windows otro proceso podría enlazar el mismo puerto con
            # SO_REUSEADDR si no se pide exclusividad.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif sys.platform == "darwin":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, puerto))
            return sock
        except OSError:
            sock.close()
            if puerto == 0:
                raise
            if time.monotonic() >= limite or _responde_catedra(puerto):
                puerto = 0
            else:
                time.sleep(0.2)


def _responde_catedra(puerto: int) -> bool:
    """¿El puerto lo tiene otra ventana de Cátedra abierta? (responde a la ruta de salud con una firma)."""
    try:
        with _SIN_PROXY.open(f"http://{HOST}:{puerto}{seguridad.RUTA_SALUD}?n=otra", timeout=1) as r:
            return bool(re.fullmatch(r"[0-9a-f]{64}", str(json.loads(r.read(2000)).get("firma", ""))))
    except Exception:  # noqa: BLE001 — cualquier otra cosa: no es Cátedra
        return False


def _puerto_guardado() -> int:
    """El puerto de las aperturas anteriores (solo el de los puertos dinámicos, 49152-65535), o 0."""
    puerto = _leer_preferencias().get("puerto")
    return puerto if isinstance(puerto, int) and not isinstance(puerto, bool) and 49152 <= puerto <= 65535 else 0


# Solo la app instalada recuerda el puerto: en desarrollo (y al importar el launcher en las pruebas) no se lee ni
# se escribe nada en la carpeta de datos por esto.
_PUERTO_GUARDADO = _puerto_guardado() if getattr(sys, "frozen", False) else 0
_SOCK = _abrir_socket(_PUERTO_GUARDADO)
PORT = _SOCK.getsockname()[1]
# Otra ventana de Cátedra tiene el puerto de siempre: en esta no se ven el borrador ni los ajustes, y se dice.
_OTRA_ABIERTA = bool(_PUERTO_GUARDADO) and PORT != _PUERTO_GUARDADO and _responde_catedra(_PUERTO_GUARDADO)
URL  = f"http://{HOST}:{PORT}"
seguridad.EN_LAUNCHER = True

# Tiempo mínimo que se muestra la splash screen, sin importar qué tan rápido
# arranque el backend. Sin este mínimo, cuando el servidor respondía casi de
# inmediato (backend ya "caliente" en disco/caché del SO) la ventana saltaba
# a la app principal en una fracción de segundo — la persona ni alcanzaba a
# ver el logo o el crédito de los desarrolladores. Con esto la cinemática de
# inicio siempre se ve completa, de forma consistente en cada arranque.
MIN_SPLASH_SECONDS = 3.2


# ── API expuesta a JavaScript ───────────────────────────────────────────────
# Funciones sueltas publicadas con window.expose(), no un objeto js_api:
# pywebview resuelve el nombre que pide el JS recorriendo atributos con
# getattr, sin filtrar los que empiezan con "_". Con un objeto que guardaba
# la ventana, un JS en la página podía llegar a Api._window.gui… y de ahí
# a os.system. Ahora la ventana vive en una variable del módulo, fuera del
# alcance del puente, y lo único que el JS puede llamar son estas tres (guardar_tema solo escribe
# «claro» u «oscuro» en preferencias.json).
_VENTANA = None

# Enlaces que la app puede abrir en el navegador del sistema (la
# ventana de escritorio no abre pestañas nuevas). Lista cerrada: las
# páginas de Google para obtener la clave y ver precios, y la de descargas
# de la app (aviso de versión nueva).
_URLS_PERMITIDAS = ("https://aistudio.google.com/", "https://ai.google.dev/", PREFIJO_DESCARGAS)


def _escribir_entero(ruta: str, contenido: bytes) -> None:
    """Escribe el archivo; si falla a la mitad (disco lleno), lo que ya había en `ruta` vuelve a quedar como estaba.
    La copia de resguardo va en la carpeta temporal y no junto al archivo: macOS solo da permiso para el archivo que se
    eligió en «Guardar como» y, por otro en Documentos, le preguntaría al docente."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="catedra-", ignore_cleanup_errors=True) as carpeta:
        anterior = None
        if os.path.exists(ruta):
            anterior = os.path.join(carpeta, "anterior")
            shutil.copyfile(ruta, anterior)     # sin espacio ni para esto: falla aquí, con el archivo intacto
        try:
            with open(ruta, "wb") as f:
                f.write(contenido)
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            with contextlib.suppress(OSError):
                if anterior:
                    shutil.copyfile(anterior, ruta)
                else:
                    os.remove(ruta)
            raise


def save_xml_file(filename: str, b64_content: str) -> dict:
    """
    Abre el dialogo nativo 'Guardar como', escribe el archivo (el XML de Moodle o,
    desde la 2.1, el PDF del examen, desde la 2.5, el ZIP con sus versiones y, desde la 2.8, el Word: el tipo sale de la extension del nombre) y
    devuelve {'saved': True, 'path': '...'} o {'saved': False}.
    """
    try:
        if _VENTANA is None:
            return {"saved": False, "error": "Ventana no disponible"}

        import webview

        # Solo xml, pdf, docx o zip: es lo que la interfaz guarda. Un .docx (2.8) caía en
        # «xml» y se guardaba como «examen.docx.xml».
        nombre_min = str(filename).lower()
        ext = next((e for e in ("pdf", "docx", "zip") if nombre_min.endswith("." + e)), "xml")
        etiqueta = {"docx": "Documentos de Word"}.get(ext, f"Archivos {ext.upper()}")

        # Carpeta inicial: Descargas del usuario
        downloads = os.path.join(os.path.expanduser("~"), "Downloads")
        if not os.path.isdir(downloads):
            downloads = os.path.expanduser("~")

        result = _VENTANA.create_file_dialog(
            webview.SAVE_DIALOG,
            directory=downloads,
            save_filename=os.path.basename(str(filename)),
            file_types=(f"{etiqueta} (*.{ext})", "Todos los archivos (*.*)"),
        )

        if not result:
            return {"saved": False}

        save_path = result[0] if isinstance(result, (list, tuple)) else result

        # Asegurar la extension del archivo
        if not save_path.lower().endswith("." + ext):
            # El diálogo preguntó por el nombre sin extensión: con ella puesta no se pisa otro archivo sin preguntar.
            base, save_path, n = save_path, f"{save_path}.{ext}", 2
            while os.path.exists(save_path):
                save_path, n = f"{base} ({n}).{ext}", n + 1

        _escribir_entero(save_path, base64.b64decode(b64_content))

        return {"saved": True, "path": save_path}

    except Exception as exc:
        print("SAVE ERROR:", traceback.format_exc())
        return {"saved": False, "error": "Python error: " + str(exc)}


# El tema con que se cerró la app (pedido del usuario, 4-dic-2026): el arranque y la app abren en ese modo. La
# ventana de escritorio no conserva el localStorage entre aperturas, así que se guarda en la carpeta de datos.
_TEMAS = ("claro", "oscuro")


def leer_tema() -> str:
    """«claro» u «oscuro»; claro si no hay nada guardado o el archivo está dañado."""
    tema = _leer_preferencias().get("tema")
    return tema if tema in _TEMAS else "claro"


def guardar_tema(tema: str) -> bool:
    """Lo llama la app cada vez que cambia el tema. Solo acepta «claro» u «oscuro»."""
    if tema not in _TEMAS:
        return False
    if sys.platform == "darwin" and _VENTANA is not None:
        try:
            from PyObjCTools import AppHelper
            AppHelper.callAfter(_apariencia_de_ventana, _VENTANA, tema)  # lo nativo, solo en el hilo principal
        except Exception as exc:
            _log(f"No se pudo cambiar la apariencia de la ventana: {exc}")
    return _guardar_preferencia("tema", tema)


def _apariencia_de_ventana(window, tema: str) -> None:
    """macOS: la ventana sigue el tema de Cátedra, no la apariencia del sistema.

    Sin esto, con el Mac en modo oscuro y Cátedra en claro, la vista web (opaca) se pintaba oscura un instante
    antes de dibujar la apertura clara: un parpadeo oscuro → claro (y al revés con el Mac en claro). Ahora la
    ventana toma la apariencia del tema (también la barra de título) y la vista web no pinta fondo propio: hasta que
    se dibuja la página se ve el fondo de la ventana, que es el de la apertura.
    """
    try:
        import AppKit
        nombre = "NSAppearanceNameDarkAqua" if tema == "oscuro" else "NSAppearanceNameAqua"
        ventana = window.native
        ventana.setAppearance_(AppKit.NSAppearance.appearanceNamed_(nombre))
        ventana.setBackgroundColor_(_color_nativo(_SPLASH_FONDO_CLARO if tema == "claro" else _SPLASH_FONDO))
    except Exception as exc:
        _log(f"No se pudo poner la apariencia de la ventana: {exc}")
    try:
        from webview.platforms.cocoa import BrowserView
        vista = BrowserView.instances.get(window.uid)
        if vista is not None and vista.webview is not None:
            vista.webview.setValue_forKey_(False, "drawsBackground")
    except Exception as exc:
        _log(f"No se pudo quitar el fondo de la vista web: {exc}")


def _color_nativo(hexa: str):
    import AppKit
    r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, 1.0)


# ── Tamaño de la interfaz según la pantalla (26-dic-2026) ───────────────────
# La interfaz está pensada para una ventana de 1920 × 1000 (un monitor de 1920 × 1080 con la app maximizada). En uno
# más grande se quedaba igual: letra pequeña y todo en el centro. Se agranda con el zoom PROPIO del motor (WebView2 en
# Windows, WKWebView en macOS), que es el del navegador: todo crece en proporción y nítido (letra, íconos, fórmulas y
# lienzos) y la página ve una ventana de unos 1920 px, el tamaño en que ya está revisada. Por debajo no se encoge
# nada: la interfaz se acomoda sola con sus puntos de corte.
ESCALA_BASE = (1920, 1000)
ESCALA_MAX = 2.0


def escala_para(ancho: float, alto: float) -> float:
    """Cuánto crece la interfaz en una ventana de `ancho` × `alto` (px de CSS sin zoom): de 1 a 2, en centésimas."""
    try:
        escala = min(ancho / ESCALA_BASE[0], alto / ESCALA_BASE[1])
    except TypeError:
        return 1.0
    if not escala > 1:                       # también si es NaN
        return 1.0
    return min(ESCALA_MAX, int(escala * 100 + 1e-6) / 100)


class _Escala:
    """Mantiene el zoom de la ventana al día con su tamaño (al maximizar, estirarla o pasarla a otro monitor).

    Solo se toca cuando cambia lo que corresponde al tamaño: así, el zoom que ponga el docente (Ctrl y + en Windows)
    no se pierde mientras no cambie la ventana. Si algo falla, la app sigue como estaba, sin zoom."""
    ESPERA = 0.12                            # segundos quietos antes de cambiar: al estirar la ventana no parpadea

    def __init__(self, window):
        self.window = window
        self.puesta = 1.0
        self._lista = False                  # hasta cargar la app, la apertura se ajusta sola con su propio CSS
        self._reloj = None
        self._cerrojo = threading.Lock()

    def al_cambiar(self, *_medidas) -> None:
        """La ventana cambió de tamaño o de sitio."""
        if not self._lista:
            return
        with self._cerrojo:
            if self._reloj is not None:
                self._reloj.cancel()
            self._reloj = threading.Timer(self.ESPERA, self.aplicar)
            self._reloj.daemon = True
            self._reloj.start()

    def aplicar(self, fija: float = 0.0) -> None:
        """Pone el zoom que toca (o el `fija`, para la autoprueba)."""
        self._lista = True
        try:
            if sys.platform == "win32":
                self._en_windows(fija)
            elif sys.platform == "darwin":
                self._en_mac(fija)
        except Exception as exc:             # ventana cerrada, un motor sin zoom…
            self._no_se_pudo(exc)

    @staticmethod
    def _no_se_pudo(exc: Exception) -> None:
        _log(f"No se pudo ajustar la escala de la interfaz: {type(exc).__name__}: {exc}")

    def _poner(self, ancho: float, alto: float, fija: float, zoom) -> None:
        """Llama a `zoom(escala)` si la que toca no es la que ya está. Minimizada no mide nada: se deja como estaba."""
        if ancho < 100 or alto < 100:
            return
        escala = fija or escala_para(ancho, alto)
        if abs(escala - self.puesta) >= 0.005:
            zoom(escala)
            self.puesta = escala             # después: si el motor falla, se vuelve a intentar al siguiente cambio

    def _en_windows(self, fija: float) -> None:
        from System import Func, Type        # pythonnet, ya cargado por pywebview
        formulario = self.window.native

        def poner():                         # en el hilo de la ventana
            densidad = formulario._scale or 1.0
            medida = formulario.ClientSize
            self._poner(medida.Width / densidad, medida.Height / densidad, fija,
                        lambda escala: setattr(formulario.webview, "ZoomFactor", escala))
        formulario.Invoke(Func[Type](poner))

    def _en_mac(self, fija: float) -> None:
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView

        def poner():                         # en el hilo principal: aquí ya no llega el `try` de `aplicar`
            try:
                vista = BrowserView.instances.get(self.window.uid)
                if vista is not None and vista.webview is not None:
                    medida = vista.webview.frame().size
                    self._poner(medida.width, medida.height, fija, vista.webview.setPageZoom_)
            except Exception as exc:
                self._no_se_pudo(exc)
        AppHelper.callAfter(poner)


def _nitidez_por_monitor() -> bool:
    """Windows: que la ventana se dibuje a la densidad de CADA monitor.

    pywebview solo declara la del monitor principal. Con dos de distinta escala (el portátil al 125 % y un monitor al
    100 %), Windows estiraba la imagen ya dibujada en el segundo, y toda la app, con su logo, salía borrosa. Hay que
    pedirlo antes de crear ninguna ventana; si ya está decidido o Windows es muy antiguo, queda como antes."""
    if sys.platform != "win32":
        return False
    import ctypes
    try:
        pedir = ctypes.windll.user32.SetProcessDpiAwarenessContext          # Windows 10 1703 o posterior
        pedir.argtypes, pedir.restype = [ctypes.c_void_p], ctypes.c_int
        if pedir(ctypes.c_void_p(-4)):       # por monitor, versión 2
            return True
    except (AttributeError, OSError):
        pass
    try:
        return ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0          # Windows 8.1: por monitor
    except (AttributeError, OSError):
        return False


def _icono_de_ventana() -> str:
    """Windows: el .ico con todos sus tamaños. Sin él, pywebview toma del .exe solo el de 32 px y Windows lo reduce a
    16 para la barra de título: se veía borroso."""
    for ruta in (os.path.join(BUNDLE_DIR, "Icon.ico"), os.path.join(BUNDLE_DIR, "packaging", "windows", "assets", "Icon.ico")):
        if os.path.isfile(ruta):
            return ruta
    return ""


TAMANO_MINIMO = (500, 480)     # 480: un portátil de 1366 × 768 al 125 % deja unos 566 px de alto


def _tamano_restaurado(util=None) -> tuple:
    """Tamaño de la ventana al quitarle «maximizar»: buena parte de la pantalla (antes, siempre 800 × 750: diminuta en
    un monitor grande y más alta que la pantalla de un portátil pequeño). `util`: el área libre, en px de CSS."""
    try:
        ancho, alto = util or _area_util()
    except Exception:  # noqa: BLE001 — sin esa medida, el tamaño de siempre
        return 800, 750
    return (int(max(TAMANO_MINIMO[0], min(ancho * 0.75, 1500))), int(max(TAMANO_MINIMO[1], min(alto * 0.84, 1000))))


def _area_util() -> tuple:
    """El área de la pantalla principal sin la barra de tareas (o el menú y el Dock), en px de CSS."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        zona = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(zona), 0):   # SPI_GETWORKAREA
            raise OSError("SPI_GETWORKAREA")
        densidad = ctypes.windll.user32.GetDpiForSystem() / 96
        return (zona.right - zona.left) / densidad, (zona.bottom - zona.top) / densidad
    if sys.platform == "darwin":
        import AppKit
        medida = AppKit.NSScreen.mainScreen().visibleFrame().size
        return medida.width, medida.height
    raise OSError("sin medida de la pantalla")


def open_url(url: str) -> bool:
    if not direccion_permitida(url, _URLS_PERMITIDAS):
        return False
    return _abrir_en_navegador(url)


# pywebview abre en el navegador del sistema los enlaces que piden ventana
# nueva (window.open, target="_blank") llamando a webbrowser.open, y en
# Windows eso termina en os.startfile, que abre CUALQUIER cosa: una ruta
# file:// a un .exe incluida. Se reemplaza por una versión que solo deja
# pasar la lista de arriba.
_abrir_en_navegador = webbrowser.open


def _abrir_solo_permitidas(url, new=0, autoraise=True):
    if direccion_permitida(url, _URLS_PERMITIDAS):
        return _abrir_en_navegador(url, new, autoraise)
    _log(f"Enlace externo bloqueado: {str(url)[:200]}")
    return False


webbrowser.open = _abrir_solo_permitidas


def _volver_si_salio(window, inicio: str) -> None:
    """La ventana es solo para Cátedra: la página que se carga en ella puede llamar a las funciones de Python. Si
    terminó en otra dirección (un enlace soltado encima, por ejemplo), se vuelve a la app. La apertura y la pantalla
    de error son texto propio, sin dirección."""
    actual = str(window.get_current_url() or "")
    if actual.lower().startswith(("http://", "https://", "file:", "ftp:")) and not actual.startswith(URL + "/"):
        _log(f"La ventana salió de la app y se devolvió: {actual[:200]}")
        window.load_url(inicio)


# ── Splash Screen HTML ──────────────────────────────────────────────────────
# Apertura animada (pedido del usuario el 4-dic-2026: «estilo motion graphics, como Netflix»), hecha SOLO con las
# piezas del símbolo del manual de identidad 1.4, sobre el azul marino de la marca:
#   0,0 s  las tres líneas del símbolo cruzan la pantalla (celeste, celeste, blanco);
#   0,4 s  aparece el cuadro azul marino y la C ámbar se dibuja de un trazo;
#   0,9 s  las viñetas saltan una tras otra y los renglones se escriben;
#   1,3 s  el símbolo se hace a un lado y «Cátedra» sube letra por letra;
#   1,9 s  la frase y la barra de arranque (ámbar), que avanza con las etapas REALES (setStage del launcher).
# Sin degradados ni halos (colores planos de la marca); con «reducir movimiento», todo aparece ya quieto.
# El símbolo se lee de frontend/img/logo-oscuro-grande.svg (la versión principal del manual) y se le ponen clases
# para animar cada pieza: el dibujo es exactamente el del manual.
# Tema (pedido del usuario, 4-dic-2026): abre en el modo con que se cerró la app. La app lo guarda al cambiarlo
# (guardar_tema → preferencias.json en la carpeta de datos); en claro, fondo de la app y símbolo «claro» del manual.

_SPLASH_FONDO = "#172e4c"      # azul marino hondo (portada de la landing y del manual)
_SPLASH_FONDO_CLARO = "#f1f5f9"  # el fondo claro de la app (base.css)

_SPLASH_STYLE = """
    :root {
      --marino: #1e3a5f; --fondo: """ + _SPLASH_FONDO + """; --blanco: #ffffff;
      --tinta: #ffffff; --celeste: #7dd3fc; --celeste-tenue: #bfe6fb; --ambar: #fbbf24;
      --estela-fuerte: #ffffff; --pista: rgba(255, 255, 255, 0.14); --rotulo: #bfe6fb;
      --texto-suave: rgba(255, 255, 255, 0.72); --filete: rgba(191, 230, 251, 0.22);
      --error: #fb7185;
      --ease-out: cubic-bezier(0.23, 1, 0.32, 1);
      --ease-in-out: cubic-bezier(0.77, 0, 0.175, 1);
      --rebote: cubic-bezier(0.34, 1.56, 0.64, 1);
      color-scheme: dark;
    }
    /* Modo claro: el fondo y la tinta de la app en claro; la barra y la C, en el ámbar y el azul del manual. */
    html.claro {
      --fondo: """ + _SPLASH_FONDO_CLARO + """; --tinta: #1e3a5f; --estela-fuerte: #1e3a5f;
      --celeste: #38bdf8; --celeste-tenue: #bae6fd; --ambar: #f59e0b;
      --pista: rgba(30, 58, 95, 0.12); --rotulo: #475569;
      --texto-suave: #475569; --filete: rgba(30, 58, 95, 0.14); --error: #e11d48;
      color-scheme: light;
    }
    * { margin: 0; padding: 0; box-sizing: border-box; }
    /* La apertura crece con la ventana (26-dic-2026): con medidas fijas, en un monitor de 2560 × 1440 y densidad normal
       el símbolo eran 112 píxeles y se veía de baja calidad; en la pantalla Retina de un Mac son 224. Hasta 1920 × 1000,
       1rem = 16 px, y de ahí en adelante crece igual que la app (escala_para). El símbolo lleva su propia medida. */
    html { height: 100%; font-size: clamp(16px, min(100vw / 120, 100vh / 62.5), 32px); }
    body { height: 100%; }
    body {
      background: var(--fondo);
      color: var(--tinta);
      font-family: 'Hanken Grotesk', system-ui, -apple-system, 'Segoe UI', sans-serif;
      display: grid;
      grid-template-rows: 1fr auto;
      user-select: none;
      cursor: default;
      overflow: hidden;
      -webkit-font-smoothing: antialiased;
    }

    /* ── Pantalla de error (misma marca, sin animación de apertura) ── */
    main.aviso {
      align-self: center; justify-self: center;
      width: min(32.5rem, calc(100% - 64px));
      padding-left: 1.75rem; border-left: 2px solid var(--filete);
      animation: subir 420ms var(--ease-out) both;
    }
    .mark { width: 3.5rem; height: 3.5rem; border-radius: 0.875rem; background: var(--marino); display: grid; place-items: center; margin-bottom: 1.75rem; }
    .mark svg { width: 1.625rem; height: 1.625rem; }
    main.aviso h1 { font-family: 'Outfit', 'Hanken Grotesk', system-ui, sans-serif; font-size: 2.5rem; font-weight: 800; letter-spacing: -0.02em; line-height: 1.08; }
    .lead { margin-top: 0.875rem; font-size: 1rem; line-height: 1.55; color: var(--texto-suave); max-width: 44ch; }
    .ruta { color: var(--tinta); font-family: ui-monospace, Menlo, Consolas, monospace; word-break: break-all; }

    /* ── La apertura ── */
    .escena { position: relative; display: grid; place-items: center; overflow: hidden; }
    .estelas { position: absolute; inset: 0; pointer-events: none; }
    .estela {
      position: absolute; left: 0; height: 6px; width: 62vw; border-radius: 9999px;
      transform: translateX(-70vw); opacity: 0;
      animation: cruzar 1.05s var(--ease-in-out) both;
    }
    .estela:nth-child(1) { top: calc(50% - 34px); background: var(--celeste); width: 44vw; animation-delay: 0s; }
    .estela:nth-child(2) { top: 50%;              background: var(--celeste); width: 58vw; animation-delay: 0.09s; }
    .estela:nth-child(3) { top: calc(50% + 34px); background: var(--estela-fuerte); width: 36vw; animation-delay: 0.18s; }
    .estela:nth-child(4) { top: calc(50% - 92px); background: var(--ambar);   width: 22vw; height: 3px; animation-delay: 0.05s; }
    .estela:nth-child(5) { top: calc(50% + 96px); background: var(--celeste-tenue); width: 28vw; height: 3px; animation-delay: 0.14s; }
    @keyframes cruzar {
      0%   { transform: translateX(-70vw); opacity: 0; }
      12%  { opacity: 0.9; }
      80%  { opacity: 0.9; }
      100% { transform: translateX(120vw); opacity: 0; }
    }

    .bloque { position: relative; display: flex; flex-direction: column; align-items: center; }
    /* 112 px en un portátil, 144 en 1920 × 1080, 192 en 2560 × 1440 y 288 en 3840 × 2160. */
    .firma { --simbolo: clamp(112px, min(7.5vw, 14.4vh), 288px); display: flex; align-items: center; }
    .simbolo { width: var(--simbolo); height: var(--simbolo); flex: none; overflow: visible; }
    .simbolo .s-cuadro { transform-origin: 50% 50%; animation: cuadro 0.6s var(--rebote) 0.4s both; }
    .simbolo .s-c { stroke-dasharray: 1; stroke-dashoffset: 1; animation: trazo 0.75s var(--ease-out) 0.55s both; }
    /* El retraso de cada viñeta y renglón va en su atributo style (lo pone _simbolo_animado, en orden). */
    .simbolo .s-punto { transform-box: fill-box; transform-origin: center; animation: punto 0.42s var(--rebote) both; }
    .simbolo .s-renglon { stroke-dasharray: 1; stroke-dashoffset: 1; animation: trazo 0.38s var(--ease-out) both; }
    @keyframes cuadro { from { transform: scale(0.55) rotate(-8deg); opacity: 0; } to { transform: none; opacity: 1; } }
    /* Con la punta redondeada, un trazo «vacío» deja ver un punto: se enciende al empezar a dibujarse. */
    @keyframes trazo { from { stroke-dashoffset: 1; opacity: 0; } 8% { opacity: 1; } to { stroke-dashoffset: 0; opacity: 1; } }
    @keyframes punto { from { transform: scale(0); opacity: 0; } to { transform: none; opacity: 1; } }
    /* Ya armado (lo pone el script): sin animación, el motor de Windows vuelve a dibujar el símbolo de una sola pieza.
       Mientras una pieza la conserva va en su propia capa, y en una pantalla de densidad normal sus bordes salían
       más dentados. */
    .simbolo.armado * { animation: none; stroke-dasharray: none; }

    /* El nombre se abre junto al símbolo: el ancho crece (el símbolo se hace a un lado) y las letras suben. */
    .nombre {
      font-size: calc(var(--simbolo) * 0.68); overflow: hidden; max-width: 0; padding-left: 0;
      animation: abrir 0.75s var(--ease-in-out) 1.3s both;
    }
    @keyframes abrir { to { max-width: 4.6em; padding-left: 0.32em; } }
    .nombre h1 {
      display: flex; font-family: 'Outfit', 'Hanken Grotesk', system-ui, sans-serif;
      font-size: 1em; font-weight: 800; letter-spacing: -0.025em; line-height: 1.1; white-space: nowrap;
    }
    .letra { display: inline-block; transform: translateY(110%); animation: letra 0.55s var(--ease-out) both; }
    @keyframes letra { to { transform: none; } }

    .frase {
      margin-top: 1.375rem; font-size: 1.0625rem; line-height: 1.5; color: var(--texto-suave); text-align: center;
      animation: subir 0.6s var(--ease-out) 1.95s both;
    }
    .status { width: min(22.5rem, 72vw); margin-top: 2.5rem; animation: subir 0.6s var(--ease-out) 2.1s both; }
    .track { height: 0.1875rem; background: var(--pista); border-radius: 9999px; overflow: hidden; }
    .fill {
      height: 100%; background: var(--ambar); border-radius: 9999px;
      transform: scaleX(0.04); transform-origin: left;
      /* Avanza con cada etapa real; entre etapas, un tramo lento hace que no parezca congelada. */
      transition: transform 1.4s var(--ease-out);
    }
    .status-row { margin-top: 0.75rem; text-align: center; font-size: 0.8125rem; color: var(--rotulo); font-variant-numeric: tabular-nums; }
    @keyframes subir { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }

    footer {
      display: flex; justify-content: space-between; align-items: center; gap: 16px;
      padding: 1.125rem 2rem 1.375rem;
      border-top: 1px solid var(--filete);
      font-size: 0.78125rem;
      color: var(--rotulo);
      animation: aparecer 0.8s ease 2.2s both;
    }
    footer strong { color: var(--tinta); font-weight: 600; }
    @keyframes aparecer { from { opacity: 0; } to { opacity: 1; } }
    @media (max-width: 640px) {
      .firma { --simbolo: 76px; }
      footer { flex-direction: column; gap: 4px; text-align: center; }
    }
    /* Reducir movimiento: la apertura ya terminada, sin nada que se mueva (solo la barra, sin transición larga). */
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { animation-duration: 0.01ms !important; animation-delay: 0s !important; }
      .estelas { display: none; }
      .fill { transition-duration: 0.01ms; }
    }
"""


def _fuente_css(familia: str, archivo: str) -> str:
    """@font-face con la fuente incrustada: la splash se carga sin servidor
    (y sin internet no se veía la tipografía de la app)."""
    try:
        with open(os.path.join(BUNDLE_DIR, "frontend", "fonts", archivo), "rb") as f:
            datos = base64.b64encode(f.read()).decode("ascii")
    except OSError:
        return ""
    return (f"@font-face {{ font-family: '{familia}'; font-weight: 100 900; "
            f"src: url(data:font/woff2;base64,{datos}) format('woff2'); }}\n")


_SPLASH_FUENTES = (_fuente_css("Outfit", "outfit-latin-wght-normal.woff2")
                   + _fuente_css("Hanken Grotesk", "hanken-grotesk-latin-wght-normal.woff2"))

_SPLASH_HEAD = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>C&aacute;tedra</title>
  <style>""" + _SPLASH_FUENTES + _SPLASH_STYLE + """</style>
</head>"""

_MARK_SVG = """<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#fff"
           stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
        <polyline points="14 2 14 8 20 8"/>
        <line x1="16" y1="13" x2="8" y2="13"/>
        <line x1="16" y1="17" x2="8" y2="17"/>
      </svg>"""


def _simbolo_animado(archivo: str = "logo-oscuro-grande.svg") -> str:
    """El símbolo principal del manual (frontend/img/logo-oscuro-grande.svg; en claro, logo-claro-grande.svg), con una
    clase en cada pieza para animarla:
    el cuadro, la C (que se dibuja), las tres viñetas y los tres renglones (separados para escribirse uno tras otro).
    Si el archivo falta o cambió de forma, el ícono de documento de siempre (sin animación de piezas)."""
    try:
        with open(os.path.join(BUNDLE_DIR, "frontend", "img", archivo), encoding="utf-8") as f:
            svg = f.read()
        svg = re.sub(r"<title>.*?</title>", "", svg)
        svg = re.sub(r'\s(?:width|height)="\d+"', "", svg, count=2)
        svg = svg.replace("<svg ", '<svg class="simbolo" aria-hidden="true" focusable="false" ', 1)
        svg = svg.replace("<rect ", '<rect class="s-cuadro" ', 1)
        svg = re.sub(r'<path d="(M[\d.]+ [\d.]+ A[^"]+)"', r'<path class="s-c" pathLength="1" d="\1"', svg, count=1)
        orden = iter(range(99))
        svg = re.sub(r"<circle ", lambda _m: f'<circle class="s-punto" style="animation-delay:{0.9 + next(orden) * 0.1:.2f}s" ', svg)
        m = re.search(r'<path d="(M48[^"]+)"([^>]*)/>', svg)
        if not m or svg.count('class="s-punto"') != 3 or 'class="s-c"' not in svg or 'class="s-cuadro"' not in svg:
            raise ValueError("el símbolo no tiene la forma esperada")
        renglones = "".join(f'<path class="s-renglon" style="animation-delay:{0.98 + i * 0.1:.2f}s" pathLength="1" '
                            f'd="{trozo.strip()}"{m.group(2)}/>'
                            for i, trozo in enumerate(re.findall(r"M[^M]+", m.group(1))))
        return svg.replace(m.group(0), renglones)
    except (OSError, ValueError):
        return f'<div class="mark">{_MARK_SVG}</div>'


_SIMBOLO = {"oscuro": _simbolo_animado(), "claro": _simbolo_animado("logo-claro-grande.svg")}
_NOMBRE = "".join(f'<span class="letra" style="animation-delay:{1.42 + i * 0.045:.3f}s">{c}</span>'
                  for i, c in enumerate("Cátedra"))

_FOOTER = f"""<footer>
    <span>Desarrollado por los ingenieros <strong>C&eacute;sar Gonz&aacute;lez</strong> y <strong>Vicente Urriola</strong></span>
    <span>Versi&oacute;n <strong>{APP_VERSION}</strong></span>
  </footer>"""

_SPLASH_CUERPO = f"""
<body>
  <main class="escena">
    <div class="estelas" aria-hidden="true"><i class="estela"></i><i class="estela"></i><i class="estela"></i><i class="estela"></i><i class="estela"></i></div>
    <div class="bloque">
      <div class="firma">
        @@SIMBOLO@@
        <div class="nombre"><h1 aria-label="C&aacute;tedra"><span aria-hidden="true" style="display:flex">{_NOMBRE}</span></h1></div>
      </div>
      <p class="frase">Tu espacio para gestionar tus evaluaciones</p>
      <div class="status" role="status" aria-live="polite">
        <div class="track" aria-hidden="true"><div class="fill" id="fill"></div></div>
        <p class="status-row" id="status">Iniciando&hellip;</p>
      </div>
    </div>
  </main>
  {_FOOTER}
  <script>
    // El launcher llama setStage(fracción, texto) en cada etapa real.
    window.setStage = function (f, texto) {{
      document.getElementById('fill').style.transform = 'scaleX(' + Math.max(0.04, Math.min(f, 1)) + ')';
      if (texto) document.getElementById('status').textContent = texto;
    }};
    setTimeout(function () {{ var s = document.querySelector('.simbolo'); if (s) s.classList.add('armado'); }}, 1700);
  </script>
</body>
</html>"""


def _con_tema(html: str, tema: str) -> str:
    """La página del arranque en el modo pedido («claro» u «oscuro»)."""
    return html.replace('<html lang="es">', '<html lang="es" class="claro">', 1) if tema == "claro" else html


def splash_html(tema: str = "oscuro") -> str:
    tema = "claro" if tema == "claro" else "oscuro"
    return _con_tema(_SPLASH_HEAD + _SPLASH_CUERPO.replace("@@SIMBOLO@@", _SIMBOLO[tema], 1), tema)


SPLASH_HTML = splash_html("oscuro")


def _error_html(log_path: str, causa: str = "", tema: str = "") -> str:
    """Pantalla cuando el servidor local no arranca: mismo lenguaje visual
    que la splash, con qué pasó, qué hacer y dónde está el registro."""
    import html as _html
    detalle = (f'<p class="lead" style="margin-top:12px;font-size:13px;">Detalle t&eacute;cnico: '
               f'{_html.escape(causa)}</p>') if causa else ""
    return _con_tema(_SPLASH_HEAD, tema or leer_tema()) + f"""
<body style="user-select:text;">
  <main class="aviso">
    <div class="mark" style="background:var(--error);">
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2"
           stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>
        <line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>
      </svg>
    </div>
    <h1>No se pudo iniciar C&aacute;tedra</h1>
    <p class="lead">El servidor interno de la aplicaci&oacute;n no respondi&oacute; a tiempo. Cierra esta ventana y vuelve a abrir la aplicaci&oacute;n; si sigue igual, reinicia el equipo.</p>
    {detalle}
    <p class="lead" style="margin-top:24px;font-size:13px;">Si el problema contin&uacute;a, env&iacute;a este registro al desarrollador:<br>
      <span class="ruta">{_html.escape(log_path)}</span></p>
  </main>
  {_FOOTER}
</body>
</html>"""


# ── Server helpers ──────────────────────────────────────────────────────────
_SERVIDOR_HILO = None      # hilo de uvicorn (para saber si murió antes de tiempo)
_SERVIDOR_CAUSA = ""       # resumen de por qué terminó, para mostrarlo en la ventana de error


class _RegistroLauncher(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            if record.exc_info:
                msg += "\n" + "".join(traceback.format_exception(*record.exc_info))
            _log(f"uvicorn: {msg}")
        except Exception:
            pass


def _enganchar_errores_uvicorn() -> None:
    lg = logging.getLogger("uvicorn.error")
    lg.handlers = [_RegistroLauncher()]
    lg.propagate = False
    lg.setLevel(logging.ERROR)


def _run_server():
    global _SERVIDOR_CAUSA
    try:
        _log(f"Iniciando uvicorn en {HOST}:{PORT} (BACKEND_DIR={BACKEND_DIR})")
        import uvicorn
        servidor = uvicorn.Server(uvicorn.Config("main:app", log_level="critical"))
        # log_level="critical" silencia también los errores de arranque de la
        # app (p. ej. un fallo en el lifespan). Se redirigen SOLO los errores
        # al registro del launcher, sin pasar por la salida estándar.
        _enganchar_errores_uvicorn()
        servidor.run(sockets=[_SOCK])
        # uvicorn.run() también termina "en limpio" si el arranque falla (p. ej.
        # el lifespan lanzó una excepción): sin este aviso parecería un cierre normal.
        if not servidor.started:
            _SERVIDOR_CAUSA = "el servidor terminó durante el arranque"
            _log("El servidor uvicorn terminó sin llegar a arrancar (mira las líneas anteriores).")
    except BaseException as exc:
        _SERVIDOR_CAUSA = f"{type(exc).__name__}: {str(exc)[:200]}"
        _log("EXCEPCION en _run_server:\n" + traceback.format_exc())


def _es_nuestro_servidor() -> bool:
    """Quien responde tiene que firmar un número al azar con el token de
    este arranque: otro programa no lo conoce (y el token nunca se envía)."""
    nonce = secrets.token_urlsafe(16)
    # Sin proxy: en redes de colegios/empresas urlopen mandaría 127.0.0.1 al
    # proxy del sistema y la comprobación fallaría aunque el servidor esté bien.
    with _SIN_PROXY.open(f"{URL}{seguridad.RUTA_SALUD}?n={nonce}", timeout=1) as r:
        firma = json.loads(r.read().decode("utf-8")).get("firma", "")
    return secrets.compare_digest(str(firma), seguridad.firma_salud(nonce))


def _wait_for_server(timeout: int = 90) -> bool:   # un equipo lento (antivirus revisando el instalador) tarda más de 30 s
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if _es_nuestro_servidor():
                return True
            _log("Quien responde en el puerto no es el servidor de la app.")
            return False
        except Exception:
            # Si el hilo del servidor ya murió no tiene sentido esperar el
            # resto del plazo: la causa quedó en el registro.
            if _SERVIDOR_HILO is not None and not _SERVIDOR_HILO.is_alive():
                _log("El hilo del servidor terminó antes de responder"
                     + (f" ({_SERVIDOR_CAUSA})" if _SERVIDOR_CAUSA else "") + ".")
                return False
            time.sleep(0.4)
    return False


def _autoprueba() -> int:
    """Arranca el servidor sin ventana, corre backend/autoprueba.py contra él y escribe el informe. 0 = todo bien."""
    global _SERVIDOR_HILO
    try:
        _SERVIDOR_HILO = threading.Thread(target=_run_server, daemon=True)
        _SERVIDOR_HILO.start()
        if _wait_for_server():
            import autoprueba
            informe = autoprueba.correr(URL, seguridad.TOKEN, _CARPETA_AUTOPRUEBA, APP_VERSION)
        else:
            informe = {"ok": False, "version": APP_VERSION, "pruebas": [
                {"nombre": "Arranca el servidor", "ok": False, "detalle": _SERVIDOR_CAUSA or "no respondió a tiempo"}]}
    except BaseException:  # noqa: BLE001 — que el informe diga siempre qué pasó
        informe = {"ok": False, "version": APP_VERSION, "pruebas": [
            {"nombre": "Autoprueba", "ok": False, "detalle": traceback.format_exc()[-3000:]}]}
    return _escribir_informe(informe)


def _escribir_informe(informe: dict) -> int:
    if not informe.get("ok"):
        try:
            with open(LOG_PATH, encoding="utf-8", errors="replace") as f:
                informe["registro"] = f.read()[-4000:]
        except OSError:
            pass
    with open(_INFORME_AUTOPRUEBA, "w", encoding="utf-8") as f:
        json.dump(informe, f, ensure_ascii=False, indent=1)
    return 0 if informe.get("ok") else 1


def _autoprueba_ventana() -> int:
    """Windows: abre la ventana DE VERDAD y mide lo que depende del sistema (densidad por monitor, ícono, y que la
    interfaz crezca y siga crecida al pasar de la apertura a la app). La pide scripts/probar_app_compilada.py."""
    global _SERVIDOR_HILO
    pruebas = []

    def anota(nombre: str, bien, detalle="") -> None:
        pruebas.append({"nombre": nombre, "ok": bool(bien), "detalle": "" if bien else str(detalle)})

    anota("Pide a Windows dibujar a la densidad de cada monitor", _nitidez_por_monitor(), "Windows no lo aceptó")
    try:
        import webview
        ancho, alto = _tamano_restaurado()
        ventana = webview.create_window(title="Cátedra", html=splash_html("claro"), width=ancho, height=alto,
                                        min_size=TAMANO_MINIMO, background_color=_SPLASH_FONDO_CLARO)
        escala = _Escala(ventana)
        ventana.events.resized += escala.al_cambiar

        def espera(condicion, segundos: float = 30) -> bool:
            limite = time.time() + segundos
            while time.time() < limite:
                try:
                    if condicion():
                        return True
                except Exception:  # noqa: BLE001 — la página se está cargando
                    pass
                time.sleep(0.25)
            return False

        def ancho_css() -> float:
            return float(ventana.evaluate_js("window.innerWidth"))

        def recorrido() -> None:
            global _SERVIDOR_HILO
            try:
                anota("Dibuja la apertura", espera(lambda: ventana.evaluate_js("!!document.querySelector('.simbolo')"), 60), "no cargó")
                icono = ventana.native.Icon
                anota("La ventana lleva su ícono", icono is not None and icono.Width >= 16, icono)
                base = ancho_css()
                escala.aplicar(1.5)
                anota("La interfaz crece con la pantalla", espera(lambda: abs(ancho_css() * 1.5 - base) < 4, 10),
                      f"{base} px antes y {ancho_css()} px después de pedir 1,5")
                _SERVIDOR_HILO = threading.Thread(target=_run_server, daemon=True)
                _SERVIDOR_HILO.start()
                anota("Arranca el servidor", _wait_for_server(), _SERVIDOR_CAUSA)
                ventana.load_url(f"{URL}/?tema=claro#t={seguridad.TOKEN}")
                anota("Carga la app en la ventana", espera(lambda: ventana.evaluate_js("!!document.querySelector('.inicio-opcion')"), 60), "no cargó")
                anota("y conserva el tamaño al cargarla", espera(lambda: abs(ancho_css() * 1.5 - base) < 4, 10),
                      f"{base} px antes y {ancho_css()} px en la app")
            except BaseException:  # noqa: BLE001 — que el informe diga siempre qué pasó
                anota("Recorrido de la ventana", False, traceback.format_exc()[-3000:])
            finally:
                ventana.destroy()

        webview.start(func=recorrido, private_mode=False, storage_path=os.path.join(_app_data_dir(), "ventana"),
                      icon=_icono_de_ventana() or None)
    except BaseException:  # noqa: BLE001
        anota("Abre la ventana", False, traceback.format_exc()[-3000:])
    return _escribir_informe({"ok": len(pruebas) > 5 and all(p["ok"] for p in pruebas), "version": APP_VERSION, "pruebas": pruebas})


# ── Entry point ─────────────────────────────────────────────────────────────
def main():
    if _INFORME_AUTOPRUEBA:            # sin esperar a los hilos del servidor
        con_ventana = sys.platform == "win32" and os.environ.get("CATEDRA_AUTOPRUEBA_VENTANA") == "1"
        os._exit(_autoprueba_ventana() if con_ventana else _autoprueba())
    _nitidez_por_monitor()             # antes de crear ninguna ventana
    import webview

    global _VENTANA

    tema = leer_tema()
    # El primer puerto que se usa queda para siempre (ver _abrir_socket). No se cambia si esta vez estaba ocupado:
    # se perdería lo guardado con el de siempre.
    if getattr(sys, "frozen", False) and not _PUERTO_GUARDADO and 49152 <= PORT <= 65535:
        _guardar_preferencia("puerto", PORT)
    ancho, alto = _tamano_restaurado()
    window = webview.create_window(
        title="Cátedra",
        html=splash_html(tema),
        width=ancho,
        height=alto,
        resizable=True,
        min_size=TAMANO_MINIMO,
        # Abre ocupando toda la pantalla (maximizada) desde la splash; la app
        # principal se carga en esta misma ventana, así que también. Se usa
        # maximizada y no el modo "pantalla completa" del sistema para que
        # la barra de título (cerrar, minimizar) siga visible: en Windows,
        # fullscreen no deja botón para cerrar.
        maximized=True,
        # Del color de la splash: sin destello blanco antes de que se dibuje.
        background_color=_SPLASH_FONDO_CLARO if tema == "claro" else _SPLASH_FONDO,
    )

    # Lo único que el JS de la ventana puede llamar en Python (ver arriba).
    _VENTANA = window
    window.expose(save_xml_file, open_url, guardar_tema)
    # El token va en el fragmento (#): el navegador no lo envía al servidor ni queda en registros; la página lo lee
    # y lo manda en cada petición a /api/ (ver frontend/js/api.js). El tema va en la dirección (?tema=): la app abre
    # en el mismo modo que el arranque.
    inicio = f"{URL}/?tema={tema}{'&otra=1' if _OTRA_ABIERTA else ''}#t={seguridad.TOKEN}"
    window.events.loaded += lambda: _volver_si_salio(window, inicio)
    escala = _Escala(window)
    window.events.resized += escala.al_cambiar
    window.events.moved += escala.al_cambiar          # a otro monitor: puede cambiar la densidad sin cambiar el tamaño
    if sys.platform == "darwin":
        # before_show corre en el hilo principal, con la ventana ya creada y antes de mostrarla.
        window.events.before_show += lambda: _apariencia_de_ventana(window, tema)

    def _stage(fraccion: float, texto: str) -> None:
        # Informa una etapa REAL del arranque a la splash (barra + texto).
        try:
            window.evaluate_js(f"window.setStage && window.setStage({fraccion}, {json.dumps(texto)})")
        except Exception:
            pass

    def _start_backend():
        try:
            start_time = time.time()
            _stage(0.35, "Iniciando el servidor local…")
            global _SERVIDOR_HILO
            _SERVIDOR_HILO = threading.Thread(target=_run_server, daemon=True)
            _SERVIDOR_HILO.start()
            time.sleep(0.4)
            _stage(0.7, "Cargando el conversor…")
            server_ready = _wait_for_server()

            if server_ready:
                _stage(1.0, "Listo")
            # Completa el tiempo restante hasta el mínimo antes de navegar, para
            # que la splash dure siempre lo mismo (nunca menos) sin importar si
            # el servidor respondió en 200ms o en 4 segundos.
            elapsed = time.time() - start_time
            remaining = MIN_SPLASH_SECONDS - elapsed
            # Si el servidor ya falló no hay nada que "completar": el error se muestra ya.
            if remaining > 0 and server_ready:
                time.sleep(remaining)

            escala.aplicar()           # antes de cargar la app: abre ya con su tamaño
            if server_ready:
                window.load_url(inicio)
            else:
                _log("El backend no respondio dentro del timeout.")
                window.load_html(_error_html(LOG_PATH, _SERVIDOR_CAUSA, tema), "")   # sin dirección: ver _volver_si_salio
        except Exception:
            _log("EXCEPCION en _start_backend:\n" + traceback.format_exc())

    # Sin modo privado (3.13): con él, la ventana borraba al cerrarse lo que la página guarda (el borrador de una
    # evaluación sin terminar, los ajustes de Exportar, los recorridos vistos, el tema…). Los datos de la ventana van
    # en la carpeta de datos de la app (Windows; macOS usa el almacén propio de la app en ~/Library/WebKit).
    webview.start(func=_start_backend, private_mode=False,
                  storage_path=os.path.join(_app_data_dir(), "ventana"),
                  icon=(_icono_de_ventana() or None) if sys.platform == "win32" else None)
    sys.exit(0)


if __name__ == "__main__":
    main()
