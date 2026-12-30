"""
test_identidad.py — la interfaz sigue el manual de identidad: colores de los dos modos, contraste y logo (3.5).

    PYTHONUTF8=1 backend/venv/bin/python tests/test_identidad.py

Los colores y el logo del manual viven en scripts/generar_manual_identidad.py; aquí se comparan con lo que usa la
aplicación (frontend/css/base.css, frontend/img y launcher.py). Sin red, sin navegador y sin datos de nadie.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import generar_manual_identidad as manual  # noqa: E402

FRONT = ROOT / "frontend"
CSS = (FRONT / "css" / "base.css").read_text(encoding="utf-8")
HTML = (FRONT / "index.html").read_text(encoding="utf-8")

fallas = []


def ok(cond, texto):
    print(("  ok   " if cond else "  FALLA ") + texto)
    if not cond:
        fallas.append(texto)


def bloque(selector: str) -> dict:
    """Las variables de color declaradas en el bloque `selector { … }` de base.css."""
    inicio = CSS.index("\n" + selector + " {")
    cuerpo = CSS[inicio:CSS.index("\n}", inicio)]
    return {k: v.strip().lower() for k, v in re.findall(r"(--color-[a-z-]+):\s*([^;]+);", cuerpo)}


OSCURO = bloque(":root")                                   # el tema oscuro es la base…
CLARO = {**OSCURO, **bloque('[data-theme="light"]')}       # …y el claro la sustituye


def del_manual(paleta: str) -> dict:
    return {nombre: color.lower() for nombre, color, _uso in manual.PALETAS[paleta]}


print("1. Los colores de cada modo son los del manual")
interfaz, estados, oscuro, tipos = (del_manual(p) for p in ("interfaz", "estados", "oscuro", "tipos"))
ESPERADO_CLARO = {
    "bg": interfaz["Fondo"], "surface": interfaz["Superficie"], "border": interfaz["Borde"], "border-campo": interfaz["Borde de campo"], "text": interfaz["Tinta"],
    "text-muted": interfaz["Pizarra"], "primary": interfaz["Azul Cátedra"], "cta": interfaz["Azul Cátedra"],
    "accent": interfaz["Azul de acento"], "success": estados["Éxito"], "warning": estados["Aviso"],
    "error": estados["Error"], "cta-success": estados["Verde de acción"], "header": interfaz["Superficie"],
    "brand": del_manual("marca")["Azul marino Cátedra"],
}
ESPERADO_OSCURO = {
    "bg": oscuro["Fondo"], "surface": oscuro["Superficie"], "surface-card": oscuro["Superficie"],
    "surface-modal": oscuro["Superficie"], "header": oscuro["Superficie"], "text": oscuro["Texto"],
    "text-muted": oscuro["Texto suave"], "accent": oscuro["Azul señal"], "border-campo": oscuro["Borde de campo"], "success": oscuro["Éxito"],
    "warning": oscuro["Aviso"], "error": oscuro["Error"], "brand": oscuro["Texto"],
}
TIPOS = {"mc": "Selección múltiple", "tf": "Verdadero o falso", "mt": "Emparejamiento", "cl": "Completar",
         "es": "Desarrollo", "sa": "Respuesta corta", "nu": "Numérica"}
ESPERADO_CLARO.update({k: tipos[n] for k, n in TIPOS.items()})
for modo, tema, esperado in (("claro", CLARO, ESPERADO_CLARO), ("oscuro", OSCURO, ESPERADO_OSCURO)):
    distintos = {k: (tema.get(f"--color-{k}", "")[:7], v) for k, v in esperado.items() if tema.get(f"--color-{k}", "")[:7] != v}
    ok(not distintos, f"modo {modo}: {len(esperado)} colores como en el manual {distintos or ''}")


def rgba(valor: str):
    if valor.startswith("#"):
        return tuple(int(valor[i:i + 2], 16) for i in (1, 3, 5)) + (1.0,)
    p = [float(x) for x in re.findall(r"[\d.]+", valor.split("/*")[0])]
    return (p[0], p[1], p[2], p[3] if len(p) > 3 else 1.0)


def sobre(frente, fondo):
    return "#" + "".join(f"{round(frente[i] * frente[3] + fondo[i] * (1 - frente[3])):02x}" for i in range(3))


print("2. El texto se lee en los dos modos (4,5:1, manual «Contraste y accesibilidad»)")
for modo, tema in (("claro", CLARO), ("oscuro", OSCURO)):
    color = lambda nombre: rgba(tema[f"--color-{nombre}"])                                  # noqa: B023
    superficie = color("surface")
    opaco = lambda nombre: sobre(color(nombre), superficie)                                 # noqa: B023
    pares = [(t, f) for t in ("text", "text-muted", "text-subtle", "accent") for f in ("bg", "surface")]
    pares += [(t, f) for t in ("success", "warning", "error") for f in ("surface", f"{t}-bg")]
    pares += [(t, f"{t}-bg") for t in TIPOS] + [("brand", "header")]
    bajos = []
    for texto, fondo in pares:
        razon = manual.contraste(opaco(texto), opaco(fondo))
        if razon < 4.5:
            bajos.append(f"{texto} sobre {fondo}: {razon:.2f}")
    ok(not bajos, f"modo {modo}: {len(pares)} combinaciones {bajos or ''}")
    blanco = [c for c in ("cta", "cta-success") if manual.contraste("#ffffff", opaco(c)) < 4.5]
    ok(not blanco, f"modo {modo}: texto blanco sobre los botones {blanco or ''}")

print("2b. El contorno de un campo se ve (3:1, WCAG 1.4.11)")
for modo, tema in (("claro", CLARO), ("oscuro", OSCURO)):
    bajos = {f: round(manual.contraste(sobre(rgba(tema["--color-border-campo"]), rgba(tema["--color-surface"])), sobre(rgba(tema[f"--color-{f}"]), rgba(tema["--color-surface"]))), 2)
             for f in ("bg", "surface")}
    ok(min(bajos.values()) >= 3, f"modo {modo}: contorno sobre fondo y superficie {bajos}")

print("3. El logo de cada modo")


def logo(nombre: str) -> str:
    return (FRONT / "img" / nombre).read_text(encoding="utf-8")


for modo, variante in (("claro", "claro"), ("oscuro", "principal")):
    ok(logo(f"logo-{modo}-grande.svg") == manual.logo_svg(variante), f"logo-{modo}-grande.svg es la versión «{variante}» del manual")
    pequeno = manual.logo_svg(variante).replace('r="2.7"', 'r="3.4"').replace('stroke-width="4.5"', 'stroke-width="5.6"')
    ok(logo(f"logo-{modo}.svg") == pequeno, f"logo-{modo}.svg: la misma, con viñetas y renglones gruesos (48 px o menos)")
    for nombre, clase in ((f"logo-{modo}.svg", f"logo-img solo-{modo}"), (f"logo-{modo}-grande.svg", f"solo-{modo}")):
        ok(re.search(rf'<img src="img/{nombre}" class="{clase}"', HTML) is not None, f"index.html muestra {nombre} solo en modo {modo}")
ok(re.search(r'html\[data-theme="light"\] \.solo-oscuro,\s*html\[data-theme="dark"\] \.solo-claro \{ display: none; \}', CSS) is not None,
   "base.css esconde el logo del otro modo")
# Desde el 4-dic-2026 el arranque es una apertura animada sobre azul marino: arma el símbolo PRINCIPAL pieza a pieza.
sys.path.insert(0, str(ROOT))
import launcher  # noqa: E402
_svg = re.search(r'<svg class="simbolo".*?</svg>', launcher.SPLASH_HTML, re.S)
ok(_svg is not None and '"logo-oscuro-grande.svg"' in (ROOT / "launcher.py").read_text(encoding="utf-8"),
   "la pantalla de arranque (azul marino) arma el símbolo principal")
_limpio = lambda t: re.sub(r'\s(?:class|style|pathLength|aria-hidden|focusable)="[^"]*"', "", t)
_principal = manual.logo_svg("principal")
ok(_svg is not None and all(_limpio(x) in _limpio(_svg.group(0)) for x in re.findall(r"<(?:rect|circle)[^>]*/>", _principal))
   and 'stroke="#fbbf24"' in _svg.group(0), "con el cuadro, la C ámbar y las viñetas del manual")
# Abre en el modo con que se cerró la app (4-dic-2026): en claro, el símbolo «claro» del manual sobre el fondo claro.
_claro = launcher.splash_html("claro")
_svg_claro = re.search(r'<svg class="simbolo".*?</svg>', _claro, re.S)
ok('<html lang="es" class="claro">' in _claro and launcher._SPLASH_FONDO_CLARO.lower() in CSS.lower(),
   "en modo claro, la apertura usa el fondo claro de la app")
ok(_svg_claro is not None and all(_limpio(x) in _limpio(_svg_claro.group(0))
                                  for x in re.findall(r"<(?:rect|circle)[^>]*/>", manual.logo_svg("claro"))),
   "y arma el símbolo «claro» del manual")
ok('class="claro"' not in launcher.SPLASH_HTML and "Tu espacio para gestionar tus evaluaciones</p>" in launcher.SPLASH_HTML,
   "en oscuro, sin la clase; el subtítulo es solo «Tu espacio para gestionar tus evaluaciones»")
import tempfile  # noqa: E402
with tempfile.TemporaryDirectory() as _dir:
    _antes = launcher._app_data_dir
    launcher._app_data_dir = lambda: _dir
    try:
        ok(launcher.leer_tema() == "claro", "sin nada guardado, abre en claro")
        ok(launcher.guardar_tema("oscuro") and launcher.leer_tema() == "oscuro", "guarda y recuerda el modo oscuro")
        ok(not launcher.guardar_tema("../x") and launcher.leer_tema() == "oscuro", "rechaza cualquier otro valor")
        Path(_dir, "preferencias.json").write_text("{dañado", encoding="utf-8")
        ok(launcher.leer_tema() == "claro", "con el archivo dañado, claro")
    finally:
        launcher._app_data_dir = _antes

print("4. La página no pide archivos que no existen")
pedidos = re.findall(r'(?:src|href)="((?:css|js|img|fonts)/[^"#?]+)"', HTML)
faltan = [r for r in pedidos if not (FRONT / r).is_file()]
ok(len(pedidos) > 8 and not faltan, f"{len(pedidos)} archivos de index.html {faltan or ''}")

print()
print("TODO OK" if not fallas else f"{len(fallas)} FALLA(S)")
sys.exit(1 if fallas else 0)
