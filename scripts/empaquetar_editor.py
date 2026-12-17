"""
empaquetar_editor.py — vuelve a generar el motor del editor de preguntas (frontend/js/vendor/).

La interfaz no tiene paso de compilación: ProseMirror se publica en muchos módulos de npm y aquí se juntan UNA vez en
un solo archivo (con esbuild), que se guarda en el repositorio. MathLive se copia tal cual (ya viene en un archivo).

Uso (necesita Node y npm; descarga de npm en una carpeta temporal que se borra al terminar):
    python3 scripts/empaquetar_editor.py
    python3 scripts/empaquetar_editor.py --node-modules /ruta/node_modules    (ya descargados: no usa la red)

Versiones FIJADAS: cambiarlas es una decisión (hay que volver a probar el editor y regenerar los avisos de terceros).
Los archivos salen como .js aunque sean módulos: en algunos Windows «.mjs» se sirve como texto y no se puede importar.
"""

import argparse
import hashlib
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
VENDOR = RAIZ / "frontend" / "js" / "vendor"

PAQUETES = {
    "prosemirror-model": "1.25.13", "prosemirror-view": "1.44.4", "prosemirror-state": "1.4.4",
    "prosemirror-transform": "1.13.0", "prosemirror-tables": "1.8.5", "prosemirror-history": "1.5.3",
    "prosemirror-commands": "1.7.2", "prosemirror-keymap": "1.2.3", "orderedmap": "2.1.1",
    "rope-sequence": "1.3.4", "w3c-keyname": "2.2.8", "mathlive": "0.111.4",
}
HERRAMIENTAS = {"esbuild": "0.28.2"}

# Solo lo que el editor usa: lo demás no entra en el archivo.
ENTRADA = """
export { Schema, DOMParser, DOMSerializer, Fragment, Slice } from 'prosemirror-model';
export { EditorState, Plugin, PluginKey, TextSelection, NodeSelection, Selection, AllSelection } from 'prosemirror-state';
export { EditorView, Decoration, DecorationSet } from 'prosemirror-view';
export { findWrapping, liftTarget, canSplit, canJoin } from 'prosemirror-transform';
export { history, undo, redo, undoDepth, redoDepth, closeHistory } from 'prosemirror-history';
export { baseKeymap, toggleMark, setBlockType, chainCommands, exitCode, newlineInCode, createParagraphNear,
         liftEmptyBlock, splitBlock, joinBackward, selectAll, lift } from 'prosemirror-commands';
export { keymap } from 'prosemirror-keymap';
export { tableNodes, tableEditing, goToNextCell, addRowAfter, addRowBefore, addColumnAfter, addColumnBefore,
         deleteRow, deleteColumn, deleteTable, isInTable, toggleHeaderRow, fixTables, CellSelection, selectedRect } from 'prosemirror-tables';
"""


def _correr(*orden, **opciones):
    subprocess.run([str(o) for o in orden], check=True, **opciones)


def _binario_de_esbuild(modulos: Path) -> Path:
    sistema = {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()]
    maquina = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "AMD64": "x64"}[platform.machine()]
    carpeta = modulos / "@esbuild" / f"{sistema}-{maquina}"
    return carpeta / ("esbuild.exe" if sistema == "win32" else "bin/esbuild")


def empaquetar(modulos: Path, temporal: Path) -> None:
    entrada = temporal / "entrada.js"
    entrada.write_text(ENTRADA, encoding="utf-8")
    destino = VENDOR / "prosemirror"
    destino.mkdir(parents=True, exist_ok=True)
    cabecera = ("/* ProseMirror (MIT) empaquetado por scripts/empaquetar_editor.py — no editar a mano. "
                + ", ".join(f"{n} {v}" for n, v in PAQUETES.items() if n != "mathlive") + " */")
    _correr(_binario_de_esbuild(modulos), entrada, "--bundle", "--format=esm", "--minify", "--charset=utf8",
            "--target=safari15,chrome100", "--legal-comments=none", f"--banner:js={cabecera}",
            f"--outfile={destino / 'prosemirror.js'}", env={"NODE_PATH": str(modulos), "PATH": "/usr/bin:/bin"})
    licencias = []
    for nombre in PAQUETES:
        if nombre == "mathlive":
            continue
        ficheros = sorted((modulos / nombre).glob("LICENSE*"))
        licencias.append(f"== {nombre} {PAQUETES[nombre]} ==\n\n" + ficheros[0].read_text(encoding="utf-8").strip())
    (destino / "LICENSE-prosemirror.txt").write_text("\n\n".join(licencias) + "\n", encoding="utf-8")

    ml = VENDOR / "mathlive"
    ml.mkdir(parents=True, exist_ok=True)
    # Las fuentes de MathLive son las mismas de KaTeX (ya en vendor/katex/fonts) y los sonidos no se usan.
    for fuente in sorted((modulos / "mathlive" / "fonts").glob("*.woff2")):
        ya = VENDOR / "katex" / "fonts" / fuente.name
        if not ya.is_file() or ya.read_bytes() != fuente.read_bytes():
            sys.exit(f"La fuente {fuente.name} de MathLive ya no coincide con la de KaTeX: hay que copiarla aparte.")
    shutil.copyfile(modulos / "mathlive" / "mathlive.min.mjs", ml / "mathlive.js")
    shutil.copyfile(modulos / "mathlive" / "LICENSE.txt", ml / "LICENSE-mathlive.txt")

    for f in (destino / "prosemirror.js", ml / "mathlive.js"):
        print(f"{f.relative_to(RAIZ)}  {f.stat().st_size} bytes  SHA-256 {hashlib.sha256(f.read_bytes()).hexdigest()[:16]}…")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--node-modules", type=Path, help="carpeta node_modules ya descargada (no usa la red)")
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        temporal = Path(tmp)
        modulos = args.node_modules
        if not modulos:
            (temporal / "npm").mkdir()
            (temporal / "npm" / "package.json").write_text('{"name":"motor","private":true}', encoding="utf-8")
            _correr("npm", "install", "--ignore-scripts", "--no-audit", "--no-fund", "--save-exact",
                    *[f"{n}@{v}" for n, v in {**PAQUETES, **HERRAMIENTAS}.items()], cwd=temporal / "npm")
            modulos = temporal / "npm" / "node_modules"
        empaquetar(modulos.resolve(), temporal)


if __name__ == "__main__":
    main()
