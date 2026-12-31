"""
cotejo.py — ¿Está en el editor todo lo que trae el documento? Se compara, en código, cada pregunta numerada del documento
con lo que devolvió la IA (3.29).

La IA ordena bien casi siempre, pero cuando falla no avisa: se salta una pregunta, pierde una opción, junta dos preguntas
o escribe «1968» donde el documento dice «1969». `fidelidad.py` ve las palabras cambiadas en un enunciado; aquí se mira la
estructura. Nada se corrige solo: lo que no cuadra queda como un motivo de «Revisar», y las preguntas que faltan se
vuelven a pedir (pipeline._completar_omitidas) o salen entre las no incluidas, con su texto, para agregarlas.

Para no marcar de más, solo se juzga lo que el documento dice sin dudas: preguntas numeradas, con sus opciones a), b), c)…
seguidas. Se compara sin espacios, tildes ni signos, así que un PDF que corta mal las palabras no estorba.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from clave_documento import _encabezado_de_parte, _sin_adornos, _titulo
from mark_resolver import _lines, quitar_casilla, quitar_marca_texto

MAX_BLOQUES = 400
MAX_RENGLONES = 8_000
MAX_LARGO = 4_000             # de un enunciado, para comparar

_COLUMNA = re.compile(r"^\s{0,8}(?:columnas?\s(?:[AB12]\b|I{1,2}\b|izquierda|derecha)|definiciones|t[eé]rminos|conceptos|banco\sde\spalabras)\b[^?]{0,40}$", re.IGNORECASE)
_NUMERO = re.compile(r"^\s{0,8}(?:pregunta\s{0,2})?(?:n[.º°o]{0,2}\s{0,2})?(\d{1,3})\s{0,2}(?:[.)\-:°º]{1,3})(?!\d)\s{0,4}", re.IGNORECASE)
_OPCION = re.compile(r"^\s{0,8}\(?([A-Ha-h])\s?[.)\]\-:]\s{0,4}(?=\S)")
_FORMULA = re.compile(r"\\\(|\\\[")
_PALABRA = re.compile(r"[^\W_]+")
# «(seleccione todas las que apliquen)», «(2 pts)»: la IA lo quita del enunciado a propósito.
_INDICACION = re.compile(r"[(\[][^()\[\]]{0,80}(?:selecci|marqu|marca|escoj|elij|puntos?\b|pts?\b)[^()\[\]]{0,80}[)\]]", re.IGNORECASE)
_LISTA_DE_ESPACIO = re.compile(r"\([^()]{1,200}/[^()]{1,200}\)")
_VF = {"verdadero", "falso", "v", "f", "cierto", "true", "false"}

FALTA_OPCION = "Le falta una opción de tu documento: «{x}»"
FALTAN_OPCIONES = "Le faltan {n} opciones de tu documento"
OPCION_DE_MAS = "«{x}» no es una de sus opciones en tu documento"
OPCION_CAMBIADA = "Una opción no dice lo mismo que en tu documento: allá es «{b}» y aquí «{a}»"
SIN_OPCIONES = "En tu documento tiene opciones ({x}…) y aquí no: revisa el tipo de pregunta"
OPCIONES_AJENAS = "Sus opciones no son las que tiene en tu documento"
ENUNCIADO_CORTO = "Al enunciado le falta una parte de tu documento: «{x}»"
ENUNCIADO_OTRO = "El enunciado no está así en tu documento: compáralo con el original"
JUNTA_DOS = "Junta dos preguntas de tu documento (la {n} y la {m})"
REPETIDA = "Está repetida: en tu documento aparece una sola vez"
MOTIVO_OMITIDA = "Está en tu documento y no quedó entre las preguntas convertidas. Agrégala y revísala."


def _letras(s: Any) -> str:
    """Solo letras y números, sin tildes ni mayúsculas: así no importan los espacios ni la puntuación."""
    s = unicodedata.normalize("NFKD", str(s or "")[:MAX_LARGO]).lower()
    return "".join(c for c in s if c.isalnum())


def _palabras(s: Any) -> List[str]:
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s or "")[:MAX_LARGO]).lower() if not unicodedata.combining(c))
    return _PALABRA.findall(s)


@dataclass
class Bloque:
    """Una pregunta numerada tal como está en el documento."""
    numero: int
    lugar: int                                  # su renglón
    enunciado: List[str] = field(default_factory=list)
    opciones: List[List[str]] = field(default_factory=list)      # cada una, sus renglones
    cerrado: bool = False                       # tras su última opción empieza otra pregunta (nada suelto en medio)

    @property
    def texto_enunciado(self) -> str:
        return " ".join(self.enunciado).strip()

    def texto_opcion(self, k: int) -> str:
        """La opción sin sus marcas. De la última solo su primer renglón: lo que sigue puede ser un título o un pie."""
        renglones = self.opciones[k][:1] if k == len(self.opciones) - 1 else self.opciones[k]
        return quitar_marca_texto(quitar_casilla(" ".join(renglones))[0])[0].strip()

    def texto(self) -> str:
        return "\n".join([self.texto_enunciado] + [f"{'abcdefgh'[k]}) {' '.join(o).strip()}" for k, o in enumerate(self.opciones)])


def _abre_otra_parte(r: str) -> bool:
    if "?" in r or "¿" in r or len(r) > 160:
        return False
    r = _sin_adornos(r)
    return r.startswith("[Tabla") or bool(_COLUMNA.match(r)) or _titulo(r) == "" or _encabezado_de_parte(r) is not None


def leer_bloques(paginas: Sequence[str]) -> List[Bloque]:
    """Las preguntas numeradas del documento, en orden, con sus opciones."""
    renglones = [ln.plain.strip() for ln in _lines(list(paginas), ampliar=True)[:MAX_RENGLONES]]
    # Encabezados y pies: el mismo renglón (sin sus números) en varias páginas.
    forma = [re.sub(r"\d+", "#", r) for r in renglones]
    veces = Counter(forma) if len(paginas) > 1 else Counter()
    bloques: List[Bloque] = []
    actual: Optional[Bloque] = None
    for i, r in enumerate(renglones):
        if not r or r.startswith("[Página") or (veces[forma[i]] >= max(2, 0.6 * len(paginas)) and not _OPCION.match(r)):
            continue
        base = quitar_casilla(r)[0]
        mo = _OPCION.match(re.sub(r"^\s*(?:\*+|[xX✓✔→►]|[(\[]\s?[xX✓✔]\s?[)\]])\s+(?=\(?[A-Ha-h]\s?[.)])", "", base))
        if mo and actual is not None and len(actual.opciones) < 8 and mo.group(1).lower() == "abcdefgh"[len(actual.opciones)]:
            texto = re.sub(r"^\s*(?:\*+|[xX✓✔→►]|[(\[]\s?[xX✓✔]\s?[)\]])\s+(?=\(?[A-Ha-h]\s?[.)])", "", base)[mo.end():]
            actual.opciones.append([texto])
            continue
        if _abre_otra_parte(r):
            if actual is not None:
                actual.cerrado = bool(actual.opciones) and len(actual.opciones[-1]) == 1
            actual = None                  # «II. Pareo», «Clave de respuestas» o una tabla: lo que sigue no es de esa pregunta
            continue
        mn = _NUMERO.match(r)
        if mn:
            if actual is not None:
                actual.cerrado = bool(actual.opciones) and len(actual.opciones[-1]) == 1
            if len(bloques) >= MAX_BLOQUES:
                break
            actual = Bloque(int(mn.group(1)), i, [r[mn.end():]])
            bloques.append(actual)
        elif actual is not None and actual.opciones and (r.startswith("¿") or r.endswith(("?", ":"))):
            actual = None                  # otra pregunta, sin número: sus opciones no son de esta
        elif actual is not None:
            (actual.opciones[-1] if actual.opciones else actual.enunciado).append(r)
    if actual is not None:
        actual.cerrado = bool(actual.opciones) and len(actual.opciones[-1]) == 1
    return bloques


# ── Lo que devolvió la IA ──────────────────────────────────────────────────

@dataclass
class _Pregunta:
    q: Dict[str, Any]
    enunciado: str                    # solo letras
    opciones: List[str]               # solo letras
    textos: List[str]                 # las opciones, como se leen
    todo: str                         # todo lo que dice, con palabras


def _valores(v: Any) -> List[Any]:
    return list(v.values()) if isinstance(v, dict) else v if isinstance(v, list) else []


def _pregunta(q: Dict[str, Any]) -> _Pregunta:
    d = q.get("data") or {}
    enunciado = d.get("stem") or d.get("text") or ""
    textos = [str(t) for t in (d.get("options") or {}).values()] if isinstance(d.get("options"), dict) else []
    partes = [d.get("contexto") or "", enunciado, *textos]
    partes += [str(x) for k in ("col_a", "col_b", "items") for x in _valores(d.get(k))]
    # Los espacios de «Completar» llevan sus opciones escritas en el texto («[A: uno / dos]»).
    return _Pregunta(q, _letras(enunciado), [_letras(t) for t in textos], textos, " \n ".join(partes))


def _pares(ps: List[str]) -> Set[Tuple[str, str]]:
    return set(zip(ps, ps[1:]))


def _parecido(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    corto, largo = sorted((a, b), key=len)
    if len(corto) >= 12 and corto in largo:
        return 0.95
    m = SequenceMatcher(None, a[:400], b[:400], autojunk=False)
    return m.ratio() if m.real_quick_ratio() > 0.6 and m.quick_ratio() > 0.6 else 0.0


def _misma(b: str, a: str, ultima: bool = False) -> bool:
    """¿La opción del documento y la de la IA dicen lo mismo? Las cifras tienen que ser idénticas."""
    if a == b:
        return True
    if not a or not b:
        return False
    if ultima and len(b) >= 4 and a.startswith(b):       # la última se leyó solo en su primer renglón
        return True
    if re.sub(r"\D", "", a) != re.sub(r"\D", "", b) or min(len(a), len(b)) < 8:
        return False
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.92


def _emparejar(bloques: List[Bloque], preguntas: List[_Pregunta]) -> Dict[int, int]:
    """{bloque → pregunta} por el enunciado y las opciones; a igual parecido, la que va en su orden."""
    enunciados = [_letras(b.texto_enunciado) for b in bloques]
    opciones = [[_letras(b.texto_opcion(k)) for k in range(len(b.opciones))] for b in bloques]
    candidatas = []
    for i, _b in enumerate(bloques):
        conj = set(opciones[i])
        for j, p in enumerate(preguntas):
            comunes = len(conj & set(p.opciones)) if len(conj) >= 2 else 0
            # Con muchas preguntas, el parecido fino solo si algo coincide o están cerca en el orden.
            if not comunes and len(bloques) * len(preguntas) > 3_600 and abs(i - j) > 25 and enunciados[i][:15] != p.enunciado[:15]:
                continue
            s = _parecido(enunciados[i], p.enunciado)
            o = comunes / max(len(conj), len(p.opciones), 1) if comunes else 0.0
            nota = (s if s >= 0.75 else 0) + 0.8 * o                               # manda el enunciado: con las opciones cruzadas se tiene que notar
            if s >= 0.75 or (o >= 0.6 and comunes >= 2):
                candidatas.append((-round(nota, 2), abs(i - j), i, j))
    pares: Dict[int, int] = {}
    usadas: Set[int] = set()
    for _n, _d, i, j in sorted(candidatas):
        if i not in pares and j not in usadas:
            pares[i] = j
            usadas.add(j)
    return pares


def _cubierto(palabras: List[str], pares: Set[Tuple[str, str]], letras: str) -> float:
    """Qué parte de un texto del documento está en lo que devolvió la IA."""
    if len(palabras) < 2:
        return 1.0
    if "".join(palabras) in letras:
        return 1.0
    propios = list(zip(palabras, palabras[1:]))
    return sum(1 for p in propios if p in pares) / len(propios)


class _Devuelto:
    """Todo lo que escribió la IA, para saber si un texto del documento ya está en alguna pregunta."""

    def __init__(self, questions: List[Dict[str, Any]]):
        self.preguntas = [_pregunta(q) for q in questions]
        self.pares: Set[Tuple[str, str]] = set()
        for p in self.preguntas:
            self.pares |= _pares(self.palabras(p.todo))
        self.letras = "|".join(_letras(p.todo) for p in self.preguntas)
        # Las dos columnas de un emparejamiento en el mismo renglón («3. SSD   c. Sistema de archivos»): es un ítem.
        # (Las dos: la IA a veces las devuelve cambiadas de lado.)
        self.de_pareo = tuple({x for q in questions for lado in ("col_a", "col_b", "items")
                               for x in map(_letras, _valores((q.get("data") or {}).get(lado))) if len(x) >= 2})

    @staticmethod
    def palabras(texto: str) -> List[str]:
        """Sin las opciones de un espacio («(cuatro / dos / tres)») ni los rótulos sueltos."""
        return [w for w in _palabras(_LISTA_DE_ESPACIO.sub(" ", texto)) if len(w) > 1 or w.isdigit()]

    def tiene(self, texto: str, primero: Optional[str] = None) -> bool:
        """`primero`: su primer renglón. Detrás puede venir un título o un banco de palabras: basta con que ese esté."""
        if self.de_pareo and _letras(texto).startswith(self.de_pareo):
            return True
        entero, primero_ = self.palabras(texto), self.palabras(primero or "")
        return _cubierto(entero, self.pares, self.letras) >= 0.5 \
            or (len(primero_) >= 4 and _cubierto(primero_, self.pares, self.letras) >= 0.5)


def ya_estan(questions: List[Dict[str, Any]], textos: Sequence[str]) -> List[bool]:
    """Por cada texto del documento, ¿es seguro que ya está? Un ítem de un emparejamiento, o un texto de varias palabras
    que está casi entero. («Del siguiente código, diga…» se parece a otras y puede faltar de verdad.)"""
    devuelto = _Devuelto(questions)
    salida = []
    for t in textos:
        palabras = devuelto.palabras(t)
        salida.append(bool(devuelto.de_pareo and _letras(t).startswith(devuelto.de_pareo))
                      or len(palabras) >= 6 and _cubierto(palabras, devuelto.pares, devuelto.letras) >= 0.8)
    return salida


def _tandas(bloques: List[Bloque]) -> List[List[int]]:
    """Los bloques en series 7, 8, 9…: una numeración que vuelve a empezar es otra serie (otra parte, unas instrucciones,
    la clave del final)."""
    series: List[List[int]] = []
    for i, b in enumerate(bloques):
        serie = next((s for s in reversed(series[-3:]) if bloques[s[-1]].numero + 1 == b.numero), None)
        if serie is not None:
            serie.append(i)
        else:
            series.append([i])
    return series


def omitidas(questions: List[Dict[str, Any]], bloques: List[Bloque]) -> List[Dict[str, Any]]:
    """Las preguntas del documento que no están en `questions`: [{"bloque", "despues_de" (num de la anterior o None)}]."""
    if not questions or len(bloques) < 2:
        return []
    devuelto = _Devuelto(questions)
    pares = _emparejar(bloques, devuelto.preguntas)
    salida = []
    for serie in _tandas(bloques):
        if sum(1 for i in serie if i in pares) < 0.4 * len(serie) or len(serie) < 2:
            continue                       # instrucciones, la clave del final, la columna de un emparejamiento
        for i in serie:
            b = bloques[i]
            if i in pares:
                continue
            if len(devuelto.palabras(b.texto_enunciado)) < 4 or devuelto.tiene(b.texto_enunciado, b.enunciado[0]):
                continue
            anterior = next((pares[k] for k in range(i - 1, -1, -1) if k in pares), None)
            salida.append({"bloque": b, "despues_de": questions[anterior].get("num") if anterior is not None else None})
    return salida


def _corto(s: str, n: int = 60) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def _aviso_de_opciones(b: Bloque, p: _Pregunta, bloques: List[Bloque], letras_doc: str) -> Optional[str]:
    if any(_FORMULA.search(t) for t in p.textos) or len(b.opciones) < 2 or len(p.opciones) < 2:
        return None
    del_doc = [(_letras(b.texto_opcion(k)), k) for k in range(len(b.opciones))]
    if any(not x for x, _k in del_doc) or any(not x for x in p.opciones):
        return None                                           # opciones que son una imagen, un símbolo, código…
    libres = list(range(len(p.opciones)))
    faltan = []
    for x, k in del_doc:
        j = next((j for j in libres if _misma(x, p.opciones[j], k == len(del_doc) - 1)), None)
        if j is None:
            faltan.append(k)
        else:
            libres.remove(j)
    if not faltan and not libres:
        return None
    en_otra = "|".join(p.opciones)
    faltan = [k for k in faltan if del_doc[k][0] not in en_otra]
    if len(p.opciones) < len(b.opciones) and faltan and len(faltan) >= len(b.opciones) - len(p.opciones):
        return FALTA_OPCION.format(x=_corto(b.texto_opcion(faltan[0]))) if len(faltan) == 1 else FALTAN_OPCIONES.format(n=len(faltan))
    if len(faltan) >= 2 and len(faltan) == len(del_doc):
        # Ninguna coincide: solo se afirma si las de la IA son, tal cual, las de otra pregunta del documento.
        for otro in bloques:
            if otro is not b and len({_letras(otro.texto_opcion(k)) for k in range(len(otro.opciones))} & set(p.opciones)) >= 2:
                return OPCIONES_AJENAS
        return None
    sobran = [j for j in libres if b.cerrado or p.opciones[j] not in letras_doc]
    if not faltan and len(p.opciones) > len(b.opciones) and sobran:
        return OPCION_DE_MAS.format(x=_corto(p.textos[sobran[0]]))
    if len(faltan) == 1 and len(sobran) == 1 and len(p.opciones) == len(b.opciones) and p.opciones[sobran[0]] not in letras_doc:
        k = faltan[0]
        if k == len(b.opciones) - 1 and len(b.opciones[k]) > 1:
            return None
        return OPCION_CAMBIADA.format(b=_corto(b.texto_opcion(k), 40), a=_corto(p.textos[sobran[0]], 40))
    return None


def _parte_que_falta(b: Bloque, p: _Pregunta, todas: Set[Tuple[str, str]]) -> Optional[str]:
    """Un tramo seguido del enunciado (5 palabras o más) que no está en NINGUNA pregunta."""
    texto = _INDICACION.sub(" ", b.texto_enunciado)
    if _FORMULA.search(p.todo) or not b.opciones:
        return None                       # sin opciones no se sabe dónde termina el enunciado
    ps = _palabras(texto)
    mejor: Tuple[int, int] = (0, 0)
    desde = None
    for k in range(len(ps) - 1):
        if (ps[k], ps[k + 1]) not in todas:
            desde = k if desde is None else desde
            if k + 1 - desde > mejor[1] - mejor[0]:
                mejor = (desde, k + 1)
        else:
            desde = None
    n = mejor[1] - mejor[0]
    if n < 5 or n > 0.8 * len(ps):
        return None
    return _corto(" ".join(texto.split()[max(0, len(texto.split()) - (len(ps) - mejor[0]) + 1):]), 70) \
        if mejor[1] >= len(ps) - 1 else _corto(" ".join(ps[mejor[0] + 1:mejor[1]]), 70)


def revisar(questions: List[Dict[str, Any]], paginas: Sequence[str], hay_imagenes: bool = False) -> int:
    """Agrega a cada pregunta su motivo de «Revisar» si no cuadra con el documento (uno como mucho). Devuelve cuántas."""
    bloques = leer_bloques(paginas)
    if len(bloques) < 2 or not questions:
        return 0
    preguntas = [_pregunta(q) for q in questions]
    pares = _emparejar(bloques, preguntas)
    if len(pares) < 0.4 * len(questions):
        return 0                                             # el documento no se deja leer así: no se juzga
    todas: Set[Tuple[str, str]] = set()
    for p in preguntas:
        todas |= _pares(_palabras(p.todo))
    letras_doc = _letras_largas(paginas)
    avisos: Dict[int, str] = {}
    for i, j in pares.items():
        b, p = bloques[i], preguntas[j]
        d = p.q.get("data") or {}
        if d.get("low_confidence"):
            continue
        aviso = None
        siguiente = bloques[i + 1] if i + 1 < len(bloques) else None
        if siguiente is not None and i + 1 not in pares and siguiente.numero == b.numero + 1:
            s = _letras(siguiente.texto_enunciado)
            otras = {_letras(siguiente.texto_opcion(k)) for k in range(len(siguiente.opciones))}
            if len(s) >= 20 and s in p.enunciado or (len(otras) >= 2 and otras <= set(p.opciones)):
                aviso = JUNTA_DOS.format(n=b.numero, m=siguiente.numero)
        if aviso is None and p.q.get("type") == "multichoice" and not {*map(_letras, map(b.texto_opcion, range(len(b.opciones))))} <= _VF:
            aviso = _aviso_de_opciones(b, p, bloques, letras_doc)
        elif aviso is None and p.q.get("type") in ("shortanswer", "essay", "numerical") and len(b.opciones) >= 2:
            propias = [_letras(b.texto_opcion(k)) for k in range(len(b.opciones))]
            aqui = _letras(p.todo)
            if all(propias) and not any(x in aqui for x in propias if len(x) >= 3) and not set(propias) <= _VF:
                aviso = SIN_OPCIONES.format(x=_corto(", ".join(f"«{b.texto_opcion(k)}»" for k in range(2)), 60))
        if aviso is None and not d.get("images"):
            if b.opciones and p.q.get("type") == "multichoice" and len(p.enunciado) >= 15 and p.enunciado not in letras_doc \
                    and not _FORMULA.search(p.todo) and _parecido(_letras(b.texto_enunciado), p.enunciado) < 0.4 \
                    and len(_palabras(b.texto_enunciado)) >= 4 and not hay_imagenes:
                aviso = ENUNCIADO_OTRO
            else:
                falta = _parte_que_falta(b, p, todas)
                aviso = ENUNCIADO_CORTO.format(x=falta) if falta else None
        if aviso:
            avisos[j] = aviso
    # La misma pregunta dos veces, con una sola en el documento.
    enunciados_doc = [_letras(b.texto_enunciado) for b in bloques]
    vistas: Counter = Counter()
    for j, p in enumerate(preguntas):
        firma = (p.enunciado, tuple(sorted(p.opciones)))
        vistas[firma] += 1
        if vistas[firma] > 1 and len(p.enunciado) >= 15 and p.opciones and letras_doc.count(p.enunciado) < vistas[firma] \
                and sum(1 for e in enunciados_doc if _parecido(e, p.enunciado) >= 0.8) < vistas[firma]:
            avisos[j] = REPETIDA
    for j, aviso in avisos.items():
        lista = questions[j].setdefault("data", {}).setdefault("avisos_ia", [])
        if aviso not in lista:
            lista.append(aviso)
    return len(avisos)


def _letras_largas(paginas: Sequence[str]) -> str:
    s = unicodedata.normalize("NFKD", "\n".join(paginas)[:600_000]).lower()
    s = re.sub(r"⟦/?[a-z]+⟧", "", s)
    return "".join(c for c in s if c.isalnum())


def a_no_incluida(o: Dict[str, Any]) -> Dict[str, Any]:
    """Una pregunta omitida, en la forma de las «no incluidas» del editor, con lo que dice el documento para rescatarla."""
    b: Bloque = o["bloque"]
    opciones = {"ABCDEFGH"[k]: quitar_marca_texto(quitar_casilla(" ".join(x))[0])[0].strip() for k, x in enumerate(b.opciones)}
    tipo = "multichoice" if len(opciones) >= 2 else "essay"
    datos: Dict[str, Any] = {"stem": b.texto_enunciado}
    if tipo == "multichoice":
        datos["options"] = opciones
    return {"num": b.numero, "type": tipo, "reasons": [MOTIVO_OMITIDA], "preview": b.texto_enunciado[:200],
            "recoverable_data": datos, "despues_de": o["despues_de"] or 0}            # 0: es la primera
