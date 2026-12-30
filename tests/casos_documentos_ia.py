"""
casos_documentos_ia.py — segundo banco de la 3.34: documentos escritos a mano, cada uno con UNA forma rara de entregar un examen
o su clave (inglés, seis opciones, varias correctas, ✓ en la opción, justificaciones largas, clave antes del examen, tras cada
parte u horizontal, banco de palabras, numeración propia de Word…) y con su verdad. Las trampas no tienen clave, o traen la de
otro examen: ahí ninguna respuesta puede salir del documento.

Cada caso: (nombre, texto en Markdown, preguntas). Cada pregunta, en el orden del documento:
    ("mc", enunciado, [opciones], correcta | [correctas] | None)      ("vf", enunciado, True | False | None)
    ("co", "texto con {respuesta} en cada espacio" | "… {}" sin ella)  ("sa" | "nu", enunciado, respuesta | None)
    ("pa", enunciado, [A], [B], [índice en B de cada A] | None)        ("en", enunciado)

    PYTHONUTF8=1 python tests/casos_documentos_ia.py [raíz del motor] [parte del nombre]      mide y lista los fallos
"""

import copy
import io
import re
import sys
from pathlib import Path

import banco_documentos_ia as banco

SOL = ("¿Cuál es el planeta más grande del sistema solar?", ["Marte", "Júpiter", "Venus", "Mercurio"])
SANGRE = ("¿Qué órgano bombea la sangre?", ["El corazón", "El hígado", "El riñón", "El pulmón"])
GAS = ("¿Cuál de estos gases es el más abundante en el aire?", ["Oxígeno", "Argón", "Dióxido de carbono", "Nitrógeno"])
HUESOS = ("¿Cuántos huesos tiene un adulto, aproximadamente?", ["106", "156", "206", "306"])
TERM = "¿Cómo se llama el instrumento que mide la temperatura?"
BRASIL = "¿Qué idioma se habla en Brasil?"
A_, B_ = ["Célula", "Tejido", "Órgano"], ["Conjunto de células parecidas", "Conjunto de tejidos con una función", "Unidad básica de la vida"]
PAR = [2, 0, 1]
UNIR = "Relacione cada término con su definición."


def mc(x, r, ops=None):
    return ("mc", x[0], ops or x[1], r)


def lista(x, n, forma="{a}) {o}", ops=None):
    return f"{n}. {x[0]}\n" + "\n".join(forma.format(a="abcdefgh"[i], A="ABCDEFGH"[i], o=o) for i, o in enumerate(ops or x[1]))


TRES = [mc(SOL, 1), mc(SANGRE, 0), mc(GAS, 3)]
TRES_SIN = [mc(SOL, None), mc(SANGRE, None), mc(GAS, None)]
T3 = "\n\n".join(lista(x, i + 1) for i, x in enumerate((SOL, SANGRE, GAS)))
VF3 = [("vf", "El Sol es una estrella.", True), ("vf", "La Luna produce su propia luz.", False), ("vf", "Un triángulo tiene tres lados.", True)]
VF3_SIN = [(t, e, None) for t, e, _ in VF3]


def clave(texto, preguntas=None, base=None):
    return f"{base or T3}\n## Clave de respuestas\n{texto}", preguntas or TRES


def vf(desde=1, cola=""):
    return "\n".join(f"{desde + i}. {e}{cola}" for i, (_, e, _r) in enumerate(VF3))


CASOS = [
    ("ingles", f"""# Midterm Exam
## Part I. Multiple Choice (3 points)
{T3}
## Part II. True or False
{vf(4)}
## Answer Key
**Part I.** 1. b, 2. a, 3. d
**Part II.** 4. True, 5. False (it reflects sunlight), 6. True""", TRES + VF3),
    ("ingles_tf", f"""## Section A: True/False
{vf(1, " (T / F)")}
## Section B: Short Answer
4. {TERM}
5. {BRASIL}
## Answer Key
Section A
1. T
2. F – It reflects the light of the Sun.
3. T
Section B
4. Termómetro
5. Portugués""", VF3 + [("sa", TERM, "Termómetro"), ("sa", BRASIL, "Portugués")]),
    ("seis_opciones", f"""## I. Selección múltiple
{lista(SOL, 1, ops=["Marte", "Júpiter", "Venus", "Mercurio", "Urano", "Neptuno"])}
{lista(GAS, 2, ops=["Oxígeno", "Argón", "Helio", "Neón", "Ozono", "Nitrógeno"])}
## Clave
1-b
2-f""", [mc(SOL, 1, ["Marte", "Júpiter", "Venus", "Mercurio", "Urano", "Neptuno"]), mc(GAS, 5, ["Oxígeno", "Argón", "Helio", "Neón", "Ozono", "Nitrógeno"])]),
    ("varias_correctas", f"""## Selección múltiple (puede haber más de una correcta)
1. ¿Cuáles son planetas rocosos?
A) Marte
B) Júpiter
C) Venus
D) Saturno

{lista(SANGRE, 2, "{A}) {o}")}

3. Marque los números pares.
A) 2
B) 3
C) 4
D) 6
## Respuestas correctas
1. A y C
2. A
3. A, C, D""", [("mc", "¿Cuáles son planetas rocosos?", ["Marte", "Júpiter", "Venus", "Saturno"], [0, 2]), mc(SANGRE, 0),
                  ("mc", "Marque los números pares.", ["2", "3", "4", "6"], [0, 2, 3])]),
    ("chulo_en_opcion", f"""## Selección múltiple
1. {SOL[0]}
a) Marte
b) Júpiter ✅
c) Venus
d) Mercurio
2. {SANGRE[0]}
a) El corazón ✅
b) El hígado
c) El riñón
d) El pulmón""", TRES[:2]),
    ("negrita_y_flecha", f"""## Selección múltiple
1. {SOL[0]}
a) Marte
**b) Júpiter**
c) Venus
d) Mercurio
2. {SANGRE[0]}
**a) El corazón**
b) El hígado
c) El riñón
d) El pulmón""", TRES[:2]),
    ("justificaciones", f"""## Preguntas
{T3}
---
## ✅ Respuestas y justificación
**1. b) Júpiter**
*Justificación:* Júpiter tiene un diámetro de unos 143 000 km, 11 veces el de la Tierra. Marte, Venus y Mercurio son rocosos y mucho más pequeños.
**2. a) El corazón**
*Justificación:* El corazón impulsa la sangre. El hígado (opción b) la filtra y el pulmón (opción d) la oxigena.
**3. d) Nitrógeno**
*Justificación:* Representa cerca del 78 % del aire; el oxígeno, el 21 %.""", TRES),
    ("tabla_con_justificacion", f"""## Preguntas
{T3}
## Solucionario
| Pregunta | Respuesta correcta | Justificación |
|---|---|---|
| 1 | B | Es el mayor de los ocho planetas |
| 2 | A | Impulsa la sangre por el cuerpo |
| 3 | D | Forma el 78 % del aire |""", TRES),
    ("tabla_letra_y_texto", f"""{T3}
## Hoja de respuestas del docente
| # | Letra | Respuesta | Puntos |
|---|---|---|---|
| 1 | b | Júpiter | 5 |
| 2 | a | El corazón | 5 |
| 3 | d | Nitrógeno | 5 |""", TRES),
    ("tabla_horizontal", f"""{T3}
## Clave
| Pregunta | 1 | 2 | 3 |
|---|---|---|---|
| Respuesta | B | A | D |""", TRES),
    ("clave_antes", f"""# Examen de ciencias
## Clave de respuestas (docente)
1. b
2. a
3. d
4. V
5. F
6. V
## Selección múltiple
{T3}
## Verdadero o falso
{vf(4)}""", TRES + VF3),
    ("clave_tras_cada_parte", f"""## Parte 1. Selección múltiple
{T3}
**Respuestas de la parte 1:** 1-b, 2-a, 3-d
## Parte 2. Verdadero o falso
{vf(1)}
**Respuestas de la parte 2:** 1-V, 2-F, 3-V""", TRES + VF3),
    ("banco_de_palabras", """## Completar
Use el banco de palabras: París, evaporación, membrana, Roma.
1. La capital de Francia es ________ y la de Italia es ________.
2. El agua pasa de líquido a gas por ________.
3. La célula está rodeada por una ________.
## Clave
1. París, Roma
2. evaporación
3. membrana""", [("co", "La capital de Francia es {París} y la de Italia es {Roma}."), ("co", "El agua pasa de líquido a gas por {evaporación}."),
                  ("co", "La célula está rodeada por una {membrana}.")]),
    ("subrayado_corto", """## Llene los espacios
1. La capital de Francia es ___.
2. El metal líquido a temperatura ambiente es el ___.
## Respuestas:
1. París
2. mercurio""", [("co", "La capital de Francia es {París}."), ("co", "El metal líquido a temperatura ambiente es el {mercurio}.")]),
    ("respuesta_en_el_espacio", """## Completar (versión del docente)
1. La capital de Francia es **París**.
2. El agua hierve a **100** grados.
3. La célula está rodeada por una **membrana** y guarda el material genético en el **núcleo**.""", [("co", "La capital de Francia es {}."), ("co", "El agua hierve a {} grados."),
        ("co", "La célula está rodeada por una {} y guarda el material genético en el {}.")]),
    ("dos_claves_por_parte_tabla", f"""## I. Selección única
{T3}
## II. Verdadero o falso
{vf(1)}
## III. Emparejamiento
{UNIR}
| Columna A | Columna B |
|---|---|
| 1. Célula | a. Conjunto de células parecidas |
| 2. Tejido | b. Conjunto de tejidos con una función |
| 3. Órgano | c. Unidad básica de la vida |
## Clave de respuestas
| I | II | III |
|---|---|---|
| 1. b | 1. V | 1. c |
| 2. a | 2. F | 2. a |
| 3. d | 3. V | 3. b |""", TRES + VF3 + [("pa", UNIR, A_, B_, PAR)]),
    ("pareo_texto", f"""## Relacionar columnas
{UNIR}
**Términos**
1. Célula
2. Tejido
3. Órgano
**Definiciones**
( ) Conjunto de células parecidas
( ) Conjunto de tejidos con una función
( ) Unidad básica de la vida
## Respuestas
Célula → Unidad básica de la vida
Tejido → Conjunto de células parecidas
Órgano → Conjunto de tejidos con una función""", [("pa", UNIR, A_, B_, PAR)]),
    ("pareo_letras_numeros", f"""## Parte I: Pareo
{UNIR}
| Término | Definición |
|---|---|
| A. Célula | 1. Conjunto de células parecidas |
| B. Tejido | 2. Conjunto de tejidos con una función |
| C. Órgano | 3. Unidad básica de la vida |
## Clave
A-3, B-1, C-2""", [("pa", UNIR, A_, B_, PAR)]),
    ("puntaje_en_cada_una", f"""## Selección múltiple
1. (2 pts) {SOL[0]}
a) Marte
b) Júpiter
c) Venus
d) Mercurio
2. (3 pts) {SANGRE[0]}
a) El corazón
b) El hígado
c) El riñón
d) El pulmón
## Clave de corrección
1. b (2 pts)
2. a (3 pts)
Total: 5 pts""", TRES[:2]),
    ("dificultad_y_tema", f"""**Pregunta 1** *(Fácil)*
{SOL[0]}
A. Marte
B. Júpiter
C. Venus
D. Mercurio
**Respuesta correcta:** B
**Tema:** Astronomía
**Nivel:** Recordar

**Pregunta 2** *(Media)*
{SANGRE[0]}
A. El corazón
B. El hígado
C. El riñón
D. El pulmón
**Respuesta correcta:** A
**Tema:** Biología
**Nivel:** Comprender""", TRES[:2]),
    ("respuesta_y_explicacion_debajo", f"""{lista(SOL, 1, "{A}) {o}")}
> **Respuesta:** B) Júpiter. **Explicación:** es once veces más ancho que la Tierra; A) Marte es rocoso.

{lista(SANGRE, 2, "{A}) {o}")}
> **Respuesta:** A) El corazón. **Explicación:** el hígado filtra.""", TRES[:2]),
    ("vf_debajo_con_justificacion", """## Verdadero o Falso
1. El Sol es una estrella.
Respuesta: Verdadero.
2. La Luna produce su propia luz.
Respuesta: Falso. Justificación: es falso que produzca luz; es verdadero que refleja la del Sol.
3. Un triángulo tiene tres lados.
Respuesta: Verdadero.""", VF3),
    ("vf_con_opciones", f"""## Verdadero o falso
1. El Sol es una estrella.
( ) Verdadero
( ) Falso
2. La Luna produce su propia luz.
( ) Verdadero
( ) Falso
## Respuestas
1. Verdadero
2. Falso""", VF3[:2]),
    ("vf_en_tabla", """## Verdadero o falso
| N.º | Afirmación | V | F |
|---|---|---|---|
| 1 | El Sol es una estrella. | | |
| 2 | La Luna produce su propia luz. | | |
| 3 | Un triángulo tiene tres lados. | | |
## Clave
1 V · 2 F · 3 V""", VF3),
    ("vf_solo_falsas", f"""## Cierto o falso
{vf()}
## Clave
Ciertas: 1, 3
Falsas: 2""", VF3),
    ("mayusculas_seguidas", f"""{T3}
RESPUESTAS: B A D""", TRES),
    ("numeros_y_letra_pegados", f"""{T3}
Respuestas: 1b 2a 3d""", TRES),
    ("numerica_con_unidades", """## Problemas
1. Un auto recorre 150 km en 2 horas. ¿Cuál es su velocidad media en km/h?
2. ¿Cuánto es el 15 % de 80?
3. ¿Cuál es el área de un cuadrado de lado 1,5 m, en metros cuadrados?
## Solucionario
1. v = d / t = 150 / 2 = **75 km/h**
2. **12**
3. **2,25 m²**""", [("nu", "Un auto recorre 150 km en 2 horas. ¿Cuál es su velocidad media en km/h?", "75"), ("nu", "¿Cuánto es el 15 % de 80?", "12"),
                     ("nu", "¿Cuál es el área de un cuadrado de lado 1,5 m, en metros cuadrados?", "2,25")]),
    ("codigo", """## Programación
1. ¿Qué imprime este código?
```python
x = [1, 2, 3]
print(len(x))
```
a) 2
b) 3
c) 6
d) Error
2. ¿Qué palabra define una función en Python?
a) func
b) def
c) function
d) lambda
## Respuestas
1. b) 3
2. b) def""", [("mc", "¿Qué imprime este código?", ["2", "3", "6", "Error"], 1), ("mc", "¿Qué palabra define una función en Python?", ["func", "def", "function", "lambda"], 1)]),
    ("rubrica_al_final", f"""## Parte I. Selección múltiple
{T3}
## Parte II. Desarrollo
4. Explique el ciclo del agua.
## Clave de respuestas
### Parte I
1. b
2. a
3. d
### Parte II
4. Respuesta modelo: el agua se evapora, se condensa y precipita.
| Criterio | Puntos |
|---|---|
| Menciona la evaporación | 2 |
| Menciona la condensación | 2 |
| Redacción | 1 |""", TRES + [("en", "Explique el ciclo del agua.")]),
    ("numeracion_con_guion_bajo", f"""PARTE A
1.- {SOL[0]}
a.- Marte
b.- Júpiter
c.- Venus
d.- Mercurio
2.- {SANGRE[0]}
a.- El corazón
b.- El hígado
c.- El riñón
d.- El pulmón
CLAVE
1.- b
2.- a""", TRES[:2]),
    ("p1_r1", f"""P1. {SOL[0]}
a) Marte
b) Júpiter
c) Venus
d) Mercurio
P2. {SANGRE[0]}
a) El corazón
b) El hígado
c) El riñón
d) El pulmón
Respuestas
P1: b
P2: a""", TRES[:2]),
    ("r_dos_puntos", f"""1. {TERM}
R: Termómetro
2. {BRASIL}
R: Portugués
3. ¿Cuántos minutos hay en 3 horas?
R: 180 minutos""", [("sa", TERM, "Termómetro"), ("sa", BRASIL, "Portugués"), ("nu", "¿Cuántos minutos hay en 3 horas?", "180")]),
    ("corta_con_alternativas", f"""1. {TERM}
2. {BRASIL}
## Respuestas esperadas
1. Termómetro (también se acepta «termómetro digital»)
2. Portugués""", [("sa", TERM, "Termómetro"), ("sa", BRASIL, "Portugués")]),
    ("opciones_en_linea_mayus", f"""1. {SOL[0]}
A. Marte   B. Júpiter   C. Venus   D. Mercurio
2. {SANGRE[0]}
A. El corazón   B. El hígado   C. El riñón   D. El pulmón
Clave de respuestas: 1. B   2. A""", TRES[:2]),
    ("todas_las_anteriores", """1. ¿Cuáles son mamíferos?
a) El perro
b) La ballena
c) El murciélago
d) Todas las anteriores
2. El agua está formada por:
a) Hidrógeno
b) Oxígeno
c) Ay b
d) Ninguna de las anteriores
## Respuestas
1. d) Todas las anteriores
2. c""", [("mc", "¿Cuáles son mamíferos?", ["El perro", "La ballena", "El murciélago", "Todas las anteriores"], 3),
            ("mc", "El agua está formada por:", ["Hidrógeno", "Oxígeno", "Ay b", "Ninguna de las anteriores"], 2)]),
    ("clave_con_enunciados", f"""{T3}
## Respuestas
1. {SOL[0]} → **b) Júpiter**
2. {SANGRE[0]} → **a) El corazón**
3. {GAS[0]} → **d) Nitrógeno**""", TRES),
    ("clave_en_tabla_por_tipo", f"""## I. Selección múltiple
{T3}
## II. Verdadero o falso
{vf(4)}
## III. Completar
7. La capital de Francia es ________ y la de Italia es ________.
## Clave
| Sección | Respuestas |
|---|---|
| I. Selección múltiple | 1-b, 2-a, 3-d |
| II. Verdadero o falso | 4-V, 5-F, 6-V |
| III. Completar | 7: París; Roma |""", TRES + VF3 + [("co", "La capital de Francia es {París} y la de Italia es {Roma}.")]),
    ("html_pegado", f"""1. {SOL[0]}<br>a) Marte<br>b) Júpiter<br>c) Venus<br>d) Mercurio
2. {SANGRE[0]}<br>a) El corazón<br>b) El hígado<br>c) El riñón<br>d) El pulmón
<b>Respuestas:</b><br>1. b<br>2. a""", TRES[:2]),
    ("despedida_larga", f"""¡Por supuesto! Aquí tienes un examen de 3 preguntas:
{T3}
**Respuestas correctas:**
1. **b)** Júpiter
2. **a)** El corazón
3. **d)** Nitrógeno
---
Si quieres, puedo:
1. Agregar más preguntas.
2. Cambiar el nivel de dificultad.
3. Generar una segunda versión.
¿Cuál prefieres?""", TRES),
    ("clave_dos_versiones", f"""# Examen (Fila A)
{T3}
## Clave Fila A
1. b
2. a
3. d""", TRES),
    ("completar_numerado_interno", """## Completar
1. La célula tiene una (1) ________ que la rodea y un (2) ________ con el material genético.
2. El ángulo recto mide ________ grados.
## Clave
1. (1) membrana (2) núcleo
2. 90""", [("co", "La célula tiene una {membrana} que la rodea y un {núcleo} con el material genético."), ("co", "El ángulo recto mide {90} grados.")]),
    ("completar_y_conjuncion", """## Completar
1. La célula tiene una ________, un ________ y un ________.
2. La capital de Francia es ________ y la de Italia es ________.
## Clave
1. membrana, núcleo y citoplasma
2. París y Roma""", [("co", "La célula tiene una {membrana}, un {núcleo} y un {citoplasma}."), ("co", "La capital de Francia es {París} y la de Italia es {Roma}.")]),
    ("clave_con_oraciones", """## Completar
1. La capital de Francia es ________ y la de Italia es ________.
2. El agua pasa de líquido a gas por ________.
## Clave
1. La capital de Francia es **París** y la de Italia es **Roma**.
2. El agua pasa de líquido a gas por **evaporación**.""", [("co", "La capital de Francia es {París} y la de Italia es {Roma}."), ("co", "El agua pasa de líquido a gas por {evaporación}.")]),
    ("clave_vf_delante", f"""## Verdadero o falso
{vf()}
## Clave
1. (V) El Sol es una estrella.
2. (F) La Luna produce su propia luz.
3. (V) Un triángulo tiene tres lados.""", VF3),
    ("clave_vf_detras", f"""## Verdadero o falso
{vf()}
## Clave
1. El Sol es una estrella. — Verdadero
2. La Luna produce su propia luz. — Falso (refleja la del Sol)
3. Un triángulo tiene tres lados. — Verdadero""", VF3),
    # ── Segunda tanda ───────────────────────────────────────────────────────────
    ("rango", *clave("Preguntas 1-3: B, A, D")),
    ("rango_por_partes", f"""## I. Selección múltiple
{T3}
## II. Verdadero o falso
{vf(4)}
## Clave
1-3: B A D
4-6: V F V""", TRES + VF3),
    ("la_respuesta_es", *clave("1. La respuesta correcta es la b) Júpiter.\n2. La respuesta correcta es la a) El corazón.\n3. La respuesta correcta es la d) Nitrógeno.")),
    ("opcion_b", *clave("Pregunta 1: Opción B\nPregunta 2: Opción A\nPregunta 3: Opción D")),
    ("literal_b", *clave("1. Literal b\n2. Literal a\n3. Literal d")),
    ("barras", *clave("1. B | 2. A | 3. D")),
    ("puntos_y_coma", *clave("1:B;2:A;3:D")),
    ("corchetes", *clave("1. [B]\n2. [A]\n3. [D]")),
    ("comillas", *clave("1. «b»\n2. «a»\n3. «d»")),
    ("tabla_doble", *clave("| N.º | Resp. | N.º | Resp. |\n|---|---|---|---|\n| 1 | B | 3 | D |\n| 2 | A | | |")),
    ("tabla_sin_cabecera", *clave("| 1 | B |\n|---|---|\n| 2 | A |\n| 3 | D |")),
    ("tabla_pregunta_entera", *clave(f"| Pregunta | Respuesta |\n|---|---|\n| {SOL[0]} | Júpiter |\n| {SANGRE[0]} | El corazón |\n| {GAS[0]} | Nitrógeno |")),
    ("tabla_n_y_pregunta", *clave(f"| N.º | Pregunta | Respuesta |\n|---|---|---|\n| 1 | {SOL[0]} | b) Júpiter |\n| 2 | {SANGRE[0]} | a) El corazón |\n| 3 | {GAS[0]} | d) Nitrógeno |")),
    ("negrita_la_letra", *clave("1. **b**. Júpiter es el mayor.\n2. **a**. El corazón es un músculo que bombea.\n3. **d**. El nitrógeno es el 78 %.")),
    ("vinetas", *clave("- 1: b\n- 2: a\n- 3: d")),
    ("vinetas_texto", *clave("- Pregunta 1 → b) Júpiter\n- Pregunta 2 → a) El corazón\n- Pregunta 3 → d) Nitrógeno")),
    ("json", *clave('{"1": "b", "2": "a", "3": "d"}')),
    ("titulo_raro_1", f"{T3}\n## Respuestas y justificaciones\n1. b\n2. a\n3. d", TRES),
    ("titulo_raro_2", f"{T3}\n## Solución del examen\n1. b\n2. a\n3. d", TRES),
    ("titulo_raro_3", f"{T3}\n## Corrección (uso del docente)\n1. b\n2. a\n3. d", TRES),
    ("titulo_raro_4", f"{T3}\n## Answer Key (Teacher's Copy)\n1. b\n2. a\n3. d", TRES),
    ("titulo_raro_5", f"{T3}\n## 🔑 Claves\n1. b\n2. a\n3. d", TRES),
    ("titulo_raro_6", f"{T3}\n## Respuestas correctas del cuestionario\n1. b\n2. a\n3. d", TRES),
    ("sin_titulo", f"{T3}\n---\n1. b\n2. a\n3. d", TRES),
    ("correcta_dos_puntos", f"""{lista(SOL, 1)}
✅ Correcta: b
{lista(SANGRE, 2)}
✅ Correcta: a
{lista(GAS, 3)}
✅ Correcta: d""", TRES),
    ("respuesta_entre_parentesis", f"""{lista(SOL, 1)}
(Respuesta: b)
{lista(SANGRE, 2)}
(Respuesta: a)
{lista(GAS, 3)}
(Respuesta: d)""", TRES),
    ("rta_flecha", f"""{lista(SOL, 1)}
➡️ Respuesta correcta → b) Júpiter
{lista(SANGRE, 2)}
➡️ Respuesta correcta → a) El corazón
{lista(GAS, 3)}
➡️ Respuesta correcta → d) Nitrógeno""", TRES),
    ("enunciado_y_opciones_rotulados", f"""**Pregunta 1**
**Enunciado:** {SOL[0]}
**Opciones:**
a) Marte
b) Júpiter
c) Venus
d) Mercurio
**Respuesta correcta:** b
**Pregunta 2**
**Enunciado:** {SANGRE[0]}
**Opciones:**
a) El corazón
b) El hígado
c) El riñón
d) El pulmón
**Respuesta correcta:** a""", TRES[:2]),
    ("x_en_vf", """## Verdadero o falso
1. El Sol es una estrella. (X) V ( ) F
2. La Luna produce su propia luz. ( ) V (X) F
3. Un triángulo tiene tres lados. (X) V ( ) F""", VF3),
    ("vf_con_correccion", *clave("1. Verdadera\n2. Falsa. Corrección: la Luna refleja la luz del Sol, es verdadero que se ve de noche.\n3. Verdadera", VF3, "## Verdadero o falso\n" + vf())),
    ("vf_en_ingles_y_espanol", *clave("1. True (Verdadero)\n2. False (Falso)\n3. True (Verdadero)", VF3, "## Verdadero o falso\n" + vf())),
    ("comienzo_del_enunciado", """## Lectura
1. Según el texto, ¿en qué país se encuentra Tikal?
2. De acuerdo con la lectura, ¿qué función tenían los templos piramidales?
3. En Python, ¿qué palabra define una función?
## Respuestas
1. Guatemala
2. ceremonial
3. def""", [("sa", "Según el texto, ¿en qué país se encuentra Tikal?", "Guatemala"),
            ("sa", "De acuerdo con la lectura, ¿qué función tenían los templos piramidales?", "ceremonial"),
            ("sa", "En Python, ¿qué palabra define una función?", "def")]),
    ("numericas_con_palabras", """## Problemas
1. ¿Cuántos bits hay en 4 bytes?
2. ¿Cuántos minutos hay en tres horas?
3. ¿Cuántos metros hay en un kilómetro y medio?
4. ¿Cuántos litros hacen falta?
## Respuestas
1. treinta y dos
2. Ciento ochenta
3. mil quinientos
4. depende del recipiente""", [("nu", "¿Cuántos bits hay en 4 bytes?", "32"), ("nu", "¿Cuántos minutos hay en tres horas?", "180"),
                             ("nu", "¿Cuántos metros hay en un kilómetro y medio?", "1500"), ("nu", "¿Cuántos litros hacen falta?", None)]),
    ("numericas_raras", """## Problemas
1. ¿Cuánto vale x si 3x + 2 = 14?
2. ¿Cuál es la temperatura final, en °C?
3. ¿Qué porcentaje de 60 es 15?
4. ¿Cuánto paga en total, en dólares?
5. ¿Cuál es el valor de pi con dos decimales?
## Respuestas
1. x = 4
2. −5 °C
3. 25%
4. $150
5. ≈ 3,14""", [("nu", "¿Cuánto vale x si 3x + 2 = 14?", "4"), ("nu", "¿Cuál es la temperatura final, en °C?", "-5"), ("nu", "¿Qué porcentaje de 60 es 15?", "25"),
                ("nu", "¿Cuánto paga en total, en dólares?", "150"), ("nu", "¿Cuál es el valor de pi con dos decimales?", "3,14")]),
    ("pareo_solo_letras", f"""## Pareo
{UNIR}
1. Célula
2. Tejido
3. Órgano
a. Conjunto de células parecidas
b. Conjunto de tejidos con una función
c. Unidad básica de la vida
## Clave
c, a, b""", [("pa", UNIR, A_, B_, PAR)]),
    ("pareo_pegado", f"""## Pareo
{UNIR}
| Columna A | Columna B |
|---|---|
| 1. Célula | a. Conjunto de células parecidas |
| 2. Tejido | b. Conjunto de tejidos con una función |
| 3. Órgano | c. Unidad básica de la vida |
**Respuesta:** 1c, 2a, 3b""", [("pa", UNIR, A_, B_, PAR)]),
    ("pareo_con_texto", f"""## Pareo
{UNIR}
| Columna A | Columna B |
|---|---|
| 1. Célula | a. Conjunto de células parecidas |
| 2. Tejido | b. Conjunto de tejidos con una función |
| 3. Órgano | c. Unidad básica de la vida |
## Clave
1. Célula → c. Unidad básica de la vida
2. Tejido → a. Conjunto de células parecidas
3. Órgano → b. Conjunto de tejidos con una función""", [("pa", UNIR, A_, B_, PAR)]),
    ("pareo_tabla_de_clave", f"""## Pareo
{UNIR}
| Columna A | Columna B |
|---|---|
| 1. Célula | a. Conjunto de células parecidas |
| 2. Tejido | b. Conjunto de tejidos con una función |
| 3. Órgano | c. Unidad básica de la vida |
## Respuestas
| Término | Definición correcta |
|---|---|
| Célula | Unidad básica de la vida |
| Tejido | Conjunto de células parecidas |
| Órgano | Conjunto de tejidos con una función |""", [("pa", UNIR, A_, B_, PAR)]),
    ("completar_espacio_n", """## Completar
1. La capital de Francia es ________ y la de Italia es ________.
2. El agua pasa de líquido a gas por ________.
## Clave
1. Espacio 1: París; Espacio 2: Roma
2. Espacio 1: evaporación""", [("co", "La capital de Francia es {París} y la de Italia es {Roma}."), ("co", "El agua pasa de líquido a gas por {evaporación}.")]),
    ("completar_con_guion", """## Completar
1. La capital de Francia es ________ y la de Italia es ________.
2. El agua pasa de líquido a gas por ________.
## Clave
1. París – Roma
2. evaporación""", [("co", "La capital de Francia es {París} y la de Italia es {Roma}."), ("co", "El agua pasa de líquido a gas por {evaporación}.")]),
    ("completar_respuesta_al_lado", """## Completar
1. La capital de Francia es ________. (París)
2. El agua pasa de líquido a gas por ________. (evaporación)
3. La célula está rodeada por una ________. (membrana)""", [("co", "La capital de Francia es {}."), ("co", "El agua pasa de líquido a gas por {}."), ("co", "La célula está rodeada por una {}.")]),
    ("parcial_dos_de_tres", *clave("1. b\n3. d", [mc(SOL, 1), mc(SANGRE, None), mc(GAS, 3)])),
    ("lectura_compartida", f"""## Comprensión de lectura
Lea el texto y conteste las preguntas 1 y 2.
El Sol concentra casi toda la masa del sistema solar. A su alrededor giran ocho planetas de tamaños muy distintos.
{lista(SOL, 1)}
{lista(SANGRE, 2)}
## Respuestas
1. b
2. a""", TRES[:2]),
    ("seccion_por_dificultad", f"""## Nivel básico
{lista(SOL, 1)}
## Nivel intermedio
{lista(SANGRE, 2)}
## Nivel avanzado
{lista(GAS, 3)}
## Respuestas
### Nivel básico
1. b
### Nivel intermedio
2. a
### Nivel avanzado
3. d""", TRES),
    # ── Tercera tanda ──────────────────────────────────────────────────────────
    ("opciones_con_guion", f"""## Selección múltiple
{lista(SOL, 1, "- {a}) {o}")}
{lista(SANGRE, 2, "- {a}) {o}")}
## Clave
1-b
2-a""", TRES[:2]),
    ("opciones_negrita_letra", f"""{lista(SOL, 1, "**{a})** {o}")}
{lista(SANGRE, 2, "**{a})** {o}")}
{lista(GAS, 3, "**{a})** {o}")}
**Clave:** 1) b, 2) a, 3) d""", TRES),
    ("clave_en_cita", f"{T3}\n> **Clave de respuestas**\n> 1. b\n> 2. a\n> 3. d", TRES),
    ("clave_en_codigo", f"{T3}\n## Clave de respuestas\n```\n1. b\n2. a\n3. d\n```", TRES),
    ("clave_en_detalle", f"{T3}\n<details>\n<summary>Ver respuestas</summary>\n\n1. b\n2. a\n3. d\n\n</details>", TRES),
    ("clave_mitad_explicada", *clave("1. b) Júpiter – es el planeta de mayor masa\n2. a) El corazón\n3. d) Nitrógeno: forma el 78 % del aire")),
    ("clave_correcta_y_descartes", *clave("""1. b) Júpiter
   - a) Marte es más pequeño.
   - c) Venus es parecido a la Tierra.
2. a) El corazón
   - b) El hígado filtra.
3. d) Nitrógeno
   - a) Oxígeno es el segundo.""")),
    ("respuesta_antes_de_opciones", f"""**1. {SOL[0]}** *(Respuesta: b)*
a) Marte
b) Júpiter
c) Venus
d) Mercurio
**2. {SANGRE[0]}** *(Respuesta: a)*
a) El corazón
b) El hígado
c) El riñón
d) El pulmón""", TRES[:2]),
    ("clave_con_puntaje", *clave("1. b (2 pts)\n2. a (2 pts)\n3. d (2 pts)")),
    ("clave_tabla_con_puntaje", *clave("| Pregunta | Respuesta | Puntos |\n|---|---|---|\n| 1 | B | 2 |\n| 2 | A | 2 |\n| 3 | D | 2 |")),
    ("clave_pregunta_n_salto", *clave("Pregunta 1\nRespuesta: b\nPregunta 2\nRespuesta: a\nPregunta 3\nRespuesta: d")),
    ("clave_dos_puntos_final", *clave("1: b.\n2: a.\n3: d.")),
    ("clave_con_y", *clave("1 b, 2 a y 3 d")),
    ("clave_numero_en_letras_raras", *clave("①b ②a ③d")),
    ("clave_emojis", *clave("1️⃣ ✅ b) Júpiter\n2️⃣ ✅ a) El corazón\n3️⃣ ✅ d) Nitrógeno")),
    ("parte_letras", f"""## A. Selección múltiple
{T3}
## B. Verdadero o falso
{vf()}
## Respuestas
**A.** 1-b, 2-a, 3-d
**B.** 1-V, 2-F, 3-V""", TRES + VF3),
    ("clave_por_tipo_en_vinetas", f"""## Selección múltiple
{T3}
## Verdadero o falso
{vf()}
## Clave de respuestas
- **Selección múltiple:** 1 b, 2 a, 3 d
- **Verdadero o falso:** 1 V, 2 F, 3 V""", TRES + VF3),
    ("numeracion_seguida_y_clave_por_parte", f"""## I. Selección múltiple
{T3}
## II. Verdadero o falso
{vf(4)}
## Clave
**I.** 1. b 2. a 3. d
**II.** 4. V 5. F 6. V""", TRES + VF3),
    ("orden_de_la_clave_al_reves", f"""## I. Selección múltiple
{T3}
## II. Verdadero o falso
{vf()}
## Clave
### II. Verdadero o falso
1. V
2. F
3. V
### I. Selección múltiple
1. b
2. a
3. d""", TRES + VF3),
    ("completar_llaves", """## Completar
1. La capital de Francia es {{1}} y la de Italia es {{2}}.
2. El agua pasa de líquido a gas por {{1}}.
## Clave
1. París, Roma
2. evaporación""", [("co", "La capital de Francia es {París} y la de Italia es {Roma}."), ("co", "El agua pasa de líquido a gas por {evaporación}.")]),
    ("completar_alternativas", """## Completar
1. La capital de Francia es ________ y la de Italia es ________.
2. El agua pasa de líquido a gas por ________.
## Clave
1. París; Roma
2. evaporación (o vaporización)""", [("co", "La capital de Francia es {París} y la de Italia es {Roma}."), ("co", "El agua pasa de líquido a gas por {evaporación}.")]),
    ("corta_larga", """## Respuesta corta
1. ¿Cómo se llama el proceso por el que las plantas fabrican su alimento?
2. ¿Quién escribió «Cien años de soledad»?
## Respuestas
1. Fotosíntesis
2. Gabriel García Márquez""", [("sa", "¿Cómo se llama el proceso por el que las plantas fabrican su alimento?", "Fotosíntesis"), ("sa", "¿Quién escribió «Cien años de soledad»?", "Gabriel García Márquez")]),
    ("vineta_y_chulo", f"""## Selección múltiple
{lista(SOL, 1, "- {a}) {o}").replace("Júpiter", "Júpiter ✓")}
{lista(SANGRE, 2, "- {a}) {o}").replace("El corazón", "El corazón ✓")}
{lista(GAS, 3, "- {a}) {o}").replace("Nitrógeno", "Nitrógeno ✓")}""", TRES),
    ("vineta_y_casilla", f"""## Selección múltiple
{lista(SOL, 1, "- [ ] {a}) {o}").replace("[ ] b", "[x] b")}
{lista(SANGRE, 2, "- [ ] {a}) {o}").replace("[ ] a", "[x] a")}
{lista(GAS, 3, "- [ ] {a}) {o}").replace("[ ] d", "[x] d")}""", TRES),
    ("casilla_sin_letra", f"""## Selección múltiple
{lista(SOL, 1, "- [ ] {o}").replace("[ ] Júp", "[x] Júp")}
{lista(SANGRE, 2, "- [ ] {o}").replace("[ ] El cor", "[x] El cor")}
{lista(GAS, 3, "- [ ] {o}").replace("[ ] Nitr", "[x] Nitr")}""", TRES),
    # ── Trampas: ninguna respuesta sale del documento ───────────────────────────
    ("trampa_sin_clave", f"""## Selección múltiple
{T3}
## Verdadero o falso
{vf(4)}
## Completar
7. La capital de Francia es ________.""", TRES_SIN + VF3_SIN + [("co", "La capital de Francia es {}.")]),
    ("trampa_ejemplo_resuelto", f"""## Selección múltiple
Ejemplo: ¿De qué color es el cielo? a) Verde b) Azul. Respuesta: b
{T3}""", TRES_SIN),
    ("trampa_hoja_en_blanco", f"""{T3}
## Hoja de respuestas
1. ______
2. ______
3. ______""", TRES_SIN),
    ("trampa_tabla_en_blanco", f"""{T3}
## Hoja de respuestas del estudiante
| Pregunta | Respuesta |
|---|---|
| 1 | |
| 2 | |
| 3 | |""", TRES_SIN),
    ("trampa_puntajes", f"""{T3}
## Distribución de puntos
| Pregunta | Puntos |
|---|---|
| 1 | 5 |
| 2 | 3 |
| 3 | 2 |""", TRES_SIN),
    ("trampa_clave_de_otro", f"""## Verdadero o falso
{vf()}
## Clave de respuestas
1. c
2. a
3. d
4. b
5. a
6. c""", VF3_SIN),
    ("trampa_banco_sin_clave", """## Completar
Banco de palabras: París, evaporación, membrana.
1. La capital de Francia es ________.
2. El agua pasa de líquido a gas por ________.
3. La célula está rodeada por una ________.""", [("co", "La capital de Francia es {}."), ("co", "El agua pasa de líquido a gas por {}."), ("co", "La célula está rodeada por una {}.")]),
    ("trampa_instruccion_respuestas", f"""## Instrucciones
1. Lea bien cada pregunta.
2. Respuestas con borrones no se corrigen.
3. Use bolígrafo azul.
## Preguntas
{T3}""", TRES_SIN),
    ("trampa_letras_de_mas", f"{T3}\nRESPUESTAS: B A D C", TRES_SIN),
    ("trampa_clave_mas_larga", f"{T3}\n## Clave\n1. b\n2. a\n3. d\n4. c\n5. a\n6. b\n7. c", TRES_SIN),
    ("trampa_estudio", f"""## Repaso
La respuesta correcta es siempre la más completa. Respuesta: lea con calma.
{T3}
## Glosario
1. Bacteria: ser vivo de una célula.
2. Asteroide: cuerpo rocoso.
3. Dato: valor conocido.""", TRES_SIN),
    ("trampa_letra_no_cuadra", *clave("1. b) Marte\n2. c) El corazón\n3. a) Nitrógeno", TRES_SIN)),
    ("trampa_mas_opciones", *clave("1. e\n2. f\n3. e", TRES_SIN)),
    ("trampa_puntos_por_pregunta", f"{T3}\n## Criterios de evaluación\n1. Dos puntos\n2. Cinco puntos\n3. Tres puntos", TRES_SIN),
    ("trampa_clave_otro_tema", *clave("1. b) Fotosíntesis\n2. a) Mitocondria\n3. d) Cloroplasto", TRES_SIN)),
    ("trampa_clave_otro_vf", *clave("1. V\n2. F\n3. V", TRES_SIN)),
    ("trampa_tiempo_por_pregunta", f"{T3}\n## Tiempo sugerido\n1. 5 minutos\n2. 7 minutos\n3. 3 minutos", TRES_SIN),
    ("trampa_bibliografia_letras", f"{T3}\n## Referencias\n1. A. Pérez, Astronomía básica, 2020.\n2. B. Gómez, Anatomía, 2018.\n3. C. Ruiz, Química, 2021.", TRES_SIN),
    ("trampa_respuesta_en_blanco", f"""{lista(SOL, 1)}
Respuesta: ____
{lista(SANGRE, 2)}
Respuesta: ____
{lista(GAS, 3)}
Respuesta: ____""", TRES_SIN),
    ("trampa_vf_en_blanco", """## Verdadero o falso
1. ( ) El Sol es una estrella.
2. ( ) La Luna produce su propia luz.
3. ( ) Un triángulo tiene tres lados.""", [(t, e, None) for t, e, _x in VF3]),
    ("trampa_vf_opciones", """## Verdadero o falso
1. El Sol es una estrella. V / F
2. La Luna produce su propia luz. V / F
3. Un triángulo tiene tres lados. V / F""", [(t, e, None) for t, e, _x in VF3]),
    ("trampa_objetivos", f"""## Objetivos
a) Reconocer los planetas.
b) Identificar los órganos.
## Preguntas
{T3}
## Bibliografía
1. A. Pérez, Ciencias, 2020.
2. B. Ruiz, Biología, 2021.
3. C. Soto, Química, 2019.""", TRES_SIN),
]
FORMATOS = ("md", "txt", "word", "word_md", "word_auto", "pdf")
IAS = ("muda", "copia", "cruda", "corta", "pierde")
# Lo que ese formato no puede llevar: en un TXT no hay negrita, y la letra de los PDF de prueba no tiene esos dibujos.
NO_EN = {("negrita_y_flecha", "txt"), ("chulo_en_opcion", "pdf"), ("clave_emojis", "pdf")}
# Lo que se deja sin respuesta a propósito: las preguntas están en una tabla (no se ve su número) y la IA se saltó una.
SIN_LEER = {("vf_en_tabla", "pierde")}


# ── Del Markdown a bloques, y a cada formato ────────────────────────────────
def bloques(md):
    out, tabla = [], None
    for r in md.split("\n"):
        if r.startswith("|"):
            if tabla is None:
                tabla = []
                out.append(("t", tabla))
            if not re.fullmatch(r"[|\-: ]+", r) or not tabla:
                tabla.append([c.strip() for c in r.strip().strip("|").split("|")])
            continue
        tabla = None
        m = re.match(r"(#{1,3}) (.*)", r)
        if m:
            out.append(("h1" if len(m.group(1)) == 1 else "h", m.group(2)))
        elif r.strip():
            out.append(("p", r))
    return out


def a_word_auto(bs):
    """Como queda un examen pegado en Word: los números y las letras los pone Word, no están escritos."""
    import docx
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls, qn
    d = docx.Document()
    num = d.part.numbering_part.element
    ids = {}

    def nueva_lista(formato, plantilla, inicio):
        n = len(ids) + 900
        a = parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{n}"><w:lvl w:ilvl="0"><w:start w:val="{inicio}"/><w:numFmt w:val="{formato}"/>'
                      f'<w:lvlText w:val="{plantilla}"/></w:lvl></w:abstractNum>')
        num.insert(0, a)
        num.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="{n}"><w:abstractNumId w:val="{n}"/></w:num>'))
        ids[n] = 1
        return n
    abierta, espera = {}, {}
    for tipo, x in bs:
        if tipo == "t":
            t = d.add_table(rows=0, cols=max(map(len, x)))
            t.style = "Table Grid"
            for f in x:
                for c, v in zip(t.add_row().cells, f):
                    c.text = v.replace("**", "")
            continue
        if tipo in ("h", "h1"):
            d.add_heading(x.replace("**", ""), 1 if tipo == "h1" else 2)
            abierta.clear()
            continue
        p = d.add_paragraph()
        m = re.match(r"(\*\*)?(\d{1,2}|[a-hA-H])(\.-|[.)])(\*\*)? (.*)", x)
        if m and not re.search(r"\s{3,}[B-Hb-h][.)]", x):
            r = m.group(2)
            clase = "decimal" if r.isdigit() else "lowerLetter" if r.islower() else "upperLetter"
            vale = int(r) if r.isdigit() else ord(r.lower()) - 96
            if clase != "decimal" and vale == 1 or espera.get(clase) != vale or clase not in abierta:
                abierta[clase] = nueva_lista(clase, "%1" + m.group(3), vale)
            espera[clase] = vale + 1
            ppr = p._p.get_or_add_pPr()
            np_ = OxmlElement("w:numPr")
            for etiqueta, v in (("w:ilvl", 0), ("w:numId", abierta[clase])):
                e = OxmlElement(etiqueta)
                e.set(qn("w:val"), str(v))
                np_.append(e)
            ppr.append(np_)
            x = ("**" if m.group(1) and not m.group(4) else "") + m.group(5)
        for j, trozo in enumerate(x.split("**")):
            if trozo:
                p.add_run(trozo).bold = True if j % 2 else None
    s = io.BytesIO()
    d.save(s)
    return s.getvalue()


def documento(md, formato):
    bs = bloques(md)
    if formato == "md":
        return md.encode("utf-8"), "Examen.txt"
    if formato == "txt":
        return banco.a_txt([(t, x if t == "t" else x.lstrip("> ").replace("`", "")) for t, x in bs]), "Examen.txt"
    if formato == "word_auto":
        return a_word_auto(bs), "Examen.docx"
    if formato == "pdf":
        ancho = lambda x: max(map(len, x))
        return banco.a_pdf([(t, [f + [""] * (ancho(x) - len(f)) for f in x] if t == "t" else x) for t, x in bs]), "Examen.pdf"
    return banco.a_word(bs, crudo=formato == "word_md"), "Examen.docx"


# ── La IA simulada ──────────────────────────────────────────────────────────
TIPOS = {"mc": "multichoice", "vf": "truefalse", "co": "cloze", "sa": "shortanswer", "nu": "numerical", "pa": "matching", "en": "essay"}


def respuesta(preguntas, ia):
    pre = []
    for p in preguntas:
        t = p[0]
        r = p[-1] if t != "en" else None
        q = copy.deepcopy(banco.VACIA) | {"orden": len(pre) + 1, "tipo": TIPOS[t], "enunciado": p[1]}
        clave = ""
        if t == "mc":
            buenas = [] if r is None else r if isinstance(r, list) else [r]
            q["opciones"] = [{"letra_original": "abcdefgh"[j], "texto": o, "correcta": False} for j, o in enumerate(p[2])]
            clave = ", ".join("abcdefgh"[j] for j in buenas)
        elif t == "vf":
            clave = {True: "V", False: "F", None: ""}[r]
        elif t == "pa":
            q |= {"items_izquierda": list(p[2]), "items_derecha": list(p[3])}
        elif t == "co":
            valores = re.findall(r"\{([^}]*)\}", p[1])
            cruda = ia in ("cruda", "corta")
            k = iter(range(9))
            q["enunciado"] = re.sub(r"\{[^}]*\}", lambda m: "________" if cruda else f"[{'ABCDEFGH'[next(k)]}]", p[1])
            if ia == "corta":
                q["tipo"] = "shortanswer"
            elif not cruda:
                q["huecos"] = [{"marcador": "ABCDEFGH"[j], "opciones": [{"letra_original": "", "texto": v, "correcta": True}] if v and ia == "copia" else []}
                               for j, v in enumerate(valores)]
            clave = "; ".join(valores) if all(valores) else ""
        elif t in ("sa", "nu"):
            clave = r or ""
            corte = re.match(r"\w[^¿]*, (?=¿)", p[1])
            if ia == "corta" and corte:            # se deja «Según el texto,»
                q["enunciado"] = "¿" + p[1][corte.end() + 1:].capitalize()
        if ia == "copia" and clave:
            q |= {"clave_texto": clave, "respuesta_marcada": True}
        pre.append(q)
    if ia == "pierde" and len(pre) > 2:
        del pre[1]                                 # la IA se saltó la segunda: las demás no pueden correrse un lugar
    return {"es_examen": True, "preguntas": pre}


# ── Medir ───────────────────────────────────────────────────────────────────
def esperada(p):
    n = banco._norm
    t, r = p[0], p[-1]
    if t == "en":
        return None
    if t == "co":
        v = [n(x) for x in re.findall(r"\{([^}]*)\}", p[1])]
        return v if all(v) else None
    if r is None:
        return None
    if t == "mc":
        return " | ".join(n(p[2][j]) for j in (r if isinstance(r, list) else [r]))
    if t == "vf":
        return "verdadero" if r else "falso"
    if t == "pa":
        return {n(a): n(p[3][r[k]]) for k, a in enumerate(p[2])}
    return n(r)


def medir(res, preguntas, pierde=False):
    """[(clase, detalle)] de lo que no salió como la verdad: «omitida», «vacía», «MAL» (también lo inventado) y «aviso»."""
    fallos = []
    letras = lambda t: banco._letras(re.sub(r"\{[^}]*\}", " ", t))
    qs = {letras(q["data"].get("stem") or q["data"].get("text")): q for q in res.get("questions") or []}
    for k, p in enumerate(preguntas, 1):
        q = qs.get(letras(p[1]))
        if q is None:
            if pierde and k == 2:
                continue
            fallos.append(("omitida", f"{p[0]} {k}"))
            continue
        d = banco.dada(q, (res["answer_key"].get(q["num"]) or {}))
        e = esperada(p)
        if q["data"].get("avisos_ia"):
            fallos.append(("aviso", f"{p[0]} {k}: {q['data']['avisos_ia']}"))
        if p[0] == "en":
            continue
        if isinstance(e, list) and len(e) == 1 and isinstance(d, str):
            d = [d]
        if d == e:
            continue
        if d is None or isinstance(d, list) and e and all(not x or x == y for x, y in zip(d, e)):
            fallos.append(("vacía", f"{p[0]} {k}: {d}"))
        else:
            fallos.append(("MAL", f"{p[0]} {k}: {d!r} (era {e!r})"))
    verdad = {letras(p[1]) for p in preguntas}
    fallos += [("sobra", x[:60]) for x in [q for q in qs if q not in verdad] + banco.pedidas_de_mas(verdad)]
    return fallos


def una(tarea):
    raiz, i, formato, ia = tarea
    nombre, md, preguntas = CASOS[i]
    pipeline = banco.preparar(raiz)
    try:
        raw, archivo = documento(md, formato)
        pl = respuesta(preguntas, ia)
        pipeline.extract_structured = lambda *a, **k: copy.deepcopy(pl)
        banco.PEDIDAS.clear()
        return nombre, formato, ia, medir(pipeline.parse_document(raw, archivo), preguntas, ia == "pierde")
    except Exception as exc:  # noqa: BLE001
        return nombre, formato, ia, [("ERROR", f"{type(exc).__name__}: {getattr(exc, 'detail', exc)}")]


def medir_todo(raiz=banco.ROOT, filtro=""):
    from concurrent.futures import ProcessPoolExecutor
    tareas = [(raiz, i, f, ia) for i, c in enumerate(CASOS) if filtro in c[0] for f in FORMATOS for ia in IAS
              if (ia in ("muda", "copia", "pierde") or any(p[0] == "co" for p in c[2])) and (c[0], f) not in NO_EN and (c[0], ia) not in SIN_LEER]
    with ProcessPoolExecutor(5) as g:
        return list(g.map(una, tareas, chunksize=8))


if __name__ == "__main__":
    salida = medir_todo(sys.argv[1] if len(sys.argv) > 1 else banco.ROOT, sys.argv[2] if len(sys.argv) > 2 else "")
    cuenta, por_caso = {}, {}
    for nombre, formato, ia, fallos in salida:
        for clase, detalle in fallos:
            cuenta[clase] = cuenta.get(clase, 0) + 1
            por_caso.setdefault((nombre, clase, detalle), []).append(f"{formato}/{ia}")
    for (nombre, clase, detalle), donde in sorted(por_caso.items()):
        print(f"{clase:8} {nombre:30} {detalle[:120]:120} {' '.join(donde) if len(donde) < 9 else str(len(donde)) + ' combinaciones'}")
    print(f"{len(salida)} documentos · {sum(not f for *_x, f in salida)} perfectos · {cuenta}")
