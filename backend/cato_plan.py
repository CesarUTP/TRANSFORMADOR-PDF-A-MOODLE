"""
cato_plan.py — de lo que elige el docente a una propuesta con UNA línea por pregunta (3.30).

  leer_temas     lee el material (o piensa en el tema) y ofrece los temas, con lo que cada uno permite mostrar.
  entender_toque convierte cada idea que escribe el docente («Tu toque») en una regla que se pueda comprobar.
  esqueleto      SIN IA: reparte tipo, nivel, tema, recurso (tabla, fórmula, código), casos y reglas de cada línea.
  proponer       la IA pone la idea de cada línea; el código comprueba que estén todas y que no se repitan.
  otra_idea      cambia UNA línea: otra idea, más exigente o más sencilla.

Por qué el esqueleto es código: medido con Gemini real (22-dic-2026), cuando la IA decidía también el recurso y el nivel,
ponía una tabla en «Completar», otra de adorno, y las preguntas de «analizar» eran de recordar.
"""

import copy
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

import asistente_ia as cato
from asistente_ia import NIVELES, NOMBRE_TIPO, RECURSOS, TIPOS, ErrorEncargo, _delimitado, _entero, _norm, _texto
from en_paralelo import en_paralelo
from ia_cancelacion import ConversionCancelada, comprobar_cancelacion
from ia_prompts import (ESTADOS_TOQUE, PROMPT_PROPUESTA, PROMPT_TEMAS, PROMPT_TOQUE, PROPUESTA_SCHEMA, TEMAS_SCHEMA,
                        TOQUE_SCHEMA)
from ia_proveedor import ParteIA, parte_texto

logger = logging.getLogger(__name__)

LINEAS_POR_LLAMADA = 25
MAX_IDEA = 240
# Tipos cuya respuesta es un término, un orden o un sí/no: normalmente son de comprender.
_BAJOS = ("truefalse", "matching", "cloze", "shortanswer", "ordering")
# Qué tipos pueden llevar cada recurso, por orden de preferencia.
_PARA_RECURSO = {
    "formula": ("numerical", "multichoice", "truefalse", "essay"),
    "tabla": ("multichoice", "numerical", "essay", "truefalse"),
    "codigo": ("multichoice", "shortanswer", "essay", "truefalse", "numerical"),
}
# Que no haya material no es un problema que contarle: lo eligió él.
_SIN_MATERIAL = re.compile(r"sin (?:ningun )?material|no (?:hay|se adjunto|me diste|recibi) (?:ningun )?material")
_EN_CASO = ("multichoice", "truefalse", "numerical", "shortanswer")


# ── 1. Los temas ────────────────────────────────────────────────────────────

def leer_temas(cuerpo: Dict[str, Any], progress=None, ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{titulo, temas: [{nombre, idea, trae, peso}], advertencia}. `cuerpo` = {"encargo": {...}} (sin temas todavía)."""
    enc = cato.normalizar_encargo((cuerpo or {}).get("encargo"))
    mats = cato._materiales_de(enc)
    cato._comprobar_clave()
    cache = ia_cache if ia_cache is not None else {}
    if "temas" not in cache:
        cato._emitir(progress, type="stage", key="ai", message="Estoy leyendo tu material…" if mats else "Estoy pensando en el tema…")
        partes = [parte_texto(_contexto_corto(enc))]
        cache["temas"] = cato._llamar(PROMPT_TEMAS, partes, TEMAS_SCHEMA, 0.2, on_retry=cato._al_reintentar(progress),
                                      material=cato.partes_material(mats, cato._figuras_a_usar(enc, mats)))
    datos = copy.deepcopy(cache["temas"])
    temas, vistos = [], set()
    for t in datos.get("temas") or []:
        nombre = _texto(t.get("nombre"), 60) if isinstance(t, dict) else ""
        if nombre and _norm(nombre) not in vistos and len(temas) < 10:
            vistos.add(_norm(nombre))
            temas.append({"nombre": nombre, "idea": _texto(t.get("idea"), 140), "peso": t.get("peso") if t.get("peso") in ("alto", "medio", "bajo") else "medio",
                          "trae": [r for r in RECURSOS if r in (t.get("trae") or [])]})
    if not temas:
        raise HTTPException(status_code=502, detail="No pude sacar los temas. Inténtalo de nuevo.")
    return {"titulo": _texto(datos.get("titulo"), 70), "temas": temas,
            "advertencia": "" if _SIN_MATERIAL.search(_norm(datos.get("advertencia"))) and not mats else _texto(datos.get("advertencia"), 300)}


def _contexto_corto(enc: Dict[str, Any]) -> str:
    """Para leer los temas: de qué es la evaluación y para quién (lo demás se elige después)."""
    corto = {**enc, "enfoque": [], "duracion": None, "objetivos": enc["objetivos"], "retroalimentacion": False, "previas": {}}
    return cato.texto_encargo(corto)


# ── 2. «Tu toque» ───────────────────────────────────────────────────────────

def alcances(enc: Dict[str, Any]) -> Dict[str, str]:
    """{nombre que lee la IA y el docente: clave del código} de las preguntas a las que se puede aplicar una regla."""
    salida = {"todas": "todas", "algunas": "algunas"}
    if set(cato.reparto_por_tipo(enc)) & {"multichoice", "numerical", "essay"}:
        salida["problemas"] = "problemas"
    salida.update({NOMBRE_TIPO[t]: f"tipo:{t}" for t in cato.reparto_por_tipo(enc)})
    salida.update({f"las que llevan {cato.NOMBRE_RECURSO[r]}": f"recurso:{r}" for r in RECURSOS if enc["recursos"][r] != "ninguna"})
    salida.update({f"tema «{t['nombre']}»": f"tema:{t['nombre']}" for t in enc["temas"]})
    return salida


# «Que haya preguntas de encontrar el error» no son todas. La IA lo sabe casi siempre; si se le pasa, lo ve el código.
_SOLO_ALGUNAS = re.compile(r"\bhaya (?:(?:una?s?|algun[oa]s?|varias|varios|dos|tres|al menos \w{1,6}) )?(?:pregunta|problema|ejercicio|reactivo)"
                           r"|\balgun[oa]s? (?:de (?:las|los) )?(?:pregunta|problema|ejercicio|reactivo)|\ben algun[oa]s\b|\bde vez en cuando\b"
                           r"|\b(?:al menos|por lo menos) (?:una|un|dos|tres|\d) (?:pregunta|problema|ejercicio|reactivo)|\bunas cuantas\b", re.I)


def es_condicional(regla: str) -> bool:
    return bool(re.match(r"(?:si|cuando|donde|if|when) ", regla, re.I))


def entender_toque(cuerpo: Dict[str, Any], progress=None, ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Cada idea del docente como regla, con su estado. `cuerpo` = {"encargo", "ideas": [texto]}. Devuelve {ideas:
    [{texto, estado, regla, alcance, opciones, mensaje}], alcances: [{clave, nombre}]}. Nada se aplica sin que lo vea."""
    enc = cato.normalizar_encargo((cuerpo or {}).get("encargo"))
    crudas = (cuerpo or {}).get("ideas")
    ideas = [x for x in (_texto(i, 300) for i in (crudas if isinstance(crudas, list) else [])) if x][:cato.MAX_REGLAS]
    if not ideas:
        raise HTTPException(status_code=422, detail="Escribe primero tu idea.")
    cato._comprobar_clave()
    posibles = alcances(enc)
    texto = "\n".join([
        "DECISIONES YA TOMADAS",
        "- Enfoque: " + ("; ".join(cato.ENFOQUES[e] for e in enc["enfoque"]) or "una mezcla") + ".",
        "- Tipos: " + ", ".join(f"{n} de {NOMBRE_TIPO[t]}" for t, n in cato.reparto_por_tipo(enc).items()) + ".",
        f"- Exigencia: {cato.EXIGENCIAS[enc['exigencia']][0]}.",
        "- Tema: <<<" + _delimitado(enc["tema"] or ", ".join(t["nombre"] for t in enc["temas"]) or enc["evaluacion"]) + ">>>.",
        "", "ALCANCES", *(f"- {n}" for n in posibles), "", "IDEAS", *(f"{i}. <<<{_delimitado(x)}>>>" for i, x in enumerate(ideas, 1))])
    cache = ia_cache if ia_cache is not None else {}
    if "toque" not in cache:
        cache["toque"] = cato._llamar(PROMPT_TOQUE, [parte_texto(texto)], TOQUE_SCHEMA, 0.1, on_retry=cato._al_reintentar(progress))
    por_n = {_entero(x.get("n")): x for x in cache["toque"].get("ideas") or [] if isinstance(x, dict)}
    normas = {_norm(n): c for n, c in posibles.items()}
    salida = []
    for i, idea in enumerate(ideas, 1):
        x = por_n.get(i) or (next(iter(por_n.values()), {}) if len(ideas) == 1 else {})
        estado = x.get("estado") if x.get("estado") in ESTADOS_TOQUE else "vaga"
        regla = _texto(x.get("regla"), 240).rstrip(".")
        if estado == "clara" and not regla:
            estado = "vaga"
        alcance = [normas[_norm(a)] for a in x.get("alcance") or [] if isinstance(a, str) and _norm(a) in normas]
        if _SOLO_ALGUNAS.search(idea):
            alcance = ["algunas"] + [a for a in alcance if a != "todas"]
        elif "algunas" in alcance:
            alcance = [a for a in alcance if a != "todas"]
        salida.append({"texto": idea, "estado": estado, "regla": regla if estado == "clara" else "",
                       "alcance": ["todas"] if not alcance or "todas" in alcance else list(dict.fromkeys(alcance)),
                       "opciones": [o for o in (_texto(o, 240).rstrip(".") for o in x.get("opciones") or [] if isinstance(o, str)) if o][:3] if estado == "vaga" else [],
                       "mensaje": _texto(x.get("mensaje"), 240) if estado != "clara" else ""})
    return {"ideas": salida, "alcances": [{"clave": c, "nombre": n} for n, c in posibles.items()]}


def regla_aplica(regla: Dict[str, Any], linea: Dict[str, Any]) -> bool:
    """¿La regla vale para esta línea? Entre alcances de la misma clase, cualquiera («numérica» o «desarrollo»); de
    clases distintas, todas («selección múltiple» y «las que llevan una tabla»)."""
    grupos: Dict[str, List[bool]] = {}
    for a in regla["alcance"]:
        clase, _, valor = a.partition(":")
        if clase == "todas":
            return True
        if clase == "algunas":                   # las que eligió el esqueleto
            vale = regla["regla"] in (linea.get("algunas") or [])
        elif clase == "problemas":
            vale = NIVELES.index(linea["nivel"]) >= 2 and linea["tipo"] not in ("matching", "cloze", "ordering")
        elif clase == "tipo":
            vale = linea["tipo"] == valor
        elif clase == "recurso":
            vale = linea["recurso"] == valor
        elif clase == "tema":
            vale = _norm(linea["tema"]) == _norm(valor)
        else:
            continue
        grupos.setdefault(clase, []).append(vale)
    return bool(grupos) and all(any(v) for v in grupos.values())


def _elegir_algunas(lineas: List[Dict[str, Any]], enc: Dict[str, Any]) -> None:
    """Una regla para «algunas» preguntas va en una de cada cuatro (dos, como poco, si hay de dónde): primero donde mejor
    cabe (la que lleva el código, si habla de código), sin juntar dos reglas en la misma y repartidas."""
    for r in enc["reglas"]:
        if "algunas" not in r["alcance"]:
            continue
        otras = [a for a in r["alcance"] if a != "algunas"] or ["todas"]
        caben = [ln for ln in lineas if regla_aplica({**r, "alcance": otras}, ln)]
        if not caben:
            continue
        n = min(len(caben), max(1 if len(lineas) < 5 else 2, round(len(caben) / 4)))
        habla = _norm(r["regla"])
        de = {"codigo": ("codigo", "programa"), "tabla": ("tabla",), "formula": ("formula",)}
        suyo = next((k for k, palabras in de.items() if any(p in habla for p in palabras)), None)

        def cuesta(ln: Dict[str, Any]) -> Tuple[int, ...]:
            return (len(ln.get("algunas") or []), int(suyo is not None and ln["recurso"] != suyo), int(bool(ln["caso"])),
                    {"multichoice": 0, "shortanswer": 1, "numerical": 1, "essay": 1, "truefalse": 2}.get(ln["tipo"], 3))

        orden = sorted(caben, key=cuesta)
        mejores = [ln for ln in orden if cuesta(ln) <= cuesta(orden[n - 1])]
        for k in range(n):
            mejores[(k * len(mejores)) // n].setdefault("algunas", []).append(r["regla"])


def reglas_de(enc: Dict[str, Any], linea: Dict[str, Any]) -> List[str]:
    return [r["regla"] for r in enc["reglas"] if regla_aplica(r, linea)]


# ── 3. El esqueleto (sin IA) ────────────────────────────────────────────────

def _niveles(lineas: List[Dict[str, Any]], tramos: Dict[str, int]) -> None:
    """El nivel de cada línea según la exigencia: primero lo que mejor lo admite."""
    alto, medio = tramos["alto"], tramos["medio"]
    for ln in lineas:
        ln["nivel"] = "comprender"
        if ln["tipo"] == "essay":
            ln["nivel"] = "evaluar"
            alto -= 1
    mc = [ln for ln in lineas if ln["tipo"] == "multichoice"]
    num = [ln for ln in lineas if ln["tipo"] == "numerical"]
    for ln in num:                                   # una numérica es, como poco, de aplicar
        ln["nivel"] = "aplicar"
        medio -= 1
    n_alto = max(0, min(alto, len(mc)))
    for ln in mc[len(mc) - n_alto:]:
        ln["nivel"] = "analizar"
    for ln in num[:max(0, min(alto - n_alto, len(num)))]:
        ln["nivel"] = "analizar"
        medio += 1
    otros = [ln for t in ("truefalse", "cloze", "shortanswer", "ordering") for ln in lineas if ln["tipo"] == t]
    for ln in ([x for x in reversed(mc) if x["nivel"] == "comprender"] + otros)[:max(0, medio)]:
        ln["nivel"] = "aplicar"


def _casos(lineas: List[Dict[str, Any]]) -> None:
    """Grupos de 3 líneas seguidas (2 si hay pocas) que comparten una situación: uno por cada 8 preguntas."""
    n = len(lineas)
    tam = 3 if n >= 6 else 2
    for k in range(1, max(1, round(n / 8)) + 1):
        for desde in (2, 0):                         # mejor donde se aplica o se analiza
            i = next((i for i in range(n - tam + 1) if all(ln["tipo"] in _EN_CASO and not ln["caso"] and NIVELES.index(ln["nivel"]) >= desde
                                                           for ln in lineas[i:i + tam])), None)
            if i is not None:
                for ln in lineas[i:i + tam]:
                    ln["caso"] = k
                break


def _recursos(lineas: List[Dict[str, Any]], pedidos: Dict[str, str]) -> None:
    n = len(lineas)
    faltan = {r: {"ninguna": 0, "algunas": max(1, round(n / 4)), "muchas": -(-n // 2)}[pedidos[r]] for r in RECURSOS}
    primeras = {}
    for ln in lineas:
        primeras.setdefault(ln["caso"], ln)
    while any(faltan.values()):
        puesto = False
        for r in RECURSOS:
            if not faltan[r]:
                continue
            # En un caso, el recurso se muestra una vez, con la situación: lo lleva su primera pregunta.
            libres = [ln for ln in lineas if ln["recurso"] == "ninguno" and ln["tipo"] in _PARA_RECURSO[r]
                      and (not ln["caso"] or primeras[ln["caso"]] is ln)]
            if not libres:
                faltan[r] = 0
                continue
            elegida = min(libres, key=lambda ln: (_PARA_RECURSO[r].index(ln["tipo"]) >= 2, -NIVELES.index(ln["nivel"]),
                                                  _PARA_RECURSO[r].index(ln["tipo"])))
            elegida["recurso"] = r
            if NIVELES.index(elegida["nivel"]) < 2 and elegida["tipo"] != "multichoice":
                elegida["nivel"] = "aplicar"
            faltan[r] -= 1
            puesto = True
        if not puesto:
            break


def _temas(lineas: List[Dict[str, Any]], temas: List[Dict[str, Any]]) -> None:
    """Más preguntas a los temas con más peso; un recurso, solo en un tema que lo permite."""
    cupo = cato._mayor_resto(len(lineas), {t["nombre"]: 2.0 if t["peso"] == "mas" else 1.0 for t in temas}, [t["nombre"] for t in temas])
    cupo = {t["nombre"]: cupo.get(t["nombre"], 0) for t in temas}
    unidades: List[List[Dict[str, Any]]] = []
    for ln in lineas:
        if ln["caso"] and unidades and unidades[-1][0]["caso"] == ln["caso"]:
            unidades[-1].append(ln)
        else:
            unidades.append([ln])

    def pide(u: List[Dict[str, Any]]) -> Tuple[str, ...]:
        if u[0]["recurso"] != "ninguno":
            return (u[0]["recurso"],)
        return ("formula", "tabla") if any(ln["tipo"] == "numerical" for ln in u) else ()

    for u in sorted(unidades, key=lambda u: not pide(u)):
        necesita = pide(u)
        sirven = [t for t in temas if not necesita or t["trae"] is None or set(necesita) & set(t["trae"])] or temas
        tema = max(sirven, key=lambda t: cupo[t["nombre"]])
        cupo[tema["nombre"]] -= len(u)
        for ln in u:
            ln["tema"] = tema["nombre"]
    # Los recursos y los cálculos se juntan en los temas que los permiten: que por eso ningún tema elegido se quede sin
    # preguntas mientras otro tiene dos o más y alguna podría ser de cualquiera.
    peso = {t["nombre"]: 2.0 if t["peso"] == "mas" else 1.0 for t in temas}
    for t in temas:
        de = {n: [u for u in unidades if u[0]["tema"] == n] for n in peso}
        if de[t["nombre"]]:
            continue
        ceden = [n for n in peso if len(de[n]) > 1 and any(not pide(u) for u in de[n])]
        if not ceden:
            break
        cede = max(ceden, key=lambda n: sum(map(len, de[n])) / peso[n])
        for ln in min((u for u in de[cede] if not pide(u)), key=len):
            ln["tema"] = t["nombre"]


def esqueleto(enc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Las líneas de la propuesta con todo decidido menos la idea."""
    temas = enc["temas"] or [{"nombre": enc["tema"] or "General", "idea": "", "peso": "normal", "trae": None}]
    reparto = cato.reparto_por_tipo(enc)
    lineas = [{"tipo": t, "recurso": "ninguno", "caso": 0, "varias": False} for t in TIPOS for _ in range(reparto.get(t, 0))]
    _niveles(lineas, cato.niveles_objetivo(enc)[1])
    lineas.sort(key=lambda ln: (ln["tipo"] == "essay", NIVELES.index(ln["nivel"])))
    if enc["casos"]:
        _casos(lineas)
    # Un recurso que ningún tema permite no se fuerza: saldría una fórmula inventada o una tabla de adorno.
    pedidos = {r: enc["recursos"][r] if any(t["trae"] is None or r in t["trae"] for t in temas) else "ninguna" for r in RECURSOS}
    _recursos(lineas, pedidos)
    if not enc["casos"]:                              # un recurso pudo subir el nivel de una línea
        lineas.sort(key=lambda ln: (ln["tipo"] == "essay", NIVELES.index(ln["nivel"])))
    _temas(lineas, temas)
    mc = [ln for ln in lineas if ln["tipo"] == "multichoice"]
    varias = cato.mc_con_varias(enc, len(mc))
    for k in range(varias):                           # repartidas, no todas seguidas
        mc[(k * len(mc)) // varias]["varias"] = True
    for i, ln in enumerate(lineas, 1):
        ln["orden"] = i
    _elegir_algunas(lineas, enc)
    return lineas


# ── 4. La propuesta ─────────────────────────────────────────────────────────

def forma_de(linea: Dict[str, Any], detalles: Dict[str, int]) -> str:
    tipo = linea["tipo"]
    if tipo == "multichoice":
        n = detalles["mc_opciones"]
        cuantas = "2" if n <= 3 else f"de 2 a {n - 1}"
        return f"{n} opciones, " + (f"VARIAS correctas ({cuantas}, nunca todas; termina con «Selecciona todas las correctas.»)"
                                    if linea.get("varias") else "UNA correcta")
    if tipo == "matching":
        extra = detalles["matching_distractores"]
        return f"{detalles['matching_parejas']} parejas y " + (f"{extra} de más a la derecha" if extra else "NINGUNA de más")
    if tipo == "ordering":
        return f"hasta {detalles['ordering_elementos']} elementos"
    if tipo == "cloze":
        return f"{detalles['cloze_espacios']} espacio" + ("" if detalles["cloze_espacios"] == 1 else "s")
    return ""


def texto_linea(linea: Dict[str, Any], enc: Dict[str, Any], con_idea: bool = True) -> str:
    """Una línea del plan como la lee la IA."""
    forma = forma_de(linea, enc["detalles"])
    cabeza = [f"{linea['orden']}. {NOMBRE_TIPO[linea['tipo']]} ({linea['tipo']})" + (f": {forma}" if forma else ""),
              f"nivel {linea['nivel']}", f"tema <<<{_delimitado(linea['tema'])}>>>", f"recurso: {linea['recurso']}"]
    if linea.get("caso"):
        cabeza.append(f"CASO {linea['caso']}")
    lineas = [" · ".join(cabeza)]
    if con_idea:
        for campo, nombre in (("situacion", "Situación del caso"), ("datos", "Datos del supuesto"), ("idea", "Idea"), ("razonamiento", "Razonamiento"), ("giro", "Giro"),
                              ("error_comun", "Error común")):
            if linea.get(campo):
                lineas.append(f"   {nombre}: {_delimitado(linea[campo])}")
    lineas += [f"   {'SOLO SI VIENE AL CASO' if es_condicional(r) else f'DEBE ({i})'}: {_delimitado(r)}." for i, r in enumerate(reglas_de(enc, linea), 1)]
    return "\n".join(lineas)


_VACIAS = set("de la el los las un una unos unas y o en con por para que se su sus del al a es lo como cual cuando segun entre "
              "calcular identificar determinar explicar analizar comparar evaluar hallar elegir decidir reconocer".split())


def _contenido(texto: str) -> set:
    # La raíz (6 letras) une «calcular la mediana» con «cálculo de la mediana».
    return {w[:6] for w in _norm(texto).split() if w not in _VACIAS and (len(w) > 2 or w.isdigit())}


def se_parecen(a: str, b: str) -> bool:
    """¿Dos ideas piden lo mismo? Casi todas las palabras con contenido de la más corta están en la otra."""
    x, y = _contenido(a), _contenido(b)
    menor = min(len(x), len(y))
    return _norm(a) == _norm(b) or (menor >= 3 and len(x & y) >= 0.75 * menor)


def _limpiar_idea(x: Dict[str, Any], linea: Dict[str, Any]) -> None:
    linea["idea"] = _texto(x.get("idea"), MAX_IDEA)
    for campo in ("datos", "razonamiento", "giro", "error_comun"):
        linea[campo] = _texto(x.get(campo), 400)
    linea["situacion"] = _texto(x.get("caso"), 300) if linea["caso"] else ""


def _pedir_ideas(lineas: List[Dict[str, Any]], enc: Dict[str, Any], ya: List[str], material: List[ParteIA], cache_mat,
                 temperatura: float = 0.4, extra: str = "", progress=None) -> Dict[int, Dict[str, Any]]:
    temas = {t["nombre"]: t["idea"] for t in enc["temas"]}
    usados = list(dict.fromkeys(ln["tema"] for ln in lineas))
    bloques = [cato.texto_encargo(enc),
               "TEMAS\n" + "\n".join(f"- <<<{_delimitado(t)}>>>" + (f": {_delimitado(temas[t])}" if temas.get(t) else "") for t in usados),
               "YA TIENE (no lo repitas)\n" + "\n".join(f"- <<<{_delimitado(x[:300])}>>>" for x in ya) if ya else "",
               extra,
               "PLANTILLA\n" + "\n".join(texto_linea(ln, enc, con_idea=False) for ln in lineas)]
    datos = cato._llamar(PROMPT_PROPUESTA, [parte_texto("\n\n".join(b for b in bloques if b))], PROPUESTA_SCHEMA, temperatura,
                         on_retry=cato._al_reintentar(progress), material=material, cache=cache_mat)
    return {_entero(x.get("orden")): x for x in datos.get("lineas") or [] if isinstance(x, dict) and _texto(x.get("idea"), 10)}


def _tandas_por_tema(lineas: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Grupos de hasta LINEAS_POR_LLAMADA con los temas juntos: dos llamadas distintas no proponen lo mismo."""
    orden_temas = list(dict.fromkeys(ln["tema"] for ln in lineas))
    juntas = sorted(lineas, key=lambda ln: (orden_temas.index(ln["tema"]), ln["orden"]))
    tandas: List[List[Dict[str, Any]]] = [[]]
    for ln in juntas:                                 # las de un mismo caso, juntas: comparten la situación
        sigue = ln["caso"] and tandas[-1] and tandas[-1][-1]["caso"] == ln["caso"]
        if len(tandas[-1]) >= LINEAS_POR_LLAMADA and not sigue:
            tandas.append([])
        tandas[-1].append(ln)
    return [sorted(t, key=lambda ln: ln["orden"]) for t in tandas]


def proponer(cuerpo: Dict[str, Any], progress=None, ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{lineas, avisos}: lo que Cato va a preguntar, para que el docente lo apruebe."""
    enc = cato.normalizar_encargo((cuerpo or {}).get("encargo"))
    if not enc["temas"]:
        raise ErrorEncargo(["Elige al menos un tema."])
    mats = cato._materiales_de(enc)
    cato._comprobar_clave()
    material = cato.partes_material(mats, cato._figuras_a_usar(enc, mats))
    cache = ia_cache if ia_cache is not None else {}
    lineas = esqueleto(enc)
    cache_mat = cato.CacheDelMaterial(material)
    try:
        cato._emitir(progress, type="stage", key="ai", message="Estoy pensando qué preguntar…")
        tandas = _tandas_por_tema(lineas)
        if len(tandas) > 1:
            cache_mat.nombre_para_usar()
        if "ideas" not in cache:
            ideas: Dict[int, Dict[str, Any]] = {}
            for parte in en_paralelo(lambda t: _pedir_ideas(t, enc, enc["existentes"], material, cache_mat, progress=progress), tandas):
                ideas.update(parte)
            cache["ideas"] = ideas
        # (con números como texto si las respuestas vienen de una grabación en JSON)
        ideas, extra = ({_entero(k): v for k, v in (cache.get(x) or {}).items()} for x in ("ideas", "ideas_2"))
        for ln in lineas:
            _limpiar_idea(ideas.get(ln["orden"]) or {}, ln)
        comprobar_cancelacion()
        # Las que no llegaron o piden lo mismo que otra (o que una pregunta que ya está): se piden una vez más, solo ellas.
        malas = _sin_idea_propia(lineas, enc["existentes"])
        if malas:
            try:
                if "ideas_2" not in cache:
                    ya = enc["existentes"] + [ln["idea"] for ln in lineas if ln["idea"]]
                    cache["ideas_2"] = extra = _pedir_ideas(malas, enc, ya, material, cache_mat, 0.7, progress=progress)
                for ln in malas:
                    nueva = extra.get(ln["orden"])
                    if nueva:
                        _limpiar_idea(nueva, ln)
            except ConversionCancelada:
                raise
            except Exception as exc:  # noqa: BLE001 — con la primera propuesta basta: el docente puede cambiar cada línea
                logger.warning("Cato: no se pudieron pedir otras ideas: %s", exc)
    finally:
        cache_mat.cerrar()
    lineas = [ln for ln in lineas if ln["idea"]]
    if not lineas:
        raise HTTPException(status_code=502, detail="Cato no devolvió ninguna idea. Inténtalo de nuevo.")
    for i, ln in enumerate(lineas, 1):
        ln["orden"] = i
    corto = cato.material_corto(mats, enc["total"], con_imagenes=bool(enc.get("con_imagenes")))
    avisos = [corto] if corto else []
    sin_nada = [t["nombre"] for t in enc["temas"] if not any(ln["tema"] == t["nombre"] for ln in lineas)]
    if sin_nada:
        cuales = ", ".join(f"«{t}»" for t in sin_nada[:4]) + (f" y {len(sin_nada) - 4} más" if len(sin_nada) > 4 else "")
        avisos.append(f"Con {len(lineas)} {'pregunta' if len(lineas) == 1 else 'preguntas'} de estos tipos "
                      + ("quedó fuera un tema" if len(sin_nada) == 1 else "quedaron fuera varios temas") + f": {cuales}.")
    return {"lineas": [publica(ln, enc) for ln in lineas], "avisos": avisos}


def _sin_idea_propia(lineas: List[Dict[str, Any]], existentes: List[str]) -> List[Dict[str, Any]]:
    malas, vistas = [], list(existentes)
    for ln in lineas:
        if not ln["idea"] or any(se_parecen(ln["idea"], v) for v in vistas):
            malas.append(ln)
        else:
            vistas.append(ln["idea"])
    return malas


def publica(linea: Dict[str, Any], enc: Dict[str, Any]) -> Dict[str, Any]:
    """La línea como viaja a la pantalla (con sus reglas a la vista) y vuelve al crear."""
    return {**{k: linea[k] for k in ("orden", "tipo", "nivel", "tema", "recurso", "caso", "varias", "datos", "idea", "razonamiento", "giro",
                                    "error_comun", "situacion")}, "algunas": list(linea.get("algunas") or []),
            "reglas": reglas_de(enc, linea)}


def lineas_validas(crudas: Any) -> List[Dict[str, Any]]:
    """Las líneas que devuelve la pantalla, con la forma esperada. Las reglas no se leen de aquí: salen del encargo."""
    lineas = []
    for x in crudas if isinstance(crudas, list) else []:
        if not isinstance(x, dict) or x.get("tipo") not in TIPOS or x.get("nivel") not in NIVELES:
            continue
        caso = _entero(x.get("caso")) or 0
        lineas.append({"tipo": x["tipo"], "nivel": x["nivel"], "tema": _texto(x.get("tema"), 80) or "General",
                       "recurso": x.get("recurso") if x.get("recurso") in RECURSOS else "ninguno", "caso": caso if 0 < caso <= 50 else 0,
                       "varias": x.get("varias") is True and x["tipo"] == "multichoice", "idea": _texto(x.get("idea"), MAX_IDEA),
                       "algunas": [a for a in (_texto(r, 240) for r in (x["algunas"] if isinstance(x.get("algunas"), list) else [])[:cato.MAX_REGLAS]) if a],
                       **{c: _texto(x.get(c), 400) for c in ("datos", "razonamiento", "giro", "error_comun", "situacion")}})
    if not lineas:
        raise ErrorEncargo(["La propuesta quedó sin preguntas."])
    if len(lineas) > cato.MAX_PREGUNTAS:
        raise ErrorEncargo([f"La propuesta pide más de {cato.MAX_PREGUNTAS} preguntas."])
    # Un caso son líneas seguidas: si se quitó una de en medio sigue siendo caso; si quedó una sola, ya no lo es.
    for k in {ln["caso"] for ln in lineas if ln["caso"]}:
        suyas = [i for i, ln in enumerate(lineas) if ln["caso"] == k]
        seguidas = suyas == list(range(suyas[0], suyas[-1] + 1))
        situacion = next((lineas[i]["situacion"] for i in suyas if lineas[i]["situacion"]), "")
        for i in suyas:
            lineas[i]["situacion"] = situacion if i == suyas[0] else ""
            if len(suyas) < 2 or not seguidas:
                lineas[i]["caso"], lineas[i]["situacion"] = 0, ""
    for i, ln in enumerate(lineas, 1):
        ln["orden"] = i
    return lineas


# ── 5. Cambiar una línea ────────────────────────────────────────────────────

CAMBIOS = ("otra", "mas", "menos")
_ESCALERA = ("recordar", "comprender", "aplicar", "analizar", "evaluar")


def nivel_vecino(tipo: str, nivel: str, cambio: str) -> Optional[str]:
    """El nivel siguiente («mas») o el anterior («menos»), o None si ese tipo no da para más."""
    i = _ESCALERA.index(nivel) if nivel in _ESCALERA else len(_ESCALERA) - 1
    tope = {"matching": 2, "cloze": 2, "shortanswer": 2, "ordering": 2, "truefalse": 3}.get(tipo, 4)
    piso = {"numerical": 2, "essay": 1}.get(tipo, 0)
    j = i + (1 if cambio == "mas" else -1)
    return _ESCALERA[j] if piso <= j <= tope else None


def otra_idea(cuerpo: Dict[str, Any]) -> Dict[str, Any]:
    """`cuerpo` = {"encargo", "lineas", "orden", "cambio": otra|mas|menos}. Devuelve {linea}."""
    cuerpo = cuerpo or {}
    enc = cato.normalizar_encargo(cuerpo.get("encargo"))
    lineas = lineas_validas(cuerpo.get("lineas"))
    orden, cambio = _entero(cuerpo.get("orden")), cuerpo.get("cambio")
    if orden is None or not 1 <= orden <= len(lineas) or cambio not in CAMBIOS:
        raise HTTPException(status_code=422, detail="No encontré esa pregunta de la propuesta.")
    linea = lineas[orden - 1]
    vieja = linea["idea"]
    if cambio != "otra":
        nivel = nivel_vecino(linea["tipo"], linea["nivel"], cambio)
        if nivel is None:
            raise HTTPException(status_code=422, detail=f"Una pregunta de {NOMBRE_TIPO[linea['tipo']]} no da para "
                                + ("más exigencia" if cambio == "mas" else "algo más sencillo") + ". Pide otra idea o cambia su tipo en el editor.")
        linea["nivel"] = nivel
    mats = cato._materiales_de(enc)
    cato._comprobar_clave()
    material = cato.partes_material(mats, cato._figuras_a_usar(enc, mats))
    pedido = {"otra": f"Busca una idea DISTINTA de <<<{_delimitado(vieja)}>>>: otro aspecto del tema.",
              "mas": f"Sobre lo mismo que <<<{_delimitado(vieja)}>>>, algo MÁS EXIGENTE: del nivel {linea['nivel']}, con un paso más de razonamiento.",
              "menos": f"Sobre lo mismo que <<<{_delimitado(vieja)}>>>, algo MÁS SENCILLO: del nivel {linea['nivel']}, con menos pasos."}[cambio]
    if linea["caso"]:
        primera = next(ln for ln in lineas if ln["caso"] == linea["caso"])
        pedido += f" Es parte del caso: <<<{_delimitado(primera['situacion'])}>>>; no cambies la situación."
    ya = enc["existentes"] + [ln["idea"] for ln in lineas if ln is not linea]
    ideas = _pedir_ideas([linea], enc, ya, material, None, 0.8, "CAMBIO QUE PIDE EL DOCENTE\n" + pedido)
    nueva = ideas.get(orden) or next(iter(ideas.values()), None)
    if not nueva or not _texto(nueva.get("idea"), 10):
        raise HTTPException(status_code=502, detail="No se me ocurrió otra. Inténtalo de nuevo.")
    situacion = linea["situacion"]
    _limpiar_idea(nueva, linea)
    linea["situacion"] = situacion
    return {"linea": publica(linea, enc)}


def comprobar_pedido(cuerpo: Dict[str, Any]) -> None:
    """Lo que se puede decir sin la IA, antes de abrir la respuesta con avance."""
    enc = cato.normalizar_encargo((cuerpo or {}).get("encargo"))
    if "lineas" in (cuerpo or {}):
        lineas_validas(cuerpo["lineas"])
    cato._materiales_de(enc)
    cato._comprobar_clave()
