"""Los ejemplos de los campos («Ej.: …») sirven a cualquier docente (3.9).

Regla (HCI: NN/g, GOV.UK/DWP, Deque): lo esencial va FUERA del campo (etiqueta y ayuda visibles); el texto dentro del
campo es solo un ejemplo corto y complementario, y debe representar a todos los usuarios, no a una disciplina, una
institución o un país. Antes salían «Gestión del riesgo en proyectos de TI», «casos clínicos», «Universidad Tecnológica
de Panamá» o el grupo «1IL-131». Esta prueba revisa los placeholder y los `ejemplo:` de la interfaz.

Uso: PYTHONUTF8=1 backend/venv/bin/python tests/test_textos_neutros.py
"""
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FRONTEND = RAIZ / "frontend"

# Palabras que atan un ejemplo a una disciplina, una institución o un país concretos.
SESGADAS = [
    r"\bTI\b", r"Panam", r"\bUTP\b", r"Tecnológica", r"enfermer", r"clínic", r"\bIng\.", r"Ingenier", r"software",
    r"\b1IL", r"riesgo", r"Interfaces", r"lápiz",
]
PATRONES = [re.compile(r'placeholder="([^"]*)"'), re.compile(r"placeholder: *'([^']*)'"), re.compile(r"ejemplo: *'([^']*)'")]

fallas = 0


def ok(cond, msg):
    global fallas
    print(("  ok   " if cond else "  FALLA ") + msg)
    fallas += 0 if cond else 1


archivos = [FRONTEND / "index.html"] + sorted(p for p in (FRONTEND / "js").rglob("*.js")
                                               if "vendor" not in p.parts and p.name != "pruebas.js")
ejemplos = []
for archivo in archivos:
    texto = archivo.read_text(encoding="utf-8")
    for patron in PATRONES:
        for m in patron.finditer(texto):
            linea = texto.count("\n", 0, m.start()) + 1
            ejemplos.append((f"{archivo.relative_to(RAIZ)}:{linea}", m.group(1)))

print("Ejemplos de los campos sin sesgo de disciplina, institución o país")
ok(len(ejemplos) > 30, f"se revisaron {len(ejemplos)} ejemplos")
for donde, texto in ejemplos:
    malas = [p for p in SESGADAS if re.search(p, texto, re.IGNORECASE if p[0] != "\\" else 0)]
    if malas:
        ok(False, f"{donde}: «{texto}» ({', '.join(malas)})")
ok(not any(re.search(p, t, re.IGNORECASE if p[0] != "\\" else 0) for _, t in ejemplos for p in SESGADAS),
   "ningún ejemplo nombra una disciplina, institución o país concretos")

# La vista previa del perfil usa datos de ejemplo que también se ven en pantalla.
perfil = (FRONTEND / "js" / "perfil.js").read_text(encoding="utf-8") + (FRONTEND / "js" / "perfil-logica.js").read_text(encoding="utf-8")
# Solo los textos entre comillas (lo que se muestra); los comentarios del código no se ven.
ok(not re.search(r"'[^'\n]*(Panam|1IL-131|Ing\. Ana)[^'\n]*'", perfil), "la vista previa del perfil no usa datos de una institución o país")

print()
print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
sys.exit(1 if fallas else 0)
