"""
comparar_respuestas.py — ¿dos opciones dicen lo mismo?, ¿dos respuestas son la misma? (3.30).

Lo usan los avisos de Cato («Tiene opciones repetidas», «Otra lectura da otra respuesta»). Comparar sin signos ni tildes
fallaba en los dos sentidos: «A ∪ B» y «A ∩ B», «p ∧ q» y «p ∨ q» o «publicó» y «público» parecían iguales, y entonces una
clave equivocada pasaba por buena. Aquí se empieza por lo exacto y solo se afloja si queda UNA opción posible.
"""

import re
import unicodedata
from typing import Any, Dict, List, Optional, Set

import calculo_seguro
from answer_matching import TRUEFALSE_ALIAS


_MAS = re.compile(r"(?:aument|increment|favorec|aceler|elev|potenci|intensific)\w*|mayor|m[aá]s")
_MENOS = re.compile(r"(?:disminu|reduc|desaceler|ralentiz)\w*|menor|menos")
_RELLENO = frozenset("el la los las un una unos unas de del al a en y su sus que se lo hace hay tasa velocidad ritmo nivel grado proceso".split())


def mismo_efecto(texto: Any) -> tuple:
    """Lo que dice una descripción sin sus palabras de adorno: «Aumenta la velocidad de evaporación» y «Favorece la tasa
    de evaporación» dan lo mismo. () si no queda nada con qué comparar o es una cuenta (ahí el signo lo es todo)."""
    if re.search(r"[+*/=<>^\\−∧∨¬→↔⇒⇔≡∩∪⊂⊆∈≤≥≠]|(?<!\w)-|-(?!\w)", str(texto or "")):
        return ()
    palabras = ["+" if _MAS.fullmatch(p) else "-" if _MENOS.fullmatch(p) else p
                for p in re.findall(r"\w+|[^\w\s.,;:]", norm(texto)) if p not in _RELLENO]
    return tuple(palabras) if len(palabras) > 1 else ()


def norm(texto: Any) -> str:
    """Solo letras y cifras, en minúscula y sin tildes."""
    t = unicodedata.normalize("NFKD", str(texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", t).split())


_ADORNO_LATEX = re.compile(r"\\(?:cdot|times|left|right|quad|text|mathrm|displaystyle|[,;!: ])|(?<!\*)\*(?!\*)|[{}·×]")
_VALORES = ("true", "false", "none", "null")


def huella_opcion(texto: Any) -> str:
    """Un texto corto para compararlo con otro: iguales si solo cambian los espacios, el punto final, la mayúscula inicial
    o la forma de escribir un producto. La misma regla que `mismaOpcion` del editor (tests/casos_opciones.json)."""
    t = unicodedata.normalize("NFC", str(texto or "")).replace("\u2212", "-")
    t = re.sub(r"\\[()]|[`$]", "", t)
    t = " ".join(_ADORNO_LATEX.sub(" ", t).split()) or " ".join(t.split())
    t = re.sub(r" (?=[^\w\s])|(?<=[^\w\s]) ", "", t)               # «x == 1» y «x==1»; «1 2» no es «12»
    t = re.sub(r"(?<=[^.;])[.;]$", "", t)
    # «Verde» y «verde» dicen lo mismo; `True` y `true`, o «el martes» y «el Martes», no.
    return t if t.lower() in _VALORES else t[:1].lower() + t[1:]


_SOBRAN = re.compile(r"\\(?:left|right|displaystyle|quad|,|;|!|:| )|\\[()]|[`$\s]")
_ARRIBA = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")


def en_matematicas(texto: Any) -> str:
    """Una fórmula escrita de cualquier forma, igual: «\\(\\log(a \\cdot b)\\)» y «log(a * b)», «\\frac{1}{2}» y «1/2», «x²» y
    «x^{2}». Lo que cambia el valor (paréntesis, signos, exponentes) se queda."""
    t = unicodedata.normalize("NFC", str(texto or "").lower()).replace("\u2212", "-")
    t = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+", lambda m: "^{" + m.group(0).translate(_ARRIBA) + "}", t)
    t = re.sub(r"\\cdot(?![a-z])|\\times(?![a-z])|[·×∙⋅]", "*", unicodedata.normalize("NFKC", t))
    t = _SOBRAN.sub("", t)
    t = re.sub(r"\\(?:text|mathrm|operatorname)\{([^{}]*)\}", r"\1", t)
    junto = lambda x: x if re.fullmatch(r"\w*|-\w|\w*\(\w*\)", x) else f"({x})"  # noqa: E731
    for _ in range(4):
        t = re.sub(r"\\d?frac\{([^{}]*)\}\{([^{}]*)\}", lambda m: f"{junto(m.group(1))}/{junto(m.group(2))}", t)
        t = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", t)
        t = re.sub(r"([\^_])\{([^{}]*)\}", lambda m: m.group(1) + junto(m.group(2)), t)
    t = re.sub(r"√(\w+)", r"sqrt(\1)", t).replace("√(", "sqrt(").replace("sen", "sin").replace("**", "^")
    return re.sub(r"\\(?=[a-z])", "", t).rstrip(".;")


def _signos(texto: str) -> List[str]:
    return re.findall(r"[+*/=<>^≤≥≠∪∩∧∨¬|&~!]", en_matematicas(texto))


def cuales(texto: Any, opciones: Dict[str, str]) -> Set[str]:
    """Las letras de las opciones que son ese texto. Primero lo exacto; si no, lo que más se parece, siempre que sea una sola."""
    p = str(texto or "").strip()
    if not p:
        return set()
    huellas = {k: huella_opcion(v) for k, v in opciones.items()}
    suya = huella_opcion(p)
    iguales = {k for k, h in huellas.items() if h and h == suya}
    if iguales:
        return iguales
    for forma in (lambda x: huella_opcion(x).lower(), en_matematicas, norm):
        q = forma(p)
        parecidas = {k for k, v in opciones.items() if q and forma(v) == q}
        if forma is norm:                                          # sin signos, «log(a + b)» y «log(a · b)» serían iguales
            parecidas = {k for k in parecidas if _signos(opciones[k]) == _signos(p)}
        if len(parecidas) == 1:
            return parecidas
    # «C», «C)», «C. Tres»: la letra (la IA la escribe aunque se le pida el texto). «A veces…» no se toca.
    m = re.fullmatch(r"\(?([A-Za-z])[).:\-]?\s*(.*)", p, re.S)
    letras = {str(k).upper(): k for k in opciones}
    if m and re.match(r"\(?[A-Za-z][).:]\s", p) and m.group(2):       # «D) Coger»: si el texto es de otra opción, vale el texto
        suyas = cuales(m.group(2), opciones)
        if suyas:
            return suyas
    if m and m.group(1).upper() in letras:
        k = letras[m.group(1).upper()]
        if not m.group(2) or norm(m.group(2)) == norm(opciones[k]) or re.match(r"\(?[A-Za-z][).:\-]", p):
            return {k}
    return set()


def partes(texto: Any, opciones: Dict[str, str]) -> List[str]:
    """Las respuestas de «Uno | Tres». Una opción que lleva el signo dentro («x | y», «||») es una sola."""
    t = str(texto or "").strip()
    huellas = {huella_opcion(v) for v in opciones.values()}
    if not t or huella_opcion(t) in huellas:
        return [t] if t else []
    trozos = re.split(r"\s\|\s", t)
    if len(trozos) > 1 and all(huella_opcion(x) in huellas for x in trozos):
        return trozos
    return [x for x in t.split("|") if x.strip()]


def letras_de(texto: Any, opciones: Dict[str, str]) -> Set[str]:
    return set().union(*(cuales(x, opciones) for x in partes(texto, opciones)))


def _misma_seleccion(clave: str, otra: str, opciones: Dict[str, str]) -> bool:
    if not opciones:
        return {huella_opcion(x) for x in partes(clave, {})} == {huella_opcion(x) for x in partes(otra, {})}
    una, dos = partes(clave, opciones), partes(otra, opciones)
    a, b = [cuales(x, opciones) for x in una], [cuales(x, opciones) for x in dos]
    if not a or not b or not all(a) or not all(b):                 # contestó algo que no es ninguna opción
        return False
    return set().union(*a) == set().union(*b)


_ARTICULO = re.compile(r"^(?:el|la|los|las|un|una|the|a|an) ")
_GENERO = re.compile(r"(?<=\w\w\w(?:id|ad|iv|ic))[oa]$")
_CON_SIGNOS = re.compile(r"\d|[=<>^+*/\\|&%#]")


def _mismo_termino(clave: str, otra: str) -> bool:
    if huella_opcion(clave) == huella_opcion(otra):
        return True
    if _CON_SIGNOS.search(clave) or _CON_SIGNOS.search(otra):      # «5» no es «15», ni «O(n)» es «O(n^2)»
        if en_matematicas(clave) == en_matematicas(otra):
            return True
        n = calculo_seguro.lecturas(clave)
        if n:
            return mismo_numero(clave, otra)
        return re.sub(r"\s", "", huella_opcion(clave)).lower() == re.sub(r"\s", "", huella_opcion(otra)).lower()
    a, b = (_ARTICULO.sub("", norm(x)) for x in (clave, otra))
    if not a or not b:
        return False
    # «indefinida» e «Indefinido» son la misma respuesta (una segunda lectura la daba por otra).
    raiz = lambda t: [_GENERO.sub("", re.sub(r"(?<=[^\W\d_]{3})(?:es|(?<=[aeiou])s)$", "", w)) for w in t.split()]  # noqa: E731
    corta, larga = sorted((raiz(a), raiz(b)), key=len)
    # «aseguramiento» y «aseguramiento de la calidad»: palabras enteras y seguidas («sol» no es «solución»).
    return any(larga[i:i + len(corta)] == corta for i in range(len(larga) - len(corta) + 1))


def mismo_numero(clave: str, otra: str) -> bool:
    """El mismo número, o el mismo redondeado de otra forma («3.67» y «3.6667»). «1,500» puede ser mil quinientos."""
    una = calculo_seguro.lecturas(clave)
    if not una:
        return False
    n = calculo_seguro.decimales(clave)
    en_texto = calculo_seguro.numeros_en(otra)
    if not calculo_seguro.lecturas(otra) and len(en_texto) != 1:   # «25 %», «9.8 m/s»: un número con su unidad
        return False
    otra = otra if calculo_seguro.lecturas(otra) else en_texto[0]
    m = calculo_seguro.decimales(otra)
    d = min(n, m)
    for a in una:
        for b in calculo_seguro.lecturas(otra):
            margen = 0.51 * 10 ** -d if d else min(0.05, 1e-3 * abs(a))
            if abs(a - b) <= max(margen, 1e-9 * abs(a)):
                return True
    return False


_SI, _NO = {"verdadero", "verdadera", "true", "v", "cierto", "si", "correcto"}, {"falso", "falsa", "false", "f", "no", "incorrecto"}


def _es_verdadero(texto: str) -> Optional[bool]:
    t = norm(texto)
    if t in TRUEFALSE_ALIAS:
        return TRUEFALSE_ALIAS[t]
    primera = t.split(" ")[0]
    return True if primera in _SI else False if primera in _NO else None


def coincide(tipo: str, clave: str, otra: str, opciones: Optional[Dict[str, str]] = None) -> bool:
    """¿La respuesta de la comprobación es la misma que la clave?"""
    clave, otra = str(clave or ""), str(otra or "")
    if tipo == "multichoice":
        return _misma_seleccion(clave, otra, {str(k): str(v) for k, v in (opciones or {}).items()})
    if tipo == "truefalse":
        a, b = _es_verdadero(clave), _es_verdadero(otra)
        return a is not None and a == b
    if tipo == "numerical":
        return mismo_numero(clave, otra)
    return bool(clave.strip()) and bool(otra.strip()) and _mismo_termino(clave, otra)
