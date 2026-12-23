"""
Los grupos de una materia (3.20): leer la lista oficial (.xlsx) y la exportación de Moodle (.ods, texto),
cruzarlas, guardar solo cédula, nombre y correo, y borrar. Todo con datos inventados.
"""
import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import database  # noqa: E402

_tmp = Path(tempfile.mkdtemp()) / "grupos.db"
database.get_db_path = lambda: _tmp   # SIEMPRE antes de importar main: nunca la base real

from fastapi.testclient import TestClient  # noqa: E402

import grupos  # noqa: E402
import listas  # noqa: E402
import main  # noqa: E402
import seguridad  # noqa: E402

fallos = []


def ok(condicion, texto):
    print(("  ok  " if condicion else "  FALLO  ") + texto)
    if not condicion:
        fallos.append(texto)


def falla(funcion, datos, contiene):
    try:
        funcion(datos)
    except listas.ArchivoInvalido as exc:
        return contiene in str(exc)
    return False


# ── Archivos inventados ─────────────────────────────────────────────────────
def xlsx(filas, hoja="sheet7.xml"):
    """Un .xlsx mínimo (textos compartidos; la primera hoja no se llama sheet1)."""
    textos = []

    def celda(col, fila, v):
        if v == "":
            return ""
        ref = f"{chr(65 + col)}{fila}"
        if isinstance(v, int):
            return f'<c r="{ref}"><v>{v}</v></c>'
        textos.append(v)
        return f'<c r="{ref}" t="s"><v>{len(textos) - 1}</v></c>'

    xml = "".join(f'<row r="{n}">' + "".join(celda(c, n, v) for c, v in enumerate(f)) + "</row>"
                  for n, f in enumerate(filas, 1))
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="{r}"><sheets><sheet name="Lista" sheetId="1" r:id="rId3"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId3" Type="w" Target="worksheets/{hoja}"/></Relationships>')
        z.writestr(f"xl/worksheets/{hoja}", f'<worksheet xmlns="{ns}"><sheetData>{xml}</sheetData></worksheet>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">' + "".join(f"<si><t>{escape(t)}</t></si>" for t in textos) + "</sst>")
    return salida.getvalue()


def ods(filas):
    t = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
    txt = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    cuerpo = "".join("<table:table-row>" + "".join(
        f"<table:table-cell><text:p>{escape(str(v))}</text:p></table:table-cell>" if v != "" else "<table:table-cell/>"
        for v in f) + '<table:table-cell table:number-columns-repeated="16000"/></table:table-row>' for f in filas)
    cuerpo += '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as z:
        z.writestr("content.xml", f'<doc xmlns:table="{t}" xmlns:text="{txt}"><table:table>{cuerpo}</table:table></doc>')
    return salida.getvalue()


LISTA = [
    ["UNIVERSIDAD DE PRUEBA"], ["II SEMESTRE DE 2026"],
    ["CODIGO DE MATERIA: 1234", "", "", "MATERIA: GEOGRAFÍA"],
    ["CODIGO DE HORARIO: 9001", "", "", "PROFESOR: DOCENTE INVENTADO"],
    ["GRUPO:", "1XX111"], [],
    ["No", "CEDULA", "NOMBRE DEL ESTUDIANTE", "NOTA", "EXAMEN SEMESTRAL"],
    [1, "08-0123-000456", "ACOSTA RÍOS, ANA MARÍA", "S"],
    [2, "0E-0008-012345", "BOSCH, BRUNO", "S"],
    [3, "20-0014-006063", "CRUZ PEÑA, CARLA", "S"],
    [4, "PE-0012-000345", "DÍAZ, DARÍO", "R"],
    [5, "04-0700-000111", "ESPINO, ELSA", "S"],
    [6, "04-0700-000999", "FUENTES GIL, FABIO", "S"],
    [],
    ["", "TOTAL", "6"],
]

MOODLE = [
    ["Nombre", "Apellido(s)", "Dirección de correo", "Cédula. (ejemplo: 8-123-12345)", "Tarea:PARCIAL (Real)"],
    ["Ana María", "Acosta Ríos", "ana.acosta@u.example", "8-123-456", "91"],
    ["Bruno", "Bosch", "bruno.bosch@u.example", "E-8-12345", "-"],
    ["Carla", "Cruz Peña", "carla.cruz@u.example", "", "70"],
    ["Elsa", "Espino", "elsa.espino@u.example", "4-700-112", "55"],   # una cifra distinta: la halla por nombre
    ["Gina", "Gómez", "gina.gomez@u.example", "3-1-1", "40"],         # no está en la lista
    ["Sin", "Correo", "", "1-1-1", ""],
]

print("— Cédulas")
iguales = [("08-0123-000456", "8-123-456"), ("0E-0008-012345", "E-8-12345"), ("20-0014-006063", "20-14-6063"),
           ("PE-0012-000345", "PE-12-345"), ("08AV-0001-000002", "8-AV-1-2"), (" n-19-2300 ", "N-0019-002300")]
ok(all(listas.clave_cedula(a) == listas.clave_cedula(b) for a, b in iguales), "la misma cédula escrita de dos maneras")
ok(len({listas.clave_cedula(a) for a, _ in iguales}) == len(iguales), "cédulas distintas dan claves distintas")
ok(listas.clave_cedula("") == "" and listas.clave_cedula("sin dato") == "SINDATO", "lo que no es una cédula no revienta")

casos = json.loads((Path(__file__).parent / "casos_cedula.json").read_text(encoding="utf-8"))["casos"]
malos = [(t, listas.clave_cedula(t), k) for t, k in casos if listas.clave_cedula(t) != k]
ok(not malos, f"con espacios, guiones o ceros da la misma clave que en el teléfono ({len(casos)} casos) {malos or ''}")
ok(listas.clave_cedula("2024 1234") == "20241234" and listas.clave_cedula("1.012.345.678") == "1012345678", "un número de estudiante sigue siendo un número")

print("— Lista oficial")
L = listas.leer_lista(listas.leer_tabla(xlsx(LISTA)))
ok((L["grupo"], L["horario"], L["materia"], L["periodo"]) == ("1XX111", "9001", "GEOGRAFÍA", "II SEMESTRE DE 2026"),
   "grupo (en la celda de al lado), horario, materia y período del encabezado")
ok(len(L["estudiantes"]) == 6 and [e["retirado"] for e in L["estudiantes"]] == [False, False, False, True, False, False],
   "seis estudiantes, uno retirado; la fila del total no cuenta")
ok(L["estudiantes"][0]["apellidos"] == "ACOSTA RÍOS" and L["estudiantes"][0]["nombres"] == "ANA MARÍA", "apellidos y nombres separados")

en_texto = "\n".join(";".join(str(v) for v in f) for f in LISTA).encode("cp1252")
ok(len(listas.leer_lista(listas.leer_tabla(en_texto))["estudiantes"]) == 6, "la lista guardada como texto, con líneas «CODIGO: …» encima")

aparte = listas.leer_lista([["Cédula", "Apellidos", "Nombres", "Correo"], ["8 123 456", "Acosta Ríos", "Ana María", "a@u.example"],
                            ["PE-12-345", "Díaz", "", ""], ["", "Total", "2", ""]])["estudiantes"]
ok([(e["cedula"], e["apellidos"], e["nombres"]) for e in aparte] == [("8 123 456", "Acosta Ríos", "Ana María"), ("PE-12-345", "Díaz", "")],
   "«Cédula, Apellidos, Nombres, Correo»: apellidos y nombres en columnas aparte")
dobles = listas.leer_lista([["Matrícula", "Primer nombre", "Segundo nombre", "Apellido paterno", "Apellido materno", "Nota"], ["20241", "Ana", "Luz", "Paz", "Ríos", "R"]])
ok(dobles["estudiantes"] == [{"cedula": "20241", "apellidos": "Paz Ríos", "nombres": "Ana Luz", "retirado": True}], "dos columnas de nombre y dos de apellido")
unida = listas.leer_lista([["Cédula", "Apellidos y nombres"], ["8-1-1", "Paz, Luz"]])["estudiantes"][0]
ok((unida["apellidos"], unida["nombres"]) == ("Paz", "Luz"), "«Apellidos y nombres» en una sola columna se sigue separando por la coma")
for cab in (["Nombre", "Apellido(s)", "Cédula", "Correo"], ["Nombre", "Apellidos", "Número de ID", "Dirección de correo"], ["Nombre", "Apellidos", "Número de ID", "Tarea: parcial"]):
    ok(falla(lambda f: listas.leer_lista(f), [cab, ["Ana", "Paz", "8-1-1", "9"]], "Moodle"), f"la exportación de Moodle se reconoce por «{cab[1] if '(' in cab[1] else cab[3]}»")

print("— Exportación de Moodle")
for nombre, datos in (("ods", ods(MOODLE)), ("xlsx", xlsx(MOODLE)),
                      ("texto con ;", "\n".join(";".join(f) for f in MOODLE).encode("utf-8-sig")),
                      ("texto con tabulador en UTF-16", "\n".join("\t".join(f) for f in MOODLE).encode("utf-16"))):
    M = listas.leer_exportacion(listas.leer_tabla(datos))
    ok([m["correo"].split("@")[0] for m in M] == ["ana.acosta", "bruno.bosch", "carla.cruz", "elsa.espino", "gina.gomez"]
       and set(M[0]) == {"correo", "nombres", "apellidos", "completo", "cedula"}, f"{nombre}: cinco correos y ninguna nota")

ests = [{**e, "id": i} for i, e in enumerate(L["estudiantes"]) if not e["retirado"]]
C = listas.cruzar(ests, listas.leer_exportacion(MOODLE))
ok(sorted(C["correos"]) == [0, 1, 2, 4] and C["sin_correo"] == [5], "cuatro cruzan (por cédula o nombre) y uno queda sin correo")
ok([d["id"] for d in C["cedulas_distintas"]] == [4] and C["sobran"] == ["gina.gomez@u.example"],
   "se señala la cédula que no coincide y quien no está en la lista")
dos = [{"id": 1, "cedula": "1-1-1", "apellidos": "Paz", "nombres": "Luz"}, {"id": 2, "cedula": "2-2-2", "apellidos": "Paz", "nombres": "Luz"}]
ok(listas.cruzar(dos, [{"correo": "a@b.co", "nombres": "Luz", "apellidos": "Paz", "completo": "", "cedula": ""}])["correos"] == {},
   "dos estudiantes con el mismo nombre no se adivinan")

print("— Archivos que no sirven")
for datos, texto in ((b"", "vac"), (b"%PDF-1.7 x", "PDF"), (listas._OLE + b"x" * 99, ".xls"), (b"PK\x03\x04roto", "dañado"),
                     (b"\x00\x01\x02\x03", "tabla"), (b"x" * (listas.MAX_ARCHIVO + 1), "grande")):
    ok(falla(listas.leer_tabla, datos, texto), f"mensaje claro para «{texto}»")
bomba = io.BytesIO()
with zipfile.ZipFile(bomba, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("content.xml", b" " * (listas.MAX_DESCOMPRIMIDO + 1))
ok(falla(listas.leer_tabla, bomba.getvalue(), "grande"), "un ZIP que al abrirse ocupa demasiado se rechaza")
ok(falla(lambda d: listas.leer_lista(listas.leer_tabla(d)), ods(MOODLE), "CEDULA") or
   falla(lambda d: listas.leer_lista(listas.leer_tabla(d)), ods(MOODLE), "Moodle"), "la exportación no pasa por lista")
ok(falla(lambda d: listas.leer_exportacion(listas.leer_tabla(d)), xlsx(LISTA), "Dirección de correo"), "la lista no pasa por exportación")
_hueca = io.BytesIO()
with zipfile.ZipFile(_hueca, "w", zipfile.ZIP_DEFLATED) as _z:
    _celda = '<table:table-cell table:number-columns-repeated="999999"/>'
    _z.writestr("content.xml", '<d xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
                'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><table:table><table:table-row>'
                + _celda * 2000 + '<table:table-cell><text:p>x</text:p></table:table-cell></table:table-row></table:table></d>')
ok(len(listas.leer_tabla(_hueca.getvalue())[0]) <= listas.MAX_COLUMNAS + 1, "millones de celdas vacías repetidas no agotan la memoria")

print("— Rutas y base")
with TestClient(main.app, base_url="http://127.0.0.1:8000", headers={"X-Conversor-Token": seguridad.TOKEN}) as c:
    m = c.post("/api/materias", json={"nombre": "Geografía"}).json()["id"]
    sube = lambda url, datos, **campos: c.post(url, files={"file": ("a.xlsx", datos)}, data=campos)  # noqa: E731
    r = sube(f"/api/materias/{m}/grupos/lista", xlsx(LISTA))
    ok(r.status_code == 200 and r.json()["estudiantes"] == 5 and r.json()["retirados"] == 1 and not r.json()["actualiza"],
       "la vista previa cuenta sin guardar")
    ok(c.get(f"/api/materias/{m}/grupos").json() == [], "todavía no hay grupo")
    r = sube(f"/api/materias/{m}/grupos/lista", xlsx(LISTA), confirmar="1")
    g = r.json()["id"]
    ok(r.status_code == 200 and r.json()["estudiantes"] == 5 and r.json()["lista"][-1]["retirado"], "guardado, con el retiro al final")
    ok((r.json()["codigo_materia"], r.json()["horario"]) == ("1234", "9001"), "se guardan el código de asignatura y el de hora")

    r = sube(f"/api/grupos/{g}/moodle", ods(MOODLE))
    ok(r.json()["cruzados"] == 4 and r.json()["total"] == 5 and r.json()["cedulas_distintas"], "vista previa del cruce")
    ok(c.get(f"/api/grupos/{g}").json()["con_correo"] == 0, "sin confirmar no se guardan correos")
    ok(sube(f"/api/grupos/{g}/moodle", ods(MOODLE), confirmar="1").json()["con_correo"] == 4, "correos guardados")
    crudo = _tmp.read_bytes()
    ok(b"ana.acosta@u.example" in crudo and b"Tarea:PARCIAL" not in crudo and b"gina.gomez" not in crudo,
       "en la base no quedan las notas ni quien no está en la lista")
    ajena = ods([MOODLE[0], MOODLE[5]])
    ok(sube(f"/api/grupos/{g}/moodle", ajena).status_code == 422, "una exportación de otro curso se rechaza")

    r = sube(f"/api/materias/{m}/grupos/lista", xlsx(LISTA[:-4] + [LISTA[-3]]), confirmar="1")
    ok(r.json()["id"] == g and r.json()["estudiantes"] == 4 and r.json()["con_correo"] >= 3, "volver a subir actualiza y conserva correos")
    otro = sube(f"/api/materias/{m}/grupos/lista", xlsx(LISTA), confirmar="1", nombre="  Otro   grupo ").json()
    ok(otro["id"] != g and otro["nombre"] == "Otro grupo", "con otro nombre es otro grupo")
    todos = c.get("/api/grupos").json()
    ok([(x["materia"], x["materia_id"]) for x in todos] == [("Geografía", m)] * 2 and all(x["estudiantes"] == 4 or x["estudiantes"] == 5 for x in todos),
       "todos los grupos, con su materia (para elegir cuáles van al teléfono)")

    ok(c.delete(f"/api/grupos/{g}/moodle").json()["con_correo"] == 0, "se borran los correos")
    ok(b"ana.acosta@u.example" not in _tmp.read_bytes(), "y no quedan sueltos en el archivo")
    otra = c.post("/api/materias", json={"nombre": "Historia"}).json()["id"]
    ok(c.post(f"/api/materias/{otra}/grupos/borrar", json={"ids": [g]}).json() == {"borrados": 0}, "desde otra materia no se borra")
    ok(c.post(f"/api/materias/{m}/grupos/borrar", json={"ids": [g, 999]}).json() == {"borrados": 1}, "se borra el grupo elegido")
    ok(c.get(f"/api/grupos/{g}").status_code == 404 and c.get("/api/materias").status_code == 200, "sin la lista; la materia queda")
    ok(c.get(f"/api/materias/{m}/grupos").json()[0]["id"] == otro["id"], "el otro grupo sigue")
    ok(sube("/api/materias/999/grupos/lista", xlsx(LISTA), confirmar="1").status_code == 404, "materia que no existe")
    c.delete(f"/api/materias/{m}")
    ok(grupos.leer(otro["id"]) is None, "al borrar la materia se van sus grupos")

    print("\n== La base ocupada no detiene la app ==")
    import asyncio  # noqa: E402
    import threading as _hilos  # noqa: E402
    import rutas_grupos  # noqa: E402
    m = c.post("/api/materias", json={"nombre": "Física"}).json()["id"]
    del_bucle, usos = [], []

    async def _con_vigia():
        bucle = _hilos.get_ident()
        original = rutas_grupos._historial

        def vigia(op, *a):
            usos.append(op.__name__)
            if _hilos.get_ident() == bucle:
                del_bucle.append(op.__name__)
            return original(op, *a)

        class Subida:
            def __init__(self, datos): self.datos = datos
            async def read(self, _n=-1): return self.datos

        rutas_grupos._historial = vigia
        try:
            g = await rutas_grupos.api_subir_lista(m, Subida(xlsx(LISTA)), confirmar=True, nombre="")
            await rutas_grupos.api_exportacion_moodle(g["id"], Subida(ods(MOODLE)), confirmar=True)
        finally:
            rutas_grupos._historial = original

    asyncio.run(_con_vigia())
    ok(len(usos) >= 6 and not del_bucle, f"subir listas y correos usa la base en otro hilo ({len(usos)} usos): lo demás sigue respondiendo")

print()
print("TODO OK" if not fallos else f"{len(fallos)} FALLOS")
sys.exit(1 if fallos else 0)
