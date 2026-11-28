"""
verificar_release.py — ¿el release publicado es el que se probó? (3.3)

    python scripts/verificar_release.py v3.3

Comprueba, contra GitHub: que el tag dice la misma versión que el código, que su commit está en main y pasó
«Todo en verde», que version.json de main anuncia esa versión (de él lee «Buscar actualizaciones»), que el release
trae los instaladores y que cada uno coincide con SHA256SUMS.txt. Un instalador de Windows que aún no se subió es
un aviso, no un fallo. Lo corre .github/workflows/publicacion.yml al publicar o editar un release.

Necesita `git`, `gh` con sesión (en Actions, GH_TOKEN) y descarga los instaladores a una carpeta temporal.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import verificar
from huellas_instaladores import sha256

ROOT = Path(__file__).resolve().parent.parent
CONTROL_CI = "Todo en verde"


def _correr(*orden: str) -> str:
    r = subprocess.run(list(orden), cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    if r.returncode:
        raise RuntimeError(f"{' '.join(orden[:3])}: {r.stderr.strip()[:400]}")
    return r.stdout


def juicio_del_ci(estados: list, sha: str) -> str:
    """'' si TODAS las «Todo en verde» del commit salieron bien (hay una por cada run: la del PR, la de main…)."""
    if not estados:
        return f"El commit {sha[:7]} no tiene la comprobación «{CONTROL_CI}»: súbelo y espera al CI."
    if any(e != "success" for e in estados):
        return f"«{CONTROL_CI}» del commit {sha[:7]} no está en verde en todos sus runs: {', '.join(estados)}. Espera o arregla."
    return ""


def estado_del_ci(sha: str) -> str:
    """'' si el commit tiene «Todo en verde» con éxito; si no, qué le pasa."""
    salida = _correr("gh", "api", f"repos/{{owner}}/{{repo}}/commits/{sha}/check-runs?per_page=100",
                     "--jq", f'.check_runs[] | select(.name == "{CONTROL_CI}") | .conclusion // .status')
    return juicio_del_ci(salida.split(), sha)


def huellas_mal(carpeta: Path) -> list:
    """Compara cada instalador descargado con SHA256SUMS.txt."""
    sumas = carpeta / "SHA256SUMS.txt"
    if not sumas.is_file():
        return ["El release no trae SHA256SUMS.txt."]
    esperadas = {}
    for linea in sumas.read_text(encoding="utf-8").splitlines():
        m = re.match(r"([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", linea)
        if m:
            esperadas[m.group(2)] = m.group(1).lower()
    mal = []
    instaladores = [p for p in carpeta.iterdir() if p.suffix.lower() in (".dmg", ".exe")]
    for ruta in instaladores:
        if ruta.name not in esperadas:
            mal.append(f"{ruta.name} no aparece en SHA256SUMS.txt.")
        elif sha256(ruta) != esperadas[ruta.name]:
            mal.append(f"{ruta.name} NO coincide con su huella: lo que se descarga no es lo que se midió.")
    mal += [f"SHA256SUMS.txt habla de {n}, que no está en el release." for n in esperadas
            if n not in {p.name for p in instaladores}]
    return mal


def version_anunciada() -> str:
    """La que anuncia version.json en main. De main se lee SOLO ese archivo, el único de ruta fija (de ahí lo leen las
    apps instaladas): el run de un release usa el código de su tag y main puede haber cambiado de carpetas después."""
    return json.loads(_correr("git", "show", "origin/main:version.json").lstrip("\ufeff")).get("version", "")


def revisar(tag: str) -> tuple:
    """(fallos, avisos)."""
    fallos, avisos = [], []
    if not re.fullmatch(r"v\d+\.\d+(\.\d+)?", tag):
        return [f"«{tag}» no es un tag de versión (v3.3)."], []
    sha = _correr("git", "rev-list", "-n", "1", f"refs/tags/{tag}").strip()
    fallos += verificar.problemas_de_version(verificar.versiones(lambda r: _correr("git", "show", f"{sha}:{r}")), tag)
    if subprocess.run(["git", "merge-base", "--is-ancestor", sha, "origin/main"], cwd=ROOT).returncode:
        fallos.append(f"El commit del tag ({sha[:7]}) no está en main.")
    ci = estado_del_ci(sha)
    if ci:
        fallos.append(ci)

    release = json.loads(_correr("gh", "release", "view", tag, "--json", "assets,isDraft"))
    nombres = [a["name"] for a in release["assets"]]
    if release["isDraft"]:
        fallos.append("El release está en borrador: nadie puede descargarlo.")
    if "Catedra.dmg" not in nombres:
        fallos.append("Falta Catedra.dmg en el release.")
    if "Catedra_Setup.exe" not in nombres:
        avisos.append("Windows pendiente: el release aún no trae Catedra_Setup.exe.")
    ultimo = _correr("gh", "api", "repos/{owner}/{repo}/releases/latest", "--jq", ".tag_name").strip()
    anunciada = version_anunciada()
    if ultimo == tag and f"v{anunciada}" != tag:
        fallos.append(f"version.json en main anuncia la {anunciada} y el último release es {tag}: «Buscar actualizaciones» dirá otra cosa.")
    with tempfile.TemporaryDirectory() as carpeta:
        _correr("gh", "release", "download", tag, "-D", carpeta)
        fallos += huellas_mal(Path(carpeta))
    return fallos, avisos


def main(argv: list) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    tag = argv[0]
    try:
        fallos, avisos = revisar(tag)
    except Exception as exc:  # noqa: BLE001 — no poder comprobar también es un fallo
        fallos, avisos = [f"No se pudo comprobar: {exc}"], []
    en_github = os.environ.get("GITHUB_ACTIONS") == "true"
    for texto in avisos:
        print(f"  aviso  {texto}")
        if en_github:
            print(f"::warning title=Release {tag}::{texto}")
    for texto in fallos:
        print(f"  FALLA  {texto}")
        if en_github:
            print(f"::error title=Release {tag}::{texto}")
    titulo = f"❌ El release {tag} tiene {len(fallos)} problema(s)" if fallos else f"✅ El release {tag} es el que se probó"
    print("\n" + titulo)
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        with open(destino, "a", encoding="utf-8") as f:
            f.write(f"### {titulo}\n\n" + "".join(f"- ❌ {t}\n" for t in fallos) + "".join(f"- ⚠️ {t}\n" for t in avisos))
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
