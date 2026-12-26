"""
publicar.py — publica una versión SOLO si todo está en verde (3.3; desde la 3.33, con un botón en GitHub).

Lo normal: GitHub → Actions → «Publicar una versión» → Run workflow, en la rama `colaboracion`
(.github/workflows/publicar.yml). También se puede correr en cualquier equipo con `git` y `gh`:

    python scripts/publicar.py                # comprueba todo y se detiene antes de publicar
    python scripts/publicar.py --publicar     # además crea el tag y el release

Antes: versión subida, sus notas en packaging/notas/X.Y.md, commit, push a `colaboracion` y «Todo en verde» en GitHub.
Orden (si algo falla se detiene ahí, sin tag ni release):
  1. la rama, los cambios sin commit, las notas y que no exista ya ese tag;
  2. versiones, archivos prohibidos y dependencias (scripts/verificar.py --rapido);
  3. «Todo en verde» de ESTE commit en GitHub;
  4. trae los dos instaladores que GitHub creó y probó con ese mismo commit (.github/workflows/pruebas.yml): lo que se
     publica es, byte por byte, lo que se probó. Aquí no se compila nada;
  5. huellas SHA-256 y notas del release;
  6. con --publicar: `main` en este commit (el botón la avanza; a mano se dice cómo), tag, y release con los dos
     instaladores y SHA256SUMS.txt juntos. `main` va al final: su version.json es el que anuncia la versión a las apps
     instaladas, y no debe anunciar una que todavía no se puede descargar.
Al publicarse, .github/workflows/publicacion.yml vuelve a comprobar la descarga (con el botón, lo hace él mismo).
"""

import contextlib
import io
import os
import subprocess
import sys
from pathlib import Path

import huellas_instaladores
import verificar
from verificar_release import estado_del_ci

ROOT = Path(__file__).resolve().parent.parent
RAMA = "colaboracion"
DESCARGA = ROOT / "dist-huellas"                                # ignorada por git
INSTALADORES = ("Catedra.dmg", "Catedra_Setup.exe")
# Cambian solos o son locales: no cuentan como «cambios sin commit» (CLAUDE.md: nunca commitear skills-lock.json).
IGNORAR = {"skills-lock.json"}
API = "repos/{owner}/{repo}/actions"


class Detenido(Exception):
    """Algo no está en verde: se dice qué y no se sigue."""


def _correr(*orden: str, mostrar: bool = False) -> str:
    r = subprocess.run(list(orden), cwd=ROOT, capture_output=not mostrar, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise Detenido(f"Falló «{' '.join(orden)}»" + ("" if mostrar else f": {r.stderr.strip()[:600]}"))
    return "" if mostrar else r.stdout


def paso(texto: str) -> None:
    print(f"\n── {texto}", flush=True)


def notas_de(version: str) -> Path:
    return ROOT / "packaging" / "notas" / f"{version}.md"


def cambios_sin_commit(estado: str) -> list:
    """De la salida de `git status --porcelain --untracked-files=no`, lo que impide publicar."""
    return [ln for ln in estado.splitlines() if ln.strip() and ln[3:].strip().strip('"') not in IGNORAR]


def tag_utilizable(commit_del_tag: str, sha: str, hay_release: bool) -> bool:
    """Se puede publicar si el tag no existe, o si quedó a medias (es de ESTE commit y todavía no tiene release)."""
    return not commit_del_tag or (commit_del_tag == sha and not hay_release)


def commit_del_tag(tag: str) -> str:
    """El commit al que apunta el tag, en GitHub o en este equipo ('' si no existe)."""
    remoto = _correr("git", "ls-remote", "--tags", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}").split("\n")
    pares = [ln.split("\t") for ln in remoto if "\t" in ln]
    if pares:                                       # con un tag anotado, la línea «^{}» es la del commit
        return next((s for s, ref in pares if ref.endswith("^{}")), pares[0][0])
    if _correr("git", "tag", "-l", tag).strip():
        return _correr("git", "rev-list", "-n", "1", f"refs/tags/{tag}").strip()
    return ""


def comprobar_antes(version: str, publicar: bool) -> str:
    """Pasos 1 a 3. Devuelve el commit que se va a publicar."""
    tag = f"v{version}"
    paso("1. El repositorio")
    rama = os.environ.get("GITHUB_REF_NAME") or _correr("git", "rev-parse", "--abbrev-ref", "HEAD").strip()
    if rama != RAMA:
        raise Detenido(f"Estás en «{rama}»; se publica desde «{RAMA}».")
    sucios = cambios_sin_commit(_correr("git", "status", "--porcelain", "--untracked-files=no"))
    if sucios:
        raise Detenido("Hay cambios sin commit:\n" + "\n".join(sucios))
    notas = notas_de(version)
    if not notas.is_file() or not notas.read_text(encoding="utf-8").strip():
        raise Detenido(f"Faltan las notas de la versión en {notas.relative_to(ROOT)}.")
    _correr("git", "fetch", "--tags", "origin")
    sha = _correr("git", "rev-parse", "HEAD").strip()
    previo = commit_del_tag(tag)
    hay_release = bool(previo) and subprocess.run(["gh", "release", "view", tag], cwd=ROOT, capture_output=True).returncode == 0
    if not tag_utilizable(previo, sha, hay_release):
        motivo = f"El tag {tag} ya existe" + (" y tiene release" if hay_release else " en otro commit") + ": sube el número de versión."
        if publicar:
            raise Detenido(motivo)
        print(f"   AVISO (solo se está ensayando): {motivo}")
    print(f"   rama {rama}, commit {sha[:7]}, versión {version}")

    paso("2. Coherencia (scripts/verificar.py --rapido)")
    if verificar.main(["--rapido", "--tag", tag]):
        raise Detenido("La verificación no está en verde.")

    paso("3. GitHub: CI de este commit")
    if _correr("git", "rev-parse", f"origin/{RAMA}").strip() != sha:
        raise Detenido(f"origin/{RAMA} no está en {sha[:7]}: sube el commit y espera «Todo en verde».")
    ci = estado_del_ci(sha)
    if ci:
        raise Detenido(ci)
    print("   «Todo en verde»")
    return sha


def avanzar_main(sha: str) -> None:
    """Lleva `main` a este commit, sin mezclar. Lo hace el botón: un push de GitHub Actions no vuelve a correr el CI. A
    mano sí lo correría, y habría que esperarlo antes de publicar; por eso ahí solo se dice cómo."""
    if _correr("git", "rev-parse", "origin/main").strip() == sha:
        return
    if subprocess.run(["git", "merge-base", "--is-ancestor", "origin/main", sha], cwd=ROOT).returncode:
        raise Detenido(f"main tiene cambios que no están en {RAMA}: intégralos antes de publicar.")
    como = f"   git push origin {RAMA}:main\ny, con «Todo en verde» también ahí, vuelve a publicar."
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise Detenido(f"origin/main no está en {sha[:7]}. Avánzala:\n{como}")
    try:
        _correr("git", "push", "origin", f"{sha}:refs/heads/main")
    except Detenido as exc:                         # GitHub no deja que una acción suba cambios de .github/workflows/
        raise Detenido(f"GitHub no dejó avanzar main ({exc}).\nHazlo desde tu equipo:\n{como}") from exc
    print("   main avanzada a este commit")


def traer_instaladores(sha: str) -> list:
    """Descarga los instaladores que GitHub creó con ESTE commit. Solo de un push a este repositorio: el run de un pull
    request compila otra cosa (la mezcla con main) y puede venir de cualquiera."""
    paso("4. Los instaladores que GitHub creó y probó")
    runs = _correr("gh", "api", f"{API}/runs?head_sha={sha}&event=push&status=success&per_page=50",
                   "--jq", '.workflow_runs[] | select(.path == ".github/workflows/pruebas.yml") | .id').split()
    for run in runs:
        filas = _correr("gh", "api", f"{API}/runs/{run}/artifacts", "--jq",
                        '.artifacts[] | select(.expired | not) | "\\(.name) \\(.id) \\(.digest)"').splitlines()
        guardados = {f[0]: f[1:] for f in (ln.split() for ln in filas) if len(f) == 3}
        if all(n in guardados for n in INSTALADORES):
            break
    else:
        raise Detenido(f"GitHub no tiene los dos instaladores del commit {sha[:7]} (se guardan 30 días): vuelve a correr «Pruebas».")
    DESCARGA.mkdir(exist_ok=True)
    rutas = []
    for nombre in INSTALADORES:
        ident, huella = guardados[nombre]
        ruta = DESCARGA / nombre
        with ruta.open("wb") as f:
            bajado = subprocess.run(["gh", "api", f"{API}/artifacts/{ident}/zip"], cwd=ROOT, stdout=f, stderr=subprocess.PIPE)
        if bajado.returncode or huella != f"sha256:{huellas_instaladores.sha256(ruta)}":
            ruta.unlink()
            raise Detenido(f"{nombre} no se descargó bien de GitHub: su huella no es la del run {run}.")
        print(f"   {nombre}, {ruta.stat().st_size / 1024 / 1024:.1f} MB, del run {run}")
        rutas.append(ruta)
    return rutas


def notas_con_huellas(notas: Path, instaladores: list) -> Path:
    paso("5. Huellas y notas")
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        codigo = huellas_instaladores.main([str(r) for r in instaladores])
    if codigo:
        raise Detenido(salida.getvalue())
    bloque = salida.getvalue().split("\n→ ")[0].strip()
    completas = DESCARGA / "notas.md"
    completas.write_text(notas.read_text(encoding="utf-8").strip() + "\n\n" + bloque + "\n", encoding="utf-8")
    print(f"   {completas.relative_to(ROOT)}")
    return completas


def main(argv: list) -> int:
    publicar = "--publicar" in argv
    if [a for a in argv if a != "--publicar"]:
        print(__doc__)
        return 2
    try:
        version = verificar.versiones()["backend/config.py"]
        tag = f"v{version}"
        # Con el botón se escribe la versión: así nadie publica otra, ni publica sin querer.
        pedida = os.environ.get("VERSION_PEDIDA", version).strip().lstrip("v")
        if pedida != version:
            raise Detenido(f"Pediste publicar la {pedida} y el código dice {version}.")
        sha = comprobar_antes(version, publicar)
        instaladores = traer_instaladores(sha)
        completas = notas_con_huellas(notas_de(version), instaladores)
        if not publicar:
            print(f"\nEnsayo terminado: no se publicó nada. Para publicar {tag}, el mismo comando con --publicar.")
            return 0
        paso(f"6. Publicar {tag}")
        avanzar_main(sha)
        if not _correr("git", "tag", "-l", tag).strip():       # puede venir de un intento anterior
            _correr("git", "tag", "-a", tag, sha, "-m", f"Cátedra {tag}")
        _correr("git", "push", "origin", f"refs/tags/{tag}")
        _correr("gh", "release", "create", tag, *map(str, instaladores), str(DESCARGA / "SHA256SUMS.txt"),
                "--title", f"Cátedra {tag}", "--notes-file", str(completas), "--verify-tag", "--latest", mostrar=True)
        print(f"\nPublicado {tag}.")
        return 0
    except Detenido as exc:
        print(f"\nDETENIDO: {exc}\nNo se publicó nada más allá de lo que se indica arriba.")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print("::error title=No se publicó::" + str(exc).replace("%", "%25").replace("\n", "%0A"))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
