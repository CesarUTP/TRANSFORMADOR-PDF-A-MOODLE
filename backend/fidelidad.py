"""
fidelidad.py — ¿La pregunta convertida dice lo que dice el documento? Señala las palabras que la IA agregó o cambió.

Regla del producto: al convertir, nunca se altera el contenido de un examen. La IA a veces lo hace (medido con Gemini
3.5 Flash-Lite, 23-sep-2026: «in Python» donde el PDF dice «en Python», y «estar» y «control» metidas en un código).
Aquí se compara cada texto de la pregunta (enunciado, opciones, parejas, caso compartido) con TODO el texto del
documento: una palabra que no aparece en ninguna parte del documento no salió de él.

No pretende ver todo (un recorte o un orden cambiado con las mismas palabras no se nota), pero no depende del modelo
ni de su temperatura. Para no marcar de más:
  · se comparan palabras sueltas (no frases): el texto de un PDF a columnas sale intercalado;
  · sin tildes, mayúsculas ni signos, y uniendo palabras partidas al final de una línea;
  · no cuenta lo que la conversión escribe a propósito: fórmulas \\( … \\), las marcas de los espacios de completar;
  · si faltan muchas palabras, la pregunta salió de una imagen (o el documento es escaneado): no se puede comprobar.
"""

import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Set

from patrones import entre_corchetes, entre_parentesis

MAX_AJENAS = 4                 # más que esto: columnas intercaladas o texto de una imagen; no se puede juzgar
MAX_PROPORCION = 0.3           # ídem si no se encuentra más de esta parte de las palabras
AVISO = "Tiene palabras que no están así en tu documento ({palabras}): compárala con el original"

# Lo que corta el texto en tramos: una fórmula, un espacio de completar (con o sin sus opciones), unas rayas.
# Una línea de código: el de una captura de pantalla (muy común en exámenes de programación) no está en el texto del
# PDF y no se puede comprobar (medido con Gemini real: 16 de 30 preguntas de un examen con código en imágenes se
# marcaban). Las frases se siguen comparando: ahí estaban las palabras cambiadas («in Python»).
_LINEA_DE_CODIGO = re.compile(r"[=;{}]|\w\(|^\s{2,}\S|:\s*$|\b(print|console|return|def|for|while|let|var|const|import|elif|else)\b")
_LATEX = re.compile(entre_parentesis() + "|" + entre_corchetes())
_CORTE = re.compile(_LATEX.pattern + r"|\[[A-Z](?::(?:(?!\[[A-Z])[^\]])*)?\]|\{\d+:[A-Z]+:[^{}]*\}|_{2,}|\.{4,}")


def _norm(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+|_+", " ", texto).split())        # las rayas «____» no son palabras


def _antes_del_codigo(linea: str) -> str:
    """La parte de una línea que es prosa: lo que va antes del primer rastro de código (en la misma línea suele ir
    «…la siguiente línea de código nom=int(…)»). Las fórmulas en LaTeX no son código: se tapan antes de buscar."""
    tapada = _LATEX.sub(lambda m: " " * len(m.group(0)), linea)
    m = _LINEA_DE_CODIGO.search(tapada)
    if not m:
        return linea
    # Con código en la línea, lo de antes solo se juzga si es una frase (4 palabras o más): si no, suele ser un nombre
    # de variable o una etiqueta («nombres = […]», «try:», «Ejemplo:»), que viene de la captura.
    inicio = m.start()
    if m.group(0).endswith("("):            # una llamada: sin partir su nombre («…arreglo.append(6)» no deja «appen»)
        while inicio > 0 and not linea[inicio - 1].isspace():
            inicio -= 1
    antes = linea[:inicio]
    return antes if len(_norm(antes).split()) >= 4 else ""


class Documento:
    """Las palabras del documento y cada PAR de palabras seguidas. Medido con las salidas guardadas de Gemini 3.5:
    las palabras que agrega la IA («in» por «en», «control» metida en un código) sí están en otra parte del
    documento; lo que no está es el par («tupla in», «numero1 control»)."""

    def __init__(self, texto: str):
        texto = re.sub(r"\[Página \d+\]", " ", texto or "")
        texto = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", texto)          # palabras partidas con guion
        palabras = _norm(texto).split()
        self.palabras: Set[str] = set(palabras)
        self.pares: Set[tuple] = set(zip(palabras, palabras[1:]))
        self.total = len(palabras)
        # Una marca de agua mete letras dentro de las palabras («eAl universo», «unD ejemplo»: medido con Gemini real en
        # un PDF con ruido, 3 de 5 avisos). Cuentan también las palabras sin esa mayúscula metida.
        sin_marca = _norm(re.sub(r"(?<=[a-záéíóúñ])[A-ZÁÉÍÓÚÑ](?=[a-záéíóúñ]|\b)", "", texto)).split()
        self.palabras |= set(sin_marca)
        self.pares |= set(zip(sin_marca, sin_marca[1:]))
        # Las palabras al principio o al final de una línea: en un PDF a dos columnas (o con encabezados en medio) lo
        # que sigue en el texto extraído es la otra columna, así que su par natural no aparece (medido: 8 de 13 falsos
        # avisos en las referencias revisadas eran eso).
        self.bordes: Set[str] = set()
        for linea in texto.splitlines():
            ws = _norm(linea).split()
            if ws:
                self.bordes.update((ws[0], ws[-1]))

    def _tramo(self, palabras: List[str]) -> List[str]:
        """Las palabras de un tramo seguido que no están así en el documento (ninguno de sus pares está)."""
        if len(palabras) == 1:
            w = palabras[0]
            return [] if w in self.palabras or w.isdigit() or len(w) == 1 else palabras
        faltan = []
        for k, w in enumerate(palabras):
            antes = k > 0 and (palabras[k - 1], w) in self.pares
            despues = k + 1 < len(palabras) and (w, palabras[k + 1]) in self.pares
            # Una letra suelta casi nunca es una palabra cambiada: es código o una fórmula («print(f"…")» que salió
            # de una imagen, medido con Gemini real).
            if not (antes or despues) and w not in self.bordes and len(w) > 1:
                faltan.append(w)
        return faltan

    def ajenas(self, texto: str) -> Optional[List[str]]:
        """Las palabras de `texto` que no están así en el documento: ninguno de sus dos pares (con la anterior y con
        la siguiente) aparece en él. Las fórmulas, los espacios de completar y las rayas cortan el texto en tramos
        (lo que hay a cada lado no va seguido en el documento). None si no se puede juzgar."""
        tramos = [_norm(t).split() for ln in (texto or "").splitlines() for t in _CORTE.split(_antes_del_codigo(ln))]
        tramos = [t for t in tramos if t]
        total = sum(len(t) for t in tramos)
        if not total:
            return None
        faltan = [w for t in tramos for w in self._tramo(t)]
        if len(faltan) > MAX_AJENAS or len(faltan) > MAX_PROPORCION * total + 1:
            return None
        return list(dict.fromkeys(faltan))


def textos_de(q: Dict[str, Any]) -> Iterable[str]:
    """Lo que el estudiante lee de una pregunta convertida (no la clave: puede venir de la tabla de respuestas)."""
    d = q.get("data") or {}
    for clave in ("stem", "text", "contexto"):
        if isinstance(d.get(clave), str):
            yield d[clave]
    opciones = d.get("options")
    if isinstance(opciones, dict):
        yield from (v for v in opciones.values() if isinstance(v, str))
    for clave in ("col_a", "col_b", "items"):
        columna = d.get(clave)
        if isinstance(columna, (dict, list)):
            yield from (v for v in (columna.values() if isinstance(columna, dict) else columna) if isinstance(v, str))


def paginas_con_texto(texto_documento: str, minimo: int = 30) -> Optional[Set[int]]:
    """Las páginas con texto de verdad (según las marcas «[Página N]» del texto extraído); None si no hay marcas."""
    partes = re.split(r"\[Página (\d+)\]", texto_documento or "")
    if len(partes) < 3:
        return None
    # Una página con letras que el PDF no deja descifrar («(cid:12)») va a la IA también como imagen: su texto no sirve.
    return {int(n) for n, t in zip(partes[1::2], partes[2::2]) if len(t.split()) >= minimo and "(cid:" not in t}


def revisar(questions: List[Dict[str, Any]], texto_documento: str) -> int:
    """Agrega el motivo de «Revisar» a las preguntas con palabras que no están así en el documento. Devuelve
    cuántas. Las que llevan imagen o se leyeron con dificultad no se juzgan: su texto pudo salir de la imagen."""
    if not texto_documento or len(texto_documento.split()) < 50:
        return 0                                   # escaneado o casi sin texto: no hay con qué comparar
    doc = Documento(texto_documento)
    con_texto = paginas_con_texto(texto_documento)
    marcadas = 0
    for q in questions:
        d = q.get("data") or {}
        if d.get("images") or d.get("low_confidence"):
            continue
        # Una página escaneada o en imagen no tiene texto: lo que la IA leyó de ella no se puede comparar.
        if con_texto is not None and isinstance(d.get("page"), int) and d["page"] not in con_texto:
            continue
        ajenas: List[str] = []
        for texto in textos_de(q):
            faltan = doc.ajenas(texto)
            if faltan:
                ajenas += [w for w in faltan if w not in ajenas]
        if not ajenas or len(ajenas) > MAX_AJENAS:
            continue
        aviso = AVISO.format(palabras=", ".join(f"«{w}»" for w in ajenas))
        avisos = q.setdefault("data", {}).setdefault("avisos_ia", [])
        if aviso not in avisos:
            avisos.append(aviso)
        marcadas += 1
    return marcadas
