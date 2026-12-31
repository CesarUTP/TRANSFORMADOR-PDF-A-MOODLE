"""
ordenar.py — preguntas de «Ordenar» (3.35): cómo se lee, se guarda y se imprime el orden correcto.

    data        {"stem": …, "items": {"a": "Telofase", "b": "Profase", …}}     los elementos, como están en el documento
    answer_key  {"type": "ordering", "answer": "b; d; a; c", "orden": ["b", "d", "a", "c"]}

`leer_orden` es la ÚNICA lectura de una clave escrita («b, d, a, c», «bdac», «1-b 2-d», «Profase → Metafase», «3, 1, 4, 2»,
«Telofase: 3»). Una clave puede leerse de dos maneras («2-4-3-1» con los elementos numerados: ¿el primero es el 2, o el 1 va en
el lugar 2?): se juntan todas las lecturas posibles y solo vale si dicen lo mismo. Nunca se elige una al azar.

Módulo plano, sin dependencias de la app: lo usan el modelo, el lector del TXT, el del documento y el de la IA.
"""

import hashlib
import re
import unicodedata
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

LETRAS = "abcdefghijklmnopqrstuvwxyz"
MAX_ELEMENTOS = len(LETRAS)
MIN_ELEMENTOS = 2


class Lectura(NamedTuple):
    orden: Optional[List[int]]      # posiciones (base 0) de los elementos, en su orden correcto; None si no se sabe
    dudosa: bool = False            # la clave se puede leer de más de una manera y no dicen lo mismo


# ── Textos ──────────────────────────────────────────────────────────────────

def normal(texto: str) -> str:
    """Para comparar: sin mayúsculas, tildes, espacios de más ni la puntuación de los extremos."""
    sin = "".join(c for c in unicodedata.normalize("NFD", str(texto or "").casefold()) if not unicodedata.combining(c))
    return " ".join(sin.split()).strip(" .,;:")


_FLECHAS = ("→", "⇒", "⟶", "➔", "➜", "➡", "↦", "⟹", "\\rightarrow", "\\longrightarrow", "\\Rightarrow", "\\to ", "-->", "->", "=>", "›", "»")
_ORDINAL = re.compile(r"(?<=\d)(?:[ºª°]|\.[ºª°]|(?:er|ro|ero|do|to|mo|vo|no)\b)", re.I)
_ROTULO_CLAVE = re.compile(r"^(?:el )?(?:orden|secuencia|respuesta|clave|sol|solucion|rpta|r)(?: (?:correcto|correcta))?(?: (?:es|de los elementos))? ?[:.=] ?")


def _plana(clave: str) -> str:
    """La clave en un renglón, en minúsculas y sin tildes, con toda flecha como «>»."""
    t = str(clave or "")
    for f in _FLECHAS:
        t = t.replace(f, " > ")
    t = _ORDINAL.sub("", t.replace("$", " "))
    t = "".join(c for c in unicodedata.normalize("NFD", t.casefold()) if not unicodedata.combining(c))
    return " ".join(t.split())


# Lo que puede quedar en la clave al quitar los textos de los elementos: separadores, números y rótulos de una letra.
_RESTO = re.compile(r"[\d\W_]*(?:\b(?:[a-z]|luego|despues|primero|finalmente|por ultimo)\b[\d\W_]*)*")
_ENLACES = re.compile(r"\b(?:luego|despues|primero|finalmente|por ultimo|sigue|seguido de)\b")
_PIEZA = re.compile(r"[a-z]+|\d+")


def _por_textos(clave: str, textos: Sequence[str]) -> Optional[List[int]]:
    """La clave escribe los elementos: valen en el orden en que aparecen, o el del número que lleva cada uno."""
    if not all(textos):
        return None
    puestos: List[Tuple[int, int, int]] = []
    libre = clave
    for i in sorted(range(len(textos)), key=lambda k: -len(textos[k])):         # «meiosis ii» antes que «meiosis i»
        hallado = [m for m in re.finditer(r"(?<!\w)" + re.escape(textos[i]) + r"(?!\w)", libre)]
        if len(hallado) != 1:
            return None
        a, b = hallado[0].span()
        libre = libre[:a] + "\0" * (b - a) + libre[b:]
        puestos.append((a, b, i))
    puestos.sort()
    if len(libre) > 5_000 or not _RESTO.fullmatch(" ".join(libre.replace("\0", " ").split())):
        return None
    en_orden = [i for _, _, i in puestos]
    numeros = [(m.start(), int(m.group())) for m in re.finditer(r"\d+", libre)]
    if not numeros:
        return en_orden
    if sorted(n for _, n in numeros) != list(range(1, len(textos) + 1)):
        return None
    if [n for _, n in numeros] == sorted(n for _, n in numeros):
        return en_orden                                                             # «1. Profase 2. Metafase»
    # Cada elemento con su lugar: el número va siempre delante, o siempre detrás.
    delante = numeros[0][0] < puestos[0][0]
    for k, (donde, _) in enumerate(numeros):
        a, b = puestos[k][:2]
        otro = puestos[k - 1][1] if delante and k else puestos[k + 1][0] if not delante and k + 1 < len(puestos) else None
        if (donde > a if delante else donde < b) or (otro is not None and (donde < otro if delante else donde > otro)):
            return None
    return [i for _, i in sorted((n, en_orden[k]) for k, (_, n) in enumerate(numeros))]


def _inversa(lugares: Sequence[int]) -> List[int]:
    """lugares[i] = lugar (base 0) del elemento i  →  los elementos en su orden."""
    return sorted(range(len(lugares)), key=lambda i: lugares[i])


def _por_rotulos(clave: str, n: int, rotulos: Optional[Sequence[str]]) -> List[List[int]]:
    """Las lecturas de una clave de letras o números sueltos."""
    if re.sub(r"[a-z]+|\d+|[\s,;/|>()\[\].:\-–—_=]", "", clave):
        return []
    piezas = [p for p in _PIEZA.findall(_ENLACES.sub(" ", clave)) if p != "y"]
    conocidos = [normal(r) for r in rotulos] if rotulos is not None else None
    con_letras = conocidos if conocidos and all(len(r) == 1 and r.isalpha() for r in conocidos) else None
    con_numeros = conocidos if conocidos and all(r.isdigit() for r in conocidos) else None
    letras = con_letras or (list(LETRAS[:n]) if con_numeros is None else None)
    if len(set(conocidos or letras or [])) not in (0, n) and any(conocidos or []):
        return []                                                                   # rótulos repetidos: no se sabe cuál es cuál
    completos = {str(k) for k in range(1, n + 1)}
    fuera: List[List[int]] = []
    if letras and len(piezas) == 1 and len(piezas[0]) == n and set(piezas[0]) == set(letras):
        piezas = list(piezas[0])                                                    # «bdac»
    if letras and len(piezas) == n and set(piezas) == set(letras):
        return [[letras.index(p) for p in piezas]]
    if len(piezas) == n and set(piezas) == completos:
        lugares = [int(p) - 1 for p in piezas]
        fuera.append(_inversa(lugares))                                             # el lugar de cada elemento, de arriba abajo
        if con_numeros and set(con_numeros) == completos:
            fuera.append([con_numeros.index(p) for p in piezas])                    # los números de los elementos, en su orden
        elif conocidos is None:
            fuera.append(lugares)                                                   # no se sabe si están numerados: valen las dos
        return fuera
    if len(piezas) == 2 * n:
        pares = list(zip(piezas[::2], piezas[1::2]))
        for primero, segundo in ((0, 1), (1, 0)):
            lugar, rotulo = [p[primero] for p in pares], [p[segundo] for p in pares]
            if set(lugar) != completos:
                continue
            posibles = letras if letras and set(rotulo) == set(letras) else (
                con_numeros if con_numeros and set(con_numeros) == completos and set(rotulo) == completos else None)
            if posibles:                                                            # «1-b, 2-d», «a3 b1» o «1-3, 2-1»
                fuera.append([posibles.index(r) for _, r in sorted(zip(map(int, lugar), rotulo))])
    return fuera


def leer_orden(clave: str, textos: Sequence[str], rotulos: Optional[Sequence[str]] = None) -> Lectura:
    """El orden que dice una clave escrita. `rotulos`: con qué está rotulado cada elemento en el documento («a», «1»…); «» si se
    sabe que no lleva ninguno, y None si no se sabe."""
    n = len(textos)
    plana = _ROTULO_CLAVE.sub("", _plana(clave), count=1)
    if n < MIN_ELEMENTOS or not plana or len(plana) > 20_000:
        return Lectura(None)
    limpios = [normal(_plana(t)) for t in textos]
    if rotulos is not None and (len(rotulos) != n or (any(rotulos) and not all(rotulos))):
        rotulos = None
    lecturas = _por_rotulos(plana, n, rotulos)
    if len(set(limpios)) == n:
        por_textos = _por_textos(plana, limpios)
        lecturas += [por_textos] if por_textos else []
    distintas: Set[Tuple[int, ...]] = {tuple(x) for x in lecturas}
    if len(distintas) == 1:
        return Lectura(list(next(iter(distintas))))
    return Lectura(None, bool(distintas))


_LUGAR_DELANTE = re.compile(r"^\s{0,9}(?:[(\[]\s{0,3}(\d{1,2})\s{0,3}[)\]]|_{1,12}\s?(\d{1,2})\s?_{1,12}|(\d{1,2})\s?[.)\-])\s{1,9}(?=\S)")
_LUGAR_DETRAS = re.compile(r"\s{1,9}(?:[(\[]\s{0,3}(\d{1,2})\s{0,3}[)\]]|_{1,12}\s?(\d{1,2})\s?_{1,12})\s{0,9}$|(?<=\w):\s{0,3}(\d{1,2})\s{0,9}$")


def separar_lugares(textos: Sequence[str]) -> Tuple[List[str], Optional[List[int]]]:
    """Los elementos sin el número pegado («(3) Telofase», «Telofase: 3») y el lugar de cada uno. Solo si TODOS lo llevan y son
    1…n: un «(2)» suelto es del texto. El número iría a la pantalla del estudiante. Si van en fila son rótulos, no lugares."""
    for patron in (_LUGAR_DELANTE, _LUGAR_DETRAS):
        hallados = [patron.search(t) for t in textos]
        if len(textos) >= MIN_ELEMENTOS and all(hallados):
            numeros = [int(next(g for g in m.groups() if g)) for m in hallados]
            limpios = [(t[:m.start()] + t[m.end():]).strip() for t, m in zip(textos, hallados)]
            if sorted(numeros) == list(range(1, len(textos) + 1)) and all(limpios):
                return limpios, None if numeros == sorted(numeros) and patron is _LUGAR_DELANTE else numeros
    return list(textos), None


_NUMERO_DE_LA_PREGUNTA = re.compile(r"^\s{0,12}(?:pregunta\s)?\d{1,3}\s{0,3}[.):\-–]{1,2}\s{1,6}(?=\S)", re.I)


def leer_clave(clave: str, textos: Sequence[str], rotulos: Optional[Sequence[str]] = None) -> Lectura:
    """`leer_orden`, también si delante quedó el número de la pregunta («5. b, d, a, c»)."""
    lectura = leer_orden(clave, textos, rotulos)
    propio = _NUMERO_DE_LA_PREGUNTA.match(str(clave or "")) if lectura.orden is None and not lectura.dudosa else None
    return leer_orden(clave[propio.end():], textos, rotulos) if propio else lectura


def por_textos(clave: str, textos: Sequence[str]) -> Optional[List[int]]:
    """Solo la lectura que escribe los elementos («Profase → Metafase → …»)."""
    limpios = [normal(_plana(t)) for t in textos]
    return _por_textos(_ROTULO_CLAVE.sub("", _plana(clave), count=1), limpios) if len(set(limpios)) == len(limpios) and len(str(clave)) <= 20_000 else None


# ── Lo guardado ─────────────────────────────────────────────────────────────

def escrito(orden: Sequence[str]) -> str:
    """El orden como va en la clave: «b; d; a; c»."""
    return "; ".join(orden)


def orden_guardado(items: Dict[str, str], orden: Optional[Sequence[str]], answer: str) -> Optional[List[str]]:
    """Las letras de los elementos en su orden correcto, o None. Vale `orden` si trae cada letra una vez; si no está (un
    historial o un TXT), se lee de `answer`, solo como «b; d; a; c»."""
    letras = list(items)
    for posible in (orden, [p.strip().lower() for p in re.split(r"[;,]", answer or "")]):
        if isinstance(posible, (list, tuple)) and len(posible) == len(letras) and set(posible) == set(letras):
            return list(posible)
    return None


def repetidos(items: Dict[str, str]) -> List[str]:
    """Los textos que están más de una vez (Moodle da cero al estudiante que los cambia entre sí)."""
    vistos: Dict[str, str] = {}
    out: List[str] = []
    for texto in items.values():
        n = " ".join(str(texto).split()).casefold()
        if n and n in vistos and vistos[n] not in out:
            out.append(vistos[n])
        vistos.setdefault(n, " ".join(str(texto).split()))
    return out


def para_preguntar(items: Dict[str, str]) -> List[str]:
    """Las letras de los elementos, revueltas (siempre igual para los mismos textos): así se los lee quien tiene que contestar la
    pregunta, sin que su lugar en la lista le diga nada (en el editor pueden estar ya en su orden)."""
    return sorted((k for k, v in items.items() if str(v).strip()), key=lambda k: hashlib.sha256(normal(items[k]).encode()).hexdigest())


def respuesta_leida(items: Dict[str, str], texto: str) -> Optional[List[str]]:
    """Las letras en el orden que dice `texto`, una respuesta escrita con los rótulos A, B, C… de `para_preguntar`; None si no se entiende."""
    letras = para_preguntar(items)
    leido = leer_orden(texto, [items[k] for k in letras], LETRAS[:len(letras)]).orden
    return [letras[i] for i in leido] if leido else None


def para_mostrar(letras: Sequence[str], orden: Sequence[str], azar=None) -> List[str]:
    """En qué orden se le presentan al estudiante: mezclados (`azar`: un random.Random) o como estaban en el documento, pero
    NUNCA en el orden correcto ni, si hay tres o más, en el inverso: impresos así, la pregunta trae su respuesta."""
    letras, orden = list(letras), list(orden)
    prohibidos = [orden] + ([orden[::-1]] if len(orden) > 2 else [])
    if azar is not None:
        for _ in range(20):
            mezclados = letras[:]
            azar.shuffle(mezclados)
            if mezclados not in prohibidos:
                return mezclados
    if letras not in prohibidos:
        return letras
    for paso in range(1, len(letras)):              # girarlos: cada uno baja un lugar (o dos…)
        girados = letras[paso:] + letras[:paso]
        if girados not in prohibidos:
            return girados
    return letras
