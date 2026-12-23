"""
listas.py — la lista oficial de un grupo y la exportación de calificaciones de Moodle (3.20).

El docente sube en «Mis materias» la lista que le da la universidad (Excel) y, si quiere subir las notas
a Moodle, la exportación de su libro de calificaciones (de ahí salen los correos). Aquí solo se leen y se
cruzan: se guardan cédula, nombre y correo; las notas que trae la exportación se descartan.

Sin dependencias nuevas: .xlsx y .ods son un ZIP con XML. Como en extractor_pptx, se limita el tamaño
descomprimido (un ZIP armado a propósito puede ocupar gigas al abrirse) y el XML se lee sin entidades
externas ni red.
"""

import csv
import io
import re
import unicodedata
import zipfile
import zlib
from typing import Dict, List

from lxml import etree

MAX_ARCHIVO = 8 * 1024 * 1024          # el archivo tal como se sube
MAX_DESCOMPRIMIDO = 60 * 1024 * 1024
MAX_FILAS = 3000
MAX_COLUMNAS = 300
MAX_ESTUDIANTES = 300                  # por grupo
MAX_CELDA = 500                        # caracteres que se conservan de una celda

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"   # .xls antiguo o archivo con contraseña
_X = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_T = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_TXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"

_DANADO = ("No se pudo leer el archivo: está dañado o protegido con contraseña. "
           "Ábrelo en Excel, quita la protección y guárdalo de nuevo.")


class ArchivoInvalido(ValueError):
    """Un archivo que no sirve; el mensaje va tal cual a la pantalla."""


# ── Leer la tabla ───────────────────────────────────────────────────────────

def leer_tabla(datos: bytes) -> List[List[str]]:
    """Las filas de la primera hoja de un .xlsx, .ods o texto (CSV/TXT), como listas de textos."""
    if not datos:
        raise ArchivoInvalido("El archivo está vacío.")
    if len(datos) > MAX_ARCHIVO:
        raise ArchivoInvalido("El archivo es demasiado grande (máximo 8 MB).")
    if datos.startswith(_OLE):
        raise ArchivoInvalido("Es un Excel antiguo (.xls) o tiene contraseña. Guárdalo como .xlsx e inténtalo de nuevo.")
    if datos.startswith(b"%PDF"):
        raise ArchivoInvalido("Es un PDF. Sube el archivo de Excel (.xlsx), OpenDocument (.ods) o texto (.csv, .txt).")
    if datos.startswith(b"PK"):
        return _leer_zip(datos)
    return _leer_texto(datos)


def _leer_zip(datos: bytes) -> List[List[str]]:
    try:
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_DESCOMPRIMIDO:
                raise ArchivoInvalido("El archivo es demasiado grande para leerlo.")
            nombres = set(z.namelist())
            if "xl/workbook.xml" in nombres:
                return _leer_xlsx(z, nombres)
            if "content.xml" in nombres:
                return _leer_ods(z)
    except ArchivoInvalido:
        raise
    except (zipfile.BadZipFile, etree.XMLSyntaxError, KeyError, ValueError, IndexError, zlib.error,
            RuntimeError, NotImplementedError, EOFError, OSError) as exc:
        raise ArchivoInvalido(_DANADO) from exc
    raise ArchivoInvalido("Ese archivo no es un Excel ni un OpenDocument. Sube .xlsx, .ods, .csv o .txt.")


def _xml(z: zipfile.ZipFile, nombre: str):
    return etree.fromstring(z.read(nombre), _PARSER)


def _columna(referencia: str) -> int:
    """«C12» → 2."""
    n = 0
    for c in referencia:
        if not c.isalpha():
            break
        n = n * 26 + ord(c.upper()) - 64
    return n - 1


def _primera_hoja(z: zipfile.ZipFile, nombres: set) -> str:
    """La ruta de la primera hoja según el orden del libro (no según el nombre del archivo)."""
    libro = _xml(z, "xl/workbook.xml")
    rels = {}
    if "xl/_rels/workbook.xml.rels" in nombres:
        for e in _xml(z, "xl/_rels/workbook.xml.rels").iter("{%s}Relationship" % _REL):
            destino = e.get("Target", "")
            rels[e.get("Id")] = destino.lstrip("/") if destino.startswith("/") else "xl/" + destino
    for hoja in libro.iter("{%s}sheet" % _X):
        ruta = rels.get(hoja.get("{%s}id" % _R))
        if ruta in nombres:
            return ruta
    if "xl/worksheets/sheet1.xml" in nombres:
        return "xl/worksheets/sheet1.xml"
    raise ArchivoInvalido("El Excel no tiene ninguna hoja.")


def _leer_xlsx(z: zipfile.ZipFile, nombres: set) -> List[List[str]]:
    textos: List[str] = []
    if "xl/sharedStrings.xml" in nombres:
        for si in _xml(z, "xl/sharedStrings.xml").findall("{%s}si" % _X):
            # Sin la guía fonética (<rPh>): no es parte del texto de la celda.
            textos.append("".join(t.text or "" for t in si.iter("{%s}t" % _X)
                                  if t.getparent().tag != "{%s}rPh" % _X))
    filas: List[List[str]] = []
    for fila in _xml(z, _primera_hoja(z, nombres)).iter("{%s}row" % _X):
        celdas: Dict[int, str] = {}
        siguiente = 0
        for c in fila.findall("{%s}c" % _X):
            col = _columna(c.get("r", "")) if c.get("r") else siguiente
            if col < 0:
                col = siguiente
            siguiente = col + 1
            if col >= MAX_COLUMNAS:
                continue
            tipo = c.get("t")
            if tipo == "inlineStr":
                valor = "".join(t.text or "" for t in c.iter("{%s}t" % _X))
            else:
                valor = c.findtext("{%s}v" % _X) or ""
                if tipo == "s" and valor:
                    valor = textos[int(valor)]
                elif tipo in (None, "n"):
                    valor = re.sub(r"\.0+$", "", valor)
            celdas[col] = _limpia(valor)
        filas.append([celdas.get(i, "") for i in range(max(celdas) + 1)] if celdas else [])
        if len(filas) > MAX_FILAS:
            raise ArchivoInvalido("La hoja tiene demasiadas filas.")
    return filas


def _leer_ods(z: zipfile.ZipFile) -> List[List[str]]:
    tabla = next(_xml(z, "content.xml").iter("{%s}table" % _T), None)
    if tabla is None:
        raise ArchivoInvalido("El archivo no tiene ninguna tabla.")
    filas: List[List[str]] = []
    for fila in tabla.iter("{%s}table-row" % _T):
        celdas: List[str] = []
        vacias = 0
        for c in fila:
            if c.tag not in ("{%s}table-cell" % _T, "{%s}covered-table-cell" % _T):
                continue
            repetidas = min(int(c.get("{%s}number-columns-repeated" % _T, "1") or 1), MAX_COLUMNAS)
            valor = _limpia(" ".join("".join(p.itertext()) for p in c.findall("{%s}p" % _TXT)))
            if not valor:
                vacias = min(vacias + repetidas, MAX_COLUMNAS)
                continue
            celdas.extend([""] * vacias)
            vacias = 0
            celdas.extend([valor] * min(repetidas, MAX_COLUMNAS - len(celdas)))
            if len(celdas) >= MAX_COLUMNAS:
                break
        veces = int(fila.get("{%s}number-rows-repeated" % _T, "1") or 1)
        if not celdas:
            continue                 # las filas vacías (a veces repetidas un millón de veces) no aportan
        for _ in range(min(veces, MAX_FILAS)):
            filas.append(list(celdas))
            if len(filas) > MAX_FILAS:
                raise ArchivoInvalido("La hoja tiene demasiadas filas.")
    return filas


def _leer_texto(datos: bytes) -> List[List[str]]:
    if datos.startswith((b"\xff\xfe", b"\xfe\xff")):
        texto = datos.decode("utf-16", errors="replace")
    else:
        try:
            texto = datos.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = datos.decode("cp1252", errors="replace")
    if "\x00" in texto:
        raise ArchivoInvalido("Ese archivo no es una tabla. Sube .xlsx, .ods, .csv o .txt.")
    # Se mira la línea con más separadores de las primeras: encima de la tabla puede haber líneas como
    # «GRUPO: 1XX111». Los dos puntos solo valen si no hay ningún otro separador.
    cabeza = texto.splitlines()[:40]
    mejor = {s: max((l.count(s) for l in cabeza), default=0) for s in ",;\t"}
    separador = max(mejor, key=mejor.get) if any(mejor.values()) else ":"
    try:
        filas = []
        for fila in csv.reader(io.StringIO(texto, newline=""), delimiter=separador):
            filas.append([_limpia(v) for v in fila[:MAX_COLUMNAS]])
            if len(filas) > MAX_FILAS:
                raise ArchivoInvalido("El archivo tiene demasiadas filas.")
        return filas
    except csv.Error as exc:
        raise ArchivoInvalido(_DANADO) from exc


def _limpia(texto: str) -> str:
    """Una línea, sin caracteres de control, en NFC y sin sobras."""
    t = unicodedata.normalize("NFC", str(texto or ""))
    t = "".join(" " if c in "\t\r\n\xa0" else c for c in t if c in "\t\r\n" or unicodedata.category(c)[0] != "C")
    return re.sub(r" +", " ", t).strip()[:MAX_CELDA]


def plano(texto: str) -> str:
    """Sin tildes ni mayúsculas, para comparar encabezados y nombres."""
    d = unicodedata.normalize("NFD", str(texto or ""))
    return " ".join("".join(c for c in d if not unicodedata.combining(c)).casefold().split())


# ── Cédulas ─────────────────────────────────────────────────────────────────

_CEDULA_CON_ESPACIOS = re.compile(r"^(?:\d{1,2}|\d{0,2} ?(?:PE|E|N|AV|PI)) \d{1,4} \d{1,6}$")


def clave_cedula(texto: str) -> str:
    """La misma cédula escrita de dos maneras da la misma clave: «08-0123-000456» = «8-123-456».
    Vale para las provisionales de la universidad (20-14-6063), los prefijos PE, E, N y los sufijos
    AV y PI. No se valida la provincia: manda la lista del docente."""
    t = plano(texto).upper().replace("–", "-").replace("—", "-")
    # «8 123 456», escrita con espacios, es la misma (como en docs/corregir/grupo.js, `claveDeTexto`; las dos se prueban con
    # la misma tabla, tests/casos_cedula.json).
    if "-" not in t and _CEDULA_CON_ESPACIOS.match(t):
        t = t.replace(" ", "-")
    partes = [p for p in re.sub(r"[^0-9A-Z-]", "", t).split("-") if p]
    if len(partes) == 4:
        partes = [partes[0] + partes[1]] + partes[2:]
    if len(partes) != 3 or not (partes[1].isdigit() and partes[2].isdigit()):
        return "-".join(partes)
    letras = re.sub(r"[^A-Z]", "", partes[0])
    digitos = re.sub(r"\D", "", partes[0])
    provincia = str(int(digitos)) if digitos and int(digitos) else ""
    return f"{letras}-{provincia}-{int(partes[1])}-{int(partes[2])}"


# ── Lista oficial ───────────────────────────────────────────────────────────

def _dato_de_encabezado(filas: List[List[str]], etiqueta: str) -> str:
    """«GRUPO: 1GS141» en una celda, o «GRUPO:» y el valor en la celda de al lado."""
    patron = re.compile(r"^" + etiqueta + r"\s*:\s*(.*)$")
    for fila in filas:
        for i, celda in enumerate(fila):
            m = patron.match(plano(celda))
            if not m:
                continue
            if m.group(1):
                return celda.split(":", 1)[1].strip()
            return next((v for v in fila[i + 1:] if v), "")
    return ""


# Columnas que solo trae la exportación del libro de calificaciones de Moodle: una lista propia puede llevar los apellidos y
# el correo aparte.
_SOLO_DE_MOODLE = ("apellido(s)", "direccion de correo", "email address")
_ACTIVIDAD_DE_MOODLE = ("tarea:", "cuestionario:", "total del curso", "ultima descarga de este curso")

# Cómo puede llamarse la columna que identifica: la cédula o el número de estudiante. Van en orden de preferencia: con
# las dos en la lista, manda la cédula.
COLUMNA_DE_ID = ("cedula", "matricula", "carnet", "numero de estudiante", "numero de id", "id de estudiante", "codigo de estudiante")


def leer_lista(filas: List[List[str]]) -> Dict:
    """La lista oficial: datos del curso y estudiantes (con `retirado` si la NOTA es R)."""
    cabecera = None
    for n, fila in enumerate(filas):
        nombres = [plano(c) for c in fila]
        cedula = next((i for marca in COLUMNA_DE_ID for i, c in enumerate(nombres) if c.startswith(marca)), None)
        nombre = next((i for i, c in enumerate(nombres) if "nombre" in c and i != cedula), None)
        if cedula is not None and nombre is not None:
            nota = next((i for i, c in enumerate(nombres) if c == "nota"), None)
            cabecera = (n, cedula, nombre, nota, nombres)
            break
    if cabecera is None:
        raise ArchivoInvalido("No encuentro las columnas CEDULA (o número de estudiante) y NOMBRE. Sube la lista oficial del grupo tal como te la entregan.")
    n, col_cedula, col_nombre, col_nota, nombres = cabecera
    if any(c in _SOLO_DE_MOODLE or c.startswith(_ACTIVIDAD_DE_MOODLE) for c in nombres):
        raise ArchivoInvalido("Eso parece la exportación de Moodle. Primero sube la lista oficial del grupo.")

    # «Apellidos» y «Nombres» en columnas aparte (o «Primer apellido» y «Segundo apellido»).
    de_apellido = [i for i, c in enumerate(nombres) if "apellido" in c and "nombre" not in c and i != col_cedula]
    de_nombre = [i for i, c in enumerate(nombres) if "nombre" in c and "apellido" not in c and "usuario" not in c and i != col_cedula]

    def celda(fila, i):
        return fila[i] if i is not None and i < len(fila) else ""

    def quien(fila):
        if de_apellido and de_nombre:
            return tuple(" ".join(v for v in (celda(fila, i) for i in columnas) if v) for columnas in (de_apellido, de_nombre))
        apellidos, _, de_pila = celda(fila, col_nombre).partition(",")
        return apellidos.strip(), de_pila.strip()

    estudiantes, vistas = [], set()
    for fila in filas[n + 1:]:
        cedula, (apellidos, de_pila) = celda(fila, col_cedula), quien(fila)
        if not (apellidos or de_pila) or not re.search(r"\d", cedula):
            continue
        clave = clave_cedula(cedula)
        if clave in vistas:
            continue
        vistas.add(clave)
        estudiantes.append({
            "cedula": cedula, "apellidos": apellidos, "nombres": de_pila,
            "retirado": plano(celda(fila, col_nota)) == "r",
        })
        if len(estudiantes) > MAX_ESTUDIANTES:
            raise ArchivoInvalido(f"La lista tiene más de {MAX_ESTUDIANTES} estudiantes.")
    if not estudiantes:
        raise ArchivoInvalido("La lista no tiene estudiantes debajo de las columnas CEDULA y NOMBRE.")
    encabezado = filas[:n]
    return {
        "grupo": _dato_de_encabezado(encabezado, "grupo")[:40],
        "horario": _dato_de_encabezado(encabezado, "codigo de horario")[:40],
        "materia": _dato_de_encabezado(encabezado, "materia")[:120],
        "codigo_materia": _dato_de_encabezado(encabezado, "codigo de materia")[:40],
        "periodo": next((c for f in encabezado for c in f if "semestre" in plano(c) or "verano" in plano(c)), "")[:60],
        "estudiantes": estudiantes,
    }


# ── Exportación del libro de calificaciones de Moodle ───────────────────────

_CORREO = ("direccion de correo", "direccion de correo electronico", "correo", "correo electronico",
           "email address", "email", "direccion email")
_CORREO_VALIDO = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}$")


def correo_valido(texto: str) -> bool:
    return bool(_CORREO_VALIDO.match(texto or ""))


def leer_exportacion(filas: List[List[str]]) -> List[Dict]:
    """De la exportación solo se leen nombre, apellido, correo y cédula."""
    cab = None
    for n, fila in enumerate(filas[:20]):
        nombres = [plano(c) for c in fila]
        correo = next((i for i, c in enumerate(nombres) if c in _CORREO), None)
        if correo is not None:
            cab = (n, nombres, correo)
            break
    if cab is None:
        raise ArchivoInvalido("No encuentro la columna «Dirección de correo». En Moodle: Calificaciones → Exportar "
                              "(OpenDocument, Excel o texto) y sube ese archivo.")
    n, nombres, col_correo = cab

    def columna(*opciones, empieza=None):
        for i, c in enumerate(nombres):
            if c in opciones or (empieza and c.startswith(empieza)):
                return i
        return None

    col_nombre = columna("nombre", "first name")
    col_apellidos = columna("apellido(s)", "apellidos", "surname", "last name")
    col_completo = columna("nombre completo", "full name")
    col_cedula = columna(empieza="cedula")
    col_id = columna("numero de id", "id number")

    def celda(fila, i):
        return fila[i] if i is not None and i < len(fila) else ""

    filas_utiles = []
    for fila in filas[n + 1:]:
        correo = celda(fila, col_correo).strip()
        if not correo_valido(correo):
            continue
        filas_utiles.append({
            "correo": correo,
            "nombres": celda(fila, col_nombre),
            "apellidos": celda(fila, col_apellidos),
            "completo": celda(fila, col_completo),
            "cedula": celda(fila, col_cedula) or celda(fila, col_id),
        })
    if not filas_utiles:
        raise ArchivoInvalido("El archivo no tiene ningún correo de estudiante.")
    return filas_utiles


def _palabras(*textos: str) -> frozenset:
    return frozenset(re.findall(r"[a-z]+", " ".join(plano(t) for t in textos)))


def cruzar(estudiantes: List[Dict], moodle: List[Dict]) -> Dict:
    """Le pone a cada estudiante de la lista su correo de Moodle: primero por cédula, después por
    nombre. Devuelve {correos: {id: correo}, sin_correo, sobran, cedulas_distintas}."""
    libres = list(range(len(moodle)))
    correos: Dict[int, str] = {}
    distintas: List[Dict] = []

    def tomar(est, i):
        correos[est["id"]] = moodle[i]["correo"]
        libres.remove(i)

    por_cedula: Dict[str, List[int]] = {}
    for i, m in enumerate(moodle):
        if re.search(r"\d", m["cedula"]):
            por_cedula.setdefault(clave_cedula(m["cedula"]), []).append(i)
    for est in estudiantes:
        hallados = por_cedula.get(clave_cedula(est["cedula"]), [])
        if len(hallados) == 1 and hallados[0] in libres:
            tomar(est, hallados[0])

    def nombre_de(m):
        return _palabras(m["apellidos"], m["nombres"], m["completo"])

    for exacto in (True, False):
        for est in estudiantes:
            if est["id"] in correos:
                continue
            mio = _palabras(est["apellidos"], est["nombres"])
            hallados = [i for i in libres if (nombre_de(moodle[i]) == mio if exacto else
                        len(nombre_de(moodle[i]) & mio) >= 2 and (nombre_de(moodle[i]) <= mio or mio <= nombre_de(moodle[i])))]
            # Dos con el mismo nombre no se adivinan.
            if len(hallados) != 1:
                continue
            m = moodle[hallados[0]]
            otros = [o for o in estudiantes if o["id"] != est["id"] and o["id"] not in correos
                     and _palabras(o["apellidos"], o["nombres"]) == mio]
            if otros:
                continue
            if re.search(r"\d", m["cedula"]) and clave_cedula(m["cedula"]) != clave_cedula(est["cedula"]):
                distintas.append({"id": est["id"], "lista": est["cedula"], "moodle": m["cedula"]})
            tomar(est, hallados[0])

    return {
        "correos": correos,
        "sin_correo": [e["id"] for e in estudiantes if e["id"] not in correos],
        "sobran": [moodle[i]["correo"] for i in libres],
        "cedulas_distintas": distintas,
    }


def nombre_completo(est: Dict) -> str:
    return ", ".join(p for p in (est.get("apellidos"), est.get("nombres")) if p)
