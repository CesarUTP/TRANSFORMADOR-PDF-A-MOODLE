"""
test_cato_motor.py — el motor de Cato de punta a punta con una IA simulada: temas, «Tu toque», propuesta, crear,
corregir, comprobar y rehacer; y qué hace el código cuando la IA se equivoca.

    PYTHONUTF8=1 backend/venv/bin/python tests/test_cato_motor.py
"""

import json
import logging
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests")]
TMP = Path(tempfile.mkdtemp(prefix="catedra motor "))
os.environ["HOME"] = str(TMP / "home")
os.environ["LOCALAPPDATA"] = str(TMP / "home" / "AppData")
os.environ.pop("GEMINI_API_KEY", None)

import database  # noqa: E402

(TMP / "data").mkdir()
database.get_db_path = lambda: TMP / "data" / "exams_history.db"      # ANTES de importar main

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import asistente_ia as A  # noqa: E402
import cato_crear as C  # noqa: E402
import cato_plan as PL  # noqa: E402
import ia_proveedor  # noqa: E402
import ia_reintentos  # noqa: E402
import main  # noqa: E402
import seguridad  # noqa: E402
import traza_codigo as T  # noqa: E402
from calculo_seguro import calcular  # noqa: E402
from ia_simulada import IASimulada, activar, lineas_de  # noqa: E402
from importar_xml import importar_xml  # noqa: E402
from texto_rico import plano  # noqa: E402
from xml_builder import build_xml  # noqa: E402

logging.disable(logging.ERROR)
ia = IASimulada()
activar(lambda: ia)
assert ia_proveedor.proveedor_actual().nombre == "simulada-actual", "esta prueba nunca usa Gemini"
fallas = 0


ia_reintentos._esperar = lambda segundos: None      # los reintentos se prueban sin esperar de verdad


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


def codigo_de(fn, *a):
    try:
        fn(*a)
    except HTTPException as exc:
        return exc.status_code
    return 200


def nueva(**estropear):
    global ia
    ia = IASimulada()
    ia.estropear = estropear
    return ia


ENC = {"origen": "tema", "tema": "Gestión de la calidad", "evaluacion": "Quiz", "total": 10, "tipos": {"modo": "mezcla"},
       "exigencia": "equilibrada", "enfoque": [], "recursos": {}, "reglas": [],
       "temas": [{"nombre": "Aseguramiento", "peso": "mas", "trae": []}, {"nombre": "Costos", "peso": "normal", "trae": ["formula", "tabla"]},
                 {"nombre": "Control", "peso": "normal", "trae": ["tabla", "codigo"]}]}


def hacer(**mas):
    prop = PL.proponer({"encargo": {**ENC, **mas}})
    return prop, C.crear_evaluacion({"encargo": {**ENC, **mas}, "lineas": prop["lineas"], "titulo": prop.get("titulo") or "Quiz"})


def norm(enc):
    return A.normalizar_encargo({**ENC, **enc})


# ══════════════════════════════════════════════════════════════════════════
print("1. El esqueleto lo arma el código: cantidades, niveles, recursos, temas y casos")
# ══════════════════════════════════════════════════════════════════════════
bien, juntos = True, True
for total in range(1, 76):
    for enfoque in ([], ["casos"], ["problemas", "opinion"]):
        for rec in ({}, {"tabla": "muchas", "formula": "algunas", "codigo": "muchas"}):
            enc = norm({"total": total, "enfoque": enfoque, "casos": "casos" in enfoque, "recursos": rec})
            ls = PL.esqueleto(enc)
            bien &= len(ls) == total and [ln["orden"] for ln in ls] == list(range(1, total + 1))
            bien &= {t: sum(ln["tipo"] == t for ln in ls) for t in {ln["tipo"] for ln in ls}} == A.reparto_por_tipo(enc)
            trae = {t["nombre"]: t["trae"] for t in enc["temas"]}
            bien &= all(ln["recurso"] == "ninguno" or ln["recurso"] in trae[ln["tema"]] for ln in ls)
            for k in {ln["caso"] for ln in ls if ln["caso"]}:
                pos = [i for i, ln in enumerate(ls) if ln["caso"] == k]
                juntos &= pos == list(range(pos[0], pos[-1] + 1)) and len(pos) >= 2
ok(bien, "de 1 a 75 preguntas: total, tipos y recursos exactos; un recurso solo va donde el tema lo permite")
ok(juntos, "las de un mismo caso van seguidas y nunca hay un caso de una sola")
ls = PL.esqueleto(norm({"total": 20}))
ok(sum(ln["tema"] == "Aseguramiento" for ln in ls) > sum(ln["tema"] == "Costos" for ln in ls), "el tema con más peso lleva más preguntas")
ok(all(ln["nivel"] in A.NIVELES for ln in ls) and sum(ln["nivel"] in A.NIVELES[2:] for ln in ls) >= 10, "equilibrada: al menos la mitad pide aplicar o más")
ok(any(ln["recurso"] == "tabla" for ln in PL.esqueleto(norm({"total": 10, "recursos": {"tabla": "algunas"}}))), "«Tablas: algunas» deja alguna")
ok(not any(ln["recurso"] != "ninguno" for ln in PL.esqueleto(norm({"total": 30}))), "sin pedirlos, ningún recurso")

# ══════════════════════════════════════════════════════════════════════════
print("2. «Tu toque»: cada idea con su estado y su alcance")
# ══════════════════════════════════════════════════════════════════════════
nueva(toque=lambda d, t: {"ideas": [
    {"n": 1, "estado": "clara", "regla": "La fórmula aparece escrita.", "alcance": ["Las que piden resolver problemas", "algo inventado"]},
    {"n": 2, "estado": "vaga", "regla": "", "opciones": ["Usa cifras reales.", "", "a", 5, "b", "c"], "mensaje": "¿Cómo?"},
    {"n": 3, "estado": "inventado", "regla": "x"}, "mal"]})
r = PL.entender_toque({"encargo": ENC, "ideas": ["que salga la fórmula", "que sean buenas", "otra", "  ", 7]})
ok([x["estado"] for x in r["ideas"]] == ["clara", "vaga", "vaga"], "cada idea con su estado; lo que la IA inventa se trata como vaga")
ok(r["ideas"][0]["regla"] == "La fórmula aparece escrita" and all(a in {x["clave"] for x in r["alcances"]} for a in r["ideas"][0]["alcance"]), "el alcance son claves conocidas")
ok(len(r["ideas"][1]["opciones"]) == 3, "una idea vaga trae hasta tres maneras concretas de hacerla")
ok(codigo_de(PL.entender_toque, {"encargo": ENC, "ideas": []}) == 422, "sin ideas: 422")
regla = {"regla": "La fórmula aparece escrita", "alcance": ["tipo:numerical"]}
enc_r = norm({"reglas": [regla, {"regla": "Usa nombres del Caribe", "alcance": ["todas"]}]})
ok(PL.reglas_de(enc_r, {"tipo": "numerical", "nivel": "aplicar", "tema": "Costos", "recurso": "ninguno", "caso": 0}) == ["La fórmula aparece escrita", "Usa nombres del Caribe"]
   and PL.reglas_de(enc_r, {"tipo": "truefalse", "nivel": "aplicar", "tema": "Costos", "recurso": "ninguno", "caso": 0}) == ["Usa nombres del Caribe"],
   "cada pregunta recibe solo las reglas que le tocan")

# ══════════════════════════════════════════════════════════════════════════
print("3. De punta a punta: todos los tipos, con recursos, casos y reglas")
# ══════════════════════════════════════════════════════════════════════════
todos = {"total": 14, "tipos": {"modo": "personalizado", "cantidades": {"multichoice": 5, "truefalse": 2, "matching": 1, "cloze": 1, "shortanswer": 1, "numerical": 2, "essay": 2}},
         "recursos": {"tabla": "algunas", "formula": "algunas", "codigo": "algunas"}, "reglas": [{"regla": "Nombra a la empresa Marea", "alcance": ["todas"]}]}
nueva()
prop, sal = hacer(**todos)
qs, k = sal["questions"], sal["answer_key"]
ok(len(prop["lineas"]) == 14 and all(ln["idea"] and ln["reglas"] == ["Nombra a la empresa Marea"] for ln in prop["lineas"]), "la propuesta trae cada idea con sus reglas a la vista")
ok(len(qs) == 14 and [q["type"] for q in qs] == [ln["tipo"] for ln in prop["lineas"]], "llegan las 14, en el orden y con el tipo de la propuesta")
malos = [(q["num"], q["type"], q["data"]["avisos_ia"]) for q in qs if q["data"].get("avisos_ia")]
ok(not malos, f"bien hechas, ninguna lleva dudas ({malos})")
ok(all(q["data"].get("creada_ia") for q in qs), "todas van marcadas como escritas por Cato")
ricos = [q for q in qs if q["data"].get("rico")]
ok(len(ricos) >= 3 and all(plano(v) == q["data"][c] for q in ricos for c, v in q["data"]["rico"].items() if c in ("stem", "text")), "tablas y código llegan con su formato y su texto igual")
xml, _ = build_xml(qs, k)
vuelta = importar_xml(xml.encode("utf-8"))
ok(len(vuelta["questions"]) == 14 and "<table" in xml and xml.count("<graderinfo") == 2, "el Moodle XML se genera y se abre completo, con tabla y rúbricas")
nueva()
prop, sal = hacer(total=9, enfoque=["casos"], casos=True)
grupos = [q["data"].get("contexto") for q in sal["questions"]]
ok(len(sal["questions"]) == 9 and sum(bool(g) for g in grupos) == 3, f"«casos»: varias preguntas comparten su situación ({[(ln['caso'], ln['tipo']) for ln in prop['lineas']]} {ia.pasos()} {grupos})")

# ══════════════════════════════════════════════════════════════════════════
print("4. Cuando la IA se equivoca")
# ══════════════════════════════════════════════════════════════════════════
def primera_vez(fn):
    hecho = []

    def f(datos, texto):
        if not hecho:
            hecho.append(1)
            return fn(datos)
        return datos
    return f


SOLO_MC = {"total": 4, "tipos": {"modo": "solo_mc"}}


def cambiar(campo, valor, cual=0):
    def f(d):
        d["preguntas"][cual][campo] = valor
        return d
    return f


nueva(crear=primera_vez(lambda d: {"preguntas": d["preguntas"][1:]}))
_, sal = hacer(**SOLO_MC)
ok(len(sal["questions"]) == 4 and ia.pasos().count("crear") == 2, "si falta una pregunta, se pide sola otra vez")
nueva(crear=lambda d, t: {"preguntas": [q for q in d["preguntas"] if q["orden"] != 2]})
_, sal = hacer(**SOLO_MC)
ok(len(sal["questions"]) == 3 and sal["completeness_notice"], "si no vuelve ni así, se dice cuántas faltaron")
nueva(crear=lambda d, t: {"preguntas": []})
prop = PL.proponer({"encargo": {**ENC, **SOLO_MC}})
ok(codigo_de(C.crear_evaluacion, {"encargo": {**ENC, **SOLO_MC}, "lineas": prop["lineas"]}) == 502, "ninguna pregunta: 502 con su mensaje")
nueva(crear=primera_vez(cambiar("opciones", [{"texto": "A", "correcta": False}, {"texto": "B", "correcta": False}])))
_, sal = hacer(**SOLO_MC)
ok(len(sal["questions"]) == 4 and not any(q["data"]["avisos_ia"] for q in sal["questions"]), "sin correcta marcada: se escribe de nuevo")
REG = {**SOLO_MC, "reglas": [{"regla": "Nombra a la empresa Marea", "alcance": ["todas"]}]}
nueva(crear=primera_vez(cambiar("cumple", [])))
hacer(**REG)
ok(ia.pasos().count("crear") == 2, "si no demuestra que cumple «Tu toque», se escribe de nuevo")


def sin_regla(d, t):
    for q in d["preguntas"]:
        q["enunciado"], q["cumple"] = "Una empresa cualquiera.", [{"debe": 1, "trozo": "empresa Marea"}]
    return d


nueva(crear=sin_regla, comprobar=lambda d, t: {"respuestas": [{**r, "no_cumple": [1]} for r in d["respuestas"]]})
_, sal = hacer(**REG)
ok(all(any("no cumpla lo que pediste" in a for a in q["data"]["avisos_ia"]) for q in sal["questions"]), "si dice que cumple y no es cierto, sale en «Revisar»")
NUM = {"total": 2, "tipos": {"modo": "personalizado", "cantidades": {"numerical": 2}}, "enfoque": ["problemas"], "recursos": {"formula": "algunas"}}
nueva(crear=primera_vez(cambiar("respuesta_texto", "999")))
_, sal = hacer(**NUM)
ok(sal["answer_key"][1]["answer"] == "51", f"numérica con la clave mal: la operación manda ({sal['answer_key'][1]['answer']})")
COD = {"total": 3, "tipos": {"modo": "solo_mc"}, "recursos": {"codigo": "muchas"}, "temas": [{"nombre": "Ciclos", "trae": ["codigo"]}]}


def clave_del_codigo_mal(d, t):
    for q in d["preguntas"]:
        for i, o in enumerate(q["opciones"]):
            o["correcta"] = i == 2
    return d


nueva(crear=clave_del_codigo_mal)
_, sal = hacer(**COD)
con_codigo = [q for q in sal["questions"] if "range(" in q["data"]["stem"]]
ok(con_codigo and all(T.es_lo_mismo(T.lo_que_da([ln["text"] if isinstance(ln, dict) else ln for ln in _codigo], "¿Qué imprime el código?") or "", sal["answer_key"][q["num"]]["answer"].split(") ")[-1])
                      or q["data"]["avisos_ia"] for q in con_codigo for _codigo in [[x for x in q["data"]["stem"].splitlines() if "total" in x or "range(" in x]]),
   "código con la clave mal: se sigue el programa y se corrige o se avisa")
nueva(comprobar=lambda d, t: {"respuestas": [{**r, "respuesta": "Proceso inventado"} for r in d["respuestas"]]})
_, sal = hacer(**SOLO_MC)
ok(len(sal["questions"]) == 4 and all(q["data"]["avisos_ia"] for q in sal["questions"]), "si otra lectura contesta distinto, sale en «Revisar»")
nueva(**{p: lambda d, t: RuntimeError("se cayó") for p in ("comprobar", "resolver", "reclamar")})
_, sal = hacer(**SOLO_MC)
ok(len(sal["questions"]) == 4 and A.AVISO_SIN_COMPROBACION in sal["catedra_ia"]["avisos"], "si la comprobación falla, la evaluación llega y se dice")
nueva(comprobar=lambda d, t: {"respuestas": [{**r, "nivel": "recordar"} for r in d["respuestas"]]})
hacer(**SOLO_MC)
ok("rehacer" in str(ia.pedidos[-2:]) or ia.pasos().count("crear") >= 2, "las que se contestan de memoria se intentan de nuevo")
repetidas = {"n": 0}


def misma_idea(d, t):
    repetidas["n"] += 1
    for x in d["lineas"]:
        if repetidas["n"] == 1:
            x["idea"] = "Calcular la mediana de los sueldos"
    return d


nueva(propuesta=misma_idea)
prop = PL.proponer({"encargo": {**ENC, "total": 5}})
ok(len({ln["idea"] for ln in prop["lineas"]}) == 5, f"ideas repetidas en la propuesta: se piden otras ({[ln['idea'] for ln in prop['lineas']]})")

# «Completar» con signos que Moodle usa para otra cosa, o con una sola opción: el XML sale y se abre igual.
CLO = {"total": 2, "tipos": {"modo": "personalizado", "cantidades": {"cloze": 2}}}
for signos in (("|", "||"), ("/", "//"), ("}", "{"), ("~", "="), ("#", "%"), ("\\", "/"), ("a / b", "a"), ("x | y", "x"), ("[A]", "[B]"), ("=5", "5"), ("*", "**"), ("", "h")):
    def con_signos(d, t):
        for q in d["preguntas"]:
            q["enunciado"], q["huecos"] = "Se escribe [A] para unir y [B] para separar.", [
                {"marcador": m, "opciones": [{"texto": signos[i], "correcta": True}, {"texto": signos[1 - i], "correcta": False}, {"texto": "otro", "correcta": False}]} for i, m in enumerate("AB")]
        return d
    nueva(crear=con_signos)
    _, sal = hacer(**CLO)
    try:
        vuelta = importar_xml(build_xml(sal["questions"], sal["answer_key"])[0].encode("utf-8"))
        bien = [[h["options"][h["correct_idx"][0]] for h in vuelta["answer_key"][k]["huecos"]] for k in vuelta["answer_key"]]
        ok(len(sal["questions"]) == 2 and all(b == [x or "—" for x in signos] for b in bien), f"«Completar» con {signos}: llega a Moodle y vuelve igual {'' if len(bien) == 2 else bien}")
    except Exception as exc:  # noqa: BLE001 — la prueba dice cuál
        ok(False, f"«Completar» con {signos}: {type(exc).__name__} {str(exc)[:160]}")

# La reescrita se descarta (sigue dudosa), pero con las mismas opciones la otra lectura eligió otra: se dice en la que queda.
estado = type("E", (), {"preguntas": [{"num": 1, "type": "multichoice", "data": {"options": {"A": "Coger", "B": "Elegir"}}}], "claves": {1: {"correct_idx": [0]}}})
for respuesta, otras, espera in (("Elegir", {"A": "Elegir", "B": "Coger"}, ["Elegir"]), ("Coger", {"A": "Elegir", "B": "Coger"}, []), ("Elegir", {"A": "Elegir", "B": "Tomar"}, None)):
    vistas = {1: {}}
    C._lo_que_vio_de_mas(estado, vistas, 1, {"data": {"options": otras}}, {"respuesta": respuesta})
    ok(vistas[1].get("otras_defendibles") == espera, f"lo que vio la segunda lectura al descartar la reescrita ({respuesta}): {espera}")

# ══════════════════════════════════════════════════════════════════════════
print("5. Cambiar la propuesta")
# ══════════════════════════════════════════════════════════════════════════
nueva()
prop = PL.proponer({"encargo": ENC})
cuerpo = {"encargo": ENC, "lineas": prop["lineas"]}
mc = next(ln for ln in prop["lineas"] if ln["tipo"] == "multichoice" and ln["nivel"] == "aplicar")
otra = PL.otra_idea({**cuerpo, "orden": mc["orden"], "cambio": "otra"})["linea"]
mas = PL.otra_idea({**cuerpo, "orden": mc["orden"], "cambio": "mas"})["linea"]
menos = PL.otra_idea({**cuerpo, "orden": mc["orden"], "cambio": "menos"})["linea"]
ok(otra["idea"] != mc["idea"] and otra["nivel"] == "aplicar" and otra["tipo"] == "multichoice", "«Otra idea» cambia la idea, no el tipo ni el nivel")
ok((mas["nivel"], menos["nivel"]) == ("analizar", "comprender"), "«Más exigente» y «Más sencilla» mueven un nivel")
vf = [{**mc, "tipo": "matching", "nivel": "aplicar"}]
ok(codigo_de(PL.otra_idea, {"encargo": ENC, "lineas": vf, "orden": 1, "cambio": "mas"}) == 422, "un emparejamiento no da para más exigencia: se dice")
ok(codigo_de(PL.otra_idea, {**cuerpo, "orden": 99, "cambio": "otra"}) == 422, "una línea que no existe: 422")
casos = PL.proponer({"encargo": {**ENC, "enfoque": ["casos"], "casos": True, "total": 8}})["lineas"]
k1 = next(ln["caso"] for ln in casos if ln["caso"])
queda = [ln for ln in casos if ln["caso"] != k1] + [ln for ln in casos if ln["caso"] == k1][1:2]
ok(all(ln["caso"] != 1 or sum(x["caso"] == ln["caso"] for x in PL.lineas_validas(queda)) > 1 for ln in PL.lineas_validas(queda)), "si de un caso queda una sola pregunta, deja de ser caso")
for mal in (None, [], "x", [{}], [{"tipo": "video", "nivel": "aplicar"}], [prop["lineas"][0]] * 76):
    ok(codigo_de(PL.lineas_validas, mal) == 422, f"propuesta inservible ({str(mal)[:24]}): 422")

# ══════════════════════════════════════════════════════════════════════════
print("6. «Dame otra»: una pregunta suelta")
# ══════════════════════════════════════════════════════════════════════════
for tipo in A.TIPOS:
    nueva()
    una = C.crear_una({"tipo": tipo, "nivel": "aplicar", "tema": "Costos", "recurso": "ninguno", "caso": 0, "varias": False, "idea": "Decidir", "razonamiento": "",
                       "giro": "", "error_comun": "", "situacion": "", "datos": "", "orden": 7}, norm({"total": 1}), [])
    ok(una["pregunta"]["type"] == tipo and not una["pregunta"]["data"]["avisos_ia"], f"una de {A.NOMBRE_TIPO[tipo]}, comprobada")

# ══════════════════════════════════════════════════════════════════════════
print("7. Las cuentas y el código se siguen aquí, sin ejecutar nada")
# ══════════════════════════════════════════════════════════════════════════
for texto, bien in (("2 + 3*4", 14), ("(10-4)/3", 2), ("sqrt(16)", 4), ("2^3", 8), ("factorial(5)", 120)):
    v = calcular(texto)
    ok(v is not None and abs(v - bien) < 1e-9, f"{texto} = {bien}")
for texto in ("9**9**9", "__import__('os').system('ls')", "a+b", "", "1/0", "open('x')", "(" * 400, None, "10**400"):
    ok(calcular(texto) is None, f"no se calcula: {str(texto)[:30]!r}")
for lineas, bien in ((["s = 0", "for i in range(4):", "    s += i", "print(s)"], "6"), (["x = [1, 2, 3]", "x.append(4)", "print(len(x))"], "4"),
                     (["def f(n):", "    return 1 if n < 2 else n * f(n - 1)", "print(f(5))"], "120")):
    ok(T.lo_que_da(lineas, "¿Qué imprime el código?") == bien, f"{lineas[-1]} da {bien}")
for lineas in (["while True:", "    pass"], ["import os", "print(os.name)"], ["print(open('x').read())"], ["x = 'a' * 10**9", "print(x)"], ["print(().__class__)"], ["def f():", "    return f()", "print(f())"]):
    ok(T.lo_que_da(lineas, "¿Qué imprime el código?") is None, f"no se sigue: {lineas[0]}")

# ══════════════════════════════════════════════════════════════════════════
print("8. Rutas")
# ══════════════════════════════════════════════════════════════════════════
nueva()
c, H = TestClient(main.app, base_url="http://127.0.0.1:8000"), {"X-Conversor-Token": seguridad.TOKEN}


def fin(r):
    return [json.loads(x) for x in r.text.splitlines() if x.strip()][-1]


m = c.post("/api/asistente/material", files={"file": ("clase.txt", ("El aseguramiento audita los requisitos de calidad. " * 40).encode(), "text/plain")}, headers=H).json()
con = {"encargo": {**ENC, "origen": "material", "materiales": [m["id"]]}}
r = fin(c.post("/api/asistente/temas", json=con, headers=H))
ok(r["type"] == "result" and len(r["data"]["temas"]) == 3, "temas: avance y resultado en NDJSON")
r = c.post("/api/asistente/toque", json={**con, "ideas": ["usa ejemplos del mar"]}, headers=H)
ok(r.status_code == 200 and r.json()["ideas"][0]["estado"] == "clara", "tu toque")
p = fin(c.post("/api/asistente/propuesta", json=con, headers=H))["data"]
ok(len(p["lineas"]) == 10, "propuesta")
r = c.post("/api/asistente/otra_idea", json={**con, "lineas": p["lineas"], "orden": 2, "cambio": "otra"}, headers=H)
ok(r.status_code == 200 and r.json()["linea"]["orden"] == 2, "otra idea")
r = fin(c.post("/api/asistente/crear", json={**con, "lineas": p["lineas"], "titulo": "Quiz 1"}, headers=H))
ok(r["type"] == "result" and len(r["data"]["questions"]) == 10 and r["data"]["filename"] == "Quiz 1", "crear")
ok(c.post("/api/asistente/crear", json={"encargo": {"total": 3}}, headers=H).status_code == 422 and
   c.post("/api/asistente/propuesta", content=b"no es json", headers={**H, "Content-Type": "application/json"}).status_code == 422, "pedidos mal formados: 422 de inmediato")
r = c.post("/api/asistente/temas", json={"encargo": {**ENC, "origen": "material", "materiales": ["b" * 32]}}, headers=H)
ok(r.status_code == 404 and "vuelve a adjuntarlo" in r.json()["detail"], "archivo olvidado: 404 antes de llamar a la IA")
for raro in ({"exigencia": ["equilibrada"]}, {"exigencia": {"a": 1}}, {"tema": "Costos \ud83d"}, {"temas": [{"nombre": "Medio \ud83d", "trae": 5}]}, {"reglas": [{"regla": "x \ud83d", "alcance": "todas"}]},
             {"idioma": ["es"]}, {"recursos": [1]}, {"tipos": {"modo": "personalizado", "cantidades": {"multichoice": "dos"}}}, {"total": "\u0663"}, {"detalles": 7}, {"previas": [[]]}):
    r = c.post("/api/asistente/propuesta", content=json.dumps({"encargo": {**ENC, **raro}}), headers={**H, "Content-Type": "application/json"})
    ok(r.status_code in (200, 422) and (r.status_code == 422 or fin(r)["type"] == "result"), f"un encargo con un dato raro no da error interno: {list(raro.items())[0][0]} ({r.status_code})")
ia.sin_clave = True
ok(c.post("/api/asistente/propuesta", json={"encargo": ENC}, headers=H).status_code == 503, "sin clave de Gemini: 503 antes de llamar a la IA")
ok(c.post("/api/asistente/temas", json=con).status_code in (401, 403), "sin el token de la app no se entra")
ok(lineas_de("nada") == [], "(la IA simulada no inventa líneas)")

# El intérprete propio contra Python: las trampas de examen, igual que Python o sin seguir; nunca otra cosa.
TRAMPAS = {
    "def f(x, l=[]):\n    l.append(x)\n    return l\nf(1)\nprint(f(2))": "[1, 2]",
    "n = 5\ndef f(x=n):\n    return x\nn = 9\nprint(f())": "5",
    "a = [1]\nb = a\na += [2]\nprint(b)": "[1, 2]",
    "a = [1]\nb = a\na = a + [2]\nprint(b)": "[1]",
    "l = [1, 2, 2, 3]\nfor x in l:\n    if x == 2:\n        l.remove(x)\nprint(l)": "[1, 2, 3]",
    "l = [1, 2, 3, 4]\nfor x in l:\n    l.remove(x)\nprint(l)": "[2, 4]",
    "m = [[0] * 2] * 2\nm[0][0] = 1\nprint(m)": "[[1, 0], [1, 0]]",
    "d = {'a': 1, 'b': 2}\nprint(len(d.keys()), sorted(d.values()), list(d.items()))": "2 [1, 2] [('a', 1), ('b', 2)]",
    "for i, x in enumerate(['a', 'b']):\n    print(i, x)": "0 a\n1 b",
    # Lo que en Python da error, imprime otra cosa o depende de la versión, no se sigue.
    "x = 1\ndef f():\n    x += 1\n    return x\nprint(f())": None,
    "d = {'a': 1}\nprint(d.keys())": None, "z = zip([1], [2])\nprint(list(z))\nprint(list(z))": None,
    "a = 257\nb = 257\nprint(a is b)": None, "d = {'a': 1}\nfor k in d:\n    d['b'] = 2\nprint(d)": None,
    "l = [1, 2]\nfor x in l:\n    l.append(x)\nprint(l)": None,
}
mal = [c for c, da in TRAMPAS.items() if ((T.seguir(c) or {}).get("salida") or "").strip() != (da or "")]
ok(not mal, f"el código se sigue como lo haría Python ({len(TRAMPAS)} trampas) {mal[:1]}")
ok(T.lo_que_da(["x = 5"], "¿Qué tipo de dato contiene x?") is None and T.lo_que_da(["x = 5"], "¿Cuál es el valor inicial de x?") is None
   and T.lo_que_da(["x = 5"], "¿Cuál es el valor de x?") == "5", "solo contesta lo que de verdad se pregunta")

# ¿Sale del material? No hace falta que esté escrito igual: un caso práctico aplica una idea del material (medido con
# Gemini real el 23-dic-2026: 14 de 14 preguntas sin cita bien juzgadas, dos veces).
class _Mat:
    texto = ("La escorrentía es el agua que corre por la superficie hasta los ríos; aumenta cuando el suelo está cubierto de cemento. "
             "El caudal de un río se calcula multiplicando el área de su sección por la velocidad: Q = A x v. Una cuenca es el territorio que drena a un mismo río.")


FU = A.Fuentes([_Mat()])


def sale(tema, nivel, apoyo=None, fuente="", contexto="", **cruda):
    r = None if apoyo is None else {"apoyo": apoyo}
    return A.sale_del_material({"type": "multichoice", "data": {"nivel": nivel, "contexto": contexto}}, {"tema": tema, "fuente": fuente, **cruda}, FU, r)


ok(sale("Escorrentía", "aplicar", "aumenta cuando el suelo está cubierto de cemento"), "un caso práctico que aplica una idea del material: sin aviso")
ok(sale("Caudal", "aplicar", "Q = A x v"), "también si lo que se aplica es una fórmula")
ok(sale("Otra cosa", "recordar", "", fuente="Una cuenca es el territorio que drena a un mismo río"), "con la frase del material basta, diga lo que diga la otra lectura")
ok(not sale("Escorrentía", "aplicar", ""), "el tema está, pero lo que hace falta para contestar no (un método que el material no explica): con aviso")
ok(not sale("Ríos de Asia", "recordar", "El Yangtsé es el río más largo de Asia"), "un apoyo inventado, que no está en el material, no vale")
ok(sale("Escorrentía", "aplicar") and not sale("Contabilidad", "aplicar"), "sin la otra lectura: decide si el tema que se aplica está en el material")
ok(sale("Cuenca", "recordar", respuesta_texto="territorio que drena a un río") and not sale("Caudal", "recordar", respuesta_texto="2010"),
   "…y en una de recordar, si está la respuesta")
ok(not sale("", "aplicar") and not A.sale_del_material({"type": "cloze", "data": {}}, {"huecos": [None, {"opciones": None}], "opciones": None}, FU, {"apoyo": 7}), "datos raros: no se cae")

# Los mismos casos que comprueba la pantalla (tests/test_frontend.mjs): las dos cuentas no pueden separarse.
casos = json.loads((Path(__file__).parent / "casos_cato.json").read_text(encoding="utf-8"))
CUENTAS = {"mezcla": lambda n, q: A._mezcla(n, **q), "complementar": lambda n, prev, q: A.reparto_complementario(n, prev, **q),
           "minutos": A.minutos_estimados, "nivel_vecino": PL.nivel_vecino, "no_cabe": lambda m, d: bool(A.no_cabe(m, d))}
for grupo, cuenta in CUENTAS.items():
    mal = [x for x in casos[grupo] if cuenta(*x[:-1]) != x[-1]]
    ok(casos[grupo] and not mal, f"casos compartidos con la pantalla: {grupo} ({len(casos[grupo])}) {mal[:2] if mal else ''}")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
