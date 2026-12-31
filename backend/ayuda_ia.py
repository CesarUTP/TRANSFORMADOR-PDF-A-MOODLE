"""
ayuda_ia.py — Botones de IA del editor, para UNA pregunta a la vez:

  «Escribir con IA»      la retroalimentación (opcional: la conversión solo
                         copia la que trae el documento, nunca la inventa).
  «Mejorar redacción»    ortografía, tildes, signos y claridad del
                         enunciado, sin cambiar su contenido. El código
                         comprueba que números, fórmulas y líneas de código
                         siguen iguales; si no, no se aplica.
  «Sugerir respuesta»    (2.0) cuando la clave falta, la IA PROPONE una
                         respuesta con su motivo. El código la valida contra
                         las opciones de la pregunta (una letra que no existe,
                         una pareja repetida o un hueco sin opción se descartan)
                         y el docente decide: nunca se aplica sola.

El docente la pide, la revisa y puede deshacerla. Llamadas pequeñas con
salida de texto plano: con JSON, la IA escribía «\\frac» sin escapar y
«\\f» se leía como un salto de página («rac{4}{4}»).
"""

import base64
import binascii
import difflib
import logging
import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from patrones import entre_parentesis
import formato_documento
import ia_reintentos
import ordenar
import texto_rico
from ia_prompts import PROMPT_RETRO, PROMPT_REDACCION, PROMPT_SUGERIR, PROMPT_ESPERADA, REDACCION_CORREGIR, REDACCION_OTRA_FORMA  # noqa: F401 — los textos viven en ia_prompts.py
from ia_proveedor import ParteIA, SolicitudIA, parte_imagen_b64, parte_texto

MAX_CARACTERES = 600
_TIMEOUT = 60
# Tokens de salida: en los modelos que "piensan", los tokens de razonamiento
# cuentan dentro del tope de tokens de salida, y con un tope justo la respuesta salía
# cortada (o vacía). Holgura amplia: lo que se escribe de verdad es corto.
_TOKENS_RETRO = 4096
_TOKENS_REDACCION = 8192
logger = logging.getLogger(__name__)
_TOKENS_SUGERIR = 4096
_TIPOS = {"multichoice", "truefalse", "matching", "cloze", "essay", "shortanswer", "numerical", "ordering"}
_MIME = {"image/png", "image/jpeg"}

_TIPO_ES = {
    "multichoice": "Selección múltiple", "truefalse": "Verdadero o falso",
    "matching": "Emparejamiento", "cloze": "Completar",
    "essay": "Desarrollo (respuesta abierta)", "shortanswer": "Respuesta corta",
    "numerical": "Respuesta numérica", "ordering": "Ordenar",
}


def _s(v: Any, limite: int = 4000) -> str:
    return str(v if v is not None else "").strip()[:limite]


def _campo(data: Dict[str, Any], campo: str, con_formato: bool, clave: Optional[str] = None, limite: int = 4000) -> str:
    """El texto de un campo; con `con_formato`, con su tabla, su código y sus negritas escritos como los escribe Cato."""
    texto = data.get(campo) if clave is None else (data.get(campo) or {}).get(clave)
    if con_formato and isinstance(texto, str):
        doc = texto_rico.rico_de(data.get("rico"), campo, texto, clave)
        if doc is not None:
            return formato_documento.a_la_ia(texto, doc).strip()[:max(limite, 6000)]
    return _s(texto, limite)


def _lineas_compartido(data: Dict[str, Any], con_formato: bool = False) -> List[str]:
    """El enunciado compartido, si lo hay: sin él la IA no sabría de qué se pregunta."""
    contexto = _campo(data, "contexto", con_formato)
    return ["Enunciado compartido con otras preguntas: " + contexto] if contexto else []


def texto_pregunta(q: Dict[str, Any], respuesta: Any, con_formato: bool = True) -> str:
    """La pregunta en texto legible para la IA, con sus tablas («| a | b |») y su código (```)."""
    tipo = q.get("type")
    data = q.get("data") or {}
    r = respuesta.get("answer") if isinstance(respuesta, dict) else respuesta
    r = _s(r, 2000)
    lineas = [f"PREGUNTA ({_TIPO_ES.get(tipo, tipo)})"]
    lineas += _lineas_compartido(data, con_formato)

    if tipo == "cloze":
        lineas.append("Texto con espacios [letra: opciones]: " + _campo(data, "text", con_formato))
    else:
        lineas.append("Enunciado: " + _campo(data, "stem", con_formato))

    if tipo == "multichoice":
        opciones = data.get("options") or {}
        if isinstance(opciones, dict):
            for letra in list(opciones)[:12]:
                lineas.append(f"  {_s(letra, 3)}) {_campo(data, 'options', con_formato, letra, 500)}")
    elif tipo == "matching":
        col_a = data.get("col_a") or {}
        col_b = data.get("col_b") or {}
        pares = (respuesta.get("pairs") if isinstance(respuesta, dict) else None) or {}
        if isinstance(col_a, dict) and isinstance(col_b, dict) and isinstance(pares, dict):
            lineas.append("Parejas correctas:")
            for k, izq in list(col_a.items())[:20]:
                der = col_b.get(str(pares.get(k, "")), "")
                lineas.append(f"  {_s(izq, 300)} → {_s(der, 300)}")
            r = ""

    elif tipo == "ordering":
        items = {k: _campo(data, "items", con_formato, k, 500) for k in _elementos(data)}
        orden = ordenar.orden_guardado(items, respuesta.get("orden") if isinstance(respuesta, dict) else None, r)
        lineas.append("Elementos en su orden correcto:" if orden else "Elementos (sin su orden correcto):")
        lineas += [f"  {i}. {items[k]}" for i, k in enumerate(orden or items, 1)]
        r = ""

    if tipo in ("essay", "ordering"):
        pass
    elif r and "SIN_RESPUESTA" not in r:
        lineas.append("Respuesta correcta: " + r)
    elif tipo != "matching":
        lineas.append("Respuesta correcta: (no indicada)")
    return "\n".join(lineas)


def _imagenes(q: Dict[str, Any]) -> List[ParteIA]:
    partes = []
    imagenes = (q.get("data") or {}).get("images")
    for im in imagenes[:5] if isinstance(imagenes, list) else []:
        if not isinstance(im, dict) or im.get("mime") not in _MIME:
            continue
        b64 = im.get("b64") or ""
        if not isinstance(b64, str) or len(b64) > 3_000_000:
            continue
        try:
            base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            continue
        partes.append(parte_imagen_b64(im["mime"], b64))
    return partes


def _limpiar(texto: str) -> str:
    texto = texto.strip().strip('"“”').strip()
    texto = re.sub(r"^retroalimentaci[oó]n\s*:\s*", "", texto, flags=re.I)
    texto = re.sub(r"\*\*(.+?)\*\*", r"\1", texto)
    return texto.strip().strip('"“”').strip()[:MAX_CARACTERES]


def _comprobar_fin(resultado) -> None:
    """Una respuesta cortada (MAX_TOKENS) o interrumpida (SAFETY…) no se
    aplica: se vería como un texto completo y no lo es."""
    finish = str(getattr(resultado, "finish_reason", "") or "").upper()
    if finish in ("", "STOP"):
        return
    if finish == "MAX_TOKENS":
        detalle = "La IA no alcanzó a terminar de escribir. Inténtalo de nuevo."
    else:
        detalle = f"La IA interrumpió su respuesta (motivo: {finish}). Inténtalo de nuevo o escríbelo a mano."
    raise HTTPException(status_code=502, detail=detalle)


def _leer(resultado) -> str:
    _comprobar_fin(resultado)
    texto = _limpiar(resultado.text)
    if not texto:
        raise ValueError("retroalimentación vacía")
    return texto


def _llamar(prompt: str, texto: str, imagenes: List[ParteIA], leer, temperatura: float, max_tokens: int) -> Any:
    solicitud = SolicitudIA(instruccion=prompt, partes=[parte_texto(texto)] + imagenes,
                            temperatura=temperatura, max_tokens=max_tokens)
    # Una sola pregunta: pocas esperas de cuota o saturación (el docente
    # está mirando el botón), en vez de los minutos de una conversión larga.
    return ia_reintentos.generar_con_reintentos(solicitud, len(texto), leer, _TIMEOUT,
                                                quota_waits=1, overload_waits=(4, 8), quota_max_seconds=20)


def _comprobar(q: Dict[str, Any]) -> None:
    if q.get("type") not in _TIPOS:
        raise HTTPException(status_code=422, detail="Tipo de pregunta desconocido.")
    data = q.get("data") or {}
    if not _s(data.get("stem") if q.get("type") != "cloze" else data.get("text")):
        raise HTTPException(status_code=422, detail="Escribe primero el enunciado de la pregunta.")


def generar(q: Dict[str, Any], respuesta: Any) -> str:
    """«Escribir con IA»: la retroalimentación de la pregunta."""
    _comprobar(q)
    return _llamar(PROMPT_RETRO, texto_pregunta(q, respuesta), _imagenes(q), _leer, 0.3, _TOKENS_RETRO)


# ── «Mejorar redacción» ─────────────────────────────────────────────────

MAX_ENUNCIADO = 6000


_FORMULA = re.compile(entre_parentesis())
_NUMERO = re.compile(r"\d+(?:[.,]\d+)?")
_CODIGO = re.compile(r"[=(){}\[\];<>]|^\s{2,}\S|\b(?:print|def|return|if|else|for|while|import|class|console|int|float|var|let|const)\b")
# Operadores de código: "==" vs "=", "2**3" vs "2*3", "<" vs ">"… cambian el
# resultado del programa y son fáciles de colar en una corrección de
# redacción. Se comparan como conjunto EN TODO el enunciado (no solo en las
# líneas ya tratadas como "código"), porque un fragmento de código puede ir
# también en una sola línea ("¿Qué imprime print(2**3)?"), donde antes no
# se revisaba nada de esto.
_OPERADOR = re.compile(r"==|!=|<=|>=|\*\*|\+\+|--|[+\-*/%<>=]")
# Negaciones y palabras que invierten el sentido de la pregunta ("NO es" →
# "es", "excepto" → nada): un cambio aquí invierte lo que se pregunta.
_NEGACION = re.compile(r"\b(no|nunca|ningun[ao]?|excepto|salvo|incorrect[ao]|falso|false)\b", re.I)


# Una línea que seguro es código, y una frase corrida («La recta y = x + 6 corta al eje»): la frase se puede corregir
# aunque lleve un «=» o un paréntesis (sus números, fórmulas y operadores se comparan aparte).
_EMPIEZA_CODIGO = re.compile(r"^\s*(?:#|//|/\*|\*/|\||[}\])]|(?:print|printf|input|def|return|elif|else|import|from|try|except|public|private|static|void"
                             r"|int|float|double|char|bool|boolean|string|String|var|let|const|console|System|cout|cin|echo|SELECT|INSERT|UPDATE|DELETE"
                             r"|FROM|WHERE|CREATE|JOIN|GROUP|ORDER|VALUES|SET)\b|(?:if|for|while|class|switch|with)\b.*[:{;)]\s*$)")
_FRASE = re.compile(r"(?<![^\W\d_])(?:[^\W\d_]+(?:,\s|\s)\s{0,3}){3}[^\W\d_]+")


def _es_frase(linea: str) -> bool:
    """Varias palabras seguidas, o una oración completa: mayúscula al empezar y punto o signo al terminar."""
    t = linea.strip()
    return bool(_FRASE.search(t)) or (t.lstrip("¿¡«\"")[:1].isupper() and t[-1:] in ".?!:" and sum(len(w) >= 2 and w.isalpha() for w in t.split()) >= 4)


def _lineas_codigo(texto: str) -> List[str]:
    """Las líneas que deben volver idénticas: código y filas de una tabla."""
    salida = []
    for ln in texto.splitlines():
        sin_formulas = _FORMULA.sub(" ", ln)
        if ln.strip() and (_EMPIEZA_CODIGO.search(ln) or (_CODIGO.search(sin_formulas) and not _es_frase(sin_formulas))):
            salida.append(ln.rstrip())
    return salida


# «2 razones» y «dos razones» dicen lo mismo.
_EN_LETRAS = {"dos": "2", "tres": "3", "cuatro": "4", "cinco": "5", "seis": "6", "siete": "7", "ocho": "8", "nueve": "9", "diez": "10"}
_DELIMITADORES = re.compile(r"\\[()\[\]]")
_UNE_PALABRAS = re.compile(r"(?<=[^\W\d_]{3})[-/](?=[^\W\d_]{3})")       # «costo-beneficio» no es una resta


def _numeros(texto: str) -> "Counter":
    cuenta = Counter(_NUMERO.findall(texto))
    cuenta.update(_EN_LETRAS[w] for w in _palabras(texto) if w in _EN_LETRAS)
    return cuenta


def _sin_espacios(t: str) -> str:
    return re.sub(r"\s+", "", _DELIMITADORES.sub("", t))


def _formulas_cambiadas(original: str, nuevo: str) -> bool:
    """Las que había siguen igual; una nueva solo vale si envuelve algo que ya estaba escrito («y = x + 6»)."""
    antes, ahora = Counter(map(_sin_espacios, _FORMULA.findall(original))), Counter(map(_sin_espacios, _FORMULA.findall(nuevo)))
    escrito = _sin_espacios(original)
    return bool(antes - ahora) or any(f not in escrito for f in ahora - antes)


def _conteo(rx: "re.Pattern", texto: str) -> "Counter":
    return Counter(m.lower() if isinstance(m, str) else m for m in rx.findall(texto))


# ── Comparación de sentido ──────────────────────────────────────────────
# Una redacción "mejorada" puede cambiar lo que se pregunta sin tocar números
# ni operadores: «incorrectas» → «correctas», «siempre» → «a veces», «mayor» →
# «menor», «sin» → «con», o un nombre propio por otro. Se comparan, palabra
# por palabra (sin tildes ni mayúsculas), las que cambian el sentido.

def _sin_tildes(p: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", p.lower()) if not unicodedata.combining(c))


_TOKEN = re.compile(r"[^\W_]+")

# (clave, regex sobre la palabra ya sin tildes). Palabras de la misma clave
# son intercambiables (plural, género); claves distintas NO lo son.
_SENTIDO = [(clave, re.compile(rx)) for clave, rx in [
    ("no", r"^(?:no|not|excepto|salvo|except|unless)$"), ("nunca", r"^(?:nunca|jamas|never)$"),
    ("ningun", r"^(?:ningun\w*|none|nobody)$"), ("nada", r"^(?:nada|nadie|tampoco|nothing)$"),
    ("sin", r"^(?:sin|without)$"), ("con", r"^(?:con|with)$"),
    ("todo", r"^(?:tod[oa]s?|all|every|each)$"), ("algun", r"^(?:algun\w*|some)$"),
    ("siempre", r"^(?:siempre|always)$"), ("veces", r"^(?:veces|sometimes)$"),
    ("casi", r"^(?:casi|almost)$"), ("solo", r"^(?:solo|solos|solamente|unicamente|unic[oa]s?|only)$"),
    ("cada", r"^cada$"), ("vari", r"^(?:vari[oa]s|several)$"), ("ambos", r"^(?:ambos|ambas|both)$"),
    ("mayoria", r"^(?:mayoria|majority)$"), ("minoria", r"^minoria$"), ("mitad", r"^(?:mitad|half)$"),
    ("mucho", r"^(?:much[oa]s?|many|much)$"), ("poco", r"^(?:poc[oa]s?|few|little)$"),
    ("cualquier", r"^(?:cualquier\w*|any)$"),
    ("mas", r"^(?:mas|more)$"), ("menos", r"^(?:menos|less|fewer)$"),
    ("mayor", r"^(?:mayor(?:es)?|greater|larger|bigger|higher)$"),
    ("menor", r"^(?:menor(?:es)?|smaller|lower)$"),
    ("maximo", r"^(?:maxim[oa]s?|maximum|largest|highest)$"),
    ("minimo", r"^(?:minim[oa]s?|minimum|smallest|lowest)$"),
    ("mejor", r"^(?:mejor(?:es)?|best|better)$"), ("peor", r"^(?:peor(?:es)?|worst|worse)$"),
    ("superior", r"^superior(?:es)?$"), ("inferior", r"^inferior(?:es)?$"),
    ("primero", r"^(?:primer[oa]?s?|first)$"), ("ultimo", r"^(?:ultim[oa]s?|last)$"),
    ("antes", r"^(?:antes|before)$"), ("despues", r"^(?:despues|after)$"),
    ("durante", r"^(?:durante|during)$"),
    ("igual", r"^(?:igual(?:es)?|same|equal)$"),
    ("distinto", r"^(?:distint[oa]s?|diferent(?:e|es)|different)$"),
    ("correcto", r"^(?:correct[oa]s?|correct)$"), ("incorrecto", r"^(?:incorrect[oa]s?|incorrect|wrong)$"),
    ("verdadero", r"^(?:verdader[oa]s?|true)$"), ("falso", r"^(?:fals[oa]s?|false)$"),
    ("cierto", r"^ciert[oa]s?$"),
    ("valido", r"^valid[oa]s?$"), ("invalido", r"^invalid[oa]s?$"),
    ("posible", r"^posibles?$"), ("imposible", r"^imposibles?$"),
    ("necesario", r"^necesari[oa]s?$"), ("innecesario", r"^innecesari[oa]s?$"),
    ("puede", r"^(?:puede\w*|pueden|podria\w*|can|may|could)$"), ("debe", r"^(?:debe\w*|deben|must|should)$"),
    ("aumenta", r"^(?:aument\w+|increas\w*|incrementa\w*)$"), ("disminuye", r"^(?:disminu\w+|reduc\w+|decreas\w*)$"),
    ("suma", r"^(?:suma\w*|sum|add)$"), ("resta", r"^(?:resta\w*|subtract\w*)$"),
    ("multiplica", r"^(?:multiplic\w+|multiply)$"), ("divide", r"^(?:divid\w+|division|divide)$"),
]]

# Claves que por sí solas suelen ser gramática, no sentido: solo cuentan si cambia también su opuesta.
_SOLO_CON_SU_OPUESTO = {"con": "sin"}

# Palabras funcionales o típicas del inicio de un enunciado: escritas con
# mayúscula al comienzo de la oración no son nombres propios.
_FUNCION = frozenset(_sin_tildes(w) for w in """
el la los las un una unos unas lo al del de en con sin por para que cual cuales cuando como donde quien quienes cuanto
cuantos cuanta cuantas qué cuál cuáles cuándo cómo dónde quién cuánto según segun si no ni y o u e pero sino aunque
porque pues entre sobre bajo hasta desde hacia ante tras durante mediante este esta estos estas ese esa esos esas aquel
aquella su sus mi mis tu tus nuestro nuestra es son fue fueron era eran será serán ser esta están estar hay había
seleccione indique identifique marque señale escriba complete relacione elija escoja determine explique describa defina
mencione enumere cite calcule resuelva analice compare argumente justifique responda lea observe considere suponga dado
dada dados dadas todo toda todos todas algún alguno alguna algunos algunas ningún ninguno ninguna cada varios varias
uno dos tres cuatro cinco seis siete ocho nueve diez primero segundo tercero pregunta opción opciones enunciado
the a an of in on to is are which what who how when where why select choose identify state explain describe define
""".split())

_MAYUSCULA = re.compile(r"(?<!\w)[a-záéíóúñü]{0,3}[A-ZÁÉÍÓÚÑÜ]\w*")
_INICIO_ORACION = ".?!¿¡:;\n\"“«"


def _palabras(texto: str) -> List[str]:
    return [_sin_tildes(m.group()) for m in _TOKEN.finditer(texto)]


def _claves_sentido(texto: str) -> "Counter":
    """Cuántas veces aparece cada palabra que cambia el sentido, con un
    ejemplo de cómo estaba escrita (para el mensaje)."""
    cuenta: Counter = Counter()
    for m in _TOKEN.finditer(texto):
        p = _sin_tildes(m.group())
        for clave, rx in _SENTIDO:
            if rx.match(p):
                cuenta[(clave, m.group())] += 1
                break
    return cuenta


def _por_clave(cuenta: "Counter") -> "tuple[Counter, dict]":
    total: Counter = Counter()
    ejemplo: dict = {}
    for (clave, palabra), n in cuenta.items():
        total[clave] += n
        ejemplo.setdefault(clave, palabra)
    return total, ejemplo


def _nombres_propios(texto: str) -> Dict[str, str]:
    """Palabras que parecen nombres propios o siglas: con mayúscula inicial
    (salvo la primera palabra de una oración, si es una palabra funcional) o
    en mayúsculas. {forma_normalizada: como_se_escribió}."""
    out: Dict[str, str] = {}
    for m in _MAYUSCULA.finditer(texto):
        palabra = m.group()
        norm = _sin_tildes(palabra)
        previo = texto[:m.start()].rstrip(" \t")
        inicio = (not previo) or previo[-1] in _INICIO_ORACION
        siglas = len(palabra) >= 2 and palabra.isupper()
        if siglas or not (inicio and norm in _FUNCION):
            out.setdefault(norm, palabra)
    return out


def _se_parece(norm: str, otros) -> bool:
    """¿`norm` está entre `otros`, o solo difiere por una errata (Celcius →
    Celsius)? Un nombre distinto (Einstein → Newton) no se le parece."""
    if norm in otros:
        return True
    return any(abs(len(o) - len(norm)) <= 1 and difflib.SequenceMatcher(None, norm, o).ratio() >= 0.85
               for o in otros)


def _raices_contenido(texto: str) -> set:
    return {p[:5] for p in _palabras(texto) if len(p) >= 5 and p not in _FUNCION and not p.isdigit()}


def cambios_indebidos(original: str, nuevo: str) -> List[str]:
    """Qué cambió la IA que no debía cambiar (vacío = se puede aplicar)."""
    graves, dudas = comparar_redaccion(original, nuevo)
    return graves + dudas


def comparar_redaccion(original: str, nuevo: str) -> "tuple[List[str], List[str]]":
    """(lo que impide aplicarla, lo que el docente debe mirar). Impide: datos cambiados (números, fórmulas, operadores,
    código) o un sentido invertido (una negación de más o de menos, «mayor» por «menor», un nombre por otro). Lo demás
    (una palabra que se agrega, frases más cortas) suele ser una corrección buena: el docente ve la diferencia y decide."""
    graves, dudas = [], []
    if _formulas_cambiadas(original, nuevo):
        graves.append("fórmulas")
    if _numeros(original) != _numeros(nuevo):
        graves.append("números")
    operadores = lambda t: _conteo(_OPERADOR, _UNE_PALABRAS.sub(" ", _DELIMITADORES.sub(" ", t)))
    if operadores(original) != operadores(nuevo):
        graves.append("operadores")
    if sum(_conteo(_NEGACION, original).values()) != sum(_conteo(_NEGACION, nuevo).values()):
        graves.append("negaciones")
    # Palabras que cambian el sentido (cuantificadores, comparativos, «sin»/«con», antónimos).
    sin_o, sin_n = _FORMULA.sub(" ", original), _FORMULA.sub(" ", nuevo)
    tot_o, ej_o = _por_clave(_claves_sentido(sin_o))
    tot_n, ej_n = _por_clave(_claves_sentido(sin_n))
    difieren = [c for c in set(tot_o) | set(tot_n) if tot_o[c] != tot_n[c]]
    # «con» es sobre todo una preposición («las personas que interactúan con ella»): solo cambia el sentido cuando
    # ocupa el lugar de un «sin» (y entonces «sin» también difiere). Caso del usuario, 5-dic-2026.
    difieren = sorted(c for c in difieren if c not in _SOLO_CON_SU_OPUESTO or _SOLO_CON_SU_OPUESTO[c] in difieren)
    if difieren:
        quitadas_p = [ej_o[c] for c in difieren if tot_o[c] > tot_n[c]]
        puestas_p = [ej_n[c] for c in difieren if tot_n[c] > tot_o[c]]
        pares = [f"«{a}» por «{b}»" for a, b in zip(quitadas_p, puestas_p)]
        pares += [f"quitó «{a}»" for a in quitadas_p[len(puestas_p):]]
        pares += [f"agregó «{b}»" for b in puestas_p[len(quitadas_p):]]
        motivo = "palabras que cambian el sentido (" + ", ".join(pares[:3]) + ")"
        (graves if quitadas_p and puestas_p else dudas).append(motivo)
    # Nombres propios y siglas: cada uno del original debe seguir (con tildes o mayúsculas corregidas, o a lo sumo una
    # errata), y no debe aparecer ninguno nuevo.
    prop_o, prop_n = _nombres_propios(sin_o), _nombres_propios(sin_n)
    todas_o, todas_n = set(_palabras(sin_o)), set(_palabras(sin_n))
    perdidos = [w for k, w in prop_o.items() if not _se_parece(k, todas_n)]
    nuevos = [w for k, w in prop_n.items() if not _se_parece(k, todas_o)]
    if perdidos or nuevos:
        motivo = "nombres propios (" + ", ".join(f"«{w}»" for w in (perdidos + nuevos)[:3]) + ")"
        (graves if perdidos and nuevos else dudas).append(motivo)
    # Contenido: no se pueden borrar ni inventar demasiadas ideas (palabras de contenido, comparadas por su raíz).
    raices_o, raices_n = _raices_contenido(sin_o), _raices_contenido(sin_n)
    quitadas, agregadas = raices_o - raices_n, raices_n - raices_o
    if len(quitadas) > max(1, 0.35 * len(raices_o)) or len(agregadas) > max(1, 0.35 * len(raices_n)):
        dudas.append("demasiadas palabras del contenido")
    # Código y tablas en sus propias líneas: vuelven idénticas y en su orden, SANGRÍA incluida (en Python cambia el
    # programa). En una sola línea («¿Qué imprime print(2)?») el texto de alrededor sí se puede corregir.
    if "\n" in original.strip():
        fijas = _lineas_codigo(original)
        resto = iter([ln.rstrip() for ln in nuevo.splitlines()])
        if not all(any(ln == otra for otra in resto) for ln in fijas):
            graves.append("código")
    # Un enunciado muy corto puede crecer más (agregar «¿Cuál es…?»); uno normal, no debe perder ni ganar mucho.
    largo = len(nuevo) / max(1, len(original))
    minimo, maximo = (0.5, 1.8) if len(original.strip()) < 30 else (0.7, 1.4)
    if not (minimo <= largo <= maximo):
        dudas.append("longitud")
    return graves, dudas


def _leer_enunciado(resultado) -> str:
    _comprobar_fin(resultado)
    texto = (resultado.text or "").strip()
    texto = re.sub(r"^(?:enunciado|pregunta)\s*:\s*", "", texto, flags=re.I)
    if len(texto) >= 2 and texto[0] in "\"“«" and texto[-1] in "\"”»":
        texto = texto[1:-1].strip()
    texto = re.sub(r"^```\w*\n|\n```$", "", texto)
    if not texto:
        raise ValueError("enunciado vacío")
    return texto


def mejorar_enunciado(q: Dict[str, Any]) -> Dict[str, Any]:
    """«Mejorar redacción»: {"enunciado": texto, "cambio": bool} y, si hay algo que mirar, su "nota"."""
    _comprobar(q)
    if q.get("type") == "cloze":
        raise HTTPException(status_code=422, detail="Las preguntas de completar se editan en su propio constructor.")
    data = q.get("data") or {}
    original = str(data.get("stem") or "")
    if len(original) > MAX_ENUNCIADO:
        raise HTTPException(status_code=422, detail="El enunciado es demasiado largo para mejorarlo de una vez.")
    contexto = ""
    opciones = data.get("options")
    if isinstance(opciones, dict) and opciones:
        contexto = "\n\nOPCIONES (solo contexto, no las devuelvas):\n" + "\n".join(
            f"{_s(k, 3)}) {_s(v, 300)}" for k, v in list(opciones.items())[:12])
    pedido = "ENUNCIADO:\n" + original + contexto
    igual = lambda t: " ".join(t.split()) == " ".join(original.split())

    def pedir(texto: str, temperatura: float) -> str:
        t = _llamar(PROMPT_REDACCION, texto, [], _leer_enunciado, temperatura, _TOKENS_REDACCION)
        # Los renglones en blanco que pone alrededor de una tabla o un código los arma el editor, no el texto.
        return t if re.search(r"\n[ \t]*\n", original) else re.sub(r"\n(?:[ \t]*\n)+", "\n", t)

    nuevo = pedir(pedido, 0.2)
    graves, dudas = comparar_redaccion(original, nuevo)
    if not graves and not dudas and not igual(nuevo):
        return {"enunciado": nuevo, "cambio": True}
    # Otra oportunidad antes de decirle al docente que no: sabiendo qué cambió de más, o que se busca otra forma de decirlo.
    ya_bien = igual(nuevo)
    pide = REDACCION_OTRA_FORMA if ya_bien else REDACCION_CORREGIR.format(anterior=nuevo, motivos=", ".join(graves + dudas))
    segunda = ""
    try:
        segunda = pedir(pedido + "\n\n" + pide, 0.4)
    except HTTPException:                                  # sin la segunda vale lo que haya dejado la primera
        logger.info("Mejorar redacción: no se pudo pedir la segunda versión.")
    candidatas = [(len(d), i, t, d) for i, t in enumerate([segunda, nuevo]) if t and not igual(t)
                  for g, d in [comparar_redaccion(original, t)] if not g]
    if candidatas:
        _, _, texto, dudas = min(candidatas)
        nota = "Ya estaba bien escrito. Esta es otra forma de decirlo. " if ya_bien else ""
        nota += f"Cambió {_y(dudas)}: comprueba que siga preguntando lo mismo." if dudas else ""
        return {"enunciado": texto, "cambio": True, **({"nota": nota.strip()} if nota else {})}
    if ya_bien or not graves:
        return {"enunciado": original, "cambio": False}
    raise HTTPException(status_code=422, detail=(
        f"No encontré una redacción mejor sin cambiar {_y(graves)}, así que dejé el enunciado como estaba."))


def _y(partes: List[str]) -> str:
    dichas = [{"longitud": "el largo", "demasiadas palabras del contenido": "varias palabras", "código": "el código o la tabla", "fórmulas": "las fórmulas",
               "números": "los números", "operadores": "los signos de una operación", "negaciones": "una negación"}.get(p, p) for p in partes]
    return dichas[0] if len(dichas) == 1 else ", ".join(dichas[:-1]) + " y " + dichas[-1]


# ── «Sugerir respuesta» (IA asistida, 2.0) ───────────────────────────────

_RESPUESTA = re.compile(r"^[^\S\n]*RESPUESTA\s*:\s*((?:.*\S)?)\s*$", re.I | re.M)
_MOTIVO = re.compile(r"^[^\S\n]*MOTIVO\s*:\s*((?:.*\S)?)\s*$", re.I | re.M)
_NUMERO_SOLO = re.compile(r"^[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?$")
_VERDADERO = {"verdadero", "cierto", "true", "v", "si", "sí"}
_FALSO = {"falso", "false", "f", "no"}
MAX_MOTIVO = 240


def _huecos_de(q: Dict[str, Any], respuesta: Any):
    """Los huecos de «Completar» con sus opciones como lista (la estructura de
    la clave manda sobre partir el texto: una opción puede llevar « / »)."""
    from modelo import Clave, huecos_de_cloze
    clave = Clave.desde_dict(respuesta) if isinstance(respuesta, dict) else Clave()
    return huecos_de_cloze(str((q.get("data") or {}).get("text") or ""), "", clave.huecos)


def _se_escribe(h: Any) -> bool:
    """¿El estudiante escribe la respuesta de este espacio? (no tiene opciones entre las que elegir)"""
    return len([o for o in h.opciones if str(o).strip()]) < 2


def _texto_sugerir(q: Dict[str, Any], respuesta: Any) -> str:
    """La pregunta para la IA SIN la respuesta que haya ahora (podría estar mal o vacía)."""
    tipo = q.get("type")
    data = q.get("data") or {}
    lineas = [f"PREGUNTA ({_TIPO_ES.get(tipo, tipo)})"]
    lineas += _lineas_compartido(data)
    if tipo == "cloze":
        lineas.append("Texto con espacios [A], [B]…: " + re.sub(r"\[([A-Za-z]):[^\]]*\]", r"[\1]", _s(data.get("text"))))
        for h in _huecos_de(q, respuesta)[:20]:
            lineas.append(f"Hueco {h.letra.upper()}:")
            if _se_escribe(h):
                lineas.append("  (sin opciones: el estudiante escribe la respuesta)")
                continue
            lineas += [f"  {i}) {_s(o, 300)}" for i, o in enumerate(h.opciones[:12], start=1)]
        return "\n".join(lineas)
    lineas.append("Enunciado: " + _s(data.get("stem")))
    if tipo == "multichoice":
        opciones = data.get("options") or {}
        if isinstance(opciones, dict):
            lineas += [f"  {_s(l, 3)}) {_s(t, 500)}" for l, t in list(opciones.items())[:12]]
    elif tipo == "matching":
        col_a, col_b = _columnas(data)
        lineas.append("Columna A:")
        lineas += [f"  {_s(k, 4)}. {_s(v, 300)}" for k, v in list(col_a.items())[:20]]
        lineas.append("Columna B:")
        lineas += [f"  {_s(k, 4)}. {_s(v, 300)}" for k, v in list(col_b.items())[:26]]
    elif tipo == "ordering":
        items = _elementos(data)
        lineas.append("Elementos (desordenados):")
        lineas += [f"  {ordenar.LETRAS[i].upper()}) {items[k]}" for i, k in enumerate(ordenar.para_preguntar(items))]
    return "\n".join(lineas)


def _elementos(data: Dict[str, Any]) -> Dict[str, str]:
    """Los elementos con texto de una pregunta de ordenar, por su letra."""
    items = data.get("items")
    con_texto = [(str(k), _s(v, 500)) for k, v in items.items() if _s(v)] if isinstance(items, dict) else []
    return dict(con_texto[:ordenar.MAX_ELEMENTOS])


def _columnas(data: Dict[str, Any]) -> "tuple[Dict[str, str], Dict[str, str]]":
    """Las dos columnas de un emparejamiento con SOLO los elementos que tienen texto. En un emparejamiento
    sin resolver el editor deja vacío el lado derecho de cada fila y pone los textos de la columna B como
    opciones de más: las letras vacías no son opciones (la IA no debe elegirlas)."""
    col_a, col_b = data.get("col_a") or {}, data.get("col_b") or {}
    limpia = lambda col: {str(k): _s(v, 300) for k, v in col.items() if _s(v, 300)} if isinstance(col, dict) else {}  # noqa: E731
    return limpia(col_a), limpia(col_b)


def _motivo(texto: str) -> str:
    m = _MOTIVO.search(texto)
    return re.sub(r"\s+", " ", m.group(1)).strip()[:MAX_MOTIVO] if m else ""


def interpretar_sugerencia(texto: str, q: Dict[str, Any], respuesta: Any = None) -> Dict[str, Any]:
    """Texto de la IA → {"tipo", "sugerencia", "motivo"}, validado contra la pregunta.

    «NO_SE» es una respuesta legítima (HTTP 422 con el motivo). Todo lo demás que no
    encaje con las opciones de la pregunta es un ValueError: se reintenta como una
    respuesta mal formada y, si persiste, el docente ve un error, nunca una respuesta
    inventada por el código."""
    tipo = q.get("type")
    data = q.get("data") or {}
    m = _RESPUESTA.search(texto)
    if not m or not m.group(1).strip():
        raise ValueError("sin línea RESPUESTA")
    bruto = m.group(1).strip().strip("`\"“”«»").strip()
    motivo = _motivo(texto)
    if re.fullmatch(r"NO[_ ]?SE|NO SÉ", bruto, re.I):
        raise HTTPException(status_code=422, detail=(
            "La IA no pudo decidir la respuesta con seguridad" + (f": {motivo}" if motivo else ".") + " Márcala tú."))

    if tipo == "multichoice":
        opciones = data.get("options") or {}
        validas = {str(k).upper(): k for k in opciones} if isinstance(opciones, dict) else {}
        letras = []
        for tok in re.findall(r"[A-Za-z]+", bruto):
            if tok.upper() in validas and validas[tok.upper()] not in letras:
                letras.append(validas[tok.upper()])
            elif tok.lower() not in ("y", "e", "o", "la", "las", "opcion", "opción", "opciones", "respuesta"):
                raise ValueError(f"letra fuera de las opciones: {tok}")
        if not letras:
            raise ValueError("ninguna letra válida")
        return {"tipo": tipo, "sugerencia": {"letras": letras}, "motivo": motivo}

    if tipo == "truefalse":
        v = bruto.strip(" .").lower()
        if v in _VERDADERO:
            return {"tipo": tipo, "sugerencia": {"respuesta": "Verdadero"}, "motivo": motivo}
        if v in _FALSO:
            return {"tipo": tipo, "sugerencia": {"respuesta": "Falso"}, "motivo": motivo}
        raise ValueError("ni verdadero ni falso")

    if tipo == "numerical":
        n = bruto.replace(" ", "")
        if not _NUMERO_SOLO.match(n):
            raise ValueError("no es un número")
        return {"tipo": tipo, "sugerencia": {"respuesta": n.replace(",", ".")}, "motivo": motivo}

    if tipo == "shortanswer":
        texto_resp = re.sub(r"\s+", " ", bruto).strip()
        if not texto_resp or len(texto_resp) > 200:
            raise ValueError("respuesta corta vacía o demasiado larga")
        return {"tipo": tipo, "sugerencia": {"respuesta": texto_resp}, "motivo": motivo}

    if tipo == "matching":
        col_a, col_b = _columnas(data)
        izq = {k: k for k in col_a}
        der = {k.lower(): k.lower() for k in col_b}
        pares: Dict[str, str] = {}
        for n, letra in re.findall(r"(?<!\d)(\d+)\s*[-=:→>]+\s*([A-Za-z])\b", bruto):
            if n not in izq or letra.lower() not in der or n in pares or letra.lower() in pares.values():
                raise ValueError("pareja inválida o repetida")
            pares[n] = letra.lower()
        if not izq or set(pares) != set(izq):
            raise ValueError("faltan parejas")
        return {"tipo": tipo, "sugerencia": {"pares": {k: pares[k] for k in sorted(pares, key=int)}}, "motivo": motivo}

    if tipo == "cloze":
        huecos = {h.letra.upper(): h for h in _huecos_de(q, respuesta)}
        elegidos: Dict[str, Any] = {}
        # A veces la IA escribe cada espacio en su renglón: también cuentan los que siguen a «RESPUESTA:».
        for renglon in texto[m.end(1):].split("\n")[1:]:
            if not re.match(r"\s{0,9}[A-Za-z]\s{0,9}[=:]", renglon):
                break
            bruto += "; " + renglon.strip()
        # Cada espacio empieza en su «letra =», los separe la IA con «;», con comas o con renglones. Si alguno se escribe, solo
        # cuentan las letras de esta pregunta: su respuesta puede llevar otras («v = d»).
        letras = "".join(huecos) if any(_se_escribe(h) for h in huecos.values()) else "A-Za-z"
        cortes = list(re.finditer(rf"(?<![^\s;,])([{letras or 'A-Z'}])\s{{0,9}}[=:]", bruto, re.IGNORECASE))
        for m_letra, sigue in zip(cortes, [*cortes[1:], None]):
            letra, pos = m_letra.group(1), bruto[m_letra.end():sigue.start() if sigue else len(bruto)].strip(" ;,\n\t")
            h = huecos.get(letra.upper())
            if h is not None and _se_escribe(h):
                escrita = re.sub(r"\s+", " ", pos).strip(" «»\"")
                if not escrita or len(escrita) > 200 or letra.upper() in elegidos:
                    raise ValueError("respuesta de un espacio vacía o demasiado larga")
                elegidos[letra.upper()] = escrita
                continue
            m_pos = re.match(r"(\d{1,3})\b", pos)
            if not m_pos:
                raise ValueError("hueco u opción inválidos")
            pos = m_pos.group(1)
            if h is None or letra.upper() in elegidos or not 1 <= int(pos) <= len(h.opciones):
                raise ValueError("hueco u opción inválidos")
            elegidos[letra.upper()] = int(pos) - 1
        if not huecos or set(elegidos) != set(huecos):
            raise ValueError("faltan huecos")
        return {"tipo": tipo, "sugerencia": {"huecos": elegidos}, "motivo": motivo}

    if tipo == "ordering":
        orden = ordenar.respuesta_leida(_elementos(data), bruto)
        if not orden:
            raise ValueError("el orden no trae cada elemento una vez")
        return {"tipo": tipo, "sugerencia": {"orden": orden}, "motivo": motivo}

    raise HTTPException(status_code=422, detail="Este tipo de pregunta no tiene una respuesta que sugerir.")


MAX_ESPERADA = 2000


def _leer_esperada(resultado) -> Dict[str, Any]:
    """Desarrollo: la respuesta esperada para quien califica, en texto plano (sin viñetas ni negritas)."""
    _comprobar_fin(resultado)
    texto = (resultado.text or "").strip().strip('"“”').strip()
    # Solo la marca en MAYÚSCULAS del prompt («NO_SE: …»): una respuesta esperada puede empezar «No se trata de…».
    m = re.match(r"NO[_ ]S[EÉ](?=\s*(?:[:.\-–]|$))\s*[:.\-–]?\s*", texto)
    if m:
        motivo = re.sub(r"\s+", " ", texto[m.end():]).strip()[:MAX_MOTIVO]
        raise HTTPException(status_code=422, detail=(
            "La IA no pudo proponer una respuesta esperada" + (f": {motivo}" if motivo else ".") + " Escríbela tú."))
    lineas = []
    for linea in texto.splitlines():
        linea = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", linea)          # viñetas y numeración
        linea = re.sub(r"^#{1,6}\s+", "", linea)                          # títulos de markdown (no el «#» de «C#»)
        linea = re.sub(r"\*\*(.+?)\*\*", r"\1", linea).strip()
        if linea:
            lineas.append(linea)
    limpio = "\n".join(lineas)
    if not limpio:
        raise ValueError("respuesta esperada vacía")
    if len(limpio) > MAX_ESPERADA:
        raise ValueError("respuesta esperada demasiado larga")
    return {"tipo": "essay", "sugerencia": {"respuesta": limpio}, "motivo": ""}


def _comprobar_que_se_puede(q: Dict[str, Any], respuesta: Any) -> None:
    """Lo que falta en la pregunta para poder proponer una respuesta: se dice antes de gastar una llamada."""
    tipo, data = q.get("type"), q.get("data") or {}
    if tipo == "multichoice":
        opciones = data.get("options") or {}
        if not isinstance(opciones, dict) or sum(1 for t in opciones.values() if _s(t)) < 2:
            raise HTTPException(status_code=422, detail="Escribe primero al menos dos opciones.")
    elif tipo == "matching":
        col_a_bruta = data.get("col_a") or {}
        col_a, col_b = _columnas(data)
        if not col_a or (isinstance(col_a_bruta, dict) and len(col_a) < len(col_a_bruta)):
            raise HTTPException(status_code=422, detail="Escribe primero todos los elementos de la columna A.")
        if len(col_b) < len(col_a):
            raise HTTPException(status_code=422, detail="La columna B tiene menos elementos que la A: agrégalos primero.")
    elif tipo == "cloze":
        huecos = _huecos_de(q, respuesta)
        if not huecos:
            raise HTTPException(status_code=422, detail="La pregunta no tiene espacios en blanco.")
    elif tipo == "ordering":
        items = data.get("items")
        if not isinstance(items, dict) or len(_elementos(data)) < max(2, len(items)):
            raise HTTPException(status_code=422, detail="Escribe primero todos los elementos que hay que ordenar.")


def sugerir_respuesta(q: Dict[str, Any], respuesta: Any = None) -> Dict[str, Any]:
    """«Sugerir respuesta»: la IA PROPONE la respuesta de una pregunta (la tenga o no); el docente decide.
    En «Desarrollo» propone la respuesta esperada para quien califica."""
    _comprobar(q)
    _comprobar_que_se_puede(q, respuesta)
    if q.get("type") == "essay":
        return _llamar(PROMPT_ESPERADA, _texto_sugerir(q, respuesta), _imagenes(q), _leer_esperada, 0.2, _TOKENS_SUGERIR)

    def leer(resultado):
        _comprobar_fin(resultado)
        return interpretar_sugerencia(resultado.text or "", q, respuesta)

    return _llamar(PROMPT_SUGERIR, _texto_sugerir(q, respuesta), _imagenes(q), leer, 0.0, _TOKENS_SUGERIR)
