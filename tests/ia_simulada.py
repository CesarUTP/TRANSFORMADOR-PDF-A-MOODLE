"""
ia_simulada.py — una IA de mentira para Cato: contesta cada paso (temas, tu toque, propuesta, crear, comprobar…) con
preguntas bien hechas según el plan que recibe. Sin red. La usan las pruebas y la demostración.

`estropear` = {"nombre del paso": función(datos, texto) → datos} para ver qué hace el código cuando la IA se equivoca.
"""

import json
import os
import re

import ia_prompts as P
import ia_proveedor
from ia_proveedor import ProveedorIA, RespuestaIA

PASOS = {id(P.TEMAS_SCHEMA): "temas", id(P.TOQUE_SCHEMA): "toque", id(P.PROPUESTA_SCHEMA): "propuesta", id(P.CREAR_SCHEMA): "crear",
         id(P.EQUILIBRAR_SCHEMA): "equilibrar", id(P.TILDES_SCHEMA): "tildes", id(P.COMPROBAR_SCHEMA): "comprobar",
         id(P.FORMATO_SCHEMA): "formato", id(P.RESOLVER_SCHEMA): "resolver", id(P.LEER_SCHEMA): "leer", id(P.JUZGAR_SCHEMA): "juzgar",
         id(P.RECLAMAR_SCHEMA): "reclamar", id(P.FALLO_SCHEMA): "fallo", id(P.CONJUNTO_SCHEMA): "conjunto"}
LINEA = re.compile(r"^(\d+)\. .*?\((\w+)\).*? · nivel (\w+) · tema <<<(.*?)>>> · recurso: (\w+)(?: · CASO (\d+))?", re.M)
DEBE = re.compile(r"^   DEBE \((\d+)\): (.*?)\.$", re.M)
VACIA = {"orden": 0, "tema": "", "nivel": "aplicar", "tipo": "", "fuente": "", "enunciado_compartido": "", "sigue_enunciado_compartido": False,
         "enunciado": "", "formula": "", "tabla": [], "codigo": [], "pregunta": "", "solucion": "", "operacion": "", "opciones": [],
         "items_izquierda": [], "items_derecha": [], "parejas": [], "huecos": [], "elementos": [], "respuesta_texto": "", "retroalimentacion": "",
         "rubrica": [], "cumple": []}
ETAPAS = ("Registrar", "Preparar", "Empacar", "Entregar", "Cobrar")
NIVEL = "¿Con qué proceso se resuelve la situación número {n} del caso {n}?"


def activar(cual):
    """Pone a `cual()` como la IA de la app y BLOQUEA Gemini: en desarrollo hay una clave de verdad en el equipo, y una
    prueba que olvide elegir la IA simulada haría llamadas reales (pasó el 23-dic-2026)."""
    def prohibido():
        raise AssertionError("Una prueba con IA simulada intentó usar Gemini de verdad.")
    ia_proveedor.registrar_proveedor("gemini", prohibido)
    ia_proveedor.registrar_proveedor(IASimulada.nombre, lambda: _Actual(cual))
    os.environ["CONVERSOR_PROVEEDOR_IA"] = IASimulada.nombre


def lineas_de(texto):
    """[(orden, tipo, nivel, tema, recurso, caso, [reglas])] del plan que lee la IA."""
    marcas = list(LINEA.finditer(texto))
    salida = []
    for m, sig in zip(marcas, marcas[1:] + [None]):
        bloque = texto[m.end():sig.start() if sig else len(texto)]
        salida.append((int(m[1]), m[2], m[3], m[4], m[5], int(m[6] or 0), [r for _, r in DEBE.findall(bloque)]))
    return salida


def en_partes(texto):
    """Un enunciado escrito, como lo devuelve la IA al agregar formato."""
    return [{"tipo": "texto", "texto": texto, "filas": [], "lineas": []}]


class IASimulada(ProveedorIA):
    nombre = "simulada-cato"

    def __init__(self):
        self.estropear, self.pedidos, self.claves = {}, [], {}
        self.sin_clave, self.vistos = False, set()

    def comprobar_listo(self):
        if self.sin_clave:
            from ia_proveedor import IASinClaveError
            raise IASinClaveError("Falta tu clave de Gemini.")

    def generar(self, partes, *, instruccion="", esquema=None, temperatura=0.0, max_tokens=None, stream=True, on_texto=None, timeout=60, cache=None, razonamiento=None):
        texto = "\n\n".join(p.texto or "" for p in partes)
        paso = PASOS.get(id(esquema), "otro")
        self.pedidos.append((paso, texto))
        datos = getattr(self, "_" + paso, lambda t: {})(texto)
        if paso in self.estropear:
            datos = self.estropear[paso](datos, texto)
        if isinstance(datos, Exception):
            raise datos
        return RespuestaIA(text=json.dumps(datos, ensure_ascii=False), finish_reason="STOP")

    def pasos(self):
        return [p for p, _ in self.pedidos]

    def _temas(self, texto):
        return {"titulo": "Gestión de la calidad", "advertencia": "", "temas": [
            {"nombre": "Aseguramiento de la calidad", "idea": "Auditar los requisitos y los resultados.", "peso": "alto", "trae": []},
            {"nombre": "Costo de la calidad", "idea": "Prevención, evaluación y fallas.", "peso": "medio", "trae": ["formula", "tabla"]},
            {"nombre": "Control de calidad", "idea": "Registrar resultados y recomendar cambios.", "peso": "medio", "trae": ["tabla", "codigo"]}]}

    def _toque(self, texto):
        ideas = re.findall(r"^(\d+)\. <<<(.*?)>>>", texto.split("IDEAS\n")[-1], re.M)
        return {"ideas": [{"n": int(n), "estado": "clara", "regla": x, "alcance": ["Todas"], "opciones": [], "mensaje": ""} for n, x in ideas]}

    def _formato(self, texto):
        """Lo que hace la de verdad en el caso fácil: envolver la fórmula que ve escrita como texto."""
        campos = re.findall(r"^(?:(\w)\) )?<<<(.*?)>>>", texto, re.M | re.S)
        listo = [(L, re.sub(r"\b[a-z]\^\d(?: [-+] \d+)?", lambda m: f"\\({m[0]}\\)", t)) for L, t in campos]
        return {"enunciado": en_partes(listo[0][1]), "opciones": [{"letra": L, "texto": t} for L, t in listo[1:]]}

    def _propuesta(self, texto):
        self.vuelta = getattr(self, "vuelta", 0) + 1
        return {"lineas": [{"orden": n, "datos": f"Una empresa gasta {n * 7 + 100} dólares", "idea": f"Decidir el proceso {n}{'abcdefgh'[self.vuelta % 8] * 3} en {tema}",
                            "razonamiento": "Comparar y decidir", "giro": "", "error_comun": "Confundir los procesos",
                            "caso": f"La empresa número {caso} fabrica piezas y anota sus gastos cada mes." if caso else ""}
                           for n, tipo, nivel, tema, rec, caso, _ in lineas_de(texto)]}

    def _crear(self, texto):
        plan = texto.split("PLAN APROBADO\n")[-1]
        return {"preguntas": [self.pregunta(*ln) for ln in lineas_de(plan)]}

    def pregunta(self, n, tipo, nivel, tema, recurso, caso, reglas):
        q = {**json.loads(json.dumps(VACIA)), "orden": n, "tipo": tipo, "nivel": nivel, "tema": tema,
             "enunciado": f"En la situación {n} una empresa anota {n * 10 + 5} piezas. " + " ".join(reglas) + ".", "solucion": "Se compara y se decide."}
        q["pregunta"] = f"¿Qué proceso conviene en la situación {n} de {tema}?"
        if caso:
            primera = (caso, "caso") not in self.vistos
            self.vistos.add((caso, "caso"))
            q["enunciado_compartido"] = f"La empresa número {caso} fabrica piezas y anota sus gastos cada mes." if primera else ""
            q["sigue_enunciado_compartido"] = not primera
        q["cumple"] = [{"debe": i, "trozo": r} for i, r in enumerate(reglas, 1)]
        if recurso == "tabla":
            q["tabla"] = [["Mes", "Piezas"], ["Enero", str(n * 10 + 5)], ["Febrero", str(n * 10 + 9)]]
        elif recurso == "formula":
            q["formula"] = "C = P + E + F"
        elif recurso == "codigo":
            q["codigo"] = ["total = 0", f"for i in range({n + 2}):", "    total += i", "print(total)"]
        if tipo == "multichoice":
            textos = [f"Proceso {x} {n}" for x in ("alfa", "beta", "gama", "teta")]
            q["opciones"] = [{"texto": t, "correcta": i == n % 4, "retroalimentacion": ""} for i, t in enumerate(textos)]
            if recurso == "codigo":
                bien = sum(range(n + 2))
                q["pregunta"] = "¿Qué imprime el código?"
                q["opciones"] = [{"texto": str(bien + d), "correcta": d == 0, "retroalimentacion": ""} for d in (0, 1, 2, 3)]
            self.claves[n] = [o["texto"] for o in q["opciones"] if o["correcta"]]
        elif tipo == "truefalse":
            q.update(enunciado=f"La empresa {n} necesita auditar sus {n * 10 + 5} requisitos de {tema}. " + " ".join(reglas), pregunta="", respuesta_texto="Verdadero" if n % 2 else "Falso")
            self.claves[n] = [q["respuesta_texto"]]
        elif tipo == "numerical":
            q.update(pregunta=f"¿Cuántas piezas suman {n * 10} y {n + 40}?", operacion=f"{n * 10} + {n + 40}", respuesta_texto=str(n * 11 + 40))
            self.claves[n] = [q["respuesta_texto"]]
        elif tipo == "shortanswer":
            q.update(pregunta=f"¿Cómo se llama el proceso que revisa las {n * 10 + 5} piezas?", respuesta_texto=f"Inspección{'xyzvw'[n % 5]}")
            self.claves[n] = [q["respuesta_texto"]]
        elif tipo == "matching":
            q.update(enunciado="", pregunta=f"Relaciona cada proceso de la empresa {n} con lo que hace.", items_izquierda=[f"Proceso {i}" for i in range(1, 6)],
                     items_derecha=[f"Tarea {x} de la empresa {n}" for x in "abcdef"], parejas=[{"izquierda": i, "derecha": i} for i in range(1, 6)])
        elif tipo == "cloze":
            q.update(enunciado=f"La empresa {n} usa [A] para prevenir, [B] para revisar y [C] para anotar." + (" " + " ".join(reglas) if reglas else ""), pregunta="",
                     huecos=[{"marcador": m, "opciones": [{"texto": f"{t} {n}", "correcta": i == 0} for i, t in enumerate(ts)]}
                             for m, ts in (("A", ("auditoría", "compra", "venta")), ("B", ("inspección", "cobro", "envío")), ("C", ("registro", "pago", "viaje")))])
        elif tipo == "ordering":
            q.update(enunciado=f"Ordena las etapas del pedido {n}, desde que se recibe hasta que se cobra." + (" " + " ".join(reglas) if reglas else ""), pregunta="",
                     elementos=[f"{x} el pedido {n}" for x in ETAPAS])
        else:
            q["rubrica"] = [{"criterio": "Conceptos", "descripcion": "Usa bien los costos"}, {"criterio": "Razonamiento", "descripcion": "Justifica con el caso"}]
        return q

    def _comprobar(self, texto):
        salida = []
        material = re.search(r"<<<MATERIAL «[^\n]*\n(.*?)\nMATERIAL>>>", texto, re.S)
        apoyo = " ".join(material[1].split()[:8]) if material else ""
        for bloque in re.split(r"^PREGUNTA (?=\d+ \()", texto, flags=re.M)[1:]:
            n = int(bloque.split(" ", 1)[0])
            salida.append({"orden": n, "pasos": "", "respuesta": self.contestar(n, bloque), "otras_defendibles": [], "no_cumple": [], "apoyo": apoyo, "nivel": "analizar"})
        return {"respuestas": salida}

    # ¿Es cierta la clave? (3.36). De fábrica, todo confirmado; una prueba lo estropea con `estropear`.
    @staticmethod
    def _numeros(texto):
        return [int(n) for n in re.findall(r"^PREGUNTA (\d+) \(", texto, re.M)]

    def _resolver(self, texto):
        return {"respuestas": [{"orden": n, "comprobable": False, "programa": [], "antes": [], "despues": [], "pasos": "", "respuesta": "La de la clave", "varias": ""}
                               for n in self._numeros(texto)]}

    def _leer(self, texto):
        return {"respuestas": [{"orden": n, "regla": "Se cumple", "respuesta": "La de la clave", "valor": ""} for n in self._numeros(texto)]}

    def _juzgar(self, texto):
        return {"respuestas": [{"orden": n, "pasos": "", "veredicto": "bien", "motivo": ""} for n in self._numeros(texto)]}

    def _reclamar(self, texto):
        return {"respuestas": [{"orden": n, "prueba": "", "reclamo": False, "argumento": ""} for n in self._numeros(texto)]}

    def _fallo(self, texto):
        return {"respuestas": [{"orden": n, "pasos": "", "fallo": "no procede", "motivo": ""} for n in self._numeros(texto)]}

    def _conjunto(self, texto):
        return {"defectos": []}

    def contestar(self, n, bloque):
        """La respuesta correcta de lo que escribió `pregunta`, leída como la lee un estudiante (las opciones ya van mezcladas)."""
        if "(emparejamiento" in bloque:
            izq = {v: k for k, v in re.findall(r"^  (\w+)\) (Proceso \d)", bloque, re.M)}
            der = {v: k for k, v in re.findall(r"^  (\w+)\) Tarea (\w)", bloque, re.M)}
            return "; ".join(f"{izq[f'Proceso {i}']}-{der['abcde'[i - 1]]}" for i in range(1, 6) if f"Proceso {i}" in izq)
        if "(completar" in bloque:
            m = re.search(r"La empresa (\d+)", bloque)
            return f"A: auditoría {m[1]}; B: inspección {m[1]}; C: registro {m[1]}" if m else ""
        if "(ordenar" in bloque:
            letra = {v: k for k, v in re.findall(r"^  (\w)\) (\w+) el pedido", bloque, re.M)}
            return ", ".join(letra[x] for x in ETAPAS if x in letra)
        m = re.search(r"suman (\d+) y (\d+)", bloque)
        if m:
            return str(int(m[1]) + int(m[2]))
        m = re.search(r"range\((\d+)\)", bloque)
        if m and "(selección" in bloque:
            return str(sum(range(int(m[1]))))
        orden = re.search(r"situación (\d+)|empresa (\d+) necesita|las (\d+) piezas", bloque)
        k = n if not orden else int(orden[1] or orden[2] or (int(orden[3]) - 5) // 10)
        return "; ".join(self.claves.get(k, []))


class _Actual(ProveedorIA):
    """Pasa cada petición a la IA simulada del momento (las pruebas la cambian entre caso y caso)."""
    nombre = "simulada-actual"

    def __init__(self, cual):
        self.cual = cual

    def comprobar_listo(self):
        self.cual().comprobar_listo()

    def generar(self, partes, **mas):
        return self.cual().generar(partes, **mas)
