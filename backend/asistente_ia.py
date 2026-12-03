"""
asistente_ia.py — Cato (3.6): crear una evaluación con IA a partir de lo que pide el docente y de su material.

Flujo (las pantallas están en frontend/js/ui/catedra-ia.js):
  1. El docente adjunta su material (`leer_material`): se lee en el equipo con los mismos lectores de la
     conversión y se guarda SOLO EN MEMORIA, como el original de la revisión (originales.py).
  2. Contesta unas preguntas (el «encargo»): tipo de evaluación, tema, cuántas preguntas y de qué tipos,
     exigencia… `normalizar_encargo` lo valida y `reparto_por_tipo` decide cuántas de cada tipo.
  3. `proponer_resumen` (1.ª llamada a la IA) devuelve qué va a tener la evaluación; el docente lo aprueba.
  4. `crear_evaluacion` (2.ª llamada) redacta las preguntas según el resumen aprobado; el código mezcla las
     opciones, comprueba que cada «fuente» citada esté en el material y la 3.ª llamada contesta las preguntas
     sin ver la clave. Lo que no cuadra queda como frase de «Revisar» en la pregunta (`data.avisos_ia`).
     El resultado tiene la misma forma que una conversión (/api/parse) y se carga en el editor.

Todo pasa por la revisión del docente en el editor: nada se exporta sin pasar por ahí. Módulo plano (sin
paquetes): packaging/comun/preparar.py solo copia los backend/*.py de primer nivel.
"""

import bisect
import copy
import hashlib
import json
import logging
import random
import re
import threading
import unicodedata
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException

import ia_proveedor
import ia_reintentos
from answer_matching import OPCION_POSICIONAL
from config import GEMINI_MAX_OUTPUT_TOKENS, GEMINI_REQUEST_TIMEOUT_SECONDS_JSON
from extractor import (DocumentoDemasiadoGrande, MAX_IMAGE_PAGES, comprobar_paginas, extract_pages_text,
                       extract_text_from_txt, join_pages_with_markers, render_all_pages_as_images)
from extractor_docx import DocxInvalido, leer_docx
from ia_cancelacion import ConversionCancelada, comprobar_cancelacion
from ia_prompts import (COMPROBAR_SCHEMA, CREAR_SCHEMA, EQUILIBRAR_SCHEMA, PROMPT_COMPROBAR_EVALUACION, PROMPT_CREAR_EVALUACION,
                        PROMPT_EQUILIBRAR_OPCIONES, PROMPT_RESUMEN_EVALUACION, RESUMEN_SCHEMA)
from ia_proveedor import ParteIA, SolicitudIA, parte_imagen, parte_texto
from ia_seleccion import comprobar_finalizacion, contador_de_progreso
from modelo import SIN_RESPUESTA
from schema_adapter import adapt
from validator import partition_questions

logger = logging.getLogger(__name__)

ProgressFn = Optional[Callable[[Dict[str, Any]], None]]

# ── Límites ─────────────────────────────────────────────────────────────────
MIN_PREGUNTAS, MAX_PREGUNTAS = 1, 60
MAX_MATERIALES = 5                    # archivos por evaluación
MAX_PALABRAS = 150_000                # entre todos (unas 300 páginas)
MAX_EN_MEMORIA = 12                   # materiales guardados a la vez (los más viejos se olvidan)
MAX_CARACTERES_EN_MEMORIA = 8_000_000
MAX_TEXTO_PEGADO = 600_000            # caracteres
MAX_EXISTENTES = 200                  # enunciados que ya tiene el editor (para no repetirlos)
MAX_PREVIAS = 1000                    # preguntas por tipo que ya tiene la evaluación (modo «agregar»)
MODOS_TIPOS = ("mezcla", "solo_mc", "personalizado", "complementar")
ID_VALIDO = re.compile(r"^[0-9a-f]{32}$")

TIPOS = ("multichoice", "truefalse", "matching", "cloze", "shortanswer", "numerical", "essay")
NOMBRE_TIPO = {
    "multichoice": "selección múltiple", "truefalse": "verdadero o falso", "matching": "emparejamiento",
    "cloze": "completar", "shortanswer": "respuesta corta", "numerical": "numérica", "essay": "desarrollo",
}
NIVELES = ("recordar", "comprender", "aplicar", "analizar", "evaluar", "crear")
TRAMO_DE_NIVEL = {"recordar": "bajo", "comprender": "bajo", "aplicar": "medio",
                  "analizar": "alto", "evaluar": "alto", "crear": "alto"}
# Minutos que suele tomar contestar cada tipo (para el resumen: «unos 40 minutos»).
MINUTOS_POR_TIPO = {"multichoice": 1.5, "truefalse": 0.75, "matching": 3, "cloze": 2,
                    "shortanswer": 1.5, "numerical": 4, "essay": 10}

# Exigencia: proporción de preguntas de nivel bajo (recordar, comprender), medio (aplicar) y alto
# (analizar, evaluar, crear). La equilibrada cumple lo de la skill: al menos 60 % de aplicar hacia arriba.
EXIGENCIAS = {
    "equilibrada": ("equilibrada: al menos 60 % de aplicar, analizar o evaluar", (0.4, 0.3, 0.3)),
    "comprension": ("más de comprensión: sobre todo recordar y comprender", (0.6, 0.25, 0.15)),
    "analisis": ("más de casos y análisis: sobre todo aplicar, analizar y evaluar", (0.2, 0.35, 0.45)),
}
DIFICULTADES = {"facil": "fácil", "media": "media", "dificil": "difícil", "mezclada": "mezclada (fáciles, medias y difíciles)"}
EXTRAS = {
    "casos_reales": "casos prácticos: situaciones reales en las que se aplica lo de la asignatura",
    "calculos": "preguntas con cálculos",
    "codigo": "fragmentos de código",
    "formulas": "fórmulas",
    "retroalimentacion": "retroalimentación para el estudiante en cada pregunta",
}

# ── Frases de «Revisar» (data.avisos_ia) y avisos generales ────────────────
AVISO_FUENTE_NO = "No encontré este dato en tu material: compruébalo"
AVISO_SIN_FUENTE = "No dice de qué parte de tu material sale: comprueba el dato"
AVISO_OTRA_RESPUESTA = "Otra lectura da otra respuesta: revisa la clave"
AVISO_AMBIGUA = "Puede tener más de una respuesta defendible: revísala"
AVISO_CALCULO = "Comprueba el cálculo y el resultado"
AVISO_SIN_MATERIAL = "Sin material, Cato usó conocimiento general: comprueba los datos de cada pregunta."
AVISO_ESCANEADO = "Tu material es un PDF escaneado: no se pudo comprobar cada dato contra el texto."
AVISO_SIN_COMPROBACION = "No se pudo hacer la comprobación de las respuestas: revísalas tú."
PALABRAS_POR_PREGUNTA_MIN = 40       # menos que esto, el material no alcanza y la IA completa con lo que sabe
AVISO_MATERIAL_CORTO = ("Tu material es corto para {n} preguntas: Cato tuvo que completar con conocimiento general. "
                        "Comprueba los datos de cada pregunta, o pide menos preguntas.")


def no_cabe(minutos: int, duracion: Optional[int]) -> Optional[str]:
    """El aviso si contestar la evaluación toma claramente más de lo que dura (un 10 % y 5 minutos de margen)."""
    if not duracion or minutos <= max(duracion * 1.1, duracion + 5):
        return None
    return (f"Contestarla toma unos {minutos} minutos y la evaluación dura {duracion}: "
            "quita preguntas o dale más tiempo.")


def material_corto(mats: List["Material"], total: int) -> Optional[str]:
    """El aviso si el material (con texto) tiene menos de PALABRAS_POR_PREGUNTA_MIN palabras por pregunta."""
    palabras = sum(m.palabras for m in mats)
    if not mats or any(m.escaneado for m in mats) or not total or palabras >= PALABRAS_POR_PREGUNTA_MIN * total:
        return None
    return AVISO_MATERIAL_CORTO.format(n=total)


class ErrorEncargo(HTTPException):
    def __init__(self, errores: List[str]):
        super().__init__(status_code=422, detail={"message": "Revisa lo que pediste:", "errors": errores})


# ══════════════════════════════════════════════════════════════════════════
# 1. El material, solo en memoria
# ══════════════════════════════════════════════════════════════════════════

@dataclass
class Material:
    nombre: str
    texto: str                                   # con marcas «[Página N]» si es un PDF
    imagenes: List[ParteIA] = field(default_factory=list)   # páginas de un PDF escaneado
    paginas: int = 0

    @property
    def palabras(self) -> int:
        return len(self.texto.split())

    @property
    def escaneado(self) -> bool:
        return not self.texto.strip() and bool(self.imagenes)


_cerrojo = threading.Lock()
_materiales: "OrderedDict[str, Material]" = OrderedDict()


def _guardar(m: Material) -> str:
    ident = uuid.uuid4().hex
    with _cerrojo:
        _materiales[ident] = m
        while len(_materiales) > MAX_EN_MEMORIA or sum(len(x.texto) for x in _materiales.values()) > MAX_CARACTERES_EN_MEMORIA:
            _materiales.popitem(last=False)
        if ident not in _materiales:
            raise HTTPException(status_code=413, detail="El material es demasiado grande para leerlo de una vez.")
    return ident


def obtener_material(ident: str) -> Material:
    if not isinstance(ident, str) or not ID_VALIDO.match(ident):
        raise HTTPException(status_code=404, detail="No encontré uno de tus archivos: vuelve a adjuntarlo.")
    with _cerrojo:
        m = _materiales.get(ident)
        if m is not None:
            _materiales.move_to_end(ident)
    if m is None:
        raise HTTPException(status_code=404, detail="No encontré uno de tus archivos (se cerró Cátedra o se adjuntaron otros): vuelve a adjuntarlo.")
    return m


def olvidar_materiales() -> None:
    with _cerrojo:
        _materiales.clear()


def leer_material(raw: bytes, nombre: str) -> Dict[str, Any]:
    """Lee un PDF, Word o TXT y lo guarda en memoria. Devuelve lo que la pantalla muestra del archivo.
    No usa la IA ni la clave."""
    nombre = (nombre or "material").strip()[:200] or "material"
    sufijo = Path(nombre).suffix.lower()
    if sufijo not in (".pdf", ".docx", ".txt"):
        raise HTTPException(status_code=400, detail="Adjunta un PDF, un Word (.docx) o un TXT.")
    if not raw:
        raise HTTPException(status_code=422, detail="El archivo está vacío.")
    aviso = None
    imagenes: List[ParteIA] = []
    paginas = 0
    try:
        if sufijo == ".pdf":
            comprobar_paginas(raw)
            textos = extract_pages_text(raw)
            paginas = len(textos)
            texto = join_pages_with_markers(textos) if any(t.strip() for t in textos) else ""
            if not texto.strip():
                imgs, total = render_all_pages_as_images(raw, con_total=True)
                imagenes = [parte_imagen(im) for im in imgs]
                paginas = total
                if total > len(imgs):
                    aviso = f"Es un PDF escaneado: solo se leerán sus primeras {MAX_IMAGE_PAGES} páginas."
        elif sufijo == ".docx":
            texto = leer_docx(raw).texto_plano
        else:
            texto = extract_text_from_txt(raw)
    except DocumentoDemasiadoGrande as exc:
        raise HTTPException(status_code=413, detail=str(exc))
    except DocxInvalido as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo leer el material '%s': %s", nombre, exc)
        raise HTTPException(status_code=422, detail="No se pudo leer el archivo. ¿Está dañado o tiene contraseña?")
    if not texto.strip() and not imagenes:
        raise HTTPException(status_code=422, detail="No encontré texto en el archivo.")
    m = Material(nombre=nombre, texto=texto, imagenes=imagenes, paginas=paginas)
    if m.palabras > MAX_PALABRAS:
        raise HTTPException(status_code=413, detail=(
            f"El archivo tiene unas {m.palabras:,} palabras; el máximo es {MAX_PALABRAS:,}. ".replace(",", " ")
            + "Adjunta solo los capítulos que entran en la evaluación."))
    ident = _guardar(m)
    return {"id": ident, "nombre": nombre, "palabras": m.palabras, "paginas": paginas,
            "escaneado": m.escaneado, "aviso": aviso}


# ══════════════════════════════════════════════════════════════════════════
# 2. El encargo: lo que respondió el docente
# ══════════════════════════════════════════════════════════════════════════

def _texto(v: Any, limite: int) -> str:
    if not isinstance(v, str):
        return ""
    v = "".join(c for c in v if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return re.sub(r"[ \t]+", " ", v).strip()[:limite]


def _entero(v: Any) -> Optional[int]:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    # Solo dígitos ASCII: «²» o los dígitos de otros alfabetos pasan str.isdigit() y int() falla con ellos.
    if isinstance(v, str) and re.fullmatch(r"[0-9]{1,6}", v.strip()):
        return int(v.strip())
    return None


def normalizar_encargo(d: Any) -> Dict[str, Any]:
    """Valida y limpia el encargo. Lanza ErrorEncargo (422) con todo lo que falta o sobra."""
    if not isinstance(d, dict):
        raise ErrorEncargo(["El pedido llegó vacío."])
    errores: List[str] = []
    origen = d.get("origen")
    if origen not in ("material", "texto", "tema"):
        errores.append("Elige de dónde salen las preguntas.")
    materiales = d.get("materiales") if isinstance(d.get("materiales"), list) else []
    materiales = [m for m in materiales if isinstance(m, str)]
    if origen == "material" and not materiales:
        errores.append("Adjunta tu material o elige otra opción.")
    if len(materiales) > MAX_MATERIALES:
        errores.append(f"Adjunta como mucho {MAX_MATERIALES} archivos.")
    texto = _texto(d.get("texto"), MAX_TEXTO_PEGADO)
    if origen == "texto" and len(texto.split()) < 30:
        errores.append("Pega un texto más largo (al menos unas líneas) o elige otra opción.")
    tema = _texto(d.get("tema"), 300)
    if origen == "tema" and not tema:
        errores.append("Escribe el tema de la evaluación.")
    total = _entero(d.get("total"))
    if total is None or not MIN_PREGUNTAS <= total <= MAX_PREGUNTAS:
        errores.append(f"El número de preguntas debe estar entre {MIN_PREGUNTAS} y {MAX_PREGUNTAS}.")
        total = 0
    tipos = d.get("tipos") if isinstance(d.get("tipos"), dict) else {}
    modo = tipos.get("modo") if tipos.get("modo") in MODOS_TIPOS else "mezcla"
    cantidades: Dict[str, int] = {}
    if modo == "personalizado":
        crudas = tipos.get("cantidades") if isinstance(tipos.get("cantidades"), dict) else {}
        for t in TIPOS:
            n = _entero(crudas.get(t, 0))
            if n is None or n < 0:
                errores.append(f"La cantidad de {NOMBRE_TIPO[t]} no es válida.")
                n = 0
            cantidades[t] = n
        if total and sum(cantidades.values()) != total:
            errores.append(f"Las cantidades por tipo suman {sum(cantidades.values())} y pediste {total} preguntas.")
    extras = [e for e in (d.get("extras") or []) if e in EXTRAS] if isinstance(d.get("extras"), list) else []
    duracion = None
    if d.get("duracion") not in (None, ""):
        duracion = _entero(d.get("duracion"))
        if duracion is None or not 5 <= duracion <= 600:
            errores.append("La duración debe estar entre 5 y 600 minutos.")
            duracion = None
    detalles = dict(DETALLES_PREDETERMINADOS)
    crudos = d.get("detalles") if isinstance(d.get("detalles"), dict) else {}
    for clave, (minimo, maximo, nombre) in LIMITES_DETALLE.items():
        if crudos.get(clave) in (None, ""):
            continue
        n = _entero(crudos.get(clave))
        if n is None or not minimo <= n <= maximo:
            errores.append(f"Las {nombre} deben ser entre {minimo} y {maximo}.")
        else:
            detalles[clave] = n
    existentes = d.get("existentes") if isinstance(d.get("existentes"), list) else []
    existentes = [_texto(e, 300) for e in existentes[:MAX_EXISTENTES]]
    # Modo «agregar»: cuántas preguntas de cada tipo tiene YA la evaluación (para complementarla).
    previas: Dict[str, int] = {}
    crudas_previas = d.get("previas") if isinstance(d.get("previas"), dict) else {}
    for t in TIPOS:
        n = _entero(crudas_previas.get(t))
        if n is not None and 0 < n <= MAX_PREVIAS:
            previas[t] = n
    if modo == "complementar" and not previas:
        modo = "mezcla"            # no hay nada que complementar
    if errores:
        raise ErrorEncargo(errores)
    return {
        "origen": origen, "materiales": materiales, "texto": texto if origen == "texto" else "",
        "evaluacion": _texto(d.get("evaluacion"), 80) or "Evaluación",
        "tema": tema, "nivel_estudiantes": _texto(d.get("nivel_estudiantes"), 120),
        "materia": _texto(d.get("materia"), 120), "idioma": _texto(d.get("idioma"), 40) or "español",
        "total": total, "modo_tipos": modo, "cantidades": cantidades,
        "casos": d.get("casos") is True,
        "exigencia": _texto(d.get("exigencia"), 300) or "equilibrada",
        "dificultad": _texto(d.get("dificultad"), 200) or "media",
        "extras": extras, "objetivos": _texto(d.get("objetivos"), 3000),
        "duracion": duracion, "detalles": detalles, "contexto_casos": _texto(d.get("contexto_casos"), 200),
        "indicaciones": _texto(d.get("indicaciones"), 2000),
        "existentes": [e for e in existentes if e],
        "previas": previas,
    }


def _mayor_resto(total: int, pesos: Dict[str, float], orden=TIPOS) -> Dict[str, int]:
    """Reparte `total` según `pesos` (método del mayor resto); ante empates, el primero en `orden`."""
    suma = sum(pesos.values())
    if total <= 0 or suma <= 0:
        return {}
    cuotas = {t: total * p / suma for t, p in pesos.items() if p > 0}
    base = {t: int(c) for t, c in cuotas.items()}
    faltan = total - sum(base.values())
    for t in sorted(cuotas, key=lambda t: (-(cuotas[t] - base[t]), orden.index(t)))[:faltan]:
        base[t] += 1
    return {t: n for t, n in base.items() if n}


def reparto_por_tipo(enc: Dict[str, Any]) -> Dict[str, int]:
    """Cuántas preguntas de cada tipo (solo los que llevan alguna, en el orden de TIPOS)."""
    total = enc["total"]
    if enc["modo_tipos"] == "solo_mc":
        return {"multichoice": total}
    if enc["modo_tipos"] == "personalizado":
        return {t: enc["cantidades"][t] for t in TIPOS if enc["cantidades"].get(t)}
    calculos = "calculos" in enc["extras"]
    if enc["modo_tipos"] == "complementar":
        return reparto_complementario(total, enc.get("previas") or {}, calculos)
    return _mezcla(total, calculos)


def reparto_complementario(total: int, previas: Dict[str, int], calculos: bool = False) -> Dict[str, int]:
    """«Lo que le falta»: la mezcla recomendada para la evaluación ENTERA (las que tiene más las nuevas), menos lo
    que ya tiene de cada tipo; las nuevas se reparten según ese faltante. Si no le falta nada, la mezcla de siempre."""
    ideal = _mezcla(total + sum(previas.values()), calculos)
    faltante = {t: ideal.get(t, 0) - previas.get(t, 0) for t in TIPOS}
    faltante = {t: n for t, n in faltante.items() if n > 0}
    if not faltante:
        return _mezcla(total, calculos)
    reparto = _mayor_resto(total, faltante)
    return {t: reparto[t] for t in TIPOS if reparto.get(t)}


def _mezcla(total: int, calculos: bool) -> Dict[str, int]:
    # Mezcla recomendada (skill evaluaciones-utp): de todo un poco, numérica si se piden cálculos, y un
    # desarrollo cuando pasa de 10 preguntas (dos desde 30).
    desarrollo = 0 if total <= 10 else (1 if total < 30 else 2)
    resto = total - desarrollo
    if resto <= 5:
        pesos = {"multichoice": 0.6, "truefalse": 0.2, "shortanswer": 0.2, "numerical": 0.2 if calculos else 0}
    else:
        pesos = {"multichoice": 0.4, "truefalse": 0.15, "matching": 0.1, "cloze": 0.1, "shortanswer": 0.1,
                 "numerical": 0.15 if calculos else 0}
    reparto = _mayor_resto(resto, pesos)
    if desarrollo:
        reparto["essay"] = desarrollo
    return {t: reparto[t] for t in TIPOS if reparto.get(t)}


_TRAMOS = ("bajo", "medio", "alto")


def niveles_objetivo(enc: Dict[str, Any]) -> Tuple[str, Dict[str, int]]:
    """(descripción de la exigencia, preguntas por tramo {bajo, medio, alto})."""
    clave = enc["exigencia"]
    descripcion, prop = EXIGENCIAS.get(clave, (f"<<<{_delimitado(clave)}>>> (del docente)", EXIGENCIAS["equilibrada"][1]))
    tramos = _mayor_resto(enc["total"], dict(zip(_TRAMOS, prop)), _TRAMOS)
    return descripcion, {t: tramos.get(t, 0) for t in _TRAMOS}


# La forma de cada pregunta. «Opciones de más» del emparejamiento: respuestas a la derecha que no son pareja de ningún
# concepto (para que la última no salga por descarte); 0 = ninguna.
DETALLES_PREDETERMINADOS = {"mc_opciones": 4, "matching_parejas": 5, "matching_distractores": 1, "cloze_espacios": 3}
LIMITES_DETALLE = {"mc_opciones": (3, 6, "opciones de selección múltiple"), "matching_parejas": (2, 10, "parejas de emparejamiento"),
                   "matching_distractores": (0, 5, "opciones de más del emparejamiento"),
                   "cloze_espacios": (1, 20, "espacios de completar")}


def minutos_por_pregunta(tipo: str, detalles: Optional[Dict[str, int]] = None) -> float:
    """Lo que suele tomar contestar una pregunta. Completar y emparejamiento dependen de cuántos espacios o
    parejas tienen (uno de 20 espacios no tarda lo mismo que uno de 2)."""
    d = {**DETALLES_PREDETERMINADOS, **(detalles or {})}
    if tipo == "cloze":
        return 0.5 + 0.6 * d["cloze_espacios"]
    if tipo == "matching":
        return 0.5 + 0.5 * d["matching_parejas"]
    return MINUTOS_POR_TIPO.get(tipo, 1.5)


def minutos_estimados(por_tipo: Dict[str, int], detalles: Optional[Dict[str, int]] = None) -> int:
    minutos = sum(minutos_por_pregunta(t, detalles) * n for t, n in por_tipo.items())
    return max(5, int(minutos / 5.0 + 0.5) * 5)        # la mitad hacia arriba, como Math.round de la pantalla


# ══════════════════════════════════════════════════════════════════════════
# 3. Lo que se envía a la IA
# ══════════════════════════════════════════════════════════════════════════

def _delimitado(texto: str) -> str:
    """Lo escrito por el docente o el material entre marcas, sin que pueda cerrarlas antes de tiempo."""
    return texto.replace("<<<", "‹‹‹").replace(">>>", "›››")


def texto_encargo(enc: Dict[str, Any], reparto: Dict[str, int]) -> str:
    exigencia, tramos = niveles_objetivo(enc)
    lineas = ["ENCARGO DEL DOCENTE",
              f"- Evaluación: <<<{_delimitado(enc['evaluacion'])}>>>"]
    if enc["tema"]:
        lineas.append(f"- Tema: <<<{_delimitado(enc['tema'])}>>>")
    if enc["materia"]:
        lineas.append(f"- Materia: <<<{_delimitado(enc['materia'])}>>>")
    if enc["nivel_estudiantes"]:
        lineas.append(f"- Estudiantes: <<<{_delimitado(enc['nivel_estudiantes'])}>>>")
    lineas.append(f"- Idioma de la evaluación: <<<{_delimitado(enc['idioma'])}>>>")
    previas = enc.get("previas") or {}
    if previas:
        ya = sum(previas.values())
        lineas.append(f"- La evaluación YA TIENE {ya} {'pregunta' if ya == 1 else 'preguntas'} ("
                      + "; ".join(f"{n} de {NOMBRE_TIPO[t]}" for t, n in previas.items())
                      + "). Estas son preguntas NUEVAS para agregarle: que la complementen, con temas o ideas que todavía no tiene.")
    lineas.append(f"- Número de preguntas: {enc['total']}, exactamente.")
    lineas.append("- Por tipo: " + "; ".join(f"{n} de {NOMBRE_TIPO[t]} ({t})" for t, n in reparto.items()) + ".")
    det = enc.get("detalles") or DETALLES_PREDETERMINADOS
    forma = []
    if reparto.get("multichoice"):
        forma.append(f"cada selección múltiple con {det['mc_opciones']} opciones")
    if reparto.get("matching"):
        extra = det.get("matching_distractores", DETALLES_PREDETERMINADOS["matching_distractores"])
        forma.append(f"cada emparejamiento con {det['matching_parejas']} parejas y " + (
            f"{extra} {'opción' if extra == 1 else 'opciones'} de más a la derecha (que no son pareja de ningún concepto)" if extra
            else "NINGUNA opción de más: a la derecha, solo las parejas"))
    if reparto.get("cloze"):
        forma.append(f"cada completar con {det['cloze_espacios']} {'espacio' if det['cloze_espacios'] == 1 else 'espacios'}")
    if forma:
        lineas.append("- Forma, EXACTAMENTE: " + "; ".join(forma) + ".")
    if enc.get("duracion"):
        if previas:
            libres = enc["duracion"] - minutos_estimados(previas, det)
            lineas.append(f"- Duración: la evaluación entera dura {enc['duracion']} minutos; " + (
                f"para las nuevas quedan unos {libres}: que el largo de los enunciados y casos quepa en ese tiempo." if libres > 0
                else "lo que ya tiene ocupa todo ese tiempo: que las nuevas sean breves y directas."))
        else:
            lineas.append(f"- Duración: {enc['duracion']} minutos para contestar todo: que el largo de los enunciados y casos quepa en ese tiempo.")
    if enc["casos"]:
        lineas.append("- Casos para varias preguntas: SÍ. Al menos un caso (situación, texto, tabla o código) del que salgan de 2 a 4 preguntas seguidas.")
    else:
        lineas.append("- Casos para varias preguntas: NO. Ningún enunciado compartido; cada pregunta lleva su contexto.")
    lineas.append(f"- Exigencia: {exigencia}. Unas {tramos['bajo']} de recordar o comprender, {tramos['medio']} de aplicar y {tramos['alto']} de analizar, evaluar o crear.")
    dificultad = DIFICULTADES.get(enc["dificultad"], f"<<<{_delimitado(enc['dificultad'])}>>>")
    lineas.append(f"- Dificultad: {dificultad}.")
    if enc["extras"]:
        lineas.append("- Incluir: " + "; ".join(EXTRAS[e] for e in enc["extras"]) + ".")
    if "casos_reales" in enc["extras"]:
        contexto = enc.get("contexto_casos")
        lineas.append(f"- Contexto de los casos: <<<{_delimitado(contexto)}>>>." if contexto
                      else "- Contexto de los casos: el de la asignatura y el tema (si no hay, el del material).")
    if "retroalimentacion" in enc["extras"]:
        lineas.append("- Retroalimentación: en cada pregunta (salvo desarrollo), dos o tres frases para el estudiante: por qué la respuesta es la correcta y qué confusión revela el error más probable.")
    else:
        lineas.append("- Retroalimentación: no; deja retroalimentacion vacía.")
    if enc["objetivos"]:
        lineas.append(f"- Objetivos o competencias que debe medir (cada pregunta apunta a uno): <<<{_delimitado(enc['objetivos'])}>>>")
    if enc["indicaciones"]:
        lineas.append(f"- Otras indicaciones: <<<{_delimitado(enc['indicaciones'])}>>>")
    return "\n".join(lineas)


def _materiales_de(enc: Dict[str, Any]) -> List[Material]:
    mats = [obtener_material(i) for i in enc["materiales"]] if enc["origen"] == "material" else []
    if enc["origen"] == "texto":
        mats = [Material(nombre="texto pegado", texto=enc["texto"])]
    palabras = sum(m.palabras for m in mats)
    if palabras > MAX_PALABRAS:
        raise HTTPException(status_code=413, detail=(
            f"Entre todos, tu material tiene unas {palabras:,} palabras y el máximo es {MAX_PALABRAS:,}: ".replace(",", " ")
            + "deja solo los capítulos que entran en la evaluación."))
    return mats


def partes_material(mats: List[Material]) -> List[ParteIA]:
    if not mats:
        return [parte_texto("MATERIAL: (el docente no adjuntó material; usa el tema del encargo)")]
    partes: List[ParteIA] = []
    for m in mats:
        cuerpo = _delimitado(m.texto) if m.texto.strip() else "(PDF escaneado: el material va en las imágenes de sus páginas, a continuación)"
        partes.append(parte_texto(f"<<<MATERIAL «{_delimitado(m.nombre)}»\n{cuerpo}\nMATERIAL>>>"))
        partes.extend(m.imagenes)
    return partes


def _llamar(instruccion: str, partes: List[ParteIA], esquema: dict, temperatura: float,
            on_texto=None, on_retry=None) -> dict:
    solicitud = SolicitudIA(instruccion=instruccion, partes=partes, temperatura=temperatura,
                            esquema=esquema, max_tokens=GEMINI_MAX_OUTPUT_TOKENS)

    def leer(resultado) -> dict:
        comprobar_finalizacion(resultado)
        datos = json.loads(resultado.text)
        if not isinstance(datos, dict):
            raise ValueError("respuesta sin objeto JSON")
        return datos

    largo = sum(len(p.texto or "") for p in partes)
    return ia_reintentos.generar_con_reintentos(solicitud, largo, leer, GEMINI_REQUEST_TIMEOUT_SECONDS_JSON,
                                                on_texto, on_retry)


def _comprobar_clave() -> None:
    try:
        ia_proveedor.proveedor_actual().comprobar_listo()
    except ia_proveedor.IASinClaveError as exc:
        raise HTTPException(status_code=503, detail=exc.mensaje)
    except ia_proveedor.ErrorConfiguracionIA as exc:
        raise HTTPException(status_code=503, detail=str(exc))


def comprobar_pedido(cuerpo: Dict[str, Any]) -> None:
    """Valida el encargo, que los archivos sigan en memoria y que haya clave (antes de abrir la respuesta con avance)."""
    enc = normalizar_encargo((cuerpo or {}).get("encargo"))
    _materiales_de(enc)
    _comprobar_clave()


def _emitir(progress: ProgressFn, **evento: Any) -> None:
    if progress is None:
        return
    try:
        progress(evento)
    except Exception:  # noqa: BLE001 — un aviso de avance nunca rompe el trabajo
        logger.debug("No se pudo emitir un evento de avance", exc_info=True)


def _al_reintentar(progress: ProgressFn):
    return None if progress is None else (lambda m: _emitir(progress, type="stage", key="retry", message=m))


# ══════════════════════════════════════════════════════════════════════════
# 4. El resumen (1.ª llamada)
# ══════════════════════════════════════════════════════════════════════════

def _limpiar_filas(filas: Any, temas: List[str]) -> List[Dict[str, Any]]:
    limpias: List[Dict[str, Any]] = []
    for f in filas if isinstance(filas, list) else []:
        if not isinstance(f, dict):
            continue
        n = _entero(f.get("cantidad"))
        if f.get("tipo") not in TIPOS or f.get("nivel") not in NIVELES or not n or n < 1:
            continue
        tema = _texto(f.get("tema"), 80) or (temas[0] if temas else "General")
        limpias.append({"tema": tema, "tipo": f["tipo"], "nivel": f["nivel"], "cantidad": n})
    return limpias


def _ajustar_total(filas: List[Dict[str, Any]], total: int, reparto: Dict[str, int]) -> List[Dict[str, Any]]:
    """Que la suma sea exactamente el total pedido: sobra → se quita de las filas más grandes; falta → se suma
    a la fila más grande del tipo al que más le falta respecto del reparto."""
    filas = [dict(f) for f in filas]
    while filas and sum(f["cantidad"] for f in filas) > total:
        mayor = max(filas, key=lambda f: f["cantidad"])
        mayor["cantidad"] -= 1
        filas = [f for f in filas if f["cantidad"] > 0]
    while sum(f["cantidad"] for f in filas) < total:
        hechos: Dict[str, int] = {}
        for f in filas:
            hechos[f["tipo"]] = hechos.get(f["tipo"], 0) + f["cantidad"]
        tipo = max(reparto or {"multichoice": 1}, key=lambda t: (reparto.get(t, 0) - hechos.get(t, 0), -TIPOS.index(t)))
        del_tipo = [f for f in filas if f["tipo"] == tipo]
        if del_tipo:
            max(del_tipo, key=lambda f: f["cantidad"])["cantidad"] += 1
        else:
            filas.append({"tema": filas[0]["tema"] if filas else "General", "tipo": tipo, "nivel": "comprender", "cantidad": 1})
    return filas


_FORMA_CON_NUMERO = re.compile(r"\b(parej|espacio|opcion|concept|distract|huec|definicion)")
_REPARTO_PEDIDO = re.compile(r"nivel(es)? cognitiv|proporci|segun lo (solicitad|pedid)|como se (solicit|pidi)|solicitad[oa]s?$")


def repite_el_encargo(nota: str) -> bool:
    """Una nota del resumen que solo repite lo que el docente ya eligió (la forma de cada pregunta con sus números, o
    que se respetó el reparto pedido). Medido con Gemini real: aunque el prompt lo prohíbe, a veces las escribe, y el
    docente las ve como ruido («El emparejamiento requiere 4 conceptos y 6 opciones»)."""
    n = _norm(nota)
    return bool((re.search(r"\d", n) and _FORMA_CON_NUMERO.search(n)) or _REPARTO_PEDIDO.search(n))


def armar_resumen(datos: Dict[str, Any], enc: Dict[str, Any], reparto: Dict[str, int], aviso_material: Optional[str] = None) -> Dict[str, Any]:
    """El resumen que ve el docente, a partir de lo que propuso la IA (con la suma ya cuadrada)."""
    temas = [t for t in (_texto(x, 80) for x in (datos.get("temas") or []) if isinstance(x, str)) if t][:20]
    filas = _ajustar_total(_limpiar_filas(datos.get("filas"), temas), enc["total"], reparto)
    for f in filas:
        if f["tema"] not in temas:
            temas.append(f["tema"])
    por_tipo = {t: sum(f["cantidad"] for f in filas if f["tipo"] == t) for t in TIPOS}
    por_tipo = {t: n for t, n in por_tipo.items() if n}
    por_tramo = {"bajo": 0, "medio": 0, "alto": 0}
    for f in filas:
        por_tramo[TRAMO_DE_NIVEL[f["nivel"]]] += f["cantidad"]
    por_tema = {t: sum(f["cantidad"] for f in filas if f["tema"] == t) for t in temas}
    casos = []
    if enc["casos"]:
        for c in datos.get("casos") or []:
            if isinstance(c, dict) and _texto(c.get("descripcion"), 200):
                n = _entero(c.get("preguntas")) or 2
                casos.append({"tema": _texto(c.get("tema"), 80), "descripcion": _texto(c.get("descripcion"), 200),
                              "preguntas": max(2, min(n, 6))})
    supuestos = [s for s in (_texto(x, 240) for x in (datos.get("supuestos") or []) if isinstance(x, str))
                 if s and not repite_el_encargo(s)][:3]
    cambios = [f"{NOMBRE_TIPO[t].capitalize()}: pediste {reparto.get(t, 0)} y el resumen trae {por_tipo.get(t, 0)}."
               for t in TIPOS if reparto.get(t, 0) != por_tipo.get(t, 0)]
    previas = enc.get("previas") or {}
    minutos = minutos_estimados(por_tipo, enc.get("detalles"))
    # Con preguntas previas, la duración es de la evaluación ENTERA: cuenta lo que ya tiene.
    con_previas = {t: por_tipo.get(t, 0) + previas.get(t, 0) for t in TIPOS}
    minutos_total = minutos_estimados({t: n for t, n in con_previas.items() if n}, enc.get("detalles")) if previas else minutos
    return {
        "titulo": _texto(datos.get("titulo"), 70) or enc["evaluacion"],
        "total": enc["total"],
        "minutos": minutos,
        "minutos_total": minutos_total,
        "previas": previas,
        "duracion": enc.get("duracion"),
        "detalles": enc.get("detalles"),
        "por_tipo": por_tipo,
        "por_tramo": por_tramo,
        "temas": [{"nombre": t, "preguntas": por_tema.get(t, 0)} for t in temas if por_tema.get(t, 0)],
        "casos": casos,
        "supuestos": supuestos,
        "cambios_de_tipo": cambios,
        # Sin el aviso de duración: la pantalla lo calcula en vivo con los − y + (aquí quedaría viejo y repetido).
        "advertencia": " ".join(x for x in (aviso_material, _texto(datos.get("advertencia"), 300)) if x),
        "sin_material": enc["origen"] == "tema",
        "filas": filas,
    }


def proponer_resumen(cuerpo: Dict[str, Any], progress: ProgressFn = None,
                     ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """1.ª llamada: qué va a tener la evaluación. `cuerpo` = {"encargo": {...}}."""
    enc = normalizar_encargo((cuerpo or {}).get("encargo"))
    mats = _materiales_de(enc)
    _comprobar_clave()
    reparto = reparto_por_tipo(enc)
    if ia_cache is not None and "resumen" in ia_cache:
        datos = copy.deepcopy(ia_cache["resumen"])
    else:
        _emitir(progress, type="stage", key="ai", message="Estoy leyendo tu material…" if mats
                else "Estoy preparando la evaluación…")
        bloques = [texto_encargo(enc, reparto), texto_existentes(enc["existentes"])]
        partes = [parte_texto("\n\n".join(b for b in bloques if b))] + partes_material(mats)
        datos = _llamar(PROMPT_RESUMEN_EVALUACION, partes, RESUMEN_SCHEMA, 0.2, on_retry=_al_reintentar(progress))
        if ia_cache is not None:
            ia_cache["resumen"] = copy.deepcopy(datos)
    return armar_resumen(datos, enc, reparto, material_corto(mats, enc["total"]))


# ══════════════════════════════════════════════════════════════════════════
# 5. Crear la evaluación (2.ª y 3.ª llamadas) y las comprobaciones del código
# ══════════════════════════════════════════════════════════════════════════

def _plan_aprobado(resumen: Any, enc: Dict[str, Any], reparto: Dict[str, int]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(filas, casos) del resumen que aprobó el docente; si no llega, el reparto por tipo."""
    resumen = resumen if isinstance(resumen, dict) else {}
    filas = _limpiar_filas(resumen.get("filas"), [])
    if not filas:
        filas = [{"tema": enc["tema"] or "General", "tipo": t, "nivel": "aplicar", "cantidad": n} for t, n in reparto.items()]
    if sum(f["cantidad"] for f in filas) > MAX_PREGUNTAS:
        raise ErrorEncargo([f"El resumen pide más de {MAX_PREGUNTAS} preguntas."])
    casos = [c for c in (resumen.get("casos") or []) if isinstance(c, dict)][:10] if enc["casos"] else []
    return filas, casos


def texto_plan(filas: List[Dict[str, Any]], casos: List[Dict[str, Any]]) -> str:
    lineas = [f"PLAN APROBADO ({sum(f['cantidad'] for f in filas)} preguntas)"]
    lineas += [f"- {f['cantidad']} de {NOMBRE_TIPO[f['tipo']]} ({f['tipo']}), nivel {f['nivel']}, tema <<<{_delimitado(f['tema'])}>>>"
               for f in filas]
    for c in casos:
        lineas.append(f"- Caso (enunciado compartido) del tema <<<{_delimitado(_texto(c.get('tema'), 80))}>>>: "
                      f"<<<{_delimitado(_texto(c.get('descripcion'), 200))}>>>, con {_entero(c.get('preguntas')) or 2} preguntas seguidas.")
    return "\n".join(lineas)


def texto_existentes(existentes: List[str]) -> str:
    if not existentes:
        return ""
    return "PREGUNTAS QUE YA TIENE LA EVALUACIÓN (no las repitas):\n" + "\n".join(
        f"- <<<{_delimitado(e)}>>>" for e in existentes)


def _norm(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", texto).split())


class Fuentes:
    """¿Una cita está en el material? Vale si aparece igual (sin tildes, mayúsculas ni signos), si coinciden el 80 %
    de sus tríos de palabras seguidas (la IA cambia una palabra o une dos frases) o si sus palabras con contenido
    están CERCA unas de otras en el material: en un PDF a dos columnas o de diapositivas, el texto extraído intercala
    las columnas y una cita fiel no aparece seguida (medido con Gemini real: 7 de 19 citas correctas fallaban).
    Un dato inventado no pasa: sus nombres, cifras o términos no están, o no están juntos."""

    def __init__(self, mats: List[Material]):
        texto = " ".join(re.sub(r"\[Página \d+\]", " ", m.texto) for m in mats)
        texto = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", texto)       # palabras partidas con guion al final de línea
        self.norm = _norm(texto)
        palabras = self.norm.split()
        self.trios = {tuple(palabras[i:i + 3]) for i in range(len(palabras) - 2)}
        self.posiciones: Dict[str, List[int]] = {}
        for i, w in enumerate(palabras):
            self.posiciones.setdefault(w, []).append(i)

    @staticmethod
    def _con_contenido(palabras: List[str]) -> List[str]:
        return sorted({w for w in palabras if len(w) >= 4 or w.isdigit()})

    def _cerca(self, palabras: List[str]) -> bool:
        clave = self._con_contenido(palabras)
        if len(clave) < 3:
            return False
        presentes = [w for w in clave if w in self.posiciones]
        if len(presentes) < 0.9 * len(clave):
            return False
        ventana = max(60, 4 * len(palabras))
        ancla = min(presentes, key=lambda w: len(self.posiciones[w]))
        for centro in self.posiciones[ancla]:
            lo, hi = centro - ventana, centro + ventana
            dentro = 0
            for w in presentes:
                pos = self.posiciones[w]
                k = bisect.bisect_left(pos, lo)
                if k < len(pos) and pos[k] <= hi:
                    dentro += 1
            if dentro >= 0.9 * len(clave):
                return True
        return False

    def contiene(self, cita: str) -> bool:
        if self._contiene(cita):
            return True
        # La IA a veces agrega una aclaración suya entre paréntesis o corchetes («… (Experimental Puro)»).
        sin = re.sub(r"\s*[(\[][^)\]]{0,80}[)\]]", " ", cita or "")
        return sin != cita and self._contiene(sin)

    def _contiene(self, cita: str) -> bool:
        c = _norm(cita)
        if not c:
            return False
        if c in self.norm:
            return True
        palabras = c.split()
        if len(palabras) < 4:
            return False
        trios = [tuple(palabras[i:i + 3]) for i in range(len(palabras) - 2)]
        return sum(t in self.trios for t in trios) / len(trios) >= 0.8 or self._cerca(palabras)


def _semilla(texto: str) -> int:
    return int(hashlib.sha256((texto or "").encode("utf-8")).hexdigest()[:12], 16)


def describe_el_caso(cita: str, contexto: str) -> bool:
    """¿La «cita» de una pregunta de caso es en realidad el propio caso? Gemini cita así aunque se le pida el
    concepto del material (medido: 7 de 9 citas «no encontradas» eran esto). El caso lo inventa a propósito para
    aplicar el concepto: no es un dato que falte en el material, y su respuesta la vigila la comprobación."""
    if not contexto:
        return False
    palabras = Fuentes._con_contenido(_norm(cita).split())
    caso = set(_norm(contexto).split())
    return len(palabras) >= 3 and sum(w in caso for w in palabras) >= 0.6 * len(palabras)


def _mezclable(q: Dict[str, Any]) -> bool:
    return not any(OPCION_POSICIONAL.search(str(o.get("texto", ""))) for o in q.get("opciones") or [])


def _mezclar(q: Dict[str, Any], posicion: Optional[int] = None) -> None:
    """Mezcla en código el orden de las opciones (la IA tiende a poner la correcta siempre en la misma letra y
    las parejas en orden), con una semilla fija por pregunta: el mismo resultado de la IA da siempre lo mismo.
    `posicion`: dónde va la correcta de una selección múltiple de respuesta única (ver preparar_payload)."""
    azar = random.Random(_semilla(q.get("enunciado")))
    tipo = q.get("tipo")
    if tipo == "multichoice":
        opciones = q.get("opciones") or []
        if _mezclable(q):
            azar.shuffle(opciones)
            correctas = [o for o in opciones if o.get("correcta")]
            if posicion is not None and len(correctas) == 1:
                opciones.remove(correctas[0])
                opciones.insert(min(posicion, len(opciones)), correctas[0])
    elif tipo == "matching":
        derecha = list(q.get("items_derecha") or [])
        orden = list(range(len(derecha)))
        azar.shuffle(orden)
        nueva_pos = {viejo: nuevo for nuevo, viejo in enumerate(orden)}
        q["items_derecha"] = [derecha[i] for i in orden]
        for p in q.get("parejas") or []:
            d = p.get("derecha")
            if isinstance(d, int) and 1 <= d <= len(derecha):
                p["derecha"] = nueva_pos[d - 1] + 1
    elif tipo == "cloze":
        for h in q.get("huecos") or []:
            azar.shuffle(h.get("opciones") or [])


def preparar_payload(datos: Dict[str, Any]) -> Dict[str, Any]:
    """La respuesta de la IA, con los campos de la conversión que el adaptador espera y las opciones mezcladas."""
    preguntas = []
    ordenadas = sorted((q for q in (datos.get("preguntas") or []) if isinstance(q, dict)), key=lambda q: _entero(q.get("orden")) or 0)
    # La correcta de las de respuesta única se reparte entre las letras: cada vuelta de A, B, C, D (en un orden al
    # azar, distinto en cada vuelta) usa todas antes de repetir. Medido con Gemini real: al azar puro, 5 de 9 en la A.
    azar = random.Random(_semilla("|".join(str(q.get("enunciado")) for q in ordenadas)))
    vueltas: Dict[int, List[int]] = {}

    def siguiente(n: int) -> int:
        if not vueltas.get(n):
            vueltas[n] = list(range(n))
            azar.shuffle(vueltas[n])
        return vueltas[n].pop()

    for i, q in enumerate(ordenadas, start=1):
        q = copy.deepcopy(q)
        q["orden"] = i
        for o in q.get("opciones") or []:
            o.setdefault("letra_original", "")
        for h in q.get("huecos") or []:
            for o in h.get("opciones") or []:
                o.setdefault("letra_original", "")
        q.update({"clave_texto": "", "respuesta_marcada": True, "origen_tabla": False,
                  "comparte_imagen_anterior": False, "pagina": 0, "confianza": "alta"})
        unica = q.get("tipo") == "multichoice" and _mezclable(q) and sum(1 for o in q.get("opciones") or [] if o.get("correcta")) == 1
        _mezclar(q, siguiente(len(q["opciones"])) if unica and q.get("opciones") else None)
        preguntas.append(q)
    return {"es_examen": True, "preguntas": preguntas}


def recortar_al_plan(payload: Dict[str, Any], filas: List[Dict[str, Any]]) -> int:
    """Si la IA escribió más preguntas de un tipo que las del plan aprobado, quita las de más empezando por el
    final (las primeras suelen ser las que siguen el plan). Si la quitada abría un caso compartido, el caso pasa a
    la siguiente pregunta del grupo. Devuelve cuántas se quitaron."""
    pedidas: Dict[str, int] = {}
    for f in filas:
        pedidas[f["tipo"]] = pedidas.get(f["tipo"], 0) + f["cantidad"]
    preguntas = payload["preguntas"]
    hechas: Dict[str, int] = {}
    for q in preguntas:
        hechas[q.get("tipo")] = hechas.get(q.get("tipo"), 0) + 1
    quitadas = 0
    for i in range(len(preguntas) - 1, -1, -1):
        q = preguntas[i]
        tipo = q.get("tipo")
        if hechas.get(tipo, 0) <= pedidas.get(tipo, 0):
            continue
        siguiente = preguntas[i + 1] if i + 1 < len(preguntas) else None
        if (q.get("enunciado_compartido") or "").strip() and siguiente and siguiente.get("sigue_enunciado_compartido"):
            siguiente["enunciado_compartido"] = q["enunciado_compartido"]
            siguiente["sigue_enunciado_compartido"] = False
        del preguntas[i]
        hechas[tipo] -= 1
        quitadas += 1
    for n, q in enumerate(preguntas, start=1):
        q["orden"] = n
    return quitadas


def filas_que_faltan(preguntas: List[Dict[str, Any]], filas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Las filas del plan que la IA no cumplió (por tipo), con el tema y el nivel de su primera fila."""
    hechas: Dict[str, int] = {}
    for q in preguntas:
        hechas[q.get("tipo")] = hechas.get(q.get("tipo"), 0) + 1
    faltan, vistos = [], set()
    for f in filas:
        t = f["tipo"]
        if t in vistos:
            continue
        vistos.add(t)
        pedidas = sum(x["cantidad"] for x in filas if x["tipo"] == t)
        if pedidas > hechas.get(t, 0):
            faltan.append({**f, "cantidad": pedidas - hechas.get(t, 0)})
    return faltan


def sumar_faltantes(payload: Dict[str, Any], extra: Dict[str, Any]) -> int:
    """Pone las preguntas del segundo intento antes del primer desarrollo suelto (el desarrollo va al final) y
    renumera. Devuelve cuántas se sumaron."""
    nuevas = extra.get("preguntas") or []
    preguntas = payload["preguntas"]
    lugar = next((i for i, q in enumerate(preguntas) if q.get("tipo") == "essay" and not (q.get("enunciado_compartido") or "").strip()
                  and not q.get("sigue_enunciado_compartido")), len(preguntas))
    no_ensayo = [q for q in nuevas if q.get("tipo") != "essay"]
    ensayos = [q for q in nuevas if q.get("tipo") == "essay"]
    payload["preguntas"] = preguntas[:lugar] + no_ensayo + preguntas[lugar:] + ensayos
    for n, q in enumerate(payload["preguntas"], start=1):
        q["orden"] = n
    return len(nuevas)


def delata_la_larga(q: Dict[str, Any]) -> bool:
    """¿En esta selección múltiple de respuesta única la correcta es tanto más larga que se adivina? (un 25 % y al
    menos 12 letras más que la incorrecta más larga). Medido con Gemini real: pasaba en 5 de 9."""
    if q.get("tipo") != "multichoice" or not _mezclable(q):
        return False
    opciones = [o for o in q.get("opciones") or [] if str(o.get("texto", "")).strip()]
    correctas = [o for o in opciones if o.get("correcta")]
    incorrectas = [len(str(o["texto"]).strip()) for o in opciones if not o.get("correcta")]
    if len(correctas) != 1 or not incorrectas:
        return False
    larga = len(str(correctas[0]["texto"]).strip())
    return larga >= 1.25 * max(incorrectas) and larga - max(incorrectas) >= 12


def texto_para_equilibrar(preguntas: List[Dict[str, Any]]) -> str:
    bloques = []
    for q in preguntas:
        correcta = next(o["texto"] for o in q["opciones"] if o.get("correcta"))
        bloques.append(f"PREGUNTA {q['orden']}\nEnunciado: {q.get('enunciado') or ''}\nCorrecta: {correcta}\nIncorrectas:\n"
                       + "\n".join(f"- {o['texto']}" for o in q["opciones"] if not o.get("correcta")))
    return "\n\n".join(bloques)


def aplicar_equilibrio(payload: Dict[str, Any], datos: Dict[str, Any]) -> int:
    """Pone las incorrectas nuevas en su lugar (la correcta no se mueve). Solo si llegan todas, no están vacías, no
    se repiten y ninguna es la correcta. Devuelve cuántas preguntas cambiaron."""
    por_orden = {}
    for r in datos.get("preguntas") or []:
        if isinstance(r, dict) and _entero(r.get("orden")) is not None and isinstance(r.get("incorrectas"), list):
            # Sin la letra que a veces escribe delante («B) …», «c. …»): la letra la pone la evaluación.
            por_orden[_entero(r["orden"])] = [re.sub(r"^\(?[A-Ha-h][).:]\s+", "", _texto(x, 600)) for x in r["incorrectas"] if isinstance(x, str)]
    cambiadas = 0
    for q in payload["preguntas"]:
        nuevas = por_orden.get(q.get("orden"))
        if not nuevas or not delata_la_larga(q):
            continue
        incorrectas = [o for o in q["opciones"] if not o.get("correcta")]
        correcta = _norm(next(o["texto"] for o in q["opciones"] if o.get("correcta")))
        normas = [_norm(x) for x in nuevas]
        if (len(nuevas) != len(incorrectas) or not all(normas) or len(set(normas)) != len(normas)
                or correcta in normas or any(OPCION_POSICIONAL.search(x) for x in nuevas)):
            continue
        for o, texto in zip(incorrectas, nuevas):
            o["texto"] = texto
        cambiadas += 1
    return cambiadas


def sanear_preguntas(datos: Dict[str, Any]) -> None:
    """Deja solo lo que tiene la forma del esquema: preguntas, opciones, espacios y parejas que son objetos, y textos
    que son textos. El esquema lo pide, pero si la IA devuelve otra cosa el resto del proceso no debe romperse."""
    preguntas = datos.get("preguntas") if isinstance(datos.get("preguntas"), list) else []
    datos["preguntas"] = [q for q in preguntas if isinstance(q, dict)]
    for q in datos["preguntas"]:
        for campo in ("opciones", "parejas", "huecos"):
            valor = q.get(campo)
            q[campo] = [x for x in valor if isinstance(x, dict)] if isinstance(valor, list) else []
        for h in q["huecos"]:
            valor = h.get("opciones")
            h["opciones"] = [x for x in valor if isinstance(x, dict)] if isinstance(valor, list) else []
        for campo in ("items_izquierda", "items_derecha"):
            valor = q.get(campo)
            q[campo] = [str(x) for x in valor if isinstance(x, (str, int, float))] if isinstance(valor, list) else []


def ajustar_forma(datos: Dict[str, Any], detalles: Dict[str, int]) -> int:
    """Lo que sobra de la forma pedida se quita sin perder nada que importe: opciones incorrectas de más en una
    selección múltiple de respuesta única, y parejas de más en un emparejamiento (con su definición, dejando una
    opción de más a la derecha). Lo que falta no se inventa: queda como aviso (`avisos_de_forma`). Devuelve cuántas
    preguntas se ajustaron."""
    detalles = {**DETALLES_PREDETERMINADOS, **(detalles or {})}
    n_ajustadas = 0
    for q in datos.get("preguntas") or []:
        if not isinstance(q, dict):
            continue
        if q.get("tipo") == "multichoice":
            opciones = q.get("opciones") or []
            if sum(1 for o in opciones if o.get("correcta")) == 1 and len(opciones) > detalles["mc_opciones"]:
                incorrectas = [o for o in opciones if not o.get("correcta")]
                for o in incorrectas[detalles["mc_opciones"] - 1:]:
                    opciones.remove(o)
                n_ajustadas += 1
        elif q.get("tipo") == "matching":
            izq, der = list(q.get("items_izquierda") or []), list(q.get("items_derecha") or [])
            pares = [p for p in q.get("parejas") or [] if isinstance(p, dict)]
            m, extra = detalles["matching_parejas"], detalles["matching_distractores"]
            # Opciones de más: las de la derecha que no son pareja de nadie (las de una pareja quitada no cuentan).
            libres = [i for i in range(1, len(der) + 1) if not any(p.get("derecha") == i for p in pares)]
            if len(izq) <= m and len(libres) <= extra:
                continue
            quedan = [p for p in pares if isinstance(p.get("izquierda"), int) and 1 <= p["izquierda"] <= m]
            usadas = {p.get("derecha") for p in quedan}
            conservar = sorted(i for i in usadas if isinstance(i, int) and 1 <= i <= len(der)) + libres[:extra]
            conservar.sort()
            nuevo = {viejo: k + 1 for k, viejo in enumerate(conservar)}
            q["items_izquierda"] = izq[:m]
            q["items_derecha"] = [der[i - 1] for i in conservar]
            q["parejas"] = [{"izquierda": p["izquierda"], "derecha": nuevo[p["derecha"]]} for p in quedan if p.get("derecha") in nuevo]
            n_ajustadas += 1
    return n_ajustadas


def avisos_de_forma(q: Dict[str, Any], detalles: Dict[str, int]) -> List[str]:
    """La forma que no cuadra con lo pedido y no se pudo arreglar en código."""
    detalles = {**DETALLES_PREDETERMINADOS, **(detalles or {})}
    tipo = q.get("tipo")
    if tipo == "cloze":
        n, m = len(q.get("huecos") or []), detalles["cloze_espacios"]
        if n != m:
            return [f"Tiene {n} {'espacio' if n == 1 else 'espacios'} y pediste {m}"]
    elif tipo == "matching":
        n, m = len(q.get("items_izquierda") or []), detalles["matching_parejas"]
        avisos = [f"Tiene {n} {'pareja' if n == 1 else 'parejas'} y pediste {m}"] if n != m else []
        de_mas, pedidas = max(0, len(q.get("items_derecha") or []) - n), detalles["matching_distractores"]
        if de_mas < pedidas:
            avisos.append(f"Tiene {de_mas} {'opción' if de_mas == 1 else 'opciones'} de más y pediste {pedidas}")
        return avisos
    elif tipo == "multichoice":
        n, m = len(q.get("opciones") or []), detalles["mc_opciones"]
        if n < m:
            return [f"Tiene {n} {'opción' if n == 1 else 'opciones'} y pediste {m}"]
    return []


def _rubrica(q: Dict[str, Any]) -> str:
    lineas = []
    for c in q.get("rubrica") or []:
        if isinstance(c, dict) and _texto(c.get("criterio"), 200):
            lineas.append(f"{_texto(c.get('criterio'), 200)}: {_texto(c.get('descripcion'), 600)}".rstrip(": "))
    return "\n".join(lineas)


def texto_para_comprobar(q: Dict[str, Any]) -> str:
    """Una pregunta SIN su clave, como la ve el estudiante."""
    data = q.get("data") or {}
    lineas = [f"PREGUNTA {q['num']} ({NOMBRE_TIPO.get(q['type'], q['type'])})"]
    if data.get("contexto"):
        lineas.append("Caso: " + str(data["contexto"]))
    lineas.append("Enunciado: " + str(data.get("stem") or ""))
    if q["type"] == "multichoice":
        for letra, texto in (data.get("options") or {}).items():
            lineas.append(f"  {letra}) {texto}")
    return "\n".join(lineas)


_COMPROBABLES = ("multichoice", "truefalse", "shortanswer", "numerical")


def _numero(texto: str) -> Optional[float]:
    t = (texto or "").strip().replace("−", "-").replace(" ", "")
    if re.fullmatch(r"-?\d+,\d+", t):
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def coincide(tipo: str, clave: str, otra: str, opciones: Optional[Dict[str, str]] = None) -> bool:
    """¿La respuesta de la comprobación es la misma que la clave?"""
    if tipo == "multichoice":
        letras = {k.upper(): v for k, v in (opciones or {}).items()}

        def una(p: str) -> str:
            # «C», «C)», «C. Tres» o «C) Tres»: la letra se cambia por su opción (la IA la escribe aunque se le
            # pida el texto). Un texto que empieza con una letra suelta de verdad («A veces…») no se toca.
            m = re.fullmatch(r"\(?([A-Za-z])[).:\-]?\s*(.*)", p.strip(), re.S)
            if m and m.group(1).upper() in letras and (not m.group(2) or _norm(m.group(2)) == _norm(letras[m.group(1).upper()])
                                                       or re.match(r"\(?[A-Za-z][).:\-]", p.strip())):
                return _norm(letras[m.group(1).upper()])
            return _norm(p)

        def conjunto(texto: str) -> set:
            return {una(p) for p in (texto or "").split("|") if p.strip()}
        return conjunto(clave) == conjunto(otra)
    if tipo == "truefalse":
        return _norm(clave)[:1] == _norm(otra)[:1] and bool(_norm(otra))
    if tipo == "numerical":
        a, b = _numero(clave), _numero(otra)
        return a is not None and b is not None and abs(a - b) <= 1e-3 * max(1.0, abs(a))
    a, b = _norm(clave), _norm(otra)
    return bool(a) and bool(b) and (a == b or a in b or b in a)


def comprobar_respuestas(preguntas: List[Dict[str, Any]], clave: Dict[int, Dict[str, Any]], datos: Dict[str, Any]) -> int:
    """Pone las frases de «Revisar» según la 3.ª llamada. Devuelve cuántas preguntas quedaron señaladas."""
    por_orden = {}
    for r in datos.get("respuestas") or []:
        if isinstance(r, dict) and _entero(r.get("orden")) is not None:
            por_orden[_entero(r["orden"])] = r
    n = 0
    for q in preguntas:
        if q["type"] not in _COMPROBABLES:
            continue
        r = por_orden.get(q["num"])
        if r is None:
            continue
        avisos = q["data"].setdefault("avisos_ia", [])
        respuesta = str((clave.get(q["num"]) or {}).get("answer") or "")
        if r.get("ambigua") is True:
            avisos.append(AVISO_AMBIGUA)
        elif respuesta and respuesta != SIN_RESPUESTA and not coincide(q["type"], respuesta, str(r.get("respuesta") or ""),
                                                                      q["data"].get("options") or {}):
            avisos.append(AVISO_OTRA_RESPUESTA)
        else:
            continue
        n += 1
    return n


def _faltantes(preguntas: List[Dict[str, Any]], filas: List[Dict[str, Any]]) -> Optional[str]:
    pedidas: Dict[str, int] = {}
    for f in filas:
        pedidas[f["tipo"]] = pedidas.get(f["tipo"], 0) + f["cantidad"]
    hechas: Dict[str, int] = {}
    for q in preguntas:
        hechas[q["type"]] = hechas.get(q["type"], 0) + 1
    faltan = [f"{pedidas[t] - hechas.get(t, 0)} de {NOMBRE_TIPO[t]}" for t in TIPOS if pedidas.get(t, 0) > hechas.get(t, 0)]
    total_pedido, total_hecho = sum(pedidas.values()), len(preguntas)
    if not faltan and total_hecho >= total_pedido:
        return None
    texto = f"Pediste {total_pedido} preguntas y se crearon {total_hecho}"
    return texto + (f": faltan {', '.join(faltan)}." if faltan else ".")


def crear_evaluacion(cuerpo: Dict[str, Any], progress: ProgressFn = None,
                     ia_cache: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """2.ª y 3.ª llamadas. `cuerpo` = {"encargo": {...}, "resumen": <el resumen aprobado>}.
    Devuelve lo mismo que una conversión (/api/parse), más `catedra_ia` con los avisos generales."""
    cuerpo = cuerpo or {}
    enc = normalizar_encargo(cuerpo.get("encargo"))
    mats = _materiales_de(enc)
    _comprobar_clave()
    reparto = reparto_por_tipo(enc)
    filas, casos = _plan_aprobado(cuerpo.get("resumen"), enc, reparto)
    total = sum(f["cantidad"] for f in filas)
    material = partes_material(mats)
    cache = ia_cache if ia_cache is not None else {}

    if "crear" in cache:
        datos = copy.deepcopy(cache["crear"])
    else:
        _emitir(progress, type="stage", key="ai", expected=total, message="Estoy escribiendo las preguntas…")
        contar = contador_de_progreso(r'"orden"\s*:', None if progress is None else
                                      (lambda n: _emitir(progress, type="progress", done=n, expected=total)))
        # El docente pudo cambiar las cantidades en el resumen: el encargo dice lo que aprobó.
        del_plan = {t: sum(f["cantidad"] for f in filas if f["tipo"] == t) for t in TIPOS}
        del_plan = {t: n for t, n in del_plan.items() if n}
        bloques = [texto_encargo({**enc, "total": total}, del_plan), texto_plan(filas, casos), texto_existentes(enc["existentes"])]
        partes = [parte_texto("\n\n".join(b for b in bloques if b))] + material
        datos = _llamar(PROMPT_CREAR_EVALUACION, partes, CREAR_SCHEMA, 0.6, on_texto=contar,
                        on_retry=_al_reintentar(progress))
        cache["crear"] = copy.deepcopy(datos)
    comprobar_cancelacion()

    sanear_preguntas(datos)
    ajustar_forma(datos, enc["detalles"])
    payload = preparar_payload(datos)
    quitadas = recortar_al_plan(payload, filas)
    if quitadas:
        logger.info("Cato: se quitaron %d pregunta(s) que pasaban del plan aprobado.", quitadas)

    # Un segundo intento, solo para las que faltaron (medido con Gemini real: a veces escribe de más de un tipo y
    # de menos de otro). Si falla, la evaluación llega igual y el aviso dice cuáles faltan.
    faltan = filas_que_faltan(payload["preguntas"], filas)
    if faltan:
        try:
            if "faltan" in cache:
                extra = copy.deepcopy(cache["faltan"])
            else:
                _emitir(progress, type="stage", key="ai", message="Estoy escribiendo las que faltaron…")
                n_faltan = sum(f["cantidad"] for f in faltan)
                del_tipo = {f["tipo"]: f["cantidad"] for f in faltan}
                ya = enc["existentes"] + [str(q.get("enunciado") or "")[:300] for q in payload["preguntas"]]
                bloques = [texto_encargo({**enc, "total": n_faltan, "casos": False}, del_tipo), texto_plan(faltan, []), texto_existentes(ya)]
                extra = _llamar(PROMPT_CREAR_EVALUACION, [parte_texto("\n\n".join(b for b in bloques if b))] + material,
                                CREAR_SCHEMA, 0.6, on_retry=_al_reintentar(progress))
                cache["faltan"] = copy.deepcopy(extra)
            sanear_preguntas(extra)
            ajustar_forma(extra, enc["detalles"])
            extra_payload = preparar_payload(extra)
            for q in extra_payload["preguntas"]:        # en el segundo intento no se abren casos nuevos
                q["enunciado_compartido"], q["sigue_enunciado_compartido"] = "", False
            recortar_al_plan(extra_payload, faltan)
            sumar_faltantes(payload, extra_payload)
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("Cato: no se pudo pedir las preguntas que faltaron: %s", exc)
        comprobar_cancelacion()
    if not payload["preguntas"]:
        raise HTTPException(status_code=502, detail="Cato no devolvió ninguna pregunta. Inténtalo de nuevo.")
    # Las de selección múltiple cuya correcta es la más larga (se adivina): otra llamada corta iguala el largo de las
    # incorrectas. La comprobación de después vigila que ninguna incorrecta nueva se haya vuelto correcta.
    delatoras = [q for q in payload["preguntas"] if delata_la_larga(q)]
    if delatoras:
        try:
            if "equilibrar" in cache:
                parejo = copy.deepcopy(cache["equilibrar"])
            else:
                _emitir(progress, type="stage", key="review", message="Igualando el largo de las opciones…")
                parejo = _llamar(PROMPT_EQUILIBRAR_OPCIONES, [parte_texto(texto_para_equilibrar(delatoras))], EQUILIBRAR_SCHEMA, 0.4,
                                 on_retry=_al_reintentar(progress))
                cache["equilibrar"] = copy.deepcopy(parejo)
            n = aplicar_equilibrio(payload, parejo)
            logger.info("Cato: se igualó el largo de las opciones en %d de %d pregunta(s).", n, len(delatoras))
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001 — sin esto, la evaluación llega igual
            logger.warning("Cato: no se pudo igualar el largo de las opciones: %s", exc)
        comprobar_cancelacion()

    questions, answer_key = adapt(payload)
    fuentes = Fuentes(mats) if any(m.texto.strip() for m in mats) else None
    for q, cruda in zip(questions, payload["preguntas"]):
        data = q["data"]
        data["creada_ia"] = True
        if cruda.get("nivel") in NIVELES:
            data["nivel"] = cruda["nivel"]
        avisos: List[str] = []
        if fuentes is not None and q["type"] != "essay":
            fuente = _texto(cruda.get("fuente"), 1500)
            if not fuente:
                avisos.append(AVISO_SIN_FUENTE)
            elif not fuentes.contiene(fuente) and not describe_el_caso(fuente, data.get("contexto") or ""):
                avisos.append(AVISO_FUENTE_NO)
        if q["type"] == "numerical":
            avisos.append(AVISO_CALCULO)
        avisos += avisos_de_forma(cruda, enc["detalles"])
        if q["type"] == "essay":
            rubrica = _rubrica(cruda)
            if rubrica:
                data["info_calificador"] = rubrica
        data["avisos_ia"] = avisos

    avisos_generales: List[str] = []
    if enc["origen"] == "tema":
        avisos_generales.append(AVISO_SIN_MATERIAL)
    corto = material_corto(mats, total)
    if corto:
        avisos_generales.append(corto)
    # Lo que la IA advirtió en el resumen (el material no corresponde al tema, no alcanza…) sigue a la vista en el editor.
    advertencia = _texto((cuerpo.get("resumen") or {}).get("advertencia") if isinstance(cuerpo.get("resumen"), dict) else "", 600)
    # (sin el aviso de material corto que pudo traer: ya está arriba, con el número de preguntas aprobado)
    advertencia = re.sub(r"Tu material es corto para \d+ preguntas:.*?pide menos preguntas\.", "", advertencia).strip()
    if advertencia:
        avisos_generales.append(advertencia)
    # Con lo aprobado (y lo que ya tenía la evaluación), ¿cabe en la duración? Queda dicho en el editor.
    con_previas = {t: sum(f["cantidad"] for f in filas if f["tipo"] == t) + (enc.get("previas") or {}).get(t, 0) for t in TIPOS}
    largo = no_cabe(minutos_estimados({t: n for t, n in con_previas.items() if n}, enc["detalles"]), enc.get("duracion"))
    if largo:
        avisos_generales.append(largo)
    if any(m.escaneado for m in mats):
        avisos_generales.append(AVISO_ESCANEADO)

    # 3.ª llamada: otra lectura contesta sin ver la clave. Si falla, la evaluación igual llega (con un aviso).
    comprobables = [q for q in questions if q["type"] in _COMPROBABLES]
    if comprobables:
        try:
            if "comprobar" in cache:
                revision = copy.deepcopy(cache["comprobar"])
            else:
                _emitir(progress, type="stage", key="review", message="Comprobando las respuestas…")
                lista = "PREGUNTAS PARA CONTESTAR\n\n" + "\n\n".join(texto_para_comprobar(q) for q in comprobables)
                revision = _llamar(PROMPT_COMPROBAR_EVALUACION, [parte_texto(lista)] + material, COMPROBAR_SCHEMA, 0.0,
                                   on_retry=_al_reintentar(progress))
                cache["comprobar"] = copy.deepcopy(revision)
            comprobar_respuestas(questions, answer_key, revision)
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001 — también un error de la IA (HTTPException): la evaluación llega con un aviso
            logger.warning("Cato: no se pudo comprobar las respuestas: %s", exc)
            avisos_generales.append(AVISO_SIN_COMPROBACION)

    validas, omitidas = partition_questions(questions, answer_key)
    faltan = _faltantes(validas, filas)
    nums = {q["num"] for q in validas}
    titulo = _texto((cuerpo.get("resumen") or {}).get("titulo") if isinstance(cuerpo.get("resumen"), dict) else "", 70)
    return {
        "filename": titulo or enc["evaluacion"],
        "questions": validas,
        "answer_key": {n: v for n, v in answer_key.items() if n in nums},
        "was_reformatted": True,
        "skipped_questions": omitidas,
        "completeness_notice": faltan,
        "color_marks_notice": None,
        "escaneado": False,
        "catedra_ia": {
            "avisos": avisos_generales,
            "pedidas": total,
            "creadas": len(validas),
            "para_revisar": sum(1 for q in validas if q["data"].get("avisos_ia")),
        },
    }
