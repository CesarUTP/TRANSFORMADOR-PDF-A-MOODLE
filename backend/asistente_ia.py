"""
asistente_ia.py — Cato: lo común a crear, agregar y rehacer preguntas con IA.

El recorrido (las pantallas están en frontend/js/ui/catedra-ia.js):
  1. El docente adjunta su material (`leer_material`): se lee en el equipo con los mismos lectores de la conversión y
     se guarda SOLO EN MEMORIA, como el original de la revisión (originales.py).
  2. cato_plan.py: `leer_temas` ofrece los temas, `entender_toque` convierte lo que escribe el docente en reglas y
     `proponer` arma una línea por pregunta (el código reparte; la IA solo pone la idea). El docente la aprueba.
  3. cato_crear.py: `crear_evaluacion` redacta por tandas, comprueba cada pregunta contra su línea, repite solo las que
     fallan y contesta todas sin ver la clave. El resultado tiene la forma de una conversión (/api/parse).

Aquí viven el material, el encargo (`normalizar_encargo`: lo que respondió el docente, validado), las llamadas y las
comprobaciones que el código hace sin la IA. Lo que no cuadra queda como frase de «Revisar» (`data.avisos_ia`): nada se
exporta sin pasar por el editor. Módulo plano (packaging/comun/preparar.py solo copia los backend/*.py de primer nivel).
"""

import ast
import bisect
import copy
import hashlib
import json
import logging
import math
import random
import re
import threading
import unicodedata
import uuid
import warnings
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException

import ia_proveedor
import ia_reintentos
from answer_matching import OPCION_POSICIONAL
from comparar_respuestas import coincide, cuales, en_matematicas, huella_opcion, letras_de, mismo_efecto  # noqa: F401 — también los usan revision_ia y cato_crear
from comparar_respuestas import norm as _norm
from config import GEMINI_MAX_OUTPUT_TOKENS, GEMINI_REQUEST_TIMEOUT_SECONDS_JSON
from extractor import (DocumentoDemasiadoGrande, MAX_IMAGE_PAGES, comprobar_paginas, extract_pages_text,
                       extract_text_from_txt, join_pages_with_markers, render_all_pages_as_images)
from extractor_docx import DocxInvalido, leer_docx
from extractor_pptx import PptxInvalido, leer_pptx_completo
import calculo_seguro
import formato_documento
import formula_ia
import ordenar
import schema_adapter
import texto_rico
import pseudocodigo
import traza_codigo
from formulas_sueltas import envolver, expresion
from ia_prompts import PREAMBULO_CATO
from ia_proveedor import ParteIA, SolicitudIA, parte_imagen, parte_texto
from ia_seleccion import comprobar_finalizacion
from material_figuras import (MAX_FIGURAS, Figura, aviso_de_imagenes, figuras_de_docx, figuras_de_pdf, figuras_de_pptx)
from modelo import SIN_RESPUESTA
from schema_adapter import _SLOT, con_la_forma, parejas_desde_uno
from xml_builder import quitar_sustitutos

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

TIPOS = ("multichoice", "truefalse", "matching", "cloze", "shortanswer", "numerical", "essay", "ordering")
NOMBRE_TIPO = {
    "multichoice": "selección múltiple", "truefalse": "verdadero o falso", "matching": "emparejamiento",
    "cloze": "completar", "shortanswer": "respuesta corta", "numerical": "numérica", "essay": "desarrollo", "ordering": "ordenar",
}
NIVELES = ("recordar", "comprender", "aplicar", "analizar", "evaluar", "crear")
TRAMO_DE_NIVEL = {"recordar": "bajo", "comprender": "bajo", "aplicar": "medio",
                  "analizar": "alto", "evaluar": "alto", "crear": "alto"}
# Minutos que suele tomar contestar cada tipo (para el resumen: «unos 40 minutos»).
MINUTOS_POR_TIPO = {"multichoice": 1.5, "truefalse": 0.75, "matching": 3, "cloze": 2,
                    "shortanswer": 1.5, "numerical": 4, "essay": 10, "ordering": 2.5}

# Exigencia: proporción de preguntas de nivel bajo (recordar, comprender), medio (aplicar) y alto
# (analizar, evaluar, crear). La equilibrada cumple lo de la skill: al menos 60 % de aplicar hacia arriba.
EXIGENCIAS = {
    "equilibrada": ("equilibrada: al menos 60 % de aplicar, analizar o evaluar", (0.4, 0.3, 0.3)),
    "comprension": ("más de comprensión: sobre todo recordar y comprender", (0.6, 0.25, 0.15)),
    "analisis": ("más de casos y análisis: sobre todo aplicar, analizar y evaluar", (0.2, 0.35, 0.45)),
}
# Qué clase de preguntas quiere el docente. Una o varias; ninguna = una mezcla según la exigencia.
ENFOQUES = {
    "teoria": "teoría y conceptos: explicar, distinguir y relacionar ideas",
    "problemas": "problemas para resolver: datos concretos y varios pasos hasta un resultado",
    "casos": "casos de estudio: decidir o diagnosticar en una situación concreta, con personas, datos y un contexto",
    "opinion": "análisis y opinión razonada: comparar, valorar y sostener una postura con argumentos del tema",
}
# Lo que se muestra en la pregunta: cuántas llevan cada recurso (cato_plan.esqueleto las reparte).
RECURSOS = ("tabla", "formula", "codigo")
NOMBRE_RECURSO = {"tabla": "una tabla", "formula": "una fórmula", "codigo": "código"}
CANTIDADES_RECURSO = ("ninguna", "algunas", "muchas")
MAX_TEMAS, MAX_REGLAS = 12, 5

# ── Frases de «Revisar» (data.avisos_ia) y avisos generales ────────────────
AVISO_FUENTE_NO = "Pide algo que no encontré en tu material: comprueba que sea correcto"
# 3.26: con imágenes leídas, una cita que no está en el TEXTO puede venir de una imagen (no se puede comprobar con código).
AVISO_FUENTE_IMAGEN = "No está en el texto de tu material: si salió de una imagen, compárala con ella"
AVISO_OTRA_RESPUESTA = "Otra lectura da otra respuesta: revisa la clave"
AVISO_AMBIGUA = "Puede tener más de una respuesta defendible: revísala"
# Selección múltiple: la comprobación revisa cada incorrecta como un estudiante que reclama la nota.
AVISO_DEFENDIBLE = "La opción «{opcion}» también se puede defender como correcta: cámbiala o acláralo en el enunciado"
AVISO_CALCULO = "Comprueba el cálculo y el resultado"
AVISO_OPERACION = "La operación da {resultado}: revisa la respuesta"
AVISO_CODIGO_DA = "Al seguir el código da «{resultado}»: revisa la respuesta"
AVISO_SIN_RECURSO = "Pediste {recurso} en esta pregunta y no la trae"
AVISO_REGLA = "Puede que no cumpla lo que pediste: «{regla}»"
AVISO_CODIGO = "El código tiene un error de escritura: revísalo antes de usarlo"
# 3.36: solo llega marcada una respuesta confirmada (cato_comprobar.py)
AVISO_SIN_MARCAR = "Marca tú la respuesta: había elegido «{respuesta}», pero no pude confirmarla ({motivo})"
AVISO_SIN_MARCAR_VARIAS = "Marca tú la respuesta: no pude confirmar la que había elegido ({motivo})"
AVISO_NO_COMPROBADA = "No pude comprobar esta respuesta: revísala"
AVISO_REPETIDA = "Se parece mucho a otra pregunta de la evaluación"
AVISO_PISTA = "Su enunciado dice la respuesta de otra pregunta («{respuesta}»)"
AVISO_CODIGO_CORTADO = "Al código le falta un trozo: {falta}"
AVISO_SIN_MATERIAL = "Sin material, Cato usó su conocimiento: comprueba los datos de cada pregunta."
AVISO_ESCANEADO = "Tu material es un PDF escaneado: no se pudo comprobar cada dato contra el texto."
AVISO_IMAGENES = "Cato leyó {n} {imagenes} de tu material: comprueba lo que salió de ellas, no se puede verificar con el texto."
AVISO_SIN_COMPROBACION = "No se pudo hacer la comprobación de las respuestas: revísalas tú."
# La comprobación dice qué nivel exige DE VERDAD cada pregunta (la etiqueta de la IA que la escribió casi siempre repite
# el plan). Las flojas (distancia clara; entre «comprender» y «aplicar» la comprobación duda) se intentan reescribir
# (cato_crear.rehacer). No se avisa al docente (pedido del usuario, 3-dic-2026): decide él.
_COMO_SE_CONTESTA = {"recordar": "recordando un dato", "comprender": "reconociendo una idea"}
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
    enfoque = [e for e in ENFOQUES if isinstance(d.get("enfoque"), list) and e in d["enfoque"]]
    crudos_rec = d.get("recursos") if isinstance(d.get("recursos"), dict) else {}
    recursos = {r: crudos_rec.get(r) if crudos_rec.get(r) in CANTIDADES_RECURSO else "ninguna" for r in RECURSOS}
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
        "exigencia": d.get("exigencia") if d.get("exigencia") in tuple(EXIGENCIAS) else "equilibrada",
        "temas": _temas_del_encargo(d.get("temas")), "enfoque": enfoque, "recursos": recursos,
        "reglas": _reglas_del_encargo(d.get("reglas")),
        "retroalimentacion": d.get("retroalimentacion") is True,
        "objetivos": _texto(d.get("objetivos"), 3000),
        "duracion": duracion, "detalles": detalles,
        "mc_correctas": {"modo": modo_mc, "cuantas": cuantas_mc or 0},
        "existentes": [e for e in existentes if e],
        "previas": previas,
    }


def _temas_del_encargo(crudos: Any) -> List[Dict[str, Any]]:
    """Los temas que eligió el docente: {nombre, idea, peso: normal|mas, trae: [recursos] o None si lo escribió él}."""
    temas, vistos = [], set()
    for t in crudos if isinstance(crudos, list) else []:
        nombre = _texto(t.get("nombre"), 80) if isinstance(t, dict) else ""
        if not nombre or _norm(nombre) in vistos or len(temas) >= MAX_TEMAS:
            continue
        vistos.add(_norm(nombre))
        trae = t.get("trae")
        temas.append({"nombre": nombre, "idea": _texto(t.get("idea"), 160), "peso": "mas" if t.get("peso") == "mas" else "normal",
                      "trae": [r for r in RECURSOS if r in trae] if isinstance(trae, list) else None})
    return temas


def _reglas_del_encargo(crudas: Any) -> List[Dict[str, Any]]:
    """«Tu toque» ya confirmado: {regla, alcance}. El alcance son claves del código («todas», «problemas», «tipo:…»,
    «recurso:…», «tema:…»), nunca texto que haya que interpretar."""
    reglas = []
    for r in crudas if isinstance(crudas, list) else []:
        regla = _texto(r.get("regla"), 240).rstrip(".") if isinstance(r, dict) else ""
        if regla and len(reglas) < MAX_REGLAS:
            alcance = [_texto(a, 100) for a in r.get("alcance") or [] if isinstance(a, str)] if isinstance(r.get("alcance"), list) else []
            reglas.append({"regla": regla, "alcance": [a for a in alcance if a][:20] or ["todas"]})
    return reglas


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
    # Numéricas solo si se resuelven problemas en un tema con fórmulas; más desarrollo si se pide argumentar.
    calculos = "problemas" in enc["enfoque"] and enc["recursos"]["formula"] != "ninguna"
    opinion = "opinion" in enc["enfoque"]
    # Solo problemas, casos u opinión: casi todo en los tipos donde se resuelve algo (no en emparejar o completar).
    aplicado = bool(enc["enfoque"]) and "teoria" not in enc["enfoque"]
    if enc["modo_tipos"] == "complementar":
        return reparto_complementario(total, enc.get("previas") or {}, calculos, opinion, aplicado)
    return _mezcla(total, calculos, opinion, aplicado)


def reparto_complementario(total: int, previas: Dict[str, int], calculos: bool = False, opinion: bool = False,
                           aplicado: bool = False) -> Dict[str, int]:
    """«Lo que le falta»: la mezcla recomendada para la evaluación ENTERA (las que tiene más las nuevas), menos lo
    que ya tiene de cada tipo; las nuevas se reparten según ese faltante. Si no le falta nada, la mezcla de siempre."""
    ideal = _mezcla(total + sum(previas.values()), calculos, opinion, aplicado)
    faltante = {t: ideal.get(t, 0) - previas.get(t, 0) for t in TIPOS}
    faltante = {t: n for t, n in faltante.items() if n > 0}
    if not faltante:
        return _mezcla(total, calculos, opinion, aplicado)
    reparto = _mayor_resto(total, faltante)
    return {t: reparto[t] for t in TIPOS if reparto.get(t)}


def _mezcla(total: int, calculos: bool, opinion: bool = False, aplicado: bool = False) -> Dict[str, int]:
    # Mezcla recomendada (skill evaluaciones-utp): de todo un poco, numérica si se piden cálculos, y un
    # desarrollo cuando pasa de 10 preguntas (dos desde 30). Con opinión razonada, uno desde 4 y dos desde 12.
    desarrollo = 0 if total <= 10 else (1 if total < 30 else 2)
    if opinion and total >= 4:
        desarrollo = max(desarrollo, 1 if total < 12 else 2)
    resto = total - desarrollo
    if resto <= 5:
        pesos = {"multichoice": 0.6, "truefalse": 0.2, "shortanswer": 0.2, "numerical": 0.2 if calculos else 0}
    elif aplicado:
        pesos = {"multichoice": 0.55, "truefalse": 0.12, "matching": 0.04, "cloze": 0.04, "shortanswer": 0.1,
                 "numerical": 0.25 if calculos else 0}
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
    descripcion, prop = EXIGENCIAS[enc["exigencia"]]
    tramos = _mayor_resto(enc["total"], dict(zip(_TRAMOS, prop)), _TRAMOS)
    return descripcion, {t: tramos.get(t, 0) for t in _TRAMOS}


# La forma de cada pregunta. «Opciones de más» del emparejamiento: respuestas a la derecha que no son pareja de ningún
# concepto (para que la última no salga por descarte); 0 = ninguna.
# Respuestas correctas de la selección múltiple: una sola en cada una, varias en cada una, mezcladas (más o menos la
# mitad con varias) o cuántas con varias (el resto, con una). Cátedra y Moodle admiten varias correctas.
MODOS_MC_CORRECTAS = ("unica", "varias", "mixta", "cuantas")

DETALLES_PREDETERMINADOS = {"mc_opciones": 4, "matching_parejas": 5, "matching_distractores": 1, "cloze_espacios": 3, "ordering_elementos": 5}
LIMITES_DETALLE = {"mc_opciones": (3, 6, "opciones de selección múltiple"), "matching_parejas": (2, 10, "parejas de emparejamiento"),
                   "matching_distractores": (0, 5, "opciones de más del emparejamiento"),
                   "cloze_espacios": (1, 20, "espacios de completar"), "ordering_elementos": (3, 8, "elementos de ordenar")}  # en ordenar es un tope: una secuencia tiene los que tiene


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
    if tipo == "ordering":
        return 0.5 + 0.4 * d["ordering_elementos"]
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


def texto_encargo(enc: Dict[str, Any]) -> str:
    """Lo que vale para toda la evaluación. El tipo, el nivel, la forma, el recurso y las reglas van en cada línea del
    plan (cato_plan.texto_linea)."""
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
                      "el enunciado o en una tabla lo que hace falta para contestarla (los datos, los pasos o las partes del esquema) y en "
                      "`fuente` di de qué imagen sale.")
    if enc["enfoque"]:
        lineas.append("- ENFOQUE: " + "; ".join(ENFOQUES[e] for e in enc["enfoque"]) + ".")
    lineas.append(f"- Exigencia: {EXIGENCIAS[enc['exigencia']][0]}.")
    previas = enc.get("previas") or {}
    if previas:
        ya = sum(previas.values())
        lineas.append(f"- La evaluación YA TIENE {ya} {'pregunta' if ya == 1 else 'preguntas'} ("
                      + "; ".join(f"{n} de {NOMBRE_TIPO[t]}" for t, n in previas.items())
                      + "). Estas son preguntas NUEVAS para agregarle: que la complementen, con ideas que todavía no tiene.")
    if enc.get("duracion"):
        lineas.append(f"- Duración: {enc['duracion']} minutos para contestar toda la evaluación: que el largo de los enunciados y casos quepa en ese tiempo.")
    if enc["objetivos"]:
        lineas.append(f"- Objetivos o competencias que debe medir (cada pregunta apunta a uno): <<<{_delimitado(enc['objetivos'])}>>>")
    if enc["retroalimentacion"]:
        lineas.append("- Retroalimentación: en cada pregunta (salvo desarrollo), dos o tres frases para el estudiante: por qué la respuesta es la correcta y qué confusión revela el error más probable.")
    else:
        lineas.append("- Retroalimentación: no; deja retroalimentacion vacía.")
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
            cache: Optional[CacheDelMaterial] = None, razonamiento: Optional[str] = None) -> dict:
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
                                                     esquema=esquema, max_tokens=GEMINI_MAX_OUTPUT_TOKENS, cache=nombre,
                                                     razonamiento=razonamiento),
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
                            esquema=esquema, max_tokens=GEMINI_MAX_OUTPUT_TOKENS, razonamiento=razonamiento)
    return _llamar_solicitud(solicitud, sum(len(p.texto or "") for p in partes), on_texto, on_retry)


_FORMULA_SOLA = ("formula",)


def _latex_entero(x: Any, campo: str = "") -> Any:
    """«\\frac» y «\\theta» sin su barra doblada llegan como un carácter de control y «rac» o «heta»: se rehacen al recibir,
    antes de que la limpieza de los textos se lleve el carácter. El código no se toca: ahí un tabulador es un tabulador."""
    if isinstance(x, dict):
        return {k: v if k == "codigo" else _latex_entero(v, k) for k, v in x.items()}
    if isinstance(x, list):
        return [_latex_entero(v, campo) for v in x]
    if not isinstance(x, str) or not re.search(r"[\x08\t\n\x0c\r]", x):
        return x
    if campo in _FORMULA_SOLA:                         # todo el campo es una fórmula, sin \\( … \\)
        return schema_adapter._latex("\\(" + x.strip(" ") + "\\)")[2:-2]
    return schema_adapter._latex(x)


def _espera(solicitud: SolicitudIA) -> int:
    """Segundos antes de dar una llamada por colgada y repetirla. Medido: las de Cato tardan como mucho 12 s, pero en una de
    cada treinta Google deja la petición abierta sin contestar (77 y 100 s esperando nada). Con imágenes hay que subirlas."""
    if any(p.texto is None for p in solicitud.partes):
        return GEMINI_REQUEST_TIMEOUT_SECONDS_JSON
    return 45 if solicitud.razonamiento else 120


def _llamar_solicitud(solicitud: SolicitudIA, largo: int, on_texto=None, on_retry=None) -> dict:

    def leer(resultado) -> dict:
        comprobar_finalizacion(resultado)
        datos = json.loads(resultado.text)
        if not isinstance(datos, dict):
            raise ValueError("respuesta sin objeto JSON")
        # Un emoji partido en el JSON («\\ud83d» suelto) no es un carácter: rompía la semilla de la mezcla (500) y no se
        # puede guardar en el XML ni en la base. Se quita al recibir (revisión de la 3.12, prueba al azar).
        datos = _latex_entero(quitar_sustitutos(datos))
        # Un solo dato con el tipo equivocado (un número donde va un texto) hacía perder la evaluación entera.
        return con_la_forma(datos, solicitud.esquema) if solicitud.esquema else datos

    return ia_reintentos.generar_con_reintentos(solicitud, largo, leer, _espera(solicitud), on_texto, on_retry)


def _comprobar_clave() -> None:
    try:
        ia_proveedor.proveedor_actual().comprobar_listo()
    except ia_proveedor.IASinClaveError as exc:
        raise HTTPException(status_code=503, detail=exc.mensaje)
    except ia_proveedor.ErrorConfiguracionIA as exc:
        raise HTTPException(status_code=503, detail=str(exc))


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
# 4. Lo que el código comprueba y arregla en lo que escribe la IA
# ══════════════════════════════════════════════════════════════════════════

def texto_existentes(existentes: List[str]) -> str:
    if not existentes:
        return ""
    return "PREGUNTAS QUE YA TIENE LA EVALUACIÓN (no las repitas):\n" + "\n".join(
        f"- <<<{_delimitado(e)}>>>" for e in existentes)


_DE_RELLENO = frozenset("""para como cual cuales cuando donde desde entre sobre este esta estos estas esos esas cada segun tiene tienen puede
pueden debe deben hace hacer hacia todo toda todos todas otro otra otros otras mismo misma porque aunque mediante durante""".split())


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
        self.raices: Dict[str, List[int]] = {}
        for i, w in enumerate(palabras):
            if len(w) >= 4:
                self.raices.setdefault(w[:6], []).append(i)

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

    def ensena(self, idea: str) -> bool:
        """¿El material habla de esta idea? Más amplio que `contiene`: vale con otras palabras de la misma familia
        («se evapora» / «evaporación»), si las que importan están cerca unas de otras."""
        if self.contiene(idea):
            return True
        raices = sorted({w[:6] for w in _norm(idea).split() if len(w) >= 4 and w not in _DE_RELLENO})
        presentes = [r for r in raices if r in self.raices]
        if not raices or len(presentes) < 0.75 * len(raices):
            return False
        ancla = min(presentes, key=lambda r: len(self.raices[r]))
        for centro in self.raices[ancla]:
            dentro = 0
            for r in presentes:
                pos = self.raices[r]
                k = bisect.bisect_left(pos, centro - 80)
                dentro += k < len(pos) and pos[k] <= centro + 80
            if dentro >= 0.75 * len(raices):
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


def sale_del_material(q: Dict[str, Any], cruda: Dict[str, Any], fuentes: "Fuentes", r: Optional[Dict[str, Any]] = None) -> bool:
    """¿Lo que pregunta sale del material del docente? No hace falta que esté escrito igual (pedido del usuario,
    23-dic-2026): un caso práctico aplica un concepto del material a una situación nueva, que no puede estar en él.
    Se da por buena si hay una frase del material que la respalda; si la otra lectura (`r`), con el material delante,
    dijo qué idea de él hace falta y esa idea está; o, sin ese dato, si el tema que se aplica o la respuesta están."""
    fuente = _texto(cruda.get("fuente"), 1500)
    if fuente and (fuentes.contiene(fuente) or describe_el_caso(fuente, q["data"].get("contexto") or "")):
        return True
    if r is not None and isinstance(r.get("apoyo"), str):
        apoyo = _texto(r["apoyo"], 300)
        if not apoyo:                                      # leyó el material y dice que no enseña lo que hace falta
            return False
        if fuentes.ensena(apoyo):
            return True
    tema = _texto(cruda.get("tema"), 80)
    if not tema or not fuentes.ensena(tema):
        return False
    if q["data"].get("nivel") in NIVELES[2:]:
        return True
    listas = [cruda.get("opciones")] + [h.get("opciones") for h in cruda.get("huecos") or [] if isinstance(h, dict)]
    claves = [str(o.get("texto") or "") for lista in listas for o in lista or [] if isinstance(o, dict) and o.get("correcta") is True]
    claves += [str(x) for x in cruda.get("items_izquierda") or []] + _elementos(cruda) + [_texto(cruda.get("respuesta_texto"), 200)]
    claves = [x for x in claves if x.strip() and x not in ("Verdadero", "Falso")]
    return bool(claves) and sum(fuentes.ensena(x) for x in claves) >= 0.6 * len(claves)


def _elementos(q: Dict[str, Any]) -> List[str]:
    """Los elementos de una pregunta de ordenar en su orden CORRECTO: como los escribe la IA (textos) o ya preparados, con su lugar."""
    crudos = [x for x in q.get("elementos") or [] if isinstance(x, (str, dict))] if q.get("tipo") == "ordering" else []
    return [x["texto"] if isinstance(x, dict) else x for x in sorted(crudos, key=lambda x: x.get("lugar") or 0 if isinstance(x, dict) else 0)]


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
    elif tipo == "ordering":                          # la IA los escribe en su orden correcto: nunca se muestran así
        textos = _elementos(q)
        como = ordenar.para_mostrar(range(len(textos)), range(len(textos)), azar)
        q["elementos"] = [{"letra_original": "", "texto": textos[i], "lugar": i + 1} for i in como]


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
        for h in (q.get("huecos") or []) if q.get("tipo") == "cloze" else []:
            llenas = [o for o in h.get("opciones") or [] if str(o.get("texto") or "").strip()]
            vacias = sorted((o for o in h.get("opciones") or [] if not str(o.get("texto") or "").strip()), key=lambda o: not o.get("correcta"))
            if vacias and (len(llenas) < 2 or vacias[0].get("correcta")):          # «_idrógeno»: con «h» o sin nada
                vacias[0]["texto"] = "—"
                llenas.append(vacias[0])
            h["opciones"] = llenas
        unica = q.get("tipo") == "multichoice" and _mezclable(q) and sum(1 for o in q.get("opciones") or [] if o.get("correcta")) == 1
        _mezclar(q, siguiente(len(q["opciones"])) if unica and q.get("opciones") else None)
        preguntas.append(q)
    return {"es_examen": True, "preguntas": preguntas}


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
# «Ninguna frase tiene error» o «Todos son iguales» contestan cuántos: no son un absoluto que delate.
_CUANTOS = re.compile(r"^\s*(?:ning[uú]n[oa]?|todos|todas)(?!\w)", re.I)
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
    if largo < 16 and max(largos) < 40:
        pass                                     # «15 m», «Falso», «Ningún valor»: en algo tan corto el largo no delata
    elif largo > 1.05 * max(largos):
        pistas.append("larga")
    elif largo < 0.95 * min(largos):            # al corregir lo largo, Gemini a veces se pasa al otro extremo
        pistas.append("corta")
    if not _ABSOLUTOS.search(str(correcta["texto"])) and any(_ABSOLUTOS.search(_CUANTOS.sub("", str(o["texto"]))) for o in incorrectas):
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


def aplicar_equilibrio(payload: Dict[str, Any], datos: Dict[str, Any], elegidas: Any = None) -> int:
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
        correcta = huella_opcion(next(o["texto"] for o in q["opciones"] if o.get("correcta")))
        # Si lo único que delataba era un «siempre», las demás incorrectas ya estaban bien: no se tocan.
        if isinstance(elegidas, dict) and elegidas.get(q.get("orden")) == ["absolutos"] and len(nuevas) == len(incorrectas):
            nuevas = [n if _ABSOLUTOS.search(o["texto"]) else o["texto"] for n, o in zip(nuevas, incorrectas)]
        normas = [huella_opcion(x) for x in nuevas]
        if (len(nuevas) != len(incorrectas) or not all(x.strip() for x in nuevas) or len(set(normas)) != len(normas)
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
        for p in q["parejas"]:
            p["izquierda"], p["derecha"] = _entero(p.get("izquierda")), _entero(p.get("derecha"))
        q["parejas"] = [p for p in q["parejas"] if p["izquierda"] is not None and p["derecha"] is not None]
        parejas_desde_uno(q)
        valor = q.get("elementos") if q.get("tipo") == "ordering" else None
        textos = [" ".join(str(x).split()) if "`" not in str(x) else str(x).strip() for x in valor if isinstance(x, (str, int, float))] if isinstance(valor, list) else []
        q["elementos"] = _sin_numeros_delante([x for x in textos if x])[:ordenar.MAX_ELEMENTOS]


_NUMERO_DELANTE = re.compile(r"^(?:(?:paso|etapa|fase)\s{1,3})?(\d{1,2})\s?[.):\-–]\s{1,3}(?=\S)", re.I)


def _sin_numeros_delante(textos: List[str]) -> List[str]:
    """«1. Mezclar», «Paso 2: hornear»: el número diría el orden. Solo si todos lo llevan y van en fila."""
    hallados = [_NUMERO_DELANTE.match(t) for t in textos]
    if not textos or not all(hallados) or [int(m.group(1)) for m in hallados] != list(range(1, len(textos) + 1)):
        return textos
    return [t[m.end():][:1].upper() + t[m.end():][1:] for t, m in zip(textos, hallados)]


# ── Las partes de la pregunta: el código arma el formato ────────────────────
# La IA entrega la tabla en filas, el código en líneas y la fórmula aparte; aquí se escriben con las marcas que el editor
# entiende (formato_documento.de_la_ia). Todo lo que viene después trabaja con un enunciado normal.

_ABRE_FORMULA = re.compile(r"\A(?:\\\(|\\\[|\$\$?|```(?:latex|math)?)")
_CIERRA_FORMULA = re.compile(r"(?:\\\)|\\\]|\$\$?|```)[.,;]?\Z")


def _limpiar_formula(x: Any) -> str:
    t = _texto(x, 600).replace("\n", " ")
    t = _CIERRA_FORMULA.sub("", _ABRE_FORMULA.sub("", t.strip()).strip()).strip()
    # Con delimitadores por dentro («a \) y \( b») no es UNA fórmula: se deja como texto con sus fórmulas.
    return t


def _limpiar_tabla(x: Any) -> List[List[str]]:
    filas = [[re.sub(r"\s+", " ", _texto(c, 300)) for c in f if isinstance(c, (str, int, float))] if isinstance(f, list) else []
             for f in (x if isinstance(x, list) else [])]
    filas = [f for f in filas if any(f) and not all(re.fullmatch(r":?-{2,}:?", c) for c in f)]
    if not filas:
        return []
    ancho = max(len(f) for f in filas)
    while ancho > 1 and all(len(f) < ancho or not f[ancho - 1] for f in filas):     # una última columna vacía
        ancho -= 1
    return [f[:ancho] for f in filas]


def tabla_rota(filas: List[List[str]]) -> bool:
    return bool(filas) and (len(filas) < 2 or len(filas) > texto_rico.MAX_FILAS or not 2 <= len(filas[0]) <= texto_rico.MAX_COLUMNAS
                            or any(len(f) != len(filas[0]) for f in filas))


def _saltos_en_su_texto(linea: str) -> str:
    """`print("a\\nb")` con la barra sin doblar llega con un salto de verdad dentro de las comillas, y el programa quedaba
    partido: dentro de un texto entre comillas simples o dobles, el salto y el tabulador se vuelven a escribir."""
    if not re.search(r"[\n\t]", linea) or '"""' in linea or "\'\'\'" in linea:
        return linea
    salida, abre = [], ""
    for i, c in enumerate(linea):
        if abre and c in "\n\t":
            # Una comilla que no se cierra más adelante no abre un texto («# don't»).
            salida.append({"\n": "\\n", "\t": "\\t"}[c])
            continue
        if c in "\"'" and linea[i - 1:i] != "\\":
            if abre == c:
                abre = ""
            elif not abre and re.search(r"(?<!\\)" + c, linea[i + 1:]):
                abre = c
        salida.append(c)
    return "".join(salida)


def _limpiar_codigo(x: Any) -> List[str]:
    lineas: List[str] = []
    for v in x if isinstance(x, list) else []:
        if isinstance(v, str):
            lineas += _saltos_en_su_texto(quitar_sustitutos(v).replace("\r", "")).replace("\t", "    ").split("\n")
    lineas = [ln.rstrip()[:300] for ln in lineas if not re.match(r"^\s*```", ln)][:80]
    while lineas and not lineas[0].strip():
        lineas.pop(0)
    while lineas and not lineas[-1].strip():
        lineas.pop()
    margen = min((len(ln) - len(ln.lstrip()) for ln in lineas if ln.strip()), default=0)
    return [ln[margen:] for ln in lineas]


def _sin_espacios(t: str) -> str:
    return re.sub(r"\s|\\[,;! ]|\\left|\\right|[{}]", "", t)


# Lo que la IA escribe por llenar el campo y no pregunta nada.
_PREGUNTA_VACIA = re.compile(
    r"[¿(]? ?(?:(?:indi(?:ca|que)|se[ñn]al[ae]|di(?:ga)?|respond[ae]|marca|marque|state|indicate) )?(?:(?:si|whether|if) (?:es |la afirmaci[oó]n es |the statement is )?)?"
    r"(?:verdader[oa]|fals[oa]|true|false"              # la respuesta, escrita debajo del enunciado
    r"|(?:es |is it )?(?:verdader[oa] (?:o|y) fals[oa]|true or false)(?: ?: ?(?:esta|la) afirmaci[oó]n\b[^.?\n]{0,120}\b(?:correct|verdader|ciert)a)?"
    r"|cu[aá]l es la (?:relaci[oó]n|correspondencia) correcta|relacion[ae] (?:las|ambas|los) \w{1,30}|empareja (?:las|los|cada) \w{1,30}|match the \w{1,30}"
    r"|completa(?:r)? (?:los|cada) (?:espacios?|huecos?)(?: en blanco)?|complete the (?:sentence|text|paragraph|blanks?)|fill in the blanks?) ?[?).:]{0,3}", re.I)


def _sin_repetir(texto: str, codigo: List[str], tabla: List[List[str]]) -> str:
    """El enunciado sin el programa o la tabla que además van en su campo («Analiza el código: x = 1; print(x).»). Medido
    con Gemini real: pasaba en 7 de 20 preguntas de programación."""
    utiles = [ln.strip() for ln in codigo if ln.strip()]
    patrones = []
    if len(utiles) > 1:                                    # de una sola línea puede ser lo que se pregunta («¿Qué hace print(x)?»)
        patrones.append(r"[\s;]{0,60}".join(r"\s{0,20}".join(map(re.escape, ln.split())) for ln in utiles) + r"[;\s]{0,10}")
    celdas = [c for f in tabla for c in f if c]
    if "|" in texto and len(celdas) >= 4:                  # las celdas seguidas, con su unidad o sin ella («10cm | 60. 20cm | 35»)
        patrones.append(r"[\W_]{0,8}(?:[a-z%°]{1,4}[\W_]{1,8})?".join(map(re.escape, celdas)))
    for p in patrones:
        m = re.search(r"[`'\"«“]{0,3}" + p + r"[`'\"»”]{0,3}", texto)
        if not m or "```" in texto:
            continue
        antes, despues = texto[:m.start()].rstrip(), texto[m.end():].lstrip()
        despues = re.sub(r"^[.;,:]\s*", "", despues)
        if len(re.findall(r"\w+", antes)) < 2:              # el enunciado empezaba por el código
            texto = despues
            continue
        antes = antes.rstrip(" .:;,")
        texto = f"{antes}. {despues[:1].upper()}{despues[1:]}" if despues else f"{antes}:"
    return texto


_ORDENA = re.compile(r"\W{0,3}(?:ordena|ordene|organiza|coloca en orden|pon en orden)\b")
_CRITERIO = re.compile(r"\b(?:de (?:menor|mayor|mas|menos) a |desde\b|del? (?:mas|menos|primer|ultim)|cronologic|hasta\b)")
_FELICITA = re.compile(r"^[¡\s]*(?:muy bien|correcto|incorrecto|exacto|correct|incorrect|well done|right|wrong)\s?[.:!]+\s*(?=\S)", re.I)


def armar_partes(q: Dict[str, Any]) -> Dict[str, Any]:
    """Junta enunciado, fórmula, tabla, código y pregunta en `enunciado` (en un caso, el recurso va con el enunciado
    compartido: es de todas sus preguntas). Deja en `_recursos` lo que de verdad lleva y quita los campos sueltos."""
    formula, tabla = _limpiar_formula(q.pop("formula", "")), _limpiar_tabla(q.pop("tabla", []))
    codigo, pregunta = _limpiar_codigo(q.pop("codigo", [])), _texto(q.pop("pregunta", ""), 2000)
    enunciado = _sin_repetir(str(q.get("enunciado") or "").strip(), codigo, tabla)
    compartido = _sin_repetir(str(q.get("enunciado_compartido") or "").strip(), codigo, tabla)
    recursos: Dict[str, Any] = {}
    piezas: List[str] = []
    todo = f"{compartido}\n{enunciado}\n{pregunta}"
    if formula:
        recursos["formula"] = formula
        reaccion = formula_ia.formula_quimica(formula)
        if reaccion:                                                   # «2H2 + O2 = 2H2O»: una reacción, no una igualdad
            compartido, enunciado, pregunta = (formula_ia.reacciones(x)[0] for x in (compartido, enunciado, pregunta))
            todo, formula = f"{compartido}\n{enunciado}\n{pregunta}", reaccion
        else:
            formula = formula_ia.arreglar(formula)
        escrita = en_matematicas(formula)              # «d = sqrt(…)» en el enunciado y «d = \\sqrt{…}» aparte: es la misma
        if _sin_espacios(formula) not in _sin_espacios(todo) and not (len(escrita) > 4 and escrita in en_matematicas(todo)):
            # «v_0 * t»: en una fórmula, el producto es un punto.
            # El espacio de delante solo se toma desde su comienzo: así miles de espacios seguidos no la hacen lenta.
            producto = re.sub(r"(?:(?<![\s^_])\s+|(?<![\^_]))\*\s*(?!\})", r" \\cdot ", formula)
            piezas.append(producto if "\\(" in formula else f"\\({producto}\\)")
    elif re.search(r"\\\(.{0,400}?[=^_\\]", todo):
        recursos["formula"] = "enunciado"
    if tabla:
        recursos["tabla"] = tabla
        if tabla_rota(tabla):                                          # no se puede dibujar: que no se pierdan los datos
            piezas += [" · ".join(c for c in f if c) for f in tabla]
        else:
            piezas.append("\n".join(formato_documento.filas_en_texto([[envolver(c) or "" for c in f] for f in tabla])))
    if codigo:
        recursos["codigo"] = codigo
        piezas.append("```\n" + "\n".join(codigo) + "\n```")
    if pregunta and _norm(pregunta) in _norm(enunciado):
        pregunta = ""
    # «¿Cuál es la máscara necesaria?» al final del enunciado y «¿Cuál es la máscara correcta?» en la pregunta: queda una.
    final = re.search(r"(?<=[.:\n])\s{0,3}¿[^?¿\n]{8,300}\?$", enunciado[-400:]) if pregunta.endswith("?") else None
    if final:
        suyas, otras = set(_norm(final.group(0)).split()), set(_norm(pregunta).split())
        if len(suyas & otras) >= 0.7 * len(suyas | otras):
            enunciado = enunciado[:len(enunciado) - len(final.group(0))].rstrip()
    if q.get("tipo") == "ordering" and pregunta and enunciado and not piezas and _ORDENA.match(_norm(enunciado)) and _ORDENA.match(_norm(pregunta)):
        # La instrucción dos veces: queda la que dice con qué criterio, y si las dos lo dicen, la primera.
        enunciado, pregunta = (pregunta if _CRITERIO.search(_norm(pregunta)) and not _CRITERIO.search(_norm(enunciado)) else enunciado), ""
    if q.get("tipo") in ("truefalse", "matching", "cloze") and enunciado and _PREGUNTA_VACIA.fullmatch(" ".join(pregunta.split())):
        pregunta = ""
    if q.get("tipo") == "truefalse" and re.fullmatch(r"[¿\s]*(?:es|son|ser[ií]a|resulta)\b[^?]{0,80}(?:verdader|fals|correct|ciert)[^?]{0,60}\?", pregunta, re.I):
        pregunta = ""                                  # «¿Es verdadera la afirmación anterior?»: ya se sabe
    if q.get("tipo") == "truefalse" and enunciado and re.fullmatch(
            r"(?:la|esta) (?:afirmaci[oó]n|frase|oraci[oó]n)(?: anterior)? es ?(?::|\.{3}|…|(?:verdadera|correcta|cierta)(?: o (?:falsa|incorrecta))?\.?)", pregunta, re.I):
        pregunta = ""                                  # «es falsa» se queda: cambia la respuesta
    if compartido:
        q["enunciado_compartido"] = "\n".join([compartido] + piezas)
        piezas = []
    if q.get("tipo") == "cloze":
        partes = piezas + [enunciado, pregunta]        # el texto con espacios va después de los datos
    else:
        partes = [enunciado] + piezas + [pregunta]
    q["enunciado"] = "\n".join(x for x in partes if x)
    q["_recursos"] = recursos
    # Moodle la muestra a todos, también a quien falló: no puede empezar por «¡Correcto!».
    retro = _FELICITA.sub("", str(q.get("retroalimentacion") or "").strip())
    q["retroalimentacion"] = retro[:1].upper() + retro[1:]
    limpiar_numero(q)
    return q


_PARECE_PYTHON = re.compile(r"^[ \t]*(?:def |for |while |if |elif |else|print\(|import |from |class )", re.M)


_PIDE_EL_ERROR = re.compile(r"\berror(?:es)?\b|\bfallas?\b|\bfallos?\b|incorrect|corrig|corregi|arregl|complet|falta|sintaxis|indenta|sangr[ií]a|\bbug|"
                            r"no (?:funciona|corre|compila|se ejecuta)|\bfix", re.I)


def codigo_roto(q: Dict[str, Any]) -> bool:
    """El código de la pregunta no se puede ejecutar y no es a propósito («¿Qué error tiene este código?»)."""
    codigo = (q.get("_recursos") or {}).get("codigo") or []
    if not codigo or not codigo_mal_escrito(codigo):
        return False
    fuera = re.sub(r"```.*?```", " ", f"{q.get('enunciado_compartido') or ''}\n{q.get('enunciado') or ''}"[:12000], flags=re.S)
    return not _PIDE_EL_ERROR.search(fuera)


_ES_SU_TEMA = re.compile(r"infinit|no termina|nunca termina|se detien|sin fin|qu[eé] (?:hace falta|instrucci|l[ií]nea|condici|debe ir)", re.I)


# «Tras completar esta inserción» o «una pasada completa» no piden completar el código (así se colaron dos a medias).
_PIDE_ARREGLARLO = re.compile(r"\berror(?:es)?\b|\bfallas?\b|\bfallos?\b|corrig|corregi|arregl|\bfaltan?\b|sintaxis|indenta|sangr[ií]a|\bbug|"
                              r"no (?:funciona|corre|compila|se ejecuta)|\bfix|c[oó]digo (?:es )?incorrect|"
                              r"\bcomplet(?:a|e|ar) (?:el|la|este|esta|los|las) (?:siguiente )?(?:c[oó]digo|programa|pseudoc|algoritmo|funci|instrucci|l[ií]nea|espacio|ciclo|bucle)", re.I)


def codigo_cortado(q: Dict[str, Any]) -> Optional[str]:
    """Al código de la pregunta le falta un trozo (un ciclo sin cuerpo, un «mientras» que nunca termina) y no es eso lo que se
    pregunta: qué le falta. Medido con Gemini real: pasa sobre todo con pseudocódigo, que `codigo_roto` no lee."""
    codigo = (q.get("_recursos") or {}).get("codigo") or []
    falta = pseudocodigo.cortado(codigo) if codigo else None
    if falta is None:
        return None
    fuera = re.sub(r"```.*?```", " ", f"{q.get('enunciado_compartido') or ''}\n{q.get('enunciado') or ''}"[:12000], flags=re.S)
    return None if _PIDE_ARREGLARLO.search(fuera) or _ES_SU_TEMA.search(fuera) else falta


def pide_dos_cosas(q: Dict[str, Any]) -> bool:
    """«¿Qué hace en esta vuelta? ¿Cómo queda la lista?»: dos preguntas seguidas y una sola respuesta que marcar."""
    if q.get("tipo") not in ("multichoice", "shortanswer", "numerical"):
        return False
    texto = re.sub(r"```.*?```", " ", str(q.get("enunciado") or "")[-6000:], flags=re.S)
    return bool(re.search(r"¿[^?¿]{12,300}\?\s{0,5}(?:[YyEe],? )?¿[^?¿]{8,300}\?", texto))


def codigo_mal_escrito(codigo: List[str]) -> bool:
    """¿Es Python y no se puede leer (sangría perdida, paréntesis sin cerrar)? Solo se analiza: nunca se ejecuta."""
    texto = "\n".join(codigo)
    if (not _PARECE_PYTHON.search(texto) or re.search(r"[{};]\s*$|_{3,}|\.\.\.|…|\[[A-Z]\]|^[ \t]*(?:#include|using |public |>>>)", texto, re.M)
            or not re.search(r":\s*(?:#.*)?$|print\(", texto, re.M) or len(texto) > 6000):
        return False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ast.parse(texto)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return True
    return False


def _numero(texto: Any) -> Optional[float]:
    """El número de una respuesta numérica, como lo lee Moodle («1,5» es 1,5); None si no es un número."""
    t = re.sub(r"\s", "", str(texto or "")).replace("\u2212", "-")
    if re.fullmatch(r"-?\d+,\d+", t):
        t = t.replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _da(q: Dict[str, Any], valor: float) -> Optional[bool]:
    """¿La respuesta de la pregunta es ese valor? None si no hay con qué comparar."""
    tipo = q.get("tipo")
    if tipo in ("numerical", "shortanswer"):
        texto = str(q.get("respuesta_texto") or "")
        escrito = _numero(texto)
        return None if escrito is None else calculo_seguro.es_ese_resultado(valor, escrito, calculo_seguro.decimales(texto))
    if tipo != "multichoice":
        return None
    correctas = [str(o.get("texto") or "") for o in q.get("opciones") or [] if o.get("correcta")]
    # Solo si la opción ES la cantidad («16 cm», «S/ 4.50»): en una frase, el número puede ser otro dato.
    if len(correctas) != 1 or len(re.findall(r"[^\W\d_]{2,}", re.sub(r"\\[a-z]+", "", correctas[0]))) > 2:
        return None
    fraccion = re.search(r"(-?) {0,3}(?:\\d?frac\{(-?\d{1,9})\}\{(\d{1,9})\}|(\d{1,9}) {0,3}/ {0,3}(\d{1,9}))", correctas[0].replace("\u2212", "-"))
    if fraccion:                                       # «-3/4» es -0,75
        signo, a, b, c, d = fraccion.groups()
        abajo = int(b or d)
        if abajo and abs(int(a or c) / abajo * (-1 if signo else 1) - valor) < 1e-6 * max(1.0, abs(valor)):
            return True
    return calculo_seguro.resultado_en(valor, correctas[0])


def valor_de_la_operacion(q: Dict[str, Any]) -> Optional[float]:
    """Lo que da la operación. Si se puede leer de varias formas («log», «15 % 200»), la que da la respuesta."""
    valores, _ = calculo_seguro.posibles(q.get("operacion"))
    return next((v for v in valores if len(valores) > 1 and _da(q, v)), valores[0] if valores else None)


def operacion_no_cuadra(q: Dict[str, Any]) -> Optional[str]:
    """El resultado de la operación si la respuesta dice otra cosa (numérica, respuesta corta que es un número o una
    opción que es una cantidad); None si cuadra, si no hay con qué comparar o si la operación se puede leer de dos formas."""
    valores, duda = calculo_seguro.posibles(q.get("operacion"))
    if not valores or duda or _da(q, valores[0]) is not False:
        return None
    return calculo_seguro.como_texto(valores[0], max(2, calculo_seguro.decimales(str(q.get("respuesta_texto") or ""))) if q.get("tipo") != "multichoice" else 2)


def limpiar_numero(q: Dict[str, Any]) -> None:
    """«250 USD», «≈ 3.5», «25 %» o «1,500»: la respuesta de una numérica es solo el número, como lo lee Moodle. Se deja
    escrito así cuando no hay duda de cuál es; si la hay, queda como vino y se avisa."""
    texto = str(q.get("respuesta_texto") or "").strip()
    if q.get("tipo") != "numerical" or not texto:
        return
    valores, _ = calculo_seguro.posibles(q.get("operacion"))
    miles = calculo_seguro.lecturas(texto)
    if len(miles) > 1:                                 # «1,500»: la operación dice si son mil quinientos
        if any(abs(v - miles[1]) < 0.5 for v in valores):
            q["respuesta_texto"] = calculo_seguro.como_texto(miles[1], 0)
        return
    if miles:
        if _numero(texto) is None or "+" in texto[:1]:  # «1.500,50»
            q["respuesta_texto"] = calculo_seguro.como_texto(miles[0], 10)
        return
    numeros = calculo_seguro.numeros_en(re.sub(r"(?<=\d)(?=[^\W\d_]{1,12}(?!\w)|[%°])", " ", re.sub(r"[²³]", "", texto)))
    if len(numeros) != 1 or re.search(r"\d\s*[/^*]|\d\s*(?:x|×|·)\s*\d|[eE]\d", texto) or len(texto) > 40:
        return
    leido = calculo_seguro.lecturas(numeros[0])
    if len(leido) == 1:
        q["respuesta_texto"] = calculo_seguro.como_texto(leido[0], 10)


def resultado_del_codigo(q: Dict[str, Any]) -> Optional[str]:
    """Lo que de verdad da el código de la pregunta (Python o pseudocódigo), si se puede seguir y se pregunta eso; si no, None."""
    codigo = (q.get("_recursos") or {}).get("codigo")
    if not codigo or q.get("tipo") not in ("multichoice", "shortanswer", "numerical"):
        return None
    ultimo = re.sub(r"```.*?```", " ", str(q.get("enunciado") or "")[-6000:], flags=re.S).strip()
    preguntas = re.findall(r"¿[^?]{1,400}\?", ultimo)
    pregunta = preguntas[-1] if preguntas else ultimo[-300:]
    da = traza_codigo.lo_que_da(codigo, pregunta)
    return da if da is not None else traza_codigo.lo_que_da(codigo, pregunta, pseudocodigo.seguir)


def codigo_no_cuadra(q: Dict[str, Any]) -> Optional[str]:
    """Lo que da el código si la respuesta dice otra cosa; None si cuadra o no se puede saber."""
    da = resultado_del_codigo(q)
    if da is None:
        return None
    if q["tipo"] == "multichoice":
        opciones = q.get("opciones") or []
        correctas = [o for o in opciones if o.get("correcta")]
        if len(correctas) != 1 or any(traza_codigo.es_lo_mismo(da, o.get("texto")) for o in correctas):
            return None
        # Si ninguna opción se parece a un resultado (frases), no hay con qué comparar.
        if not any(traza_codigo.es_lo_mismo(da, o.get("texto")) for o in opciones) and any(len(_norm(o.get("texto")).split()) > 6 for o in opciones):
            return None
        return da
    return None if traza_codigo.es_lo_mismo(da, q.get("respuesta_texto")) else da


def responder_con_el_codigo(q: Dict[str, Any]) -> bool:
    """Si después de corregir la respuesta sigue sin ser lo que da el código, se pone la que da: aquí no hay duda."""
    da = codigo_no_cuadra(q)
    if da is None:
        return False
    if q["tipo"] == "multichoice":
        buenas = [o for o in q["opciones"] if traza_codigo.es_lo_mismo(da, o.get("texto"))]
        if len(buenas) != 1:
            return False
        for o in q["opciones"]:
            o["correcta"] = o is buenas[0]
    elif "\n" in da:
        return False
    else:
        q["respuesta_texto"] = da
    q["retroalimentacion"] = ""                       # explicaba la respuesta equivocada
    return True


_YA_REDONDEA = re.compile(r"redonde|decimal|aproxima|cifras|round", re.I)


def decir_redondeo(q: Dict[str, Any], idioma: str) -> bool:
    """Una numérica con decimales tiene que decir a cuántos se redondea: Moodle compara el número exacto."""
    texto = str(q.get("respuesta_texto") or "").strip()
    n = calculo_seguro.decimales(texto)
    valor = _numero(texto)
    if q.get("tipo") != "numerical" or not n or valor is None or _YA_REDONDEA.search(str(q.get("enunciado") or "")):
        return False
    exacto = valor_de_la_operacion(q)
    if n <= 2 and exacto is None or exacto is not None and n <= 6 and abs(exacto - valor) < 1e-9:
        return False                                  # 0,25 y 0,0625 son exactos: no hay nada que redondear
    if not idioma.lower().startswith("espa"):
        return False
    # Dos decimales, o los que hagan falta para que un número pequeño no se quede en cero (0,00231 → 0,0023).
    n = min(n, max(2, 1 - math.floor(math.log10(abs(valor)))) if valor else 2, 10)
    if exacto is not None and not calculo_seguro.es_ese_resultado(exacto, valor, calculo_seguro.decimales(texto)):
        exacto = None
    q["respuesta_texto"] = calculo_seguro.como_texto(exacto if exacto is not None else valor, n)
    cuantos = {1: "un decimal", 2: "dos decimales", 3: "tres decimales", 4: "cuatro decimales", 5: "cinco decimales"}.get(n, f"{n} decimales")
    q["enunciado"] = f"{str(q['enunciado']).rstrip()} Redondea a {cuantos}."
    return True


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
        elif q.get("tipo") == "ordering" and len(q.get("elementos") or []) > detalles["ordering_elementos"]:
            q["elementos"] = q["elementos"][:detalles["ordering_elementos"]]      # los demás siguen en su orden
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


_DE_ORTOGRAFIA = re.compile(r"ortogr[aá]f|\btildes?\b|\bacent[uoa]|(?:bien|mal|correctamente|incorrectamente) escrit|escrit[ao]s? (?:correcta|bien|mal|incorrecta)|"
                            r"se escriben?\b|may[uú]scul|(?:agud|llan|esdr[uú]jul|diacr[ií]tic)[ao]s?\b", re.I)


def es_de_ortografia(q: Dict[str, Any]) -> bool:
    """¿La pregunta trata de cómo se escriben las palabras? Ahí «cancion» sin tilde es la opción incorrecta, y corregirla
    dejaba la pregunta con dos opciones iguales. También si dos opciones solo se distinguen por una tilde («publico» y «publicó»)."""
    if _DE_ORTOGRAFIA.search(f"{q.get('enunciado_compartido') or ''} {q.get('enunciado') or ''}"[:12000]):
        return True
    listas = [q.get("opciones")] + [h.get("opciones") for h in q.get("huecos") or [] if isinstance(h, dict)]
    for lista in listas:
        textos = {str(o.get("texto") or "").strip().lower() for o in lista or [] if isinstance(o, dict)} - {""}
        if len({_sin_marcas(x) for x in textos}) < len(textos):
            return True
    return False


def palabra_sin_tilde(q: Dict[str, Any]) -> Optional[str]:
    """Una palabra a la que le falta la tilde en lo que ve el estudiante (enunciado, opciones, parejas, espacios), o None."""
    if es_de_ortografia(q):
        return None
    partes = [q.get("enunciado"), q.get("enunciado_compartido"), q.get("respuesta_texto")]
    partes += [o.get("texto") for o in q.get("opciones") or [] if isinstance(o, dict)]
    partes += list(q.get("items_izquierda") or []) + list(q.get("items_derecha") or []) + _elementos(q)
    for h in q.get("huecos") or []:
        partes += [o.get("texto") for o in h.get("opciones") or [] if isinstance(o, dict)] if isinstance(h, dict) else []
    texto = " ".join(str(x) for x in partes if isinstance(x, str))
    # Los nombres de un programa no llevan tildes («accion = 2»), ni en el código ni cuando la pregunta los menciona.
    nombres = set(re.findall(r"[^\W\d]\w*", " ".join((q.get("_recursos") or {}).get("codigo") or []))) if q.get("_recursos") else set()
    if nombres:
        texto = re.sub(r"[^\W\d]\w*", lambda m: " " if m.group(0) in nombres else m.group(0), texto)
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
    for lado, letra in (("items_izquierda", "i"), ("items_derecha", "d"), ("elementos", "e")):
        lista = q.get(lado)
        for i, x in enumerate(lista if isinstance(lista, list) else []):
            if isinstance(x, str):
                sitios.append((f"{o}.{letra}{i}", lista, i))
            elif isinstance(x, dict) and isinstance(x.get("texto"), str):
                sitios.append((f"{o}.{letra}{i}", x, "texto"))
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
        for i, c, k in _textos_de(q):
            c[k] = formula_ia.ordenes_sueltas(c[k], not _SIN_LATEX.search(i))
        formula_ia.quimica(q, [x for x in _textos_de(q) if not _SIN_LATEX.search(x[0])])
        for i, contenedor, clave in _textos_de(q):
            if _SIN_LATEX.search(i):
                continue
            nuevo = envolver(contenedor[clave])
            if nuevo != contenedor[clave]:
                contenedor[clave] = nuevo
                cambiados += 1
        elementos = [e for e in q.get("elementos") or [] if isinstance(e, dict) and isinstance(e.get("texto"), str)]
        for e in elementos:                              # «4.2 \\times 10^{-4}» sin \\( \\): un elemento que es todo él un valor en LaTeX
            if "\\" in e["texto"] and "\\(" not in e["texto"] and "`" not in e["texto"] and _valor_de_elemento(e["texto"]) is not None:
                e["texto"] = f"\\({e['texto'].strip()}\\)"
                cambiados += 1
        opciones = [o for o in q.get("opciones") or [] if isinstance(o, dict) and isinstance(o.get("texto"), str)] + elementos
        if any(re.fullmatch(r"\\\(.{1,600}\\\)", o["texto"].strip(), re.S) for o in opciones):        # todas con la misma letra
            for o in opciones:
                nuevo = None if "\\(" in o["texto"] or "`" in o["texto"] else expresion(o["texto"])
                if nuevo:
                    o["texto"] = nuevo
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
        if es_de_ortografia(q):
            continue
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


def _es_una_alternativa(respuesta: str, enunciado: str) -> bool:
    """«Escribe el signo (positivo o negativo)»: nombra las dos posibilidades, no dice la respuesta."""
    r = re.escape(respuesta)
    return bool(re.search(rf"\w o {r}(?!\w)|(?<!\w){r} o \w", enunciado))


# «Name the two energy carriers» → «ATP and NADPH»: Moodle compara letra por letra y «NADPH and ATP» saldría mal.
_PIDE_VARIAS = re.compile(r"\b(?:dos|tres|cuatro|ambos|ambas|two|three|four|both)\b|\bcu[aá]les son\b|\bwhat are\b", re.I)
_LISTA = re.compile(r"\w\s*(?:,|/|&|\+|\by\b|\be\b|\band\b)\s*\w", re.I)


_NO_ES_UN_DATO = re.compile(r"\b(?:ningun[oa]?|ambos|ambas|todos|todas|no|igual(?:es)?|mism[oa]s?|dos|none|both|all|neither|same|equal|cannot|not)\b")


def _se_nota_cual_es(q: Dict[str, Any], opciones: List[Dict[str, Any]]) -> List[str]:
    """Medido con Gemini real: «El Sistema D» entre las opciones de una tabla con A, B y C; o la oración bien puntuada, igual
    en el enunciado («¿cómo se puntúa «…»?») y en la opción correcta."""
    avisos = []
    correcta = next(str(o["texto"]).strip() for o in opciones if o.get("correcta"))
    malas = [str(o["texto"]).strip() for o in opciones if not o.get("correcta")]
    enunciado = " ".join(str(q.get("enunciado") or "").split()).lower()
    dentro = lambda t: " ".join(t.split()).lower().rstrip(".") in enunciado  # noqa: E731
    if len(correcta.split()) >= 5 and dentro(correcta) and not any(dentro(m) for m in malas):
        avisos.append("El enunciado ya contiene la respuesta")
    filas = ((q.get("_recursos") or {}).get("tabla") or [])[1:]
    nombres = {_norm(f[0]) for f in filas if f and _norm(f[0]) and _numero(f[0]) is None}
    if len(nombres) > 1:
        habla = lambda t: any(re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", _norm(t)) for n in nombres)  # noqa: E731
        sobran = [m for m in malas if not habla(m) and len(m.split()) <= 3 and _numero(m) is None and not _NO_ES_UN_DATO.search(_norm(m))]
        if habla(correcta) and len(correcta.split()) <= 3 and len(malas) > len(sobran) > 0:
            avisos.append(f"La opción «{_recorte(sobran[0], 40)}» no está en la tabla: se descarta sin saber")
    return avisos


def _repetidas(derecha: List[Any]) -> bool:
    """¿Dos descripciones dicen lo mismo con otras palabras («aumenta la tasa…» y «aumenta la velocidad…»)?"""
    vistas = [x for x in map(mismo_efecto, derecha) if x]
    return len(set(vistas)) < len(vistas)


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
        textos = [huella_opcion(o.get("texto")) for o in opciones]
        if len(set(textos)) < len(textos):
            avisos.append("Tiene opciones repetidas")
        if correctas == 1:
            avisos += _se_nota_cual_es(q, opciones)
    elif tipo == "cloze":
        en_texto = [m.upper() for m in _SLOT.findall(str(q.get("enunciado") or ""))]
        huecos = q.get("huecos") or []
        marcadores = [(str(h.get("marcador") or "").strip()[:1] or chr(65 + i)).upper() for i, h in enumerate(huecos)]
        if sorted(en_texto) != sorted(marcadores):
            avisos.append("Los espacios del texto no coinciden con sus opciones")
        if any(len({huella_opcion(o.get("texto")) for o in h.get("opciones") or [] if str(o.get("texto") or "").strip()}) < 2 for h in huecos):
            avisos.append("Un espacio tiene menos de dos opciones distintas para elegir")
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
        elif len({huella_opcion(x) for x in der}) < len(der) or _repetidas(der):
            avisos.append("Hay parejas que dicen lo mismo")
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
        elif len(respuesta) >= 4 and not _es_una_alternativa(respuesta, _norm(q.get("enunciado"))) and re.search(r"(?<!\w)" + re.escape(respuesta) + r"(?!\w)", _norm(q.get("enunciado"))):
            avisos.append("El enunciado ya contiene la respuesta")
        elif re.match(r"\w{2,}[aei]r(?:l[aeo]s?)? (?:el|la|los|las|un|una|al|que|su|sus|cada|de) ", respuesta) or len(respuesta.split()) > 6:
            avisos.append("Su respuesta es una frase que se puede escribir de muchas maneras: pregunta por un término")
        elif _PIDE_VARIAS.search(str(q.get("enunciado") or "")) and _LISTA.search(str(q.get("respuesta_texto") or "")):
            avisos.append("Pide escribir varias cosas y el estudiante puede ponerlas en otro orden: pregunta por una sola")
    elif tipo == "ordering":
        avisos += _avisos_de_orden(_elementos(q), str(q.get("enunciado") or ""))
    return avisos


_DICE_SU_LUGAR = re.compile(r"^\W{0,3}(?:primero|primeramente|en primer lugar|para (?:empezar|comenzar|terminar|finalizar)|al (?:final|principio|comienzo)|luego|despues|a continuacion|"
                            r"seguidamente|posteriormente|por ultimo|finalmente|en (?:segundo|tercer|ultimo) lugar|(?:paso|etapa|fase) \d)\b")


def _valor_de_elemento(texto: str) -> Optional[float]:
    """Cuánto vale un elemento que es un número o una operación («3/4», «60 %», «\\(1.2 \\cdot 10^{3}\\)»); None si no lo es (o es una fecha)."""
    t = str(texto or "").strip()
    if len(t) > 120 or not re.search(r"\d", t) or re.fullmatch(r"\d{1,4}([/-])\d{1,2}\1\d{1,4}", t):
        return None
    t = t.replace("\\(", "").replace("\\)", "").replace("\\%", "%").replace("\\times", "*").replace("\\cdot", "*").replace("\\div", "÷")
    t = re.sub(r"\\d?frac\{([^{}]{1,40})\}\{([^{}]{1,40})\}", r"((\1)/(\2))", t)
    t = re.sub(r"\\sqrt\{([^{}]{1,40})\}", r"sqrt(\1)", t).replace("{", "(").replace("}", ")")
    t = re.sub(r"(?<=\d) ?[xX] ?(?=10\b)", "*", t)
    if t.count("÷") == 1:                              # «3/4 ÷ 1/2» se lee (3/4) ÷ (1/2)
        t = "(" + t.replace("÷", ")/(") + ")"
    return calculo_seguro.calcular(t)


def _avisos_de_orden(textos: List[str], enunciado: str) -> List[str]:
    avisos = []
    if len(textos) < 3:
        avisos.append("Tiene muy pocos elementos para ordenar")
    if len({huella_opcion(t) for t in textos}) < len(textos):
        avisos.append("Tiene elementos repetidos: su orden no se puede saber")
    delata = next((t for t in textos if _DICE_SU_LUGAR.match(_norm(t))), None)
    if delata:
        avisos.append(f"El elemento «{_recorte(delata, 40)}» ya dice su lugar")
    valores = [_valor_de_elemento(t) for t in textos]
    son = [(v, t) for v, t in zip(valores, textos) if v is not None]
    iguales = next(((a[1], b[1]) for i, a in enumerate(son) for b in son[i + 1:] if math.isclose(a[0], b[0], rel_tol=1e-9)), None)
    if iguales:
        avisos.append(f"«{_recorte(iguales[0], 30)}» y «{_recorte(iguales[1], 30)}» valen lo mismo: no hay un orden entre los dos")
    elif len(son) == len(textos) > 2:
        sube, baja = valores == sorted(valores), valores == sorted(valores, reverse=True)
        pide = _norm(enunciado)
        if not (sube or baja):
            avisos.append("Sus números no van de menor a mayor ni de mayor a menor: revisa el orden")
        elif ("de mayor a menor" in pide) != ("de menor a mayor" in pide) and ("de menor a mayor" in pide) != sube:
            avisos.append("Sus números van al revés de lo que pide el enunciado")
    lugares = [_norm(enunciado).find(_norm(t)) for t in textos]
    if len(textos) > 2 and min(lugares) >= 0 and lugares == sorted(lugares):
        avisos.append("El enunciado ya nombra los elementos en su orden")
    return avisos


def aviso_de_fuente(enc: Dict[str, Any]) -> str:
    return AVISO_FUENTE_IMAGEN if enc.get("con_imagenes") else AVISO_FUENTE_NO


def marcar_pregunta(q: Dict[str, Any], cruda: Dict[str, Any], enc: Dict[str, Any], fuentes: Optional["Fuentes"],
                    varias_pedidas: int) -> None:
    """Lo que Cato deja en cada pregunta al llegar al editor: que la creó la IA, su nivel, su rúbrica y los motivos de
    «Revisar» que el código ve sin la IA (cita, forma, estructura, tildes). Los de la comprobación se suman después."""
    data = q["data"]
    data["creada_ia"] = True
    if cruda.get("nivel") in NIVELES:
        data["nivel"] = cruda["nivel"]
    tema = _texto(cruda.get("tema"), 80)
    if tema:
        data["tema"] = tema
    avisos: List[str] = []
    if fuentes is not None and q["type"] != "essay":
        if not sale_del_material(q, cruda, fuentes):
            avisos.append(aviso_de_fuente(enc))
    if q["type"] == "numerical" and valor_de_la_operacion(cruda) is None:      # sin operación, nadie recalculó
        avisos.append(AVISO_CALCULO)
    resultado = operacion_no_cuadra(cruda)
    if resultado is not None:
        avisos.append(AVISO_OPERACION.format(resultado=resultado))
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


def texto_para_comprobar(q: Dict[str, Any], varias: bool = False, condiciones: Optional[List[str]] = None) -> str:
    """Una pregunta SIN su clave, como la ve el estudiante (en Moodle, la de varias correctas se ve con casillas).
    `condiciones`: lo que pidió el docente para ella, para que la comprobación diga cuáles no se cumplen."""
    data = q.get("data") or {}
    nombre = NOMBRE_TIPO.get(q["type"], q["type"]) + (", con varias correctas: elige todas las que lo sean" if varias else "")
    lineas = [f"PREGUNTA {q['num']} ({nombre})"]
    if data.get("contexto"):
        lineas.append("Caso: " + str(data["contexto"]))
    lineas.append("Enunciado: " + str((data.get("text") if q["type"] == "cloze" else data.get("stem")) or ""))
    if q["type"] == "multichoice":
        for letra, texto in (data.get("options") or {}).items():
            lineas.append(f"  {letra}) {texto}")
    elif q["type"] == "matching":
        for titulo, campo in (("Elementos", "col_a"), ("Parejas posibles", "col_b")):
            lineas.append(f"{titulo}:")
            lineas += [f"  {k}) {v}" for k, v in (data.get(campo) or {}).items()]
    elif q["type"] == "ordering":
        items = data.get("items") or {}
        lineas.append("Elementos (desordenados):")
        lineas += [f"  {ordenar.LETRAS[i].upper()}) {items[k]}" for i, k in enumerate(ordenar.para_preguntar(items))]
    if condiciones:
        lineas += ["CONDICIONES del docente:"] + [f"  ({i}) {c}" for i, c in enumerate(condiciones, 1)]
    return "\n".join(lineas)


COMPROBABLES = ("multichoice", "truefalse", "shortanswer", "numerical", "matching", "cloze", "ordering")


def _por_clave(texto: str) -> Dict[str, str]:
    """«1-c; 2: a» o «A: medio; B: ágil» → {clave en minúscula: respuesta normalizada}."""
    salida = {}
    for parte in re.split(r"[;\n]|,(?=\s*(?:\d{1,2}|[A-Za-z])\s*[-:.)→])", texto or ""):
        m = re.match(r"^\s*\[?(\d{1,2}|[A-Za-z])\]?\s*(?:->|[-:.)→=])\s*(.+?)\s*$", parte)
        if m:
            salida[m.group(1).lower()] = m.group(2)
    return salida


def coincide_clave(q: Dict[str, Any], clave: Dict[str, Any], otra: str) -> bool:
    """¿La respuesta de la comprobación es la de la clave? También en emparejamiento y «Completar» (todo o nada)."""
    data = q.get("data") or {}
    if q["type"] == "matching":
        dada = _por_clave(otra)
        pares = clave.get("pairs") or {}
        col_b = {str(k).lower(): str(v) for k, v in (data.get("col_b") or {}).items()}

        def lado(x: Any) -> str:
            t = str(x or "").strip().lower().strip("().[] ")
            return t if t in col_b else next(iter(cuales(x, col_b)), "?")
        return bool(pares) and all(lado(dada.get(str(k).lower())) == str(v).lower() for k, v in pares.items())
    if q["type"] == "ordering":
        return bool(clave.get("orden")) and ordenar.respuesta_leida(data.get("items") or {}, otra) == list(clave["orden"])
    if q["type"] == "cloze":
        dada = _por_clave(otra)
        huecos = clave.get("huecos") or []
        for h in huecos:
            opciones = {str(i): str(x) for i, x in enumerate(h.get("options") or [])}
            elegidas = cuales(dada.get(str(h.get("letra") or "").lower(), ""), opciones)
            if not elegidas & {str(i) for i in h.get("correct_idx") or []}:
                return False
        return bool(huecos)
    respuesta = str(clave.get("answer") or "")
    return coincide(q["type"], respuesta, otra, data.get("options") or {})


def comprobar_respuestas(preguntas: List[Dict[str, Any]], clave: Dict[int, Dict[str, Any]], datos: Dict[str, Any]) -> int:
    """Pone las frases de «Revisar» según la 3.ª llamada. Devuelve cuántas preguntas quedaron señaladas."""
    por_orden = {}
    for r in datos.get("respuestas") or []:
        if isinstance(r, dict) and _entero(r.get("orden")) is not None:
            por_orden[_entero(r["orden"])] = r
    n = 0
    for q in preguntas:
        if q["type"] not in COMPROBABLES:
            continue
        r = por_orden.get(q["num"])
        if r is None:
            continue
        avisos = q["data"].setdefault("avisos_ia", [])
        respuesta = str((clave.get(q["num"]) or {}).get("answer") or "")
        defendibles = otras_defendibles(q, respuesta, r, clave.get(q["num"]))
        if defendibles:                          # lo más preciso: qué opción se puede reclamar
            avisos += [AVISO_DEFENDIBLE.format(opcion=_recorte(o, 60)) for o in defendibles[:2]]
        elif r.get("ambigua") is True:
            avisos.append(AVISO_AMBIGUA)
        elif (respuesta or q["type"] == "matching") and respuesta != SIN_RESPUESTA and str(r.get("respuesta") or "").strip() \
                and not coincide_clave(q, clave.get(q["num"]) or {}, str(r["respuesta"])):
            avisos.append(AVISO_OTRA_RESPUESTA)
        else:
            continue
        n += 1
    return n


def _recorte(texto: str, n: int) -> str:
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= n else texto[:n - 1].rstrip() + "…"


def otras_defendibles(q: Dict[str, Any], respuesta: str, r: Dict[str, Any], clave: Optional[Dict[str, Any]] = None) -> List[str]:
    """Las opciones INCORRECTAS (según la clave) que la comprobación dice que también se pueden defender, en el orden
    de la pregunta. Lo que no corresponde a ninguna opción (texto inventado, la propia correcta) no cuenta."""
    opciones = q["data"].get("options") or {}
    crudas = r.get("otras_defendibles") if isinstance(r.get("otras_defendibles"), list) else []
    if q["type"] == "cloze":                         # «B: d.get('clave')»: otra opción de ese espacio
        vistas = []
        for texto in crudas[:10]:
            for letra, otra in _por_clave(str(texto)).items():
                h = next((h for h in (clave or {}).get("huecos") or [] if str(h.get("letra") or "").lower() == letra), None)
                if h:
                    ops = {str(i): str(x) for i, x in enumerate(h.get("options") or [])}
                    vistas += [f"{letra.upper()}: {ops[k]}" for k in sorted(cuales(otra, ops) - {str(i) for i in h.get("correct_idx") or []})]
        return list(dict.fromkeys(vistas))
    if q["type"] == "matching":                      # «4: Usa razones trigonométricas»: otra pareja que también le sirve
        col_b = {str(k).lower(): str(v) for k, v in (q["data"].get("col_b") or {}).items()}
        pares = {str(k).lower(): str(v).lower() for k, v in ((clave or {}).get("pairs") or {}).items()}
        vistas = [f"{n}: {col_b[k]}" for t in crudas[:10] for n, otra in _por_clave(str(t)).items() if n in pares
                  for k in sorted(({otra.strip().lower()} & set(col_b) or cuales(otra, col_b)) - {pares[n]})]
        return list(dict.fromkeys(vistas))
    if q["type"] != "multichoice":
        return []
    correctas = letras_de(respuesta, opciones)

    marcadas = set()
    for texto in crudas[:10]:
        marcadas |= letras_de(texto, opciones) - correctas
    # Medido con Gemini real: a veces ELIGE otra opción y dice que la de la clave también vale. Su elección es entonces
    # una incorrecta que se puede defender (no «otra respuesta» a secas).
    if correctas and (correctas & set().union(*(letras_de(t, opciones) for t in crudas[:10])) or r.get("ambigua") is True):
        marcadas |= letras_de(r.get("respuesta"), opciones) - correctas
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
