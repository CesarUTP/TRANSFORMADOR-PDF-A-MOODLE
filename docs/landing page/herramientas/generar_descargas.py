"""
generar_descargas.py — escribe en descargar.html la versión vigente y la lista de versiones, desde versiones.json.

    python3 "docs/landing page/herramientas/generar_descargas.py"               reescribe descargar.html
    python3 "docs/landing page/herramientas/generar_descargas.py" --github      antes pide a GitHub (gh) tamaños y huellas
    python3 "docs/landing page/herramientas/generar_descargas.py" --comprobar   sale con 1 si la página no está al día

Al publicar una versión: agregarla arriba en versiones.json (version, fecha y cambios en una o dos frases, sin detallar fallos
de seguridad) y correr con --github. Si se olvida, app.js muestra igual la última de GitHub como vigente.
"""

import json
import re
import subprocess
import sys
from html import escape
from pathlib import Path

PAGINA = Path(__file__).resolve().parents[1]
DATOS, HTML = PAGINA / "versiones.json", PAGINA / "descargar.html"
REPO = "CesarUTP/TRANSFORMADOR-PDF-A-MOODLE"
SISTEMAS = {"mac": ("macOS", "Catedra.dmg", "Mac con chip Apple (M1 o posterior)"),
            "win": ("Windows", "Catedra_Setup.exe", "Windows 10 u 11")}
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
ICONO = '<svg class="icono" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m0 0-5-5m5 5 5-5M5 21h14"/></svg>'


def desde_github(versiones: list) -> None:
    for v in versiones:
        r = subprocess.run(["gh", "release", "view", f"v{v['version']}", "--repo", REPO, "--json", "assets"], capture_output=True, text=True, check=True)
        assets = {a["name"]: a for a in json.loads(r.stdout)["assets"]}
        for clave, (_, archivo, _) in SISTEMAS.items():
            a = assets.get(archivo)
            v[clave] = {"bytes": a["size"], "sha256": a["digest"].removeprefix("sha256:")} if a else None
    DATOS.write_text("[\n" + ",\n".join("  " + json.dumps(v, ensure_ascii=False) for v in versiones) + "\n]\n", encoding="utf-8")


def fecha(texto: str) -> str:
    a, m, d = texto.split("-")
    return f"{int(d)} de {MESES[int(m) - 1]} de {a}"


def enlace(v: dict, clave: str) -> str:
    return f"https://github.com/{REPO}/releases/download/v{v['version']}/{SISTEMAS[clave][1]}"


def mb(v: dict, clave: str) -> str:
    return f"{round(v[clave]['bytes'] / 1e6)} MB"


def vigente(v: dict) -> str:
    fichas = ""
    for clave, (nombre, _, requisito) in SISTEMAS.items():
        fichas += f"""
            <div class="instalador" data-sistema="{clave}">
              <h2>{nombre}</h2>
              <p>{requisito}</p>
              <a class="boton boton--contorno" href="{enlace(v, clave)}" data-v-enlace="{clave}">{ICONO}<span>Descargar para {nombre}</span></a>
              <p class="descarga__meta" data-v-mb="{clave}">{mb(v, clave)}</p>
            </div>""" if v[clave] else ""
    return f"""
        <div class="solo-escritorio">
          <p class="entradilla">Versión <span data-v-numero>{v['version']}</span>, la vigente. Publicada el <span data-v-fecha>{fecha(v['fecha'])}</span>.</p>
          <div class="instaladores">{fichas}
          </div>
        </div>
        """


def lista(versiones: list) -> str:
    filas = ""
    for i, v in enumerate(versiones):
        botones = huellas = ""
        for clave, (nombre, archivo, _) in SISTEMAS.items():
            if v[clave]:
                botones += f'<a class="boton boton--blanco boton--chico" href="{enlace(v, clave)}" aria-label="Descargar la versión {v["version"]} para {nombre}">{nombre} <span>{mb(v, clave)}</span></a>'
                huellas += (f'<p><span>{archivo}</span><code>{v[clave]["sha256"]}</code>'
                            f'<button type="button" class="boton boton--blanco boton--chico" data-copiar="{v[clave]["sha256"]}" aria-label="Copiar la huella de {archivo}, versión {v["version"]}">Copiar</button></p>')
            else:
                botones += f'<span class="sin-instalador">Sin instalador para {nombre}</span>'
        marca = ' <span class="etiqueta" data-etiqueta-vigente>Vigente</span>' if i == 0 else ""
        filas += f"""
          <li>
            <div class="version__texto">
              <h3>{v['version']}{marca}</h3>
              <p class="version__fecha">{fecha(v['fecha'])}</p>
            </div>
            <p class="version__cambios">{escape(v['cambios'], quote=False)}</p>
            <div class="version__botones">{botones}</div>
            <details class="huella"><summary>Huella SHA-256</summary>{huellas}</details>
          </li>"""
    return f"""
        <ol class="versiones">{filas}
        </ol>
        <p class="sr-only" role="status" data-copiado></p>
        """


def pagina(versiones: list, html: str) -> str:
    for nombre, texto in (("vigente", vigente(versiones[0])), ("lista", lista(versiones))):
        html, n = re.subn(rf"(<!-- {nombre}:inicio -->).*?(<!-- {nombre}:fin -->)", lambda m, t=texto: m[1] + t + m[2], html, flags=re.S)
        assert n == 1, f"descargar.html no tiene las marcas «{nombre}»"
    return html


if __name__ == "__main__":
    datos = json.loads(DATOS.read_text(encoding="utf-8"))
    if "--github" in sys.argv:
        desde_github(datos)
    actual = HTML.read_text(encoding="utf-8")
    nueva = pagina(datos, actual)
    if "--comprobar" in sys.argv:
        print("descargar.html al día" if nueva == actual else "descargar.html NO está al día: corre generar_descargas.py")
        sys.exit(nueva != actual)
    HTML.write_text(nueva, encoding="utf-8")
    print(f"descargar.html: {len(datos)} versiones; vigente, la {datos[0]['version']}")
