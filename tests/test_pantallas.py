"""
test_pantallas.py — la app se ve bien en cualquier monitor: escala de la interfaz, ventana, apertura e íconos.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_pantallas.py

Sin abrir ventanas (la de verdad la mide la app compilada en Windows: launcher._autoprueba_ventana). No toca los datos
de nadie: HOME va a una carpeta temporal antes de importar el lanzador.
"""

import atexit
import io
import os
import re
import shutil
import struct
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = tempfile.mkdtemp(prefix="pantallas ñ ")
atexit.register(shutil.rmtree, TMP, True)
os.environ["HOME"] = os.environ["LOCALAPPDATA"] = TMP
os.environ.pop("XDG_DATA_HOME", None)
sys.path[:0] = [str(ROOT), str(ROOT / "backend"), str(ROOT / "scripts")]

from PIL import IcoImagePlugin, ImageChops, ImageStat  # noqa: E402

import generar_iconos  # noqa: E402
import launcher  # noqa: E402

launcher.LOG_PATH = os.path.join(TMP, "launcher_error.log")
fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


print("1. Cuánto crece la interfaz en cada pantalla")
for ancho, alto, esperada, que in (
        (1920, 1009, 1.0, "1920 × 1080: como estaba"), (1366, 690, 1.0, "un portátil pequeño: no se encoge"),
        (500, 480, 1.0, "la ventana mínima"), (2560, 1369, 1.33, "2560 × 1440"), (3840, 2080, 2.0, "4K al 100 %"),
        (3440, 1369, 1.36, "ultrapanorámico: manda el alto"), (2560, 1009, 1.0, "21:9 bajo"), (1440, 2489, 1.0, "vertical"),
        (7680, 4249, 2.0, "8K: tope de 2"), (0, 0, 1.0, "minimizada"), (float("nan"), 900, 1.0, "sin medida"),
        (None, None, 1.0, "sin medida")):
    ok(launcher.escala_para(ancho, alto) == esperada, f"{ancho} × {alto} → {esperada} ({que})")
pasos = [launcher.escala_para(a, 2000) for a in range(1900, 3900, 7)]
ok(pasos == sorted(pasos) and all(a / launcher.escala_para(a, 9999) > 1919.9 for a in range(1920, 3841, 7)),
   "crece de forma pareja y la página nunca ve menos de 1920 px")

print("2. La escala se pone cuando cambia la ventana, no a cada rato")


class Ventana:
    uid = "x"


e = launcher._Escala(Ventana())
puestas = []
for medida in ((1920, 1009), (2560, 1369), (2560, 1369), (0, 0), (160, 28), (1920, 1009)):
    e._poner(*medida, 0, puestas.append)
ok(puestas == [1.33, 1.0], f"solo al cambiar; minimizada se deja como estaba {puestas}")
for _ in range(2):
    e._poner(1920, 1009, 1.5, puestas.append)
ok(puestas[2:] == [1.5], "la autoprueba puede pedir una fija")
try:
    e._poner(2560, 1369, 0, lambda escala: 1 / 0)
except ZeroDivisionError:
    pass
e._poner(2560, 1369, 0, puestas.append)
ok(puestas[-1] == 1.33 and e.puesta == 1.33, "si el motor falla una vez, se vuelve a intentar al siguiente cambio")
veces = []
e = launcher._Escala(Ventana())
e.aplicar = lambda fija=0.0: veces.append(fija)
e.al_cambiar(2560, 1369)
ok(not veces and e._reloj is None, "durante la apertura no se toca (se ajusta sola)")
e._lista = True
for _ in range(25):
    e.al_cambiar(2560, 1369)
limite = time.time() + 5
while not veces and time.time() < limite:
    time.sleep(0.02)
time.sleep(0.2)
ok(len(veces) == 1, f"al estirar la ventana se aplica una sola vez, cuando se queda quieta ({len(veces)})")
e = launcher._Escala(Ventana())                       # sin ventana de verdad, el motor falla…
e.aplicar()
ok(e.puesta == 1.0, "si el motor no puede, la app sigue sin zoom y sin lanzar un error")

print("3. El tamaño de la ventana sin maximizar cabe en la pantalla")
for util in ((1366, 728), (1093, 542), (1920, 1040), (2560, 1400), (3840, 2120), (800, 500)):
    an, al = launcher._tamano_restaurado(util)
    ok(launcher.TAMANO_MINIMO[0] <= an <= max(util[0], 500) and launcher.TAMANO_MINIMO[1] <= al <= max(util[1], 480), f"{util} → {an} × {al}")
_area, launcher._area_util = launcher._area_util, lambda: 1 / 0
ok(launcher._tamano_restaurado() == (800, 750), "si no se puede medir la pantalla, el tamaño de siempre")
launcher._area_util = _area
if sys.platform != "win32":
    ok(launcher._nitidez_por_monitor() is False, "fuera de Windows no se toca la densidad")

print("4. La apertura crece con la pantalla y termina nítida")
for tema in ("claro", "oscuro"):
    h = launcher.splash_html(tema)
    ok("--simbolo: clamp(112px," in h and "font-size: clamp(16px," in h, f"{tema}: el símbolo y la letra salen del tamaño de la ventana")
    ok(re.search(r"\.simbolo\.armado \*\s*\{[^}]*animation: none", h) is not None and "classList.add('armado')" in h,
       f"{tema}: al terminar, suelta las animaciones (en Windows dejaban los bordes con dientes)")

print("5. El ícono de Windows trae todos los tamaños")
TAMANOS = [16, 20, 24, 28, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256]
for ruta in ("assets/Icon.ico", "packaging/windows/assets/Icon.ico"):
    crudo = (ROOT / ruta).read_bytes()
    ico = IcoImagePlugin.IcoFile(io.BytesIO(crudo))
    ok(sorted(t[0] for t in ico.sizes()) == TAMANOS, f"{ruta}: {len(TAMANOS)} tamaños, del 100 al 200 %")
    distinto = max(max(ImageStat.Stat(ImageChops.difference(ico.getimage((t, t)).convert("RGBA"), generar_iconos.dibujar(t))).mean) for t in TAMANOS)
    ok(distinto < 2, f"{ruta}: es el que dibuja scripts/generar_iconos.py")
    entradas = [struct.unpack("<BBBBHHII", crudo[6 + 16 * k:22 + 16 * k]) for k in range(len(TAMANOS))]
    ok(all((crudo[x[7]:x[7] + 4] == b"\x89PNG") == ((x[0] or 256) > 64) for x in entradas),
       "hasta 64 px en el formato clásico (algunas partes de Windows no leen un PNG dentro del .ico)")
for t in (16, 20, 24):
    im = generar_iconos.dibujar(t)
    blancas = [y for y in range(t) if sum(im.getpixel((x, y))[:3] == (255, 255, 255) for x in range(t)) >= 2]
    grupos = sum(1 for i, y in enumerate(blancas) if i == 0 or y > blancas[i - 1] + 1)
    ok(grupos == 3, f"a {t} px se distinguen los tres renglones ({blancas})")
launcher_ico = launcher._icono_de_ventana()
ok(launcher_ico.endswith("Icon.ico") and os.path.isfile(launcher_ico), "la ventana encuentra su ícono")
construir = (ROOT / "packaging/windows/build.py").read_text(encoding="utf-8")
ok('"assets/Icon.ico;."' in construir, "y el instalador lo lleva")

print("6. Los anchos salen de una sola parte")
css = {n: (ROOT / "frontend/css" / n).read_text(encoding="utf-8") for n in ("base.css", "componentes.css", "editor.css")}
sueltos = [f"{n}: {m.group(0)}" for n in ("componentes.css", "editor.css")
           for m in re.finditer(r"\b(?:860|1100|1280|430)px", re.sub(r"/\*.*?\*/|@media[^{]*", "", css[n], flags=re.S))]
ok(not sueltos, f"ninguna pantalla escribe su ancho a mano {sueltos or ''}")
px = lambda bloque, nombre: int(re.search(rf"--ancho-{nombre}:\s*(\d+)px", bloque).group(1))
ancha = css["base.css"][css["base.css"].index("@media (min-width: 2200px)"):]
for nombre, bloque in (("normal", css["base.css"]), ("muy ancha", ancha)):
    ok(px(bloque, "app") - px(bloque, "columna") == 240, f"{nombre}: la columna del editor más su panel mide lo mismo que las demás pantallas")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
