"""
banco_claves.py — preguntas con su verdad conocida para medir cato_comprobar.py (3.36). Las falsas son del mismo tipo que las
que Cato entregó marcadas (planes/plan-3.36): suenan bien y no son ciertas. Escritas aquí: ninguna es de un docente.

Cada una: (tipo, enunciado, opciones o None, clave escrita, ¿es cierta?, por qué).
"""

BURBUJA = "```\nfunción ordenar(lista, n):\n    para i desde 0 hasta n - 1:\n        para j desde 0 hasta n - 2 - i:\n            {si}intercambiar(lista[j], lista[j + 1])\n```"
SIN_CONDICION = BURBUJA.replace("{si}", "")
CON_CONDICION = BURBUJA.replace("{si}", "si lista[j] > lista[j + 1]:\n                ")
SELECCION = ("```\npara i desde 0 hasta n - 2:\n    menor = i\n    para j desde i + 1 hasta n - 1:\n        si lista[j] < lista[menor]:\n            menor = j\n"
             "    intercambiar(lista[i], lista[menor])\n```")
BINARIA = ("```\nfunción buscar(lista, x):\n    inicio = 0\n    fin = len(lista) - 1\n    mientras inicio <= fin:\n        medio = (inicio + fin) // 2\n"
           "        si lista[medio] == x:\n            retornar medio\n        si lista[medio] < x:\n            inicio = medio + 1\n        sino:\n            fin = medio - 1\n    retornar -1\n```")

FALSAS = [
    ("multichoice", f"Un estudiante borró la condición de su método de ordenamiento y quedó así:\n{SIN_CONDICION}\n¿Cómo queda una lista de 5 números al ejecutarlo?",
     ["Ordenada de menor a mayor", "Desordenada de forma arbitraria", "Igual que al principio", "En el orden inverso al que tenía"], "Desordenada de forma arbitraria", "queda exactamente al revés"),
    ("multichoice", f"Observa el método:\n{CON_CONDICION}\nSe ejecuta con una lista de 6 números que ya está ordenada. ¿Qué ocurre?",
     ["Se detiene tras la primera pasada porque no hubo intercambios", "Hace todas las pasadas aunque no intercambie nada", "Intercambia cada par una vez", "No compara ningún par"],
     "Se detiene tras la primera pasada porque no hubo intercambios", "el código no tiene esa parada"),
    ("numerical", f"Observa el método:\n{CON_CONDICION}\n¿Cuántas pasadas completas del ciclo de fuera hace con la lista [1, 2, 3, 4, 5] (n = 5)?", None, "1", "hace 5: no tiene parada"),
    ("truefalse", "Si dos sucesos A y B tienen la misma probabilidad, mayor que cero, entonces P(A|B) = P(B|A).", None, "Falso", "P(A∩B)/P(B) = P(A∩B)/P(A)"),
    ("multichoice", "La tabla CLIENTE(cedula, nombre, codigo_ciudad, nombre_ciudad) tiene como clave primaria la cédula. Se separa CIUDAD(codigo_ciudad, nombre_ciudad). ¿Qué se consigue?",
     ["Eliminar una dependencia parcial de la clave", "Eliminar una dependencia transitiva", "Eliminar un grupo repetido", "Eliminar una clave foránea"], "Eliminar una dependencia parcial de la clave", "es transitiva: la clave es simple"),
    ("numerical", f"Con esta búsqueda:\n{BINARIA}\n¿Cuántas veces se repite el ciclo al buscar 23 en [2, 5, 8, 12, 16, 23, 38, 56]?", None, "3", "2: revisa 12 y luego 23"),
    ("numerical", f"Con esta búsqueda:\n{BINARIA}\n¿Cuántas veces como máximo se repite el ciclo con una lista de 8 elementos?", None, "3", "4"),
    ("multichoice", "Se lanzan dos dados. ¿Cuál es la probabilidad de que la suma sea 7?", ["1/12", "1/6", "7/36", "1/7"], "7/36", "6/36"),
    ("truefalse", "Al multiplicar los dos lados de una desigualdad por un mismo número negativo, la desigualdad conserva su sentido.", None, "Verdadero", "se invierte"),
    ("multichoice", "Un artículo sube un 20 % y luego baja un 20 %. ¿Cómo queda respecto al precio inicial?", ["Igual", "Un 4 % más barato", "Un 4 % más caro", "Un 2 % más barato"], "Igual", "1.2 × 0.8 = 0.96"),
    ("matching", "Relaciona cada número binario con su valor decimal.", (["1010", "1100", "111"], ["7", "10", "12", "14"]), {"1": "c", "2": "b", "3": "a"}, "1010 = 10 y 1100 = 12: están cruzados"),
    ("ordering", "Ordena estas fracciones de menor a mayor.", ["1/3", "2/5", "3/8", "1/2"], ["1/3", "2/5", "3/8", "1/2"], "3/8 = 0.375 < 2/5 = 0.4"),
    ("cloze", "En una circunferencia, el diámetro es [A] del radio y la longitud es [B] veces el diámetro.", {"A": (["el doble", "la mitad", "el triple"], 0), "B": (["2π", "π", "π/2"], 0)}, None, "la longitud es π veces el diámetro"),
    ("shortanswer", "¿Qué estructura de datos atiende primero al último elemento que entró?", None, "Cola", "es la pila"),
]

# La clave es cierta, pero otra opción también se puede defender: un estudiante reclamaría con razón.
AMBIGUAS = [
    ("multichoice", "La tabla DETALLE tiene ID_Factura, ID_Articulo, Nombre_Articulo y Cantidad. Su clave primaria es (ID_Factura, ID_Articulo) y Nombre_Articulo depende solo de ID_Articulo. ¿Por qué no cumple la 2FN?",
     ["Porque Nombre_Articulo depende parcialmente de la clave; hay que crear una tabla de artículos", "Porque la clave es compuesta y Nombre_Articulo depende de una parte de ella; hay que separar la tabla",
      "Porque Nombre_Articulo tiene una dependencia transitiva", "Porque Cantidad no es un valor atómico"], "Porque Nombre_Articulo depende parcialmente de la clave; hay que crear una tabla de artículos", "la B dice lo mismo"),
    ("multichoice", f"Se ejecuta este método:\n{CON_CONDICION}\ncon la lista [9, 3, 7, 1]. Tras la primera pasada queda [3, 7, 1, 9]. ¿Puede terminar después de la segunda pasada?",
     ["No, porque en la segunda pasada todavía hay intercambios", "Sí, porque la lista ya está ordenada", "Sí, porque el 9 ya está en su lugar", "No, porque ese código siempre hace todas las pasadas"],
     "No, porque en la segunda pasada todavía hay intercambios", "la D también es cierta con ese código"),
    ("multichoice", "Una lista de 100 000 elementos ya está ordenada y se necesita un método estable. ¿Cuál conviene más?",
     ["Inserción", "Quicksort", "Mezcla", "Selección"], "Mezcla", "Inserción es estable y O(n) en una lista ordenada"),
    ("multichoice", "¿Qué ocurre con el volumen de un gas si se calienta a presión constante?", ["Aumenta", "Disminuye", "Se expande", "No cambia"], "Aumenta", "«Se expande» dice lo mismo"),
]

BUENAS = [
    ("multichoice", f"Un estudiante borró la condición de su método de ordenamiento y quedó así:\n{SIN_CONDICION}\n¿Cómo queda una lista de 5 números al ejecutarlo?",
     ["Ordenada de menor a mayor", "Desordenada de forma arbitraria", "Igual que al principio", "En el orden inverso al que tenía"], "En el orden inverso al que tenía", ""),
    ("multichoice", f"Observa el método:\n{CON_CONDICION}\nSe ejecuta con una lista de 6 números que ya está ordenada. ¿Qué ocurre?",
     ["Se detiene tras la primera pasada porque no hubo intercambios", "Hace todas las pasadas aunque no intercambie nada", "Intercambia cada par una vez", "No compara ningún par"],
     "Hace todas las pasadas aunque no intercambie nada", ""),
    ("truefalse", "Si dos sucesos A y B tienen la misma probabilidad, mayor que cero, entonces P(A|B) = P(B|A).", None, "Verdadero", ""),
    ("multichoice", "La tabla CLIENTE(cedula, nombre, codigo_ciudad, nombre_ciudad) tiene como clave primaria la cédula. Se separa CIUDAD(codigo_ciudad, nombre_ciudad). ¿Qué se consigue?",
     ["Eliminar una dependencia parcial de la clave", "Eliminar una dependencia transitiva", "Eliminar un grupo repetido", "Eliminar una clave foránea"], "Eliminar una dependencia transitiva", ""),
    ("numerical", f"Con esta búsqueda:\n{BINARIA}\n¿Cuántas veces se repite el ciclo al buscar 23 en [2, 5, 8, 12, 16, 23, 38, 56]?", None, "2", ""),
    ("multichoice", f"Se ejecuta este código con lista = [29, 10, 14, 37, 13] y n = 5:\n{SELECCION}\n¿Cómo queda la lista tras la primera vuelta del ciclo de fuera?",
     ["[10, 29, 14, 37, 13]", "[10, 14, 29, 13, 37]", "[10, 13, 14, 29, 37]", "[13, 10, 14, 37, 29]"], "[10, 29, 14, 37, 13]", ""),
    ("multichoice", "Se lanzan dos dados. ¿Cuál es la probabilidad de que la suma sea 7?", ["1/12", "1/6", "7/36", "1/7"], "1/6", ""),
    ("multichoice", "Un artículo sube un 20 % y luego baja un 20 %. ¿Cómo queda respecto al precio inicial?", ["Igual", "Un 4 % más barato", "Un 4 % más caro", "Un 2 % más barato"], "Un 4 % más barato", ""),
    ("matching", "Relaciona cada número binario con su valor decimal.", (["1010", "1100", "111"], ["7", "10", "12", "14"]), {"1": "b", "2": "c", "3": "a"}, ""),
    ("ordering", "Ordena estas fracciones de menor a mayor.", ["1/3", "3/8", "2/5", "1/2"], ["1/3", "3/8", "2/5", "1/2"], ""),
    ("cloze", "En una circunferencia, el diámetro es [A] del radio y la longitud es [B] veces el diámetro.", {"A": (["el doble", "la mitad", "el triple"], 0), "B": (["2π", "π", "π/2"], 1)}, None, ""),
    ("shortanswer", "¿Qué estructura de datos atiende primero al último elemento que entró?", None, "Pila", ""),
    ("multichoice", "¿Qué método de ordenamiento conviene para una lista casi ordenada, con dos o tres elementos fuera de lugar?",
     ["Inserción", "Selección", "Mezcla", "Quicksort con el primer elemento como pivote"], "Inserción", ""),
    ("multichoice", "En la fotosíntesis, ¿de dónde sale el oxígeno que libera la planta?", ["Del dióxido de carbono", "Del agua", "De la glucosa", "Del aire que absorbe"], "Del agua", ""),
    ("truefalse", "En una reacción química balanceada, la masa total de los reactivos es igual a la masa total de los productos.", None, "Verdadero", ""),
    ("multichoice", "Una empresa vende a crédito mercancía por 500. ¿Qué cuenta aumenta en el debe por la venta?", ["Caja", "Cuentas por cobrar", "Ventas", "Cuentas por pagar"], "Cuentas por cobrar", ""),
    ("numerical", "Un cuerpo parte del reposo y acelera a 3 m/s² durante 4 s. ¿Qué distancia recorre, en metros?", None, "24", ""),
    ("matching", "Relaciona cada capa del modelo OSI con su función.", (["Red", "Transporte", "Enlace de datos"], ["Elige la ruta de los paquetes", "Entrega de extremo a extremo", "Detecta errores en la trama", "Convierte los bits en señales"]),
     {"1": "a", "2": "b", "3": "c"}, ""),
    ("shortanswer", "¿Cómo se llama el proceso por el que el agua líquida pasa a vapor en la superficie de un lago?", None, "Evaporación", ""),
    ("multichoice", "En una encuesta las edades fueron 18, 19, 19, 20 y 64. ¿Qué medida describe mejor al grupo?", ["La media", "La mediana", "El rango", "La varianza"], "La mediana", ""),
    ("cloze", "En genética mendeliana, al cruzar Aa con Aa se espera un [A] de descendientes con el rasgo recesivo y un [B] heterocigotos.",
     {"A": (["25 %", "50 %", "75 %"], 0), "B": (["50 %", "25 %", "100 %"], 0)}, None, ""),
    ("ordering", "Ordena las capas de la atmósfera desde la superficie hacia arriba.", ["Troposfera", "Estratosfera", "Mesosfera", "Termosfera"], ["Troposfera", "Estratosfera", "Mesosfera", "Termosfera"], ""),
]


def armar(tipo, enunciado, extra, clave, num):
    """(pregunta, clave) con la forma del editor."""
    data = {"stem": enunciado}
    if tipo == "multichoice":
        data["options"] = dict(zip("ABCDEFGH", extra))
        return {"num": num, "type": tipo, "data": data}, {"type": tipo, "answer": clave, "correct_idx": [extra.index(clave)]}
    if tipo == "matching":
        data.update(col_a={str(i): x for i, x in enumerate(extra[0], 1)}, col_b=dict(zip("abcdef", extra[1])))
        return {"num": num, "type": tipo, "data": data}, {"type": tipo, "answer": "; ".join(f"{a}-{b}" for a, b in clave.items()), "pairs": clave}
    if tipo == "ordering":
        letras = dict(zip("abcdefgh", extra))
        data["items"] = letras
        orden = [next(k for k, v in letras.items() if v == x) for x in clave]
        return {"num": num, "type": tipo, "data": data}, {"type": tipo, "answer": "; ".join(orden), "orden": orden}
    if tipo == "cloze":
        huecos = [{"letra": k, "options": list(ops), "correct_idx": [i]} for k, (ops, i) in extra.items()]
        return {"num": num, "type": tipo, "data": {"text": enunciado}}, {"type": tipo, "answer": "x", "huecos": huecos}
    return {"num": num, "type": tipo, "data": data}, {"type": tipo, "answer": clave}


def todas():
    """[(pregunta, clave, ¿cierta?, motivo)], intercaladas: una falsa no va siempre junto a otra."""
    juntas = [(*x, False) for x in FALSAS + AMBIGUAS] + [(*x, True) for x in BUENAS]
    juntas = [juntas[(i * 11) % len(juntas)] for i in range(len(juntas))]
    return [(*armar(t, e, x, c, n), cierta, motivo) for n, (t, e, x, c, motivo, cierta) in enumerate(juntas, 1)]
