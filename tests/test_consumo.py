"""
El consumo de la IA (3.19): se registra cada petición de la app con sus tokens y el precio del modelo que Google
dice haber usado; nada se anota fuera de una ruta de la app, ni la clave ni el contenido. Sin red.
"""
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import database  # noqa: E402

_tmp = Path(tempfile.mkdtemp()) / "consumo.db"
database.get_db_path = lambda: _tmp   # SIEMPRE antes de importar main: nunca la base real

import requests  # noqa: E402

import consumo  # noqa: E402
import credenciales  # noqa: E402
import ia_gemini  # noqa: E402
import ia_reintentos  # noqa: E402,F401

fallos = []


def ok(condicion, texto):
    print(("  ok  " if condicion else "  FALLO  ") + texto)
    if not condicion:
        fallos.append(texto)


CLAVE = "clave-de-prueba-1234"
ia_gemini.get_api_key = lambda: CLAVE


class _Resp:
    def __init__(self, eventos, status=200):
        self.status_code, self._eventos, self.encoding = status, eventos, None
        self.text = json.dumps({"error": {"code": status, "message": "sin saldo"}})

    def iter_lines(self, delimiter=b"\n"):
        for e in self._eventos:
            yield ("data: " + json.dumps(e)).encode()

    def json(self):
        return {"name": "cachedContents/abc", "usageMetadata": {"totalTokenCount": 40000}}

    def close(self):
        pass


def evento(uso=None, modelo="gemini-3.1-flash-lite", fin="STOP"):
    e = {"candidates": [{"content": {"parts": [{"text": "hola"}]}, "finishReason": fin}]}
    if uso is not None:
        e["usageMetadata"] = uso
    if modelo:
        e["modelVersion"] = modelo
    return e


USO = {"promptTokenCount": 10000, "candidatesTokenCount": 2000, "thoughtsTokenCount": 500,
       "cachedContentTokenCount": 4000}


def llamar(eventos=None, status=200):
    requests.post = lambda *a, **k: _Resp(eventos if eventos is not None else [evento(USO)], status)
    return ia_gemini._stream_generate({}, 30, None)


def filas():
    database.init_db()
    return database.leer_consumo(0)


print("1. Sin marca de la app no se anota nada (pruebas, tests/eval.py)")
database.init_db()
llamar()
ok(filas() == [], "una llamada directa a la capa de IA no escribe")

print("2. Una petición dentro de una acción")
ficha = consumo._uso.set({"id": "u1", "accion": "Sugerir respuesta", "evaluacion": "Quiz 2"})
llamar()
f = filas()[0]
ok((f["entrada"], f["salida"], f["cache"]) == (10000, 2500, 4000), "tokens: el pensamiento cuenta como salida")
esperado = (6000 * 0.25 + 4000 * 0.025 + 2500 * 1.50) / 1e6
ok(abs(f["costo"] - esperado) < 1e-12, "el costo usa los precios del modelo que contestó, con el caché más barato")
ok(f["clave_fin"] == "1234" and CLAVE not in json.dumps(f), "de la clave solo quedan los 4 últimos")

print("3. El modelo se verifica en cada respuesta")
llamar([evento(USO, modelo="gemini-3.5-flash-lite-001")])
ok(abs(filas()[-1]["costo"] - (6000 * 0.30 + 4000 * 0.03 + 2500 * 2.50) / 1e6) < 1e-12,
   "si contesta otro modelo, se usa SU precio (también con «-001»)")
llamar([evento(USO, modelo="gemini-9-nuevo")])
ok(filas()[-1]["costo"] is None and filas()[-1]["modelo"] == "gemini-9-nuevo", "modelo sin precio: solo tokens")
llamar([evento(USO, modelo="")])
ok(filas()[-1]["costo"] is None, "sin modelo informado no se supone ninguno")
ok(consumo.precios_de("gemini-3.1-flash-lite-image") is None, "un modelo parecido no hereda el precio")

print("4. Lo que falla también se cobra; lo rechazado antes de empezar, no")
antes = len(filas())
try:
    llamar([evento(USO, fin="")])
except ia_gemini.RespuestaCortada:
    pass
ok(len(filas()) == antes + 1, "una respuesta cortada se anota")
try:
    llamar(status=402)
except ia_gemini.IARechazadaError as exc:
    ok(exc.code == 402, "402 (sin saldo) es un rechazo, no se reintenta")
ok(len(filas()) == antes + 1, "una petición rechazada no suma")

print("5. El caché de Cato: se anota lo que costó guardarlo")
post_antes, delete_antes = requests.post, requests.delete
requests.post = lambda *a, **k: _Resp([])
requests.delete = lambda *a, **k: _Resp([])
ia_gemini.get_api_key = lambda: CLAVE
proveedor = ia_gemini.GeminiProveedor()
nombre = proveedor.crear_cache([], instruccion="x", segundos=600)
ia_gemini._caches_abiertos[nombre] = (ia_gemini.time.monotonic() - 120,) + ia_gemini._caches_abiertos[nombre][1:]
proveedor.borrar_cache(nombre)
ultima = filas()[-1]
ok(ultima["entrada"] == 0 and abs(ultima["costo"] - 40000 / 1e6 * 1.0 * 120 / 3600) < 1e-6,
   "40 000 tokens dos minutos: el precio por hora, sin sumar tokens")
requests.post, requests.delete = post_antes, delete_antes
consumo._uso.reset(ficha)

print("6. Totales y detalle")
database.borrar_consumo()
ahora = datetime(2026, 12, 12, 15, 0)


def fila(dia, mes, uso, accion, costo, entrada=100, salida=50, clave="1234", modelo="gemini-3.1-flash-lite"):
    database.guardar_consumo({"momento": datetime(2026, mes, dia, 10).timestamp(), "uso": uso, "accion": accion,
                              "evaluacion": "Parcial", "modelo": modelo, "entrada": entrada, "salida": salida,
                              "cache": 0, "costo": costo, "clave_fin": clave})


fila(1, 9, "viejo", "Convertir un documento", 0.5)
fila(20, 11, "nov", "Convertir un documento", 0.02)
fila(2, 12, "a", "Cato: crear las preguntas", 0.01)
fila(2, 12, "a", "Cato: crear las preguntas", 0.004)
fila(12, 12, "b", "Sugerir respuesta", None, modelo="gemini-9-nuevo")
fila(12, 12, "c", "Sugerir respuesta", 1.0, clave="9999")

r = consumo.resumen("mes", CLAVE, ahora)
ok(r["total"]["usos"] == 2 and abs(r["total"]["costo"] - 0.014) < 1e-9, "este mes: dos usos con esta clave")
ok(r["total"]["sin_precio"] is True and r["usos"][0]["sin_precio"] is True, "se avisa de lo que no tiene precio")
ok(r["usos"][1]["entrada"] == 200, "las llamadas de un mismo uso van en un renglón")
ok("gemini" not in json.dumps(r), "el nombre del modelo no sale del servidor")
ok([u["accion"] for u in r["usos"]] == ["Sugerir respuesta", "Cato: crear las preguntas"], "lo más nuevo primero")
ok(r["otras_claves"] is True and r["clave_fin"] == "1234", "se dice que hay usos de otra clave")
ok(len(r["serie"]["puntos"]) == 12 and r["serie"]["paso"] == "dia" and r["serie"]["puntos"][1]["usos"] == 1,
   "un punto por día del mes, con los días vacíos")
ok(consumo.resumen("30", CLAVE, ahora)["total"]["usos"] == 3, "30 días incluye el de noviembre")
todo = consumo.resumen("todo", CLAVE, ahora)
ok(todo["total"]["usos"] == 4 and todo["serie"]["paso"] == "mes" and len(todo["serie"]["puntos"]) == 4,
   "todo: más de dos meses se agrupa por mes")
ok(consumo.resumen("todo", "", ahora)["total"]["usos"] == 5, "sin clave se muestra todo")
ok(consumo.resumen("loquesea", CLAVE, ahora)["periodo"] == "mes", "un periodo desconocido es «este mes»")

print("7. El registro tiene tope")
database.borrar_consumo()
_max = database.MAX_FILAS_CONSUMO
database.MAX_FILAS_CONSUMO = 3
for i in range(5):
    fila(1 + i, 12, f"u{i}", "Sugerir respuesta", 0.001)
ok([x["uso"] for x in database.leer_consumo(0)] == ["u2", "u3", "u4"], "se van las más viejas")
database.MAX_FILAS_CONSUMO = _max

print("8. Las rutas: la marca llega al hilo y el nombre de la actividad también")
database.borrar_consumo()
ia_gemini.get_api_key = lambda: CLAVE
credenciales.get_api_key = lambda: CLAVE
import ayuda_ia  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
import seguridad  # noqa: E402

requests.post = lambda *a, **k: _Resp([{**evento(USO), "candidates": [
    {"content": {"parts": [{"text": "Porque es la capital del país y sede del gobierno."}]}, "finishReason": "STOP"}]}])
c = TestClient(main.app, base_url="http://127.0.0.1:8000")
H = {"X-Conversor-Token": seguridad.TOKEN}
r = c.post("/api/retroalimentacion", json={"pregunta": {"type": "multichoice", "data": {
           "stem": "¿Capital de Panamá?", "options": {"A": "Colón", "B": "Panamá"}}}, "respuesta": {"type": "multichoice", "answer": "B"}},
           headers={**H, "X-Catedra-Actividad": "Parcial%20de%20Geograf%C3%ADa"})
ok(r.status_code == 200, f"la ayuda responde ({r.status_code})")
d = c.get("/api/consumo?periodo=todo", headers=H).json()
ok(d["total"]["usos"] == 1 and d["usos"][0]["accion"] == "Retroalimentación de una pregunta"
   and d["usos"][0]["evaluacion"] == "Parcial de Geografía", "queda con su acción y su actividad")
ok(database.leer_consumo(0)[0]["modelo"] == "gemini-3.1-flash-lite" and d["clave_fin"] == "1234" and "gemini" not in json.dumps(d),
   "se anota qué modelo contestó, pero no se muestra")
ok("capital" not in json.dumps(database.leer_consumo(0)).lower(), "nada de lo enviado o recibido se guarda")
ok(c.get("/api/consumo", headers={}).status_code == 401, "sin token no se lee")
ok(c.delete("/api/consumo", headers=H).status_code == 200 and database.leer_consumo(0) == [], "se puede borrar")

print("9. La conversión con avance corre en otro hilo: la marca también llega")
database.borrar_consumo()
requests.post = lambda *a, **k: _Resp([evento(USO)])
r = c.post("/api/parse_stream", files={"file": ("Parcial de redes.txt", ("Parcial de redes. Conteste cada pregunta con sus palabras, en el espacio indicado.\n" * 3).encode(), "text/plain")},
           headers={**H, "X-Catedra-Actividad": "Otra%20evaluaci%C3%B3n"})
filas_hilo = database.leer_consumo(0)
ok(r.status_code == 200 and len(filas_hilo) >= 1, f"se anotan las llamadas de la conversión ({len(filas_hilo)})")
ok({(f["accion"], f["evaluacion"]) for f in filas_hilo} == {("Convertir un documento", "Parcial de redes.txt")}
   and len({f["uso"] for f in filas_hilo}) == 1, "todas en un solo uso y con el nombre del archivo, no el de la cabecera")

print("10. Nombres y cifras raras")
ficha = consumo._uso.set({"id": "n1", "accion": "Cato: crear las preguntas", "evaluacion": ""})
consumo.nombrar("Redes", solo_si_falta=True)
consumo.nombrar("Otro tema", solo_si_falta=True)
ok(consumo._uso.get()["evaluacion"] == "Redes", "el tema de Cato solo llena el nombre que falta")
database.borrar_consumo()
consumo.registrar(modelo="gemini-3.1-flash-lite", entrada="muchos", salida=5)
ok(database.leer_consumo(0) == [], "una cifra que no es número no rompe la conversión ni se anota")
consumo._uso.reset(ficha)
ok(consumo.resumen("mes", CLAVE)["hay_registro"] is False, "sin filas no hay nada que borrar")
fila(1, 1, "antiguo", "Sugerir respuesta", 0.001, clave="9999")
r_mes = consumo.resumen("mes", CLAVE, ahora)
ok(r_mes["total"]["usos"] == 0 and r_mes["hay_registro"] is True, "lo de otra clave o de otro periodo se puede borrar")

print("11. Clave de pago sin saldo")
requests.post = lambda *a, **k: _Resp([], 402)
r = c.post("/api/retroalimentacion", json={"pregunta": {"type": "multichoice", "data": {
           "stem": "¿Capital de Panamá?", "options": {"A": "Colón", "B": "Panamá"}}}}, headers=H)
ok(r.status_code == 502 and "saldo" in r.json()["detail"], f"402: un mensaje que dice qué pasó ({r.status_code})")

print(("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS"))
sys.exit(1 if fallos else 0)
