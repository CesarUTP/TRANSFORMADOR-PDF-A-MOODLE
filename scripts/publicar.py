"""
publicar.py — publica una versión SOLO si todo está en verde (3.3). Se corre en el Mac.

    python scripts/publicar.py --notas notas.md              # comprueba y compila; se detiene antes de publicar
    python scripts/publicar.py --notas notas.md --publicar   # además crea el tag y el release

Antes: versión subida, commit, push a `colaboracion`, «Todo en verde» en GitHub y `main` avanzado a ese commit.
Orden (si algo falla se detiene ahí, sin tag ni release):
  1. la rama, los cambios sin commit y que no exista ya ese tag;
  2. versiones, archivos prohibidos y dependencias (scripts/verificar.py --rapido);
  3. «Todo en verde» de ESTE commit en GitHub, y que `main` esté en él;
  4. compila el .dmg y pide a la app DEL .dmg que se compruebe sola (scripts/probar_app_compilada.py); trae el
     instalador de Windows que GitHub creó, instaló y probó con ese mismo commit (.github/workflows/pruebas.yml);
  5. huellas SHA-256 y notas del release;
  6. con --publicar: tag, push del tag y release con los dos instaladores y SHA256SUMS.txt juntos.
Al publicarse, .github/workflows/publicacion.yml vuelve a comprobar la descarga.
"""

import contextlib
import difflib
import io
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import huellas_instaladores
import verificar
from verificar_release import estado_del_ci

ROOT = Path(__file__).resolve().parent.parent
MAC = ROOT / "packaging" / "macos"
DMG = MAC / "dist" / "Catedra.dmg"
EXE = ROOT / "packaging" / "windows" / "Output" / "Catedra_Setup.exe"
RAMA = "colaboracion"
# Cambian solos o son locales: no cuentan como «cambios sin commit» (CLAUDE.md: nunca commitear skills-lock.json).
IGNORAR = {"skills-lock.json"}
AVISOS = Path("frontend") / "legal" / "avisos-terceros.txt"     # el versionado; la compilación genera el suyo


class Detenido(Exception):
    """Algo no está en verde: se dice qué y no se sigue."""


def _correr(*orden: str, cwd: Path = ROOT, mostrar: bool = False) -> str:
    r = subprocess.run(list(orden), cwd=cwd, capture_output=not mostrar, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise Detenido(f"Falló «{' '.join(orden)}»" + ("" if mostrar else f": {r.stderr.strip()[:600]}"))
    return "" if mostrar else r.stdout


def paso(texto: str) -> None:
    print(f"\n── {texto}", flush=True)


def cambios_sin_commit(estado: str) -> list:
    """De la salida de `git status --porcelain --untracked-files=no`, lo que impide publicar."""
    return [ln for ln in estado.splitlines() if ln.strip() and ln[3:].strip().strip('"') not in IGNORAR]


def solo_cambia_la_fecha(diferencia: str) -> bool:
    """¿En un `git diff -U0` de los avisos solo cambia la fecha de la línea «Generado el AAAA-MM-DD…»?
    Cualquier otra línea (una versión de una librería, una licencia) es un cambio de verdad."""
    def cambiadas(signo: str) -> list:
        return [ln[1:] for ln in diferencia.splitlines() if ln.startswith(signo) and not ln.startswith(signo * 3)]
    antes, despues = cambiadas("-"), cambiadas("+")
    if not all(ln.startswith("Generado el ") for ln in antes + despues):
        return False
    sin_fecha = lambda lineas: [re.sub(r"\d{4}-\d{2}-\d{2}", "FECHA", ln) for ln in lineas]
    return sin_fecha(antes) == sin_fecha(despues)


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


def comprobar_antes(tag: str) -> str:
    """Pasos 1 a 3. Devuelve el commit que se va a publicar."""
    paso("1. El repositorio")
    rama = _correr("git", "rev-parse", "--abbrev-ref", "HEAD").strip()
    if rama != RAMA:
        raise Detenido(f"Estás en «{rama}»; se publica desde «{RAMA}».")
    sucios = cambios_sin_commit(_correr("git", "status", "--porcelain", "--untracked-files=no"))
    if sucios:
        raise Detenido("Hay cambios sin commit:\n" + "\n".join(sucios))
    _correr("git", "fetch", "--tags", "origin")
    sha = _correr("git", "rev-parse", "HEAD").strip()
    previo = commit_del_tag(tag)
    hay_release = bool(previo) and subprocess.run(["gh", "release", "view", tag], cwd=ROOT, capture_output=True).returncode == 0
    if not tag_utilizable(previo, sha, hay_release):
        raise Detenido(f"El tag {tag} ya existe" + (" y tiene release" if hay_release else " en otro commit")
                       + ": sube el número de versión.")
    print(f"   rama {rama}, commit {sha[:7]}, tag {tag} " + ("a medias (se retoma)" if previo else "libre"))

    paso("2. Coherencia (scripts/verificar.py --rapido)")
    if verificar.main(["--rapido", "--tag", tag]):
        raise Detenido("La verificación no está en verde.")

    paso("3. GitHub: CI de este commit y main")
    for rama_remota in (f"origin/{RAMA}", "origin/main"):
        if _correr("git", "rev-parse", rama_remota).strip() != sha:
            raise Detenido(f"{rama_remota} no está en {sha[:7]}. Sube el commit, espera «Todo en verde» y avanza main:\n"
                           f"   git push origin {RAMA}\n   git push origin {RAMA}:main")
    ci = estado_del_ci(sha)
    if ci:
        raise Detenido(ci)
    print("   «Todo en verde» y main al día")
    return sha


def compilar_y_probar() -> None:
    paso("4. Compilar el .dmg (varios minutos)")
    inicio = time.time()
    # build_mac.sh termina con 1 por su «Presiona Enter» final: lo que cuenta es que el .dmg sea nuevo.
    subprocess.run(["bash", "build_mac.sh"], cwd=MAC, stdin=subprocess.DEVNULL)
    if not DMG.is_file() or DMG.stat().st_mtime < inicio:
        raise Detenido("No se generó un .dmg nuevo: mira los mensajes de la compilación.")
    paso("4b. La app DEL .dmg se comprueba sola")
    with tempfile.TemporaryDirectory() as montaje:
        _correr("hdiutil", "attach", str(DMG), "-nobrowse", "-readonly", "-mountpoint", montaje)
        try:
            app = Path(montaje) / "Catedra.app"
            _correr("codesign", "--verify", "--deep", "--strict", str(app))
            _correr(sys.executable, "scripts/probar_app_compilada.py", str(app / "Contents" / "MacOS" / "Catedra"), mostrar=True)
        finally:
            subprocess.run(["hdiutil", "detach", montaje, "-force"], capture_output=True)
    # En dist/ solo queda el .dmg.
    for sobra in ("Catedra.app", "Catedra"):
        shutil.rmtree(MAC / "dist" / sobra, ignore_errors=True)
    (MAC / "dist" / ".DS_Store").unlink(missing_ok=True)
    avisos_cambiados(ROOT / AVISOS, MAC / "preparado" / AVISOS)


def traer_windows(sha: str) -> None:
    """Descarga el Catedra_Setup.exe que GitHub creó con ESTE commit. Solo de un push a este repositorio: el run de un
    pull request compila otra cosa (la mezcla con main) y puede venir de cualquiera."""
    paso("4c. El instalador de Windows (el que creó y probó GitHub)")
    api = "repos/{owner}/{repo}/actions"
    runs = _correr("gh", "api", f"{api}/runs?head_sha={sha}&event=push&status=success&per_page=50",
                   "--jq", '.workflow_runs[] | select(.path == ".github/workflows/pruebas.yml") | .id').split()
    for run in runs:
        guardado = _correr("gh", "api", f"{api}/runs/{run}/artifacts", "--jq",
                           f'.artifacts[] | select(.name == "{EXE.name}" and (.expired | not)) | "\\(.id) \\(.digest)"').split()
        if len(guardado) == 2:
            break
    else:
        raise Detenido(f"GitHub no tiene {EXE.name} del commit {sha[:7]} (se guarda 30 días): vuelve a correr «Pruebas».")
    EXE.parent.mkdir(parents=True, exist_ok=True)
    with EXE.open("wb") as f:
        bajado = subprocess.run(["gh", "api", f"{api}/artifacts/{guardado[0]}/zip"], cwd=ROOT, stdout=f, stderr=subprocess.PIPE)
    huella = huellas_instaladores.sha256(EXE)
    if bajado.returncode or guardado[1] != f"sha256:{huella}":
        EXE.unlink()
        raise Detenido(f"{EXE.name} no se descargó bien de GitHub: su huella no es la del run {run}.")
    print(f"   {EXE.name}, {EXE.stat().st_size / 1024 / 1024:.1f} MB, del run {run}")


def avisos_cambiados(versionado: Path, generado: Path) -> None:
    """Los avisos de terceros que entraron en la app tienen que ser los del repositorio (salvo la fecha)."""
    lineas = [r.read_text(encoding="utf-8").splitlines() for r in (versionado, generado)]
    diferencia = "\n".join(difflib.unified_diff(lineas[0], lineas[1], lineterm="", n=0))
    if diferencia and not solo_cambia_la_fecha(diferencia):
        raise Detenido(f"La compilación cambió los avisos de terceros: copia {generado} sobre {versionado}, "
                       "haz commit y vuelve a empezar.")


def notas_con_huellas(notas: Path) -> Path:
    paso("5. Huellas y notas")
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        codigo = huellas_instaladores.main([str(DMG), str(EXE)])
    if codigo:
        raise Detenido(salida.getvalue())
    bloque = salida.getvalue().split("\n→ ")[0].strip()
    completas = ROOT / "dist-huellas" / "notas.md"
    completas.write_text(notas.read_text(encoding="utf-8").strip() + "\n\n" + bloque + "\n", encoding="utf-8")
    print(f"   {completas.relative_to(ROOT)}")
    return completas


def main(argv: list) -> int:
    if "--notas" not in argv or argv.index("--notas") + 1 >= len(argv):
        print(__doc__)
        return 2
    notas = Path(argv[argv.index("--notas") + 1]).resolve()
    publicar = "--publicar" in argv
    try:
        if sys.platform != "darwin":
            raise Detenido("Se publica desde el Mac (aquí se compila el .dmg).")
        if not notas.is_file() or not notas.read_text(encoding="utf-8").strip():
            raise Detenido(f"No hay notas del release en {notas}.")
        version = verificar.versiones()["backend/config.py"]
        tag = f"v{version}"
        sha = comprobar_antes(tag)
        compilar_y_probar()
        traer_windows(sha)
        completas = notas_con_huellas(notas)
        if not publicar:
            print(f"\nTodo en verde. Para publicar {tag}: python scripts/publicar.py --notas {notas} --publicar")
            return 0
        paso(f"6. Publicar {tag}")
        if not _correr("git", "tag", "-l", tag).strip():       # puede venir de un intento anterior
            _correr("git", "tag", "-a", tag, sha, "-m", f"Cátedra {tag}")
        _correr("git", "push", "origin", f"refs/tags/{tag}")
        _correr("gh", "release", "create", tag, str(DMG), str(EXE), str(ROOT / "dist-huellas" / "SHA256SUMS.txt"),
                "--title", f"Cátedra {tag}", "--notes-file", str(completas), "--verify-tag", "--latest", mostrar=True)
        print(f"\nPublicado {tag}. Mira que el workflow «Publicación» salga en verde.")
        return 0
    except Detenido as exc:
        print(f"\nDETENIDO: {exc}\nNo se publicó nada más allá de lo que se indica arriba.")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
