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
from extractor_pptx import PptxInvalido, leer_pptx_completo
import formato_documento
from formulas_sueltas import envolver
from ia_cancelacion import ConversionCancelada, comprobar_cancelacion
from ia_prompts import (PREAMBULO_CATO, COMPROBAR_SCHEMA, CREAR_SCHEMA, EQUILIBRAR_SCHEMA, PROMPT_COMPROBAR_EVALUACION, PROMPT_CREAR_EVALUACION,
                        PROMPT_EQUILIBRAR_OPCIONES, PROMPT_RESUMEN_EVALUACION, PROMPT_SUBIR_NIVEL, PROMPT_TILDES, RESUMEN_SCHEMA, TILDES_SCHEMA)
from ia_proveedor import ParteIA, SolicitudIA, parte_imagen, parte_texto
from ia_seleccion import comprobar_finalizacion, contador_de_progreso
from material_figuras import (MAX_FIGURAS, Figura, aviso_de_imagenes, figuras_de_docx, figuras_de_pdf, figuras_de_pptx)
from modelo import SIN_RESPUESTA
from schema_adapter import _SLOT, adapt
from xml_builder import quitar_sustitutos
from validator import partition_questions

logger = logging.getLogger(__name__)

ProgressFn = Optional[Callable[[Dict[str, Any]], None]]

# ── Límites ─────────────────────────────────────────────────────────────────
MIN_PREGUNTAS, MAX_PREGUNTAS = 1, 75   # 75 desde la 3.13 (pedido del usuario; antes 60)
MAX_MATERIALES = 5                    # archivos por evaluación
MAX_PALABRAS = 150_000                # entre todos (unas 300 páginas)
MAX_EN_MEMORIA = 12                   # materiales guardados a la vez (los más viejos se olvidan)
MAX_CARACTERES_EN_MEMORIA = 8_000_000
MAX_FIGURAS_EN_MEMORIA = 120_000_000   # caracteres (base64) de las imágenes guardadas; cada una pesa unos 100–250 mil
TOKENS_POR_IMAGEN = 1100               # lo que cuenta Gemini por imagen o por página de PDF (≈1 120 a resolución normal)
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
# Lo que pide DE VERDAD cada opción de «¿Algo más?» (antes iba una palabra suelta, «Incluir: código; fórmulas», y
# Gemini decidía cuántas y cómo; en código, ni el lenguaje). Con lo que escribe el docente al marcarla (`detalles_extras`).
_EXTRA_EN_ENCARGO = {
    "casos_reales": "Casos prácticos: plantea las preguntas como situaciones reales en las que se aplica lo de la asignatura, "
                    "no como definiciones.",
    "calculos": "Cálculos: en varias preguntas (más o menos una de cada cuatro, salvo que el docente diga otra cosa) hay que "
                "calcular con los datos completos del enunciado; resultados que se obtienen a mano o con calculadora.",
    "codigo": "Código: en varias preguntas (más o menos una de cada cuatro, salvo que el docente diga otra cosa) hay un "
              "fragmento de código de 3 a 15 líneas para leerlo, predecir su resultado, completarlo o encontrar el error; "
              "va en el enunciado, línea por línea con su sangría.",
    "formulas": "Fórmulas: en varias preguntas (más o menos una de cada cuatro, salvo que el docente diga otra cosa) hay que "
                "usar, aplicar o reconocer las fórmulas del tema, escritas en LaTeX entre \\( y \\).",
}
_EXTRA_SIN_DETALLE = {
    "casos_reales": "Contexto de los casos: el de la asignatura y el tema (si no hay, el del material).",
    "codigo": "Lenguaje: el del material o el de la asignatura.",
}
_EXTRA_DETALLE = {"casos_reales": "Contexto de los casos", "calculos": "Qué cálculos", "codigo": "Lenguaje",
                  "formulas": "Qué fórmulas", "retroalimentacion": "Lo que debe decir la retroalimentación"}

# ── Frases de «Revisar» (data.avisos_ia) y avisos generales ────────────────
AVISO_FUENTE_NO = "No encontré este dato en tu material: compruébalo"
AVISO_SIN_FUENTE = "No dice de qué parte de tu material sale: comprueba el dato"
# 3.26: con imágenes leídas, una cita que no está en el TEXTO puede venir de una imagen (no se puede comprobar con código).
AVISO_FUENTE_IMAGEN = "No está en el texto de tu material: si salió de una imagen, compárala con ella"
AVISO_OTRA_RESPUESTA = "Otra lectura da otra respuesta: revisa la clave"
AVISO_AMBIGUA = "Puede tener más de una respuesta defendible: revísala"
# Selección múltiple: la comprobación revisa cada incorrecta como un estudiante que reclama la nota.
AVISO_DEFENDIBLE = "La opción «{opcion}» también se puede defender como correcta: cámbiala o acláralo en el enunciado"
AVISO_CALCULO = "Comprueba el cálculo y el resultado"
AVISO_SIN_MATERIAL = "Sin material, Cato usó su conocimiento: comprueba los datos de cada pregunta."
AVISO_ESCANEADO = "Tu material es un PDF escaneado: no se pudo comprobar cada dato contra el texto."
AVISO_IMAGENES = "Cato leyó {n} {imagenes} de tu material: comprueba lo que salió de ellas, no se puede verificar con el texto."
AVISO_SIN_COMPROBACION = "No se pudo hacer la comprobación de las respuestas: revísalas tú."
# La comprobación dice qué nivel exige DE VERDAD cada pregunta (la etiqueta de la IA que la escribió casi siempre
# repite el plan). Las flojas (distancia clara; medido con Gemini real: entre «comprender» y «aplicar» la comprobación
# duda) se intentan reescribir (`subir_nivel`). No se avisa al docente (pedido del usuario, 3-dic-2026): decide él.
_COMO_SE_CONTESTA = {"recordar": "recordando un dato", "comprender": "reconociendo una idea"}
AVISO_TEMA_SIN_PREGUNTAS = "Del tema «{tema}» no llegó ninguna pregunta: agrega una con Cato o a mano."
AVISO_TILDES = "Le faltan tildes (por ejemplo, «{palabra}»): corrígelas"
AVISO_VARIAS_CORRECTAS = ("Pediste {pedidas} de selección múltiple con varias respuestas correctas y llegaron {llegaron}: "
                          "revisa sus claves en el editor.")
PALABRAS_POR_PREGUNTA_MIN = 40       # menos que esto, el material no alcanza y la IA completa con lo que sabe
AVISO_MATERIAL_CORTO = ("Tu material es corto para {n} preguntas: Cato {verbo} que completar con su conocimiento. "
                        "Comprueba los datos de cada pregunta, o pide menos preguntas.")


def no_cabe(minutos: int, duracion: Optional[int]) -> Optional[str]:
    """El aviso si contestar la evaluación toma claramente más de lo que dura (un 10 % y 5 minutos de margen)."""
    if not duracion or minutos <= max(duracion * 1.1, duracion + 5):
        return None
    return (f"Contestarla toma unos {minutos} minutos y la evaluación dura {duracion}: "
            "quita preguntas o dale más tiempo.")


def material_corto(mats: List["Material"], total: int, creado: bool = False, con_imagenes: bool = False) -> Optional[str]:
    """El aviso si el material (con texto) tiene menos de PALABRAS_POR_PREGUNTA_MIN palabras por pregunta. Con imágenes
    leídas no se puede medir por las palabras: lo que traen las imágenes también cuenta."""
    palabras = sum(m.palabras for m in mats)
    if (not mats or con_imagenes or any(m.escaneado for m in mats) or not total
            or palabras >= PALABRAS_POR_PREGUNTA_MIN * total):
        return None
    return AVISO_MATERIAL_CORTO.format(n=total, verbo="tuvo" if creado else "tendrá")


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
    # 3.26: imágenes y diagramas de un archivo CON texto (se mandan solo si el docente lo pide) y cuántas había.
    figuras: List[Figura] = field(default_factory=list)
    figuras_total: int = 0

    @property
    def peso(self) -> int:
        return len(self.texto) + sum(f.tamano for f in self.figuras)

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
        while (len(_materiales) > MAX_EN_MEMORIA or sum(len(x.texto) for x in _materiales.values()) > MAX_CARACTERES_EN_MEMORIA
               or sum(sum(f.tamano for f in x.figuras) for x in _materiales.values()) > MAX_FIGURAS_EN_MEMORIA):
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
    """Lee un PDF, Word, PowerPoint (3.13) o TXT y lo guarda en memoria. Devuelve lo que la pantalla muestra del archivo.
    No usa la IA ni la clave."""
    nombre = (nombre or "material").strip()[:200] or "material"
    sufijo = Path(nombre).suffix.lower()
    if sufijo not in (".pdf", ".docx", ".pptx", ".txt"):
        raise HTTPException(status_code=400, detail="Adjunta un PDF, un Word (.docx), un PowerPoint (.pptx) o un TXT.")
    if not raw:
        raise HTTPException(status_code=422, detail="El archivo está vacío.")
    aviso = None
    imagenes: List[ParteIA] = []
    figuras: List[Figura] = []
    figuras_total = 0
    aviso_imagenes: Optional[str] = None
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
            else:
                figuras, figuras_total = figuras_de_pdf(raw, textos)
                aviso_imagenes = aviso_de_imagenes("pdf", figuras_total)
        elif sufijo == ".docx":
            leido = leer_docx(raw)
            texto = leido.texto_plano
            figuras, figuras_total = figuras_de_docx(leido.ubicaciones.imagenes)
            aviso_imagenes = aviso_de_imagenes("docx", figuras_total)
        elif sufijo == ".pptx":
            pptx = leer_pptx_completo(raw)
            texto = pptx.texto
            figuras, figuras_total = figuras_de_pptx(pptx.imagenes, pptx.imagenes_total)
            aviso_imagenes = aviso_de_imagenes("pptx", figuras_total, pptx.solo_imagen)
        else:
            texto = extract_text_from_txt(raw)
    except DocumentoDemasiadoGrande as exc:
        raise HTTPException(status_code=413, detail=str(exc))
    except (DocxInvalido, PptxInvalido) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo leer el material '%s': %s", nombre, exc)
        raise HTTPException(status_code=422, detail="No se pudo leer el archivo. ¿Está dañado o tiene contraseña?")
    if not texto.strip() and not imagenes and not figuras:
        raise HTTPException(status_code=422, detail="No encontré texto en el archivo.")
    m = Material(nombre=nombre, texto=texto, imagenes=imagenes, paginas=paginas, figuras=figuras, figuras_total=figuras_total)
    if m.palabras > MAX_PALABRAS:
        raise HTTPException(status_code=413, detail=(
            f"El archivo tiene unas {m.palabras:,} palabras; el máximo es {MAX_PALABRAS:,}. ".replace(",", " ")
            + "Adjunta solo los capítulos que entran en la evaluación."))
    ident = _guardar(m)
    return {"id": ident, "nombre": nombre, "palabras": m.palabras, "paginas": paginas,
            "escaneado": m.escaneado, "aviso": aviso,
            # 3.26: cuántas imágenes puede leer Cato (`figuras`) de las que trae (`figuras_total`) y qué decir si no las lee.
            "figuras": len(figuras), "figuras_total": figuras_total, "aviso_imagenes": aviso_imagenes}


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
    crudo_mc = d.get("mc_correctas") if isinstance(d.get("mc_correctas"), dict) else {}
    modo_mc = crudo_mc.get("modo") if crudo_mc.get("modo") in MODOS_MC_CORRECTAS else "unica"
    cuantas_mc = _entero(crudo_mc.get("cuantas")) if modo_mc == "cuantas" else None
    if modo_mc == "cuantas" and (cuantas_mc is None or not 1 <= cuantas_mc <= MAX_PREGUNTAS):
        errores.append("Escribe cuántas de selección múltiple llevan varias respuestas correctas.")
        cuantas_mc = None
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
        "leer_imagenes": d.get("leer_imagenes") is True and origen == "material",
        "exigencia": _texto(d.get("exigencia"), 300) or "equilibrada",
        "dificultad": _texto(d.get("dificultad"), 200) or "media",
        "extras": extras, "objetivos": _texto(d.get("objetivos"), 3000),
        "duracion": duracion, "detalles": detalles, "contexto_casos": _texto(d.get("contexto_casos"), 200),
        "mc_correctas": {"modo": modo_mc, "cuantas": cuantas_mc or 0},
        # Lo que el docente escribe al marcar una opción de «¿Algo más?» (los casos van en contexto_casos).
        "detalles_extras": {k: _texto(v, 200) for k, v in (d.get("detalles_extras") if isinstance(d.get("detalles_extras"), dict) else {}).items()
                            if k in EXTRAS and k != "casos_reales" and k in extras and _texto(v, 200)},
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
# Respuestas correctas de la selección múltiple: una sola en cada una, varias en cada una, mezcladas (más o menos la
# mitad con varias) o cuántas con varias (el resto, con una). Cátedra y Moodle admiten varias correctas.
MODOS_MC_CORRECTAS = ("unica", "varias", "mixta", "cuantas")

DETALLES_PREDETERMINADOS = {"mc_opciones": 4, "matching_parejas": 5, "matching_distractores": 1, "cloze_espacios": 3}
LIMITES_DETALLE = {"mc_opciones": (3, 6, "opciones de selección múltiple"), "matching_parejas": (2, 10, "parejas de emparejamiento"),
                   "matching_distractores": (0, 5, "opciones de más del emparejamiento"),
                   "cloze_espacios": (1, 20, "espacios de completar")}


def mc_con_varias(enc: Dict[str, Any], n_mc: int) -> int:
    """De `n_mc` preguntas de selección múltiple, cuántas llevan varias correctas según lo que eligió el docente."""
    mc = enc.get("mc_correctas") or {}
    modo = mc.get("modo", "unica")
    if n_mc <= 0 or modo == "unica":
        return 0
    if modo == "varias":
        return n_mc
    if modo == "mixta":
        return n_mc // 2              # con 1 no hay mezcla; con 2, una y una; con 5, dos con varias
    return min(int(mc.get("cuantas") or 0), n_mc)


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
    if enc.get("con_imagenes"):
        lineas.append("- El material incluye IMÁGENES (esquemas, diagramas, gráficos, infografías), cada una con el nombre de su archivo y "
                      "de dónde sale. Léelas como parte del material. Las preguntas NO llevan imágenes: si una se apoya en una, escribe en "
                      "el enunciado, con palabras, lo que hace falta para contestarla (los datos, los pasos o las partes del esquema) y en "
                      "`fuente` di de qué imagen sale.")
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
    n_mc = reparto.get("multichoice", 0)
    if n_mc:
        varias = mc_con_varias(enc, n_mc)
        hasta = det["mc_opciones"] - 1
        cuantas = "2 correctas" if hasta == 2 else f"de 2 a {hasta} correctas"
        if not varias:
            lineas.append("- Respuestas correctas de la selección múltiple: UNA sola en cada pregunta.")
        elif varias == n_mc:
            lineas.append(f"- Respuestas correctas de la selección múltiple: VARIAS en cada una ({cuantas}, nunca todas; "
                          "que no siempre sean las mismas cantidades ni las mismas letras). Su enunciado termina con "
                          "«Selecciona todas las correctas.».")
        else:
            lineas.append(f"- Respuestas correctas de la selección múltiple: {varias} de las {n_mc} con VARIAS correctas "
                          f"({cuantas}, nunca todas; su enunciado termina con «Selecciona todas las correctas.») y las "
                          f"otras {n_mc - varias} con UNA sola. Repártelas entre los temas, no todas seguidas.")
    if enc.get("duracion"):
        if previas:
            libres = enc["duracion"] - minutos_estimados(previas, det)
            lineas.append(f"- Duración: la evaluación entera dura {enc['duracion']} minutos; " + (
                f"para las nuevas quedan unos {libres}: que el largo de los enunciados y casos quepa en ese tiempo." if libres > 0
                else "lo que ya tiene ocupa todo ese tiempo: que las nuevas sean breves y directas."))
        else:
            lineas.append(f"- Duración: {enc['duracion']} minutos para contestar todo: que el largo de los enunciados y casos quepa en ese tiempo.")
    if enc["casos"]:
        lineas.append("- Casos para varias preguntas: SÍ. Al menos un caso (situación, texto, datos o código) del que salgan de 2 a 4 preguntas seguidas.")
    else:
        lineas.append("- Casos para varias preguntas: NO. Ningún enunciado compartido; cada pregunta lleva su contexto.")
    lineas.append(f"- Exigencia: {exigencia}. Unas {tramos['bajo']} de recordar o comprender, {tramos['medio']} de aplicar y {tramos['alto']} de analizar, evaluar o crear.")
    dificultad = DIFICULTADES.get(enc["dificultad"], f"<<<{_delimitado(enc['dificultad'])}>>>")
    lineas.append(f"- Dificultad: {dificultad}.")
    detalles_extras = {**(enc.get("detalles_extras") or {}), "casos_reales": enc.get("contexto_casos") or ""}
    for extra in (e for e in EXTRAS if e in enc["extras"] and e in _EXTRA_EN_ENCARGO):
        lineas.append(f"- {_EXTRA_EN_ENCARGO[extra]}")
        detalle = detalles_extras.get(extra)
        if detalle:
            lineas.append(f"  {_EXTRA_DETALLE[extra]} (lo pide el docente): <<<{_delimitado(detalle)}>>>.")
        elif extra in _EXTRA_SIN_DETALLE:
            lineas.append(f"  {_EXTRA_SIN_DETALLE[extra]}")
    if "retroalimentacion" in enc["extras"]:
        lineas.append("- Retroalimentación: en cada pregunta (salvo desarrollo), dos o tres frases para el estudiante: por qué la respuesta es la correcta y qué confusión revela el error más probable.")
        if detalles_extras.get("retroalimentacion"):
            lineas.append(f"  {_EXTRA_DETALLE['retroalimentacion']} (lo pide el docente): <<<{_delimitado(detalles_extras['retroalimentacion'])}>>>.")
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
    if enc["origen"] == "material" and not enc["leer_imagenes"] and not any(m.texto.strip() or m.imagenes for m in mats):
        raise HTTPException(status_code=422, detail=(
            "Tu material no trae texto, solo imágenes. Marca «Leer también las imágenes y los diagramas» o adjunta otro archivo."))
    enc["con_imagenes"] = len(_figuras_a_usar(enc, mats))
    return mats


def _figuras_a_usar(enc: Dict[str, Any], mats: List[Material]) -> List[Tuple[Material, Figura]]:
    """Las imágenes que se mandan con el material: solo si el docente lo pidió, en el orden de los archivos y hasta MAX_FIGURAS."""
    if not enc.get("leer_imagenes"):
        return []
    usadas: List[Tuple[Material, Figura]] = []
    for m in mats:
        for f in m.figuras:
            if len(usadas) >= MAX_FIGURAS:
                return usadas
            usadas.append((m, f))
    return usadas


def partes_material(mats: List[Material], figuras: Optional[List[Tuple[Material, Figura]]] = None) -> List[ParteIA]:
    if not mats:
        return [parte_texto("MATERIAL: (el docente no adjuntó material; usa el tema del encargo)")]
    partes: List[ParteIA] = []
    for m in mats:
        if m.texto.strip():
            cuerpo = _delimitado(m.texto)
        elif m.imagenes:
            cuerpo = "(PDF escaneado: el material va en las imágenes de sus páginas, a continuación)"
        else:
            cuerpo = "(este archivo no trae texto: el material va en sus imágenes, a continuación)"
        partes.append(parte_texto(f"<<<MATERIAL «{_delimitado(m.nombre)}»\n{cuerpo}\nMATERIAL>>>"))
        partes.extend(m.imagenes)
        for dueno, f in figuras or []:
            if dueno is m:
                partes.append(parte_texto(f"[Imagen de «{_delimitado(m.nombre)}», {f.rotulo}]"))
                partes.append(f.parte)
    return partes


# Material a partir del cual conviene guardarlo en el caché del proveedor (unos tokens: caracteres / 4 y ~1 100 por
# imagen). Gemini pide al menos 4 096; por debajo de unos 8 000, crear el caché no compensa lo que ahorra.
MIN_TOKENS_CACHE = 8_000
SEGUNDOS_CACHE = 600         # crear, el segundo intento, igualar y comprobar caben de sobra; se borra al terminar


def tokens_aprox(partes: List[ParteIA]) -> int:
    return sum(len(p.texto or "") for p in partes) // 4 + TOKENS_POR_IMAGEN * sum(1 for p in partes if p.es_imagen)


class CacheDelMaterial:
    """El material de UNA creación guardado en el caché del proveedor (si es largo y el proveedor lo admite): las
    llamadas que lo usan mandan solo su tarea, más baratas y rápidas. Se crea al usarlo por primera vez y se borra
    con cerrar(). Es solo un ahorro: si no se puede crear o una llamada con él falla, todo sigue sin caché."""

    def __init__(self, material: List[ParteIA]):
        self.material = material
        self.nombre: Optional[str] = None
        self._intentado = False

    def nombre_para_usar(self) -> Optional[str]:
        if not self._intentado:
            self._intentado = True
            if tokens_aprox(self.material) >= MIN_TOKENS_CACHE:
                self.nombre = ia_proveedor.proveedor_actual().crear_cache(
                    self.material, instruccion=PREAMBULO_CATO, segundos=SEGUNDOS_CACHE)
                if self.nombre:
                    logger.info("Cato: material guardado en el caché del proveedor.")
        return self.nombre

    def descartar(self) -> None:
        """Una llamada con el caché falló (venció, se borró…): las siguientes van sin él."""
        self.cerrar()

    def cerrar(self) -> None:
        nombre, self.nombre = self.nombre, None
        if nombre:
            ia_proveedor.proveedor_actual().borrar_cache(nombre)


def _llamar(instruccion: str, partes: List[ParteIA], esquema: dict, temperatura: float,
            on_texto=None, on_retry=None, material: Optional[List[ParteIA]] = None,
            cache: Optional[CacheDelMaterial] = None) -> dict:
    """Con `material`, la petición empieza siempre igual (PREAMBULO_CATO y el material) y la tarea va al final. Con
    `cache` (material largo), el material ya está guardado en el proveedor y solo se manda la tarea: medido con
    Gemini real, cada llamada lee del caché el material entero (cuesta un 90 % menos). El caché implícito de Gemini
    no sirve aquí: se rompe porque cada paso usa su propio esquema JSON."""
    if material is not None:
        tarea = [parte_texto("TAREA DE ESTA LLAMADA\n\n" + instruccion)] + list(partes)
        nombre = cache.nombre_para_usar() if cache is not None else None
        if nombre:
            try:
                return _llamar_solicitud(SolicitudIA(instruccion=PREAMBULO_CATO, partes=tarea, temperatura=temperatura,
                                                     esquema=esquema, max_tokens=GEMINI_MAX_OUTPUT_TOKENS, cache=nombre),
                                         tokens_aprox(material) * 4, on_texto, on_retry)
            except HTTPException as exc:
                # 502 = la IA rechazó la petición (p. ej. el caché venció o se borró): se repite sin él. Con el
                # servicio saturado o sin cuota (503), repetir solo duplicaría las esperas.
                if exc.status_code != 502:
                    raise
                logger.warning("Cato: la llamada con el caché del material fue rechazada; se repite sin él.")
                cache.descartar()
        partes = list(material) + tarea
        instruccion = PREAMBULO_CATO
    solicitud = SolicitudIA(instruccion=instruccion, partes=partes, temperatura=temperatura,
                            esquema=esquema, max_tokens=GEMINI_MAX_OUTPUT_TOKENS)
    return _llamar_solicitud(solicitud, sum(len(p.texto or "") for p in partes), on_texto, on_retry)


def _llamar_solicitud(solicitud: SolicitudIA, largo: int, on_texto=None, on_retry=None) -> dict:

    def leer(resultado) -> dict:
        comprobar_finalizacion(resultado)
        datos = json.loads(resultado.text)
        if not isinstance(datos, dict):
            raise ValueError("respuesta sin objeto JSON")
        # Un emoji partido en el JSON («\\ud83d» suelto) no es un carácter: rompía la semilla de la mezcla (500) y no se
        # puede guardar en el XML ni en la base. Se quita al recibir (revisión de la 3.12, prueba al azar).
        return quitar_sustitutos(datos)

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
_REPARTO_PEDIDO = re.compile(r"nivel(es)? cognitiv|proporci|segun lo (solicitad|pedid)|como se (solicit|pidi)|solicitad[oa]s?$"
                             r"|para cumplir|(?<!\d)\d+ ?por ciento|exigencia (pedida|solicitada|del encargo)")
# Sin material: la aplicación ya lo avisa (AVISO_SIN_MATERIAL); la IA no lo repite en el resumen.
_SIN_MATERIAL = re.compile(r"(sin|no (adjuntaste|hay|dispon\w* de|tengo|tienes|cuento con)|al no (tener|disponer de|haber)) (un |el |de |ningun )?material")


def repite_el_encargo(nota: str, sin_material: bool = False) -> bool:
    """Una nota del resumen que solo repite lo que el docente ya eligió (la forma de cada pregunta con sus números, o
    que se respetó el reparto pedido). Medido con Gemini real: aunque el prompt lo prohíbe, a veces las escribe, y el
    docente las ve como ruido («El emparejamiento requiere 4 conceptos y 6 opciones»)."""
    n = _norm(nota)
    # El porcentaje se busca en el texto original: _norm quita el «%».
    return bool((re.search(r"\d", n) and _FORMA_CON_NUMERO.search(n)) or _REPARTO_PEDIDO.search(n)
                or re.search(r"(?<!\d)\d+\s?%", nota or "") or (sin_material and _SIN_MATERIAL.search(n)))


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
                 if s and not repite_el_encargo(s, enc["origen"] == "tema")][:3]
    advertencia = _texto(datos.get("advertencia"), 300)
    if advertencia and repite_el_encargo(advertencia, enc["origen"] == "tema"):
        advertencia = ""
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
        "advertencia": " ".join(x for x in (aviso_material, advertencia) if x),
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
        datos = _llamar(PROMPT_RESUMEN_EVALUACION, [parte_texto("\n\n".join(b for b in bloques if b))], RESUMEN_SCHEMA, 0.2,
                        on_retry=_al_reintentar(progress), material=partes_material(mats, _figuras_a_usar(enc, mats)))
        if ia_cache is not None:
            ia_cache["resumen"] = copy.deepcopy(datos)
    return armar_resumen(datos, enc, reparto, material_corto(mats, enc["total"], con_imagenes=bool(enc.get("con_imagenes"))))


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
        sin = re.sub(r"(?:(?<!\s)\s+)?[(\[][^)\]]{0,80}[)\]]", " ", cita or "")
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


# Pistas que delatan la correcta a quien no sabe el tema (guías de redacción de ítems de Haladyna y Downing). Medido con
# Gemini real (8 evaluaciones, 28 de respuesta única): la correcta era la más larga en 18 (al azar, unas 7), casi
# siempre por un 10 a 30 %, y las incorrectas se delataban con «solo» o «únicamente».
_ABSOLUTOS = re.compile(r"(?<!\w)(solo|sólo|solamente|únicamente|exclusivamente|siempre|nunca|jamás|ningún|ninguno|ninguna|"
                        r"todos|todas|totalmente|completamente)(?!\w)", re.I)
_VACIAS_CRUDAS = ("cuál", "cuáles", "sobre", "entre", "desde", "hasta", "según", "puede", "pueden", "tiene", "tienen", "porque",
                  "donde", "cuando", "mientras", "también", "debe", "deben", "estos", "estas", "aquel", "aquella", "otros", "otras",
                  "siguiente", "siguientes", "afirmación", "opción", "pregunta", "correcta", "proyecto")


_VACIAS = {_norm(w) for w in _VACIAS_CRUDAS}   # se comparan con texto ya sin tildes (_norm)


def _palabras_clave(texto: str) -> set:
    return {w for w in re.findall(r"\w+", _norm(texto)) if len(w) >= 5 and w not in _VACIAS}


def _unica_correcta(q: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
    if q.get("tipo") != "multichoice" or not _mezclable(q):
        return None
    opciones = [o for o in q.get("opciones") or [] if str(o.get("texto", "")).strip()]
    correctas = [o for o in opciones if o.get("correcta")]
    incorrectas = [o for o in opciones if not o.get("correcta")]
    return (correctas[0], incorrectas) if len(correctas) == 1 and incorrectas else None


def pistas_de_la_correcta(q: Dict[str, Any]) -> List[str]:
    """Las pistas de una selección múltiple de respuesta única: «larga» o «corta» (la correcta es la más larga o la más
    corta, aunque sea por poco: cuántas se corrigen lo decide elegir_para_camuflar), «absolutos» y «eco» (repite el
    enunciado)."""
    par = _unica_correcta(q)
    if par is None:
        return []
    correcta, incorrectas = par
    pistas = []
    largo = len(str(correcta["texto"]).strip())
    largos = [len(str(o["texto"]).strip()) for o in incorrectas]
    if largo > 1.05 * max(largos):
        pistas.append("larga")
    elif largo < 0.95 * min(largos):            # al corregir lo largo, Gemini a veces se pasa al otro extremo
        pistas.append("corta")
    if not _ABSOLUTOS.search(str(correcta["texto"])) and any(_ABSOLUTOS.search(str(o["texto"])) for o in incorrectas):
        pistas.append("absolutos")
    clave = _palabras_clave(q.get("enunciado") or "")
    eco = lambda o: len(clave & _palabras_clave(o["texto"]))  # noqa: E731
    if clave and eco(correcta) >= max(eco(o) for o in incorrectas) + 2:
        pistas.append("eco")
    return pistas


def _desvio(q: Dict[str, Any]) -> float:
    """Cuánto se aparta el largo de la correcta del promedio de las incorrectas (1 = igual; 2 = el doble o la mitad)."""
    correcta, incorrectas = _unica_correcta(q)
    a = max(1, len(str(correcta["texto"]).strip()))
    b = max(1.0, sum(len(str(o["texto"]).strip()) for o in incorrectas) / len(incorrectas))
    return max(a / b, b / a)


def elegir_para_camuflar(preguntas: List[Dict[str, Any]]) -> Dict[Any, List[str]]:
    """{orden: pistas} de las preguntas cuyas incorrectas conviene reescribir. Los absolutos y el eco, siempre. El largo,
    hasta que la correcta quede como la más larga en una de cada k preguntas, y como la más corta en otra de cada k (lo
    que daría el azar): si NUNCA fuera la más larga, también se adivinaría. Se corrigen primero las que más se notan, y
    la que se aparta mucho (el doble o la mitad, o lo de delata_la_larga) se corrige siempre."""
    elegidas: Dict[Any, List[str]] = {}
    unicas = [q for q in preguntas if _unica_correcta(q) is not None]
    por_largo: Dict[str, list] = {"larga": [], "corta": []}
    for q in unicas:
        pistas = pistas_de_la_correcta(q)
        otras = [x for x in pistas if x not in por_largo]
        if otras:
            elegidas[q.get("orden")] = otras
        for x in pistas:
            if x in por_largo:
                por_largo[x].append((_desvio(q), q))
    if unicas:
        k = max(3, round(sum(len(_unica_correcta(q)[1]) + 1 for q in unicas) / len(unicas)))
        permitidas = round(len(unicas) / k)
        for pista, lista in por_largo.items():
            lista.sort(key=lambda x: -x[0])
            sobran = len(lista) - permitidas
            for i, (desvio, q) in enumerate(lista):
                if i < sobran or desvio >= 1.5 or delata_la_larga(q):
                    elegidas.setdefault(q.get("orden"), []).insert(0, pista)
    return elegidas


_PISTA_EN_TEXTO = {"larga": "LARGO", "corta": "CORTO", "absolutos": "ABSOLUTOS", "eco": "ECO"}


def texto_para_equilibrar(preguntas: List[Dict[str, Any]], pistas: Optional[Dict[Any, List[str]]] = None) -> str:
    bloques = []
    for q in preguntas:
        correcta = next(o["texto"] for o in q["opciones"] if o.get("correcta"))
        cuales = (pistas or {}).get(q.get("orden")) or ["larga"]
        n = len(str(correcta).strip())
        # Un largo concreto: «parecido» solo hacía que Gemini se pasara al otro extremo (medido).
        if "larga" in cuales:
            largo = f"entre {round(n * 0.8)} y {round(n * 1.15)} caracteres, y al menos una de más de {n}"
        elif "corta" in cuales:
            largo = f"entre {round(n * 0.85)} y {round(n * 1.2)} caracteres, y al menos una de menos de {n}"
        else:
            largo = f"entre {round(n * 0.8)} y {round(n * 1.2)} caracteres"
        bloques.append(f"PREGUNTA {q['orden']}\nEnunciado: {q.get('enunciado') or ''}\nCorrecta ({n} caracteres): {correcta}\nIncorrectas:\n"
                       + "\n".join(f"- {o['texto']}" for o in q["opciones"] if not o.get("correcta"))
                       + "\nPista que hay que quitar: " + ", ".join(_PISTA_EN_TEXTO[x] for x in cuales)
                       + f"\nLargo de cada incorrecta nueva: {largo}.")
    return "\n\n".join(bloques)


def aplicar_equilibrio(payload: Dict[str, Any], datos: Dict[str, Any], elegidas: Optional[set] = None) -> int:
    """Pone las incorrectas nuevas en su lugar (la correcta no se mueve), solo en las preguntas `elegidas` (sus
    «orden»; por defecto, las que delatan la correcta por larga). Solo si llegan todas, no están vacías, no se
    repiten y ninguna es la correcta. Devuelve cuántas preguntas cambiaron."""
    por_orden = {}
    for r in datos.get("preguntas") or []:
        if isinstance(r, dict) and _entero(r.get("orden")) is not None and isinstance(r.get("incorrectas"), list):
            # Sin la letra que a veces escribe delante («B) …», «c. …»): la letra la pone la evaluación.
            por_orden[_entero(r["orden"])] = [re.sub(r"^\(?[A-Ha-h][).:]\s+", "", _texto(x, 600)) for x in r["incorrectas"] if isinstance(x, str)]
    cambiadas = 0
    for q in payload["preguntas"]:
        nuevas = por_orden.get(q.get("orden"))
        if not nuevas or _unica_correcta(q) is None or not (q.get("orden") in elegidas if elegidas is not None else delata_la_larga(q)):
            continue
        incorrectas = [o for o in q["opciones"] if not o.get("correcta")]
        correcta = _norm(next(o["texto"] for o in q["opciones"] if o.get("correcta")))
        normas = [_norm(x) for x in nuevas]
        if (len(nuevas) != len(incorrectas) or not all(normas) or len(set(normas)) != len(normas)
                or correcta in normas or any(OPCION_POSICIONAL.search(x) for x in nuevas)):
            continue
        antes = _desvio(q)
        viejas = [o["texto"] for o in incorrectas]
        for o, texto in zip(incorrectas, nuevas):
            o["texto"] = texto
        if _desvio(q) > max(antes, 1.3):          # la reescritura dejó el largo más desparejo: se queda lo de antes
            for o, texto in zip(incorrectas, viejas):
                o["texto"] = texto
            continue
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


# Medido con Gemini real: a veces escribe en español sin ninguna tilde («Segun», «constitucion»). Solo palabras que
# SIEMPRE llevan tilde (o un interrogativo tras «¿»), para no marcar lo que está bien escrito.
_SIN_TILDE = re.compile(r"(?<!\w)(\w+cion|\w+sion|segun|tambien|despues|ademas|dolares|metodos?|analisis|caracteristicas?|"
                        r"tecnic[oa]s?|basic[oa]s?|economic[oa]s?|logic[oa]s?|rapid[oa]s?|ultim[oa]s?)(?!\w)", re.I)
_INTERROGATIVO_SIN_TILDE = re.compile(r"¿\s*(que|cual|cuales|como|cuando|donde|cuanto|cuanta|cuantos|cuantas|quien|quienes)(?!\w)", re.I)


def palabra_sin_tilde(q: Dict[str, Any]) -> Optional[str]:
    """Una palabra a la que le falta la tilde en lo que ve el estudiante (enunciado, opciones, parejas, espacios), o None."""
    partes = [q.get("enunciado"), q.get("enunciado_compartido"), q.get("respuesta_texto")]
    partes += [o.get("texto") for o in q.get("opciones") or [] if isinstance(o, dict)]
    partes += list(q.get("items_izquierda") or []) + list(q.get("items_derecha") or [])
    for h in q.get("huecos") or []:
        partes += [o.get("texto") for o in h.get("opciones") or [] if isinstance(o, dict)] if isinstance(h, dict) else []
    texto = " ".join(str(x) for x in partes if isinstance(x, str))
    m = _INTERROGATIVO_SIN_TILDE.search(texto) or _SIN_TILDE.search(texto)
    return m.group(0).lstrip("¿ ") if m else None


def _sin_marcas(texto: str) -> str:
    """El texto sin tildes, diéresis, eñes (ñ → n) ni signos de apertura: para comprobar que una corrección de
    ortografía no cambió nada más."""
    t = "".join(c for c in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(c) != "Mn")
    return t.replace("¿", "").replace("¡", "")


def _textos_de(q: Dict[str, Any]) -> List[Tuple[str, Any, Any]]:
    """(id, contenedor, clave) de cada texto que ve el estudiante en una pregunta cruda (la «fuente» no: es literal)."""
    o = q.get("orden")
    sitios: List[Tuple[str, Any, Any]] = [(f"{o}.{k}", q, k) for k in ("enunciado", "enunciado_compartido", "respuesta_texto", "retroalimentacion")
                                          if isinstance(q.get(k), str) and q[k].strip()]
    for i, op in enumerate(q.get("opciones") or []):
        if isinstance(op, dict) and isinstance(op.get("texto"), str):
            sitios.append((f"{o}.o{i}", op, "texto"))
    for lado in ("items_izquierda", "items_derecha"):
        lista = q.get(lado)
        for i, x in enumerate(lista if isinstance(lista, list) else []):
            if isinstance(x, str):
                sitios.append((f"{o}.{lado[6]}{i}", lista, i))
    for j, h in enumerate(q.get("huecos") or []):
        for i, op in enumerate((h.get("opciones") or []) if isinstance(h, dict) else []):
            if isinstance(op, dict) and isinstance(op.get("texto"), str):
                sitios.append((f"{o}.h{j}.{i}", op, "texto"))
    return sitios


# Donde Moodle muestra texto PLANO (sin MathJax), una fórmula \( … \) se vería con sus barras: la respuesta que escribe
# el estudiante, la columna derecha del emparejamiento (va en una lista desplegable) y las opciones de los espacios.
_SIN_LATEX = re.compile(r"\.(respuesta_texto|d\d+|h\d+\.\d+)$")


def envolver_formulas(preguntas: List[Dict[str, Any]]) -> int:
    """Envuelve en \\( … \\) las fórmulas que la IA escribió en texto plano («x^2 - 4», «x_m = (a + b) / 2»): así se ven
    bien en el editor, en Moodle y en el papel. Medido con Gemini real: aunque el prompt pide LaTeX, a veces no lo
    hace. Devuelve cuántos textos cambiaron."""
    cambiados = 0
    for q in preguntas:
        for i, contenedor, clave in _textos_de(q):
            if _SIN_LATEX.search(i):
                continue
            nuevo = envolver(contenedor[clave])
            if nuevo != contenedor[clave]:
                contenedor[clave] = nuevo
                cambiados += 1
    return cambiados


def texto_para_tildes(preguntas: List[Dict[str, Any]]) -> str:
    return json.dumps({"textos": [{"id": i, "texto": c[k]} for q in preguntas for i, c, k in _textos_de(q)]}, ensure_ascii=False)


def _solo_tildes(viejo: str, nuevo: str) -> Optional[str]:
    """El texto viejo con las tildes y eñes del nuevo, letra por letra; None si difieren en algo más. Los signos de
    apertura se quedan como estaban (medido con Gemini real: los ponía al principio del texto, no donde empieza la
    pregunta: «¿Considerando…, cuál…?»)."""
    letras = [c for c in unicodedata.normalize("NFC", nuevo) if c not in "¿¡"]
    resto = [c for c in unicodedata.normalize("NFC", viejo) if c not in "¿¡"]
    if len(letras) != len(resto) or any(_sin_marcas(a) != _sin_marcas(b) for a, b in zip(letras, resto)):
        return None
    salida, j = [], 0
    for c in unicodedata.normalize("NFC", viejo):
        if c in "¿¡":
            salida.append(c)
        else:
            salida.append(letras[j])
            j += 1
    return "".join(salida)


_CODIGO_ESCRITO = re.compile(r"(```[^`]{0,4000}```|`[^`\n]{1,200}`)")


def aplicar_tildes(preguntas: List[Dict[str, Any]], datos: Dict[str, Any]) -> int:
    """Pone las tildes y eñes de los textos corregidos SOLO si, sin ellas, son idénticos al original (la corrección no
    puede cambiar ni una palabra). Devuelve cuántos textos cambiaron."""
    nuevos = {r.get("id"): r.get("texto") for r in datos.get("textos") or [] if isinstance(r, dict) and isinstance(r.get("texto"), str)}
    cambiados = 0
    for q in preguntas:
        for i, contenedor, clave in _textos_de(q):
            viejo, nuevo = contenedor[clave], nuevos.get(i)
            corregido = _solo_tildes(viejo, nuevo) if nuevo else None
            if corregido:                                # dentro del código no se ponen tildes
                antes, despues = _CODIGO_ESCRITO.split(viejo), _CODIGO_ESCRITO.split(corregido)
                if len(antes) == len(despues):
                    corregido = "".join(antes[k] if k % 2 else t for k, t in enumerate(despues))
            if corregido and corregido != viejo:
                contenedor[clave] = corregido
                cambiados += 1
    return cambiados


def avisos_de_estructura(q: Dict[str, Any], varias_correctas: bool = False) -> List[str]:
    """Lo que dejaría la pregunta rota o engañosa aunque el esquema JSON se cumpla, y el código no puede arreglar sin
    inventar: queda como «Revisar» con el motivo. Mismas reglas que el adaptador (los espacios `[A]`, `_SLOT`)."""
    tipo = q.get("tipo")
    avisos: List[str] = []
    if tipo == "multichoice":
        opciones = [o for o in q.get("opciones") or [] if str(o.get("texto") or "").strip()]
        correctas = sum(1 for o in opciones if o.get("correcta"))
        if not correctas:
            avisos.append("No tiene ninguna opción marcada como correcta")
        elif len(opciones) > 1 and correctas == len(opciones):
            avisos.append("Todas sus opciones son correctas: cambia al menos una por una incorrecta")
        elif correctas > 1 and not varias_correctas:
            avisos.append("Tiene más de una opción correcta: revisa si es lo que querías")
        textos = [_norm(o.get("texto")) for o in opciones]
        if len(set(textos)) < len(textos):
            avisos.append("Tiene opciones repetidas")
    elif tipo == "cloze":
        en_texto = [m.upper() for m in _SLOT.findall(str(q.get("enunciado") or ""))]
        huecos = q.get("huecos") or []
        marcadores = [(str(h.get("marcador") or "").strip()[:1] or chr(65 + i)).upper() for i, h in enumerate(huecos)]
        if sorted(en_texto) != sorted(marcadores):
            avisos.append("Los espacios del texto no coinciden con sus opciones")
        if any(not any(o.get("correcta") for o in h.get("opciones") or []) for h in huecos):
            avisos.append("Un espacio no tiene opción correcta")
    elif tipo == "matching":
        izq, der = q.get("items_izquierda") or [], q.get("items_derecha") or []
        pares = [p for p in q.get("parejas") or [] if isinstance(p, dict)]
        validas = [p for p in pares if isinstance(p.get("izquierda"), int) and isinstance(p.get("derecha"), int)
                   and 1 <= p["izquierda"] <= len(izq) and 1 <= p["derecha"] <= len(der)]
        if {p["izquierda"] for p in validas} != set(range(1, len(izq) + 1)):
            avisos.append("Algún concepto no tiene pareja")
        derechas = [p["derecha"] for p in validas]
        if len(set(derechas)) < len(derechas):
            avisos.append("Dos conceptos tienen la misma pareja")
    elif tipo == "numerical":
        if _numero(str(q.get("respuesta_texto") or "")) is None:
            avisos.append("La respuesta no es un número")
    elif tipo == "truefalse":
        if str(q.get("respuesta_texto") or "").strip().lower() not in ("verdadero", "falso"):
            avisos.append("No dice si la afirmación es verdadera o falsa")
    elif tipo == "shortanswer":
        respuesta = _norm(q.get("respuesta_texto"))
        if not respuesta:
            avisos.append("No tiene respuesta")
        elif len(respuesta) >= 4 and re.search(r"(?<!\w)" + re.escape(respuesta) + r"(?!\w)", _norm(q.get("enunciado"))):
            avisos.append("El enunciado ya contiene la respuesta")
    return avisos


def marcar_pregunta(q: Dict[str, Any], cruda: Dict[str, Any], enc: Dict[str, Any], fuentes: Optional["Fuentes"],
                    varias_pedidas: int) -> None:
    """Lo que Cato deja en cada pregunta al llegar al editor: que la creó la IA, su nivel, su rúbrica y los motivos de
    «Revisar» que el código ve sin la IA (cita, forma, estructura, tildes). Los de la comprobación se suman después."""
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
            avisos.append(AVISO_FUENTE_IMAGEN if enc.get("con_imagenes") else AVISO_FUENTE_NO)
    if q["type"] == "numerical":
        avisos.append(AVISO_CALCULO)
    avisos += avisos_de_forma(cruda, enc["detalles"])
    avisos += avisos_de_estructura(cruda, varias_correctas=varias_pedidas > 0)
    sin_tilde = palabra_sin_tilde(cruda) if enc["idioma"].lower().startswith("espa") else None
    if sin_tilde:
        avisos.append(AVISO_TILDES.format(palabra=sin_tilde))
    if q["type"] == "essay":
        rubrica = _rubrica(cruda)
        if rubrica:
            data["info_calificador"] = rubrica
    data["avisos_ia"] = avisos


def _rubrica(q: Dict[str, Any]) -> str:
    lineas = []
    for c in q.get("rubrica") or []:
        if isinstance(c, dict) and _texto(c.get("criterio"), 200):
            lineas.append(f"{_texto(c.get('criterio'), 200)}: {_texto(c.get('descripcion'), 600)}".rstrip(": "))
    return "\n".join(lineas)


def texto_para_comprobar(q: Dict[str, Any], varias: bool = False) -> str:
    """Una pregunta SIN su clave, como la ve el estudiante (en Moodle, la de varias correctas se ve con casillas)."""
    data = q.get("data") or {}
    nombre = NOMBRE_TIPO.get(q["type"], q["type"]) + (", con varias correctas: elige todas las que lo sean" if varias else "")
    lineas = [f"PREGUNTA {q['num']} ({nombre})"]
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
        defendibles = otras_defendibles(q, respuesta, r) if q["type"] == "multichoice" else []
        if defendibles:                          # lo más preciso: qué opción se puede reclamar
            avisos += [AVISO_DEFENDIBLE.format(opcion=_recorte(o, 60)) for o in defendibles[:2]]
        elif r.get("ambigua") is True:
            avisos.append(AVISO_AMBIGUA)
        elif respuesta and respuesta != SIN_RESPUESTA and not coincide(q["type"], respuesta, str(r.get("respuesta") or ""),
                                                                      q["data"].get("options") or {}):
            avisos.append(AVISO_OTRA_RESPUESTA)
        else:
            continue
        n += 1
    return n


def _recorte(texto: str, n: int) -> str:
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= n else texto[:n - 1].rstrip() + "…"


def otras_defendibles(q: Dict[str, Any], respuesta: str, r: Dict[str, Any]) -> List[str]:
    """Las opciones INCORRECTAS (según la clave) que la comprobación dice que también se pueden defender, en el orden
    de la pregunta. Lo que no corresponde a ninguna opción (texto inventado, la propia correcta) no cuenta."""
    opciones = q["data"].get("options") or {}
    crudas = r.get("otras_defendibles") if isinstance(r.get("otras_defendibles"), list) else []
    partes = [x for x in respuesta.split("|") if x.strip()]          # con varias correctas, la clave las separa así
    correctas = {k for k, v in opciones.items() if any(coincide("multichoice", x, v, opciones) for x in partes)}
    def letras_de(texto: Any) -> set:
        if not isinstance(texto, str) or not texto.strip():
            return set()
        return {k for k, v in opciones.items() if any(coincide("multichoice", v, x, opciones) for x in texto.split("|") if x.strip())}

    marcadas = set()
    for texto in crudas[:10]:
        marcadas |= letras_de(texto) - correctas
    # Medido con Gemini real: a veces ELIGE otra opción y dice que la de la clave también vale. Su elección es entonces
    # una incorrecta que se puede defender (no «otra respuesta» a secas).
    if correctas and (correctas & set().union(*(letras_de(t) for t in crudas[:10])) or r.get("ambigua") is True):
        marcadas |= letras_de(r.get("respuesta")) - correctas
    return [opciones[k] for k in opciones if k in marcadas]


def nivel_flojo(pedido: Any, visto: Any) -> bool:
    """¿La pregunta pide claramente menos de lo que decía el plan? (el plan, analizar o más y basta con recordar o
    reconocer; o aplicar y basta con recordar). Entre «comprender» y «aplicar» la comprobación duda: no cuenta."""
    if pedido not in NIVELES or visto not in NIVELES:
        return False
    return (TRAMO_DE_NIVEL[pedido] == "alto" and TRAMO_DE_NIVEL[visto] == "bajo") or (pedido == "aplicar" and visto == "recordar")


def comprobar_niveles(preguntas: List[Dict[str, Any]], datos: Dict[str, Any]) -> Dict[int, str]:
    """El nivel que la comprobación ve en cada pregunta: {num: nivel visto} (solo las que clasificó). Sirve para
    reescribir las flojas; no deja avisos (el docente decide si una pregunta es lo bastante exigente)."""
    vistos: Dict[int, str] = {}
    for r in datos.get("respuestas") or []:
        if isinstance(r, dict) and _entero(r.get("orden")) is not None and r.get("nivel") in NIVELES:
            vistos[_entero(r["orden"])] = r["nivel"]
    return {n: v for n, v in vistos.items() if any(q["num"] == n for q in preguntas)}


# ── Subir el nivel de las que quedaron fáciles (pedido del docente, 3-dic-2026) ──────────────────────────────────
# Otra llamada las reescribe al nivel del plan y una comprobación más las contesta sin ver la clave: la nueva se queda
# SOLO si su respuesta coincide, no tiene otra opción defendible y de verdad exige el nivel pedido. Si no, queda la
# original, sin aviso de nivel (desde el 3-dic-2026 el docente decide si la deja así o la hace más difícil). Las de un caso compartido no se reescriben
# (el caso es de varias preguntas) ni la respuesta corta (su respuesta es un término: casi siempre es de recordar).
_SUBIBLES = ("multichoice", "truefalse", "numerical")


def preguntas_flojas(preguntas: List[Dict[str, Any]], vistos: Dict[int, str]) -> List[int]:
    """Los números de las preguntas que se pueden reescribir para que exijan el nivel del plan."""
    return [q["num"] for q in preguntas if q["type"] in _SUBIBLES and not q["data"].get("contexto")
            and nivel_flojo(q["data"].get("nivel"), vistos.get(q["num"]))]


def texto_para_subir(crudas: Dict[int, Dict[str, Any]], vistos: Dict[int, str]) -> str:
    """Las preguntas flojas tal como están, con lo que pide su plan y lo que se ve, para reescribirlas."""
    bloques = []
    for num, c in crudas.items():
        opciones = [o for o in c.get("opciones") or [] if isinstance(o, dict)]
        lineas = [f"PREGUNTA (orden {num})", f"Tipo: {NOMBRE_TIPO.get(c.get('tipo'), c.get('tipo'))} ({c.get('tipo')})",
                  f"Tema: <<<{_delimitado(str(c.get('tema') or ''))}>>>",
                  f"Nivel que pide el plan: {c.get('nivel')}",
                  f"Cómo quedó: se contesta solo {_COMO_SE_CONTESTA.get(vistos.get(num), 'recordando un dato')}"]
        if opciones:
            lineas.append(f"Forma: {len(opciones)} opciones, {sum(1 for o in opciones if o.get('correcta'))} correcta(s)")
        lineas.append(f"Enunciado actual: <<<{_delimitado(str(c.get('enunciado') or ''))}>>>")
        lineas += [f"- {'[correcta] ' if o.get('correcta') else ''}<<<{_delimitado(str(o.get('texto') or ''))}>>>" for o in opciones]
        if c.get("respuesta_texto"):
            lineas.append(f"Respuesta actual: <<<{_delimitado(str(c['respuesta_texto']))}>>>")
        bloques.append("\n".join(lineas))
    return "PREGUNTAS PARA HACER MÁS EXIGENTES\n\n" + "\n\n".join(bloques)


def candidatas_subidas(preguntas: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]],
                       crudas: List[Dict[str, Any]], datos: Dict[str, Any], flojas: List[int],
                       enc: Dict[str, Any], varias_pedidas: int) -> List[Dict[str, Any]]:
    """Las reescritas que respetan la forma de la original (mismo tipo, mismas opciones y correctas, sin defectos de
    estructura), ya preparadas como pregunta del editor con el número de la original. Aún sin comprobar."""
    sanear_preguntas(datos)
    ajustar_forma(datos, enc["detalles"])
    envolver_formulas(datos.get("preguntas") or [])
    indice = {q["num"]: i for i, q in enumerate(preguntas)}
    salida = []
    for nueva in datos.get("preguntas") or []:
        num = _entero(nueva.get("orden"))
        if num not in flojas or num not in indice:
            continue
        i = indice[num]
        vieja = crudas[i]
        if nueva.get("tipo") != vieja.get("tipo"):
            continue
        correctas = lambda q: sum(1 for o in q.get("opciones") or [] if o.get("correcta"))  # noqa: E731
        if len(nueva.get("opciones") or []) != len(vieja.get("opciones") or []) or correctas(nueva) != correctas(vieja):
            continue
        if avisos_de_estructura(nueva, varias_correctas=varias_pedidas > 0):
            continue
        nueva = copy.deepcopy(nueva)
        nueva.update({"orden": 1, "tema": vieja.get("tema"), "nivel": vieja.get("nivel"), "enunciado_compartido": "",
                      "sigue_enunciado_compartido": False, "clave_texto": "", "respuesta_marcada": True, "origen_tabla": False,
                      "comparte_imagen_anterior": False, "pagina": 0, "confianza": "alta"})
        for o in nueva.get("opciones") or []:
            o.setdefault("letra_original", "")
        # La correcta, en la misma letra que la original (el reparto de letras de la evaluación no cambia).
        idx = (answer_key.get(num) or {}).get("correct_idx") or []
        _mezclar(nueva, idx[0] if len(idx) == 1 and correctas(nueva) == 1 else None)
        qs, clave = adapt({"preguntas": [nueva]})
        if not qs or 1 not in clave:
            continue
        qs[0]["num"] = num
        salida.append({"i": i, "num": num, "pregunta": qs[0], "clave": clave[1], "cruda": nueva})
    return salida


def aceptar_subidas(preguntas: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]], crudas: List[Dict[str, Any]],
                    candidatas: List[Dict[str, Any]], revision: Dict[str, Any], vistos: Dict[int, str],
                    enc: Dict[str, Any], fuentes: Optional["Fuentes"], varias_pedidas: int) -> int:
    """Pone en su lugar las reescritas que pasan la comprobación (misma respuesta, sin ambigüedad ni otra opción
    defendible, y del nivel pedido). Devuelve cuántas se reemplazaron."""
    por_orden = {_entero(r.get("orden")): r for r in revision.get("respuestas") or [] if isinstance(r, dict)}
    hechas = 0
    for c in candidatas:
        q, clave, r = c["pregunta"], c["clave"], por_orden.get(c["num"])
        respuesta = str(clave.get("answer") or "")
        if (not r or r.get("ambigua") is True or not respuesta or respuesta == SIN_RESPUESTA
                or not coincide(q["type"], respuesta, str(r.get("respuesta") or ""), q["data"].get("options") or {})
                or (q["type"] == "multichoice" and otras_defendibles(q, respuesta, r))
                or r.get("nivel") not in NIVELES or nivel_flojo(c["cruda"].get("nivel"), r.get("nivel"))):
            continue
        marcar_pregunta(q, c["cruda"], enc, fuentes, varias_pedidas)
        preguntas[c["i"]], answer_key[c["num"]], crudas[c["i"]] = q, clave, c["cruda"]
        vistos[c["num"]] = r["nivel"]
        hechas += 1
    return hechas


def subir_nivel(questions: List[Dict[str, Any]], answer_key: Dict[int, Dict[str, Any]], crudas: List[Dict[str, Any]],
                vistos: Dict[int, str], enc: Dict[str, Any], fuentes: Optional["Fuentes"], varias_pedidas: int,
                material: List[ParteIA], cache_mat: "CacheDelMaterial", cache: Dict[str, Any], progress: ProgressFn) -> int:
    """Reescribe las preguntas flojas y se queda con las que pasan otra comprobación (dos llamadas, solo si hay
    flojas). Si algo falla, todo queda como estaba (las originales)."""
    flojas = preguntas_flojas(questions, vistos)
    if not flojas:
        return 0
    try:
        indice = {q["num"]: i for i, q in enumerate(questions)}
        if "subir" in cache:
            subida = copy.deepcopy(cache["subir"])
        else:
            _emitir(progress, type="stage", key="review", message="Haciendo más exigentes las preguntas que quedaron fáciles…")
            texto = texto_para_subir({n: crudas[indice[n]] for n in flojas}, vistos)
            subida = _llamar(PROMPT_SUBIR_NIVEL, [parte_texto(texto)], CREAR_SCHEMA, 0.6, material=material, cache=cache_mat,
                             on_retry=_al_reintentar(progress))
            cache["subir"] = copy.deepcopy(subida)
        comprobar_cancelacion()
        candidatas = candidatas_subidas(questions, answer_key, crudas, copy.deepcopy(subida), flojas, enc, varias_pedidas)
        if not candidatas:
            return 0
        if "comprobar_subidas" in cache:
            revision = copy.deepcopy(cache["comprobar_subidas"])
        else:
            _emitir(progress, type="stage", key="review", message="Comprobando las preguntas reescritas…")
            lista = "PREGUNTAS PARA CONTESTAR\n\n" + "\n\n".join(
                texto_para_comprobar(c["pregunta"], len(c["clave"].get("correct_idx") or []) > 1) for c in candidatas)
            revision = _llamar(PROMPT_COMPROBAR_EVALUACION, [parte_texto(lista)], COMPROBAR_SCHEMA, 0.0, material=material,
                               cache=cache_mat, on_retry=_al_reintentar(progress))
            cache["comprobar_subidas"] = copy.deepcopy(revision)
        hechas = aceptar_subidas(questions, answer_key, crudas, candidatas, revision, vistos, enc, fuentes, varias_pedidas)
        logger.info("Cato: se hicieron más exigentes %d de %d pregunta(s) flojas.", hechas, len(flojas))
        return hechas
    except ConversionCancelada:
        raise
    except Exception as exc:  # noqa: BLE001 — sin esto, llegan las originales
        logger.warning("Cato: no se pudo hacer más exigentes las preguntas: %s", exc)
        return 0


def temas_sin_preguntas(crudas: List[Dict[str, Any]], filas: List[Dict[str, Any]]) -> List[str]:
    """Los temas del plan aprobado de los que no llegó ninguna pregunta (según el tema que trae cada una)."""
    hechos = {_norm(str(q.get("tema") or "")) for q in crudas}
    faltan: List[str] = []
    for f in filas:
        if f["cantidad"] and _norm(f["tema"]) not in hechos and f["tema"] not in faltan:
            faltan.append(f["tema"])
    return faltan


def _con_varias(crudas: List[Dict[str, Any]]) -> int:
    """Cuántas selecciones múltiples crudas tienen más de una opción correcta."""
    return sum(1 for q in crudas if q.get("tipo") == "multichoice"
               and sum(1 for o in q.get("opciones") or [] if isinstance(o, dict) and o.get("correcta")) > 1)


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
    material = partes_material(mats, _figuras_a_usar(enc, mats))
    cache = ia_cache if ia_cache is not None else {}
    cache_mat = CacheDelMaterial(material)
    try:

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
            datos = _llamar(PROMPT_CREAR_EVALUACION, [parte_texto("\n\n".join(b for b in bloques if b))], CREAR_SCHEMA, 0.6,
                            on_texto=contar, on_retry=_al_reintentar(progress), material=material, cache=cache_mat)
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
                    # Con varias correctas: solo las que todavía faltan (no otra vez todas las pedidas).
                    n_mc = sum(f["cantidad"] for f in filas if f["tipo"] == "multichoice")
                    faltan_varias = max(0, min(mc_con_varias(enc, n_mc) - _con_varias(payload["preguntas"]), del_tipo.get("multichoice", 0)))
                    enc_faltan = {**enc, "total": n_faltan, "casos": False,
                                  "mc_correctas": {"modo": "cuantas", "cuantas": faltan_varias} if faltan_varias else {"modo": "unica", "cuantas": 0}}
                    bloques = [texto_encargo(enc_faltan, del_tipo), texto_plan(faltan, []), texto_existentes(ya)]
                    extra = _llamar(PROMPT_CREAR_EVALUACION, [parte_texto("\n\n".join(b for b in bloques if b))],
                                    CREAR_SCHEMA, 0.6, on_retry=_al_reintentar(progress), material=material, cache=cache_mat)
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
        pistas = elegir_para_camuflar(payload["preguntas"])
        delatoras = [q for q in payload["preguntas"] if q.get("orden") in pistas]
        if delatoras:
            try:
                if "equilibrar" in cache:
                    parejo = copy.deepcopy(cache["equilibrar"])
                else:
                    _emitir(progress, type="stage", key="review", message="Revisando que las opciones no delaten la respuesta…")
                    parejo = _llamar(PROMPT_EQUILIBRAR_OPCIONES, [parte_texto(texto_para_equilibrar(delatoras, pistas))], EQUILIBRAR_SCHEMA, 0.4,
                                     on_retry=_al_reintentar(progress))
                    cache["equilibrar"] = copy.deepcopy(parejo)
                n = aplicar_equilibrio(payload, parejo, set(pistas))
                logger.info("Cato: se camuflaron las opciones en %d de %d pregunta(s).", n, len(delatoras))
            except ConversionCancelada:
                raise
            except Exception as exc:  # noqa: BLE001 — sin esto, la evaluación llega igual
                logger.warning("Cato: no se pudo igualar el largo de las opciones: %s", exc)
            comprobar_cancelacion()

        # Gemini a veces escribe en español sin tildes (medido, aun pidiéndolas): una llamada corta las pone, y el
        # código solo acepta lo que difiere en tildes, eñes y signos de apertura.
        sin_tildes = [q for q in payload["preguntas"] if palabra_sin_tilde(q)] if enc["idioma"].lower().startswith("espa") else []
        if sin_tildes:
            try:
                if "tildes" in cache:
                    tildes = copy.deepcopy(cache["tildes"])
                else:
                    _emitir(progress, type="stage", key="review", message="Poniendo las tildes que faltaban…")
                    tildes = _llamar(PROMPT_TILDES, [parte_texto(texto_para_tildes(sin_tildes))], TILDES_SCHEMA, 0.0,
                                     on_retry=_al_reintentar(progress))
                    cache["tildes"] = copy.deepcopy(tildes)
                logger.info("Cato: se pusieron tildes en %d texto(s).", aplicar_tildes(sin_tildes, tildes))
            except ConversionCancelada:
                raise
            except Exception as exc:  # noqa: BLE001 — sin esto, llega igual y cada pregunta lo avisa
                logger.warning("Cato: no se pudieron poner las tildes: %s", exc)
            comprobar_cancelacion()
        try:
            n_formulas = envolver_formulas(payload["preguntas"])
            if n_formulas:
                logger.info("Cato: se escribieron en LaTeX las fórmulas de %d texto(s).", n_formulas)
        except Exception as exc:  # noqa: BLE001 — es un retoque: sin él, la evaluación llega igual (antes un fallo aquí la perdía entera)
            logger.warning("Cato: no se pudieron escribir las fórmulas en LaTeX: %s", exc)
        varias_pedidas = mc_con_varias(enc, sum(f["cantidad"] for f in filas if f["tipo"] == "multichoice"))
        questions, answer_key = adapt(payload)
        fuentes = Fuentes(mats) if any(m.texto.strip() for m in mats) else None
        for q, cruda in zip(questions, payload["preguntas"]):
            marcar_pregunta(q, cruda, enc, fuentes, varias_pedidas)

        avisos_generales: List[str] = []
        if enc["origen"] == "tema":
            avisos_generales.append(AVISO_SIN_MATERIAL)
        corto = material_corto(mats, total, creado=True, con_imagenes=bool(enc.get("con_imagenes")))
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
        if enc.get("con_imagenes"):
            avisos_generales.append(AVISO_IMAGENES.format(n=enc["con_imagenes"], imagenes="imagen" if enc["con_imagenes"] == 1 else "imágenes"))
        for tema in temas_sin_preguntas(payload["preguntas"], filas)[:3]:
            avisos_generales.append(AVISO_TEMA_SIN_PREGUNTAS.format(tema=tema))
        if varias_pedidas:
            llegaron = _con_varias(payload["preguntas"])
            if llegaron != varias_pedidas:
                avisos_generales.append(AVISO_VARIAS_CORRECTAS.format(pedidas=varias_pedidas, llegaron=llegaron))

        # 3.ª llamada: otra lectura contesta sin ver la clave. Si falla, la evaluación igual llega (con un aviso).
        comprobables = [q for q in questions if q["type"] in _COMPROBABLES]
        if comprobables:
            try:
                if "comprobar" in cache:
                    revision = copy.deepcopy(cache["comprobar"])
                else:
                    _emitir(progress, type="stage", key="review", message="Comprobando las respuestas…")
                    lista = "PREGUNTAS PARA CONTESTAR\n\n" + "\n\n".join(
                        texto_para_comprobar(q, len((answer_key.get(q["num"]) or {}).get("correct_idx") or []) > 1)
                        for q in comprobables)
                    revision = _llamar(PROMPT_COMPROBAR_EVALUACION, [parte_texto(lista)], COMPROBAR_SCHEMA, 0.0,
                                       material=material, cache=cache_mat,
                                       on_retry=_al_reintentar(progress))
                    cache["comprobar"] = copy.deepcopy(revision)
                comprobar_respuestas(questions, answer_key, revision)
                vistos = comprobar_niveles(questions, revision)
                subir_nivel(questions, answer_key, payload["preguntas"], vistos, enc, fuentes, varias_pedidas, material,
                            cache_mat, cache, progress)
            except ConversionCancelada:
                raise
            except Exception as exc:  # noqa: BLE001 — también un error de la IA (HTTPException): la evaluación llega con un aviso
                logger.warning("Cato: no se pudo comprobar las respuestas: %s", exc)
                avisos_generales.append(AVISO_SIN_COMPROBACION)

        validas, omitidas = partition_questions(questions, answer_key)
        try:                                                   # el código que escribió, como código
            formato_documento.aplicar_a_la_ia(validas)
            for v in answer_key.values():
                if v.get("type") == "shortanswer" and isinstance(v.get("answer"), str):
                    v["answer"] = formato_documento.sin_comillas_de_codigo(v["answer"])
        except Exception as exc:  # noqa: BLE001 — es un retoque: sin él, la evaluación llega igual
            logger.warning("Cato: no se pudo marcar el código: %s", exc)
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
    finally:
        cache_mat.cerrar()
