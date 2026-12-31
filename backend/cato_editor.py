"""
cato_editor.py — Cato con UNA pregunta que ya está en el editor (3.30, pedido del docente).

  otra_pregunta    «Dame otra»: una pregunta nueva del mismo tema, tipo y nivel, con lo que pida el docente (con una
                   tabla, más exigente, más corta…). La escribe y la comprueba el mismo motor que crea la evaluación.
  agregar_formato  «Agregar formato»: los datos en una tabla, la fórmula escrita como fórmula y el código como código.
                   No puede cambiar palabras ni números: lo comprueba el código, no la IA.

Las dos PROPONEN: el editor muestra el resultado y nada cambia hasta que el docente lo acepta.
"""

import copy
import re
import unicodedata
from collections import Counter
from itertools import permutations
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

import asistente_ia as cato
import ayuda_ia
import cato_crear
import cato_plan
import formato_documento
import texto_rico
from asistente_ia import _delimitado, _texto
from ia_prompts import FORMATO_SCHEMA, MATERIAL_EDITOR, PROMPT_AGREGAR_FORMATO
from ia_proveedor import parte_texto


def _valida(q: Any) -> Dict[str, Any]:
    """Una copia de la pregunta del editor con la forma esperada (422 si no tiene tipo o enunciado)."""
    q = q if isinstance(q, dict) else {}
    q = {"num": 1, "type": q.get("type") if isinstance(q.get("type"), str) else "", "data": copy.deepcopy(q.get("data")) if isinstance(q.get("data"), dict) else {}}
    ayuda_ia._comprobar(q)
    return q


# ── «Dame otra» ─────────────────────────────────────────────────────────────

MAX_TEXTO = 240               # como una idea de «Tu toque»
_NIVEL_DE_FABRICA = {"numerical": "aplicar", "essay": "evaluar", "multichoice": "aplicar"}
AVISO_SIN_SU_MATERIAL = "La escribí sin tu material: ya no lo tengo en memoria"
SIN_RECURSO = ("matching", "cloze", "ordering")     # sus campos no admiten tablas (en «Completar», los espacios van en el texto)
SIN_NIVEL = {"mas": "Este tipo de pregunta no da para ser más exigente. Prueba «Reescribir en otro tipo».",
             "menos": "Esta pregunta ya es de las más sencillas de su tipo."}


def _recurso_actual(data: Dict[str, Any]) -> str:
    """La tabla, el código o la fórmula que ya lleva el enunciado (la nueva también los lleva)."""
    rico = data.get("rico") if isinstance(data.get("rico"), dict) else {}
    for campo in ("stem", "text"):
        doc = texto_rico.rico_de(rico, campo, data.get(campo))
        for b in doc or []:
            if b["t"] in ("tabla", "codigo"):
                return b["t"]
    # Una fórmula en su propio renglón es un recurso; una cita dentro de la frase, no.
    if any(re.search(r"^\\\(.{3,600}\\\)$", str(data.get(c) or ""), re.M) for c in ("stem", "text")):
        return "formula"
    return "ninguno"


def _forma_actual(q: Dict[str, Any], respuesta: Dict[str, Any]) -> Dict[str, int]:
    """Cuántas opciones, parejas o espacios tiene: la nueva, los mismos."""
    data = q.get("data") or {}

    def cuantos(campo: str) -> int:
        d = data.get(campo)
        return sum(1 for v in d.values() if str(v or "").strip()) if isinstance(d, dict) else 0

    crudos = {}
    if q["type"] == "multichoice":
        crudos["mc_opciones"] = cuantos("options")
    elif q["type"] == "matching":
        crudos["matching_parejas"] = cuantos("col_a")
        crudos["matching_distractores"] = cuantos("col_b") - cuantos("col_a")
    elif q["type"] == "cloze":
        crudos["cloze_espacios"] = len(formato_documento._HUECO.findall(str(data.get("text") or "")))
    elif q["type"] == "ordering":
        crudos["ordering_elementos"] = cuantos("items")
    limites = cato.LIMITES_DETALLE
    return {k: min(max(n, limites[k][0]), limites[k][1]) for k, n in crudos.items()}


def _encargo(q: Dict[str, Any], respuesta: Dict[str, Any], base: Any, reglas: List[str], otras: Any) -> Dict[str, Any]:
    base = base if isinstance(base, dict) else {}
    data = q["data"]
    propio = str(data.get("text") if q["type"] == "cloze" else data.get("stem") or "")
    crudo = {k: base.get(k) for k in ("origen", "materiales", "texto", "evaluacion", "materia", "nivel_estudiantes", "idioma", "leer_imagenes", "tema")}
    crudo.update({
        "total": 1, "detalles": _forma_actual(q, respuesta), "retroalimentacion": bool(str(data.get("feedback") or "").strip()),
        "existentes": [propio] + [x for x in (otras if isinstance(otras, list) else []) if isinstance(x, str)],
        "recursos": dict.fromkeys(cato.RECURSOS, "algunas"), "reglas": [{"regla": r, "alcance": ["todas"]} for r in reglas]})
    if crudo["origen"] not in ("material", "texto"):
        crudo.update({"origen": "tema", "tema": _texto(base.get("tema"), 300) or _texto(data.get("tema"), 80) or "El de la pregunta original"})
    return cato.normalizar_encargo(crudo)


def _materiales(enc: Dict[str, Any]) -> Tuple[List["cato.Material"], bool]:
    """(los que siguen en memoria, si falta alguno). El material vive mientras Cátedra está abierta: sin él, la pregunta
    se escribe con el tema de la original y se avisa."""
    vivos = []
    for i in enc["materiales"] if enc["origen"] == "material" else []:
        try:
            cato.obtener_material(i)
            vivos.append(i)
        except HTTPException:
            pass
    falta = enc["origen"] == "material" and len(vivos) < len(enc["materiales"])
    if enc["origen"] == "material" and not vivos:
        enc.update({"origen": "tema", "leer_imagenes": False, "materiales": []})
    else:
        enc["materiales"] = vivos
    return cato._materiales_de(enc), falta


def otra_pregunta(cuerpo: Dict[str, Any]) -> Dict[str, Any]:
    """`cuerpo` = {"pregunta", "respuesta", "pedido": {recurso, cambio: mas|menos, corta, texto}, "otras": [enunciados],
    "base": lo que se eligió al crear (material, evaluación…)}. Devuelve {pregunta: {type, data}, respuesta}."""
    q = _valida(cuerpo.get("pregunta"))
    data = q["data"]
    respuesta = cuerpo.get("respuesta") if isinstance(cuerpo.get("respuesta"), dict) else {}
    pedido = cuerpo.get("pedido") if isinstance(cuerpo.get("pedido"), dict) else {}
    antes = data.get("pedido_ia") if isinstance(data.get("pedido_ia"), dict) else {}

    nivel = data.get("nivel") if data.get("nivel") in cato_plan._ESCALERA else _NIVEL_DE_FABRICA.get(q["type"], "comprender")
    if pedido.get("cambio") in ("mas", "menos"):
        otro = cato_plan.nivel_vecino(q["type"], nivel, pedido["cambio"])
        if otro is None:
            raise HTTPException(status_code=422, detail=SIN_NIVEL[pedido["cambio"]])
        nivel = otro
    recurso = next((r for r in (pedido.get("recurso"), antes.get("recurso"), _recurso_actual(data)) if r in cato.RECURSOS), "ninguno")
    if q["type"] in SIN_RECURSO:
        recurso = "ninguno"
    suyas = [_texto(r, MAX_TEXTO) for r in antes.get("reglas") or [] if isinstance(r, str)] if isinstance(antes.get("reglas"), list) else []
    pide = _texto(pedido.get("texto"), MAX_TEXTO).rstrip(".")
    reglas = [r for r in dict.fromkeys(([pide] if pide else []) + suyas) if r]

    enc = _encargo(q, respuesta, cuerpo.get("base"), reglas, cuerpo.get("otras"))
    mats, falta = _materiales(enc)
    cato._comprobar_clave()
    contexto = _texto(data.get("contexto"), 4000)
    imagenes = ayuda_ia._imagenes(q)
    marcadas = respuesta.get("correct_idx")
    varias = q["type"] == "multichoice" and isinstance(marcadas, list) and len(marcadas) > 1
    linea = {"tipo": q["type"], "nivel": nivel, "tema": _texto(data.get("tema"), 80) or "el de la pregunta original", "recurso": recurso, "caso": 0,
             "varias": varias, "en_caso": bool(contexto), "situacion": "", "datos": "", "razonamiento": "", "giro": "", "error_comun": "",
             "idea": "Otra pregunta sobre lo mismo que evalúa la original, con otros datos y otro planteamiento."}
    arreglo = ["   LA ORIGINAL (se va a reemplazar: no la repitas ni cambies solo los números): <<<"
               + _delimitado(ayuda_ia.texto_pregunta({**q, "data": {**data, "contexto": ""}}, respuesta))[:3000] + ">>>"]
    if contexto:
        arreglo.append(f"   Es de un caso YA escrito, que el estudiante lee antes: <<<{_delimitado(contexto)}>>>. No lo repitas ni escribas "
                       "«enunciado_compartido»; la pregunta usa sus datos.")
    if imagenes:
        arreglo.append("   La original lleva las imágenes que van con el material: la nueva las conserva y se apoya en ellas.")
    if pedido.get("corta") is True:
        palabras = len(str(data.get("text") if q["type"] == "cloze" else data.get("stem") or "").split())
        arreglo.append(f"   Más corta que la original: el enunciado, en menos de {max(12, round(palabras * 0.6))} palabras.")
    una = cato_crear.crear_una(linea, enc, mats, "\n".join(arreglo), contexto, imagenes)
    nueva = una["pregunta"]["data"]
    nueva.pop("contexto", None)                               # el editor conserva el suyo
    if not data.get("tema"):
        nueva.pop("tema", None)
    if falta:
        nueva["avisos_ia"].append(AVISO_SIN_SU_MATERIAL)
    return una


# ── «Agregar formato» ───────────────────────────────────────────────────────

_NO_SE_PUDO = "Cato cambió {que} al darle formato, así que no se aplicó. Vuelve a intentarlo o usa la barra de formato."
MAX_LARGO = 6000
# Mandatos de LaTeX que solo dan forma: no son palabras de la pregunta.
_FORMA_LATEX = frozenset("frac dfrac tfrac sqrt cdot times left right text textbf mathrm mathbf mathit operatorname displaystyle quad qquad "
                         "div big Big bigg Bigg begin end limits".split())
_COMPARA = {"le": "≤", "leq": "≤", "leqslant": "≤", "ge": "≥", "geq": "≥", "geqslant": "≥", "ne": "≠", "neq": "≠", "pm": "±", "lt": "<", "gt": ">"}
_MANDATO = re.compile(r"\\([a-zA-Z]{1,30})")
_COMPARADOR = re.compile(r"[=<>≤≥≠±+%]|(?<![^\W\d_])-(?=\d)")
_GRIEGA = re.compile(r"[α-ωΑ-Ω]")


def _sin_latex(texto: str) -> str:
    """El texto con las fórmulas escritas de una sola manera: «\\frac{a}{b}» y «a/b», «\\le» y «<=», «π» y «\\pi»."""
    t = unicodedata.normalize("NFKC", str(texto or "").replace("≠", "!=")).replace("{,}", ",")
    t = _MANDATO.sub(lambda m: " " if m[1] in _FORMA_LATEX else _COMPARA.get(m[1], f" {m[1]} "), t)
    t = t.replace("<=", "≤").replace(">=", "≥").replace("!=", "≠").replace("==", "=").replace("−", "-").replace("–", "-")
    t = re.sub(r"\bsqrt\b|√", " ", t)
    return _GRIEGA.sub(lambda m: f" {unicodedata.name(m[0], '').split()[-1].lower()} ", t)


def _piezas(texto: str) -> List[str]:
    """Palabras y números, en su orden, sin mayúsculas."""
    return [x.lower() for x in re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+", _sin_latex(texto))]


def _junto(texto: str) -> str:
    return "".join(re.findall(r"[^\W_]+", _sin_latex(texto))).lower()


def _en_orden(piezas: List[str], todas: List[str]) -> bool:
    it = iter(todas)
    return all(p in it for p in piezas)


def _es_numero(p: str) -> bool:
    return p[0].isdigit()


def _celdas(b: Dict[str, Any]) -> List[List[str]]:
    return [[texto_rico.plano([{"t": "p", "c": c}]) for c in fila] for fila in b["filas"]]


def _tabla_fiel(b: Dict[str, Any], original: List[str]) -> bool:
    """Los datos de la tabla salen del texto y en su orden, leída por columnas o por filas: así un valor no puede quedar
    junto al rótulo de otro. Por filas vale otro orden de columnas si es el mismo en todas («120 en enero, 95 en
    febrero» → Mes | Piezas). La primera fila son los nombres de las columnas, que sí se escriben."""
    filas = _celdas(b)
    cuerpo = filas[1:] if b.get("enc") else filas
    piezas = [[_piezas(c) for c in f] for f in cuerpo]
    n = min(map(len, cuerpo)) if cuerpo else 0
    if len({len(f) for f in cuerpo}) > 1:
        return False                                       # a una fila le falta una celda: no se sabe qué dato va con cuál
    if _en_orden([p for c in zip(*piezas) for x in c for p in x], original):
        return True
    return any(_en_orden([p for f in piezas for i in orden for p in f[i]], original)
               for orden in (permutations(range(n)) if n <= 5 else (range(n),)))


def _tabla_al_final(texto: str, b: Dict[str, Any]) -> bool:
    """¿El texto terminaba con los datos de la tabla? Si no, detrás había algo que ya no está."""
    ultimas = {p for f in _celdas(b) for c in f for p in _piezas(c)}
    return bool(set(_piezas(texto)[-2:]) & ultimas)


# Las palabras con las que se presenta una tabla: «vendió LAS SIGUIENTES piezas:».
_PRESENTA = frozenset("el la los las lo estos estas este esta siguiente siguientes datos tabla se muestra muestran en de".split())


def lo_que_cambio(antes: Optional[texto_rico.Doc], despues: texto_rico.Doc) -> Tuple[str, List[str]]:
    """(qué cambió que no podía cambiar, palabras que ya no están). Poner formato no cambia el texto; solo una tabla
    nueva puede dejar fuera las palabras que unían los datos, y poner nombre a sus columnas."""
    antes = antes or []
    texto, nuevo = texto_rico.plano(antes), texto_rico.plano(despues)
    if formato_documento._HUECO.findall(texto) != formato_documento._HUECO.findall(nuevo):
        return "los espacios", []
    viejas, nuevas = _piezas(texto), _piezas(nuevo)
    if Counter(filter(_es_numero, viejas)) != Counter(filter(_es_numero, nuevas)):
        return "los números", []
    tenia = [b for b in antes if b["t"] == "tabla"]
    tablas = [b for b in despues if b["t"] == "tabla" and b not in tenia]
    pegado = re.sub(r"\s", "", texto)
    for b in despues:
        if b["t"] == "codigo" and (re.sub(r"\s", "", b["x"]) not in pegado or cato.codigo_mal_escrito(b["x"].split("\n"))):
            return "el código", []
    if not tablas:
        if _junto(texto) != _junto(nuevo):
            return "el texto", []
        if Counter(_COMPARADOR.findall(_sin_latex(texto))) != Counter(_COMPARADOR.findall(_sin_latex(nuevo))):
            return "los signos", []
        return "", []
    if len(tenia) > len([b for b in despues if b["t"] == "tabla" and b in tenia]):
        return "una tabla que ya estaba", []
    if texto.count("?") > nuevo.count("?") or (len(viejas) and "?" not in texto and despues[-1] in tablas and not _tabla_al_final(texto, tablas[-1])):
        return "la pregunta", []
    fuera = [p for p in _piezas(texto_rico.plano([b for b in despues if b not in tablas])) if p not in _PRESENTA]
    if not _en_orden(fuera, viejas) or not all(_tabla_fiel(b, viejas) for b in tablas):
        return "el orden de los datos", []
    perdidas = Counter(p for p in viejas if not _es_numero(p)) - Counter(nuevas)
    if ayuda_ia._claves_sentido(" ".join(perdidas.elements())):
        return "palabras que cambian el sentido", []
    contenido = [p for p in perdidas if len(p) > 2 and p not in nuevas and ayuda_ia._sin_tildes(p) not in ayuda_ia._FUNCION]
    if len(contenido) > max(6, len(set(viejas)) // 3):
        return "demasiado texto", []
    return "", contenido


def _marcas(doc: Optional[texto_rico.Doc]) -> set:
    tramos = [t for b in doc or [] for f in ([b["c"]] if b["t"] == "p" else b["items"] if b["t"] == "lista" else
              [c for fila in b["filas"] for c in fila] if b["t"] == "tabla" else []) for t in f]
    return {m for t in tramos for m in t.get("m") or ()}


_NOMBRE_MARCA = {"i": "la cursiva", "u": "el subrayado", "s": "el tachado"}


def _enunciado_de(partes: Any) -> Optional[str]:
    """Las partes que devolvió la IA, escritas con las marcas que entiende `formato_documento.de_la_ia`."""
    salida: List[str] = []
    for x in partes if isinstance(partes, list) else []:
        if not isinstance(x, dict):
            continue
        filas = [[str(c) for c in f] for f in x.get("filas") or [] if isinstance(f, list) and f] if isinstance(x.get("filas"), list) else []
        lineas = [t.rstrip() for t in x.get("lineas") or [] if isinstance(t, str)] if isinstance(x.get("lineas"), list) else []
        if x.get("tipo") == "tabla" and filas:
            salida.append("\n".join(formato_documento.filas_en_texto([f + [""] * (max(map(len, filas)) - len(f)) for f in filas])))
        elif x.get("tipo") == "codigo" and any(lineas):
            salida.append("```\n" + "\n".join(lineas) + "\n```")
        elif x.get("tipo") == "lista" and any(lineas):
            salida += [f"- {t.strip()}" for t in lineas if t.strip()]
        elif isinstance(x.get("texto"), str):
            salida.append(x["texto"].strip("\n"))
    return "\n".join(salida) if salida else None


def _con_lo_que_tenia(doc: texto_rico.Doc, antes: Optional[texto_rico.Doc]) -> texto_rico.Doc:
    """Una tabla que ya estaba vuelve con su ancho, sus bordes y su alineación, que la IA no ve."""
    suyas = [b for b in antes or [] if b["t"] == "tabla"]
    return [next((s for s in suyas if b["t"] == "tabla" and _celdas(s) == _celdas(b)), b) for b in doc]


def agregar_formato(q: Dict[str, Any], respuesta: Any) -> Dict[str, Any]:
    """{pregunta: {type, data}, respuesta, cambio, perdido: [frases]}: el enunciado y las opciones con su formato. Los
    demás datos de la pregunta vuelven como llegaron."""
    q = _valida(q)
    data, clave = q["data"], copy.deepcopy(respuesta) if isinstance(respuesta, dict) else {}
    data["rico"] = rico = data["rico"] if isinstance(data.get("rico"), dict) else {}
    campo = "text" if q["type"] == "cloze" else "stem"
    opciones = data.get("options") if q["type"] == "multichoice" and isinstance(data.get("options"), dict) else {}
    opciones = {L: str(t) for L, t in list(opciones.items())[:26] if str(t or "").strip()}
    data[campo] = str(data[campo])
    viejos = {None: texto_rico.rico_de(rico, campo, data[campo]), **{L: texto_rico.rico_de(rico, "options", t, L) for L, t in opciones.items()}}
    textos = {None: formato_documento.a_la_ia(data[campo], viejos[None]), **{L: formato_documento.a_la_ia(t, viejos[L]) for L, t in opciones.items()}}
    if sum(map(len, textos.values())) > MAX_LARGO:
        raise HTTPException(status_code=422, detail="La pregunta es demasiado larga para darle formato de una vez.")
    cato._comprobar_clave()
    pide = ("Es de completar: su enunciado NO admite tablas ni listas; solo fórmulas y código.\n\n" if q["type"] == "cloze" else "") + "ENUNCIADO\n<<<" + _delimitado(textos[None]) + ">>>"
    if opciones:
        pide += "\n\nOPCIONES\n" + "\n".join(f"{L}) <<<{_delimitado(t)}>>>" for L, t in textos.items() if L)
    datos = cato._llamar(PROMPT_AGREGAR_FORMATO, [parte_texto(pide)], FORMATO_SCHEMA, 0.0, material=[parte_texto(MATERIAL_EDITOR)])
    nuevos = {None: _enunciado_de(datos.get("enunciado"))}
    for o in datos.get("opciones") or []:
        if isinstance(o, dict) and o.get("letra") in opciones:
            nuevos.setdefault(o["letra"], o.get("texto"))

    cambio, perdido = False, []
    for L, texto in textos.items():
        nuevo = nuevos.get(L)
        if not isinstance(nuevo, str) or not nuevo.strip() or nuevo.strip() == texto.strip():
            continue
        antes = viejos[L] or formato_documento.de_la_ia(texto, listas=L is None) or texto_rico.desde_plano(texto)
        doc = formato_documento.de_la_ia(nuevo.strip("\n"), listas=L is None) or texto_rico.desde_plano(nuevo.strip("\n"))
        doc = _con_lo_que_tenia(doc, antes)
        malo, palabras = lo_que_cambio(antes, doc)
        if q["type"] == "cloze" and not malo and any(b["t"] in ("tabla", "lista") and b not in antes for b in doc):
            continue                                         # el campo de «Completar» no las admite: queda como estaba
        if malo and L is not None:
            continue                                         # una opción que no salió se queda como estaba
        if malo:
            raise HTTPException(status_code=502, detail=_NO_SE_PUDO.format(que=malo))
        plano = texto_rico.plano(doc).strip("\n")
        viejo = data[campo] if L is None else opciones[L]
        if not texto_rico.tiene_formato(doc) and plano == viejo.strip():
            continue
        cambio = True
        perdido += [f"«{p}»" for p in palabras]
        perdido += [_NOMBRE_MARCA[m] for m in ("i", "u", "s") if m in _marcas(viejos[L]) - _marcas(doc)]
        if L is None:
            data[campo] = plano
            rico.pop(campo, None)
            if texto_rico.tiene_formato(doc):
                rico[campo] = doc
        else:
            data["options"][L] = plano
            suyas = rico.setdefault("options", {})
            suyas.pop(L, None)
            if texto_rico.tiene_formato(doc):
                suyas[L] = doc
    if opciones and isinstance(clave.get("correct_idx"), list) and clave["correct_idx"]:
        letras = sorted(data["options"])
        clave["answer"] = " | ".join(str(data["options"][letras[i]]) for i in clave["correct_idx"] if isinstance(i, int) and 0 <= i < len(letras))
    if not rico.get("options"):
        rico.pop("options", None)
    if not rico:
        data.pop("rico")
    return {"pregunta": {"type": q["type"], "data": data}, "respuesta": clave, "cambio": cambio, "perdido": list(dict.fromkeys(perdido))}
