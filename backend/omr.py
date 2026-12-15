"""
omr.py — la hoja de respuestas que se corrige con la cámara del celular (3.17).

Lo que el papel y el celular tienen que saber igual:

  - lo FIJO de la hoja (milímetros desde la esquina de arriba a la izquierda): cuatro marcas negras en las esquinas, dos
    más chicas a media altura en los costados (con ellas el celular comprueba que las cuatro son de verdad las esquinas) y
    una tira de código (qué papel impreso, qué versión y qué hoja es). La misma cuenta está escrita en JavaScript en
    `docs/corregir/disposicion.js`; `tests/test_omr_movil.py` comprueba que las dos den las mismas posiciones;
  - lo VARIABLE: la hoja de respuestas sale con el diseño de siempre (encabezado, logos, partes) y las burbujas caen
    donde el diseño las pone. Al dibujarla se anota dónde quedó cada fila (`exportar_pdf._Dibujante.posiciones`) y
    esas posiciones viajan en el enlace: el celular lee donde está el papel, no donde «debería» estar;
  - el ENLACE del código QR: las claves y las posiciones de cada versión, empaquetadas con deflate y base64 (van en el
    fragmento «#» de la dirección, que el navegador nunca envía a ningún servidor).

No dibuja nada ni sabe de PDF.
"""

import base64
import hashlib
import json
import zlib
from typing import Any, Dict, List, Sequence, Tuple

# ── Geometría fija (mm) ───────────────────────────────────────────────────────
INSET = 12.0            # de la orilla del papel al borde de cada marca (las impresoras de casa no llegan al borde)
MARCA = 8.0             # lado de cada marca de esquina
MARCA_LATERAL = 5.0     # lado de las dos marcas de los costados (a media altura, a la altura de las esquinas)
MARGEN = 22.0           # margen mínimo del contenido de la hoja: deja libres las marcas y la tira (a 12–20 mm de la orilla)
MAX_LETRAS = 26         # burbujas por fila
RADIO_BURBUJA = 6.6 * 25.4 / 72      # lo que dibuja la hoja (6,6 pt), en mm
CELDA = 3.4             # paso de cada celda de la tira de código
CELDA_LADO = 3.0
CELDAS = 30             # sincronía (3) + identificador del papel (12) + versión (4) + hoja (3) + comprobación (8)
SINCRONIA = (1, 0, 1)
MAX_VERSIONES = 12
MAX_HOJAS = 8
MAX_ID = 4096
VERSION_ENLACE = 3

# ── Cuadrícula de la cédula (3.20) ────────────────────────────────────────────
# En la primera hoja, columnas verticales: una de letras y las cifras de provincia, tomo y asiento. En las
# siguientes, cuatro filas horizontales con las 4 últimas cifras del asiento, para no mezclar estudiantes.
# Los mismos valores están en `docs/corregir/disposicion.js`.
CED_LETRAS = ("PE", "E", "N", "AV", "PI")
CED_CAMPOS = (2, 4, 6)              # cifras de provincia, tomo y asiento
CED_ULTIMAS = 4
CED_PASO_PT = 18                    # entre burbujas, en las dos direcciones (deja sitio para medir el papel)

PAPELES_MM = {"carta": (215.9, 279.4), "legal": (215.9, 355.6), "a4": (210.0, 297.0)}


def centros_de_marcas(ancho: float, alto: float) -> List[Tuple[float, float]]:
    """Centros de las cuatro marcas, en este orden: arriba-izquierda, arriba-derecha, abajo-derecha, abajo-izquierda."""
    d = INSET + MARCA / 2
    return [(d, d), (ancho - d, d), (ancho - d, alto - d), (d, alto - d)]


def centros_laterales(ancho: float, alto: float) -> List[Tuple[float, float]]:
    """Centros de las dos marcas de los costados: izquierda y derecha."""
    d = INSET + MARCA / 2
    return [(d, alto / 2), (ancho - d, alto / 2)]


def tira_x0(ancho: float) -> float:
    return (ancho - CELDAS * CELDA) / 2


TIRA_Y = INSET + MARCA / 2      # la tira va a la altura de las marcas de arriba


def _crc8(bits: Sequence[int]) -> int:
    """CRC-8 (polinomio 0x07) de una lista de bits: detecta cualquier celda mal leída y casi cualquier combinación."""
    r = 0
    for bit in bits:
        r ^= bit << 7
        r = ((r << 1) ^ 0x07 if r & 0x80 else r << 1) & 0xFF
    return r


def codigo(examen: int, version: int, hoja: int) -> List[int]:
    """Los 30 bits de la tira: sincronía, identificador del papel (12), versión (4), hoja (3) y comprobación (8)."""
    if not (0 <= examen < MAX_ID and 0 <= version < 16 and 0 <= hoja < MAX_HOJAS):
        raise ValueError("código fuera de rango")
    datos: List[int] = []
    for valor, n in ((examen, 12), (version, 4), (hoja, 3)):
        datos += [(valor >> k) & 1 for k in range(n - 1, -1, -1)]
    chk = _crc8(datos)
    return list(SINCRONIA) + datos + [(chk >> k) & 1 for k in range(7, -1, -1)]


def centro_de_burbuja(pos: Sequence[int], j: int) -> Tuple[float, float]:
    """El centro (mm) de la burbuja `j` de una fila del enlace: `pos` = [hoja, x, y, paso], con x e y de la primera
    burbuja en décimas de milímetro y el paso entre burbujas en centésimas. Es la misma cuenta que `centroDeBurbuja` en
    `docs/corregir/disposicion.js`."""
    return pos[1] / 10 + j * pos[3] / 100, pos[2] / 10


# ── Enlace del código QR ──────────────────────────────────────────────────────
def _cent(x: float) -> int:
    return int(round(x * 100))


def id_de_papel(papel: str, filas: Sequence[Any], posiciones: Dict[str, List[int]], rejillas: Sequence[Sequence[int]] = ()) -> int:
    """El identificador de UNA versión impresa (0 a 4095): sale solo de lo que quedó EN EL PAPEL —cada fila de burbujas
    con sus letras, lo que se lee junto a ellas (`huella`: enunciado y opciones en el orden impreso) y dónde cayó—. Si
    después de imprimir cambia cualquiera de esas cosas, deja de coincidir y el celular avisa en vez de calificar mal.
    La clave y los puntos NO entran: corregir una respuesta equivocada en Cátedra, o aceptar una segunda, y volver a
    escanear el código sirve para las hojas ya impresas."""
    return _huella_corta([papel, [[f.etiqueta, "".join(f.letras), f.huella, posiciones[f.etiqueta]] for f in filas]], rejillas)


def ids_anteriores(papel: str, filas: Sequence[Any], posiciones: Dict[str, List[int]], rejillas: Sequence[Sequence[int]] = ()) -> List[int]:
    """Los identificadores que una Cátedra de la 3.17 a la 3.24 pudo haber impreso en esta misma hoja. Aquellos sí
    contaban si cada fila era de una o de varias correctas: se prueba como está la clave ahora y con todas de una (lo
    que tenía una hoja impresa antes de aceptar una segunda respuesta)."""
    salida: List[int] = []
    for multiple in (None, False):
        con = _huella_corta([papel, [[f.etiqueta, "".join(f.letras), bool(f.multiple) if multiple is None else multiple,
                                      f.huella, posiciones[f.etiqueta]] for f in filas]], rejillas)
        if con not in salida:
            salida.append(con)
    return salida


def _huella_corta(lo_impreso: list, rejillas: Sequence[Sequence[int]]) -> int:
    if rejillas:                    # sin cuadrícula de cédula no se añade nada
        lo_impreso.append(list(rejillas))
    crudo = json.dumps(lo_impreso, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
    return int.from_bytes(hashlib.sha256(crudo).digest()[:2], "big") % MAX_ID


def empaquetar_enlace(titulo: str, papel: str, versiones: List[Dict[str, Any]]) -> Dict[str, Any]:
    """`versiones`: [{"etiqueta": «A», "id": 0–4095, "filas": [{letras, correctas, pts, etiqueta, multiple, pos, q}], "manual": puntos,
    "anteriores": [ids]}]. `pos` = [hoja, x, y, paso] de la primera burbuja de la fila, en décimas de milímetro. `q` es la
    pregunta en el examen completo: con varias versiones viaja para que el teléfono las junte.
    Devuelve {"datos": texto para el «#» de la dirección, "bytes": su largo}."""
    varias = len(versiones) > 1
    cuerpo = {
        "v": VERSION_ENLACE, "t": titulo[:80], "pp": papel,
        "ver": [{"e": v["etiqueta"][:20], "i": v["id"],
                 "f": [[f["letras"], f["correctas"], _cent(f["pts"]), f["etiqueta"], 1 if f["multiple"] else 0, *f["pos"]] for f in v["filas"]],
                 "m": _cent(v.get("manual", 0.0)),
                 **({"c": v["cedula"]} if v.get("cedula") else {}),
                 **({"w": [[str(n), _cent(p)] for n, p in v["escritas"]]} if v.get("escritas") else {}),
                 **({"a": anteriores} if (anteriores := [x for x in v.get("anteriores", ()) if x != v["id"]]) else {}),
                 **({"alt": v["alterna"]} if v.get("alterna") else {}),
                 **({"q": [f["q"] for f in v["filas"]]} if varias else {})} for v in versiones],
    }
    return _comprimir(cuerpo)


def _comprimir(cuerpo: Dict[str, Any]) -> Dict[str, Any]:
    crudo = json.dumps(cuerpo, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    zip_ = comp.compress(crudo) + comp.flush()
    texto = base64.urlsafe_b64encode(zip_).decode("ascii").rstrip("=")
    return {"datos": texto, "bytes": len(texto)}


def empaquetar_grupo(grupo: str, materia: str, clave: str, estudiantes: Sequence[Tuple[str, str, str]],
                     parte: int = 1, partes: int = 1) -> Dict[str, Any]:
    """La lista de un grupo para el teléfono (otro «#g=» en la dirección). `estudiantes`: (cédula canónica, «APELLIDOS,
    NOMBRES», correo o ""). Los dominios de los correos van una sola vez. Una lista que no cabe en un código va en
    `partes`: el teléfono las junta por `clave`."""
    dominios: List[str] = []
    filas = []
    for cedula, nombre, correo in estudiantes:
        usuario, _, dominio = correo.partition("@")
        if dominio and dominio not in dominios:
            dominios.append(dominio)
        filas.append([cedula, nombre[:120], usuario[:80], dominios.index(dominio) if dominio else -1])
    return _comprimir({"v": 1, "g": grupo[:80], "m": materia[:80], "k": clave, "i": parte, "n": partes,
                       "d": dominios, "e": filas})


def desempaquetar_enlace(texto: str) -> Dict[str, Any]:
    """Lo contrario de `empaquetar_enlace` (lo usan las pruebas; el celular hace lo mismo en JavaScript)."""
    relleno = "=" * (-len(texto) % 4)
    return json.loads(zlib.decompress(base64.urlsafe_b64decode(texto + relleno), -15).decode("utf-8"))


def version_de_hoja(hoja: Any, etiqueta: str, posiciones: Dict[str, List[int]]) -> Dict[str, Any]:
    """Lo que el enlace lleva de una versión: sus filas (letras, correctas, puntos, dónde están) y lo que se califica a
    mano. `hoja` es la `HojaCorregible` del plan y `posiciones` lo que midió el dibujante."""
    return {"etiqueta": etiqueta, "id": hoja.examen, "manual": hoja.manual, "cedula": hoja.rejillas, "escritas": hoja.escritas,
            "anteriores": ids_anteriores(hoja.papel, hoja.filas, posiciones, hoja.rejillas),
            "filas": [{"letras": "".join(f.letras), "correctas": "".join(f.correctas), "pts": f.pts,
                       "etiqueta": f.etiqueta, "multiple": f.multiple, "pos": posiciones[f.etiqueta], "q": f.q or f.etiqueta}
                      for f in hoja.filas]}


def anadir_alterna(version: Dict[str, Any], hoja: Any, posiciones: Dict[str, List[int]]) -> None:
    """A la versión del enlace le añade dónde quedaban las burbujas de la otra forma en que pudo imprimirse (`hoja` y
    `posiciones`: la medida como si todas fueran de una sola correcta), si difiere. El celular la usa cuando la tira de
    la hoja dice uno de sus identificadores."""
    f = [posiciones[fila["etiqueta"]] for fila in version["filas"]]
    if f == [fila["pos"] for fila in version["filas"]] and hoja.rejillas == version["cedula"]:
        return
    ids = [hoja.examen, *ids_anteriores(hoja.papel, hoja.filas, posiciones, hoja.rejillas)]
    version["alterna"] = {"a": list(dict.fromkeys(ids)), "f": f,
                          **({"c": hoja.rejillas} if hoja.rejillas != version["cedula"] else {})}


# ── Cuánto vale lo que marca el estudiante ────────────────────────────────────
def puntaje_de_fila(correctas: Sequence[str], marcadas: Sequence[str], pts: float) -> float:
    """Una correcta: todo o nada (dos marcas = 0). Varias correctas: cada marca de más y cada correcta que falta
    restan una de las `k` partes; la nota no baja de 0 (el criterio del docente, 11-dic-2026)."""
    c, m = set(correctas), set(marcadas)
    if not c:
        return 0.0
    if len(c) == 1:
        return pts if m == c else 0.0
    fallos = len(m - c) + len(c - m)
    return round(pts * max(0.0, (len(c) - fallos) / len(c)), 4)
