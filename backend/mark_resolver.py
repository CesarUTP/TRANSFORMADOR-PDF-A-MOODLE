"""
mark_resolver.py — Resuelve en CÓDIGO las respuestas marcadas en un PDF
digital (texto en color, resaltado, subrayado o negrita, y cuadros de
marcas), sin depender del modelo.

Por qué existe (medido con tests/eval.py): aun viendo la marca en el texto
que recibe (⟦rojo⟧Java⟦/rojo⟧, o la "X" en su columna de la tabla), el
modelo a veces responde con lo que él cree correcto — marca "JavaScript"
en vez de la "C" que el docente puso en rojo, o asigna una fila de la
tabla a la columna que "tiene sentido" y no a la marcada. Pero en un PDF
digital la marca ya es un dato exacto: pdfplumber sabe qué palabras son
rojas y en qué celda está cada X. Así que el modelo se usa para lo que
hace bien (estructurar: qué es enunciado, qué es opción) y la respuesta se
decide aquí, leyendo la marca.

Trabaja sobre la forma interna que consumen el editor y el validador
({questions, answer_key}), así que sirve igual para el modo texto y el
modo JSON. Si algo no se puede resolver con certeza (no se ubica la
pregunta, falta alguna opción, la tabla no calza), NO toca nada y queda lo
que dijo el modelo.
"""

import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple
from answer_matching import find_cloze_brackets
from patrones import entre_parentesis

# Nombre de la "marca" cuando cada pregunta usa la suya (ver resolve_answer_marks).
MIXED_MARKS = "mixta"

_TAG = re.compile(r"⟦/?([a-záéíóú]+)⟧")
_OPEN = re.compile(r"⟦([a-záéíóú]+)⟧")
_LABEL = re.compile(r"^\s*\(?(?:[A-Za-z]|\d{1,2})\s*[.)\-]\s+")
# Opción con LETRA: un renglón «1. …» en negrita es casi siempre un ENUNCIADO numerado, no una respuesta marcada
# (caso del usuario, 5-dic-2026: un examen sin resolver con los enunciados en negrita gastaba un reintento de la IA).
_LABEL_LETRA = re.compile(r"^\s*\(?[A-Za-z]\s*[.)\-]\s+")

# Marcas ESCRITAS junto a la opción (ataque al motor, 5-dic-2026: con una IA que no las ve, ninguna se resolvía):
# delante de la letra («X b) …», «*b) …», «(x) b) …») o al final («… ✓», «… (correcta)», «…   X», «… *»).
# Una «X» suelta al final solo cuenta con dos espacios o un tabulador delante: «Eje X» es una opción, no una marca.
# «(x)» pegado a una palabra es «f(x)», no una casilla.
MARCA_TEXTO = "marca escrita"
# La cursiva es la marca más débil (se usa para términos, nombres de obras, palabras extranjeras): solo cuenta cuando el
# documento no usa ninguna otra y en casi todas las preguntas hay UNA opción en cursiva (ver resolve_answer_marks).
CURSIVA = "cursiva"
_FORMULA = re.compile(entre_parentesis(grupo=True))
_MARCA_DELANTE = re.compile(r"^\s*(?:\*+|[xX✓✔☑☒►➔→]|[✅✔☑👉🟢⭐➡]\ufe0f?|[\(\[]\s*[xX✓✔]\s*[\)\]])\s*(?=[A-Za-z]\s*[.)\-]\s)")
_MARCA_DETRAS = re.compile(
    r"(?:(?<!\s)(?:\s{2,}[xX]|\s+X|\s*[✓✔☑✅\uf0fc\uf0fe]\ufe0f?|\s+[⭐🟢👈]\ufe0f?|\s+(?:←+|<-+|<=+)"
    r"|\s{1,4}(?:[✓✔☑✅⭐👈←⬅]\ufe0f?|<-{1,3}|<={1,3}|[-–—])\s{0,2}(?:respuesta\s|opci[oó]n\s|es\sla\s|la\s)?correcta\.?"
    r"|\s+[\(\[]\s*(?:correct[ao]|respuesta(?:\s+correcta)?|x|✓|✔)\s*[\)\]])|(?<=[^\W\d_]|[.)»\"'])\*+)\s*$", re.IGNORECASE)
# La letra de la opción sola, marcada: «⟦negrita⟧b)⟦/negrita⟧ Júpiter».
# Lo que al final puede ser parte de la opción: una «X» («Eje X», «Generación X»), un «*» («char*», «a**») o un
# «(x)» («h (x)»). Solo es marca si la opción que leyó la IA no lo trae (ver _candidates), y nunca se le quita al
# texto de la opción.
_FINAL_AMBIGUO = re.compile(r"(?:(?<!\s)(?:\s+[xX]|\s+[\(\[]\s*[xX]\s*[\)\]])|(?<=[^\W\d_]|[.)»\"'])\*+)\s*$")
_SOLO_ROTULO = re.compile(r"^\s*\(?(?:[A-Za-z]|\d{1,2})\s*[.)\-]\s*")
_LETRA_MARCADA = re.compile(r"^\s*⟦([a-záéíóú]+)⟧\s*\(?[A-Za-z]\s*(?:[.)\-]\s*)?⟦/\1⟧")


def quitar_marca_texto(texto: str) -> Tuple[str, bool]:
    """El texto sin la marca escrita de respuesta (si la trae) y si la traía. Lo que queda tiene que tener alguna
    letra o número: «**» o «*» son opciones de un examen de programación, no una marca."""
    t = str(texto or "")
    sin = _MARCA_DETRAS.sub("", _MARCA_DELANTE.sub("", t))
    return (sin, True) if sin != t and re.search(r"\w", _SOLO_ROTULO.sub("", sin)) else (t, False)


# Casillas junto a la opción: «☒ a) Marte / ☐ b) Júpiter», «[x] Marte / [ ] Júpiter», «a) ○ Marte / b) ● Júpiter»,
# «a) Marte ☐». Solo dicen algo si TODAS las opciones de la pregunta llevan la suya (ver _candidates): con una sola, «●» es
# una viñeta y «( )» un espacio en blanco.
_CASILLA_LLENA = r"(?:[☑☒✓✔✅🗹■●◉⦿]|[\[(][_ ]{0,4}[xX✓✔][_ ]{0,4}[\])])"
_CASILLA_VACIA = r"(?:[☐□▢◻○◯❑❏⬜]|\[[ _]{0,6}\]|\([ _]{0,6}\))"
_CASILLA = rf"(?:(?P<si>{_CASILLA_LLENA})|(?P<no>{_CASILLA_VACIA}))"
# «__X__ b) …» y «_____ a) …»: la raya solo cuenta delante de una letra de opción.
_CASILLA_DELANTE = re.compile(rf"^\s*(?:{_CASILLA}\s*(?=\S)|(?:(?P<si2>_{{1,8}}[ ]?[xX✓✔][ ]?_{{0,8}})|(?P<no2>_{{2,12}}))\s*(?=\(?[A-Za-z]\s*[.)]\s))")
_CASILLA_TRAS_LETRA = re.compile(rf"^(\s*\(?[A-Za-z]\s*[.)\-]\s*){_CASILLA}\s*(?=\S)")
# Al final, el paréntesis va separado y no vacío del todo: «print()» y «f(x)» son parte de la opción.
_CASILLA_DETRAS = re.compile(rf"(?<!\s)(?:\s+(?!\(\)|\[\]){_CASILLA}|(?P<si2>[☑☒✓✔✅🗹])|(?P<no2>[☐□]))\s*$")


def quitar_casilla(texto: str) -> Tuple[str, Optional[bool]]:
    """(el texto sin su casilla, True si está marcada / False si está vacía / None si no tiene)."""
    for patron in (_CASILLA_DELANTE, _CASILLA_TRAS_LETRA, _CASILLA_DETRAS):
        m = patron.search(texto)
        if m:
            sin = (m.group(1) if patron is _CASILLA_TRAS_LETRA else "") + texto[m.end():] if patron is not _CASILLA_DETRAS \
                else texto[:m.start()]
            if re.search(r"\w", _SOLO_ROTULO.sub("", sin)):
                return sin, bool(m.group("si") or (m.groupdict().get("si2")))
    return texto, None


def _norm(s: Any) -> str:
    # Una fórmula LaTeX (\(…\)) se escribe de más de una forma equivalente
    # (el documento trae \frac{{x}^{2}}{2} y la IA \frac{x^2}{2}): sin
    # llaves ni espacios ambas quedan iguales, y una opción que es solo una
    # fórmula se sigue pudiendo ubicar.
    s = _FORMULA.sub(lambda m: " " + re.sub(r"[{}\s]", "", m.group(1)) + " ", str(s or ""))
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    # Se conservan los símbolos que pueden ser, por sí solos, una opción
    # completa en un examen de programación ("%", "**", "==", "!=").
    return " ".join(re.sub(r"[^\w'\"(){}\[\]=<>+\-*/.,:%!&|^~#@$]", " ", s).split())


# «- a) Marte», «• ☐ b) Júpiter»: la viñeta delante de la letra o de la casilla no es parte de la opción. El «*» no entra: «* b)»
# es una marca.
_VINETA_DE_OPCION = re.compile(rf"^(\s{{0,12}}(?:⟦[a-záéíóú]+⟧)?)[-–•·▪‣◦]\s{{1,4}}(?=(?:⟦[a-záéíóú]+⟧)?(?:{_CASILLA_LLENA}|{_CASILLA_VACIA}|\(?[A-Za-z]\s?[.)]\s))")


class _Line:
    __slots__ = ("raw", "plain", "norm", "completo", "colors", "final_ambiguo", "casilla")

    def __init__(self, raw: str):
        raw = _VINETA_DE_OPCION.sub(r"\1", raw)
        self.raw = raw
        self.plain = _TAG.sub("", raw)
        sin_casilla, self.casilla = quitar_casilla(self.plain)
        base, escrita = quitar_marca_texto(self.plain)
        if self.casilla is not None:
            base = sin_casilla
        self.norm = _norm(_LABEL.sub("", base))
        self.completo = _norm(_LABEL.sub("", self.plain))      # con lo que parecía marca («char*»)
        self.final_ambiguo = bool(escrita and _FINAL_AMBIGUO.search(self.plain))
        # Color que cubre la MAYOR parte de la línea (o None si es texto normal).
        colored = Counter()
        pos, current = 0, None
        for m in _TAG.finditer(raw):
            if current:
                colored[current] += len(raw[pos:m.start()].strip())
            current = None if m.group(0).startswith("⟦/") else m.group(1)
            pos = m.end()
        # Etiqueta que se abrió y no se cerró en esta línea (un salto suave de
        # Word dentro de una opción coloreada): el resto de la línea también
        # es del color, no texto normal.
        if current:
            colored[current] += len(raw[pos:].strip())
        # Sobre el texto de la opción SIN su letra ("b) "): en Word la
        # numeración automática nunca lleva el color de la respuesta, y en
        # una opción corta ("2", "Roma") la letra sola bajaba la cobertura
        # de la marca por debajo del umbral.
        total = len(_LABEL.sub("", self.plain).strip()) or 1
        top = colored.most_common(1)
        self.colors = top[0][0] if top and top[0][1] >= 0.6 * total else None
        if self.colors is None:
            letra = _LETRA_MARCADA.match(raw)
            if letra and _LABEL_LETRA.match(self.plain):
                self.colors = letra.group(1)
            elif escrita and _LABEL_LETRA.match(_MARCA_DELANTE.sub("", self.plain)):
                self.colors = MARCA_TEXTO


# Opciones escritas en un mismo renglón («a) Marte    b) Júpiter    c) Venus») o en las celdas de una tabla: para decidir qué
# opción lleva la marca, cada una es su propio renglón.
_ROTULO_EN_LINEA = re.compile(r"(?:(?<=^)|(?<=\s))\(?([A-Ha-h])[.)]\s")
_ETIQUETA = re.compile(r"(⟦/?[a-záéíóú]+⟧)")
_CELDA_CON_ROTULO = re.compile(r"^\s*(?:⟦[a-záéíóú]+⟧)?\(?[A-Za-z]\s*[.)]\s")


def _partir_opciones(raw: str) -> List[str]:
    """Un renglón con varias opciones en línea («a) … b) … c) …», rótulos seguidos desde la «a») pasa a ser un renglón por
    opción (más el enunciado que haya delante). Las marcas (⟦negrita⟧…⟦/negrita⟧) se cierran donde se corta y se vuelven a
    abrir en el pedazo siguiente. Si no son al menos dos rótulos seguidos, el renglón queda igual."""
    trozos = _ETIQUETA.split(raw)
    plano = "".join(t for t in trozos if not _ETIQUETA.fullmatch(t))
    cortes = [m for m in _ROTULO_EN_LINEA.finditer(plano)]
    if len(cortes) < 2:
        return [raw]
    letras = [m.group(1).lower() for m in cortes]
    if any(ord(b) - ord(a) != 1 for a, b in zip(letras, letras[1:])):
        return [raw]
    if letras[0] != "a" and plano[:cortes[0].start()].strip():
        return [raw]                      # «c) … d) …» solo si la línea EMPIEZA con el rótulo (dos columnas)
    puntos = [m.start() for m in cortes]
    salida: List[str] = []
    actual: List[str] = []
    abierta: Optional[str] = None
    pos = 0
    siguiente = 0
    for t in trozos:
        if _ETIQUETA.fullmatch(t):
            actual.append(t)
            abierta = None if t.startswith("⟦/") else t[1:-1]
            continue
        while t:
            if siguiente < len(puntos) and pos <= puntos[siguiente] < pos + len(t):
                k = puntos[siguiente] - pos
                actual.append(t[:k])
                if abierta:
                    actual.append(f"⟦/{abierta}⟧")
                salida.append("".join(actual))
                actual = [f"⟦{abierta}⟧"] if abierta else []
                t, pos, siguiente = t[k:], pos + k, siguiente + 1
                continue
            actual.append(t)
            pos += len(t)
            t = ""
    salida.append("".join(actual))
    limpias = (re.sub(r"⟦([a-záéíóú]+)⟧\s*⟦/\1⟧", "", y).strip() for y in salida)
    return [x for x in limpias if re.sub(r"⟦/?[a-záéíóú]+⟧", "", x).strip()]


_SOLO_MARCA = re.compile(r"(?:⟦[a-záéíóú]+⟧)?\s?(?:[xX*✗]|" + _CASILLA_LLENA + "|" + _CASILLA_VACIA + r")\s?(?:⟦/[a-záéíóú]+⟧)?")


def _celdas_de_fila(raw: str) -> List[str]:
    """Las celdas con texto de una fila. Una celda que solo trae la marca («| X | b) Júpiter |», «| ☐ | Marte |») se une a
    la opción de al lado; en una fila de verdadero/falso («| a) … | X |  |») hay más de dos columnas y no se toca."""
    todas = [c.strip() for c in raw.strip().strip("|").split("|")]
    celdas = [c for c in todas if c]
    if len(todas) <= 3 and len(celdas) == 2:
        for marca, texto in (celdas, celdas[::-1]):
            if _SOLO_MARCA.fullmatch(marca) and not _SOLO_MARCA.fullmatch(texto):
                return [f"{_TAG.sub('', marca).strip()} {texto}"]
    return celdas


def _lines(pages: List[str], ampliar: bool = False) -> List[_Line]:
    """Los renglones del documento. Con `ampliar` (para leer las marcas de las opciones), también los de las tablas de
    opciones —cada celda es un renglón— y las opciones que van varias en un mismo renglón, una por renglón."""
    out: List[_Line] = []
    for page in pages:
        in_table = False
        celdas: List[str] = []
        for raw in page.splitlines():
            if raw.startswith("[Tabla]"):
                in_table = True
                celdas = []
            elif in_table and raw.startswith("[/Tabla]"):
                in_table = False
                if ampliar and (sum(1 for c in celdas if _CELDA_CON_ROTULO.match(c) or quitar_casilla(_TAG.sub("", c))[1] is not None) >= 2
                                or any(len(_ROTULO_EN_LINEA.findall(_ETIQUETA.sub("", c))) >= 2 for c in celdas)):
                    for c in celdas:
                        for parte in _partir_opciones(c):
                            out.append(_Line(parte))
                celdas = []
            elif in_table:
                celdas += _celdas_de_fila(raw)
            elif raw.strip():
                for parte in (_partir_opciones(raw) if ampliar else [raw]):
                    out.append(_Line(parte))
    return out


def _mark_color(lines: List[_Line]) -> Optional[str]:
    """La marca que el documento usa para señalar respuestas (un color, o
    resaltado/subrayado/negrita): la más frecuente entre líneas cortas que
    parecen opciones (los títulos marcados son pocos y largos o terminan
    en ":"/"?")."""
    counts = Counter(
        ln.colors for ln in lines
        if ln.colors and ln.colors != CURSIVA and len(ln.plain) <= 140 and not ln.plain.rstrip().endswith(("?", ":"))
    )
    if not counts:
        return None
    color, n = counts.most_common(1)[0]
    return color if n >= 2 else None


def detectar_marca(pages: List[str]) -> Optional[str]:
    """¿Marca este documento las respuestas de verdad? Como _mark_color, pero
    la NEGRITA solo cuenta en líneas con forma de opción ("b) …"): los
    títulos y encabezados en negrita ("CLAVE DE RESPUESTAS") son comunes y no
    señalan ninguna respuesta. Lo usa el pipeline para decidir si vale la
    pena el reintento de calidad de la IA (hasta 3 llamadas completas)."""
    counts = Counter(
        ln.colors for ln in _lines(pages, ampliar=True)
        if ln.colors and ln.colors != CURSIVA and len(ln.plain) <= 140 and not ln.plain.rstrip().endswith(("?", ":"))
        and (ln.colors != "negrita" or _LABEL_LETRA.match(ln.plain))
    )
    if not counts:
        return None
    color, n = counts.most_common(1)[0]
    return color if n >= 2 else None


def _ancla_de_completar(lines: List[_Line], texto: str, espacios: List[tuple], start: int) -> Optional[int]:
    """El renglón de un «Completar»: el que trae, en orden, todo el texto que va entre sus espacios (en el documento hay rayas,
    puntos o letras donde aquí hay «[A: …]»). Si el enunciado sigue en los renglones de abajo, el último de ellos."""
    trozos, corte = [], 0
    for ini, fin, *_ in espacios:
        trozos.append(texto[corte:ini])
        corte = fin
    trozos = [t for t in (_norm(x).strip(" .,;:()_[]") for x in [*trozos, texto[corte:]]) if t]
    if sum(map(len, trozos)) < 10:
        return None
    for i in range(start, len(lines)):
        if trozos[0][:25] not in lines[i].norm and trozos[-1][:25] not in lines[i].norm:
            continue
        junto = ""
        for j in range(i, min(len(lines), i + 8)):
            junto += " " + lines[j].norm
            hechos = desde = 0
            for t in trozos:
                k = junto.find(t, desde)
                if k < 0:
                    break
                desde, hechos = k + len(t), hechos + 1
            if hechos == len(trozos):
                return j
    return None


def _find_anchor(lines: List[_Line], stem: str, start: int) -> Optional[int]:
    if "[" in stem:
        espacios = find_cloze_brackets(stem)
        if espacios:
            hallada = _ancla_de_completar(lines, stem, espacios, start)
            if hallada is not None:
                return hallada
    key = _norm(stem)[:40]
    # Desde el final del enunciado hacia atrás: la última línea del
    # enunciado es la que queda justo antes de las opciones.
    probes = [key]
    tail = _norm(stem)[-35:]
    if tail and tail != key:
        probes.append(tail)
    for probe in probes:
        if len(probe) < 12:
            continue
        for i in range(start, len(lines)):
            if probe[:25] in lines[i].norm or (len(lines[i].norm) >= 12 and lines[i].norm in probe):
                return i
    return None


def _option_line(lines: List[_Line], lo: int, hi: int, option: str) -> Optional[int]:
    # Primero el renglón que dice EXACTAMENTE la opción: «char*» no es «char» con una marca si existen las dos.
    completa = _norm(option)
    exacta = [i for i in range(lo, hi) if completa and lines[i].completo == completa]
    if len(exacta) == 1:
        return exacta[0]
    opt = _norm(quitar_marca_texto(quitar_casilla(option)[0])[0])
    if not opt:
        return None
    for i in range(lo, hi):
        ln = lines[i].norm
        if not ln:
            continue
        if ln == opt or (len(opt) >= 12 and ln.startswith(opt[:40])) or (len(ln) >= 12 and opt.startswith(ln)):
            return i
    return None


def _anchors(questions: List[Dict[str, Any]], lines: List[_Line]) -> List[Optional[int]]:
    """Línea donde termina el enunciado de cada pregunta (None si no se ubica)."""
    anchors: List[Optional[int]] = []
    cursor = 0
    for q in questions:
        stem = (q.get("data") or {}).get("stem") or (q.get("data") or {}).get("text") or ""
        a = _find_anchor(lines, stem, cursor) if stem else None
        anchors.append(a)
        if a is not None:
            cursor = a + 1
    return anchors


def _candidates(questions: List[Dict[str, Any]], lines: List[_Line], anchors: List[Optional[int]],
                only: Optional[str]) -> Tuple[int, List[Tuple[Dict[str, Any], List[str], List[int]]]]:
    """
    (preguntas ubicadas, [(pregunta, opciones marcadas, sus índices base 0 en
    las letras ordenadas de las opciones)]). Con `only`, la
    marca de respuesta es esa. Sin `only` (marcas mezcladas), cada pregunta
    usa la marca que traigan sus propias opciones, con tal de que sea UNA
    sola: si en la misma pregunta hay dos marcas distintas, no se decide.
    """
    located = 0
    candidates: List[Tuple[Dict[str, Any], List[str], List[int]]] = []
    for idx, q in enumerate(questions):
        if q.get("type") != "multichoice" or anchors[idx] is None:
            continue
        lo = anchors[idx] + 1
        hi = next((a for a in anchors[idx + 1:] if a is not None and a > lo), len(lines))
        options: Dict[str, str] = q["data"].get("options") or {}
        found = {L: _option_line(lines, lo, hi, text) for L, text in options.items()}
        if not options or any(v is None for v in found.values()):
            continue
        # Dos letras distintas no pueden apuntar a la MISMA línea: si pasa,
        # una coincidencia difusa (una opción cuyo texto es prefijo del de
        # otra, ej. "Estructura de datos abstracta" y "... compleja") le
        # "robó" la línea a su vecina — no se puede confiar en esta
        # ubicación, así que se descarta la pregunta entera (mismo criterio
        # que "falta alguna opción", ver docstring del módulo).
        if len(set(found.values())) != len(found):
            continue
        located += 1
        marks = {L: (None if lines[i].colors == MARCA_TEXTO and lines[i].final_ambiguo
                     and _FINAL_AMBIGUO.search(options[L] or "") else lines[i].colors) for L, i in sorted(found.items())}
        if only != CURSIVA:
            marks = {L: (None if m == CURSIVA else m) for L, m in marks.items()}
        # Una casilla por opción, unas marcadas y otras no: eso es la respuesta, sin importar los colores.
        casillas = {L: lines[i].casilla for L, i in sorted(found.items())}
        if None not in casillas.values() and any(casillas.values()) and not all(casillas.values()):
            marks = {L: MARCA_TEXTO if puesta else None for L, puesta in casillas.items()}
        if only is not None:
            letters = [L for L, m in marks.items() if m == only]
        else:
            distinct = {m for m in marks.values() if m}
            letters = [L for L, m in marks.items() if m] if len(distinct) == 1 else []
        marked = [options[L] for L in letters]
        orden = sorted(options)
        indices = [orden.index(L) for L in letters]
        # Sin marca, o con TODAS las opciones marcadas (ej. un examen que
        # pone todas las opciones en negrita): eso no señala una respuesta.
        if marked and len(marked) < len(options):
            candidates.append((q, marked, indices))
    return located, candidates


def resolve_answer_marks(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                         pages: List[str]) -> Dict[str, Any]:
    """
    Para cada pregunta multichoice, ubica su bloque en el texto enriquecido
    (entre su enunciado y el de la siguiente pregunta) y cada opción. Si
    TODAS se encuentran y algunas (no todas) llevan la marca del documento
    (un color, resaltado, subrayado o negrita), la respuesta pasa a ser
    exactamente las opciones marcadas.

    Solo se aplica si la marca funciona de verdad como sistema de
    respuestas: en al menos 2 preguntas y en al menos el 30 % de las que se
    pudieron ubicar. Muchos exámenes usan negrita o color para títulos o
    para destacar una palabra: una opción marcada de casualidad no debe
    reemplazar la respuesta de la clave.

    1.º se prueba la marca dominante del documento. 2.º, si esa sola no
    alcanza (un docente que subraya en una pregunta, resalta en otra y pone
    negrita en la siguiente), se prueban TODAS las marcas juntas, con los
    mismos umbrales aplicados al conjunto ("mixta").

    Las preguntas cuya respuesta viene de una clave explícita del documento
    (answer_key[n]["from_key"], ver schema_adapter) no se tocan: la clave
    del documento manda sobre una marca. Cuentan para decidir si la marca
    es un sistema de respuestas, pero no se sobrescriben.

    Devuelve {"mark": nombre de la marca o None, "applied": preguntas cuya
    respuesta salió de la marca, "changed": cuántas cambiaron respecto a
    lo que dijo el modelo}.
    """
    result = {"mark": None, "applied": 0, "changed": 0}
    _quitar_casillas_copiadas(questions)
    lines = _lines(pages, ampliar=True)
    anchors = _anchors(questions, lines)
    dominant = _mark_color(lines)

    chosen: List[Tuple[Dict[str, Any], List[str], List[int]]] = []
    for mark, only in ((dominant, dominant), (MIXED_MARKS, None)):
        if mark is None:
            continue
        located, candidates = _candidates(questions, lines, anchors, only)
        if len(candidates) >= 2 and len(candidates) >= 0.3 * located:
            result["mark"], chosen = mark, candidates
            break
    if not chosen and not any(ln.colors and ln.colors != CURSIVA for ln in lines if _LABEL_LETRA.match(ln.plain)):
        # Cursiva: solo si NINGUNA opción del documento lleva otra marca y casi todas las preguntas (70 %, al menos 3)
        # tienen exactamente una opción en cursiva. Un nombre científico en cursiva no es una respuesta.
        located, candidates = _candidates(questions, lines, anchors, CURSIVA)
        if len(candidates) >= 3 and len(candidates) >= 0.7 * located:
            result["mark"], chosen = CURSIVA, candidates
    if not chosen:
        return result

    for q, marked, indices in chosen:
        new_answer = " | ".join(marked)
        entry = answer_key.setdefault(q["num"], {"type": "multichoice"})
        # La clave que el documento trae de forma explícita manda: una marca
        # (negrita, color) que cae por casualidad en otra opción no la pisa.
        if entry.get("from_key"):
            continue
        if entry.get("answer") != new_answer:
            entry["answer"] = new_answer
            result["changed"] += 1
        # Las opciones marcadas también como ÍNDICES: una opción como «x | y»
        # no se parte al leer de nuevo la respuesta (ver modelo.py).
        entry["correct_idx"] = indices
        q["data"]["answer_from_marks"] = True
        _limpiar_marcas_escritas(q, entry)
        result["applied"] += 1
    if not result["applied"]:
        result["mark"] = None
    return result


def _quitar_casillas_copiadas(questions: List[Dict[str, Any]]) -> None:
    """Si la IA copió la casilla del documento en TODAS las opciones («☐ Marte», «☒ Júpiter»), se quita: el estudiante la
    vería. Con una sola podría ser parte del texto."""
    for q in questions:
        opciones = (q.get("data") or {}).get("options") if q.get("type") == "multichoice" else None
        if not opciones:
            continue
        limpias = {L: quitar_casilla(str(t)) for L, t in opciones.items()}
        estados = [estado for _t, estado in limpias.values()]
        # Alguna tiene que estar vacía: «f (x)», «g (x)» y «h (x)» no son tres casillas marcadas.
        if len(limpias) >= 2 and None not in estados and False in estados:
            for L, (texto, _estado) in limpias.items():
                opciones[L] = texto.strip()


def _limpiar_marcas_escritas(q: Dict[str, Any], entry: Dict[str, Any]) -> None:
    """Si la IA copió la marca dentro de la opción («Júpiter ✓», «*b) …»), se quita: el estudiante la vería."""
    opciones = q["data"].get("options") or {}
    for L, texto in list(opciones.items()):
        limpio, tenia = quitar_marca_texto(texto)
        if tenia and not _FINAL_AMBIGUO.search(str(texto)):
            opciones[L] = limpio.strip()
    if entry.get("correct_idx") and opciones:
        orden = sorted(opciones)
        entry["answer"] = " | ".join(opciones[orden[i]] for i in entry["correct_idx"] if i < len(orden))


# ── Cuadros de marcas (REGLA 10) ─────────────────────────────────────────────

_CELDA_MARCADA = {"x", "(x)", "[x]", "✓", "✔", "✅", "☑", "☒", "🗹", "●", "◉", "■", "*"}


def resolve_table_marks(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                        tables: List[List[List[str]]]) -> int:
    """
    Para cada emparejamiento, busca la tabla cuyas filas coinciden con su
    Columna A; si en cada fila hay exactamente UNA celda marcada (x/X), la
    pareja de esa fila es el encabezado de esa columna — leído de la
    estructura de la tabla, no deducido por el significado.
    """
    changed = 0
    for q in questions:
        if q.get("type") != "matching":
            continue
        col_a: Dict[str, str] = q["data"].get("col_a") or {}
        col_b: Dict[str, str] = q["data"].get("col_b") or {}
        if not col_a or not col_b:
            continue
        b_by_norm = {_norm(v): k for k, v in col_b.items()}
        for table in tables:
            if len(table) < 2:
                continue
            # El encabezado es la primera fila, salvo que esa sea un título o una
            # fila superior de celdas combinadas (que no nombra ninguna columna
            # B): entonces es la primera de las 3 primeras filas que sí las
            # nombra. Si ninguna lo hace, todo sigue como antes (no hay pareja).
            hdr = next((i for i in range(min(3, len(table) - 1))
                        if any(_norm(c) in b_by_norm for c in table[i][1:] if str(c or "").strip())), 0)
            header = [_norm(c) for c in table[hdr]]
            rows = {_norm(r[0]): r for r in table[hdr + 1:] if r and r[0]}
            pairs: Dict[str, str] = {}
            for num, item in col_a.items():
                row = rows.get(_norm(item))
                if row is None:
                    break
                marks = [j for j, c in enumerate(row[1:], start=1) if str(c or "").strip().lower() in _CELDA_MARCADA]
                if len(marks) != 1 or marks[0] >= len(header):
                    break
                letter = b_by_norm.get(header[marks[0]])
                if letter is None:
                    break
                pairs[num] = letter
            if len(pairs) != len(col_a):
                continue
            ordered = sorted(pairs.items(), key=lambda kv: int(kv[0]))
            new_answer = "; ".join(f"{k}-{v}" for k, v in ordered)
            entry = answer_key.setdefault(q["num"], {"type": "matching"})
            if entry.get("from_key"):
                break  # la clave explícita del documento manda sobre la tabla
            if entry.get("answer") != new_answer:
                entry["answer"] = new_answer
                entry["pairs"] = dict(ordered)
                changed += 1
            q["data"]["answer_from_marks"] = True
            break
    return changed


# ── Emparejamiento resuelto con CÓDIGOS en la tabla ──────────────────────────
# Pareo muy común en los parciales (caso del usuario, 5-dic-2026): una tabla de cuatro columnas
#   [código A | texto A | código B | texto B]
# donde cada texto de la columna B lleva el código del de la columna A que le corresponde. El código puede ser una
# letra, un número o una combinación («ABC», «XWV», «12»). Sin esto la IA decidía la pareja por el significado y
# salía «para revisar» aunque el documento la dijera. Solo se acepta si la tabla lo dice sin dudas.

def _codigo(s: Any) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).strip().upper()
    return re.sub(r"[\s.):\-]+", "", s)


def _es_codigo(s: Any) -> bool:
    c = _codigo(s)
    return 0 < len(c) <= 6 and len(str(s or "").split()) <= 2


def _coincide(celda: Any, texto: Any) -> bool:
    a, b = _norm(celda), _norm(texto)
    if not a or not b:
        return False
    if a == b:
        return True
    corto, largo = sorted((a, b), key=len)
    # La IA a veces recorta o corrige una palabra; el PDF parte las celdas en renglones.
    return len(corto) >= 12 and len(corto) >= 0.85 * len(largo) and corto in largo


def _columna_de(tabla: List[List[str]], textos: List[str]) -> Optional[Tuple[int, Dict[str, int]]]:
    """La columna donde están TODOS los textos (cada uno en una fila distinta) y la fila de cada uno."""
    ancho = max((len(f) for f in tabla), default=0)
    for j in range(ancho):
        filas: Dict[str, int] = {}
        for t in textos:
            i = next((i for i, f in enumerate(tabla) if j < len(f) and i not in filas.values() and _coincide(f[j], t)),
                     None)
            if i is None:
                break
            filas[t] = i
        if len(filas) == len(textos):
            return j, filas
    return None


def _columna_de_codigos(tabla: List[List[str]], j: int, filas: List[int], excluir: Tuple[int, ...],
                        vacios: bool) -> Optional[int]:
    """La columna vecina de j con un código en cada una de esas filas (o vacía, si `vacios`)."""
    for k in (j - 1, j + 1):
        if k < 0 or k in excluir:
            continue
        celdas = [tabla[i][k] if k < len(tabla[i]) else "" for i in filas]
        llenas = [c for c in celdas if str(c or "").strip()]
        if not llenas and not vacios:
            continue
        if all(_es_codigo(c) for c in llenas) and (vacios or len(llenas) == len(celdas)):
            return k
    return None


def resolve_code_matching(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                          tables: List[List[List[str]]]) -> int:
    """Pareos con códigos (ver arriba). Devuelve cuántos cambió.

    Reglas para no inventar: los códigos de la columna A no se repiten; cada uno tiene UNA pareja en la B; si TODAS
    las parejas quedan fila con fila, los códigos son solo números de fila (1-1, 2-2…) y no una clave. Si un código
    de la A no está en la B (una errata: «ñ» por «MNO») y queda UNA sola de cada lado, se emparejan por descarte,
    pero sin marcarla como leída del documento: queda para revisar.
    """
    changed = 0
    for q in questions:
        if q.get("type") != "matching":
            continue
        col_a: Dict[str, str] = q["data"].get("col_a") or {}
        col_b: Dict[str, str] = q["data"].get("col_b") or {}
        if len(col_a) < 2 or not col_b:
            continue
        for tabla in tables:
            tabla = [[str(c or "") for c in f] for f in tabla if f]
            en_a = _columna_de(tabla, list(col_a.values()))
            en_b = _columna_de(tabla, list(col_b.values()))
            if not en_a or not en_b or en_a[0] == en_b[0]:
                continue
            (ja, filas_a), (jb, filas_b) = en_a, en_b
            ka = _columna_de_codigos(tabla, ja, list(filas_a.values()), (jb,), vacios=False)
            kb = _columna_de_codigos(tabla, jb, list(filas_b.values()), (ja, ka) if ka is not None else (ja,), vacios=True)
            if ka is None or kb is None:
                continue
            fila_a = {n: filas_a[t] for n, t in col_a.items()}
            fila_b = {l: filas_b[t] for l, t in col_b.items()}
            cod_a = {n: _codigo(tabla[i][ka]) for n, i in fila_a.items()}
            cod_b = {l: _codigo(tabla[i][kb]) if kb < len(tabla[i]) else "" for l, i in fila_b.items()}
            if len(set(cod_a.values())) != len(cod_a) or not any(cod_b.values()):
                break      # códigos repetidos en la A, o la B sin códigos (examen sin resolver): no hay clave
            por_codigo: Dict[str, List[str]] = {}
            for l, c in cod_b.items():
                if c:
                    por_codigo.setdefault(c, []).append(l)
            if any(len(v) > 1 for v in por_codigo.values()):
                break      # dos de la B con el mismo código: no se sabe cuál es
            pares = {n: por_codigo[c][0] for n, c in cod_a.items() if c in por_codigo}
            sueltas_a = [n for n in col_a if n not in pares]
            sueltas_b = [l for l, c in cod_b.items() if c and c not in cod_a.values()]
            por_descarte = False
            if sueltas_a:
                if len(sueltas_a) == 1 and len(sueltas_b) == 1 and len(col_a) == len(col_b):
                    pares[sueltas_a[0]] = sueltas_b[0]
                    por_descarte = True
                else:
                    break
            if all(fila_a[n] == fila_b[l] for n, l in pares.items()):
                break      # todo fila con fila: son números de fila, no una clave
            ordenados = sorted(pares.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else str(kv[0]))
            nueva = "; ".join(f"{k}-{v}" for k, v in ordenados)
            entrada = answer_key.setdefault(q["num"], {"type": "matching"})
            if entrada.get("from_key"):
                break      # la clave explícita del documento manda
            if entrada.get("answer") != nueva:
                entrada["answer"] = nueva
                entrada["pairs"] = dict(ordenados)
                changed += 1
            if not por_descarte:
                q["data"]["answer_from_marks"] = True
                q["data"]["_pareo_por_codigos"] = True     # solo para el aviso (pipeline lo quita)
            break
    return changed


# ── Pareo con la letra escrita en el renglón de cada ítem ────────────────────
# «1. Capital de Francia ( c )», «__c__ 1. Capital de Francia», «1. Capital de Francia ___C___» (ataque al motor,
# 5-dic-2026: sin una tabla, la letra que escribió el docente se perdía si la IA no la copiaba).
_CODIGO_EN_ESPACIO = re.compile(r"[\(\[]\s*(?:_+\s*)?([A-Za-z]{1,4})\s*(?:_+\s*)?[\)\]]|(?<!_)_+\s*([A-Za-z]{1,4})\s*_+|^\s*([A-Za-z]{1,4})\s+(?=\d{1,2}\s*[.)\-]\s)")


_ETIQUETA_EN_RENGLON = re.compile(r"(?:^|(?<=\s))(?:[\(\[]\s*)?([A-Za-z]{1,4}|\d{1,2})\s*[.)\]:\-]\s+")


def etiquetas_en_documento(lines: List[_Line], items: Dict[str, str], desde: int = 0) -> Optional[Dict[str, str]]:
    """{etiqueta del documento → clave interna} de los ítems de una columna: la etiqueta que va justo delante del
    texto de cada ítem («a. Santiago», también a mitad de renglón cuando las dos columnas comparten renglón). Así
    una letra escrita por el docente («1-c») apunta al ítem que ÉL rotuló «c», aunque la IA los haya ordenado de
    otra forma. None si algún ítem no se encuentra o dos comparten etiqueta."""
    salida: Dict[str, str] = {}
    for clave, texto in items.items():
        objetivo = _norm(texto)
        if not objetivo:
            return None
        hallada = None
        for ln in lines[desde:]:
            marcas = list(_ETIQUETA_EN_RENGLON.finditer(ln.plain))
            for k, m in enumerate(marcas):
                fin = marcas[k + 1].start() if k + 1 < len(marcas) else len(ln.plain)
                trozo = _norm(ln.plain[m.end():fin])
                if trozo and (trozo == objetivo or (len(objetivo) >= 12 and trozo.startswith(objetivo[:40]))
                              or (len(trozo) >= 12 and objetivo.startswith(trozo))):
                    hallada = _codigo(m.group(1))
                    break
            if hallada:
                break
        if not hallada or hallada in salida:
            return None
        salida[hallada] = clave
    return salida


def _renglon_de(lines: List[_Line], texto: str, desde: int) -> Optional[int]:
    clave = _norm(texto)
    if len(clave) < 4:
        return None
    for i in range(desde, len(lines)):
        n = lines[i].norm
        if n == clave or (len(clave) >= 12 and clave in n) or (len(n) >= 12 and n.startswith(clave[:40])):
            return i
    return None


def _es_rotulo_de(despues: str, textos_b: List[str]) -> bool:
    """¿Lo que sigue a la letra es el texto de un ítem de la columna B? Entonces la letra lo rotula."""
    resto = _norm(despues)
    return any(resto == t or resto.startswith(t + " ") or (len(t) >= 12 and resto.startswith(t[:40]))
               for t in textos_b)


def resolve_inline_matching(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                            pages: List[str]) -> int:
    """Pareos fuera de tabla con la letra de la columna B escrita junto a cada ítem de la A. Cada ítem de la B se
    busca con su etiqueta («a.», «(B)», «ABC)») para saber a cuál apunta cada letra. Solo si TODOS los de la A
    traen una letra que existe en la B y no se repite (con una sola que falte de cada lado, por descarte y para
    revisar, como en resolve_code_matching). Un examen sin resolver («( ___ )») no tiene letras: no se toca."""
    lines = _lines(pages)
    cambiadas = 0
    for q in questions:
        if q.get("type") != "matching":
            continue
        col_a: Dict[str, str] = q["data"].get("col_a") or {}
        col_b: Dict[str, str] = q["data"].get("col_b") or {}
        if len(col_a) < 2 or len(col_b) < 2:
            continue
        entrada = answer_key.setdefault(q["num"], {"type": "matching"})
        if entrada.get("from_key") or q["data"].get("answer_from_marks"):
            continue      # la clave del documento o una tabla ya la resolvieron: no se toca
        inicio = _find_anchor(lines, q["data"].get("stem") or "", 0) or 0
        # La B: su etiqueta en el documento → su letra interna.
        b_por_codigo = etiquetas_en_documento(lines, col_b, inicio)
        if not b_por_codigo:
            continue
        textos_b = [t for t in (_norm(v) for v in col_b.values()) if t]
        pares: Dict[str, str] = {}
        sin_letra: List[str] = []
        for n, texto in col_a.items():
            i = _renglon_de(lines, texto, inicio)
            if i is None:
                pares = {}
                break
            # Con las dos columnas en el mismo renglón («1. Francia ( )   (a) Roma»), la letra seguida del texto de un
            # ítem de la B es su RÓTULO, no la respuesta.
            codigos = [c for m in _CODIGO_EN_ESPACIO.finditer(lines[i].plain)
                       if not _es_rotulo_de(lines[i].plain[m.end():], textos_b)
                       for c in m.groups() if c and _codigo(c) in b_por_codigo
                       and _norm(texto) not in _norm(c)]
            if len(codigos) == 1:
                pares[n] = b_por_codigo[_codigo(codigos[0])]
            elif not codigos:
                sin_letra.append(n)
            else:
                pares = {}
                break
        if not pares or len(set(pares.values())) != len(pares):
            continue
        por_descarte = False
        if sin_letra:
            libres = [l for l in col_b if l not in pares.values()]
            if len(sin_letra) == 1 and len(libres) == 1 and len(col_a) == len(col_b):
                pares[sin_letra[0]] = libres[0]
                por_descarte = True
            else:
                continue
        ordenados = sorted(pares.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else str(kv[0]))
        entrada["answer"] = "; ".join(f"{k}-{v}" for k, v in ordenados)
        entrada["pairs"] = dict(ordenados)
        if not por_descarte:
            q["data"]["answer_from_marks"] = True
            q["data"]["_pareo_por_codigos"] = True
        cambiadas += 1
    return cambiadas


# ── Verdadero/falso marcado en el propio documento ───────────────────────────
# "( X ) Verdadero   (   ) Falso", "[x] Falso", o la palabra en color /
# resaltado / subrayado / negrita. Sin esto la respuesta la decidía el modelo
# (tests/eval x01: con "( X ) Verdadero" en "El español es el idioma oficial de
# Brasil" devolvía "Falso", lo que él cree cierto y no lo que marcó el docente).

_TF_WORD = {"verdadero": "Verdadero", "cierto": "Verdadero", "v": "Verdadero", "falso": "Falso", "f": "Falso"}
_TF_BOX_X = r"(?:[\(\[]\s*[xX✓✔]\s*[\)\]]|[☑☒✓✔✅🗹●◉⦿■])"
_TF_BOX_EMPTY = r"(?:[\(\[]\s*[\)\]]|[☐□▢◻○◯❑❏⬜])"
# "v" y "f" sueltas solo valen como palabra si NO van pegadas a un paréntesis o
# corchete: "f(x)" y "v[x]" son una función o un arreglo, no "Falso" con una
# casilla marcada (una respuesta inventada).
_TF_WORD_RX = r"\b(verdadero|falso|cierto|v(?![\(\[])|f(?![\(\[]))\b"
# Una casilla (marcada o vacía) y la palabra "Verdadero"/"Falso" (o V/F), en
# el orden que sea: la casilla puede ir ANTES ("(X) Verdadero", el que ya se
# reconocía) o DESPUÉS ("Verdadero (X)", igual de común al escribir a mano).
# Emparejar por CERCANÍA en el texto ("la casilla más próxima") no basta: en
# "(  ) Verdadero  (X) Falso" la casilla marcada queda más cerca de
# "Verdadero" que de su propia palabra "Falso" (que viene DESPUÉS de ella).
# En cambio, la secuencia de casillas y palabras sí seguía un orden fijo en
# todos los formatos vistos: SIEMPRE casilla-palabra-casilla-palabra… o
# SIEMPRE palabra-casilla-palabra-casilla…, nunca mezclado dentro de la
# misma pregunta. Por eso se arma la secuencia completa de tokens (caja o
# palabra, en el orden en que aparecen) y se decide la convención por el
# PRIMER token: si empieza con una caja, cada caja se empareja con la
# palabra que la sigue; si empieza con una palabra, con la que la precede.
_TF_TOKEN = re.compile(rf"(?P<box>{_TF_BOX_X}|{_TF_BOX_EMPTY})|(?P<word>{_TF_WORD_RX})", re.IGNORECASE)
# (La cursiva no cuenta: es la marca más débil y solo se usa en las opciones de selección múltiple.)
_TF_MARKED_WORD = re.compile(r"⟦(?!cursiva⟧)([a-záéíóú]+)⟧\s*(verdadero|falso|cierto|v|f)\s*⟦/\1⟧", re.IGNORECASE)


def _tf_mark(raw_lines: List[str]) -> Optional[str]:
    text = " ".join(raw_lines)
    # (tipo, valor, inicio, fin) de cada token: el emparejamiento exige que
    # casilla y palabra estén pegadas (solo espacios o ":" entre ambas). Sin
    # esto, en "Si f (x) = 2x…" la casilla "(x)" se emparejaba con la "f".
    tokens = [("box", bool(re.search(r"[xX☑☒✓✔✅🗹●◉⦿■]", m.group("box"))), m.start(), m.end()) if m.group("box") is not None
              else ("word", _TF_WORD[m.group("word").lower()], m.start(), m.end())
              for m in _TF_TOKEN.finditer(text)]

    def pegados(a, b) -> bool:
        return not text[a[3]:b[2]].strip(" \t:")

    found = set()
    if tokens:
        casilla_primero = tokens[0][0] == "box"
        i = 0
        while i < len(tokens) - 1:
            a, b = tokens[i], tokens[i + 1]
            if casilla_primero and a[0] == "box" and b[0] == "word" and pegados(a, b):
                if a[1]:
                    found.add(b[1])
                i += 2
            elif not casilla_primero and a[0] == "word" and b[0] == "box" and pegados(a, b):
                if b[1]:
                    found.add(a[1])
                i += 2
            else:
                i += 1

    found |= {_TF_WORD[m.group(2).lower()] for m in _TF_MARKED_WORD.finditer(text)}
    return found.pop() if len(found) == 1 else None


# ── Respuestas que la IA puso sin que el documento las diga ──────────────────

_HABLA_DE_RESPUESTA = re.compile(r"\b(?:respuestas?|claves?|correct[ao]s?|soluci[oó]n(?:es|ario)?|pauta|rptas?|gabarito|answers?|key)\b",
                                 re.IGNORECASE)
_INDICACION = re.compile(r"\b(?:seleccion[ae]|marqu?[ae]|elij[ae]|elige|escoj[ae]|escoge|encierr[ae]|indi[cq]u?[ae]|subray[ae]|coloqu?[ae]|escrib[ae]|rellen[ae]|contest[ae]|respond[ae]|lea|cada)(?:n|r|s)?\b",
                         re.IGNORECASE)
_PAR_DE_CLAVE = re.compile(r"(?<!\w)\d{1,3}\s?[-.:)]?\s?\(?[A-Ha-h]\b(?!\s?[.)]\s?\w)")


# «III. Respuesta corta» nombra un tipo de pregunta: no dice ninguna respuesta.
_TIPO_CON_RESPUESTA = re.compile(r"\brespuestas?\s(?:cortas?|breves?|num[eé]ricas?|abiertas?|m[uú]ltiples?)\b(?!\s?:\s?\S)|\bcorrecto\so\sincorrecto\b", re.IGNORECASE)


_NUMERO_MARCADO = re.compile(r"^\s{0,9}⟦([a-záéíóú]+)⟧\s{0,3}(?:pregunta\s)?\d{1,3}\s?[.):]{0,2}\s{0,3}⟦/\1⟧", re.IGNORECASE)
_TITULO_DE_PARTE = re.compile(r"^\s{0,9}(?:(?:parte|secci[oó]n|bloque)\s(?:[IVX]{1,4}|[A-H]|\d{1,2})\b|(?:I{1,3}|IV|VI{0,3}|IX|X)\s?[.)\-–—]\s?\S|(?:I{1,3}|IV|VI{0,3})\sparte\b)", re.IGNORECASE)


def quitar_sin_respaldo(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]], pages: List[str],
                        paginas_con_senales: Optional[Sequence[int]] = None) -> int:
    """
    Con figuras en el documento, la IA contesta a veces preguntas que nadie marcó y dice que lo estaban (medido con Gemini
    real en la 3.29: 12 de 12, y pedírselo en las instrucciones no cambia nada). Sin marca no se inventa respuesta: se
    quita, y la pregunta queda sin contestar para el docente.

    Solo si se puede DEMOSTRAR que el documento no la dice: sus opciones están en el texto sin ninguna marca, ningún
    renglón habla de respuestas ni parece una clave, y en su página no se ve nada que pudiera señalarla
    (`paginas_con_senales`: un chulo dibujado a mano sí lo lee la IA; None en un Word, donde la IA no ve la página). Ante
    la duda queda como estaba, con su aviso de «la IA dedujo la respuesta». Selección múltiple y verdadero o falso.
    """
    lines = _lines(pages, ampliar=True)
    anchors = _anchors(questions, lines)
    if any(a is None for a in anchors):
        return 0
    propias: set = set()                      # renglones de enunciados y opciones: ahí «respuesta» no dice nada
    casos = []
    for idx, q in enumerate(questions):
        lo = anchors[idx]
        hi = next((a for a in anchors[idx + 1:] if a > lo), len(lines))
        stem = _norm((q.get("data") or {}).get("stem") or (q.get("data") or {}).get("text") or "")
        propias |= {i for i in range(max(0, lo - 6), min(hi, lo + 6)) if lines[i].norm and lines[i].norm in stem} | {lo}
        opciones = ((q.get("data") or {}).get("options") or {}) if q.get("type") == "multichoice" else {}
        donde = [_option_line(lines, lo + 1, hi, str(t)) for t in opciones.values()]
        propias |= {i for i in donde if i is not None}
        casos.append((q, lo, hi, opciones, donde))
    for i, ln in enumerate(lines):
        if i in propias:
            continue
        if _HABLA_DE_RESPUESTA.search(_TIPO_CON_RESPUESTA.sub(" ", ln.plain)) and not _INDICACION.search(ln.plain) \
                or len(ln.plain) < 200 and (len(_PAR_DE_CLAVE.findall(ln.plain)) >= 2 or _PAR_DE_CLAVE.fullmatch(ln.plain.strip())):
            return 0
    quitadas = 0
    for q, lo, hi, opciones, donde in casos:
        entry = answer_key.get(q["num"]) or {}
        d = q.get("data") or {}
        if not entry.get("answer") or entry.get("from_key") or d.get("answer_from_marks"):
            continue
        if paginas_con_senales is not None and (not d.get("page") or d["page"] in paginas_con_senales):
            continue
        # Una casilla vacía («☐ a) Marte») no señala nada; una marcada, sí. Tampoco un número o un título en negrita.
        if any(_TAG.search(_NUMERO_MARCADO.sub("", lines[i].raw)) or lines[i].casilla or quitar_marca_texto(lines[i].plain)[1]
               for i in range(lo + 1, hi) if i in donde or not _TITULO_DE_PARTE.match(lines[i].plain)):
            continue
        if q.get("type") == "multichoice":
            if len(opciones) < 2 or None in donde or len(set(donde)) != len(donde):
                continue
            if len({lines[i].plain.isupper() for i in donde}) > 1 or any(lines[i].completo != lines[i].norm and lines[i].casilla is None for i in donde):
                continue                      # una sola en mayúsculas, o con algo escrito al lado
        elif q.get("type") == "truefalse":
            texto = " ".join(_NUMERO_MARCADO.sub("", ln.raw) for ln in lines[lo:hi] if ln is lines[lo] or not _TITULO_DE_PARTE.match(ln.plain))
            palabras = [_TF_WORD[m.group("word").lower()] for m in _TF_TOKEN.finditer(texto) if m.group("word")]
            if _TAG.search(texto) or sorted(palabras) not in ([], ["Falso", "Verdadero"]) or re.search(r"[xX✓✔☑☒]\s?[)\]]", texto):
                continue
        else:
            continue
        entry["answer"] = ""
        entry.pop("correct_idx", None)
        quitadas += 1
    return quitadas


# La respuesta ESCRITA en el espacio del verdadero/falso: «7. V  El agua…», «( F ) La Luna…», «__V__ El agua…», o al
# final «… nivel del mar. (V)». Una V o F suelta solo en MAYÚSCULA (una «v» minúscula puede ser parte del texto); al
# final, siempre dentro de paréntesis, corchetes o rayas.
_TF_ESCRITA_DELANTE = re.compile(
    r"^\s*(?:(?:pregunta\s*)?\d{1,3}\s*[.):-]\s*)?(?:_+\s*)?(?:[\(\[]\s*(?:_+\s*)?)?(?P<v>verdadero|falso|cierto|V|F)"
    r"(?:\s*(?:_+\s*)?[\)\]])?(?:\s*_+)?\s+(?P<resto>\S.*)$")
_TF_ESCRITA_DETRAS = re.compile(
    r"^(?P<resto>.*\S)\s*(?:[\(\[]\s*(?:_+\s*)?(?P<v1>verdadero|falso|cierto|[VFvf])\s*(?:_+\s*)?[\)\]]"
    r"|_\s*(?P<v2>verdadero|falso|cierto|[VFvf])\s*_+)\s*$", re.IGNORECASE)


def _tf_escrita(lineas: List[_Line], enunciado: str) -> Optional[str]:
    """V o F escrita junto al enunciado (ver arriba), solo si el resto del renglón ES el enunciado: así una «V» que
    forma parte del texto («V es una variable») nunca se toma como respuesta."""
    clave = _norm(enunciado)
    if len(clave) < 12:
        return None
    hallado = set()
    for ln in lineas:
        texto = ln.plain.strip()
        m = _TF_ESCRITA_DELANTE.match(texto)
        if m and m.group("v").lower() in _TF_WORD and _norm(m.group("resto")).startswith(clave[:20]):
            hallado.add(_TF_WORD[m.group("v").lower()])
        sin_num = re.sub(r"^\s*(?:(?:pregunta\s*)?\d{1,3}\s*[.):-]\s*)", "", texto, flags=re.IGNORECASE)
        m = _TF_ESCRITA_DETRAS.match(sin_num)
        if m:
            resto = _norm(m.group("resto"))
            if resto and (clave.endswith(resto[-20:]) or resto.endswith(clave[-20:])):
                hallado.add(_TF_WORD[(m.group("v1") or m.group("v2")).lower()])
    return hallado.pop() if len(hallado) == 1 else None


_OTRA_NUMERADA = re.compile(r"^\s{0,12}(?:pregunta\s)?\d{1,3}\s?[.)\-:]{1,2}\s{0,4}\S.{8}", re.IGNORECASE)


def resolve_tf_marks(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                     pages: List[str]) -> int:
    """
    Para cada verdadero/falso, busca en su línea (y las 2 siguientes, hasta la
    pregunta que sigue) UNA casilla marcada o UNA de las dos palabras marcada.
    Si hay exactamente una, esa es la respuesta. Si la misma palabra sale
    marcada en todas las preguntas (con 3 o más), es un estilo del documento
    (ej. "Verdadero" siempre en negrita) y no se aplica nada.
    Devuelve cuántas preguntas quedaron con la respuesta leída de la marca.
    """
    lines = _lines(pages)
    anchors = _anchors(questions, lines)
    found: List[Tuple[Dict[str, Any], str]] = []
    for idx, q in enumerate(questions):
        if q.get("type") != "truefalse" or anchors[idx] is None:
            continue
        lo = anchors[idx]
        hi = next((a for a in anchors[idx + 1:] if a is not None and a > lo), len(lines))
        # Hasta la pregunta que sigue, también si la IA se la saltó: su casilla no es de esta.
        hi = next((j for j in range(lo + 1, min(hi, lo + 3)) if _OTRA_NUMERADA.match(lines[j].plain)), min(hi, lo + 3))
        answer = (_tf_mark([ln.raw for ln in lines[lo:hi]])
                  or _tf_escrita(lines[lo:hi], (q.get("data") or {}).get("stem") or ""))
        if answer:
            found.append((q, answer))
    if not found or (len(found) >= 3 and len({a for _, a in found}) == 1):
        return 0
    aplicadas = 0
    for q, answer in found:
        entry = answer_key.setdefault(q["num"], {"type": "truefalse"})
        if entry.get("from_key"):
            continue  # la clave explícita del documento manda sobre la marca
        entry["answer"] = answer
        q["data"]["answer_from_marks"] = True
        aplicadas += 1
    return aplicadas
